<!-- scarp-ai-data:managed-card-v1 -->
# Scarp AI Data

Official dataset distribution repository for the Scarp programming language.

**Status: under development — no training dataset release is available yet.**

Scarp AI Data develops compiler-version-pinned programming tasks, reference solutions, explanations, independently calculated expected results and executable test cases. Its purpose is to support Scarp language understanding, code generation, debugging and mathematical reasoning in AI systems.

## Current engineering milestone

The first ten individually curated tasks cover collection lookup, persistent updates, configuration precedence, typed Option and Result values, integer median, rational normalization and arbitrary-precision factorials.

The December 2, 2026 qualification milestone for Scarp v0.0.8-alpha.1 recorded 112 curated execution cases, 1,095 deterministic property cases, 15 behaviorally rejected incorrect implementations and 12 Python regression tests. These are engineering checks, not additional dataset records or a private evaluation benchmark.

### Reproduce the qualification

- [Pinned Scarp compiler v0.0.8-alpha.1](https://github.com/scarp-lang/scarp/releases/tag/v0.0.8-alpha.1), source commit `1fb543716cdac3ecf99d271a071c3129cfc6ab86`.
- [Exact GitHub source snapshot containing the ten candidates](https://github.com/scarp-lang/scarp-ai-data/tree/745aeb0bb22afa9e7e8163da850728ba26466012/datasets/individual/0.0.8-alpha.1).
- [Historical compiler qualification workflow run](https://github.com/scarp-lang/scarp-ai-data/actions/runs/46891107183). Workflow artifacts have limited retention; the source snapshot and validators remain the reproducibility references.

For source-side verification, use the checkout at that snapshot and run the two repository entry points with Python 3.12 and Docker:

```sh
python tools/check_individual_lookup.py --live
python tools/check_individual_batch.py --live
```

They verify the official Linux compiler archive checksum and execute the candidates in a network-disabled container. Structural checks without `--live` do not constitute compiler execution evidence.

## Distribution policy

This repository currently contains project information only. Training records are not uploaded until provenance, licensing and publication review are completed. The source repository remains authoritative. Future release manifests will identify exact compiler versions and dataset revisions.

The GitHub source repository includes an Apache-2.0 license; individual dataset licensing and publication review remain pending. The existing Hub license metadata is not a data release or a substitute for that review; this card is information only. No individual task is authorized for distribution by this card.

## Official links

- [Scarp AI Data development repository](https://github.com/scarp-lang/scarp-ai-data)
- [Scarp compiler](https://github.com/scarp-lang/scarp)
- [Scarp website](https://scarp-lang.github.io)
- [ScarpLang organization](https://huggingface.co/ScarpLang)
