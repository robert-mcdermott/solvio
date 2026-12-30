# How often did Solvio get the evidence right?

These tests ran in December 2026, with the prompts and models of that time. Results with the current version can differ.

**Ergo matched 32 of 60 reference answers (53.3%)**, the lowest count in this run. Haiku matched 33 and Opus matched 40. The eight-answer gap between Ergo and Opus came entirely from PubMedQA. Both matched 18 of 24 SciFact claims. When we also required the selected passages to cover the annotated evidence, Ergo scored 14/24 and Opus scored 15/24.

## Single-paper questions

Each model saw the same 36 PubMedQA questions and 24 SciFact claims. Solvio asked it to select result passages from one supplied abstract excerpt and then write a short answer. If selection failed, the writer still had the original excerpt. The table uses the most recent saved extraction run for each model.

| Model | Protocol | Answer match | PubMedQA | SciFact | Valid | Rationale | Both |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Opus 5.5 | Revised | 40/60 (66.7%) | 22/36 | 18/24 | 60/60 | 20/24 | 15/24 |
| GLM 5.4 | Initial | 39/60 (65.0%) | 21/36 | 18/24 | 56/60 | 15/24 | 10/24 |
| Kimi K3.1 Pro | Initial | 38/60 (63.3%) | 19/36 | 19/24 | 40/60 | 11/24 | 10/24 |
| Sonnet 5.5 | Revised | 38/60 (63.3%) | 20/36 | 18/24 | 60/60 | 19/24 | 15/24 |
| Haiku 5.5 | Revised | 33/60 (55.0%) | 15/36 | 18/24 | 60/60 | 19/24 | 14/24 |
| Ergo | Revised | 32/60 (53.3%) | 14/36 | 18/24 | 55/60 | 18/24 | 14/24 |

**Answer match** counts agreement with the reference label. Interrupted answers count as misses. **Valid** counts structurally valid passage selections bound to the supplied source, including explicit empty selections. **Rationale** requires coverage of every sentence of at least one annotated SciFact explanation. **Both** requires that coverage and a correct answer on the same claim. Extra sentences are allowed.

The [extraction instructions changed between runs](investigation-evaluation.md#revised-extraction-and-interpretation). Under the initial protocol Haiku matched 35/60 labels and met both criteria on 9/24 claims. Sonnet matched 37/60 and met both on 12/24. The table shows their revised results. A difference of a few cases on a single run gives little basis for ranking models. The scores measure neither search quality nor the accuracy of entire research reports.

## Where Ergo fits

Ergo answered Maybe on 18 of the 24 PubMedQA questions with a definite reference answer. That accounts for 18 of its 22 PubMedQA misses. On SciFact, three of its six misses were outright reversals, all on claims the reference marked as supported. The other three were Maybe. Across both datasets, 55 selections passed validation and 53 contained at least one result passage.

| Model | PubMedQA | Yes matched | No matched | Maybe matched | Answered Maybe on a Yes or No |
| --- | ---: | ---: | ---: | ---: | ---: |
| Opus 5.5 | 22/36 (61.1%) | 5/12 | 10/12 | 7/12 | 9/24 |
| GLM 5.4 | 21/36 (58.3%) | 3/12 | 8/12 | 10/12 | 13/24 |
| Kimi K3.1 Pro | 19/36 (52.8%) | 2/12 | 10/12 | 7/12 | 12/24 |
| Sonnet 5.5 | 20/36 (55.6%) | 2/12 | 8/12 | 10/12 | 14/24 |
| Haiku 5.5 | 15/36 (41.7%) | 1/12 | 5/12 | 9/12 | 18/24 |
| Ergo | 14/36 (38.9%) | 2/12 | 4/12 | 8/12 | 18/24 |

The last column counts errors across the 24 PubMedQA questions whose reference was Yes or No. It helps distinguish a tendency to hedge from a direct reversal of the reference answer.

### Routes and replay

Ergo, GLM and Kimi used Ollama cloud at default effort. We first tried `amazon-ergo` through an OpenAI-compatible gateway. It completed 16 cases before the gateway failed to start more agents. We excluded that partial run and used a fresh `ergo:cloud` run for all 60 cases. Haiku and Sonnet used the configured Anthropic API route with high effort for writing and default effort for selection. Opus used an OpenAI-compatible cloud gateway at medium effort for both. Four interrupted Opus responses counted as misses, including one with a correct opening label. Every other run had 60 parseable answers. Upstream billing and model identity were not independently audited.

Replay the [paired records](../benchmarks/evidence_first_scores.json), [Opus predictions](../benchmarks/opus_extraction_scores.json) and [Ergo predictions](../benchmarks/ergo_extraction_scores.json) with `uv run -m benchmarks.model_comparison` after [preparing the public data cache](investigation-evaluation.md#reproduce-the-comparison). Only the passage selection and synthesis arm was run for Opus and Ergo.

### Follow-up on uncertain answers

A [separate test of revised conclusion guidance](investigation-evaluation.md#distinguishing-study-findings-from-broader-uncertainty) reused the same selections. Ergo matched 36/60 labels, up from 32/60. It still covered the annotated rationale with a correct answer on 14/24 SciFact claims. On 24 additional PubMedQA questions, the revised investigation writer matched 17 labels versus 15 previously. A separate research chat variant regressed on its own confirmation set and was withheld. The six-model table preserves the original runs because only Ergo received this follow-up.

### Earlier Ergo results

Ergo matched 40/72 labels (55.6%) on four earlier PubMedQA blocks with different prompts and no overlapping question IDs. It matched 11/24 Yes, 10/24 No and 19/24 Maybe labels. Of 27 misses on definite labels, 26 were Maybe and one was unparsed.

We counted the first draft per question from the [development and held-out blocks](../benchmarks/conclusion_scores.json) and [fresh and confirmation blocks](../benchmarks/blind_scores.json), with 9, 9, 12 and 10 matches out of 18 respectively. Substituting a repeat with longer instructions would give 37/72. The 10/18 confirmation result below is already included in 40/72.

## Separate 18-question confirmation set

These [PubMedQA questions](investigation-evaluation.md#blind-second-reading) used a different protocol. A fresh reading of each excerpt ran without the draft. The last column counts cases in which both answers gave the same incorrect label. Four Flash readings lacked a usable result.

| Model and writing effort | Answer match | Usable second reading | Errors flagged by disagreement | Same error twice |
| --- | ---: | ---: | ---: | ---: |
| Ergo default | 10/18 (55.6%) | 18/18 | 2 of 8 | 6 |
| GLM 5.3 Flash default | 11/18 (61.1%) | 14/18 | 2 of 7 | 4 |
| GLM 5.3 Flash off | 7/18 (38.9%) | 14/18 | 4 of 11 | 5 |

## Reviewing a two-study comparison

We used Solvio’s whole-answer prompt and response validator with the same two retained public abstracts. Each model reviewed three variants independently via the OpenAI-compatible gateway at medium effort. One variant omitted the second trial, another restored the original estimates and opening comparison, and a third changed a single point estimate from 1.22 to 1.32. The check saw no expected grades. Each cell below describes **one** response.

| Model | Flagged omitted study | Flagged changed estimate | Accepted restored estimates | Other concerns on restoration |
| --- | --- | --- | --- | --- |
| Haiku 5.5 | Yes | Yes | Yes | Comparison |
| Sonnet 5.5 | Yes | Yes | Yes | Comparison |
| Opus 5.5 | Yes | Yes | Yes | Comparison and two reported omissions despite a coverage pass |

These nine calls tested reviewer behavior on a controlled example. A correct estimate alone cannot establish that a comparison is complete. In a separate replay of the original, broader search, we deliberately removed one study result. Solvio recovered the passage and Kimi supported both individual claims. Kimi still questioned the comparison, so Solvio withheld the revision. The broader comparison still needs work.

We then tested a narrower question asking only for both estimates and their confidence intervals. We supplied the two retained abstracts, a previously supported statement and the saved passage selections, with the other result deliberately missing. Solvio restored the missing passage directly. All three gateway reviewers supported both individual statements. After a separate whole-answer check, Solvio applied the revision with Haiku and Opus and withheld it with Sonnet. These were six additional calls at medium effort. This exercise isolated the revision step using a known omission. It did not test fresh retrieval or how often the agent discovers omissions unaided.

### Rechecking the comparison against original passages

In a follow-up exercise, we retained one supported statement and deliberately omitted the second estimate from the two-paper comparison. The three Claude 5.5 models used the same OpenAI-compatible cloud gateway at medium effort. Each checked the restored claims, then saw the complete comparison in a fresh request and had to locate both estimates and confidence bounds in the sources. They did not see the previous passage selections. All three matched both result passages in each version.

| Reviewer | Ratios and uncertainty alone | With study design excerpts |
| --- | --- | --- |
| Haiku 5.5 | Withheld | Withheld |
| Sonnet 5.5 | Withheld | Applied |
| Opus 5.5 | Applied | Applied |

Each cell represents one attempt on a familiar question. The reviewers flagged the comparison in the withheld cases. These outcomes measure agreement with a proposed revision. There was no independent expert label, and the difference between runs cannot be attributed to the extra context alone.

We also replayed three saved second-round answers with their wider public evidence. Sonnet accepted a rebuilt comparison in the glucose case with coverage still uncertain and an unresolved correction warning. In the other two cases, initial revision attempts failed before verification. After changes to handling inequalities and scope, the kidney and prevention revisions reached whole-answer review. Opus and Haiku respectively still flagged gaps and the original answers stayed visible. These tests reused saved studies and earlier selections. They do not measure fresh search performance.

## Full investigations

In the latest [two three-study replays](investigation-evaluation.md#checking-complete-investigations), Ergo retrieved and cited 6/6 target papers, represented 4/6 in accepted findings and included 2/6 requested intervals in supported statements in the requested rounds. **Neither investigation passed every check.** These are results for the combined search, synthesis and review system. The other writers were not tested on those same investigations. Independent expert review remains open.

[Revised claim verification](investigation-evaluation.md#revised-claim-verification) compares Haiku 5.5 and Sonnet 5.5 on ten short synthetic drafts. Both selected the expected passages for 12 of 12 claims. This separate test measures review of provided text. It does not count toward accuracy on the 60 research questions.
