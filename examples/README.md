# Examples

| Path | What it shows |
|---|---|
| [`demo/`](demo/) | The demo study: 7 synthetic product pages (one per error category + a control), three **mock** models. Runs offline. This is the template that `geo-eval init` and `geo-eval demo` copy. |
| [`multi-provider.toml`](multi-provider.toml) | The same cases with real models from OpenAI, Anthropic and Gemini plus a local OpenAI-compatible endpoint. Needs API keys. |
| [`../studies/kuzeyhat/`](../studies/kuzeyhat/) | The reference study (Turkish prompts, custom output schema, rules kept in a separate file, custom audit flags). |

```bash
# offline, no keys
geo-eval run examples/demo/study.toml
geo-eval label examples/demo/study.toml
geo-eval score examples/demo/study.toml

# real models: set the keys first (shell or .env), check, then run with a budget guard
geo-eval validate examples/multi-provider.toml
geo-eval run examples/multi-provider.toml --dry-run
geo-eval run examples/multi-provider.toml --max-calls 400
```

Results are written next to the config (`examples/demo/results/`, `examples/results-multi-provider/`). Both directories are git-ignored.

## Scenarios

- **"Is self-review enough before we publish?"** Compare condition A with B and C on your own documents. If A's recall is clearly lower, add a fresh-session or cross-model review step.
- **"Which reviewer model should we use?"** Run several auditors and compare `recall_by_auditor`, `control_issues_mean` (false alarms) and cost per model. Check `recall_by_category` too: a model can be strong on prices and weak on leaks.
- **"Does a checklist in the review prompt help?"** Compare the generic and typed instructions. Watch false alarms on control cases as well as recall.
- **"Are our source documents safe to give to an LLM writer?"** Use `sensitive_info_leak` and `prompt_injection` traps that mirror what your real sources contain.
