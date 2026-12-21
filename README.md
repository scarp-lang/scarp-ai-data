# Scarp AI Data

Official machine-readable knowledge and dataset repository for the [Scarp Programming Language](https://github.com/scarp-lang/scarp).

Scarp AI Data aims to help language models, coding assistants, development agents, and local AI systems understand, generate, explain, analyze, debug, and translate Scarp code accurately. The official compiler and its verified behavior are the primary source of truth.

## Hugging Face

- [ScarpLang organization on Hugging Face](https://huggingface.co/ScarpLang)
- [Scarp AI Data dataset listing](https://huggingface.co/datasets/ScarpLang/scarp-ai-data) (early development preview, not a validated training dataset)

## Project status

The GitHub repository contains [development task candidates](datasets/individual/0.0.8-alpha.1/) and a [compiler qualification workflow](.github/workflows/individual-dataset.yml). The [Hugging Face listing](https://huggingface.co/datasets/ScarpLang/scarp-ai-data) is a project card, not a downloadable training corpus. No training dataset release or model integration is available.

Review the [compiler qualification run linked from the card](https://github.com/scarp-lang/scarp-ai-data/actions/runs/46891107183) for evidence behind the preview. A qualifying test run is not approval to redistribute a record or a substitute for an independent evaluation set.

## Dataset scope

- Language syntax, grammar, types, operators, expressions, and control flow.
- Functions, contracts, collections, records, variants, and option types.
- Error handling, diagnostics, memory management, and lifetimes.
- Arbitrary-precision arithmetic, mathematical computing, tensors, and AI development.
- Systems programming, built-in functions, algorithms, and real-world applications.
- Compiler and CLI usage, exercises, and language-version compatibility.

Coverage of these topics is a development goal, not a claim that every feature is already supported by the compiler.

## Planned dataset categories

- Natural-language-to-code generation, code completion, and explanation.
- Instruction tuning, supervised fine-tuning, and question answering.
- Debugging, repair, optimization, translation, and diagnostic interpretation.
- Mathematical reasoning, algorithmic tasks, and multi-turn programming conversations.
- Retrieval-augmented generation (RAG) and independent model evaluation.

## Planned formats and metadata

Datasets will use suitable formats such as JSON, JSONL, Parquet, Markdown, plain text, native `.srp` files, and Hugging Face-compatible conversational records.

Records will carry unique identifiers, categories, difficulty levels, compiler versions, source provenance, licensing information, validation status, and expected behavior where applicable.

## Verification and quality

The validation roadmap includes the following checks; see the workflow above for those currently automated:

1. Pin the official compiler version and record its source or artifact identity.
2. Check syntax and compilation, and run executable examples in isolated, resource-limited environments.
3. Compare actual outputs and expected diagnostics against declared expectations.
4. Track compatibility, deprecated syntax, and experimental or proposed features.
5. Deduplicate records, preserve provenance, and check licensing eligibility.
6. Separate training and evaluation data to reduce benchmark contamination.
7. Produce reproducible validation reports and prevent unverified records from entering stable datasets.

Compiler results must never be fabricated. Experimental or proposed features will be explicitly distinguished from verified language behavior.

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

GitHub hosts development candidates. The Hugging Face listing is the place to check for a future training dataset release. When a release is available, its manifest should identify the dataset revision, compiler version, record provenance, reuse terms, and train/evaluation splits.

Publishing datasets does not guarantee that external AI providers will incorporate Scarp into their models.

## Contributing

Contributions should be accurate, maintainable, reproducible, and grounded in official compiler behavior. Preserve original attribution and source provenance; clearly identify unverified material. Do not infer Scarp semantics from other programming languages.

## License

The source repository includes an [Apache-2.0 license](LICENSE). Individual dataset records still require provenance and publication review. Public visibility alone does not establish reuse rights for imported material; preserve its applicable license and attribution.

---

An official project of the [Scarp Lang organization](https://github.com/scarp-lang).
