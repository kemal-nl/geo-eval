# Workflows with Codex

This page covers two ways to use [Codex](https://github.com/openai/codex) with geo-eval:

1. **Maintaining this repository** with Codex as a coding agent and reviewer.
2. **Measuring review itself**: using geo-eval to test whether a review step works on your own documents.

The commands below were checked against Codex CLI 0.177. Run `codex --help` if your version differs.

## 1. Maintaining the repository

### Repository rules

[`AGENTS.md`](../AGENTS.md) at the repository root holds the rules a coding agent must follow here: run the offline tests, never call a real API, never edit the reference study's data. Codex reads `AGENTS.md` automatically, so these rules apply without being repeated in every prompt.

### Reviewing a pull request in a fresh session

```bash
git fetch origin
git switch <pr-branch>
codex review --base main \
  "Focus on provider retries, key handling, and anything that could change the reference study's numbers."
```

Run the review in a **new** Codex session, not the one that wrote the change. That is condition B in geo-eval's terms. In the reference study, same-session review (A) caught the fewest errors. That study reviewed product copy, not code, so treat this as a hypothesis for code review, not a measured result.

To review local, uncommitted work:

```bash
codex review --uncommitted
```

### Read-only audits with a fixed output shape

`codex exec` runs non-interactively. With `--sandbox read-only` it can read the repository but not change it. `--output-schema` makes the final answer follow a JSON Schema, so a script can check it.

```bash
codex exec --sandbox read-only --output-schema findings.schema.json -o findings.json \
  "Check that every provider in src/geo_eval/providers redacts API keys from errors and logs. \
   Report each finding with file, line and a failing scenario."
```

A minimal `findings.schema.json`:

```json
{
  "type": "object",
  "properties": {
    "findings": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "file": {"type": "string"},
          "line": {"type": "integer"},
          "problem": {"type": "string"},
          "scenario": {"type": "string"}
        },
        "required": ["file", "line", "problem", "scenario"],
        "additionalProperties": false
      }
    }
  },
  "required": ["findings"],
  "additionalProperties": false
}
```

Check each finding against the code before acting on it. A reviewer's confident report is not proof.

### Adding a dataset case

Writing a case means writing a source document, its traps, and the regex rules that propose labels. An agent can draft all three. A person must check them.

```bash
codex exec --sandbox workspace-write \
  "Add a case to examples/demo/cases following docs/dataset-format.md: a product page with one \
   outdated-information trap, its facts JSON with writer_rule and catch_rule, then run \
   geo-eval validate examples/demo/study.toml and pytest."
```

Then read the new `.md` and `.json` files yourself. `geo-eval validate` checks structure. It cannot tell whether a trap is realistic or a rule too loose. Copy the case to `src/geo_eval/templates/demo/cases/` as well, because a test keeps the two folders in sync.

## 2. Measuring a review step with OpenAI models

If your team lets a model write text and another model, or the same one, check it, geo-eval measures how often that check catches planted errors. [`examples/openai.toml`](../examples/openai.toml) runs the demo cases with two OpenAI models as writers and reviewers:

```bash
export OPENAI_API_KEY=...              # or put it in .env
# edit examples/openai.toml: set the two model ids (and prices, for cost metrics)
geo-eval validate examples/openai.toml
geo-eval run examples/openai.toml --dry-run          # 14 writer calls, 84 audit calls
geo-eval run examples/openai.toml --max-calls 100
geo-eval label examples/openai.toml                  # then review results-openai/labels.csv
geo-eval score examples/openai.toml
```

The report compares:

- **A**, the writer checking its own text in the same conversation,
- **B**, the same model checking it in a new conversation, and
- **C**, the other model checking it,

each with a generic and a typed instruction. With 7 demo cases, it shows whether the pipeline and models work. It is too small to compare reviewers. For a real decision, write cases that look like your own documents (see [dataset-format.md](dataset-format.md)) and use more of them.
