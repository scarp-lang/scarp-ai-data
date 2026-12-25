# Scarp AI Data

Official machine-readable knowledge and dataset repository for the [Scarp Programming Language](https://github.com/scarp-lang/scarp).

Scarp AI Data aims to help language models, coding assistants, development agents, and local AI systems understand, generate, explain, analyze, debug, and translate Scarp code accurately. The official compiler and its verified behavior are the primary source of truth.

## Hugging Face

- [ScarpLang organization on Hugging Face](https://huggingface.co/ScarpLang)
- [Scarp AI Data dataset listing](https://huggingface.co/datasets/ScarpLang/scarp-ai-data) (early development preview, not a validated training dataset)

## Project status

Founded on November 30, 2026, as the eighth foundational repository of the Scarp Lang ecosystem. Active development is planned to begin on December 1, 2026.

The initial implementation contains candidate programming exercises, curated executable task specifications, deterministic generators, structural checks, and an isolated compiler-validation pipeline. All candidate records remain pending until live compiler verification and licensing review are complete. No published dataset or model integration is claimed.

## Review-only behavior receipts

The [first-party behavior review pack](docs/behavior-receipts.md) contains
standalone programs and pinned results for Scarp v0.0.8-alpha.6. Its tooling
checks exact output, diagnostics, source digests, family grouping and local
review projections. It does not replace the existing individual dataset
prototype, certify a blind benchmark, approve model training, or publish
anything to Hugging Face. The new fixture data is pending license review.

## Dataset scope

- Language syntax, grammar, types, operators, expressions, and control flow.
- Functions, contracts, collections, records, variants, and option types.
- Error handling, diagnostics, memory management, and lifetimes.
- Arbitrary-precision arithmetic, mathematical computing, tensors, and AI development.
- Systems programming, built-in functions, algorithms, and real-world applications.
- Compiler and CLI usage, exercises, and language-version compatibility.

Coverage of these topics is a development goal, not a claim that every feature is already supported by the compiler.

## Dataset categories

- Natural-language-to-code generation, code completion, and explanation.
- Instruction tuning, supervised fine-tuning, and question answering.
- Debugging, repair, optimization, translation, and diagnostic interpretation.
- Mathematical reasoning, algorithmic tasks, and multi-turn programming conversations.
- Retrieval-augmented generation (RAG) and independent model evaluation.

## Formats and metadata

Datasets will use suitable formats such as JSON, JSONL, Parquet, Markdown, plain text, native `.srp` files, and Hugging Face-compatible conversational records.

Records will carry unique identifiers, categories, difficulty levels, compiler versions, source provenance, licensing information, validation status, and expected behavior where applicable.

## Verification and quality

The validation pipeline is designed to:

1. Pin the official compiler version and record its source or artifact identity.
2. Check syntax and compilation, and run executable examples in isolated, resource-limited environments.
3. Compare actual outputs and expected diagnostics against declared expectations.
4. Track compatibility, deprecated syntax, and experimental or proposed features.
5. Deduplicate records, preserve provenance, and check licensing eligibility.
6. Separate training and evaluation data to reduce benchmark contamination.
7. Produce reproducible validation reports and prevent unverified records from entering stable datasets.

Compiler results must never be fabricated. Experimental or proposed features will be explicitly distinguished from verified language behavior. Validation-report consistency checks do not authenticate the origin of a report: use evidence from a trusted compiler execution and maintainer review before distribution.

### Local development

Use Python 3.10 or newer from the repository root. The core tools use the Python standard library.

```sh
python -m unittest discover -s tests -v
python -m scarp_data check
python -m scarp_data check-curated
python -m scarp_data audit
```

Regenerate the candidate JSONL files with `python -m scarp_data generate` and `python -m scarp_data generate-curated`. The output must be reproducible, using UTF-8 and LF line endings. Do not manually edit generated records without updating their source specifications.

Live validation requires Docker and access to the pinned official Linux compiler archive. Run `python -m scarp_data validate` and `python -m scarp_data validate-curated`. These commands write separate evidence reports. The repository does not distribute compiler-verified records merely because structural checks succeed.

Use `python -m scarp_data --help` to discover review, snapshot and export commands. Dataset revisions are independent of compiler release tags; immutable snapshots are created only after validation and review.

## Development roadmap

| Phase | Target distinct validated records |
| --- | ---: |
| 1 | 1,000 |
| 2 | 5,000 |
| 3 | 10,000 |
| 4 | 25,000 |
| 5 | 50,000 |
| 6 | 100,000+ |

These are future targets, not current record counts. Correctness, diversity, reproducibility, and usefulness take priority over volume.

The planned tooling will use Scarp, Python, and Rust where appropriate. Dataset synchronization will track official compiler releases and pre-releases, preserve historical compatibility, and revalidate affected records.

## Official Scarp ecosystem

| Repository | Role |
| --- | --- |
| [scarp](https://github.com/scarp-lang/scarp) | Compiler and authoritative language behavior |
| [scarp-docs](https://github.com/scarp-lang/scarp-docs) | Language documentation |
| [scarp-by-example](https://github.com/scarp-lang/scarp-by-example) | Human-oriented learning examples |
| [scarp-lang.github.io](https://github.com/scarp-lang/scarp-lang.github.io) | Official website |
| [scarp-playground](https://github.com/scarp-lang/scarp-playground) | Browser-based experimentation |
| [scarp-studio](https://github.com/scarp-lang/scarp-studio) | Development environment |
| [scarp-vscode](https://github.com/scarp-lang/scarp-vscode) | VS Code integration |
| [scarp-ai-data](https://github.com/scarp-lang/scarp-ai-data) | AI-oriented datasets and machine-readable knowledge |

Scarp AI Data complements human-oriented documentation and examples by transforming eligible, verified knowledge into structured AI-ready records rather than duplicating those repositories.

## Distribution and model integration

Future dataset releases are intended for GitHub, Hugging Face, Kaggle, the official Scarp website, and versioned downloads. Integration documentation will address supported fine-tuning, RAG, and evaluation workflows for hosted and local models.

Publishing datasets does not guarantee that external AI providers will incorporate Scarp into their models.

## Contributing

Contributions should be accurate, maintainable, reproducible, and grounded in official compiler behavior. Preserve original attribution and source provenance; clearly identify unverified material. Do not infer Scarp semantics from other programming languages.

## License

The repository and dataset licensing terms will be established separately before dataset distribution. Public repository visibility alone does not grant reuse rights. Imported material must satisfy its applicable license and attribution requirements.

---

An official project of the [Scarp Lang organization](https://github.com/scarp-lang).

See [the Hugging Face mirror boundary](docs/hugging-face-mirror-policy.md) for version, license, and receipt requirements before any dataset upload.
