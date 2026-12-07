# Persistent stack workflows for Scarp v0.0.8-alpha.1

Two original tasks exercise typed list operations through practical state
machines rather than direct wrappers around individual builtins.

| Task | Cases | Independent oracle |
| --- | ---: | --- |
| Find the first mismatched or unclosed delimiter | 13 | Recursive recognition of nested bracket bodies |
| Undo successful stack edits without changing the initial list | 11 | Replay an active edit log instead of storing snapshots |

Delimiter positions count tokens, not Unicode characters or bytes. The
undo task distinguishes a rejected pop or undo from a successful edit
that must be recorded. The examples are bounded interpreter workloads;
they do not promise a native backend or constant-cost updates.

~~~sh
python research/stack_workflows_corpus.py check
python research/stack_workflows_corpus.py validate --archive /path/to/scarp-0.0.8-alpha.1-x86_64-unknown-linux-gnu.tar.gz --report stack-workflows-evidence.json
python research/stack_workflows_corpus.py replay --report stack-workflows-evidence.json
~~~

The live pass is pinned to the official Linux interpreter archive. Offline
replay does not run the compiler; neither phase authorizes promotion or
establishes licensing, Docker isolation, or native parity.
