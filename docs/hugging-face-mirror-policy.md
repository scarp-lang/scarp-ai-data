# What the Hugging Face preview mirrors

The [public Scarp AI Data card](https://huggingface.co/datasets/ScarpLang/scarp-ai-data) and the GitHub source repository are separate. Updating the card does not publish or qualify a training set.

- Keep public metadata tied to official repository and release links, not a development filename or an unmerged branch.
- The [behavior review pack](behavior-receipts.md) documents exact compiler provenance and expected results. A review pack is not a training split or a blind benchmark.
- Upload record data only after the particular source and derived artifacts are approved for redistribution. Track source commit, compiler commit, original file digest, license, and family. Never mirror local machine paths, private source, or experiment logs.
- Before updating a card, verify its owner, target branch, immutable revision, visible file inventory, and license. After any permitted update, verify its new public revision without showing credentials.
- Treat Scarp v0.0.8-alpha.8 as a candidate until the compiler publishes the release. Do not change existing receipt compiler identities or replace historical fixtures just because a newer compiler is under review.

Read-only viewing or documentation changes do not authorize a dataset release, training, or benchmark claims.
