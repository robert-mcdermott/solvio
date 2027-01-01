# Public search services

Solvio sends PubMed abstract queries directly to NCBI by default. Administrators can choose Europe PMC instead. Both routes cover international publications. Topic searches cover all affiliations and study locations. Direct NCBI also supports [publication counts by author affiliation](#pubmed-inventories). A search never switches services after a failure. Only the [text of open papers](#read-whole-papers) has a second service.

## Understanding search counts

For a single PubMed or ClinicalTrials.gov query, **Search history** shows how many records Solvio retained and how many the database matched. Expand it to check the exact query, limit, exclusions and any retries. A regular chat search retains up to six PubMed abstracts or five trial records. The match count is measured before screening. PubMed topic discovery requires an abstract. Trial keyword matches can describe a collaborator or site. Neither count establishes eligibility. Searches can overlap, so avoid adding the counts.

## Suggested database searches

Ask directly in chat. **Search options** defaults to **Auto**. Ask for published work, registered trials or NIH awards in the same conversation. Press Send to run a focused lookup. For example, ask “What papers have been published on AI in medical imaging in the past year?” After retrieval, follow the numbered citations or choose **View all … PubMed matches** to repeat the executed search on PubMed. Counts can change as PubMed updates its index.

For an institutional search, try “What research articles have been published by researchers from Stanford University in the past year?” Check **Author affiliation** and the publication dates in the plan. An affiliation can belong to any author. The exact name can miss other spellings, earlier names and incomplete records. An indexed match does not establish author seniority or current employment.

- **Past year** uses the same date one year earlier through the day the query is planned, in UTC. **Last year** uses the preceding calendar year. Solvio keeps both bounds on retries. PubMed uses the [publication date field](https://pubmed.ncbi.nlm.nih.gov/help/). Europe PMC uses the first publication date. Print and electronic dates can differ.
- **Skip search** dismisses a suggestion for the current draft. **No search** keeps discussion with the model. Attachments and selected project context stay out of automatic public lookups.
- **Search options → Sources** lets you constrain retrieval. Select **Search options → Review searches** to see the proposed query before it leaves Solvio. Required lab approvals still apply. Ordinary inventory searches run on Send. Multi-step investigations still ask for approval.
- For an earlier unsourced answer, clear the composer and look for **Review** with the database name below that answer. The new search appears in the same chat.
- A narrower tool choice such as **Clinical trials** applies to the next request. Afterward the composer returns to **Auto**. [Check how site and overall status differ](#clinical-trial-inventories).

### Ask for records and follow up in chat

Describe the output you need. Solvio can select a reference database when you ask for an accession, gene location or other annotation. Here are three ways to start.

| Request | What to check |
| --- | --- |
| “Find public gene expression datasets for human skin with healthy controls. Include accession numbers.” | Solvio reads what was recorded for the samples of up to 12 studies and says which ones fit. Open one to see its samples and [save its data](#find-public-datasets). |
| “Where in the human genome is HBB? Include the assembly and stable ID.” | Look for the Ensembl record, gene symbol, assembly, chromosome, interval and strand. Check that the build matches your data. |
| “What is the reviewed human protein accession for transthyretin?” | Inspect the UniProt citation and symbol. A gene symbol such as `TTR` finds the entry for that gene. With a protein name, search hits can include other proteins that mention the query. |

Ask “Which of those include controls?” or “Put those in a table with citations.” When the composer says **Use previous sources**, Solvio sends the retained records to the model with their original numbering. It makes no fresh database request. The answer covers only those records. If the original set is unavailable, reopen the original answer. A new question such as “Find recent papers about this protein” can switch sources in the same chat.

## Read whole papers

Many papers can be read freely. After a PubMed search in chat, Solvio reads up to six of them from the first word to the last, including the tables and figure captions. It can then answer with details that an abstract leaves out, such as a dose, a subgroup or how an outcome was measured.

Ask “Do text message reminders improve blood pressure control?” and send it.

1. **Watch it read.** Solvio lists the papers it found and shows which ones it is reading. This adds about 20 to 60 seconds.
2. **Follow a citation.** A label such as **3 · Table 2** opens paper 3 beside the chat, at the row that the statement rests on. The arrows lead to the other passages that the answer cites. **What the model noted** gives the model’s own reading of the passage.
3. **See what the answer rests on.** Open **Papers behind this answer**. Each paper is marked **Read whole**, **Read in part** or **Only the abstract**, with the reason. **Your PDF, whole** stands for a copy from your Files. A citation of an abstract has a different color.
4. **Ask more.** Choose **Ask about this paper**, or name it, as in “In paper 3, how many people dropped out?” Solvio reads that paper again with your new question in mind.
5. **Read further down the list.** Under **Papers behind this answer**, **Read 6 more papers** reads the next results of the same search and writes the answer again from all of them. The first answer stays above.

### Compare papers

To see how studies differ, put them in a table. Solvio asks the same questions of up to 20 papers and shows where each value comes from.

1. Open **Papers behind this answer** and choose **Compare these papers**. For PDFs, select them on the **Files** page and choose **Compare 5 papers**.
2. Check the question and the papers. Papers from earlier answers in the chat are listed too.
3. Write your own columns under **Questions for every paper**, one per line, such as “How many people dropped out?” Or leave this empty, and the model suggests columns that fit your question. A table has up to eight.
4. Choose **Compare**. Rows fill in as papers are read. Twenty papers take about one to three minutes. You can leave the page, and a table that was interrupted goes on by itself.
5. **Check the values.** Choose a value to open the paper at its passage or table row. If it’s right, choose **Mark as checked**. The line under the table counts what you have checked.
6. **Go on from there.** **Add a question** adds a column. You can also ask about the table in the message box, such as “Which trials had the longest follow-up?” The answer uses the table and doesn’t search again. **CSV** downloads the values with their passages, places and your checks.

| An empty cell says | What it means |
| --- | --- |
| **Not in the paper** | The model read the paper and found no answer |
| **Only the abstract was read** | The text isn’t open. The paper itself may have the answer. Add the PDF to [Files](data-library.md#ask-about-your-pdfs), then compare again. Solvio finds it by its DOI |
| **Couldn’t be matched with the paper** | The model gave a value, but its quote or a number wasn’t in the paper. Look it up yourself |

Values come from different studies, with different people and definitions. Check that they measure the same thing before you compare numbers. The table doesn’t pool them.

### Add your own copy

You may have access to papers that aren’t open. Add your copy, and Solvio reads it too.

1. Open **Papers behind this answer** and choose **Add PDF** next to a paper marked **Only the abstract**. **Open at the publisher** leads to the article.
2. Choose the file. Solvio keeps it in [Files](data-library.md#ask-about-your-pdfs), in the folder `Papers`, and reads it. If it seems to be another paper, Solvio asks before using it.
3. Add more PDFs if you have them. Then choose **Update the answer**. Solvio reads your copies and writes the answer again from all papers. It doesn’t repeat the search, and the first answer stays above.

If a paper is already in your Files, you don’t need to add it. Solvio finds it by its DOI and title, and reads the newest version with the open papers. It looks only in files that this chat can use, which are your own or your lab’s and those of the chat’s project.

### What to know about whole papers

**What “Quote matches the paper” means.** The model notes the exact words or table row behind each finding. A program looks for them in the paper and leaves out a note if a word or number differs. So the words are in the paper. Whether they support the statement is for you to judge. The model can still pick a less important result or miss one. If a note was left out, the answer can say that something is missing and that you should look in the paper. In a [test with 100 questions](accuracy.md#questions-about-papers), two models had 99 and 100 answers right.

**When only the abstract is used.** In a trial, about four in ten PubMed results were open. For the others Solvio uses the abstract, and does the same if a paper can’t be fetched or read in time. Solvio tells the model to write “the excerpt doesn’t show it” in that case, and not “the paper doesn’t report it”. Very long papers are read in the parts that fit the question, and the list names them. Figures and supplementary files aren’t read. Read the original before you rely on a result.

**What is sent.** NCBI, or Europe PMC if that fails, receives the PubMed Central ID of each open paper. The model you chose receives your question and the paper’s text, also that of a PDF in your Files, in one call per paper, with up to two more if a call fails or, in a table, if a value can’t be matched. The calls count toward [model usage](models.md#usage-and-cost-estimates) and any [lab budget](models.md#daily-model-budgets). With **Review searches**, the plan names the services before anything is sent.

**What is kept.** Solvio stores the text of an open paper once for the whole installation, with its license, and removes it after 30 days without use. The text of your PDF is kept as long as the file, including its time under **Recently deleted**. The passages that an answer cites stay with the chat. **Copy with references** and **Export chat** include them.

**Turn it off.** Choose **Search options → Read whole papers**. Your choice applies to all your new questions. An administrator can [change the number of papers](#papers-per-question). [Research tasks](generated-analysis.md#values-from-papers) read whole papers too, and follow the same choice. Investigations and watches use abstracts.

## Find public datasets

Ask whether someone else has measured what you are interested in. Solvio searches three public collections and reads what was recorded for the samples of up to 12 studies.

| Collection | What it holds | Ask, for example |
| --- | --- | --- |
| [GEO](https://www.ncbi.nlm.nih.gov/geo/) | Gene expression in tissue and cells, for all kinds of questions | NQO1 is higher in the airway cells of our smokers than in people who never smoked. Is there a public dataset where I can check that? |
| [cBioPortal](https://www.cbioportal.org) | Tumors with mutations, copy number and often survival | Which public studies of bladder cancer have FGFR3 mutations and survival? |
| [CELLxGENE](https://cellxgene.cziscience.com) | Single cells, with the kinds of cells named by the authors | Is there a public single-cell dataset of the airways with smokers and people who never smoked? |

Solvio picks the collection from your question, or more than one if several could answer it. To choose yourself, name it in the question or select it under **Tools**.

1. **See which studies fit.** The list above the answer names the groups in each study, such as **Current smokers (37), never smokers (40)**, and says what is missing. For tumors, it also says in how many a gene is mutated. A study that doesn’t fit stays in the list with the reason.
2. **Open a study.** It opens beside the chat. **Overview** shows what was recorded and in how many samples, with the paper and the authors’ summary. **Samples** lists the samples, one per row. For single cells, this tab is called **Donors**.
3. **Choose Save to Files.** Pick a space. For a tumor study, also [choose the genes](data-library.md#tumor-studies). Solvio copies the study in the background and saves [two files](data-library.md#save-a-public-study): the samples and the values. You can leave the page meanwhile.
4. **Ask about it.** This puts both files into your next question. Solvio proposes the groups, and you [confirm them](chat-analysis.md#ask-about-a-public-study) before anything runs. A question about the values needs a [worker](workers.md) that can run programs. Without one, you can ask about the samples.

You can also ask a follow-up question, such as “Which of these studies recorded the age of every person?”

There are three other ways to a study:

- **From a finding.** In the study record of a project, [**Find a public dataset**](chat-analysis.md#repeat-a-finding-on-a-public-study) looks in GEO for studies in which an earlier result could be repeated.
- **From a paper.** If a [paper that Solvio read](#read-whole-papers) names a GEO number, such as GSE994, select it in the text to open the study. For a PDF, use the list above its pages or switch to **Text**. **Back to the paper** returns to the place where you were.
- **From a research task.** The report [lists studies](chat-analysis.md#look-up-genes-drugs-trials-and-datasets) that a step found.

### What to know about public datasets

**How the fit is judged.** The model you chose reads your question and the recorded facts, and names the groups. A program then counts the samples in each group. If a count can’t be confirmed in the record, the group isn’t shown. The number of tumors with a mutation comes from cBioPortal. Still, look at the samples before you rely on a study. The authors’ words can be short or unclear, and a study that Solvio didn’t find can be better.

**The same people twice.** Researchers often use samples again in a later study. If two studies in the list share sample numbers, Solvio says how many. Such studies don’t confirm each other. The large cancer projects are the best example: the patients of TCGA are in several studies of cBioPortal. When you repeat a finding, Solvio also [compares the values](chat-analysis.md#repeat-a-finding-on-a-public-study), because the same sample can have two numbers.

**When a study can’t be used.** Solvio says why. The common reasons are:

| Reason | What it means |
| --- | --- |
| Only raw files | The values have to be computed from sequencing reads or scans first |
| The authors’ files don’t match the samples | It isn’t certain which value belongs to which sample |
| Single cells in GEO | These studies come in many layouts. Look for the study in CELLxGENE, or [upload it](chat-analysis.md#ask-about-single-cell-data) if you have it as an `.h5ad` file |
| Another kind of study | It didn’t measure gene expression |
| Too many samples | The limit is 30,000 samples in a tumor study |

**When a service doesn’t answer.** Solvio says so and goes on with the other collections. If a list doesn’t arrive in time, the Solvio worker fetches it in the background, so try the search again a few minutes later. A study that is already in your Files stays usable.

**What is sent.** NCBI receives search words and the numbers of studies in GEO. cBioPortal and CELLxGENE don’t receive your words. Solvio fetches the list of everything they hold about once a week and searches it on your server. They only learn which studies are opened or saved, and cBioPortal also which genes you save. Opening or saving a study sends its number at once, also in a lab that reviews searches. The model receives your question and the public descriptions, in one or two more calls for each search. Your files are never sent. Solvio only uses open data. It doesn’t sign in anywhere, so studies that need an application, such as those in dbGaP, aren’t included.

**What is kept.** The record of a study is stored once for the whole installation, without a note of who asked for it. It is removed after 30 days without use.

An administrator can [change the number of studies](#studies-per-question) or turn saving off.

## Explore ranked PubMed abstracts

Ask “What evidence links shift work to sleep duration?” Open **Explore ranked abstracts** under the answer. The database match count covers the full query. Solvio inspects up to 48 candidates per eligible PubMed topic query and keeps up to six for the answer. The list shows the usable candidates once per PMID, with links to PubMed. Numbers identify papers retained for the answer. Filter by title, year, publication type or PMID.

For ranked PubMed topic searches, Solvio keeps each original concept and adds a small set of [alternate terms](../solvio/terminology.py) when the entire concept matches. For example, “RNA sequencing” also matches “RNA-seq” and “RNAseq”. Other concepts and publication date limits still apply. The search preview shows these alternatives, and **Matched via** identifies alternate terms in a candidate. Exact named studies, affiliation lookups and publication inventories use their existing queries.

Solvio checks the topic words in each title and abstract excerpt. It favors complete matches, especially when the words occur together in the title or one sentence. It marks incomplete terms. Publication alerts lower priority and block selection for review. An alert found in a later query also applies to earlier copies in the same search. The ranking can miss synonyms, overlook text beyond the excerpt and favor papers that mention a topic only in passing. Check study design, population, outcomes and direction of findings before drawing conclusions.

For a synthesis, ask **“How consistent is the evidence that exercise improves sleep quality in adults with cancer? Look for null results and explain uncertainty.”** Send the question and review the proposed searches in chat. Open **Search limits** before sending to change how far Solvio can follow the evidence.

When an approved [Auto investigation](#auto-investigation) has more than six eligible new candidates in a PubMed topic search, the selected model starts with up to 24 in batches of eight. It receives the question, titles and numbered abstract passages. Solvio uses passage numbers to display the original text. It checks for direct matches, possible null or mixed results and shared study identifiers across batches. A paper outside the first six can displace an earlier one. Each search retains up to six excerpts for synthesis. Exact named-study searches and regular single searches skip the extra model calls.

After the first 24, Solvio can screen up to 24 more papers already retrieved for that search. It needs at least 12 usable assessments to continue. It extends screening for fewer than six direct matches, or for six to eleven with fewer than two clear result types and no mixed result. This adds up to three model calls per search without another database query. Chat and the investigation report explain why screening continued. The [evaluation](investigation-evaluation.md#retrieval-and-adaptive-screening) records how often relevant studies still fall outside the answer.

Open **Explore ranked abstracts** and filter for possible null or mixed findings. **Possible direct matches outside the answer** shows additional papers that the model flagged but the answer did not use. Expand a provisional assessment to inspect the method, observed result or limitation when available. A direct match describes relevance. It does not establish study quality or a causal effect. Different reference groups, measures and follow-up periods can explain differences. A non-significant result cannot establish equivalence.

For questions about diagnostic accuracy, Solvio asks the model to distinguish the test, target condition, reference standard and population. Inspect the original paper for inclusion criteria. Model judgments can miss eligible studies. See the [screening benchmark](investigation-evaluation.md#batched-screening-benchmark).

The investigation report includes model-selected passages for retained papers alongside any passages from labelled sections. It records the number ranked, screening coverage, incomplete batches and selections from outside the original shortlist. A missing assessment can reflect a model limit or an interrupted call. Solvio keeps valid assessments. When a response omits papers or cites invalid passages, one recovery call can reassess up to eight affected abstracts across all batches for that search. It checks passage numbers against the original paper. The count of assessed abstracts never includes the same paper twice within a search. **Explore ranked abstracts** shows how many assessments were recovered. Interrupted worker slots and failed connections remain gaps. For unassessed papers it looks for explicitly labelled results. One matching passage with null wording can bring a paper into the shortlist for closer reading. An automated text match carries no relevance judgment. Check the linked papers before relying on the synthesis. Neither the shortlist nor the model judgments replace systematic review or saved reviewer decisions.

For a single topic search using direct NCBI, select up to ten papers, including papers beyond the first six. **Select top unreviewed** uses the current filter. Choose **Suggest decisions with AI** or **Review selection in chat** and check the exact PMIDs before approving the lookup. Save your decisions in the thread and use **Unreviewed only** for the next batch. Manual batch selection is limited to single-topic direct NCBI searches.

This first pass covers a limited part of the database. For a larger, reproducible list with export, use [PubMed inventories](#pubmed-inventories). Affiliation searches, watches and exact record lookups retain their separate limits.

## When a PubMed search is too narrow

For a single PubMed topic search, Solvio can make one additional query if the first finds at most two matches. For example, ask “What papers in the past year examined transportation barriers to colorectal cancer screening?” If the planner also suggests “screening adherence”, Solvio can repeat the search without that phrase. Both queries keep the same publication dates and use the same provider.

This applies to three-term plans where two phrases appear in the question and account for its substantive wording. Solvio keeps all three terms when it cannot identify an extra one. Edited searches keep every term you enter. Inventories, affiliations, investigations and multi-source searches have separate rules.

**Review searches** shows both queries before approval. Each can request up to 48 candidates. The chat keeps up to six distinct records overall, prioritizing the original results after publication checks. Among additional papers, Solvio prioritizes those with all the substantive query words in their combined title and excerpt. Search history identifies new citations and flags partial word matches. Synonyms and truncated abstracts can hide relevant evidence, and word overlap alone cannot establish relevance. If the second search fails, the first results stay available. Choose **Retry broader search** to preview just the failed query.

## Revise or retry a topic search

Clear the composer and return to the answer in the original chat. If a successful search was too narrow, expand **Search history** and choose **Revise search terms**. For a single PubMed or ClinicalTrials.gov topic search, check **Search history** and the action below the answer.

- **Review retry** appears after a service failure. The match count is unknown. You can keep the original terms and try again later.
- **Revise search terms** appears when the search finished without usable evidence. Check whether the database found no matches or Solvio excluded the records. Replace a term with a synonym or clear a box to remove a concept. For example, try “travel time” in place of “transportation barriers” and keep “screening”.

**Preview search** adds a new turn with the original question, source and any publication date bounds. Review the exact query, including any fallback, then choose **Approve and search** or **Cancel search**. The preview skips model planning. A successful search can use the selected model to synthesize the returned records.

This editor requires unchanged search permissions and settings. For an affiliation, inventory, multi-source search or investigation, use the original question and review its filters before trying again.

## PubMed inventories

Ask for a count in **Auto** or choose **Literature**. This requires the direct NCBI provider. Ask “How many melanoma papers list Stanford University as an affiliation from 2021 to 2025? Graph by year.” Use **Review searches** to check the terms and dates before sending the search.

- **Search scope.** Solvio combines one optional institution in the affiliation field and up to three quoted topic phrases in the title/abstract field. All supplied phrases must match. Check the [PubMed field definitions](https://pubmed.ncbi.nlm.nih.gov/help/) and the exact query in chat. Any author’s affiliation can match. Earlier institutional names, missing affiliations and variants affect coverage. This count says nothing about where participants received care.
- **Dates.** Give a publication year, an inclusive range or the past one to ten years. “Past five years” uses the five most recently completed calendar years. With no date filter, all years are eligible. The query uses publication dates. The chart uses the year in the returned citation, preferring the journal issue year when available. Online and issue years can differ, including at the edges of the selected range.
- **Coverage.** For searches with up to 2,000 matches, Solvio fixes the PMID list and retrieves the metadata in batches of 50. Missing, unexpected or repeated IDs and failed batches stop the breakdown. Above 2,000 matches Solvio reports the database count alone. Narrow the topic or date range to inspect records. Avoid summing separate queries because they can overlap.
- **Metadata review.** Each distinct PMID counts once, including citations without an abstract. Retracted articles and editorial notices are excluded from the chart. Inspect **Alerts** for linked notices and identifier conflicts. Different PMIDs with the same DOI are flagged and kept separate. Multiple publications may describe one study. Study eligibility and scientific findings still require review.
- **Inspect and export.** Select a year, check **No abstract** or **Excluded**, or filter by title, journal, PMID or DOI. The CSV always includes all checked records with the query, retrieval time, publication status and alerts, regardless of the display filter. Titles and journal labels may be shortened. Follow the PMID link to inspect the full record.

### Check reference coverage

Start with a list of known relevant publications, such as the PubMed IDs from a previous review. Define the scope of the list before testing a new query.

1. In a completed PubMed inventory, open **Check reference coverage**. Add up to nine other complete inventories from the same chat and project of origin. Check the query dates and optional screening phrases. Year, phrase and text filters in the display have no effect.
2. Paste up to 500 distinct PMIDs, separated by whitespace, commas or semicolons. A `PMID:` prefix is optional. Repeated IDs count once. Invalid entries block the calculation until corrected. Solvio compares the list in your browser. It does not save the list to chat or send it to a model or PubMed.
3. Read **found** as the fraction of reference PMIDs present in at least one inventory before publication exclusions. For example, if two searches return three and two reference papers and share one, they cover four distinct papers. For a five-paper reference list that gives 80% recall against the list. A search's **only here** count measures its unique contribution among the chosen searches.
4. Check **retained at least once** and **Inspect each PMID**. A paper may appear with different metadata on different dates. The result distinguishes absent records, metadata exclusions, missing abstracts and alerts. An absent paper may fall outside the years or terminology of the searches. Count-only and incomplete inventories cannot establish absence and are unavailable for comparison.
5. Choose **Download coverage CSV** to keep the audit. Solvio rechecks access and the saved evidence for each inventory. The file includes a row for every reference PMID and search, including misses, with query, retrieval time, run ID, phrase criteria and metadata disposition. Keep this file with the reference list and eligibility rules.

The percentage only measures agreement with the supplied reference list. Even 100% leaves open whether other relevant papers exist. The check makes no assessment of study quality or participant overlap.

### Screen titles and abstracts

In **Literature**, select **Screen phrases** before sending your question. Use a public topic or affiliation and leave out attachments. This option requests a PubMed inventory even if your question does not ask for a count. For the melanoma example above, try `immunotherapy, checkpoint blockade` under **Prioritize any of** and `mouse, in vitro` under **Flag for review**. You can leave either field empty. Each accepts up to five distinct comma-separated phrases of 2–60 characters.

Use **Review searches** to check the public query and the separate screening rules. The planner receives the question. Solvio applies the screening fields on your server without adding them to the model prompt or PubMed query. Rules and matches are saved with this chat and included in the audit CSV. The inventory stores citation metadata and matched terms without storing full abstracts.

| Group | How to read it |
| --- | --- |
| Priority | At least one priority phrase matched and no flag phrase matched |
| Flagged by phrase | At least one flag phrase matched and no priority phrase matched |
| Manual review | The record lacks an abstract or both sets of phrases matched |
| Unmatched | An abstract was available and neither set of phrases matched |

Click a group to inspect its records. The rules apply after publication status checks and leave the year chart and retained count unchanged. Matching ignores letter case and extra whitespace and checks whole phrases in the title or abstract. Punctuation, synonyms and negations can change the meaning or cause missed matches. Check the linked papers before making eligibility decisions. Continue with **Review abstracts** in the same inventory or start a separate [Study review](#screen-studies).

### Review selected publications

Open a completed direct NCBI inventory in its original chat and project. Select **Review abstracts** and choose up to ten retained papers across filters. Only records with an abstract and no publication alerts are selectable. A count-only result has no records to review.

1. Write a **Review question** that includes the eligibility criteria you want the model to use. For example, “Which studies report observed treatment outcomes in adults with melanoma? Exclude consensus documents. Compare the study designs and populations.” Choose **General study review** or **Outcomes & follow-up**.
2. Optionally check **Suggest decisions with AI**. Select **Review selection in chat**, inspect the PMIDs and select **Approve and search**. Solvio fetches those IDs again from NCBI. An incomplete or mismatched set stops this review. Newly flagged or unusable excerpts cannot enter synthesis.
3. With suggestions enabled, one model call uses the question and eligible abstract excerpts. Solvio checks that each suggested inclusion or exclusion points to a passage from the same paper and displays that passage. The model may return **Unclear**. Invalid responses leave the whole batch for manual screening. A matching passage does not guarantee that the suggestion is correct.
4. Expand each title and check the paper. Excerpts are limited to 3,500 characters. Use **Include** for up to five studies, **Defer for later** to revisit a paper, or choose a reason for exclusion. Solvio leaves each decision blank until you choose. The separate **Screening criteria** notes stay out of model prompts. Submit within the displayed review window. Leaving the chat discards unsaved edits.
5. Choose **Save decisions and synthesize**. Solvio saves your decisions first. Only included abstracts advance to extraction. The comparison and citation checks use included records with selected passages and keep the original record numbers. With no inclusions you can save and stop without another model call. A review of selected abstracts cannot establish comprehensive coverage or replace full-text assessment.

Return to the inventory to see the latest submitted decision per PMID. Use **Unreviewed** to find selectable papers without a decision or **Deferred** to return to papers set aside. Select **Open review** to check its question and [study screening log](#screen-studies). A new review can use different criteria. Earlier decisions remain in their own chat turns. The inventory CSV includes the latest decisions, questions and review IDs. Each screening log CSV separates researcher decisions from AI suggestions and their supporting passages. Deferred and unreviewed papers do not count as exclusions.

API clients send an investigation request in the original thread with `studyReview` and `screenStudies` enabled. Set `inventoryReview` to an object containing `turn` (inventory turn UUID), `pmids` (one to ten distinct PMID strings) and `assist` (boolean). Approve the listed IDs with the current `reviewId`. Use the new `reviewId` for [screening decisions](#screen-studies). In this workflow the non-inclusion choices also allow `Defer`.

### Combine completed reviews

Open **Combine completed reviews** in the original PubMed inventory after submitting a screening. Choose the extraction template used by the reviews. Check the original questions and choose 2–15 distinct publications across at least two completed reviews. Only the latest submitted decision for each PMID counts. A later exclusion or deferral removes that paper from future selections. A failed or incomplete review, an empty passage selection or a different template cannot supply evidence.

Ask a focused question such as “Which cohorts report fatigue at eight weeks, and do their scales and populations support a comparison?” Select **Synthesize selected papers** to send the question, saved abstract excerpts, selected passages and comparison checks to the answer model. This starts a new turn immediately. The citation reviewer can check up to eight claim–source pairs. The two calls use the current model settings and lab budget. If the model context is too small, select fewer papers.

Solvio rechecks the saved selections, numbers the combined papers together and compares all pairs, including pairs that cross batch boundaries. Inspect the table, potential cohort overlap and missing results. Each lookup retains its original date and query. Use the review links to inspect earlier decisions. The new answer and downloadable synthesis report use the combined numbering. The report records which prior reviews supplied the papers. Verify current publication status separately because this step reuses saved evidence without a network lookup to PubMed. The comparison is descriptive and cannot establish that cohorts are independent or that all claims were checked.

API clients send a new investigation question with `studyReview`, the current `searchPolicy`, the original thread and project, and the matching `studyTemplate`. Set `combinedReview` to an object with `turn` (inventory UUID) and `papers` (a list of objects containing `review`, the screening turn UUID, and `pmid`, a string). The server resolves all evidence from the chat. It rejects changed selections and mixed templates.

### Independent screening in a lab project

1. In a lab project chat, expand **Study screening** on a saved inventory review. Choose **Request independent review** and read the sharing notice. Check that the review question does not disclose your decisions. Optionally type **Shared eligibility criteria** (up to 1,000 characters) for the second reviewer. This field starts empty. Solvio never fills it from private screening notes. Select **Share with project reviewers**.
2. A different editor or the lab owner opens **Screening** in that project. They read the same eligible excerpts, then include, exclude with a reason or defer each paper. **Submit independent review** records their decision for every paper at once. Only one second submission is accepted. Both votes are final.
3. Open **View agreement** to compare votes. Raw agreement is the fraction of jointly decided papers where reviewers both included or both excluded. Cohen’s κ adjusts for agreement expected from the reviewers’ marginal inclusion rates. Solvio shows a dash when the denominator is zero. A deferral by either reviewer removes the pair from both calculations. Different exclusion reasons count as agreement on exclusion and are shown separately. Small batches can yield unstable estimates. Agreement does not establish correctness.
4. Discuss every inclusion disagreement, difference in exclusion reason and deferral. An editor with access or the lab owner can select **Include** or an exclusion category and record a rationale of up to 500 characters per disputed paper. Do not enter private notes or identifiers. Matching decisions carry over automatically.
5. Review the whole batch, confirm and choose **Save final decisions**. Only the first submission is accepted. Solvio keeps the resolver, time and reasons alongside the original votes. If both votes already match on every paper and neither reviewer deferred, the batch is final immediately.
6. Choose **Download decisions CSV** for the PMID, title, both reviewers’ decisions, AI assistance indicator, final disposition and rationale. Store it with the review materials. Original agreement statistics and private screenings remain unchanged. [Synthesize the final inclusions](#synthesize-final-inclusions) directly from the project. The original inventory’s cross-batch synthesis still uses the original researcher’s submitted decisions.

Sharing creates a project copy of the question, any explicitly shared criteria, eligible titles, PMIDs, excerpts and decisions. Before submission the second reviewer receives no first vote, AI proposal, free-text screening notes or chat history. After submission, authorized project editors and the owner can see both names, decisions and whether Solvio supplied AI suggestions to the first reviewer. The second review uses no model. The app cannot prevent reviewers from learning each other’s decisions elsewhere.

Project permissions apply on every request. Lab readers cannot participate. Deleting the original chat leaves the project copy available. The lab owner can remove that copy from **Screening** without changing the original chat. A second copy cannot be created from the same screening while the first one exists.

### Synthesize final inclusions

In a lab project, choose **Screening → Final decisions → Synthesize final inclusions**. The lab owner or an editor with project access can use this after every vote is settled. This works even if the original researcher has deleted their private chat. Direct NCBI PubMed must be enabled for the lab.

1. Check the saved excerpts. Choose one to five included papers from this screening. With more than five inclusions, the selection starts empty. The count shows how much of the included set this run will cover.
2. Choose **General study details** or **Outcomes & follow-up**. Enter a focused question such as “Which studies used comparable fatigue scales at eight weeks, and how did they handle missing assessments?”
3. Verify the model destination and choose **Start private synthesis**. Solvio opens a private chat in this project. The run can make up to three model calls to select passages, synthesize findings and check citations. Model requests use the selected excerpts and your new question. They omit the original conversation, screening question, individual votes, reviewer names, rationales and unselected records.
4. Inspect the table and numbered records. Check which papers contributed passages. If none did, the run stops without generating a synthesis. Open **Synthesis report** for the finalization time, screening ID, selection counts, passages and citation checks.

This uses the saved excerpts without a new public search. Check the full articles and current publication status separately. Inclusion is an eligibility decision, not a study quality rating. The new chat keeps its copy if the project screening is removed. Follow-up work remains subject to lab access and chat retention.

API clients submit a new `investigation` to `POST /api/chat` with `project`, `question`, `studyReview: true`, the current `searchPolicy`, model `route`, `reasoning`, and optional `studyTemplate`. Supply `screeningReview` with the screening’s `id` and `version` from the final detail response, the model’s `modelVersion` fingerprint and 1–5 included `pmids` as strings in screening order. Omit `thread`, tools, files and other context. The server builds the evidence from the project copy and validates the saved selection again at each stage.

### Combine finalized screenings

Use this when reviewers have finished several batches in a lab project, including batches from different PubMed inventories. For example, two searches for fatigue outcomes might cover different years and return some of the same publications.

1. Open **Screening → Combine screenings** as a project editor or lab owner. Choose 2–10 finalized screenings. Compare the questions and confirm that the inclusion criteria are compatible. **Preview coverage** uses no model calls.
2. Check the counts. Solvio groups entries by exact PMID in order of first appearance. A paper excluded everywhere it appears stays excluded. If any screening includes it and another excludes it, or the saved title or excerpt differs between copies of an included paper, Solvio holds it out. Expand each conflict to compare copies. The preview leaves the original decisions unchanged.
3. Choose 2–15 eligible papers representing at least two screenings. If more than 15 qualify, the selection starts empty. Pick a template, enter the comparison question, check the model destination and choose **Start private synthesis**.
4. In the new private chat, open **Screening history** to trace selected PMIDs to each screening. Check how many selected papers supplied passages and inspect the table before using the answer. **Synthesis report** preserves the counts, screening IDs, finalization dates and selected PMIDs.

Solvio extracts passages from up to five papers per call, with a separate usage record for each batch. It can make up to three extraction calls, one synthesis call and one citation review call covering up to eight claim–source pairs. Only papers with selected passages contribute to the synthesis. The model does not receive the original screening questions, votes, reviewer names, rationales or unselected papers.

Choose **Check reference PMIDs against screenings** in the preview to trace known relevant papers. The list stays in this tab. Check which papers were excluded, held out, eligible but unselected, selected for synthesis or outside these screenings. The counts change as you select papers. For retrieval gaps, use [Check reference coverage](#check-reference-coverage) in the original chat.

Coverage refers to the chosen screenings. It cannot establish recall across the original searches. Different PMIDs may describe the same cohort. Check for overlapping participants before interpreting results. Solvio uses saved excerpts without refreshing publication status or searching again.

API clients first send an ordered `ids` array of screening UUIDs to `POST /api/projects/<project>/screenings/preview`. Follow the single-screening request above, replacing `screeningReview.id` with the same `screeningReview.ids` array. Use the preview's `version` and 2–15 distinct `pmids` in preview order. The server recomputes eligibility before accepting the request.

### Review conflicts across screenings

When the same PMID has different inclusion decisions or saved text, open **Screening → Combine screenings → Preview coverage**. Expand the paper under **Held out of this synthesis**. The lab owner or a project editor can compare the question, shared eligibility criteria, final decision, title and excerpt side by side. For three or more copies, use the left and right screening selectors to check all versions. The comparison highlights wording changes. Very long passages may show the whole changed region. Check the source before interpreting a difference.

For example, one screening might require a week 8 assessment and another a week 12 assessment. Both decisions could be valid. A blank criteria field means no criteria were shared. Ask the reviewers to clarify the scope if the question alone is insufficient.

1. Choose **Record follow-up** and explain the reason for your decision. The action applies to all copies of this PMID in the preview.
2. **Keep screenings separate** when the questions are incompatible. Use **Change screenings** to select compatible batches for separate syntheses.
3. **Screen again under common criteria** when a shared question is feasible. Start a new inventory review, apply the agreed criteria, request independent review and use the finalized replacement screening in a new combination.
4. **Verify the published record** when the title or excerpt differs. Check the linked PubMed record for updates and corrections. If evidence changed, retrieve a fresh copy and screen it again. Choose **Leave unresolved** if the evidence does not settle the question.
5. **Save conflict review** records a project note. It never triggers a search, creates a screening, changes final decisions or admits a held-out paper. **Revise conflict review** adds a revision. The preview shows the latest five. Reopen the preview if a colleague saved a newer review.

Notes follow the same contributing screening copies regardless of order. A changed question, criterion, decision, title, excerpt or set of contributing screening IDs requires a new review. Removing a screening makes that comparison unavailable. Revisions remain until project deletion. Reviewer names, reasons and shared criteria stay out of the synthesis, model requests and audit CSV.

API clients can supply `sharedCriteria` alongside `run` when sharing a screening. For a held-out record, send `POST /api/projects/<project>/screenings/conflicts` with preview `ids`, `pmid`, `fingerprint`, latest `revision` (zero initially), `action` (`separate`, `rescreen`, `verify`, or `open`) and a `rationale` of 1–500 characters. A stale comparison or revision returns HTTP 409.

### Trace screening flow

In a lab project, open a finalized screening and expand **Synthesize final inclusions**, or preview **Combine screenings**. Expand **Screening flow**. The diagram updates as you select papers, without sending a model request. It remains available even if no papers qualify. Choose **Download SVG** for a scalable figure or **Download counts CSV** for the numbers behind it.

Read the diagram from top to bottom. Each branch on the right leaves the next stage.

- **Screened entries** count each paper once per finalized screening. Resolved decisions are part of that total. The breakdown separates deferrals, inclusion disagreements and differences in exclusion reasons. A deferral by either reviewer takes precedence.
- **Distinct PMIDs** count each publication once. For example, 16 screened entries with six repeats yield ten distinct PMIDs. Separate papers may describe the same participants.
- **Excluded** counts a PMID once when every screening that considered it excluded it. Different final reasons for the same paper count once under **Different reasons across screenings**. Choosing **Duplicate cohort** as a reason is distinct from removing repeated PMIDs.
- **Held out** counts papers with at least one inclusion and conflicting decisions, different titles or excerpts, or both. Four exclusions and two holds would leave four eligible papers in the example.
- **Eligible, unselected** shows papers left outside this run. In the resulting chat, the diagram also shows how many selected publications supplied at least one passage when extraction is available. A missing passage says nothing about the study’s findings.

The diagram starts with the finalized screenings you chose. It cannot account for other search results, full-text retrieval or all potentially relevant studies. The counts CSV contains totals and nested categories. Compare categories within a measure rather than summing all rows.

The private chat preserves the aggregate counts at submission. The HTML synthesis report embeds the figure and the Markdown chat export lists its counts. The diagram and counts CSV omit individual IDs, votes, reviewer names and notes. Use **Download decisions CSV** in the project for a separate record of each paper’s decisions.

### Inspect screening records

In a finalized project screening or combined preview, select any box in **Screening flow** to see its records. Search by title or PMID. Use **Filter by category** under **Screened entries**, **Excluded** or **Held out** to narrow the list to a resolution type or reason. Opening a record does not change eligibility or select it for synthesis.

- **Screened entries** lists one row per appearance in a screening. **Repeated entries** skips the first occurrence of each PMID in preview order. A paper considered in three screenings contributes two repeats.
- **Distinct PMIDs** lists each publication once, with the final decision from each screening. Open **Held out** to check whether decisions or saved text differ. Compare the saved excerpts in **Held out of this synthesis** before choosing which screenings to combine.
- **Eligible, unselected** and **Selected for synthesis** update when you change the checkboxes. Each PMID links to PubMed. The displayed decision history comes from saved project records.

**Download full audit CSV** exports the entire preview, including records outside the current filter. Each row identifies the screening, finalization time, PMID, saved title, first or repeat occurrence, final decision, resolution category and current disposition. Filter **Occurrence** to **First** to count distinct PMIDs. Keep all rows to review decisions across screenings. Treat this file as project data because it includes excluded and unselected publications. It omits individual votes, reviewer identities, free-text rationales and excerpts.

In a private synthesis chat, select **Selected for synthesis**, **With selected passages** or **No passage selected** to inspect the saved sources. Choose a numbered PMID to open the source. The project audit stays in the project. The downloaded SVG and HTML figure remain static.

### Explore study populations

Open **Synthesize final inclusions** or the combined screening preview. When papers have direct matches, the **Study population explorer** shows each flagged pair once. Choose **Selected for synthesis** to focus on the current selection, or filter by a shared trial mention or matching record text. Each group uses a direct match. If paper 2 mentions trials A and B, papers about A and B stay in separate groups unless they also match directly.

Read across a publication’s row to a numbered column. Select a marked cell to inspect the pair and [assess the supporting passages](#assess-participant-overlap). **S** means shared participants, **I** independent groups, **?** uncertain and **○** unassessed. A dot means no direct flag. Papers without any flagged pairs in this view are omitted. An unflagged pair may still share participants.

**Recheck assessments** marks a pair judged independent when each paper was also judged to share participants with a third paper in view. For example, a pooled follow-up could include two distinct age groups reported separately. All three judgments could be correct. The project preview also marks a switch between shared and independent in the two latest revisions. These prompts never change decisions, merge publications or estimate unique participant counts.

After synthesis, open **Cross-study checks** in chat to explore the saved comparisons. Numbers in the preview refer to the eligible paper list. In chat and the static HTML report they refer to the numbered sources for that synthesis. These views use only the saved judgments for the selected papers.

### Assess participant overlap

In **Screening**, open a finalized screening and expand **Synthesize final inclusions**, or preview a combination of screenings. When two eligible papers share a [potential overlap signal](#compare-study-results), a lab owner or editor with access to this project can review the pair.

1. Choose a pair under **Possible participant overlap**. Check each paper’s full report for recruitment sites, dates, eligibility criteria and analysis populations. Reports of different endpoints or follow-up visits can involve the same participants.
2. Choose **Assess overlap**. Select one supporting passage in each saved excerpt. Record **Shared participants**, **Independent groups** or **Uncertain**. Use uncertain if the reports leave this unresolved. A registration number alone cannot establish participant overlap.
3. Explain the judgment in 1–500 characters. Include references to full-text tables or sections where useful. Use **Save assessment**. This step makes no model calls. Other project reviewers can see the decision, name, rationale, passage numbers and date. **Revise assessment** adds a revision. The panel shows up to five recent revisions per pair.
4. Check the unassessed and uncertain counts for your selection. Either can remain when starting a synthesis. A decision only applies to the two specified PMIDs with the same titles and excerpts in this project. It does not change screening decisions, link other pairs or merge publications. Reopen the preview if a colleague saved changes.
5. Start the private synthesis. The chat and HTML report preserve the latest decisions and supporting passages for pairs selected together. The synthesis model receives the assessment label and record numbers only when both papers contribute passages, alongside the usual evidence and comparison prompts. Reviewer names and rationales stay in the project. The automatic signal remains visible even when the reviewer judges the groups independent.

The project retains assessment revisions after screening removal. Deleting the project removes the project assessments. Earlier private syntheses keep their saved judgments under chat retention rules. A later revision applies the next time you run a synthesis.

API clients send `POST /api/projects/<project>/screenings/cohorts` with `ids` (1–10 screening UUIDs in preview order), the current `version`, `decision` (`shared`, `independent` or `uncertain`), `rationale` and `passages` mapping exactly two flagged PMIDs to one-based passage numbers from `cohortPassages`. Use the returned `version` for subsequent saves or synthesis. A stale version returns HTTP 409.

### Shared project chats

In a lab project, open a chat you started and choose **Share chat with project** in the toolbar. Editors and lab owners can publish. Choose **Share through** to preview the conversation from its first question through that answer. Read the text, notices and expandable sources, confirm permission and choose **Share with project**. The first question supplies the listing title. Readers, editors and the owner with project access can open this read-only version. A newly authorized member can also see it.

Only completed text turns and supported public records from PubMed, ClinicalTrials.gov and NIH RePORTER are eligible. The preview stops before an attachment, saved chart, project context, moved history from a different project, screening, unsupported record or unfinished answer. This also keeps later answers that might quote them private. The limit is 20 turns or 120,000 serialized characters and 100 shared chats per project. Solvio flags some possible identifiers. Review every turn yourself, including quoted material and source excerpts.

In **Shared chats**, search the author, question, answer or source. Open a version and choose **Follow up on answer** or expand a citation and choose **Follow up on source**. Check the exact excerpt, model and reasoning level, then ask a question in a new private chat. Solvio sends this excerpt once, without a public search. Verify any claims against the original publication. Use the **Shared by** link to reopen the original shared version while available.

New messages stay private until the author chooses **Replace shared version**. The author or lab owner can use **Manage sharing → Unshare from project**. Replacement, unsharing, moving the chat to another project or deleting the original ends access to that version. Losing project access or disabling a required source also blocks access. Private follow-ups retain the selected text under their own project permissions and retention rules. Unsharing cannot recall downloaded copies or material sent to a provider.

### Interrupted inventories

The server saves the initial PMID list and each verified batch privately during retrieval. Chat shows progress counts. If a worker drops out, the queue can resume once after four minutes, within 24 hours of that worker starting. Solvio checks current access, the search policy, any approval, the saved criteria and the ordered records before continuing. A request in flight at interruption may repeat. Search history shows how many saved records were reused and counts only recorded requests.

Stopping a search cancels it. A damaged checkpoint, policy change, exhausted retry or incomplete response prevents a partial chart. Submit a new search after resolving the issue. An inventory above the limit returns only a match count.

## Clinical trial inventories

Ask “What clinical trials are currently active and recruiting at Stanford University?” in **Auto**, **Deep research** or **Clinical trials**. With automatic source selection and registry access, Solvio recognizes a facility lookup and shows the count, searchable study list and CSV in chat. Lab review rules still apply. Explicit source selections take precedence.

You can include a condition, as in “Which breast cancer trials are open at Example Hospital?” Solvio interprets “open at” and “enrolling at” as recruiting at that facility. Check the displayed condition, site and overall study status before using the list.

Enable **Review searches** to check the site and status before choosing **Approve and search**. For an earlier unsourced answer or failed request, clear the composer and choose **Review ClinicalTrials.gov search** under the answer when available.

For other inventories, choose **Clinical trials** or select only **ClinicalTrials.gov** in Auto or Deep research. Ask for a count, breakdown or export. For example, try “How many clinical trials has Stanford University sponsored? Graph the breakdown by status.” Then try “How many trials are recruiting at Stanford University?” These questions use different registry fields. Check the displayed filters before comparing counts.

- **Scope.** “Trials” selects interventional studies. “Studies” allows all registered study types. Specify one condition, one organization, or both. Name the organization's role as lead sponsor, collaborator or facility. A phrase may match a longer organization name and miss an earlier name or spelling. The condition uses the registry's condition search.
- **Recruitment.** Choose one explicit status such as recruiting, completed or active, not recruiting. Facility searches require the name and status at the same location. “Recruiting at” checks the site. “Active and recruiting at” additionally requires overall recruiting status. “Active, not recruiting” is a separate status. Sponsor and collaborator searches use overall study status. The chart always groups by overall status. A listed location can have a different status, and registry updates may lag. Open the original study before relying on site availability.
- **Coverage.** Solvio follows the registry's page tokens and checks unique NCT IDs against the first reported count. Each NCT ID contributes once. The answer explains any records excluded by local organization matching. A duplicate ID, count mismatch, missing page or search above 3,000 records prevents a breakdown. Narrow the search if necessary. Registry counts do not establish eligibility or outcomes.
- **Inspect and export.** Select a status bar to filter the study list, or search the table by title, NCT ID, sponsor or site. Open a title to check the source. **All records (CSV)** exports every retained record with the search scope, retrieval time and registry link, regardless of the display filters.

Endpoint and eligibility comparisons still use the ordinary sample of registry descriptions. Date ranges, phase filters and multiple organizations are outside this inventory workflow.

## Research funding

### Recipient awards

Ask “How many research grants does Stanford University have?” Solvio interprets a present-tense count as active projects and searches NIH RePORTER. Prefer a full recipient name. For a short name Solvio can check an organization prefix, but will withhold totals if the records span several recipients or fail the name check. After a completed recipient search, try “Graph those for the past five years.” Check the recipient and fiscal years shown in the result. This retrieves the recipient’s entire matching portfolio in each completed federal fiscal year, including projects that have ended. Try “Which active grants does Stanford University have?” or “Graph grant counts and funding at Stanford University for the past five years.” **Review searches** shows the exact recipient, period and limits before a search runs.

- **Active projects** uses RePORTER’s active filter. An award can remain active after its last funded year. Search the table by project, investigator, year or application ID. Follow a title to the original record.
- **Past one to five years** means completed US federal fiscal years ending September 30. Solvio counts distinct core project numbers within each year and adds the reported dollar amount once per application ID. A continuing award can appear in several years. Supplements can add funding without adding a new core project. A year with missing amounts has no dollar total. A year without records is labeled separately.
- The exact recipient name excludes partner mentions and earlier institutional names. Check previous names separately. [RePORTER coverage](https://report.nih.gov/faqs) spans several agencies and excludes some funding sources. These figures describe the matching records, not an audited institutional budget. Solvio excludes subprojects, contracts identified by funding mechanism or N0 activity codes, and OT activities. Cooperative agreements remain in scope.
- Solvio requests up to eight pages of 500 records each and checks the returned count, application IDs and filters. If a page fails, records repeat or the search exceeds 4,000 records, it withholds totals. Narrow the period or retry. **All records (CSV)** exports every retained application regardless of the table filter.
- If the plan shows topic terms instead of an exact recipient, the result is a sample. Use the full institution name and ask for active awards or a supported period separately.

### Topic discovery

In **Auto** or **Deep research**, choose **Search options → Sources → NIH RePORTER → Apply sources**. Try “Which projects study cancer-related fatigue in survivorship? Compare the recipients, contact investigators and fiscal-year amounts.” To look for related publications as well, select **PubMed** alongside RePORTER. A shared topic does not prove that an award funded a paper.

Solvio sends the generated terms to the [RePORTER project API](https://api.reporter.nih.gov/) only when selected. It searches project titles, terms and descriptions with the AND operator and requests up to five records in descending order of award notice date. Use **Review searches** to inspect the generated query. Topic searches do not filter by investigator, recipient, activity status or fiscal year.

Open **NIH RePORTER awards** below the answer. Select a title to inspect the source and follow the link to the application. **Award CSV** includes application ID, project number, core project number when available, subproject status, fiscal year, notice date, reported amount in USD, recipient, contact PI, administering agency, reported funders and source URL. The export rechecks access to the saved results.

- An amount applies to a single returned record. A blank amount in the CSV means unavailable. A reported zero stays zero. Related applications, supplements and subprojects may overlap. Avoid summing these records as a project or institutional total.
- Check the funders on each record. The administering agency can differ from the funders. A project description can establish research aims. Verify findings in a publication or results record.
- RePORTER uses its own service permission, independent of **Web**. Solvio can suggest a recipient search for an institutional funding question. In **Auto**, a question about NIH grants or awards can start a topic search. You can also select the source yourself. Awards stay out of publication timelines. Each worker spaces RePORTER requests at least 1.05 seconds apart. Coordinate rates across workers sharing an outgoing IP.

### Find papers linked to a project

Open a completed recipient inventory or funding topic search. Choose **Find papers** beside one award or **Compare projects** to select up to five distinct core projects. In **Auto**, try “Find papers for UM1AI069481” or “Compare publications for UM1AI069481 and UM1AI068617” after a search that returned those projects. If several applications share a core, choose a row or use the application ID.

1. Review the core numbers and choose **Approve and search**. Only the core project numbers go to the [RePORTER publication search](https://api.reporter.nih.gov/). Solvio checks up to 2,000 links per project in descending PMID order, across award years. It checks offsets, totals and ordering across pages and stops on inconsistent results. **Partial** means the reported total exceeds the checked rows. Duplicate or unmatched rows can further reduce the number of distinct IDs.
2. **Linked publications** groups records by exact PMID. Filter by project or **Shared** to inspect overlap. **All links (CSV)** exports every retained ID with all matching core projects, regardless of the filter. Choose **PubMed** beside an ID to open the paper on the external site.
3. Choose up to ten IDs. The starting selection alternates across projects, highest PMID first. PMID order does not measure publication date, relevance or quality. **Clear all** lets you start fresh. Filtering the display preserves your selections. Choose **Shared** and **Replace selection** to focus the report on matching papers. Add an optional focus such as “Compare populations, primary outcomes and follow-up periods.”
4. Choose **Review abstract search**. Check the batches and choose **Fetch abstracts** to send the selected IDs to NCBI. The model receives your question, the core numbers, link counts, citation mapping and eligible records. An unavailable batch stops synthesis. Missing, flagged or excluded abstracts can reduce coverage.
5. Inspect **Evidence by project** beneath the answer. A shared paper keeps the same citation number for every matching project. Choose **Report** to save the Markdown report with the selection, retrieval details and cited excerpts. Choose **Back to linked publications** to investigate another selection in the same chat.

These lookups require NIH RePORTER, direct NCBI PubMed and a supported core project number. Solvio checks access and the selected records again before proceeding. If a saved award has no core number, run the funding search again.

A paper can acknowledge several grants. Check the funding statement before attributing a finding to a particular award. Distinct papers can describe the same participants. The abstract report covers the selected records only. An empty lookup cannot establish that a project produced no papers.

### Screen linked publications across projects

For a larger comparison, open **Linked publications** and choose **Preview titles & years**. This uses every PMID matching the current filters. The checkboxes apply only to the quick report. For example, choose **Shared** to investigate papers linked to more than one project. Narrow the filter if more than 2,000 IDs match.

1. Review the IDs and approve the PubMed lookup. Solvio fetches records from NCBI in batches of 50 without calling a model. If the records cannot be reconciled with the selected IDs, the preview stops. Check the publication alerts and abstract availability. Filter by title, year or project. The chart and CSV cover the whole preview, including papers outside the current display filter. The CSV lists all matching core projects for each paper.
2. Choose **Review abstracts** to [screen up to ten eligible papers](#review-selected-publications) at a time. Ask a consistent question across batches, such as “Which studies report observed retention in HIV prevention trials, and how long was follow-up?” **Suggest decisions with AI** is optional. Review the passages and record your decisions. Include up to five papers per batch.
3. Return to the same preview and choose [**Combine completed reviews**](#combine-completed-reviews). Select 2–15 papers from at least two reviews using the same template. The latest saved decision for each PMID applies. Solvio sends the selected evidence and project associations to the answer model and checks citations without another PubMed search.

In the report, follow the citation numbers under each project to the contributing papers. A shared PMID contributes once and can appear under several projects. A paper without a selected passage cannot support the synthesis. Check the project link coverage, exclusions and original funding statements before drawing conclusions.

### Check a registration from a saved paper

Look for **Check a trial registration** below a completed PubMed search or a set of linked papers. Choose **Review** beside an NCT number. In **Auto**, you can also ask “Check registration for paper 2” using the citation number from the last answer.

1. Check the highlighted ID and the abstract that mentions it. Solvio needs exactly one distinct, complete NCT number in the saved excerpt and no publication alerts. If a paper mentions multiple trials or the excerpt omits the ID, check the paper directly.
2. Choose **Look up trial**. Only the NCT number goes to ClinicalTrials.gov. Solvio reuses the saved abstract without refreshing its publication status. If the exact registration is unavailable, Solvio stops before generating a comparison.
3. Check the study match, population, registered outcomes and time frames against the cited excerpts. The model receives the question and both excerpts, plus the core project number for a linked paper. Review the citations and record your assessment in **Registered and published outcomes**. Use **Back to publication** and **Back to awards** to inspect the source records.

An ID mention alone cannot establish that a publication reports that trial or that the linked grant funded it. The current registration can differ from the original protocol. Check the registration history and full paper before drawing conclusions about outcome reporting.

## General web search

**Ask in chat.** Try “Search the web for the latest grant application deadlines.” Auto can use web search for public information such as funding opportunities and press releases. Broad requests such as “Search for public health informatics” can combine PubMed and web results. Requests for papers, registered studies or grant counts use the relevant database. Check the source suggestion as you type. Choose **Skip search** to dismiss it or select specific databases under **Search options → Sources**. Choose **No search** for a discussion without public retrieval.

To include the web manually for one question, use **General web search**. This can also add web results alongside the literature sources in Deep research. Investigation excludes the general web.

For example, ask “Where does the funding agency post changes to grant reporting requirements? Point me to the original notices and identify what I still need to check.” Use the resulting links to read the full notices and confirm their effective dates.

1. The model generates search terms from the current question. For a direct follow-up such as “And for a resubmission?” after an R01 deadline search, the web planner can also use the immediately preceding public web query. This requires the same provider and workspace policy. Previous chat text, file contents and result snippets stay out of the web query planner. Keep details that shouldn’t leave your organization out of your message. In a personal chat, Send starts the search. Enable **Review searches** for a preview. Lab web searches pause before sending terms.
2. Solvio requests one page of results from the configured search provider. It retains up to five distinct HTTPS links with titles and snippets. Solvio never follows these links automatically. A listing count describes the returned page. Retrieval time records when Solvio searched. It cannot establish publication time or guarantee the newest result.
3. **Web** citations are labeled in amber. Open one to see the domain, provider, retrieval date and unverified snippet. Select **Open original page** to visit that site in your browser. Check authorship, publication date and subsequent changes before relying on a claim. Even a link to a journal or agency remains a web snippet when found this way.
4. **PubMed** marks an indexed abstract, **PMC** an article excerpt, a label such as **3 · Results** a passage of a paper that was read whole, and **Trial registry** a registration. Review study quality and applicability separately. A registration describes planned work and does not establish results. Deep research leaves web citations for manual review. Publication timelines and study evidence tables exclude web snippets.

Web-assisted answers remain visible in chat history. For questions without web search, Solvio excludes them from later answer context and does not silently reuse a mixed set of numbered sources. To revisit a specific source, open its citation in the original answer. Material you explicitly attach or select as project context can still include web content.

### Configure the web provider

Set the same variables on the web and worker processes. Restart them together. The default is the [DuckDuckGo HTML interface](https://duckduckgo.com/duckduckgo-help-pages/features/non-javascript/) without an API key. It is a public results page. Markup changes, throttling and challenges can interrupt retrieval. Solvio reports failures and never switches providers automatically.

For [Serper](https://serper.dev/), configure the API key as a server secret and select the provider explicitly. Each executed query can consume credits.

```sh
SOLVIO_WEB_SEARCH_PROVIDER=serper
SERPER_API_KEY=your-server-secret
```

Use `SOLVIO_WEB_SEARCH_PROVIDER=off` to remove web search for the installation. An explicit [service allowlist](#allowed-services) must also include the selected provider for it to appear. Lab owners can disable **Web search** in **Workspaces → Limits → Only selected sources**. Enabled web searches in lab workspaces still require review. Changing providers invalidates a lab’s pinned selection until the owner approves the new service.

## Monitor PubMed

Open a project and choose **Watches → New watch**. For a weekly review of fatigue research, try `cancer survivorship, fatigue, patient reported outcomes`. Enter up to four public terms, separated by commas. Solvio joins them with AND, requires an abstract and filters by [PubMed record creation date](https://pubmed.ncbi.nlm.nih.gov/help/#pubmedhelp.Dates). An older publication may appear when its record is added.

1. Review the search preview, destination and daily or weekly frequency. Keep identifying and confidential information out of the terms. Approve the recurring search and select **Start watch**. A signed-in personal user or a lab editor or owner can schedule up to eight watches per project.
2. The first check covers the scheduling date and the preceding one or seven days in UTC. Later checks start one day before the last successful window ended. After a gap, Solvio advances by up to seven days every 15 minutes until current, then resumes the daily or weekly schedule. A failed request leaves the digest and last successful date intact. Solvio retries at the regular interval.
3. Compare **matches**, **checked** and **retained**. Solvio checks up to 60 results by relevance, [screens publication metadata](#publication-alerts) and keeps usable abstracts. If fewer records were checked than matched, the latest check shows a partial coverage warning. Catch-up advances to the next date window even when this happens. A broad search can miss papers. Expand **Search details** to inspect the exact date range and open the complete search in PubMed. Narrow the terms for better coverage. A digest is a discovery aid and cannot establish that a systematic search is complete.
4. **New** means the watch has not seen this PMID among its last 500 distinct records. The first check establishes the initial set. The project keeps up to 60 recent matches per watch. Use **Show more abstracts** to review older matches. Read the abstract, follow the PMID and choose **Add to library** to retain a paper for [evidence review](research.md#build-an-evidence-table). These snapshots do not refresh when publication metadata changes.
5. Anyone with access to this project can see the terms and digest. The **Watches** tab count shows unseen entries across watches when you open the project. The [notification bell](#notifications) lists one alert per updated watch. **Mark seen** clears the entire digest for you, including collapsed entries. Readers can do this without changing other researchers’ counts. Editors can pause or approve resumption. The owner can remove a watch and its digest without affecting papers already saved to the library.

**Review coverage before a literature update.** Expand **Coverage history** to compare up to 30 recent checks, newest first. The summary flags partial and interrupted checks even after the next successful search. Each row shows the time of the check in your local time zone. The date range filters PubMed record creation in UTC. Expand **View query** to inspect the query or repeat it on PubMed. Results can change as records are indexed or corrected.

- **All matches checked** means Solvio checked as many records as PubMed reported for that query. Publication screening and missing abstracts can still reduce the retained count.
- **Partial coverage** means some matches went unchecked. Use the query link to review that date range. A later overlapping check may cover different records.
- **No matches** means PubMed returned zero results. A failed or interrupted check leaves the previous digest intact. A failed check can show batches retrieved before the interruption in the CSV.
- **Coverage unknown** means the check did not record enough information to determine coverage.

Choose **Coverage CSV** to save the displayed history, including available queries, dates, counts and failure details. Blank values mean unrecorded or inapplicable. Overlapping windows can include the same paper, so adding counts across checks can overstate the number of distinct studies. Exporting leaves read status unchanged. Solvio rechecks access and the watch version before exporting. Lab activity records the export without including search terms or abstracts. Removing the watch removes its history.

**Access and scheduling.** Watches need a running worker and direct PubMed access through NCBI. Each check has 90 seconds for one search, up to ten batches of six IDs sent back to NCBI for abstracts and one transient retry across the check (12 requests maximum). If a paused watch shows **Review changes**, the search settings differ from the ones you approved. Approve the updated schedule to restart it. The worker uses no language model or general web search. It checks the approving account, project access and source policy before requests and before saving. If access is lost or per-search approval becomes required, the next check pauses the watch. Resuming requires fresh approval. Pausing discards unfinished results. A request already sent cannot be recalled.

## Check quantitative claims

In **Deep research** or **Investigation**, optionally [choose a separate reviewer](models.md#choose-a-citation-reviewer) before sending. Open **Citation review** below the answer. Solvio checks up to eight claim and citation pairs. The model proposes an assessment and a passage. Solvio verifies that a proposed supporting or conflicting quotation occurs in the cited excerpt. Web snippets and records with publication alerts require manual review. After a timeout or to compare reviewers, [recheck citations](models.md#recheck-citations) against the saved excerpts.

For a proposed supporting quotation, Solvio also compares numbers and their surrounding words locally. A flagged claim appears as **Needs review** beside the matched passage. For example, a summary might say fatigue fell by four points at month 8 when the excerpt says week 8. Choose **Inspect** to read the original excerpt before using the claim. Solvio preserves the answer so you can see exactly what needs checking.

The rules check literal numbers and signs, percentages versus percentage points, common time units, some enrollment and analysis labels, and explicit changes such as “rose by” versus “fell by.” They can flag equivalent formats, miss paraphrases or confuse groups when a number appears more than once. They do not convert units, calculate rates or establish that a study supports the interpretation. **Possible support** still needs human review. A flagged passage alone does not establish a contradiction.

Solvio checks explicitly labeled point estimates against their effect measures. For example, if the paper gives an odds ratio of 1.24, reporting a risk ratio of 1.24 triggers review. An adjacent confidence interval must keep its level and bounds with the estimate in one passage. The checks also flag changed p-value inequalities, some raw versus adjusted p-value substitutions and explicit reversals of nonsignificance. These rules recognize common phrasing and can miss shorthand or flag legitimate paraphrases. A flag withholds automatic support pending review. It does not prove a contradiction.

If a passage says “Fatigue fell by 4 points and pain fell by 2 points,” a claim that fatigue fell by 2 points needs review even though both numbers occur in the quotation. Solvio compares explicitly named changes in points, percentages and percentage points. It skips ambiguous assignments such as repeated values for one outcome or a list of changes given only in order.

Choose **Citation CSV** for a row per reviewed pair with the record identifier, claim, assessment, quotation and separate columns for quantitative and interpretation flags. A flagged passage appears in a separate column. Solvio checks workspace access and the saved review before download. The Markdown transcript includes the flags too. These checks add no model calls.

## Check for overclaims

When a reviewer proposes **Possible support**, Solvio also compares the claim's wording with the matched passage and checks the record type. If the interpretation looks stronger than the evidence, the verdict changes to **Needs review**. Open **Inspect** to check the context. A single citation can raise several questions and counts once in the flagged total.

| If the answer says… | Look for… |
| --- | --- |
| “Attendance caused a drop in fatigue” | Does the excerpt describe an association? Check the study design and the comparison group. |
| “The groups were equivalent” | Did the authors evaluate equivalence or report a nonsignificant difference? Check the interval and prespecified margin. |
| “Completion rose across all sites” | Which sites and groups were included in the reported analysis? |
| “Reminders improved follow-up” | Does the citation report results or describe a planned assessment? For trial descriptions and funding records, find the results report. |

For claims that every site contributed data or entered the analysis, Solvio checks for explicit nonresponse or exclusion. If the selected quotation occurs once in the saved excerpt, Solvio can also display a short sentence immediately before or after it under **Adjacent site context**. That sentence stays separate from the selected quotation in the CSV and Markdown transcript. Check that the limitation applies to the same visit, outcome and group.

These English wording checks can miss paraphrases, qualifications across sentences and values assigned to the wrong outcome. They may also flag justified claims. They never promote a claim to support, reclassify a conflict or change the original answer. The model still reviews the evidence. The local rules require no additional model call.

## Publication alerts

When you inspect an answer, open **Sources** and look for an amber notice above the excerpt. Open the linked PMID to check what changed. A correction may cover anything from an author name to a result. The alert alone cannot tell you which conclusions still hold.

- Solvio reads the publication types and linked records included with PubMed abstracts and open-access article searches. It recognizes corrections, expressions of concern, updates and revised publications. Ordinary searches build links from validated PubMed IDs. An approved investigation can also [check a publication correction](#check-a-publication-correction).
- Solvio excludes identified retractions, retraction notices and standalone correction or concern notices from the study evidence. **Search history** shows counts. A matching excluded PMID in the same set of searches also suppresses that record.
- A DOI associated with multiple PubMed IDs or a PubMed ID associated with multiple DOIs triggers an identifier warning. Check the original records before counting them as separate studies. Distinct record keys with these conflicts stay separate in the evidence and publication timeline.
- Deep research and investigations leave flagged citations for manual review. The review also warns about uncited numbers in partially cited answers. This is a sentence-level check for digits. It can miss claims or flag dates, headings and identifiers. Verify each conclusion against its source.
- Alerts are saved with each record and included in Markdown and publication CSV exports. The source panel shows the metadata available at retrieval time. Saved results do not refresh automatically. An unmarked record can still have a correction or a retraction. Check the [PubMed record and its linked publications](https://pubmed.ncbi.nlm.nih.gov/help/#comment-correction) before using a finding.

**Deployment.** Update and restart web processes and workers together. A pending search approved under a different search policy needs a new review. Chats and imported records keep the alerts found when they were retrieved.

## Research activity

Open **Research activity** from the sidebar to follow your own work in the current personal or lab workspace. It includes model-only and project questions. Lab owners have a separate [activity log](activity.md) for workspace administration.

- **Queued** lists questions waiting for a worker, including saved searches waiting to resume. The list shows your own submissions in this workspace. The order here does not predict dispatch order across labs.
- **Running** lists questions a worker has claimed. Select a queued or running question to follow progress or stop the run.
- **Review** lists saved plans with their local approval deadlines. Select a plan to inspect it and approve or cancel in the chat.
- **Complete** returns to the answer and its evidence. **Failed or stopped** opens the original turn so you can check notices and any partial output before retrying.

The list shows 20 questions at a time, newest submission first. **Older**, **Newer** and **Latest** navigate through the history. Project filters follow the chat's current project. Each status count covers all matching pages. The visible list refreshes every five seconds while the selected project or workspace has open work and every 20 seconds otherwise. Use the refresh button to check immediately.

A chat that you delete or lose permission to read also leaves your activity list. Changing workspaces changes the list. While you work in another chat, the sidebar badge counts queued runs, active runs and pending plans together. Updates appear in the app while it is open.

## Notifications

The bell shows unread updates in the selected workspace. Completed answers, failures, plans awaiting your decision and new [PubMed watch](#monitor-pubmed) matches appear here. A stopped run or expired plan leaves the inbox. Use **Research activity** for the full history.

- Select a chat alert to open the exact turn. Solvio marks it read after the turn has been in view in a focused tab for about a second. Opening the inbox alone leaves alerts unread.
- Select a PubMed alert to open its project digest. Opening a digest leaves the alert unread. The bell counts one alert per watch and shows the project name and number of new matches. Search terms and abstracts stay in the project.
- Use the checkmark on one alert, or **Mark shown as read** for the displayed batch of up to 20. Earlier items appear as you clear the latest ones. A new arrival outside that batch stays unread.
- Reading an approval request leaves the plan pending. Open **Research activity → Review** to find it again. If you approve, the answer or failure gets its own unread update.
- Read status follows the signed-in account. Guests keep the state for their guest session. Deleting a chat removes its alerts. Losing access hides them, including alerts from a chat moved out of a restricted project.

The inbox shows the chat title, which can contain the beginning of the question. Alerts stay in Solvio. There is no email, operating system notification or browser push subscription. The visible inbox refreshes about every six seconds. Other open sessions may take up to 30 seconds to update their badges.

## Investigation

Choose **Investigation → Compare searches** when a question has multiple outcomes or perspectives. For example, ask “How do studies of cancer survivorship measure return to work and quality of life?” The selected model receives your question and up to two earlier questions. It proposes two or three distinct PubMed abstract searches. This mode requires an enabled PubMed route and accepts no extra source selections.

1. Review each focus, destination, exact query and possible fallback. Approval covers the whole plan. Cancel and revise the question if anything is off topic or shouldn’t leave your organization. No public lookup runs before approval.
2. Follow progress in the chat. Solvio saves each response before starting the next search. A three-term search with zero matches can retry once with its first two terms. Each PubMed step retains up to six abstracts. Eligible topic steps [rank up to 48 candidates per query](#explore-ranked-pubmed-abstracts). The [recovery rules](#recover-an-interrupted-search) apply to unfinished steps.
3. Open the numbered records beside each focus. A paper found by two searches keeps one number across both. Search history reports how many new records each search contributed. Empty results and service failures remain visible. If all searches yield no usable evidence, the run ends without synthesis.
4. Compare the answer with the excerpts. Solvio requests one synthesis across the results and a model-assisted review of up to eight claim and citation pairs. Planning, synthesis and review can each incur a charge. This small sample can miss important papers. It cannot establish whether an effect is absent or replace a systematic review.

The same chat tracks each search, **Compare findings** and **Review citations**. Between stages Solvio saves progress and returns the run to the shared queue. Other workspaces can use the freed slot. You can close the tab and reopen the chat through **Research activity**. No further approval is needed for the same plan. The investigation counts as one lab request.

If a worker stops between stages, another worker can pick up the queued stage. A worker lost during retrieval can [recover once](#recover-an-interrupted-search). If citation review is interrupted, the saved answer remains available with the failure notice. Check its citations yourself. Solvio never automatically repeats a model call whose charge is uncertain.

An investigation always starts a fresh plan, even for a numbered follow-up. Reference a record by number to discuss the previous evidence. The Markdown transcript includes the proposed searches, actual queries and record numbers for each focus.

API clients send `"mode": "investigation"` to `POST /api/chat`. Approval is mandatory even if `reviewSearch` is false. Use the [decision endpoint](#review-a-search-plan) below. Match `plan.queries[].focus` to `plan.finished` during retrieval. Between stages, the run stays in `running` status and `plan.resumeAt` identifies the queued work as `search`, `synthesis` or `review`. The final attempt for each focus includes `citations`, a list of one-based record numbers.

### Auto investigation

In a new chat, try **“Investigate what published studies report about walking distance after pulmonary rehabilitation for COPD, and what follow-up periods registered trials use.”** **Auto** recognizes direct requests starting with “Investigate”. Choose **Use regular chat** to opt out. The plan waits for approval before any public lookup.

1. Select **/investigate** in the slash menu or choose **Investigation → Auto** for any standalone question. Auto requires PubMed access. For a new plan, only the current question goes to the planning model. Omit attachments, project selections and references to earlier turns.
2. Open **Search limits** to turn **Follow evidence** off for a fixed plan, or [let Solvio develop follow-up searches](#follow-evidence) before sending. Inspect **Review Auto investigation**. The fixed plan contains two or three exact queries, their destinations and request limits. Choose **Approve investigation** once to allow this set, or cancel to change the question. No external lookup happens before approval. The model call to prepare the plan can incur a charge.
3. Solvio runs option 1. The model reviews retrieved excerpts and can select an unused approved option, finish early or ask for clarification. The next step can be option 3 before option 2. An empty search can lead to another approved source. If the second lookup adds no records to an existing set, the search stops. In a fixed plan, Solvio cannot add a query or change an approved term.
4. Follow the decision log in the same chat. **Option** identifies the original query and **Step** shows execution order. Open the numbered records and check **Search history** for gaps or failures. A skipped or empty lookup cannot establish that evidence is absent. **Refine question and plan again** returns the question to an empty composer when clarification is requested. A new plan requires a fresh approval.
5. Check the answer and [claim review](#review-multi-step-claims) against the originals. The reviewer can select up to three numbered passages from the same record, for example a population description and a result. Solvio restores their text in source order. Measurements and their visit must appear together. **Unclear** means you should inspect the original. If the reviewer abstains or fails, Solvio may highlight up to two text matches for manual review. Shared terms and numbers can occur in opposing findings. These matches never count as support.

In **Auto**, “Do a literature review on pulmonary rehabilitation and walking distance” also starts a plan.

You can ask for findings from a named review directly in chat. For example, ask “In the 2010 van Rheenen meta-analysis of faecal calprotectin, how did sensitivity and specificity differ between adults and children?” Review the proposed PubMed lookup and approve it. Once the answer arrives, try “Compare that with the 2013 Waugh systematic review of faecal calprotectin. What does it report for adults at 50 µg/g?”

When you explicitly compare with the previous completed PubMed investigation, the composer offers to include both rounds in one report. It keeps the earlier search limit and asks for approval again. Check which earlier papers are available for reuse. The earlier answer itself is excluded from the evidence. Choose **Start a separate report** to leave the earlier investigation out. Automatic linking is limited to the latest eligible turn in this chat with matching project and search policy. Explicit database selections, files and saved analysis investigations stay separate.

With **Follow evidence** and direct PubMed enabled, include the study name or author, publication year and a specific outcome in the question. For example, ask “What did the 2015 SPRINT trial report about blood pressure?” Solvio recognizes some citation patterns and builds a first query using the year and, for surnames, the [PubMed author field](https://pubmed.ncbi.nlm.nih.gov/help/). Check the query before approval. An ambiguous question goes through the usual planner. If a question gives a trial acronym, a year and an intervention of up to three words but no recognized endpoint, Solvio can use the intervention as the topic. It also recognizes some mixed-case trial names after an author surname. The follow-up planner sees the individual parts of a multi-part question. If a search service limits requests before evidence arrives, retry the same question later. The study name and year apply only to the initial lookup. The topic stays available to look for independent evidence. Verify the study identity against the returned paper.

For a specific paper, enable **Follow evidence → Set PubMed terms**. Enter a topic and a second concept. The first stays fixed for follow-ups. Use short phrases without Boolean operators, personal details or IDs. Review the proposed query before approval. This skips the initial planning call. If planning fails or the round returns no records, choose **Set PubMed terms and retry** beneath the answer. Check the question, review limits and databases, then send for approval. A continuation retains its parent scope and requires a new term pair.

When you ask for a pooled comparison, Solvio can move reviews and meta-analyses earlier in the screening queue. It uses numbers in your question to help prioritize matching abstracts. A match on two numbers alone cannot establish the right comparison. If no retained review mentions both counts in an explicit comparison such as “10,000 versus 3,000 steps”, Solvio can pair the original topic with a study design copied from a newly retrieved title. This uses an existing search slot and follows your query approval settings.

For these comparisons, when a plan allows direct PubMed correction checks, Solvio can reserve one of the six records for a review with a correction alert that matches the topic and mentions both counts. The record stays out of abstract screening and requires manual review. A notice link alone cannot establish what changed. Read the notice and corrected article before relying on an estimate.

When the approved plan looks for conflicting evidence, the planner can finish after finding only one pattern of results. If a search remains, Solvio can check once for other papers using a study design from a new direct match. For example, a new paper mentioning a prospective cohort can prompt a PubMed search for both original concepts plus “prospective cohort”. This narrows the search and can still miss contrary evidence. The check uses the existing budget and respects review of each query. It skips named studies, plans tied to a saved finding and searches with only unclear signals.

Planning, two decisions, passage selection, synthesis, citation review and a second reading use up to seven model calls. Each eligible PubMed search can add up to six screening calls and one recovery call. Solvio uses that pass only for missing or malformed assessments, up to eight abstracts across batches. It checks each passage against the same paper and keeps valid earlier decisions. The pass adds no searches or new papers. Solvio skips interrupted worker slots and provider failures, and reports any remaining gaps. Auto literature plans allow one focused retry for missed primary papers and one shared retry if synthesis or citation review is interrupted. Checking for gaps before stopping and after drafting can add up to two more model calls. An investigation with a selected reviewer can include one whole-answer check even on its first question. The three-search maximum with **Follow evidence** is 36 calls with this check and a [verified revision](#verify-a-revised-conclusion). Counts refer to retained samples. Use the dedicated inventory searches for comprehensive counts. Approval does not authorize general web searches, file access, code execution or workflow launches.

Depending on workspace permissions, Auto can use PubMed abstracts, PubMed Central excerpts, ClinicalTrials.gov registrations, NIH RePORTER topics and dataset descriptions from GEO, cBioPortal and CELLxGENE. Registry entries describe plans and dataset descriptions do not contain the underlying observations. To review a follow-up that can switch between PubMed, PubMed Central and ClinicalTrials.gov, use [Adaptive investigation](#adaptive-investigation).

API clients send `"mode": "investigation"`, `"orchestrated": true`, a question and the current `searchPolicy` to `POST /api/chat`. Send the returned `plan.reviewId` when [approving the plan](#review-a-search-plan). The approved list stays in `plan.queries`. The one-based `plan.searchOrder` includes the current selection, while `plan.finished` lists completed attempts. Restricted PostgreSQL deployments require the [multi-step script](postgres.md#what-each-script-allows).

### Recover an interrupted response

If the plan offers a retry and the model stops early, Solvio discards the interrupted draft and starts over with the approved evidence. Writing and citation review share one retry. The retry uses the original route for that step, checks access and budget again and appears separately in model usage. Searches, tools and workflow jobs do not run again. A refusal, content filter or rate limit does not trigger this retry. An approved plan can need fresh approval after your administrator updates Solvio.

If writing still fails, Solvio marks the run failed. If the citation check fails, the answer stays available with a warning. Check its sources manually. A normal end marker cannot guarantee that every part of the question was answered.

### Check a publication correction

In an Auto literature investigation that starts with PubMed through NCBI, the approval preview can include one additional request for up to three correction notices. The worker sends only notice identifiers supplied by PubMed. This lookup is disabled when you review each discovery query separately. It does not follow publisher links or add notices to the citation list.

Open **PubMed corrections** below the answer to inspect the affected paper and linked notice. Solvio shows a title and available abstract excerpt only when the notice points back to the original PMID. Missing IDs, failed lookups and unmatched links have separate messages. Each warning stays in place. Even a verified link leaves the effect on the published results unresolved. Check the publisher’s notice before relying on a corrected article. The investigation report preserves the lookup outcome.

If the plan also authorizes PubMed Central and the linked notice lacks an abstract, Solvio can request open correction text from NCBI using the notice's archive ID. The plan allows one additional request for up to three notices. Solvio checks the document type, PMID and archive ID before extracting up to 1,500 characters from body paragraphs. A missing excerpt can mean access failed, the identifiers disagreed or the correction was published in another format. When available, **Open publisher notice** uses the DOI from the linked record.

The answer model receives retrieved notice text to explain limitations. A correction can affect an author name, a table or an outcome. Check the original and corrected versions before drawing conclusions. Notice text cannot clear the alert or supply an accepted study result.

### Check for unanswered questions

An Auto literature investigation with **Follow evidence** includes two checks in the approval preview. These checks skip fixed search plans and investigations tied to saved analysis results.

- When the planner wants to stop early, Solvio can take one more look at the question and the evidence. A new search must use the original topic and an exact phrase from an eligible new record. It counts against the original search limit. Your approved databases and any requirement to approve each query still apply.
- Before citation review, Solvio checks the draft for missing details about the population, intervention or exposure, comparator, outcome, follow-up and uncertainty. An omitted detail can appear under **Additional study details** as a sentence copied from a retained publication with its citation. Solvio can add up to three sentences within the eight available citation checks. Papers with publication alerts cannot supply these additions. This step does not start another search.

**Details to verify** lists gaps the model identified but could not fill. Inspect the linked papers to confirm that a passage addresses the right study, endpoint and time point. The model can overlook gaps or select an irrelevant passage. A coverage check alone cannot establish citation support. The investigation report records the checks and any additions. If a check fails, the existing evidence or draft remains available for the next step.

### Check the conclusion in chat

When the draft and a second reading disagree, expand **Review the conclusion** to see a question tailored to the disagreement and the selected passages. For example, “Did the study detect a difference?” and “Did the study rule out a meaningful difference?” require different evidence. A reported null result can answer the first question while leaving the second open. Check the comparator, outcome, time point and precision before relying on the answer. Neither reading automatically overrides the other.

**Checked estimates** appears automatically when at least two publications have matching outcome labels and the same kind of ratio. Select a paper title to open the record or expand the source passage under the point. The horizontal lines show the reported 95% confidence intervals on a logarithmic scale. The center line marks a ratio of 1. The report can also bring together estimates from different rounds.

Each point needs a supported statement citing a single publication. The selected study result and citation quotation must match a complete sentence containing the same recognized endpoint label, measure, estimate and bounds. Solvio omits ambiguous results, conflicting reviews, possible duplicate studies and records with alerts. A broader claim awaiting review cannot supply a point. The chart covers a limited set of English outcome labels. Its absence does not mean two studies agree.

Check the definitions and comparator order, especially for a label such as “primary outcome”. Different study designs, populations and follow-up times can make a numerical comparison misleading. Solvio does not pool the results or test whether the underlying effects differ.

In an Auto literature investigation, Solvio asks the answer model to select study context, up to three result passages per publication and an explicit limitation before drafting. It receives the question and numbered passages from retained PubMed and PubMed Central excerpts without publication alerts. Titles and publication types help it locate original reports. Only numbered passages can supply results. This step skips investigations linked to a saved analysis. You can see the extra call in the plan without changing any settings.

Open **Study findings** below the answer. Select a publication number to check the passages against the original excerpt. Solvio resolves the model’s choices to text from that publication, rejects invalid IDs and filters some plans and clipped sentences. The passage may still be irrelevant or misclassified. An empty selection cannot establish a null result. If extraction is incomplete, check the indicated records directly. The writer receives the original excerpts as well. If the extra selections exceed the context window, Solvio leaves them out of the writing prompt and discloses this in the chat.

If a paper is missing from the extraction or has invalid passage selections, Solvio can make one smaller request for results from up to two likely primary studies. It uses publication types and labeled results to prioritize candidates. Each passage still has to belong to the requested paper. A named search or a comparison with approved earlier papers can revisit an empty or partial selection when you request an interval or ratio and an eligible passage has a labeled interval. When Solvio recognizes a single outcome label, the passage must match that outcome. This uses the same two-paper retry. Earlier selections remain visible. **Study findings** shows how many papers yielded passages on retry.

When you ask for a pooled analysis or randomized trial and the initial search misses that design, Solvio can use a phrase in a retained abstract to search again within your existing limits. It follows the same search approval rules. A review of randomized trials can supply a search lead without counting as a trial.

The same two-paper retry can revisit a study or review for an overlooked interval or subgroup interaction. When you name a ratio in full, Solvio looks for that measure with its interval. In **Study findings**, look for **Comparison retry** and **Result from rereading** to inspect the new passages. Check the population and outcome before using a result. A recovered passage can still answer a narrower question.

For linked requests such as “Compare that evidence with a randomized trial,” Solvio checks for support from both the earlier papers and a new paper before marking the comparison answered. Recognized background quotations cannot establish a paper’s own result. A record awaiting review of a correction can remain visible even when its results are withheld.

### Compare editions and follow-up reports

Ask a question such as “Compare the earlier review with its update. What was the overall result and did the effect vary by subgroup?” If the first search finds only a later report, Solvio can use a more specific phrase or a trial acronym from its title within the approved PubMed search limit. Long structured abstracts may show an ellipsis between the introduction and the results to make room for findings.

If an outcome phrase includes extra statistical terms or an acronym absent from your question, the plan may show a shorter PubMed query. Solvio can use it once if the first search returns zero matches. This counts toward your search limit. A timeout or a search with matches subsequently excluded from screening does not trigger this retry. If you review each search, you still approve the shorter query before it runs.

Open **Review history** in chat to inspect excerpts from two editions. This section requires reciprocal PubMed update links, identical titles and a single matching type of estimate with an interval in each explicit available-case or complete-case passage. Check that the outcomes, analysis populations and follow-up times are comparable. Solvio keeps the older passage out of model synthesis and verified claims. The reproducible report checks each excerpt against its saved publication.

After an approved PubMed investigation, try “What did the update to that review find?” or “Did the results change in that trial’s five-year follow-up?” When the previous investigation is eligible, chat offers to continue the same report. Select **Start a separate report** to keep the new question independent.

For a follow-up such as “Compare that trial with its longer follow-up,” check the previous papers listed in the new plan. A plan that carries review editions forward shows the two linked PubMed IDs before approval. When the update is available, **Two editions of the same review** identifies the earlier record on hold and links to the update directly in chat. The titles can be identical. If a correction notice has only metadata, its effect on the result remains unresolved.

In **Study findings**, expand **Related reports** and select a title to inspect the record. A **PubMed update** follows a direct publication link. A **Matching trial label** flags an earlier report with a correction. A **Shared registration** suggests possible overlap. Check the participants, time point and outcome before treating reports as independent. Earlier results under a publication alert stay out of verified findings.

The labels beside passages call attention to population, restricted analyses and interaction tests. They use wording in the source and can miss implicit groups. An explicit subgroup result alone can trigger a reread for a missing overall estimate or leave an overall question partially answered. Check the analysis set and look for a direct test of a subgroup difference.

When you ask for results from a randomized trial, systematic review or meta-analysis, Solvio keeps indexed comments and editorials in the search history but excludes their text from the original findings. You can ask specifically about a commentary to include it. A retrieved paper under publication review can still leave a numerical question open.

If you ask for high and low dose results, Solvio can reread a paper for a missing group within the existing search and review limits. For a multipart question, the comparison can stay partial if the two groups lack separately supported estimates with intervals for the same measure in one paper. Check that both results also refer to the same outcome and analysis population.

### Read the checked findings

PubMed investigations with a citation reviewer put **Checked findings** or **Partial findings** above the full response. Select a bracketed number to inspect the study. Open **Full answer for review** to see the draft, including statements the checks could not establish. If no result passes, Solvio keeps the draft available for inspection and withholds the conclusion.

For a statement to appear here, the citation review and the review of each clause must agree on a result passage from one paper. That passage must also have been selected during extraction or a separate reading without the draft. An opposing finding, a publication alert or an unresolved citation can prevent inclusion. The same model may perform several checks. Agreement is a reading aid and does not establish study quality.

Sometimes the paper supports a numerical estimate but the draft adds an unsupported detail. Solvio can quote the result sentence alone when all four checks identify it. A recovered estimate leaves the broader claim open. Check the time window, study arm and confidence level before using it. The linked report rebuilds these summaries and can withhold a result after a later citation check or publication alert.

For a follow-up, include the full study name and time window when known. Review the proposed query to confirm the intended study. A matching paper flagged for correction may appear under **PubMed corrections** even if its findings are unavailable. An unlinked notice means the effect of the correction is unknown.

### Inspect missing study findings

When there is room for only a few additional quotations, Solvio prioritizes results and precision for questions about estimates or intervals. It reserves space to check a potentially misplaced citation before adding optional details. A full review budget can still leave an estimate uncited.

If extraction still fails for a paper, Solvio looks for quantitative sentences under explicit Results or Findings headings. **Results sections to check** shows up to four matches across the skipped papers. The model can use them to locate evidence in the original excerpts. These text matches do not count as successful extraction or citation support.

Open **Claim review** and look for **What the paper reported**. A claim can join a measured result to an unsupported interpretation. If the extraction and the citation reviewer both selected the same complete result sentence, Solvio shows the sentence alongside the claim, with a link to inspect the source. The whole statement stays under review. The two selections can share a model and can both be mistaken. The Markdown transcript and Claim CSV preserve the distinction.

**Recovered study estimates** appears directly below the answer when Solvio can isolate a narrower quantitative result within a statement that needs review. For example, a draft may combine a hazard ratio with a time point from another passage. Solvio checks whether extraction, citation review and a separate reading without the draft selected the same complete sentence in the same publication. It also requires a single matching effect measure, estimate, confidence level and both interval bounds. The check reuses saved evidence without another model call or search.

Read the quoted sentence alongside the original paper. A match cannot establish that the endpoint, population or study interpretation in the broader statement was correct. Solvio keeps the original verdict. The recovered sentence is separate from accepted findings in the report. A new report with multiple assessments requires agreement on the passage across all of them. Publication alerts, conflicts or a disagreement with the separate reading can prevent recovery.

When a follow-up uses prior chat messages, Solvio withholds the affected sentence from the model's history. It can substitute the source text when the current question already uses that same record. The visible transcript stays intact.

Some papers show an **Interpretation check** with a question or caution tied to specific wording. Solvio checks for subgroup or interaction language, simulation, nonsignificant effects and adjusted estimates. It shows up to two prompts per paper with selected results, including relevant text outside the selection. A phrase match can miss context. Check whether the cited passage addresses the same outcome, time and population before applying a caution.

For example, if the overall estimate is inconclusive and a subgroup estimate is positive, look for a direct test of whether the effect varies between groups. If the excerpt describes projected outcomes, check which outcomes were actually measured.

Open **Second reading** to compare the result selections. The answer model reads the question and numbered publication excerpts in a separate call. It sees no draft, previous messages, citation verdicts or screening decisions. Solvio resolves the selected numbers to the exact text and links each passage to the source. The check skips publication alerts, registry entries, funding records and dataset descriptions. It does not run for investigations linked to a saved analysis. The original citation reviewer still checks individual claims separately.

**Review the conclusion** opens automatically when the readings disagree, the second reading lacks a direct result, the answer omitted a selected source, or the readings agree but the opening claim lacks citation support. **Check against citation evidence** marks a result passage that did not appear in a supported citation check for the same publication. This can also happen when two passages describe the same outcome in different words. A matching Yes, No or Maybe requires support for the opening claim and coverage of the selected results. A disputed or insufficiently supported opening verdict stays under **Needs review** in the investigation report. An **Additional result** marks text selected as a result only on the second pass for a publication assessed on both passes. The selections may complement each other. For open questions, compare the key passages and any limitation directly. The model may select the wrong passage. Both readings can make the same error. Neither can establish clinical applicability.

The plan includes this one extra call before approval. If the budget, provider or response validation prevents the check, Solvio keeps the answer and reports the gap. The investigation report and Markdown export retain the assessment. See [the two-model evaluation](investigation-evaluation.md#blind-second-reading).

### Check the whole answer

For **Follow evidence** literature investigations, the plan can include a **Whole-answer check** even if you don’t know any study names. Open it below the response to review omissions, attribution, estimates, comparisons and interpretation. When the plan specifies claim checks, the [selected citation reviewer](models.md#choose-a-citation-reviewer) receives the question, draft, numbered public study passages, publication details and indices of flagged records. This fresh request excludes flagged excerpts, prior reviewer verdicts and chat history. The answer model is the default reviewer. Select another model before submitting for a separate model assessment.

For a multi-part question, **Whole-answer check** shows how many parts the reviewer could link to supporting evidence. It opens automatically when any part remains unresolved. Select a paper number beside a question to inspect the source.

To follow up on one **Partial** or **Open** item in a completed literature investigation, clear the composer and choose **Investigate further** beside that question. Solvio drafts the question with the original search topic. Edit it to clarify the population, comparator or outcome. The draft uses the previous search limit and databases, prioritizes gaps and retains any required query review. Clearing it cancels the follow-up. Send it to review the proposed search before approving another round of the same report. The action is available in the original project under the same search policy.

- **Addressed** means the reviewer identified an answer and Solvio linked it to checked claims or a verified comparison. A supported explanation of why two trials cannot rank treatments can answer a ranking question.
- **Partial** means some of the requested information has support.
- **Open** means the review could not establish an answer. A missing or invalid review reference can also leave a part open.

In an open-ended question about pooled evidence, a comparison such as “7,000 versus 2,000 steps” needs both counts in the checked statement and a matching passage to count as addressed. This extra check applies to explicit integer pairs in multi-part questions. Seeing both numbers alone cannot establish that the population, outcomes and reference group match.

**Comparison under review** means a review mentioning both counts has a correction alert. Open the review and its linked notice to check the change. Solvio withholds its estimates even if the notice has no abstract. A corrected paper can appear in the search history without supplying evidence for a finding.

Solvio uses sentence breaks and common question phrases to identify up to eight parts, grouping any remainder in the last part. Read the labels alongside the original question. The split can miss an implicit request, and a reviewer can link the wrong finding. The report lists these checks by round under **Questions checked** and marks links affected by a later publication alert for review.

Solvio splits common compound sentences into shorter claims. For example, a paper may support an improvement in mobility while reporting worse sleep. Expand **Original statement** to check shared qualifiers, then compare **Supporting evidence** with **Potential contradiction**. The reviewer can select up to two passages per side from any eligible paper in the investigation, including papers the answer left uncited. **Inspect paper** opens the source. Different populations, endpoints or follow-up periods can explain apparent disagreement. A missing selection leaves a question open.

For literature investigations with a reviewer, each claim must have at least one passage in common between the citation review and the whole-answer check for each cited source. If the checks point to different passages, Solvio marks the statement for review and withholds it from later answer context. This can also hold a correct finding when two passages report the same result.

Solvio checks passage identifiers against the saved excerpts. It keeps disputed statements under review in the report and withholds those sentences from subsequent model history. The original answer remains visible. Sentence splitting is approximate. If a statement exceeds 600 characters, there are more than 12 claims or the reviewer returns incomplete selections, Solvio marks the claim check incomplete. A revision needs a fresh successful check.

If the model identifies a missing result, Solvio checks it against the exact sentence selected during extraction or the draft-free reading. **Additional results to review** links back to the paper. An existing supported quotation or conflicting review can prevent display. These suggestions do not change the answer or enter the report as accepted findings. For disputed claims, the chat and report suggest what to verify, such as the order of the comparison groups or the margin used to assess equivalence. An incomplete response leaves the check unavailable. Citation gaps, unresolved readings and publication corrections stay visible even when the model flags no problem.

Solvio preserves the assessment in the investigation report and Markdown transcript. The [independent two-model evaluation](investigation-evaluation.md#checking-complete-investigations) runs separately on public benchmark cases. See the [claim verification examples](investigation-evaluation.md#checking-support-and-contradictions-claim-by-claim) for known limitations.

### Check grouped estimates

For an investigation, ask for the exposure category and reference group that matter to your question. For example, “How did mortality in the second activity quartile compare with the first? Include the hazard ratio and its interval.” For diagnostic studies, ask for each test’s sensitivity or specificity for a particular condition. Solvio uses the diagnostic guidance even when only one of these measures is requested in a screening question.

Citation review can check some ordered lists of hazard ratios, daily intake categories and multiples of a recommended minimum. It checks that a grouped estimate has its own confidence level and bounds. It also flags some switches between diagnostic tests, measures and cited papers. These checks cover explicit wording. Inspect the cited sentence for different thresholds, ambiguous order or unusual units. If one passage selection is invalid, other checks with valid source and passage numbers can still appear. A warning remains on the answer.

### Verify a revised conclusion

When the approval describes a revision, the chat shows progress while Solvio checks its draft privately. The review can identify a gap even when individual citations look sound. For example, an answer might describe only one study in a requested comparison. Solvio looks for up to three omitted results selected independently by two passes over the same publication. It can quote a missing interval directly or ask the writer to revise once. It uses the retained evidence and preserves supported claims. A [correction notice](#check-a-publication-correction) cannot supply a replacement estimate. Flagged sources stay out of the revision, and unresolved corrections stay visible.

For a single paper, a draft can open with an interpretation followed by one to five separately cited quantitative findings. If the checks disagree, Solvio can lock those findings and review just the interpretation. **Interpretation confirmed** means the original wording survived the new checks. When Solvio changes the interpretation, chat shows it above the unchanged results. Select the source number to inspect the study. The linked report repeats the evidence checks when it reconstructs the summary.

**Study context** can show the enrollment criteria and the definition of a recurring event directly below an interpretation. In some trials it also shows a separately calculated crude risk ratio if that differs from the reported estimate. Check the original method before comparing the two. The numbers alone cannot establish how the authors estimated the effect. A result can appear under **Checked findings** while the interpretation still needs review.

The writer and the reviewer each assess whether a flagged passage supplies a requested result, adds details outside the question or exposes a gap. For example, a result for another population might be irrelevant to a narrowly framed question. Open **Second reading** to inspect passages marked **Outside this question**. Disagreement about scope, contrary evidence left unaddressed or an uncertain inference blocks the change. This is a [limited single-paper check](investigation-evaluation.md#keeping-the-findings-fixed-during-review). A reviewer can still miss a qualification.

Solvio keeps a sentence with several verified citations together. Each citation still counts toward the review limit. For a single-study finding with an extra unclear citation at the end, it can remove that citation if the remaining paper supports every clause. A conflicting finding blocks this shortcut. When a sentence joins an observed result to an unsupported inference, Solvio can propose the paper’s exact result sentence if the independent reading and citation review selected the same passage. The citation check and whole-answer review run again before a change appears. If either check fails, inspect the warnings on the original answer.

If a result sentence is copied exactly from one paper but cites another, Solvio can propose moving the citation. It requires a unique match, agreement between the original extraction, the separate reading and the claim check, and no opposing result for that claim. The proposed correction must pass fresh citation and whole-answer checks. A paraphrase, duplicate passage or unresolved alert can prevent this repair.

When Solvio withholds a proposed revision because its quantities or interpretation failed checks, the chat identifies what needs review. The original answer and its checks stay visible.

A revision targets the open and partial requests before display. The fresh review checks all parts again, including those addressed in the first draft. If a sentence attributes a comparison of two endpoints to a single study, Solvio can substitute that paper’s exact definition alongside the other study’s definition. The replacement must pass citation review against the same source. These checks use the existing approval and call limits.

A disputed sentence can contain a correct finding alongside a mistaken one. Solvio keeps supporting and opposing results that the claim reviewer and a separate extraction or reading both selected. This also covers a counterexample the reviewer left out of its list of omissions. Both fresh checks must link each required passage to the same revised statement and paper. If the required results exceed the three-result recovery limit or conflict with a locked statement, the original remains available for review.

Approval allows up to three additional model calls. The selected citation reviewer checks each statement, then evaluates the whole revised answer in a fresh call without the first draft or earlier verdicts. That call includes the question, revised answer, eligible public study excerpts, publication details and flagged record numbers. Check the reviewer destination before approving. By default the same model performs both roles. A [different reviewer](models.md#choose-a-citation-reviewer) can provide a separate model assessment.

Open **Revised after checking the evidence** to inspect recovered passages. Solvio requires support for the revised statements, retention of previously supported claims and evidence that the answer improved. A correction can still leave coverage uncertain. If verification fails, the original answer appears with a warning. An incomplete or unavailable review never clears a correction. Review the sources and outstanding concerns before using a conclusion. The [model comparison](model-comparison.md) shows where automated checks can disagree.

### Compare estimates during a revision

Ask in chat, for example, “Compare the hazard ratios and confidence intervals across the trials. Do they disagree?” Review the proposed searches. For an eligible revision with two or three matching study results, Solvio can display a plot of hazard, risk or odds ratios in the answer. Select a study title or expand **Check the original result** to inspect the supporting text and any retained study context. A fresh reviewer must locate each result and both confidence bounds in the cited publication. Check each study’s reported confidence level before comparing precision. If a requested estimate is missing, citing the right passage alone cannot recover it.

The checked plot explains where each printed interval falls relative to 1, the ratio for no difference. If an upper bound is printed as 1.00, the label says the interval reaches 1. Rounding can hide additional precision. Consult the paper’s reported test before interpreting a boundary value. Check which outcome was measured and which group served as the reference before describing a lower ratio as a benefit.

Solvio flags some explicit overstatements for review, including claims that noninferiority alone proves superiority or that opposing estimates alone prove a conflict. Check the prespecified margin, test and endpoint. These automated checks cannot establish that two trials measured the same effect.

The comparison describes the reported estimates. It does not pool them, rank interventions or test for a difference across studies. Check outcome definitions, time points, treatment groups and populations. A difference in statistical significance alone cannot establish disagreement. A later publication alert or conflicting assessment can withhold the comparison in the investigation report.

### Compare retained studies in chat

After an Auto investigation, open **Study comparison** under the answer. Use the numbered buttons to check each paper. Filter to papers containing every initial topic word or those with a selected result. Solvio selects up to one passage each for methods, participants, results and limitations from explicitly labelled sections. It favors primary endpoints in results. Unstructured abstracts, abbreviations and truncated excerpts can hide findings. A missing passage says nothing about whether the authors studied that outcome.

The agent uses these section labels, missing terms and possible overlaps to plan follow-ups and compare findings. It stays inside the existing approval and search limits. Check shared study identifiers and matching text before counting publications as independent evidence. For a recognized uppercase study acronym, a publication must contain the exact label in the title, author list or excerpt to guide a new search or appear in this comparison. This can miss papers using the expanded trial name. An acronym alone does not confirm study identity.

Open **Investigation report** under the answer. **Screening flow** compares the number ranked, attempted and assessed with provisional direct matches and the numbered records retained for each screened search. **Further reading** lists possible direct matches outside the synthesis when available. Records that appear in the linked evidence or carry an alert drop out of this list. They do not add to the evidence count.

The **Study comparison** table links methods, reported results and limitations to the evidence index. A dash means no passage was selected. A model-selected limitation must contain caution wording and differ from the selected methods and result passages. This filter can miss caveats or misclassify a sentence. Check the full paper before citing. Download **HTML** to print or save as PDF, **Markdown** for editing and **Replay JSON** to verify the export offline.

The downloadable report rebuilds the guide by round, links it to the evidence index and omits papers flagged in any linked round. Use it to inspect the context behind a claim. Only the separately checked findings section reports claims that passed the citation checks. See the [screening benchmark](investigation-evaluation.md#publication-relevance-benchmark) for limits of shortlists.

### Investigate a saved result

Open a saved, non-synthetic browser analysis in its original chat. Select a point in the figure or click a labeled bar in a summary. With PubMed enabled and the composer free of attachments and other context, open **Investigate in PubMed**.

1. Review the selected measurement. Enter a fixed public topic and an initial search term. A selected GWAS rsID can fill the first field. For example, pair a public variant ID with the trait name. For protein results, specify which groups A and B represent in the optional model context. These terms go to public databases, so leave out internal names.
2. Limit the investigation to two or three PubMed queries. Check **Review every follow-up** for separate decisions. Choose **Review investigation** to create the plan without a search or model call. Check the first query, destination and scope before **Approve investigation**.
3. Solvio can pursue a new phrase from a retained abstract or title, seeking contrary findings. Each query keeps the fixed topic. The investigation can stop early. Only the reviewed terms and derived search terms go to the search service. Model calls can use your question and study context. For synthesis the model also receives the analysis title, selected label and selected values. It receives neither the original table nor the remaining chart points through this link.
4. Use the result link to revisit the observation. For rsIDs, numbered links identify exact mentions in retained titles or excerpts. Read the passages and citation checks. Related entities, different traits, unmatched alleles and overlapping cohorts can make apparent replication misleading. The upload is researcher-supplied context. An investigation report records the source chat result ID and saved selection index in its methods. Add the analysis separately to include the saved summary or plot.

For a selected rsID, check **Build a genomic evidence report** before reviewing the investigation. Leave the fixed topic at that rsID. Solvio checks the position against the installed human reference for the saved build. It displays overlapping genes and up to 40 pathway memberships in stable ID order for review. Custom annotations from your original browser session are outside this lookup. Approving lets the synthesis model use overlapping symbols and up to eight pathway names alongside the observation. By default this step adds no external lookups.

**Check the position in Ensembl** is optional. Review the destinations before approval. At the end of the PubMed searches, Solvio sends the rsID once to the [GRCh37](https://grch37.rest.ensembl.org/documentation/info/variation_id) or [GRCh38](https://rest.ensembl.org/documentation/info/variation_id) variation endpoint. The server compares the response with the saved chromosome, one-based position and any allele labels locally. An unavailable lookup, merged ID, non-unique mapping, unsupported variant or conflict withholds positional interpretation and further database searches. Papers can still discuss the identifier. A matching position alone cannot resolve missing, multiallelic or palindromic allele coding. No effects are changed.

**Investigate unresolved gene function** lets you authorize NCBI Gene and UniProt individually. Each needs its lab service enabled. The plan shows the gene symbol from the installed map and the actual queries. Solvio checks for a single eligible overlapping symbol and looks for an unflagged PubMed excerpt naming the rsID, gene and one displayed pathway together. If that text link is missing and the reference check passes, it searches the approved sources for the symbol. NCBI can receive one human gene query and a second request for the returned IDs. UniProt can receive one reviewed human protein query. These requests are in addition to the PubMed search limit. Approval covers these fixed lookups even when later PubMed queries need review.

The chat and report distinguish function summaries from published evidence. Each summary requires a unique primary symbol match among retained records. Solvio cross-checks explicit PubMed IDs in the UniProt function excerpt against unflagged initial-round abstracts and marks which also mention the variant. The check fetches no additional papers. Function summaries stay out of synthesis prompts. A match is a lead for review. Neither co-mention nor function establishes a mechanism.

After the approved searches finish, the chat links exact mentions in retained PubMed excerpts. Open **Genomic evidence report** to see the selected measurement, coverage, checked findings and passages across the investigation. Later rounds contribute to the same report. The report distinguishes variant mentions, symbols, and literal pathway names or IDs. A pathway can appear in the installed map while having no direct mention in the retrieved text. When no external check ran, verify the rsID and coordinates separately. Membership alone cannot demonstrate a mechanism.

The optional genomic section includes the selected values even without adding a figure. Review these before sharing HTML, Markdown or replay JSON. The replay freezes the selected result, memberships, installed reference fingerprints and any approved database results so rebuilding uses no live lookups.

Open **Compare passages with the saved result** when exact matches are available. Checks run locally on the Solvio server against retained text. They add no model calls. A title-only match, publication alert or incomplete passage needs manual review. For gene expression and protein results, Solvio can match a literal symbol or accession. Verify assay identity, units, contrasts and aliases yourself.

For an rsID, Solvio compares the side of the null (1 for an odds ratio, 0 for beta) only for one explicit single-base contrast such as **A vs C** and one matching measure in an unambiguous sentence. It skips reversed or strand-ambiguous pairs and makes no automatic flips. Check coding, genome build, phenotype, sampling, uncertainty and cohort independence. Equal directions cannot demonstrate replication. Opposite directions alone cannot demonstrate conflict.

During citation review, a proposed supporting or conflicting passage can be marked unclear if it lacks the selected identifier or attributes a statistic across variants or sentences. A paper cannot independently validate the uploaded observation. Check the proposed quotations, including claims the reviewer did not reach.

This shortcut uses one saved result per investigation and excludes synthetic examples and linked pipeline records. A new investigation needs its own selection. An ordinary continuation retains search history without reattaching the observation.

### Compare biological hypotheses

1. Plot [public GWAS results](research.md#explore-variant-associations), select an rsID and save the chart to chat. Open **Investigate in PubMed** under the saved result.
2. Choose **Compare biological hypotheses** and enter the full trait as the initial search term. For the [regional example](investigation-evaluation.md#public-regional-gwas-check), pair rs7574865 with “systemic lupus erythematosus”. Using “lupus” alone can match several different phenotypes.
3. Review the selected services, exact queries, model and search limit. The option includes Ensembl and selects UniProt when available. You can deselect UniProt or add NCBI Gene before review. The agent looks for phrases in newly retrieved papers that can discriminate between explanations while keeping the rsID fixed.
4. After approval, the Ensembl position check requests phenotype fields for the same rsID. The trait is compared locally to the returned labels. A failed reference check withholds the downstream analysis. When exactly one eligible gene overlaps, Solvio uses the installed tissue reference and the approved gene lookups even if a paper mentions the pathway. The one UniProt lookup requests reviewed human records by exact symbol, including interaction fields. Database text stays out of the model prompts.
5. Expand the trait records, all tissues or protein partners. Select a hypothesis to see what would distinguish it from alternatives. Up to two unflagged abstract passages per hypothesis show literal sentence matches, preferring excerpts containing the trait phrase. They can describe a different endpoint, several variants or a negative finding. Read the linked papers before interpreting the results.

| Grade | Interpretation |
| --- | --- |
| Catalog record | A GWAS Catalog record for this rsID has an exact normalized trait label. Verify the reported comparison, effect allele, study design and participant overlap. |
| Related label | The words occur in a longer or reordered label. Synonyms are not resolved. |
| Context only | Tissue abundance or a reported interaction may suggest a question. Neither measures this variant's effect. |
| Unresolved | A source failed or no eligible evidence was found in the bounded sample. |
| Withheld or not requested | A prerequisite failed or a service was outside the approved scope. |

The [GWAS Catalog](https://www.ebi.ac.uk/gwas/) section retains up to 12 single-variant records with a PMID and valid reported p-value, prioritizing exact and then partial labels. The grade excludes alerts known from the retrieved papers. An rsID appearing in an abstract is a text match only. These grades describe source coverage and are separate from citation checks. They do not establish replication, causation or clinical validity.

The [Human Protein Atlas](https://v26.proteinatlas.org/humanproteome/tissue/data#consensus_tissues_rna) profile shows consensus RNA from HPA and GTEx across 51 tissues. Values use normalized transcripts per million (nTPM). The highest value need not identify the disease-relevant tissue. This is a bulk expression reference, without genotype-specific or patient measurements. [UniProt](https://www.uniprot.org/) partners require an explicit same-organism record for the selected protein. Up to 12 partners are shown, ordered by reported experiment count and then symbol. Counts cannot establish direct binding, tissue relevance or variant-dependent changes.

The genomic report freezes the initial investigation's grades, database evidence, alternatives and tissue values. Later literature rounds do not refresh these checks. The report shows the five highest tissue values and the replay JSON retains the full profile.

### Follow evidence

In the main chat, try **“Investigate whether studies agree on changes in walking distance after pulmonary rehabilitation for COPD. Could different follow-up periods explain the findings?”**

1. Ask how consistent the evidence is or request a synthesis of published studies in chat. For an unconstrained topic comparison, Solvio proposes up to three PubMed searches and looks for counterevidence. To adjust this, open **Search limits**. You can also use **/investigate** and turn on **Follow evidence**. Select **Pursue open questions** or **Check conflicting findings**. Choose two or three searches in total. The first always goes to PubMed. Optionally allow PubMed Central, ClinicalTrials.gov, NIH RePORTER or GEO for follow-ups. Each selection permits a destination, without guaranteeing it will be searched. With screening, the respective maximums are 24 and 32 model calls, plus one for a whole-answer check and up to three for a revision when the plan includes them.
2. Turn on **Review each query** to see every proposed search before it runs. Lab review rules can require this. Otherwise, approving the first query authorizes automatic follow-ups within the displayed limits. Check the fixed topic and all permitted destinations carefully.
3. Solvio combines the first query’s fixed topic with a short phrase found in a newly retrieved record’s title or excerpt. **View term source** opens that record. For example, a paper that mentions “6-minute walk test” might lead to a ClinicalTrials.gov search for trials that planned to use that measure. Check published findings separately. Grant aims and dataset descriptions cannot establish an effect. The model can stop or ask for clarification. Missing, duplicate or flagged records alone cannot trigger another query. Failed attempts still count toward the limit.
4. Inspect **Search history**, the cited sources and the decision log. A model suggestion to compare papers is a lead. **Compare reported changes** shows up to three pairs of passages when simple, explicit change statements name the same outcome and give opposite directions. Solvio checks timing, units and possible overlap. Complex results may be missed. Different populations, methods, scales or reference groups can explain apparently opposing findings. Missing comparisons do not imply agreement.
5. Look for risk, hazard or odds ratios on opposite sides of one for a recognized endpoint. Check both passages. Compare the exposure, reference groups, study designs, follow-up and confidence intervals. Different measures are labeled separately. A direction change alone cannot establish disagreement. Cross-round reports can show a paper with a correction notice for manual comparison. Verify the correction first. The alert still blocks automatic promotion to a finding.
6. Download the Markdown transcript to keep the search limits, query history, motivating records and comparison passages. Use the full papers to resolve any remaining uncertainty.

API clients add `"discovery": {"priority": "conflicts", "limit": 3, "review": false, "databases": ["ClinicalTrials.gov"]}` to an Auto investigation request. Omit `databases` for PubMed alone. The other priority is `"gaps"`. Omit `discovery` for a fixed plan. Read the effective settings in `plan.discovery`. Each manual approval requires the latest `plan.reviewId`. A canceled follow-up keeps the records already retrieved.

### Continue a research plan

Open **Research activity**, check **Research plans** and select a completed Auto investigation to return to its chat. Clear the composer and choose **Continue plan** or **Refine question and plan again** if Solvio requested clarification. Edit the question, check the databases and search limit, then review and approve the new round. For example, narrow a walking-distance question to longer follow-up. **Previous round** returns to the earlier evidence. Turn off **Follow evidence** to start fresh.

Each round has its own sources, citation numbers, spending checks and approval. Solvio carries forward up to 12 completed public searches for planning and tracks up to 72 record identifiers to flag repeats. Successful searches, including those with zero matches, cannot be repeated with the same terms in the same database. If PubMed timed out, was unavailable or rate limited a query without returning a count or records, a later round can propose that query again for fresh approval. An automatic follow-up cannot repeat it. Previously seen records can appear in the answer but cannot drive another lookup. Different wording can still retrieve overlapping evidence. Prior answers and private notes stay out of the new plan. The chat answer covers the current round. For the whole branch, open the [investigation report](#investigation-report).

Before approval, **Compare with earlier results** lists up to two public PubMed papers cited and selected for results in the preceding round. When available, one slot goes to a newly retrieved paper and one to a previously used comparator. A paper can return in a third round only if the preceding round cited it and selected results again. Approval allows the model to use the listed saved excerpts during synthesis. For papers with publication alerts, Solvio can provide up to two titles to identify the comparison. It withholds the saved findings from those papers. Check the original notice before interpreting a discrepancy.

A new search must return records first. Solvio keeps new records in place, skips duplicate and excluded papers, and reserves up to two additional places for approved earlier excerpts even when the fresh searches fill every slot. Reused excerpts receive current citation numbers. The log identifies these separately from fresh lookups. Their publication status has not been refreshed. Reuse alone cannot trigger a further lookup. When a new PubMed search retrieves an approved earlier paper again, the comparison uses the current abstract. It can support the earlier trial even if it does not name the newer one. Solvio checks the PubMed identifier, conflicting DOIs, exclusions and publication alerts before treating it as a returning comparator.

API clients include `planFrom` with the completed Auto turn ID plus `thread`, `discovery` and the current Auto request settings. The chat, project and search policy must still match. A changed policy requires a new investigation.

### Investigation report

After an **Auto** investigation finishes, choose **Investigation report** beneath the answer in the main chat. To combine rounds, use **Continue plan**, refine the question and approve the next round. Open the report under that new answer. Solvio follows the links back to the original question. It leaves separate branches and unrelated turns out. Opening a report makes no new database searches or model calls.

For example, start with “Investigate walking distance after pulmonary rehabilitation for COPD.” Allow ClinicalTrials.gov under **Follow evidence**. Continue with “Which studies report six-month follow-up?” Check the report for differences in follow-up and whether the retrieved publications mention any retained trial identifiers.

- **Evidence synthesis** groups the original statements by evidence type. A statement needs provisional support from all its citations across the saved checks. Select **Passages** to see the quotations. Follow **E1**, **E2** and other record links to the evidence index, which maps each appearance back to its round and original citation number.
- **Results within statements awaiting review** shows exact result sentences selected by both extraction and citation review. A linked alert, exclusion or unavailable match on a later review prevents recovery in the report.
- **Differences and possible overlap** highlights up to ten pairs. Solvio looks for simple opposing changes and selected risk, odds and hazard ratios on the same named endpoint. When it can match a single adjacent 95% interval to each estimate of the same measure, it checks whether the intervals include 1. Estimates can point the same way while only one interval includes 1. This comparison cannot establish a difference between studies. Inspect comparator order, timing, populations and possible shared participants. A trial identifier in a paper is a lead to verify.
- **Needs review** keeps uncertain, disputed, flagged and unchecked statements separate. Inspect the open questions, search failures and skipped evidence. Reports are limited to the saved sample. They cannot establish comprehensive coverage, independence of cohorts or a pooled estimate.
- **Methods and search history** records queries, providers, model settings, available dates and stop reasons. Changes to saved reviews can change the report. Solvio checks access and compares the preview with the current version before downloading.

#### Plan analysis with my data

Under a completed **Auto** answer, choose **Plan analysis with my data**. This starts a calculation in the chat and keeps its link to that investigation round. The same action is available under **Analyses from this chat** in the report.

1. Drop a CSV, TSV or Excel table with a header, or choose **Try walking distance**. The example contains 12 synthetic participants measured at baseline and week 8.
2. Choose **Single analysis** or **Workflow · 2–4 steps**. For your own table, edit the investigation question to describe the calculations you want. For browser planning, write one step per line. Choose from numeric summaries, category counts, group comparisons, baseline measurements by follow-up availability and scatter plots with correlations.
3. Review the column list. Solvio omits empty fields and likely identifiers by header. Check for others, clear labels to omit columns and check the question. **Plan in browser** uses local matching. **Ask model to plan** sends the displayed analysis question and selected column IDs, labels and types to the chosen model. The request excludes data rows, the filename, prior answers and publication excerpts.
4. Select each step and check its method, original columns, visit timing and units. All steps share one missing-value rule and use the original table independently. Confirm the plan and run it in your browser. Editing settings clears confirmation.
5. Inspect the results and any suggested checks. Select the step whose chart you want to keep. **Save summary only** retains all step summaries with original labels, observed row counts and any diagnostic notes. Saving the chart also retains the selected correlation or follow-up plot within the chart size limits. For your own table, choose **Save chart and settings**. Review the settings and disclosure before saving. Closing without saving discards the calculation.
6. Choose **Include summary in original investigation report** on the saved result. Switch to **Summary and figure** if appropriate. You can also select the result from a later round’s report in the same chat.

**Try the walking-distance workflow.** Choose **Workflow · 2–4 steps**, then **Plan in browser**. Check the week 8 summary and baseline correlation, confirm and choose **Run 2 steps**. Both use the same ten rows. Open **Review next checks**, choose the comparison of baseline by week 8 availability and run step 3. This includes all 12 baseline distances, split into ten participants with follow-up and two without. Ten rows contribute to all three steps.

Solvio compares which rows contributed observations, even when counts match. Row overlap cannot identify repeated participants. A correlation cannot tell you whether walking distance improved. Use a paired or longitudinal workflow for changes within participants. A missing observation alone cannot explain why a visit was missed.

**Review next checks** appears when the results suggest an eligible check and fewer than four steps have run. You can start with a single calculation. To ask for help, choose **Ask model to choose** and review **Preview model input**. Only **Send for suggestion** sends the follow-up question, counts, missing-value rule and selected options with the reviewed labels. Omitted columns stay excluded. You decide whether to run the extra calculation. It uses the original rows in your browser and leaves completed steps intact.

API clients can send `investigationRef` with the original Auto turn ID when saving a new chart in model-only chat. The server checks the chat, project of origin and approved, completed round. When the round belongs to the exported branch, the report records its number. Selecting results for export is always explicit.

#### Include analyses from this chat

Open **Analyses from this chat** in the report. For example, after investigating walking distance, check how many participants in a public example table have a measurement at each follow-up visit.

1. Choose **Analyze data in chat** to start a calculation in the same thread. To practice without a file, select **Example datasets → Try cohort review**, check the settings and choose **Run cohort review**. The example uses synthetic data. Review the result and choose **Save chart to chat**.
2. Choose **Include summary in latest investigation report** beneath the saved result. To work with a different investigation branch, open the report under that round and select the result there.
3. Choose up to four saved results from the same chat and project of origin. **Summary only** includes the saved text, labels and estimates. If a full figure was saved, **Summary and figure** also embeds a static plot or table in HTML. Choose **Leave out** to remove a result. Closing the report clears these choices.
4. When available, use **Compare with a published finding** to put a statement and its **Passages** link beside the analysis. Only publication findings with provisional support across the saved checks are offered. If a review changes, check the selection again. Compare populations, endpoints, time windows and units yourself. A selected comparison is neither a test of agreement nor evidence of replication.

The report builder makes no model call and sends no measurements to public search. Check labels, small groups and outliers before exporting. The replay file includes available calculation settings and fingerprints. Selecting a figure also includes its saved data, which can contain individual coordinate pairs, gene statistics or small risk sets. The report builder does not attach the original table. Linked pipeline results and recovered project artifacts stay outside this selector.

#### Export and replay

Download **HTML** to read offline or print to PDF, **Markdown** to edit, and **Replay JSON** to reproduce the Markdown. The replay file contains the linked questions, model answers, retained excerpts, searches and checks. Handle it under your organization's data and publication policies.

From the same Solvio checkout with dependencies installed, run the following command with your downloaded filename. Choose a new path for the output file.

```sh
uv run --locked --offline manage.py replay_investigation solvio-investigation-XXXXXXXX.json --output reproduced.md
```

The command rebuilds the report from saved inputs and checks its SHA-256 digest. It makes no external requests and does not repeat model inference. Keep the original files to compare against. The checksum detects changes to the snapshot or rendering, and does not authenticate the author or validate scientific conclusions.

Evidence-only snapshots use version 1. Version 2 includes selected results. Markdown retains summaries and numerical details. During replay, Solvio recomputes correlations from complete pairs and survival medians from risk sets, and recounts displayed genes at the saved thresholds when those figures are included. Other charts use saved estimates. To repeat a supported calculation against the original file, choose **Reproduce analysis** on the chat result.

API clients can request `GET /api/runs/<turn-id>/report` for a completed approved Auto round. The response contains `markdown`, `counts` and `replay`. Repeat `analysis=<result-id>` for each selected result and add `figure=<result-id>` for each full figure. With analyses selected, the response also lists eligible `findings`. Use `compare=<result-id>.<finding-id>` to link one finding per result. Add `replay=1` to download the replay object directly. Save the response bytes unchanged to preserve numeric precision and the digest.

### Study review

Choose **Investigation → Study review** to search and compare published studies in one chat. Try “How do oncology studies define the denominator for fatigue at follow-up, and what changes do they report?” Use a public question without attachments. The model proposes two or three PubMed searches. Inspect the terms, destinations and possible retries before approving them.

1. **Search.** Solvio saves results and merges overlapping records under their original citation numbers. By default it takes one eligible abstract per search in turn, up to five distinct records. Records with publication alerts or outside the range of 1–100 passages are skipped. Open **Outside the sample** to see exclusions. This small sample follows retrieval order and does not establish study quality or comprehensive coverage.
2. **Extract.** A single model call selects one passage or none per field. The general template has six fields. The [outcomes template](#compare-outcomes-and-follow-up) has eight. Solvio checks passage references against their own records and saves the table before requesting a comparison. Choose **Sample size**, **Outcomes** or another field, then open the paper title to check context. A missing selection means no passage was chosen. It cannot establish that a result was absent.
3. **Compare.** The selected model receives the question, search context, proposed fields and full saved excerpts of sampled abstracts with selections. This lets it check denominators in adjacent sentences. Check for different populations, time windows or definitions before interpreting a discrepancy.
4. **Review.** Up to eight claim and citation pairs are checked against their original excerpts. A citation outside the sample cannot receive support. Solvio flags some [quantitative mismatches](#check-quantitative-claims) between the claim and the supporting quote. Treat every verdict as provisional.

Planning runs before approval. Approval covers public searches and up to three further calls for extraction, comparison and review. Lab model policy and spending limits apply at each call. The queue releases its slot between stages. When no passages are selected, Solvio skips synthesis and review. A malformed extraction stops the workflow with its searches saved. If synthesis or review fails, reopen the chat to inspect completed work. An interrupted reviewer discards partial verdicts and leaves citations marked for manual review.

**CSV** includes the proposed passages, record numbers, source links and reasons for skipping records. The Markdown transcript includes the table, queries and citation checks. The original results stay in the chat. [Save the selections to a project](#save-and-review-evidence) for collaborative review.

API clients send `"mode": "investigation"` and `"studyReview": true` without `adaptive`, `traceTrial` or attachments. Use the same approval endpoint as Compare searches. After retrieval, `plan.resumeAt` advances through `extraction`, `synthesis` and `review`. The versioned `plan.studyTable` contains rows with one-based source numbers, per-field passage numbers and the referenced quotes, plus skipped records.

### Compare study results

In **Investigation → Study review**, try “Which studies report changes in patient-reported fatigue at week 8? Compare scoring direction, treatment timing and who contributed paired scores.” Choose **Outcomes & follow-up** for instrument and denominator passages. Both study templates support **Cross-study checks** with at least two sampled abstracts.

1. Open **Cross-study checks** and choose a **Study pair**. Solvio compares every pair in the sample. Five papers give ten pairs and a combined synthesis of 15 papers gives 105 pairs. The panel opens automatically for **Opposite directions** or **Possible overlap**. Check both quotations and select **Open excerpt** to read their context.
2. Open **Compare populations and methods**. For example, two fictional cohorts report a fall and a rise in mean fatigue at week 8. Did both count weeks from treatment start? Does a higher score mean worse fatigue in both? Did they analyze similar patients? A week 24 result belongs in a separate comparison.
3. Choose **Pairs CSV** for one row per pair with IDs, links, passage numbers, quotations and reasons for review. The Markdown transcript includes pair checks alongside each record's selections. These checks stay with the original chat. Project evidence corrections are separate.

The local rules look for a single explicit increase or decrease in a short English result sentence. **Opposite directions** requires matching outcome wording, matching unit labels when present and the same explicit day, week or month. **Check comparability** covers differences in timing, units or missing context. A shared identifier, registration or identical abstract prompts an overlap check. Complex results, null findings and missing selections may require manual review. Different wording can refer to the same endpoint.

**Possible overlap** names the matching evidence. Solvio checks record identifiers, DOIs, matching abstract excerpts (ignoring case and whitespace differences) and mentions of the same NCT or ISRCTN identifier in the title or excerpt. Before project synthesis, the preview checks eligible papers for shared trial mentions and matching excerpts. Expand a signal to read the saved text and see how many papers in the group are selected.

A registration may be cited in passing. Reports on one trial can analyze distinct subgroups. Two different trials mentioned by one paper stay separate. Inspect recruitment sites, enrollment dates and participant characteristics in the full articles before counting populations. Solvio neither merges different PMIDs nor excludes a paper based on these signals. An unflagged pair may still share participants.

These signals do not establish a contradiction, agreement, comparable effect sizes or independent cohorts. Read the full studies and check uncertainty. Solvio rechecks the stored comparisons against the selected passages before synthesis and project import. The synthesis model receives review prompts for possible conflicts, overlap and comparability within its existing call.

### Prepare a research synthesis

In a completed **Investigation → Study review**, choose **Synthesis report** above the study fields. Solvio verifies the saved selections against their excerpts and builds a report from the original question, answer and evidence. Opening or downloading it makes no model call or public search.

1. Follow the numbered links under **Findings** to the selected passages. Compare any opposing results and check the populations, measurement scales, analysis counts and visit timing. An em dash under **Opposing pairs** means pair checks were unavailable.
2. Review **Open questions** and **Citation assessments**. The original assessment and completed rechecks stay separate. Read warnings about failed searches and missing citations. A matched quotation can still support a different interpretation.
3. Check **Search coverage and selection** for search terms, dates, screening decisions and skipped records. Free-text screening notes, unrelated chat turns and later edits in a project evidence table stay out of the report. Use the project's **Printable brief** for collaborative corrections and adjudication.
4. Optionally choose **Add researcher assessment** and explain your decision. For example, “Compare the week 8 cohorts separately until the teams confirm when follow-up began.” This note stays in the preview and downloaded file. Closing the preview clears it.
5. Choose **Download HTML**. Solvio checks access again. If a new review has arrived, inspect the refreshed preview and download again. Open the standalone file in a browser and print it or save as PDF.

The report includes the question, model response, citation assessments, source details and queries. Check these before sharing. A downloaded copy remains available after access to a project ends. The footer identifies the run, review versions and SHA-256 digest of the report data, excluding the optional assessment. This digest helps compare snapshots and does not authenticate the file.

### Save and review evidence

After extracting studies, sign in as the author and open the **Study review** in the same workspace. Choose **Save to project**, select a project you can edit, then choose **Save and review evidence**. Create a project first if you need one. This step makes no model call.

Everyone with project access can read the selected publications, excerpts, model details and original passage choices. Your question, answer, screening notes and skipped papers stay in the chat. Saving the same selections again preserves the project’s corrections. If a paper already has a different excerpt, template or selection, the import stops before writing any papers. Use a separate project to retain both comparisons.

Check **Analyzed** against **Enrolled**. For example, a study might enroll 120 participants and analyze just 96 paired observations. Select the passage supporting the analysis count and add a reviewer note about the missing pairs. **Save review** updates the project copy. Reopen the [evidence table](research.md#build-an-evidence-table) from the project library to continue.

Choose **Printable brief** for a standalone HTML file with source details, review status, passages and notes. Open it locally to print or save as PDF. A brief can span several pages. Check unreviewed fields and conflicts before sharing. The **CSV** in the project table includes the latest corrections.

### Compare outcomes and follow-up

Open **Prompt library → Outcomes & follow-up** to start a draft about patient-reported fatigue in oncology. This shortcut enables screening. Edit the question and send when ready. For your own question, choose **Investigation → Study review**, then select **Outcomes & follow-up** under **Extraction template**. You can use either screening or automatic sampling.

Check the fields on the search approval screen. After extraction, select a field to compare the proposed passages across records. A count of **1/2** means only one of two abstracts has a selected passage for that field. The count describes evidence coverage. It says nothing about the size of the effect or how many participants completed follow-up.

| Fields | What to check |
| --- | --- |
| Population, Instrument, Assessment window | Do the studies describe comparable groups, scales and time points? |
| Enrolled, Analyzed | A study can enroll 120 people and analyze just 96 paired observations. For survey completion the denominator may instead be everyone eligible at that visit. Check the exact outcome and unit of analysis. |
| Missing data | Look for an explicit method such as a complete-case analysis. Mentioning loss to follow-up alone cannot establish how the authors handled it. |
| Planned endpoint, Observed result | A protocol can describe an endpoint without any results. Check the original record before interpreting an outcome or assuming it was prespecified. |

Open a study title to read the excerpt. Solvio checks passage references and filters some unsuitable count passages, such as a percentage with only a visit time. It cannot establish that a number is the correct denominator. Check selections against the full paper before using them. Each field has room for one passage per abstract. Multiple arms or visits may need further review.

**Methods checks.** In Outcomes & follow-up reviews, expand this section when questions appear. Choose a question to see the relevant fields side by side. The number in brackets identifies the record and § identifies the passage within its excerpt. Choose **Open excerpt** to check the surrounding sentences. For example, if 120 participants enrolled and 96 supplied paired scores, look for eligibility criteria and reasons for missing visits before describing the difference as attrition.

Solvio applies English-language rules to the selected passages within each abstract. The rules flag some differences in participant counts or follow-up times, shared count passages, possible confusion between survey completion and a change in scores, planned endpoints and missing selections. The model receives the questions during the existing comparison call. This adds no model call. Questions can miss problems or flag legitimate differences. Always check multi-arm studies, repeated measurements, complex counts and units manually. A missing selection leaves the question open.

**CSV** and the Markdown transcript retain the template, field names, citations, missing selections and the review questions with their field and passage references. The CSV repeats each question on both relevant field rows. Saving to a project copies the original evidence selections. Questions stay with the original chat so they cannot be mistaken for a critique of later reviewer corrections. The general template is the default for study reviews. Project extractions use six fields. Saved outcome reviews keep all eight. API clients can add `"studyTemplate": "outcomes"` to a study review. This changes the extraction and comparison instructions without adding model calls.

### Screen studies

In **Investigation → Study review**, turn on **Screen studies before extraction** before sending your question. After you approve the searches, Solvio pauses with the merged records for up to 24 hours. This review covers only the records retained by these searches. It cannot establish systematic coverage.

1. Open each title to inspect its saved abstract. Optionally record your criteria, such as “Adults receiving cancer care with paired fatigue scores at baseline and week 8.”
2. Choose **Include** for up to five abstracts. Give a reason for each exclusion. For example, a paper reporting only survey completion could be excluded for **Outcome**. Use **Five-study limit** to distinguish additional relevant papers from those outside your criteria. Solvio marks publication alerts and unusable abstracts ineligible automatically.
3. Choose **Save decisions and synthesize**. Only the included abstracts go to extraction, with the original citation numbers preserved for comparison. If none qualify, **Save exclusions and stop** records the decisions without another model call. **Discard decisions and stop** keeps the papers alone. Unsubmitted edits are lost if you leave the chat.
4. Expand **Study screening** to inspect the decisions or download **Screening log CSV**. Criteria and decisions are saved in the chat and included in the Markdown export. The model does not receive your criteria or exclusion reasons. A separate Research follow-up referencing a record can reuse the full search results.

API clients add `"screenStudies": true` to the study review request. After initial approval, wait for a new `awaiting` state with `plan.screening`. Submit `decision` set to `select`, the current `reviewId`, a `criteria` string of up to 500 characters (empty is allowed), and a `choices` object mapping each eligible record number to `Include` or a reason from `plan.screening.exclusions`. Omit blocked records. For example, if only records 1 and 3 are eligible, use `"choices": {"1": "Include", "3": "Outcome"}`. Selecting studies resumes the saved investigation without repeating the searches.

### Adaptive investigation

Use **Investigation → Adaptive** when the next search depends on what the first papers report. For example, ask “How do studies of cancer survivorship measure return to work, and what follow-up periods do they use?”

1. Check the PubMed query, its destination and any fallback. Approval covers this search only. If no usable abstracts are retained, the investigation ends without another model call.
2. One extra call to the selected model assesses the available evidence. The model receives the question, initial terms, permitted tool descriptions, and up to six numbered titles with the first 1,200 characters of each retained excerpt. This step excludes the attachment, prior chat and project notes. The usual synthesis call still receives its normal chat context.
3. The model can finish, identify a question that needs clarification, or propose **one follow-up**. A clarification accompanies the partial answer. Refine your question in a new turn. A proposal names a gap and points to a motivating record. Open it, check the terms and destination, then [revise the terms](#revise-a-follow-up), approve the second search or choose **Keep papers and stop**. Stopping preserves the first search without requesting synthesis.
4. Follow-ups can refine PubMed, seek open-access excerpts through PubMed Central, or search ClinicalTrials.gov for related registrations. Only enabled tools are offered. Check that each retrieved study actually answers the question. A registry topic search may return unrelated trials. Use [Trace a trial](#trace-a-trial) for an exact identifier check.

By default the limit is one initial query, one possible zero-hit retry and one follow-up with two distinct terms. Each search attempt has its own [request limits](#public-request-limits). Solvio rejects unknown tools, duplicate PubMed queries, invalid record references and malformed decisions. A rejected or timed-out proposal leaves the initial evidence available for synthesis. If the lab budget blocks another call, the run stops with the saved evidence. The investigation counts as one lab request and can incur up to four model charges, including **Follow-up planning**.

API clients send `"mode": "investigation"` with `"adaptive": true`. Do not combine it with `traceTrial`. Each pause requires the current `plan.reviewId` alongside `decision` at the [decision endpoint](#review-a-search-plan). A proposed follow-up appears in `plan.decision` with a one-based `basis` record number. Only the last query needs fresh approval. Check `plan.checkpoint` and the actual search history before treating a proposal as executed.

### Multi-step research

In **Investigation → Adaptive**, select **Multi-step research**. Ask a focused question such as “For the SPRINT Research Group trial report on intensive versus standard blood-pressure control, compare the reported primary outcome and time frame with the current registration. Check the exact trial ID in the abstract.”

1. Review the first PubMed query. The model can suggest a new search, ask for clarification, stop or propose an exact trial lookup when ClinicalTrials.gov is enabled.
2. Check the proposed source and query. You can [edit the terms](#revise-a-follow-up) of the first topic follow-up. If that search adds records, the model can reassess the combined evidence once. It sees the question, search terms, source names, titles, publication alerts, the first 1,200 characters of each saved excerpt and eligible registration IDs from up to twelve records. The next topic search must reference a newly added record.
3. Each search requires its own approval. Only the pending query is sent. Check the highlighted trial ID and publication before approving a registry lookup. If different papers cite different registrations, Solvio can propose one specific paper with a single distinct ID and warns about the other IDs. A paper containing multiple IDs cannot supply an exact lookup. The server derives the ID from the saved PubMed abstract and retains only an exact registry match. The last proposal and exact IDs are read-only.
4. Check the search history, citations and stopping reason in chat or the Markdown export. An exact lookup ends retrieval. A failed or duplicate-only second search also ends retrieval. Solvio can still summarize retained evidence. Choosing **Keep papers and stop** ends the run without synthesis.

An exact ID confirms the registry record returned for the query. A paper may cite a different study. Check the study design, population and intervention before comparing outcomes. The registry excerpt prioritizes up to four current primary outcomes and time frames. An omitted measure may be outside the excerpt. Establishing what was originally registered requires checking the record history.

The limit is three approved searches with the usual disclosed retries. A full run can incur five model calls including search planning, two decisions, synthesis and citation review. Lab budgets and access checks apply throughout. Enable this with `"adaptive": true, "multiStep": true` in Investigation mode. The plan retains `decision`, optional `nextDecision`, and `stopReason` when retrieval concludes. Use the current `reviewId` each time. Restricted PostgreSQL installations require the [multi-step script](postgres.md#what-each-script-allows).

### Review multi-step claims

After **Investigation → Adaptive → Multi-step research** finishes, expand **Claim review** under the answer. Each statement groups its numbered citations with the assessment of each saved excerpt. Select a source to inspect the context. If some statements have possible support and others need attention, use the checkbox to focus on the latter.

| Assessment | What to check |
| --- | --- |
| Possible support | All displayed citations have a supporting assessment and a matching quote. Verify the interpretation and scope. |
| Conflicting assessments | At least one citation suggests support and another suggests a direct conflict. Check whether the populations, outcomes and visit dates are comparable. |
| Potential conflict | A cited passage appears to contradict the statement. Inspect the source before interpreting the disagreement. |
| Partial support | One or more citations suggest support, while another citation lacks support or was omitted. Check each part of the statement. |
| Needs review | The reviewer could not establish support or direct conflict, or a local check flagged the proposed quote. |
| No inline citation | Wording or a number suggests a finding without a numbered source. Find a source or qualify the claim. |
| Not checked | Check the full statement yourself. A source may be missing, require manual inspection or fall outside the review sample. |

For example, a published week 8 result and a registered week 12 visit alone cannot show that investigators switched the primary outcome. Check the protocol and registration history before making that claim.

The reviewer still receives at most eight claim–source pairs. Solvio groups the saved checks locally and looks for likely uncited statements without another model call. It does not search uncited records for opposing evidence. Sentence boundaries, numerical labels and wording can produce false alarms or missed claims. Statements longer than 600 characters and citations without statement text require manual inspection. The panel shows up to eight citations per statement and the first 32 detected statements plus any later reviewed statements. Omission counts appear in the review.

**Claim CSV** includes the whole panel, even when filtered, with a row per citation or uncited statement. Markdown transcripts include both the grouped assessments and the original citation checks. The checks remain provisional. [Rechecking citations](models.md#recheck-citations) creates a separate review against the same saved excerpts. If a review cannot be matched exactly to the answer text, Solvio shows the citation list instead.

When reviewing a quantitative claim, check that each duration belongs to the named study arm and distinguish eligible participants from those randomly assigned. Solvio flags some explicit mix-ups when the same passage identifies both values. Ambiguous wording and unlabeled comparisons can still pass these checks.

### Investigate a flagged statement

Choose **Investigate claim** under a flagged statement in **Claim review** to look for additional evidence. To review the same excerpts again, use **Recheck citations**. Both actions preserve the original answer.

1. Edit the suggested question. Include the study name or population if the statement makes sense only in context. For example, “In adults with breast cancer after radiotherapy, how did fatigue scores change from baseline to eight weeks? Compare the scales and visit windows across studies.”
2. Check the displayed model and select **Propose search**. Solvio sends the question and the selected statement, marked unverified and stripped of its old citation numbers. This investigation excludes earlier messages, attachments and project notes. Keep identifying information out of both the statement and question.
3. Review the PubMed terms, destination and fallback before approving. If the terms miss the population or outcome, decline and return to the statement to refine the question. The usual [multi-step limits](#multi-step-research) apply, with up to three separately approved searches and five model calls.
4. Follow **View original statement** to compare the two answers. The new answer has its own citation numbers. **Also retrieved in the original search** marks exact record identifiers found in both sets. Different publications can still describe the same cohort. Check the study design and participants before counting independent studies.

Solvio keeps the link and repeated citation numbers in the Markdown transcript. The original assessment stays in place for your review. The action requires the original chat and project, the same search policy and a complete statement of up to 600 characters. Finish or stop any pending search first.

### Revise a follow-up

Use **Edit terms** when the follow-up points at the right database but misses a concept. For example, change “fatigue” to “patient-reported fatigue” to focus on how a study collected outcomes.

1. Enter two different public concepts, up to 55 characters each. Omit URLs and search operators. The source, motivating paper and completed search stay fixed. **Discard edits** leaves the saved proposal alone.
2. Choose **Preview revision** to save the terms in this chat. Compare the model proposal with your revision and inspect the exact query and destination. This step makes no search or model call. Each preview replaces the previous revision and invalidates older approvals across tabs. The original deadline stays in effect.
3. Choose **Approve and search** to run only this follow-up. To go back, choose **Edit terms → Restore original → Preview revision**, then check the restored query before approving. **Keep papers and stop** ends the investigation with the first set of records.

The chat and Markdown export keep the original concepts and the latest saved terms. Lab activity records the revision event without the terms. The server checks access, source settings and budget at preview and approval.

API clients post the following shape to `/api/runs/<id>/decision` while the adaptive follow-up is awaiting review.

```json
{"decision":"revise","reviewId":"<current review ID>","terms":["oncology","patient-reported fatigue"]}
```

Reload the conversation on success. Review `plan.queries[1]` and use the new `plan.reviewId` for a separate approval. The model's initial terms remain in `plan.modelTerms`. A stale decision returns HTTP 409. Reload and review the current proposal before taking another action.

### Trace a trial

Choose **Investigation → Trace a trial** to compare reported outcomes with a registry entry. This option appears when both PubMed and ClinicalTrials.gov are enabled. Ask a focused question about a named study, such as “Which primary outcomes does this study report, and how do they compare with its registration?” Include the public study name in your question.

1. Review one proposed PubMed query and any zero-result fallback. **Approve and search** authorizes only this part. Solvio considers at most six retained abstract excerpts. Each excerpt can be truncated.
2. Solvio looks for a standalone NCT identifier with eight digits in those excerpts. It ignores IDs supplied only by the question, titles, attachments or planner. If the abstracts contain zero or several distinct IDs, Solvio summarizes the available evidence and explains why it stopped. Narrow the question to one study if needed.
3. For a single distinct ID, **Review registry lookup** shows the mentions and the proposed query. Open each excerpt and check whether it actually describes the study. **Keep papers and stop** preserves the records without a registry call or synthesis. **Look up trial** sends the ID as the only search term to ClinicalTrials.gov. Each review has its own 24-hour window.
4. The search examines up to five registry results and keeps only a record with the exact ID. If the service fails or the record is absent, Solvio reports the gap and uses the papers alone. Open the numbered records to verify the comparison and the sources for each claim. A paper can mention a different trial, and a current registration may have changed since enrollment. Verify the original protocol, registration history and full paper before interpreting discrepancies.

This is a bounded, evidence-driven follow-up. The model proposes the initial query and synthesizes the evidence. A fixed rule selects or declines one registry lookup. The workflow uses the existing planning, synthesis and citation review budgets and counts as one lab request. It does not grant a model arbitrary tool access.

For API use, send `"mode": "investigation"` with `"traceTrial": true`. On **each** pause, read the latest `plan.reviewId` and include it as `reviewId` alongside `decision` in the decision request. When `plan.registration` appears, its `citations` identify the papers that mention the ID and only the last query needs approval. Reconnect after each approval. The open-runs response includes a `reviews` map keyed by thread for pending trial decisions. A superseded review ID returns HTTP 409.

### Review registered and published outcomes

After a completed exact lookup in **Trace a trial** or **Adaptive → Multi-step research**, the chat shows **Registered and published outcomes**. A topic search or a failed lookup cannot establish this link. The comparison uses saved evidence without another model call or public request.

1. Open the publication and registry headings to inspect the source records. Check the participants, trial arms and intervention. Choose the publication and registered primary outcome when more than one is available. Solvio retains up to four primary measures and time frames and shows the total if more were listed. If a saved record has only a registry excerpt, run a fresh lookup for separate fields.
2. Review the suggested passages. Solvio looks for a single sentence naming a primary outcome or endpoint and a sentence describing timing or follow-up. These suggestions use wording alone. A sentence reporting how often the outcome occurred may lack its definition. Median survival time alone does not establish follow-up duration. The same sentence may apply to both fields. If the next sentence explicitly says “It was assessed at week 4,” Solvio can suggest it ahead of a later median follow-up statement. Check what “it” refers to and select a different passage if needed. Solvio does not establish which registered measure an abstract describes.
3. Choose **Review study match**. Select **Same study**, **Different study** or **Study match uncertain** for the selected comparison. Select the supporting abstract passages or leave them unselected. To mark a field consistent or different, you must select the same study, a saved registration field must be present and you must select a passage. Leave ambiguous evidence **Unclear**.
4. Add a private rationale and save. Use **Revise assessment** to add a revision. The chat shows the latest five revisions per paper and registered outcome. Concurrent edits require a reload. Each save updates the chat's activity date. The assessment and note are private to the chat owner and are excluded from shared chats and model calls. Markdown exports include the latest judgments and passages, omitting the private rationale. Deleting the chat removes its reviews.

If a saved abstract appears to cut off at a statistic such as `P<0.001`, rerun the search to retrieve a fresh excerpt. Saved evidence and reviews keep their text.

For example, an abstract that names week 8 and a registration that names week 12 warrant checking the visit definitions. A median follow-up duration and a planned assessment window may describe different things. A difference alone cannot establish a protocol change. Review the historical registration, protocol and full text.

API clients receive `trialComparison` on completed turns with exact matches. Post the current version, revision (zero initially), one-based paper record and endpoint numbers, study judgment, outcome and timing judgments, one-based passage numbers or null, and rationale to `/api/runs/<id>/trial-review`. The server validates the choices against the saved evidence and returns HTTP 409 for a stale version or revision. Restricted PostgreSQL installations require the [trial assessments script](postgres.md#what-each-script-allows).

## Publication timeline

Open **Publication timeline** below an answer with saved literature results. Select a year to filter the table. Select the same year again or choose **All years** to clear the filter. **Unknown** includes papers without a usable year. Use Tab and Enter or Space to operate the filters. Select a title to open the original numbered source. Filtering leaves the saved answer and citations unchanged.

The chart counts publications in the retrieved sample. It covers PubMed, PubMed Central, OpenAlex and Semantic Scholar. Registry updates, database annotations and uploaded files are excluded. Only represented years appear. Bar lengths use the largest displayed group as the scale. Search ranking and record limits make the sample unsuitable for estimating publication trends, the number of independent studies or the strength of evidence.

**Searches and exclusions** shows literature queries, dates, record limits, matches and failures. Search already removes repeated IDs and DOIs across result sets. The timeline also groups records linked by source key, PubMed ID or normalized DOI. The first numbered record supplies the displayed year. Use the additional links to inspect other versions. Records without common identifiers can still refer to the same paper.

Literature records store the provider's four-digit publication year or an explicit missing value. A year can be unknown. Follow-ups that reuse evidence show the original search dates. Opening and filtering the timeline require no new model or public search calls.

**Export CSV** checks access to the saved search again and downloads only the visible rows. The file includes the original citation number, identifiers, title, year, filter, counts and **literature queries**. Check the contents before sharing. The `search_attempts_json` column lists literature attempts in order with timestamps and retrieval caps. `matched_attempts` links each publication to those attempt numbers where the search recorded them. Blank publication years indicate missing dates. Text that could be interpreted as a spreadsheet formula receives a leading apostrophe.

### Compare publications

With two or more distinct papers, choose **Compare papers**. The table starts with records from the selected year and fills any remaining columns from the other years. Use the menu above each column to change papers or **Add third paper** to expand the comparison. Each publication can appear only once. On narrow screens, scroll sideways to see all three.

Compare authors, record types, identifiers, publication details and saved excerpts. **Found by** links a paper to numbered literature attempts under **Searches and exclusions** when the saved search includes this mapping. Select a title to open its original source. **Show full excerpts** expands long text up to the amount originally saved. Always verify the source before interpreting results. This view makes no model calls and infers no study design, outcomes or effect sizes.

**Export comparison CSV** saves the selected papers in column order, one paper per row. It includes full saved excerpts even if shortened on screen, authors, publication details and the literature queries for this run. The year filter is recorded as `all` because comparison allows selection across years. Review the file before sharing.

### Publication figures

Choose **Figure** in the timeline to preview the bars for the current filter, including unknown years when selected. **All years** restores the whole sample. The horizontal axis starts at zero and scales to the displayed counts. An outlined bar denotes a missing publication year. The figure shows the displayed sample size, the full sample size, retrieval dates and a warning about capped searches. Failed literature attempts are flagged as partial results.

Choose 85 mm or 175 mm and a teal or monochrome palette. **Enlarge** changes only the on-screen preview. Check the intended venue's dimensions and inspect labels and font substitution at print size. **Download SVG** saves editable vector shapes and text with an accessible title and description. **Alternative text** shows the same description for use in a manuscript.

The SVG embeds a JSON metadata block with original citation numbers grouped by year, the filter, retrieval caps, failure count and exclusions. It omits paper titles, queries, excerpts, account details and chat text. Keep the timeline CSV with the figure to trace those citation numbers back to the original records. Each CSV or SVG download rechecks access and the saved evidence. Changing the view leaves the chat unchanged.

## Review a search plan

Turn on **Search options → Review searches** before sending a question. The toggle starts off by default. [Lab rules](#review-first) and Investigation mode can require review automatically. The selected model receives the question and up to two previous questions to propose search terms. Auto investigation uses only the current question. This step can incur a model charge.

Solvio pauses before contacting any public search service. Review each destination, the query and the conditions for any shorter query. Approval also allows fetching records and available excerpts from the listed services. Choose **Approve and search** to resume or **Cancel search** to stop. To change a plan, cancel and edit the question. Follow-ups that reuse an existing set of numbered sources skip public retrieval and need no approval. No search and project-only questions have no public search step.

The plan belongs to the chat author. Return to the saved chat within 24 hours of the worker starting the plan. The chat accepts another question once the pending run ends. A different chat can run while this one waits. Approval rechecks access, model, search settings and budget. It resumes the same run without repeating planning or counting a second request against the lab limit. Canceling leaves the original request and planning usage on record. Lab activity records decisions with run, model route and source names, excluding questions and queries.

API clients can send `"reviewSearch": true` on a public `POST /api/chat`. The event stream closes at `awaiting`. Inspect `plan.queries` and `plan.expires`, then, for a standard search plan, POST `{"decision":"approve"}` or `{"decision":"cancel"}` to `/api/runs/<id>/decision` in the same workspace. Reload the chat and reconnect to the same event stream for a running turn. A stale decision returns 409. A budget denial leaves the plan pending. A saved plan survives a worker restart. Interrupted model calls still require manual retry because the original provider charge can be unknown.

## Public request limits

**Sources**, **Workspaces → Limits** and the review screen show which host receives the generated query, the public identifiers Solvio may send back to retrieve records, and the record and request limits for one attempt. The initial query and an optional shorter query count as separate attempts.

| Search | What the service receives per attempt |
| --- | --- |
| PubMed via Europe PMC | One query for up to 48 abstracts for ranked topics or six for standard lookups, with one repeat on transient failure |
| Scheduled PubMed watch | One query and up to ten batches of six PubMed IDs, with one transient retry per check |
| PubMed via NCBI | One query and, if records match, one request with up to 48 PubMed IDs for ranked topics or six for standard lookups. At most one of these requests can repeat on transient failure |
| PubMed inventory via NCBI | One fielded query and up to 40 batches of 50 PMIDs. Up to 43 requests including one transient retry and an interrupted request. Retrieval budget of 120 seconds, carrying forward saved elapsed time on recovery |
| Selected PubMed abstracts | One or two NCBI requests of up to five selected PMIDs each, with at most one transient retry per request |
| NIH RePORTER topic | One topic query for up to five project records |
| NIH RePORTER recipient | One recipient by exact name or checked prefix, plus active status or completed fiscal years. Up to eight requests of 500 records with subprojects excluded |
| ClinicalTrials.gov topic | One keyword query for up to five trial records and the matching registry count |
| ClinicalTrials.gov inventory | Study type, optional condition, organization role and status. Up to 15 requests for 200 studies each, with registry page tokens for continuation |
| Saved paper registration | One separately approved ClinicalTrials.gov lookup for the ID in the selected PubMed excerpt |
| Find papers | Separately approved lookups. Up to five core projects with four pages of 500 links each. Up to ten selected PubMed IDs in two NCBI batches with at most one transient retry per batch |
| PubMed Central | One query and up to two open-access article requests by PMC ID |
| [Whole papers](#read-whole-papers) | One PubMed Central ID per request, for up to six papers in an answer and 20 in a [table](#compare-papers). NCBI is asked first, with one repeat on transient failure, and then Europe PMC once. A stored paper needs no request |
| NCBI Gene and GEO | One query per source and up to one summary request per source, with up to three Gene IDs or six GEO record IDs |
| [Public datasets](#find-public-datasets) in GEO | Up to three queries and one summary request, then a few requests to NCBI’s file server for each of up to 12 studies. A stored record needs no request. Saving copies one table per kind of chip and a list of gene names |
| cBioPortal | The list of all studies about once a week, without your words. Then a few requests for the samples of each study. Saving asks for the chosen genes |
| CELLxGENE | The list of all datasets about once a week, without your words. Then the parts of each data file that describe the donors. Saving copies the whole file |
| Web search | One query to the selected provider, up to five retained snippets, no automatic visits to results |
| Other public sources | One query each, with the record cap shown in the source picker |

Search history and Markdown exports show how many requests Solvio attempted for each saved search, including failures. For example, a direct PubMed search with no hits followed by a successful fallback shows one request for the first attempt and two for the second. These counts exclude model calls and any attempts interrupted before the worker saved its result. The daily lab limit still counts the whole question once.

The API exposes `destination`, `identifiers`, `limit` and `requestLimit` on catalog entries and proposed queries. PubMed discloses `transientRetries` within the request limit. Search history entries include `destination`, `requests`, `elapsedMs` and, when used, `retries`. Configured service credentials and NCBI contact details are separate from the research data shown here. Keep them out of access logs.

**Before an update.** Finish pending searches, then update the web service and workers together. The policy fingerprint includes endpoint templates, tool definitions, versions, timeouts and retrieval limits. Resubmit any unfinished search created under a different fingerprint. Completed chats remain readable.

## Tool registry

Solvio has 14 read-only search tools and 14 planning tools. The planning tools cover chat routing, table analyses, statistical methods, repeated measurements, AnnData, Python drafts, line fits, public datasets and [research skill suggestions](research.md#choose-a-research-skill). The [registry](../solvio/tool_registry.py) describes their inputs, outputs, transfer rules and limits. These tools use fixed application code. A model cannot add a destination, change a permission or execute a draft. The optional fixed-script visit runner has its own approval flow outside this registry.

In **Sources**, look for the first-term label when only the first search concept is used. Review screens show the destination, record and request limits, timeout, tool ID and version. Search history and Markdown exports retain the version that ran. A version change invalidates an outstanding approval. The tool version refers to Solvio's adapter. External records can still change over time.

### Installation checks

Run these offline commands from the checkout to list the deployment's configured tools and inspect their JSON schemas. Lab permissions can narrow this list. The planning tools for table calculations, [line fits](chat-analysis.md#fit-a-line-in-the-browser), Python drafts, public datasets and skill suggestions require separate user review and an allowed model route. The [dataset planner](public-datasets.md#ask-for-a-table-in-chat) also needs at least one approved public table.

```sh
uv run manage.py inspect_tools
uv run manage.py inspect_tools --schemas
```

An administrator can explicitly check one enabled search service. For example, the following command sends the term `example` with the normal PubMed filters to the configured abstract provider. Its usual credentials, contact settings, request limits and any identifier follow-ups apply. No model call, chat, project or dataset is involved.

```sh
uv run manage.py inspect_tools --live search_pubmed
```

A successful check means the service returned a usable response, including a valid zero-hit response. This does not measure evidence quality. A failed check returns a nonzero exit code. The command never switches providers. It accepts no custom URL or query.

The latest status, timestamp, elapsed milliseconds and last successful check are stored per route and version under `.solvio/health-*.json`. After refreshing, **Sources** shows dated results for permitted services on the same installation. Checks are optional and advisory. Solvio does not schedule them, record user searches as probes or change access based on their outcome. Check the date before relying on a result.

### Adding a search tool

1. Assign a stable ID, name, version, term handling, timeout and maximum record count in [sources.py](../solvio/sources.py). Document the provider terms, data license, permitted use, attribution and credential requirements. Keep those requirements separate from the application license.
2. Define the fixed route and allowed follow-ups in [search_http.py](../solvio/search_http.py). Declare the service in [search_policy.py](../solvio/search_policy.py). Never accept model-supplied URLs or headers. Show exactly what will leave the workspace.
3. Validate inputs and normalize records to the registry schema. Test the identifier format, attribution, size limits, redirects, invalid payloads, empty results, rate limits, denial and cancellation. Add synthetic responses to [the adapter fixtures](../tests/test_search_http.py) and [registry tests](../tests/test_tool_registry.py). A default test run must work offline.
4. Compare the source picker, approved query, actual requests and exported trace. Bump the tool version when behavior or schemas change. Update web and worker processes together.

## Recover an interrupted search

The chat shows which source lookups have finished. If a worker disappears during public retrieval, Solvio can resume the same run once. Leave it open or return to the chat later. The worker checks for abandoned jobs about every 15 seconds. A search becomes eligible four minutes after the worker claimed it and stays eligible until 24 hours after that claim.

Solvio keeps each finished source response, including empty results and service errors. A lookup interrupted before its result was saved can send the same public query again, including any fallback. The replacement worker rechecks access, model settings and sources before retrieval and verifies previously approved queries. The original planning call and daily request count carry over. The answer still requires an available model budget.

The chat and Markdown transcript name the sources reused after recovery. Search history retains the original retrieval times. Solvio combines responses in plan order before assigning citation numbers. A finished lookup can still have zero usable records.

**Stop** cancels the run. A second interruption, an expired recovery window or an interrupted model call requires a manual retry. Recovery covers worker loss during retrieval. It is separate from the bounded PubMed retry within a running search.

## Configure retrieval

**Choose the abstract provider.** PubMed abstract queries go to NCBI by default. To send them to Europe PMC, set `SOLVIO_PUBMED_PROVIDER=europe_pmc` in both web and worker environments. Check deployment allowlists and lab permissions. A lab pinned to the other provider must approve the new route before using it. Deep research can still send terms and article IDs to Europe PMC for open-access excerpts, and [whole papers](#read-whole-papers) come from Europe PMC if NCBI can’t send them. To permit only NCBI and ClinicalTrials.gov, use this example.

```dotenv
SOLVIO_PUBMED_PROVIDER=ncbi
SOLVIO_SEARCH_SERVICES=ncbi,clinical_trials
SOLVIO_NCBI_EMAIL=research-it@example.org
```

Replace the contact with a monitored operator email. It goes to NCBI with the tool name `solvio` and stays out of the user interface, prompts and search history. Review [NCBI's usage policies](https://www.ncbi.nlm.nih.gov/home/about/policies/) before deployment. Avoid logging outbound query strings.

Drain queued work and restart every web and worker process together. Refresh open tabs. Check **Sources** and **Data privacy**. Public search jobs carry the server's search configuration fingerprint. Workers reject a changed fingerprint before calling the model. Saved results and their original search dates remain available, including when a follow-up reuses a numbered source.

### Papers per question

Solvio reads up to six [whole papers](#read-whole-papers) for a question. Set `SOLVIO_PAPERS_PER_QUESTION` to a number from 0 to 12 in both web and worker environments to change this. With `0`, answers use abstracts only. Each paper is one more model call, usually of about 20,000 tokens and up to 70,000 for a long paper. Up to three run at a time. A model with a small context window reads a paper in part, or uses the abstract. The number also applies to each literature step of a [research task](generated-analysis.md#values-from-papers).

A [comparison](#compare-papers) reads up to 20 papers. Set `SOLVIO_PAPERS_PER_COMPARISON` to a number from 2 to 30 to change this, or to `0` to turn comparisons off. A comparison counts as one question in the queue, and hands its slot to others after each four minutes at most.

### Studies per question

Solvio reads the sample descriptions of up to 12 [public studies](#find-public-datasets) for a question, from all collections together. Set `SOLVIO_DATASETS_PER_QUESTION` to a number from 0 to 20 in both web and worker environments to change this. With `0`, answers list studies by title only.

A file that is copied to Files can have up to 2 GiB. Many single-cell datasets are larger, so raise this if your researchers use them. Set `SOLVIO_DATASET_MAX_GIB` to a number from 0 to 100 to change this. With `0`, nobody can save a public study. The worker needs about three times the size of a study as free disk space while it copies, and a little more than its size for a single-cell dataset. Checking a table needs little memory and is stopped at 3 GB. Studies are copied one at a time, and each person can have 10 waiting.

### Allowed services

Omitting `SOLVIO_SEARCH_SERVICES` enables the supported databases and the selected web provider. An empty value disables all public searches. Use a comma-separated list to enable specific services. Unknown entries prevent startup. Only the selected PubMed provider can supply abstracts. If it is excluded, Literature and automatic research are unavailable. Researchers can still explicitly choose enabled tools in Auto and Deep research. With no tools enabled, use No search or project context.

| Service | Enabled sources |
| --- | --- |
| `ncbi` | NCBI Gene and GEO with its [public datasets](#find-public-datasets), PubMed when selected, and whole open papers with it |
| `cbioportal` | Studies of tumors in cBioPortal |
| `cellxgene` | Single-cell datasets in CELLxGENE |
| `europe_pmc` | Open-access PubMed Central excerpts, whole open papers and PubMed when selected |
| `clinical_trials` | ClinicalTrials.gov |
| `nih_reporter` | NIH RePORTER projects and awards |
| `openalex` | OpenAlex |
| `semantic_scholar` | Semantic Scholar |
| `uniprot` | UniProt |
| `ensembl` | Ensembl |
| `reactome` | Reactome |
| `open_targets` | Open Targets |
| `chembl` | ChEMBL |
| `duckduckgo` | Web search when selected (default provider) |
| `serper` | Web search when selected with a configured server key |

These controls apply to Solvio's retrieval requests across the deployment. Model traffic, sign-in providers and links opened by users are separate. ChEMBL and Europe PMC share an EMBL-EBI hostname. Use a network policy as well if your organization needs a hard boundary. Generated search terms can reveal information from a question. [Turn searches off or review them](system.md#use-internal-data) if a topic must stay inside your organization.

## Lab limits

A lab owner can set lab-wide permissions in **Workspaces → Limits**. This affects every member, including the owner. Personal workspaces remain independent. The server settings above always apply.

- **Follow server settings** includes sources added later. This is the default.
- **Only selected sources** pins each approved source to its current service. A server change from Europe PMC to NCBI removes PubMed access until the owner approves the new route. Full-text excerpts and whole papers require a separate PubMed Central approval. Whole papers then come from NCBI too, if the lab’s PubMed searches go there. Without PubMed, researchers can select other approved sources manually. Clear all sources to disable public search while retaining No search and project context.
- Changing source access or review rules stops the lab’s queued, running and pending public searches. Model-only and project collection jobs continue. Workers check permissions at each outbound research request, including secondary fetches. An already dispatched request cannot be recalled. Previously saved evidence remains readable under the existing chat and project access rules.
- **Daily lab limit** counts accepted questions in all modes, model analysis plans and related terms requests across all members. A single question counts once even when it entails several model or database calls. Failed, stopped and deleted requests still count. Rejected submissions do not count. The count resets at midnight UTC. Reopen the panel for the latest count.
- Leave the limit blank for unlimited use. Zero blocks new questions, model analysis plans and related terms requests. A limit change alone preserves running requests and the day's count. The limit measures requests, so it cannot guarantee a maximum token count or dollar spend.

The owner’s **Activity** tab records policy changes and queued modes, requested source names, model routes and reasoning levels. It excludes questions, generated search terms, excerpts and answers. The individual researcher's search history shows actual retrieval attempts. Policy changes require a current lab revision and server catalog.

### Review first

Under **Only selected sources**, set the rule for each source. **Disabled** prevents new lookups. **Allowed** lets the author choose whether to review plans, except in Investigation mode where approval is always required. **Review first** requires the author to check the proposed queries before any public retrieval. **Review all enabled** applies that rule to every currently enabled source and leaves disabled sources off. Select **Save limits** to apply changes.

The rule follows the actual plan. For example, a lab might allow PubMed and require review for ClinicalTrials.gov. A PubMed-only search proceeds normally. If the planner adds the registry, Solvio pauses both searches and lists every destination, exact query and possible fallback. If PubMed Central needs a review, Solvio reads whole papers only in a search that you reviewed. For other questions it uses abstracts and says so. Only the researcher who started the chat can approve or cancel the plan. The owner sees policy changes and decision metadata in Activity. The chat and proposed queries stay private to their author within Solvio.

The selected model receives the question before review. Already retrieved records can be reused without another approval when no new public lookup is needed. Researcher approval does not replace your organization’s rules for its data.

For API clients, `GET /api/workspace` includes `reviewRequired` on each enabled tool. A lab owner can send `reviewTools` with the `sources` action on `PATCH /api/lab`. Supply a unique subset of the selected `tools` or an empty list for inherited access. Include this field when updating existing review rules, including changes to the daily limit. A stale client that omits it receives 409 when rules are active. The worker enforces the rules even when a chat request omits `reviewSearch` or sets it to false. A paused plan lists the triggering sources in `plan.reviewTools`.

## Interpret a search

- The direct route uses [ESearch and EFetch](https://www.ncbi.nlm.nih.gov/books/NBK25501/) with the [PubMed abstract filter](https://pubmed.ncbi.nlm.nih.gov/help/), relevance sorting and up to 48 PMIDs for ranked topics or six for standard lookups. One XML response supplies the abstracts. Solvio verifies returned PMIDs against the requested set and restores their search order.
- The [Europe PMC route](https://europepmc.org/RestfulWebService) uses `SRC:MED` and `HAS_ABSTRACT:Y` for abstracts. Open-access excerpts use a separate search and up to two article downloads. Disabling Europe PMC removes both paths.
- Within the 25-second PubMed topic discovery deadline, Solvio can repeat one failed request to the same provider after a transport error, timeout or HTTP 502, 503 or 504. It respects Retry-After by stopping, and stops on rate limits. An expired overall deadline ends the attempt. A failed abstract fetch can retry with the same PMIDs without repeating the search. Each request rechecks access. Search history includes elapsed time and shows if the worker retried.
- A zero-hit query with more than two concepts can retry once with the first two, except for single-term tools and general web search. Search history and Markdown exports show the actual queries, services, timestamps and retention counts. Records with missing titles or abstracts and detected retractions are excluded from PubMed results. Always verify the original publication and its current status.
- PubMed, Gene and GEO share a minimum interval of 550 ms between NCBI request starts within one worker process. For multiple workers or other applications sharing an outgoing IP, coordinate the aggregate request rate externally or use a single retrieval worker. Solvio has no cross-process rate limiter.

### Small live comparison

Two public searches on December 11, 2026 used the same concepts and the routes above. The table shows reported hit counts before filtering and the overlap among the first six PMIDs returned by each service.

| Concepts | NCBI | Europe PMC | Shared PMIDs in top six |
| --- | ---: | ---: | ---: |
| melanoma AND immunotherapy | 23,352 | 124,428 | 0 |
| spatial transcriptomics AND breast cancer | 4,336 | 12,306 | 0 |

Europe PMC initially timed out on both searches and returned results on retry. These queries exercise different search engines, field mappings and rankings. Counts can change. The sample cannot establish which route has better precision or recall. Record the service and search date when reporting findings.
