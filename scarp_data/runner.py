"""Download a pinned official binary and execute candidates in locked-down Docker."""
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
import uuid
from pathlib import Path
from .core import LOCK, file_hash, MAX_TEXT

IMAGE = re.compile(r'sha256:[0-9a-f]{64}\Z')
ARCHIVE_MAX = 32 * 1024 * 1024


def extract_binary(archive, destination):
    with tarfile.open(archive, 'r:gz') as tf:
        candidates = [m for m in tf if Path(m.name).name == 'scarp' and m.isfile()]
        if len(candidates) != 1 or not 0 < candidates[0].size <= ARCHIVE_MAX:
            raise ValueError('archive must contain exactly one bounded regular scarp executable')
        with tf.extractfile(candidates[0]) as src, Path(destination).open('wb') as dst:
            shutil.copyfileobj(src, dst)
    Path(destination).chmod(0o755)


def build_image(base='ubuntu:24.04'):
    # Base tag is a convenience, not a fully reproducible base image pin.
    # Supply ubuntu@sha256:... for a controlled deployment.
    if not re.fullmatch(r'ubuntu:(?:24\.04)|ubuntu@sha256:[0-9a-f]{64}',base):
        raise ValueError('unsupported base image reference')
    with tempfile.TemporaryDirectory(prefix='scarp-image-') as tmp:
        tmp = Path(tmp); archive = tmp / 'compiler.tar.gz'; asset = LOCK['linux_x64']
        h = hashlib.sha256(); size = 0
        with urllib.request.urlopen(asset['url'],timeout=30) as src, archive.open('wb') as dst:
            while True:
                block = src.read(65536)
                if not block: break
                size += len(block)
                if size > ARCHIVE_MAX: raise ValueError('archive exceeds limit')
                h.update(block); dst.write(block)
        if h.hexdigest() != asset['sha256']: raise ValueError('compiler archive digest mismatch')
        extract_binary(archive,tmp/'scarp'); archive.unlink()
        binary_hash = file_hash(tmp/'scarp')
        (tmp/'Dockerfile').write_text(f'FROM {base}\nCOPY --chmod=755 scarp /usr/local/bin/scarp\nUSER 65534:65534\nWORKDIR /tmp\nENTRYPOINT ["/usr/local/bin/scarp"]\n',encoding='utf-8')
        iid = tmp/'iid'
        subprocess.run(['docker','build','--platform','linux/amd64','--iidfile',str(iid),str(tmp)],check=True,timeout=300)
        image = iid.read_text().strip()
        if not IMAGE.fullmatch(image): raise ValueError('invalid built image identity')
        return {'image':image,'archive_sha256':h.hexdigest(),'binary_sha256':binary_hash,'base':base,'compiler':{k:LOCK[k] for k in ('version','commit')}}


def run(image, arguments, stdin='', code=None, timeout=12):
    if not IMAGE.fullmatch(image): raise ValueError('immutable image ID required')
    name = 'scarp-data-' + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix='scarp-case-') as tmp:
        command = ['docker','run','--rm','--name',name,'--pull=never','--platform','linux/amd64',
                   '--network=none','--log-driver=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges',
                   '--pids-limit=32','--memory=256m','--memory-swap=256m','--cpus=1',
                   '--ulimit','nofile=128:128','--user=65534:65534','--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=16m','-i']
        if code is not None:
            path = Path(tmp)/'main.srp'; path.write_bytes(code.encode('utf-8')); path.chmod(0o644)
            command += ['--mount',f'type=bind,source={path},target=/input.srp,readonly']
        command += [image,*arguments]
        with tempfile.TemporaryFile() as input_file:
            input_file.write(stdin.encode('utf-8')); input_file.seek(0)
            proc = subprocess.Popen(command,stdin=input_file,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            results = [bytearray(),bytearray()]; overflow = threading.Event()
            def read(stream,index):
                with stream:
                    while True:
                        block = stream.read1(8192)
                        if not block: return
                        remaining = MAX_TEXT-len(results[index]); results[index].extend(block[:remaining])
                        if len(block)>remaining:
                            overflow.set(); proc.kill(); return
            threads = [threading.Thread(target=read,args=(stream,i),daemon=True) for i,stream in enumerate((proc.stdout,proc.stderr))]
            for t in threads: t.start()
            timed_out = False
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True; proc.kill(); proc.wait()
            finally:
                # Killing the docker client does not reliably kill its container.
                try:
                    subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
                except subprocess.TimeoutExpired:
                    timed_out = True
                for t in threads: t.join(2)
            if timed_out or overflow.is_set() or any(t.is_alive() for t in threads):
                return {'status':'infrastructure_error','reason':'timeout or output limit'}
            if proc.returncode in (125,126,127,137) or proc.returncode < 0:
                return {'status':'infrastructure_error','reason':f'container exit {proc.returncode}'}
            try:
                return {'exit_code':proc.returncode,'stdout':results[0].decode('utf-8'),'stderr':results[1].decode('utf-8')}
            except UnicodeDecodeError:
                return {'status':'infrastructure_error','reason':'non-UTF-8 output'}


def verify_compiler(attestation, execute=run):
    """Check lock metadata and observed compiler version before running any case."""
    if (attestation.get('compiler') != {k: LOCK[k] for k in ('version','commit')}
            or attestation.get('archive_sha256') != LOCK['linux_x64']['sha256']):
        raise ValueError('image attestation does not match compiler lock')
    image = attestation.get('image', '')
    if not isinstance(image, str) or not IMAGE.fullmatch(image):
        raise ValueError('invalid immutable image identity')
    version = execute(image, ['--version'])
    token = re.escape(LOCK['version'])
    if (type(version.get('exit_code')) is not int or version['exit_code'] != 0
            or not re.search(r'(?<![\w.\-])'+token+r'(?![\w.\-])',version.get('stdout',''))):
        raise ValueError('compiler version check failed: '+str(version))
    return image

def source_arguments():
    """Options must precede the path in the pinned Scarp CLI."""
    return ['exec', '--max-steps', '100000', '--', '/input.srp']


def verify_execution(attestation, execute=run):
    """Fail before corpus execution if the sandbox/CLI cannot execute a known program."""
    image = verify_compiler(attestation, execute)
    actual = execute(image, source_arguments(), '', 'print(42);\n')
    expected = {'exit_code': 0, 'stdout': '42\n', 'stderr': ''}
    if actual != expected or type(actual.get('exit_code')) is not int:
        raise ValueError('compiler execution smoke test failed: ' + repr(actual))
    return image
