<!-- scarp-ai-data:managed-card-v1 -->
# Scarp AI Data

Official dataset distribution repository for the Scarp programming language.

**Status: under development — no training dataset release is available yet.**

Scarp AI Data develops compiler-version-pinned programming tasks, reference solutions, explanations, independently calculated expected results and executable test cases. Its purpose is to support Scarp language understanding, code generation, debugging and mathematical reasoning in AI systems.

## Current engineering milestone

The first ten individually curated tasks cover collection lookup, persistent updates, configuration precedence, typed Option and Result values, integer median, rational normalization and arbitrary-precision factorials.

The December 2, 2026 qualification milestone for Scarp v0.0.8-alpha.1 recorded 112 curated execution cases, 1,095 deterministic property cases, 15 behaviorally rejected incorrect implementations and 12 Python regression tests. These are engineering checks, not additional dataset records or a private evaluation benchmark.

[Compiler qualification evidence](https://github.com/scarp-lang/scarp-ai-data/actions/runs/46891107183)

## Compiler releases and review material

Use [published Scarp v0.0.8-alpha.7](https://github.com/scarp-lang/scarp/releases/tag/v0.0.8-alpha.7)
as a compiler comparison point. The [alpha.8 packaging PR](https://github.com/scarp-lang/scarp/pull/501)
is a separate compiler candidate, not a dataset release.

The [behavior-receipts proposal](https://github.com/scarp-lang/scarp-ai-data/pull/22)
shows how reviewed examples can carry exact compiler versions, observed stdout
and diagnostics, and provenance. It does not supply a public training split or
blind benchmark. This card update does not add, replace, or approve dataset rows.

## Distribution policy

The [source migration](source-migration/manifest.json) includes [GitHub main](source-migration/main/README.md) and a complete archive of every open pull request at capture time. Pull requests remain separate and unapproved; this is not a training release.

The [review snapshot](review/manifest.json) pins GitHub main and every open PR at capture time. The snapshot includes paths and change status, candidate metadata, and public verification tooling. Entries marked for license review retain metadata only; no training records or benchmark split are published. The GitHub source remains authoritative.

The GitHub source repository includes an Apache-2.0 license; individual dataset licensing and publication review remain pending. No additional dataset license is asserted by this card.

## Official links

- [Scarp AI Data development repository](https://github.com/scarp-lang/scarp-ai-data)
- [Scarp compiler](https://github.com/scarp-lang/scarp)
- [Scarp website](https://scarp-lang.github.io)
- [ScarpLang organization](https://huggingface.co/ScarpLang)
