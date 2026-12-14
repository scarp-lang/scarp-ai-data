"""Export reviewed training data only, keeping evaluation records out of SFT."""
import shutil
import tempfile
from pathlib import Path
from .core import file_hash, read_jsonl, write_jsonl
from .snapshot import verify_snapshot, write_object


def export_training(snapshot, output):
    snapshot, output = Path(snapshot), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    manifest = verify_snapshot(snapshot)
    manifest_hash = file_hash(snapshot/'manifest.json')
    training = read_jsonl(snapshot/'data/train.jsonl')
    if (file_hash(snapshot/'data/train.jsonl') != manifest['files']['data/train.jsonl']['sha256']
            or len(training) != manifest['splits']['train']):
        raise ValueError('training split changed')
    rows = []
    for record in sorted(training, key=lambda r: r['id']):
        if (record['split'] != 'train' or record['validation']['status'] != 'pass'
                or record['license_status'] != 'approved'):
            raise ValueError('ineligible training record')
        # Diagnostic programs are not correct code-generation responses.
        if record['category'] != 'code_generation' or record['expected']['exit_code'] != 0 or record['stdin']:
            # Do not silently omit input fixtures from a training example.
            continue
        rows.append({'id':record['id'], 'messages':[
            {'role':'user','content':record['prompt']},
            {'role':'assistant','content':'```scarp\n'+record['code'].rstrip('\n')+'\n```'}],
            'compiler':record['compiler'], 'license':record['license'],
            'provenance':record['provenance'], 'validation':record['validation']})
    if not rows:
        raise ValueError('no eligible training records')
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.sft-',dir=output.parent))
    try:
        write_jsonl(temp/'train.jsonl',rows)
        if file_hash(snapshot/'manifest.json') != manifest_hash or verify_snapshot(snapshot) != manifest:
            raise ValueError('snapshot changed while exporting')
        metadata = {'schema_version':1,'format':'chat_messages','split':'train',
                    'source_revision':manifest['revision'],'source_manifest_sha256':manifest_hash,
                    'records':len(rows),'train_sha256':file_hash(temp/'train.jsonl')}
        write_object(temp/'manifest.json',metadata)
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        temp.rename(output)
        return metadata
    finally:
        if temp.exists():
            shutil.rmtree(temp)
