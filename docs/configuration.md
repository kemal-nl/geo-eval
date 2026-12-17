# Configuration reference

A study is one config file, either TOML or JSON. Relative paths are resolved against the config file's directory. Unknown keys are rejected, so typos fail loudly. Run `geo-eval validate study.toml` after every change.

```toml
[study]
name = "my-study"                 # default: file name
description = "..."               # shown in the HTML report
archived = false                  # true = published data: `run` refuses, label/score write to report_dir

[dataset]
sources = "cases"                 # directory of source documents (default: cases)
facts = "cases"                   # directory of <case-id>.json facts files (default: = sources)
source_glob = "*.md"              # which files in `sources` are cases
rules = "rules.json"              # optional: writer/catch rules and audit flags kept outside the facts files

[outputs]
dir = "results"                   # texts/ and audits/ are written here
report_dir = "results/report"     # default: <dir>/report
labels = "results/labels.csv"     # writer-error labels (human-reviewed)
catches = "results/catches.csv"   # catch decisions (human-reviewed)

[providers.<name>]                # optional: override a preset or define an endpoint
type = "openai_compatible"        # openai_compatible | anthropic | gemini | mock
base_url = "https://..."
base_url_env = "MY_BASE_URL"      # optional: env var that overrides base_url
api_key_env = "MY_KEY"            # env var holding the key; omit for no auth
max_tokens_param = "max_tokens"   # openai preset uses max_completion_tokens
extra_body = { }                  # merged into every request body
headers = { }                     # extra HTTP headers (no secrets here)
requests_per_minute = 60          # client-side rate limit (default: none)
timeout = 300                     # seconds per request
max_retries = 5                   # retries for 408/409/425/429/5xx, network errors, empty responses
backoff_base = 5.0                # seconds; doubles each retry, capped at backoff_max
backoff_max = 120.0                # also the longest Retry-After that is honoured

[models.<alias>]                  # alias: letters, digits, . _ - (used in file names)
provider = "openai"               # preset name or a [providers.<name>] table
model = "<provider model id>"     # default: the alias
supports_temperature = true       # false = never send temperature (some reasoning models)
input_price_per_mtok = 0.0        # optional, USD per 1M input tokens
output_price_per_mtok = 0.0       # optional, USD per 1M output tokens
extra_body = { }                  # per-model request fields

[experiment]
writers = ["a", "b"]              # default: all models
auditors = ["a", "b", "c"]        # default: writers
conditions = ["A", "B", "C"]
instructions = ["generic", "typed"]
reps = 1
writer_temperature = 0.7
audit_temperature = 0.0
writer_max_tokens = 4000
audit_max_tokens = 6000
workers = 4                       # parallel requests

[prompts]                         # all optional; English defaults
system = "..."                    # {placeholders} from [prompts.vars]
writer = "... {source} ..."
audit_same = "..."                # appended to the writer's conversation (condition A)
audit_fresh = "... {source} ... {text} ..."
typed = "..."                     # default: built from the dataset's categories
format = "..."                    # the JSON answer format; keys must match [output_schema]

[prompts.vars]
organization = "Example Ltd"
date = "1 December 2026"

[output_schema]                   # JSON keys the reviewers are asked to use
issues_key = "issues"
quote_key = "quote"
problem_key = "problem"
verdict_key = "verdict"
publish_values = ["publish"]
revise_values = ["revise"]
parse_mode = "lenient"            # or "strict": the reference study's original parser
```

## Prompt assembly

- **Writer:** `[system, user: writer]`.
- **Audit A:** the writer's stored messages, then `assistant: <text>`, then `user: audit_same + tail`.
- **Audit B/C:** `[system, user: audit_fresh + tail]`.
- **tail** is `typed + "\n" + format` for typed audits and `format` for generic ones.

Placeholder substitution is single-pass. `{source}` and `{text}` are always available, and every other name comes from `[prompts.vars]`. Text inside a source that looks like a placeholder is never expanded.

## Environment and keys

- Keys are read from the environment variable named in `api_key_env`.
- geo-eval loads `.env` next to the config and then in the working directory. Variables already set in the shell take precedence.
- A config containing `api_key`, `key`, `token` or `secret` under a provider is rejected.
- Keys never appear in result files. They are redacted from error messages and logs.
