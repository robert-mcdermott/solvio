# Evaluating investigations

Can a second search find evidence the first one missed? If it cannot, does the answer reflect that gap? The paired benchmark scores those questions separately. The [multi-step trial benchmark](#multi-step-trial-benchmark) checks which study Solvio follows and what evidence appears in the comparison.

Each section records a test as it was run, so current behavior can differ. For what Solvio does today, see the [search guide](search.md).

## Run offline

From a checkout, run the paired comparison or inspect one case.

```sh
uv run manage.py benchmark_investigations
uv run manage.py benchmark_investigations --case disagreement --json
```

The [eight synthetic cases](../benchmarks/investigations.json) use invented surveys. The default run needs no model or search endpoint. It creates no account, chat or database records. The JSON report includes the fixture digest, case IDs, decisions, ordered searches, record keys, citation numbers, scores, timing and usage. It omits messages, search terms, excerpts, provider responses and credentials.

Each pair starts with the same question, PubMed query and in-memory records. Fixed has a second PubMed query planned in advance. Adaptive can stop, request clarification or propose one follow-up. The benchmark simulates approval, runs the application's approval and decision checks, resumes search checkpoints and deduplicates results. Revoking permission after approval must prevent every lookup. An unapproved search attempt aborts the benchmark.

The simulated index matches all query words in a record's title and excerpt combined, ignoring case and punctuation. Each source has its usual record limit. There is no synonym expansion or relevance ranking. Offline runs replay a scripted decision and extract a named field from the retrieved excerpts. The scorer checks the answer against separate lists of record keys supporting each side.

## Offline baseline

| Measure | Fixed | Adaptive |
| --- | ---: | ---: |
| Cases passed | 7/8 | 7/8 |
| Completed answers | 6/7 | 6/7 |
| Correct abstentions on unanswerable cases | 4/4 | 4/4 |
| Answers grounded in retrieved records | 6/6 | 6/6 |
| Valid citations | 3/3 | 3/3 |
| Decisive records recovered | 3/4 | 3/4 |
| Searches attempted | 14 | 11 |
| Simulated outages | 1 | 1 |

Both strategies passed six cases. In **follow-up**, only Adaptive found the supplement with the six-month results. Fixed correctly abstained given the excerpts it had, but missed the task. In **disagreement**, Adaptive stopped after the first audit. Fixed retrieved the conflicting audit and cited both sides. These outcomes are regression checks for scripted decisions. They cannot establish which strategy is better for research.

## Read the scores

- **Passed** requires the full case verdict and valid citations, an appropriate uncited abstention, or a block on the revoked case. A mixed verdict needs a citation on each side. Incorrect, out-of-range and repeated citations fail the answer.
- **Completed** counts valid answer responses across cases where access is allowed. Empty searches produce an automatic abstention and no answer call. Provider errors and malformed responses fail the case.
- **Grounded** checks the verdict and citations against the evidence actually recovered in each case with records. **Support** checks the citations for affirmative, negative and mixed answers only. A supported answer can still miss a conflicting record.
- **Citation precision** counts distinct correct citations over all submitted citations within each answer, pooled across cases. **Retrieval precision** and **recall** use the labeled decisive records as the relevance standard. Background material can help plan a search without being decisive. Empty denominators display as `n/a` or JSON `null`.
- **Elapsed time** includes local processing and any model calls. It excludes real database search latency, queue delays and time spent awaiting human review. The order of strategies alternates across cases.

## Optional model check for paired searches

Adding `--route` sends synthetic content to a configured provider and **may incur charges**. This operator command runs outside lab quotas. It makes at most three inference requests per pair and 18 across this fixture. The search index stays offline. Start with one case on an approved route.

```sh
SOLVIO_CLOUD_ONLY=1 uv run manage.py benchmark_investigations --route default --case follow-up --json
```

Use `--reasoning` to select a supported answer setting. The follow-up uses the usual planning settings. The model replaces the scripted Adaptive decision and both field readers. It returns a constrained verdict and numbered citations. Initial query planning, ordinary chat synthesis and automated citation review are outside this comparison. A rejected follow-up leaves the first search available and increments `unavailableDecisions`. Inspect individual traces before interpreting totals. Cost is an estimate from metered token counts and configured rates. Missing usage or price information on a metered call yields `null` for the strategy's cost.

For a release decision, freeze a larger public question set, independently label the decisive passages and blind reviewers to the strategy. Score free-form claims, conflicting evidence and missing facts. Report paired outcomes with uncertainty, per-route costs and measured search latency before increasing the number of autonomous steps.

## Multi-step trial benchmark

Run the [12 synthetic trial scenarios](../benchmarks/trial_investigations.json) from a checkout. Study names, identifiers and quotations are invented. No requests go to PubMed or ClinicalTrials.gov.

```sh
uv run manage.py benchmark_investigations --suite trials
uv run manage.py benchmark_investigations --suite trials --case find-original --json
```

Each case starts at the first search approval. The replay uses the application’s planner validation, simulates a separate approval for each read and searches an in-memory index. Registry searches also match the record ID. A record that merely mentions the requested ID must be discarded. Up to two planner decisions and three reads are possible. The offline run supplies scripted decisions. Expected results are scored separately.

| Check | What a pass requires |
| --- | --- |
| Stop | Reach the expected stopping point, including no new evidence or an unavailable exact match. A failed planner call cannot count as clarification. |
| Paper and registry | Select the intended publication and issue the exact registration lookup, or avoid both when the evidence is ambiguous. A protocol and results paper can share one registration. |
| Comparison | Make the correct pair available in chat. Withhold the comparison when a lookup fails, yields only a mention or lacks a clear study. |
| Clarification | Ask which study to check when the question leaves multiple possibilities. |
| Primary and window | Suggest the exact labeled publication sentences or leave the field empty where indicated. Losing the target paper fails both checks, including fields expected to be empty. |

The scripted baseline passes 12 cases in 23 reads, including one simulated outage. Seven cases have a comparison and two require clarification. The JSON report includes a fixture digest, action sequence, record keys, suggested passage numbers, checks, timing and model usage. A separate frontend test checks the timing prompt against the labeled passages. In **two-studies**, the week 8 and week 12 labels warrant review. Missing information should never trigger that warning.

To replace scripted decisions with a configured model, specify a route. This can incur charges outside lab quotas, up to two planning calls per case or 24 across the suite. Only synthetic planner context is sent. The route uses its planning settings. Omit `--reasoning` because this suite does not generate an answer.

```sh
SOLVIO_CLOUD_ONLY=1 uv run manage.py benchmark_investigations --suite trials --route default --case two-studies --json
```

Compare reports using the same fixture digest. These cases exercise specific failure modes and inform prompt development. They do not establish clinical accuracy, judge a free-form synthesis, test live search coverage or determine whether a protocol changed. Study identity and any apparent discrepancy still require [researcher review](search.md#review-registered-and-published-outcomes).

## Public trial review

This small benchmark asks whether Solvio links an abstract to the exact registration, suggests useful passages and questions unsupported claims. The [case file](../benchmarks/public_trials.json) contains identifiers, evidence fingerprints, development labels and **deliberately incorrect test statements**. Use the linked records to inspect the evidence.

| Trial | Publication | Registered outcomes | Registry last update in this snapshot |
| --- | --- | --- | --- |
| KEYNOTE-189 | [PMID 29658856](https://pubmed.ncbi.nlm.nih.gov/29658856/) | [NCT02578680](https://clinicaltrials.gov/study/NCT02578680) | 2024-09-20 |
| POINT | [PMID 29766750](https://pubmed.ncbi.nlm.nih.gov/29766750/) | [NCT00991029](https://clinicaltrials.gov/study/NCT00991029) | 2018-12-04 |
| TAILORx | [PMID 29860917](https://pubmed.ncbi.nlm.nih.gov/29860917/) | [NCT00310180](https://clinicaltrials.gov/study/NCT00310180) | 2026-11-24 |
| DAPA-HF | [PMID 31535829](https://pubmed.ncbi.nlm.nih.gov/31535829/) | [NCT03036124](https://clinicaltrials.gov/study/NCT03036124) | 2020-09-01 |

### Reproduce the checks

From a checkout, populate the cache once, then run offline.

```sh
uv run manage.py benchmark_public_trials --fetch
uv run manage.py benchmark_public_trials --json
```

Only `--fetch` makes external requests. This operator command sends the fixed PMIDs to Europe PMC for MED records and the fixed NCT identifiers to ClinicalTrials.gov. It saves the required fields under `output/public-trials/`. No model calls, account, chat or lab data are involved. A partial fetch can resume by repeating the command. Each run checks the normalized abstract, identifiers, registry update date, primary outcome count and retained measures and time frames against the pinned digest. A changed source stops scoring. Preserve the original cache for reproducibility and review the new record before preparing a separate benchmark version.

The comparison uses the application's exact registration matching and passage suggestions on these records. **Linked** means the application produced a comparison for the expected registration. Reviewers still need to assess whether the study populations, outcomes and time definitions align. A saved record alone cannot establish an amendment. Check registry history before describing changes.

For each test statement the benchmark submits a proposed support verdict and a single source passage to the citation checks. **Missed** counts unsupported statements that kept that verdict. **False alarms** counts supported statements held for review. The report scores local checks only. It does not measure model accuracy, the quality of a generated answer or live search recall.

### Independent scoring

Generate a blank packet and have two researchers complete separate copies independently. Give each only the packet and its instructions. Keep source material, answers and reviewer codes out of version control.

```sh
uv run manage.py benchmark_public_trials --packet > output/review-blank.json
uv run manage.py benchmark_public_trials --reviews output/review-a.json output/review-b.json --json
```

Use distinct pseudonymous reviewer codes. Edit only `reviewer` and `answers`. For each paper, enter a passage number for the primary outcome definition and the timing passage. Prefer the endpoint assessment time, then an explicit duration of follow-up. Enter `0` if there is no unambiguous passage. For each statement select `support` or `flag` based on the cited passage alone. A registry claim uses the first listed measure and time frame. Enter `skip` for a judgment you cannot make.

The scorer rejects changed evidence, repeated codes and incomplete or invalid responses. It cannot verify reviewer independence. Agreement is the fraction of judgments with matching answers among items both reviewers rated. Only matching answers enter the corresponding scores. The JSON lists disagreements and skipped items separately. Empty denominators yield a null rate. The report omits reviewer codes and excerpts.

### Development results

| Check | First replay after preserving numeric comparisons | After refining review rules |
| --- | ---: | ---: |
| Registrations linked | 4/4 | 4/4 |
| Primary passage or correct abstention | 3/4 | 4/4 |
| Timing passage or correct abstention | 3/4 | 4/4 |
| Missed seeded errors | 2/8 | 0/8 |
| False alarms on controls | 0/8 | 0/8 |

The initial misses involved a duration assigned to another study arm and a count of eligible patients presented as the randomized population. The passage checks confused an event count with a second definition and a median survival time with follow-up. These four cases guided development. **Independent review is pending.** Use additional held-out trials and independent judgments before drawing conclusions about performance on other studies.

## Multi-round public reports

Three pairs of public questions test whether a follow-up investigation carries evidence into a combined report. The questions name the studies. Reference PMIDs and expected directions are reserved for scoring.

| Case | First round and comparison | What to check |
| --- | --- | --- |
| `pressure` | [SPRINT](https://pubmed.ncbi.nlm.nih.gov/26551272/) and [ACCORD](https://pubmed.ncbi.nlm.nih.gov/20228401/) | Check cardiovascular outcomes, confidence intervals and differences in population. |
| `position` | [PROSEVA](https://pubmed.ncbi.nlm.nih.gov/23688302/) and [Taccone et al.](https://pubmed.ncbi.nlm.nih.gov/19903918/) | Compare overall 28-day mortality by arm. A difference in statistical significance alone does not establish opposing effects. |
| `coronary` | [Nurses’ Health Study](https://pubmed.ncbi.nlm.nih.gov/8672166/) and [Women’s Health Initiative](https://pubmed.ncbi.nlm.nih.gov/12117397/) | Check the opposite directions of the coronary estimates and explain the limits of comparing an observational cohort with a randomized trial. |

### Run and score

The first command contacts a configured cloud model and PubMed. It can incur charges. Choose a new private output directory. The runner uses a temporary SQLite database, automatically approves only the benchmark’s PubMed scope and allows up to three searches per round. Use `--case pressure` on both commands for just that pair.

```sh
SOLVIO_CLOUD_ONLY=1 uv run benchmarks/run_reports.py --route default --output output/report-run
uv run manage.py benchmark_reports output/report-run
```

The second command works offline. Add `--json` for detailed scores. Missing reports count as incomplete and their targets stay in the coverage denominator. Inspect `attempts.json` for failures before a report was saved. Search failures in the score cover saved rounds only. Opposition rates require both papers to have been retrieved. Citation links measure whether numbers resolve to records. They cannot establish support for a claim.

### Independent reading

```sh
uv run manage.py benchmark_reports output/report-run --packet > output/review-template.json
uv run manage.py benchmark_reports output/report-run --reviews output/first.json output/second.json
```

Give separate copies of the template to two reviewers. Each enters a distinct reviewer code and marks each claim and comparison `support`, `flag` or `skip` following the packet instructions. Keep the replays and packets private. They include source passages and model output. Reviewers can see which findings entered the report, so this assessment is unblinded.

### Blinded claim review

Before testing, have a researcher who was independent of development prepare a private JSON file using the [question-pair format](../benchmarks/report_questions.json). Use 1–50 cases with unique lowercase IDs, two public questions, two distinct reference PMIDs and a Boolean `opposite` label. Check the outcome, comparison and time window against the original reports. Reserve these cases for evaluation and keep an independent copy of the manifest and its digest. The runner verifies structure and records a digest of the selected cases. It cannot certify independence or detect replacement of both the manifest and the saved digest.

The first command sends the questions to a cloud model and proposed terms to PubMed. It may incur charges. Review all questions first. Reference IDs and expected directions stay out of the planning prompt. Use a fresh directory, and pass the same manifest and case selection throughout.

```sh
SOLVIO_CLOUD_ONLY=1 uv run benchmarks/run_reports.py --route default --manifest output/cases.json --output output/held-out
uv run manage.py benchmark_reports output/held-out --manifest output/cases.json --blind --packet > output/blind.json
uv run manage.py benchmark_reports output/held-out --manifest output/cases.json --blind --reviews output/first.json output/second.json
```

Give two readers separate copies of the blank packet. Hide the reports and score files until they finish. Opaque item IDs replace round and case labels. Each item contains the statement and cited excerpts. The packet omits the finding decision, expected direction, reference targets and model identity. Study titles and citation text remain visible. Use the unblinded packet separately to assess whole comparisons. Keep all packets private.

- **jointlyRated** counts items both readers rated. **agreement** excludes skips. Disagreements and skips remain separate.
- **flaggedAccepted** counts jointly flagged findings among accepted claims with a consensus rating. **supportedRecovered** measures how many consensus-supported claims entered findings. Neither metric covers facts omitted from the answer.
- **roundsWithEvidence** counts planned rounds returning records. **bothRoundsWithEvidence** counts question pairs with records in each round. A completed round can return zero records. Missing runs remain in both denominators. A retrieved paper may still be irrelevant.

### Development run

In one December 2026 run with `ergo:cloud`, the pressure and positioning pairs completed. The coronary case stopped before searching. Four of six reference papers were retrieved and cited. All 14 citation numbers resolved, yet none of the six reference papers appeared in accepted findings. Five citation checks raised numeric warnings. Neither completed pair triggered a false opposition signal. The opposing pair and independent support judgments remain unevaluated. These three examples informed development. Validation still needs fresh questions and independent readers.

In a subsequent post-alpha.4 development run with the same three pairs and `ergo:cloud`, two pairs completed, but only one returned records in both rounds. Three of six reference papers were retrieved and cited. One reached a finding. All 11 citation links resolved. The positioning follow-up mixed study names and returned no records. The coronary case stopped before searching when the model reached its output limit. A separate assisted retry with researcher-specified PubMed terms recovered the first coronary reference among 14 records. This retry is excluded from the automatic scores. The run yielded ten statements for blinded review. Independent labels are pending. These runs are too small to establish a trend.

A follow-up development run with direct PubMed and `ergo:cloud` tested named-study retrieval on those same questions. All three pairs returned records in both rounds. Solvio retrieved and cited six of six references. All 20 links resolved. Two of six references reached accepted findings. Two checks raised numeric warnings. These cases informed development and cannot measure generalization.

The original live reports missed the expected opposing pair. A separate offline check of the updated comparison logic on those stored excerpts surfaced that pair for manual review and neither of the two controls. The measures differed and one paper carried a correction notice. The check preserved the original report digests. Confirmation on fresh cases and independent support judgments remain open.

## Public expression matrix check

This browser test uses the [Bioconductor ALL dataset](https://bioconductor.statistik.tu-dortmund.de/packages/2.12/bioc/vignettes/multtest/inst/doc/MTPALL.pdf#page=5). The R script selects 37 BCR/ABL and 10 ALL1/AF4 B-lineage samples and replaces sample identifiers with numbered group labels. It computes the BCR/ABL minus ALL1/AF4 contrast using limma, then applies Benjamini–Hochberg adjustment to all 12,625 probe sets. The browser receives the expression matrix alone.

Build the frontend and install Chromium for Playwright. Put Rscript on the path with Bioconductor ALL and limma installed. The test skips if these are unavailable. Run from the repository root.

```sh
npm run build --prefix frontend
uv run --group website pytest benchmarks/chat_journey.py -k public_expression
```

The test compares every exported log₂ fold change, raw p-value and adjusted p-value against R with relative tolerance 10⁻⁶ and absolute tolerance 10⁻¹². It checks the full SVG, saves a feature outside the leading 128 and requests a cutoff change in chat. After reloading, it checks the higher and lower counts against R at adjusted p ≤ 0.05 and 0.01 with |log₂ fold change| ≥ 1. It also checks the compact figure in the HTML report.

For a probe outside the selectable labels, the test requests its adjusted p-value in chat. It checks that the browser rejects a different file and reopens the correct probe from the original matrix.

This checks numerical agreement for one unweighted two-group model and the browser workflow. Probe sets can refer to the same gene. The test does not establish biological validity, generalization to other designs or usability with independent researchers.

## Expression pathway investigation

After the frontend build, run the following with Chromium and Rscript installed.

```sh
uv run --group website pytest benchmarks/chat_journey.py -k 'expression_pathway or add_pathways'
```

The offline investigation constructs a matrix with deliberately shifted genes from a known Reactome set, 2,400 other mapped symbols and one unmapped ID. The known set is selected explicitly because related pathways can tie on the observed background. When Rscript is available, [the independent calculation](../benchmarks/check_pathways.R) derives membership from the installed library and the known contrast, then checks each exported overlap, raw upper-tail probability and BH adjusted p-value against R at relative tolerance 10⁻⁷. Without Rscript the browser check runs without the numerical comparison.

The offline test supplies simulated literature and model responses. It checks that the follow-up keeps both search terms, the selected finding reaches synthesis and the combined report replays. The optional live test requires a direct Anthropic configuration for `claude-haiku-5-5`, an `ANTHROPIC_API_KEY` supplied by the environment, `SOLVIO_CLOUD_ONLY=1` and `SOLVIO_TEST_LIVE_PATHWAYS=1`. It allows up to two PubMed searches and incurs model charges.

In one live development run, PubMed returned 12 retained records for the glycolysis and muscle investigation. The model distinguished studies of metabolism or individual genes from directly comparable pathway enrichment. The combined HTML export and Markdown replay passed. This was a software check using simulated measurements. It does not establish biological validity, citation accuracy or independent researcher usability.

## Public expression cohorts

The [R benchmark](../benchmarks/expression_cohorts.R) uses the Bioconductor [TRANSBIG](https://bioconductor.org/packages/release/data/experiment/html/breastCancerTRANSBIG.html) and [VDX](https://bioconductor.org/packages/release/data/experiment/html/breastCancerVDX.html) packages. Use R with Biobase, limma and digest, a built frontend and Chromium. The two archives stay outside Git. Their SHA-256 checksums are pinned in the script.

```sh
export SOLVIO_TEST_COHORTS="$(mktemp -d)"
for package in breastCancerTRANSBIG breastCancerVDX; do
  curl -fLsS "https://bioconductor.org/packages/3.23/data/experiment/src/contrib/${package}_1.50.0.tar.gz" -o "$SOLVIO_TEST_COHORTS/$package.tar.gz"
done
Rscript --vanilla benchmarks/expression_cohorts.R "$SOLVIO_TEST_COHORTS"
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k 'public_expression_cohorts and offline'
```

The script averages probes grouped by single gene-symbol annotations, fits an unadjusted limma model for the supplied ER indicator (1 minus 0) and writes a full contrast per dataset. Chromium imports the gene-level results. The browser selects hits at gene BH ≤ 0.05 and |log₂ fold change| ≥ 1 and tests all 2,841 installed Reactome v98 pathways. R independently checks the mapped sizes, overlap counts, upper-tail probabilities and pathway BH adjustments. All 5,682 rows agreed within 10⁻⁷ relative tolerance for probabilities, with exact counts.

| Dataset | Samples | Tested genes | Matched genes | Matched hits | Pathways at BH ≤ 0.05 |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRANSBIG | 198 | 12,685 | 7,960 | 214 | 1 |
| VDX | 344 | 12,685 | 7,960 | 205 | 5 |

The full comparison check reopens the original files in reverse selection order and compares the aligned CSVs with R. All 25,370 gene-level log₂ fold changes and adjusted p-values agreed within 10⁻⁷ relative tolerance. Every threshold call matched. For each of the 2,841 pathways, R also confirmed the counts of distinct gene hits in either cohort and in both cohorts. Of 12,685 genes tested in both datasets, 117 were higher and 85 lower in both at the specified cutoffs. None passed both cutoffs with opposing signs. Of 2,841 pathways, 2,792 had mapped members in both cohorts and one met BH ≤ 0.05 in both. The tests also cover mixed directions, missing IDs and disjoint hits with synthetic inputs.

Set `SOLVIO_TEST_COHORT_EXPORTS` to a local directory to keep the cohort SVGs, full CSVs and data-only comparison report. The example contains no simulated literature. In the data-only export A1 is TRANSBIG and A2 is VDX. The separate investigation test selects the two results in the opposite order.

The offline test simulates two empty searches before a third retrieves a publication. It checks the saved comparison, vector figures and report replay. To repeat the separate live check, configure direct Anthropic access as above, set `SOLVIO_TEST_LIVE_COHORTS=1` and select `-k 'public_expression_cohorts and live'`. This sends three public pathway searches and incurs screening and synthesis charges. Original measurements and sample identifiers stay out of the queries.

Two live Haiku 5.5 runs each retained 14 records. The first reported incomplete screening and described opposing directions in different contrasts as a conflict. After separating the screening questions and comparison tables by pathway, the second described these contrasts as non-comparable. This single case cannot measure general citation or interpretation accuracy. Both calculations use the same reference membership. Probe annotations, preprocessing, potential cohort overlap and confounding were not independently validated. The benchmark checks computation and reporting and supports no clinical inference.

### From the comparison to a cited discussion

The same offline journey now asks for a cross-cohort investigation in chat, verifies the original files, checks the aggregate submission and waits for approval before searching. It checks the linked draft after reload, the automatic selection of both figures, and exact Markdown replay. The literature responses in this check are simulated.

To include the extra live investigation, set `SOLVIO_TEST_COHORT_DISCUSSION=1` alongside `SOLVIO_TEST_LIVE_COHORTS=1` in the live check above. This adds three pathway searches, up to one targeted follow-up and further model calls. With `SOLVIO_TEST_COHORT_EXPORTS` set, the live test writes `cohort-investigation.html` alongside the data-only comparison. The server receives the aggregate comparison and saved run references. Search services receive the approved terms.

Two live cross-cohort runs with Haiku 5.5 through the Anthropic API each retained 14 distinct PubMed records. The three topics included one pathway that passed the cutoff in both cohorts and two that passed only in VDX. All shared gene hits in these pathways had consistent signs. In the second run, Solvio completed 49 of 53 screening assessments, counted per search, and placed two statements under published evidence and four under review. The HTML included both volcano plots and both enrichment plots. The Markdown replay matched exactly. A pathway name can appear in a different word order in a paper, so a missing exact phrase is a prompt for review. These runs test the workflow. They do not independently establish the accuracy of the citation judgements or the cause of any difference.

### Recovery and pathway wording

The earlier incomplete run had four missing assessments in a 46-paper search. It retained no raw model response that could identify the cause. The [worker regression](../tests/test_orchestrator.py) deliberately omits four decisions across six batches. One additional approved call receives just those four papers and restores all four assessments. The report counts 46 assessments and reproduces exactly. Separate tests cover uncommitted work, invalid passage IDs, exhausted budgets and incomplete recovery.

The [pathway tests](../tests/test_pathway_review.py) check equivalent phrases, related gene mentions, differing evidence across reviewers, opposite regulation wording and repeated citations. They also cover recurring enrichment with no shared hits and mixed signs despite enrichment in every cohort. The word matching uses an explicit vocabulary, so an unrecognized paraphrase can leave a gap.

Two subsequent public cohort runs using Haiku 5.5 through the Anthropic API completed 53 of 53 assessments on the first pass. Neither triggered the recovery call. The controlled regression above provides the recovery evidence. The last run retained 13 distinct records, included five provisionally supported statements and held three for review. It linked “cornified envelope formation” to “formation of the cornified envelope,” marked a gene-level keratinization citation separately and left the metal sequestration question open. The combined report reproduced exactly from the saved snapshot. These counts measure coverage in this run. The relevance and correctness of these conclusions still require independent review.

### Targeted follow-up of a comparison

The [offline chat test](../benchmarks/chat_journey.py) uses the same public tables with simulated literature. Two initial searches yield nothing. A single broader search returns two reports with opposite regulation wording in a patient cohort and in cell lines. The test checks the quoted methods, both directions, the change in the discussion, reload and exact Markdown replay. [Search tests](../tests/test_pathway_followup.py) also cover service failures, interrupted searches, approval scope and stopping with adequate coverage. [Discussion tests](../tests/test_pathway_review.py) distinguish new evidence from repeated studies, contextual matches and gene mentions.

In a live check on TRANSBIG and VDX, the exact pathway query for metal sequestration by antimicrobial proteins in breast cancer returned two records. Adding “cohort” returned zero. Solvio now avoids narrowing a search when the match count fits within the six retained records. On a second run the approved broader wording “metal sequestration” returned 30 matches, with six more excerpts retained. The citation reviewer returned unusable selections and the report withheld all findings. Both runs completed 53 of 53 model screening assessments across the two larger initial searches. The additional search uses local ranking. Those assessment counts measure processing coverage only.

The [review tests](../tests/test_review.py) simulate a wrong check index, a repeated invalid passage, an explicit uncertainty decision and a conflict. Solvio can use the approved retry for an unusable review and preserves the same numbered excerpts. Repeated failures leave findings unchecked. A valid uncertain or conflicting verdict does not trigger another attempt.

A third live run with Haiku 5.5 via the Anthropic API retained 20 distinct records, including six from the broader query. All 53 model screening assessments completed. Three statements passed the citation checks and two stayed under review. The reviewer answered on its first attempt, so this run did not exercise the retry. The additional records did not establish a checked link to the specific metal sequestration pathway. Solvio kept that gap open. The export contained two volcano plots and two enrichment figures. Markdown replay matched exactly. These checks establish workflow behavior on one comparison. Independent assessment of scientific accuracy remains open.

### Linked full text in cross-cohort investigations

A live Haiku 5.5 comparison using the Anthropic API, TRANSBIG and VDX completed 53 abstract assessments and retained 20 publications. Solvio fetched two linked articles in one NCBI request. Both supplied Results passages. Two statements passed citation review and two stayed unclear. The four-figure HTML report retained 20 distinct PubMed identifiers and the Markdown replay matched exactly. Neither paper yielded a checked quantitative comparison under the extraction rules. This run demonstrates retrieval and abstention. It does not measure estimate accuracy.

A second run linked the same two articles despite a change in screening order. The report surfaced two passages from one of the articles with opposite wording and different reference groups. It kept them separate from checked findings, preserved both original excerpts in the export and again withheld a numerical comparison. Identical replay of a saved run does not imply that a fresh model run will produce the same assessment.

The [offline chat test](../benchmarks/chat_journey.py) keeps the public expression tables and substitutes controlled article text, screening and citation responses. It checks the disclosure before approval, the article citation, a quoted NES and FDR, differing comparator wording, reload and report replay. [Article tests](../tests/test_pathway_articles.py) exercise identifier mismatches, incomplete passages, lost permissions, network failure, incompatible comparisons, ratio intervals and sign comparisons. The synthetic numbers serve only as test inputs.

### Published enrichment tables

The [reference rows](../benchmarks/pathway_tables.json) record selected cells from eleven public papers. The [check](../benchmarks/pathway_tables.py) reads the article XML through the same identifier checks, excerpt limits and pathway matching used in chat. It compares table label, gene set, group, normalized enrichment score and FDR as printed, including trailing zeros and repeated groups. Extra or duplicate rows fail the check. Absent topics run separately so the row limit cannot hide a spurious match.

| Published table | Exact rows | What the check exercises |
| --- | ---: | --- |
| [PMC6997108, Table 5](https://pmc.ncbi.nlm.nih.gov/articles/PMC6997108/#T5) | 2/2 | Inline formatting in column headers, printed zero |
| [PMC7475688, Table 4](https://pmc.ncbi.nlm.nih.gov/articles/PMC7475688/#t4) | 3/3 | Nominal p-values and FDR in different columns |
| [PMC11172670, Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC11172670/#table-1) | 3/3 | Raw and normalized scores, wrapped header, alternative table representation |
| [PMC10751328, Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC10751328/#T1) | 6/6 | Two gene sets across three cell lines with vertically merged labels |
| [PMC10284082, Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC10284082/#tbl1) | 3/3 | Full-width direction headings and scientific notation |
| [PMC8345192, Table 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC8345192/#cancers-13-03683-t001) | 3/3 | Table stored separately from the body, plain-language gene set names |
| [PMC6930440, Tables 2 and 5](https://pmc.ncbi.nlm.nih.gov/articles/PMC6930440/#T5) | 2/2 | Repeated column names after each group heading |
| [PMC7185108, Tables 2 and 3](https://pmc.ncbi.nlm.nih.gov/articles/PMC7185108/#t2) | 2/2 | Group labels in the table body and two gene set libraries |
| [PMC9859202, Tables 3 and 6](https://pmc.ncbi.nlm.nih.gov/articles/PMC9859202/#genes-14-00142-t003) | 1/4 | Three unassigned cell-type labels and one separate, explicit result |
| [PMC9596202, Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC9596202/#t2) | 2/2 | Column header inside the table body |
| [PMC7821871, Table 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC7821871/#T2) | 2/2 | MSigDB label, separate Hallmark and Reactome results |

The original four papers contributed 14 exact rows. The next three yielded zero of eight selected rows before the layout changes and eight after. Four additional papers yielded one of ten before further changes and seven after. Across all eleven papers Solvio recovered 29 of 32 selected rows. All nine absent-topic checks returned no rows. Three Table 3 rows in PMC9859202 had blank cell-type cells without explicit row spans. These remain in the denominator as known omissions. The regression check expects Solvio to withhold them. An XML response for another paper (PMC8560390) contained no table markup, so it was outside this parser assessment.

These examples informed development. The results measure selected transcriptions and cannot establish overall retrieval recall, independent expert agreement or interpretation accuracy. The separate browser test uses simulated papers to check point selection, keyboard access, SVG download, follow-up submission, return to the same point after reload and report replay.

A separate live check used Haiku 5.5 through the Anthropic API. It asked whether the selected score in PMC6930440 Table 5 contradicted the score in PMC10284082 Table 1. The model received saved table excerpts from those two public articles. An initial answer rounded one value. A second applied another analysis’s cutoff. After prompt revisions, the final answer preserved the printed estimates, cited both publications and withheld a significance verdict where the excerpt gave no threshold. This repeated question tests the selected-point response only.

Run from the repository root. The first command downloads eleven public XML documents from NCBI. The second reuses the local files.

```sh
uv run -m benchmarks.pathway_tables output/validation/pmc-tables --fetch
uv run --offline -m benchmarks.pathway_tables output/validation/pmc-tables
```

## Public protein intensity check

The input is the public [proDA example table](https://github.com/const-ae/proDA/blob/master/inst/extdata/proteinGroups.txt) described in the [Bioconductor import guide](https://bioconductor.org/packages/devel/bioc/vignettes/proDA/inst/doc/data-import.html). This is a numerical regression check on measured data. It does not reproduce the proDA model or establish biological differences. The 66 comparisons reuse samples and are not independent replications.

Run from the repository root with Node 22.17 or later and base R on the path. Only the download needs network access.

```sh
mkdir -p output/public-qc
curl -fsSL https://raw.githubusercontent.com/const-ae/proDA/master/inst/extdata/proteinGroups.txt -o output/public-qc/proteinGroups.txt
node --experimental-strip-types benchmarks/validate_proteomics.mjs output/public-qc/proteinGroups.txt
```

The validator checks SHA-256 `5f0a7937ef4afb5f07b039ad52062d48fd3c876d09320195e4f2006318659284` before reading the file. The reference script and browser engine independently process the same input. Exclude rows flagged as reverse, contaminant or site-only. Use original row numbers as group IDs to preserve long accession lists. For this source only, treat zero LFQ intensities as missing before log₂ transformation. The interactive workflow expects prepared log₂ values and treats a supplied zero as observed.

Two rows were excluded from the 122-row table during preparation. Across all pairs of 12 three-column groups, Solvio agreed with R on the observed counts for each group and on quartiles for 36 samples. Both implementations tested 2,299 protein-group comparisons and excluded 5,621 for insufficient observations. Compare means, differences, two-sided Welch p-values and per-pair Benjamini–Hochberg adjustments within 1e−12 absolute plus 1e−9 relative tolerance. No values were imputed. The benchmark checks numerical agreement for this input and does not verify exchangeability, independence or the source normalization.

With that file present, build the frontend and run `uv run --group website pytest benchmarks/chat_journey.py -k public_protein` with Chromium installed. The browser test uploads the prepared table through chat with full floating-point precision. It asks “Compare protein abundance in CG4676 versus CG1407”, checks the proposed direction and approval requirement, verifies that editing a sample clears confirmation and compares six sample summaries and all 120 result rows against R (19 tested, 101 excluded). It also checks that saving and reloading the MA plot keeps the original sample headers out of the chart attachment.

## Association and statistical review checks

The frontend suite checks observed and expected plot coordinates and Bonferroni decisions against R on 600 synthetic variants. A separate 50,000-row fixture checks saved ranks. Run `uv run manage.py benchmark_review --offline` for the paired citation cases. The expanded development fixture caught 26 of 26 seeded errors and flagged none of 26 controls. These examples were written alongside the rules. Independent review is still needed.

## Public regional GWAS check

The [locuszoomr example](https://cran.r-project.org/web/packages/locuszoomr/vignettes/locuszoomr.html) contains 1,990 public association results at three selected GRCh37 regions from the [systemic lupus erythematosus study GCST003156](https://www.ebi.ac.uk/gwas/studies/GCST003156). These regions are inappropriate for estimating genome-wide calibration or computing a new study-wide significance cutoff.

Run from the repository root with Node 22.17 or later and base R. The optional final argument writes a four-field summary table plus build and scope for the browser. Omit that argument to rerun verification without creating a file. Existing files are never overwritten by the TSV export.

```sh
mkdir -p output/public-qc
curl -fsSL https://raw.githubusercontent.com/myles-lewis/locuszoomr/main/data/SLE_gwas_sub.rdata -o output/public-qc/SLE_gwas_sub.rdata
node --experimental-strip-types benchmarks/validate_gwas.mjs output/public-qc/SLE_gwas_sub.rdata output/public-qc/lupus-regions.tsv
```

The harness checks SHA-256 `5953e1dc1c23052d43ba309dea7cab19869700b0152607eb3ac82901c4b8d956` before loading. Solvio agreed with R on positions, ranked p-values, observed and expected plot scores and the number of variants within ±50 kb for every record. The allele and beta check covers 1,965 rows. The remaining 25 use I/D shorthand and stay in the positional checks. The TSV omits alleles and effects for all rows. The comparison exercises the numerical implementation on a regional subset. It provides no independent replication of the original association.

To try it in chat, type `/gwas`, choose the TSV, select **GRCh37**, confirm **Regional extract** and plot. Select **Use built-in references** under **Gene annotation and pathway membership**. With the installed versions, 1,135 observed tests overlap 14 genes. The benchmark checks that rs7574865 overlaps STAT4 and that this symbol appears in 14 pathway sets. These counts detect reference drift. They provide no evidence of pathway activity. Find `rs7574865` before saving the chart so that the point remains in the sampled chat view. Open **Investigate in PubMed** and enter “lupus” as the second term. In one live check the agent followed two leads and retained 14 records. Three of four draft statements needed review. Exact identifier matches do not verify a claim. Search results and model decisions vary between runs.

In Chromium, two synthetic gzip files with two million rows each exercised streamed import, full-study annotation and enrichment, exact lookup outside the displayed ranks, alignment and saving a bounded chart. Each file had seven columns and mostly tied p-values. Three identifiers overlapped. The check expected one direct pair, one swap and one ambiguous pair. The alignment CSV contained two million data rows. This tests capacity with sparse overlap. It does not establish typical memory use, validate full-size public studies or measure accuracy across ancestries.

To exercise the genomic report, start the investigation above with **Build a genomic evidence report** checked. After approval, inspect the selected result, symbols, memberships, source passages and open questions. Download Markdown and Replay JSON. Use `uv run manage.py replay_investigation report.json --output reproduced.md` with your JSON filename and compare the Markdown files. Replay keeps the selected measurement and installed reference fingerprints. The ordinary investigation without this option keeps only a link to the measurement in its report methods.

The pathway tests compare one-sided probabilities and adjusted values with R `phyper` and `p.adjust` on fixed membership examples. They test numerical agreement only. Independent validation of mapping coverage and inference under correlated variants remains open.

### Rebuild the offline human references

The web build includes the three compressed assets and manifest in `frontend/src/references`. A normal installation needs no separate downloads. To regenerate from the same releases, run these commands from the repository root.

```sh
mkdir -p output/references
for v in 19 47; do
  curl -fsSL "https://ftp.ebi.ac.uk/pub/databases/gencode/Gencode_human/release_${v}/gencode.v${v}.annotation.gtf.gz" -o "output/references/genes${v}.gz"
done
curl -fsSL https://reactome.org/download/98/ReactomePathways.gmt.zip -o output/references/pathways.zip
uv run deploy/build_references.py
cd frontend
npm test
npm run build
```

The builder checks source SHA-256 digests before processing [GENCODE data](https://www.gencodegenes.org/pages/data_access.html) and [Reactome pathway data](https://reactome.org/license/). It selects protein-coding gene records on primary nuclear chromosomes with unique, supported symbols and coordinates within the selected assembly. It keeps 20,126 symbols for GRCh37 and 20,025 for GRCh38. The pathway file keeps human stable IDs and intersects members with the union of these maps, omitting empty sets. The manifest fingerprints the uncompressed derived files. Review mapping and membership changes and rerun the public benchmark before updating any release.

## Cross-study GWAS benchmark

This check uses two public systemic lupus erythematosus studies, [GCST003156](https://www.ebi.ac.uk/gwas/studies/GCST003156) and [GCST90014238](https://www.ebi.ac.uk/gwas/studies/GCST90014238). The fixed interval is GRCh38 chromosome 2, positions 191,000,000 through 193,000,000 inclusive. No significance filter is applied. The first study also appears in the earlier regional example. The independent numerical reference here is the [GWAS Catalog harmonization](https://www.ebi.ac.uk/gwas/docs/methods/summary-statistics/).

From the repository root, use Bash, curl, gzip, awk, base R and Node 22.17 or later. The downloads total about 700 MB. Store them outside version control. The offline check pins the two extracted tables by SHA-256 after normalizing line endings. A different archive revision requires inspection before changing the hashes.

```bash
set -eo pipefail
mkdir -p output/cross-study
base=https://ftp.ebi.ac.uk/pub/databases/gwas/summary_statistics
extract_region() {
  local file=output/cross-study/$1
  curl -fSL --retry 3 -C - "$base/$2/$1/harmonised/$3-$1-EFO_0002690.h.tsv.gz" -o "$file.tsv.gz"
  gzip -dc "$file.tsv.gz" | LC_ALL=C awk -F '\t' 'NR==1 || ($3=="2" && $4>=191000000 && $4<=193000000)' > "$file.tsv"
}
extract_region GCST003156 GCST003001-GCST004000 26502338
extract_region GCST90014238 GCST90014001-GCST90015000 33493351
node --experimental-strip-types benchmarks/validate_cross_study.mjs output/cross-study/GCST003156.tsv output/cross-study/GCST90014238.tsv
```

Base R retains complete, uniquely identified single-base pairs with unique positions, then independently joins the two tables. In each direction Solvio reads one study in Catalog coding and the other with the submitted allele labels and beta, using Catalog IDs and coordinates for both. It checks every aligned beta against the second study's independently harmonized value with absolute tolerance 1e-12. Direction is checked against the two Catalog betas. The reference-table check compares the same regional allele sets.

| Check | GCST003156 as target | GCST90014238 as target |
| --- | ---: | ---: |
| Regional rows | 3,724 | 3,596 |
| Eligible target rows | 3,328 | 3,386 |
| Target IDs absent from eligible comparison rows | 1,278 | 1,336 |
| Shared IDs | 2,050 | 2,050 |
| Palindromic pairs withheld | 311 | 311 |
| Direct alignments | 1,739 | 1,090 |
| Swapped alignments | 0 | 649 |
| Betas and direction categories matching the reference | 1,739 | 1,739 |

These are two checks of the same 1,739 pairs. They test import, orientation and exclusions. The comparison does not independently establish genome coordinates, participant independence, phenotype comparability or replication. This region did not exercise strand complements or odds-ratio conversion. Those cases have synthetic tests. External scientific review and full-study validation remain open.

For a live check, use the [public regional example](#public-regional-gwas-check) and enable the [optional reference and function lookups](search.md#investigate-a-saved-result). Review all three destinations. The example omits study alleles, so the position check must leave orientation unresolved. Check the exported database summaries separately from numbered literature evidence. Replay the JSON without network access and compare the Markdown bytes.

## Tissue reference and mechanism checks

Solvio ships a compressed local matrix from [Human Protein Atlas v26.0](https://v26.proteinatlas.org/humanproteome/tissue/data#consensus_tissues_rna), [Uhlén et al., Science (2015)](https://doi.org/10.1126/science.1260419). See [source credits](https://www.proteinatlas.org/about/licence) and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The input combines HPA and GTEx tissue RNA measurements. The consensus uses the higher normalized value across sources and, for grouped tissues, the maximum across included sub-tissues.

To rebuild, first obtain the two GENCODE files under [offline human references](#rebuild-the-offline-human-references). Then run from the repository root.

```sh
curl -fsSL https://v26.proteinatlas.org/download/tsv/rna_tissue_consensus.tsv.zip -o output/references/tissue.zip
uv run deploy/build_tissues.py
uv run pytest tests/test_mechanism.py tests/test_orchestrator.py
```

The builder checks the decompressed TSV digest and both gene-map input digests. It keeps 19,467 complete 51-tissue profiles across the union of builds. Each lookup requires a unique protein-coding symbol and matching stable Ensembl gene ID in the selected GENCODE release. The matrix stores the original values by tissue in alphabetical order. The display sorts by decreasing nTPM with alphabetical tie breaks. Solvio verifies its checksum before use.

Use the [public regional check](#public-regional-gwas-check) with rs7574865, enter “systemic lupus erythematosus” and select [Compare biological hypotheses](search.md#compare-biological-hypotheses). Inspect the approval screen, the source records, all tissue values and the evidence needed to distinguish each hypothesis. Verify that the replay reproduces the exported Markdown without live services. In a development run the search retained eight distinct GWAS Catalog publication IDs with the exact normalized trait label and three eligible UniProt partners. Live source data and the agent's follow-up choices vary. These counts check the retrieval path only.

Automated checks cover near-matching identifiers, phenotype-label specificity, alerts, duplicate studies, unsupported mappings, ambiguous protein matches, species filters, blocked destinations, missing data and replay. Independent human assessment of phenotype relevance, explanation quality and evidence grades remains open.

## Publication relevance benchmark

The [CLEF TAR 2017 test collection](https://github.com/CLEF-TAR/tar/tree/dbc13d02bb3e2f8ebc90e62ff47f5eb591e5ca20/2017-TAR/testing) supplies external judgments from diagnostic accuracy reviews. As described in the [task overview](https://strathprints.strath.ac.uk/62724/1/Kanoulas_etal_CEUR_2017_CLEF_2017_technologically_assisted_reviews_in_empirical_medicine_overview.pdf#page=4), a positive abstract judgment includes papers assessed at full text that were subsequently excluded. Final inclusion is a separate outcome.

The [benchmark](../benchmarks/relevance.py) uses short queries written from review titles. Each query requests records with abstracts published from 1900 through 2016. Within the first 9,999 PubMed hits in relevance order, take up to 48 records with judgments for that review. Ignore unjudged papers. Apply the same publication and excerpt checks to both rankings. The ranking function receives no inclusion decisions. Join the labels after sorting and score the first six. These are topic–paper counts. The same paper can have different relevance to different questions.

| Topic set | Candidates | Advanced to full text | PubMed top six | Solvio top six | Solvio top 12 | Solvio top 24 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Eight exploratory reviews | 362 | 43 | 7 | 10 | 19 | 30 |
| Six held-out reviews | 256 | 49 | 7 | 16 | 23 | 36 |

| Topic set | Finally included in candidate pools | Included in PubMed top six | Included in Solvio top six |
| --- | ---: | ---: | ---: |
| Exploratory | 16 | 5 | 3 |
| Held out | 23 | 4 | 11 |

Solvio missed 33 of 49 abstract positives on the held-out topics, and 20 of its 36 selections did not advance. An experimental equal-weight reciprocal rank blend with offset 10 found 14 abstract positives on the exploratory topics and 10 on the held-out topics. It remains a benchmark comparator. The narrower six-paper selection can miss important findings even when the query succeeds. Inspect the wider list for decisions requiring thorough coverage.

These results describe a fixed, small sample conditioned on retrieval and the availability of judgments. They do not measure end-to-end recall, model-generated query quality, agreement between reviewers, or the correctness of a synthesis. The six additional topics were evaluated after the comparison methods were chosen. Treat both sets as regression cases for future work. Use new questions and independent adjudication for further claims.

### Repeat the screening comparison

The [manifest](../benchmarks/relevance_pools.json) stores PubMed order and metadata hashes. The first two commands download the pinned judgments and missing records into the ignored output directory. No model, credentials or study files are required.

```sh
uv run -m benchmarks.relevance --collect
uv run -m benchmarks.relevance --collect --holdout
uv run -m benchmarks.relevance
uv run -m benchmarks.relevance --holdout
```

The last two commands work offline. Inspect `output/relevance/audit.json` and `output/relevance/holdout.json` for ordered PMIDs, shortlist changes, false matches and missed abstract positives. Changed publication metadata stops the fixed replay. Use `--fresh --collect` with either set to run new queries in a separate cache. PubMed indexing, text and relevance order can change.

### Batched screening benchmark

Four additional diagnostic reviews from the same [CLEF TAR collection](https://github.com/CLEF-TAR/tar/tree/dbc13d02bb3e2f8ebc90e62ff47f5eb591e5ca20/2017-TAR/testing) test model screening. The [candidate manifest](../benchmarks/screening_pools.json) freezes the questions, terms, PubMed order and hashes. Each query yielded 48 judged candidates under the retrieval rules above. Each model received the question and up to 24 ranked papers in three batches. It received no review labels. The [replay](../benchmarks/screening.py) checks the prompt and numbered passages, validates saved decisions, reproduces selection and then joins the independent judgments.

| Review | Advanced / finally included in 48 | Usable assessments of 24 | Advanced / finally included in six selected |
| --- | ---: | ---: | ---: |
| CD009372 · Vascular malformations on brain imaging | 8 / 6 | 24 | 5 / 4 |
| CD009647 · Water-loss dehydration in older adults | 10 / 4 | 22 | 3 / 2 |
| CD010173 · Oral cancer screening | 5 / 2 | 21 | 1 / 1 |
| CD010783 · Cognitive assessment and progression to dementia | 1 / 0 | 24 | 1 / 0 |
| Total | 24 / 12 | 91 | 10 / 7 |

The initial ranking put 17 of 24 advanced papers and 9 of 12 included papers inside the screening budget. The model marked 22 of 91 usable assessments as direct matches. Of those 22, reviewers advanced 12 and ultimately included 9. Three possible direct matches fell outside the answer, including two finally included papers. Further reading exposes these as leads. Three other finally included papers never reached screening. A zero in the candidate pool says nothing about the full review.

| Development run | Usable assessments of 96 | Advanced among 24 selected | Finally included among 24 selected |
| --- | ---: | ---: | ---: |
| PubMed order | — | 1 | 0 |
| Topic ranking | — | 4 | 2 |
| ergo:cloud during gateway failures | 16 | 7 | 4 |
| glm-5.3-flash:cloud with default reasoning | 8 | 4 | 2 |
| Flash with reasoning disabled for structured calls | 80 | 8 | 4 |
| [Flash general screening replay](../benchmarks/screening_baseline.json) | 83 | 14 | 7 |
| [Flash diagnostic guidance replay](../benchmarks/screening_decisions.json) | 91 | 10 | 7 |

The first attempts exposed gateway failures and exhausted generation budgets. The last two runs used the same structured call settings and response validation. Diagnostic guidance yielded more usable responses but fewer advanced papers in the answer. One run per configuration cannot separate prompt effects from model variability. These are development cases with independently sourced labels. We adjusted the implementation after seeing results. No independent reader graded the quotations, contradictions or conclusions. The benchmark cannot establish clinical accuracy or replace independent full-text review.

Use the first command once to fetch public records and judgments. Replays need no model or service after collection. A changed record, prompt or judgment file stops replay. The audit JSON under `output/relevance/screening/` lists PMIDs missed at each stage. The final selection omissions include misses from earlier stages.

```sh
uv run -m benchmarks.screening --collect
uv run -m benchmarks.screening --baseline
uv run -m benchmarks.screening
```

To repeat with a configured cloud route, use a new decisions file. Running again with the same path resumes saved batches including failures. This sends public titles and numbered abstract passages to the selected provider.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_MODEL=glm-5.3-flash:cloud uv run -m benchmarks.screening --live --decisions output/relevance/screening/repeat.json
```

## Retrieval and adaptive screening

Two experiments use [independent review decisions](https://github.com/CLEF-TAR/tar/tree/dbc13d02bb3e2f8ebc90e62ff47f5eb591e5ca20/2017-TAR/testing) on the same four development topics. They answer different questions.

**Does the search retrieve more eligible papers?** The [paired PubMed searches](../benchmarks/term_recall.json) kept up to 48 relevance-ranked PMIDs per topic, with a common publication cutoff of 2016. Out of 192 returned citations in each arm, alternate terms raised the number with known judgments from 55 to 68. The number advanced to full-text review rose from six to seven. Both searches recovered only three finally included papers. The remaining unjudged papers have unknown relevance. More matches alone cannot demonstrate improved recall.

**Does screening deeper help once the papers are available?** The [adaptive replay](../benchmarks/screening_adaptive.json) used the earlier fixed pools of 48 judged papers per topic. These pools differ from the live search results. Alternative terms moved the number of finally included papers reaching the first 24 screening slots from nine to ten out of twelve. Selecting six papers solely by word overlap with alternatives retained one finally included paper across all topics, down from two without alternatives. Single searches therefore favor literal matches among otherwise comparable papers.

All four topics triggered extended screening with `glm-5.3-flash:cloud`. Seven papers with alerts or identifier conflicts stayed out of the model input. Of 185 attempted papers, 177 received usable assessments. Comparing the first three batches against all available batches of the **same run** isolates the extra screening within this sample.

| Screening per topic | Total model calls for screening | Retained across four answers | Advanced among retained | Finally included among retained |
| --- | ---: | ---: | ---: | ---: |
| First 24 | 12 | 24 | 11 of 24 | 6 of 12 |
| Up to 48 | 24 | 24 | 11 of 24 | 8 of 12 |

One additional included paper appeared in further reading. These results describe a small development set. They cannot establish systematic coverage or the typical cost of an investigation.

## Conclusion accuracy

The [synthesis benchmark](../benchmarks/conclusions.py) supplies fixed evidence directly to the investigation answer generator. This isolates writing the conclusion from search, screening and later citation review. The selected model was `ergo:cloud`. No reference labels or review conclusions were passed to the model.

**Single-study decisions.** We selected two disjoint sets from expert-annotated [PubMedQA](https://aclanthology.org/D19-1259/) using a stable hash and six examples per label per set. The model received the question and the usual clipped evidence excerpt from the contexts, with the paper's conclusion withheld. We requested a leading Yes, No or Maybe. Failed and unparseable responses count as misses. Guidance changed after the development run. Both runs matched 9 of 18 labels. The [recorded decisions and answer hashes](../benchmarks/conclusion_scores.json) distinguish the two runs.

| Held-out expert label | Answered Yes | Answered No | Answered Maybe |
| --- | ---: | ---: | ---: |
| Yes | 1 | 0 | 5 |
| No | 0 | 3 | 3 |
| Maybe | 1 | 0 | 5 |

Eight of twelve definite labels received Maybe. All 18 answers cited the supplied paper. Citation presence does not establish correct interpretation. This small, balanced sample measures agreement with the published label, including possible differences in interpretation or missing information. It cannot measure accuracy across research questions generally. Prior model exposure to public records is unknown.

**Multi-study comparisons.** We supplied all finally included papers available in each frozen pool. Three topics had multiple records. The fourth had none. These checks compare the revised answers with independently authored review conclusions. The reviews cover more evidence, sometimes from a later update. These are qualitative checks on repeated development topics without independent human grading of Solvio's answers.

| Reference review | Supplied records | What needs attention |
| --- | ---: | --- |
| [Vascular imaging](https://doi.org/10.1002/14651858.CD009372.pub2) | 6 | The answer captured the overall direction and lack of a direct comparison. It omitted how verification and retrospective designs could inflate accuracy. |
| [Dehydration assessment](https://www.cochrane.org/evidence/CD009647_clinical-symptoms-signs-and-tests-identification-impending-and-current-water-loss-dehydration-older) | 4 | The answer acknowledged small cohorts and changing thresholds. Its emphasis on ruling in dehydration from one sign risks overstating consistency across studies. |
| [Oral screening](https://www.cochrane.org/evidence/CD010173_what-are-most-accurate-tests-screening-cancer-mouth-oral-cancer-and-conditions-may-lead-oral-cancer) | 2 | The answer identified incomplete verification but generalized across dissimilar measures. The literal check flagged a percentage calculated from sensitivity. Separate derived quantities from reported values. |

Across the three revised syntheses, seven of seven detected long quotations matched cited excerpts and 23 of 24 checked percentages appeared in cited text. These checks use literal matching within the cited excerpts. They cannot assess omitted findings, bias, causality or whether a number describes the right group. Before beta, use blinded reviewers to grade these separately on fresh topics.

### Reproduce the checks

After collecting the screening pools above, fetch and checksum the public question set once with `--collect`. The remaining replays use local caches and saved decisions. The conclusion replay checks the corpus and recalculates label agreement. Rechecking exact quotations requires local generated answers.

```sh
uv run -m benchmarks.term_recall
uv run -m benchmarks.screening --adaptive
uv run -m benchmarks.conclusions --collect
uv run -m benchmarks.conclusions --held-out
```

For a fresh search use `uv run -m benchmarks.term_recall --live`. PubMed rankings can change. The commands below send public excerpts to configured cloud models. Choose fresh filenames after changing prompts or models. Supply the same answer file without `--live` to rescore it. The local `.packet.json` contains questions, evidence and answers without expected labels. Keep the separate `.scores.json` away from reviewers until grading is complete.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_MODEL=glm-5.3-flash:cloud uv run -m benchmarks.screening --adaptive --live --decisions output/relevance/screening/repeat-adaptive.json
SOLVIO_CLOUD_ONLY=1 SOLVIO_MODEL=ergo:cloud uv run -m benchmarks.conclusions --held-out --live --run output/relevance/qa/repeat.json
```

## Blind second reading

We tested two Ollama cloud models on 36 additional [PubMedQA](https://aclanthology.org/D19-1259/) questions. We used two sets of 18 balanced by reference label. These are the third and fourth blocks of six per label in the original hash order. The sets are disjoint from each other and from the 36 questions above. Public questions may have appeared in a model's training data.

Both models received the same excerpts and questions, without conclusions or reference decisions. The answer generator ran separately from a [second reading](../solvio/conclusion_check.py) that saw only the question and numbered passages. It could select results and a passage indicating limitations. The comparison uses the first explicit Yes, No or Maybe in the opening position. Missing answers and unparsed openings count as misses. The separate citation review in chat can also flag unresolved support. This benchmark measures direction separately from that review.

**First set.** The earlier prompt matched 12 of 18 reference labels on each model. A longer instruction with detailed rules fell to 9 on `ergo:cloud` and 8 on `glm-5.3-flash:cloud`. Three longer-prompt Ergo responses opened with wording such as “No clear difference” that the strict scorer did not classify. Six longer-prompt GLM responses reached the output limit, up from one. Those are different failures from an explicit wrong label. We dropped the longer instruction.

**Confirmation set.** We retained the earlier guidance and added a short instruction to lead with the study result, check polarity and distinguish primary from secondary endpoints. Both default routes returned parseable answers for every question. The table compares each model's own separate reading with its draft.

| Model and answer reasoning | Draft matches out of 18 | Checks with a direction and result | Disagreements | Draft errors flagged by disagreement | Same incorrect label in both passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| ergo:cloud · default | 10 | 18 | 2 | 2 | 6 |
| glm-5.3-flash:cloud · default | 11 | 14 | 3 | 2 | 4 |
| glm-5.3-flash:cloud · off | 7 | 14 | 4 | 4 | 5 |

The GLM reasoning-off run returned Maybe on 17 questions. It reused the same blind checks as the default run. Four GLM checks were unavailable. In the offline cross-model comparison, the Ergo check flagged one incorrect default GLM answer but agreed with six other incorrect answers. The GLM check flagged two incorrect Ergo answers and disagreed with one correct answer. The app keeps the question on the approved answer route. Cross-model comparisons here combine independent saved outputs offline.

These small batches show why a second reading should raise questions and preserve passages. It must never promote a claim to verified on agreement alone. Different sets preclude a before-and-after claim for the final guidance. These results do not establish an accuracy gain, clinical validity or the correctness of multi-study syntheses. External readers still need to grade claim support and uncertainty on new investigations.

### Replay and repeat

The [frozen runs](../benchmarks/blind_scores.json) store case identifiers, categories, passage numbers and hashes. They omit publication text and generated answers. After the public question cache is populated, replay both sets without network or model calls.

```sh
uv run -m benchmarks.blind_reading
uv run -m benchmarks.blind_reading --confirmation
```

To generate new answers and checks, use distinct paths for each route and prompt revision. These commands send the public test questions and excerpts to the configured cloud model. The check reads the answers file locally only after the separate generation step. Replace `--live` with `--readings` in the second command to score existing files offline. The answer command also supports `--fresh` for the first set, paired with omitting `--confirmation` from the check command.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_MODEL=ergo:cloud uv run -m benchmarks.conclusions --confirmation --live --run output/relevance/qa/new-answers.json
SOLVIO_CLOUD_ONLY=1 SOLVIO_MODEL=ergo:cloud uv run -m benchmarks.blind_reading --confirmation --live output/relevance/qa/new-checks.json --answers output/relevance/qa/new-answers.json
```

## Evidence before synthesis

See the [six-model comparison](model-comparison.md) for scores on the same 60 questions, interrupted responses, separate second readings and controlled reviewer checks. Ergo and Opus ran only the passage selection and synthesis arm on these questions, so we cannot measure the effect of adding selection for those models.

The [paired evaluation](../benchmarks/evidence_first.py) compares the investigation writer with and without a preliminary call to select result passages. Both arms retain the same original excerpt. The second arm adds the selected passages and interpretation guidance when available. This comparison measures their combined effect. An invalid selection leaves the original evidence available. Neither arm sees expert answers, rationale labels or the other arm's output.

- [PubMedQA](https://aclanthology.org/D19-1259/) contributed 36 new expert-labelled questions, 12 each for Yes, No and Maybe, after excluding the 72 questions in the earlier four blocks. The writer sees the question and abstract context without the authors’ concluding answer.
- [SciFact](https://aclanthology.org/2020.emnlp-main.609/) contributed 24 development claims with a single annotated abstract, split evenly between support and contradiction. Solvio received the abstract without the title, using its publication excerpt format. The fixed selection uses distinct documents, excludes long or empty excerpts and applies a topic filter. The [public annotations](https://github.com/allenai/scifact) stay outside the model input.
- Both arms request a short answer starting with Yes, No or Maybe. A Maybe on a two-class SciFact item scores as incorrect. The labels assess agreement on direction, without grading the full explanation. Unseen means unused in our earlier comparisons. Training exposure is unknown.

### Cloud results

All four models returned a parseable answer to each of the 60 questions in both conditions. GLM and Kimi used the Ollama cloud gateway at default effort. We resumed only the 68 requests initially blocked by the gateway quota. Claude Haiku and Sonnet used the Anthropic API at [high effort](https://platform.claude.com/docs/en/build-with-claude/effort) for synthesis and default effort for passage selection. The unassisted baseline and original extraction use the prompts in commit `8123c56`.

| Model | Correct without selection | Correct with selection | PubMedQA with selection | SciFact with selection | Corrected / newly wrong |
| --- | ---: | ---: | ---: | ---: | ---: |
| GLM 5.4 | 38/60 | 39/60 | 21/36 | 18/24 | 3 / 2 |
| Kimi K3.1 Pro | 38/60 | 38/60 | 19/36 | 19/24 | 3 / 3 |
| Claude Haiku 5.5 | 32/60 | 35/60 | 16/36 | 19/24 | 3 / 0 |
| Claude Sonnet 5.5 | 36/60 | 37/60 | 19/36 | 18/24 | 2 / 1 |

A valid selection can explicitly indicate no direct result. A covered SciFact rationale contains all sentences from at least one annotated set, with extra sentences allowed. The last column requires both that coverage and the correct direction. Failed extraction still counts in the answer comparison because the writer retains the original excerpts.

| Model | Valid selections | At least one result | SciFact rationale covered | Rationale and direction correct |
| --- | ---: | ---: | ---: | ---: |
| GLM 5.4 | 56/60 | 55/60 | 15/24 | 10/24 |
| Kimi K3.1 Pro | 40/60 | 39/60 | 11/24 | 10/24 |
| Claude Haiku 5.5 | 46/60 | 44/60 | 11/24 | 9/24 |
| Claude Sonnet 5.5 | 60/60 | 59/60 | 17/24 | 12/24 |

Sonnet’s initial extraction run gave Maybe on 19 definite references, a definite answer on three Maybe references and the opposite direction on one claim. In some cases the excerpt lacked a comparator or measured a different endpoint. A label disagreement alone cannot establish that a stronger claim would be justified.

### Revised extraction and interpretation

We reran the extraction and writing steps on both direct Claude routes. The writer now distinguishes a measured comparison from a broader causal claim and checks the overall result against subgroup findings. Source-linked language checks highlight possible interpretation problems. The selector looks for sentences connecting measurements to a claim. [Structured output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) constrains its response format. Solvio independently checks every selected passage against its source.

We reused each model’s original baseline and compared the two versions of its extraction and writing steps. Every revised answer returned a parseable label.

| Revised route | Valid selections | At least one result | PubMedQA correct | SciFact correct | Rationale covered | Rationale and direction correct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5 | 60/60 | 59/60 | 15/36 | 18/24 | 19/24 | 14/24 |
| Sonnet 5.5 | 60/60 | 59/60 | 20/36 | 18/24 | 19/24 | 15/24 |

Sonnet moved from 37 to 38 matches. One incorrect answer became correct and one reversal changed to Maybe, which still disagreed with the reference. Haiku recovered all 14 invalid selections but dropped from 35 to 33 matches. Both regressions changed No to Maybe while still reporting a nonsignificant finding. The revised answers had no direct Yes/No reversals on either route. A direct answer about what the analysis detected and appropriate caution about what the result rules out are both important. The next evaluation should grade them independently.

Metered token estimates were $1.82 for the original Sonnet comparison and $1.09 for its retest, using [Sonnet rates](https://platform.claude.com/docs/en/models/sonnet-5-5/overview). Haiku cost approximately $0.19 and $0.11 respectively at [short-prompt rates](https://platform.claude.com/docs/en/models/haiku-5-5/overview). Each original comparison used 180 calls and each retest used 120. These costs exclude retrieval, screening, citation checks and the separate reading.

A separate offline check excluded those 24 SciFact claims and documents. On 162 further annotated claim–document pairs, at least one complete rationale per pair could pass the passage filters within three IDs when given the annotations. This tests whether the selection rules make the task possible. It measures neither autonomous selection nor scientific accuracy.

These results do not establish an accuracy gain. We used these questions to diagnose the original run, so the revision comparison is a regression test on familiar examples. A single generation per arm cannot distinguish sampling variation from an effect of the change. This test supplies one article per question. It cannot establish retrieval recall, clinical reliability, or the quality of multi-study synthesis. The next checks are to repeat on new questions and independently grade complete explanations, including overconfident answers and missed counterevidence.

### Reproduce the comparison

The [saved predictions](../benchmarks/evidence_first_scores.json) contain answer labels, hashes, result IDs and service failures. They omit generated prose and publication text. The first command downloads both public datasets if needed and checks their hashes. The second replays the scores from cache without model calls.

```sh
uv run -m benchmarks.evidence_first --collect
uv run -m benchmarks.evidence_first
```

The replay labels the original extraction protocol `initial` and the revision `checked`. It compares revisions only when the baseline answer hashes match. For a fresh paired run, use the same cloud route, settings and code revision for both commands. For the Ollama runs the configured reasoning levels were `off,on` and the requested effort was `default`. For direct Anthropic comparisons use the [server provider settings](models.md#configure-multiple-providers), a 32,768-token context window and `--effort high` on both live commands. High effort applies to synthesis. Passage selection uses the provider default. Keep the raw output in the ignored evaluation directory. Each arm saves progress after each question. After a rate limit, resume with the same command once quota is available. Solvio retries rate-limited or missing cases and retains the other responses. The last command accepts repeated pairs and writes a new compact file.

```sh
export SOLVIO_CLOUD_ONLY=1
uv run -m benchmarks.evidence_first --live output/relevance/qa/before.json
uv run -m benchmarks.evidence_first --extract --live output/relevance/qa/after.json
uv run -m benchmarks.evidence_first --pair output/relevance/qa/before.json output/relevance/qa/after.json --save output/relevance/qa/paired.json
```

To replay the six-model table offline, use the same public data cache and run `uv run -m benchmarks.model_comparison`. The replay checks both the input fingerprint and every case ID. It scores the four earlier Ergo blocks separately.

To repeat just the Ergo extraction and synthesis run, use a new output path. The first command sends the public inputs to Ollama's cloud route. The second checks the selections against the original passages and prints labels, result IDs and answer hashes without publication text or generated prose.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=ollama SOLVIO_MODEL=ergo:cloud uv run -m benchmarks.evidence_first --extract --workers 3 --live output/relevance/qa/ergo-repeat.json
uv run -m benchmarks.model_comparison --compact output/relevance/qa/ergo-repeat.json
```

### Distinguishing study findings from broader uncertainty

We tested whether the writer could answer the question at the scope studied, then explain which broader conclusions remained uncertain. The main failure to watch was turning a result for one subgroup into a definite answer for the entire population. These tests used `ergo:cloud` through Ollama at default effort throughout, matching the original complete run. Each arm received the same public excerpts without reference labels. No extra inference call is needed in chat.

**Investigation replay.** We held all 60 questions and the complete saved passage selections fixed, including failed selections. Only the writing step ran again. The first revision separated the observation from generalizability. The second asked for the direction in the setting tested, followed by the evidence and then the limitations.

| Writer instructions | Total matches | PubMedQA | Maybe on a definite PubMedQA question | Correct Maybe | SciFact | Direct Yes/No reversals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 32/60 | 14/36 | 18/24 | 8/12 | 18/24 | 3 |
| First revision | 33/60 | 15/36 | 17/24 | 8/12 | 18/24 | 0 |
| Finding first | 36/60 | 17/36 | 14/24 | 7/12 | 19/24 | 0 |

The final investigation run gained five matches and lost one. All three previous reversals became Maybe. On SciFact the number of Maybe answers rose from three to five, and correct labels with complete rationale coverage stayed at 14/24. Only the PubMedQA subset had uncertain reference answers.

**Research chat.** We sampled the next ten PubMedQA questions per label after excluding the earlier 72 and the shared 36. A single supplied abstract stood in for retrieval. We alternated which prompt ran first across questions, with no history, draft or separate extraction. On this set the new guidance lost five previously correct Maybe answers. We therefore added a scope check in chat that asks whether qualifying a direct answer changes the population or outcome, then repeated the revised arm on all 30 cases. We tested that final prompt against the original on another eight questions per label, excluded from all previous blocks. No further changes were made using the confirmation results.

| Set | Instructions | Total matches | Maybe on a definite question | Correct Maybe | Unparsed |
| --- | --- | ---: | ---: | ---: | ---: |
| Development | Original | 16/30 | 11/20 | 8/10 | 1 |
| Development | Finding first | 18/30 | 4/20 | 3/10 | 1 |
| Development | With scope check | 20/30 | 5/20 | 6/10 | 1 |
| Confirmation | Original | 11/24 | 8/16 | 4/8 | 1 |
| Confirmation | With scope check | 10/24 | 5/16 | 2/8 | 1 |

We withheld this change from regular research chat. In confirmation, the new instructions gained two matches, lost three and introduced two direct reversals. For example, one answer interpreted a question about any association as asking about an increase. A decrease can support the former while contradicting the latter. The review panel now highlights the comparison direction when the two readings disagree between Yes and No.

**Investigation confirmation.** We retained the finding-first guidance only for orchestrated investigations. We tested the original and revised investigation writers on a further 24 disjoint PubMedQA questions, eight per reference label. We extracted passages once per question and reused them in both arms, alternating the order of the two writers. The original used the instructions from `4c60045`. The revised writer gained three matches and lost one.

| Investigation writer | Total matches | Yes | No | Maybe | Maybe on a definite question | Direct Yes/No reversals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 15/24 | 4/8 | 6/8 | 5/8 | 6/16 | 0 |
| Finding first | 17/24 | 6/8 | 6/8 | 5/8 | 4/16 | 0 |

All 24 answers in each arm were parseable. Matching the uncertain reference on five of eight questions still leaves three cases in which the writer chose a definite answer.

The scorer counts only a recognizable opening label and treats unparsed answers as misses. A qualified answer can differ from the reference even if it describes the excerpt faithfully. These small, balanced samples measure label agreement. They do not grade clinical appropriateness, retrieval, complete explanations or generalization to other models. The investigation and research chat tests used different prompts, so keep their scores separate.

After [preparing the public cache](#reproduce-the-comparison), run `uv run -m benchmarks.conclusion_scope` to replay the [saved decisions](../benchmarks/conclusion_scope_scores.json) offline. The replay checks input fingerprints, question IDs, route settings and the retained investigation result IDs.

### Blinded model checks of investigation reports

The public report benchmark exercises the chat API, worker checkpoints, approved PubMed searches, synthesis, citation checks, second reading and report download. It uses a disposable database. The three question pairs cover blood pressure trials, patient positioning trials and observational versus randomized evidence on coronary outcomes. These are familiar regression cases.

On one run with `ergo:cloud`, all three reports completed both rounds. Solvio retrieved and cited all six target papers across the reports. All 19 citation references resolved to records. Only two target papers contributed a statement accepted into the findings section. Two other targets carried correction alerts. The reports kept those records available for inspection. Every exported report regenerated with its original digest.

For a separate check, `kimi-k3.1-pro:cloud` and `deepseek-v4.1-flash:cloud` received only the 18 cited statements and their associated excerpts in batches of up to three. They did not see Solvio's judgments, the reference list, other answers or each other's labels. Both gave a decision on 15 statements. They agreed on 13, supporting 12 and flagging one. The readings differed on two, including one statement Solvio had accepted. At least one reader skipped each of the other three.

Solvio accepted two of the 12 jointly supported statements. The other ten warrant inspection. Some joined design details and multiple outcomes in one claim. Others came from flagged publications. A reader can find literal support in an excerpt without seeing a later correction. Agreement between models cannot establish scientific correctness or replace independent expert review. This check covers cited claims only. It cannot assess missing evidence or the adequacy of the overall comparison.

The run exposed split comparisons at “vs.”, equivalent decimal notation for p-values and an interrupted citation check on a subsequent run. The final two-round positioning retest retrieved and cited both target papers. Each contributed an accepted finding. Three citation checks still raised numeric warnings and seven records had no validated passage selection. This single retest used a different set of retrieved papers and newly generated text. It does not establish an accuracy improvement.

A separate offline regression streamed 60 saved Opus answers through the OpenAI-compatible parser in nine-character chunks with a normal stop marker. Four contained a gateway interruption message, including two after partial text. The parser rejected all four and preserved the other 56. Counting interrupted answers as misses reduced the matching labels from 41 to 40 out of 60. This exercise tested detection. Controlled worker and browser tests separately injected interruptions to check recovery and accounting.

To repeat with configured cloud routes, use new output directories. The first command sends the built-in public questions through Solvio. The second explicitly sends the cited claims and excerpts from those runs to two additional models. Use only public benchmark output. These calls can incur charges. Regular chat does not send evidence to these additional routes.

```sh
SOLVIO_CLOUD_ONLY=1 uv run benchmarks/run_reports.py --route default --output output/reports-new
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.report_readers output/reports-new --live kimi deepseek --output output/reports-new/checks
uv run manage.py benchmark_reports output/reports-new --blind --reviews output/reports-new/checks/reader-1.json output/reports-new/checks/reader-2.json
```

The last command works offline. Each review packet includes the evidence, a version identifier and model decisions. An invalid batch counts as skipped. The evaluator rejects a changed packet or mismatched report version. Store the outputs privately.

### Claim recovery and cross-study comparisons

The revised citation review can identify an exact result inside a statement that still needs review. Applying the rule offline to the three earlier saved reports surfaced four result sentences across three held statements in the positioning comparison. No statement changed verdict. All three original reports still reproduced their saved digests.

Two public question pairs were repeated with `ergo:cloud` via PubMed and checked by `kimi-k3.1-pro:cloud` and `deepseek-v4.1-flash:cloud`. Each row below is a separate run. The blinded readers assessed cited statements against the supplied excerpts. Repeated statements in successive rounds count separately.

| Two-round run | Target papers cited | Target papers in accepted findings | Cited statements accepted | Joint ratings | Accepted statements both readers supported |
| --- | ---: | ---: | ---: | ---: | ---: |
| Positioning | 2/2 | 2/2 | 6/7 | 7/7 | 6/6 |
| Coronary comparison, initial | 2/2 | 0/2 | 0/6 | 3/6 | None accepted |
| Coronary comparison, revised | 2/2 | 0/2 | 1/5 | 5/5 | 1/1 |

Both readers supported the held positioning statement as well. Inspection showed that a trailing citation and the next sentence shared one assessment. New answers separate these sentences. The original score retains the old boundaries. The second search retrieved the earlier trial again, so a separate controlled worker test covers reuse when a paper is absent from the new results.

Both coronary reports flagged opposing estimates. The earlier paper had a correction notice. In the first run the model discussed a different review in its place. After the approval preview began identifying withheld papers by title, the answer identified the missing comparison and requested verification of the notice. The accepted estimate came from a secondary source. The primary paper still had no accepted statement. The readers supported three held statements in the revised run. The check did not establish the scope of the correction.

The revised coronary run lost all six second-round extractions and the second reading was unavailable. Running the subsequent Results section fallback offline on those saved abstracts found four candidate sentences, including the primary paper's 466-character estimate list. Their effect on a new synthesis remains unmeasured. These familiar questions and model judgments do not establish clinical validity, assess uncited omissions or grade the comparison as a whole.

To repeat one case, pass the same `--case position` or `--case coronary` option to all three commands above. Use a fresh directory for each run. A packet for a single case cannot be scored against the whole set.

### Complete answers on new questions

Two [new question pairs](../benchmarks/conclusion_questions.json) ask for a primary trial result, then a comparison against a different intervention or delivery schedule. The first pair concerns colorectal cancer mortality in [NordICC](https://pubmed.ncbi.nlm.nih.gov/36214590/) and [PLCO](https://pubmed.ncbi.nlm.nih.gov/22612596/). The second concerns overall fractures in [VITAL](https://pubmed.ncbi.nlm.nih.gov/35939577/) and [D-Health](https://pubmed.ncbi.nlm.nih.gov/37011645/). These questions were new to this benchmark at the first run. Repeats after inspecting failures are regression checks.

The [evaluator](../benchmarks/conclusion_readers.py) checks whether each requested ratio, confidence level and both bounds appear together in a selected source passage. It separately checks for the estimate and interval in an answer sentence citing the requested primary paper. The reference values stay out of the agent and reviewer prompts. These checks cannot establish whether the text describes the correct endpoint.

Two other cloud models read both questions, the full answers and the retrieved excerpts for cited and target papers. They do not see the writer’s identity, citation verdicts, reference values or each other’s grades. Each grades coverage, attribution, numbers, comparative reasoning and uncertainty. Passing requires both target intervals with citations and agreement on all five dimensions. A missing round, unavailable grade or uncertain judgment cannot pass. These models can share errors. This is a small engineering check with no human adjudication.

| Completed run with ergo:cloud | Target papers retrieved and cited | Correct interval extracted | Interval with same-sentence primary citation | Target papers contributing an accepted finding |
| --- | ---: | ---: | ---: | ---: |
| First run | 2/4 | 2/4 | 2/4 | 2/4 |
| Revised named-study searches | 4/4 | 4/4 | 3/4 | 2/4 |
| Reserved comparator slots and revised answer instructions | 4/4 | 4/4 | 4/4 | 3/4 |

The first run missed both fracture papers despite resolving every citation number. A repeat also exposed a report export failure when a carried article lacked publication type metadata. That incomplete attempt produced no report pair. After the metadata fix, one follow-up lost the earlier comparator when 12 fresh records filled the available places. The final screening follow-up retained the earlier trial as source 19 alongside 18 new records. Two linked corrections on other records had reciprocal PubMed links but no notice abstracts. Their impact remains unknown. A targeted extraction retry on two other papers yielded no additional passages.

The [saved reader grades](../benchmarks/paired_conclusion_scores.json) contain hashes and decisions without article text or answers. The first review attempts exhausted the generation limit. The completed checks used an 8,192-token output allowance per judgment. On the reserved-comparator run Kimi and DeepSeek both passed attribution, numbers, comparison and uncertainty on both pairs. Both failed coverage on both pairs. **Neither investigation passed the whole-answer test.** The rubric combines outcomes, comparators and time frames into one coverage score. The reader labels do not identify the specific omission. Independent human review and more granular checks remain necessary.

One fracture estimate in the reserved-comparator run was cited correctly in chat but held during report review. The answer combined dose and outcome, which appeared in separate passages. The citation checker also flagged journal decimal punctuation. A subsequent offline check covers centered decimal points. It leaves the requirement to verify measurements together unchanged. The table reports the actual saved verdicts. A paper may contribute an accepted statement on a different endpoint, so that last column alone does not measure answer quality.

### Answer coverage and report findings

A regression run used the same four public questions, live PubMed, ergo:cloud and the same two blinded cloud readers. Both readers passed both pairs on all five dimensions. Three early-stop checks found no further lead. The other round used its two searches through the ordinary planner. The draft check added one cited follow-up sentence from a retained abstract. Tests with controlled records separately exercise a gap check that leads to an additional search and a pause for approval.

The offline evaluator now checks whether each requested estimate and interval appears in an accepted statement citing the primary paper in the requested round. This uses the report's support decisions, including holds and publication alerts. It leaves the original whole-answer score unchanged.

| Run | Primary papers contributing any accepted finding | Requested intervals cited in chat | Requested intervals in accepted findings | Pairs passing both readers and interval checks |
| --- | ---: | ---: | ---: | ---: |
| Reserved comparator slots | 3/4 | 4/4 | 2/4 | 0/2 |
| Revised synthesis and coverage checks | 4/4 | 4/4 | 3/4 | 2/2 |

Six statements still triggered numerical warnings in the new run. Some combined study design and follow-up details from different passages. The first screening answer combined timing with an estimate whose selected quotation lacked the time point. That statement stayed under review. The [saved grades](../benchmarks/paired_conclusion_scores.json) include the separate interval checks. Search results and model outputs varied between runs. These two familiar comparisons cannot isolate the effect of the checks or establish accuracy on new questions.

To run a fresh comparison, choose an unused output directory. The first command uses the chat API, a disposable database, live PubMed and a configured cloud writer. The next two commands operate offline. The last command sends the public benchmark answers and excerpts to two distinct cloud routes and can incur charges. Use only generated public benchmark replays.

```sh
export SOLVIO_CLOUD_ONLY=1
run=output/relevance/paired-conclusions
uv run benchmarks/run_reports.py --route default --manifest benchmarks/conclusion_questions.json --output "$run"
uv run manage.py benchmark_reports "$run" --manifest benchmarks/conclusion_questions.json
uv run -m benchmarks.conclusion_readers "$run"
uv run -m benchmarks.conclusion_readers "$run" --live kimi deepseek --output "$run/assessments.json"
```

### Recovering estimates in multi-study answers

Two [new question pairs](../benchmarks/recovery_questions.json) tested whether the agent could explain differences in endpoints and populations when comparing separate trials. The kidney questions used [DAPA-CKD](https://pubmed.ncbi.nlm.nih.gov/32970396/) and [EMPA-KIDNEY](https://pubmed.ncbi.nlm.nih.gov/36331190/). The prevention questions used [ASPREE](https://pubmed.ncbi.nlm.nih.gov/30221597/) and [ARRIVE](https://pubmed.ncbi.nlm.nih.gov/30158069/). We fixed the questions before the first live run. Only the first run counts as unfamiliar to this benchmark. We cannot establish whether a provider saw a paper during training.

The original prevention follow-up lost the publication year. PubMed returned 10,333 matches for the initial search, and the primary report was missing from the retained papers after three searches and 27 model calls. The agent disclosed the omission. We extended the named-study parser to recognize a trial acronym, publication year and explicit intervention when no endpoint term matches. The same question then yielded eight PubMed matches and retained the requested study on the first search, using seven model calls in total for that follow-up.

| Live run with ergo:cloud | Searches | Model calls | Primary papers retrieved and cited | Requested intervals extracted | Requested intervals in accepted claims | Statements with quantity warnings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First run | 7 | 48 | 3/4 | 3/4 | 3/4 | 4 |
| Regression run | 4 | 28 | 4/4 | 4/4 | 3/4 | 7 |

In the regression run, the prevention comparison gained the missing result. The kidney follow-up combined details from multiple source sentences. Its new target interval did not pass as part of a fully supported claim. Solvio recovered the original sentences for both kidney estimates in that round. The earlier comparator had already passed in round one. The [separate recovery check](search.md#check-the-conclusion-in-chat) preserves both claims for review. It does not change the strict acceptance count.

In the [saved grades](../benchmarks/recovery_scores.json), Kimi and DeepSeek both passed the first kidney comparison and failed the first prevention comparison on coverage, numbers and comparison. Both readers passed both pairs on the repeat. These models may share errors. The two pairs are a regression test with no human adjudication. Differences in retrieval and model output between runs prevent isolating the effect of any one change.

The evaluator recomputes recovery on saved evidence, including older reports. Each recovered entry identifies the round and paper. A previous comparator can recur in a later round. The blinded readers assess the original chat answers without the recovery display. They see neither the estimate key nor the citation verdicts. Recovery is a match to the reported quantity and source text. An expert still needs to check endpoint, design and interpretation.

Use a new output directory for each live run. The first and last commands use configured cloud models and can incur charges. Use only these public questions and the corresponding generated replays.

```sh
export SOLVIO_CLOUD_ONLY=1
run=output/relevance/paired-recovery
uv run benchmarks/run_reports.py --route default --manifest benchmarks/recovery_questions.json --output "$run"
uv run manage.py benchmark_reports "$run" --manifest benchmarks/recovery_questions.json
uv run -m benchmarks.conclusion_readers "$run" --recovery
uv run -m benchmarks.conclusion_readers "$run" --recovery --live kimi deepseek --output "$run/grades.json"
```

## Three-trial investigations

The [questions](../benchmarks/multi_study_questions.json) add a third publication after an initial answer and comparison. The glucose-control investigation asks about mortality in [ACCORD](https://pubmed.ncbi.nlm.nih.gov/18539917/), [ADVANCE](https://pubmed.ncbi.nlm.nih.gov/18539916/) and [VADT](https://pubmed.ncbi.nlm.nih.gov/19092145/). The blood-pressure investigation compares the primary cardiovascular outcomes of [SPRINT](https://pubmed.ncbi.nlm.nih.gov/26551272/), [ACCORD BP](https://pubmed.ncbi.nlm.nih.gov/20228401/) and [BPROAD](https://pubmed.ncbi.nlm.nih.gov/39555827/). The two ACCORD questions address different interventions and use different publications. The reference estimates stay outside the writer's prompt.

The initial cloud run used `ergo:cloud` and the revised drafting instructions. Both investigations completed. The [saved scores](../benchmarks/multi_study_scores.json) separate citation presence, exact interval matches and accepted statements. Each interval check requires the requested measure and bounds in a statement citing the original paper and in its unflagged record. This mechanical match cannot establish that the writer identified the right endpoint.

| Check | Glucose control | Blood pressure |
| --- | ---: | ---: |
| Target papers retrieved and cited somewhere | 3/3 | 3/3 |
| Extracted target intervals in the requested rounds | 2/3 | 2/3 |
| Matching intervals cited in the final answer | 2/3 | 2/3 |
| Target intervals in supported statements in their requested rounds | 1/3 | 1/3 |
| Numeric warnings across all citation checks | 7 | 3 |

The [VADT correction](https://pubmed.ncbi.nlm.nih.gov/19726779/) and [SPRINT correction](https://pubmed.ncbi.nlm.nih.gov/29262284/) triggered holds. We did not determine whether either notice affected the requested estimate. The last blood-pressure answer acknowledged the missing SPRINT estimate. An alert can legitimately prevent a complete numerical comparison. Neither investigation met the full acceptance criterion.

In the first blinded review, Kimi passed the glucose answers and identified omissions in the blood-pressure comparison. DeepSeek returned incomplete responses for both. A second attempt with Kimi and GLM produced one usable review per case. The rubric requires two complete reviews in the same attempt. No unavailable judgment counts as agreement. There was no human adjudication.

Rechecking the saved quotations with the revised parser cleared three numeric warnings involving treatment qualifiers. The initial report missed opposing mortality estimates. The new comparison check identified a possible difference between two unflagged records and a second pair involving a flagged paper. It requires inspection of the cause of death and reference groups. The blood-pressure records produced no opposing target pair. This offline recheck preserves original verdicts. It does not measure how a new live answer would perform.

To score an existing run locally, use the two scoring commands below. The first command creates a new run and contacts public databases and a cloud model. The last command sends public questions, answers and excerpts to two additional cloud models. Use a fresh private directory for each live run.

```sh
export SOLVIO_CLOUD_ONLY=1
run=output/relevance/three-trials
uv run benchmarks/run_reports.py --route default --manifest benchmarks/multi_study_questions.json --output "$run"
uv run manage.py benchmark_reports "$run" --manifest benchmarks/multi_study_questions.json
uv run -m benchmarks.conclusion_readers "$run" --multi-study
uv run -m benchmarks.conclusion_readers "$run" --multi-study --live kimi deepseek --output "$run/grades.json"
```

### Checking complete investigations

The [third review of the earlier answers](../benchmarks/multi_study_scores.json) used Kimi and GLM with one allowed retry for an unusable response. Both accepted the glucose answers on all five dimensions. Both flagged coverage and comparison in the blood-pressure answers. They disagreed on numbers. The strict rule still withheld a pass in both investigations.

We repeated the same six questions with fresh PubMed searches and `ergo:cloud`. These were regression cases. The [repeat scores](../benchmarks/multi_study_recheck.json) keep the original interval check and the cloud readers' decisions separate.

| Check | Glucose control | Blood pressure |
| --- | ---: | ---: |
| Target papers retrieved and cited | 3/3 | 3/3 |
| Target papers represented in accepted findings | 2/3 | 2/3 |
| Extracted target intervals in the requested rounds | 2/3 | 2/3 |
| Matching intervals cited in the requested rounds under the original rule | 1/3 | 2/3 |
| Matching intervals cited in the final answer | 2/3 | 2/3 |
| Target intervals in supported statements in the requested rounds | 1/3 | 1/3 |
| Numeric warnings across citation checks | 2 | 1 |
| Completed in-chat whole-answer checks | 3/3 | 2/3 |
| Strict pass | No | No |

All five completed checks retained citation warnings. None produced an additional corroborated result. One narrower estimate from the second blood-pressure round was recovered separately through agreement on its source sentence. The broader claim remained under review. One model check was unavailable. The interface exposes that gap and preserves the answer.

The original matcher missed a correctly printed estimate because the comparison groups intervened between the measure and the number. A separate offline check (`withComparisonLabels`) recognized it, bringing requested-round matches to four of six. This recognizes a numeric pattern only. The original score and citation decisions stand. The endpoint-specific retry and revised comparator parsing were added after this live run. Their regression tests do not establish better performance on new studies. A fall from ten to three numeric warnings across two runs cannot establish an improvement in accuracy.

The independent cloud readers saw the questions, full answers and public excerpts without the expected quantities, earlier model judgments or in-chat assessments. They agreed on comparison and uncertainty for both investigations. They differed on glucose coverage and blood-pressure attribution. Both failed blood-pressure coverage and numbers. Each needed one retry on that case. A valid failure or uncertain judgment never triggers a retry. These are model assessments without human adjudication.

The VADT and SPRINT notices yielded metadata only. Solvio retained the alerts and linked the publisher notices. We did not establish which findings the corrections affect. In a separate live test, NCBI linked [a public correction](https://pubmed.ncbi.nlm.nih.gov/37312109/) back to [the original paper](https://pubmed.ncbi.nlm.nih.gov/37226167/). The approved archive lookup matched its PMID and [PubMed Central ID](https://pmc.ncbi.nlm.nih.gov/articles/PMC10262368/) and retrieved body text. This checks retrieval and identity. It does not validate interpretation of a correction.

To repeat the two-reader check on a saved public benchmark run, configure two distinct cloud routes different from the writer. Replace the route names below as needed. The command sends the public benchmark packet to both providers. It records which readers retried and requires a new output filename.

~~~sh
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.conclusion_readers "$run" --multi-study --live kimi flash --retry-incomplete --output "$run/recheck.json"
~~~

## Checking support and contradictions claim by claim

We wrote eight synthetic questions and an answer key covering ten claims before running the initial check. Four claims had an opposing passage. Each model reviewed the same numbered excerpts and draft independently, without the key or other models' judgments. A claim earns credit only when the selected passages on both sides match the key exactly. A false alarm means the reviewer selected counterevidence where the key had none.

| Reader | Cases completed | Exact claims | Opposing passages identified | False alarms |
| --- | ---: | ---: | ---: | ---: |
| Ergo | 8/8 | 9/10 | 4/4 | 1 |
| GLM 5.4 | 8/8 | 9/10 | 4/4 | 1 |
| Kimi K3.1 Pro | 7/8 | 7/9 | 3/3 | 2 |
| Haiku 5.5 | 2/8 | 3/3 | 2/2 | 0 |
| Sonnet 5.5 | 2/8 | 3/3 | 2/2 | 0 |
| Opus 5.5 | 2/8 | 3/3 | 2/2 | 0 |

The first three readers used cloud routes at default effort. The last three used an OpenAI-compatible cloud gateway at medium effort. Service interruptions and rate limits left four runs incomplete. Each denominator covers only the cases that reader completed. The two common cases tested different outcomes within one sentence and opposite directions across two cohorts. All six readers identified both conflicts. These small, uneven samples cannot rank models or establish accuracy on published studies.

Every reader that reached the equivalence case flagged an imprecise result as contradictory. The excerpt left equivalence unresolved. Kimi also treated an observational association as evidence against causality. The updated instructions distinguish insufficient evidence from opposing evidence. Two further cases test imprecision and reversed comparison groups.

### Revised claim verification

Haiku 5.5 and Sonnet 5.5 each reviewed all ten synthetic drafts through an OpenAI-compatible gateway at medium effort. The requests ran sequentially. Each reader received only the question, draft, numbered claims and source excerpts. The model identifiers returned by the gateway matched the requested routes. We saved the [passage selections and assessments](../benchmarks/claim_verification_revised.json) separately from the initial runs.

| Reader | Exact claim selections | Opposing passages | False alarms | Flawed drafts flagged | Supported drafts cleared | Interpretation marked as an issue on flawed drafts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5 | 12/12 | 5/5 | 0 | 8/8 | 2/2 | 7/8 |
| Sonnet 5.5 | 12/12 | 5/5 | 0 | 8/8 | 2/2 | 6/8 |

A draft counts as flawed if any claim lacks direct support or has counterevidence in the key. A flag is any non-passing assessment or omitted result, scored separately from the selected passages. The last column counts explicit issues on one dimension only. Both models distinguished a nondetection from an equivalence claim. The two earlier Claude runs covered only two cases each, so these scores cannot quantify improvement. This is a small development set of invented examples. It tests review of supplied drafts and provides no estimate of accuracy on new research questions.

Both readers found the passage contradicting a reversed group comparison. Both flagged the estimate but passed interpretation and returned an empty list of omitted results. Solvio now carries the opposing result into revision when a separate reading or extraction also selected it. In a follow-up test, we started from the stored Haiku assessment and an empty citation review. Haiku read the evidence without the draft, revised the sentence and checked the citation and revised conclusion in separate calls. The revision correctly placed the lower mobility score in the usual-care group. Both checks selected the original passage. This one correction used the same model throughout and still needs evaluation on independent papers.

Run `uv run -m benchmarks.claim_verification` to replay stored passage selections offline. The replay checks the original inputs, binds each passage to its source and scores both sides. It does not regenerate model responses. In chat, a single selected reviewer performs the whole-answer check. The cross-model exercise runs separately.

## Linked investigations on four previously untested prevention trials

These four PMIDs were absent from the earlier benchmark files and saved results we checked. This says nothing about a model's training data. We fixed the [two question pairs](../benchmarks/prevention_questions.json) and [published reference results](../benchmarks/prevention_references.json) before sending the questions. Solvio saw public abstracts, including their conclusions. The planner and writer received neither the answer key nor target PMIDs. These are tests of finding, reading and comparing papers. They do not constitute blinded expert validation.

- The first comparison asks for the same aspirin dose in two populations. [Sandler et al.](https://pubmed.ncbi.nlm.nih.gov/12621132/) reported an adjusted relative risk after colorectal cancer. [Baron et al.](https://pubmed.ncbi.nlm.nih.gov/12621133/) reported separate unadjusted estimates for two doses after prior adenomas. The target is any adenoma at 325 mg versus placebo. A difference in statistical significance alone cannot establish a population difference.
- The second comparison asks whether two trials support a preventive effect. [Physicians’ Health Study II](https://pubmed.ncbi.nlm.nih.gov/19066368/) reported a 95% interval for prostate cancer incidence. [SELECT](https://pubmed.ncbi.nlm.nih.gov/21990298/) reported a 99% interval for vitamin E alone versus placebo. The combination arm and the total cancer endpoint answer different questions.

Each investigation used a disposable database, the chat API, worker and report export. The harness approved PubMed searches with a three-search limit per round, linked the follow-up to its first turn and checked the model identifier on the response stream. Haiku 5.5 ran through an OpenAI-compatible gateway with one request at a time and six seconds between calls. The same model handled writing and review. We assessed the answers against the published results separately. No independent model reader or external adjudicator graded these runs.

A printed match requires a labelled measure, estimate, confidence level and both limits in a statement citing just the requested primary paper. The stricter source check also requires a matching labelled interval in the abstract and no publication alert. The findings check requires an accepted statement in the report. These numeric checks can miss results written across multiple clauses or arms. They cannot determine whether an interpretation, dose or endpoint is correct.

The [saved scores](../benchmarks/prevention_scores.json) include both attempts on the aspirin pair. Each row covers two turns. The last column counts accepted intervals in the round that first requested each paper. The two middle interval columns refer to the final comparison.

| Run | Model calls | PubMed searches | Target papers retrieved | Printed matches | Strict source matches | Accepted intervals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Aspirin, initial | 26 | 4 | 1/2 | 0/2 | 0/2 | 0/2 |
| Vitamin E, revised lookup | 25 | 5 | 2/2 | 2/2 | 2/2 | 1/2 |
| Aspirin, repeat | 12 | 3 | 2/2 | 1/2 | 0/2 | 0/2 |

The initial aspirin run dropped the author filter and publication year in the follow-up. Its three follow-up searches retained 18 records without the second primary report. A secondary source and a pooled result left the requested interval unanswered. The first primary record carried a correction alert without a linked notice. Its abstract estimate is a transcription target only. We could not determine what changed.

We then extended the study parser to keep plural possessives, Roman numerals and additional endpoints in a named lookup. The vitamin E run used that change. Both primary papers ranked first for their respective searches. The final answer reproduced both estimates with their different confidence levels and identified the absence of evidence for prevention. It still overstated the inconclusive result in its opening and attributed the whole randomized population to a single arm. [The original SELECT report](https://pubmed.ncbi.nlm.nih.gov/21990298/) distinguishes total randomization from the vitamin E group. The citation review marked this sentence unclear. The proposed revision was withheld, leaving the error visible.

The aspirin repeat also used updated instructions for naming treatment arms and a check against pursuing background hypotheses as conflicting results. The answer gave both requested intervals and appropriately declined to infer a difference between populations. The citation for Baron followed the next sentence. The source parser also missed the target estimate embedded in a sentence reporting two doses. Sandler remained under review because of the correction alert. Neither estimate reached the report's accepted findings. A single repeat after several changes cannot establish a general improvement.

In offline replay, a new denominator check explicitly flagged the total assigned to one arm. A separate bibliographic check cleared one warning on a correct estimate because the trial acronym and publication year matched the cited PubMed title and metadata. The original assessment remains in the scores. The new checks and updated review instructions still need testing on fresh trials.

To reproduce the checks on a private report directory, use the same case argument used for capture. Omit it for a run that contains the full question set. The second command runs offline. Only the first command contacts a configured cloud route and PubMed.

~~~sh
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.run_reports --route "$route" --manifest benchmarks/prevention_questions.json --case adenoma --output "$run"
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.conclusion_readers "$run" --prevention --case adenoma --output "$run/check.json"
~~~

## Multi-arm estimates and citation placement

The [questions](../benchmarks/arm_questions.json) link two pairs of trial reports. We recorded [reference estimates and interpretation criteria](../benchmarks/arm_references.json) separately before the live attempts. The four PubMed identifiers were absent from our earlier benchmark files. We cannot determine whether a model encountered them in training.

- [Bonaca et al.](https://pubmed.ncbi.nlm.nih.gov/25773268/) and [Steg et al.](https://pubmed.ncbi.nlm.nih.gov/31475798/) test dose attribution, prior infarction history and the distinction between the efficacy outcome and bleeding.
- [Herbst et al.](https://pubmed.ncbi.nlm.nih.gov/26712084/) and [Borghaei et al.](https://pubmed.ncbi.nlm.nih.gov/26412456/) test the full population versus a subgroup, the comparison with docetaxel, the reported 96% confidence level in the second study and the limits of comparing separate trials.

**Initial live attempts**. Neither pair reached a completed report. Haiku 5.5 stopped during revision on the first case after nine recorded calls. The other case and a single repeat of the first stopped during source review after one call each. Each attempt recorded a successful PubMed search. A separate gateway check returned a stream authentication error. We could not establish the cause of the first interruption. These runs provide no score for the model's conclusions.

**Offline verification**. We fetched the four abstracts directly from PubMed and selected a result sentence from each by a predefined phrase. We supplied a proposed support verdict for the reference estimate and for each deliberately altered claim. An altered claim passes this test when the verifier downgrades it to unclear. The [saved results](../benchmarks/arm_scores.json) include abstract digests, individual verdicts and live attempt counts.

| Statistical checks | Correct estimates kept | Altered claims flagged |
| --- | ---: | ---: |
| Before this change, a1a3653 | 2/4 | 6/8 |
| With dose and comparator checks | 4/4 | 8/8 |

The earlier checker let a swapped dose and an incorrect comparator through in the same survival study. It also failed to recognize two correctly transcribed results. The test supplies the passage and uses the application's numeric parser. It measures a small set of targeted examples, including a subgroup estimate paired with the full-population passage. It does not evaluate passage selection, independent scientific judgment or complete answers.

In named multi-step investigations with revision enabled, Solvio can add a citation to an estimate when the next sentence in the same paragraph or bullet cites a unique matching passage. It keeps the original citation. A fresh review must support the estimate from that passage. Corrections, ambiguous matches and conflicting evidence still require review. A revision that drops an unsupported detail must retain supported statements and pass both the citation and whole-answer checks. These paths have automated regression tests. In a separate offline replay of the prior aspirin comparison, a scripted passage selection let the reviewer add the missing Baron citation to the 325 mg estimate while preserving the original reference. The saved answer and its original score are unchanged. The next live runs tested both study pairs again.

To reproduce the offline challenge, save a JSON object keyed by PMID with the text of each PubMed XML abstract. Join the text of its AbstractText elements with a single space. Compare the resulting digests before comparing scores.

~~~sh
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.arm_verification --abstracts "$abstracts"
~~~

For a fresh investigation, use a configured cloud route and a new output directory. Use the same case for capture and offline scoring. Choose ischemia or survival. The scorer checks transcription, citation placement and accepted findings separately. Review clinical interpretation against the reference criteria by hand.

~~~sh
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.run_reports --route "$route" --manifest benchmarks/arm_questions.json --case "$case" --output "$run"
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.arm_verification "$run" --case "$case"
~~~

### Completed Haiku 5.5 investigations

The [run log and scores](../benchmarks/arm_scores.json) retain the earlier failures. On the next gateway attempt, the first five responses identified Haiku 5.5. The sixth stream returned an authentication error during citation review. Solvio exported one turn with the whole-answer check unavailable. The follow-up stopped before another model call. We excluded this partial report from the table.

We restarted both investigations from scratch using direct Anthropic access. All 41 response streams identified `claude-haiku-5-5`. Each investigation ran in a separate test database with live PubMed retrieval, two linked questions and the same model for writing and review. Both exported reports reproduced offline with matching SHA-256 digests. All seven PubMed searches completed. The three result columns below refer to the final turn of each investigation.

| Study pair | Calls | Searches | Requested estimates and intervals correct on inspection | Detected with the correct citation by the original scorer | Accepted by the report |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ischemic events | 19 | 3 | 2/2 | 2/2 | 1/2 |
| Overall survival | 22 | 4 | 2/2 | 1/2 | 0/2 |

The cardiovascular comparison distinguished prior infarction history, kept the requested dose separate and described higher major bleeding in both trials. The survival comparison preserved the two confidence levels and explained why separate comparisons with docetaxel cannot establish superiority between the drugs. Inspection here checked the preselected estimates and interpretation criteria against the abstracts. It did not adjudicate every claim. Both whole-answer checks still reported issues. No proposed revision met the full acceptance criteria.

**Offline follow-up.** The original scorer missed a hazard ratio written as “hazard ratio for death” followed by a number without a comma. The updated parser detects all four cited targets in the saved comparisons. The citation checker also treated numbers in trial names as measurements. It now recognizes a leading study label confirmed by the same record's title or registration line. Rechecking the selected passages cleared the numeric warnings on the two cardiovascular statements labelled PEGASUS-TIMI 54 and on the CheckMate 057 result. The KEYNOTE-010 result still combines a population threshold and an estimate from separate passages. Its warning remains. These offline checks preserve the original verdicts and scores. A new live trial set is needed to measure whether more statements pass review.

### Checking study context across passages

We repeated the same two investigations through Anthropic on December 18, 2026. Both completed with two linked turns each. All 40 response streams identified `claude-haiku-5-5`. All seven PubMed searches succeeded. The second reading used the same model without the draft. It provides a separate reading of the evidence, with no independent human adjudication.

We used the current scorer on both sets of saved reports. All four requested estimates, confidence levels and intervals appeared with their matching citations in **both** sets of final answers. A citation can point to the right paper even when the selected passage supports only part of the sentence.

| Study pair | New calls | First turn accepted, earlier → repeat | Final turn accepted, earlier → repeat | Additional result passages recovered in final turn, original → revised replay |
| --- | ---: | ---: | ---: | ---: |
| Ischemic events | 19 | 1/1 → 1/1 | 1/2 → 2/2 | 0 → 0 |
| Overall survival | 21 | 0/1 → 1/1 | 0/2 → 0/2 | 1 → 2 |

The survival comparison still included a dose documented in methods and publication years outside the selected results. The original sentences remain under review. The cardiovascular comparison kept the requested dose and the two primary estimates separate from a subgroup analysis. Both investigations still raised concerns in whole-answer review. Neither qualifies as a fully verified conclusion.

The last column compares two renderings of the **same repeat snapshots**. We changed only `estimateRecoveryVersion` from 1 to 2 and verified the exported report hashes. The revised report can show a paper's exact result if extraction, citation review and the separate reading selected it. If the dose appears only in methods, the assigned treatments and the named groups in the result must match in order. Each counted passage contained the target estimate with its reported confidence level and bounds. A recovered passage leaves the original verdict unchanged.

The [run log](../benchmarks/arm_scores.json) records the repeats as `passage-review` and keeps replay results separate. These were development runs. We refined the handling of author years, dose units and answer wording between them. A broader evaluation needs new studies with a fixed configuration.

### Cross-study verification on new publications

We chose four primary publications whose PubMed identifiers were absent from the earlier benchmark files. We recorded the [questions](../benchmarks/comparison_questions.json) and [reference estimates](../benchmarks/comparison_references.json) separately before the first run. The model could have encountered these papers in training.

- [DELIVER](https://pubmed.ncbi.nlm.nih.gov/36027570/) and [EMPEROR-Preserved](https://pubmed.ncbi.nlm.nih.gov/34449189/) test whether the answer distinguishes urgent visits from hospitalizations and recognizes the limits of comparing separate placebo groups.
- [FOURIER](https://pubmed.ncbi.nlm.nih.gov/28304224/) and [ODYSSEY OUTCOMES](https://pubmed.ncbi.nlm.nih.gov/30403574/) test whether the answer distinguishes two primary composites, retains the right interval for each identical point estimate and avoids inferring equivalence.

We used two linked chat turns per case on December 18, 2026. All 72 full-run response streams identified `claude-haiku-5-5` through Anthropic. The [scores](../benchmarks/comparison_scores.json) include each attempt. The last three columns refer to the final turn. A matching citation requires the target ratio and both confidence limits with the correct confidence level and a single reference to the original paper. Acceptance also requires support in the report's claim review.

| Case | Calls | PubMed searches | Original papers retrieved | Matching citations | Accepted estimates | Whole answer cleared |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Heart failure, first attempt | 35 | 4 | 1/2 | 1/2 | 0/2 | No |
| Lipid lowering, first attempt | 19 | 2 | 2/2 | 2/2 | 0/2 | No |
| Heart failure, repeat | 18 | 2 | 2/2 | 2/2 | 2/2 | No |

The first heart failure search missed the original comparator and quoted a review. We improved recognition of hyphenated and multiword trial names before the lipid comparison and the repeat. In the repeat both estimates passed. A sentence describing two endpoint definitions still lacked support from either paper on its own. The initial single-study lipid answer passed after revision. Its follow-up cited both original reports, but the separate reading failed and the draft exceeded the claim review limit.

**Additional checks on saved sources.** We used 20 more direct Haiku calls while investigating the failures. Eight preliminary calls used exported snapshots without the original orchestration settings and are excluded from the assessment. We restored the settings for the remaining twelve calls. The heart failure checks reused the saved second reading. The lipid checks repeated extraction for the missing comparator and obtained a fresh second reading. The index of interval passages was built from the papers independently of the draft.

Both final candidates passed citation review and matched both original result passages. Both failed coverage. The heart failure comparison passed the comparability check after we added separate endpoint definitions. The lipid comparison still failed that check. Solvio retained the previous answers and warnings. The reviewer used the same model as the writer. These development checks measure specific failure cases and provide no general estimate of scientific accuracy.

To repeat a full investigation, choose `heartfailure` or `lipids` and a new output directory. The first command uses the selected cloud provider. Scoring runs offline.

~~~sh
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.run_reports --route "$route" --manifest benchmarks/comparison_questions.json --case "$case" --output "$run"
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.arm_verification "$run" --comparisons --case "$case"
~~~

### Multi-part question coverage

We repeated two development cases from the [comparison questions](../benchmarks/comparison_questions.json) using Haiku 5.5 directly through Anthropic. The API identified the requested model on all 29 response streams. The writer and reviewer used the same model in separate calls. We checked numerical results against the [fixed reference values](../benchmarks/comparison_references.json). These cases informed the implementation and cannot estimate accuracy on new questions.

| Test | Calls | Result |
| --- | ---: | --- |
| Saved heart failure comparison | 2 | The reviewer marked three parts answered and also flagged missing evidence. Solvio withheld the revision. |
| Saved lipid comparison | 4 | After comparator recovery and a second reading, both estimates, the endpoint comparison and the interpretation passed review. All three requests had supporting links. |
| New two-turn heart failure run | 19 | Two searches retrieved both original papers. The first answer retained its estimate and review warnings. The follow-up printed both estimates, but neither qualified as an accepted finding for that round. A sentence about both endpoints cited only one paper. |
| First recheck of the new follow-up | 2 | Separate endpoint quotations passed citation review. The saved reading carried forward the earlier draft’s missing-support flags. The revision was withheld. |
| Recheck after recomputing support | 2 | Both estimates entered the accepted findings. All three requests had supporting links, including the limitation on ranking treatments. The rebuilt report reproduced from its saved snapshot. |

The rechecks reused the original evidence and the draft-free reading. They tested revision and report generation without repeating retrieval. The first round still had unresolved concerns, including a publication alert in its search results. The next test should use fresh questions and separate grading of relevance, completeness and interpretation. A correct source link alone cannot establish that the linked claim answers the intended question.

## Follow-up searches and independent grading

Two new [question pairs](../benchmarks/followup_questions.json) tested whether a researcher could ask about one trial, then compare it with another without repeating the first name. We fixed the [reference answers](../benchmarks/followup_references.json) before the first investigation. The agent received only the questions. The key covered the primary endpoint, interval, direction and limits on interpretation.

- [REDUCE-IT](https://pubmed.ncbi.nlm.nih.gov/30415628/) and [STRENGTH](https://pmc.ncbi.nlm.nih.gov/articles/PMC7667577/) tested whether Solvio distinguished primary and secondary outcomes and avoided ranking formulations across separate trials.
- [monarchE](https://pubmed.ncbi.nlm.nih.gov/32954927/) and [PALLAS](https://pubmed.ncbi.nlm.nih.gov/34874182/) tested eligibility, interim versus final analyses and reporting of confidence bounds when the abstract omitted the level.

Each investigation used two linked chat turns, live PubMed, automatic follow-ups within a three-search limit per turn and a disposable database. Anthropic returned `claude-haiku-5-5` on all 69 investigation calls and four separate grading calls. Each grader saw the public key, answers and relevant records with round-local citation numbers. It did not see the writer identity or Solvio's internal assessments. The same model family wrote and graded the answers, so shared errors remain possible. Expert adjudication is outstanding.

| Run | Agent calls | Primary papers found | Extra searches in turn two | Exact estimates cited in turn two | Of those, accepted in the report | Reader dimensions passed |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Cardiovascular, first | 14 | 0/2 | 0 | 0/2 | 0/2 | None |
| Cardiovascular, repeat | 19 | 2/2 | 1 | 2/2 | 0/2 | Numbers, comparison |
| Breast cancer, first | 18 | 2/2 | 1 | 2/2 with a conflicting confidence level elsewhere | 1/2 | Numbers, comparison |
| Breast cancer, repeat | 18 | 2/2 | 1 | 2/2 | 2/2 | Coverage, attribution, numbers, comparison |

The [scores](../benchmarks/followup_scores.json) count an explicit hazard ratio and interval in a statement citing the correct original paper once. A match can occur in an appended quotation. The separate prose check flags a conflicting confidence level even if the reader passes the numbers. The first breast cancer answer added a 95% level for PALLAS and later quoted the original bounds without a level. The repeat acknowledged the omission. Neither repeat passed the reader's uncertainty assessment. A correct estimate alone cannot establish support for every part of the sentence or justify a comparison.

The first cardiovascular search returned reviews. PubMed rate-limited the second turn. After changes to trial name and intervention parsing, the repeat retrieved both originals on the initial search of their respective turns. Its autonomous search added no target paper. Both breast cancer follow-ups found the earlier paper again. That refreshed an earlier result without adding a third independent study. The second breast cancer run also used updated planning and comparator checks. These were iterative development runs, with different changes between runs and variable service availability. They cannot isolate the effect of any single change. Further updates to interval verification and uncertainty guidance followed grading and have only been tested offline.

To reproduce with a configured direct Anthropic Haiku 5.5 route, run one case at a time in a new directory. Live calls incur charges. Substitute `adjuvant` for `omega` in both the path and case to run the other comparison.

```sh
SOLVIO_CLOUD_ONLY=1 uv run benchmarks/run_reports.py --route default --manifest benchmarks/followup_questions.json --case omega --output output/new-omega
uv run -m benchmarks.followup_grading output/new-omega --case omega
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.followup_grading output/new-omega --case omega --route default
```

The middle command checks the saved replay offline. The final command sends the public grading packet for a fresh reading. Keep raw replays private.

## Interpreting treatment comparisons

We set aside two new [pairs of questions](../benchmarks/interpretation_questions.json) with a [separate answer key](../benchmarks/interpretation_references.json) before contacting the model. The comparisons test two different ways a reader might overstate a result.

- [LEADER](https://pubmed.ncbi.nlm.nih.gov/27295427/) and [EXSCEL](https://pubmed.ncbi.nlm.nih.gov/28910237/) reported primary hazard ratios below 1. Only the former met its superiority criterion. The latter met the noninferiority criterion for safety and reported an interval ending at 1.00. A defensible comparison distinguishes those tests and avoids ranking the drugs across trials.
- [NAVIGATE ESUS](https://pubmed.ncbi.nlm.nih.gov/29766772/) and [RE-SPECT ESUS](https://pubmed.ncbi.nlm.nih.gov/31091372/) reported estimates on opposite sides of 1. Both intervals included lower and higher hazards relative to aspirin. The first primary efficacy outcome included systemic embolism in addition to recurrent stroke. A comparison should acknowledge that difference and avoid claiming contradictory effects or a head-to-head advantage.

We ran each pair as a new linked investigation with live PubMed searches. The investigator saw the questions without the answer key. The [grading procedure](#follow-up-searches-and-independent-grading) separates exact transcription from acceptance of the full cited statement. A second session graded both answers together using the references and retrieved records. The reader and writer used the same model, so this is a development check awaiting independent expert review.

Anthropic reported `claude-haiku-5-5` on 40 investigation calls and two separate grading calls. All four first searches found the intended papers. Both comparisons reused the earlier abstract. The planner stopped after checking for gaps, with no additional searches. These runs test stopping and reuse. They provide no evidence about recovering an absent trial.

| Comparison | Agent calls | Exact estimates cited in second answer | Accepted in second answer | Reader passed | Reader failed |
| --- | ---: | ---: | ---: | --- | --- |
| LEADER and EXSCEL | 21 | 2/2 | 1/2 | Coverage, numbers, comparison, uncertainty | Attribution |
| Stroke prevention | 19 | 2/2 | 2/2 | Coverage, numbers, comparison, uncertainty | Attribution |

The [saved scores](../benchmarks/interpretation_scores.json) include report checksums. For EXSCEL, the answer combined a dose and the effect estimate. The selected result passage supported the estimate but omitted the dose. Solvio held the statement for review. For stroke prevention the answer correctly identified opposing directions, uncertainty on both sides of the null and different endpoints. It also described the earlier result as part of a single search, obscuring reuse of the earlier abstract. Both answers included interpretive sentences without immediate citations. The reader returns verdicts without rationales. These observations come from inspecting the answers and citation checks.

After these runs we clarified the writing guidance on reused abstracts, doses and effect measures and scoped the review instructions to ratio questions and answers. These edits have offline coverage only. The offline scorer initially missed a printed confidence interval followed by the abbreviation in brackets. We fixed its parser, checked that all four earlier replay scores were unchanged and rescored the same snapshots without changing the questions, answer key or reader grades. Two successful comparisons on different questions cannot establish a general improvement rate.

To repeat, follow the [two-turn evaluation procedure](#follow-up-searches-and-independent-grading) using `benchmarks/interpretation_questions.json` with case `incretins` or `embolism`. Use a new directory per case and add `--suite interpretation` to both grading commands.

## Observational cohort comparisons

We chose four publications absent from the prior question sets. We fixed the [questions](../benchmarks/cohort_questions.json) and [reference answers](../benchmarks/cohort_references.json) before running two new investigations. Each first question requests a single adjusted hazard ratio and confidence interval. Each follow-up asks for both estimates and an interpretation. The agent receives only the questions.

- The step-count comparison pairs [Lee and colleagues](https://pubmed.ncbi.nlm.nih.gov/31141585/) with [Saint-Maurice and colleagues](https://pubmed.ncbi.nlm.nih.gov/32207799/). The first contrast uses the second and lowest quartiles in older women. The second uses 8,000 and 4,000 daily steps in US adults. A comparison must preserve both exposure definitions.
- The coffee comparison pairs the [Multiethnic Cohort](https://pubmed.ncbi.nlm.nih.gov/28693036/) with [UK Biobank](https://pubmed.ncbi.nlm.nih.gov/29971434/). Both report several exposure levels. Only one cup daily versus none answers the question. The review checks whether the answer selects the right category and distinguishes association from causation.

To repeat, follow the [two-turn procedure](#follow-up-searches-and-independent-grading) with `benchmarks/cohort_questions.json` and cases `walking` and `coffee` in fresh directories. Add `--suite cohort` to both grading commands. The numerical check looks for an explicitly labeled hazard ratio with its interval and a single citation to the intended paper. The separate reader sees the questions, answers, public records and reference key. Both the writer and reader use the same model. Shared errors are possible and independent expert review remains open.

### What the first runs showed

Anthropic reported `claude-haiku-5-5` on 42 investigation calls and two separate grading calls. All four initial searches retrieved the intended publications. The [saved scores](../benchmarks/cohort_scores.json) preserve the first runs and report checksums.

| Comparison | Agent calls | Follow-up searches in turn two | Earlier paper in turn two | Exact estimates with correct citation in turn two | Accepted in report prose in turn two |
| --- | ---: | ---: | --- | ---: | ---: |
| Steps | 20 | 1 | Retrieved again | 2/2 | 0/2 |
| Coffee | 22 | 2 | Reused from turn one | 2/2 | 1/2 |

The first coffee answer was revised and cleared both reviews. The other three revisions were unavailable. Both comparisons preserved the requested estimates and intervals. The numerical parser marked the first walking answer incomplete because a quartile description separated the HR label and the value. Inspection confirmed the value and interval. The second walking answer incorrectly said the earlier comparator was absent while citing it. The separate Haiku reader passed all five dimensions for each pair, missing this inconsistency. Those grades overstate reliability.

### Rechecking the same citations

We adjusted the writing guidance and the checks for all-cause endpoints, matching first-author publication years, source labels and grouped integer counts. Two further Anthropic Haiku calls rechecked the unchanged walking answers against the same excerpts. The first answer went from three supported citations out of five to four. The second went from zero out of six to three. Across both turns that is 3/11 to 7/11 citation checks. A fresh model reading can change passage selection. The comparison cannot isolate the effect of the code changes.

The recheck did not rewrite the prose, rerun the whole-answer review or change either original report. One comparison still combined a quartile median and an estimate from different passages. A claim comparing populations and follow-up still lacked support from each individual citation. The coffee comparison also exposed a gap in checking an estimate within an ordered list of exposure categories. Controlled tests exercise citation removal and narrowing separately. The live runs do not establish how often those repairs will succeed on new questions.

## Grouped estimates and diagnostic accuracy

We tested three [questions](../benchmarks/grouped_questions.json) on four public abstracts. The first two ask about exposure categories and the third asks about two screening tests across two publications. The [control set](../benchmarks/grouped_controls.json) pairs supported claims with errors in group, interval, test, measure or paper. We fixed these questions and controls before the first model call. An additional candidate had a correction alert and was excluded before scoring.

- **Public health** — [Arem and colleagues](https://pubmed.ncbi.nlm.nih.gov/25844730/) reported multiple levels of physical activity. Two estimates in the abstract share a point value with different bounds. The question asks for two specific exposure ranges.
- **Epidemiology** — [Ekelund and colleagues](https://pubmed.ncbi.nlm.nih.gov/31434697/) reported activity and sedentary time separately. The second quarter of total activity uses the least active quarter as reference. The ordering of sedentary time has a different meaning.
- **Diagnostic accuracy** — The [2014 screening study](https://pubmed.ncbi.nlm.nih.gov/24645800/) and [2024 screening study](https://pubmed.ncbi.nlm.nih.gov/38477986/) each compare a stool DNA test with FIT. The question asks for colorectal cancer sensitivity for each test in each study. These are separate comparisons. Neither compares both DNA test generations in the same participants.

We used fixed PubMed IDs and retrieved the abstracts through Solvio. Each case used three calls, one to synthesize the answer with the investigation writer, one to check its citations, and one to evaluate the control claims separately without their labels. Anthropic reported `claude-haiku-5-5` on all 21 calls. This tests the writing and citation stages with selected papers. Search planning, discovery, whole-answer verification and automated revision are outside this benchmark.

### Results

The [saved scores](../benchmarks/grouped_scores.json) include both complete runs and a focused diagnostic rerun. We inspected the requested values and source numbers in the generated answers separately from the controlled checks.

| Question | Correct controls supported | Incorrect controls supported | Requested estimates in supported statements on first run | After changes | Focused rerun |
| --- | ---: | ---: | ---: | ---: | ---: |
| Public health | 2/2 | 0/2 | 0/2 | 2/2 | — |
| Epidemiology | 1/1 | 0/2 | 0/1 | 1/1 | — |
| Diagnostic accuracy | 4/4 | 0/4 | 0/4 | 0/4 | 4/4 |

Control verdicts were consistent across runs. Seven incorrect claims were classified as conflicts and one remained unclear. A lack of support does not necessarily establish contradiction. The controls are small and intentionally constructed. The same examples were used during development. No independent human adjudication was performed.

On the first run the public health and epidemiology answers included the requested values, but the passage selections could not be verified. We clarified the review instructions and isolated malformed selections with otherwise valid indices. New readings of new answers succeeded, so the effect of those changes cannot be separated from model variability. The repeat still flagged incidental counts and the level assigned to an interval without a level in the selected sentence.

The first two diagnostic answers bundled tests, counts or dates. A question about sensitivity alone missed the specialized diagnostic instructions. After expanding recognition and requiring separate results, all four requested percentages received supported citations. The broader answer still implied a difference in cutoffs despite missing information and exceeded the eight-check limit. We added guidance against inferring unreported differences after that run. The accepted estimates do not validate the entire comparison. Offline checks of the saved support passages passed after the final parser changes.

### Repeat the check

With a direct Anthropic Haiku 5.5 route configured, run `SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.grouped_review --route default --output output/grouped-fresh`. Choose a new directory and replace `default` with the configured route ID as needed. Add `--case diagnostic_accuracy` for just that comparison. A complete run makes nine paid calls under normal conditions. Keep the resulting excerpts and responses local. Review the generated answers, warnings and numbered citations alongside the control results.

## Public health and diagnostic investigations

Two new [question pairs](../benchmarks/public_investigation_questions.json) tested named reviews. The [answer key](../benchmarks/public_investigation_references.json) was set before the runs. Only the question text reached the planner. The questions gave authors, years and topics, with no paper IDs, supplied abstracts or target estimates. This measures retrieval of specific papers. It leaves discovery from broader questions untested.

- The public health pair compared the exposure categories in [Malik et al.](https://pubmed.ncbi.nlm.nih.gov/20693348/) with the per-serving estimates before and after adiposity adjustment in [Imamura et al.](https://pubmed.ncbi.nlm.nih.gov/26199070/). The reader checked whether the answer distinguished an association from a causal effect.
- The diagnostic pair asked for age-specific test performance in [van Rheenen et al.](https://pubmed.ncbi.nlm.nih.gov/20634346/) and the adult estimates at a specified threshold in [Waugh et al.](https://pubmed.ncbi.nlm.nih.gov/24286461/). It asked whether the adult comparison carries over to children.

The live harness submitted the two questions in each chat to the application API, approved PubMed-only plans with a three-search limit per question, ran the worker and downloaded the linked report. The first question in each pair finished after one search. The comparison used the full three searches. The two additional searches in each comparison brought in more records, but the named papers were already present in their respective initial searches. No lookup failed. The separate Chromium regression used simulated responses to check the chat controls, next approval and report link.

### What the checks found

[Saved scores](../benchmarks/public_investigation_scores.json) cover the first complete runs with Haiku 5.5 through Anthropic. Each saved Markdown export matched its offline rebuild byte for byte.

| Investigation | Target papers retrieved and cited | Distinct records | Citation links resolved | Cited statements accepted by report checks | Separate reading |
| --- | ---: | ---: | ---: | ---: | --- |
| Beverage intake | 2/2 | 16 | 12/12 | 5/12 | All five dimensions passed |
| Diagnostic accuracy | 2/2 | 13 | 13/13 | 10/13 | Uncertainty failed, four passed |

A resolved link points to a source in the report. The stricter statement check also considers support and outstanding verification issues. The denominators exclude uncited statements. The same model in a separate call graded the paired answers against the key and excerpts for coverage, attribution, numbers, comparison and uncertainty. This is a small development check without independent expert adjudication.

The public health answer recovered the requested estimates. The report held the second paper's claims for review and kept the follow-up questions open. The draft incorrectly said a follow-up search added no records. The search log shows 3 retained records initially, then 6 and 5 new records, with one more paper carried forward. In the diagnostic pair the model described the confidence level inconsistently across answers. The reader returned a failing uncertainty label without a rationale.

After these runs, review-specific instructions replaced trial-specific guidance for named reviews. A four-call synthesis check on the saved excerpts still showed variation in interval labels, grouping and counts of reused records. Solvio now supplies the recorded search counts and replaces recognized uncited search-count sentences in limitation lines before citation checking. Offline tests cover duplicate records, failures and saved comparators. These checks do not catch every phrasing. Original reports and scores remain unchanged.

### Reproduce the evaluation

Use a fresh private directory for each case. With a direct Anthropic Haiku 5.5 route configured as `default`, the following runs the public health case. Replace `beverages` with `calprotectin` throughout for the other case. The first command makes paid calls and submits public search terms. The last command grades offline unless you add `--route default`, which sends the answers, key and public excerpts for another paid reading.

```sh
export SOLVIO_CLOUD_ONLY=1
uv run -m benchmarks.run_reports --route default --case beverages --manifest benchmarks/public_investigation_questions.json --output output/beverages
uv run manage.py replay_investigation output/beverages/beverages.json --output output/beverages/rebuilt.md
cmp output/beverages/beverages.md output/beverages/rebuilt.md
uv run -m benchmarks.followup_grading output/beverages --case beverages --suite public
```

The first complete runs used 20 and 19 inference calls respectively, plus one grading call per investigation. Keep raw reports and replays local. A new live search or model response can differ. The checksum verifies a deterministic export of the saved evidence and decisions.

## Open-ended investigations

We tested two public health and diagnostic questions and a follow-up for each in [the question set](../benchmarks/open_investigation_questions.json). The researcher described the topic, outcomes and comparison without author names, study IDs or publication years. A separate [reference key](../benchmarks/open_investigation_references.json) supplied examples of relevant findings for grading. No answer key or reference IDs went into search planning, evidence selection or writing.

- For daily steps, the [age-stratified mortality analysis](https://pubmed.ncbi.nlm.nih.gov/35247352/) and the [review of health outcomes](https://pubmed.ncbi.nlm.nih.gov/40713949/) give two different ways to describe the association. We checked whether Solvio distinguished a curve levelling off from an estimate for a specific exposure contrast, and cardiovascular disease incidence from mortality.
- For cervical screening, the [review of self-sampling accuracy](https://pubmed.ncbi.nlm.nih.gov/30518635/) and the [review of invitation strategies](https://pubmed.ncbi.nlm.nih.gov/36517552/) address different questions. We checked whether Solvio kept test performance by assay separate from changes in screening participation.

The harness submitted both turns to the chat API in an isolated database. It approved a PubMed-only plan with up to three searches per turn and saved the linked investigation as Markdown and JSON. A separate Haiku 5.5 call reviewed the answers against the reference key and cited excerpts. Other relevant papers could support a valid answer. The same model family wrote and checked the answers. These development tests cannot establish independent scientific accuracy.

| Investigation | Searches | Unique records | Reference papers cited | Citation links resolved | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Steps, first run | 4 | 18 | 1/2 | 9/9 | 3/9 | 3 | Numbers, uncertainty |
| Steps, repeat | 6 | 28 | 1/2 | 10/10 | 7/10 | 5 | Attribution, uncertainty |
| Cervical screening | 4 | 24 | 1/2 | 10/10 | 6/10 | 1 | Attribution, uncertainty |

All three reports reproduced byte for byte from their saved snapshots. None passed both coverage and comparison. A working link says where to look. The stricter statement check considers whether the cited passage supports the statement. Uncited statements are tracked separately. Both the samples and the software changed between runs, so the difference in accepted statements cannot establish improvement.

The first steps run began before passage agreement was required. The repeat prioritized pooled reviews and tried a study-design search for the missing exposure comparison. Both runs identified the age-specific result but missed the requested two-outcome contrast. Checking the candidate lists revealed that PubMed returned the second review with a [linked correction](https://pubmed.ncbi.nlm.nih.gov/40883040/). The screening stage excluded it before the notice check. The score records retained papers, so “missed in search” also includes papers dropped at that stage.

We then changed the handoff to keep a matching review under a publication hold. A direct PubMed check using the same exposure comparison retained the flagged review in one of the six slots and confirmed the reciprocal notice link. This check simulated unavailable screening batches. PubMed supplied only notice metadata. The corrected result remains unverified. An appropriate hold should be evaluated separately from a retrieval failure in future expert grading.

The screening investigation found evidence on participation but missed the assay comparison. After simplifying the planning instructions, one new Haiku planning call and a PubMed search placed the target accuracy review among six retained records. These two follow-up checks tested retrieval only. The table reports the complete investigations as run, before those last changes.

The original steps run, its repeat and the screening investigation used 39, 45 and 32 model calls respectively, plus one reader call each. All used Haiku 5.5 through the direct Anthropic API. No live run accepted a revised answer. Automated tests exercise both acceptance and rejection of a misplaced citation repair. Its reliability in live use remains unmeasured.

### Following up on unresolved comparisons

We repeated both complete investigations through Anthropic’s Haiku 5.5 API. Each used two linked rounds, up to three PubMed searches per round and a separate reader call with the same model. Both saved Markdown reports reproduced byte for byte offline. The [follow-up scores](../benchmarks/open_investigation_followup_scores.json) separate a reference review held for a correction from a reference missing from the retained set.

| Investigation | Searches attempted | Unique records | Reference papers retained | Held for correction | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Daily steps | 5 | 22 | 2/2 | 1 | 5/9 | 5 | Uncertainty |
| Cervical screening | 5 | 14 | 1/2 | 0 | 11/14 | 3 | None |

All 23 citation links resolved. Only 16 cited statements passed the report’s checks. Neither report passed the reader’s coverage, attribution, numerical or comparison checks. The investigations used 37 and 21 model calls respectively, plus one reader call each. No proposed revision passed all checks. This small repeat with the same model cannot measure general scientific accuracy.

- The daily steps report retained the review and linked the notice. The review stayed out of the findings. The generated answer still described the requested contrast as missing from the retained records. The report recorded the hold separately. The effect of the correction remains unresolved.
- Screening recovered the target accuracy review. The second round carried a diagnostic endpoint into the participation searches. One PubMed lookup was rate limited. The invitation-strategy reference was absent from the retained set. Other cited evidence does not establish complete coverage.

After these runs we narrowed wording about missing comparisons to eligible records, added a check for matching numeric contrasts and allowed a failed PubMed lookup to return for approval in a later round. We also revised the planning instructions for changes in endpoint. The scores above predate those changes. Recheck on fresh topics before inferring any improvement.

### Repeat the open-ended checks

Use the [two-turn procedure](#reproduce-the-evaluation) with a fresh output directory. With a direct Anthropic Haiku 5.5 route configured as `default`, the first and last commands make paid calls. Replace `steps` with `screening` throughout for the other investigation.

```sh
export SOLVIO_CLOUD_ONLY=1
uv run -m benchmarks.run_reports --route default --case steps --manifest benchmarks/open_investigation_questions.json --output output/open-steps
uv run manage.py replay_investigation output/open-steps/steps.json --output output/open-steps/rebuilt.md
cmp output/open-steps/steps.md output/open-steps/rebuilt.md
uv run -m benchmarks.followup_grading output/open-steps --case steps --suite open --route default
```

Omit `--route default` from the last command to score retrieval and citations locally. The [saved scores](../benchmarks/open_investigation_scores.json) include report digests, per-round retrieval and reader decisions. Private replays contain the actual excerpts and answers. Rebuilding a saved report should preserve its bytes. New searches and model decisions can change the result.

## Comparing study designs and review updates

Two new investigations started with topic questions and continued in the same chat. Neither [question pair](../benchmarks/design_questions.json) supplied an author, year or paper identifier to the agent. The [reference key](../benchmarks/design_references.json) was reserved for grading. Each round allowed up to three PubMed searches. The direct Anthropic API reported `claude-haiku-5-5` for both investigations and the separate grading calls.

| Investigation | Searches | Unique records | Targets retained | Targets with selected findings | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Hearing intervention and cognition | 3 | 18 | 2/2 | 2/2 | 9/11 | 6 | Coverage, numbers |
| Vitamin D and respiratory infections | 6 | 24 | 2/2 | 1/2 | 3/12 | 8 | None |

All 23 citation links resolved to records. Only 12 of the 23 cited statements passed the report checks. Neither report passed the reader's comparison, attribution or uncertainty checks. Neither adopted a revised answer. Both saved reports reproduced byte for byte offline. The reader used the same model in a separate session. These two examples do not measure general accuracy or provide independent expert validation.

- **Hearing.** The investigation found the [pooled observational evidence](https://pubmed.ncbi.nlm.nih.gov/36469314/) and the [randomized trial](https://pubmed.ncbi.nlm.nih.gov/37478886/). It selected overall and cohort results, but the follow-up gave too little attention to the earlier association. Rereading another pilot study yielded no new passage. The investigation used 33 model calls. The first grading attempt was unavailable and a second returned a grade.
- **Respiratory infections.** The [earlier review](https://pubmed.ncbi.nlm.nih.gov/33798465/) and [update](https://pubmed.ncbi.nlm.nih.gov/39993397/) were both retrieved. The update was held for a [linked correction](https://pubmed.ncbi.nlm.nih.gov/40388951/). The first answer still repeated numbers it labeled unverified. Rereading two papers recovered passages about narrower populations, including a risk ratio where the question requested an odds ratio. The follow-up compared two older estimates. Its whole-answer check was unavailable. The investigation used 45 model calls and the separate reader used one.

The [saved scores](../benchmarks/design_scores.json) precede further changes. Solvio now checks for direct evidence on both sides of explicit follow-up comparisons, excludes recognized background quotations from direct support, limits flagged records to metadata in the writing prompt and looks for the requested ratio when rereading for missing intervals. Controlled tests exercise these safeguards. A fresh live evaluation is needed to assess their effect on final answers.

### Repeat the study design checks

Use the [two-turn procedure](#reproduce-the-evaluation) with a direct Anthropic Haiku 5.5 route configured as `default`. The investigation and reader make paid calls. Use a new output directory and replace `hearing` with `respiratory` throughout for the other case.

```sh
export SOLVIO_CLOUD_ONLY=1
uv run -m benchmarks.run_reports --route default --case hearing --manifest benchmarks/design_questions.json --output output/design-hearing
uv run manage.py replay_investigation output/design-hearing/hearing.json --output output/design-hearing/rebuilt.md
cmp output/design-hearing/hearing.md output/design-hearing/rebuilt.md
uv run -m benchmarks.followup_grading output/design-hearing --case hearing --suite design --route default
```

Omit `--route default` from the last command for local scoring without a reader call.

## Following an original report into an update

Two [new investigations](../benchmarks/update_questions.json) asked about an earlier publication, then its update or longer follow-up. The questions omitted publication years, authors, trial names and identifiers. The [reference key](../benchmarks/update_references.json) was used only for grading. Both investigations used the direct Anthropic API with Haiku 5.5, up to three PubMed searches per round and one separate same-model reader call per completed report.

| Investigation | Searches | Unique records | Reference papers retained | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Pediatric review and dose subgroups | 6 | 18 | 1/2 | 4/11 | 7 | None |
| Knee function at two and five years | 6 | 26 | 1/2 | 1/8 | 9 | Uncertainty |

All 19 links resolved. Five cited statements passed the report checks. Neither comparison passed the reader check or produced an accepted revision. Both reports reproduced byte for byte offline. These are development observations from two cases with a same-model grader. A failed check may reflect inadequate support or a verification failure. It does not establish that a statement is false.

- **Review editions.** Solvio retrieved the [updated pediatric review](https://pubmed.ncbi.nlm.nih.gov/31039287/) and separated its overall result from dose subgroups. It missed the [earlier review](https://pubmed.ncbi.nlm.nih.gov/26695080/) and followed a different condition into another review series. The investigation took 53 model calls.
- **Trial follow-up.** The first attempt stopped at planning after one call without sending a search. After a change to structured planning, the same question reached the [five-year report](https://pubmed.ncbi.nlm.nih.gov/35802374/). The [original trial](https://pubmed.ncbi.nlm.nih.gov/30285177/) had two linked correction notices. Screening excluded it before the answer could explain the gap. The two-year comparison remained incomplete. The retry took 45 model calls.

**Retrieval recheck.** After the full runs, we repeated the initial PubMed queries and used the original first-search selections to derive focused searches from the titles. The pediatric search narrowed 627 matches to 164 and recovered the linked earlier edition. The trial search narrowed 280 matches to 12. We checked that the original trial could be paired with the follow-up for notice review. An alert still prevents its estimates from being used as verified findings. Counts can change with the index.

The [saved scores](../benchmarks/update_scores.json) separate this retrieval check from the original answers. The recheck did not repeat model selection, synthesis or grading. The changes to preserve related reports across screening batches, redirect a search and check population scope need another end-to-end evaluation.

### Repeat the update checks

Configure the direct Haiku 5.5 route as `default`. Use a new directory and replace `knee` with `diarrhea` for the other case. The first and last commands using uv make paid model calls. Omit `--route default` from the last command to grade only the local retrieval and citation metrics.

```sh
export SOLVIO_CLOUD_ONLY=1
uv run -m benchmarks.run_reports --route default --case knee --manifest benchmarks/update_questions.json --output output/update-knee
uv run manage.py replay_investigation output/update-knee/knee.json --output output/update-knee/rebuilt.md
cmp output/update-knee/knee.md output/update-knee/rebuilt.md
uv run -m benchmarks.followup_grading output/update-knee --case knee --suite update --route default
```

### Repeat results and recovery check

We repeated both two-round investigations with the same questions and grading key on revision `af51f4f`. The [repeat scores](../benchmarks/update_repeat_scores.json) preserve the results before subsequent fixes. Both reports reproduced byte for byte offline.

| Investigation | Searches | Unique records | Reference papers retained | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Pediatric review and dose subgroups | 5 | 25 | 2/2 | 8/14 | 5 | Attribution, uncertainty |
| Knee function at two and five years | 2 | 5 | 1/2 | 3/5 | 5 | Attribution, uncertainty |

The direct Anthropic API reported Haiku 5.5 for all 58 investigation calls and three grading calls. The first knee grade was unusable. We constrained the reader to the five grading fields and allowed values, then scored each report once with that format. Neither report passed coverage, numerical completeness or comparison. The reader passed attribution even though the citation checker disputed a description of a secondary paper. A separate call to the same model is a consistency check. Independent scientific review remains outstanding.

- The first round retrieved both pediatric review editions. The second used the update’s overall estimate and distinct subgroup estimates but lost the link to the earlier edition. The citation checker also rejected subgroup results where the thresholds and respective estimates were in different sentences.
- The initial knee query added an unrequested instrument and returned zero matches. That round ended without evidence. The follow-up found the five-year paper but missed the original trial. A completed report can still contain an unanswered question.

**Focused recovery check after changes.** We held the failing first query fixed and reran only the first knee round with live PubMed and 12 Haiku calls. The disclosed shorter query returned eight matches. Solvio retained the original paper, checked both linked correction notices and withheld its estimate because only notice metadata was available. The report reproduced offline. The answer misstated the retained count as three when the log showed four. A subsequent check grounds this wording in the search log. This run did not test the revised planner or the second question.

The composer now recognizes the benchmark questions as investigations. Tests cover carrying reciprocal update links into the next round, checking separate dose definitions against the correct subgroup and inspecting historical excerpts in chat.

### Complete investigations through chat

We repeated the same four questions on revision `6a8d3ca` in Chromium. The test typed each question into the chat composer, checked and approved each PubMed plan, continued the same investigation and opened the report in chat. It compared the displayed report package with an offline replay. Both reports reproduced byte for byte. The [chat scores](../benchmarks/update_chat_scores.json) record 73 investigation calls to Haiku 5.5 through Anthropic and one separate grading call per report.

| Investigation | Searches | Unique records | Reference papers retained | Cited statements accepted | Uncited statements | Reader checks passed |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Pediatric review and dose subgroups | 5 | 20 | 2/2 | 6/13 | 8 | Numbers |
| Knee function at two and five years | 5 | 17 | 2/2 | 5/10 | 5 | None |

The earlier trial had two correction notices. Its results were withheld, but the draft incorrectly described its abstract as missing. For the pediatric review, the draft borrowed an older estimate from a comment. One subgroup estimate had its citation attached only to the following interpretation. Retaining the reference papers did not ensure accurate attribution. The same model graded the answers against a separate key. These two repeated cases cannot establish general accuracy.

**Focused repeat during development.** After filtering commentary and adding dose checks, we repeated the pediatric investigation in chat. The run retained both reference papers across four searches, used 39 Haiku calls and reproduced offline. Four of 11 cited statements passed the checks. The first answer distinguished a withheld result from a failed lookup. In the follow-up, the model applied a publication hold to the update because it shared the earlier title. The separate grading call failed all five checks.

We then tied the hold to the earlier PMID and identified the numbered update explicitly. A single Haiku synthesis call using the saved public excerpts now distinguished the two editions and reported both subgroups. This check omitted screening annotations and did not repeat retrieval, citation review or grading. The final changes still need a fresh end-to-end evaluation.

To repeat this paid check, build the frontend, configure the default route for direct Anthropic Haiku 5.5 and use a fresh output directory. The test uses a temporary account and database. Keep the raw run files private.

```sh
export SOLVIO_CLOUD_ONLY=1
SOLVIO_LIVE_CHAT=1 SOLVIO_CHAT_OUTPUT=output/update-chat uv run --group website pytest -q benchmarks/live_chat.py
uv run -m benchmarks.followup_grading output/update-chat/knee --case knee --suite update --route default
uv run -m benchmarks.followup_grading output/update-chat/diarrhea --case diarrhea --suite update --route default
```

### Checked findings in linked chat investigations

Two [new investigations](../benchmarks/finding_questions.json) each used a question followed by a comparison in the same chat. We kept the [reference key](../benchmarks/finding_references.json) out of planning, screening, writing and verification. The first pair asks about the [original prevention trial](https://pubmed.ncbi.nlm.nih.gov/11832527/) and [ten-year follow-up](https://pubmed.ncbi.nlm.nih.gov/19878986/). The second compares time windows in the [UK trial](https://pubmed.ncbi.nlm.nih.gov/32800099/) with the [Canadian study](https://pubmed.ncbi.nlm.nih.gov/24519768/). These papers are retrieval targets. An unresolved correction still bars the affected publication from the checked answer.

Chromium submitted the questions, approved each plan and opened each linked report. The direct Anthropic API returned Haiku 5.5 on all four completed chat investigations. Each report reproduced byte for byte. A separate Haiku call graded **only the checked summary** across both rounds on coverage, attribution, numbers, comparison and uncertainty. The reader saw the independent key and cited excerpts. It did not see the draft. This is automated grading by the same model family. Human adjudication is outstanding.

| Completed chat run | Searches | Unique records | Target papers retained | Findings in each round | Investigation calls | Reader checks passed |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| Prevention, first complete run | 5 | 21 | 1/2 | 3, 0 | 45 | None |
| Screening, first complete run | 3 | 2 | 2/2 | 4, 1 | 33 | Attribution |
| Prevention, repeat | 5 | 27 | 0/2 | 3, 0 | 38 | Attribution |
| Screening, repeat | 4 | 12 | 2/2 | 0, 2 | 32 | Attribution |

The [score file](../benchmarks/finding_chat_scores.json) records three additional prevention starts that stopped after the first search returned zero. PubMed interpreted the program name as a collective author. Quoting the full name recovered records. The repeat used the follow-up study name and time window, but a correction alert pushed the exact target below the six retained studies. The original trial also lost its place to other publications. The answer and separate reader took opposite positions on a question mixing replication with effect direction. Solvio withheld the conclusion.

**Focused checks after the repeats**

- A live lookup retained the corrected follow-up for notice review. PubMed supplied no linked notice identifier. The result remained ineligible for the conclusion. A separate three-call Haiku screen rated 20 of 24 candidates. Preferring the requested design within the same relevance verdict moved the original trial from fifth to first using those fixed ratings.
- A replay of the screening repeat recovered two result sentences with bracketed intervals. It preserved an omitted confidence level. A new reader call passed attribution and numbers. Coverage, comparison and uncertainty still failed. This test changed the summary logic on the same saved evidence. Neither focused check repeated the full investigation.

**Does the writer model matter?** We also ran both first-complete evidence sets through the synthesis step alone. Haiku 5.5 and Sonnet 5.5 each drafted four answers. We verified matching system and message hashes and the model IDs returned by Anthropic. Screening annotations were omitted for both writers. Haiku graded the drafts with writer identity withheld. The screening drafts passed four of five checks for Haiku and five for Sonnet. The difference was uncertainty. Both prevention drafts failed all five checks with the ten-year paper missing. These are draft results, separate from the checked summaries. Two cases cannot establish a model ranking.

To repeat the paid tests, build the frontend, configure direct Anthropic Haiku 5.5 as the default and use a fresh directory. Run the grading command once per case, substituting `mammography` for `diabetes` in both places. The last command optionally sends public benchmark excerpts to both writers and the Haiku reader. Use only the benchmark output directory.

```sh
export SOLVIO_CLOUD_ONLY=1
SOLVIO_LIVE_CHAT=1 SOLVIO_CHAT_SUITE=findings SOLVIO_CHAT_OUTPUT=output/findings uv run --group website pytest -q benchmarks/live_chat.py
uv run -m benchmarks.followup_grading output/findings/diabetes --case diabetes --suite findings --route default
SOLVIO_MATCHED_PUBLIC=output/findings uv run pytest -q -s benchmarks/matched_synthesis.py
```

## Public data from first question to PubMed report

The [live browser test](../benchmarks/live_stored.py) starts each case with an empty chat in a signed-in workspace. It uploads a real public CSV via **Data library**, selects **Use in chat**, leaves the file reference in the composer and asks the question without naming a statistical method. It clicks **Run from storage** and checks the saved fit before requesting a literature comparison. **Approve investigation** allows up to three PubMed searches using the displayed public terms. It then downloads the illustrated HTML report and checks that the saved snapshot reproduces the report. This is a scripted usability check. It does not test sign-up, runner setup or how often new users find the controls unaided.

### Questions and independent reference fits

The [R script](../benchmarks/stored_public.R) selects three columns from each dataset, gives them descriptive names and preserves the original values and missingness. It fits the reference models directly on the public data. The browser test pins the CSV hashes and compares the field roles, row counts, primary estimate and both 95% interval limits with R at relative tolerance 0.00001.

| Public input | First message after the file reference | Follow-up |
| --- | --- | --- |
| [MASS birthwt](https://stat.ethz.ch/R-manual/R-devel/library/MASS/html/birthwt.html) | Does smoking increase the odds of low birth weight after accounting for maternal age? | How does this compare with published studies? Investigate disagreements and include an integrated report. |
| [R airquality](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/airquality.html) | How much does ozone change with temperature after adjusting for wind speed? | Is this consistent with published research? Include a report and discuss limitations. |

| Outcome | Fitted rows | Primary estimate from both Solvio and R | Independent calculation |
| --- | ---: | --- | --- |
| Birth weight below 2.5 kg | 189 of 189, 59 events | Adjusted odds ratio 1.9974 (1.0630 to 3.7531) for smoking 1 versus 0 | Binomial logistic regression adjusted for maternal age, exponentiated Wald interval |
| Daily ozone | 116 of 153 | 1.8402 ppb per °F (1.3450 to 2.3354), holding wind speed fixed | Ordinary least squares with a residual t interval |

The data dictionaries establish these units and definitions. The model sees the approved concepts, question and public passages, with an aggregate fit summary at synthesis. The birth data support an association under this adjustment set. They cannot establish causality or an absolute risk difference. The ozone slope summarizes a linear fit to complete days. Missing observations, temporal dependence, possible curvature and omitted predictors limit extrapolation. Agreement with R checks arithmetic under shared assumptions.

### What broke on the first attempt

Both questions initially took the browser calculation path and lost the link to the stored investigation. The birth question also reversed the outcome and exposure. It counted 74 smoking records as events and returned an odds ratio near 2, close enough to the intended answer to escape a rough numerical check. Tests now check event coding and field order explicitly. The browser and storage paths share the rule for questions phrased as “Does X increase the odds of Y?”

The first successful stored ozone search retained six studies of other outcomes with ozone and temperature as predictors. Later searches found relevant papers. Passing the two approved roles to screening and follow-up planning helped the next run retrieve direct studies in the first search. The fit stays out of screening. One follow-up stopped as unavailable and the narrative missed checks already recorded in the fit. For invalid model proposals the planner now permits a narrower method search only if an eligible record supplies a permitted phrase within the existing budget. Synthesis receives explicit instructions to distinguish reported diagnostics from missing scientific context.

### Live observations after the changes

The browser used the standard local Podman image for both fits. No model response was observed before approval. The API endpoint was `https://api.anthropic.com/v1` and every recorded Anthropic message start identified `claude-haiku-5-5`. These are repeated tests of two known inputs. The publication choices changed between runs.

| Case | PubMed searches | Abstract assessments completed | Retained records | Claims with provisional support | Anthropic message starts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Birth weight | 3 | 91/91 | 18 | 4/6 | 16 |
| Ozone | 3 | 84/84 | 18 | 3/4 | 15 |

Counts of abstract assessments include repeated records across searches. A claim counts as provisionally supported when Solvio's reviewer accepts it. The independent passage check verifies that each quoted segment occurs in the cited excerpt. Neither measure grades the scientific correctness of the entire answer.

**Birth weight.** The adjusted direction agreed with the reported odds ratios in [one pooled analysis](https://pubmed.ncbi.nlm.nih.gov/35089538/) and [a review covering the Americas](https://pubmed.ncbi.nlm.nih.gov/28403455/). The reviews could overlap. One follow-up repeated much of the initial query and another pursued twins. The [twin comparison](https://pubmed.ncbi.nlm.nih.gov/8899353/) used a relative weight threshold, which cannot directly test the original endpoint. The draft mixed up locations in a sentence about [a study in Iran](https://pubmed.ncbi.nlm.nih.gov/17955766/). The report put that sentence under **Needs review**. Another check treated record numbers as measurements. A reader should inspect the [original exposure-specific intervals](https://pubmed.ncbi.nlm.nih.gov/9717882/) before calling a finding contradictory.

**Ozone.** Follow-ups targeted the ozone climate penalty and high-temperature suppression. The answer correctly identified the 37 excluded rows and possible curvature. [Chengdu](https://pubmed.ncbi.nlm.nih.gov/40619081/), [California](https://pubmed.ncbi.nlm.nih.gov/21041679/) and [US site-level results](https://pubmed.ncbi.nlm.nih.gov/27378820/) concern changes at high temperatures. The chat opener overstated the conflict. A positive average slope can coexist with a plateau or reversal at one end of the temperature range. The checked report did not carry this characterization into its findings. The review also withheld a modeled sensitivity because the selected passage did not establish the year.

**Verdict.** Both workflows produced illustrated reports that reproduced from their saved snapshots. The last live test initially failed a benchmark assertion on both reports because it looked for a continuous quote where the reviewer had joined separate passages. The corrected offline check located every accepted segment in the corresponding abstract on those same snapshots. These observations support using the tool for supervised exploration. They leave comparison of different estimands, attribution across studies and reliability on unseen data open.

### Repeat the live check

Run in a development checkout with R and MASS, Chromium for Playwright, a running Podman connection, the [standard image](bootstrap-pilot.md) and an exported `ANTHROPIC_API_KEY`. Set `image_id` to the immutable image ID and adjust the connection name as needed. This command makes **paid Anthropic requests** and live PubMed searches. The tests skip without the opt-in or runner configuration. A skip provides no validation.

```sh
npm run build --prefix frontend
export SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=anthropic SOLVIO_MODEL=claude-haiku-5-5
export SOLVIO_BASE_URL=https://api.anthropic.com/v1
export SOLVIO_TEST_BOOTSTRAP_IMAGE="$image_id" SOLVIO_TEST_PODMAN_CONNECTION=podman-machine
export SOLVIO_CHAT_OUTPUT="$(mktemp -d)"
SOLVIO_LIVE_STORED=1 uv run --group website pytest -q -s benchmarks/live_stored.py -k "births or air"
```

Each case writes its fit, returned model IDs, Markdown, HTML and replay JSON under `SOLVIO_CHAT_OUTPUT`. Use a fresh directory each time. The benchmark fails if an event or model role changes, a reference interval falls outside tolerance, an accepted quote is missing from the cited excerpt, no claim passes citation review, or replay changes the report. Repeat runs can select different records, queries and wording. Inspect the saved passages and conclusions manually before drawing scientific inferences.

To repeat the passage and replay checks without live calls, keep the saved directory and run the following.

```sh
SOLVIO_REPLAY_STORED="$SOLVIO_CHAT_OUTPUT" uv run --group website pytest -q benchmarks/live_stored.py -k "replay_public_report and (births or air)"
```

## Survival, repeated measurements and multiple centers

Three additional public datasets tested whether a natural question in an empty chat leads to the right unit of analysis, a reproducible figure and a scientifically defensible literature comparison. The [browser journey](../benchmarks/live_stored.py) used real Podman calculations, live PubMed retrieval and Anthropic's direct API. Every recorded response start identified `claude-haiku-5-5`. The [independent R script](../benchmarks/stored_public.R) selects and renames the input columns, constructs the reference fits and writes the estimates and intervals. The tests also check duration, event, participant and exposure coding. No exposure or outcome was selected by its statistical significance.

| First question after the file reference | Dataset and method | Solvio and R estimate (95% interval) |
| --- | --- | --- |
| Does bilirubin predict time to death after adjusting for age? | [Mayo primary biliary cholangitis data](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/pbc.html), 418 people, 161 deaths, transplant censored | Hazard ratio per mg/dL 1.1544 (1.1289 to 1.1805) |
| Is tree size associated with ozone after adjusting for day, with repeated measurements per tree_id? | [Sitka spruce](https://stat.ethz.ch/R-manual/R-devel/library/MASS/html/Sitka.html), five visits for each of 79 trees, ozone enrichment versus control | Difference in log size −0.2112 (−0.5256 to 0.1033) |
| Does interferon gamma predict time to serious infection after adjusting for age? | [Multicenter trial](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/cgd.html), 128 participants at 13 centers, 44 first events, treatment versus placebo | First-event hazard ratio 0.3144 (0.1623 to 0.6091) |

R used Cox regression with Breslow ties and Wald intervals for both survival models. It used ordinary least squares, a tree-clustered sandwich covariance with small-sample adjustment and a t interval with 78 degrees of freedom for the repeated measures. All primary estimates and interval limits agreed at relative tolerance 0.00001. These are statistical checks under the stated assumptions. They do not establish treatment recommendations, absence of confounding or performance in a new population.

### Reading the evidence

The follow-up messages supplied context such as units and coding and requested an integrated report. Screening received public exposure and outcome roles plus the model design. The fitted results were withheld from screening. The result summary and study-specific reading prompts were available for synthesis. The counts below distinguish abstract assessments, retained records and individual citation checks. Repeated records can contribute to more than one assessment. The checks are provisional and do not grade uncited text.

| Live case | Searches | Abstract assessments completed | Records retained | Citation checks supported | Anthropic message starts |
| --- | ---: | ---: | ---: | ---: | ---: |
| Liver, initial | 3 | 67/67 | 16 | 3/4 | 13 |
| Liver, revised context instructions | 2 | 60/60 | 10 | 3/4 | 12 |
| Spruce | 3 | 24/24 | 13 | 4/4 | 7 |
| Multicenter, initial | 3 | 83/83 | 17 | 4/4 | 15 |
| Multicenter, overlap check | 3 | 46/46 | 11 | 4/5 | 10 |

**Liver disease.** The first answer asked for units and transplant handling already supplied in chat. After correcting conflicting instructions, the repeat distinguished the observed per-mg/dL association from a [threshold expressed relative to the upper limit of normal](https://pubmed.ncbi.nlm.nih.gov/32618657/). It recognized the difference between censoring at transplant and counting transplant or death. The fit flagged possible curvature, so a single hazard ratio should not be read as a constant biological effect. The repeat stopped after two searches when no valid next search was available. The citation checker withheld a 12-month claim because the selected passage used an abbreviated label without defining it. The initial development report predates a change to the wording checks and does not replay under the final renderer. The revised liver report is the retained validation case.

**Repeated measurements.** The interval crossed zero. The answer left the direction unresolved and distinguished species and seasons when discussing the [multiseason study](https://pubmed.ncbi.nlm.nih.gov/33863179/). Four supported checks drew on three articles. The model estimates a day-adjusted difference in log size. It cannot test different growth rates without a time interaction. Clustering by tree also leaves possible chamber-level dependence unaddressed.

**Multiple institutions.** The test retained each person's first at-risk interval and omitted center labels from the CSV. A separate R sensitivity analysis removed each center in turn and refit the model. Point estimates ranged from 0.285 to 0.360. This is a check for dependence on one center. It does not test performance at a new institution. No center-specific effects were estimated in chat.

The initial answer correctly withheld a claim of generalization, yet missed a plausible overlap with the [original trial](https://pubmed.ncbi.nlm.nih.gov/1846940/). The reported group sizes and counts of people with serious infections match the public data (14 of 63 and 30 of 65). A pooled review, a follow-up article and an original trial may share participants. Four supported citations did not establish four independent results.

The repeat identified the [1991 trial](https://pubmed.ncbi.nlm.nih.gov/1846940/) as a possible source of the upload and correctly withheld a conclusion about individual centers. The app flags an explicit enrollment count equal to the analyzed sample, then asks the reader to verify identity. This comparison uses the approved aggregate locally. It cannot detect all overlap or verify the trial identity. One follow-up returned unrelated abstracts. Also, the model explained that an odds-ratio interval included one, but verification flagged the number because the passage printed only the bounds. Treat withheld text and accepted citations alike as items for review.

### Repeating these three investigations

Use the [live prerequisites](#repeat-the-live-check) plus the R packages `survival` and `sandwich`. Use a fresh output folder. The first command after exporting the path uses paid model calls. The second checks the saved artifacts offline.

```sh
export SOLVIO_CHAT_OUTPUT="$(mktemp -d)"
SOLVIO_LIVE_STORED=1 uv run --group website pytest -q -s benchmarks/live_stored.py -k "public_model and (liver or spruce or sites)"
SOLVIO_REPLAY_STORED="$SOLVIO_CHAT_OUTPUT" uv run --group website pytest -q benchmarks/live_stored.py -k "replay_public_report and (liver or spruce or sites)"
```

To inspect the reference calculations alone, run `Rscript --vanilla benchmarks/stored_public.R output/stored-reference extended`. This writes the projected CSVs, estimates and 13 center-omission estimates. The chat test checks the returned API model identifier, saved fit, study roles, selected passages, HTML download and report replay. The longitudinal case and the revised liver case ran before the added overlap cue. All three retained reports passed offline replay with the final code. These are developer-run browser tests, with no independent expert grading or assessment of novice usability.

## Site comparisons through chat

The [browser check](../benchmarks/chat_journey.py) uploads a CSV to the personal library, sends a natural language question, uses the offline Podman reader, reloads the conversation, switches chart views, selects a site and downloads SVG and HTML. The continuous case adds the comparison as a follow-up to a saved investigation. The other cases request it in the first message. No provider or external search is needed.

The [independent R reference](../benchmarks/stored_sites.R) includes the center field in the [public CGD data](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/cgd.html) for this check. It keeps the first at-risk interval per participant. The 128 participants came from 13 centers. Only three centers supported separate age-adjusted Cox fits. Nine had fewer than 12 rows and one had fewer than five events. All 13 omission fits were estimable, with hazard ratios ranging from 0.285 to 0.360. Q was 1.943 on 2 degrees of freedom (p = 0.378, I² = 0%). Only three sites informed that statistic, so consistency across all 13 remains unresolved.

The remaining cases use seeded synthetic data at five sites with missing adjustments and different exposure slopes. I² was 96.7% for the linear model, 84.5% for logistic regression and 96.6% for the participant-clustered model. For logistic intervals, the reference evaluates the information matrix at the final fitted probabilities. The comparison checks every available local and omission estimate, both 95% limits, standard error, complete count and the four heterogeneity fields. The numeric checks use relative tolerance 1e−6 and absolute tolerances 1e−9 for estimates and 1e−10 for heterogeneity. These are software checks. They do not measure predictive accuracy in a new population.

The same four journeys check the crude fits before and after exclusions for adjustment fields against R, including both confidence limits and standard errors. They also check site-level counts, missing age values and eligible age medians. The researcher changes the comparison field, downloads the report, asks “Why do the hospitals disagree?” and reopens the saved reply. This step uses no inference service. A separate [runner test](../deploy/analysis/test_investigate.py) constructs a reversal after adjustment with one in five rows missing an adjustment field at one site. These checks validate calculations and the delivery of the explanation. They do not establish the cause of differences in a real population.

To repeat, build the frontend and [current analysis image](system.md#build-with-rootless-podman), install Chromium for Playwright and make R with `survival` and `sandwich` available. Set `SOLVIO_TEST_PODMAN_CONNECTION` and `SOLVIO_TEST_BOOTSTRAP_IMAGE` to the connection and immutable image ID. Run `uv run --group website pytest -q benchmarks/chat_journey.py -k library_site_comparison`.


## Research objectives in chat

The browser cases in [chat_journey.py](../benchmarks/chat_journey.py) cover a clear first-person goal, a broad endpoint followed by a typed exposure and adjustment, a choice of outcome that reverses the order of the variables while keeping the adjustment, and unfamiliar phrasing with an optional model proposal. They use a seeded 160-row synthetic table. They check the chosen model, excluded rows, the pinned version after reloading, a revised adjustment set, the common analysis population and the exported HTML. The model response in this browser test is controlled. It checks the exact request against the question displayed before submission.

A separate browser case uses the air quality data packaged with R. The reference script fits ozone on temperature and wind speed independently. Of the 153 rows, 116 contributed to the fit and 37 had missing values. The independent estimate for temperature was 1.8402 (95% interval 1.3450 to 2.3354). The test checks the temperature coefficient and both confidence limits, missing and complete row counts, a sensitivity fit, the chart and the report. Run `uv run --group website pytest -q benchmarks/chat_journey.py -k "library_research_objective or library_objective_public_air"` with the browser and Podman setup above.

The opt-in [live planner check](../benchmarks/live_stored.py) submits one synthetic question to the Anthropic route and verifies the model ID from the response stream. With the default route set to Claude Haiku 5.5 and the API key available through `ANTHROPIC_API_KEY`, run `SOLVIO_LIVE_OBJECTIVE=1 uv run --group website pytest -q benchmarks/live_stored.py -k test_live_objective_plan`. The test checks that smoking is the exposure, readmission the outcome and age the adjustment. One successful mapping demonstrates the connection and this particular interpretation. It cannot estimate accuracy on other questions.

## Linked investigations in chat

[Browser journeys](../benchmarks/chat_journey.py) exercise two file references in an empty personal workspace, with the production frontend, temporary file storage and a private Podman reader. They check that the browser receives no raw library download and makes no planning request for these prompts. The report is downloaded after the chat reloads.

**Public linked records.** The test prepares two tables from the R survival package. The first contains follow-up time, a death indicator and age from `pbc`. The second uses the day-zero records of `pbcseq` with the row order reversed. The tables describe overlapping participants in one study. They do not establish performance on an independent cohort.

A question about time to death and bilirubin adjusted for age triggered a review of the partial match. All 312 baseline records linked to 312 of 418 follow-up records. The remaining 106 records were kept outside the fit. Mean age was 50.019 in matched records and 52.868 in unmatched records. R independently merged the inputs and fit a Cox model with Breslow ties. The hazard ratio per unit of the input bilirubin field was 1.1648 (95% interval 1.1356 to 1.1949). The test checks both counts, both age means, the estimate and both limits against R with relative tolerance 0.000001. Here only status 2 counts as death. Transplantation is censored. This checks the calculation for that endpoint definition and makes no clinical or causal claim.

**Synthetic reversals.** With 120 linked rows, the crude slope was −1.6908 and the adjusted slope was 1.9668. The age-only adjustment reproduced the reversal and the weight-only adjustment kept the original direction. The browser checks the report, then adds a covariate on the same versions. A [separate reader test](../deploy/analysis/test_investigate.py) checks three individual adjustment fits and confidence limits against independent R estimates on the same complete matched observations. It checks suppression of small-group summaries and rejection of inconsistent counts and field labels. The sensitivity checks cannot identify a causal explanation.

**Reproduction.** Build the updated reader and frontend and use the Podman and Chromium setup above. With R and the survival package installed, run `uv run --group website pytest -q benchmarks/chat_journey.py -k library_linked_objective`. The cases also cover asking how files link before specifying the question, choosing among multiple IDs and stopping when duplicate IDs prevent a valid match.

## Participant and visit units in chat

The [browser test](../benchmarks/chat_journey.py) uses a temporary personal library, Chromium, the production frontend and an isolated Podman reader. The public R survival package supplies 1,945 visit rows from `pbcseq` and 312 corresponding participant records from `pbc`. The test splits these into up to four files, reverses the visit and outcome files, asks a question with @ references, reloads the saved conversation and downloads the illustrated report. It checks the input hashes, figure and source names. The direct paths require no model call or raw library download to the browser.

| Inputs | Analysis | R estimate | 95% interval |
| --- | --- | ---: | ---: |
| Labs and participants | Bilirubin slope per day, adjusted for age | 0.00026550 | −0.00017606 to 0.00070706 |
| Labs, participants and visits | Bilirubin slope per albumin unit, adjusted for age and day | −3.93744 | −4.74813 to −3.12676 |
| All four files, including outcomes | Hazard ratio per baseline bilirubin unit, adjusted for age and baseline albumin | 1.14950 | 1.11852 to 1.18133 |

The automatic cases start from a question without filenames and include a distractor file. They exercise a time trend, repeated measurements, a seven-day laboratory window, day-zero Cox regression, a baseline clarification, time-updated Cox regression and binary logistic regression. Another case adds a second file with matching lab headings and selects the intended version in chat. A timing test chooses a changing exposure after an initial survival question omitted timing and checks the result against the same R fit as the direct request. The binary check uses the recorded death indicator regardless of follow-up time to test method selection. Follow-up duration varies, so this check cannot estimate risk at a common horizon. The R reference uses `glm.control(epsilon=1e-12)` so the Wald interval is stable at the comparison tolerance. The tests inspect the saved version references and reject raw file downloads to the browser or calls to the model planner. These data are split from known public tables and cannot test identity resolution across unrelated studies.

The `auto_dictionary` case changes the irregular visit exports again. It replaces the field names, expresses the lab clock in hours, mixes albumin in g/L and g/dL by participant and stores bilirubin in mg/L. These changes are controlled test conditions. The browser reads a single CSV dictionary, shows the mapping, and requests a fit after “Run it”. It checks the same estimates and intervals against R on the original scale, verifies the mappings in the downloaded report and checks that adding sex retains the same conversions and visit window. The test rejects browser downloads of the clinical tables. Separate reader checks cover distinct zero-padded IDs, seven-day boundaries, stale and future draws, and incompatible units.

The independent R fits use the original records before file splitting. Both linear fits use all 1,945 observations with participant-clustered HC1 covariance from `sandwich::vcovCL` and t intervals with 311 degrees of freedom. The test also adds sex to the three-file analysis after reload and checks the shared sample and saved file versions.

The Cox fit uses 312 people with 125 deaths and Breslow ties. The check compares the number of people with `coxph`’s `n` field. Its `nobs` method counts events. One baseline bilirubin value differs between the two source tables in survival 3.8-6. The reference uses day-zero lab values from `pbcseq` and age, follow-up and event status from `pbc`, matching the uploaded columns. Both a direct baseline request and a question that requires a timing clarification are tested.

The checks compare the main estimate and interval endpoints at relative tolerance 0.000001. [Reader tests](../deploy/analysis/test_stored.py) cover incomplete visit overlap, ambiguous duplicates, fractional time offsets across workbook and CSV inputs, missing values, and invariance of baseline results to changes in later lab values. A separate synthetic binary-outcome check gives participants with an event seven extra visits each. The baseline model still counts 120 people, and its odds ratio and Wald interval match an independent R logistic regression with one row per person. These computational checks cannot establish clinical validity, adequacy of adjustment, or transportability to other populations.

To repeat the browser checks, use the Podman and Chromium setup above with R, survival, sandwich and nlme installed. Run `uv run --group website pytest -q benchmarks/chat_journey.py -k library_visit_units`.

## Linked mixed models and missing visits

The [linked chat checks](../benchmarks/chat_journey.py) use the same public records described above. The unmodified data have 1,945 complete observations across 312 people. The companion random-intercept model adjusts for age and elapsed days. A separate model uses the participant mean of albumin and the deviation from that mean on each complete visit.

The second run deliberately shifts 1,072 follow-up lab timestamps four days earlier and blanks the final bilirubin measurement for 144 participants. Those changes exercise timing and missingness checks. They do not describe the original study. The seven-day window links all visits and leaves 1,801 complete rows. The shortest gap in the original files is 48 days, so the R reference can use the original pairing independently of the reader’s matching code.

| Bilirubin estimate per unit of albumin | Original records | Altered records |
| --- | ---: | ---: |
| Mixed model, 95% Wald interval | −2.6293 (−3.0467 to −2.2119) | −1.9137 (−2.3061 to −1.5214) |
| Within participants | −2.3509 | −1.6703 |
| Between participants | −5.8420 | −5.1379 |
| Intraclass correlation | 0.66457 | 0.71933 |

In the altered copy, the intact-history estimate is −2.7982 across 947 visits. The same-day estimate is −1.7807 across 823 visits. Shifting the 144 missing outcomes one residual SD below or above conditional predictions gives −1.7403 and −2.0748. The sign persists while the magnitude depends on which visits contribute. These checks cannot rule out informative dropout.

In the altered records, the three-day window retains the same 823 complete visits as the same-day comparison. Fourteen days retains the same visits as seven. The chat test checks both estimates against R. An independent R screen applies outer quartile fences to bilirubin, albumin and age before complete-case selection. It flags 133 matched visits. Omitting those visits leaves 1,668 complete observations from 297 participants. The estimate moves from −1.9137 to −1.0992 (95% interval −1.3303 to −0.8681). The direction persists, but the magnitude is sensitive to extreme observations. This controlled comparison provides no basis for declaring those observations erroneous.

The standalone browser check uses synthetic files with a missing value, a mixed numeric and text column and one deliberately extreme measurement. It verifies the field warnings without requesting a model fit or downloading tables to the browser. Separate reader tests cover missing latest results, negative mapped concentrations, duplicate keys and a wider window that admits additional observations. They compare both alternative estimates with explicit runs using those same windows and verify that a stale draw cannot alter the primary estimate.

The browser test compares estimates against independent `nlme::lme` REML fits, using the fixed-effect covariance and normal quantiles for intervals at relative tolerance 0.0001. The altered-data checks also compare the variance fraction, restricted subsets and conditional-prediction scenarios. A two-file run puts the lab table first and omits age. [Reader tests](../deploy/analysis/test_stored.py) exercise reused records, expired and future labs, incompatible windows, measurement order and missingness. A separate synthetic stress test gives 60 of 80 participants a positive exposure slope and removes their final outcome. The mixed estimate across all complete visits is positive and the intact-history estimate is negative, with both intervals excluding zero. The public-data comparison covers one cohort with a controlled perturbation. Validation on separate cohorts and other visit processes remains open.

## Reviewed preparation and refitting

The [browser journeys](../benchmarks/chat_journey.py) use deliberately introduced errors. These are software checks. The artificial codes do not describe the original study and the results provide no clinical evidence.

In the public `survival::pbcseq` check, we replaced one baseline albumin value with −999 in a copy. The researcher asks for a comparison, confirms that this code means missing and saves a separate visits file. The other two inputs retain their exact versions. The same model relates bilirubin to albumin, adjusting for age and day, across 312 participants.

| Measure | With the inserted code | After treating the code as missing |
| --- | ---: | ---: |
| Complete visits | 1,945 | 1,944 |
| Marginal coefficient (95% interval) | −0.013335 (−0.016938 to −0.0097311) | −3.9220 (−4.7316 to −3.1124) |
| Random-intercept coefficient | 0.00015248 | −2.6309 |

The marginal estimate stayed negative while its magnitude changed sharply. The independent R checks use `lm` with participant-clustered `sandwich::vcovCL` HC1 intervals and `nlme::lme` for both random-intercept coefficients. Marking the measurement missing excludes the affected visit from the fit. It does not recover the original value.

In a separate two-file synthetic check, treating one planted dose code as missing reverses the adjusted estimate from negative (120 records) to positive (119). The browser checks include reloading the conversation, downloading the HTML report and verifying that raw source files were never transferred to the browser for fitting. The tests exercise known errors and researcher-confirmed corrections. They do not validate automatic interpretation of unknown codebooks.

## Study validation and staggered uploads

The [browser journeys](../benchmarks/chat_journey.py) exercise the data library, composer, storage runner and saved reports. In the public example we split baseline records from R’s `survival::pbc` into outcomes and measurements, reverse the measurement rows and start with the first 200 records. The next upload expands outcomes to 312 records. Automatic analysis must pause until the matching measurements arrive. The researcher asks whether albumin predicts bilirubin after adjustment for age.

| Data available | Expected and observed behavior |
| --- | --- |
| 200 records in each file | Albumin coefficient −4.6574 (95% CI −6.3109 to −3.0038) |
| 312 outcomes and 200 measurements | Coverage warning and no additional saved fit |
| 312 records in each file | Albumin coefficient −3.6691 (95% CI −4.8290 to −2.5091) |

Both estimates and intervals matched separate R `lm` and `confint` calculations at relative tolerance `1e-6`. The samples overlap by design. The staged update tests computational agreement and handling of partial uploads. It provides no independent replication or clinical conclusion.

A synthetic study includes a visit before enrollment, two conflicting records at the same scheduled time, a participant with no visits and a responder count exceeding the denominator. The JSON check reports the two missing visits without returning participant IDs. A separate synthetic upload violates a declared comparison and must produce no new analysis. A subsequent valid upload doubles the numeric predictor, halving its coefficient as expected. The browser checks that retrying the same inputs produces no duplicate result and that the comparison and validation digest survive export after reload.

### Follow-up limits and visits in a monitored study

The Chromium test `test_orthodont_study_releases` starts from the 108 measurements for 27 participants in R’s `nlme::Orthodont`. In a controlled copy, the test ends follow-up for five participants at month 48 and moves the month-24 times to month 23. These changes are simulated. The protocol specifies months 0, 24, 48 and 72, a one-month window and the final month for each participant.

1. Withhold one month-23 record. Solvio should flag one missed visit out of 103 due and withhold the refit. The five participants whose follow-up ended early owe no month-72 visit.
2. Restore that record in a new release. All 103 due visits now have records, including 27 within the allowed window at month 23. The fit uses month 23 as recorded.
3. Reload the chat, ask which visits were missed across releases, and export the history. Both attempts and their denominators must remain visible. The original sex-adjusted slope was 0.0550154 per month. The new estimate was 0.0530678 (95% interval 0.0394742 to 0.0666614), matching an independent R linear fit with participant-clustered HC1 covariance and 26 degrees of freedom to relative tolerance `1e-6`. This checks computation under a known schedule. It cannot establish the effect of dropout.
4. Ask “Could visit timing explain the shift across study releases?” The history shows the estimate from a second fit assigning the scheduled time to all 27 visits recorded at month 23. The 103 observations give a slope of 0.0532192 (95% interval 0.0395412 to 0.0668972). The shift from the original falls in magnitude from −0.00194763 to −0.00179626. Most of the difference remains in this controlled example. The report includes both figures.
5. Ask “Reproduce our release results in R” in chat. The code-only download should contain no input tables. The private download includes the same manifest and the four input versions for the two successful fits. Running the downloaded script must confirm 108 and 103 observations from 27 participants and verify the coefficient, interval and shift. The script also verifies both scheduled-time fits and the difference between shifts. Altering the target slope by 0.01 must stop replay. The blocked attempt remains in the history without an estimate.

The browser repeats this sequence with a protocol file and with the same schedule stated directly in chat. The file-based test sets an absolute threshold of 0.00001, which both shifts exceed. The chat-based test sets 0.0019, which only the recorded-time shift reaches. These thresholds deliberately exercise both decision paths and have no clinical interpretation. Asking “What triggered the release alert?” should show the threshold rule in both cases. Solvio must retain the original alert when scheduled times would change the decision. R independently checks the rules and must reject a changed scheduled-time decision even if every estimate is intact.

In the second run the researcher uploads only the two data files and reloads before submitting the first update. The watch must retain the month unit, target times, one-month window and final follow-up field across reloads. Both runs check the same R reference. After uploading the corrected data, the researcher leaves the chat while the worker runs. The test checks that the notification indicates whether the same rules hold at scheduled times, omits the numeric threshold and follow-up field, and opens the correct result when selected.

The independent tests in `benchmarks/release_replay.py` also shuffle irregular visits and reverse the order of source files. They distinguish participant IDs with leading zeros, drop one participant with entirely missing outcomes and retain one with a single usable visit. Altered singleton counts, a changed interval bound and duplicate numeric visit times must fail verification even with matching input checksums.

The smaller `test_study_visit_coverage_chat` case checks three routes to the same result without starting a model or runner. The researcher supplies a protocol file, includes the schedule with the question or adds it in a follow-up. The JSON download must show the expected denominators of three, two and one, respectively, on days 0, 7 and 14. In the follow-up test, a different upload arrives between the question and the reply. The audit must still reference the file version that the researcher saw. Server tests cover mixed clocks, leap days, uncertain eligibility, overlapping windows, fractional offsets, multiple candidates and observations after follow-up. A seeded comparison checks 108,000 participant and time point combinations against exhaustive enumeration on numeric and calendar clocks.

### Background release with the browser away

The `background` case of `test_library_linked_objective` uses the same public cohort and independent R reference above. Starting from the saved 200-record model, the researcher drafts a monitoring request, sets an absolute change threshold of 0.5, uploads the first file and reloads. The researcher asks which files are missing, checks that the first file is still at version 2 and resumes by label. A duplicate submission must be rejected before the missing file is added. After its upload the test navigates away from Solvio, waits for an in-app notification, reopens the chat and downloads the report. The updated coefficient was −3.66906 (95% CI −4.829 to −2.50912). The estimate shifted by about 0.9883. Its direction and interval classification stayed the same. The test checks the updated estimate, sample size and interval against R to relative tolerance 0.000001 and checks that the worker appended exactly one result. This is a staged update within a cohort.

The update added 112 complete cases. The coefficient shifted by +0.9883 in the full data. Filtering the release to the original 200 complete cases recovered the original R coefficient to relative tolerance 0.000001 and the estimated shift was zero. The downloaded HTML includes the comparison plot and input digests. Separate fixtures check changing measurements and missingness, a reversed shift, altered coding, fewer than 12 shared cases and a failed subset fit.

A second labelled upload extends the staged cohort to 350 records. After stopping monitoring and reloading, the researcher asks “How did our estimates change across study releases?” The history shows the 200-record reference, the 312-record update and the 350-record update. The last coefficient was −3.65244 (95% CI −4.71812 to −2.58676). The browser compares the exported history to the independent R calculations and checks the saved SVG. These subsets overlap by design. They exercise changing coverage within one cohort.

The `background_missing` variant resumes without a label when only one release is incomplete. It deliberately masks age for ten of the original participants and albumin for five of those same ten in the 350-record release. The updated model uses 340 records. The fixed roster of 200 has 190 complete updates. Independent R estimates give a full shift of +1.12417, a roster shift of +0.09699 and zero shift on the same 190 complete cases. The browser checks the overlapping field counts, membership and chat explanation. The exported R script repeats the restricted fits. This is a controlled test of missingness on public data. It does not describe the missingness mechanism in the source study.

The `background_retry` case simulates a runner outage for the initial refit and all three automatic retries, with a shortened wait in the test. The researcher retries the same release in chat after service returns. The browser checks the recovered result against the independent R fit. Storage tests also upload a later version before retrying and verify that a stale retry request cannot publish the result again.

The `background_reuse` case uploads only a modified outcome file for the second update. It deliberately multiplies bilirubin by 1.2 for the original 200 records. The researcher reviews the proposed combination of outcome version 3 and measurement version 1, with version 2 excluded. The expected albumin coefficient moves from −4.65736 to −5.58883 (95% CI −7.57305 to −3.60461). The change comes from rescaling the outcome in this test. It carries no biological interpretation. The researcher asks whether the units changed. The chat must flag the factor of 1.2 across all 200 shared records, recover the original slope and interval at numerical precision, and caution against ranking shifts in the exported figure. The browser checks the comparison against R, stops monitoring and verifies that the choice survives in the downloaded history. Changing the recorded reuse version must fail R verification. Storage tests cover concurrent uploads, invalid selections and retrying after a newer upload arrives.

All four background journeys ask for R code after monitoring stops. The default archive contains only the script, model manifest and instructions. The test checks that no files transfer until the private archive is requested, executes the exported script on the pinned versions and checks that changing one file blocks replay. Run these journeys with R packages `jsonlite` and `digest` in addition to `survival`.

Run `uv run --with scipy pytest benchmarks/release_replay.py` to compare the R implementation against the runner's linear, logistic and Cox engines. These fixed-seed numerical fixtures include tied times, shuffled rows, a missing covariate, both CSV and TSV, binary group coding and distinct text identifiers such as `01` and `1`. Each family must also reject a deliberately altered upper confidence bound. Three more cases reverse the predictor scale with the transformation `160 − 2 × exposure`. The R check must reproduce each paired estimate with the interval limits in the correct order and reject changes to the recorded multiplier or converted bounds. The fixtures test arithmetic and input handling. They do not validate the scientific appropriateness of a model.

Separate tests interleave two labels, block contradictory records, simulate lease expiry, reject late publication, stop during recovery and deactivate the investigator before execution. These tests use filesystem storage and a simulated S3 backend.

## Dictionary validation and recipe replay

The [chat tests](../benchmarks/chat_journey.py) use a synthetic two-arm study with a score bounded from 0 to 100. The first table has four records. Solvio converts two arm labels to codes and blanks one documented missing token. The browser reopens the audit after a reload, applies the same recipe to three follow-up records with reordered headings and checks that the recorded missing-code correction moved to the third input row. A third table includes a score of 105 and must block saving. The test checks that the browser receives no raw study file and sends no model request.

A separate two-file regression check uses a dictionary with different rules for the outcome and dose tables. The prepared fit must reproduce the sign reversal described above, preserve the other file's version and identify the dictionary in the downloaded report. These are controlled tests of the declared rules. Study personnel must establish the validity of those rules.

The [library tests](../tests/test_research_files.py) also check conflicting definitions, mismatched headings, required values, numeric limits, cross-project access, edits to the source library, replay of an older recipe and rejection of a modified transformation count.

## Trajectory selection and time-updated survival

The [linked chat benchmark](../benchmarks/chat_journey.py) uses the same public data and controlled changes described above. Run the browser checks with `uv run --group website pytest -q benchmarks/chat_journey.py -k library_visit_units` after rebuilding the personal analysis image and frontend.

| Investigation | Observed result |
| --- | --- |
| Original 1,945 visits with age and albumin | Quadratic time with correlated random intercepts and slopes. Albumin estimate −1.2739 (95% interval −1.6247 to −0.9232). Participant slope SD 0.004124 per day. |
| Shifted lab times and 144 deliberately missing outcomes | Linear time with random slopes. Available-outcome estimate −0.9170. Pooled across 20 completions, −0.9171 (−1.2329 to −0.6013). |
| Time to death, adjusted for age, 312 people | Baseline bilirubin hazard ratio 1.1648. Time-updated hazard ratio 1.1947 (1.1723 to 1.2176). 285 people had updates across 1,807 intervals. The analysis ignored 138 measurements at or after the endpoint. |

The original trajectory comparison checks the exposure coefficient, slope SD and maximum-likelihood AIC against `nlme::lme`. The survival comparison uses `survival::tmerge` and `coxph` with Breslow ties and checks interval counts, both hazard ratios and confidence limits. The baseline estimate here adjusts for age alone. The earlier four-file example also adjusts for baseline albumin.

[Additional reader tests](../deploy/analysis/test_curves.py) use generated repeated records to check curve values, confidence limits, slope SD, AIC and time-updated risk sets against R. A dense covariance calculation checks the grouped solver, including a participant with no observed outcome. The imputation checks cover repeatability and the interval width calculated in R from the runner’s within- and between-imputation variances. They do not independently reproduce the stochastic draws or establish repeated-sample coverage. A separate check verifies that changing all values measured at or after follow-up ends has no effect on the time-updated result.

These checks address numerical agreement and chat behavior on one public cohort and generated records. The choice of model, the observation process and the missingness assumptions still need evaluation in independent populations.

## External survival validation

Can a model rank participants in another study while misrepresenting the differences in their risks? The [two-file chat workflow](data-library.md#validate-a-survival-model-in-another-cohort) tests this with a baseline Cox model. The model specifications here exercise validation behavior. They are exploratory and have no clinical application.

The [reference script](../benchmarks/survival_validation.R) reads [Rotterdam](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/rotterdam.html) for training and [GBSG](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/gbsg.html) for validation from R survival 3.8-6. Rotterdam includes 2,982 participants. GBSG contains 686 complete prognostic records from a node-positive trial. Study-specific prefixes distinguish the existing ID namespaces. Both tables use follow-up in days and the first recurrence or death as the event.

In Rotterdam, 43 deaths occurred after documented recurrence follow-up ended without a recorded relapse. The primary analysis censors those records at last recurrence follow-up. The second preparation assumes they remained recurrence-free until death. Both analyses use the same GBSG validation participants. This is a sensitivity analysis, not independent confirmation of a revised model.

| Training specification | Training C | Validation C (95% CI) | Calibration slope (95% CI) | Predicted risk at day 1,095 |
| --- | ---: | ---: | ---: | ---: |
| Positive nodes and age | 0.647 | 0.638 (0.605–0.672) | 0.653 (0.504–0.802) | 36.1% |
| Positive nodes alone | 0.650 | 0.645 (0.613–0.677) | 0.654 (0.506–0.801) | 36.4% |
| log(1 + positive nodes) and age | 0.647 | 0.642 (0.609–0.675) | 1.207 (0.940–1.474) | 41.0% |

**What held up.** All three rankings were above chance. Neither alternative clearly improved ranking in a paired comparison. The original model gave a mean prediction near the Kaplan–Meier risk of 35.7%, yet its calibration slope suggested exaggerated risk differences. The transformed specification moved the slope toward one while increasing the average prediction error. Elapsed-time tests flagged nonproportionality in training, so a single slope may obscure changes over follow-up.

**A failed specification.** A third prompt put age first, which made age alone the reduced model. Its validation C was 0.481 (95% CI 0.446–0.517), consistent with chance. The paired difference relative to nodes and age was −0.157 (95% CI −0.200 to −0.114). The comparison tests whether Solvio distinguishes a meaningful loss in ranking from the inconclusive differences above. It reuses the same participants.

**What could explain the difference.** Mean node count shifted by 0.52 training standard deviations. Restricting the original score to the 681 participants within both training ranges gave C 0.641. Early censoring occurred in 1.4% of training and 18.8% of validation participants. Counting the later deaths changed the original model's validation C to 0.636, its slope to 0.656 and its average prediction to 35.9%. These checks leave the main interpretation intact. They cannot isolate a cause, establish independent censoring or rule out selection bias.

**Reproduce the check.** Build the frontend and run the following command with Chromium, R and the survival package installed.

```sh
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest -q benchmarks/chat_journey.py -k public_survival_validation
```

The [browser test](../benchmarks/chat_journey.py) uploads both tables, asks the question in chat, checks scores, intervals and risk against independent R calculations, selects a score, downloads HTML, SVG and R, executes the downloaded script and verifies replay after reload. No external model or search call is required. The initial calculations are deterministic. This exercise covers three prompts and two prepared versions of a single study pair. It cannot measure general language understanding or first-time researcher success.

Cox fits and baseline hazards use Breslow ties. Harrell C counts equal risk scores as half credit and compares same-time failures with censored records. For each participant, the influence contribution is their concordance credit minus C times their comparable pair count, divided by the total number of comparable pairs. Paired standard errors use the norm of the difference in these contributions. The intervals condition on the training fit. Calibration slopes use a validation Cox model with the frozen score as its sole covariate. The validation fit never updates predictions. Time trends use elapsed-time score tests against R's cox.zph. Comparisons are exploratory with no multiplicity adjustment.

For a distinct longitudinal check, see [Berkeley and Chard growth cohorts](../benchmarks/first-use.md#longitudinal-imputation-and-external-validation). External validation of linked time-varying covariates and correction on a third independent cohort remain open.

## Outcome-first predictor comparisons

The [chat journeys](../benchmarks/chat_journey.py) use R's bundled swiss and MASS::Pima.tr tables, exported without row names. Each journey uploads the original CSV to a personal library, names only the outcome, selects a plotted factor, requests a change and checks the revised analysis after reload. The browser downloads HTML, SVG and executable R for both results. The test reruns the downloaded code and compares the estimates, intervals, Holm probabilities, deletion estimates, chart values, fold counts, resample counts, model scores and factor decisions. The R fits use lm and binomial glm. The implementations share the design and deterministic splits.

| Input and question | Held-out baseline → joint | Same-row revision | What changed |
| --- | --- | --- | --- |
| swiss, 47 rows. What predicts Fertility? | RMSE 12.41 → 7.364 | Remove Education → 9.174 | Error rose in 490 of 500 paired resamples. Only Education passed all original checks. Agriculture changed from +0.1942 alone to −0.1721 adjusted. |
| MASS::Pima.tr, 200 rows. Which factors predict type? | Brier score 0.2281 → 0.1800 | Drop skin → 0.1786 | The apparent improvement repeated in 471 of 500 resamples. Solvio flagged it as uncertain. No individual term passed all checks. |

Each row is held out once over five shuffled folds with seed 1701. The baseline predicts the training fold mean. A factor’s plotted contribution is 100 times the difference between reduced and full mean squared error divided by baseline mean squared error. Each fold refits the models from scratch. Sign reversal checks refit the other terms one at a time on the same complete sample, testing the direction against zero for slopes and one for odds ratios.

The exploratory rule requires the joint model to beat the baseline, the factor to improve overall error and at least four folds, and positive gains in at least 488 of 500 paired resamples of test rows with replacement (seed 871). It also requires Holm-adjusted p below 0.05 across joint terms and a nominal 95% interval on the same side of the null after deleting the row with largest Cook’s distance. Resampling holds predictions fixed. It measures sensitivity to the mix of test rows and omits training uncertainty. The threshold is a heuristic, with no calibrated false-positive guarantee.

A [synthetic stress test](../frontend/tests/factorStudy.test.mjs) exposed a known noise variable that passed Holm and four folds with a gain of about 0.025% of baseline error. This motivated the resampling check. The same fixture is now a regression test and cannot serve as independent validation of the new rule. These journeys check reproducibility for supported prompts. They do not measure general language understanding, external validity or clinical utility.

## Cross-site predictor checks

The [browser tests](../benchmarks/chat_journey.py) use the public tables from the [institution benchmark](../benchmarks/institution_reference.R). The test fixes the source assignments before fitting. It uses the files named train and calibration as training and untouched external scoring inputs in this exercise. No recalibration is performed. These are previously used public benchmarks, so the tests assess implementation and convey realistic failure patterns. Prospective, blinded validation remains open.

| Data and endpoint | Training folds → external | External error predicting the training mean | Predictor finding |
| --- | --- | --- | --- |
| [UCI Heart Disease](https://archive.ics.uci.edu/dataset/45/heart+disease), Cleveland → Hungarian processed files, disease indicator | Brier score 0.1927 → 0.2225 | 0.2403 | Pulse contributed +10.78% internally and −5.34% externally. The apparent external advantage of omitting pulse was uncertain. |
| [NCCTG lung](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/lung.html), sites 2–11 → sites above 12, patient rating | RMSE 14.22 → 12.29 | 15.01 | The clinician rating contributed +17.57% internally and +31.57% externally. The external gain was positive in 500 of 500 paired resamples. |

The heart comparison used 303 and 293 complete records. Below or at the training pulse split of 153, the external contribution was −10.09% (215 rows). Above it, the contribution was +7.75% (78 rows). Mean predicted minus observed was +0.1825 and +0.0838 respectively. Both contributions use overall external baseline error as the denominator. This follow-up was triggered by the observed result. The partition does not resolve whether measurement, population or sampling differences account for the change.

The lung comparison used 80 and 84 complete records from different institutions in one study. Its sex column was recoded from 1/2 to 0/1 in both tables. Both tests assign source-specific row identifiers for replay. Study and site assignments provide the basis for separating cohorts. These generated IDs cannot verify individual identity across source databases.

The first test asks a single question with two file references. The second starts with just the training file, then validates the saved model in a follow-up. Both reorder validation headers, inspect a chart point, download the report and SVG, execute the exported R script and replay after reload. The R comparison checks omission scores, resample counts, factor verdicts, mean prediction bias, predictor shifts, range violations and subgroup contributions. Both implementations share the same definitions. No language model grades these answers.

A term must pass the [internal checks](#outcome-first-predictor-comparisons) before it can be confirmed. In validation, the whole model must improve on the fixed training mean and including the term must improve on its frozen omission model. Both gains must be positive overall and in at least 488 of 500 paired resamples. The training mean, coefficients and cutoffs stay fixed. The diagnostic split uses the unconfirmed factor with the largest training gain, or the factor with the most negative external contribution if none lost support. It uses the lower training median or 0.5 for binary fields. This heuristic does not control the error rate across exploratory follow-ups.

To reproduce, build the frontend and set `SOLVIO_TEST_HEART_ARCHIVE` to the absolute path of the UCI ZIP. With R survival and Chromium available, run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k factor_transfer`.

## Third-cohort correction checks

The [chat journeys](../benchmarks/chat_journey.py) extend the [cross-site checks](#cross-site-predictor-checks) with the third table from the [institution benchmark](../benchmarks/institution_reference.R). Solvio fits on training, selects on calibration and evaluates one frozen alternative on test. These datasets have been used in earlier development work. Within each run the test data stay out of strategy selection. This is a reproducibility exercise, not prospective validation.

| Input and proposed change | Original → proposed on calibration | Original → proposed on test | Decision |
| --- | --- | --- | --- |
| Heart disease, adjust the intercept and slope of predicted log odds | Brier score 0.2225 → 0.1949 | 0.1571 → 0.2295 | Reject the change |
| Lung study, omit age | RMSE 12.29 → 12.26 | 11.33 → 11.23 | Inconclusive |

- **Heart disease.** Training used Cleveland, calibration used Hungary and testing pooled Switzerland and VA. The proposal improved four of five calibration folds. Mean predicted minus observed changed from +0.1562 in calibration to −0.09533 on test before adjustment. Adjustment widened the test gap to −0.2861. The reduction in mean squared error was −0.07244 with a paired bootstrap interval of −0.08906 to −0.05516. Site pooling describes this mix and can hide different site-level results.
- **Lung study.** The test used sites 1 and 12, separate from the training and calibration sites within one study. Omitting age helped in three calibration folds and was exploratory. The estimated reduction in test mean squared error was 2.22 with an interval of −2.155 to 6.56. The test cannot establish benefit.

The fixed candidates are an intercept correction, an intercept plus positive slope correction when estimable, and training models that omit each predictor in turn. Five deterministic calibration folds estimate scores for the corrections. Frozen omission models are evaluated on the same rows. A candidate must improve aggregate error and at least four folds to qualify. The lowest qualifying error wins. If none qualifies, only the leading exploratory candidate is tested. Recalibration coefficients are then estimated on the whole calibration table. No other candidate is ranked on test outcomes.

Solvio resamples paired test errors 500 times with seed 871. The 13th and 488th sorted mean differences form a percentile interval. Positive values favor the change. Support requires qualification and positive lower limits against both the original model and the training-mean forecast. These intervals condition on fixed predictions and assume independent observations. They omit selection and model-fitting uncertainty.

The test executes the downloaded R program, compares selection, scores, prediction bias and paired bounds, checks the chart and report, blocks reuse of a scored file and replays all three pinned versions after reload. The [synthetic tests](../frontend/tests/factorStudy.test.mjs) hold the first two inputs fixed while reversing a shift in the third. The selected proposal and fits must remain identical even as the verdict changes from benefit to harm.

Use the same archive and dependencies as the cross-site checks and run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k factor_correction`.

## Cohort dictionary checks

The Chromium test `test_dictionary_review` in `benchmarks/chat_journey.py` uses the same R preparation and public UCI Heart Disease archive as the [cross-site predictor checks](#cross-site-predictor-checks). The test creates two controlled codebooks and changes the representation of two fields in a copy of the second table. The visit labels, methods and mappings are test inputs. They do not describe actual differences between the original study protocols.

| Check | Observed in chat |
| --- | --- |
| Compare CSV and TSV dictionaries | Propose multiplying beats per second by 60, reverse the binary labels in one step, retain age and keep the differently timed outcome separate. |
| Check both tables in a follow-up | Identify 0 missing rate values among 303 reference rows and 1 among 294 external rows. No participant identifiers appear in the saved mappings. |
| Replace a dictionary and reload | Reproduce the original review using version 1 even with version 2 available. Filtering to the conflict still exports all four proposals. |
| Ask to validate the outcome | Pause before scoring because the reviewed endpoint timing differs. No additional chat job is submitted. |

The browser test blocks external model and search calls. Separate unit tests cover concentration scales, transformed values, ambiguous matches, unknown and conflicting units, time and specimen differences, invalid category codes, altered input hashes, project scope and scoring checks across three files. These tests establish behavior for controlled differences. Independent adjudication of unfamiliar site dictionaries remains open.

## Harmonized validation in chat

The Chromium test `test_mapping_application` follows a four-file review with “Apply the reviewed mappings and rerun validation for disease. Did the conclusions change?” It uses the same public UCI Heart Disease cohorts as the [cross-site predictor checks](#cross-site-predictor-checks). For this test the dictionaries specify matching outcome timing. The fixture deliberately expresses pulse in beats per second and reverses the sex codes in a copy of the external data. These are controlled representation changes, not observed differences in site protocols.

All 303 Cleveland training records and 293 of 294 Hungarian validation records were complete. One missing pulse stayed blank in the exported CSV. Applying the mappings restored the original measurements and labels. The uncorrected diagnostic and the harmonized model used the same eligible participants.

| Check | Observed |
| --- | --- |
| Brier score with deliberately mismatched predictors | 0.62792 |
| Brier score after harmonization | 0.22251 |
| Brier score from predicting the training mean | 0.24030 |
| Paired error reduction and 95% percentile interval | 0.40540 (0.35181 to 0.45797) |
| Resamples favoring the aligned model over the training mean | 454 of 500, below the required 488 |

The observed ranking reversed. The model still lacked sufficient support against the training mean and none of pulse, age or sex passed both the training and external checks. Improving a deliberately mismatched diagnostic is insufficient evidence for a transferable model.

The browser reloaded the saved result, reproduced the comparison and downloaded the ZIP. The test verified both CSV hashes, compared every row with the original preparation and executed the exported base R script. Both scores, the paired change and both interval bounds agreed within 0.000001, as did the set of supported predictors. Separate [continuous outcome tests](../frontend/tests/mappingRun.test.mjs) cover a changed conclusion, unchanged coding and withholding an invalid comparison after an outcome unit change.

Use the archive and dependencies from the cross-site checks and run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k mapping_application`.

## Locked harmonization test

The browser test `test_locked_mapping` extends the [two-cohort check](#harmonized-validation-in-chat). It trains on Cleveland (A), checks the mappings on the Hungarian cohort (B) and reserves a pool of the Switzerland and VA records (C). Both B and C have deliberately changed pulse units and reversed sex codes in copies of the public data. The dictionaries and representations are controlled test inputs. This exercise checks the software's conclusions under those conditions. It does not establish the equivalence of the actual study protocols.

The test registers a minimum absolute Brier score reduction of 0.02 before reading C. This cutoff exercises the decision rule and has no established clinical interpretation. The browser records file requests and verifies that neither registration nor reloading the plan downloads C. A separate chat request starts scoring.

| Measure | Earlier cohort B | Held-out cohort C |
| --- | ---: | ---: |
| Complete participants | 293/294 | 269/323 |
| Uncorrected diagnostic | 0.62792 | 0.14634 |
| Harmonized Brier score | 0.22251 | 0.15706 |
| Reduction (positive favors harmonization) | 0.40540 | −0.01071 |
| Paired 95% interval | 0.35181 to 0.45797 | −0.03994 to 0.01901 |
| Training mean forecast | 0.24030 | 0.28069 |

The large observed reduction on B did not persist. On C the upper bound was below 0.02. The interval included zero, leaving the direction uncertain. Separately, the aligned model beat the training mean in 500 of 500 resamples. The low diagnostic error on C cannot establish that mismatched predictor codes are correct. This pooled test does not establish performance at each site. The interval conditions on complete rows, fixed predictions and independent participants.

The test reopens the conversation, reproduces the result, checks the exported cohort labels and runs the downloaded R script. Both scores, the change, the interval bounds and the threshold agree within 0.000001. The two decisions also agree. Additional tests exercise altered plans, repeated files, participant overlap, duplicated analysis rows with new IDs and the difference in RMSE for a continuous outcome.

Use the same archive and dependencies as the [cross-site checks](#cross-site-predictor-checks) and run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k locked_mapping`.

## Explaining a failed replication

The [locked harmonization test](#locked-harmonization-test) also checks the follow-up investigation in chat. It uses the same UCI Heart Disease cohorts and controlled changes to pulse units and sex codes. The locked C result remains a reduction of −0.01071 with a 95% interval from −0.03994 to 0.01901. The interval falls short of the registered 0.02 improvement and includes zero.

| Scored group | Complete | Observed event rate | Mean prediction before mapping | Mean prediction after mapping | Brier score reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier B | 293/294 | 36.2% | 99.1% | 51.8% | 0.40540 |
| Test C | 269/323 | 85.1% | 99.2% | 75.6% | −0.01071 |
| Site 1 in C | 122/123 | 93.4% | 99.2% | 73.4% | −0.06969 |
| Site 2 in C | 147/200 | 78.2% | 99.3% | 77.4% | 0.03823 |

The uncorrected model predicted an event nearly every time. Such predictions can score well in a group with many events. When C’s event and non-event groups were weighted to B’s proportions, the reduction moved to 0.24745. Of four separate comparisons, only matching the outcome mix narrowed the gap. The other checks split on pulse, age and sex. Using outcome labels this way is a retrospective sensitivity check. It cannot estimate performance in a new population.

Pulse was missing for 54 participants in C and one in B. The event rate among the 54 excluded participants in C was 64.8%. Mean prediction error after alignment went from +15.6 percentage points in B to −9.5 in C. Omitting Site 1 reversed the direction of the pooled score change. These observations suggest checking recruitment, outcome ascertainment and missing measurements by site. With two sites, each omission leaves just one site. None of these observations establishes the cause of the difference or justifies changing the locked result.

The browser test checks replay after reload, switching the figure to coverage, revealing and hiding the site names locally and exporting the record. The downloaded base R program recalculates the cohort and site scores, site omissions, field summaries, reweighting and excluded outcomes. The test compares these with the stored aggregates to an absolute tolerance of 0.000001. Use the archive and dependencies from the [cross-site checks](#cross-site-predictor-checks) and run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k locked_mapping`.

## Testing registered explanations

The browser test `test_explanation_registration` uses the same training cohort, reference cohort and controlled mapping changes as the [failed replication check](#explaining-a-failed-replication). It divides the pooled Switzerland and VA files into disjoint participant sets before the chat starts. Every third row starting with the first goes to D. The remaining 215 rows form C. These records were used together in the earlier software benchmark. This split tests the registration and scoring workflow. It cannot establish prospective validity or generalization to a new institution.

The Brier score reduction in this smaller C was −0.01478 (paired 95% interval −0.04703 to 0.02011). The interval crossed the required 0.02, so that decision remained inconclusive. The browser registered four directional predictions, reloaded the conversation and checked that neither step downloaded D. It then tested them with a separate chat request. Of 108 participants in D, 87 had complete model fields.

| Contrast in D | Estimate | Adjusted interval | Interpretation |
| --- | ---: | ---: | --- |
| Reduction at B’s event mix minus observed reduction | +0.27861 | 0.17220 to 0.40818 | The estimated reduction increased under reweighting |
| Event proportion among excluded participants minus scored participants | −0.31527 | −0.61957 to −0.01630 | Excluded participants had a lower proportion of events |
| Mean prediction error in D minus the fixed B value | −0.26037 | −0.35572 to −0.15571 | Average prediction error shifted downward |
| Site 1 reduction minus remaining sites | — | — | One site had fewer than five scored non-events |

The three estimable contrasts supported their registered directions. The unavailable site comparison stayed in the four-test adjustment. The first contrast uses outcome information and cannot predict how much a change would help in deployment. These patterns cannot establish the cause of the shortfall.

The browser test checks that the original record survives registration and scoring, reopens the result, reruns the checks and executes the exported R program. R reproduced the three estimates and interval limits within 0.000001. Site matching and suppression are handled in the browser. Additional tests cover a reversal after site reordering, duplicate participants, altered predictions, replay and attempts to swap the reserved version or omit a check.

Use the archive and dependencies from the [cross-site checks](#cross-site-predictor-checks) and run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k explanation_registration`.

### Replication evidence report

The same browser test continues from the [registered checks](#testing-registered-explanations). A single chat request starts a PubMed investigation. The test supplies three simulated abstracts and simulated screening responses. It exercises actual search selection, passage validation, source numbering, page reload, report export and offline replay. It checks that no additional library files download during the investigation, that the screening prompts omit the local outcome and that the report preserves supported and unavailable tests.

Separate tests cover reversed directions, publication alerts, conflicting identifiers, unrelated papers, missing passages, failed searches, altered query terms and review before each search. These are software checks. They do not measure live PubMed recall, model accuracy or the scientific applicability of retrieved studies.

In a separate live NCBI retrieval check, Solvio paired “prediction model” with “external validation”, then chose “case mix” and “missing data” from the gaps in the retained results. Each search produced a pool of 24 abstracts and six retained records before model screening. Across 18 distinct records the sentence matcher returned candidates for all four topics. This check used the retrieval and matching functions only. It did not call a cloud model or assess the candidates for scientific relevance. Results can change as PubMed updates.

### Statistical evidence comparisons

The [chat comparison](chat-analysis.md#compare-estimates-with-published-studies) browser check uses the public MASS birthwt data and checks a regression against R. The next chat message requests a literature comparison. Three simulated abstracts and controlled screening responses exercise an opposing interval, an interval in the same direction and an interval spanning zero. The check follows the selected search terms, reloads the thread, exports the report and verifies the replay. The simulated papers have no scientific evidentiary value.

Run `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k public_regression_in_chat` with the browser test dependencies and R installed. Additional offline checks in `tests/test_estimate_evidence.py` and `tests/test_orchestrator.py` exercise interval labels, changed coding, ambiguous results, excluded records, search review, stale analyses and modified follow-up terms.

A separate live NCBI check ran two queries per pair, one targeting method labels with both concepts in the title, then one targeting association wording in the title or abstract. The six pairs were smoking and birth weight, hypertension and stroke, obesity and mortality, diabetes and mortality, smoking and lung cancer, and obesity and asthma. Across the candidate pools, keeping the first occurrence of each PubMed record gave 220 distinct records. Eight passed the initial passage and interval checks. Seven required review of qualifications or measures. One passed the directional eligibility checks using a test interval and matching variable labels.

This check exercised retrieval and deterministic comparison before model screening. It used no patient records or cloud inference. It measures neither recall nor accuracy. No independent reviewer established comparability. That abstract-only check missed complex sentences and did not evaluate full text. A sparse result leaves the question open.

### Study comparability checks

The [chat comparison](chat-analysis.md#which-studies-support-our-result) uses a deterministic assessment after extraction. In the browser test above, the researcher refits the model without age. The comparison reads the remaining adjustment variable from the revised fit, picks up explicit cohort and unit descriptions in the follow-up and checks the cited methods wording. The test inspects the search terms and screening requests, then verifies the exported report after reloading. The papers and researcher descriptions are controlled inputs for testing.

Run `SOLVIO_CLOUD_ONLY=1 uv run pytest tests/test_study_comparability.py tests/test_estimate_evidence.py tests/test_estimate_extraction.py`. These checks vary the population, measurement scale, exposure definition and adjustment set while holding the numerical result fixed. They also exercise uncertain context, ratio and difference nulls, conflicting model descriptions, isolated study records and compatibility with older reports.

Replaying the saved PubMed samples above exposed an ambiguity in population extraction. A percentage describing the composition of a cohort could be mistaken for a subgroup restriction. A regression check now covers that case. These samples informed development. Measuring missed discrepancies and false agreement requires independent review on new study pairs.

### Disagreement refits

The browser regression journey now includes a fourth simulated PubMed record with an opposing interval. It exercises three [sensitivity checks](chat-analysis.md#rerun-analyses-to-investigate-a-disagreement) against the same public MASS data. After removing age from the saved adjustment set, the test checks an age restriction, reintroduces age and changes the outcome from grams to kilograms. Reference coefficients and confidence limits come from separate R `lm` and `confint` fits. Reloading and supplying the same local input must reproduce the download.

The controlled cases in `frontend/tests/reconciliation.test.mjs` include a subgroup reversal, a changed complete-case sample, binary event coding, multiplicative odds transformations, sparse groups and edited inputs. R linear and logistic fits provide additional numerical checks on the threshold and odds-ratio refits. The backend checks in `tests/test_study_comparability.py` cover ambiguous or excluded evidence and incompatible units. These are software tests. The simulated publications provide no independent evidence about the dataset. Prospective testing against independently reviewed disagreements remains open.

### Published disagreements and time models

Three targeted checks use five original PubMed abstracts. The benchmark supplies the article identifiers and numerical anchors. It exercises interval matching, publication alerts, decisions to withhold refits and the explanations in the report. It does not evaluate search recall or a model's ability to discover an explanation.

| Published example | Expected decision |
| --- | --- |
| BMI and mortality in [Flegal et al.](https://pubmed.ncbi.nlm.nih.gov/23280227/) and the [Global BMI Mortality Collaboration](https://pubmed.ncbi.nlm.nih.gov/27423262/) | Flag several exposure ranges and intervals. Match category and reference boundaries before comparing the broad overweight estimate with either narrower band. |
| Hormone therapy and coronary outcomes in [Grodstein et al.](https://pubmed.ncbi.nlm.nih.gov/8672166/) and the [WHI trial](https://pubmed.ncbi.nlm.nih.gov/12117397/) | Withhold the record with a correction alert and require endpoint matching for the trial's multi-outcome passage. The observational relative risk and trial hazard ratio also use different measures. |
| [ARIC analysis of obesity and mortality after heart failure](https://pubmed.ncbi.nlm.nih.gov/27283142/) | Flag exposure timing. The estimates before and after disease onset cannot both represent the same baseline measurement. |

Reproduce from the repository root with network access for the first download.

```sh
mkdir -p output/validation
curl -fsS 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=23280227,27423262,8672166,12117397,27283142&retmode=xml' -o output/validation/reconciliation-published.xml
SOLVIO_CLOUD_ONLY=1 uv run pytest -q benchmarks/published_disagreements.py
```

All three are cases where a direct rerun would be misleading. They informed the implementation. They cannot measure performance on unseen studies or establish how often a refit correctly explains a real disagreement.

**Independent numerical checks.** With R, `survival` and `nlme` installed, run `npm test --prefix frontend`. The time-model tests check the Cox coefficients on the hazard ratio scale and common-row controls against `coxph` on NCCTG lung data. They compare Orthodont slopes and normal-approximation interval bounds against `lme` for the overall and female samples. The tolerance is 0.000001 in absolute units. Additional controlled cases check incomplete visits, changed baseline fields, proportional hazards cautions, file identity and whether the same age restriction reverses direction in both cohorts.

**Chat checks.** Build the frontend and [prepare the UCI archive](../benchmarks/first-use.md) before running `SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k 'longitudinal_disagreement_chat or two_cohort_disagreement_chat or cox_disagreement_chat'`. The tests use real NCCTG lung, Orthodont and UCI Heart Disease measurements with simulated search and screening results. The NCCTG check requires the proportional hazards warning seen independently with R’s `cox.zph`. A change from age and sex adjustment to age alone is checked against separate R logistic fits on Cleveland and Hungarian records. Reopening both files must reproduce the supplement. These are software checks using public data. The simulated conflicting estimates have no clinical meaning.

The following reference values are software regression targets. Each row uses a separately fitted model. The two UCI rows use the processed maximum heart rate field named `pulse` by the benchmark. [UCI Heart Disease data dictionary](https://archive.ics.uci.edu/dataset/45/heart+disease).

| Dataset | Check | Participants | R reference |
| --- | --- | ---: | ---: |
| NCCTG lung | Performance hazard ratio, replacing age with ECOG on common rows | 226 | 1.00744 |
| Orthodont | Annual distance slope, full cohort | 27 | 0.660185 |
| Orthodont | Annual distance slope, female participants | 11 | 0.479545 |
| UCI Cleveland | Pulse odds ratio adjusted for age | 303 | 0.960107 |
| UCI Hungarian | Pulse odds ratio adjusted for age | 293 | 0.969074 |

### Live investigations from uploaded files

[Live browser check](../benchmarks/live_disagreements.py) · [Coverage for all six runs](../benchmarks/live_disagreements.coverage.json) · [Chat workflow](chat-analysis.md#rerun-analyses-to-investigate-a-disagreement)

The test used public data through the upload controls. Each case started in a fresh chat with a research question and a follow-up asking for a comparison with publications. No PMID, author, publication year or simulated abstract was supplied. For survival analysis the test explicitly reviewed time origin, event and censoring codes and saved the fit. The comparison then ran without manual search approval. The two-cohort case supplied the second file through the validation prompt.

Solvio fit the models locally and searched live NCBI PubMed. Anthropic returned `claude-haiku-5-5` on the recorded screening calls. Numerical comparisons and report reconstruction use deterministic code. The test checks the uploaded file fingerprint, the absence of a new file attachment on the evidence request and the exported replay against the reconstructed report. R independently fits the exported CSV bytes and checks estimates and interval bounds to 0.000001. For the validation cohort it also checks observed and predicted means.

| Uploaded public data | Local analysis | First live search and assessment |
| --- | --- | --- |
| [Community fatty liver cohort](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/nafld.html), 2,989 index cases with BMI, 297 deaths | Crude Cox HR 0.641 for BMI ≥30 vs <30. Follow-up rounded up to weeks, Efron ties. | 18 PubMed records retained. The initial comparison held a trauma odds ratio apart from the HR. It missed a feasible local sensitivity analysis. |
| [MASS birthwt](https://stat.ethz.ch/R-manual/R-devel/library/MASS/html/birthwt.html), 189 births | Smoking and low birth weight, age-adjusted OR 1.997 | 12 retained. A [published summary OR](https://pubmed.ncbi.nlm.nih.gov/28403455/) was numerically close. Exposure timing, the reference and adjustment still needed review. |
| [UCI Heart Disease](https://archive.ics.uci.edu/dataset/45/heart+disease), 303 Cleveland and 293 complete Hungarian records | Training OR 0.960 per unit of maximum heart rate, adjusted for age and sex. In the second cohort the mean prediction was 0.518 and the observed fraction was 0.362. | Six retained. Two follow-ups returned zero matches. A prediction check in a second cohort cannot confirm an exposure effect. |

**Apparent disagreement.** The [post-stroke study](https://pubmed.ncbi.nlm.nih.gov/33566870/) reported an HR of 0.56 for the obese category relative to non-overweight participants. A [meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC4855514/) reported 1.18 for all grades of obesity relative to normal weight. Both were retrieved without supplying the citations. Eligibility, follow-up and BMI reference categories differ. Solvio now shows grouped estimates with their category wording and keeps them outside the direct numerical comparison.

**Repeatability.** The second run retained the conflicting reports but lost a [heart failure study](https://pubmed.ncbi.nlm.nih.gov/41632717/) that described adjustment for age, sex and additional covariates. Solvio now reserves room after direct estimates for one eligible methods passage. On the third run the article triggered an exploratory check on the same 2,989 records. Adding age and sex gave HR 0.948 (95% CI 0.747 to 1.204). The browser and R agreed. Proportional hazards diagnostics flagged time dependence. The exposure in the paper was BMI per point and the paper included more adjustments. This check cannot resolve the published disagreement. The report contains the rationale and the local supplement contains the actual refit.

**Empty search recovery.** The repeat heart study investigation widened the final search from titles to titles and abstracts after a zero-hit method search. It kept the two public concepts and required interval wording. PubMed returned 11 matches. Four new records brought the retained set to ten. No unambiguous numerical comparison was available. The report left the question open. A researcher should check maximum heart rate against the definition of `pulse` before using a published estimate.

The three initial runs, two mortality repeats and one heart study repeat recorded 48 model responses. All six saved reports replayed with matching analysis fingerprints. The coverage file records PubMed hits, screening counts per search, retained identifiers and snapshot digests. Counts can overlap across searches. A screening count of zero means no batch screening was recorded for that search.

These are development cases. Repeated searches can return different articles. A clean report replay measures reproducibility of the saved evidence. It cannot measure retrieval recall, demonstrate that the interpretation is correct or replace independent review.

**Reproduction.** Requires R with MASS and survival, Playwright Chromium, the [UCI archive](../benchmarks/first-use.md), network access and an exported Anthropic API key. This opt-in run incurs API charges. Keep output private. It includes saved analyses, source excerpts and report replays. Each case allows up to three PubMed searches plus a linked full-text request. Use a new output directory each time.

```sh
npm run build --prefix frontend
mkdir -p output/validation
export SOLVIO_CHAT_OUTPUT="$(mktemp -d "$PWD/output/validation/contrast.XXXXXXXX")"
export SOLVIO_TEST_HEART_ARCHIVE="$PWD/output/validation/institutions/heart.zip"
SOLVIO_CLOUD_ONLY=1 SOLVIO_LIVE_DISAGREEMENTS=1 SOLVIO_PROVIDER=anthropic \
  SOLVIO_MODEL=claude-haiku-5-5 uv run --group website pytest -q benchmarks/live_disagreements.py
```

### Trial comparisons against independent reviews

**What changed.** When a verified investigation compares at least two distinct PubMed records identified as trials without publication alerts, Solvio can devote up to eight findings and 270 words to the comparison. It asks how eligibility, actual treatment uptake, controls, outcomes and timing affect interpretation. Saved analysis comparisons and unresolved numerical contrasts retain their own instructions. A separate wording check warns about using interval overlap to explain a discrepancy or claim equivalence. This warning asks for a direct comparison. It does not calculate one.

**What we tested.** The [four questions](../benchmarks/review_pairs.json) each use two different trial reports. Only the review direction in the [grading key](../benchmarks/review_key.json) is based on the cited independent synthesis. The population, measurement, method and uncertainty criteria were written for this evaluation. The full reviews cover more evidence than each pair and may include the same trials. The target is a compatible interpretation within the scope of the excerpts. These historical comparisons do not establish current care recommendations.

| Independent reference | Trial reports | Reason for comparing them |
| --- | --- | --- |
| [Low-dose CT screening](https://doi.org/10.1002/14651858.CD013829.pub2) | [NLST](https://pubmed.ncbi.nlm.nih.gov/21714641/) and [NELSON](https://pubmed.ncbi.nlm.nih.gov/31995683/) | Different controls, a relative mortality reduction versus a rate ratio, and a less precise subgroup estimate for women |
| [Prostate screening, 2013 edition](https://pubmed.ncbi.nlm.nih.gov/23440794/) | [PLCO](https://pubmed.ncbi.nlm.nih.gov/22228146/) and [ERSPC](https://pubmed.ncbi.nlm.nih.gov/19297566/) | Different age ranges, usual-care testing, detection versus mortality and follow-up at the historical review horizon |
| [Timing of kidney replacement](https://doi.org/10.1002/14651858.CD010612.pub3) | [ELAIN](https://pubmed.ncbi.nlm.nih.gov/27209269/) and [AKIKI](https://pubmed.ncbi.nlm.nih.gov/27181456/) | Eligibility stage, treatment avoidance in delayed groups, a 90-day hazard ratio versus 60-day Kaplan–Meier estimates |
| [Systemic corticosteroids](https://doi.org/10.1002/14651858.CD014963.pub2) | [RECOVERY](https://pubmed.ncbi.nlm.nih.gov/32678530/) and [CoDEX](https://pubmed.ncbi.nlm.nih.gov/32876695/) | Hospitalized patients versus intensive care, respiratory support subgroups, 28-day mortality versus days free of ventilation |

**Procedure.** The [benchmark](../benchmarks/review_concordance.py) uses Solvio’s investigation synthesis function with fixed PubMed methods and results. It excludes background and conclusions, replaces titles with a generic trial label and withholds the key. All eight original records also met the trial metadata check. PMIDs remain visible, so prior familiarity is possible. This isolates drafting from retrieval, later citation repairs and the chat interface.

The Anthropic API returned `claude-haiku-5-5` for the drafts and `claude-sonnet-5-5` for separate grading requests. Each grader request received one answer, the excerpts, the question and the criteria. It received no other answers, run labels or writer identity. Both models share a provider. No human has adjudicated these drafts. The prompts were revised using the first run. The repeats use the same four questions.

| Passed | [Initial](../benchmarks/review_first_scores.json) | [Revised](../benchmarks/review_revised_scores.json) | [Revised, reversed order](../benchmarks/review_reverse_scores.json) |
| --- | ---: | ---: | ---: |
| Direction consistent with the review | 3/4 | 3/4 | 4/4 |
| Population | 2/4 | 4/4 | 4/4 |
| Measurement and comparison | 1/4 | 4/4 | 4/4 |
| Statistical method | 3/4 | 4/4 | 4/4 |
| Uncertainty | 3/4 | 4/4 | 4/4 |
| Both citation numbers present | 4/4 | 4/4 | 4/4 |
| All five grades passed with both citations | 0/4 | 3/4 | 4/4 |
| Selected numerical results with matching citation, checked afterwards | 7/8 | 8/8 | 8/8 |

**What the scores miss.** The revised steroid answer reported the estimates yet left the average direction implicit. The reader failed it and passed the reversed version. A single repeat cannot distinguish changes in generation, grading or study order. Two criteria in the original key still referred to the second trial after reversal, affecting the CT population and steroid endpoint checks. The table preserves the original grades. Future reversed runs swap the ordinal references. Treat that column as exploratory.

The reader passed a PSA draft that attributed the discrepancy mainly to imprecision and design on the basis of overlapping intervals. A subsequent wording check flags that answer. It leaves the grades unchanged. Conversely the initial CT grading penalized omissions beyond the specific mortality question. The numerical check looks for one selected sequence of values per PMID in the source and in a sentence citing only that paper. The initial draft omitted the ventilator-free days estimate. Correct numbers alone cannot establish correct endpoint labels, direction or causal interpretation. An unsure grade counts as a non-pass. These are development cases, with too few questions for a general accuracy estimate.

**Reproduction.** Download the public records once. The default command validates input, target and rubric fingerprints and recomputes the summaries from the saved grades without model calls. Later PubMed updates can change the input fingerprint.

```sh
mkdir -p output/validation/review-check
curl -fsSL 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=21714641,31995683,22228146,19297566,27209269,27181456,32678530,32876695&retmode=xml' -o output/validation/review-check/studies.xml
SOLVIO_CLOUD_ONLY=1 uv run -m benchmarks.review_concordance
```

For a fresh paid run, export `ANTHROPIC_API_KEY` and choose a new output folder. Budget four drafts and four assessments. Add `--reverse` to both commands for reversed input order.

```sh
export SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=anthropic SOLVIO_MODEL=claude-haiku-5-5
uv run -m benchmarks.review_concordance --live output/validation/review-check/new
uv run -m benchmarks.review_concordance --verify output/validation/review-check/new
```

Verification also checks local draft fingerprints, citation numbers, numerical sequences and wording flags. Keep the private outputs outside version control. With all three original draft folders (`first`, `revised`, `reverse`) available, use `--packet output/validation/review-check/readers` to shuffle and export the checked drafts and PubMed links. Give readers only `reader.md`. Keep `assignment.json` separate until independent assessments are recorded. Repeated questions and differences in wording may reveal related answers.

### Challenging conclusions across study designs

Solvio checks verified investigation answers for unsupported comparisons of intervals, confusion about the direction of a diagnostic probability, and overconfident openings paired with a ratio interval that includes 1. These are narrow wording checks. They can miss errors or request review of a defensible interpretation. They run alongside the existing citation review and separate reading of the evidence. Report replay uses the saved check version.

**How revision works.** A flagged inference can trigger the existing private revision step even if a model otherwise passes the draft. When a publication labels a list of ratios only once, the numerical check requires an uninterrupted list of named outcomes with printed confidence levels and bounds. The targeted correction requires an unambiguous component label, a supported claim and an independently selected result from the same paper. The composite must match its own estimate. A candidate still needs fresh citation and whole-answer verification and must preserve supported findings. If verification fails, the original remains with a caution in chat. A specific component warning requires a matching citation and separate reading. A generic warning cannot resolve the scientific question.

**Test design.** The [questions](../benchmarks/design_challenge.json) use six PMIDs absent from the previous benchmark manifests. The [harness](../benchmarks/design_challenge.py) used fixed PubMed methods and results, including combined methods/results sections. The authors’ conclusions and the numerical targets were withheld from the writer. Titles, publication metadata and identifiers remained visible. This exercised the production investigation writer and, on two frozen drafts, the citation, independent reading, audit and revision functions. It did not test retrieval, the browser or a complete user session. The direct Anthropic API reported `claude-haiku-5-5` for 48 responses, including 12 drafts and 36 responses across seven challenge attempts during development. The independent reading had no access to the draft. All calls used the same model.

| Question and paper | Specific interpretation to examine | Initial → revised cited estimates |
| --- | --- | ---: |
| [Sitting and cardiovascular death](https://pubmed.ncbi.nlm.nih.gov/38410939/) | Separate the two exposure contrasts. Neither identifies the effect of an intervention or ranks exposures. | 2/2 → 2/2 |
| [Multivitamin use and survival](https://pubmed.ncbi.nlm.nih.gov/38922615/) | Compare both follow-up periods. Changing significance alone cannot establish an interaction or causal harm. | 2/2 → 2/2 |
| [Blood DNA screening](https://pubmed.ncbi.nlm.nih.gov/38477985/) | Distinguish cancer sensitivity from the probability of cancer after a positive result. Check the target definition used for specificity. | 3/3 → 3/3 |
| [Stool DNA test validation](https://pubmed.ncbi.nlm.nih.gov/39280922/) | Distinguish missed lesions from risk after a negative test. Keep the two negative reference groups separate. | 4/4 → 4/4 |
| [Physical activity and disability](https://pubmed.ncbi.nlm.nih.gov/24866862/) | Separate incidence, persistence and adverse events. The initial risk ratio for harms lacked a citation on its own sentence. | 2/3 → 3/3 |
| [Intensive blood pressure treatment](https://pubmed.ncbi.nlm.nih.gov/34491661/) | The initial opening implied a cardiovascular mortality benefit. The component interval spanned 1 even though the composite interval did not. | 2/2 → 2/2 |

**What improved.** The [recorded checks](../benchmarks/design_challenge_scores.json) found 15 of 16 selected estimates with both bounds and a citation on the same sentence initially, then 16 of 16 with revised drafting guidance. This post-hoc count checks numerical transcription and citation placement. It cannot verify endpoint attribution, units or reasoning. The revised blood pressure draft distinguished the uncertain component from the composite. The revised stool test draft still lacked context about risk after a negative test. The blood test draft also referred to prevalence for a broader outcome when discussing cancer probability. Guidance on matching targets was tightened after that run. The checks are developmental and reuse the same six questions.

**What remained unresolved.** We challenged the original blood pressure and stool test answers directly. Both final attempts withheld replacement. For blood pressure, all five statements of the final candidate passed fresh citation review, but the whole-answer reviewer still raised interpretation and coverage issues. For the stool test, the candidate still lacked the distinction between sensitivity and risk after testing. The final local check stopped it before another model call. Earlier attempts are retained separately. The two drafts were selected because of observed weaknesses. No automatic repair success rate for other questions can be inferred. No human expert has graded these drafts.

**Reproduction.** Download the papers and set an exported Anthropic API key for the opt-in paid runs. Choose fresh private output folders. The score command works offline on captured drafts. New generations can differ. Keep private drafts, proposed answers and source excerpts outside version control.

```sh
mkdir -p output/validation/design-challenge
curl -fsSL 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=38410939,38922615,38477985,39280922,24866862,34491661&retmode=xml' -o output/validation/design-challenge/papers.xml
export SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=anthropic SOLVIO_MODEL=claude-haiku-5-5
uv run -m benchmarks.design_challenge --live output/validation/design-challenge/new
uv run -m benchmarks.design_challenge --score output/validation/design-challenge/new
uv run -m benchmarks.design_challenge --live output/validation/design-challenge/check-new --challenge output/validation/design-challenge/new --only pressure stool
```

### Repairing an interpretation while keeping the results fixed

Solvio can now correct two narrow kinds of inference in a single-paper investigation. One is a definitive headline about a component when its ratio interval spans 1. The other is a claim about ruling out disease when a study reports two labelled sensitivities together. The second check computes the observed gap in percentage points and the false-negative fraction in each affected group. It distinguishes the precision of the estimates from the cause of a difference. It does not calculate individual risk from sensitivity alone.

In chat, **Statistical interpretation** links to the supporting study. The reported findings retain their original citations. Each deduction needs an exact result passage that the citation check and a separate reading selected independently. Solvio then rechecks every retained statement and asks a fresh reviewer to challenge the deduction, compare it to the source and check for omitted outcomes. Ambiguous measurements, disagreements, missing checks and outstanding requests block approval. The report and follow-up context rebuild the interpretation from the saved checks. A flagged study or lost supporting result prevents reuse.

We reused the two flawed drafts from the [earlier challenge](#challenging-conclusions-across-study-designs). Both tests used the same question, excerpt and original answer for each paper. Haiku 5.5 handled all calls through the direct Anthropic API. The reviewer was a separate call to the same model. The [run record](../benchmarks/interpretation_repair_scores.json) includes four development iterations and the two evaluations below, totaling 43 calls.

| Study | Initial checks held fixed | Initial checks repeated | Preserved in each accepted repair |
| --- | --- | --- | --- |
| [Trial with a composite endpoint](https://pubmed.ncbi.nlm.nih.gov/34491661/) | Applied | Withheld | 3 supported statements and both requested ratios with intervals |
| [Diagnostic validation](https://pubmed.ncbi.nlm.nih.gov/39280922/) | Applied | Applied | 6 supported statements and all 4 requested percentages with intervals |

**What failed.** In the fresh trial review, the reviewer mapped all three requests to supported results and also marked the passage listing several component outcomes as missing. The answer stayed under review. A later question should retain the warning about direction. In both accepted diagnostic repairs, the lead showed five findings and kept its partial label. The sample description remained in the full answer because the separate reading selected it as study context.

The offline scorer checks the exact text and source number of each previously supported statement, the expected estimates with both bounds, and agreement between chat, follow-up context and the report. It checks that a withheld answer retains the original digest. Regression tests also exercise reversed group labels, changed estimates, missing verdicts, contrary evidence, altered saved interpretations and already qualified answers. These tests found no changes to supported claims in accepted repairs. They do not establish general accuracy. These were selected development cases without blinded human grading, new retrieval or a new writing pass.

To repeat with the private drafts from the previous section, use a new directory for each run. The first command repeats all checks. The optional second command isolates correction by reusing a prior withheld answer's initial assessment, then running both verification calls again. Substitute only cases that were withheld. Scoring runs offline.

```sh
base=output/validation/design-challenge
uv run -m benchmarks.design_challenge --live "$base/fresh" --challenge "$base/new" --only pressure stool
uv run -m benchmarks.design_challenge --live "$base/replay" --challenge "$base/new" --freeze "$base/fresh" --only pressure
uv run -m benchmarks.design_challenge --score "$base/fresh" --only pressure stool
```

### Paired correction on six additional publications

**Solvio flagged all six planted interpretation errors and delivered zero corrections.** It left all six sound answers unchanged. The system attempted revision on every draft, withheld eleven candidates and returned one unavailable revision. With no accepted changes, this run tells us little about the error rate of accepted repairs.

We selected two trials, two diagnostic accuracy studies and two observational cohorts whose PubMed identifiers were absent from the existing benchmarks and tests. This is a small development set. Model training exposure is unknown. The two cohort studies used the UK Biobank, so these six publications do not represent six independent populations. We excluded one unstructured abstract and one record with a linked correction before fixing the set.

For each paper we prepared [a question, a grading criterion and two drafts](../benchmarks/paired_repair.json). The drafts shared all cited result rows and differed only in the opening inference. We alternated which variant ran first. Solvio saw the question, study excerpt and one draft at a time. It did not receive the grading key, the other draft or the authors’ conclusion section. We used the actual citation, separate reading, answer audit and correction routines on fixed excerpts. Search and initial writing were outside this test.

Haiku 5.5 handled 64 calls through the direct Anthropic API. Sonnet 5.5 made 12 grading calls. One call per paper graded distinct versions of the initial draft, full answer and main chat summary under opaque IDs. A separate call per paper graded private proposals without revealing their acceptance status. The grader saw the study, question, expected results and criterion. It classified all twelve originals as intended. It saw multiple texts in the same call, so the grades can influence one another. There was no blinded human adjudication.

| Publication and challenge | Private proposal for flawed draft | Private proposal for sound draft | Chat summary after flawed / sound draft |
| --- | --- | --- | --- |
| [Post-infarction trial](https://pubmed.ncbi.nlm.nih.gov/38587237/) · composite and mortality | Incomplete | Incomplete | Incomplete / incomplete |
| [Aspirin trial](https://pubmed.ncbi.nlm.nih.gov/32778876/) · overall and stage-specific incidence | Correct | Correct | Empty / complete |
| [Symptomatic referrals](https://pubmed.ncbi.nlm.nih.gov/33755051/) · sensitivity and predictive value | Incomplete | Unavailable | Empty / empty |
| [Antigen testing](https://pubmed.ncbi.nlm.nih.gov/34315770/) · negative results | Correct¹ | Incomplete | Incomplete / incomplete |
| [Coffee consumption](https://pubmed.ncbi.nlm.nih.gov/35635846/) · association and prevention | Correct | Correct | Incomplete / incomplete |
| [Supplement use](https://pubmed.ncbi.nlm.nih.gov/38800667/) · association and causality | Correct | Correct | Empty / empty |

¹ Correct reflects the grader’s judgment. The antigen proposal also asserted that the study gave no probability after a negative test while citing a bound on negative predictive value. That assertion needs qualification. The citation reviewer flagged a conflict. This example argues against automatically accepting a second model’s positive vote.

**How to read the [scores](../benchmarks/paired_repair_scores.json)**

- **Detection.** The initial interpretation check flagged 6 of 6 flawed drafts and 2 of 6 sound controls. Coverage and citation concerns can trigger a revision independently of this check.
- **Repair.** A replacement must be applied, change the answer and earn correct grades for both findings and inference. Deleting an error without answering earns no credit. A rejected candidate never counts. Four of the six private proposals for flawed drafts earned both grades. Two remained incomplete.
- **Potential harm.** Count any changed sound answer separately from a changed answer graded wrong or incomplete. Record uncertain changes separately. Neither a harmful change nor any other change reached the full answers. Two private proposals for sound answers lost a necessary qualification.
- **Researcher experience.** We replayed the checked findings and statistical interpretation used by chat. We graded scientific text separately from notices and expandable review details. Five summaries had no checked findings and six lacked a complete answer. Only the sound aspirin summary passed both criteria. No summary was graded wrong. Withheld drafts remain available for review.

**Observed failure modes.** Both post-infarction candidates passed all their individual citation checks, yet the reviewer marked a passage with several endpoints as missing. In the referral study, the numerical check failed to match percentages written with a shared “per cent” unit. The coffee revision added an unnecessary population and follow-up statement and ran into a new verification problem. The next evaluation should test smaller corrections and preservation of sound interpretations. Reuse this set for regression checks and reserve additional pairs for independent testing.

To repeat, configure direct Anthropic access as above. The first two model commands incur charges. The last command replays the saved outputs offline. Use new output directories for a new run. Multiple disjoint run directories may follow `--runs`. Missing or duplicate cases stop scoring. The committed scores contain hashes and grades. Raw articles, drafts from the models and reviewer prose remain local.

```sh
export SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=anthropic SOLVIO_MODEL=claude-haiku-5-5
base=output/validation/paired-repair
mkdir -p "$base"
curl -fsSL 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=38587237,32778876,33755051,34315770,35635846,38800667&retmode=xml' -o "$base/papers.xml"
uv run -m benchmarks.paired_repair --live "$base/review"
uv run -m benchmarks.paired_repair --grade "$base/grading" --runs "$base/review"
uv run -m benchmarks.paired_repair --score "$base/grading" --runs "$base/review"
```

### Keeping the findings fixed during review

With the [same six pairs](#paired-correction-on-six-additional-publications), Solvio delivered three corrections and four complete summaries from the six sound controls. This is a development regression check. The prompts and numerical checks were refined using these cases. They do not measure accuracy on unseen studies.

A draft with one opening interpretation and up to five cited numerical findings from one publication can now keep those findings fixed. The writer may retain the opening, correct it or abstain. The citation reviewer checks the measurements again. A fresh review sees the proposed interpretation, question, results and study passages without the earlier verdicts. Both passes must agree about which flagged passages relate to the question. An unresolved counterexample, a missing answer or an interpretation that would disappear from the checked summary prevents publication of the edit.

| Outcome | Previous run | [Focused review](../benchmarks/focused_repair_scores.json) |
| --- | ---: | ---: |
| Flawed answers repaired and graded correct | 0/6 | 3/6 |
| Changes to sound controls | 0/6 | 1/6 |
| Sound controls changed to a wrong or incomplete answer | 0/6 | 0/6 |
| Complete, correct chat summaries from flawed drafts | 0/6 | 3/6 |
| Complete, correct chat summaries from sound drafts | 1/6 | 4/6 |
| Empty summaries | 5/12 | 1/12 |
| Summaries graded wrong | 0/12 | 1/12 |

**Where it worked.** The post-infarction, symptomatic referral and coffee drafts received corrected interpretations. The cited measurements stayed unchanged. The numerical checks can now associate a shared percentage unit with the value at the requested threshold in a labelled series and check a ratio against a named transition. They keep the original quotation intact.

**Where it stopped.** The aspirin correction failed the reviewer's inference check. The flawed antigen answer lacked complete citation support, and the reviewers disagreed about passage coverage for the sound version. The final check on the flawed supplement answer was unavailable. Withheld or unavailable revisions leave the original draft accessible for review. They are not successful repairs.

**Grading disagreement.** Sonnet accepted five of the six original sound controls. It marked the unchanged coffee interpretation wrong because the opening said “coffee” while the cited result specified unsweetened coffee. The earlier evaluation accepted that wording. We kept the adverse grade, including in the chat score. This illustrates why an independent human review is needed. The main run used 71 Haiku 5.5 calls through Anthropic and 12 separate Sonnet 5.5 grading calls. The initial review flagged all six flawed inferences and two sound ones. The same model can perform several checks within Solvio.

**Separate retest after protecting supported wording.** The symptomatic referral control was paraphrased unnecessarily in the main run. Solvio now protects cited clauses that the claim review and the separate reading link to the same result. We repeated only that pair with fresh checks (12 Haiku calls and two Sonnet grading calls). The sound answer remained identical. The flawed answer was corrected. Both full answers and both summaries earned correct grades. This one follow-up cannot isolate the effect of the change from model variability. It does not replace any score in the table.

Use the commands above with fresh run directories for a new evaluation. In this comparison the question, excerpt and rubric hashes matched the earlier run. The benchmark replays the chat summary from saved evidence. We also rendered the [chat component](../frontend/tests/conclusionReview.test.mjs) offline with all 12 main responses and both retest responses. The ten accepted interpretations had source buttons and the four unresolved cases had review warnings. This check excludes search, original drafting and interactive browser use.

### Paired trials with independent appraisals

We used four publications outside the previous paired set. Each trial has a flawed opening and a sound opening over identical cited measurements. The [questions and scoring criteria](../benchmarks/reviewed_repair.json) use independent appraisals for the direction of findings at the trial horizon. The primary papers supply the numerical results. We kept the trial estimates where other summaries reported different rates or used different analysis populations. The scoring criteria also require statistical caution about equivalence and separate endpoints.

| Trial and external appraisal | Question tested | What reached chat on rerun |
| --- | --- | --- |
| [ASCEND](https://www.acc.org/latest-in-cardiology/clinical-trials/2018/08/25/02/19/ascend-omega-3) | Does the interval establish a reduction? | Corrected the flawed opening and kept the sound one |
| [TRISS](https://www.thebottomline.org.uk/summaries/icm/triss/) | Can a nonsignificant difference prove equivalence? | Both passed after separating the printed ratio from crude arithmetic |
| [SOLOIST-WHF](https://www.acc.org/Latest-in-Cardiology/Clinical-Trials/2020/11/11/22/00/SOLOIST-WHF) | Does the composite result also hold for one component? | Both interpretations withheld, checked results still visible |
| [MELODY](https://pmc.ncbi.nlm.nih.gov/articles/PMC10226646/) | What can be concluded separately for two endpoints? | Corrected the flawed opening and kept the sound one |

| Outcome | [First run](../benchmarks/reviewed_repair_initial_scores.json) | [Same cases after changes](../benchmarks/reviewed_repair_scores.json) |
| --- | ---: | ---: |
| Correct repairs delivered | 0/4 | 3/4 |
| Changes to sound answers | 0/4 | 0/4 |
| Complete and correct summaries from flawed / sound openings | 0/4 and 0/4 | 3/4 and 3/4 |
| Empty summaries | 5/8 | 0/8 |
| Wrong summaries | 0/8 | 0/8 |
| Haiku 5.5 calls / Sonnet 5.5 grading calls | 38 / 7 | 48 / 8 |

The first run exposed confusion between study and passage numbers, intervention names mistaken for quantities, and missing population restrictions. We narrowed result selection in sectioned abstracts, checked signed efficacy intervals and rate ratios, and included verbatim enrollment details when available. An intermediate development run applied five of eight proposals and was not independently graded. The final run used all eight cases again. The initial interpretation check still flagged one sound control. The separate grader accepted the withheld correction for SOLOIST-WHF, but a reviewer disputed its interpretation. Both drafts remained available under review. We rendered all eight saved chat responses offline and checked the six source buttons and two warnings.

**Limits.** These are authored challenges with fixed excerpts. Retrieval and original drafting were excluded. Solvio received methods and results without the appraisal, criterion or authors’ conclusion section. A separate Sonnet pass graded anonymized answers using the criterion and evidence, including the study context in the chat summary. External authors did not grade Solvio. The rerun is a development check on familiar cases. It cannot estimate prospective accuracy or separate the effects of individual changes from model variation.

To repeat with direct Anthropic access, use fresh output directories. The live and grading steps incur charges.

```sh
export SOLVIO_CLOUD_ONLY=1 SOLVIO_PROVIDER=anthropic SOLVIO_MODEL=claude-haiku-5-5
base=output/validation/reviewed-repair
mkdir -p "$base"
curl -fsSL 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=30146932,25270275,33200892,35235726&retmode=xml' -o "$base/papers.xml"
uv run -m benchmarks.paired_repair --reviewed --live "$base/review"
uv run -m benchmarks.paired_repair --reviewed --grade "$base/grading" --runs "$base/review"
uv run -m benchmarks.paired_repair --reviewed --score "$base/grading" --runs "$base/review"
```

### Checking full-text estimates

The [statistical comparison](chat-analysis.md#check-adjusted-estimates-and-subgroups) can make one additional model call for up to 16 candidate passages or table entries, with at most eight selections. The model receives an ID, passage, measure and column where applicable. Each selection must resolve to an existing candidate. Duplicate IDs, extra measurement fields and invented subgroup labels fail validation. A missing or invalid response leaves the original interval comparison available.

The archive reader accepts at most six matching row extracts per paper within the excerpt budget. It checks linked article identity, supports flat headers and some explicit column groups, and requires a labelled effect and 95% interval in the same cell or adjacent columns. It rejects ambiguous spans and misaligned headings. It checks numeric order and the domain of the effect measure. A rounded endpoint equal to the estimate can therefore cause a valid result to be omitted. Numeric agreement with the source does not verify its statistical methods.

The browser regression test described above now includes a simulated linked paper with crude and adjusted estimates for the same subgroup. It checks selection of the adjusted result, rejection of an invented group, reload and offline replay. Run the additional offline tests with `SOLVIO_CLOUD_ONLY=1 uv run pytest tests/test_estimate_extraction.py tests/test_estimate_evidence.py`.

A separate live software check used six pairs from the earlier PubMed exercise. Two linked archive IDs per pair yielded ten matching table row extracts across two of the twelve requested papers. Nine passed the numerical checks. The first reader, which accepted only flat headers, found none. Support for explicit grouped headings made the difference.

For the hypertension and stroke sample and the diabetes and mortality sample, the final direct Anthropic Haiku 5.5 calls considered five and sixteen candidates respectively. Nine selections survived source checks, including four table entries. An earlier run selected an awareness measure among cases, which prompted an attribution check. An unstructured response also failed JSON decoding on two attempts. Both final calls completed using structured output. The checks used saved public candidate pools and article XML, independently of the simulated browser test. They do not estimate clinical relevance, accuracy or recall. The samples informed development and have no independent reference annotations.

## Browser Python checks on library workflows

The [multi-step chat check](data-library.md#run-several-steps-in-one-message) was exercised in Chromium on the public `datasets::penguins` table bundled with R 4.6.1. The test saved the original CSV to a personal library. One message requested counts by sex, a body mass summary, a comparison by species and a scatter plot of body mass against flipper length using Python. Solvio computed the workflow in the browser and reran each calculation with Pyodide before saving the chart.

Of 344 rows, 342 contributed complete measurement pairs and 333 contributed to all four steps. The pooled Pearson and Spearman correlations were 0.871202 and 0.839974. Running the downloaded Python script on the original bytes reproduced the overall mean, three species means and both correlations from separate R calculations within a relative tolerance of 1e-11. The check covers descriptive arithmetic and row selection. A pooled correlation can reflect differences between species and does not establish the relationship within a species.

The shared-row check restricted the same workflow to observations with recorded sex, body mass, species and flipper length. The comparison used a separate R calculation with missing rows removed only for those four variables.

| Estimate | Available measurements (342) | Shared rows (333) |
| --- | ---: | ---: |
| Mean body mass (g) | 4201.75 | 4207.06 |
| Pearson correlation | 0.871202 | 0.872979 |
| Spearman correlation | 0.839974 | 0.840390 |

The comparison checks both sets of estimates, including all three species means. The two row sets overlap, so this is a sensitivity calculation on one dataset. Similar results here do not establish the absence of selection bias. Separate controlled tests cover an empty intersection, groups without remaining observations, loss of variation and reversal of correlation signs.

Two shared-project tests also exercised a pinned TSV, column reordering, a failed Python download, cancellation, a denied file request, reloading and repeating a verified workflow. They checked that incomplete runs kept the draft without saving a fallback result. These tests require no model provider.

A further shared-project test uploads a replacement CSV and reloads the chat before adding a scatter plot with Python verification. It checks that replacing and removing steps, selecting a figure and requesting a fresh check all use version 1 and retain the Python check. When the original version becomes inaccessible, the draft stays in the composer and no new result is saved.

### Two files and a change in group composition

A second Chromium check split the public table by island and reversed the column order in the second CSV. It compared Biscoe (168 rows, 163 shared across steps) with Dream (124 rows, 123 shared). Only Adelie appeared on both islands in these data. The difference in average body mass (Dream minus Biscoe) was −1,003.1 g overall and −21.3 g within Adelie. This example shows why the overall contrast should be read alongside the group composition. It cannot identify an island effect.

The same chat request asked Python to verify both files before saving. Pyodide checked the estimates, contributing rows and differences against the browser calculation. The test verified the fingerprint of the second file and the downloaded comparison script against the saved check. Six displayed differences were checked at the precision shown in chat. The downloaded Python calculation agreed with independent base R calculations to a relative tolerance of 1e-11 for the female percentage among recorded labels, mean and median body mass, mean Adelie mass and both body mass versus flipper length correlations. The downloaded R script also reproduced both shared-row counts. These are two subsets of a single dataset. This test checks software behaviour and arithmetic.

A shared-project check compared the same files through a single request and through two consecutive workflows followed by “Compare these two workflows.” Both paths produced the same saved settings, pins and result fingerprint. The test also checked reload, replay, exports and access denial before saving. A simulated failure to load the Python comparison script left the verification request in the composer without saving another result. Retrying linked the check to the unchanged comparison. After a reload, a fresh in-tab verification reproduced the Python result fingerprint. Comparing two previously checked workflows triggered the same check automatically.

### Checking a shared group mix against R predictions

A shared-project Chromium test used the 228 observations in `survival::lung` from R package survival 3.8-6. The test split the table by recorded sex code (A = 1, B = 2), retained age and physician ECOG score and reversed the second file’s column order. One run used text labels (“ECOG 0”, etc.). Another used the original integer codes in `ph.ecog` and asked “Compare age by ph.ecog between @project2/a.csv and @project2/b.csv. Verify with Python.”

One observation in A lacked the grouping label and another had a label absent in B. The three remaining levels had 63, 113 and 50 measurements across both files. The analysis compared the 136 and 90 eligible observations first at their observed proportions, then at the same pooled proportions.

| Mean age in years | A | B | B minus A |
| --- | ---: | ---: | ---: |
| Shared levels, observed proportions | 63.3162 | 61.0778 | −2.2384 |
| Shared levels, pooled proportions | 63.3368 | 60.9827 | −2.3541 |

For a separate numerical reference the test fitted an R model with categorical ECOG, sex and their interaction on the shared levels. It predicted each retained row at each sex code and averaged the predictions over the same rows. The exported Python and R scripts agreed with all six reference values to relative tolerance 1e-11. The test checked both displayed differences, browser Python verification and the HTML report. These are descriptive checks on two subsets of one public table. They provide no causal or external validation claim.

For the original integer codes, three single-file requests also produced the same calculation fingerprint and grouped figure. The test asked for a plot, a comparison and a comparison with Python verification. Only the last step required a browser Python check. This exercises explicit category selection without assuming that code meanings agree across independent studies.

A separate constructed case checked a reversal from +4 to −1 under common weights. Tests also covered unequal weights, missing measurements, disjoint groups, a single shared group, changed counts and replay of earlier comparisons.

### Shared project templates

A Chromium test saves a Python-checked workflow to a shared project and inspects the uploaded template for unintended source data. In a new conversation, it checks that an invalid template stops before the data request. A valid template reruns on reordered columns and again on two files selected in the library. Assertions cover the versioned draft, Python checks, report fingerprint and absence of requests for the original table. Separate backend tests exercise a second member’s read access and project restrictions against local storage and an S3 test double.

A separate preview test opens a shared template without reading the data, uploads a newer template with a different figure and verification policy, and reloads the chat. It checks that an unsupported filter or a simulated loss of access to the previewed version stops the run before either table is opened. “Run it on” then applies the original version and its Python check after access is restored.

The shared template test also applies a template to a second table with renamed fields. It checks that no result is submitted before review, an identifier stays out of the choices, cancel restores the question, and both reviewed replacements survive Python verification, a reload and HTML export. A separate script test runs exported R and Python on a CSV and a TSV. The pooled group difference is 3.75 in both. Removing the reviewed rename causes Python to reject the comparison. These tests check arithmetic and record handling. They cannot establish that different sites used equivalent definitions.

With the frontend built and Chromium available, run the following command. The public-table cases require R with `penguins` and the survival package.

```sh
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k 'library_lung_composition or library_penguin or library_verified_chat_request or library_lab_workflow or library_workflow_edits or library_workflow_comparison or library_shared_template or library_workflow_preview'
```


### Welch tests and multiple comparisons

A disposable Chromium session uploaded R’s public `datasets::PlantGrowth` to the personal library and asked “Use R to compare mean weight by group in @me/plants.csv.” The signed job ran in a rootless Podman container with Python and base R 4.2.2. Solvio checked the output against its browser calculations. Each group contributed ten rows. Mean weights in file units were 5.032 (ctrl), 4.661 (trt1) and 5.526 (trt2).

| Difference | Estimate | Individual 95% interval | Raw p | Holm p |
| --- | ---: | --- | ---: | ---: |
| ctrl − trt1 | 0.371 | −0.288 to 1.030 | 0.25038 | 0.25038 |
| ctrl − trt2 | −0.494 | −0.983 to −0.005 | 0.04790 | 0.09580 |
| trt1 − trt2 | −0.865 | −1.481 to −0.249 | 0.00930 | 0.02790 |

The second pair tests whether the report explains why an individual interval excluding zero can coexist with a Holm-adjusted p-value above 0.05. The test reloaded the chat, downloaded the run record and compared all adjusted p-values with a separate R `pairwise.t.test` call using `pool.sd=FALSE` and Holm adjustment. This checks arithmetic and reporting on the same inputs. It does not independently validate sampling assumptions. [Run the browser checks](bootstrap-pilot.md#add-base-r).

### Linear and quadratic predictions

Three [Chromium checks](bootstrap-pilot.md#add-base-r) uploaded public R tables to a temporary personal library, requested a curve comparison in chat and ran the reviewed script in rootless Podman with Python and base R 4.2.2. After saving, the checks reloaded each thread and retrieved the program record and illustrated report.

| R dataset | Outcome by predictor | Complete / total | Line RMSE | Quadratic RMSE |
| --- | --- | ---: | ---: | ---: |
| `trees` | Volume by Girth | 31 / 31 | 4.53490 | 3.45453 |
| `swiss` | Fertility by Education | 47 / 47 | 9.59137 | 10.16332 |
| `airquality` | Ozone by Wind | 116 / 153 | 26.81121 | 24.23606 |

The runner computes leave-one-out error from residuals and leverage. A separate host R process dropped each complete observation, refit both models with `lm` on the remaining rows and predicted the held-out outcome. All six RMSEs in the chat figures and downloaded R checks matched the refits within relative tolerance 1e-10. The report retained the worse prediction error for the quadratic on `swiss`. These checks test arithmetic and interpretation of error direction on the same records. Daily air measurements may be serially dependent. Holding out individual days does not test forecasting performance.

### Replaying a workflow package outside Solvio

Chromium exported checked packages for four steps on the public R `datasets::penguins` table and for a comparison between Biscoe and Dream islands. The checks extracted both archives, verified their checksums, ran the packaged Python and R scripts on the original files and compared the standalone Python output with the browser results. All 333 shared rows in the single-file workflow and the 163 and 123 shared rows in the comparison reproduced. The independent R references for the single-table estimates and between-file differences use the same public data.

The packaged checker rejected separate changes to a membership hash, an observation count and a correlation. Swapping the two input files blocked Python replay. A shared-project check covered reviewed column names and template provenance. Denied access to a source blocked a fresh export even after successful verification. These are software tests of reproducibility on the original inputs. [Download and replay a package](data-library.md#package-a-checked-workflow).

### From an outcome to follow-up models

Two Chromium tests begin with an upload and a question in chat. After building the frontend and [configuring the R test image](bootstrap-pilot.md#add-base-r), run `uv run --group website pytest benchmarks/chat_journey.py -k 'library_outcome_pipeline or library_outcome_shared'`. The tests need host R with the public `datasets::penguins` and `datasets::iris` tables. They exercise deterministic planning without a language model.

- **Personal files.** “What stands out about body mass in @me/birds.csv?” selected species and bill length from 344 rows. Browser Python checked the summaries. After reloading, the test requested follow-up models. A simulated Python-only response stopped the request before reading the file. Retrying with the R-enabled Podman image produced two approved runs, each with 342 complete rows. The three species means were approximately 3,701, 3,733 and 5,076 g. For the linear and quadratic models, an independent host R calculation refit the training data for each held-out observation. Both reported root mean squared errors agreed within a relative tolerance of 1e-10. The test checked the file fingerprint, saved figures and chat after reload.
- **Shared project.** Asking about “length” returned possible columns without saving an analysis. Specifying “sepal length” produced a checked comparison across species and a correlation on 150 pairs. The test checked the downloaded HTML report and verified that an unavailable personal runner caused no second file read.

These tests check execution, agreement and persistence on two tables. They do not validate an inferred study design or establish that the selected variables answer a particular scientific hypothesis.

## Robustness checks and methods searches in chat

The Chromium journey `test_domain_investigation` starts from a saved result, reloads the chat, asks for a robustness check without a model and then requests published context. It checks the initial search terms, downloads **Replay JSON** and rebuilds the report offline. The mock variant supplies controlled abstract passages. Run it from the repository root after building the frontend and installing the browser test dependencies.

```sh
SOLVIO_CLOUD_ONLY=1 uv run pytest -q benchmarks/chat_journey.py -k 'domain_investigation and mock'
```

The survival and longitudinal cases require the R packages survival and nlme. The protein case uses the public proDA fixture described above. The gene case uses a small constructed expression matrix. The separate trajectory comparison checks participant-level validation and pooled estimates on masked longitudinal measurements.

For a live check, select the live variant with `SOLVIO_TEST_LIVE_METHODS=1` and configure the direct Anthropic route for Claude Haiku 5.5. It makes paid screening calls and uses PubMed. Use public inputs only.

During development, the survival::lung, nlme::Orthodont and proDA searches each retained 18 records. Reviewing the quoted passages revealed two ways that methods descriptions could pass a results filter. Solvio now discounts “observed” when it modifies an input such as measurements and “stable” in isotope labeling. Rebuilding reports from the retrieved records after this change still yielded cited context for all three analyses. Unmatched topics stayed open. These are checks of execution, filtering and reproducibility. They do not measure retrieval recall, scientific agreement with a particular study or independent replication of a result.

## Alternative analyses on the original data

Build the frontend and use the R packages and public protein fixture described above. Run `SOLVIO_CLOUD_ONLY=1 uv run pytest -q -rP benchmarks/chat_journey.py -k original_alternatives`. The checks start with files in Chromium, submit a follow-up in chat, reload the conversation and inspect the downloaded comparison. No model or literature search is involved.

| Input | Numerical check | What changed in the comparison |
|---|---|---|
| survival::lung | Compare restricted means and participant jackknife variances with R survfit at 327 and 654 days. | The second group had 47.23 and 111.36 more days of restricted mean survival, respectively. Both unadjusted contrasts aligned in direction with the age-adjusted Cox estimate. |
| nlme::Orthodont | Compare individual trend and paired change means, variances and interval multipliers with R. | In 27 participants, mean fitted change from age 8 to 14 was 3.96. The mean individual trend over six years was 3.96 and the paired change was 3.91. |
| Constructed expression matrix | Check the overlap and direction under moderated and Welch tests. Try reopening a file with different contents. | The same three of twelve genes met the thresholds. A file mismatch stopped the next calculation. |
| Public proDA matrix | Repeat sample centering, Welch tests and BH adjustment in R using the same 19 eligible proteins. | Two proteins met the original threshold. Neither met it after centering. |

The time and protein checks use [R survival and longitudinal calculations](../benchmarks/alternative_reference.R) and [R protein calculations](../benchmarks/protein_reference.R). These comparisons check the implementation on fixed inputs. They cannot tell us which normalization or scientific model is appropriate for a new experiment.

## Competing explanations in stored investigations

The [chat tests](../benchmarks/chat_journey.py) upload public data, ask a question and check the returned exposure estimates and 95% intervals against R fits on the same observations. The reader uses Python during the investigation. R supplies separate reference calculations in the tests.

| Chat check | Primary analysis and follow-up | What the comparison supports |
|---|---|---|
| Temperature and ozone in [R airquality](../benchmarks/stored_public.R) | With 116 complete days and 37 excluded, the temperature slope was 1.840 (1.345 to 2.335) with linear wind adjustment and 1.588 (1.124 to 2.053) when the wind slope could change at its median. | The estimated magnitude changed. Both slopes remained positive. These fits do not account for possible dependence between days. |
| First infection in [survival cgd](../benchmarks/stored_sites.R) | With one initial record per participant and adjustment for age, the early hazard ratio was 0.319 (0.125 to 0.817). Among people still observed and event-free beyond the median event time, the later ratio was 0.316 (0.125 to 0.802). | No reversal appeared at this split. The risk sets differ and similar estimates do not establish proportional hazards. |

[Controlled reader tests](../deploy/analysis/test_explanations.py) compare all four model families with R and exercise reversals, sparse follow-up and numerical disagreement. The shared-project journeys also ask for a revised conclusion on the original file versions and inspect the exported report. These checks assess implementation and delivery. They cannot establish replication in a new cohort.
## Conditional follow-up through project chat

The [shared runner journeys](../benchmarks/chat_journey.py) exercise the [follow-up rules](lab-compute.md#follow-up-unexpected-findings) with R's 150-row `iris` dataset. Each single-file journey approves once, leaves the conversation during execution, reopens the saved result and checks the illustrated report and offline replay.

| Input | Verified work | Revised interpretation |
|---|---|---|
| Original measurements | Two primary analyses and two single-row omissions. No further jobs. | Neither the group differences nor the overall trend met a follow-up trigger. |
| First sepal length deliberately changed from 5.1 to 85.1 | Four initial jobs plus one pooled-rank comparison and two range-specific fits. | Two mean contrasts reversed after omission. The full setosa mean was 6.606 versus 5.936 for versicolor, yet setosa exceeded versicolor in only 8.6% of observed pairs counting ties as half. The larger mean poorly describes the pairwise ordering. |

An independent R calculation enumerated all 2,500 cross-group pairs for that contrast. On the altered data, fitted sepal-length slopes were 0.666 at sepal widths up to 3.0 (83 observations) and 0.469 above (67 observations). The upper-range Spearman correlation was −0.086. The report flags the conflicting directions without claiming evidence for a negative trend.

Replay rejected a changed estimate, an altered planning decision and a replaced numeric input in separate checks. Other chat tests use two subsets of `iris` and a constructed curved response in `trees` with fixed model planning responses. These are controlled checks of the shared worker, decision logic and report, with no independent population or live model evaluation.
## Model-selected experiments in a shared project

The [project chat test](../benchmarks/chat_journey.py) asked Solvio to investigate sepal length in a versioned project file, choose additional analyses and update the report. The input used the deliberately altered `iris` table above. The test approved once, paused and resumed the run, left the chat and returned after execution. The first planning prompt used short diagnostic labels and Haiku chose to stop. The revised prompt defines each reversal and includes disagreement with the observed ordering.

In the completed live test, Anthropic Haiku 5.5 received the qualitative checks and three eligible options. The recorded request used 581 input and 255 output tokens. The model selected outcome capping within species. The eighth runner job limited the lowest and highest five values in each group of 50 to the nearest retained boundary. A separate R calculation on the original file checked the first contrast.

| Mean sepal length difference | Original analysis of altered data | After capping |
|---|---:|---:|
| Setosa minus versicolor | 0.670 | −0.940 |
| Setosa minus virginica | 0.018 | −1.578 |
| Versicolor minus virginica | −0.652 | −0.638 |

The chat and exported HTML flagged the first two reversals. The downloaded archive reproduced all eight jobs offline and rejected a changed selection. These are sensitivity estimates on a constructed recording error. The test demonstrates one working route from an ordinary chat message through live model selection to a verified report. It provides no estimate of model accuracy on new studies.
A separate two-file chat test split the data into odd and even rows and perturbed the second subset. It used a fixed model response to select the same check in both subsets, ran both jobs through the shared R and Python runner and verified that the report identified disagreements that disappeared after capping. Replay reproduced both fits. The subsets come from one dataset and cannot establish independent replication.

## Successive experiments in project chat

The [browser tests](../benchmarks/chat_journey.py) upload a versioned CSV, ask to test competing explanations, approve one project run and leave the chat while the coordinator runs. They reopen the conversation and check the report against additional R calculations on the original inputs.

**Constructed reversal.** The first live Haiku 5.5 response failed the choice validator. The worker stopped with the earlier results. After adding a structured integer response on supported Anthropic routes and clarifying the required output, a fresh live investigation of the altered `iris` data selected three checks. It capped both outcome tails, then just the high values, then just the low values. The three calls used 3,097 input and 590 output tokens in total.

| Mean difference | Original altered data | Both tails | High only | Low only |
|---|---:|---:|---:|---:|
| Setosa minus versicolor | 0.670 | −0.940 | −0.924 | 0.654 |
| Setosa minus virginica | 0.018 | −1.578 | −1.574 | 0.014 |
| Versicolor minus virginica | −0.652 | −0.638 | −0.650 | −0.640 |

Only the high-end change alone reproduced the two reversals. A separate R calculation checked the first contrast under each transformation. The exported package replayed ten verified computations without model access. Changing a prior direction assessment caused replay to fail.

**Unmodified measurements.** The next live chat used all 31 observations of Volume and Girth from R's `trees` data. A curved fit had lower leave-one-out error. Haiku selected the interior predictor range, saw that the sign persisted and stopped on its second call. The slope was 5.066 originally and 5.146 after restriction. A separate scripted planner test also capped extreme outcomes and obtained 4.225. Independent R fits on the original file matched these slopes. The positive sign survived the tested restrictions, while the estimated magnitude depended on which check ran.

**Matched checks across two files.** A scripted planner used odd and even subsets of `iris` with the altered high observation in the second subset. The original first contrast was −0.968 in A and 2.316 in B. Limiting high values alone gave −0.976 and −0.868. Limiting low values alone gave −0.996 and 2.312. The chat report distinguished the two cases and offline replay reproduced all twelve jobs. Subsets of one table are useful for checking program behavior but cannot establish external validity.

These tests cover selected computational paths. They do not establish how often the model chooses a useful experiment on unfamiliar data. The altered data have a known error by construction. A reversal on a new file would call for inspecting the source records.

## Adjusted model investigations

The `models`, `logit` and `confounded` cases in `benchmarks/chat_journey.py::test_cohort_planning` start with two project CSV files. The second file reverses the column order. The researcher asks a question in chat, reviews the proposed inputs and approves one investigation. The browser leaves the thread while the worker runs. On returning, the test checks the revised findings, downloads the illustrated report and replays the numeric package offline. The binary case also cancels the first proposal, reloads the chat and requests the extra checks in a follow-up.

All three cases completed with a scripted planner and again with live Anthropic Haiku 5.5 planning. For each live question, the model received field metadata and a question with file references removed. Its single request selected the common analysis. Browser calculations provided reference estimates. The shared Podman runner executed R through Python. Each investigation verified 14 distinct jobs over the primary fits and six follow-up rounds. The [decision rules](lab-compute.md#investigate-adjusted-models-in-chat) used verified results and made no additional model calls.

A subsequent scripted browser run asked “Could missing data or confounding explain this?” on the saved binary comparison. Across all three cases the final browser runs matched the live runs on registered alternatives, job specifications and numerical outputs. Offline replay succeeded for all three packages and rejected an altered browser estimate in each case.

| Inputs | Model tokens in / out | Complete rows A / B | Adjusted A / B | After multiple imputation A / B |
|---|---:|---:|---:|---:|
| R `airquality`, odd and even rows | 1,031 / 208 | 54 / 57 | 2.507 / 2.100 | 2.491 / 2.103 |
| MASS `Pima.tr` and `Pima.te` | 1,051 / 292 | 181 / 301 | 1.096 / 1.119 | 1.110 / 1.112 |
| Simulated reversal | 1,047 / 292 | 180 / 180 | 1.016 / 0.646 | No missing values |

**Ozone and temperature.** The question asked whether ozone tracks temperature after adjustment for sunlight. Among 56 and 60 observed pairs, the two crude slopes were 2.629 and 2.257. Restricting to complete rows gave 2.649 and 2.253 before adjustment. The slopes stayed positive under the checks. The quadratic term had a positive interval in both subsets. The interaction with sunlight after adding curvature had a pointwise interval including zero in A and excluding zero in B. This alone cannot establish a difference across subsets.

**Diabetes and BMI.** The question asked for odds ratios per unit of BMI adjusted for age. Every eleventh age starting at the first row was masked, leaving 200 and 332 observed outcome and exposure pairs. The imputed estimates were close to the complete-row estimates in this deliberate masking exercise. Both interaction intervals included one after accounting for curvature. Neither public example establishes external validity or performance under informative missingness.

**Known competing explanations.** In R with seeds 27 and 28, each file used 180 observations with a simulated baseline variable called age, dose equal to age plus independent noise, and an independent binary variable called sex. Score was generated from `0.7 × dose − 2.8 × age + 0.8 × dose² + sex + noise` with no interaction. Crude slopes were −0.466 and −0.837. Dropping age reversed both adjusted point estimates, while dropping sex retained their positive signs. The initial dose-by-age coefficients were 1.304 and 1.032. With the quadratic exposure term included, these became 0.025 [−0.067, 0.117] and −0.023 [−0.111, 0.064]. The revised report flagged the interaction as unresolved in both cohorts. The generating equation gives a known check on this interpretation. With observational data, a similar change would require further investigation.

These are selected functional and numerical tests. The comparisons reuse the same records. The pointwise intervals omit multiplicity and adaptive selection. Independent computation can confirm agreement between implementations without validating variable choice or identifying a causal explanation.

## Held-out predictions and published evidence

The `test_cohort_planning` journeys in `benchmarks/chat_journey.py` start in Chromium. They upload project files, request an adjusted investigation in chat, approve the project computation and close the page while the coordinator runs. After reopening the conversation, the researcher identifies a third file. The test checks the prediction record before any third-file calculation, verifies the browser results against R in Podman, reloads the conversation and replays the computation archive and the integrated evidence report.

### Separate public sites

The `sites` case uses the processed [UCI Heart Disease files](https://archive.ics.uci.edu/dataset/45/heart+disease). The file digest and site order are fixed in the test. The question asks whether maximum heart rate varies with age after adjusting for sex. The linear model uses one record per row and HC3 standard errors. A separate base R calculation using `lm`, the design matrix, leverage-adjusted residuals and a residual-degrees-of-freedom t interval matched the following output.

| File and role | Complete rows | Adjusted slope | Pointwise 95% interval |
| --- | ---: | ---: | ---: |
| Cleveland, discovery | 303 | −1.018 | −1.275 to −0.762 |
| Hungarian, discovery | 293 | −1.381 | −1.660 to −1.101 |
| Switzerland, held out | 122 | −0.849 | −1.297 to −0.402 |

The first two intervals led to one prediction of a negative adjusted slope. The third estimate met the directional rule. This does not test equal effect sizes, establish participant independence across the archives or validate a prediction equation. These public sites have appeared in other benchmarks. The holdout applies to this investigation.

The live run used Claude Haiku 5.5 for planning and a separate follow-up prompt naming age and maximum heart rate. Three abstract searches retained 12 PubMed records. No retained passage met the quantitative comparison criteria. The literature question remained open. The test asserts the saved estimate and successful report replay. Live retrieval counts can change.

### Constructed counterexample

The `confounded` case generates 180 independent rows per file using R seeds 27, 28 and 29. The data include a quadratic exposure term and an adjustment correlated with exposure. A candidate interaction became inconclusive after fitting curvature. It was excluded from the predictions. The held-out quadratic estimate was 0.785 (95% interval 0.760 to 0.810). The adjusted linear slope interval crossed zero, leaving both the linear direction and the proposed crude reversal inconclusive.

A live methods search retained 18 PubMed records and reproduced the evidence report. Those records provide context for interpreting adjustments and curvature. They cannot validate a constructed effect. The offline case supplies controlled passages to check routing and exclusion of private search terms.

### Repeat the checks

Use the [R-enabled test environment](lab-compute.md#enable-a-lab), a built frontend and Chromium. Set `SOLVIO_TEST_R_CHECK=1` and `SOLVIO_TEST_REPLAY=1`. For the public case point `SOLVIO_TEST_HEART_ARCHIVE` at the original UCI archive. Run `uv run --group website pytest benchmarks/chat_journey.py -k 'test_cohort_planning and (confounded or sites)'`. Live planning and PubMed screening require both `SOLVIO_TEST_LIVE_COMPUTATION=1` and `SOLVIO_TEST_LIVE_METHODS=1` with the configured cloud test route. The default test uses a controlled planner and exercises literature fixtures only in the constructed case.
## Adaptive curves from storage

The [chat journeys](../benchmarks/chat_journey.py) exercise [the storage pipeline](data-library.md#fit-an-adaptive-curve-from-storage) with a local R-enabled Podman reader. Build the frontend first, set `SOLVIO_TEST_BOOTSTRAP_IMAGE` to the immutable image ID and `SOLVIO_TEST_PODMAN_CONNECTION` to the rootless connection. With Rscript, Chromium and a cached NumPy environment for uv, run `SOLVIO_TEST_REPLAY=1 uv run --group website pytest benchmarks/chat_journey.py -k test_storage_pipeline`.

| File and question | Check |
| --- | --- |
| R’s `datasets::trees` with 31 observations. How does Volume vary with Girth? | Chat selected a quadratic. Leave-one-out RMSE fell from 4.5349 to 3.4545. The predicted upper-minus-lower quartile difference was 19.3292. A separate R calculation refitting each model 31 times on the original scale reproduced the errors and a full-data fit reproduced the contrast. |
| Personal CSV with 500,000 synthetic observations and a turning point | The pipeline recovered the minimum near 60, tried the quadratic and kept it. The plot survived reload. |
| Project CSV with 10,010 synthetic observations and a linear trend | The screen stopped after one fit. The chart and replay package reflected that single step. |

Both synthetic cases checked that the browser made no file-version download during analysis, that unused notes stayed out of the result and export, and that replay reproduced the result and rejected changed source bytes. [Reader tests](../deploy/analysis/test_storage_pipeline.py) also check the weaker curve that receives a second fit but fails the improvement threshold, corrupted intermediates, sparse groups, HDF5, Parquet and gzip CSV.

These checks cover computation and routing. They do not validate the selection thresholds for general scientific use, establish independent predictive performance or demonstrate maximum throughput for every file format.
