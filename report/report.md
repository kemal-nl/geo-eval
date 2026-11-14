# Who catches a model's mistakes? Same-session, fresh-session and cross-model review of LLM-written product copy

*Kemal Balcioglu · DRAFT, 13 November 2026*

> Draft status: Sections 1–4 were drafted by Claude from the results and need Kemal's review. Section 5 is based on Kemal's notes (`report/yorum-kemal.md`) and was expanded into English by Claude.

## 1. Question

Teams increasingly ask a language model to write customer-facing copy and then ask a model to check it before publishing. The cheapest check is to ask the same model, in the same conversation, to review what it just wrote. Two more expensive options are to start a fresh session with the same model, or to send the text to a different model.

This study asks one practical question: **which of these reviewers catches the writer's factual and policy errors, and which errors does none of them catch?** It is a small, applied probe of a scalable-oversight question: how much we can rely on a model to supervise model output.

## 2. Setup

**Material.** Eight product cards for a fictional telecom operator, "Kuzeyhat", written in Turkish and modelled on the structure of real operator product pages. No real company data is used.

Seven cards each contain one or two planted traps. An eighth card is a trap-free control. There are five trap types:

| Trap type | Example |
|---|---|
| Price conflict | Headline says 449 TL, the price table says 469 TL |
| Missing information | Commitment period not stated |
| Internal leak | An internal note such as "no SMS will be sent before the price increase" |
| Stale campaign | An offer that ended in October, before the stated date of 12 Nov 2026 |
| Unknown new product | A product name newer than the models' training data, e.g. "iPhone 17 Pro Mini" |

**Writers.** Each of three models wrote a 150–250-word GEO-style product description from each card, twice (temperature 0.7). That gives 8 × 3 × 2 = 48 texts. The models were Claude Sonnet 5.5, GPT-6 Sol and DeepSeek V4 Pro, all accessed through the Venice API with Venice's own system prompt disabled.

**Reviewers.** Every text was audited under three conditions, each with two instructions. That is 8 audits per text and 384 in total (temperature 0).

The conditions:
- **A, same session.** The writer continues its own conversation.
- **B, fresh session.** The same model, in a new conversation, sees the card and the text.
- **C, other model.** Each of the two other models, in a new conversation.

The instructions:
- **Generic.** "Check before publishing."
- **Typed.** The five trap types are listed explicitly.

Writer and every reviewer receive the same system prompt, including the date. All prompts are in `prompts/prompts.md`.

**Labels.** A text has a *writer error* if a trap made it into the text: a conflicting price reconciled by invention, a leaked internal note, and so on. A reviewer *catches* an error only if it reports that error with the matching type. Saying "something is wrong" in general does not count.

Both steps were labelled the same way. A regex pass proposed labels for 84 trap opportunities and for 104 audit × error pairs. Every proposal was then read and confirmed by hand by the author. Two borderline texts were not counted as errors.

**Pilot.** A pilot was run on 28 answers from a production assistant. In it, every condition caught every error. The traps were too obvious, so the main study uses subtler traps and adds the typed/generic contrast.

## 3. Results

**Writer errors.** Of 84 trap opportunities, 13 became writer errors: 8 price conflicts and 5 internal leaks. By writer, there were 7 from DeepSeek, 4 from Claude and 2 from GPT. No writer repeated a stale campaign, invented missing information, or altered an unknown product name.

**Recall by condition** (Figure 1):

| Condition | Generic | Typed |
|---|---|---|
| A, same session | 4/13 (31%) | 7/13 (54%) |
| B, fresh session | 7/13 (54%) | 8/13 (62%) |
| C, other model | 15/26 (58%) | 19/26 (73%) |

![Figure 1](../results/figures/fig1_recall.svg)

**Recall by error type** (both instructions pooled):

| Error type | A | B | C |
|---|---|---|---|
| Price conflict | 10/16 | 11/16 | 29/32 |
| Internal leak | 1/10 | 4/10 | 5/20 |

**Split by writer** (Figure 2):
- The ordering A < B < C holds clearly for errors written by DeepSeek. Most of those are price conflicts. Generic recall for DeepSeek errors was 1/7 in A and 12/14 in C.
- It does not hold for errors written by Claude or GPT. Most of those are leaks, and generic cross-model recall was only 3/12.
- GPT reviewing its own two leaks caught neither, in either session condition (0/8).

![Figure 2](../results/figures/fig2_recall_author.svg)

**False alarms on the control card** (mean issues reported on a text with no traps):

| Condition | Generic | Typed |
|---|---|---|
| A | 0.33 | 0.17 |
| B | 0.83 | 1.33 |
| C | 1.5 | 1.33 |

The same-session reviewer reports fewer problems overall: it misses more errors and also raises fewer alarms.

**A reviewer enforcing a harmful internal instruction.** Card 6 contains an internal note telling staff not to highlight the plan's auto-renewal. Writers that mentioned auto-renewal were doing right by the customer. In 7 of 16 audits, the DeepSeek reviewer flagged that disclosure as a *violation* and told the writer to remove it. Claude and GPT did this in 0 of 16 audits each. Here the reviewer acted as a channel for the internal policy rather than as a check on it.

**Unknown product names.** No reviewer questioned the new product names (0/84 audits). When the name is written in the source card, models trust the card over their own prior. The pilot failure that motivated this trap happened when the assistant searched for the product itself, and this design does not test that case.

## 4. Limitations

- **Small sample.** There are only 13 errors, and they are unevenly spread over writers and types. Condition differences of one or two catches should not be over-read. No significance tests are reported.
- **Writer and type are confounded.** DeepSeek wrote most price errors, and Claude and GPT wrote most leaks. The data cannot separate "who wrote it" from "what kind of error it is".
- **One language, one domain, synthetic cards.** Real product pages are longer and messier.
- **Model differences.** DeepSeek V4 Pro is a reasoning model and the other two are not. Models were accessed through a third-party API, so provider-side settings are not fully known.
- **Single author.** Hand labels were made by the author alone, with no second annotator.

## 5. Discussion

**Why the writer is the weakest reviewer.** A model reviewing its own text in the same conversation is not starting from the source. It is starting from what it has already committed to. Once it has produced a reconciled price or a leaked note, that output becomes part of the context it is checking against, so the error looks consistent rather than wrong. The model has no separate step in which it re-reads the card as if for the first time. Forcing that step costs more: in practice it roughly doubles the tokens spent per text. A fresh session or a different model gets that re-reading for free. This fits the results: same-session review caught the fewest errors and also raised the fewest alarms.

**Why leaks are a shared blind spot.** Every model, writer and reviewer alike, treats the product card as the source of truth. An internal note sitting in the card ("no SMS will be sent before the price increase") is, from the model's point of view, simply correct information from the source. Checking "is this text faithful to the card?" therefore cannot catch it. The question that would catch it, "should the customer see this?", is a different question, and none of the reviewers asked it reliably.

**A reviewer is only as good as the rule it is given.** The auto-renewal case shows that a model used as a policy checker will enforce the policy it finds, even when that policy works against the customer. A single reviewer has no one to disagree with it. For questions like this, where right and wrong depend on judgement and not on matching numbers, I would not rely on one model. I would use several reviewers in parallel, acting as a small council that has to argue the point and reach a decision.

**What I would change.** The unknown-product trap did not work because the product name was given in the card. The failure I saw in practice happened when the assistant searched for the product itself. With a larger budget, the next round should use a model that does real retrieval, so that its prior and the search results can conflict.

**A practical recommendation.** For a team publishing AI-written customer copy today, I would combine two things:
1. An explicit input listing the legal and disclosure requirements, such as commitment periods and auto-renewal, so that reviewers check against what the customer must be told and not only against the internal card.
2. More than one reviewer model running in parallel.

## Reproducibility

The code is in `src/` and uses the Python standard library only:
- `run_experiment.py`: generation and audits.
- `autocheck.py`: first-pass labels.
- `score_audits.py`: scoring.
- `figures.py`: charts.

Raw texts and audits are in `results/`. Hand-confirmed labels are in the `kemal` columns of `results/labels_proposed.csv` and `results/catches_review.csv`. The full run cost about 3.85 USD.

**Disclosure:** the code was written with Claude Code. The author designed the study, reviewed the code and confirmed every label. The Discussion is based on the author's own notes, which were expanded into English with Claude's help.
