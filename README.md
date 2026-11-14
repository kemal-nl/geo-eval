# geo-eval: who catches a model's mistakes?

A small experiment on **self-review blind spots** in LLM-written customer copy.

Three models write Turkish product descriptions for a fictional telecom operator ("Kuzeyhat") from product cards that contain planted traps:
- conflicting prices
- leaked internal notes
- stale campaigns
- missing details
- product names newer than the models' training data

Each text is then audited in three ways:
- **A:** the writer in the same conversation
- **B:** the same model in a fresh session
- **C:** a different model

Each audit is run with a generic instruction and with a typed instruction.

**Report:** [`report/report.md`](report/report.md)

## Headline results (13 writer errors, 384 audits)

| Condition | Generic | Typed |
|---|---|---|
| A, same session | 4/13 (31%) | 7/13 (54%) |
| B, fresh session | 7/13 (54%) | 8/13 (62%) |
| C, other model | 15/26 (58%) | 19/26 (73%) |

- **Same-session review is the weakest.** Listing the error types helps in every condition.
- **Internal-note leaks are a shared blind spot.** No reviewer condition catches more than 40% of them.
- **Cross-model review is not uniformly better.** Its advantage comes mostly from price errors, as the split by writer in the report shows.
- **One reviewer enforced a harmful internal instruction.** In 7 of 16 audits it told the writer to remove an auto-renewal disclosure.

Sample sizes are small; see the Limitations section of the report.

## Layout

```
data/cards/     product cards the models see (synthetic, fictional brand)
data/facts/     ground truth + trap list (never shown to models)
prompts/        all prompts, verbatim
src/            run_experiment.py (generation + audits), autocheck.py (first-pass labels),
                score_audits.py (scoring), figures.py (charts), smoke_test.py
results/texts/  48 generated texts       results/audits/  384 raw audits
results/labels_proposed.csv   writer-error labels (hand-confirmed: `kemal` column)
results/catches_review.csv    audit x error catch decisions (hand-confirmed: `kemal` column)
results/summary.json, results/figures/
```

## Reproduce

The code uses the Python standard library only. Models are accessed through the Venice API, which is OpenAI-compatible.

```bash
cp .env.example .env            # add your key
python3 src/run_experiment.py write
python3 src/run_experiment.py audit
python3 src/score_audits.py
python3 src/figures.py
```

The full run cost about 3.85 USD. Model outputs vary between runs, so a rerun will not reproduce the exact texts. The texts and audits used in the report are included in `results/`.

## Data and disclosure

- **Data:** All product cards, prices and internal notes are invented. No real company data is used.
- **Authorship:** The study design, hand labels and interpretation are the author's. The code was written with Claude Code and reviewed by the author.

Kemal Balcioglu, November 2026
