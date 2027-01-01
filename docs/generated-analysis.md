# How generated analyses work

Ask a question about your files. When no [built-in method](chat-analysis.md#try-statistics-in-chat) covers all of it, a model writes a Python or R program for the full question. Solvio runs the program in an isolated container, checks the result and shows the answer, figures, tables and code in the chat.

- **To use it,** see [Write code for a question](chat-analysis.md#write-code-for-a-question) and [Research a question in several steps](chat-analysis.md#research-a-question-in-several-steps).
- **To see how often it is right,** see [How accurate it is](accuracy.md).
- **To set it up,** an administrator [adds a worker](workers.md#add-a-worker) on the Workers page. [How generated code is contained](code-isolation.md) describes the containers.

The original files go to the Solvio server and to a worker. The model receives the column names and what the program prints, which can include values from your files.

## What the researcher sees

> Fit a four-parameter logistic curve of viability on dose for each compound and report the IC50 with a 95% interval.

1. **Choose.** If a built-in method covers the whole question, Solvio runs it. If one covers part of it, the card offers **Run this analysis instead** and **Write code for the full question**. If none applies, only the second appears. Asking for code by name goes straight to approval.
2. **Approve.** One approval covers the question. The card names the files that will leave the browser, the model, what the model will see, the time limit and the maximum number of runs.
3. **Follow along.** The chat shows each step: writing the program, running it, fixing an error, checking the result. You can stop it, or leave the page and come back.
4. **Read the result.** The answer comes first, then figures and tables, sample sizes and exclusions, how each part of the question was handled, and the code.
5. **See it checked.** The answer appears as soon as its first checks pass, labelled **checking**. The [remaining checks](#checks) take a minute or two and can still fail it. If you stop them, you keep the answer.
6. **Continue.** **Change this analysis** starts from the saved program. Ask for “a log scale”, “without the vehicle control” or “by batch”. The earlier version stays in the chat.

The program can also decline. If you ask about smokers and the file has no smoking column, the right answer is to say so.

### Labels

| Label | Meaning |
| --- | --- |
| **Verified method** | A built-in method, tested against independent references. |
| **Generated code · checking** | The answer passed its first checks. The program is being tested. |
| **Generated code · checks passed** | The model named after the label wrote the program for this question. The result lists the completed checks. |
| **Generated code · partly checked** | Only the first checks were done. You skipped or stopped the others, or the repeat runs or second program didn’t finish. |
| **Generated code · checks failed** | The model used all its runs and a check still fails, or a later check found a problem. The result names it first. |
| **…, with a warning** | Added to any of these labels if the program [removed rows as duplicates](#removed-duplicates) and you should check that they are copies, or if it passed over [a problem in the data](#problems-in-the-data). |

The label is part of the saved result. It appears in reports, exports, shared chats and the text sent with follow-up questions. **Generated** always means that a model wrote the program. A generated answer never becomes “verified”.

**The model is named.** Every generated answer says which model wrote its program. **Code and output** names the model for each program, including the second one. A research report names the model that planned the steps and wrote the summary. A saved method names the model that wrote it, and says that no model was used to run it. Copies, ZIP downloads and [files saved from a result](data-library.md#save-results-and-see-where-they-came-from) carry the same names.

## How a run works

```mermaid
flowchart TB
    accTitle: How a generated analysis runs
    accDescr: You approve a question and its files. A model writes a program, which runs in an isolated container. An error or a failed check goes back to the model. A sound result appears in the chat, is tested by repeat runs and a second program, and gets its final label.
    Q[Your question and files] --> A[You approve]
    A --> M[A model writes a program]
    M --> X[It runs in an isolated container]
    X --> C[First checks]
    C -->|Error or failed check| M
    C -->|Sound| R[The answer appears in the chat]
    R --> S[Repeat runs and a second program]
    S --> L[Final label]
```

- **Writing.** The model receives the question, column names and types, the number of blank and distinct entries, any [problems found in the files](#problems-in-the-data) and the list of installed packages. It often looks at the data first and analyses it in a second run. Any configured model can do this.
- **Requirements.** Solvio passes on the parts of the question that a built-in method would ignore. The result must say how it handled each one, for example “smokers: kept rows where `smoker` is yes, 41 of 120”. A requirement without an answer fails the checks.
- **Repairs.** If a run fails, the model sees the end of its error output and corrects the program. A question has up to four runs of ten minutes each, including the first look at the data. When they are used up, the chat shows the last error and the code.
- **Rereading.** Before it answers, the model compares its program with the printed counts and can send a correction. It also confirms before it says that the files can’t answer the question.
- **Numbers.** Solvio shows the estimates from the program’s own result file. If the answer contains a number that isn’t in that file, Solvio asks again. After two more tries it removes those sentences, or the whole answer if the first sentence is one of them. The estimates always appear.

**Interruptions.** A question continues from its last saved step after the server restarts, and finished programs don’t run again. A lost connection to the model is tried again twice. If the server crashes while a model is writing, the question ends after about four minutes and asks you to retry. If only the checks were left, it keeps its answer.

**What programs can use.** One image holds everything, and a program can’t install more:

- **Python:** NumPy, pandas, SciPy, statsmodels, Matplotlib, seaborn, scikit-learn, umap-learn, lmfit and Biopython. For single-cell data, AnnData, Scanpy, igraph and leidenalg.
- **R:** the tidyverse, survival, lme4, lmerTest, emmeans, ggrepel and pheatmap.
- **Bioinformatics in R:** limma, edgeR, DESeq2 and sva, with human gene and Gene Ontology annotation. There is no apeglm, ashr, fgsea, clusterProfiler or mouse annotation.

## Checks

Checks look for wrong answers that run without errors. They catch calculation errors. They can’t show that a method suits the study design.

**Before the answer appears**, without another model call:

- **Rows** read match the file as Solvio reads it. Rows used and excluded add up.
- **Group sizes** match a count that Solvio makes in the file itself. Rows with a blank outcome or covariate may be left out of one group and kept in another. A group that column values can’t define, such as age over 60, is not counted.
- **Numbers** are finite, intervals contain their estimate and p-values lie between 0 and 1.
- **Directions.** Estimates, test statistics and stated directions agree in sign.
- **The interval of a Hodges-Lehmann difference** is as wide as it says. Programs often write this formula by hand, and a common slip halves the margin. Solvio tests the interval on the values in the file. It needs two groups of at least five that column values define, and one outcome column. With many equal values a slip can go unnoticed.
- **Donors, not cells.** With [single-cell data](#single-cell-data), a warning appears if a program compares cells as if they were independent.
- **Samples of a public study.** The program reads the [groups that you confirmed](chat-analysis.md#ask-about-a-public-study) and reports each with its number of samples. If you didn’t confirm any, the answer starts with a warning.
- **Requirements and numbers.** Every requirement has an answer. Every number in the answer is in the result.

**After the answer appears.** Clear **Check the answer** on the card to skip these.

| Check | How it works | Fails when |
| --- | --- | --- |
| **Same numbers when run again** | Solvio runs the program twice more on the same files. | A value moves by more than 1% of its interval, or a p-value by more than a fifth. |
| **Numbers come from the data** | It runs on three random halves of the rows. Files that share an ID lose the same rows. A sheet that describes the columns of another file, such as samples and their counts, stays whole, unless the program used only the sheet. | An estimate and its interval or p-value never change. |
| **No effect when shuffled** | It runs on 40 copies with the outcome column shuffled. Survival time and event move together. When each row is a gene, whole samples can swap places. If everyone was measured in each group of a public study, each person’s own samples swap. See [Shuffling](#shuffling). | Effects appear far more often than chance allows, such as 8 of 40 at the 5% level (10 of 40 when many estimates are tested), a prediction stays strong, or a typical copy still finds more than a few of the genes. |
| **Second program** | A model gets the question, the files’ column descriptions, and the names and definitions of the quantities to report. It never sees the first program or its values. | Values differ by more than half of the 95% margin of error, intervals differ twofold in width, p-values fall on opposite sides of 0.05 and differ fivefold, a number of groups differs, or the programs kept different rows and got different results. Smaller differences are marked in the table. |
| **[Joined table](#joined-tables)** | For a step that saves a table for later steps. The second program builds it too, and Solvio compares the two row by row. | Rows or entries differ by more than rounding or spelling. |
| **Built-in method** | The browser calculates the closest built-in result, as it would without generated code. | The direction is reversed. Otherwise both results are shown, because the methods differ. |

The first three share one container run of up to three minutes, so a slow program gets fewer copies. The second program has up to three runs. By default the same model writes it in a separate request. Pick another model on the card to make a shared mistake less likely.

**Not tested** never fails an answer. A check says so when it doesn’t apply or couldn’t finish. For example, a number that may come from a sample sheet alone isn’t tested on half of the rows, and neither is a number about one row, such as one gene.

### Shuffling

- **It needs a column of the file.** If a program names one that it made, such as a yes or no for each cluster, Solvio asks for the file’s column that it came from. If there is none, that result is left out, and the check names it.
- **Samples in columns.** A table with a row for each gene often names the groups only in its headings, such as `ctrl_1` to `ctrl_5` and `drug_1` to `drug_5`. Solvio then swaps whole samples between the groups. A sound comparison finds almost no genes in such a copy. This tests the number of genes that differ, not each gene. It needs a single file and at least three samples in each group.
- **One measurement at several times.** A file can hold pain 1, 2, 24 and 48 hours after surgery in columns of their own, up to 60 of them. Solvio moves all values of a person together. With three or more times, it also mixes the values within each person, so that a change over time disappears as well. The names may differ only in the time, such as `pain_1h` and `pain_24h`. Columns that are only numbered, such as `pain_1` to `pain_8`, are not mixed this way, because they could be different markers.
- **Survival time from dates.** If a program works out the time from two dates in one file, Solvio moves all of a person’s dates together with the event, apart from the date of birth and dates that define the groups. An effect of the calendar year itself isn’t tested this way.
- **Everyone in each group.** In a public study, a person can have a sample in every group, such as treated and untreated cells. Each person’s own samples then swap. With fewer than five such people, this gives the real groups back too often, so the check is left out.
- **It doesn’t apply** to paired, one-sample and descriptive results, equivalence tests, Poisson models, or measures of fit such as AIC and calibration.

### Figures

Before it answers, the model looks at the figures that its program drew. It looks for text that is cut off or overlaps, legends that hide data, empty panels, misleading scales, missing or wrong labels and units, and anything that disagrees with the result. It can then send a corrected program, which counts towards the limit of four runs. If a fault is left when the runs are used up, the model is told to name it in the answer.

- The model sees up to four PNG figures, the main one first. It doesn’t see SVG or PDF files, or figures over 3.5 MB or 8,000 pixels a side. A figure adds up to about 4,800 input tokens.
- The result lists this under its checks. It says **Not tested** if [the model can’t see images](models.md#models-that-can-see-images), the figures are too large or the provider doesn’t accept them.
- Text inside a figure is treated as data. The model is told not to follow it and to take no numbers from an image.

The model can miss a fault. Check that a figure supports the conclusion before you use it.

### Removed duplicates

Two equal rows can be a copy, or two samples, wells or doses with the same reading. A second program can make the same choice, so Solvio treats rows that a program removes as duplicates separately.

- **The model is told** to remove rows only if the question or the file shows that they are copies.
- **Solvio counts the exact copies in the file.** If more rows were removed than that, at least some of them differ, and the result says so.
- **The program also calculates the result with the rows kept.** If it changes, a warning above the answer gives both numbers. If the program doesn’t do this, the warning says so.
- **No warning** appears if a record number or ID that is otherwise unique repeats with the whole row, because that shows a copy. The checks still list it.

A warning doesn’t fail the answer, because removing copies is often right. Solvio relies on the program to report what it removed and why.

### Problems in the data

Two programs that read the wrong column agree with each other, so a second program can’t show it. Solvio looks at each table itself when you attach it, and tells the model what it found before anything is planned.

| Pattern | Example | Why it matters |
| --- | --- | --- |
| **Two times** | A day of death that is filled only for people who died, beside days of follow-up for everyone | With follow-up as the survival time, every death comes too late. |
| **Uneven blanks** | Education is blank for 45% of people who declined a trial and 1% of those who enrolled | Leaving these rows out removes mostly one group. |
| **Jumps from zero** | A gene that is exactly 0 in all untreated samples and in the thousands in all treated ones | This is often a value that could not be measured. It leads any ranking by p-value. |
| **Impossible values** | An age of 0 among adults, a heart rate of 754, or 999 for a missing value | A few such values can shift an average or an adjusted estimate. |

- **A program that passes over one of these** gets one request to look again.
- **You are warned** above the answer if the final program still does so, or if it left out rows whose blanks are uneven. A warning doesn’t fail the answer, because there can be a good reason.
- **A research task lists what matters for its steps** under **Check in the data**, in the plan and in the report.
- **Solvio changes nothing in the file.**

**What the files don’t hold.** For a research task, the planner also names up to three facts that a reader would ask about and no column holds, such as age in a study of survival. The report must mention each. This is the model’s judgment, so it can miss one or name one that doesn’t matter.

**Limits.** Solvio looks for these four patterns only.

- **Blanks** are compared between two groups, not three or more.
- **Times** must be numbers in columns with a name such as `death_day` or `followup_months`. Dates aren’t compared.
- **Impossible values** are known for 15 common measurements, such as age, BMI, heart rate, blood pressure, sodium and haemoglobin. Solvio goes by the column name, and only if the middle value is usual for a person. Codes such as −99 or 999 must repeat and lie far from every other value.
- **A gene on the Y chromosome** or a deleted gene also jumps from zero, and the note says so.
- **Tables** with more than 200,000 rows or 30 million cells aren’t looked at, nor are [files that stay on the worker](chat-analysis.md#ask-about-a-large-file).

## Reproducing a result

Solvio saves every run’s program, input fingerprints, image digest, limits, model and output. There are two ways to repeat a result, and neither uses a model.

**Reproduce** below an answer runs the saved program again on a worker and adds the comparison to the chat.

- **Same files.** Solvio uses only files with the same contents. Uploads are removed after a day, so it may ask you to attach a file again. It brings back project files and tables made by an earlier step itself.
- **What is compared.** Estimates with their intervals and p-values, rows and group sizes, and every entry of the tables that the program saved.
- **Reproduced** means equal to about six digits, since processors round differently. **With small differences** means that a number moved by up to 2% of its interval, as in a bootstrap without a fixed seed. Anything more is **Not reproduced**, and the comparison lists what differs.
- **Figures** are compared byte for byte. One that isn’t identical is marked **Not compared** and doesn’t count against the result, because fonts and software versions change the file. Compare it by eye.
- **Analysis image.** The comparison says so if the program ran on another build of the image, where package versions can differ.

A reproduced result can still be wrong. It shows that the calculation can be repeated, not that the method is right.

**Download code and results** gives a ZIP with the program, results, package versions and a Jupyter notebook, `analysis.ipynb`, in Python or R. The notebook shows the saved output and figures before you run anything. To run it, add your files, which the ZIP leaves out. Its first cell checks that they are the same, and a later one compares the new numbers with the saved ones.

## Lab methods

You can [save a program as a method](chat-analysis.md#save-a-method-and-use-it-again) that runs on new files without a model call.

- **Example with a known answer.** A model describes the inputs and writes a second program that invents example files with effects it chose. Solvio runs the saved program on them, up to three tries, and keeps the method only if it finds those effects. The example runs again the first time a worker uses a different analysis image.
- **Inputs.** A method lists the columns it reads, their types, and any group names that its code or results spell out. When a new file uses other names, you match them. Solvio renames the columns and groups in the copy it sends. It never merges two groups. Groups that the method wasn’t tested with are listed before the run and in the answer. A research task uses a method only if the file has no such groups.
- **Review.** A method is private to its author until it is shared. An owner or editor other than the author approves it or sends it back. Sharing, approval and retirement go in the lab’s audit log. A new version needs its own approval.
- **Label.** **Your method**, or **Lab method · reviewed by** and the reviewer’s name.

The example shows that the program finds an effect of the kind it was built for. It doesn’t show that the method suits a study. That is what the reviewer is for.

[Wide tables](#wide-tables) can’t be saved as a method.

## Tested methods

Generated programs can call a small set of methods that Solvio maintains and tests. They cover work with many features, such as genes or proteins.

| Method | What it does | What it reports |
| --- | --- | --- |
| **PCA** | Centers, scales and maps the samples. | Variance explained, and the share linked to each annotation, such as condition or batch, with a permutation p-value. Can report each component separately. |
| **UMAP or t-SNE** | Draws the map with a fixed seed. | How well known groups separate **in the data**, not on the map, and how much of each neighborhood the map keeps. |
| **Clusters** | Finds the number of groups, which can be one, or uses the number you ask for. | How many rows each group has, which features are high or low in it, how clear the gaps between groups are and how stable the groups are. |
| **Differences** | Compares every feature between two groups, with adjustment for batch. Can compare each person with themselves. | Difference, interval and adjusted p-value for each feature, and a volcano plot. Uses moderated t-tests, as in limma. |
| **Sequencing counts** | Compares raw RNA-seq counts between two groups, with adjustment for batch. Runs edgeR, or DESeq2 or limma-voom on request. | Log2 fold change, interval and adjusted p-value for each gene, how many genes had too few counts to test, and a volcano plot. |
| **Donor sums** | Adds up the raw counts of each donor’s cells, by cell type, in a [single-cell file](#single-cell-data). | One row for each donor, for **Sequencing counts**, and how many donors had too few cells. |
| **Shares of cell types** | Compares how common each cell type is between two groups of donors, with adjustment for age, sex and the like. | Difference in percentage points, interval and corrected p-value for each type, and a chart with a dot for each donor. |
| **Enriched sets** | Finds the Gene Ontology processes, functions or locations that a list of human genes shares, or sets from an attached table. | Fold enrichment and adjusted p-value for each set, the genes in it, and a chart. Uses the tested genes as the background. |
| **Heatmap** | Shows the features that vary most. | The share of the variance they hold. |

- **They stay in the chat.** There is no panel to set up. The model decides which method fits, calls it and adds its own code for anything else.
- **Common tests come from standard packages.** Programs use SciPy, statsmodels and R for Welch, Cox and similar tests.
- **The second program doesn’t get them.** It writes its own calculation, so it can still catch a fault in a method.
- **They don’t change under you.** A saved program keeps the version of the method it was written with, and the ZIP download includes it.
- **They are called from Python.** Programs in R can’t use them.

[How they were tested](accuracy.md#tested-methods) gives the error rates of clusters and sequencing counts.

### Clusters

Solvio reports the largest number of groups with a clear gap between every two. A gap counts when few rows lie midway between two groups, judged on rows that weren’t used to form them.

- **It is cautious with few samples.** It sometimes merges two small groups. If you know the number, ask for it, such as “use 3 groups”. The result still says how many the data support.
- **Overlapping groups are often reported as one.** Without a gap, two groups look like one wide group.
- **Yes-or-no features.** With only a few different values, groups can be combinations of those values and not separate populations. The result says so.
- **Your own groups stay yours.** A column of the file that matches the groups, such as a cell type, keeps its name and its tests.
- **What marks a group.** The result lists the features that are highest and lowest in each group. Solvio doesn’t give p-values for them, because the groups were made from the same features.

### Sequencing counts

edgeR is the default because, in tests, it found nearly as many real differences as DESeq2 with fewer false findings. All three methods give the same numbers as the usual R commands for each package.

- **Shuffled groups.** In a small study, some shuffled copies keep most samples in their real group, and strong effects show through. So the check looks at how many genes a typical copy still finds, not at whether any copy finds one.
- **A group named “none”.** Among words, `none` is a group, such as an untreated dose. Among numbers it is a blank.
- **Pathways.** For the Gene Ontology, the background is the tested genes that have an annotation. For your own sets it is every tested gene. Enrichment tests ignore that genes in a set tend to change together, so their p-values are too small when a list is weak. The annotation dates from 2022.

### Single-cell data

A test that treats cells as independent finds [many differences that aren’t there](accuracy.md#cells-and-donors), because the cells of one donor are alike. So these methods use one value for each donor.

- **Genes.** The raw counts of a donor’s cells of one type are added up. edgeR then compares the donors. A donor needs at least 10 cells of the type. The model lowers this only if a group would have fewer than three donors, and says so. Added controls (ERCC) are left out.
- **Shares.** Each donor’s cells are counted by type. Welch’s t-test compares the shares, or a linear model with robust standard errors if you adjust. Shares add up to 100%, so a rise in one type lowers the others. How cells were sorted before sequencing changes them as well.
- **Adjustment.** Genes and shares can be adjusted for what describes a donor, such as age, sex or BMI. Ages are often stored as text, such as “45-year-old stage”. The program turns them into numbers first. As text, every age would be its own group, and most donors would drop out of the comparison, so the methods refuse that.
- **Group sizes.** They count donors, and Solvio counts them again in the file.
- **Warnings.** Solvio warns if a program compares cells across groups of donors, if the file names no donors, or if a result is far more certain than the number of donors allows. It can miss a subtler case, such as a model that allows too little for differences between donors.
- **Donors in two groups.** If less than a quarter of the donors are in both groups, such as one person with two kinds of polyps, each of their samples counts as a separate donor and the answer says so. The interval is then slightly too wide. With more of them, the program compares each donor with themselves.
- **Fewer checks.** Solvio runs the program again and compares it with a second program. It doesn’t make shuffled copies of these files.
- **Files.** `.h5ad` files with dense or sparse matrices. The model writes Python, because R can’t open them. Convert Seurat objects to `.h5ad` first.

### Wide tables

A table can have up to 60,000 columns, such as one for each gene, within the [size limit](chat-analysis.md#write-code-for-a-question). Above 400 columns, the model sees the first 30, every column that isn’t numeric (up to 100 in total), and a summary of the rest.

## Research tasks

One question often needs several analyses, and the second depends on what the first one shows. A [research task](chat-analysis.md#research-a-question-in-several-steps) plans the steps, runs them and writes a report, with one approval at the start.

```mermaid
flowchart TB
    accTitle: How a research task runs
    accDescr: A model plans steps for your goal and you approve once. Up to three independent steps run at the same time. After each result the model follows the plan, changes or adds a step, asks you, or finishes with a report.
    G[Your goal and files] --> A[You approve once]
    A --> P[A model plans the steps]
    P --> S[Up to three steps run at a time]
    S --> D{What next?}
    D -->|Follow, change or add| S
    D -->|Unclear goal| Q[Solvio asks you]
    Q --> D
    D -->|Answered| R[Report]
```

- **Each step is an ordinary question in the chat.** It uses the same runs, checks, limits and permissions. Steps that don’t need each other’s results run at the same time, up to three at once. Each finding appears as soon as its step ends.
- **Decisions are visible.** After each result, a model sees the goal, all results and the remaining plan. It can follow the plan, change a step, add one, skip some, ask you or finish. A change needs a reason, which appears beside the step.
- **Guidance gets an answer.** You can send a message while the task runs. The next decision must say what it does about it. Say what you know about the study. For example, whether CRP was measured before or after treatment started decides if an estimate should be adjusted for it.
- **Groups of a public study stay fixed.** You [confirm them](chat-analysis.md#ask-about-a-public-study) before the task starts. Every step takes its samples from them, and can use only some of the groups.
- **Other files need your yes.** The model can [suggest files](chat-analysis.md#research-a-question-in-several-steps) from the library once per task. It sees their names, descriptions, column names and number of rows. No program reads one before you add it. A repeat of an earlier finding uses only the files that you attached.
- **Limits.** Six planned steps and eight in total. A failed step counts, and the task goes on without it. A model error, a used-up budget or a missing worker pauses the task and keeps its results.

**A literature step** goes through the usual PubMed search. Solvio refuses a search that contains a file name, a column name with an underscore or a digit, or a group label that looks like a code, such as `KX-4471`. Names that you typed may be used, and so may standard human gene symbols. Ordinary words from the files, such as a drug name used as a label, can still reach PubMed. The step reads up to six open papers [whole](search.md#read-whole-papers).

**[Values from papers](#values-from-papers)** can go into an analysis, such as the smallest gain that patients notice.

**A lookup** reads one public database, such as [ClinicalTrials.gov, GEO or UniProt](chat-analysis.md#look-up-genes-drugs-trials-and-datasets), if you allow it on the approval card. A step that looks for public studies in GEO, cBioPortal or CELLxGENE also reads the samples of up to 12 of them and says which ones fit, as [in chat](search.md#find-public-datasets). A study that the task itself analysed is never recommended for checking its result. The report lists those in which you could check a result. Solvio checks the names with the same rules and sends them as they are. The report treats a record as background and not as support for a result. Gene, protein and pathway records are human.

**Steps can share a table.** When several steps need files that are joined or cleaned in the same way, one step builds that table for the others, up to 10 MB. Each answer that uses it names the step that made it. Because later answers start from that table, [a second program builds it too](#joined-tables).

**The report can only use reported numbers.** Solvio compares the numbers in a finding with the steps it cites, and those in the summary with all steps. A published number counts only where the text says that it was published. Solvio asks again twice, then removes what still doesn’t match. It doesn’t check small counts such as “2 of 3 models”.

**The report is made to be shared.** On screen, in Word and in PDF it says the same, in this order:

| Part | Where it comes from |
| --- | --- |
| Answer in two or three sentences | The model. Solvio checks the numbers. |
| [Certainty](#how-certain-the-answer-is) | The model, lowered by Solvio if it knows a reason |
| Chart of the main estimates | The model picks two to eight estimates. **Solvio draws them** from the saved results, with the names that the programs gave them. |
| Up to two more figures | Drawn by the programs of the steps, picked by the model |
| Findings and what isn’t settled | The model. Solvio checks the numbers. |
| How it compares with earlier answers in the project | The model, without numbers |
| Public studies to check the result in, if a step looked for them | The model judges them from their public records. A program counts the groups. |
| Who was analysed, and how | The saved runs: rows used and left out, group sizes, methods, assumptions and package versions |
| Correction for the number of tests, [the count across the project](#counting-across-a-project), and everything that was run | Solvio |

The estimates in the chart share one axis, so they have to be of one kind, such as hazard ratios. Solvio leaves out any that aren’t, and any from a step with failed checks. An interval far wider than the others is cut off with an arrow. Fonts in the PDF cover Latin, Greek and Cyrillic letters. For other scripts, use the Word file.

### Values from papers

Some analyses need a number that isn’t in your files, such as a cut-off for low adherence or the smallest gain in walking distance that patients notice. A research task can take it from a paper.

> Did home exercise improve walking distance by more than the smallest difference that matters to patients? Take that difference from the published literature.

1. The plan puts a PubMed search before the analysis. The checklist shows what the analysis waits for, as in **Takes from the papers: smallest difference that matters**.
2. The search reads open papers whole. A model then chooses the value and names the passage that it comes from.
3. The program receives the value with its passage. The analysis, the checklist and the report show both under **Values from papers**, with a link that opens the paper there.

- **What Solvio checks.** The passage is in the paper, and so is every number of the value. The model also has to choose the value before the analysis runs, and is told never to try a second one because of the first result.
- **If no paper has it,** the step is changed so that it does without the value, or it is skipped. The report says so.
- **What you should check.** Whether the value fits your study. A cut-off from other patients, another scale or another time point can change the answer. Open the passage, and send a message to the task if you want another value.

### How certain the answer is

The model calls the answer high, moderate or low in certainty and says why. Solvio lowers that, and lists its reasons, in these cases:

| Lowered to | If |
| --- | --- |
| **Low** | A step behind the main answer has failed checks, a sentence may [give a result the wrong way round](#checking-the-directions), or no main effect holds up after [correcting for the number of tests](#allowing-for-the-number-of-tests) |
| **Moderate** | The files don’t hold something that could change the answer, such as age, a step behind the answer has a warning, only some of the main effects hold up, or the main result doesn’t hold up after [counting the whole project](#counting-across-a-project) |

Solvio never raises it. The level is about these data and doesn’t say whether other studies agree. It is a judgement and not a probability, and it hasn’t been tested against known answers.

### Checking the directions

A report can quote every number correctly and still read a result backwards. For example, 20% of patients with an added treatment need extra painkillers and 40% without it, and the report counts that against the treatment.

1. **The model reads the finished report once more.** It works out from the estimates which group has more and whether that is good or bad, and only then compares this with the sentence. It doesn’t judge size, certainty or cause.
2. **The writer gets one chance to correct** each sentence that seems backwards. The corrected report is read again.
3. **You are told what stays in doubt**, under **Check the direction**, with the reason.

It uses the same model as the report, which can repeat its own mistake.

### Checking the ends of intervals

“Control minus treated, −1.9 to 1.2” means that the treatment may lower pain by up to 1.2 points or raise it by up to 1.9. A text that turns the comparison around can easily swap the two, and then calls the largest possible harm the largest possible benefit. Every number is still correct.

1. **Programs subtract the comparison group** from the group the question is about, such as treated minus control.
2. **Solvio puts both ends in words** for the model that writes the answer or the report, for each comparison of two groups that includes no effect.
3. **Solvio checks sentences that quote the size of an end.** The model is asked only how much lower or higher the sentence lets a group be. Solvio compares that with the interval.
4. **The writer gets one chance to correct** a sentence that seems swapped. What stays in doubt is shown under **Check before using this result** in an answer and **Check the direction** in a report.

It covers comparisons whose name gives both groups, such as “treated minus control” or “yes vs no”. Interactions, effects per unit and sentences without a size aren’t checked.

### Allowing for the number of tests

Of 20 tests without any real effect, one is expected to give p < 0.05 by chance. A research task can easily run that many, so before the report is written, Solvio corrects them for one another.

1. **The model that writes the report sorts the tests** by the question they answer. It sees what each step asked and tested. It doesn’t see p-values, intervals or results, so it can’t call the best result the main one.
2. **Solvio does the arithmetic.** It uses Holm’s method at 0.05.
3. **The report uses the outcome.** It must say so if a result doesn’t hold up, and may not present it as an effect. A table shows each question with its original and corrected p-value.

| Kind of test | How it counts |
| --- | --- |
| **Main question** | Not corrected for the other questions. If the goal has several main questions, they are corrected for one another. |
| **Further question**, such as a subgroup or a second outcome | Corrected for all further questions |
| **The same question tested another way** | Not counted again. If one analysis finds an effect and another clearly doesn’t, such as before and after adjusting for illness, the table says **The analyses disagree** and not **Holds up**. The report must say so for the main question. |
| **One comparison over many features**, such as genes | Counts once, with a p-value that allows for the number of features. Testing the winners again in a later step isn’t a new question. |
| **Check of an assumption**, such as normality, or a variable that is only adjusted for | Not counted |

**The main question has to be planned.** A test counts as the main one only if its step was planned before any test had a result. Otherwise it is a further question, and the report says so.

**An interval counts too.** For an estimate with a 95% interval and no p-value, Solvio works the p-value back from the interval.

**Only like is compared with like.** How well a model predicts, such as a C-index, is another question than whether a factor is linked to the outcome. A factor can do the second and add little to the first, so Solvio doesn’t call that a disagreement.

**What it can’t do.** The model can sort a test wrongly, so read the questions in the table. If it treats the results before and after adjustment as two questions, the first can say **Holds up** although the second shows no clear effect. Tests that a program ran and didn’t report aren’t counted. If the model can’t sort the tests, the report gives the number of p-values and says that they aren’t corrected.

### Counting across a project

Three chats with one test each carry the same risk as one chat with three. In a project, Solvio therefore counts the tests of all your chats, separately for each set of data.

| Question | How it counts |
| --- | --- |
| **Main question**, asked before you had any result from these data | Stands on its own. If there are several, they are corrected for one another. |
| **Any later question**, including the main question of a later chat | Corrected for all other later questions |
| **A question you asked before** | Counts once, with its first p-value. A smaller one from a later try never replaces it. If the two clearly differ, the record says **The analyses disagree**. |
| **The same question on other data** | A test of its own |

- **The same data** means the same file, a file with the same name, or a table that a step made from it. Two different files with the same name are therefore counted together. This corrects for too many tests and not for too few.
- **Repeats** are found by the model that writes the report. It sees the questions and no results. If it fails, each question counts as a new one.
- **A single analysis** counts as one question, with the first p-value that it reports. The record says how many others it had.
- **Certainty** is at most moderate if the main result doesn’t hold up across the project.

**What it can’t do.** It doesn’t know what you tested outside Solvio or in chats that you deleted. It can miss a repeat, or take two questions for one, so read the list. A result that holds up can still be wrong for other reasons.

### Repeating a finding

A [repeat on new data](chat-analysis.md#repeat-a-finding-on-new-data) runs one analysis by a plan that can’t change once it is fixed. The report gives the time when that happened.

**The rule.** Solvio applies it to the 95% interval of the new estimate. The value for no effect is 0 for a difference and 1 for a ratio.

| New interval | Verdict |
| --- | --- |
| Leaves out no effect, on the same side as at first | Repeated |
| The same, but not after correcting for other questions tested on these data | Not certain |
| Leaves out no effect, on the other side | Not repeated |
| Includes no effect and doesn’t reach the limit | Not repeated |
| Includes no effect and reaches the limit | Unclear |

- **The limit** is the smallest effect that the first data had a one in three chance to show. The plan states it as a number, such as “below 1.58” for an odds ratio. Solvio doesn’t use the first estimate itself, because first results are often too large and a real but smaller effect would then count as not repeated.
- **Size.** The report also says if the new effect is clearly larger or smaller than the first one. If the two results have different units, it says that their sizes can’t be compared.
- **Before you fix the plan**, Solvio estimates how likely the new data are to show an effect as large as the first one. It assumes that the same share of rows can be used as at first and says how many that is. The chance is lower if the plan leaves out more rows or if the first result was too large, which is common.
- **The same kind of people.** If the new file holds many people whom the first study didn’t include, such as patients at another stage, the model is asked to leave them out. If its plan still keeps them, the plan shows a warning. Solvio notices this only in columns that the analysis uses, when at least 10% of the values lie outside the first range. It never judges this by the outcome.
- **The same data.** Solvio refuses a file that the finding came from, and a table if at least half of its rows are in the first data. It compares rows if at least three columns have the same names, and says so if it can’t.
- **The same people in two public studies.** Solvio [leaves out samples](chat-analysis.md#repeat-a-finding-on-a-public-study) of the new study that are also in the first one. It compares their numbers in GEO first. Then it compares which genes are high and low in each sample, because this stays the same when a lab scales its values again. Two samples count as the same if each is the other’s closest match by a clear margin. [How well this works](accuracy.md#samples-in-two-studies).
- **Groups that you confirmed.** For a public study, the plan can’t change them. The estimate of how likely an effect is to show uses the number of people in these groups.
- **Data you used before.** The plan says if you already tested a question on the new files in this project, or already repeated this finding on them. The first repeat is the one that counts.
- **Running it again.** You can run the same plan again only if it gave no result.

**What it can’t do.** It knows only about work in this project. If you or someone else looked at the new data elsewhere, the plan wasn’t really made beforehand. One repeat isn’t proof either, and both studies can share the same weakness.

### Joined tables

A wrong join often has the right number of rows, so counts can’t show it. A second program therefore builds the same table, and Solvio compares the two row by row. The second program gets the question, the column names and what one row is. It never sees the first table or its counts.

- **Lining up.** Solvio looks for the columns that identify a row, such as a patient, or a patient and a visit. If there are none, it counts the rows of each table that the other one doesn’t have.
- **What fails.** Rows that only one table has, an ID with more rows in one of them, and entries that differ. The check names the column, how many rows differ and one example, such as “crp differs in 12 of 80 rows. For patient_id P07 it is 3.1 here and 8.2 in the second table.”
- **What doesn’t.** Another order of rows or columns, rounding, the spelling of IDs, blanks and dates, and other labels for the same groups. If the labels differ, the check shows which one stands for which. Look at that line, because Solvio can’t tell if a program renamed two groups and also swapped them.
- **Not tested.** The check says so if the second program had no sound result or didn’t save its table.

A difference doesn’t show which table is right. It often means that the question leaves a choice open, such as what to do with two values for one week. Both programs can also share a mistake, so look at the table yourself if much depends on it.

## What it can’t do

- **Replace your judgment.** An answer can pass every check and still use a method that doesn’t suit the study. Read the method and the exclusions before you use a result.
- **Guide patient care.** Results are for research only.
- **Use GPUs, a cluster or the internet.** Programs run on a worker’s processors without a network.
- **Read every format.** A question can have five tables: CSV, TSV or [Excel sheets](chat-analysis.md#use-an-excel-workbook) of up to 50 MB together, or [larger CSV, TSV and Parquet files](chat-analysis.md#ask-about-a-large-file) from the library, and [`.h5ad` files](#single-cell-data). R programs can’t read a large Parquet file, so the model uses Python for those.
- **Fit everything in memory.** A program has 8 GB unless your administrator changed the limit. For a larger file it reads the columns it needs, in pieces. A method that needs all rows at once may not fit.
- **Show you the code before it runs.** The code appears with the result.
- **Count tests across chats.** The correction covers one research task.
