# Roadmap

This is a plan, not a promise. Items are ordered by priority within each horizon. If you want to work on one, comment on or open an issue first.

## Next (1.x)

- **Live provider verification.** Run a small public study against each first-party API (OpenAI, Anthropic, Gemini) and publish the outputs, so the adapters are exercised outside the fake-server tests.
- **Uncertainty in reports.** Add bootstrap confidence intervals clustered by text, and exact tests for condition differences, as an opt-in in `score`.
- **Inter-annotator agreement.** Support a second `human_2` column and report Cohen's κ for labels and catches.
- **LLM-assisted labelling (opt-in).** Let a judge model propose labels and catches with a rationale, always followed by human review. Agreement with human labels will be reported before it is recommended.
- **More example datasets.** Planned: an English customer-support dataset and a documentation/README dataset. Contributions in other languages are welcome.
- **Multi-reviewer ("council") condition.** Several reviewers vote or debate before a verdict. The reference study's discussion suggests this for judgement-heavy errors.
- **Requirement-aware review.** Add an optional "must disclose" list per case, so reviewers check what the reader must be told and not only faithfulness to the source.

## Later

- **Retrieval condition.** The writer searches for information itself, so its prior and the retrieved evidence can conflict. This is the failure that the reference study's "unknown product" trap could not test.
- **Async / batch APIs** for large runs at lower cost.
- **A plugin entry point** for third-party provider types and report formats.
- **A static results gallery,** so that studies published with geo-eval can be compared side by side.

## Not planned

- A hosted service, or collecting telemetry or usage data.
- Vendor SDK dependencies in the core package.
