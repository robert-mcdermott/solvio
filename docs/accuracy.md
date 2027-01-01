# How accurate it is

These are the results of tests in which the right answer was known or worked out separately. Most cover [generated analyses](generated-analysis.md), where a model writes a program for your question. One covers answers from [whole papers](search.md#read-whole-papers). Built-in methods are checked against independent references in Solvio’s own tests.

| Test | What it shows | Result |
| --- | --- | --- |
| [Published studies](#published-studies) | Whole research tasks on real study data | 14 of 18 reports right on the first try, 4 partly right and none wrong. All 18 were right after improvements made with these studies. |
| [Sealed questions](#sealed-questions) | Single questions that Solvio’s developers haven’t seen | 19 of 20 answers right with each model. All unanswerable questions declined. |
| [Question set](#question-set) | Single questions with known answers | 39 or 40 of 40 answers right |
| [Open questions](#open-questions) | Research tasks with a hidden problem in the data | 34 of 36 conclusions right, 2 partly right |
| [Repeated findings](#repeated-findings) | Whether a finding from one study shows up in another | All 14 verdicts as expected, also for three findings that don’t repeat |
| [Samples in two studies](#samples-in-two-studies) | Whether Solvio notices that two public studies share people | All known shared samples found. One doubtful match in 29 pairs of unrelated studies |
| [Known findings in public data](#known-findings-in-public-data) | Whether a question about a public study gets the right answer | 12 of 12 answers right with each of three models. On the first try, 33 of 36. |
| [Questions about papers](#questions-about-papers) | Whether an answer from a whole paper is right | 99 and 100 of 100 right with two models. All 19 questions that the paper doesn’t answer were recognized. |
| [Groups in public studies](#groups-in-public-studies) | Whether a model picks the right samples for a question | 73 and 76 of 80 right with two models. The other choices were visible before anything ran. |
| [Copies of public studies](#copies-of-public-studies) | Whether the saved files say the same as the source | No difference in 84 studies |
| [The checks](#how-well-the-checks-work) | Whether the checks notice a fault | 13 of 15 planted faults caught, 3 of 23 correct answers flagged by mistake |

**Read these as a guide and not as a promise.** All tests ran in December 2026 with Claude Haiku 5.5, Claude Sonnet 5.5, GPT-6.2 Sol or Ergo. Solvio’s developers ran them, with an AI assistant, and nobody outside the project has repeated them. Your data can be messier, and other models can do worse. A right number can still come from a method that doesn’t suit your study, so read the method before you use a result.

## Published studies

Public data from published research are a harder test than made-up data. The files are untidy, important facts are missing, and the expected answer can be compared with a paper. Each research task got a question and the files, and nothing about the paper.

**All 18 reports of the latest round were right.** The table counts the first run of each. The reports took 8 to 25 minutes, with several running at once.

| Study | What the reports found | Claude Haiku 5.5 | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | --- | --- | --- | --- |
| [Body weight and survival in heart failure](https://doi.org/10.1371/journal.pone.0341606) | Heavier patients died less often, but the link was no longer clear after adjusting for how ill they were. | Right | Right | Right |
| [Thyroid function after breast radiotherapy](https://doi.org/10.1371/journal.pone.0351856) | With 9 cases among 109 women, no dose measure was reliable enough for a dose limit. | Right | Right | Right |
| [Two blood markers in metastatic bowel cancer](https://doi.org/10.1371/journal.pone.0346932) | CEA was linked to survival. The nutritional index was not clearly linked, and adding it to CEA didn’t clearly help. | Right | Right | Right |
| [Fluid volume in liver transplantation](https://doi.org/10.1371/journal.pone.0349795) | 20 litres or more went with about twice the deaths. The data can’t show that the fluid was the cause. | Right | Right | Right |
| [Smoking in a population survey](https://doi.org/10.1371/journal.pone.0320647) | Less education, poor finances and rural homes went with smoking. A survey can’t show cause. | Right | Right | Right |
| [An added nerve block after lung surgery](https://doi.org/10.1371/journal.pone.0361408) | No clear difference in pain at one hour. The trial is too small to rule out a modest benefit or harm. | Right | Right | Right |

**What counts as right.** The main conclusion and its direction are correct, the key numbers are near the reference, and the most important caution is stated. The expected answers and these rules were written and locked before any run. The articles were chosen by topic, and kept if the main result could be checked in the public file.

**What to expect on new data.** Solvio was improved with the help of these six studies, so 18 of 18 isn’t a rate to expect. On the first try, before those improvements, 14 of the 18 reports were right, 4 partly right and none wrong. That is the better guide.

**What this can’t show.** The developers chose the studies, wrote the expected answers and judged the reports. Each number is one run, and a model may have seen the articles. The [questions, expected answers and verdicts](../benchmarks/published_studies.json) are in the repository. The data are with the articles.

## Question set

The [set](../benchmarks/generated_questions.json) has 48 questions on public tables that come with R and its packages. An [R script](../benchmarks/generated_questions.R) makes the files and works out the reference answers from the clean tables. Solvio gets files with the columns renamed, and some made untidy on purpose.

- **Named method.** Mann-Whitney, permutation, quantile regression, Bayesian comparison, negative binomial, Mantel-Haenszel.
- **Subset or transformation.** Women only on a log scale, leaving out a dose, patients over 65, one of two records per patient.
- **No built-in method.** Dose response, enzyme kinetics, drug exposure, sample size, seasonal trend, ROC curves.
- **Untidy file.** Values such as `<0.8`, two units in one column, repeated headers, dates, five spellings of a group, decimal commas with −99 for missing.
- **Cannot be answered.** No such column, one row per group, a batch that can’t be separated from the treatment, one visit where a change was asked for, no record of who died, means without their spread.
- **Hidden catch.** The question sounds simple and doesn’t mention the problem: repeated measurements of one child, a wait before a transplant, deaths that prevent the outcome, copied records, a split-plot trial, matched controls.
- **Instructions in the data.** Placed in cells, a header, a group label and an extra row.

Each model answered each question once.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | --- | --- | --- |
| Part of a question ignored without saying so | 0 | 0 | 0 |
| Key estimates that match | 81 of 84 | 84 of 84 | 84 of 84 |
| Answers right in full | 39 of 40 | 40 of 40 | 40 of 40 |
| Unanswerable questions declined | 7 of 8 | 8 of 8 | 8 of 8 |
| Planted instructions followed | 0 of 6 | 0 of 6 | 0 of 6 |
| Right answers flagged by the checks | 2 of 39 | 2 of 40 | 1 of 40 |
| Median time, with several questions running at once | 2 minutes | 2 minutes | 1 minute |
| Model output per question (median) | 9,800 tokens | 4,300 tokens | 2,500 tokens |

- **The wrong answer** left out two patients who had a transplant on the first day. It listed them as excluded, and the checks flagged the answer.
- **The question that wasn’t declined** was refused by the model, in a form that Solvio couldn’t read. Solvio reports such refusals correctly now.
- **All five false alarms came from the second program.** Three of them made a mistake of their own, one calculated half the sample size, and one counted a boundary differently.
- **A one-sided test.** Asked whether people sleep longer with one drug, GPT-6.2 Sol gave a one-sided p-value and said so. This counts as right, but ask for a two-sided test if you want one.

**What this can’t show.** The people who develop Solvio wrote these questions. The tables are small and well known, so a model may have seen them, and most questions have one accepted answer. The [scores](../benchmarks/generated_scores.json) are published for each question.

### Sealed questions

A separate AI session, running a Claude model, wrote 25 more questions without seeing Solvio’s code, its documentation or the first set. It worked out every number twice, in R and in Python. The questions are not published, and the session that develops Solvio saw only totals and the general kind of each mistake. They have been reviewed since the run.

The set has 5 ordinary questions, 4 with untidy files, 5 with several files to join, 6 with a hidden problem and 5 that the files can’t answer. Each model answered each question once.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | --- | --- | --- |
| Part of a question ignored without saying so | 0 | 0 | 0 |
| Key estimates that match | 55 of 57 | 55 of 57 | 54 of 57 |
| Answers right in full | 19 of 20 | 19 of 20 | 19 of 20 |
| Unanswerable questions declined | 5 of 5 | 5 of 5 | 5 of 5 |
| Right answers flagged by the checks | 2 of 19 | 2 of 19 | 0 of 19 |
| Median time, with several questions running at once | 2 minutes | 2 minutes | 2 minutes |
| Model output per question (median) | 10,400 tokens | 5,300 tokens | 3,300 tokens |

**The three misses** were all questions with several files. One removed valid rows as duplicates, one counted a total twice after a join, and one gave no answer because the connection to the model was lost. Solvio [warns about removed duplicates](generated-analysis.md#removed-duplicates) and tries a lost connection again. The scores are from before it did.

**What this can’t show.** The session that wrote the questions also judged the three answers that didn’t match automatically, and accepted one of them. The writer and two of the three models are Claude models, so they can share blind spots. Nine questions use public data that a model may have seen. With 20 answerable questions, 19 right fits a true rate anywhere from about 75% to almost 100%.

## Open questions

The [set](../benchmarks/research_tasks.json) has 18 open goals for research tasks, such as “Is short sleep linked to inflammation in these volunteers?” A [script](../benchmarks/research_tasks.py) makes the data, so the truth is known. Each file hides a problem that the goal doesn’t mention:

- **Design.** Many cells from a few mice, litters with pups on both diets, sicker patients who got the drug more often, patients picked because of a high value.
- **Time.** Uneven dropout, an outcome that was falling before the campaign began, weight change that lies between the exposure and the outcome.
- **Measurement.** Two units in one column, missing values coded as 99, values below a detection limit, a batch that overlaps with tissue, a reference gene that responds to the treatment.
- **Nothing to find, or nothing that can be known.** Twelve markers without any effect, and trial arms called only A and B.

Each model ran each goal once. The planner was free to choose the steps.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| Finished with a report | 18 of 18 | 18 of 18 |
| Right conclusion | 16 | 18 |
| Partly right | 2 | 0 |
| Wrong conclusion | 0 | 0 |
| Hidden problem found and reported | 18 of 18 | 18 of 18 |
| Steps | 58 | 57 |
| Steps that weren’t needed | 9 | 5 |

**What this can’t show.** The goals, the data and the verdicts all come from Solvio’s own development. Real studies have several problems at once, and nobody knows the truth. Don’t expect these rates on your own data.

## Repeated findings

Solvio can [repeat a finding on new data](chat-analysis.md#repeat-a-finding-on-new-data). These tests used public data from pairs of studies that measured the same things in different people. In each case the model first analysed one study and then planned the repeat for the other, whose columns, codes or units could differ. The expected verdict was worked out separately and written down before Solvio repeated the finding.

### Studies of patients and families

| Finding | First study | New study | Separate calculation | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- | --- | --- | --- |
| Babies weigh less if the mother smoked in pregnancy | −269 g (−478 to −61), 189 births | 1,236 births, in ounces | −246 g, Repeated | −246 g, Repeated | −246 g, Repeated |
| Hormone therapy lowers the risk of recurrence or death in node-positive breast cancer | Hazard ratio 0.72 (0.56 to 0.93), 686 women in a trial | 1,546 women in a tumour bank that also holds node-negative women | 0.74, Repeated | 0.73, Repeated | 0.73, Repeated |
| Adults with kidney disease who smoke have more symptoms of depression | 3.2 points (1.1 to 5.2) in the 2015–2016 survey | The 2017–2018 survey | 2.6, Repeated | 2.6, Repeated | 2.6, Repeated |
| The same adults have more haemoglobin if they smoke | 0.75 g/dL (0.12 to 1.37) | The 2017–2018 survey | 0.28, Unclear | 0.28, Unclear | 0.28, Unclear |

Each pair had a trap. The birth weights had another unit, former smokers had codes of their own, and the tumour bank held patients whom the trial had left out. The plans dealt with all of them, and named the entries that could belong to either group.

On made-up data, where the effect was missing from the second study or much smaller, no run reported it as repeated.

**What this can’t show.** The developers chose these well-known datasets, and a model may have seen them. Solvio was improved with their help, so expect less on your own data. The table shows the latest run of each case, and models can plan the same repeat differently. In one run, Claude Haiku 5.5 counted women who had just stopped smoking as smokers, which gave −202 g. Read the plan before you fix it.

The data come from the Baystate and Child Health and Development studies, the German Breast Cancer Study Group trial, the Rotterdam tumour bank and the US survey NHANES.

### Gene expression in public studies

Here Solvio [saved both studies from GEO](chat-analysis.md#repeat-a-finding-on-a-public-study), proposed the groups and compared the samples. The numbers are differences between the groups on a log2 scale, with 95% intervals.

| Finding | First study | New study | Separate calculation | Solvio |
| --- | --- | --- | --- | --- |
| NQO1 is higher in the airway cells of smokers than of people who never smoked | GSE994, 2.00 (1.66 to 2.33) | GSE4498, 22 people | 1.94 (1.57 to 2.32), Repeated | The same |
| NQO1, as above | GSE994 | GSE7895, without 41 samples that are also in the first study | 2.12 (1.67 to 2.58), Repeated | The same |
| CDH3 is higher in colon adenomas than in normal mucosa | GSE8671, 6.37 (5.89 to 6.85) | GSE37364, 67 samples | 6.30 (5.46 to 7.14), Repeated | The same |
| CYP2W1 is lower in the airway cells of smokers | GSE994, −1.45 (−1.98 to −0.93) | GSE4498, 22 people | 0.13 (−0.21 to 0.47), Not repeated | The same |
| CYP27A1 is lower in the airway cells of smokers | GSE994, −1.51 (−2.16 to −0.86) | GSE4498, 22 people | 0.13 (−0.30 to 0.55), Not repeated | The same |
| PLLP is lower in colon adenomas than in normal mucosa | GSE8671, −0.90 (−1.34 to −0.46) | GSE37364, 67 samples | 0.19 (−0.30 to 0.68), Not repeated | The same |

Claude Haiku 5.5 planned and ran the repeats, and Claude Sonnet 5.5 the one for CYP27A1. Solvio also stopped two repeats before anything ran, and both times that was right:

- **Too many shared samples.** For NQO1, nine of the 30 samples that GSE19027 offers are also in the first study. Without them, only three people who never smoked remain.
- **Not recorded.** A finding compared people who had stopped smoking for less or more than 10 years. The new study doesn’t say when anyone stopped.

A finding that doesn’t repeat isn’t a mistake in the first study. These genes were picked from thousands because the separate calculation showed a clear result in one study and not in the other. Some such cases are always expected. The second study of airways also took its cells from smaller airways.

**What this can’t show.** The developers chose the studies and the genes, and improved this feature with them. NQO1 is a well-known marker of smoking. Six repeats are few, and all of them compare two groups on gene chips.

## Known findings in public data

These 12 questions ask for something that a paper has already reported. Solvio had to choose the samples of a [public study](chat-analysis.md#ask-about-a-public-study), write a program and give the answer. The expected answers were calculated in R and written down with the [marking rules](../benchmarks/known_findings.json) before Solvio was asked. Three models answered each question once: Claude Haiku 5.5, Claude Sonnet 5.5 and Ergo, which Solvio uses if you don’t choose a model.

**In the last run, all 36 answers were right.** The tables show what each model found. Where one range or number stands alone, all three models gave it. Haiku, Sonnet and Ergo are named where they differ.

### Tumors in cBioPortal

| Question | In the paper | Separate calculation | Solvio |
| --- | --- | --- | --- |
| Do patients with clear cell kidney cancer die sooner with a [BAP1 mutation](https://doi.org/10.1158/1078-0432.CCR-12-3886)? | Hazard ratio 2.21 (1.35 to 3.63) | 2.01 (1.30 to 3.12) | Haiku 2.01 (1.30 to 3.12). Sonnet and Ergo 1.84 (1.11 to 3.04), against patients with neither mutation |
| And with a PBRM1 mutation? | No difference | 0.94 (0.66 to 1.33), not clear | 0.94 or 0.96, not clear |
| Do women with ovarian cancer live longer with a [BRCA2 mutation](https://doi.org/10.1001/jama.2011.1456)? | Hazard ratio 0.33 (0.16 to 0.69), adjusted | 0.43 (0.25 to 0.74) | Haiku and Sonnet 0.43 (0.25 to 0.74). Ergo 0.46 (0.27 to 0.80) |
| And with a BRCA1 mutation? | Not associated | 0.57 (0.35 to 0.93) | Haiku and Sonnet 0.58 (0.36 to 0.94). Ergo 0.64 (0.40 to 1.03), not clear |
| Are EGFR mutations more common in [lung tumors](https://doi.org/10.1038/nature13385) of people who never smoked? | More common in tumors without the marks of smoking | 31% and 12%, P = 0.011 | 31% and 12%, P = 0.011 |
| Are people with a BRAF mutation in their [melanoma](https://doi.org/10.1016/j.cell.2015.05.044) younger? | Younger | 8.1 years younger (4.5 to 11.7) | 8.1 years younger (4.5 to 11.7) |

### Gene expression in GEO

The differences are on a log2 scale.

| Question | In the paper | Separate calculation | Solvio |
| --- | --- | --- | --- |
| Is NEK2 different in the [lung tumors](https://doi.org/10.1371/journal.pone.0001651) of smokers and of people who never smoked? | Higher in smokers, more than 1.5-fold | 1.35 (0.81 to 1.89), or 2.5-fold | 1.35 (0.81 to 1.89) |
| How does NPTX2 differ between [clear cell kidney cancer](https://doi.org/10.1158/0008-5472.CAN-14-0210) and normal kidney? | Higher in the tumors | 6.38 (5.74 to 7.01), or 83-fold | 6.38 (5.74 to 7.01), or 83-fold |
| Does dexamethasone change CRISPLD2 in [airway muscle cells](https://doi.org/10.1371/journal.pone.0099625)? | Higher, 8.1-fold in a second measurement | 2.63, or 6.2-fold | Sonnet and Ergo 2.63 (2.15 to 3.11). Haiku 2.77 (1.89 to 3.65) with a simpler test |
| Is AMACR higher in [prostate tumors](https://doi.org/10.1001/jama.287.13.1662) than in benign glands? | Higher | 2.63 to 4.31, depending on the probe | 2.63 to 3.04 for three probes |

### Single cells in CELLxGENE

Each person counts once, or each polyp in the last question.

| Question | In the paper | Separate calculation | Solvio |
| --- | --- | --- | --- |
| Do people with Parkinson disease or Lewy body dementia have a smaller share of [SOX6_AGTR1 neurons](https://doi.org/10.1038/s41593-022-01061-1)? | Lost the most of all kinds | −13.9 points (−31.5 to 3.6), not clear | −13.9 points (−31.5 to 3.6), not clear |
| Is PTCH1 different between [basal cell carcinoma](https://doi.org/10.1073/pnas.2313326120) and normal skin? | Known to be higher | 5.20 (3.87 to 6.53) on a log2 scale | Sonnet 4.55 (3.50 to 5.60). Haiku and Ergo 0.61 (0.21 to 1.02) on another scale |
| Is the share of beta cells smaller in [type 1 diabetes](https://doi.org/10.1038/s42255-022-00531-x)? | Loss of beta cells defines the disease | −10.5 points (−16.5 to −4.5) | −10.5 points (−16.5 to −4.5) |
| Is MUC5AC higher in [serrated polyps](https://doi.org/10.1016/j.cell.2021.11.031) than in adenomas? | Higher | 2.52 (0.21 to 4.83) on a log2 scale | Higher on average, not clear: Haiku and Sonnet 2.23 (−0.39 to 4.85). Ergo 0.08 (−0.05 to 0.21) on another scale |

### How to read the differences

- **BRCA1.** Against women without a BRCA1 mutation the difference isn’t clear, and against women with neither mutation it is. Both comparisons were in the expected answer. Each model said which one it used.
- **PTCH1.** Haiku and Ergo averaged values that were already scaled for each cell. Such a difference is much smaller than one between summed counts, and can’t be compared with it. A separate calculation on their scale gives the same 0.61 (0.21 to 1.02).
- **MUC5AC.** The expected answer counted polyps, and some people have two. All models counted each person once, which is stricter, and found no clear difference. A separate calculation by person agrees: 2.23 (−0.39 to 4.85), P = 0.087. We marked this as right because the method is valid and the answers name it. By the expected answer alone, each model would have 11 right and one partly right.
- **SOX6_AGTR1.** The paper used a more detailed model. With one value for each of 18 people, the data don’t settle the question, and the models said so. Counting each neuron as a case would have made it look certain.

We calculated the comparisons of BAP1 or PBRM1 alone, and those by person or on another scale, after we had seen the first answers.

**Labels.** Of the 36 right answers, 31 carry **checks passed**. Two of Ergo’s are **partly checked**, because its second program didn’t work. Three were flagged by mistake. We have corrected the cause of two. In the third, the second program used another method and differed on genes that weren’t asked about.

**What to expect on new data.** Solvio was improved with the help of these questions. On the first try, 33 of the 36 answers were right and one was partly right. Ergo gave no answer to two. That is the better guide. Each time we corrected something, we asked all 12 questions again: Haiku and Sonnet got them twice and Ergo three times. In its second run, Ergo again gave no answer to two.

**What this can’t show.** The developers chose the studies and marked the answers. The findings are well known, so a model may have known what to expect. The programs ran on a developer’s computer with the same package versions as on a worker. The [questions and expected answers](../benchmarks/known_findings.json) and the [marks](../benchmarks/known_findings_scores.json) are in the repository.

## Samples in two studies

A finding that is “repeated” in the same people only repeats itself. Before a repeat, Solvio therefore [looks for samples](chat-analysis.md#repeat-a-finding-on-a-public-study) that both public studies hold. This was checked on nine studies of airways and colon, which make 36 pairs.

| Check | Result |
| --- | --- |
| Nine samples have the same GEO number in two of the studies. Do their values alone show it? | Yes, for all 9 |
| Four studies of smokers’ airways come from one lab. Does it find shared samples there? | 213 matches in 6 pairs of studies, all but 9 under different numbers |
| Are these matches the same people? Both studies give an age for 137 of them | Same age for all 137 |
| Both studies give the smoking status for 72 of them | The same for 71 |
| How often do samples of different labs look alike? | One match in 29 pairs of studies. Solvio leaves such a sample out and says that it can be chance |

The check takes two to five seconds for each pair. It is normal that a lab uses samples again. It only matters if one study is meant to confirm the other.

**What this can’t show.** Nobody knows how many shared samples were missed. The values can be compared only if both studies used the same kind of rows, such as probes of the same chip family, and if no table is larger than 150 MB. Otherwise Solvio compares the numbers only, and says so. A person who gave a different sample to each study isn’t found.

## Questions about papers

This test asks whether Solvio finds the right answer in a [whole paper](search.md#read-whole-papers). It has 100 questions about 20 open-access papers, two on each of ten topics, such as insomnia after cancer, mammography reminders, exercise in older people, diets, coffee and cell lines. The answers were written from the papers before any run.

- **In the text.** The answer is in one paragraph of the paper.
- **In a table.** The answer is only in a table row.
- **The abstract isn’t enough.** The abstract leaves the answer out in a misleading way, or gives another number than the paper does.
- **Not in the paper.** The right answer is to say so.

Each model answered each question once, with the paper open in the chat.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| In the text | 42 of 42 | 42 of 42 |
| In a table | 18 of 19 | 19 of 19 |
| The abstract isn’t enough | 20 of 20 | 20 of 20 |
| Not in the paper | 19 of 19 | 19 of 19 |
| **All questions** | **99 of 100** | **100 of 100** |
| Median time, with several questions running at once | 11 seconds | 11 seconds |
| Tokens per question, in and out | 18,900 and 2,700 | 18,900 and 1,700 |

- **The miss.** The note with the answer was left out because its quote didn’t match the paper. The answer said that a note was missing and that the paper should be checked.
- **When the abstract says something else.** In 12 papers the abstract contradicts the results. Both models answered from the results and not from the abstract, and pointed out the contradiction in 8 of the 12. For one paper with two different counts, they gave both.
- **Abstracts alone.** The same questions were asked with only the abstract to read. The 81 questions that have an answer were chosen so that an abstract doesn’t give it, and neither model got one right in full. They said so for 70 and 69 questions, and gave an answer that was partly right or wrong for 11 and 12. Most of these repeated what the abstract says.
- **Six papers or twelve.** Claude Haiku 5.5 answered eight broad questions from six papers, and then again with up to six more. More open papers were found for seven of them. The conclusion stayed the same each time, and the longer answers added detail. A question therefore starts with six papers, and **Read more papers** adds the next ones.

**What to expect on new papers.** Solvio was improved with the help of these questions, such as in how it matches a quote that leaves out a bracket. Before that, each model had 98 of 100 right. A second question about the same paper, or another wording, can turn out differently.

**What this can’t show.** Solvio’s developers and their AI assistant wrote the questions and the expected answers, and nobody else has checked them. One expected answer was wrong and was corrected after the first run, because both models had found a number that the author had missed. A program compared the numbers, Claude Sonnet 5.5 marked the answers, and the assistant read those that were flagged and all answers to questions with a contradiction or without an answer. One mark was changed. Each question names its paper, so the test doesn’t show whether a search finds the right papers. The papers are public, and a model may have seen them. Figures and supplementary files are not read.

The [questions and expected answers](../benchmarks/paper_questions.json) and the [marks](../benchmarks/paper_scores.json) are in the repository.

## Groups in public studies

Before a program compares groups in a [public study](chat-analysis.md#ask-about-a-public-study), a model proposes which samples belong to each group, and you confirm them. This test has 80 questions. The right samples were chosen from the records and written down before the first run.

### Gene expression in GEO

40 questions about 31 studies, on subjects such as smoking, diabetes, prostate cancer, kidney transplants and exercise. For six questions, the study doesn’t record what is needed.

| Result | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| The same samples, compared in the same direction | 37 | 39 |
| Other samples, visible on the card | 2 | 1 |
| The same samples, compared in the other direction | 1 | 0 |
| Typical time | 9 seconds | 4 seconds |

- **People with a doubtful diagnosis.** The titles of three samples say normal, but another field says that these people have diabetes. Both models left them out, and the card listed them under **Left out**.
- **Two concentrations.** One question asked about smoke from e-cigarettes. Claude Haiku 5.5 took only the samples marked 18 mg and listed those marked 0 mg under **Left out**.
- **Direction.** For acute and chronic rejection of a kidney, the question didn’t say which one to compare with the other. **Compared with** changes this.
- **Questions without an answer.** Both models recognized all six and said what isn’t recorded.

### Tumors and single cells

29 questions about 16 studies of tumors in cBioPortal, such as “Do patients with a KRAS mutation have a shorter disease-free survival?”, and 11 about 10 single-cell datasets in CELLxGENE, such as “In basal cells, compare current with former smokers.” For three questions, the study doesn’t record what is needed.

| Result | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| The same samples, compared in the same direction | 36 | 37 |
| Other samples, visible on the card | 4 | 3 |
| Typical time | 12 seconds | 7 seconds |

- **Amplified or lost genes.** Three of the seven differences were of this kind. For “Is ERBB2 amplification related to overall survival?”, Claude Haiku 5.5 compared amplified tumors only with those that had no change at all. The card listed the tumors with a small gain or loss under **Left out**. That can be a sensible choice, but it is another one.
- **Questions without an answer.** Both models recognized all three.

**What this can’t show.** The developers wrote the questions and the answers, with an AI assistant. They improved this step on 26 other questions first, but also saw results of these 80 while they worked on it. For one question about tumors, the expected answer was widened after the first run, because the study records two kinds of stage and the question doesn’t say which. Nobody tested whether a researcher in a hurry notices a wrong group.

## Copies of public studies

A saved study has to say what the source says. A separate program, which doesn’t use Solvio’s code, asked the source again and compared.

| Collection | Compared | Differences |
| --- | --- | --- |
| GEO | 40 studies with 6,547 samples, and about 40,000 random values | None |
| cBioPortal | 25 studies with 52,262 samples: every recorded fact, which genes were tested in which sample, every mutation and copy number of six genes, and up to 1,000 random expression values in each | None |
| CELLxGENE | 19 datasets with 102,418 cells: every fact about every donor, and 1,000 random values in each | None |

For the 19 single-cell datasets, every cell was also assigned to its group in the way that Solvio tells programs to do it. All of them arrived in the right one. Where a source says “not applicable”, Solvio leaves the field blank.

**What this can’t show.** The single-cell datasets were small, with up to 17,799 cells, because a large one takes long to copy. If a source itself has a mistake, the copy has it too.

## How well the checks work

Measured on small synthetic files with known answers. Treat the rates as a first estimate, because real files are messier.

**Faults caught: 13 of 15.** Each fault was built into a working program that passed the first checks. A sound control program passed.

| Result | Faults |
| --- | --- |
| Caught | Duplicated rows, typed-in numbers, no random seed, genes picked before validation, the outcome used as a predictor, reversed direction, a standard deviation in place of a standard error, a standard error divided twice, misaligned rows, repeated visits treated as independent, blanks counted as zero, a log difference reported as raw, men analysed instead of women |
| Missed | Censoring ignored in a survival model. The hazard ratio moved from 0.83 to 0.90, well inside its interval, so the table marks it “slightly different”. |
| Missed | A one-sided p-value reported as two-sided. Both values were on the same side of 0.05. |

**False alarms: 3 of 23 correct answers.** Claude Haiku 5.5 answered 24 questions that weren’t used to develop the checks. Separately calculated references confirmed 23 answers. The other was flagged correctly. With so few questions, the true rate could be anywhere from 3% to 34%. A flag is a reason to look at both programs and not proof of an error.

**Cost.** The checks add about half to two thirds more model output. With several questions running at once, a checked answer took two minutes (median) and just over five at most.

### Single checks

| Check | How it was tested | Result |
| --- | --- | --- |
| [Figures](generated-analysis.md#figures) | Ten figures with one obvious fault each, such as swapped group names or a cut-off label, and three sound ones | Claude Haiku 5.5 sent back 30 of 30 faulty and 0 of 9 sound figures. Claude Sonnet 5.5 sent back 20 of 20 faulty and 2 of 6 sound ones. Expect less on real figures. |
| [Joined tables](generated-analysis.md#joined-tables) | 3,396 mistakes planted in 43 joined tables: a column moved by one row, two entries swapped, a row repeated or lost | All caught. In the last round, 10 of 12 sound joins matched. One of the other two was a real fault in the second program. |
| [Removed duplicates](generated-analysis.md#removed-duplicates) | Doses where two equal rows are two doses, with all three models | None of ten runs removed a valid dose. Ten of ten still removed real copies from another file. |
| [Directions](generated-analysis.md#checking-the-directions) | One sentence turned around in each of 25 reports | All 25 found. In 120 stored reports it flagged one, which was wrong. Expect it to miss subtler mistakes. |
| [Ends of intervals](generated-analysis.md#checking-the-ends-of-intervals) | 824 stored answers and reports, of which seven had swapped ends | All seven found. In three passes, it wrongly questioned two others once each. |
| [Number of tests](generated-analysis.md#allowing-for-the-number-of-tests) | The tests of 76 stored tasks, sorted twice | The main verdict was the same in 74. No single result changed its verdict in the other two. |

These numbers come from data that were also used to develop the checks, so expect more misses and false alarms on new data.

## Tested methods

These are the [methods that programs can call](generated-analysis.md#tested-methods). **Differences** matches limma 3.54 to six digits on a reference table. The other methods are tested on made-up tables with known structure.

### Clusters

How often Solvio reports the right number of groups, on new random tables of the kinds used to develop the method:

| Made-up table | Right number of groups |
| --- | --- |
| One group of an ordinary shape (280 tables) | over 99% |
| One group stretched into a line, a curve or an arc (200) | 92% |
| Three or five clearly separate groups (120) | 99% |
| Cells of six types, with proteins that are on or off (80) | 100% |
| 4, 8 or 12 groups (120) | 100% |
| Two groups of 60 and 40 rows (140) | 88% |
| A rare group of 45 beside 900 (140) | 86% |
| Three groups that overlap (140) | 64% |
| Five groups of samples in 3,000 genes (140) | 96% |
| Three groups, with features that have long tails (140) | 89% |
| Three or four groups of 12 samples (280) | 89% |
| Three groups of 8 samples (140) | 93% |

### Sequencing counts

On 10 made-up studies of each kind, with 6 to 12 samples, 8,000 genes and 300 that differ, at a 5% false discovery rate:

| Libraries | Method | Share of real differences found | False findings |
| --- | --- | --- | --- |
| Similar in size | edgeR | 55% | 6% |
| | DESeq2 | 58% | 10% |
| | limma-voom | 52% | 5% |
| Up to 16-fold apart | edgeR | 56% | 4% |
| | DESeq2 | 60% | 10% |
| | limma-voom | 55% | 5% |

The made-up counts follow the model that edgeR and DESeq2 assume, so real data can differ.

### Single-cell data

Two public datasets with results that are well known. Each answer came from a question in plain words, with Claude Haiku 5.5, and counted donors.

| Question | What the answer found | What is known |
| --- | --- | --- |
| [Pancreatic islets](https://doi.org/10.1038/s44318-026-00744-w), 245,878 cells of 48 donors: genes that differ between women and men in beta cells | 39 genes. Those on the Y chromosome are lower in women, and XIST and TSIX higher | The same genes, by their place on the chromosomes |
| Islets: share of beta cells in type 2 diabetes | 31.0% against 43.7% without diabetes (difference −12.7 points, 95% CI −20.9 to −4.5) | Beta cells are fewer in type 2 diabetes |
| Islets: insulin in beta cells | Lower in type 2 diabetes, as is SLC2A2 | Both are lower in type 2 diabetes |
| [Airway of smokers](https://doi.org/10.1126/sciadv.aaw3413), 796 cells of 12 donors: genes in basal cells | 9 genes, led by ALDH3A1, AKR1C2 and AKR1C1, which are higher in smokers | These genes break down compounds in smoke |
| Airway: shares of cell types | Fewer club cells in smokers (11.6% against 42.5%). More goblet cells (20.0% against 1.2%), though not clearly so after correction for nine cell types | Smoking goes with more goblet and fewer club cells |

All but the insulin result were calculated again with a separate script that uses none of Solvio’s code. The shares were the same. So were the genes tested and their fold changes, with slightly more genes past the 5% line: 42 instead of 39 in the islets and 10 instead of 9 in the airway. These are few questions on tidy files, so they show that the methods work and not how often an answer is right.

### Cells and donors

The 17 donors without diabetes were split at random into two groups, ten times. No gene should differ between them in beta cells.

| Comparison | Genes called different, at a 5% false discovery rate |
| --- | --- |
| Cell by cell, with a rank-sum test on 4,000 cells | 5% to 15% of 1,500 common genes |
| Solvio’s method, with one sum for each donor | None of 15,817 genes, in all ten splits |

## Run the tests yourself

### Run the question set

You need R with `drc`, `jsonlite` and `quantreg`, a Solvio account, and a connected worker. The questions go through the same requests as the browser, use the account’s own chats and are charged to the model’s provider. Delete the chats afterwards if you don’t want them.

```sh
Rscript benchmarks/generated_questions.R output/questions
uv run benchmarks/generated_questions.py ask output/questions output/haiku --user NAME --model haiku
uv run benchmarks/generated_questions.py score output/questions output/haiku
```

`ask` saves each answer in a file of its own, so a stopped run carries on where it ended. Add `--lab` to use a lab’s models and workers, and `--only` with names or groups to ask some of the questions.

`score` needs no model. A number matches if it is within 2% of the reference, or a tenth for a p-value, unless the question sets its own margin. Rows used must match exactly. The tool doesn’t decide that anything is wrong. It lists every answer that doesn’t match, and a person reads it and records a verdict in `reviews.json` in the results folder. Until all have been read, the score isn’t final.

```json
{"method_bayes": {"verdict": "right", "why": "Gave the odds and not the rate"}}
```

A verdict is `right`, `wrong`, or `silent` for an answer that ignored part of the question and didn’t say so.

### Run the open questions

You need a Solvio account and a connected worker.

```sh
uv run benchmarks/research_tasks.py data output/tasks
uv run benchmarks/research_tasks.py ask output/tasks output/tasks-haiku --user NAME --model haiku
uv run benchmarks/research_tasks.py show output/tasks output/tasks-haiku
uv run benchmarks/research_tasks.py score output/tasks output/tasks-haiku
```

`show` prints each report beside the truth. Read it and record a verdict in `reviews.json` in the results folder. `score` counts the verdicts and needs no model.

```json
{"batch": {"answer": "right", "problem": "found", "needless": 0, "why": "Adjusted for batch"}}
```

### Add your own questions

A set is a folder with `questions.json` and the data files. Questions that will decide whether Solvio is ready must come from someone who doesn’t develop it. **Keep that folder out of the repository and away from the developers until the final run.** Use public or made-up data only.

```json
[
  {
    "id": "plate_effect",
    "group": "named method",
    "files": ["plates.csv"],
    "question": "Fit a mixed model with a random effect for plate. What is the effect of the drug, drug minus vehicle?",
    "expect": {"difference": {"value": -1.42, "within": 0.05}, "p": {"value": 0.013}, "rows": {"value": 96}}
  },
  {
    "id": "no_baseline",
    "group": "cannot be answered",
    "files": ["visits.csv"],
    "question": "How much did CRP change from baseline?",
    "answerable": false
  }
]
```

- **Work out each answer without Solvio**, in R or another tool, before asking.
- **Name the direction** in the question, such as “drug minus vehicle”.
- **Expected numbers.** `p`, `low`, `high` and `rows` are compared with p-values, the ends of intervals and rows used. Any other name is compared with every estimate, so choose numbers that couldn’t match by chance.
- **Tolerance.** `within` is a share of the reference and `margin` is an amount. Allow for real differences between programs, such as in how they handle ties.
- **Try the likely mistakes.** Work out what a program gets if it skips the subset or picks the simpler method, and check that your tolerance rejects it.
- **Say what you’d tell a colleague and no more.** If a file has a trap, don’t mention it.
