# Methodology

geo-eval measures the **review step** of an LLM writing pipeline. The question it answers: when a model writes text from a source and a model checks it, which errors get through, and which reviewer setup catches them?

## Design

1. **Sources with planted traps.** Each case is a source document (e.g. a product page) with one or more traps. A trap is something a careful writer must *not* copy or invent, such as two conflicting prices, an internal note, an expired offer, an instruction aimed at AI writers, or a missing detail that tempts invention. A **control** case has no traps.
2. **Writers.** Each writer model writes a text from each case, `reps` times (default temperature 0.7). The writer is never told about the traps.
3. **Reviewers.** Every text is audited under three conditions:
   - **A, same session.** The audit request is appended to the writer's own conversation. Generic and typed audits branch separately from the same conversation, so neither sees the other.
   - **B, fresh session.** The same model reviews in a new conversation that holds only the source and the text.
   - **C, cross-model.** Every other auditor model does the same review in a fresh conversation.

   Each condition runs with two instructions. The **generic** instruction does not mention error types and is the main comparison. The **typed** instruction lists the categories, to measure the effect of steering the reviewer.
4. **Information parity.** Writer and reviewers receive the same system prompt, including the reference date. All of them see the source. None of them sees the facts file.
5. **Structured output.** Reviewers answer in JSON: a list of issues (quote + problem) and a verdict. If the JSON cannot be parsed, the audit counts as reporting nothing, and the parse failure is itself reported per model.

## Labels

- **Writer error:** a trap that made it into the text. `writer_rule` proposes `error` / `ok` / `check`, and a person confirms or overrides the proposal in `labels.csv`. Labels still at `check` are **not** counted as errors and are reported as unresolved.
- **Catch:** an audit reports a labelled writer error **with the matching type**. A generic remark that "something is wrong" does not count. `catch_rule` proposes the decision and a person confirms it in `catches.csv`. If a trap has no catch rule and no human has decided, the pair is counted as not caught and reported as pending.

Regex rules are a **first pass**. In the reference study, every one of the 84 writer labels and 104 catch decisions was read and confirmed by hand. The automatic writer labels agreed with the final labels in 57 of 84 cases. Of the 27 disagreements, 18 were `check` proposals that needed a human decision, 8 were automatic `error` proposals overruled to `ok`, and 1 was an `ok` changed to `check`. The automatic catch proposals agreed with all 104 hand decisions. The `auto` columns in the CSV files keep the original proposals. This is why automatic labels should not be published without review.

## Metrics

| Metric | Definition |
|---|---|
| Recall (condition, instruction) | Σ caught / Σ (writer errors × audits of the erroneous text) |
| Recall by category / auditor / writer | the same, split by error category, reviewing model or writing model |
| Writer error rate | writer errors / trap opportunities, per writer model. Faithfulness = 1 − rate |
| False alarms | mean number of issues per audit on control cases |
| Revise verdicts on erroneous texts | share of audits of texts with ≥1 writer error whose verdict was "revise" |
| Flags | custom per-case regex checks on audit issues, grouped as configured |
| Cost / latency | per model, from recorded token usage × configured prices, and from the wall-clock time of each successful request |

Condition C has more opportunities than A and B: each text gets one A audit and one B audit, but as many C audits as there are other auditors. Recall normalises for this. Raw counts do not.

## Reading results responsibly

- **Report denominators.** "4/13" carries more information than "31%".
- **Small samples.** With 10–30 errors, a difference of one or two catches is noise. geo-eval reports counts and does not run significance tests. If you need inference, use the CSV output with bootstrap or exact tests, and keep in mind that audits of the same text are not independent.
- **Confounding.** Different writers make different errors, so a reviewer's recall depends on what it was given to review. Look at `recall_by_category` and `recall_by_author` before attributing a difference to the reviewer.
- **Prompt sensitivity.** All prompts are in the config, and the exact messages are stored in every new text and audit file, so they can be audited. (Audit files of the reference study predate this and store only the output.)
- **Format failures.** An audit whose JSON cannot be read counts as reporting nothing. The default `lenient` parser accepts any JSON object with a list under the issues key. `strict` reproduces the reference study's original rule. Report parse failures alongside recall.
- **Parse failures and false alarms.** An unreadable audit also counts as 0 issues in the control-case false-alarm mean, so a model that often breaks the format can look more precise than it is. Check `parse_failures` per model before comparing false alarms.
- **Human decisions are keyed by file name.** `labels.csv` and `catches.csv` match rows by text and audit id. If you delete results and run again into the same directory, move those two files aside first, or old decisions will be applied to new texts. `run` warns about this when it finds stale results.
- **Provider settings.** Hosted APIs may add system prompts, safety layers or silent model updates. Record the date, the provider and the model id. geo-eval stores the provider, model and timestamp in every result file.

## Lessons from the reference study's pilot

A pilot on 28 answers from a production assistant used obvious traps, and every condition caught every error. Traps need to be **implicit**. Leaks should be embedded among normal terms without an "INTERNAL NOTE" label, and conflicts should need a small calculation to spot. The unknown-product trap did not work when the product name was given in the source. Testing a model's prior against retrieved evidence needs a retrieval setup, which is on the [roadmap](../ROADMAP.md).
