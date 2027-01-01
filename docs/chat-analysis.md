# Research analysis in chat

Use [Files and @ references](data-library.md) to work from a saved dataset, share files within a lab project and reproduce a calculation with the original file version.

Attach a CSV, TSV or Excel table and ask. Built-in methods calculate in your browser. They cover five descriptive methods, [guided comparisons and reports](#compare-measurements-in-chat), [multivariable investigations](#compare-adjusted-models-in-chat), [interactions and curvature](#check-interactions-and-curvature), [held-out model comparisons](#refine-a-model-in-chat), [adjusted linear regression](#adjust-for-multiple-variables), [binary logistic regression](#model-a-binary-outcome), [Python line fits](#fit-a-line-in-the-browser) and [bootstrap intervals](#browser-bootstrap). Once the table opens, you can also [choose columns manually or replay a saved analysis](analysis.md), [export Python](#python-drafts) or [save the analysis to a project](#save-to-a-project).

For questions that the built-in methods don’t cover, Solvio can [write and run a program](#write-code-for-a-question) or [work in several steps](#research-a-question-in-several-steps). Both need a worker that your administrator sets up.

A local, single-user installation can also run a few fixed analyses in containers: [bootstrap intervals and regression checks](bootstrap-pilot.md), [repeated visits](visit-pilot.md) and a [3D scatter plot of synthetic data](scatter-pilot.md). These are off by default. See [where analyses run](#where-analyses-run).

For a micrograph, gel or other picture, [save it in Files and ask](data-library.md#ask-about-a-picture). A model that can see pictures answers.

For single-cell data, [save the `.h5ad` file in Files and ask](#ask-about-single-cell-data). A program on a worker answers. A local installation can also run fixed quality checks with [AnnData inspection in Data Chat](anndata.md#inspect-in-data-chat). This optional feature is off by default and needs a local installation. It sends the entire file to local Podman after approval. [Plan quality checks from a question](anndata.md#plan-from-a-question) in your browser or explicitly send the question alone to a model. Review the fields and approve a separate run to [compare donor coverage across conditions and visits](anndata.md#check-donor-coverage), [summarize donor medians](anndata.md#summarize-donor-medians) or [compare measurements within the same participants at two visits](anndata.md#compare-two-visits). Download a figure or printable report. You can [save the workflow](anndata.md#reuse-a-workflow) and review it against another inspected file.

In local development, open a project chat and type `/workflow` to [reuse a project measurement](hpc-testing.md#reuse-a-project-measurement). Choose one numeric column from a CSV or TSV, confirm missing values and units and save the input for the project. With the optional Nextflow runner, approve each calculation in chat and download the verified histogram and run record there.

For optional help mapping a table, [plan a visit analysis](hpc-testing.md#plan-a-visit-analysis) in a local project chat. Try “Estimate paired change in FEV1 in liters from baseline to month 3.” Choose **Lung function** and review exactly which labels the model would see. You can edit or omit labels before sending. Only the reviewed question, column IDs, labels and types go to the planner.

Explore [three synthetic studies](hpc-testing.md#try-three-synthetic-studies) in imaging, spirometry and hematology. In a saved review, [export the methods and replay the estimate](hpc-testing.md#replay-a-project-measurement) with the matching input from project Artifacts.

For two visits per participant, choose **`/workflow` → Try paired example**. Check the mapping and exclusions, confirm and choose **Save to project and review → Calculate in browser**. [Explore paired visits](hpc-testing.md#analyze-paired-visits) with linked trajectories and ranked changes. The browser preview is temporary. For a persistent result, approve the optional Nextflow run. To keep your input entirely in the browser, use `/paired` instead.

For three or more visits, open **`/workflow` → Try longitudinal example** in a local project. Confirm the mapping and choose **Save to project and review** to [explore individual trajectories and visit coverage](hpc-testing.md#explore-longitudinal-visits). Switch from scores to change from baseline, check who contributed at each visit and select a follow-up for a bootstrap interval.

Choose **Compare visits** on a saved review to [compare longitudinal cohorts and check complete cases](hpc-testing.md#compare-longitudinal-cohorts). This works without Nextflow. Choose one review to see how missing visits affect a single cohort or compare up to eight on the same schedule.

For a verified comparison, choose [Interpret with PubMed](hpc-testing.md#interpret-verified-cohorts-with-pubmed) to review the public query and compare numbered group results with retrieved abstract passages. Try “Draft a discussion using PubMed” in that chat. [Review citation support and possible conflicts](hpc-testing.md#review-and-replay-a-discussion), then export the draft and its replay file.

In either comparison, open **Research report and reproducible methods** to [save the chart, tables and methods or replay the results offline](hpc-testing.md#save-and-replay-a-cohort-report). The report uses the current reference cohort and selected follow-up.

Use **Compare cohorts** on a verified measurement to [compare results across project chats](hpc-testing.md#compare-verified-cohorts). Check missing rates, change the reference and export a figure without launching another job.

## Ask and calculate in chat

Use a CSV, TSV or [Excel workbook](#use-an-excel-workbook). Attach it with **+** or drop it in the conversation, ask a question using the header names and press **Send**. For a recognized question sent first, choose **Choose CSV, TSV or Excel and analyze**. The result appears below the original question. No model call or separate save step is needed for a matched calculation.

- Ask “Does CRP differ by treatment arm?” for a group comparison, or “Plot CRP versus age” for a scatter plot. For correlations, ask “Is CRP associated with age?” Check the missing observations and sampling unit. These analyses assume independent rows.
- Ask “Regress CRP on treatment arm, adjusting for age and BMI.” Specify the adjustment variables. Solvio uses a continuous outcome or a binary outcome with recognizable event labels. Inspect the direction, reference level and number of observations before interpreting the figure.
- For [longitudinal validation across institutions](#investigate-longitudinal-prediction-errors-across-institutions), name the outcome, numeric time column and any desired fixed group. Choose the training table first and the independent validation table second. Use the same units, time origin, coding and outcome definition. The software can check overlapping identifiers but cannot establish independence.
- While the original file remains available in this tab, supported follow-ups such as “Adjust for age and BMI” verify the original fit and save a separate result. **Review first** opens a preview. After reload, use **Reproduce analysis** with the unchanged input files.

**What gets saved.** Solvio runs these calculations in the browser. The chat stores the question, result, labels, figure, settings and fingerprints. Plots may contain individual values, including scatter coordinates. The original files stay in the tab. To inspect locally before saving, choose **Review settings** or **Tools → Data**. For ambiguous questions, name the columns in the same composer or open the reviewed controls. Requests for other methods, generated code, external searches or project jobs can still require review.

### Use an Excel workbook

Attach an `.xlsx` or `.xlsm` file of up to 25 MB as you would a CSV. Your browser reads each visible sheet as a separate table. The workbook itself is never sent. Anything you later approve for a program goes as CSV, one file per sheet.

The message box lists each sheet with its size. Remove the ones that the question doesn’t need. Up to five are attached, within the 50 MB limit for attached files, and any others wait below them. If a program can’t be used, one sheet is attached at a time.

| In the workbook | In the table |
| --- | --- |
| Titles above the column names, remarks below the table | Left out |
| Notes or a small summary beside the table, after an empty column | Left out and named |
| Headings that span several columns | Joined to the names below them, such as “Week 12 Score” |
| A row of units under the column names | Joined to the names, such as “Dose mg” |
| A range formatted as an Excel table | Read exactly. Its total row and anything outside it are left out |
| Merged cells that span several rows | Repeated in each row |
| Dates and times | `2024-03-01`, `2024-03-01 14:30:00` or `14:30:00`, with thousandths of a second if there are any |
| IDs that a number format completes | As Excel shows them, such as `00042` or `PT-007` |
| Percentages | Fractions, so 25% becomes 0.25 |
| Formulas | The value that Excel last saved. Blank if the program that wrote the file never calculated them |
| Errors such as `#DIV/0!` | Blank |
| Hidden rows and columns | Included |
| Hidden sheets, and sheets with no table | Left out and named |
| Colors, comments and charts | Ignored |

Open **How this sheet was read** to see which of these applied. Whatever could change a result is always shown. This includes columns without a name, rows above the names that hold more than a title, an empty row or column inside the table, a summary row at the end, hidden rows, error cells, formulas without a saved value and numbers with more digits than Excel keeps. A gene column that holds dates is also named, because Excel changes names such as SEPT2 and MARCH1. When a model writes a program, it receives the same notes, and they stay with the answer.

For an exact reading, put one table on each sheet, with the column names in a single row, or select it in Excel and choose **Insert → Table**. If you marked something with a color, add a column that says it in words.

### Ask about several tables

To ask about several tables, choose or drop them together, or select **Add a table**. Solvio offers to [write code](#write-code-for-a-question) that reads them all, and can join them on a shared column. Try it with this [synthetic trial workbook](examples/synthetic-trial.xlsx):

> Does the change in pain score from baseline to week 12 differ between the arms? Leave out patients who withdrew.

The arms are on one sheet and the scores on another, with patient numbers written differently. The difference planted in the data is about −2 points for the active arm. If a built-in method covers the question, the card also offers it. Solvio then uses the one table that holds every column it needs, or says that none does.

### When part of a question isn’t covered

Before calculating, Solvio checks that every word of the question is accounted for by the selected method, its columns and categories, or ordinary phrasing. If something is left over, it stops and shows what the calculation would leave out.

> Compare CRP by arm using a Bayesian model

For this question the chat reports **Not covered: “Bayesian”** and names the closest analysis, a Welch two-sample t-test. Nothing has been calculated at this point. Choose **Edit question** to rephrase it, or **Run this analysis instead** to accept the named method. The same check applies to subsets such as “in smokers”, transformations such as “log CRP”, a comparison naming two of three dose groups, longitudinal models, model-planned analyses and two-file comparisons.

Where a worker can run generated code, the card also offers [**Write code for the full question**](#write-code-for-a-question).

An accepted result keeps a notice under its title, in downloaded reports and in the text sent with follow-up questions. **Reproduce analysis** checks the notice along with the numbers. A result without a notice covered every word Solvio could check. It does not establish that the method suits the study design.

The check compares words, not meaning. It can stop on harmless phrasing it doesn’t recognize, and running the named analysis is then safe. If a column is described by an unrelated term, such as “blood sugar” for `glucose`, use the column name.

## Write code for a question

When no built-in method covers a question, Solvio can have the model write a Python or R program, run it on a worker server and bring the answer back to the chat. It is available wherever your administrator has [set up a worker](workers.md#add-a-worker). To turn it off or on for yourself, use **Tools → Write and run code**.

> Fit a four-parameter logistic curve of viability on dose for each compound and report the IC50 with a 95% confidence interval. Show the fitted curves with the data.

Try it with this [synthetic dose–response table](examples/synthetic-dose-response.csv). It has three made-up compounds with true IC50s of 24, 190 and 1,500 nM.

1. Attach up to five CSV, TSV or Excel tables, or choose library files, and ask. Attached files can have 50 MB in total. For larger ones, [save them in Files](#ask-about-a-large-file) first. To skip the built-in methods, ask Solvio to write code.
2. Read the card. It lists the files that will be sent, the model, the limits and the [workers](#see-which-workers-are-connected) that can run it. Select **Write and run code**.
3. Follow the steps in the chat, or leave and come back. If the program fails or a check doesn’t pass, the model corrects it. You can stop it at any time.
4. Read the answer, figures, estimates, group sizes and excluded rows. The label names the model that wrote the program. Open the code and each run’s output, or download everything as a ZIP with a Jupyter notebook. To use a table or figure again, choose [**Save to Files**](data-library.md#save-results-and-see-where-they-came-from).
5. Wait for the label. While it says **checking**, Solvio is still testing the answer, usually for a minute or two. Stopping the checks keeps the answer.
6. Select **Change this analysis** to revise it, for example “women only”. The earlier version stays in the chat.

If the files can’t answer the question, Solvio says what is missing instead of substituting something else.

### Ask about a large file

A program can read tables of several gigabytes. Upload the file on the [Files page](data-library.md#upload-a-large-file), then choose **Ask about this file**, or type `@` in the message box and pick it.

- **Formats.** CSV, TSV and Parquet, and CSV or TSV compressed with gzip, such as `readings.csv.gz`. Save a large Excel sheet as CSV first. For `.h5ad` files, see [single-cell data](#ask-about-single-cell-data).
- **The first question takes longer.** A worker fetches the file once and reads it to find the rows, columns and blanks. The chat shows how much has arrived. On a 100 Mbit/s connection between Solvio and the worker, 5 GB takes about 7 minutes.
- **Later questions start sooner.** The worker keeps its copy. It removes it when the file is deleted from Files, when it needs the space, or after 14 days without use.
- **Fewer checks.** Solvio counts the groups in the file, runs the program again once and compares it with a second program. It doesn’t try [shuffled copies](generated-analysis.md#checks), which the answer says, or look for [problems in the data](generated-analysis.md#problems-in-the-data).

A program still has 10 minutes and, by default, 8 GB of memory. If it runs out, ask about fewer columns or rows, or ask your administrator to [raise the limits](workers.md#look-after-your-workers).

### Ask about single-cell data

Upload an `.h5ad` file on the [Files page](data-library.md#upload-a-large-file). A worker reads it, and the page shows the number of cells, genes and donors, and how many cells and donors have each label. Then choose **Ask about this file**.

> Which genes differ between current and never smokers in basal cells?

> Do people with type 2 diabetes have a lower share of beta cells? Adjust for age and sex.

> Show the stored UMAP colored by cell type, and the expression of INS and GCG.

- **Donors are compared, not cells.** The cells of one donor are alike, so thousands of cells from three patients are still three patients. For a comparison between groups, the program adds up the counts of each donor’s cells, or works out the share of each cell type in every donor. A cell-by-cell test finds [many differences that aren’t there](accuracy.md#cells-and-donors).
- **Check the donor column.** The page names the column that seems to hold the donor or sample. If your file has none, groups can’t be compared fairly, and the answer has a warning.
- **Raw counts.** Comparisons of genes need them, in `X`, `raw` or a layer. If the file has none, the program compares average normalized values and says so.
- **Few cells.** A donor needs at least 10 cells of a type, unless too few donors would be left. The answer says how many were left out.
- **Size.** Programs read a file of several gigabytes in pieces. For new clusters or a new map of a large file, they use a random subset of the cells and say so. The page shows how much memory the file would need.
- **What the model sees.** Column names and types, the labels of cells and donors, such as cell types and diagnoses, with their numbers, and whatever the program prints or draws. It doesn’t get the table of cells.

For an open question, choose **Several steps**. Solvio can then compare cell types and genes, adjust for age or sex, and write one report. [How the methods work](generated-analysis.md#single-cell-data).

### Ask about a public study

Save a study [from chat](search.md#find-public-datasets) or [by its number](data-library.md#save-a-public-study). Then type `@` in the message box and pick one of its files, or choose **Ask about it** in the study.

> Which genes differ most between current smokers and people who never smoked?

> Which genes differ between adenomas and normal mucosa? Show the ten strongest.

> How is NQO1 related to age in people who never smoked?

> Do patients with a TP53 mutation in their breast tumor live shorter, with age and stage taken into account?

> What share of each donor’s cells are ciliated cells, and does it differ between current smokers and people who never smoked?

Before a program runs, you confirm which samples it uses:

1. **Check the groups.** The card shows up to four groups with their number of samples and people, and the rule behind each, such as “smoking status is *current*”. Below them is everything that was left out, sorted by kind.
2. **Correct them.** Use the menu beside a kind to move it to another group or leave it out. **Compared with** sets the group that the others are compared with. For anything else, write what is wrong, such as “women only”, and choose **Change the rules**.
3. **Read the notes.** They say whether a person gave several samples, whether the values look log-transformed, and whether something else separates the groups. If all samples of one group come from one hospital and those of the other from another, no analysis can tell the two apart.
4. **Choose Use these samples and run code.** The answer lists the groups and rules under **Groups you confirmed**.

A model writes the rules, and a program applies them to every sample. The model never sorts samples one by one, so the same rules always give the same groups. It can still misread the authors’ words, and later checks can’t notice that. [In a test with 80 questions](accuracy.md#groups-in-public-studies), every wrong choice could be seen on the card.

- **If the study can’t answer.** The card says what isn’t recorded. If you know where to look, such as in the titles, write it and choose **Ask again**.
- **Without confirming.** Choose **Go on without confirming the samples**. The program then chooses them itself, and the answer starts with a warning.
- **Tumors.** A sample that wasn’t tested for a gene belongs to no group, and the card lists it under **Left out**. If the study doesn’t record survival or another outcome that you ask about, the card says so.
- **Single cells.** The groups are made of donors, not of cells. The kinds of cells come from the file itself, with the names that the authors gave them.
- **Several samples from one person.** The program compares each person with themselves, or counts them once. If only a few people are in more than one group, their samples count as separate people. They also do if the study doesn’t record whose they are. The answer says so in both cases.
- **Several probes for one gene.** All are kept, with the name of the gene and the probe, such as “CD44 (209835_x_at)”. If a program needs one value for each gene, it takes the probe with the highest average and says so.
- **Several steps.** You confirm the groups once, and every step of the task uses them. The report lists them too.
- **Changes.** **Change this analysis** starts from the groups of the earlier answer and shows them again.
- **What the model sees.** Your question, what the authors recorded about each sample, and the titles of the samples. This takes one or two more calls.

### Reproduce a result

Select **Reproduce** below an answer to run its program again on the same files. No model is used. Solvio compares the estimates, rows, group sizes and saved tables, and says what is the same and what isn’t. Uploads are removed after a day. If yours is gone, Solvio asks you to attach it again and accepts it only if the contents are the same.

To repeat or extend the analysis outside Solvio, select **Download code and results**, open `analysis.ipynb` in Jupyter and put your files in a folder named `in`. For a public study, that folder already holds `groups.csv`, with the samples that you confirmed. The notebook already shows the saved output and figures. The README in the ZIP has the package versions and, for Python, a command that installs them. [What counts as reproduced](generated-analysis.md#reproducing-a-result).

### See which workers are connected

Open **Tools**. Under **Write and run code**, Solvio lists each worker and whether it is ready, running a job, paused or not connected. Administrators can [add and manage workers](workers.md) there. The card you approve shows the same list. It updates every ten seconds while it is open, and a worker that drops out shows as not connected after about a minute. A question waits for up to 30 minutes if every worker is busy or none is connected. Solvio picks the worker, and the checks on one answer can run on several.

**Many genes, proteins or cells.** Use a table with up to 60,000 columns and ask in your own words:

> Run a PCA of the expression data. Do the samples separate by condition or by batch?

> Make a UMAP of these cells and find the populations.

> Which genes differ between treated and control, allowing for batch, at a 5% false discovery rate?

For these questions the program calls [methods that Solvio maintains and tests](generated-analysis.md#tested-methods). The result names the ones it used.

**RNA-seq counts.** Attach the raw count table, with one row per gene and one column per sample, and a sample sheet:

> Which genes respond to the treatment, allowing for batch? Show a volcano plot.

> Run DESeq2 to compare treated with control, adjusting for batch.

> Which biological processes are enriched among the genes that go up?

Solvio uses edgeR unless you name DESeq2 or limma-voom. Use raw counts if you have them. With TPM or FPKM, Solvio compares log values instead and says so. Human Ensembl IDs are shown with their gene symbols. Pathway questions use the Gene Ontology for human genes. For another species or your own gene sets, attach a table with one column for the set and one for the gene.

### What the checks tell you

Solvio compares row counts, group sizes, intervals and reported numbers with each other and with your file. Then it tests the program itself:

- **Runs it again** on the same data, on half of the rows, and on 40 copies with the outcome shuffled. A sound program repeats its numbers, reacts to the data and finds no effect in shuffled copies. When files belong together, such as counts and a sample sheet, the halves still match.
- **Has a second program written** by a model that doesn’t see the first. You can pick a different model on the card.
- **Shows the closest built-in result** beside the answer, if there is one.

Open **How this was checked** for each result and the two programs side by side.

| Label | What to do |
| --- | --- |
| **Checks passed** | Read the method and exclusions before you use the result. The checks can’t show that the method suits your study design, and no person has reviewed the program. |
| **Partly checked** | Solvio only compared the result with itself and your file. The other checks were skipped, stopped or didn’t finish. |
| **Checks failed** | Read the reasons at the top. The answer may be wrong, the second program may be wrong, or the two may have answered slightly different questions. In [testing](accuracy.md#how-well-the-checks-work), the checks wrongly flagged up to about 1 in 8 correct answers. |
| **With a warning** | The program [removed rows as duplicates](generated-analysis.md#removed-duplicates). Check that they are copies and not separate measurements with equal values. The warning above the answer shows what changes if they are kept. With single-cell data, it can also mean that the program [compared cells instead of donors](#ask-about-single-cell-data). |
| **Not tested** | A check didn’t apply, for example shuffling a sample size calculation. This doesn’t fail the answer. |

[How often the checks catch faults and raise false alarms](accuracy.md#how-well-the-checks-work).

To skip these tests, clear **Check the answer** on the card. The label is then **partly checked**.

## Research a question in several steps

Some questions need more than one analysis. Ask an open question about a table, and Solvio plans the work, runs steps that don’t need each other at the same time, adapts to what it finds and ends with a report. It needs the same [worker](workers.md#add-a-worker) as generated code.

> Look into whether the combination shrank tumors by week 12, and in whom.

Try it with this [synthetic trial](examples/synthetic-combination-trial.csv). In the 180 made-up participants, the combination has a large effect only when the marker is positive.

1. Attach up to five CSV, TSV or Excel tables and ask. For an open question, the card preselects **Several steps**. To choose this yourself, use **Tools → Research a table**, or **Investigate further** below a generated result.
2. Read the card. Choose whether Solvio may search public databases, and whether you want to see the plan first. If you do, you can edit, remove or add steps before anything runs.
3. Follow the checklist. Each step is an analysis, a PubMed search, a [lookup in another public database](#look-up-genes-drugs-trials-and-datasets) or one of your [saved methods](#save-a-method-and-use-it-again). Up to three steps run at once, and a step that needs an earlier result waits for it. What a finished step found appears right away as an **early finding**. Once the steps that ran together have finished, Solvio follows the plan, changes a step, adds one or stops. It gives the reason for every change. A step can build one table from several files and save it for the steps after it. The checklist and the answers say which step made a table. A PubMed search [reads open papers whole](search.md#read-whole-papers), and an analysis can use [a value from one](generated-analysis.md#values-from-papers), such as a cut-off. The checklist and the report show the value with a link to its passage.
4. Send a message at any time to guide the next step. Solvio reads it when the steps that run now have finished, and tells you what it will do about it, or why your files can’t answer it. If it needs a decision from you, it pauses and asks.
5. Read the report. It opens with a short plain answer, [how certain it is](generated-analysis.md#how-certain-the-answer-is) and the key figures. Every finding links to the steps behind it. The report lists what isn’t settled, who was analysed and how, and everything that was run, including steps that failed.
6. Select **Word** or **PDF** for a file to share, or **Report, notebooks and results** for a ZIP with everything. **Save to Files** [keeps the report or a figure](data-library.md#save-results-and-see-where-they-came-from) in your library. In the ZIP, each analysis has its own folder with a Jupyter notebook, the program and its results.
7. Select a question under **Ask next** to continue.

**Other files that could help.** If a question needs something that your files don’t have, such as age and sex, the model can suggest a file from [Files](data-library.md#keep-files-in-one-place). It chooses from the names, descriptions and column names of up to 40 CSV, TSV, Parquet or `.h5ad` files in your own or your lab’s space and in the project of the chat. The task then waits and shows each file with the reason. **Add and continue** lets programs read it like the files you attached. **Go on without it** plans with what is there, and the report says what it can’t show. A good [description](data-library.md#keep-files-in-one-place) helps the model find a file. It doesn’t suggest [public studies](#ask-about-a-public-study), because you confirm their samples before a task starts. Add those yourself with `@`. To keep the names to yourself, clear **Suggest other files when they help** on the card.

You can leave the page while it works. **Pause task** stops every running step and keeps finished ones. **Continue** resumes with the steps that were interrupted. If a step can’t go on, for example because the model isn’t available, the others finish before the task pauses. A task runs up to eight steps and usually takes 3 to 10 minutes.

**Early findings.** They come from single steps, before the report compares them. A later step can put one in another light, so wait for the report before you use them. Steps that run together don’t know each other’s results. Compare their row counts if two of them should describe the same people.

**What to check.** Each analysis has its own [label and checks](#what-the-checks-tell-you). Solvio removes statements from the report if their numbers don’t appear in the steps they cite. The model also reads the report once more for results that are stated the wrong way round, and Solvio compares what the report says an interval still allows with the interval itself. What it can’t settle is listed under **Check the direction**. Solvio can’t check whether the plan was the right one or whether a sentence reads too much into a number. Treat steps that were added or changed after a result as exploratory.

**Many tests, some luck.** The more questions a task tests, the more likely one of them looks like an effect by chance. Under **Allowing for the number of tests**, the report lists each question with its original and its corrected p-value, and says which results no longer hold up or where two analyses disagree. Your main question stands on its own and isn’t corrected for the others. In a project, Solvio also [counts the tests of your other chats](#continue-a-study-over-several-chats). [How it works](generated-analysis.md#allowing-for-the-number-of-tests).

### Continue a study over several chats

Research rarely ends with one report. Ask in a [project](research.md#keep-a-project-record), and new research builds on what you already found there.

- **Plans use earlier answers.** Solvio doesn’t plan a question again that your files already answered, and keeps the same outcome and exclusions so that results can be compared.
- **Reports compare.** Under **Compared with earlier answers**, a report says whether it agrees with an earlier answer, differs from it or adds to it, with a link to that chat.
- **Tests add up.** Under **Across this project**, a report says how many questions you have now tested on the same data, and which results don’t hold up when all of them are counted.
- **Rules apply everywhere.** Write them once in the project’s settings, such as “Leave out participants under 18”. Every new analysis in the project follows them.

Open the project and select **Study record** to see all of it:

| Section | What it’s for |
| --- | --- |
| **Ask next** | Questions that the latest report on each data file suggests, and those you add yourself. **Ask** continues in the chat that suggested the question, with the same files. |
| **Answers so far** | What you asked, the answer and its certainty. If an answer rests on a mistake, select **Set aside** and say why. New research no longer reads it, but its tests still count. |
| **Tests in this project** | Each question you tested, by data file, with its original and corrected p-value |
| **Rules for this project** | The project’s instructions |

The record comes from your own chats in the project that ran a program. In a lab project, other members don’t see it. If you delete a chat or move it out of the project, its answers and tests leave the record too.

**What is sent.** The model you choose receives the project’s instructions and up to 10 earlier questions with their answers, even if another model wrote them. Clear **Build on this project** on the approval card to leave them out. The tests are counted either way.

**What to check.** A finding that came up in your data can’t be confirmed with the same data. [Repeat it on other data](#repeat-a-finding-on-new-data) instead, such as a [public study](#repeat-a-finding-on-a-public-study). [How tests are counted](generated-analysis.md#counting-across-a-project).

### Repeat a finding on new data

A finding is more convincing if it shows up again in other people, samples or experiments. Solvio can test that with a plan that is fixed before the new result is known.

1. Open the project, select **Study record** and find the answer. Select **Repeat on new data**. The button appears if the answer has a clear result with a 95% interval.
2. Choose the finding and the new data: files that you attach, or a [public study](#repeat-a-finding-on-a-public-study). The columns can have other names.
3. Select **Plan the repeat**. The model you choose adapts the first analysis to the new files. It learns the direction of the first result, but not its size.
4. Check the plan. It shows which columns and labels stand for which, how units are converted, what can’t be the same as before, and what will count as repeated. You can still edit the analysis.
5. Select **Fix the plan and run it**. From then on, neither you nor the model can change it.

The report starts with the verdict and shows both results side by side.

| Verdict | What it means |
| --- | --- |
| **Repeated** | The new data clearly show an effect in the same direction |
| **Not certain** | They do, but not once other questions tested on the same new data are counted |
| **Not repeated** | The new data show the opposite, or that any effect is too small for the first data to have shown it reliably |
| **Unclear** | The new data fit both no effect and one that matters. There may be too few of them. |
| **Not tested** | The analysis didn’t report the planned estimate, so there is nothing to compare |

Solvio reaches the verdict [by a fixed rule](generated-analysis.md#repeating-a-finding), not a model. The study record shows it below the first answer.

**What is sent.** The files go to the server and the worker. The model receives the first question, method and program, the column names and types of both sets of files, the labels in columns that hold up to eight different ones, the typical values and range of numeric columns, and whatever the program prints or reports.

**What to check.** Read the matched columns, labels and units before you fix the plan, because swapped groups turn the result around. If a file doesn’t state a unit, the model infers it from the values and says so. Check too that the plan keeps the same kind of people as the first study. Make sure that the new data really are other people or samples. Solvio refuses a file that is mostly the same, but it can’t compare tables whose columns have other names.

#### Repeat a finding on a public study

You don’t need data of your own for the repeat. Someone else may have measured the same thing already. This works with gene expression studies in GEO. Studies from cBioPortal and CELLxGENE can’t be used for a repeat yet, but you can [ask about them](#ask-about-a-public-study).

1. In the study record, select **Find a public dataset** below the answer. Solvio writes the question from the finding. You can edit it before you select **Search GEO**.
2. The answer lists [the studies that fit](search.md#find-public-datasets), with their groups. The study that the finding came from is marked **The first data**.
3. Open a study, choose **Save to Files** and then **Repeat the finding on it**.
4. Check the groups. They are proposed to match those of the first analysis, and the card says how they differ, such as “smokers” instead of “current smokers”. Then select **Use these groups and plan the repeat** and go on as above.

**People in both studies.** Labs often add people to an earlier study and deposit everything again, sometimes under new numbers. If the finding came from a public study too, Solvio compares the samples before you confirm the groups, first by their number in GEO and then by their values.

- **Samples in both are left out.** The card and the report say how many, and how they were found.
- **Too few remain.** If a group has fewer than five people without them, Solvio refuses the repeat. Choose another study. If a change of yours made the group too small, the card says so and you can undo it.
- **Your own data.** Solvio can’t tell if your samples are also in a public study, and says so. If you deposited them, choose another one.
- **Not every overlap can be found.** Read in both papers who took part. If only a few samples look alike, it can be chance, and the card says that too.

If the study doesn’t record what the finding needs, the card says what is missing.

**What is sent.** To search, the model receives the question that you see, and the title of the first study if it is public. NCBI receives only the search words, which the answer shows. For the groups, the model also receives [what the authors recorded about the samples](#ask-about-a-public-study) of the new study. The samples are compared on the server, without a model.

### Look up genes, drugs, trials and datasets

A goal can ask for more than your file holds. Solvio then adds a step that reads a public database.

> Which proteins differ between psoriasis and healthy skin, and what do the clearest ones normally do?

> Does metformin lower CRP in these patients, and which registered trials have tested it for inflammation?

> Which genes change here, and is there a public dataset where I could check this again?

| Database | What a step can look up |
| --- | --- |
| ClinicalTrials.gov | Registered trials of a treatment in a condition, with status, phase and planned outcomes |
| GEO | Public expression studies on a condition and a tissue or treatment. Solvio reads their samples, and the report lists the studies in which you could check the result |
| cBioPortal | Public studies of one kind of cancer, with mutations and often survival. Listed in the report in the same way |
| CELLxGENE | Public single-cell datasets of a tissue, a disease or a kind of cell. Listed in the report in the same way |
| UniProt, NCBI Gene | What a human protein or gene does |
| Ensembl | Type and position of a human gene |
| Reactome | Human pathways |
| Open Targets | Short descriptions of diseases and drug targets |
| ChEMBL | Type and drug class of a compound |

- **What is sent.** Up to six names for each lookup, or up to three that a trial or dataset must all match. The names can come from your results, such as the genes that changed most. The checklist shows them, and the step’s search history shows the exact queries. Your file is never sent.
- **Your own codes stay here.** Solvio refuses a file name, a column name with an underscore or a digit, and a label that looks like a code, unless you typed it yourself. Standard gene symbols are allowed, even if a column has the same name.
- **How to read it.** A record is background. It doesn’t test your data, and a registered trial is a plan and not a result. Gene, protein and pathway records are for humans, so take care with data from other species.
- **Public studies to check this in.** The report lists up to four studies that a step found, with their groups. Open one to look at its samples and save it to Files. Nothing is saved or analysed without you. You can then [repeat the finding on it](#repeat-a-finding-on-a-public-study).
- **Turn it off.** Clear **Search public databases when it helps** on the card. An administrator can also [limit the services](search.md#configure-retrieval) for a lab.

## Save a method and use it again

Save an analysis that you will need again. It then runs on new files with the same columns, without a model.

1. Below a generated result, select **Save as a method**. A model describes the method and makes up an example file with a known answer. Solvio runs your program on it and saves the method only if it finds that answer.
2. Next time, attach a file and ask the question. If a saved method fits, Solvio suggests it. You can also choose one under **Tools → Saved methods**.
3. Match your columns and group names if they differ. If the file has groups that the method wasn’t tested with, Solvio lists them. Your file goes to the server and the worker. No model receives anything.

Each run repeats the [checks that need no model](#what-the-checks-tell-you). Solvio tests the program on the example again whenever the worker has a new analysis image.

**Share it with your lab.** Until you share a method, only you can see and run it. Open it under **Saved methods** and select **Share for review**. Another owner or editor reads the program and the example, and approves it or sends it back with a note. You can’t approve your own. Lab results carry the label **Lab method · reviewed by** and the reviewer’s name. To change a method, change the analysis and save it as a new version. The old version stays in use until the new one is approved.

## Ask Solvio to choose a statistical method

Attach a CSV or TSV, or reference one version of a [library table](data-library.md). Ask a question with one response and one main predictor. Name any adjustment variables explicitly.

> In @me/air.csv, choose an appropriate analysis to see whether ozone tracks temperature, adjusting for sunlight.

For a table with `ozone`, `Temp` and `sunlight`, the planner can match “temperature” to `Temp`. Check the column names and types in the chat, then choose **Plan and analyze in chat**. The selected model sees the displayed question and eligible column IDs, names and types. Solvio replaces the library reference in the planning question. Keep identifiers out of both the question and headers.

| Data and objective | Browser calculation |
| --- | --- |
| Continuous outcome by group, without adjustments | Pairwise Welch comparisons across two to eight groups |
| Two continuous measurements, without adjustments | Compare linear and quadratic fits using leave-one-out errors |
| Continuous outcome with one to four adjustments | Adjusted linear regression |
| Binary outcome with conventional event coding | Logistic regression with up to four adjustments |

Use independent rows. Check the units, event level and the direction of each comparison. Numeric codes can look like continuous measurements. The planner screens for repeated identifiers and rejects incompatible roles, but it cannot establish independence or justify a choice of confounders. Use the dedicated analysis for repeated visits or time-to-event outcomes.

For groups and curves Solvio checks sensitivity to unusual observations locally. For adjusted fits it sends a second request with the question, model family, permitted checks and diagnostic flags. The flags cover lost pairs due to missing adjustment values, direction changes on the same rows, Cook’s distance above 4/n and fewer than ten observations in the smaller outcome class per slope. For linear models with at least 30 complete observations and five distinct predictor values, an absolute correlation of at least 0.2 between residuals and the squared centered predictor can prompt a curvature check. These are exploratory signals. They do not establish a scientific finding.

Solvio can keep the primary model, compare adjustment sets, examine curvature or check a requested interaction. The browser replays the calculations and checks that a follow-up preserves the primary sample size, estimate and interval. If the extra step fails, the chat flags the incomplete check and retains the primary fit. If the initial plan cannot be validated, clarify the variables and try again.

The planning calls receive no rows, fitted coefficients or plot data. Chat stores the question, settings, results and figure, including plotted values. The saved plan and diagnostic summary travel with the illustrated HTML report. Download the R script to check the calculation on the original file. Replaying the saved settings needs no new planning call. This workflow uses the browser and a permitted model. It requires no container worker.

## Compare two independent cohorts in chat

Reference two different CSV or TSV files from one library folder, up to 1 MiB each. For example, ask

> Investigate whether walking distance differs by group across @me/site-a.csv and @me/site-b.csv. Write one report.

> Does score track dose consistently across @project2/first.csv and @project2/second.csv?

Use one observation per person in each cohort. Verify that participants do not overlap across files, the same labels mean the same things and units agree. Solvio cannot establish these facts from headers. For repeated observations or outcomes stored separately from predictors, use a linked-data analysis instead.

**Plan and analyze in chat** sends one question with file references replaced and only column IDs, names and types shared by both tables to the selected model. For an unadjusted comparison it proposes one continuous response and one group or numeric predictor. Solvio checks the mapping in both files, allowing different column orders. It computes each estimate separately. A and B follow the order of the references. The saved report includes version pins and reproducible settings.

- For groups, compare observed means and the effect of standardizing to a common group composition. Estimates use groups with measurements in both files. Missing or unmatched labels remain visible.
- For continuous predictors, compare Pearson and Spearman correlations. Different directions can motivate further checks. Neither correlation establishes causality.

**Where the analysis runs.** The first comparison runs in the browser. For eligible lab projects, Solvio proposes an [isolated R and Python check](lab-compute.md#verify-a-two-cohort-comparison) when correlations differ in direction, group contrasts reverse, reweighting reverses the overall difference, measurements are missing or either file has at least 1,000 rows. That size cutoff is a routing choice. It has no statistical significance. The decision uses fixed rules and never optimizes for a small p-value.

You can add “Use the browser” or “Verify with R and Python” to the question. An explicit project check needs a configured shared worker and editor or owner access. Personal files can use the browser comparison. If a worker cannot complete the checks, the chat retains the browser result. A recommendation does not certify that a job ran.

### Compare adjusted associations

> Across @me/first.csv and @me/second.csv, does ozone track temperature after adjusting for sunlight? Check missing data and explain differences.

> Across @me/north.csv and @me/south.csv, are the odds of loss associated with rating? Investigate potential confounders.

Use **Plan and analyze in chat** with the same two-file limits and schema review described above. The model maps roles. The browser fits separate models and checks the fitted values and residual scores before saving a single report. Browser calculations run without a project worker. In an enabled shared project, the chat can also prepare an independent R check. The saved summary includes field names, binary level labels and estimates. Check that the question and labels can be shared with the selected model or saved to chat as applicable.

**Check the design.** Use independent observations, the same units and definitions, and a continuous outcome or an event coded 1/0, yes/no, true/false or case/control. The first label in each of those pairs is the event. Predictors must be numeric or binary. The report shows the binary contrasts, aligned to file A. Solvio checks for overlap in recognized matching ID fields. Different fingerprints and disjoint IDs cannot establish independence.

**Choose adjustments.** Name one to four shared variables with “adjusting for age and sex” or ask to investigate potential confounders. In the latter case Solvio screens shared field names and types for plausible baseline measures such as age or baseline scores. It uses the eligible set when there are one to four candidates. Otherwise name an explicit set. Verify timing and scientific relevance independently. A column label cannot establish that adjustment is appropriate.

**Read the comparison.** The plot shows adjusted and crude estimates with 95% intervals. Linear slopes use HC3 standard errors and t intervals. Odds ratios use logistic regression and Wald intervals. The primary contrast is the slope difference B − A or the ratio of odds ratios B/A. The approximate normal interval combines the two independent standard errors in quadrature, on the log scale for odds ratios. Small samples and sparse events can make these intervals unreliable. An interval containing the null leaves a difference unresolved.

- Compare crude estimates on all available outcome–exposure pairs and on complete rows. The next step adjusts those same complete rows. This separates row selection from adjustment. Odds ratios may change even in the absence of confounding.
- Inspect population differences on complete rows. Solvio reports the largest standardized difference among predictors, dividing the difference in means by the root mean sample variance. When continuous exposure ranges differ, it tries refitting inside their intersection. Shared ranges do not guarantee comparable distributions.
- Check how omitting each covariate changes the comparison on fixed rows. Correlations, influence flags and changes in the contrast are exploratory clues. They cannot identify a causal explanation.
- For missing adjustments, a sensitivity fit uses the cohort median or binary mode among eligible pairs, breaking ties toward the reference level. Outcomes and exposures stay observed. This single fill ignores imputation uncertainty and cannot rule out selection bias.

#### Investigate interactions, curvature and missing adjustments

> Across @project2/first.csv and @project2/second.csv, do the odds of diabetes vary with BMI after adjusting for age? Check for curvature and interactions. Verify with R.

An adjusted comparison automatically examines each exposure–adjustment interaction and a quadratic term for a continuous exposure. Each secondary model adds one centered product to the full additive model on exactly the same complete rows. For example, the BMI × age coefficient measures how the BMI slope changes with a one-unit increase in age. In logistic regression the exponentiated coefficient is the multiplier on the BMI odds ratio. The quadratic coefficient describes curvature on the linear predictor scale.

The analysis compares the **added term directly across populations**. It uses B minus A for coefficients and B divided by A for odds ratios, with approximate normal intervals on the coefficient scale. The contrast intervals use a Bonferroni correction over all planned pattern comparisons, including withheld fits. Cohort-specific intervals are pointwise. An interaction can exist in both cohorts even if the contrast is inconclusive. These exploratory checks do not replace the primary fit.

Secondary fits require at least 20 complete rows and five per parameter including the intercept. Logistic checks require five observations in each outcome class per predictor. Quadratic fits require at least five distinct exposure values. Solvio withholds the paired check if either fit is unstable or lacks support.

**Multiple imputation.** Solvio keeps only observed outcome–exposure pairs. For missing continuous adjustments, it checks for a nested pattern of observations, enough complete rows and adequate binary outcome counts. It uses 20 completions per eligible cohort with sequential predictive mean matching and five nearest donors. The seeds are 2417 for A and 9767 for B. The imputation includes the outcome, exposure and preceding adjustments. Missing binary adjustments and non-nested gaps require a different model.

Rubin’s rules combine model-based variances and between-completion variation for the additive association. Cohort intervals use Barnard–Rubin degrees of freedom. Logistic pooling takes place on the log scale. The sensitivity contrast combines independent standard errors with a normal approximation. A cohort without gaps retains its original estimate and standard error. Review donor support and the assumption of missingness at random conditional on observed variables. The imputed and complete-row intervals can also differ because the complete-row linear fit uses HC3. This check does not impute interactions or quadratic effects.

Ask “Verify these results in R” to reopen the [shared project review](lab-compute.md#verify-adjusted-models-in-r). Add “Use the browser” to the original request to skip preparing a project review.

**Export and verify.** Use **Comparison SVG**, **Study report HTML** or **Reproduce in R**. Run `Rscript --vanilla study.R first.csv second.csv` with the exact downloads in reference order. The script checks both file hashes. Review numerical warnings for secondary fits that the browser withheld. Replaying in chat checks both inputs, computed report, figure and text.

#### Test a nonlinear pattern in a second population

> In @me/training.csv, does response vary with age after adjusting for nodes? Use a natural cubic spline, show the adjusted prediction curve and validate it on @me/validation.csv.

Put the development population first (A) and an independent, previously unused population second (B). Name one to four adjustments. If you ask for adjusted prediction curves or a confounding check without naming adjustments, Solvio screens shared baseline candidates. Choose **Plan and analyze in chat** after reviewing the shared fields. Adjusted comparisons automatically check continuous exposures for curvature. Both files supply schema and coding checks. Only A supplies training rows, including the locations of the spline knots. Separate association estimates fitted in B never enter the predictions.

**Explore the graph.** Move over the curve, tap it or use the slider with the arrow keys. At each of 41 exposure values, both models predict for every complete A adjustment profile. The graph shows their averages on the outcome or event-probability scale. The shaded band gives pointwise 95% confidence intervals for the fitted spline mean at this fixed mix. Continuous responses use HC3 covariance and a t critical value. Binary responses use a delta-method normal interval clipped to [0, 1]. The band does not describe variation among individual outcomes or provide simultaneous coverage. Check whether the hypothetical profiles are plausible.

**Read the validation.** The comparator has one linear exposure term on the linear or logit scale. The natural cubic spline replaces it with three terms. Both fits use the same adjustments. The spline has two equally spaced interior knots between the 5th and 95th exposure percentiles and linear tails. Within A, Solvio repeats fitting and knot placement in each of five training folds using a fixed shuffle. It then fits both models on all complete A rows and scores both on the same complete B rows, with no recalibration. Missing-data sensitivity fits remain separate.

- Negative changes in mean squared error or Brier score favor the spline. The B interval uses paired row-level loss differences and a t approximation conditional on the fitted models. An interval spanning zero leaves an improvement uncertain. A lower error alone cannot establish the biological shape of an association.
- Solvio counts complete B rows outside any A predictor range and repeats the comparison inside those ranges. This cannot establish joint support or rule out changes in measurement and case mix.
- Training needs at least eight distinct exposures, 24 complete rows and five rows per parameter including the intercept. Logistic fits also need five observations per predictor in each class. An unstable fold withholds the internal comparison. B intervals require at least 30 rows and, for binary outcomes, ten of each class.
- Matching identifiers can reveal overlap. Solvio flags matching file fingerprints in prior analysis records in this conversation and labels reuse exploratory. It cannot identify every edited copy, use in another chat or previous examination elsewhere. Keep a new test population aside if the first comparison informs subsequent modeling.

**Reproduce the check.** Use **Prediction SVG**, **Study report HTML** or **Reproduce in R**. The R export uses `splines::ns`, fits the two models independently, and prints the predictions, intervals, cross-validation change and external errors. The optional shared worker verifies the separate cohort estimates described above. The spline check uses the downloaded R script.

### Test a proposed correction in a third population

After the two-file spline comparison, expand **Population, measurement and model checks**. Solvio compares missing measurements and prediction bias. It separates the loss gap into the difference in squared mean errors and the difference in residual variation. If removing the average errors reverses the ranking, check for a systematic offset. This diagnostic leaves the original predictions unchanged. Within the exposure range observed in A, it checks whether the models change rank when the exposure quartiles in B get the same weights as in A. This requires at least five B rows in each band and four populated bands in A. Other differences can persist within bands.

A doubling or halving of a standard deviation or a change of at least 25 percentage points in the share of whole numbers prompts a measurement check. Confirm units, assays and timing in the study dictionaries. These shifts can also arise from population differences. Solvio does not infer a conversion. An unresolved mapping in a matching dictionary review in the conversation pauses scoring.

**What Solvio proposes.** Keep the original A spline as the benchmark. In B, compare the simpler additive fit, an equal average of both predictions, an intercept correction and a positive-slope recalibration with an intercept. Binary recalibration uses log odds. Solvio estimates calibration parameters without each held-out fold and skips unstable fits. It favors the lowest average loss among alternatives that beat the original overall and in at least four of five folds. If none qualify, the leading alternative is exploratory. Solvio saves the method and any calibration coefficients fitted on all of B. This selection uses B outcomes, so it needs a fresh test.

> Test the correction on @me/third.csv

Use a separate library file in the same workspace with matching field names, units and category coding. Keep one independent observation per participant. Both B and C need 30 complete rows and at least ten of each binary outcome for this step. Check for prior use and participant overlap even if Solvio finds no matching identifiers. The software cannot verify sampling independence.

**Read the test.** Solvio reproduces the saved comparison before reading C. It scores the selected method once against the original spline and the constant mean from A. A negative paired change favors the correction. Check the 95% interval and the sensitivity check restricted to the predictor ranges seen in A. These intervals condition on the fitted models and assume independent rows. Treat any further tuning on C as exploratory and reserve another population for confirmation. The graph continues to show the original A fits.

**Reproduce the result.** The new chat entry retains all three library versions. Download the study report or choose **Reproduce in R** and run `Rscript --vanilla study.R first.csv second.csv third.csv` with your original files in that order. R repeats selection independently and stops before opening C if the choice or calibration disagrees. The third-file test runs in the browser and the exported script.

### Investigate competing explanations in chat

Spline comparisons also record three predictions about the **original spline** before opening C. Their signs come from B. They describe possible reasons for a performance difference. The choice of correction and its independent test stay separate.

| Question | Check on the fresh population |
| --- | --- |
| Is the average prediction still too high or too low? | Mean prediction minus mean observation. A reversal challenges the idea of a consistent baseline shift. |
| Does the curve work less well at the edges? | Compare spline minus additive loss in the outer exposure bands with the middle band. A positive contrast means the spline fares relatively worse at the edges. Different exposure distributions could then matter. |
| Does the difference remain after removing each model’s average error? | Compare the mean squared centered residuals. A positive value favors the simpler fit after centering. This is a retrospective diagnostic. It never changes predictions. |

The middle band runs from above A’s first quartile through its third quartile. The outer bands use the remaining values within A’s range. Both groups need at least 15 rows. Checks with no estimable variation or insufficient data are unavailable. A zero contrast in B gives no directional prediction. In C, approximate two-sided t intervals use a Bonferroni correction for three checks. The band comparison uses independent groups and the smaller group’s degrees of freedom. The other checks use paired rows. The intervals condition on the saved fits and assume independent observations. They do not cover every exploratory comparison in the study.

**Follow the evidence.** Ask in the same chat after B or C.

> Compare these explanations with published evidence and update the report.

Solvio searches PubMed for prediction model validation, then follows up on gaps using fixed methods terms. It prioritizes reversals and unresolved checks. Public queries omit file names, column names and local estimates. Review the cited passages in chat and open **Integrated research report** to export the discussion and replay record. These papers provide methodological context. They cannot confirm the cause of a local result. A missing passage leaves a question open.

If you investigated the literature before testing C, follow with “Test the correction on @me/third.csv”. Then request the literature comparison again to create an updated report with the independent checks. Solvio keeps the earlier report in the conversation.

## Check how robust a result is

After saving an analysis of your own table in chat, ask a follow-up in the same conversation.

> How robust are these results?

Solvio checks the latest supported figure on the server using its saved summaries. This works after reloading the conversation, without a new upload, model call or public search. The reply explains what changes under alternative assumptions and what would require the original data.

| Saved result | What Solvio checks |
| --- | --- |
| Survival | Reconstructs the risk sets and checks the Kaplan–Meier curve. Compares restricted mean survival at two times and flags reversals between two groups. Reports censoring by group and reviews available Cox proportionality checks. |
| Competing risks | Separates target and competing cumulative incidence at a common time. These are unadjusted first-event probabilities. |
| Random-intercept model | Estimates within-participant correlation and counts gaps. Shifts missing final measurements in opposite directions by group and estimates the shift needed to erase the fitted change. |
| Trajectory comparison | Reviews model choice, participant-level prediction error when available, and sensitivity to missing visits. Compares pooled intervals if the saved analysis includes multiple imputation. |
| Expression volcano plot | Halves the adjusted p threshold and doubles the minimum absolute log₂ fold change (uses 1 if the minimum was zero). Checks each filter and both together. Reports bounds for hits retained only in plot bins and checks pathway background coverage when available. |
| Protein abundance | Compares missing intensity fractions across groups and counts hits that meet tighter adjusted p and complete sample coverage criteria. The hit check covers up to 500 saved proteins. |

Survival comparisons use the earliest of the groups’ last times with at least ten participants at risk immediately before a recorded step. Solvio withholds the time comparison if no positive time qualifies. The restricted means use that horizon and half that horizon. They are descriptive. Missing-visit shifts are sensitivity scenarios with fixed model parameters. Molecular filters reuse saved adjusted probabilities. None of these checks reruns the underlying experiment.

> Check the literature for alternative explanations.

You can also select **Check robustness with PubMed** on a specific result. Solvio starts with the analysis type and follows up on gaps, prioritizing concerns from the checks. Up to three searches use fixed methods terms, excluding file names, measurements, gene names and study labels. The configured model screens public abstracts. Workspace search policy still applies.

The reply pairs the checks with quoted passages and identifies unresolved questions. A paper on a method cannot establish that the same mechanism explains your result. For a specific effect estimate, ask for a [quantitative comparison](#compare-estimates-with-published-studies) separately. Open **Integrated research report** for the combined evidence and **Replay JSON** to rebuild the report from its saved snapshot.

## Rerun alternatives on the original data

Save a supported chart with its settings. Then ask in the same conversation.

> Try alternative analyses on the original dataset and revise the conclusion.

Solvio chooses a check, reruns the original calculation in your browser and compares the two results. You can also choose **Test an alternative on the original data** on a particular chart. To see the reasoning first, ask “What alternative analyses would you recommend?” and follow up with “Run it”. A general question like “How robust are these results?” uses the saved summary alone.

| Saved analysis | What changes | What to look for |
|---|---|---|
| Survival or competing risks | Integrate the unadjusted survival or target cumulative incidence curve at the common horizon described above and at half that time. Recompute after omitting each participant for approximate jackknife intervals. | Compare restricted mean survival time or time lost to the target event. Two groups give a second-minus-first difference. An absolute time difference and an adjusted hazard ratio answer different questions. |
| Longitudinal mixed model or trajectory | Compare the fitted change with mean individual linear trends scaled to the same window and paired endpoint changes. Each check requires both measured endpoints, at least five participants per group and nonzero variance. | Check how many participants were excluded. Estimates can differ because the population changed. Intervals use Student t for one group or Welch for two. |
| Differential expression | Switch between Welch and moderated tests. For imported estimates or fewer than ten genes with Welch, compare BH and Bonferroni adjustments. | Check how many hits retain their direction under the same thresholds. The adjustments control different error rates. |
| Protein abundance | Subtract the observed median from each sample and repeat Welch tests with BH adjustment at 0.05. Leave missing values missing. | Check sensitivity to sample offsets. Centering may also suppress a real global change. |

These are exploratory checks on the same observations. Agreement cannot establish independent replication. Molecular comparisons require the same testable features in both analyses. The original stays in chat. Use **View original analysis** to revisit it or **Download comparison** to keep the methods, results, revised conclusion and input fingerprint as Markdown.

The check uses one original file. Solvio reopens a pinned library version when available. For a local file no longer in the tab, select it again when prompted. Solvio checks the file fingerprint and reproduces the saved result before proceeding. If a chart was saved without settings, reopen the data and save the chart with settings. Synthetic examples, pipeline results and external validation datasets are excluded.

No model, public search or compute runner is needed for this comparison. The browser sends the question, original reference, input fingerprint and aggregate results to the workspace. The server recomputes survival checks from saved risk sets and checks longitudinal summaries and molecular counts for consistency. It cannot independently reconstruct individual measurements from those summaries.

## How Solvio chooses where to calculate

Describe the result you need in chat. For a CSV or TSV, you can attach the file first or ask first. Check the columns, units and exclusions. Use **Review settings** to change them before running. The following requests use rules in the browser to match the goal to a supported calculation.

| Research request | What to expect |
| --- | --- |
| “Using this table, summarize cholesterol, compare cholesterol by arm, then plot cholesterol versus age.” | Review all three steps together. Run them in the browser and inspect the group summaries and scatter plot. The automatic match requires every step and column to resolve. |
| “Estimate the median cholesterol with a 95% bootstrap confidence interval.” | Review a built-in Python script and run it in the browser with Pyodide. |
| “Does CRP differ by treatment arm in my CSV? Check for confounding and compare adjusted models.” | [Compare adjusted models](#compare-adjusted-models-in-chat), separate changes in sample from changes in adjustment and inspect a unified report. |
| “Investigate whether CRP differs by arm in my CSV. Check sensitivity and prepare a report.” | [Run an exploratory investigation](#investigate-a-table-in-chat) with a profile, primary fit and sensitivity check in this browser. |
| “Profile my dataset for missing values and outliers.” | [Review coverage and distributions](#explore-a-new-table) across eligible fields. |
| “Explore CRP by arm in my CSV.” | Compare means and uncertainty across independent groups. |
| “Is the relationship between CRP and age nonlinear? Show diagnostic plots.” | Compare predictions from a line and a quadratic and examine the residuals. |
| “Regress log(Ozone) on Temp, adjusting for Wind and Solar.R.” | [Review a built-in Python regression](#check-a-regression-in-a-container) and compare its coefficient intervals with an independent browser fit. |
| “Estimate the median cholesterol with a 95% bootstrap CI in the background.” | Solvio checks the installed [container runner](bootstrap-pilot.md). You can also specify “in Podman” or “in Docker” to require that engine. |
| “Estimate the mean cholesterol with a 95% bootstrap CI and include a histogram.” | The additional plot requires the [Seaborn image](analysis-environments.md). If the runner is unavailable, you can review a browser alternative that produces the interval plot alone. |
| “Track walk distance on days 0, 14, 28 (±2 days). Compare day 28 with baseline.” | In a local project chat, use one row per visit with columns such as `participant_id`, `study_day` and `walk_distance`. Solvio checks coverage and proposes a mapping locally. Review it before saving grouped visits to the project. |

**What leaves the browser?** Checking container availability sends no rows. Reviewing the job sends settings, counts and fingerprints. Only after run approval does Solvio send the projected numeric input to the server. For matched pairs, participant identifiers stay in the tab. You can [replay a completed bootstrap calculation](bootstrap-pilot.md#test-the-complete-chat-workflow) in browser Python. Matching outputs establish reproducibility of the same calculation. You still need to check the sampling design and assumptions.

**Execution limits.** The bootstrap templates cover a mean, median or mean paired change with 2–2,000 complete observations or pairs. Edited scripts are for export. Both runtimes enforce the same input limits. A [project visit workflow](hpc-testing.md#explore-longitudinal-visits) accepts up to 10,000 rows for 2,000 participants, subject to file and saved-input limits. After saving you can calculate a temporary browser preview or approve a configured local Nextflow run. Solvio can’t run arbitrary pipelines or submit jobs to an institution’s Slurm cluster from chat.

## Try statistics in chat

Start with a synthetic file below. On GitHub, open the CSV and choose **Download raw file**. Drop the file into chat and type a question in **Ask about this table**. Press **Send** to calculate and save the result in chat. Each row in these examples represents a different fictional participant or monitoring station.

| Download | Ask Solvio | Check the result |
| --- | --- | --- |
| [Treatment arms and CRP](examples/synthetic-crp.csv) | Does CRP differ by treatment arm? Include a plot and a reproducible report. | Of 24 participants, 23 have a measurement. The mean is 3.3 mg/L in A and 3.9 mg/L in B. The box plots show the distributions. |
| [Air quality](examples/synthetic-air-quality.csv) | Is ozone concentration associated with temperature? | Of 16 stations, 14 have both measurements. Pearson r is about 0.909 and Spearman ρ is about 0.921. Select a point to inspect ozone in parts per billion and temperature in °C. |
| [Air quality](examples/synthetic-air-quality.csv) | Analyze my dataset and prepare a report. | This file has exactly two numeric measurements. Check that Solvio proposes a scatter plot and correlations. For a wider table, name the outcome and comparison you want. |
| [Treatment arms and CRP](examples/synthetic-crp.csv) | Regress CRP on treatment arm, adjusting for age and BMI. | Check the reference arm and the adjusted estimate. See [why the sample size changes](#adjust-for-multiple-variables). |

Choose **Study report HTML** to keep a standalone report with a static figure. **Reproduce in R** downloads a script to run against the original file. The scatter plot and adjusted model also offer **Scatter SVG** and **Coefficient SVG**, respectively. If you used the manual controls, [save the chart and settings](research.md#bring-a-result-to-chat) before closing the analysis. Keep the original CSV for replay.

## Compare measurements in chat

Ask “Does CRP differ by arm in my CSV? Include a plot and a reproducible report.” Choose the table when prompted. You can also drop a CSV or TSV into the conversation first and ask the question below the table. For an association, try “Is CRP associated with age?” Use the column names in your file.

Solvio matches the question to column names and types in your browser. Check the columns, contrast direction and included row count. The button instructions below apply when you choose **Review settings**. If a name is ambiguous, choose the column you intended. The calculation uses all complete rows for the selected pair. Blanks, NA, N/A and NULL are missing. Confirm that these markers fit your dataset.

- **Two independent groups.** Choose **Confirm independent rows and run** for a continuous outcome. The second group encountered in the file is compared with the first. The [Welch test](https://www.itl.nist.gov/div898/handbook/eda/section3/eda353.htm) uses separate variances and reports the mean difference, 95% confidence interval, degrees of freedom and two-sided p-value. Inspect the box plot for skew and outliers. Each group needs at least two measured values and nonzero variation. Rows without a group label appear separately in the figure and are excluded from the contrast.
- **Uncertain independence.** Choose **Summarize only**. Solvio limits the comparison to summaries when it detects repeated or missing participant IDs, indicators of clustering, or more than two groups. Unrecognized identifiers and hidden dependence can escape detection. Check the sampling unit yourself.
- **Two numeric measurements.** Choose **Run analysis** for a scatter plot and descriptive Pearson and Spearman correlations on the same complete pairs. Select points to inspect values. Ties receive average ranks. This analysis does not account for time trends, repeated measurements or confounding.

These are single, unadjusted comparisons. Do not use them for subset-specific, paired, multivariable or causal questions. Changing columns and rerunning is exploratory. There is no correction for testing several hypotheses.

**Study report HTML** includes the figure, estimates, limitations, settings and, when available, SHA-256 fingerprints. **Reproduce in R** downloads a base R script. Run `Rscript --vanilla study.R original.csv` with your original CSV or TSV. The script recalculates the estimates. Figure styling and quartile conventions may differ.

In the reviewed workflow, choose **Save chart and settings** to keep the interactive result and enable **Reproduce analysis** after reloading the chat. The original file stays in the browser. Grouped plots store labels and aggregates. Scatter plots store the individual plotted pairs, up to 3,000 pairs within the chart size limit. Review the disclosure before saving. Keep the unchanged original file for verification.

## Explore a new table

Attach a CSV or TSV in chat. You can also ask first and attach it at the prompt. Use the column headers and put the outcome first. Solvio checks your question and column types locally. You do not need to select a model for the statistical calculation.

| Ask in chat | How to read the result |
| --- | --- |
| “What stands out in my dataset?” | Check the missing count and percentage for each column. Inspect a field for its distinct count, median, quartiles and range. Flags count values more than 1.5 interquartile ranges outside the quartiles. Investigate flagged values before removing any. |
| “Explore CRP vs arm in my CSV.” | A category, a binary predictor or a recognized group header leads to independent group comparisons. The dots and bars show group means and individual 95% t intervals. Use the contrast table to check the direction of each difference, its interval and the Holm-adjusted p-value. |
| “Explore CRP vs age in my CSV.” | A continuous predictor leads to a comparison of linear and quadratic fits. The upper panel shows both fits over the observed predictor range and observed means in ordered bins. The lower panel shows mean residuals. Positive residuals indicate underprediction. Inspect each bin for exact values and counts. |

**Choosing the design.** Before running, check the proposed method and the role of each field. For numeric group codes, you can explicitly ask “Compare CRP across dose in my CSV.” For curvature, ask “Is the relationship between CRP and dose nonlinear?” Use **Back to table** or **Revise question** to change the request. An ambiguous column, an entire group missing its outcome or signs of repeated observations can stop a comparison. Confirm that rows are independent. Use a separate design for repeated measures or covariate adjustment.

**Coverage and limits.** The profile includes up to 30 columns after skipping likely identifiers. Blanks, NA, N/A and NULL count as missing. Fields containing nonnumeric entries or leading zeros can be treated as categories. They receive coverage and distinct counts. Comparisons and curves require a continuous outcome and use complete pairs. Two to eight groups are supported, each with at least two observations and nonzero variation. Welch tests are two-sided. Holm correction covers all pairs. The 95% intervals are unadjusted for multiplicity. Curves require 12 complete rows and five distinct predictor values. All fits use individual rows. Only the display uses bins, which can split tied predictor values in file order.

**Prediction error.** Leave-one-out root mean squared error (RMSE) estimates how far predictions miss withheld observations in outcome units. Smaller is better for this sample. A modest reduction is weak evidence for adding curvature. The comparison does not validate predictions in a new population. Binned residual means can hide extreme observations and patterns of unequal variance.

**Running and saving.** With the optional [personal analysis runner](bootstrap-pilot.md#start-the-pilot-on-macos), review the Python and approve the projected input. Column labels stay in the browser during computation. Categories become numeric codes. Profiles retain missing markers. Inputs are limited to 10,000 rows and 240,000 characters of projected JSON. The browser independently checks coverage and numerical results before showing a container figure. When a compatible runner is unavailable, **Calculate in browser only** produces a local calculation without the second check. Save the figure to ask about a selected field, group, contrast or bin. Select a contrast in the pairwise table, then choose **Ask about selection** to discuss its estimate and adjusted p-value. Saving includes column labels, group names and summaries. Ranges and small groups can reveal individual values.

Use **Diagnostic SVG** for the figure and **Study report HTML** for the methods, figure and tables. Container runs have the same [program and input download options](#check-a-regression-in-a-container) as regression. Keep the numeric input separately.

## Investigate a table in chat

Ask “Investigate whether CRP differs by arm in my CSV. Check sensitivity and prepare a report.” Attach a CSV or TSV when prompted. You can also attach it first and ask “Is Ozone associated with Temp? Run sensitivity checks and prepare a report.” Substitute your column headers. The investigation runs locally, without a model or container.

1. **Check the question.** Confirm the outcome and predictor shown in chat. For a relationship between two numeric measurements, name the outcome first. With an ambiguous request such as “Investigate unusual findings in my dataset,” name the columns or choose **Review settings** to assign the two roles. It does not search across pairs for the smallest p-value.
2. **Inspect the primary result.** All complete pairs contribute, including flagged observations. Review the [design and coverage limits](#explore-a-new-table) above. For groups, inspect the mean differences, individual confidence intervals and Holm-adjusted p-values. For a continuous predictor, inspect the linear slope with its HC3 robust interval and compare leave-one-out prediction errors. The slope summarizes a straight line and may miss curvature.
3. **Check what changed.** Expand **Data quality** for distributions across the entire table. The sensitivity check uses complete rows. It checks the outcome separately within each group, or checks both measurements for a continuous predictor. A value below Q1 − 1.5 IQR or above Q3 + 1.5 IQR flags its row. A value can stand out within a group and look ordinary in the pooled profile.
4. **Review the sensitivity refit.** Solvio omits all flagged rows in a separate calculation. If none cross those limits, it omits the single row with the greatest absolute influence on a group mean or the highest Cook’s distance in the quadratic fit. File order breaks ties. Review changes in direction, adjusted comparisons or model ranking. If a group would lose necessary variation or too few observations remain, the report explains why the refit was withheld. The original result stays visible.
5. **Keep the analysis.** Download **Study report HTML** for the results, methods, figures, settings and fingerprints. **Reproduce in R** recalculates the two fits with base R. Run `Rscript study.R original.csv` with the original CSV or TSV. In the reviewed workflow, choose **Save investigation to chat** to retain the interactive primary plot, profile, sensitivity check and replay settings. A saved profile includes labels, ranges and aggregates. Small groups and differences between fits can expose individual values. Check a profile before you share it.

After saving, ask “Change the predictor to Wind” or “Change the outcome to CRP.” Solvio checks the previous result and previews a new investigation using the same file in the tab. Review and save the revision to keep both results. After reloading, use **Reproduce analysis** with the unchanged original file. The browser checks the file, recalculated result and saved chart.

This workflow considers one continuous outcome and one predictor at a time. Confirm independent observations and inspect missing data. Robust intervals do not correct for repeated measurements. A flagged point may be a genuine observation. An exploratory refit can reveal dependence on a few rows, but cannot justify deleting them or establish causality. See the [public data checks](../benchmarks/first-use.md#investigating-a-table-in-chat).

## Compare estimates with published studies

After saving an analysis of your data, ask in the same chat

> Compare this estimate with published studies on smoking and birth weight. Investigate conflicting findings.

Use the public exposure and outcome for your study in that order. You can also ask “Does this estimate agree with the published literature?” and review the proposed labels before the search. When you supply both public terms, the search can start immediately if workspace policy and your review settings permit it. The workspace needs PubMed access and a configured screening model. The search uses public terms and the model screens abstracts. This comparison keeps your dataset rows out of both requests. The saved result and replay file can include variable names and group labels. Review them before sharing.

Solvio compares the primary estimate from a saved linear or logistic regression, a Cox model without competing events, a single linear random-intercept trajectory, a two-group Welch comparison or a paired scatter plot. Pearson is the default for correlations. Ask for Spearman by name to compare rank correlations. For a data library investigation, ask explicitly about comparability, support, conflicting evidence or effect sizes to compare the first predictor in linear, participant-clustered, logistic or Cox regression. Synthetic examples and pipeline results are excluded.

The investigation runs up to three searches. If evidence is sparse, Solvio looks for the method and then for passages linking the two concepts. If the intervals point in opposite directions, it can look for the study design mentioned in the abstract or check sensitivity analyses and confounding. The report identifies new estimates from each follow-up. Repeated records do not count as independent confirmation.

Each numerical candidate needs a labelled estimate and an adjacent 95% confidence interval in a passage linking the two concepts. Check the quotation, especially the units, reference categories, endpoint, adjustment and study population. A different effect measure, an unconfirmed group order or a change from the saved labels to public aliases can prevent a directional comparison. Pearson intervals use a Fisher approximation when available. Spearman estimates stay descriptive without a saved interval.

**Opposite interval directions** means the two intervals lie on opposite sides of one for odds or hazard ratios, or zero for slopes, correlations or differences. This is a prompt for review. It does not establish a contradiction, test heterogeneity or pool effects. Abstracts frequently lack enough detail for comparison. [See the retrieval checks and limitations](investigation-evaluation.md#statistical-evidence-comparisons).

Open **Integrated research report** in chat to inspect the search history and citations. **Replay JSON** preserves the retained evidence and saved estimate for offline report verification. Reproducing the underlying analysis still requires the original data and analysis settings.

### Which studies support our result?

After saving a supported analysis, ask in the same conversation

> How comparable are our findings to published studies on glucose and score? Our cohort included adults. We measured glucose in mg/dL. We defined glucose as fasting glucose. Which studies support or challenge our result?

Replace the two public terms with your exposure and outcome. Add short statements about your cohort and measurements when the saved labels lack that information. Solvio can recognize some explicit descriptions, including “We enrolled children” and “We measured birth weight in grams.” Check **Local comparison** to see what it understood. Population and measurement statements are supplied by the researcher. Solvio does not verify them against participant records.

The comparison uses the saved fit's primary contrast and adjustment variables when available. It looks for population wording, exposure definitions, measurement units and adjustment lists in each numerical passage and explicit methods sentences from that abstract. Open the cited record to check the wording. A paper can describe several models. A statement about adjustment in one alone cannot supply the missing variables for another. A detected difference in adjustment can direct the next search toward confounding or sensitivity analyses.

The first section groups cited findings by provisional support, challenge, unresolved direction or comparability review. For example, an odds ratio interval entirely below one can challenge the direction of an interval above one. If one model controls for different factors, or one exposure is measured per ten units, Solvio can hold that comparison for review. Compare the eligibility criteria, units, reference group and timing of potential confounders before interpreting a difference. The report lists details it could not verify. Matching words cannot establish that the populations are interchangeable, the exposure was measured equivalently or the model controlled confounding.

This is a rule-based reading of retained passages. It can miss synonyms, complex recruitment criteria, units in footnotes and changes in coding. It neither converts coefficients between scales nor estimates a causal effect. The saved report includes the local comparison details. Review it before sharing. [See how these checks were tested](investigation-evaluation.md#study-comparability-checks).

### Rerun analyses to investigate a disagreement

After saving a supported analysis, ask in the same chat

> Compare our result with published studies on glucose and score. We measured glucose in mg/dL. Investigate disagreements and rerun the analysis to test possible explanations.

When the saved and published 95% intervals lie on opposite sides of the null, Solvio looks for differences it can test. It uses up to three eligible abstract estimates, each linked to a PMID and source passages. Estimates held for conflicting wording, ambiguous models or uncertain reference coding cannot trigger these checks. Supplemental full-text selections stay separate. The model cannot supply executable code.

**What could explain the disagreement?** appears below the comparison when a supported check is available. Solvio verifies the original input fingerprint, saved settings, numerical output and chart before refitting in the browser. A file still available in the current chat or a pinned library version can run automatically on the latest comparison. If you reopen a chat with a local upload, choose the unchanged file inline. Solvio leaves the original analysis intact.

Each check changes one feature. Other study differences can remain.

| Reported difference | What Solvio tests |
| --- | --- |
| Explicit age band in years | Restricts complete observations to an inclusive range using one integer age column. A column named `age` is assumed to be in completed years. |
| Result explicitly for female or male participants | Uses a separate `sex` column with explicit female and male values. No codes or gender labels are inferred. A sex adjustment constant in the subset is omitted. |
| Different named adjustment set or crude model | Matches up to four eligible covariates by name. Refits both specifications on the same rows when new variables have missing values. Check timing and potential mediators before interpreting a shift. |
| Explicit exposure threshold | Tests a reported greater-than or greater-than-or-equal cutoff with matching units against the remaining observations. This changes the contrast from a slope to a group difference. |
| Measurement scale | Refits supported positive unit conversions and increments, checking the new coefficient or odds ratio and its bounds against the mathematical conversion. A positive scale change cannot reverse direction. No mass-to-molar conversion is inferred. |

The panel shows sample sizes, intervals, changes in direction and failed checks. A reversal suggests a possible explanation. It does not establish a cause, demonstrate a subgroup interaction or resolve unmeasured confounding. The intervals are exploratory and have no multiplicity correction. These checks exclude pooled imputation, three-cohort transport studies and analyses executed directly in storage.

**Survival.** For a single cohort with a numeric primary predictor and ordinary Cox regression, ask “Compare our result with published studies on performance and death. Could population differences or adjustment explain the disagreement?” Solvio keeps the event codes, time origin and censoring fixed. It can restrict baseline age or sex and refit with named numeric baseline covariates. When proportional hazards checks flag a problem or are unavailable, the panel withholds a reversal conclusion. Competing risks, time-dependent effects and grouped survival contrasts need separate review.

**When a paper suggests a check but the contrasts differ.** For a crude Cox fit, Solvio can show **How sensitive is this result to adjustment?** in chat. A retained abstract must mention both search concepts and explicitly describe adjusting for age and sex with a hazard ratio and confidence interval. If no direct refit takes priority, Solvio tries just those two factors. It assumes a unique age column in years and a separate sex column coded 0/1. Check the coding and baseline timing. Missing values in either field remove the same participants from both fits. Both models use the original event and censoring rules.

Read the cited methods passage before interpreting a change. The paper may have measured a different exposure or included additional factors. The comparison cannot establish confounding. The integrated report records the rationale. **Download sensitivity checks** saves the actual local refit, original fit, diagnostics and fingerprints separately. The local supplement stays on your device.

**When a search comes up empty.** If a targeted PubMed method search finds zero records with both concepts in the title, the next available search can look for both concepts and confidence interval wording across titles and abstracts. The public concepts, search limit and criteria for accepting numerical comparisons stay the same.

**Repeated measurements.** For a table with participant ID, year and distance, ask “Fit a longitudinal random intercept model for distance by year.” Follow up with “Compare our result with published studies on year and distance. Investigate disagreements.” Solvio compares a single linear slope per time unit with explicitly labelled changes per matching unit. It keeps all visits for selected participants, checks that the visit schedule is preserved and counts participants. An explicit complete-visit result can trigger a separate complete-visit fit. Loss to follow-up can bias that subset. Nonlinear trajectories and differences between arms require separate review.

**Two cohorts.** Attach a training CSV or TSV and ask “Regress score on dose adjusting for weight, then validate on a second cohort.” Supply a separate validation file when the composer requests it. Use the same column names, units and category definitions. Ask “Compare our result with published studies on dose and score. Investigate disagreements.” An eligible conflict with the training estimate triggers separate refits using the same proposed changes. Solvio checks the original prediction result before using validation outcomes to estimate new associations. These are exploratory analyses. Keep a fresh cohort for any subsequent confirmatory test.

A shared reversal requires the same check and source, with opposite intervals before and after the change in each cohort. A cohort that already agrees with the publication cannot count as a reversal. The download records both fingerprints and the validation baseline. After reopening the conversation, supply both unchanged local files if needed.

Use **Download sensitivity checks** to save the text supplement with the integrated report. It includes settings, fingerprints, source passages and refits. Local refits stay in the browser and are excluded from the server's replay JSON and model context. Review the supplement for sensitive labels before sharing. [Verification and limitations](investigation-evaluation.md#disagreement-refits).

### Check adjusted estimates and subgroups

> Compare this estimate with published studies on diabetes and mortality. Investigate conflicting evidence and check the adjusted results by subgroup.

This is part of the same chat investigation. When the workspace uses NCBI for PubMed and permits automatic PubMed Central reads, Solvio can look up two linked papers in one request. It prioritizes possible disagreements and subgroup evidence. Include “abstracts only” to skip the archive. A missing link, inaccessible paper or unsupported table layout can leave only the abstract available.

**Additional estimates for review** shows selected results from abstracts, Results passages and statistical tables. For each table entry, check the paper, table number, body row, heading and printed values. A row can show both crude and adjusted results. The comparison identifies the selected column and preserves the surrounding row. A numbered model can require checking the footnotes to learn which variables it included. Solvio leaves the adjustment unclear when it cannot establish it from the labels.

Solvio checks the article identifiers and extracts the effect and 95% interval from the same passage or row. A model selects candidate IDs and can copy subgroup wording. The software reads the numbers from the source again when producing the report. These checks establish what was printed. A researcher still needs to verify that the exposure, population, outcome, follow-up and adjustment set answer the question. An estimate for one subgroup cannot establish an overall effect or a difference between subgroups.

The archive receives linked public article IDs. The additional model call uses public search concepts and selected public text. The private analysis rows and coefficient stay out of this call. The replay file includes the retained passages and table cells so Solvio can repeat the checks without another model call. [See validation and coverage limits](investigation-evaluation.md#checking-full-text-estimates).

## Check a regression in a container

In a personal chat, attach a CSV or TSV and ask “Is log(Ozone) associated with Temp after adjusting for Wind and Solar.R?” You can also ask first, for example “Use Podman to regress log(Ozone) on Temp, adjusting for Wind and Solar.R. Show a sensitivity plot.” Substitute your column names. A request for Python, a container or a supported transformation selects this workflow. No model call is required.

1. Check the model and missing rows. The first predictor is the exposure of interest. Solvio treats every predictor as numeric. Use a continuous outcome and one to five predictors measured on independent observations. Repeated measurements, interactions, automatic coding of categories, filters and weights are outside this workflow.
2. Select **Review the Python program** to inspect the program. Solvio builds it from the selected columns, transformations and adjustment set. The server reviews column positions, transformations, counts and fingerprints. The program uses positional names such as `v0` for the outcome. Headers and question text never become executable code. You can download the program and **Numeric input** before running. Protect the numeric file like the original data.
3. **Approve, run and save figure to chat** sends only the complete numeric rows in model order with the signed approval. It saves the checked coefficient plot, summary, column labels and a run reference in this thread. **Approve and run without saving** lets you check the preview first. If the [local runner](bootstrap-pilot.md#start-the-pilot-on-macos) is unavailable, **Calculate in browser only** gives a clearly labeled single fit without container verification.
4. Inspect the coefficient and its 95% confidence interval. HC3 changes the uncertainty calculation to allow unequal variance. For adjusted models, compare the unadjusted fit and the fits omitting one adjustment at a time. All fits use the same rows, even if a missing value was in an omitted column. With one adjustment, omitting it gives the unadjusted fit. A stable estimate cannot establish independence, absence of confounding or a causal effect.
5. Download **Coefficient SVG** or **Study report HTML** from the saved result. **Python and run JSON** retrieves the original program, column mapping, image details, fingerprints and numerical results from the same local runner for 24 hours, subject to owner access and a matching program version. Keep your own copy. The download excludes the numeric rows. Keep **Numeric input** separately for replay. The saved plot and report remain available when the runner record expires.

`log` and `ln` use natural logs. `log2`, `log10` and `sqrt` are also supported. Interpret coefficients on the displayed scales. A change in ln(Ozone) is in log units. Inputs are limited to 10,000 rows, at least five more complete rows than predictors, and 240,000 characters of numeric JSON. Invalid transformations on complete rows, constant predictors and unstable fits stop the calculation.

The offline container fits least squares with an intercept using singular value decomposition. The runner checks the fitted slopes against the submitted measurements. The browser independently fits the model by QR decomposition and compares the row count, all full-model slopes and every plotted interval before displaying a container result. A discrepancy withholds the result. An operating-system error or timeout permits one retry with identical input. A lost status response triggers another check of the same job. Keep the tab open and use **Reconnect to run** if needed. A rejected or expired review requires fresh approval.

### Recover a saved program and its input

Open **Replay files** under a saved container result in chat. Use the original account or guest session with the same runner within 24 hours. Keep a copy of the run JSON for column names, transformations, category codes, image details, file fingerprints and estimates. The record excludes numeric rows.

- **Download analysis.py** checks the program fingerprint against the saved result. A dual-language run includes the R code inside this file.
- For an input from the personal library, **Recheck in browser** retrieves the exact file version under current access controls and recalculates the estimates locally. **Recheck and download numeric input** repeats the checks and saves `measurements.json`.
- For a table originally attached from disk, select that same CSV or TSV under **Original table for replay**. Solvio checks it locally and downloads the numeric input if it matches.

The browser checks the original bytes, column assignments, group ordering, exclusions, numeric input fingerprint and saved estimates. A new version with identical headers cannot substitute for the original. The check makes no new container submission or model call. It verifies that the inputs reproduce the recorded calculations. It cannot establish the appropriateness of the model.

Protect `measurements.json` as study data. To repeat the calculation separately, use the recorded analysis environment with the same dependencies and feed that JSON to the program on standard input (`uv run --no-sync analysis.py < measurements.json` in a matching uv environment). Runs with R checks also require the recorded R version on the path. Review code and follow local data rules before executing it. If the runner record expires, the saved plot and report remain in chat but Solvio can no longer retrieve the program or reconstruct its input there.

### Verify a regression with R

> Use R to regress cholesterol on age adjusting for BMI in @me/measure.csv#v1.

Use **Review Python and R** to inspect the two programs. The [optional personal runner](bootstrap-pilot.md#add-base-r) executes Python and base R in the same isolated container after approval. A request for this check stops if R is unavailable. You can select a file from **Files** or attach a CSV or TSV. The limits above apply. Library files must fit the 1 MiB browser limit.

Python uses singular value decomposition and R fits the model with `lm`. R recomputes the transformations, slopes, conventional and HC3 intervals, and sensitivity fits. The runner compares their values and the browser checks both against its own fit. Missing checks and discrepancies block the plot. All three use the same projected rows. Agreement tests the computations. It cannot detect a misidentified variable, a mistaken study design or bias from dropping incomplete observations.

Choose **Python, R and run JSON** in the saved result for the program with embedded R, image ID, R version, and both sets of estimates. The `r_values` sequence contains the complete count, full-model slopes and then each plotted estimate with its lower and upper limits in figure order. Save the numeric input separately. Replay requires `Rscript` on the Python environment's path.

### Check group comparisons in Python and R

> Use R to compare mean weight by group in @me/plants.csv.

In a personal chat, use an attached CSV or TSV or a version from your personal [data library](data-library.md). Choose a continuous measurement and a column defining 2–8 independent groups. Each group needs at least two complete observations with variation. Check independence and the meaning of group labels. Solvio uses rows with both columns recorded and stops if a group would disappear. Missingness can still bias the comparison.

Review the group order, exclusions and numeric codes, then select **Review Python and R**. **Approve, run and save figure to chat** sends the two-column numeric projection to the [optional local runner](bootstrap-pilot.md#add-base-r). Headers and the original group labels stay out of the program. Approval is required for execution. Solvio withholds the result if the R check is unavailable or disagrees.

The browser, Python and base R each compute group counts, means, standard deviations, individual 95% intervals and every two-sided Welch comparison. The checks include raw p-values and Holm adjustment across the full set of pairs. An individual interval can exclude zero even when the adjusted p-value is above 0.05. Review the displayed direction of subtraction and all pairs in the figure table before interpreting a difference.

Save **Numeric input** separately and protect it as study data. **Python, R and run JSON** retrieves the original program, labels, runtime and numerical results for up to 24 hours under the same conditions as regression. In `r_values`, the complete row count comes first. Each group contributes its count, mean, lower and upper interval limits and sample standard deviation. Each pair contributes its mean difference, lower and upper limits and raw p-value. The adjusted p-values follow in that same pair order. [See the public dataset check](investigation-evaluation.md#welch-tests-and-multiple-comparisons).

### Compare linear and quadratic fits with R

> Use R to compare linear and quadratic fits for Volume versus Girth in @me/trees.csv.

Put the continuous outcome first and the predictor second. Use an attached CSV or TSV or a personal library file with at least 12 independent complete rows and five distinct predictor values. Check the units, exclusions and column order. Select **Review Python and R** to inspect the generated program before approving the two-column numeric projection for the [optional personal runner](bootstrap-pilot.md#add-base-r).

The figure shows both fits and average residuals in predictor bins. A consistent bend in the first set of residuals can motivate a quadratic fit. Compare the leave-one-out root mean squared errors (RMSE) in outcome units. Lower error means predictions were closer on average when each row was held out in turn. A small difference can arise by chance. This comparison cannot establish the shape of the underlying relationship or validate forecasts, extrapolation or performance at another site. Repeated observations from one participant require a different validation design.

The browser checks the coefficients, errors, ranges and diagnostic bins against Python and R. Missing checks or disagreement block the result. Save **Numeric input** separately for replay. In **Python, R and run JSON**, `r_values` starts with the complete count. Each bin contributes its count, mean predictor, mean outcome and mean residuals for the line and quadratic. The final ten entries are the predictor and outcome means, mean squared centered predictor, line slope, linear and squared terms of the centered quadratic, both RMSEs and the predictor limits. [Compare with literal held-out refits](investigation-evaluation.md#linear-and-quadratic-predictions).

## Compare adjusted models in chat

Ask “Does CRP differ by treatment arm in my CSV? Check for confounding and compare adjusted models.” Attach the [synthetic CRP table](examples/synthetic-crp.csv) or use your own CSV or TSV and substitute its headers. You can attach the table first. To specify the adjustments, ask “Investigate whether CRP differs by treatment arm, adjusting for Age and BMI.”

1. **Review the design.** Check the outcome, primary predictor, event and reference levels. When no adjustments are named, Solvio suggests recognizable baseline measurements and possible factors such as age, smoking or study site using headers and column types. If there are more than four candidates, choose a subset yourself. Suggestions can miss relevant fields. Confirm timing and a plausible shared cause using your study design. Avoid adjusting for effects of exposure or common consequences of other variables.
2. **Choose Confirm design and compare models.** The browser fits linear regression for a continuous outcome or logistic regression for a two-level outcome. Check independent observations and additive, linear predictor terms. Numeric codes with more than two levels enter as continuous measurements. Use one to four numeric or two-level adjustments. The [linear](#adjust-for-multiple-variables) and [binary](#model-a-binary-outcome) model limits apply.
3. **Read the comparison plot.** Expand **Compare models and inspect each adjustment**. The primary estimate always refers to the same predictor. Adjusted and unadjusted fits use the rows complete on *all* selected variables. With multiple adjustments, each **Add** row uses one of them alone. The second table shows the result of dropping each one while retaining the others. ΔAIC subtracts the full model’s Akaike information criterion from each fit on the same rows. Negative values favor the alternative on this criterion. Solvio retains the reviewed model regardless of fit ranking.
4. **Investigate competing explanations.** Open **Competing explanations, sensitivity and methods**. Compare the unadjusted estimate on all available pairs with the one on complete rows when adjustment variables have missing values. A separate refit removes the observation with the largest Cook’s distance. The primary analysis retains it. An unstable sensitivity fit stays unresolved. Inspect the residual plot, changes in direction, uncertainty and predictor overlap. Correlation and changes in estimates cannot determine which variables cause confounding. Conditional and marginal odds ratios can differ even without confounding.
5. **Keep a reproducible report.** Download **Study report HTML** for the methods, estimates, checks, figure, comparison tables, settings, fingerprints and R code. Export an SVG or run **Reproduce in R** with `Rscript --vanilla study.R original.csv`. Choose **Save chart and settings** to keep the interactive comparison in chat. Ask “Refit without age” to recompute with a new complete sample. Keep the original file for replay after reload. The file and residuals stay in the browser. Saved labels, ranges and differences between fits may still reveal information about individuals.

The [public data checks](../benchmarks/first-use.md#comparing-adjusted-models) cover calculation and replay. Interpretation requires study-specific judgment.

## Check interactions and curvature

Ask “Does weight predict low in my dataset adjusting for age and smoking? Investigate interactions, nonlinear effects and subgroup differences.” Use the headers in your file. Confirm the outcome, event, predictor, adjustment set and independent rows. If you ask for an adjusted regression and add “Look for unexpected patterns”, Solvio proposes both checks. You can also ask about a saved adjusted regression in the same conversation.

- “Does the effect vary by smoking?” uses the exact name of an existing adjustment. Solvio checks the primary predictor with **each** reviewed adjustment. A missing or ambiguous name stops the revision.
- “Could that relationship be nonlinear?” adds a quadratic check on the primary predictor.
- “Check for interactions and nonlinear effects and update the report.” combines both. Solvio verifies the earlier result, repeats the calculation and keeps previous checks in the family. Choose **Save revision to chat** to keep both versions. After a reload, supply the original file again.

**Read the figures together.** The first preserves the additive fit. The [held-out comparison](#refine-a-model-in-chat) checks the combined model. The conditional effects figure shows the estimated primary association at both observed levels of a binary modifier or at the first and third quartiles of a numeric variable. Numeric variables stay continuous. For curvature, the points show the local slopes at the primary predictor’s quartiles. A binary primary predictor gives a contrast between levels and cannot support a separate squared term. For logistic models the conditional effects plot uses log odds, with zero as the null. Use **Inspect check** for the coefficient, pointwise 95% intervals, raw and Holm-adjusted p-values and influence check. The HTML report includes every check. **Conditional effects SVG** exports this figure when at least one fit succeeds.

**Interpret differences carefully.** Each separate check adds one product or squared term to the entire adjusted model on the same complete rows. A product tests whether the primary association varies with a modifier. Finding a small p-value in one subgroup and a large one in another cannot answer that question. The quadratic check can miss other nonlinear shapes. Separate signals can reflect the same pattern. The checks do not estimate their independent contributions.

**Review safeguards.** Solvio keeps withheld terms in the planned family of up to five checks. It uses two-sided t tests for ordinary least squares and Wald tests for logistic regression, with Holm adjustment at 0.05. It repeats the family after omitting the row with the largest Cook’s distance in the additive fit. The report flags signals that lose support or reverse direction. Pointwise intervals have no multiplicity adjustment. Correction applies within this family only. Additional decisions, outcomes and repeated searches can still generate chance findings. Seek independent confirmation.

The browser withholds checks with fewer than 30 complete observations, unstable fits, inadequate variation or inadequate overlap. A numeric evaluation variable needs five distinct values and different quartiles. A binary grouping needs ten rows per group. Crossed binary predictors need five rows per cell. Logistic checks also require five events and five non-events per slope overall and at least five of each in every checked group or cell. These are screening rules. They cannot guarantee power, valid model assumptions or reliable inference. [Reproduce the public data checks](../benchmarks/first-use.md#checking-interactions-and-curvature).

## Refine a model in chat

Ask “Regress score on dose in my dataset adjusting for age and site. Refine the model and compare predictive performance on held-out observations.” Substitute your own headers and confirm the design. With a saved adjusted regression, ask “Test these patterns together and update the report.” Solvio verifies the previous result against the original file before fitting a revision. Use **Save revision to chat** to keep both versions.

**What changed?** Interaction and curvature investigations include a joint model automatically. A refinement uses the requested terms from the saved analysis. If no family was specified, it checks the primary predictor’s squared term and its two-way interactions with all reviewed adjustments. A binary predictor has no separate square. All main effects remain. The planned terms enter together regardless of their individual p-values. A separate Holm adjustment covers the joint coefficients in the planned family. Estimates for logistic models use log odds. Two terms can appear convincing separately if they reflect similar variation. Look for a change in direction or loss of support in the joint fit.

**Does the extra complexity help?** The browser shuffles complete row positions deterministically with seed 1701 and assigns them to five folds. Each row contributes once to prediction error. In each split Solvio centers predictors on training means and refits the additive model, the joint model and versions omitting one added term at a time. The errors in **Which patterns hold up together?** use the same held-out rows for every model.

- **Continuous outcomes** use root mean squared error (RMSE) in outcome units. Solvio pools squared errors across observations before taking the square root.
- **Binary outcomes** use the Brier score, the mean squared difference between predicted probabilities and observed zero or one outcomes.
- **Without term** shows the pooled error after removing just that term. A lower value than the joint model’s error means omission improved these predictions. **Folds helped** counts splits where including the term reduced error.

Solvio calls a gain consistent when pooled error decreases and at least four of five folds improve. This is a descriptive rule. Folds share training data and even a consistent gain can be too small to matter. A finding receives the strongest internal assessment only if it also retains direction and Holm support in the separate, influence and joint checks and improves prediction consistently alongside the other terms. The report keeps the additive reference when the joint gain is inconsistent.

**When to stop.** Use independent observations. Shuffled folds can give misleading estimates for repeated participants, related samples, clustered observations or time series. The [support checks](#check-interactions-and-curvature) apply to each training split. Joint fits require at least five rows per parameter including the intercept and binary outcomes require at least five events and five non-events per slope. A failed split withholds the entire prediction comparison. Reordering rows changes the split. Repeatedly revising a model after looking at these scores can overstate performance. Test a fixed model on independent data before claiming replication.

**Study report HTML** includes the chart, joint estimates, revised assessment and the R script. The saved comparison includes aggregate fold errors and counts. Per-row predictions remain local. **Reproduce in R** uses the same row order and split. [See the public data checks](../benchmarks/first-use.md#checking-interactions-and-curvature).

## Validate a model on another cohort

Ask “Regress score on dose in my dataset adjusting for age and site. Check interactions and curvature. Validate on another cohort.” Replace the field names with your headers. For an additive model, leave out the interaction and curvature request. You can also start from a saved browser regression and ask “Does this model replicate in an independent cohort?” Solvio checks the original result before evaluating the second file.

1. Choose the **training** CSV or TSV first. Check the outcome, event level for binary outcomes, predictor and adjustments. Set the design before examining validation results.
2. Choose a **validation** file with observed outcomes. Headers must match exactly for all model fields. Their order may differ. Use the same measurement units, outcome horizon and category labels. Confirm the cohorts have no participants in common. Solvio checks matching identifier fields when available and rejects identical files. Different files alone cannot prove independence.
3. Select **Train and validate model**, or **Validate on second cohort** for a saved fit. Inspect the prediction error and population differences before saving. Rows and individual predictions stay in the browser. Saved summaries and figures can include field names, category labels, counts and aggregate statistics. Keep both original files to reproduce the calculation.

**What transfers?** Training determines the coding, centering, coefficients and planned terms. A validation value outside a training range is retained and flagged. An unknown category or invalid measurement blocks scoring. Both files use complete cases on the model fields. Validation requires at least 20 complete rows and, for logistic regression, at least five events and five non-events. These minimums do not ensure adequate precision.

**How to read the results.** Compare the fixed model with a constant prediction equal to the training outcome mean. When a joint fit is available, compare it with the additive model on exactly the same validation rows. Both RMSE and Brier score favor smaller values. The paired comparison uses the mean difference in *squared* errors, with an approximate normal interval of 1.96 standard errors on each side. For linear models this difference is in squared outcome units. The interval conditions on the training fits and can be unreliable for small samples or extreme errors.

**When performance falls.** Check how much of the mean squared error comes from the squared average prediction offset. Compare predictor means and binary proportions in units of the training standard deviation. Review exclusions and the number of people outside at least one training range. Solvio compares errors inside and outside those ranges when each group has at least ten observations. It also checks whether removing individual joint terms during training improves prediction in the second cohort. These clues cannot identify the cause of a discrepancy or establish replication of a particular coefficient. If you use them to change the model, reserve a fresh cohort for the next evaluation.

**Reproduction.** Use **Reproduce analysis** and supply both unchanged files. The saved settings include both SHA-256 fingerprints. **Validation SVG** exports the error comparison. **Study report HTML** includes the training fits, population differences and R calculation. Run the downloaded script with `Rscript study.R training.csv validation.tsv` using the actual files in that order. The browser checks fingerprints. The R calculation assumes you supplied the same disjoint inputs. [See the checks against R](../benchmarks/first-use.md#checking-two-cohorts).

## Test recalibration on a third cohort

Ask “Regress score on dose in my dataset adjusting for age and site. Recalibrate on a second cohort and test on a third.” Use your column names and check the proposed design. After a saved regression or two-cohort validation, ask “Recalibrate this model and check whether the improvement holds in a third cohort.”

| File | Role | What Solvio learns |
| --- | --- | --- |
| Original training table | Fit the reviewed linear or logistic model | Coefficients, coding, centering and any planned joint terms |
| Calibration table | Compare two corrections | A shift in the intercept, with an optional change in slope |
| Test table | Evaluate once on fresh observations | Prediction errors and population differences. Model parameters stay fixed. |

Supply three disjoint cohorts with observed outcomes, compatible measurements and independent rows. The [two-cohort requirements](#validate-a-model-on-another-cohort) apply to each additional file. Solvio checks file fingerprints, matching identifier columns and copied observations across pairs. A missing or differently coded identifier can hide overlap. Verify independence and reserve the test table before selecting models. When you reuse a saved validation, its second file becomes calibration data. It can no longer independently evaluate the updated model.

**How the correction is chosen.** Solvio adds an intercept to the original prediction for a continuous outcome or to the predicted log odds for a binary outcome. It also tests a positive slope on that scale. For log odds, probabilities are bounded between 10⁻¹² and 1 − 10⁻¹² before conversion. The slope model must lower pooled squared error and win at least four of five deterministic folds within calibration. Each slope fit needs at least 30 rows and, for a binary outcome, ten events and ten non-events. If support is insufficient, a slope is unstable or the comparison fails this rule, Solvio tests the intercept correction alone. These thresholds guide exploration and do not establish adequate power.

**Did performance recover?** Compare the original and chosen predictions on the same complete test rows. A positive reduction in mean squared error favors recalibration. The approximate paired 95% interval uses variation across those test rows. If it includes zero, the conclusion stays inconclusive. The interval excludes uncertainty from model fitting and selection. Small samples and extreme errors can distort it.

Check the average prediction offset, changes in predictor distributions, errors outside training ranges and the constant training-mean baseline. Compare with the original model’s five-fold training error when stable. Lower test error after recalibration can still leave a large gap relative to that reference. This descriptive comparison cannot establish equivalence or performance in other populations. If you change anything after seeing test results, use a fresh test cohort.

**Save and reproduce.** Save the chart and settings to retain aggregate results and all three fingerprints. The original rows and individual predictions stay in the browser. Use **Reproduce analysis** with the same files in the same roles. Download **Study report HTML**, **Validation SVG** or **Reproduce in R**. Run `Rscript study.R training.csv calibration.tsv test.csv` with your filenames in that order. The [three-cohort checks](../benchmarks/first-use.md#testing-recalibration) describe the public data and independent calculations.

## Compare model specifications on independent data

Ask “Regress score on dose in my dataset adjusting for age and sex. Compare alternative models and missing-data strategies on an independent cohort.” From a saved regression you can also ask “Test alternative model specifications and population differences across new sites.”

1. Supply training, calibration and test tables as described [above](#test-recalibration-on-a-third-cohort). For multiple hospitals, use a site column in the third file. Confirm the outcome and predictors, the coding, comparable measurements and the independence of the cohorts. Select **Compare models on independent data**. Three-cohort recalibration runs also include these checks.
2. Read the complete-row comparisons first. The original model, recalibrated predictions, ridge regression and one alternative all use the same test participants. Each change is compared separately with the original. Solvio keeps the original fit intact. Lower Brier score for binary outcomes or lower root mean squared error (RMSE) for continuous outcomes indicates better predictions in that sample.
3. Check the additional rows separately. A method can outperform another way of filling missing predictors yet perform worse than a constant prediction. Compare against the training outcome mean on those same additional rows. A direct improvement over complete-case analysis cannot be estimated for people that method excludes.

**What changes?** The browser fits alternatives to the original complete training rows. It considers the primary predictor alone, a squared continuous primary predictor and an interaction with the first adjustment, where applicable. A joint model can also be compared with its additive counterpart. Unsupported, redundant or unstable terms are skipped. The order of adjustments matters. Simpler predictive models may omit important confounders and cannot replace a prespecified effect analysis.

**How does Solvio choose?** The lowest calibration error among eligible alternatives selects one candidate before scoring the independent test. Near ties retain the earlier specification. Even a candidate trailing the original on calibration can proceed to this check. Test results never trigger another selection. The chart and report show the selected specification, calibration scores, held-out error and uncertainty. Positive paired reductions in mean squared error (MSE) favor the named change. Approximate 95% intervals condition on the fits and independent rows. Site comparisons use three standard errors. These comparisons are exploratory and have no multiplicity adjustment. Use fresh observations for any subsequent decision to prefer one strategy.

**Missing values.** The additive fit, numeric means and medians, and binary modes come from complete training rows. Ties in binary modes use the reference level. On test rows with observed outcomes and incomplete predictors, both filling rules use these fixed values. Outcomes are never filled. Scores require at least 20 additional rows and, for binary outcomes, five of each class. Single imputation does not propagate missing-value uncertainty. Differences in missingness can change the evaluated population.

**Population differences.** Solvio selects the predictor with the largest absolute shift in standard deviations from training to calibration. It splits continuous values at the training median or uses the two binary levels. It weights test group errors by calibration proportions. The change from this standardized MSE to actual test MSE describes the contribution of changing proportions. The remaining change from calibration reflects differences in error within groups. Each group in each cohort must meet the same 20-row and binary support rules. This single-variable breakdown is descriptive. It cannot identify causes or rule out changes in other predictors.

Save the comparison in chat to revisit the figures and ask follow-up questions. The HTML report and R download retain the comparison design. The exported script refits the eligible candidates, repeats calibration selection and evaluates the original tables. See [public benchmarks and limitations](../benchmarks/first-use.md#generalization-checks).

## Choose a missing-data strategy

**Estimating an association from one table.** Attach a CSV or TSV and ask “Regress Temp on Ozone in my table adjusting for Wind. Handle missing data.” Solvio checks the observed outcomes, predictor types, nested missingness and available sample size before proposing a method. Review the columns and selection rationale. When supported, the report compares complete cases with [pooled estimates from 20 completed tables](#fit-and-pool-regressions-with-missing-predictors). Otherwise it explains why it proposes complete cases and warns about selection bias. An explicit request for multiple imputation still requires an eligible table. A failed fit cannot establish a result.

**Predicting in another population.** For a [three-cohort comparison](#compare-model-specifications-on-independent-data), ask “Which missing-data strategy was selected and did it help on the test cohort?” after saving the result. This question concerns predictions for people with observed outcomes and incomplete predictors. It excludes people missing their outcome.

1. Solvio fits the additive model on complete training rows. It uses training means, medians or binary modes and, where supported, [20 joint donor draws](#ridge-regression-and-multiple-imputation) to predict incomplete calibration rows.
2. The lowest calibration RMSE for a continuous outcome or Brier score for a binary outcome selects a rule. Near ties favor the earlier method in the order mean, median, donor draws. The constant training outcome mean provides a baseline.
3. Solvio freezes the choice and compares it with that baseline on the same incomplete test rows. A positive reduction in mean squared error favors the selected rule. An approximate 95% interval spanning zero leaves the direction uncertain. This does not show that the selected rule beats every other rule.

Each evaluation requires 20 incomplete rows with observed outcomes, including five of each class for a binary outcome. Without adequate calibration support there is no selection. If test data cannot support the selected rule, Solvio withholds the comparison. It never replaces the rule based on test scores. Keep participants separate across cohorts and reserve new observations for future changes. Selection cannot establish why values are missing.

## Fit and pool regressions with missing predictors

Ask “Regress response on dose in my table adjusting for age and baseline. Use multiple imputation.” Attach one CSV or TSV. You can also ask “Refit it with multiple imputation” after saving a simple additive regression. Confirm the columns, adjustment set and event coding, then choose **Fit and pool 20 models**. Keep the original file and row order for replay.

- Solvio excludes missing outcomes and uses the observed outcome in each imputation model. Use this for estimating associations. For an independent prediction check, use the [separate cohort workflow](#ridge-regression-and-multiple-imputation) below.
- Only continuous predictors may have gaps. Observed binary predictors are allowed. After ordering by increasing missing count, every row observed for a predictor must also be observed for all earlier predictors. For example, if age and baseline have gaps, every row missing age must also lack baseline, or the reverse. Crossed gaps, unstable fits and unsupported designs stop the analysis.
- Use independent rows and at most four adjustments. Linear regression requires at least one adjustment. Solvio requires at least 20 complete rows and five per fitted parameter including the intercept. Logistic models also need at least five events and five non-events per predictor among complete rows.

**How the estimate is computed.** The browser creates 20 completed datasets in order of increasing missingness, breaking ties by predictor order. For each incomplete column it uses [predictive mean matching](https://amices.org/mice/reference/mice.impute.pmm.html) with the outcome and earlier predictors. It compares fitted donor scores with recipient scores from a posterior regression draw and samples an observed value from the five closest donors. The exported R script reproduces the draw sequence with seed 2417.

Each completed table gets its own additive linear or logistic fit. [Rubin’s pooling rules](https://amices.org/mice/reference/pool.scalar.html) give each coefficient estimate equal weight. Total variance equals the average within-fit variance plus 1.05 times the between-fit variance. Pointwise 95% t intervals use Barnard–Rubin degrees of freedom. Logistic models pool on the log odds scale before converting to odds ratios. Use the coefficient plot, HTML report and R download to inspect and reproduce the estimates.

**What to review.** Compare the pooled estimate with the same model on complete cases. Check how often recipient scores fell outside the donor score range. Extreme matches can be poor even when every value comes from an observed row. The results depend on plausible conditional models and missingness at random given the variables included. These assumptions cannot be confirmed by a successful fit. The fixed 20 draws can leave appreciable simulation uncertainty with extensive missing data.

## Compare longitudinal trajectories in chat

Ask “Compare longitudinal models for height by age in my CSV. Try splines and random slopes, cross-validate by participant and check for informative dropout.” Choose your table and check the suggested columns and units. **Compare trajectories at recorded times** uses actual numeric times. You can also start with a saved scheduled analysis and ask “Try random slopes” with the original file available for recalculation.

Use a long-format CSV or TSV with one continuous outcome, a stable participant ID and one row per participant and time. Use a common time origin and unit across participants. You may choose one fixed grouping column with two levels. Resolve duplicates and participants without any measured outcome first. Blanks, NA, N/A and NULL in the outcome are omitted and counted. For a confirmed common schedule, check **Everyone was scheduled at every listed time** to count absent rows as missing visits. Leave it unchecked when appointments differ. Include explicit rows for planned visits with missing outcomes. A planned time absent from the entire file cannot be recovered.

| Check | What Solvio does |
| --- | --- |
| Data support | The browser accepts up to 1,000 participants and 10,000 rows. Each group needs eight participants with repeated observations and at least three distinct times. |
| Shape | Compare linear time with quadratic time when every group has four distinct times and at least five participants with three or more measurements. Natural cubic splines require at least five distinct times and eight participants with three or more measurements per group. |
| Participant variation | Every fit has a random intercept at the midpoint of the pooled time range. Correlated participant intercepts and slopes require eight participants per group with three or more observations. The curvature is shared within each group. |
| Ranking | Fit the eligible models by Gaussian maximum likelihood on identical rows. Each group has its own trend. Groups share the variance components. Withhold unstable and near-boundary fits. Among fits within two AIC units of the minimum, prefer fewer parameters, then lower AIC. With only one eligible model, no ranking is possible. |
| Change | For two groups, subtract the first group’s fitted change from the second group’s over the overlap of their observed ranges. Check for sparse regions inside that interval. Disjoint ranges stop the comparison. |

**Read the curves.** Solvio fits a natural cubic spline with two interior knots at one third and two thirds of the pooled training time range. It allows the rate of change to vary smoothly, with linear tails. Open **Participant trajectories · local only** before saving to compare a participant’s measurements with their fitted curve. Their slope deviation is a partially pooled estimate relative to the group trend, in outcome units per time unit. For a curved trend, the group rate also varies with time. The report gives rates at the start and end of the comparison window.

**Verify and save to chat** sends aggregate equations, fit summaries, group and column labels, settings and fingerprints. Participant IDs and individual curves stay in the browser. Use inputs and avoid identifying labels. The server checks the equations, variance summaries, AIC, selection and change interval. Use **Compare fitted curves** to preview alternatives without changing the saved selection. Ask “Which model fit best and why?” to review the checked comparison.

### Check prediction and missing visits

**Would this predict a new participant’s measurements?** When each group has at least ten participants with repeated observations, Solvio holds out one fifth of the participants at a time. Within each group, IDs sorted by UTF-8 byte order rotate through the five folds. All measurements for an ID stay together. Each training fold determines time scaling, knots, eligible models and the AIC choice independently. Held-out predictions use the fitted group trend alone.

The automatic procedure’s root mean squared error (RMSE) first averages squared errors within each participant, then averages those participant means and takes the square root. Lower values indicate closer predictions in outcome units. The table scores individual models only when they fit in every fold. If a whole training fold fails, the pooled error is withheld. Check the number of predictions outside the training range and how often the same model was selected. A small RMSE difference may be sampling noise. This checks new participants from the same dataset. It does not establish performance at a different institution.

**Could dropout change the conclusion?** Solvio separates missing outcomes before the last observed measurement from those after it. Terminal gaps can have many causes. Missing visits outside each group’s observed range are counted separately and excluded from this check. When there are eligible gaps, open **Could missing visits change the direction?** and vary the maximum shift from zero to three residual standard deviations (SD). The saved report keeps the one-SD comparison.

For each pattern, the analysis shifts the conditional means of missing outcomes up or down, allowing different signs by group. It computes the resulting change by generalized least squares with the selected model and covariance held fixed. The combined scenario allows both patterns to shift independently. The tipping point is the smallest bound on shifts that can bring the estimated contrast to zero. The slider changes point estimates only. The pooled intervals below use a fixed one-SD shift. Judge the size of these shifts in the outcome’s units before interpreting their scientific importance.

### Pool missing visits and validate on a second cohort

Ask “Compare longitudinal models for height by age in my CSV. Use multiple imputation for missing visits and validate on a second cohort.” You can also ask “Can you validate this on a second cohort?” after saving a model comparison. Solvio first reproduces the original analysis. Keep the original tables available for replay.

**Set up the tables.** Use one row per participant and time, a continuous outcome and an optional fixed two-level group. Use a common time origin, units and outcome definition. Choose matching column names and group labels across files. Columns can be reordered. Confirm that participants are independent across cohorts. Solvio rejects matching IDs across files, but different IDs alone cannot prove independence. Resolve identity conflicts before analysis.

**Represent the schedule.** Leave missing outcomes blank or use `NA`, `N/A` or `NULL`. For irregular visits, include a row for each planned measurement that was missed. Choose the common schedule checkbox only if every participant was due at every listed time. Each participant in training must have at least one observation. The primary maximum likelihood fit uses measured outcomes. The following sensitivity analysis runs automatically when the comparison has eligible missing visits.

**Read the pooled table.** The first row estimates the same change or difference in changes under missing at random given the fitted trajectory and observed participant history. Two additional rows shift the missing responses by one residual SD in the directions that lower or raise the contrast, separately for each group and for earlier and terminal gaps. These are sensitivity scenarios. The data cannot establish which scenario is true. If the intervals disagree about direction or include zero under different assumptions, qualify the finding and investigate why visits were missed.

Solvio draws 20 completed datasets using a seeded Gaussian model. Each draw samples residual variance and population coefficients, then samples one shared random effect vector per participant conditional on observed history and draws separate visit errors. Each scenario uses the same random draws. Generalized least squares re-estimates trends and residual scale, keeping the selected shape and relative covariance fixed. [Rubin’s rules](https://amices.org/mice/reference/pool.html) combine the average within-imputation variance with 1.05 times the between-imputation variance. The approximate small-sample degrees of freedom use participant count minus fixed coefficients as the complete-data reference. The reported Monte Carlo standard error measures simulation variability in the pooled estimate. Intervals exclude uncertainty from model selection and estimation of covariance ratios. Extensive missingness, informative timing or a small sample warrant specialist review.

**Read the independent cohort results.** The training model predicts population means without fitting participant effects to validation data. Only observed outcomes inside the corresponding training group’s time range count. Each group needs eight or more validation participants with eligible measurements. The report counts missing observations, measurements beyond the training range and participants left unscored. Both tables are limited to 10,000 rows each. RMSE and mean absolute error give each participant equal weight. Positive bias means predictions were higher on average. Its 95% Student interval uses participant mean errors and conditions on the fitted model. Different errors across cohorts can reflect differences in scheduling or sampling. A single external test cannot establish performance at other sites.

**Reproduce the analysis.** Both files, participant IDs and imputed visit values stay in the browser during calculation. Saving adds settings, file fingerprints, model summaries, per-imputation contrast estimates and variances, and aggregate validation errors to the conversation. The server checks the pooling arithmetic and bias intervals from saved summaries. Replay checks both files. For independent recalculation use `Rscript --vanilla study.R original.csv validation.csv` when a validation table is present. The downloaded script fits models with `nlme` and uses the same random stream for comparison. [Review the public data checks](../benchmarks/first-use.md#longitudinal-imputation-and-external-validation).

Download **Study report HTML**, **Trajectory SVG** or **Reproduce in R**. Run `Rscript --vanilla study.R original.csv` with R and `nlme` on the unchanged input. This independently refits the candidates. Check group order, convergence and any differences near selection thresholds. See the [public comparison checks](../benchmarks/first-use.md#longitudinal-model-comparison).

**Interpret cautiously.** The model assumes independent participants, Gaussian random effects, constant residual variance, conditionally independent errors and ignorable visit timing and missingness. Pointwise 95% Wald intervals describe uncertainty in fitted population means. The change interval also conditions on the selected model. These intervals omit selection uncertainty and can be unreliable in small samples. AIC measures relative fit. It cannot establish causality or performance in a new population. If worsening outcomes influence visits, investigate the observation process separately. For planned visits with missing final outcomes, use [common schedule and dropout sensitivity](#model-repeated-measurements-in-chat).

### Investigate longitudinal prediction errors across institutions

Ask “Compare longitudinal models for score by week across hospitals in my CSV. Check missing visits and test corrective strategies.” Replace score and week with your column names. You can also ask “Investigate generalization across hospitals” after saving a training comparison. If the earlier result already used a validation table, return to the original training result to keep a separate evaluation.

The direct path saves the site comparison in chat when the second file is supplied after a submitted question. To include a fixed group, name it explicitly, for example “Compare longitudinal models for score by week and arm across hospitals in my CSV.” Use **Review settings** before choosing files to inspect participant curves, change units or review the site key before saving.

1. Supply the development table. Check the participant ID, time, continuous outcome, units and optional fixed two-level group.
2. Combine 2–12 reserved institutions in a second file. Match the site column header across tables. Select **Site column** if needed. Use consistent site codes, units, time origin and outcome definitions. Keep a single site per participant and distinct IDs across files. Each validation site needs at least eight people with measurements inside their group's training range. Solvio checks for reused codes but cannot detect participants or sites renamed between tables.
3. In the reviewed workflow, check the local key before saving. Site numbers follow first appearance in the second file. The key and individual records stay in this tab. The saved result includes pooled and site-level summaries. Apply your study's small-cell reporting rules before sharing. Replay with the same files to see the mapping again.

**Investigate differences.** Compare each site's root mean squared error (RMSE) with the internal cross-validation estimate. The full cohort model stays frozen. Each participant has equal weight regardless of visit count. Signed bias is prediction minus observation. Squared RMSE equals squared bias plus squared residual spread. Even a perfectly chosen constant adjustment would leave that spread.

- **Population.** Compare first measured values, timing and recorded group proportions. When each group has at least eight scored participants at a site, Solvio also recalculates RMSE using the training proportions. This isolates the arithmetic effect of the measured mix. Other differences can remain.
- **Measurement.** Compare the fraction of whole-number values among scored measurements and check out-of-range observations. Differences may warrant a review of rounding, instruments or collection protocols. Solvio cannot infer or convert incompatible units from these summaries.
- **Missingness.** The denominator includes all submitted rows. Scheduled visits without rows are invisible to this comparison. Terminal gaps follow the last observed visit of a scored participant. With at least eight participants each with and without explicit gaps, compare their observed-outcome RMSE. Unmeasured outcomes could behave differently.

**Test a correction.** For each target institution, Solvio calculates the average participant error on the other validation sites. It subtracts either that full amount or half from the target predictions. The plot shows the change in participant-weighted mean squared error against the original predictions. A negative value favors correction. The paired 95% Student interval uses each participant's change in squared error averaged across their eligible visits. The interval conditions on the calibration estimate. These exploratory comparisons share calibration data and omit multiplicity and between-institution uncertainty. Keep a completely untouched site for confirmation before adopting a strategy.

Ask “Which sites had higher error after correction?” or “Why did the correction increase error at Site 1?” to check saved aggregates. Export **Site comparison SVG**, **Study report HTML** or **Reproduce in R**. Run `Rscript --vanilla study.R development.csv heldout.csv` on the unchanged tables. See the [independent numerical checks](../benchmarks/first-use.md#longitudinal-transfer-across-sites).

## Model repeated measurements in chat

Ask “How did score change over time by treatment arm in my CSV? Check dropout and plot the trajectories.” You can also ask for a mixed-effects model. Choose a long-format CSV or TSV with one row per participant and scheduled time. Solvio suggests columns in your browser. Check the participant ID, numeric time, continuous outcome and optional two-level group. Enter units for the plot if the headers omit them.

| Input | Check before fitting |
| --- | --- |
| Participants | Use independent participants with stable IDs, one group per ID and an observed outcome at the first time. Resolve duplicate visits first. |
| Time | Use 3–40 distinct scheduled times shared across groups. Spacing may vary. Every participant must have been scheduled for the full period. |
| Outcome | Use one continuous measure in consistent units. Absent rows, blanks, NA, N/A and NULL count as missing. A visit absent from the entire file cannot be inferred. |
| Support | Each group needs eight participants and three observations per scheduled time. These are computational checks. Wald intervals may be unreliable in small samples. |

**Read the result.** Lines show fitted population means and pointwise 95% intervals. Symbols show observed means. The lower panel shows coverage at each visit. Select a point or use **Inspect a measurement** to see its denominator. A single group gives a baseline-to-final change. With two groups the primary contrast is the second group's change minus the first group's change in the displayed order. Check this direction before quoting it.

**Check dropout.** Solvio counts final absence separately from gaps followed by a return. A participant can have both. When at least three people have and three lack a final measurement, it compares their baseline means. Recorded attendance cannot tell whether a missing final visit reflects dropout, administrative censoring or another cause.

For the [sensitivity analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC6021473/), choose a plausible shift in the missing final outcomes relative to model expectations. The default is one residual standard deviation in either direction. A group with a missing fraction *p* moves by *p* times that shift. For a two-group contrast the extremes use opposite shifts, so the fractions add. The tipping value divides the absolute estimated change contrast by that sum. It describes when the point estimate reaches zero. It does not test significance or model a dropout process. Intermittent gaps retain the primary assumptions.

**Keep working in chat.** Choose **Verify and save to chat** to check the model from aggregate summaries. Ask “Could dropout reverse this result?” or “Set the dropout shift to 2”. A revision requires the original table. Use **Trajectory SVG**, **Dropout sensitivity SVG** when final measurements are missing, **Study report HTML** or **Reproduce in R**. The report contains a run fingerprint, settings and script. Keep the unchanged input for replay.

**Methods and limits.** Solvio fits a Gaussian linear mixed model by restricted maximum likelihood. Each participant has a random intercept. Residuals have constant variance and are conditionally independent. Time is linear. The two-group model includes group and its interaction with time and uses common variance components. The likelihood uses observed outcomes and assumes missingness is ignorable given the modeled data. Check the shape and measurement process. Random slopes, nonlinear time, binary responses, staggered schedules and joint dropout models require other methods.

Before saving, the server reconstructs fixed effects, variance and covariance from within- and between-participant sums and checks the restricted likelihood around the fitted variance ratio and on a wider grid. It also checks visit totals, coverage and the reported change. These checks cannot validate the original measurements. The [independent R implementation](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/lme.html) uses the original file. See [validation results](../benchmarks/first-use.md#repeated-measurements-and-dropout).

Participant IDs and individual records stay in the browser. Saving shares labels, group summaries, counts and cross-products grouped by measurement count, settings and fingerprints. Small cells can disclose individual measurements. Review labels before sharing.

## Verify survival and visit results in chat

Save the analysis in chat and ask a follow-up in the same conversation. Solvio checks supported questions directly against the saved aggregate figure without a model call. If the estimates disagree with the counts or model summaries, it asks for recalculation from the original table.

| Ask about the saved result | What Solvio checks |
| --- | --- |
| “What was survival at 180 days?” | Kaplan–Meier survival, median and pointwise log-log intervals from event and censor counts. For multiple groups the unadjusted log-rank test compares the full curves. |
| “What was the cumulative incidence at 12 months?” | Target, competing and event-free probabilities from the first-event risk sets. Separate group intervals cannot test a group difference. |
| “How did the hazard ratios differ?” | Saved Cox, cause-specific and Fine–Gray summaries. Solvio checks exponentiation, interval bounds, test probabilities and available proportional hazards diagnostics. It flags sparse events and evidence of time variation. |
| “How many returned after missing a visit?” | Where visit patterns are available, counts of first and last pairs, complete records and measurements after gaps. Marginal totals alone cannot identify returning participants. |

Ask about one time in the recorded unit. A group with no remaining follow-up cannot support extrapolation. Standardized incidence curves come from the saved fit. Verifying model summaries cannot refit a model or prove its assumptions. A chart saved without coefficient summaries needs a new fit for hazard ratio checks.

For longitudinal project comparisons, Solvio independently recalculates visit coverage and changes using participants with both measurements. It also checks the subset observed at every visit. Differences between visit means can reflect a changing mix of participants. Missing visits alone cannot establish dropout. For paired bootstrap results, ask “Interpret these results” to see exclusions alongside the change estimate.

See the R survival references for [survival and multi-state curves](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survfit.formula.html), [log-rank comparisons](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survdiff.html) and [Fine–Gray models](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/finegray.html).

## Check an interpretation in chat

Save a result and ask “Interpret these results” or “Which intervals cross the null?” Solvio checks eligible follow-ups for ordinary and pooled regressions, forest plots, bootstrap summaries and paired changes, saved Welch differences and exploratory group comparisons. The model receives the question and numbered interval bounds, null values and adjusted p-values where applicable. The verification step keeps uploaded rows and variable labels out of that payload unless you type them in the question.

Solvio checks the proposed directions locally before showing the answer. The table uses the saved estimates even when the draft fails. Differences use zero and ratios use one. Touching or crossing that value leaves the direction uncertain. Unpaired bootstrap means and medians are descriptive. For exploratory groups, Solvio independently checks every Welch interval and p-value against group summaries before applying a Holm correction across all pairs. An inconsistent comparison stops interpretation of that family. A forest plot check interprets the displayed studies individually. These checks verify interpretation of saved numbers. They cannot establish data quality, causal effects or whether the study design was appropriate.

## Ridge regression and multiple imputation

Ask “Regress score on dose in my dataset adjusting for age and sex. Compare ridge regression and multiple imputation on an independent cohort.” Supply the three tables above. Choose **Compare models on independent data** and save the comparison in chat. After saving, ask “Did ridge help on the test cohort?” or “Which changes helped and how uncertain are they?”

**Complete test rows.** The browser fits ridge linear or logistic regression on complete training rows with the same additive predictors. It centers predictors and divides by their training standard deviation (divisor *n*). The objective is mean half squared error or mean binary log loss plus λ times half the sum of squared slopes. The intercept is unpenalized. Solvio tries λ values 0.001, 0.01, 0.1, 1 and 10, keeping the first in a near tie. The lowest calibration RMSE or Brier score determines which fit goes to the test cohort. Compare its error with the original on the same rows. The original fit must still pass its usual checks. This comparison cannot rescue a singular original model.

**Test rows with missing predictors.** On the separate subset described above, Solvio makes 20 completed versions of each row. It matches complete training records by observed binary levels and by whether each observed numeric value exceeds its training median. Every missing predictor for a row comes from the same sampled record. Each completion uses a fresh shared set of Bayesian bootstrap weights for the training records. Sampling uses a fixed seed of 1701 and input order. If any row has fewer than five possible matches, Solvio withholds this entire comparison.

The fixed additive model predicts each completed row. Solvio averages the responses or probabilities before scoring them against known outcomes. It compares this result with mean filling and shows the constant baseline. The interval conditions on the fitted model and these draws. Coarse matching can miss relevant differences. The check cannot establish that missingness is ignorable. Training rows stay complete-case throughout. This prediction procedure does not pool coefficient estimates or standard errors for inference.

**Checking an interpretation.** For a comparison follow-up on the attached or immediately preceding saved analysis, the agent proposes an error direction for each contrast. Solvio checks each against the score difference on the MSE scale and the saved interval width before displaying text. An interval including zero or with zero width receives an uncertain verdict. Missing or inconsistent drafts are replaced with a calculation from the saved aggregates. This check covers direction, reference and comparison rows. It cannot verify source data, independence, model assumptions or general scientific prose. To check the numbers independently, download **Reproduce in R** and rerun on the three original files in the same order.

## Compare model performance across sites

Ask “Regress score on dose in my dataset adjusting for age. Compare model performance across hospitals.” You can also follow up on a saved regression with “How well does this model generalize across sites?”

1. Choose the training table and review the model. For validation, combine the independent sites in one CSV or TSV. Match the training headers, units, outcome definition and category labels. Keep the site field separate from the outcome and predictors.
2. Select **Site column** and check the local key. Solvio suggests common headers such as `site` or `hospital` when there is one clear match. Every row needs a label. Site 1 is the first distinct label in file order, including incomplete rows. Site names stay in the browser. Keep the mapping with your data or recover it during replay.
3. Confirm independent participants and choose **Compare sites**. A previously saved validation requires the same two files. If you need to supply a different validation file, start from the training fit.

The model stays fixed. Compare the bars with the vertical marks for a constant prediction equal to the training outcome mean. Each mark scores that same constant on the corresponding site's rows. Lower root mean squared error (RMSE) or Brier score is better. A low pooled score can hide poor performance at a smaller site. Positive bias means average overprediction. Check predictors outside training ranges and review local coding and case mix before drawing conclusions.

**Coverage.** Supply 2–12 sites. At least two need 20 complete observations each, including five events and five non-events for a binary outcome. Sites below these thresholds contribute to the pooled score. Their scores are withheld from site comparisons. These checks do not establish statistical power or guarantee anonymity. Review counts and aggregate results before sharing.

**How the flags work.** For each eligible site, Solvio subtracts the mean squared prediction error over all other eligible rows from that site's mean squared error. For continuous outcomes this gap uses squared units, unlike the bars. The standard error combines the sampling variances of each site's mean loss, weighting the other sites by their share of the remaining rows and squaring those weights. The report flags gaps beyond three standard errors in either direction. A zero estimated standard error or a smaller gap leaves the result uncertain. These are exploratory checks conditional on the training fit and observed site sizes. They assume independent rows, omit model selection uncertainty and can be unstable with rare outcomes, outliers or small groups. They cannot establish equivalence or generalization to new settings.

**Save chart and settings** retains aggregate scores and both file fingerprints. Use **Reproduce analysis** with the same files, or download **Study report HTML**, **Validation SVG** and **Reproduce in R**. Run `Rscript study.R training.csv sites.tsv` with the original column order in each file. See the [public replication checks](../benchmarks/first-use.md#testing-site-comparisons). Use fresh data to evaluate changes motivated by this comparison.

## Test recalibration across sites

Ask “Does pulse predict disease in my dataset adjusting for age and sex? Test recalibration across hospitals.” From a saved regression, try “Recalibrate this model and test it across new sites.”

1. Use the original training table. Check the outcome, event coding and predictors. Supply a separate calibration table. For a saved external validation, reuse its original validation file as calibration. Its measurements can now influence the update, so it can no longer serve as the independent test.
2. Supply a third file with observations from 2–12 fresh test sites. Use the same measurements and definitions throughout. Check **Site column** and its local key. Solvio checks for shared test codes when the other tables have the same site header. Confirm site separation yourself, especially when codes differ between sources. Check for repeated participants and comparable units before continuing.
3. Choose **Test recalibration across sites**. Solvio compares intercept adjustment with intercept and positive slope adjustment on the calibration data using the [five-fold selection rule](#test-recalibration-on-a-third-cohort). The test outcomes never select the correction. Both the frozen original model and the selected update predict the same test rows.
4. Inspect the graph and table together. Positive reductions in squared error favor the update. The pooled comparison shows an approximate paired 95% interval. Each site's bar spans the observed reduction plus or minus three standard errors of the paired differences in squared loss. A bar crossing zero or a zero estimated standard error leaves the difference uncertain. These exploratory comparisons condition on the fitted models and assume independent rows. They cannot show how a future institution will perform.

**Why did accuracy change?** Solvio breaks mean squared error into squared average prediction bias and the variation of errors around that average. It compares the highest-error site with the other eligible sites, weighted by complete rows. A second breakdown compares original and updated predictions within each site. A positive contribution means that component decreased. If a site's average prediction was already close to its observed mean, an offset learned elsewhere may make it worse. Check missing measurements, changes in predictor distributions, coding and case mix before attributing a cause. For continuous outcomes the contributions are in squared units even though the scores use RMSE.

**What should I keep?** Compare with the constant training-mean prediction too. A pooled gain can hide a site where predictions deteriorate. Solvio reports conflicting directions and highlights sites with higher error after the update. No correction is deployed automatically. Use fresh sites to evaluate further changes. The [institution benchmarks](../benchmarks/first-use.md#independent-institution-checks) illustrate both an adverse change and an uncertain one.

Save the chart and settings to reproduce the result in chat with the three original files. Download **Validation SVG**, **Study report HTML** and **Reproduce in R**. Run `Rscript study.R train.csv calibration.csv test.csv` with your own file names. Site labels stay in your browser. The saved site numbers follow the order of first appearance in the test file. Review aggregates for disclosure risk before sharing.

## Adjust for multiple variables

In the [synthetic CRP example](examples/synthetic-crp.csv), age is in years and body mass index (BMI) is in kg/m². Three different participants lack CRP, age or BMI. The model uses 21 complete rows. On those same rows the mean difference between arms B and A is 0.593 mg/L before adjustment and 0.319 mg/L after adjustment. The adjusted 95% interval runs from −0.206 to 0.844 mg/L and includes zero.

Select **Omit Age** in the plot. This sensitivity check keeps all 21 complete rows. After saving the chart and settings, ask “Refit without age” in chat. The new fit uses 22 rows because the participant missing age can now contribute. Check the sample size whenever you compare models.

Ask “Regress birth weight on smoking in my CSV, adjusting for age and weight. Write the methods and results.” Use column names from your table. You can also drop a CSV or TSV into chat first and type the question below it.

1. Check the proposed continuous outcome, primary predictor and one to four adjustment variables. Use your study design to decide what belongs in the model. Solvio matches column names locally and flags unmatched terms in a named adjustment list. Check every selection, especially for ambiguous names and numeric categories.
2. Review the complete row count and contrast direction. Numeric predictors with more than two values enter linearly. A two-level predictor uses the first observed label as the reference, even when the labels are numbers. Choose **Confirm independent rows and fit model** only if the rows represent independent observations. Some repeated identifiers and singular models are detected automatically.
3. Inspect the coefficient plot. Select **Unadjusted** and compare it with **Adjusted**. Both use the same complete rows across all selected columns. Blanks, NA, N/A and NULL count as missing. The estimate change describes sensitivity to adjustment. Establishing whether a variable confounds the association requires subject knowledge and assumptions about the study design.
4. Check the approximate [HC3 robust interval](https://www.statsmodels.org/stable/generated/statsmodels.regression.linear_model.OLSResults.HC3_se.html), then inspect the effects of omitting each adjustment variable and the observation with the largest Cook’s distance. The primary fit retains all complete rows. An unstable deletion fit is flagged. Review variance inflation factors, [leverage and influence](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/influence.measures.html) and **Residuals versus fitted values** for problems that warrant a different model.
5. Download **Study report HTML**, **Coefficient SVG** or **Reproduce in R**. The results and methods drafts use the calculated estimates. Add study design, units, rationale for adjustment and any design-specific limitations before using the text. Run `Rscript --vanilla study.R original.csv` with the unchanged CSV or TSV for an independent calculation.

**Save chart and settings** keeps the aggregate estimates, column and category labels, diagnostics, settings and fingerprints in chat. The original table, fitted values and individual residuals stay in the browser. Review labels before saving. Try “Refit without age” or “Also adjust for BMI” using column names. You can [change several adjustments, switch outcomes or start a fresh analysis on this file](research.md#adjust-a-group-comparison-in-the-same-chat). Check the new sample size before saving a revision. A refit recomputes eligibility, so its denominator can differ from the fixed-sample sensitivity plot.

For the primary linear and logistic fits, Solvio checks that the reported slopes reproduce fitted differences or probabilities and that residual scores are near zero. These checks can catch numerical inconsistencies. Study design, variable selection and interpretation still need review. For a separate implementation, run the exported R script.

This analysis fits an additive linear model with an intercept. It requires at least five complete rows plus one per adjustment variable. This computational minimum gives no assurance of adequate power or reliable inference. Use the binary model below for two-level outcomes. Interactions, repeated measures, complex surveys and causal effects need different analyses.

## Model a binary outcome

Drop a CSV or TSV into chat. Ask “Does smoking predict low birth weight adjusting for age and weight?” Use the column names in your table. Solvio matches the variables in the browser and proposes a model based on the observed outcome. It suggests logistic regression for two levels and linear regression for a numeric outcome with more than two values. Verify that a numeric outcome really is continuous. Solvio leaves the choice of adjustment variables to you.

1. Check **Binary outcome**, **Event level** and **Primary predictor**. Solvio recognizes 1, yes, true and case when paired with 0, no, false and control respectively. For other labels, choose the event. Each binary predictor uses its first observed level in the file as the reference, before complete rows are selected.
2. Choose up to four adjustments. Review the number of complete observations and events. Select **Confirm independent rows and fit model** only for independent observations. The fit excludes rows with blanks, NA, N/A or NULL in any selected field.
3. Use **Inspect predictor** to read each odds ratio and its 95% Wald interval. The dashed line marks equal odds on a log scale. Numeric effects are per one-unit increase, holding other predictors fixed. Check the event direction before interpreting a ratio above one. Odds ratios describe associations and do not show an absolute change in probability.
4. Review **Sensitivity** and **Diagnostics**. The unadjusted comparison uses the same rows. Check whether deleting the highest Cook’s distance observation shifts the estimate across one. Review sparse outcomes, predictor overlap, leverage and the Brier score against a constant event probability. These are in-sample checks. They cannot establish performance on new data.
5. Download **Odds ratio SVG**, **Study report HTML** or **Reproduce in R**. The R script uses [binomial glm](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/glm.html) and [influence measures](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/influence.measures.html). Run it with the original file. **Save chart and settings** keeps the estimates and coding in this chat. Ask “Reverse the event” or “Refit without age” and verify the original file to preview a revision.

The model uses an intercept and additive effects, with numeric predictors linear in log odds. It requires five complete observations plus one per adjustment and at least two events and two non-events. These are computational minimums. Sparse data can make Wald intervals unreliable even when the fit succeeds. If a category perfectly predicts the outcome or the model cannot separate predictors, check coding and study design before revising the model. Solvio does not silently drop predictors, impute values or switch to a penalized fit.

## Ask about a table

In any new or existing chat, choose **Tools → Data** in chat or type `@data`, then select **Example datasets → Try sample data**. You can also drop one UTF-8 CSV or TSV, or an [Excel workbook](#use-an-excel-workbook), into the chat. The plus button and file drops start [direct calculation](#ask-and-calculate-in-chat). Choose **Review settings** for the controls below. The file needs a header and at most 1 MiB, 10,000 data rows, 100 columns and 100,000 cells. See [file rules and methods](analysis.md).

1. Choose **Plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing.** or type a question. Submit it to review a browser suggestion. Solvio matches simple phrases and column names locally. You can choose a numeric summary, category counts, group comparison, [baseline comparison by follow-up status](#compare-baseline-values-by-follow-up-status) or scatter plot with correlation. Unrecognized questions may need manual choices. For a fitted line, use the separate [reviewed regression workflow](#fit-a-line-in-the-browser).
2. Check the operation, axes or group, units and missing-value rule. Each row contributes at most once. Repeated visits can give one participant more weight. Verify the unit of analysis before continuing. On this example the review shows 13 complete pairs out of 16 participants.
3. Select **Run analysis**. Explore the scatter plot and its three excluded participants. Inspect the coefficients and source rows. Change the palette or print width without rerunning the calculation. Download the figure as SVG, the summary as CSV or the analysis as JSON.
4. Ask **Compare by Site**. The browser suggests comparing the previous Y measurement across groups. Check that Week 8 fatigue and Site are selected and run it. In **Artifacts**, open **History** to restore the first result or branch from it. **Figure** displays the active result and exports, **Data** pages through the original table and **Methods** shows the settings and input fingerprint when available.
5. Save or download results before leaving the data chat or reloading. Unsaved versions disappear. The optional Python pilot has a separate [24-hour run history](visit-pilot.md#recent-runs). To [replay a calculation](analysis.md#replay-an-analysis) later, open the original table in chat and choose **Replay analysis** with that version’s Analysis JSON. The JSON does not restore the conversation.

### Plan a table workflow

Try this in the main chat with a table containing numeric `cholesterol` and `age` columns and a categorical `arm` column.

> Summarize cholesterol, compare cholesterol by arm, then plot cholesterol versus age in my CSV.

Choose the table. Solvio can match two to four explicit instructions in the browser without sending column names to a model. Check the units, missing values and axes, then approve and choose **Run 3 steps**. The group comparison is descriptive. The scatter plot uses complete pairs across arms. If a step or column is unclear, review the labels before asking for help or build the steps manually.

Choose **Save workflow to project** to keep the settings and aggregate results for [reuse](#reuse-a-workflow-across-tables). Keep the original file separately. Choose **Save chart and settings** to include the selected chart and all three summaries in the conversation. Review the chart for sensitive values before saving.

Use **Tools → Data → Example datasets → Try sample data → Build workflow** to examine a synthetic oncology cohort without calling a model. With your own CSV or TSV, **Build workflow** starts a blank plan. You can combine two to four numeric summaries, category counts, group comparisons, baseline comparisons by follow-up status or scatter plots. Each step reads the same original table independently. A [follow-up check](#review-next-checks) can use earlier results to choose the next calculation. Each calculation still starts with the full table.

For optional model assistance, select the sample question or type your own in Data Chat.

> Summarize Week 8 fatigue, compare Week 8 fatigue by Site, and plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing.

1. Choose **Ask model to plan → Workflow**. Review the question, the selected model and the labels. Clear the ID label to omit that column. **Send for planning** sends the reviewed question and remaining column IDs, labels and inferred types in one request. No rows, filename or previous conversation are included.
2. Check the steps against the question. A model can choose the wrong measurement or miss part of the request. Select each step to edit its method, columns and units. Add or remove steps if needed. All steps use the same missing-value rule. Verify the unit of observation before approving.
3. Select **Run 3 steps** for the example. Each row represents one participant. Fourteen of 16 have a week 8 score, while 13 have both scores. The two summaries include one participant who cannot contribute to the correlation. These are descriptive results. Correlation does not estimate within-person change.
4. Select a step to explore its results and download its exports. **Review summary and settings** shows the step summaries. Check group labels and small counts. **Save chart to chat** for a scatter plot stores the complete pairs. Choose **Save summary only** to omit them. **Save settings for replay** stores the reviewed steps, chart selection and input and result fingerprints. It starts on for synthetic examples and off for uploaded tables.
5. In the saved chat, ask “Why do the steps have different denominators?” or [reproduce the workflow](research.md#reproduce-and-revise-an-analysis) with the original file. When replay settings are available, “Show step 2” offers a local recalculation and a linked revision displaying the second chart. The other summaries stay available.

Leaving the workflow clears unsaved edits. A saved summary can contain up to eight estimates per step and 4,000 characters in total. Keep the original file and download the full results for each step you need. For paired change, line fits and specialized research skills, use their dedicated reviews.

### Review next checks

After a numeric summary, group comparison or scatter plot, open **Review next checks** when it appears. Solvio uses the completed results to identify checks for differences in sample size or an unavailable correlation. If no supported check remains, the control disappears. A workflow can contain up to four steps including the original analysis.

Try either path on the synthetic oncology table with **Treat NA as missing**.

- **Check follow-up by site.** Ask “Summarize Week 8 fatigue. Treat NA as missing.” Run the summary and review the proposed comparison by Site. Select **Run step 2 in browser**. North has 8 of 8 measurements and South has 6 of 8. A third step can count the original rows by site, including those missing a score. The counts describe coverage. They cannot establish why measurements are missing.
- **Check a correlation denominator.** Run the three-step [sample workflow](#plan-a-table-workflow). Choose **Summarize Baseline fatigue** as step 4. Fifteen participants have baseline scores, including two outside the 13 complete pairs. Selecting step 3 again lets you save the scatter plot alongside all four summaries. A constant axis or too few pairs can also prompt a check. Select an available summary for the chart if the correlation is undefined.

Choose a check directly or select **Ask model to choose**. Edit the question, clear any checks you want to omit and inspect **Preview model input**. For example, ask “Which check shows how many baseline scores were available outside the complete pairs?” **Send for suggestion** allows one model request. The model can select one listed check or suggest stopping. Review the proposal before choosing **Run step … in browser**. Each approval adds one calculation using the original rows and missing-value rule. Earlier steps stay intact.

The browser offers up to eight distinct checks. Automatic grouping looks for repeated text labels with 2–12 categories and skips common identifier headers. Inspect the columns yourself. Numeric group codes may need a manual plan. Project workflows reopened for comparison keep their fixed methods.

Review the summary before saving. Chat includes the triggering step, observed counts, choice of browser or model suggestion and the result. **Save settings for replay** lets you verify the calculations again with the original table without another model request. Editing the plan manually clears the diagnostic history. Project workflow versions keep the calculations and aggregate estimates only.

### Compare baseline values by follow-up status

In **Tools → Data → Example datasets → Try sample data**, ask “Compare Baseline fatigue by whether Week 8 fatigue is missing. Treat NA as missing.” You can also start with the week 8 summary above and use **Review next checks** to compare baseline fatigue. Solvio can suggest this check after a scatter plot with incomplete pairs. Confirm that each row represents one participant, the visits are in order and both columns are numeric. Run the comparison in the browser.

| Week 8 fatigue | Participants | Available baseline scores | Mean baseline fatigue | Median |
| --- | ---: | ---: | ---: | ---: |
| Recorded | 14 | 13 | 53.5385 | 54 |
| Missing | 2 | 2 | 65.5 | 65.5 |

In this synthetic example, 2 of 16 participants (12.5%) lack a week 8 score. Their mean baseline fatigue is 11.9615 points higher than the mean among those with a week 8 score. Only two participants contribute to the first mean. This descriptive difference cannot establish dropout, explain the missing scores or measure change over time.

Select **Save chart to chat** to keep the box plot. The chart stores the column labels, missing-value rule, counts, quartiles and extremes alongside the summary. Small groups and extremes may identify individuals. In the saved chart, select **Follow-up missing → Ask about selection** to discuss that distribution. The model receives the summary and the selected group's details. The original table stays in the browser.

### Compare baseline characteristics and visit coverage

Choose **Tools → Data → Example datasets → Try cohort review → Run cohort review**. The synthetic example compares age, baseline fatigue and site across two groups defined by whether week 12 fatigue was recorded. It also checks scores at weeks 4, 8 and 12.

| Coverage pattern | Participants |
| --- | ---: |
| All three scores recorded | 9 |
| Scores recorded at first, then missing through the end | 3 |
| At least one recorded score after a missing score | 3 |
| No scores recorded | 1 |

Each participant appears in one row of this breakdown. Nine of 16 participants have complete follow-up. Across all 16 participants and three visits, 38 of 48 measurements were recorded. Open **Measurement patterns** and filter by a missing week 8 score. Four of 16 participants lack that score. Two of the four have a week 12 score. The filter changes the pattern display only. The percentages, Table 1 and CSV retain the full cohort as their starting population.

Select **Baseline fatigue**. The group with a week 12 score has 12 participants, of whom 11 have a baseline score. All four participants without a week 12 score have a baseline score. The difference in group means is descriptive. A missing measurement alone cannot explain the reason or establish withdrawal.

#### Use your own table

1. Drop a CSV or TSV into chat. Choose **Table 1 & visit coverage** or ask “Compare baseline characteristics and missing scores across visits.” Review the mapping in your browser. No model is required.
2. Use one row per participant. Choose a complete, unique participant ID and check the missing markers. Identifiers are compared as text. A repeated ID blocks the calculation. Zero counts as recorded.
3. Choose up to eight baseline variables. Specify numeric or categorical for each, including numeric codes that represent categories. Each categorical variable supports up to eight observed levels. Leave unrelated fields unused.
4. Compare two complete group labels in order of first appearance or compare participants with a recorded versus missing numeric follow-up score. The first group is the reference. The grouping column can also be one of the visits when grouping by availability.
5. Select up to eight numeric visit columns in chronological order. Use **Earlier** to reorder them. Choose the same outcome and units at every visit, and only visits expected for everyone. The calculation treats unscheduled assessments as missing if you include them. You can run the visit or baseline section alone.
6. **Save chart to chat** keeps aggregate baseline cells, labels and visit pattern counts. Small groups and rare patterns can reveal individual information. Select a visit or characteristic and choose **Ask about selection**. A model receives the reviewed summary and selected detail. The summary includes counts for adjacent visits and up to eight baseline rows. **Save settings for replay** records column positions, choices and fingerprints. Keep your original file for replay.

#### Read the estimates

Continuous variables use the observed mean and sample standard deviation. Categorical rows use the count and percentage among participants with an observed category in that group. Missing counts are shown separately. No values are imputed.

Solvio uses the [standardized difference formulas described by Austin](https://pmc.ncbi.nlm.nih.gov/articles/PMC3472075/). For each numeric row, divide the second mean minus the first by the square root of the average of the two sample variances. For each category level, use the two proportions and their respective `p(1 − p)` variances. Each level has its own comparison. A zero denominator, empty group for a variable or undefined sample variance leaves the standardized difference unavailable. These are unadjusted comparisons of individual characteristics. Small samples can yield unstable differences.

**Download summary CSV** includes baseline and visit rows plus patterns in visit order. In a pattern, `R` means recorded and `M` means missing. The standardized difference appears on the second group row. The file excludes participant IDs and raw rows.

#### Check cohort results against R

From the repository root, run `Rscript --vanilla benchmarks/cohort.R` with R and the Node runtime used for frontend tests. This optional check runs offline. The [R script](../benchmarks/cohort.R) selects scheduled measurements from two public teaching datasets and prepares one row per subject. The [Node adapter](../frontend/bench/cohort.mjs) uses the same table reader, cohort calculation, replay and CSV export as the browser. R separately calculates reference values and checks the exported rows and chart totals. A mismatch exits with an error.

| Reference case | Subjects | Recorded / selected measurements | Distinct patterns |
| --- | ---: | ---: | ---: |
| [ChickWeight](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/ChickWeight.html) at eight follow-ups | 50 | 383 / 400 | 6 |
| Modified ChickWeight with deliberate gaps and artificial groups | 50 | 372 / 400 | 9 |
| [Indometh](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/Indometh.html) at eight sampling times | 6 | 48 / 48 | 1 |

Checks cover visit counts, return after a gap, pattern frequencies, observed denominators, means, sample standard deviations, category percentages and signed standardized differences. The modified case also tests zero variance, single observations and unavailable estimates. The tolerance is an absolute difference of 10⁻¹⁰ per number. A separate check rejects duplicated IDs. These are numerical regression checks. Study design and the reasons for missing data still require researcher judgment.

To reproduce the first case in chat, run `Rscript --vanilla benchmarks/cohort.R --example > chick-weight.csv` from the repository root. Drop the CSV into chat and select **Table 1 & visit coverage**.

1. Choose **ID** for the identifier and **Blanks, NA, N/A and NULL** for missing values.
2. Map **BaselineWeight** to numeric and **Diet** to categorical. Set **Day2**, **Day4**, **Day8**, **Day12**, **Day14**, **Day16**, **Day20** and **Day21** to visit measurements in that order.
3. Choose **Recorded vs missing** with **Day21** as the follow-up measurement. Select **Run cohort review**. Each row represents a chick. The 45 with a day 21 weight averaged 41.067 g at birth and the other five averaged 41 g. The standardized difference is approximately −0.05644.

### Reuse a workflow across tables

Ask **“Apply my saved workflow Lipid review to another table”** or **“Show saved table workflows”** in chat. Outside a project, choose a project to start a new chat there. The previous transcript stays separate. Solvio checks only that project's table workflows. An exact, unique title opens the latest version for review. Otherwise choose from the list. The lookup uses no model and starts no job. Select your file, check mappings and approve the steps again. To inspect an older version, open project Artifacts.

Ask **“Show the steps for my saved workflow Lipid review”** to check required columns, units and observed counts before choosing a file. Expand **Inspect saved results and compare versions** for the saved estimates and fingerprints. **“Compare the last two versions of my saved workflow Lipid review”** opens the comparison directly. You can choose a different version of the same workflow under **Compare with**. This reads saved browser estimates without a new calculation, upload or model request. Verify the figures by replaying with the source files before relying on them.

For different input files, choose **Save chart to chat** below the version comparison to keep the interactive coverage plot in the project conversation. Review the labels first. This copies the step labels, version numbers, observed counts and denominators from the saved results. It omits file fingerprints, individual values and group estimates. Select a step and version for follow-up, or ask for a report with figures. Saving does not rerun the workflow or call a model.

Choose **Comparison CSV** for a spreadsheet or **Comparison JSON** for a structured record with interpretation notes. Each step and metric has one row per version, ordered by version number. Rows include mapped fields, units, missing-value rules, total rows, synthetic flags and SHA-256 fingerprints of the input file and calculated output. A reported zero is distinct from an absent category or an unavailable statistic. Check column and category labels and small groups before sharing. Neither export contains source rows or filenames. Keep the original files separately for replay.

Suppose a second site sends a table with a different column order and calls the week 8 measurement “Follow-up score”. Check that the visit, instrument, scale and unit of observation agree before comparing the two runs.

1. Sign in and run a [table workflow](#plan-a-table-workflow). Choose **Save workflow to project**, select or create a project and name the workflow. Review the selected headers, units, settings, fingerprints, counts, category labels and estimates. Even an aggregate can reveal an individual in a small group.
2. Immediately after saving, expand **Apply saved workflow to another table** in chat. Reviewing the next plan replaces the current preview. To keep the first chart in the transcript, save the chart instead and reopen the workflow through **Projects → your project → Artifacts**. You can inspect the estimates without a file. They came from a browser calculation. To verify them, select the original CSV or TSV under **Original or new table**, or **Use built-in example** for the sample. Solvio locks the original mapping and checks the recalculated results against the saved version.
3. To reuse the plan, choose the second table instead. Solvio matches exact header names even if columns moved. Map **Week 8 fatigue** to **Follow-up score** only after confirming what the new field measures. Each saved field needs a distinct column. Choose **Review mapped steps**, check the observed counts and approve the run. The methods, units and missing-value rule stay fixed across versions.
4. Expand **Compare with v1** after running, or choose **Save version** and use **Compare with** when you reopen the workflow. Groups align by label. **Absent** means a label is missing from that run. **Unavailable** means a statistic could not be calculated. Neither means zero. Check denominators and cohort differences before interpreting the results. This comparison does not test for a difference between cohorts.
5. Only the latest version can be extended. To branch from an earlier version, choose **Save as a separate analysis in this project**. Project permissions, deletion and the shared 50-version limit apply as [described below](#save-to-a-project).

**Compare data coverage.** When the two inputs differ, the coverage plot shows the observed fraction of all rows at each step, with the numerator and denominator alongside each bar. Scatter steps require both values. Group comparisons and baseline-by-follow-up steps count recorded primary values even when a group label or follow-up is missing. The plot cannot establish why records are incomplete or whether two cohorts differ statistically.

To keep this figure after a new run, select **Save coverage comparison instead of the selected step** and **Save chart to chat**. Choose **Inspect coverage** to focus a question on one step and version. Export **Figure SVG** at 85 or 175 mm or ask for a report with methods and figures. The chart retains measurement names, counts, missing-value settings and version labels. It omits raw pairs, group values and replay settings.

Keep the source files. Workflow saves omit table rows, plotted pairs, unused headers, filenames and chat messages. Reusing the workflow makes no model request. Save a chart or summary in the transcript separately to discuss a run.

### Verify or reuse a workflow file

For a colleague who has their own copy of a table, you can share a small JSON file called a **run manifest**. No project membership or model call is needed. Review the file before sharing it.

1. In chat, choose **Tools → Data → Example datasets → Try sample data → Build workflow**. Check the three steps, approve them and choose **Run 3 steps**.
2. Expand **Reuse this workflow · Run manifest** below the summaries. Review the counts and choose **Download workflow manifest**. Keep the original CSV or TSV separately.
3. Open a table in chat. For the example, choose **Tools → Data → Example datasets → Try sample data** again. For a file you supplied, expand **All analysis methods and replay options**. Select **Reuse workflow** and choose the JSON file. **Replay analysis** accepts a different format for individual analyses.
4. Select **Review mapped steps**. Check each measurement, unit, missing-value rule and denominator. Approve the steps to calculate in the browser. Saving a chart or summary to chat remains a separate choice.

**Same table.** Solvio locks the column mapping, recalculates every step and checks each report against its fingerprint. With the example, both week 8 summaries use 14 of 16 rows, while the scatter plot has 13 complete pairs. A mismatch stops the comparison and identifies the step. Successful verification confirms the calculations agree with the file. It cannot establish whether the study design or interpretation is sound.

**Different table.** Even a change in line endings changes the input fingerprint. Solvio matches exact header names and requires a distinct column for each field. Check that a renamed score refers to the same instrument and visit. A new run shows coverage alongside the original counts, which remain unverified. Downloading the new manifest records the previous manifest's checksum as its parent. Keep both files to trace the change. For side-by-side estimates, use [project workflows](#reuse-a-workflow-across-tables).

The manifest includes selected headers and column positions, units, the final two to four steps, chart selection, counts, calculation versions and SHA-256 fingerprints. It omits source rows, category values, plotted pairs, filenames, prompts and the reasoning behind follow-up checks. Headers and counts can still reveal sensitive information. The checksum detects edits but does not identify who made the file. The importer accepts only built-in table methods and requires a matching fingerprint of the table calculation source files. If the software differs, use the matching build or review a fresh workflow. Report hashes follow chat replay conventions, rounding noninteger results to ten significant digits. Use HTTPS or localhost.

### Reuse a research skill

After a differential expression or survival analysis, choose **Save workflow to project** to keep the reviewed settings and aggregate results. Check labels and small groups before saving. Project members with access can see these records.

- **Expression** keeps the contrast, method, correction, cutoffs, column positions and counts of tested, skipped, higher and lower genes. Individual sample headers and gene lists stay out of the workflow. Assign sample columns again for a different matrix, even when the column order looks familiar.
- **Survival** keeps the time, event and group mappings, cohort counts, events and medians. Optional comparisons include test results and Cox hazard ratios with 95% confidence intervals. Verify the time origin, units, event coding and reference group for every cohort.

Open the workflow in **Artifacts**. Select the original table to verify a result or a new table to review its column mapping. Choose **Review mapped settings** and check the design before running. For example, confirm that follow-up is still in months and that an event still represents the same endpoint. Compare the aggregates before saving a new version. Keep the source files for verification. Saving a workflow does not save the interactive plot to chat.

### Save to a project

For AnnData, [save and compare aggregate reviews](anndata.md#save-and-compare-reviews) in a personal project. The instructions below cover individual CSV and TSV analyses. For multi-step plans, see [Reuse a workflow across tables](#reuse-a-workflow-across-tables).

Sign in, run a numeric summary, category count, group comparison or scatter plot and choose **Save to project**. Select a project or create one, name the analysis and review the destination. Saving uploads **the entire CSV or TSV**, including unused columns, along with the analysis name, settings and results. It omits your original filename, question and chat. Saving makes no model request.

1. Open the project in the sidebar and select **Artifacts**. Select a version. The server verifies the stored table and report hashes. Your browser checks the file fingerprint, recalculates the result and compares it with the saved report. If the numbers differ, inspect the warning. Only recalculated values appear in plots and exports.
2. Ask a follow-up such as **Compare by Group** or change the print settings on a chart. Choose **Save version** to add a revision using the original table. The session history and saved version numbers are independent.
3. Select **Earlier versions** to revisit an older result. To branch from it, choose **Save version → Save as a separate analysis in this project**. Only the latest saved version can be extended. If a collaborator saved first, reopen their latest result or save separately.
4. A private project is visible to its owner. In a lab, everyone with project access can open the full table. Editors and owners can save. Only the owner can delete a saved analysis, which removes all its versions and its table. Deleting a project removes its analyses. Copies already opened, downloaded or saved separately remain independent.

Projects hold up to 50 saved versions in total. Use localhost or HTTPS for fingerprints. Guests can’t save here. Imported public tables and Python run results can’t be saved here either. Download them instead.

### What leaves the tab

- [**Save summary only**](research.md#bring-a-result-to-chat) stores the summary, labels and selected values on the server. **Save chart to chat** also stores [the plotted data](research.md#explore-a-saved-chart), which can include individual pairs or follow-up times. **[Save settings for replay](research.md#reproduce-and-revise-an-analysis)** separately stores settings, column positions and file and result fingerprints. Review those fields before saving and keep your original file for local recalculation. Asking about a result sends the summary and any explicitly chosen values to your model.

- **[Request a revision in chat](research.md#request-a-revision-in-chat)** to change a supported setting. **Verify and preview change** runs locally. Saving adds the request, revised summary, settings and fingerprints to chat. Saving the interactive plot requires a separate selection.

- **Save workflow to project** stores the plan, selected headers, fingerprints and aggregate results on your Solvio server. **Save to project** for an individual table analysis stores the full table and analysis. Both stay until deletion, independent of chat retention settings.

- When enabled, [public dataset imports](public-datasets.md) request a specific file through the web service. Only the registered file request goes to the source. The optional [catalog planner](public-datasets.md#ask-for-a-table-in-chat) sends the question, listed dataset IDs, titles and column descriptions to the selected model for one suggestion. Fetching the table requires a separate action. [Public analysis replay](public-datasets.md#replay-a-public-analysis) uses the saved CSV in the browser.
- Dropping a file, using the default question button, reviewing, calculating and exploring results send no table or question to a model or the Solvio server.
- **Ask model to choose** sends the reviewed question, total rows, missing-value rule and selected checks with their step numbers, observed counts, diagnostic flags and column labels. Even these counts can reveal sensitive information. The request excludes category values, individual measurements, file details, previous questions and chat history.
- **Ask model to plan** shows a separate review with the provider, model, reasoning choice, question and each column's ID, editable label and inferred type. Clear a label to omit the column. Check the question too, since a suggested question can include original column names. **Send for planning** sends the reviewed question and remaining column metadata. Rows, example values, filename, chat history and project context are excluded.
- The model can propose one operation, column IDs and a missing-value rule. For Python drafts it can also request a histogram. For a line fit it can select a scale for each axis. Both the server and browser check the response. Review the result before running it. A rejected proposal or provider failure leaves local analysis available. Lab policy, usage accounting and [daily limits](search.md#lab-limits) apply. A cancellation cannot recall information already sent to a provider.
- **This browser** downloads a fixed Python runtime from the Solvio site after approval. No table values, labels, settings, hashes or results are uploaded by the calculation. An optional model planning request has its own disclosure.
- In the [bootstrap pilot](bootstrap-pilot.md), **Review local run** sends the selected environment ID, settings, unit, counts and fingerprints to the local web server. **Approve & run in Podman** (or **in Docker**) sends only the projected numeric data with the approval. Excluded rows are all nulls.
- In the optional [repeated visits pilot](visit-pilot.md), **Run in Podman** (or **in Docker**) sends the file fingerprint, column positions, units, missing-value rule, approved numeric pairs and temporary participant numbers to the local web service and its runner. This is a separate disclosure from model planning.
- **Use as a text attachment instead** leaves data chat. Sending the regular chat question then stores and sends the filename and extracted text with the question. The [attachment limits](../README.md) apply.

## Fit a line in the browser

Choose **Tools → Data → Example datasets → Try sample data → Fit line**. You can also type “Fit a line for Week 8 fatigue versus Baseline fatigue. Treat NA as missing.” For help choosing a method, select **Ask model to plan → Python fit** and review the metadata before sending. The model can suggest settings. Solvio assembles the Python program locally.

1. Confirm X (predictor), Y (response), and the missing rule. With common missing markers, the sample has 13 complete pairs and three exclusions. Blanks, NA, N/A and NULL count as missing under this rule. Every complete row counts once, even for repeated visits.
2. Choose linear or base-10 log independently for each axis. All included values on a logged axis must be positive. X must vary. Expand **Review the Python program** and select **Approve and run fit**. Use localhost or HTTPS. The browser loads the bundled Python runtime and passes complete numeric pairs to a temporary worker. Cancel to stop the worker.
3. Hover over a point or focus the figure and use the arrow keys to follow a row between panels. A residual is the observed response minus its fitted value. Curvature, clusters or a widening spread can indicate that the line misses structure. RMSE is the square root of the mean squared residual across the included rows. Interpret all results on the displayed scales. For example, when only Y uses log10, the slope is in log10 units per original X unit.
4. Choose **Revise fit** to change settings and approve a new run. Use **Artifacts → History** to move between versions. Download the two-panel SVG at 85 or 175 mm and the diagnostics CSV with original row numbers. Under **Reproduce in Python**, download the script and original-scale complete pairs separately. Keep the input and diagnostics private. Fit versions disappear on reload or leaving Data Chat.

Ordinary least squares minimizes the sum of squared residuals and accepts 3–2,000 complete pairs. Theil–Sen uses the median slope over pairs with distinct X values and the median of Y minus slope times X for the intercept. It accepts 3–300 complete pairs because the number of slopes grows quadratically. The two methods can differ sharply with outliers. Both describe an unadjusted association. Neither accounts for repeated observations or establishes causation.

## Python drafts

Choose **Bootstrap** in a data chat to select a template without a model or container. Alternatively, type “Give me a bootstrap interval for the median Week 8 fatigue. Treat NA as missing.” Choose **Ask model to plan → Python draft**, check the disclosure and select **Send for planning**. The server and browser validate a single choice of method, column IDs and missing rule. The browser builds the script from fixed templates. A successful request replaces your prior draft. Closing and reopening the editor preserves the current draft until you leave data chat or reload.

1. Choose a mean, median or mean paired change. Check the original column names and supply a unit, such as points. For paired change, each row needs the same participant's before and after measurements in the same unit. The statistic is the mean of after minus before. Never pair unrelated columns or treat repeated visits as independent people.
2. Check the missing rule and preview. On the sample, Week 8 fatigue has 14 complete rows and two exclusions with the common missing markers enabled. Input is a JSON array of rows in file order, each containing one number or a before and after pair. Missing cells become `null`. The template drops incomplete rows without imputation. It accepts 2 to 2,000 complete rows.
3. Review the source. The template uses Python 3.12+ and its standard library, reads the JSON array from standard input and writes a JSON object with `included`, `excluded`, `estimate` and `interval95`. It resamples independent observations or within-row differences with replacement 2,000 times using a configurable seed (default 42). The interval uses interpolated 2.5th and 97.5th percentiles and returns `null` when both endpoints coincide. Small, biased or dependent samples can produce misleading intervals. Check the sampling design and exclusions independently.
4. Edit the script if needed. Changes invalidate review. **Discard edits** restores the template. **Mark reviewed for export** enables separate downloads of the script, a review record and optionally the numeric input. The input includes **all rows** of the selected columns, including incomplete rows. Keep it private. The record contains the template settings, optional model proposal, edit status and SHA-256 fingerprints of the file, numeric input and script. Use localhost or HTTPS for fingerprinting.

**Mark reviewed for export** only enables downloads. Local execution of the generated template requires a separate review and approval. Edited scripts may no longer match the template's methods, dependencies or output contract. The separate repeated-visits runner accepts only its fixed script.

## Run reviewed Python

For a simulation without a file, the [imaging example](scatter-pilot.md#try-it) uses a restricted NumPy program in a dedicated Podman container to visualize the effect of a simulated tilt on bead positions.

### Paired measurements

Ask “Estimate the mean paired change from baseline to week 8 with a 95% bootstrap CI.” Choose a CSV or TSV. Solvio matches the two headers, including spaces in place of underscores. Confirm **Before** and **After** even when the table lists visits in reverse order. Change means **After minus Before**.

Select a distinct **Participant ID** column. Solvio checks for missing and repeated IDs locally before dropping incomplete pairs. A unique ID alone cannot establish independence. Check the visit order, independence and shared unit, then review and approve the calculation. The interval uses 2,000 bootstrap resamples of the complete differences. It describes participants with both measurements. Missing visits can affect how well that group represents the whole cohort.

The default run uses Pyodide in the browser. If an administrator enabled the [container runner](bootstrap-pilot.md), you can instead select **Server container** before confirming. Review sends settings, counts and fingerprints. Run approval sends only the two numeric values for each complete pair and two nulls for each incomplete pair. Participant ID values stay in the tab. **Verify in browser** offers a separate, approved replay using the same seed.

**Inspect missing visits.** Review exclusions before approval. On a saved paired interval chart, choose **Missing pairs** to focus a question on which visit was missing. The SVG and report keep aggregate counts for baseline only, follow-up only and both missing. These counts cannot explain why visits were missed.

**Reproduce a public example.** With R installed, run `Rscript --vanilla benchmarks/cohort.R --example > chick-weight.csv` in the repository root. Ask “Estimate mean change from BaselineWeight to Day21 with a 95% bootstrap CI.” Choose the CSV, select `ID`, use grams (`g`) and seed 42. The R ChickWeight example has 45 complete pairs and five missing day 21 measurements. The mean increase across complete pairs is 177.62 g with a 95% percentile interval of 156.15 to 198.12 g. This pooled descriptive estimate does not compare diets. The Chromium benchmark checks the browser result against an independent R calculation from the original long table using the same resampling indices.

Choose **Tools → Data → Example datasets → Try sample data → Review paired change**. Inspect the proposed method and select **Review browser run → Approve & run in browser**. The [oncology tutorial](research.md#measure-within-person-change) explains why the calculation uses 13 matched participants while the week 8 mean below uses 14.

For your own table choose **Bootstrap → Mean paired change**. Each row must represent an independent pair with measurements in the same units. Solvio subtracts before from after and reports missing baseline, missing follow-up and both missing separately. For up to 60 complete pairs, the SVG links measurements to ranked changes. Hover or use the arrow keys to inspect original row numbers. Larger runs use the change distribution plot. The SVG includes individual data. The numeric export masks both values of incomplete rows.

### Browser bootstrap

Ask “Estimate the median cholesterol with a 95% bootstrap confidence interval.” Choose a CSV or TSV with one independent observation per row. Solvio suggests an exact matching numeric column or asks you to choose one. Review the measurement, missing markers, unit and seed. Choose **Review browser run** and **Approve & run in browser** to calculate the result locally with Pyodide. The same path supports the mean. It uses 2,000 resamples of the complete values and requires 2 to 2,000 usable rows. Repeated measures, clustering and weighting require a different design.

**Save chart to chat** keeps an aggregate interval plot. Select **Estimate and interval** or **Sample and method** to ask a follow-up. Use **Figure SVG** for an 85 or 175 mm export or ask for a report with figures. **Save summary only** keeps a text summary and the estimate. Neither option saves the plotted observation array. Small samples and interval endpoints can still reveal individual values. Download the original observation plot and Run JSON separately before leaving the analysis.

Try the same calculation with the built-in example.

1. Choose **Tools → Data → Example datasets → Try sample data → Bootstrap**. Keep **This browser** selected if a server container is available.
2. Select **Mean**, **Week 8 fatigue** and **Blanks, NA, N/A, NULL**. Enter `points` and keep seed 42. Check that 14 rows are complete and two excluded.
3. Inspect the script. Select **Review browser run**, check the settings and fingerprints, then **Approve & run in browser**. The first run loads about 13 MiB of runtime files. Use **Cancel run** to stop the worker. A changed setting, script or destination requires another review.
4. The synthetic mean is **44.571 points** with a 95% percentile interval of **37.214 to 52.216**. Hover over a dot for the original row number and value. Choose **Revise analysis** and try **Median** to get 43 points with an interval of 38 to 53.
5. Use **Artifacts → Python runs** to reopen the last ten browser results in this data chat. Leaving or reloading clears them. Download **SVG**, **Python**, **Run JSON**, **Numeric input** or [**Notebook ZIP**](#reproduce-in-jupyter) to keep your work. The SVG includes observations. Numeric input preserves row order and masks both cells of an incomplete pair. Run JSON includes the settings, hashes, script, runtime identity and summary statistics.

The [browser worker](execution-portability.md#browser-execution) takes a fixed method, seed and projected numeric rows. It accepts no free-form Python. A failure stops the run. Solvio never resubmits to a server on your behalf. For a background job or an optional Seaborn histogram, choose [Server container](bootstrap-pilot.md) where available and review its separate data transfer.

### Replay a bootstrap run

With a completed server result open, choose **Verify in browser**. Solvio checks the run against the table in this tab and shows both environments. Review the settings and choose **Approve & replay in browser**. This uses the original seed without submitting another server job. Compare the unrounded values before interpreting any difference. Use **Back to result** to leave the review.

Keep the original CSV or TSV and the **Run JSON** download from a completed bootstrap analysis. You can check a browser or container run after its session ends, even without a container runner or a model.

1. Reopen the original table in Data Chat. For the example above, choose **Tools → Data → Example datasets → Try sample data** again. Select **Replay a bootstrap run** on the welcome screen or under **Artifacts → Python runs**.
2. Choose the matching **Run JSON** file, up to 256 KiB. Solvio checks the exact table bytes, projected numeric values, row counts and Python against the installed template. A different delimiter, edited cell or changed line ending can break the match. If a check fails, use the original files or start a new analysis. The separate numeric input, draft review and public analysis downloads serve different purposes.
3. Review the method, columns, unit, missing rule, exclusions, seed and saved results. Inspect the bundled Python and fingerprints. Check for a changed Python version, Pyodide build or execution environment. Fingerprints establish consistency with the open table and template. They do not authenticate an author or establish that saved results are correct.
4. Choose **Approve & replay in browser**. The browser runs only Solvio’s fixed routine and keeps both files on device. No embedded code runs. A container histogram is skipped. Canceling leaves previous results intact.
5. Open **Compare unrounded values** to see both estimates and 95% intervals. The comparison uses exact numeric equality, including whether each interval collapsed. Differences open the comparison automatically. The chart always displays the new calculation. Check the source of the saved file and the environment before relying on a difference.

The replay gets its own entry in **Artifacts → Python runs**. Its **Run JSON** includes the new result, the prior run ID, the imported file’s SHA-256, the saved environment and numbers, and comparison flags. Reopening that export uses the latest run as the baseline. Keep the earlier file separately for its full history.

### Reproduce in Jupyter

A collaborator with permission to use the measurements can reproduce a reviewed mean, median or mean paired change without a Solvio account. The same export works for completed browser runs, container runs and replays.

1. On the result, choose **Notebook ZIP**. Solvio creates the archive in your browser. It contains an unexecuted `analysis.ipynb`, the approved `bootstrap.py`, a `pyproject.toml` pinning Python, JupyterLab and the kernel, and a short README. Downloading or opening it starts no analysis.
2. Choose **Numeric input** on the same result. This file contains measurements. Transfer it separately through an approved channel. Confirm the measurement units with your collaborator. The ZIP omits the data, saved results, filenames from the original table, column labels and free-text units. It retains run identifiers, column positions, settings and fingerprints.
3. Extract the ZIP into its own directory. Place the matching `bootstrap-<run prefix>-input.json` there, using the exact filename in the README. Keep the bytes unchanged. Run `uv run jupyter lab analysis.ipynb` in that directory. Initial setup may download Python and packages.
4. Review the code and choose **Restart Kernel and Run All Cells**. The calculation runs offline using the recorded Python version. It checks the numeric file’s SHA-256 before parsing it, runs 2,000 resamples and checks the counts, estimate and both endpoints at full precision. A collapsed interval must also match. On success, inspect the table and observation plot. Keep any container histogram separately.
5. If a check fails, verify the file, interpreter and code against the original run. Even an added newline changes the file fingerprint. The **Origin** section identifies the exact **Run JSON** by SHA-256. For a replay, the notebook checks the new calculation. A checksum alone cannot establish who created the archive.

For the sample mean above, expect 14 complete rows, two excluded rows and an estimate of 44.571 points after rounding. **Saving the executed notebook can retain observed values in the figure.** Treat it like the numeric input.

### Container execution

The personal container runners are optional. They work only in a local, single-user installation, not in labs or production, and are off by default.

| Analysis | What runs |
| --- | --- |
| [Bootstrap intervals](bootstrap-pilot.md) | The reviewed template, with an optional histogram |
| [Regression, group comparisons and curves](#check-a-regression-in-a-container) | A program that Solvio assembles from fixed operations, with an optional R check |
| [Repeated visits](visit-pilot.md) | One fixed script |
| [Synthetic 3D scatter plot](scatter-pilot.md) | A restricted NumPy program that you can edit |
| [AnnData files](anndata.md) | Fixed quality checks and summaries, with Podman only. The runner gets the whole file |

Every run needs your approval, works offline and gets only the approved input. The runner queues approved jobs. [Recent runs](visit-pilot.md#recent-runs) keeps repeated-visit results for 24 hours. Edited table scripts can only be exported.

Programs that a model writes for your question run on a separate worker. See [Write code for a question](#write-code-for-a-question).

### Network access and dependencies

Analysis containers have no network while they run and can’t install packages. This also applies to [generated code](#write-code-for-a-question).

- **Packages.** Choose an image that your administrator installed. The Python planner can [request a histogram](analysis-environments.md#ask-for-a-histogram), which needs the optional Seaborn image. If it is missing, **Download package request** saves a file for the administrator to review. It installs and sends nothing.
- **Public tables.** The web service can [import a verified public table](public-datasets.md) before the analysis. Imports are off by default. Administrators can allow specific files or require approval for each download. Lab owners can narrow access.

### Review a failed run

The single-user [synthetic scatter](scatter-pilot.md#review-a-suggested-edit) and [bootstrap](bootstrap-pilot.md#recovery-and-retention) pilots allow one separately approved retry per failed run. This includes interrupted jobs, queue timeouts and a changed runner image. Check history after a disconnect. A pending, completed, canceled or deleted job cannot be retried. A retry cannot start a retry chain, even across tabs or after restarting the runner. Deleting the retry keeps the original attempt marked as used.

The runner drops the submitted payload when the job ends. For recovery it retains the reviewed program or bootstrap settings, hashes, environment and a failure category. No raw logs, numeric rows or coordinates go to the model. A retry must match the original program and input. You can review a different installed image. The container stays offline. To change an analysis, create a separate draft and review it as a new job.

Restart the web process, worker and pilot runners when upgrading. Each runner updates its private SQLite queue on startup. For [two-step histogram recovery](bootstrap-pilot.md#resume-a-histogram), [rebuild the optional figure image](analysis-environments.md) before restarting the bootstrap runner.

## Expression, forest and survival plots

Type `/expression` or ask for a volcano plot in the [main composer](research.md#start-a-skill-in-chat). [Differential expression](research.md#explore-differential-expression) accepts normalized log₂ matrices for two independent groups or complete results tables with raw p-values. Open the skill before choosing larger files to use its 16 MiB limit. Adjustment runs once across all tested genes. Table filters never redefine the family.

The [forest plot skill](research.md#compare-reported-estimates) displays reported estimates and confidence intervals from a reviewed CSV or TSV.

Ask for [cumulative incidence](research.md#estimate-cumulative-incidence) with a named competing event to estimate first-event probabilities. For adjusted incidence and event-specific rates, ask for [Fine–Gray and cause-specific models](research.md#model-competing-events) and name the baseline predictors. Review bootstrap bands alongside observed probabilities and compare a cohort-only refit. [Investigate a selected time or regression estimate](research.md#investigate-an-estimate-in-pubmed) to connect a saved result with literature and a manuscript draft. For a single event, ask for a Cox model with baseline adjustments to inspect global and per-coefficient time trends. Save each result with **Save chart and settings** from the curve view and [prepare a report in chat](research.md#prepare-a-report-in-chat) to compare endpoints alongside regression results.

The [Kaplan–Meier skill](research.md#estimate-survival-over-time) takes individual follow-up times and right-censoring codes. Verify the time origin and status before plotting. Use the event table to inspect ties and numbers at risk. Select [a global log-rank test or Cox regression](research.md#compare-survival-across-cohorts) under **Compare survival** to review cohort contrasts, numeric baseline predictors and proportional hazards checks.

## Where analyses run

| Where | What runs there |
| --- | --- |
| Your browser | The built-in methods. This is the default. |
| Python in your browser | The [bootstrap](#browser-bootstrap) template and [line fits](#fit-a-line-in-the-browser), with [Pyodide](execution-portability.md#browser-execution). |
| A local container | The fixed analyses under [Container execution](#container-execution), for a single-user installation. Podman is the default. [Rootless Docker](execution-portability.md#rootless-docker) on Linux is also possible. |
| A shared project runner | [Built-in R and Python checks](lab-compute.md) in labs that an administrator enabled. |
| A remote worker | [Programs that a model writes](#write-code-for-a-question) and your [saved methods](#save-a-method-and-use-it-again). |

Solvio never moves an analysis from your browser to a server without your approval.

**Can I send this workflow to Slurm?** No. Data Chat workflow files replay supported table steps in the browser. The [Nextflow and Slurm developer test](hpc-testing.md) runs a separate, fixed synthetic example.

Generated code, model access and remote execution each require separate deployment policy. Your organization decides [which data each of them may handle](system.md#use-internal-data).
