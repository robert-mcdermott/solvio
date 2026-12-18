# How often did Solvio get the evidence right?

The most useful distinction in these tests is whether the model both answered correctly and selected the evidence needed to support its answer. On 24 SciFact claims, the best observed result on that combined measure was **15 of 24**. A model can produce a valid passage selection and still miss the key finding.

## Single-paper questions

The same 60 cases supplied one abstract excerpt per question. The model selected passages and wrote a short answer. A failed selection left the original excerpt available. **Answer match** counts agreement with the reference direction, including Maybe for PubMedQA. Interrupted answers count as misses. **Valid** counts structurally valid selections bound to the supplied source, including an explicit empty selection. **Rationale** means the chosen text covered all sentences of at least one annotated SciFact explanation. **Both** requires that coverage and a matching answer on the same claim.

| Model | Protocol | Answer match | PubMedQA | SciFact | Valid | Rationale | Both |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GLM 5.4 | Initial | 39/60 (65.0%) | 21/36 | 18/24 | 56/60 | 15/24 | 10/24 |
| Kimi K3.1 Pro | Initial | 38/60 (63.3%) | 19/36 | 19/24 | 40/60 | 11/24 | 10/24 |
| Haiku 5.5 | Initial | 35/60 (58.3%) | 16/36 | 19/24 | 46/60 | 11/24 | 9/24 |
| Sonnet 5.5 | Initial | 37/60 (61.7%) | 19/36 | 18/24 | 60/60 | 17/24 | 12/24 |
| Haiku 5.5 | Revised | 33/60 (55.0%) | 15/36 | 18/24 | 60/60 | 19/24 | 14/24 |
| Sonnet 5.5 | Revised | 38/60 (63.3%) | 20/36 | 18/24 | 60/60 | 19/24 | 15/24 |
| Opus 5.5 | Revised | 40/60 (66.7%) | 22/36 | 18/24 | 60/60 | 20/24 | 15/24 |

GLM and Kimi used Ollama cloud at default effort. Haiku and Sonnet used the configured Anthropic API route with high effort for writing and default effort for selection. Opus used an OpenAI-compatible cloud gateway at medium effort for both. Four Opus responses were interrupted, including one with a correct opening label. The stricter count is 40 instead of 41. The other rows had 60 parseable answers. These are route records. Upstream billing and model identity were not independently audited.

The [protocol changed](investigation-evaluation.md#revised-extraction-and-interpretation) between runs. Differences of one or two cases do not justify ranking providers. The labels do not score explanation quality, search recall or the reliability of multi-study conclusions. Replay the [paired records](../benchmarks/evidence_first_scores.json) and [Opus selections and labels](../benchmarks/opus_extraction_scores.json) with `uv run -m benchmarks.model_comparison` after [preparing the public data cache](investigation-evaluation.md#reproduce-the-comparison).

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

## Full investigations

In the latest [two three-study replays](investigation-evaluation.md#checking-complete-investigations), Ergo retrieved and cited 6/6 target papers, represented 4/6 in accepted findings and included 2/6 requested intervals in supported statements in the requested rounds. **Neither investigation passed every check.** These are results for the combined search, synthesis and review system. The other writers were not tested on those same investigations. Independent expert review remains open.
