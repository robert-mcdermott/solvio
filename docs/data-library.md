# Research files in chat

**Use files that your organization allows here.** Sign in and choose **Files** in the sidebar. Upload a file once, then use it in any chat by typing `@`. A regular attachment stays separate from the library.

## Keep files in one place

Choose a space at the top of the **Files** page.

| Space | Who can use the files | Reference in chat |
| --- | --- | --- |
| **My files**, in your personal workspace | Only you | `@me/sleep.csv` |
| **Lab files**, in a lab | Every member of the lab | `@lab/codebook.csv` |
| A project | You, or the lab members with access to that project | `@project/sleep.csv` |

- **Upload.** Choose **Upload** or drop files on the page. A file can have up to 10 GiB, or the limit that your administrator set. [Large files](#upload-a-large-file) continue after an interruption.
- **Folders.** Choose **New folder** to sort the files of a space. The folder becomes part of the reference, as in `@lab/baseline/sleep.csv`. Folders can be five levels deep.
- **Look inside.** Choose a filename to see the first rows of a CSV, TSV or Excel file, the first lines of a text file, an image, the pages of a PDF, or the cells, donors and labels of a [single-cell file](chat-analysis.md#ask-about-single-cell-data). The panel also shows the columns, the description and every version.
- **Find.** Search by name, description or column, and papers also by title, author or DOI. The search covers all your spaces and their folders.
- **Ask.** Choose **Ask about this file**, or check up to five files and ask about them together. A chat opens with the references filled in. You can also [ask about a picture](#ask-about-a-picture) or [a PDF](#ask-about-your-pdfs).
- **Rename, move or copy.** Open the menu at the end of a row. A copy goes to another space where you can add files, and starts with version 1.
- **Delete.** Deleted files stay under **Recently deleted** for 30 days, or for the time that your administrator set. Choose **Restore** to get one back. **Delete forever** removes every version at once and can’t be undone. Copies on workers go as soon as you delete the file, and are fetched again after a restore. Deleted files still count toward the space.

The **Files** button beside the message box opens a smaller list of the same files, so that you can pick one while you write.

### Ask about a picture

Ask a model what it sees in a micrograph, gel, scan, photo or chart, for example `@me/tissue-001.png What does this image show?`

1. Choose a picture on the **Files** page and select **Ask about this file**. Or type `@` in the message box and pick it.
2. Read the line above the message box. It names the model that will see the picture. If your model can’t see pictures, the line offers up to three that can. Choose one to switch.
3. Send the question. The chat shows the picture with the question and its version.

- **Keep asking.** The next question in the chat is about the same picture. Select the × beside its name to leave it out. A request to search, such as “Find papers about this pattern”, never sends the picture.
- **Compare.** One question can use up to four pictures. Name them all, or write “Compare it with” and add another one.

| | Limits |
| --- | --- |
| Formats | PNG, JPEG, TIFF, GIF, WebP and BMP, up to 50 MiB and 64 million pixels. Whole-slide formats don’t work. Save a region as PNG or JPEG |
| Fine detail | The model gets a copy with at most 2,000 pixels on the longer side. To ask about small features, crop the picture first |
| Several images in a file | The model sees the first one. Save the others of a stack or a multichannel file as separate pictures |
| Microscope images with more than 8 bits | Solvio spreads the brightness over the whole range, so don’t compare brightness between such pictures |

The chat says when a copy was reduced, stretched or the first of several.

**Treat the answer as a first look.** Models miscount and can misread faint features or fine lines. Use an image analysis program for counts, intensities and sizes that you report. An answer is not a diagnosis.

**Where the picture goes.** The provider of the chosen model gets the copy. It has no hidden details, such as a camera name or a location, but text in the picture stays. Crop out names and numbers of patients. In a lab, the activity log records which picture was used, not the question. The chat stores no copy, so a deleted picture disappears from it and can’t be asked about again.

### Ask about your PDFs

Keep papers and manuscripts in Files and ask about them, for example `@me/Papers/trial.pdf How many people dropped out, and why?` Solvio reads the whole text, and each citation opens the page it comes from.

1. Upload a PDF on the **Files** page. Solvio reads it and shows the title, the number of pages and, for a published paper, the citation from PubMed.
2. Select **Ask about this file**. Or type `@` in the message box and pick the PDF. You can also type a word from its title.
3. Read the line above the message box. It names the model that gets the text. Send the question. No search runs.
4. Choose a citation such as **1 · Table 2**. The page opens beside the chat with the passage marked. **Text** shows the same paper as plain text.

- **Compare.** One question can use up to five PDFs. Name them all, or write “Compare it with” and add another one. For a table of up to 20, select the PDFs on the **Files** page and choose **Compare**. [See how](search.md#compare-papers).
- **Keep asking.** The next question in the chat is about the same PDFs. Select the × beside their names to leave them out and search again.
- **Add a PDF to an answer.** After a PubMed search, **Add PDF** stands next to each paper that Solvio knows only by its abstract. [See how](search.md#add-your-own-copy).

**Check on the page.** A PDF stores a table as loose words, without rows. If Solvio can’t tell the rows apart, it marks the value **Check on the page** and doesn’t count it as a match. Compare the number with the page before you use it.

| | What to know |
| --- | --- |
| Size | Up to 100 MiB and 400 pages. Long documents are read in the parts that fit the question, and the answer names them |
| Scans | Solvio reads text, not pictures of text. For a scan, add a copy with text or run text recognition (OCR) first. If only some pages have no text, the answer names them |
| Passwords | Save a copy without a password |
| Figures | The captions are read, but not the figures. To ask about a figure, [save it as a picture](#ask-about-a-picture) |

**Where the text goes.** The provider of the chosen model gets the text of the PDF. If public search is on, NCBI or Europe PMC gets the DOI, to look up the citation and retraction notices. The file itself goes nowhere. In a lab, the activity log records which PDF was used, also when Solvio found it for a PubMed answer, but not the question. The text goes when the file is [deleted for good](#keep-files-in-one-place). Answers keep the passages they cite.

**Check your library’s rules.** Some journal subscriptions limit what may be sent to AI services. Your library can tell you which.

### Save results and see where they came from

Choose **Save to Files** at a table or figure that a [generated analysis](chat-analysis.md#write-code-for-a-question) made, or at the end of a [research report](chat-analysis.md#research-a-question-in-several-steps) to keep it as Word or PDF. Solvio suggests the folder `Results`. You can change the name and the place. In a project chat, you can also save to the project. Nothing is saved until you choose **Save**, and a program can’t change or delete a file in the library.

To save over an earlier result, give the same name. The file gets a new version and keeps the old ones. You can then use a saved table in any chat, like a file that you uploaded.

Open a saved result on the **Files** page to see **Where it came from**:

| | What it shows |
| --- | --- |
| Question | What was asked. **Open the chat** appears only for the person whose chat it is |
| Made from | The files and versions that the program read. Choose one that you can open to go to it |
| Program | The code, the date, its [label](generated-analysis.md#labels) and any warnings |
| Model | Who wrote the program. For a report, also who wrote the text |

If a result was made from a table that an earlier step built, the programs of both are listed. If it was made from a saved result, choose that file to see its own origin. In this way you can follow a number back to the first upload.

- **It stays with the file.** The record remains when the chat is deleted, and goes along when you copy the file to another space.
- **Others can read it.** Everyone who can open the file sees the question, the program and the names of its inputs. In a lab or a shared project, check that these can be shared. The rest of the chat stays private.
- **Each version has its own.** Choose **Where it came from** beside an older version.

### Save a public study

Choose **Add public dataset** and enter the number of a study, or the address of its page:

- **GEO**, for gene expression: `GSE994`
- **cBioPortal**, for tumors with mutations and survival: `brca_metabric`
- **CELLxGENE**, for single cells: the address of the dataset’s page

The study opens beside your files with its samples and what was recorded for them. If you don’t know a study yet, [ask in chat](search.md#find-public-datasets).

Choose **Save to Files** and pick a space. Solvio copies the study in the background and shows the progress on this page. It goes into a folder of its own, such as `Public data/GSE994`.

- **Interrupted copies continue.** If the connection or the server stops, Solvio goes on from the last part. A study is saved whole or not at all.
- **New versions.** Open one of the files and choose **Check for a new version**. If the study has changed, the file gets a new version and keeps the old one.
- **Cite it.** The details of each file show the paper to cite, the link, the date and a checksum.

If Solvio can’t use a study, it [says why](search.md#what-to-know-about-public-datasets). The size counts toward the space, like any upload. In a lab, people who can add files can save a study.

#### Gene expression from GEO

| File | What it holds |
| --- | --- |
| `GSE994_samples.csv` | One row per sample, with each recorded fact in its own column, in the authors’ words |
| `GSE994_values.csv.gz` | One row per gene or probe and one column per sample. The digits stay exactly as they are in GEO. A `gene` column is added from NCBI’s or the chip maker’s list if there is one |

The samples have the same order in both tables. If a study used two kinds of chip, each gets its own pair, because their values can’t be compared directly.

- **Where the values come from.** Solvio takes the table in the GEO record. For sequencing studies without one, it takes the counts that NCBI made from the reads, or a table of the authors if its columns clearly match the samples. **Where it came from** says which.
- **Values are not changed.** They can be counts, intensities or already on a log scale. When you [ask about the study](chat-analysis.md#ask-about-a-public-study), Solvio says which they seem to be.
- **Missing samples.** If the table lacks some samples, they stay in the samples table and are marked **no** under `has_values`.

#### Tumor studies

When you save a study from cBioPortal, type the genes that you need, or choose **Add 50 common cancer genes**. Older names work too, such as HER2 for ERBB2. A study can have up to 100 genes, and you can choose **Add genes** later.

| File | What it holds |
| --- | --- |
| `brca_metabric_samples.csv` | One row per tumor sample, with everything recorded about the sample and the patient, such as age, stage, treatment and survival. For each gene, three columns say whether it is mutated, how, and its copy number |
| `brca_metabric_values.csv.gz` | The expression of the same genes, if the study measured it. One row per gene and one column per sample |

- **Genes without values.** If the study has no values for a gene that you chose, its details say so.
- **Blank means not tested.** Many studies read only some of the genes, and not the same ones in every sample. Such a sample is blank under `TP53 mutated`, and never **no**. Three columns say which samples were tested at all.
- **Several samples of one patient.** The `Patient` column tells them apart. When you ask a question, Solvio counts each patient once or says so.
- **Clinical facts keep the authors’ words.** Solvio adds something in two cases. It writes the meaning beside the numbers for copy number and for smoking in TCGA, such as `2: current smoker`. And where two facts have the same name, such as the clinical and the pathologic stage, it says which is which.
- **Not included.** Gene fusions, and the expression of all genes at once. To look for genes that differ, use a study from GEO.

#### Single cells from CELLxGENE

| File | What it holds |
| --- | --- |
| `…_cells.h5ad` | The original file, with every cell, the names of the cell types and the counts of all genes |
| `…_samples.csv` | One row per donor and sample, with what was recorded about the donor and the number of cells |

These files can have several gigabytes. A server accepts [up to 2 GiB](search.md#studies-per-question) unless an administrator has raised the limit. You can use the saved file like [one of your own](chat-analysis.md#ask-about-single-cell-data).

### Upload a large file

A file over 16 MiB goes up in parts, in the background. You can use the rest of Solvio meanwhile. The sidebar shows how much has arrived, and the **Files** page shows each upload with the time left.

- **Pause and resume.** Choose **Pause** to free your connection, and **Resume** to go on.
- **Lost connection.** Solvio keeps trying and sends only the parts that are missing.
- **Closed browser.** Open the **Files** page again, choose **Choose the file** and select the same file. It must not have changed. You have 7 days after the last part arrived.
- **Checking.** When everything has arrived, Solvio reads the file once to compute its checksum. That can take a few minutes for a file of several gigabytes. You can close the page during this step. Open **Files** again to finish.
- **Someone saved the same name meanwhile.** Choose **Save as newer version** to keep both, or cancel yours.

An unfinished upload reserves its full size in the space. Choose the cross to cancel it and free the space.

Storing a file and analyzing it have different limits. Built-in analyses read files of up to 256 MiB. Programs that a model writes can read [CSV, TSV and Parquet tables](chat-analysis.md#ask-about-a-large-file) and [`.h5ad` files](chat-analysis.md#ask-about-single-cell-data) of any stored size if a [worker has room](workers.md#copies-of-large-files) for them. See the [limits for each format](#what-solvio-can-do-with-each-format). Any other file can be kept, shared, copied and downloaded.

### Who can change a file

| | Read and download | Upload, rename and move | Delete and restore |
| --- | --- | --- | --- |
| My files | You | You | You |
| Lab files | All members | The owner and editors | The owner. Editors, if they uploaded every version |
| Project files in a lab | Members with access to the project | The owner, and editors with access | As for lab files |

People who can delete a file can also delete it forever.

## Find and manage datasets in chat

Start with “What datasets do we have?” in a new chat. You can search the current workspace before choosing a project. In an existing chat, Solvio limits results to the files usable there. Lab access follows project permissions. Personal files remain separate from the lab.

| Ask Solvio | What happens |
| --- | --- |
| Which datasets contain CRP and arm? | Search names, folder names, formats, descriptions and indexed fields for both terms. |
| Which ones also have age? | Narrow the previous results. |
| Plot CRP by arm using that file. | Use a single result or specify “the second file”. A changed version requires a new search. |
| Using my data, plot CRP by arm. | Match both exact column names, ignoring case. Solvio can plot a unique CSV or TSV up to 1 MiB in the current scope directly. Multiple matches or a different project prompt a choice. |
| Upload my files. | Open the upload controls in the composer and select a destination. |
| Describe @me/study.csv as Baseline prevention cohort | Review a searchable description shared with everyone who can read the file. The description applies across versions. |
| Search my library for prevention | Find the file again using the description. |
| Show versions of @me/study.csv | Choose a version to insert in chat. |
| Download @me/study.csv#v1 | Download the verified original bytes for version 1. |
| Rename @me/study.csv to baseline.csv | Check the proposed filename and confirm in chat. |
| Delete @me/baseline.csv | Confirm in chat. You can [restore the file](#keep-files-in-one-place) for 30 days. |

Search results and management prompts are temporary in the composer. They clear when you change chats or reload. The saved file description and names persist. Completed analyses keep their pinned versions in chat. The library uses local matching over authorized metadata, with no model call or file download for a search. A keyword match in a filename or description does not establish which variables are present. Inspect headings, units and coding before interpreting results.

Solvio indexes UTF-8 CSV and TSV column names and first-record JSON Lines keys at upload, including gzip variants. Indexing uses a bounded prefix of 64 KiB and accepts at most 100 distinct printable names of up to 120 characters each and 4,096 characters in total. Use files with header rows. Headings and keys become visible to authorized readers. Files without a usable index, including Excel and HDF5, are still searchable by name, folder, extension and description. Use **Files** to filter by metadata or type `@` and a field name to find matching references.

## Start with a question about saved data

You can ask about the library without knowing a filename. To check feasibility first, ask “Do we have enough data to study whether baseline C-reactive protein predicts treatment response, adjusting for age?” For a single clear match in a small table, the answer shows the proposed method, complete rows, missing measurements and event count for a binary outcome. Review timing, units and whether the rows represent independent observations. The check cannot establish statistical power, study validity or predictive performance.

To run an analysis directly, ask “Using my data, does smoking predict low birth weight after adjusting for maternal age?” A single unambiguous match in the current workspace can produce a figure, estimates, methods and a reproducible analysis in chat. For an adjusted model, compare adjusted and unadjusted estimates on the same records. Treat these as exploratory associations. The estimates do not establish causality or prediction accuracy in new participants.

| What Solvio finds | What you can do |
| --- | --- |
| More than one measure or file | Check the proposed predictor, outcome, adjustments and file versions. Reply “Use CRP” when that identifies one plan, or “Run plan 2”. For a single proposed plan, “Run it” works. |
| A missing variable or ambiguous outcome | Check the suggested headings. Name the exact outcome or add the missing data, then ask again. Solvio keeps requested adjustments in the plan. |
| An unknown binary event | Recode the event as 1 and its complement as 0. The browser also recognizes yes/no, true/false and case/control pairs. |
| Two complementary tables | Check that the files describe the same study before selecting the plan. An enabled [storage runner](#investigate-two-linked-files) checks linkage and coverage before fitting. A shared column name alone cannot establish a valid join. |
| A file changed after planning | Ask the original question again. Completed results remain tied to their source versions while those versions are accessible. |

Discovery uses a limited vocabulary of aliases and related measurements over authorized metadata. For example, CRP and C-reactive protein are equivalent search terms. Inflammation can suggest several measurements, including CRP and IL-6. Solvio asks you to choose a proxy. For a single table, an explicit baseline request requires a baseline or pretreatment heading. [Linked visit records](#link-participants-and-visits) can also supply a measurement at time zero. Unit suffixes can help match fields, but Solvio makes no unit conversions here. A description can help find a file. Only indexed headings supply analysis fields.

Automatic browser execution supports one CSV or TSV up to 1 MiB, 10,000 rows and 100,000 cells. The browser checks the file fingerprint, column eligibility, repeated IDs, missingness and variation. It uses logistic regression for a binary outcome, adjusted linear regression for a continuous outcome with adjustments, and group comparisons or linear and quadratic fits for an unadjusted continuous outcome. Specify up to four adjustment fields. The browser recalculates the result before saving it. The discovery and calculation steps use no language model.

When no single table supplies all fields, Solvio checks the closest 20 candidate files for complementary pairs in the same folder with one shared ID heading. Storage plans require supported CSV or TSV files, simple field names and an enabled runner. [Participant and visit questions](#link-participants-and-visits) can also find two to four tables directly, including for survival analysis. Use explicit file references for other formats or to constrain the choice of inputs.

### Interpret unfamiliar headings

Try “Using my data, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?” Solvio can offer help with an unfamiliar question or with headings that the built-in vocabulary could not resolve. To specify a file, ask “Using @me/study.csv, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?”

1. Review the question, destination model and eligible headings in the chat. Choose **Match headings with AI** or type that phrase. If several tables appear, specify “Match headings with AI for file 2”. A single planning call sends the reviewed question and eligible column IDs and names for that file. It excludes file references, descriptions, rows and example values. Common identifier headings are filtered. Check for sensitive text in both your question and headings before sending.
2. Check the proposed meaning of each field. For example, the model might suggest `smoke` for the predictor, `bwt` for the outcome and `age` for the adjustment. Confirm whose age it represents, whether the smoking measure covers pregnancy and how birth weight was measured. Abbreviations alone cannot establish these definitions.
3. If the mapping is appropriate, reply “Run it”. Solvio rechecks the file version, fits the model and saves the mapping, pinned version, figure and methods in chat. Reproduction uses the saved settings and source version without calling the model again. If a mapping is wrong, ask again using the exact headings.

This path supports one indexed browser-sized CSV or TSV and one association question. The model assigns roles or reports a missing match. It cannot supply code, choose the event level or return an estimate. Solvio checks IDs, phrases, explicit adjustments, recognized timing and unit constraints, eligible field types and complete observations. An unavailable field or ambiguous binary event stops the fit. The checks cannot prove scientific equivalence or detect every possible unit, time point or study design.

The browser test uses the public `MASS::birthwt` table with 189 observations. It compares the adjusted smoking coefficient and its 95% interval against an independent R fit of `lm(bwt ~ smoke + age)`. This tests a specific mapping and calculation. It does not estimate accuracy on other datasets.

### Interpret linked tables with a data dictionary

Suppose your intake and delivery records share a `participant_id`, but the measures have names like `p1` and `q2`. Upload the two tables and a file named `dictionary.csv` to the same personal or project folder. A simple dictionary can look like this.

```csv
table,variable,definition,unit
intake,p1,Smoking during pregnancy,
intake,p3,Maternal age,years
delivery,q1,Maternal weight before pregnancy,lb
delivery,q2,Birth weight,g
```

Ask “Using my data, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?” When headings alone leave the question unresolved, Solvio looks for possible links among up to 20 indexed CSV or TSV tables. Choose **Review set 1** if those files describe the same participants. You can also name the inputs to go straight to the metadata preview.

> Using @me/intake.csv, @me/delivery.csv and @me/dictionary.csv, how does birth weight vary with smoking during pregnancy, adjusting for maternal age?

1. Check the question, table letters, column IDs, headings, definitions and units. Solvio reads the chosen dictionary in your browser. **Match headings with AI** sends the displayed field metadata and question to the selected model. Solvio excludes the join key, file references, participant rows and extra notes columns from that request. Review free text for sensitive content yourself.
2. Verify the proposed roles and units. Here the predictor should be `p1`, the outcome `q2` in grams and the adjustment `p3` in years. Check what the smoking codes mean in your study. The model cannot define a join, recode a field or choose a unit conversion.
3. Reply **Run it**. Solvio rechecks the versions and access, then asks the storage runner to check identifiers, overlap, variation and usable fields. Unmatched records can require review. The fit must use the reviewed key, outcome, predictor and adjustments. Chat retains the mapping, version references, matched counts, estimates and report. The original data tables stay on the runner side during this linked analysis.

Use one shared `dictionary.csv` or `codebook.tsv`, or name separate files after their tables, such as `intake_dictionary.csv` and `delivery_dictionary.csv`. A dictionary can also accompany one browser-sized table. Match variable names exactly. The optional table column must match the filename or its stem. Use one row per measurement, distinct measurement headings across the two files and one shared participant ID. Supply analysis-ready values. Resolve conflicting definitions, declared missing codes and transformations before fitting.

This workflow covers exploratory associations with up to four adjustments. Two-table fits require an enabled storage runner, simple column names and at most 256 MiB of data in total. Use up to two dictionaries of 1 MiB and 100 rows each, with up to 100 eligible headings and 4,000 definition and unit characters combined. Repeated visits, survival outcomes and independent cohorts require their own analysis paths. A shared identifier and matching units alone cannot establish that two records describe the same participant or measurement.

The linked chat test splits the public `MASS::birthwt` data into two tables, reverses one table and replaces the measure names with codes. A live model interpreted the dictionary. The isolated runner matched 189 observations. The adjusted coefficient and 95% interval agreed with the direct R fit within a relative tolerance of `1e-6`. This checks one study design and one dictionary.

## Ask about a file

1. In a personal workspace, save to **My files** or choose a private project. In a lab, choose **Lab files** or a project. Everyone who can read that space can download its files, including prior versions.
2. Choose **Use in chat** or **Reference in chat**, or type `@` and select a file. Use the suggested spelling. Names with spaces use `%20`. Projects with conflicting names have a unique suffix. A new chat starts in the referenced project. An existing chat can use its own project's files and also the lab files, or your personal files in a personal workspace.
3. Send the question. Try “Plot CRP by arm in @project2/markers.csv”, “Inspect @me/matrix.h5”, or “How many records are in @me/panel.vcf?” The answer appears in the conversation. The file itself goes to the storage service at upload. For browser calculations Solvio delivers the file to the browser. For storage analyses, the server sends a verified copy to the runner. Only the result comes back to the browser. The initial inspection or calculation makes no model call. The workspace still needs an enabled chat model route to save results.

To find a file without remembering its folder, type `@` followed by part of the filename, such as `@markers`. Choose the entry with the correct folder and version. If two projects have a file with the same name, check the full reference. Typing `@markers.csv` alone does not authorize a choice between them.

For a CSV or TSV up to 1 MiB, try “In @me/air.csv, choose an appropriate analysis to see whether ozone tracks temperature, adjusting for sunlight.” [Review what the planner receives](chat-analysis.md#ask-solvio-to-choose-a-statistical-method) in chat. The browser checks the file version again before planning and saves the version with the result.

### Bring several files into one question

To [compare the same relationship in two independent datasets](chat-analysis.md#compare-two-independent-cohorts-in-chat), ask “Investigate whether score tracks dose across @me/first.csv and @me/second.csv.” Use matching column labels and measurement units. To enable isolated follow-up checks, use two files in an enabled shared project.

For [adjusted comparisons](chat-analysis.md#compare-adjusted-associations), name the adjustments or ask Solvio to investigate potential confounders. Use two independent samples from one personal or shared folder. The first file is A and the second is B. Both versions are pinned so a later upload cannot silently change the comparison.

To add files while you write a question, choose **Files** beside the message box. Choose a destination once, then select multiple files in **Upload files**. Solvio uploads them one at a time and reports how many were saved. If two selected files share a name, rename them before retrying. A file already in the library stays intact. Use **New version** to replace it explicitly while keeping its history.

**Stop after this file** leaves successful uploads in place. If a connection drops, refresh to see which files reached the server. Retry only the outstanding files. The server checks permissions and storage limits for each file.

To compare two data dictionaries, type “Compare the data dictionaries” in the composer. Open **Files** and check the reference dictionary first, then the other dictionary. Check the displayed order and choose **Insert 2 files in chat**. Review the draft before sending. The references pin the displayed versions, including when another researcher uploads a new version later.

You can select up to four files in a folder. The question determines how many inputs Solvio can analyze together. For example, a dictionary comparison can include two dictionaries followed by their two cohort tables in the same order. A descriptive workflow uses one table or [compares two](#compare-two-workflows) without joining their rows.

### Use a particular version

Choose **Files** beside the message box, then **Versions and details → Use v2 in chat**. Or type “Plot CRP by arm in `@project2/markers.csv#v2`”. Type `#` after a filename to see recent versions. The label beneath your question shows the selected version. A bare filename selects the latest version. If that changes while you compose the question, check it before resending.

The version number belongs to the file currently at that name. Solvio checks your access on each request. An unavailable version stops the analysis. To reproduce an earlier result after renaming or replacing a file, use the saved result with its original version ID and checksum. Two versions of the same file cannot serve as independent validation cohorts.

An unmatched file reference stops the request. A reference is a library lookup, never a disk path, public URL or bucket key. Type `@` again after renaming a project or file. Use the active workspace to switch between labs and personal files.

### Explore a measurement

Upload a CSV or TSV up to 1 MiB to **Files**. Use one row per independent observation. In a personal chat or shared project, name the measurement and file.

> What stands out about body mass in @me/birds.csv?

> In @project2/flowers.csv, what stands out about sepal length?

Spaces in a measurement name can match underscores or dots in the header. If “length” could mean several columns, check the suggested headers and ask again with the full name. The measurement needs at least five distinct numeric values. Solvio checks for signs of repeated observations and specialized study designs, but headers alone cannot establish independence or identify every code. Check the data dictionary and units.

Solvio summarizes the measurement and looks for up to one recognized grouping field (such as arm or species) and one other numeric measurement. Each comparison needs at least six complete pairs. Groups need two to eight levels with at least two observed measurements per level. The largest overlap with the requested measurement wins within each category. Ties follow file order. A field chosen this way can have little scientific relevance. Name your comparison explicitly if you have a prespecified hypothesis.

The chat shows group means when available and compares Pearson and Spearman correlations for numeric pairs. Opposite signs call for inspecting the scatter plot and outliers. If the steps use different rows, check the estimates on shared rows below the results. The main figure favors groups when both comparisons are available. Figures may expose individual points or small groups.

The browser checks the calculations with Python before saving the result. This step needs no server runner or language model. Ask “Export this workflow as a ZIP” for a [reproducible package](#package-a-checked-workflow).

### Fit follow-up models in chat

In an enabled lab project, ask “Investigate sepal length in @project2/flowers.csv and write a report” or “Check the robustness of these results” after an eligible descriptive analysis. [Review the project investigation](lab-compute.md#investigate-a-measurement-and-write-a-report) once for both the planned comparisons and any conditional sensitivity checks. The lab worker continues when you leave the page. Members with project access can reuse a step’s numeric inputs as a separate CSV. The per-step controls below apply to personal workspaces.

In a personal workspace with the [R and Python runner](bootstrap-pilot.md#managed-local-startup), follow an exploration with

> Run follow-up models in R and Python.

You can also start with explicit steps such as “Summarize CRP, compare CRP by arm, then plot CRP versus age in @me/markers.csv.” Start with a numeric summary of the outcome and use that measurement in each comparison or scatter plot. Solvio checks the runner before reopening the saved file version, reproduces the workflow and checks every proposed step before submitting any job.

- Group comparisons use pairwise Welch tests with Holm adjustment within that set of contrasts.
- Numeric comparisons fit linear and quadratic models. Check the residual diagnostics and leave-one-out prediction errors before favoring a curve.

For each step, inspect the columns and complete row count, choose **Review Python and R**, then **Approve, run and save figure to chat**. Solvio sends the approved numeric input to the container. Python and R results must agree within tolerance and pass browser checks. Saving a verified figure opens the next step. If you run without saving, save the result to continue. Saved results persist across reloads. The list of pending steps lives only in the current tab.

Each fit uses its own complete cases. These exploratory comparisons do not control for the other fields, adjust for testing across models or establish causation. The runner supports fixed analysis operations. It does not execute arbitrary scripts or submit cluster jobs.

### Run several steps in one message

In personal or shared project chat, ask a question such as

> Summarize CRP, compare CRP by arm, then plot CRP versus age in @project2/markers.csv.

To check every step before saving, include the check in the same message.

> Count arm, compare score by arm and plot score versus age in @project2/study.tsv#v1. Verify with Python.

Solvio runs a second calculation in browser Python and saves the chart only if the estimates and contributing rows agree. Stop the check to keep the draft without saving any result. A missing runtime or a disagreement also stops the workflow. The chat and HTML report record the browser’s check, including the Python version and fingerprints of the runtime, script and output. The server validates the record’s format and links to the file and calculation. It does not independently attest to browser execution.

Solvio matches the columns, checks every step, then computes the summaries and displays a chart in the conversation. It reports how many observations contributed to each result and how many were used throughout. Equal counts can still represent different rows. The comparison describes groups and the scatter plot includes correlation coefficients. This workflow does not test treatment effects.

**Check what changes when the rows differ.** Suppose a measurement is available for 120 participants, but only 98 have the second measurement needed for a correlation. Solvio shows the mean for all 120 alongside the mean for the 98 who contributed to both steps. The main figure still uses the original observations for its step.

When steps use different rows, Solvio automatically compares the available observations with the intersection of the rows used by every step. The comparison covers numeric means, group means, category proportions among observed labels, and Pearson and Spearman correlations. A group comparison treats a missing label as a separate group. A count of that label column requires an observed label. Blank cells, NA, N/A and NULL count as missing. No values are imputed.

Look for lost groups, a change in the sign of a correlation or very few remaining pairs. No shared observations means there is no comparison. A lost group has no estimable mean. The chat and report summarize changes as space permits. For the full results, run the exported scripts. Python verification checks the shared estimates as well. In verification JSON, an unchanged row set needs no second estimate, so its entry is null. Restricting the analysis can change the population. Similar estimates cannot establish that missingness is harmless.

**Revise the workflow in chat.** Follow the result with one change per message. For example, after counting arm and comparing score by arm, ask

> Add a scatter plot of score versus age and verify with Python.

> Replace step 1 with a summary of age.

> Remove step 2.

> Show step 2.

Use exact column names and keep two to four steps. Step numbers follow the current order. Asking for an existing calculation selects its figure. To check an unchanged workflow and save the check in the conversation, ask “Verify this workflow with Python.”

Each revision reopens the original file version, checks that the earlier result reproduces and saves a linked result with its own report and scripts. A newer upload never replaces that input. Solvio recalculates shared rows when the steps change. If the previous result included a saved Python check, each revision must pass a fresh check. Use **Previous result** to return to the earlier analysis.

To apply the same steps to another file, follow immediately with

> Repeat this workflow on @project2/second.csv.

Solvio reopens the original version and checks that its results reproduce before using the next file. If the first workflow included a Python check before saving, the repeat runs that step too. It matches exact column names and types even when the columns have moved. Changed names, missing fields, inaccessible versions or a failed step stop the run. Both results remain separate, each with its own file version and fingerprints. Use **Reproduce analysis** to check either one. Confirm that units, populations and definitions support any comparison.

Download **Study report HTML** for all step summaries, the selected figure when available, and a copy of the analysis settings and code. Under **R and Python scripts**, **Reproduce in R** downloads the calculation separately. Run `Rscript --vanilla study.R original.csv` with the exact library download. R checks the file's SHA-256 before recomputing each estimate and the shared row count. This requires R with `tools::sha256sum` or the `openssl` package. The script contains column positions and a fingerprint. The report can contain measurements and group labels.

**Verify with Python** reopens the pinned file with your current permissions, reproduces the saved chart and findings, then independently parses the original bytes and recalculates each step with Python in this tab. The first check loads Pyodide from your Solvio installation. No model call or container is required. Solvio compares the contributing row identities by position, step and shared counts, category labels, numeric summaries and correlation coefficients. It stops on a mismatch. Agreement checks arithmetic and selection of rows. Review the study design and interpretation separately.

A check run with the button stays in this tab. If the original workflow included a check, Solvio also compares the Python result fingerprint when the script and runtime are unchanged. Select **Download verification JSON** for the Python estimates, fingerprints, runtime versions and check time. This record can include group names and measurements. To rerun outside Solvio, choose **R and Python scripts → Download Python** and use `uv run --no-project workflow.py original.csv` with Python 3.12 or later. The script uses only the standard library.

For a single descriptive workflow, use one CSV or TSV up to 16 MiB, 50,000 rows and one million data cells with two to four explicit steps. Browser Python checks requested before saving, repeated workflows and two-file comparisons still use the 1 MiB limit per file. Supported steps summarize a numeric field, count categories, compare a measurement by group, correlate two measurements or plot one against another. Name at most one plot. Use independent observations. The browser reads the files and saves results and settings in chat without a model call. Up to 3,000 complete pairs, scatter plots include individual observations. Above that size the chat figure shows mean X and Y within each occupied bin across 40 equal-width X intervals. Binning hides within-bin variation. The correlation uses all complete pairs. Add “Verify in R and Python” to [prepare a project pipeline in chat](lab-compute.md#how-solvio-chooses-where-to-run).

### Package a checked workflow

After a saved library workflow or two-table comparison, ask in the same chat, “Export this workflow as a ZIP.” You can also use **R and Python scripts → Download checked workflow ZIP** below the result. Both routes work after reopening the chat. The download stays in your browser without a model call or a new chat turn.

For the ZIP, Solvio reopens the exact input versions under your current permissions, reproduces the saved result, then independently runs the calculations in browser Python. An inaccessible input, a changed result or a stopped check prevents the download.

For just the program, ask “Download the R script” or “Download the Python script.” Solvio builds the program from saved settings without reading the tables or running the analysis again. Run it separately on the original inputs. Only the ZIP request starts a fresh verification.

The ZIP includes an HTML report, an SVG showing the percentage of rows available at each step, a manifest of input versions and fingerprints, a Python verification record, standalone Python and R scripts, replay instructions and checksums. For a comparison, A and B follow the order in your question. The manifest records reviewed column substitutions and the template fingerprint when applicable.

**Review the contents before sharing.** The package omits the original tables, chat history and individual scatter points. It can still disclose column names, group labels, measurements and small groups. Sharing a ZIP does not grant access to the source files. Each researcher needs authorized copies of the original inputs.

To reproduce a single-table run after extraction, review the scripts and checksums, substitute the actual input path and run these commands with Python 3.12 or later and R with `tools::sha256sum` or the `openssl` package.

```sh
uv run --no-project workflow.py input-A.csv > rerun.json
uv run --no-project check_result.py rerun.json
Rscript --vanilla study.R input-A.csv
```

For comparisons, use `comparison.py` and supply both original file paths to Python and R. Follow the order in `README.txt`. Each calculation checks its input fingerprints. The checker compares the Python output with `workflow-check.json`, allowing numerical roundoff and requiring exact counts, labels and row membership hashes. Review the separate R output independently. R does not execute during export. The checksums in `SHA256SUMS` detect file changes but cannot establish authorship or scientific validity.

### Group measurements by numeric codes

> Plot age by stage in @me/cohort.csv.

> Count stage, compare age by stage, then plot age versus score in @project2/cohort.csv. Verify with Python.

When stage contains integer codes, “by stage” uses a separate group for each observed code. “Versus stage” uses the codes as measurements instead. Check that numeric comparisons make scientific sense before asking for a correlation.

In a descriptive workflow, use 2 to 12 distinct nonnegative integer codes, with at least one repeated value. Solvio keeps zero as a group. Blank, NA, N/A and NULL labels are shown separately when measurements are available. Check the data dictionary first. A code like 99 is an observed group even if it means unknown in your study. Recode special missing values before analysis. Solvio stops for ambiguous spellings such as `1` and `1.0` together.

A single “Compare age by stage” request on three or more numeric groups gives an overall summary and a grouped chart. A two-group comparison can still use the usual statistical test when appropriate. To request a descriptive workflow explicitly, ask for a summary and a group comparison in the same message. Add “Verify with Python.” to check the descriptive results before saving.

For inference on a single personal library file, ask “Use R to compare mean weight by group in @me/plants.csv.” This [optional container calculation](chat-analysis.md#check-group-comparisons-in-python-and-r) checks Welch intervals and multiple comparisons in Python, R and the browser. Shared project files remain on the browser workflow described above.

For a numeric predictor, try “Use R to compare linear and quadratic fits for Volume versus Girth in @me/trees.csv.” The [curve check](chat-analysis.md#compare-linear-and-quadratic-fits-with-r) returns both fitted trends, residuals and leave-one-out prediction errors to the same chat. It uses the optional personal runner.

For a saved personal container run, open [Replay files](chat-analysis.md#recover-a-saved-program-and-its-input) below the figure. While the runner record is available, you can recheck the result against the exact version or recover the numeric input for replay. Losing file access or deleting the source prevents reconstruction.

### Save and reuse a workflow template

To reuse the steps in another conversation, choose **Save workflow template** below a single-file workflow. Review the selected columns, steps, figure and destination. Give it a name such as `markers` and save it to the original folder. This requires access to the original version and permission to write files there. Solvio checks that the result reproduces before it offers to save.

The new file contains step settings, the selected headers and their types, the missing-value rule and whether Python verification is required. Anyone with access to the project can read those headers. Avoid sensitive names. Source filenames, rows, group values, results and chat messages stay out of the template.

To understand a colleague’s workflow before using it, choose **Preview steps in chat** under **Files** and send the draft, or ask

> What does @project2/markers.workflow.json do?

Solvio reads the template and lists its calculations, required columns, selected figure, missing-value rule and Python checks. The preview opens no data table.

Use **Choose data for** beneath the preview. The composer offers CSV and TSV files up to 1 MiB from the same folder. Filter by filename and choose a table. For a second cohort, select **Add a comparison table**. The composer excludes the first file and its other versions. Selections insert versioned references. Check the order and send when ready. Column checks happen after you send.

You can also type the follow-up directly.

> Run it on @project2/second.csv and @project2/third.csv.

This uses the exact version you previewed, even if a collaborator has since uploaded a newer one. If that version is unavailable, the run stops before opening either table. After other messages, refer to the template explicitly.

In a new chat, open **Files**, select the template and one or two tables in the same folder, then choose **Draft workflow request**. Review the versions and send the message. You can also type a request directly.

> Run @project2/markers.workflow.json#v1 on @project2/second.csv.

> Apply @project2/markers.workflow.json#v1 to @project2/second.csv and @project2/third.csv.

Each CSV or TSV can be up to 1 MiB. The second request compares the files in the order given. A template accepts only two to four supported descriptive steps and has a 16 KiB limit. Solvio checks the specification before opening any table and never runs code from the JSON. The browser matches columns by exact header and type, even if their order changed. Check that measurements, units and group definitions still agree.

**When a column has a different name.** If the template needs `arm` and the new file calls it `treatment`, Solvio asks which column to use in the chat. Match only fields with the same meaning, timing, units and category codes. For a comparison, A and B follow the file order in the request. Choose **Run with these columns** or return to your question without saving.

Exact matches stay fixed. Solvio offers unused columns of the required type, excluding recognized identifiers and conflicting unit annotations. These checks cannot establish scientific equivalence. No values are converted or recoded. When the same header has a different type or too few eligible columns remain, the calculation stops. The chat and HTML report show your replacements. They apply to this run only. The template and original files stay unchanged.

Each use runs on the new data without reopening the original table or chat. If the source result included a saved Python check, the template requires a fresh check before saving. Otherwise, add “Verify with Python.” to request one. The saved run records the template version and SHA-256 along with the input versions, fingerprints and applied steps. Editing the steps in chat creates a separate revision.

### Compare two workflows

> Compare age by stage between @project2/first.csv and @project2/second.csv. Verify with Python.

This short request gives the overall mean and median, then the mean within each stage. Use text labels such as “Stage I” or [numeric group codes](#group-measurements-by-numeric-codes). Check that both files use the same definitions and coding. To include other measurements in the same comparison, ask for several steps.

> Count arm, summarize score, compare score by arm, then correlate score with age across @project2/first.csv and @project2/second.csv.

Or run a workflow and repeat it on another file. Immediately after the repeat, ask “Compare these two workflows.” Solvio reopens the pinned versions and checks both saved results before calculating the comparison. Both workflows must use the same steps in the same order. Changing which figure was selected is fine.

File A comes first and file B second. The chart shows the percentage of rows used by each step. Read the findings below it for the number of observations, estimates and differences (B minus A). Category shares use observed labels as their denominator and changes are in percentage points. An absent group has no estimated mean or difference. Solvio flags opposite correlation signs and groups that appear in only one table.

Use two distinct CSV or TSV files up to 1 MiB each in the same personal library or project. Ask for one grouped comparison or two to four steps. Use “correlate” for the coefficients. The comparison draws one coverage chart. Selected headers and data types must match exactly, though column order can differ. Confirm that units, measurement methods and category definitions agree. Two files may contain overlapping samples. The comparison is descriptive and makes no test of independence or replication.

Add “Verify with Python.” to the request, or ask “Compare these two workflows and verify with Python.” If either saved workflow already includes a Python check, Solvio repeats that check on both files automatically. To check an existing comparison and save the verification in chat, ask “Verify this comparison with Python.”

Solvio reopens both pinned versions and independently calculates each step in browser Python, including the rows used, shared-row sensitivity results and differences between matched estimates. It checks that absent groups stay absent. If a file is unavailable, Python fails or the calculations disagree, the draft stays in the composer. No unchecked comparison is saved. This verifies the calculation, leaving questions about measurement comparability and study design for the researcher.

**Reproduce analysis** replays the browser calculation. **Verify with Python** runs another check in this tab and offers a verification JSON download with estimates, both file fingerprints and the runtime and script details. These actions make no model call. The saved check records what the browser reported. The server checks file access and the recorded versions and fingerprints, without rerunning the calculation.

Download **Coverage SVG** or **Study report HTML** for the figure and findings. For independent checks outside Solvio, open **R and Python scripts** and supply the two original downloads in order.

```sh
uv run --no-project comparison.py first.csv second.csv
Rscript --vanilla study.R first.csv second.csv
```

Python 3.12 or later prints both sets of estimates and differences for matched labels. R prints each file’s estimates separately and needs the same SHA-256 support as the single-file workflow. Both scripts include input fingerprints and column positions. Their outputs can include category labels.

#### How group composition affects a comparison

Two cohorts can have different average ages because they include different proportions of people at each stage. Solvio automatically checks this when you compare a measurement by group across two files.

1. **Shared groups** shows the observed means after restricting both files to labels with measurements in each. Check the exclusions. Missing labels and stages observed in only one file cannot contribute to this comparison.
2. **Same group mix** recalculates both means with matching proportions. Each shared stage gets a weight equal to its combined number of observed measurements divided by the total across shared stages in both files. A larger file contributes more to this target population.
3. Compare the two differences. A reversal after weighting means the direction depends on the mix of groups. Comparing the original overall difference with the shared-group difference separately shows how the restriction changed the comparison.

At least two shared groups are required for reweighting. A warning flags groups with fewer than five measurements in either file. This is a descriptive sensitivity check. It cannot resolve unmeasured confounding, incompatible definitions or selection due to missingness. Each grouping is checked separately. Both exported scripts reproduce the check and show the counts used for weighting.

## What Solvio can do with each format

Solvio keeps each file in its original format. **Upload up to 10 GiB per file** with a name up to 120 characters including the extension. The analysis limits are lower and depend on the task.

| File | Available in chat |
| --- | --- |
| Excel (.xlsx) | List visible sheets, inspect columns, summarize a field or fit a [supported model](#compare-groups-and-fit-models) with the [storage runner](#run-from-storage). |
| CSV, TSV | Count rows and columns, summarize a numeric column and plot its distribution. The [browser models](chat-analysis.md#ask-about-a-table) use uncompressed UTF-8 tables up to 1 MiB, 10,000 rows and 100,000 cells. For external trajectory or [survival validation](#validate-a-survival-model-in-another-cohort), mention the training file first and the independent file second. Larger tables support [storage models](#compare-groups-and-fit-models). |
| JSON | Inspect the top-level structure. Summarize a numeric field in an array of objects. Up to 16 MiB uncompressed. |
| JSON Lines (.jsonl, .ndjson) | Count records and distinct top-level keys. Summarize a numeric field, including a nested field specified by its dotted path. |
| FASTA, FA, FNA, FAA | Count records, repeated identifiers and lengths, including N50 and L50. Unaligned sequences with up to 500,000 records and 16 Mi characters of identifiers. |
| VCF | Count records, sample columns, filter categories, multiallelic records, single-base substitutions and length-changing alleles. The last two counts cover biallelic A/C/G/T records across all filter values. Each multiallelic row counts once. Genotypes and clinical significance are outside this inventory. |
| Parquet | Inspect columns, summarize a numeric field or fit a model using top-level columns. |
| HDF5, H5, HDF | Inspect datasets and shapes, summarize a numeric vector or matrix, or analyze aligned numeric vectors. Ask for a header check to read the signature and superblock version byte in the browser. |
| H5AD | Preview the cells and labels, and [ask any question](chat-analysis.md#ask-about-single-cell-data), with a [worker](workers.md). Check the HDF5 header in the browser or use the separate AnnData inventory below. |
| PNG, JPEG, TIFF, GIF, WebP, BMP | [Ask a model what it sees](#ask-about-a-picture), with a model that can see images. |
| RData, RDA, RDS | Identify common wrappers or serialization headers. Solvio does not deserialize R objects or run embedded code. |
| Other extensions | File size, version history and native download. |

When no built-in analysis fits a question about saved CSV, TSV or Excel tables, Solvio can offer to [write a program for it](chat-analysis.md#write-code-for-a-question). This needs a worker that your administrator has set up.

### Compare cohort dictionaries

> Can we harmonize these cohorts? Compare the data dictionaries @me/first.csv and @me/second.tsv.

> Check these mappings against @me/training.csv and @me/external.csv.

You can also mention all four files in one question. The first dictionary sets the reference (A). The second describes the source (B). Mention the cohort tables in the same order. Solvio recognizes dictionaries by their column headers. The immediate follow-up uses the original dictionary versions. Use separate CSV or TSV files in the same workspace, up to 1 MiB each. Each dictionary can describe up to 100 fields in single-line entries. For long definitions, review a subset of variables at a time.

**Prepare one row per field.** Use `variable`, `field` or `column` for the exact name in the data. Include a shared `concept_id` from the same coding system or a precise `definition`. A short `label` can suggest a match. Provide `type` (numeric, categorical or binary), `unit`, `visit`, `method` and, when relevant, `specimen` and `transform`. Put categorical values in `coding` as `0=no|1=yes`. Blanks count as missing. List other exact markers in `missing`, for example `NA|-999`. Keep missing codes distinct from valid categories.

```csv
variable,concept_id,unit,type,visit,method,specimen,missing,transform,coding
marker,lab_marker,mg/L,numeric,baseline,assay_1,serum,NA,raw,
event,event_90d,,binary,day 90,registry,,NA,,0=no|1=yes
```

**Read the proposal.** Select a decision to filter the list. For the same documented marker, protocol and timing, Solvio proposes multiplying observed mg/dL values by 10 to match an mg/L reference. Reversed binary codes get a simultaneous remapping when all labels correspond uniquely. Timing differences prompt a check for a common visit window. Specimen or method differences require agreement evidence. Review unresolved matches, transformed scales, unrecognized metadata and missing codes. Solvio never infers equivalence from similar distributions or guesses a mass-to-molar conversion.

**Check the observations.** With both tables, Solvio checks documented column coverage, counts missing values, and flags invalid numeric entries or codes outside the dictionary for paired fields. Confirm the file order and the protocols yourself. Matching metadata cannot establish measurement equivalence. The review leaves the source files intact.

**Use the result.** Download the full CSV with input fingerprints. **Reproduce review** verifies the saved versions, proposals and summary. The chat stores field metadata, proposals and aggregate checks. The initial review runs in the browser without a model call. A model follow-up uses a bounded summary that prioritizes conflicts. In the loaded chat, outcome-first predictor validation and third-cohort correction check the latest review of each exact data pair. Scoring pauses if a required field lacks a single aligned mapping with matching names. Recheck revised analysis copies with their updated dictionaries. This safeguard does not extend to other models, new files or new conversations.

### Apply mappings and rerun validation

Review the proposed matches and observed values for both cohorts first. In the same chat, follow the four-file review with a request such as

> Apply the reviewed mappings and rerun validation for disease. Did the conclusions change?

> Apply the mappings and predict score using height and arm.

Use the reference dictionary's column names. If the chat already has a two-cohort predictor validation on the same file contents in the same order, “Apply the mappings and rerun validation” reuses its outcome and predictors. Otherwise name the outcome. Solvio can select eligible predictors from the training table or use two to seven you name. Check the selected fields for timing and relevance. The usual [training](#compare-predictors-in-chat) and [independent validation](#test-predictors-in-an-independent-cohort) requirements apply to continuous and supported binary outcomes.

Solvio reopens the four saved file versions, reproduces the review and rebuilds conversions from the dictionaries in the browser. Each required field needs a unique **Aligned**, **Convert** or **Recode** decision. Resolve conflicting definitions, visits or codes before proceeding. The original files remain unchanged. Each CSV copy keeps row order, participant IDs and just the selected model fields. Documented missing values become blanks. Incomplete rows stay in the copies and are excluded from fitting or scoring. Expand **Mappings, exclusions and decision rules** to check counts and file fingerprints.

**Read the result.** Solvio fits on A and scores on B. When comparable, the uncorrected diagnostic uses the same training fits, validation participants and missing-value rules, while deliberately leaving B's predictor values in their original units and coding. It measures sensitivity to a mapping error. If the outcome needs conversion or recoding, or original category codes cannot be scored, Solvio reports only the harmonized result and leaves the size of the change undetermined.

- Lower Brier score (binary) or RMSE (continuous) is better. The paired change is uncorrected minus harmonized **mean squared error**, in squared outcome units for continuous models. Positive values favor alignment. The 95% percentile interval uses 500 paired resamples of B with fixed predictions. It omits training and mapping uncertainty.
- A conclusion changes if the model gains or loses support or any predictor changes support. The model must beat the training mean overall and in at least 488 of 500 resamples. Predictors must also pass training checks and meet the same external criterion against the model omitting them. Select a predictor to compare its contribution. A better observed score alone can reverse the ranking without changing the conclusion.
- These are predictive checks. They cannot establish clinical importance, causality or measurement equivalence. Confirm changes on a fresh cohort if B informed your decisions.

**Reproduce validation** regenerates the copies and checks the saved result. Keep all four source versions available. **Download datasets and R code** creates a ZIP containing participant-level data, including IDs. Handle it with the same safeguards as the originals. It includes `training.csv`, `validation.csv`, the optional uncorrected `diagnostic.csv`, all proposals in `review.csv`, a manifest with source and analysis fingerprints, a report and a base R script. Run `Rscript --vanilla study.R training.csv validation.csv diagnostic.csv` in the extracted folder, omitting the last argument if absent. The chat saves the aggregate comparison and file references. The derived rows stay in the browser unless you download them.

### Lock mappings for a third cohort

Start from a completed harmonized comparison. Reserve an independent CSV or TSV in the same library workspace. Cohort C must follow B's dictionary, including measurement methods, timing, units, coding and missing markers. This test requires at least one converted or recoded predictor and a valid uncorrected comparison. An outcome that needs conversion or recoding cannot support this comparison. The same file size and complete-case requirements apply.

Decide the smallest worthwhile absolute reduction in prediction error for your study. Record your justification in the study protocol. For a binary outcome, a chat request might read

> Lock these mappings for @me/untouched.csv with a minimum Brier score improvement of 0.02.

For a continuous outcome use “minimum RMSE improvement of 0.5” with a value in the outcome's units. These values illustrate syntax. Solvio has no universal cutoff. Percentages and a threshold for the wrong metric are rejected.

The saved plan fixes the reviewed rules, training and validation copies, outcome, predictors, test version and minimum using file metadata. At registration Solvio does not download C. Check the plan and confirm independently that the participants are distinct and the dictionary applies. Then ask

> Run the locked test.

Solvio reproduces the earlier analysis, fits on A and applies the frozen rules to C without selecting replacements. The chart shows the training mean forecast, the uncorrected diagnostic and the harmonized score on identical complete test rows. Read two separate conclusions.

1. **Did the mapping help enough?** The estimate and lower bound of the paired 95% interval must both reach your minimum. An upper bound below the minimum indicates a shortfall. An interval crossing the minimum leaves the answer uncertain. For RMSE, Solvio takes the difference of the two root mean squared errors in each resample. For Brier scores, it uses the difference in mean squared errors.
2. **Did the aligned model beat the training mean?** The model must have lower error overall and in at least 488 of 500 paired resamples. Both checks hold predictions fixed. A low score from deliberately mismatched codes does not justify using those codes.

The lock belongs to this conversation. Solvio checks saved file references, including earlier versions of the same library file, and rejects a changed threshold or a second recorded test under the same lock. It also checks participant IDs and repeated sets of complete analysis rows. It cannot rule out prior use elsewhere, partially overlapping cohorts with reassigned IDs or undocumented differences in measurement. The plan stays in the conversation. Solvio does not register it with a public registry.

**Reproduce test** uses the pinned versions after reload. **Download test datasets and R code** includes participant-level A and C copies, the uncorrected C diagnostic, mapping details, a manifest, a report and a base R script. Run `Rscript --vanilla study.R training.csv validation.csv diagnostic.csv` with C as `validation.csv`. Keep the original five files available for browser replay.

### Investigate a failed replication

When the locked test cannot establish the required improvement or the aligned model fails the training mean check, Solvio adds **What could explain the difference?** below the result in chat. No extra request is needed. These checks reuse the fitted model and the same predictions. They leave the registered threshold, interval and both decisions intact.

- **Score reduction** compares the earlier cohort B, test cohort C and eligible sites in C. Positive values favor the reviewed mappings. Expand **Compare scores, calibration and site omissions** to see whether leaving one site out reverses the direction of the pooled change.
- **Mean error** shows the aligned prediction mean minus the observed mean. For binary outcomes, −0.10 means the average predicted probability was ten percentage points too low. Inspect the original predictions too. An apparently competitive score can hide extreme predictions when one outcome dominates. The mean alone cannot assess calibration across the prediction range.
- **Coverage** shows the percentage of participants scored. Expand **Compare measurements and population mix** for missing counts across all rows and field means among complete rows. If at least ten excluded participants in C have known outcomes, Solvio compares their mean outcome with that of scored participants. This check cannot recover unmeasured values or determine the missingness mechanism.

To check population differences, Solvio splits each predictor at B’s lower median (0.5 for 0/1 fields). Each side needs ten complete observations in each cohort. It reweights C’s squared errors using B’s group proportions for one field at a time, taking square roots after pooling for RMSE. For binary outcomes it also checks the event mix. The report highlights the largest narrowing of the gap between cohorts, if any. Matching on known outcomes is retrospective and cannot estimate future performance. Correlated fields and multiple comparisons can produce misleading leads. Test a proposed explanation on fresh data.

Use one unambiguous site column in C, such as `site_id`, `hospital`, `institution` or `center`, with consistent, complete labels. Solvio shows the breakdown for 2–12 sites when each has at least 30 scored participants and, for a binary outcome, at least five in each class. Otherwise it explains why the breakdown was withheld. Sites are numbered by first appearance. **Show site names locally** reads the pinned file again. The saved comparison contains numbered aggregates.

**Download test datasets and R code** also includes the earlier cohort copies, numbered site groups when available and `investigate.R`. Protect the archive as participant-level data. Extract it into a fresh directory and run `Rscript --vanilla investigate.R training.csv validation.csv diagnostic.csv` there. This runs the original test and writes `cohort-checks.csv`, `field-checks.csv` and, when eligible, `excluded-check.csv`. See the [worked comparison](investigation-evaluation.md#explaining-a-failed-replication).

### Test explanations on fresh data

After a [failed replication](#investigate-a-failed-replication), the result lists predictions for a fresh cohort D. Solvio derives them from the earlier comparisons using fixed rules in the browser. It needs no additional model call. Use a separate CSV or TSV in the same workspace with independent participants, stable participant IDs and the same definitions, coding, timing and units as B. The same 1 MiB and 5,000-row limits apply. Confirm that any site labels refer to the same institutions across files.

From that result, ask in chat

> Register these explanations for @me/fresh.csv

Solvio reserves the version using library metadata. It saves the full set of eligible predictions, their directions, the earlier analysis and the decision rules in the conversation. It does not read D during registration. Review the predictions and the file versions. To start scoring, ask

> Test these explanations.

Solvio reproduces the original result before opening D. It checks versions, participant overlap, duplicate analysis tables and mapping compatibility. It applies the same model trained on A. The original decision for C stays fixed. A follow-up can have one registered file and one recorded result per original investigation in the conversation. **Reproduce checks** reruns the same test. Registration is local to the chat. The checks cannot establish whether someone already inspected D elsewhere, whether IDs were reassigned across partly overlapping samples or whether site labels changed meaning.

| Prediction | What is fixed from B and C | What is measured in D |
| --- | --- | --- |
| Population mix | The single split that most narrowed the score reduction gap, if any, and B’s group proportions | Reweighted minus observed score reduction, with ten scored participants required per group. Matching on a known outcome is retrospective. |
| Missing measurements | Direction of the difference in mean outcomes between excluded and scored rows in C | Excluded minus scored mean, requiring at least ten excluded participants with known outcomes |
| Calibration | Direction of the shift in mean prediction error from B to C | Aligned mean prediction minus observed mean in D, less the fixed B value |
| Site difference | The site with the largest absolute difference in score reduction from all other sites pooled in C | That site minus the others pooled in D. Site labels must match exactly regardless of row order. The original site size and class limits apply. |

A positive score reduction favors harmonization. Differences with absolute magnitude at most 0.000000001 are treated as ties during selection. Solvio keeps the first tied candidate in field or site order. It cannot test a contrast without a direction.

Solvio resamples participants in D 2,400 times per contrast with predictions fixed. It keeps uncorrected and aligned losses paired. For each of *k* registered tests, it uses the 0.025/*k* and 1 − 0.025/*k* tails of the bootstrap distribution. This Bonferroni adjustment targets 95% simultaneous coverage under independent sampling. The estimates are conditional on A, B and C. Sparse groups, clustering or unstable estimates can limit inference.

**Supported** requires the estimate and both interval bounds strictly in the predicted direction. **Opposite direction** requires all three on the other side of zero. Otherwise the result is **Inconclusive**. Checks without eligible groups, enough variation or 2,376 finite resamples are **Unavailable** and still count toward *k*. A recurring pattern does not establish a cause or change the required improvement in C.

**Download checks and R code** exports the plan, report, participant-level A, B and D copies, D’s uncorrected copy and, when eligible, numbered site groups. Protect the archive. Run `Rscript --vanilla check.R training.csv validation.csv diagnostic.csv` in a fresh extracted directory to produce `checks.csv`. Here `validation.csv` is D. The R program uses the registered contrasts and the browser’s site matching. Keep the original six files for replay including C. See the [browser and R comparison](investigation-evaluation.md#testing-registered-explanations).

### Compare replication findings with published evidence

After a locked cohort test shows exploratory checks, or after testing the registered explanations in D, ask in the same chat

> Investigate these findings and compare competing explanations with published evidence.

Solvio retrieves the saved comparison and reports the threshold decision for C alongside the training mean benchmark. It examines the eligible contrasts for population mix, missing measurements, calibration and site differences. Before D, these are exploratory. After D, the report distinguishes recurring patterns, reversals, inconclusive results and checks that could not run. Multiple explanations can coexist. A change in the observed mix, for example, can also shift average prediction error.

The initial PubMed search pairs “prediction model” with “external validation”. Up to two further searches target methods related to the contrasts. Solvio prioritizes gaps in the retained abstracts, starting with reversed predictions when coverage is equal. The four follow-up topics are case mix, missing data, calibration and between-center heterogeneity. A topic without a local directional check can appear as **Literature only**.

PubMed receives fixed methods terms. The configured screening model receives a general methods question and public paper text. Neither step needs participant rows, file names, column names or the original prompt. The choice of follow-up topic can reveal the type of discrepancy under investigation. Search review settings and lab policy still apply.

The chat report quotes matching sentences from retained abstracts, links the sources and suggests checks that could distinguish explanations. Sentence matching uses wording and screening cues. Review null or similarity wording in context. A paper on another population cannot establish the cause of a local discrepancy. The search does not target a specific disease or establish complete coverage. Solvio leaves comparisons open when passages are missing and preserves the original statistical decision.

Choose **Integrated research report** for HTML, Markdown or Replay JSON. The report includes the question, aggregate findings, search history and source references. Review these before sharing. Replay rebuilds the report from the saved evidence. Use the original result’s reproduction controls and pinned files to rerun the statistical calculations. See the [browser evaluation](investigation-evaluation.md#replication-evidence-report).

### Compare predictors in chat

> What predicts score in @me/study.csv? Compare competing explanations and tell me what holds up.

Use a CSV or TSV with one independent observation per row. Name the outcome using its column header. Solvio inspects the table in the browser and uses all eligible predictors when there are two to seven. To specify the set, ask “What predicts score in @me/study.csv using age, dose and activity?”

**Read the chart.** Each bar shows how held-out mean squared error changed when Solvio removed one factor and refit the others. A positive bar means predictions got worse without the factor. Percentages use the error of the training-mean model as the denominator. Select a bar to see the crude and adjusted estimates. Expand **Competing explanations, model checks and methods** for missing counts, coding and sensitivity checks. When adjustment reverses an estimate, Solvio tests whether removing another variable restores its original direction.

**Revise the model.** Try “Remove activity and compare” or “Add temperature and update the report”. Solvio verifies the original calculation and evaluates both specifications on identical folds and rows complete for the union of their fields. Adding a field with missing data can change the previous model’s score on this common sample. The first chat result remains intact. Download the HTML report, SVG or R script. Preserve the input file and row order for replay.

**Check the design.**

- Use one uncompressed table up to 1 MiB, 5,000 rows, 100 columns and 100,000 data cells. Missing markers are blanks, NA, N/A and null. The minimum is 30 complete rows and five per coefficient including the intercept. Binary outcomes also require five cases and five noncases per predictor. Unstable fits may require more data.
- Numeric fields with at least five distinct values enter as continuous measurements. Binary fields use 0/1, no/yes, false/true or control/case with the second value positive. Solvio reports linear slopes and root mean squared error for continuous outcomes, odds ratios and Brier score for binary outcomes.
- Header and value checks skip likely identifiers, dates, outcome-derived fields and unsupported categories. Review the selected predictors for hidden grouping, numeric category codes and measurements collected after the outcome. For repeated visits use a [longitudinal analysis](#select-a-trajectory-in-chat).
- These [exploratory checks](investigation-evaluation.md#outcome-first-predictor-comparisons) cannot establish causality. Repeatedly editing the model against the same results can overfit the data. Confirm the final specification in an independent cohort.

### Test predictors in an independent cohort

> What predicts disease in @me/training.csv? Validate these predictors on @me/validation.csv and explain why they might fail to generalize.

Or follow a saved library predictor result immediately with “Validate these predictors on @me/validation.csv”. Solvio reopens the pinned training file and verifies the saved result before it scores the new cohort. The chart, both file fingerprints, HTML report and R script stay in the conversation. Run the downloaded script with both unmodified files in order, for example `Rscript --vanilla study.R training.csv validation.csv`.

Use two [eligible tables](#compare-predictors-in-chat) in the same workspace. Supply one unique, nonmissing participant ID column in each, such as `participant_id`. IDs must be disjoint across files. Verify that they identify different people. Relabeling IDs cannot establish independence. Use matching outcome and predictor headers, labels, units and timing. Column order can differ. Validation requires at least 30 complete rows and, for a binary outcome, at least 10 in each class. The browser rejects incompatible codes, ambiguous headers and identical sets of complete analysis rows. It cannot detect a silent unit change.

**Read the comparison.** Solvio chooses predictors using training data alone. It fits the full model and each alternative with one factor omitted, then scores them without fitting to validation outcomes. Dots show training cross-validation. Bars show external performance. Each contribution is the increase in squared error when the factor is removed, divided by the error of predicting the training mean in that evaluation. Compare signs and read the absolute error scores too. The denominators can differ.

**Investigate a failed finding.** Select a factor to see the change in contribution and the shift in its distribution. Expand the methods for prediction bias, coverage, missingness and error outside training ranges. If a training finding loses support, Solvio checks contributions and prediction bias on either side of a training-derived cutoff when both groups have at least ten observations. The check can suggest where to inspect measurement differences, sample selection or changes in population. It cannot identify a cause. Keep a third cohort untouched for assessing any proposed change.

### Test a correction on a third cohort

> What predicts disease in @me/training.csv? Calibrate on @me/calibration.csv and test on @me/test.csv.

Or follow the [two-file predictor comparison](#test-predictors-in-an-independent-cohort) in the same chat.

> Try corrective strategies and test the best one on @me/test.csv and revise the conclusion.

Use three separate library tables in one workspace, in training, calibration and test order. The two-file limits and ID, header and coding checks apply to all three. The follow-up verifies the earlier result using its exact file versions. The second cohort now serves as calibration data and can no longer provide an independent test of the chosen correction.

**Reserve the third cohort before you start.** The app checks participant IDs, fingerprints and repeated complete analysis tables. It also checks the loaded chat for earlier use of the test file in predictor or regression runs. Changed IDs, other chats and analyses outside Solvio can hide reuse. Confirm that participants are independent and the third cohort had no role in planning the changes.

**Read the decision.** Solvio considers adjusting average predictions, adjusting both their level and spread, and omitting one factor at a time. It compares these options using five folds on cohort two. Only one proposal goes to the test cohort. If none improves overall error and at least four folds, the best alternative is marked exploratory. Solvio never promotes a different choice after seeing test scores.

Dots show calibration scores and bars show test scores. Compare the proposed and original models within the same cohort. Lower is better. Select a row for details or expand **Strategy selection, uncertainty and test results**. The report includes paired intervals and mean prediction errors. For a binary outcome these errors compare mean predicted probability with the observed proportion. A test improvement can still be insufficient if the proposed model cannot clearly beat a constant forecast.

Use **Reproduce analysis** to repeat the saved comparison. To run the R export separately, use `Rscript --vanilla study.R training.csv calibration.csv test.csv` with the original files in order. See [validation examples and limitations](investigation-evaluation.md#third-cohort-correction-checks).

### Validate a survival model in another cohort

> Train a Cox model using nodes and age on @me/training.csv and validate on @me/validation.csv at 1095 days. Compare alternatives and explain what holds up.

Use two independent public cohorts in one workspace, training first. Solvio reads the two files in the browser and returns a comparison plot and interpretation in chat. The initial calculation makes no model call. A saved result includes column labels, aggregate estimates, settings and version references. Select a score to ask a follow-up question. Expand **Calibration, case mix and model checks** for uncertainty, assumptions and exclusions. **Reproduce analysis** verifies both file versions and the result fingerprint. Download the study report, SVG or R script from the same message.

- Use uncompressed CSV or TSV within the browser limits above. Each participant should appear once with a unique ID. Use matching headers such as `participant_id,time_days,event,nodes,age`. Column order can differ. Use positive follow-up times and encode the event as 1 and right censoring as 0. Specify one horizon in days, weeks, months or years matching the file units.
- Name one to six numeric **baseline** predictors after “using”. Put the predictor of primary interest first. Verify compatible units, coding, time origin and endpoint definitions. Confirm that the cohorts have independent participants. Distinct IDs and file fingerprints alone cannot establish independence.
- Solvio rejects missing endpoints, duplicate or overlapping IDs and ambiguous time or event columns. Rows missing any predictor are excluded from every specification. Each cohort needs at least 30 complete rows, 10 events, an event by the horizon and 10 people still at risk there. These are computational safeguards. The precision required for a particular study may call for much larger cohorts.
- The original model uses all named predictors as linear terms. Solvio also evaluates the first predictor alone when applicable. It tries a log(1 + x) term for the most right-skewed eligible predictor in training when skewness exceeds 1, values are nonnegative and there are more than two levels. Training determines the coefficients and baseline hazard. Validation outcomes are reserved for scoring and diagnostics.
- Harrell C compares risk ranking over observed follow-up. A value of 0.5 indicates chance ranking. A calibration slope near 1 is desirable. Average predicted risk and the Kaplan–Meier estimate compare absolute risk at the requested horizon. Agreement on any one measure can coexist with disagreement on another. If values extend beyond training ranges, Solvio repeats the original ranking check within those ranges when enough participants remain.

Review early censoring, exclusions, changes in population and time trends before drawing conclusions. Comparisons are exploratory. Reserve a further independent cohort to confirm a model selected after inspection. This workflow assumes a single endpoint and baseline covariates. For changing exposures see [linked measurements](#investigate-time-varying-exposure). See [public cohort checks](investigation-evaluation.md#external-survival-validation) for a worked example.

### Summarize a large dataset

Ask “Plot a histogram of score in @me/visits.tsv” or “What is the mean of obs.value in @me/visits.jsonl.gz?” Use the column name for a table or the case-sensitive dotted path for JSON. The browser scans all records, reports the number observed and missing, mean, sample standard deviation and range, then draws a histogram. Inspect a bin by pointing at it or using the keyboard. Download the bin counts as CSV or the plot as SVG. The last interval includes its upper bound. A constant field has one bin.

For files analyzed in the browser, a worker reads CSV, TSV, JSON Lines, FASTA and VCF in chunks, including gzip files with a trailing `.gz`. It reads the entire file for each pass. Allow for the full download before scanning. Expanded input is limited to 512 MiB, with up to 1,048,576 characters per line or delimited record and 4,096 columns or distinct top-level keys. Use UTF-8. Numeric summaries count absent keys, null, blank fields, NA, N/A, NaN and a single dot as missing. Other nonnumeric entries stop the calculation. These summaries cover one field across the whole file. Use the browser models for small tables or the storage runner below for group comparisons and regression.

### Run from storage

Sign in to a personal workspace on a local installation. The storage runner is off by default. [Managed local startup](bootstrap-pilot.md#managed-local-startup) starts it for you. To start it yourself, [build the standard Podman image](system.md#build-with-rootless-podman) and [start the file inspection runner](anndata.md#enable-data-chat). This is the same private service and `SOLVIO_ANNDATA_PILOT` flag as for AnnData. After updating Solvio, rebuild the image and the frontend, then restart the runner and the web service. The server checks the reader source against the image.

In a lab with [library investigations enabled](lab-compute.md#enable-library-investigations), owners and editors can use the runner for column discovery, association investigations and adaptive curves on project files. Listing the contents of a file and summarizing a single field, as in the table below, need a personal workspace.

| Ask in chat | Result after choosing **Run from storage** |
| --- | --- |
| What datasets are in @me/assays.h5? | A table of paths, dimensions and types. |
| Plot a histogram of /measurements/signal in @me/assays.h5 | Counts, missingness, zeros, mean, sample SD, range and an interactive distribution of all entries. |
| What is the mean of score in @me/visits.parquet? | The same statistics and plot for one numeric column. |
| Summarize score in @me/visits.csv from storage | Use the runner even for a small file. CSV and TSV also support gzip. |

Use the exact case of a field or dataset path. For CSV and TSV larger than 1 MiB, Solvio proposes the runner automatically for supported summaries when available. Otherwise the browser can download and scan these tables. Asking explicitly to run from storage stops if the service is unavailable. The built-in Python and AnnData paths below have separate limits.

The web service verifies the complete object against its recorded length and SHA-256 in private temporary storage. It checks access again, then streams the verified bytes through a private Unix socket into an offline, unprivileged Podman container. The container uses an anonymous seekable copy in memory and reads numeric data in blocks. It receives no storage credentials, bucket keys or host mounts. The browser receives aggregate results, field names and provenance. Solvio checks the file and reader fingerprints, selection, dimensions, count totals and histogram consistency before saving. This still reads the entire storage object even when selecting one field.

- **Scope.** Up to 256 MiB combined, 64 million entries for a single-field summary, 512 MiB container memory and 90 seconds of container time. Wide records, highly compressed datasets and complex shapes can exhaust these limits earlier. Inventory accepts up to 64 fields or datasets. For larger inventories, request a single known field directly. Field names or paths must be at most 100 characters and use simple punctuation.
- **HDF5.** Real numeric vectors and two-dimensional matrices with chunks up to 16 MiB. External, virtual and symbolic links are unsupported. NaNs count as missing. Numeric fill values and zeros count as observations. A matrix summary pools stored entries. It does not establish independent samples or reconstruct a sparse matrix from its nonzero values.
- **Parquet.** Top-level integer and floating-point columns. Nulls and NaNs count as missing. Nested structures and decimal columns require conversion.
- **Delimited tables.** UTF-8, one header with unique names, up to 4,096 columns and 512 MiB expanded. Blanks, NA, N/A, null, NaN and a single dot count as missing. A malformed row or nonnumeric measurement stops the run. Numeric magnitudes must be at most 2⁵³ − 1.

### Reuse complete observations from large cohorts

Ask “Does dose predict score after adjusting for age and baseline across @project2/first.csv and @project2/second.csv?” The [streaming investigation](lab-compute.md#stream-large-cohorts-in-project-chat) reads one or two independent project CSV or TSV files in batches. Each can contain up to two million rows within 256 MiB. After the run, save A or B as a project CSV. This creates a separate file of complete rows with only the selected numeric columns. Use the versioned `@` reference shown in chat for your next analysis. The original files stay unchanged. The new file uses project storage and has project visibility.

For [binary outcomes, survival and repeated visits](lab-compute.md#stream-binary-outcomes-survival-and-repeated-visits), name the clinical endpoint and roles explicitly. For example, ask “Compare survival by arm using days and event in @project2/followup.csv.” The replay includes grouped measurements. Saving complete rows separately includes all selected columns, which can include participant IDs.

For [a unified endpoint report](lab-compute.md#investigate-multiple-endpoints-in-chat), keep participant outcomes and repeated visits in separate project files. Use one row per participant for response and survival, and one row per visit for longitudinal scores. Include the same binary group and requested baseline adjustments in both files. Each model uses its own complete records. The optional saved CSV uses rows complete across all selected columns in that file.

For [random slopes and cross-cohort validation](lab-compute.md#compare-trajectories-across-project-files), use one or two visit files. The first file trains the models. The second should contain independent participants with the same outcome, units, coding and time origin. Keep one row per person and visit, sorted by numeric participant ID and time. Check file order in the chat proposal. Solvio compares linear, quadratic and natural spline trajectories using held-out participants. It checks sensitivity to recorded missing outcomes separately, then investigates changes in prediction error and estimated trends across files. To [test a proposed correction independently](lab-compute.md#test-a-trajectory-correction-in-a-third-cohort), include a third unused cohort in your request or follow up with “Test the correction on @project2/third.csv”.

### Investigate one project regression

Ask “Does dose predict score after adjusting for age and baseline in @project2/panel.csv? Check robustness.” The [multivariable project workflow](lab-compute.md#investigate-one-adjusted-model) selects follow-ups from verified results. With an enabled project runner, larger files go directly from storage to a row coverage summary in chat. For a smaller table, include “directly from storage” in the question to use the same path. This supports one CSV or TSV up to 200,000 rows, 100 columns, 64 MiB and five million data cells. Each numeric input must fit 12 MB. File uploads and S3 reads are separate from the [resumable transfer to a remote worker](lab-compute.md#scheduling-recovery-and-limits). Check the selected columns and destination before approving the investigation. To use the numeric inputs in another investigation, expand **Steps and numeric inputs**, save the desired step as a project CSV and use the versioned `@` reference shown in chat. Keep the labels and category codes from the run record.

### Fit an adaptive curve from storage

> How does Marker vary with Age in @me/panel.csv?

> Model response as a function of dose in @project2/assays.parquet from storage.

> How does /assay/signal vary with /assay/concentration in @me/readings.h5?

Use the exact field names and state which measurement to predict. Solvio uses the storage pipeline for these directed questions on CSV or TSV larger than 16 MiB, Parquet and HDF5. For a smaller delimited table, add “from storage” or “check for curvature.” The first measurement is the outcome in “how does Y vary with X”. Ask “Does X predict Y” to put the predictor first. Other analyses, including adjusted regression and repeated measurements, have their own requirements.

Use the [managed R-enabled local runner](bootstrap-pilot.md#managed-local-startup) or build the reader with `--build-arg WITH_R=1`. Shared projects also need [library investigations enabled](lab-compute.md#enable-library-investigations). The question starts the analysis in the current chat. Keep it open until the result is saved. The complete file goes to the local isolated reader. The browser receives a summary and figure data. No model call or remote agent is involved.

1. Python selects the two columns, drops incomplete pairs and standardizes the predictor. It passes the paired values to R in row order.
2. R fits a straight line and returns coefficients, residuals and leverage for every complete pair. Python checks these against its own calculations. A mismatch stops the analysis.
3. Python measures the absolute correlation between the residuals and the part of the squared predictor unexplained by a line. At 0.05 or higher, R fits a quadratic and Python repeats the checks. Solvio keeps the quadratic only if leave-one-out root mean squared error falls by at least 5%. These exploratory thresholds are heuristics. A low score can miss other nonlinear patterns.
4. Read the selected curve and predicted difference between the 75th and 25th percentiles. A turning point inside the observed range can make that difference misleading. The approximate 95% interval uses an HC3 standard error and a normal approximation. It omits model selection uncertainty. The same dataset informed model choice and error estimates. Validate on fresh observations before relying on predictions.

Use one file with at most 500,000 rows and 256 MiB, including gzip CSV or TSV. For HDF5, use equal-length numeric vectors with matching row order. Supply independent observations, two continuous variables with at least five distinct values each, at least 30 complete pairs and distinct predictor quartiles. The [reader limits](#run-from-storage) still apply. Solvio stops rather than sampling oversized inputs. Check row alignment, exclusions, confounding and possible selection bias before interpreting these unadjusted associations.

Inspect a point by pointer or keyboard for its group size and means. The plot starts with 32 equal-width intervals and merges sparse neighbors to include at least five observations per point. The model uses every complete pair. Download the SVG, illustrated HTML report or **R and Python replay** ZIP. The ZIP includes both programs, the plan, expected results and replay instructions. Run it with the exact original file. A changed file, program, decision or numerical discrepancy outside tolerance stops replay. Intermediate tables stay in temporary container storage and disappear after execution. Treat the report and small-group summaries as research data.

### Discover relationships across files

In a personal workspace with the [storage runner](#run-from-storage) enabled, reference one or two saved tables. For the quick comparisons below choose **Run from storage**. A [linked investigation](#investigate-two-linked-files) can start directly from a question. Solvio profiles the referenced files in the offline reader. You can ask for an analysis without knowing the Excel tab or the shared ID in advance.

| Ask in chat | What happens |
| --- | --- |
| Analyze @me/outcomes.xlsx and @me/design.xlsx and prepare a report | Review the visible worksheets, field types, missing values and compatible comparisons. Choose one of the suggested questions to calculate it. |
| Is CRP associated with arm across @me/outcomes.xlsx and @me/design.xlsx? Include a report. | Look for CRP and arm across the two files. With a numeric measure and two observed groups, estimate a difference of means. |
| Is age related to score in @me/survey.xlsx? | For two numeric measurements, estimate Pearson correlation. If both baseline and follow-up sheets qualify, select the intended visit in the conversation. |
| Is score associated with age adjusting for BMI in @me/visits.parquet from storage? | Fit a linear model with numeric predictors on complete observations. |

**How suggestions work.** Solvio checks the types of the columns, the number of observed levels and the available rows. It offers up to 12 compatible analyses in file order. It does not fit every combination or rank findings by statistical significance. When the question names a specific relationship, one clear match can proceed automatically after the initial runner confirmation. Solvio asks you to choose when several sheets or keys match, or an inferred key leaves unmatched records. An open-ended request always waits for your choice. Suggestions are based on rules and cannot establish a study design, independence or clinical relevance.

**How matching works for one-to-one comparisons.** For longitudinal data, [link participants and visits](#link-participants-and-visits). Solvio checks common ID headers such as `id`, `subject_id` and `participantID`. Both tables need the same exact key name. The runner checks all candidate IDs for uniqueness, missing values and overlap. It returns overlap counts without sending individual identifiers to chat. A unique shared measurement such as age is never chosen automatically as the key. For other key names, specify the join explicitly. Check that the IDs refer to the same participants, specimens or visits. Field matching during discovery ignores capitalization and treats spaces, underscores and hyphens alike. Ambiguous measurements must be disambiguated in the source.

**Scope.** Discovery supports Excel, CSV, TSV, gzip-delimited tables and Parquet. Use “from storage” for one small CSV or TSV. It examines up to eight visible worksheets per workbook, 128 columns and four million data cells in total. A pair supports up to 100,000 rows per table and 400,000 candidate ID entries overall. A single table supports up to one million rows within the format limits. Sheets with invalid headers, formulas or error cells are marked as skipped. For wider inputs use an explicit selection where possible. Analysis rereads the same pinned versions and checks matched and unmatched counts against discovery before saving. Browser calculations and HDF5 vectors use their own paths.

### Compare groups and fit models

Reference saved files directly in the chat message. The **Run from storage** card shows the selected columns, analysis and file versions. Check them before running. A single small CSV or TSV normally runs in the browser. Add “from storage” to use the personal Podman runner explicitly.

| Ask in chat | What to check |
| --- | --- |
| What sheets are in @me/visits.xlsx? | A workbook with multiple visible sheets lists their names. With one visible sheet Solvio lists its columns and row count. |
| Compare score by arm in @me/visits.xlsx on sheet "Visit data" | Check both group labels, means and sample sizes. The estimate subtracts the first label in sorted order from the second. |
| Is age correlated with score in @me/panel.csv from storage? | Check how many rows have both measurements. Pearson correlation measures linear association. |
| Regress score on age adjusting for bmi in @me/visits.parquet | Each slope uses the original units and holds the other predictor constant. Check the intercept and R² in the summary. |
| Join @me/measures.xlsx and @me/subjects.csv on id and regress score on age on sheet "Visit data" | Check the matching key and counts of unmatched records on each side before interpreting the slope. |
| Correlate /assay/a with /assay/b in @me/assays.h5 | Use numeric vectors of equal length in the same file. Confirm their order represents the same observations. |

**Prepare the workbook.** Use a plain XLSX file up to 32 MiB with one row of unique text headers and one record per row. Name a visible sheet for a single-field summary when several exist. For group comparisons and models, Solvio can locate a compatible sheet automatically. Use quotes for spaces and preserve case. Completely blank rows are skipped. Export values first if the selected sheet contains formulas or error cells. Legacy XLS, macro-enabled workbooks, embedded objects and linked workbooks are unsupported. Limits include 64 visible sheets, 128 MiB expanded, 200,000 data rows, 1,024 columns and two million scanned cells. Keep identifiers with leading zeros as text.

**Match two files.** Use CSV, TSV (including gzip), Parquet or XLSX. Each table must have the same key column with unique, nonmissing IDs, at most 100,000 rows per input and at least one selected measurement unique to that file. A worksheet name given explicitly applies to both Excel inputs. Discovery can locate a different sheet in each file. Solvio matches exact text, treating integer keys as decimal strings. For example, `01` and `1` are distinct. It excludes unmatched rows before checking for missing measurements. Repeated IDs stop the calculation. Shared IDs alone do not guarantee that measurements refer to the same visit or population.

**Read the results.** Solvio uses complete observations across all selected fields. The chart shows estimates with 95% confidence intervals. **Download research report** saves a standalone HTML document containing the data selection, methods, results table, interval plot, limitations and reproduction details. It covers the selected analysis. **Download estimates SVG** saves a vector figure. **Download estimates JSON** includes estimates, intervals, input versions, checksums, method notes and runner details. The chat retains the result after reload. Check whether the omitted observations could change the interpretation.

- Two independent groups use a Welch interval for the difference of means, with at least two complete observations per group.
- Pearson correlation uses a Fisher z interval. Ordinary least squares uses an intercept, one to five numeric predictors and classical t intervals assuming independent errors of equal variance. Check linearity and outliers separately. These analyses do not adjust for repeated measures, establish causality or correct for multiple testing.
- Models require at least four complete rows and at least two more rows than predictors. Effectively perfect fits and nearly dependent predictors stop inference. Single-file models accept up to one million rows and four million selected values within the memory and time limits above.

### Start with a research objective

In a personal chat with the [storage runner](#run-from-storage) enabled, type `@` to reference one saved CSV, TSV, Parquet file or single-sheet Excel workbook. You can start with the question before specifying a model.

> What factors are associated with readmission in @me/cohort.csv?

Solvio inspects field names, types, missing counts and potential participant identifiers in the isolated reader. It asks which factor to investigate first. Choose a field or reply in the conversation, for example “Start with smoking, adjusting for age”. This sets the primary exposure before fitting. The choices come from the file schema. Solvio does not run every possible test and select the smallest p-value.

If the direction is ambiguous, Solvio asks which measure is the outcome. For “Is smoking associated with readmission adjusting for age in @me/cohort.csv?” choose the readmission field. Solvio retains age as an adjustment and uses smoking as the exposure. A directional question like “Does smoking predict readmission?” already identifies the outcome.

For a specific goal, try “I want to understand whether temperature predicts ozone after adjusting for wind speed in @me/air.csv. Include a report.” A clear single-file investigation can proceed immediately. Solvio matches spaces to underscores or hyphens and can resolve some unique shorthand such as “age” for `age_years`. Check the selected fields, coding and units in the saved result. If an outcome is binary, the investigation estimates odds ratios. A question about time to an event needs both a duration and an event flag. Repeated continuous measurements need a recognized participant identifier.

When you ask to account for baseline differences, review the suggested fields before fitting. They are candidates based on names such as `age`, `sex`, `bmi` and `baseline_score`. Only you can confirm timing and relevance. A single exposure without adjustment can run as an unadjusted investigation. Check the sensitivity results in the conversation. Follow up with “Also adjust for baseline BMI” to compare models on the same underlying file version. Use the actual column names for follow-up adjustments.

**When wording is unclear**, refine the relationship using the available fields. For unfamiliar wording you can also open **Interpret the question with…** and review exactly what the selected model will receive. **Suggest a plan** sends just the displayed question, including any names you typed. It omits file references, inspection results, data rows and chat history. The model can propose named variable roles only. Solvio checks them against the table and waits for your review. The calculation runs in Podman. The resulting estimates, figure and report are attached to this chat.

The objective flow supports one primary association at a time, with up to four adjustment fields. It does not establish causality, choose a clinically valid adjustment set, validate a predictive model or provide arbitrary subgroup filtering. You can also [investigate two linked files](#investigate-two-linked-files) in one question.

### Investigate two linked files

Use two files from the same study in your personal library or the same private project. Sign in with the [storage runner](#run-from-storage) enabled.

> Can you link @me/outcomes.csv and @me/measures.csv?

Solvio checks shared identifiers in Podman and shows the overlap, unmatched counts and possible measurements in chat. It waits for your question. You can ask “What factors predict score?” and then “Start with dose, adjusting for age and weight.” If you already know the objective, send it in one message.

> Using @me/outcomes.csv and @me/measures.csv, does dose predict score after adjusting for age and weight? Include a report.

> I want to understand whether bilirubin predicts time to death after adjusting for age using @me/outcomes.csv and @me/measures.csv. Include a report.

**Check the match.** Use the same ID header and one row per unit in each table. Row order can differ. A single complete one-to-one match on a person, participant, subject, patient or donor ID can run automatically when the question determines the analysis. If multiple keys or worksheets qualify, select the relationship. Review partial overlaps or generic keys such as `id` before fitting. Verify the identifier namespace and visit definition even for complete matches. Independent cohorts can reuse the same identifiers. Keep them separate. For repeated visits, [link participants and visits](#link-participants-and-visits). Solvio never matches records by their row position.

**Check who contributed.** The linked investigation uses fields from both sources. It checks the matching counts and field origins before saving. The report separates unmatched records from missing values among matched records. For each eligible numeric measure, it compares all observed matched values with observed unmatched values from that file, before complete-case selection. Mean comparisons require at least ten observed values in each group. The standardized difference divides the difference of means by the square root of the average sample variance. Constant groups may have no estimable standardized difference. Categorical predictor labels are excluded from these comparisons. Event proportions and follow-up summaries are descriptive and cannot substitute for survival estimates.

**Investigate surprises.** If the adjusted point estimate moves to the other side of zero (one for odds or hazard ratios) versus the crude estimate on the same complete records, Solvio checks each of two to four adjustment variables separately. The figure and report show which individual adjustments also change the direction, with 95% intervals where estimable. Treat these as exploratory checks. They cannot determine the correct causal model.

**Keep working in chat.** Ask to add a variable or remove an adjustment. The comparison reuses both saved versions and the selected key. Download the HTML report for the question, methods, file coverage, results, diagnostic checks, figure and reproduction settings. [Validation notes](investigation-evaluation.md#linked-investigations-in-chat) cover a public two-table analysis and an adjustment reversal.

This workflow uses the [discovery limits](#discover-relationships-across-files), with at most two files and one selected worksheet per file. Each measurement must be unambiguous. For explicit keys, quick comparisons or other study designs see [supported requests](#compare-groups-and-fit-models).

### Link participants and visits

Use the [personal Podman storage runner](#run-from-storage) to investigate two to four related tables from one personal workspace or a single private project. Start with your question and say “using my data” or “using our data”. For example, suppose you saved the following four files.

| File | One row per | Example columns |
| --- | --- | --- |
| people.csv | Participant | `participant_id`, `age`, `sex` |
| visits.csv | Participant and visit | `participant_id`, `day`, `albumin` |
| labs.csv | Participant and visit | `participant_id`, `day`, `bilirubin` |
| outcomes.csv | Participant | `participant_id`, `follow_up_days`, `death` |

**Start without filenames.** Ask any of these questions in the chat.

> Using my data, how does bilirubin vary with albumin across visits after adjusting for age and day?

> Link my participant records, lab measurements, visits and clinical outcomes to test whether baseline bilirubin predicts time to death after adjusting for age and albumin.

> Using my data, does time-varying bilirubin predict time to death after adjusting for age?

Solvio looks for indexed CSV or TSV headings and supported measurement aliases in the library. It uses the files that supply the requested variables. The first question uses three tables. The second also needs the outcome table. The third uses labs, people and outcomes. Ask about **death** for an analysis of a binary indicator or **time to death** to use follow-up duration and account for censoring. The event and a unique duration must be in the same participant table for automatic survival discovery.

A unique match in the current workspace goes to the runner for verification. If several file sets fit, check the filenames and versions and reply “Run plan 2” to choose the second. If timing is unclear for a participant outcome, Solvio asks before using time zero. For a time-to-event question with one numeric repeated exposure and compatible time units, you can also choose **Use time-varying exposure** in the chat. The runner checks the actual keys, repeated observations and overlap. Solvio checks the selected variables, visit alignment and unit of analysis before fitting. Results and a downloadable report appear in the conversation. This path uses no language model and keeps the raw files out of the browser.

For direct automatic linking, use simple measurement headings with letters, digits and underscores, one shared participant key, and one common visit field in the repeated tables. For coded exports or different units, [check the mapping in chat](#link-coded-files-and-align-lab-units). Ask for up to four adjustments. Avoid combining independently numbered studies in one folder. Matching IDs cannot establish that two people are the same. Solvio limits discovery to 500 candidate sets and 20 options. If it cannot narrow the choice, name the files explicitly. Check the dictionary for coded variables before relying on the estimates.

**Choose files yourself.** Group the references in one message. To check linkage first, ask “Can you link @me/people.csv and @me/labs.csv?”

> Using @me/labs.csv and @me/people.csv, how does bilirubin change over time after adjusting for age?

> Using @me/labs.csv, @me/people.csv and @me/visits.csv, does albumin predict bilirubin after adjusting for age and day? Include a report.

**When the outcome repeats**, Solvio fits a marginal linear model for continuous measurements. Each complete visit contributes one observation. Uncertainty is clustered by participant and the sensitivity analysis checks what happens when participants have equal weight. A time trend estimates the population association with elapsed time. It can reflect differences in who returned for each visit. The [trajectory comparison](#select-a-trajectory-in-chat) also checks whether participant slopes vary. Use at least 12 complete participants, including at least five with repeated observations. Repeated binary outcomes remain unsupported. For a single event and a changing measurement, see [time-updated survival](#update-a-survival-exposure-over-time).

> Using @me/labs.csv, @me/people.csv, @me/visits.csv and @me/outcomes.csv, does baseline bilirubin predict time to death after adjusting for age and albumin? Include a report.

**When the outcome occurs once**, Solvio keeps one record per participant. Continuous outcomes use linear regression, binary outcomes use logistic regression and time-to-event questions use a duration and event indicator for Cox regression. All visit-level predictors come from the same zero-offset visit. If you omit timing, choose the baseline visit in chat. Participants missing that visit stay outside the fit. Confirm that zero really means baseline, that measurements precede the outcome and that event coding and follow-up are appropriate. Visit numbers and opaque IDs alone cannot establish baseline.

**How files match.** Use one shared column such as `participant_id`, `patient_id`, `person_id` or `subject_id`. Participant-level files need one row per person. Two repeated tables can also be linked directly. Repeated tables need one shared visit field such as `day`, `week`, `month`, `year` or `visit_id`. Use the same time origin and units. Solvio matches numeric offsets exactly by default and requires identical labels for visit IDs. Multiple observations per participant at the same visit require preparation first. Solvio never averages conflicting lab values or borrows a future result. Keep each measurement name unique across files and select a measurement from every referenced file. Check identifier namespaces and visit definitions even if all records match.

Solvio shows partial overlap for review. The report separates participants present in every file, matching visits, eligible baseline records and complete observations. Review these counts before interpreting the estimates. Ask “Also adjust for sex” to compare fits using the same file versions. Download the HTML report with the figure, model settings, field sources and file hashes. [See the independent checks against R](investigation-evaluation.md#participant-and-visit-units-in-chat).

Use CSV, TSV, gzip-compressed CSV or TSV, Parquet or a workbook with one visible values-only worksheet. The limits are 100,000 rows per file, 128 columns and four million cells across files, 32 MiB per workbook and 256 MiB total.

### Link coded files and align lab units

Suppose the lab system exports albumin in a column called `x17`. Some rows use g/L and others use g/dL. The lab clock counts hours from enrollment and the visit clock counts days from the same date. You also have a participant table with `participant_id` and `age`. Save all three tables and a dictionary in the same folder. Try this question in chat.

> Using my data and dictionary, does time-varying albumin in g/dL predict bilirubin in mg/dL after adjusting for age and day? Use the latest lab within one week. Fit a mixed-effects model. Check whether missing visits change the conclusion.

For this example, save the following as `dictionary.csv`. The `table` column identifies the source file. The `variable` column must match its heading exactly.

```csv
table,variable,label,unit,unit_column
encoded,rid,Participant identifier,,
encoded,t1,Collection time,hours,
encoded,x17,Albumin,g/dL,scale
assessments,pid,Subject ID,,
assessments,vday,Visit day,days,
assessments,z22,Bilirubin,mg/L,
```

1. **Review the proposed link.** Check the files and versions, whether `rid` and `pid` identify the same people and whether both clocks start at enrollment. Solvio can compare declared origins but cannot verify the identity of participants or infer a shared start date from their values.
2. **Check the units.** For `x17`, `unit_column` names the column containing the unit for each observation. The dictionary’s `unit` supplies the default target in that case. For a fixed unit, leave `unit_column` empty and put the original unit in `unit`. You can specify the desired concentration in the question. In this example 35 g/L becomes 3.5 g/dL and 12 mg/L becomes 1.2 mg/dL.
3. **Reply “Run it”** if the mapping is appropriate. The runner applies it while reading the pinned files. It leaves the originals unchanged. A seven-day window uses the most recent draw on or before each visit, including a draw exactly seven days earlier. A later result never fills an earlier visit. Choose a window that fits the assay and study protocol.
4. **Check the result.** Expand **Data selection and methods** or download the HTML report to see the column mappings and units. Review the matching counts, repeated use of lab draws and sensitivity to missing visits. Ask “Also adjust for sex” if that field is available. The refit retains the same mapping and lookback window.

**Scope and limits.** Solvio recognizes common identifiers and headings such as `subject_id`, `draw_hours` and `visit_day`. For unfamiliar codes, provide short labels or definitions using the requested measurement names. Use a combined dictionary or a file-specific name such as `encoded_dictionary.csv`. Automatic clinical discovery reads up to four CSV or TSV dictionaries in the current folder, each up to 1 MiB and 100 rows. Dictionary data are read locally in the browser. The original study rows stay on the storage runner. This matching step uses no language model. If the label is unclear or a transformation or missing code needs interpretation, prepare or clarify the data before fitting.

Conversion supports elapsed minutes, hours, days and weeks and selected mass or molar concentrations with case-sensitive unit symbols. It cannot infer calendar dates, convert months to fixed day counts or convert mass to molar concentrations. Resolve conflicting definitions, unsupported units or missing units on observed values at the source. The [browser evaluation](investigation-evaluation.md#participant-and-visit-units-in-chat) describes the controlled changes made to public data for testing.

### Check data quality in chat

> Check data quality across @me/visits.csv and @me/labs.csv.

Name two to four related files from one workspace with the [storage runner](#run-from-storage) enabled. The inspection shows match coverage and the first five field warnings. Expand **Available fields and missing values** for the full profile. Counts describe each source file before matching. This question runs an inspection without fitting a statistical model. If the files can be linked, describe the relationship to investigate in the same chat.

- **Keys.** Solvio checks for a unique ID in participant tables and a unique participant and time pair in visit tables. Numeric day offsets such as `0` and `0.0` denote the same visit. Resolve duplicate rows or define how to summarize replicate draws before retrying. Confirm that identifiers and time origins mean the same thing in all files.
- **Coding.** Inspect fields that combine multiple binary schemes, numbers with text or apparent variants of a group label. For example, a lab value such as `<5` may represent an assay limit. Decide how to handle it in the source data. Solvio cannot infer arbitrary missing codes or the meaning of every category.
- **Measurements.** The numeric screen flags observations more than three interquartile ranges below the first quartile or above the third. It requires 12 observed values and a positive interquartile range. Extreme values may be genuine. Skew, visit frequency and unusually large subgroups can all affect the screen.

> Using my data and dictionary, does time-varying albumin in g/dL predict bilirubin in mg/dL after adjusting for age and day? Use the latest lab within one week. Check data quality and compare alternative measurement windows.

Linked continuous-outcome analyses with a numeric visit clock automatically repeat the measurement screen on matched visits, after any reviewed conversions. This screen covers the outcome and numeric predictors other than visit time. It also flags negative mapped concentrations. One draw can contribute to multiple visits. When flags affect complete visits, the report compares the full linear random-intercept model with a refit omitting all flagged visits together. Check how many people remain and how far the estimate moves. The original analysis retains the flagged measurements.

**Laboratory timing and missing results** separates visits outside the shared population, visits before the first draw, draws too old for the requested window and matched draws with a missing exposure value. Missing results stay missing. For a seven-day lookback, the report compares same-day measurements and three- and fourteen-day windows. In general Solvio halves the requested lookback, rounding down, and doubles it, capped at 365 days. It skips duplicate windows. These exploratory comparisons retain the same adjustment set and linear time model. A different set of visits or participants can change the estimate. Select the primary window from the protocol, independently of these results.

The [public cohort check](investigation-evaluation.md#linked-mixed-models-and-missing-visits) demonstrates the difference between a change in magnitude and a reversal in direction. Neither the screen nor the sensitivity analysis determines which measurements are valid.

### Validate a study across files

> Validate my study across @me/participants.csv and @me/visits.csv using @me/schedule.csv

You can omit the protocol to start with automatic checks. Solvio reads two to four pinned CSV or TSV files in the same library folder. The check runs on the server without a model call or a container. It verifies the stored bytes and library permissions. The report in chat shows counts, headings and up to five example record numbers per finding, counted from 1 after the header. **Download study checks** saves JSON with the exact source versions, checksums, comparison counts, visit coverage and a report digest. Source records stay unchanged.

**Automatic checks.** Solvio looks for a participant identifier such as `participant_id` or `id` and a numeric or ISO date visit clock. Keep leading zeros consistent. The participant ID and visit together identify a record. Day 7 and day 7.0 represent the same visit. Resolve duplicate rows and conflicting observations before analysis. The checker compares same-named fields on matched records at the same level using exact text, so inspect formatting differences before changing data. Use a protocol to clarify ambiguous identifiers or visit fields. Files named participants, patients, subjects or roster are treated as rosters by default.

When the relevant headings are present, checks include start and end dates, birth and enrollment, enrollment and visits, death and visits, and lower and upper limits. Solvio orders observations by visit time before checking that `visit_date` does not move backward. A roster allows comparison of participant dates against visits in another file. An unavailable inferred comparison is reported separately. The check cannot establish that two measurements have equivalent definitions or units.

**Declare the study rules.** Use a separate CSV or TSV protocol for requirements across files. For example, suppose each participant should have a baseline and a day-seven assessment and the number of responders must never exceed the number assessed.

```csv
table,role,key,visit,expected,left,operator,right_table,right
participants.csv,roster,participant_id,,,,,,
visits.csv,visits,participant_id,day,0|7,responders,<=,,total
visits.csv,,,,,visit_date,>=,participants.csv,enrollment_date
```

- Use exact filenames including extensions in `table` and `right_table`. Use one row per comparison. Omit unused headings. The optional roles are `roster`, `participant` (one row per person) and `visits`. Only one roster is allowed.
- Use `expected` to specify up to 32 numeric offsets or YYYY-MM-DD dates separated by `|`. The denominator is the roster, or the people present in that visit file if no roster is given. Missing counts include participants with no visits at all when a roster exists. Review the indicated roster records for each time point. A duplicate can occupy a time point while still failing the uniqueness check. Solvio does not infer a schedule from irregular measurements. The default checks exact times for everyone. You can declare follow-up limits and a visit window below.
- Ordered comparisons (`<`, `<=`, `>`, `>=`) require two numbers or two ISO dates. Equality (`=`) and inequality (`!=`) compare exact text. Leave `right_table` blank to compare fields on one row. Put the repeated file on the left when comparing with participant records. Two repeated files must use the same visit heading and clock. A missing or ambiguous match blocks a declared comparison. Use a [study dictionary](#validate-against-a-study-dictionary) for single-field limits and coding.
- Use plain UTF-8 tables up to 16 MiB and 500,000 data cells combined, at most 100 columns and 100,000 rows per file. The optional protocol accepts up to 48 records and 1 MiB.

#### Did anyone miss a visit before follow-up ended?

> Were any visits missed in @me/participants.csv and @me/visits.csv? Expect visits on days 0, 7 and 14 within 1 day from first_day through final_day.

With one participant roster and one repeated visit file, give the schedule directly in chat. You can also start with the question alone. While that check is still in view, reply “Days 0, 7 and 14 within 1 day from first_day through final_day” to check the same file versions. The report identifies the visit clock, the roster and the rules used. Download the study checks to retain the version identifiers, schedule and results together. A one-time check leaves the library unchanged.

Use up to 32 distinct days, weeks, months or ISO dates. The time unit must match a recognizable heading such as `visit_day`, `week`, `month` or `visit_date`. For calendar visits say “Expect visits on 2024-02-29 and 2024-03-07 within 1 day.” After “from” or “through” use a roster heading with letters, digits or underscores. Omit either bound when it does not apply. Solvio checks the declared times as given. Verify the time origin and units of any follow-up columns.

To include additional checks, use a protocol file instead. For example, the following request and file express the same day-based schedule.

> Were any scheduled visits missed in @me/participants.csv and @me/visits.csv using @me/schedule.csv?

```csv
table,expected,window,eligible_from,eligible_through
visits.csv,0|7|14,1,first_day,final_day
```

The day-seven denominator includes people whose follow-up covers day 7. An observation on day 6 or 8 counts if that person was also under follow-up on the recorded day. A person who left on day 4 owes no day-seven visit. An observation after departure is flagged for review. The chat report separates missing visits, time points outside follow-up, visits away from the target within the window and windows with multiple observations.

- Use either or both roster fields. Omit a heading to leave that side open for everyone. When supplied, each bound must be present and use the same clock as the visit. Invalid or reversed bounds and duplicate roster keys leave eligibility unresolved, block validation and appear separately from missed visits.
- `window` is the maximum distance on either side of the scheduled time, in the visit clock’s units or whole days for ISO dates. The default is zero. Windows cannot touch or overlap. Multiple observations in a window block validation. Extra unscheduled observations within follow-up do not fill a missing slot elsewhere.
- Use protocol-defined limits. Deriving an exit from the last observation could hide missing follow-up. The checks leave the analysis inputs and actual visit times intact. They do not reschedule observations, fill missing measurements, adjust for dropout or relax the background worker’s requirement for matching participant sets.

For a monitored study, ask “Which scheduled visits were missed across study releases?” The history includes failed checks as well as completed refits. Compare counts using each attempt’s protocol and denominator. Download the history for the aggregate audit or open a release to find the roster record numbers.

### Analyze new versions automatically

After a saved linked investigation, select its result or ask in the same chat immediately after it completes.

> Rerun the analysis with the latest data using @me/schedule.csv

> Automatically analyze new versions using @me/schedule.csv

> Rerun the analysis with the latest data. Expect visits on days 0, 7 and 14 within 1 day through final_day.

These requests use the same model, predictor order and saved mapping on the original files and on the latest versions of those same library entries. The protocol is optional. When supplied, its version stays fixed for that watch. Upload a complete replacement using **New version**. Each version replaces the entire input for the calculation. Solvio does not append rows or substitute a newly created file that happens to share a name.

Automatic updates check after a watched file upload and once a minute while the chat is visible and idle. Select **Check now** to retry. The watch ends when you stop it, leave the thread or reload the page. Use **Stop automatic analysis** or say “Stop automatic analysis.” No server process monitors the study when the chat is closed.

Failed checks pause the refit. Automatic updates also wait if the participant sets differ. This protects against a partial update when a cohort grows. For an intentional subset, review the coverage and explicitly request a one-time rerun. Equal participant sets cannot establish that two uploads belong to the same release. If several files must change together, upload them all before requesting a one-time rerun.

The comparison needs an enabled storage runner and write access. It checks the analysis environment and group coding, rechecks version IDs before saving and reports the two estimates, intervals and sample sizes. It uses the selected investigation as the fixed baseline for the watch. Changes in case mix can affect the estimates. The report does not test whether the difference between estimates is itself statistically significant. Time-updated Cox models and files outside the validation limits are excluded. See the [public cohort check](investigation-evaluation.md#study-validation-and-staggered-uploads).

### Monitor complete study releases

To keep a saved linked investigation up to date after closing the browser, select **Draft a background study request** beside the analysis or ask directly in that chat.

> Monitor study releases in the background

> Monitor study releases using @me/schedule.csv, alert me on a change of at least 0.5

> Monitor study releases with visits at months 0, 24, 48 and 72 within 1 month through final_month

The third request locks a schedule from chat to the original roster, visit table and headings. It requires a saved model with one visit table and one roster using the same participant key, without column remapping. A change to those headings stops the release before fitting. A failed release and a corrected release remain separate in the history, alongside the declared schedule. To change the schedule, stop monitoring and start a new watch. [See the checked public-data example](investigation-evaluation.md#follow-up-limits-and-visits-in-a-monitored-study).

The second request pins the protocol and adds an absolute change threshold. Choose a threshold in the units of the **first predictor’s estimate** that matters for this study. For odds ratios and hazard ratios this is an absolute difference on the ratio scale. The example threshold is illustrative.

1. Expand **Background study** above the composer. Check the original filenames and versions. Each chat can monitor one saved analysis.
2. Give the release a unique label, for example `wave-03`. Select **Add release files**. Supply full replacements with the original filenames, together or in stages. Project editors can also enter the same label under **Versions and details** before choosing **New version** in the library. Labels are case sensitive and visible to people with access to the files. Keep them free of identifiers.
3. By default Solvio waits for a new version of every input with that label, uploaded after monitoring started. Use **Continue release** to add the remaining files. If some original inputs still apply, you can explicitly reuse them as described below. Ordinary unlabelled uploads are ignored. Each file can carry a given label only once. Submit a correction under a fresh label.
4. Return to the original conversation to see the validated result, figure, research report and downloadable checks. Use **Stop background investigation** or say “Stop background monitoring” to end the watch. This prevents new results from being published, including an in-flight fit. Saved results remain in chat.

**Resume an interrupted upload.** Return to the monitored chat and ask “Which files are missing from release wave-03?” or “Show my incomplete study releases.” Solvio refreshes the list from storage metadata without downloading rows or calling a model. Each partial release shows the filenames and versions already received and the filenames still needed. Complete sets stay visible in the queue until the worker records the outcome.

Say “Resume study release wave-03” and use **Add release files** for just the missing files. “Continue the study release” selects the only resumable set or asks you to choose if there are several. The 16 MiB limit includes files sent earlier. If part of a release predates monitoring, use a fresh label for the entire set. Resume works at file boundaries. Restart an interrupted individual file from the beginning.

**Reuse unchanged files.** Suppose you have updated outcomes and the original baseline measurements still apply to exactly the same participants. Upload the outcomes with a new release label. Then ask “Reuse the original files for study release wave-03” or choose **Review original versions for unchanged files**. This opens a review in chat. Check the new files, the precise original versions proposed for all remaining inputs and any newer versions that will be excluded. If only some missing files are unchanged, upload the others first. Verify the time points, measurement units and participant definitions yourself.

Select **Reuse originals and validate** to complete this release for this chat. The worker rechecks access, the exact versions, the combined size limit and study rules. If another editor has changed the proposed set, refresh and review again. Later uploads cannot replace the selected inputs in this analysis, including on retries. A correction needs a fresh label. The library keeps its existing versions without duplicating data or relabelling shared files. A different chat monitoring the same project still needs its own complete set or explicit decision.

The release history records the choice, time and file fingerprints. The R replay checks that the recorded reused inputs match the original pins. The private archive contains a copy for each step that uses a file. Reuse is inappropriate when the original file would omit new participants, use an outdated definition or substitute a baseline measure for an intended follow-up.

The worker checks all input versions, study rules and matching participant sets before any refit. It fits the original and new data with the same model, mapping and environment. Changes in group coding block comparison. The baseline stays fixed. The [file limits and schedule assumptions](#validate-a-study-across-files) apply. Time-updated Cox models are excluded.

**Notifications.** Check the bell in the originating workspace. Select a notification to return to that result in chat. The study label and chat title identify the work. Short hints distinguish failed data checks from service interruptions and explain which changes triggered a notification. Where timing checks succeeded, the inbox also indicates whether the same rules would apply at scheduled times. The hint uses fixed descriptions and omits measurements, participant identifiers, thresholds and detailed validation notes. Choose non-sensitive release labels and chat titles.

Failed checks, a possible measurement scale change, a reversal in the primary estimate, a change in whether its 95% interval includes the null, or meeting the chosen threshold trigger an alert. Other successful results are saved quietly. A change alert is a cue for review. It does not establish a difference between estimates, a clinical effect or independent replication. No email or model call is involved.

Ask **“What triggered the release alert?”** in the monitored chat. **Release checks and alert reasons** lists each attempt with the input versions and a link to its result. Each result records which conditions fired. A reversal means that the estimate moved from one side of the null to the other. The null is one for odds and hazard ratios and zero for coefficients. An interval ending exactly at the null includes it. The optional absolute shift threshold applies to the reported estimate and includes equality. A result without saved reasons keeps its alert status.

**Why did the estimate change?** For two participant-level tables with one record per person, Solvio checks the exact IDs with complete model fields in each version. It counts who entered and left the analysis, separates missing model fields from absent records, and counts changed model values among the people present in both fits. IDs stay out of the comparison and downloads. The method requires stable identifiers across releases.

With at least 12 shared complete cases and a change in membership, Solvio compares both estimates again on those same people. It uses the verified full fit if it already covers exactly that set. Otherwise it filters the pinned inputs in memory and runs the same model on the subset. A new fit must reproduce the requested denominator, coding, contrast and execution environment. If verification fails, the full comparison stands and the explanation stays unresolved. The check covers linear, logistic and Cox investigations without a site analysis or repeated visits. No extra persistent dataset is created.

The comparison plot, source digests and estimates are available in chat and in the HTML report. Download the comparison as SVG or JSON. Differences describe the observed releases. A shift on shared cases can reflect measurement changes, coding, missingness or other updates. These checks cannot prove a cause or test the difference between correlated estimates.

**Did the measurement scale change?** Ask “Could a change in units explain the shift across study releases?” Solvio checks numeric predictors and continuous linear outcomes on at least 12 shared complete cases with at least five distinct values on each side. It looks for a single multiplier and offset that explain every paired value to within one billionth of the updated range. Category codes, event indicators and follow-up times are excluded. Rounding or changes confined to some records can escape detection.

A match triggers **Check measurement scale** even below the alert threshold. Review the source units, coding and collection times. A uniform pattern can also reflect a real change. The original files and raw results stay intact.

When the patterns account for every changed model field, Solvio checks whether the updated estimate and both 95% interval limits agree with the original on the same people. It converts the linear slope by multiplying by the predictor scale factor and dividing by the outcome scale factor. For odds and hazard ratios, it applies the predictor factor on the log scale. The report shows the converted result only if all three checks agree. Changes in who entered the analysis still require separate review. The R replay checks reported transformations against the paired rows and repeats the estimate check.

**How much does missing data matter?** Ask “How did missing measurements affect the estimates across study releases?” in the conversation. When people with linked records enter or leave the fit because model fields became available or went missing, Solvio counts those changes by field. One person can have several missing fields. The counts overlap.

For eligible paired releases with at least 12 shared complete cases, compare three estimates of change in the first model term.

| Rows in the figure | Who contributes |
| --- | --- |
| Original and Release | Everyone eligible in each version. Both the participant list and completeness can change. |
| Roster | People linked across the input files in both versions. Each fit uses the people complete in its own version. |
| Shared | Only people with complete model data in both versions. Measurements can still change. |

The difference between the roster shift and shared shift describes sensitivity to changes in who has complete data while holding file coverage fixed. No values are imputed. The comparison cannot determine why data went missing or estimate the bias. Solvio reuses identical fits, runs up to two additional roster fits and keeps a verified shared comparison if the roster fits fail. The extra rows appear only when changes in completeness affect membership and the additional fits pass verification.

**Compare several releases.** Ask “How did our estimates change across study releases?” or open **Study release history** in the conversation, even after stopping monitoring. The comparison uses saved results. Opening it does not contact a model, run another analysis or download source files.

The figure shows the original refit and each verified update in execution order, with sample sizes and 95% intervals. When no scale change is flagged in a panel, Solvio identifies the largest shift from that reference, changes in direction and changes in whether intervals cover the null. A flagged panel highlights the releases that need measurement review before ranking shifts. Different monitoring sessions, runner environments and original refits get separate panels. Releases may overlap. These are descriptive comparisons, and execution order may differ from visit or calendar order.

Use the attempt list to open individual results or inspect a failed check. Failed attempts remain in the list after recovery. Results without a paired reference stay out of the figure. Download the **history report** for a portable HTML summary with the plots, **history SVG** for the figure or **history JSON** for estimates, file versions, input digests, model settings and validation references. Treat these exports as study information. They can include filenames, field names and group labels.

**Did differences in visit timing matter?** Ask “Could visit timing explain the shift across study releases?” The comparison opens in the same conversation. For a repeated outcome with numeric elapsed time as the first predictor, Solvio can check whether the slope changed because measurements took place earlier or later than scheduled.

The check requires one roster, one visit table, direct headings and a declared schedule with a nonzero window. Solvio rechecks both releases against the same rules. Every record must have one unambiguous scheduled time and every due visit must be present. If these checks pass, Solvio temporarily substitutes the target times, keeping each release’s own observations, outcomes and other predictors fixed. It reuses an estimate when all its times were already on target. Otherwise the same runner refits the marginal model and verifies the sample size, cluster counts, coding and execution environment. Original files and alerts continue to use recorded times.

Ask **“Would the alert still trigger at scheduled visit times?”** Solvio applies the original rules to the two scheduled-time estimates. The explanation distinguishes an unchanged decision, a different reason for the same decision and an alert unique to one set of times. Only recorded times determine the notification. If the timing comparison is unavailable, Solvio leaves the question open.

Read the two shifts together. A smaller shift at target times suggests sensitivity to when visits occurred. The difference between the two shifts cannot establish causation, exclude dropout bias or tell you whether to change the primary analysis. With incomplete schedules, extra observations or a failed sensitivity fit, the timing question stays unresolved. Use the plotted estimates and 95% intervals in the chat or download the history report.

**Verify the estimates outside Solvio.** Ask “Give me R code to reproduce our study release results” in the same conversation. You can also expand **Reproduce estimates in R** under a history figure. This opens the export options in chat. It does not start a job or contact a model.

1. Choose **Download R replay without data**. The ZIP includes the R script, model settings, input identifiers, checksums and expected summary results. It contains no input tables. Extract the ZIP and place byte-for-byte copies of the original and updated files at the paths in `README.txt`. The files beginning with `0-` are the baseline.
2. Alternatively, if study rules allow it, **Download private ZIP with study data** includes the full source tables, including identifiers and unused columns. Each version requires current download permission. A missing version, a checksum mismatch or more than 64 MiB of inputs stops this export. Store the unencrypted archive and extracted files securely.
3. With R and the `digest` and `jsonlite` packages available, run `Rscript --vanilla verify.R` from the extracted folder. Cox models also require `survival`. Repeated measures require `sandwich`. Check for the final verification message and R session details. A failed check stops the script. Review the reported mismatch before using an estimate.

For participant-level analyses, replay covers two CSV or TSV files with one record per participant and direct column names. R joins exact text identifiers, applies the saved binary coding and uses complete cases. It checks sample sizes, first-predictor estimates, 95% intervals and shifts for linear, logistic and Cox models. R also verifies recorded shared and roster fits, field-level gaps and the change in estimates between these restrictions when available. It uses classical t intervals for linear regression and Wald intervals on the log scale for ratios, with Breslow ties for Cox models. Numerical tolerance is `1e-8 + 1e-6 × |recorded value|`. The script checks numerical reproducibility.

For **repeated measurements**, the chat result and history distinguish visits used from participants contributing those visits. With one roster and one visit table, R checks the table roles, exact identifiers, unique participant and visit pairs, linked and complete visit counts, number of participants, single-visit participants and largest cluster. It refits the marginal linear model using the recorded values, with participant-clustered HC1 covariance and a t interval using the number of contributing participants minus one degree of freedom. The script checks the first coefficient, its interval and the change since baseline. When a timing comparison is available, R maps each recorded offset to the declared window and checks the count of off-target visits, both refits, their intervals, the scheduled-time shift and its difference from the recorded-time shift. Histories without saved cluster counts cannot support this check.

For releases with saved alert reasons, R reapplies the direction, interval and optional threshold rules to the independently fitted estimates. It checks the recorded scale flag against the paired measurement audit and evaluates scheduled-time rules when those estimates exist. Replay stops if a decision differs, even within the tolerance for a numerical estimate. Check unrounded results near a boundary.

Replay excludes protocol validation, mixed-effects fits, site analyses, mapped columns and multiple visit tables. The check cannot establish whether the statistical interpretation is sound.

**Recover a failed release.** If storage or the runner is still unavailable after three automatic retries, restore the service, expand **Background study** and choose **Retry release** beside the label. You can also type “Retry study release followup-01” using your own release label. Solvio keeps the failed attempt in chat and rechecks the original versions and protocol, even if you have since uploaded newer files. Each failed attempt can be requeued once while the same watch is active. A failed study check or invalid model requires corrected inputs under a new label.

**Operations.** Run `uv run manage.py migrate` after updating Solvio, then restart the app and worker. Keep the library runner and Solvio worker running with the same file storage and runner access. The inline worker runs with the local app. With a separate process use `uv run manage.py worker`. The service retries temporary runner or storage failures three times and reclaims abandoned work after ten minutes without a verified stage. Access and the worker lease are checked again between fits. A retry can repeat computation. Publication is atomic with recording the completed label. The worker rechecks the author’s account, project, file permissions and runner authorization. Removing access or deleting a source can end monitoring. Personal runs require the local runner. Shared projects require an authorized lab runner. The [restricted PostgreSQL profile](postgres.md) does not permit background library refits.

### Prepare a separate copy

> Clean @me/visits.csv

Solvio checks the pinned file in storage and proposes changes in chat. Review the affected counts against the study codebook. **Save cleaned copy** applies only the checked changes. Use the new file's `@` reference for another question. You can also ask about a specific version, for example “Propose corrections for @me/visits.csv#v2”.

| Proposal | What to check before saving |
| --- | --- |
| Standardize missing values | In numeric fields, NA, N/A, NaN, null and a single dot can become empty cells. This is the only preselected change. Uncheck it if a token has another meaning. |
| Normalize two-state values | Confirm that yes and true mean 1 and no and false mean 0. Both levels must occur and other observed codes block the proposal. |
| Treat a possible missing code as blank | Confirm each of −999, −9999 or −99999 separately. Solvio requires at least 12 other numeric entries and no other negative numbers. A code can be a valid measurement. |
| Remove redundant rows | Confirm that identical records represent accidental repeats. Solvio keeps the first occurrence only when it recognizes a participant ID and at most one visit key. Conflicting rows on a recognized key block removal for that file. |

Solvio leaves unrecognized text, other extreme values and absent lab measurements alone. Counts refer to the original rows and may overlap. Check conflicting observations at the source. Preparation does not estimate missing values or decide which discrepant observation is correct.

**Compare the scientific finding.** After a saved investigation run from storage, ask a follow-up in the same chat.

> Clean the data and compare results.

Review the inputs, select corrections for one file and choose **Save copy and compare results**. Solvio refits the original versions and substitutes the new copy in a second fit with the same model, predictors, mappings and visit window. It checks the analysis environment and group coding before comparing the first predictor. The report shows complete rows, estimates, 95% intervals, direction and whether each interval includes the null (1 for hazard and odds ratios, 0 for coefficients). Repeated measurements also show the linear random-intercept estimate when available. A change in the rows retained can contribute to a shift in the estimate. This sensitivity check cannot establish which analysis is correct or whether the difference itself is statistically significant. See the [controlled comparisons](investigation-evaluation.md#reviewed-preparation-and-refitting).

**Storage and limits.** The original stays intact. A separate file starts at version 1 in the same personal library or shared project. Its name includes the source version and a prefix of the output checksum. The editable description records the original filename, version, SHA-256 and changes by one-based column number. The original and prepared files remain subject to library permissions and deletion. Preparation requires write access, available quota and a plain UTF-8 CSV or TSV up to 16 MiB, 100 columns, 100,000 data rows and two million data cells. Select up to 12 changes per copy. The comparison requires the original versions in the same workspace and an enabled storage runner. Time-updated Cox comparisons are excluded. If refitting fails, the copy remains available and you can retry the comparison.

### Validate against a study dictionary

> Clean @me/intake.csv using @me/dictionary.csv

Use **Check @me/intake.csv against @me/dictionary.csv** to see the same review. Nothing is written during review. Both files must be in the same personal folder or project. A dictionary can be a UTF-8 CSV or TSV up to 1 MiB with up to 500 rows and up to 100 fields for the selected table.

Suppose a study records a score from 0 through 100, uses two missing codes and requires an arm assignment. The following dictionary defines those rules.

```csv
variable,type,missing,coding,min,max,required
score,numeric,-77|NR,,0,100,no
arm,binary,,A=control|B=intervention,,,yes
```

- Use the exact data heading in `variable`, `field` or `column`. An optional `table` column selects a filename or its stem. Blank table entries apply to all inputs. Every applicable variable must exist. Other data fields pass through unchanged.
- Use `numeric`, `integer`, `binary`, `categorical` or `text`. Numeric bounds are inclusive. A binary field without a code list accepts 0 and 1. Use `coding` to constrain categories. Exact labels become codes, so `control` becomes `A` and `A` stays unchanged. Ambiguous mappings stop review.
- Empty cells, whitespace-only cells and exact `missing` tokens count as missing. Solvio proposes replacing whitespace-only values with empty cells. A required field must have an observed value. The example proposes blanking `-77` and `NR` only in the score field. Check the spelling and case of every label and token. Solvio leaves unlisted measurements alone and skips its general cleaning suggestions when a dictionary is supplied.
- Expand **Field rules and missing values** to inspect the checks. Unknown codes, invalid numbers, missing required values and out-of-range observations block saving. Resolve these at the source. Solvio does not clip measurements or infer units. The unit and descriptive metadata provide context. The preparation rules do not perform unit conversions, evaluate formulas or check consistency between fields.

Select **Save cleaned copy** to apply the reviewed changes. Solvio checks the output against the study rules again before saving. A saved investigation also accepts “Clean the data using @me/protocol.csv and compare results.” For several inputs use the dictionary's `table` column and review one input at a time. Each input has its own validation result.

### Reuse a recipe and verify changes

> Reuse that recipe on @me/followup.csv

Each prepared library version carries the approved steps and any applicable dictionary rules. Choose **Reuse recipe** to insert the pinned reference in chat, or ask “Apply recipe from @me/intake-clean-v1-0123456789.csv#v1 to @me/followup.csv” using the actual prepared filename. Later uploads and edits to the file description leave this recipe intact.

Check that the same units, meanings and study rules apply to the new table. Replay requires the same headings, allows reordered columns and uses the captured rules even if a newer dictionary exists. Solvio recalculates the affected counts on the new input. The steps run as a set after review. Dictionary steps can match zero rows. A general correction such as deduplication must still meet the original eligibility checks. A recipe with no changes creates no file.

Choose **View preparation audit** on the result, or ask “Show the audit trail for” followed by the prepared file's `@` reference. **Download audit JSON** includes version identifiers, SHA-256 checksums, the preparation engine version, operator ID, time, captured rules, validation counts and the ordered changes. Each step lists matched and changed counts and the original one-based data record numbers, excluding the header. Deduplication happens first, so a removed record can match another rule without being counted twice as changed. Treat the audit as study data because it contains field metadata, coding and row positions.

**Replay and verify** reads the exact original version, reconstructs the prepared copy in temporary storage and checks the recorded changes, validation results and output checksum against the stored bytes. This check requires access to both files and the compatible preparation engine. It creates no additional version and cannot establish whether a study rule is scientifically appropriate. Deleting the prepared version removes its recipe and audit. A prepared version without a stored audit cannot be checked this way.

### Investigate time-varying exposure

Use the same [linked files](#link-participants-and-visits) and name the exposure first. If a lab is drawn before an outcome visit, specify how long it remains relevant. Choose that window from the measurement protocol and research question.

> Using @me/labs.csv, @me/people.csv and @me/visits.csv, does time-varying albumin predict bilirubin after adjusting for age and day? Use the latest lab within 7 days. Fit a mixed-effects model. Check whether missing visits change the conclusion.

> Using @me/visits.csv and @me/labs.csv, fit a mixed-effects model to test whether albumin predicts bilirubin adjusting for day. Use the latest lab within 7 days.

**Check the timing.** The outcome table sets the visit times. A lookback requires two repeated tables with the same numeric day column and participant identifier. Use a window of 1 to 365 days. Solvio takes the latest record for that person on or before the outcome day, including both boundaries. All fields from the exposure table come from that record. A missing value stays missing even if an earlier record has a value. A lab can serve multiple visits. The report counts distinct records, earlier matches, maximum lag and unused records. It compares same-day results when possible. Same-day measurements alone cannot establish which came first.

**Read the estimates.** For continuous outcomes with elapsed days, weeks, months or years, the report compares the marginal estimate with a linear mixed model. The latter includes elapsed time even if omitted from the question, the named adjustments and a random intercept per participant. It uses restricted maximum likelihood and model-based Wald intervals. Check the interval, residual SD and intraclass correlation. A zero variance estimate is flagged. A second fit separates each person's average exposure from deviations around that average when at least five people change exposure and both coefficients can be estimated. A difference between people need not predict a change within one person. A constant exposure, redundant adjustment or sparse subset may prevent a fit.

**Read the missing-visit checks.** Solvio repeats the fit among people whose recorded outcome visits all matched and had complete model fields. It separately shifts missing outcomes with known predictors one residual SD below and above model predictions, using participant effects where available. These are point-estimate stress tests. They do not propagate imputation uncertainty. Chat shows estimate changes, sign reversals, changes in whether the intact-history interval includes zero, and checks with insufficient data. An unchanged sign can still accompany a large change in size.

Keep rows for expected visits with blank outcomes if the protocol defines those visits. A long gap alone cannot establish that a visit was missed. The analysis cannot reconstruct absent rows, establish that dropout is unrelated to outcomes, or correct time-varying confounding. [Inspect the R comparisons](investigation-evaluation.md#linked-mixed-models-and-missing-visits).

### Select a trajectory in chat

> Using @me/labs.csv and @me/people.csv, how does bilirubin change over time adjusting for age? Compare random slopes and nonlinear trajectories. Use multiple imputation for missing outcomes. Include a report.

A question about a continuous outcome measured repeatedly on an elapsed time scale starts this comparison automatically. The illustrated report uses the same saved file versions as the chat. Hover over points for model estimates and pointwise 95% intervals. **Show all estimates** expands the other comparisons. The downloaded figure and HTML report include them even when collapsed.

- **Model choice.** Solvio compares linear and quadratic time trends with a random intercept, then considers correlated participant intercepts and time slopes. Quadratic time needs at least four distinct times. Random slopes require at least 12 people with three or more complete visits. Unstable fits are omitted. The runner compares maximum-likelihood AIC on identical rows, favors fewer parameters within two points of the minimum and refits by restricted maximum likelihood. If that refit fails, it tries the remaining candidates. This is exploratory selection. Intervals omit model selection uncertainty.
- **Interpretation.** The curve represents the population mean at average adjustment values over the observed time range. It can span poorly observed periods. For a trend question, the reported rate averages the change over that range. A curved trajectory can change direction within it. For an exposure question, the coefficient estimates the association at a fixed time and adjustment values. The slope SD describes variation between participants. Individual predictions stay out of the report. The separate linear comparison retains the within-person, between-person and dropout checks.
- **Missing outcomes.** When predictors are available and a linked visit lacks its outcome, Solvio draws 20 sets of outcomes under the selected Gaussian model with seed 312. Each draw varies residual variance, fixed effects, shared participant effects and visit noise. The runner refits generalized least squares on every completion and pools the primary coefficient and variance with Rubin’s rules. It holds estimated random-effect to residual covariance ratios fixed. The resulting intervals are approximate. Compare them with the observed-data fit and the shifted-outcome scenarios. This assumes missingness is explained by the model and does not fill missing exposures, covariates or entirely absent visits.

### Update a survival exposure over time

> Using @me/labs.csv, @me/people.csv and @me/outcomes.csv, does time-varying bilirubin predict time to death after adjusting for age?

Use one repeated numeric exposure table with a participant ID and elapsed time, plus participant records containing fixed adjustments, a positive duration and one binary event indicator. Use a common time origin and matching units such as `day` and `follow_up_days`. Set the event to 1 for the event of interest and 0 for right censoring. Check that other endpoints are handled appropriately before analysis. If timing is ambiguous, choose baseline or time-varying exposure in the conversation.

The time-dependent Cox model uses participants with complete baseline records and measurements at time zero. Each new observed exposure applies after its measurement. An event at the same time uses the preceding value. Updates at or beyond the participant’s event or censoring time are ignored. A missing update retains the last observed value. Check whether that assumption and the time between measurements are defensible.

Compare the time-updated and baseline hazard ratios on the same people. The report gives participant, update and interval counts. The coefficient table and further sensitivity checks refer to baseline. Use a new question with file references to change this time-updated specification. The model assumes proportional hazards with a changing exposure and a constant coefficient. It does not handle recurrent events, delayed entry, time-varying confounding or imputation of event times. [Read the R and browser comparisons](investigation-evaluation.md#trajectory-selection-and-time-updated-survival).

### Investigate an association

Use one or two stored CSV, TSV, Parquet or XLSX files and the [personal Podman runner](#run-from-storage). Ask a question in chat using the actual column names.

> Investigate whether score is associated with dose adjusting for age and check subgroup differences by arm in @me/visits.csv. Include a report.

> Investigate whether ozone is associated with temp adjusting for wind in @me/ozone.csv and @me/weather.xlsx.

For an explicit join in this workflow, choose **Run from storage**. A single-file investigation starts with inspection automatically. Solvio checks the worksheet, column types and any shared identifier before computation. In an explicit “investigate whether Y is associated with X” request, Y is the outcome and X is the exposure. For a binary outcome, survival time or repeated visits, see [automatic model selection](#choose-the-model-in-chat). If the adjustment set is unspecified, Solvio can suggest candidates using field names and types. Review the choices in chat. Confirm that measurements precede exposure and fit the study design. A column name alone cannot identify a confounder. The runner uses fixed statistical calculations without a model call.

The investigation returns one result in the conversation. For independent observations with a continuous outcome, read these sections together.

| Question | Check in the report |
| --- | --- |
| Did changing the study population change the estimate? | Compare the crude slope on every observed outcome–exposure pair with the crude slope on complete records. Both use the matched population for a two-file analysis. |
| How much does adjustment matter? | Compare the complete-record crude and adjusted slopes. Then remove each adjustment variable in turn, holding records fixed. A change alone cannot establish confounding. Including mediators or colliders may introduce bias. |
| Could missing values change the conclusion? | Review missing counts by field. For missing numeric adjustments, refit with lower and upper quartiles among eligible records. Separately, for missing outcomes with all predictors observed, refit at model predictions minus and plus one residual standard deviation. Exposure and categorical gaps remain excluded. These are hypothetical point estimates without imputation uncertainty. |
| Could one record explain the result? | Compare the main fit with a refit omitting the observation with the largest Cook’s distance. Investigate influential measurements before considering exclusions. The primary result keeps that observation. |
| Does the association differ by subgroup? | When requested, compare the two slopes and the 95% interval for their difference from one model containing both main effects and an exposure-by-group interaction. Other adjustment slopes are shared. Inspect the interaction directly. Separate differences in statistical significance cannot establish a subgroup difference. |

**Linear model safeguards.** Use independent observations, a numeric outcome with at least three distinct complete values, one exposure and up to four adjustment fields including any subgroup. Two-level predictors use the displayed reference and comparison labels. The model needs at least 12 complete records and accepts up to 100,000 rows after matching. The discovery limits above also apply. Study-specific sample-size requirements may be much higher. The runner withholds the interaction if a group has fewer than five complete records, the exposure is constant within a group or the interaction fit is unstable. An unidentifiable primary model stops the investigation. Intervals use ordinary least squares with classical t assumptions and no multiple-comparison correction. Review linearity, dependence, variance and possible unmeasured differences. These checks do not establish causation or resolve informative missingness.

**Keep the evidence together.** The chat shows the comparison plot and explanatory sections. Expand **Full model coefficients** to inspect all slopes. **Download research report** saves a standalone HTML copy with methods, estimates, sensitivity analyses, the plot, limitations and source fingerprints. The SVG includes only interval estimates. JSON includes the point-only scenarios as well. Follow-up questions can use the saved aggregate findings. The source records remain in the library.

### Choose the model in chat

Ask about the outcome, exposure and adjustment fields. Include “investigate” or “check model diagnostics” for a multi-step investigation. Solvio uses the question and the observed column types to select a model. Check the reported event, time unit, participant identifier and reference levels. The following examples assume your file has the named columns.

| Question in chat | Model and diagnostics |
| --- | --- |
| Is readmission associated with dose adjusting for age in @me/cohort.csv? | Logistic regression for a binary outcome. Compare the adjusted odds ratio with the crude odds ratio on the same rows. Check event counts, sparse outcomes and the in-sample Brier score against a constant event probability. |
| Does dose predict time to death after adjusting for age in @me/cohort.csv? | Use one numeric follow-up duration such as `follow_up_days` and a separate binary `death` indicator. If multiple durations exist, explicitly name the intended field as in the next question. |
| Investigate whether days is associated with dose adjusting for age using event indicator death in @me/cohort.csv. | Cox regression for positive follow-up durations with right censoring. Check events, censoring and the exposure’s proportional hazards diagnostic. |
| How does score change over week adjusting for age with repeated measurements per patient_id in @me/visits.csv? | Marginal linear regression for continuous measurements. Check how many participants contributed just one visit, the largest visit count and sensitivity to omitting one whole participant. |

Each result includes a **Model diagnostics** section, a comparison figure and the downloadable report. The same investigation can test an exposure-by-subgroup interaction. Add “and check subgroup differences by arm” when the file contains a two-level arm column. For odds and hazard ratios, the plot uses a log scale with a reference line at one. The interaction is a ratio of ratios. Interpret it alongside the two group estimates. Changes in these ratios after adjustment can occur even without confounding.

**Binary outcomes.** Use 1, yes or true for an event and 0, no or false otherwise. Recode other labels before analysis. The runner checks convergence and can withhold estimates for sparse outcomes or separation. As a sensitivity check it assigns missing outcomes with complete predictors first to non-events and then to events. These scenarios give point estimates only. The Brier score describes error on the same records used for fitting. It cannot establish performance in another population.

**Survival.** Use one row per participant. Record time from a common origin to the event or last follow-up. Use the same event coding as above. Solvio can recognize a duration such as `follow_up_days` with a binary `event` column. Name other indicators explicitly. Time and event status must both be observed. Tied events use Breslow’s approximation. The score test checks the exposure against log time. A small p-value flags a possible time-varying association. This check covers only the exposure. Review censoring assumptions and other predictors separately. Competing events and delayed entry require other methods. For a changing numeric predictor, use [linked time-updated survival](#update-a-survival-exposure-over-time).

**Repeated visits.** Use one row per measurement. Solvio can detect a repeated `patient_id`, `subject_id`, `participant_id` or `person_id` on a single table. Name the identifier if unclear. For two tables the matching key must still be unique on each side, so use a visit key distinct from the participant ID. The runner requires at least 12 participants with complete observations, including five with multiple observations. It uses row-weighted linear regression with participant-clustered CR1 standard errors and a t interval with one fewer degree of freedom than the participant count. This model combines within-person and between-person information. It estimates a population association and does not fit individual trajectories. Unequal follow-up and informative dropout can bias the result. Repeated binary outcomes and clustered survival models are unsupported here.

**Across all three designs.** Use one exposure and one to four adjustment fields, including any subgroup. The same 12 to 100,000 record limits apply. For logistic and Cox regression, intervals use the Wald approximation. The runner requires at least five events and more events than slopes, with the same check on non-events for logistic regression. These are computational safeguards. Review sample size and model assumptions independently. Low and high quartile refits test missing numeric adjustments. The influence check ranks records or participants by the absolute exposure component of the inverse-information-weighted score and refits after omitting the highest-ranked unit. It leaves the original fit intact.

### Check which findings hold up

Association investigations from storage automatically run a set of checks on the same complete records. The first section in chat, **How robust is the finding?**, shows the primary exposure estimate and its 95% interval. It flags direction changes, intervals that include the null, possible curvature, conflicting subgroup findings, sparse outcomes and unavailable checks. Ask “Which conclusions remain robust?” to return to the saved assessment. Each [revision](#refine-an-investigation-in-chat) recomputes the checks. If a saved result has no checks, run the investigation again.

**Read direction and magnitude separately.** For example, a positive slope can persist across models while the association is steeper at higher exposures. If the primary interval includes the null, Solvio keeps the direction unresolved even when another specification excludes it. The reference is zero for coefficients and one for odds and hazard ratios. Missing-data and influence scenarios give point estimates only. An interval crossing the reference in just one model does not establish that the models differ.

| Question | What Solvio checks |
| --- | --- |
| Does the association vary over the exposure range? | Add a quadratic exposure term. Estimate average change per unit from the first quartile to the median and from the median to the third quartile. Compute the contrast and its interval using the fitted covariance. Logistic and Cox results exponentiate these log-scale slopes and their difference. Both ranges use the entire fit. |
| Could linear adjustments hide a pattern? | In a separate model, keep the exposure linear and add squared terms together for numeric adjustment fields with at least five distinct complete values. Keep the other terms in the model. |
| Does the interval depend on the error model? | For independent linear fits, compare classical and [HC3](https://sandwich.r-forge.r-project.org/reference/vcovHC.html) intervals under unequal variance. For logistic and [Cox](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/coxph.html) fits, compare model-based and score sandwich intervals. These checks leave the point estimate unchanged and still assume independent records. |
| Could participants with more visits drive the result? | Give each participant equal total weight by weighting each complete observation by the inverse of that participant’s complete visit count. Compare with the row-weighted model using participant-clustered intervals for both. Neither approach rules out informative dropout. |

The exposure curvature check needs at least five distinct values, three ordered quartiles and at least five records strictly on each side of the median. It skips binary exposures. An unstable alternative is reported as unavailable. Sparse outcome and participant warnings are prompts for review. The checks follow fixed rules in the isolated Podman reader, require no model call and keep the requested fit primary. They do not choose a model by statistical significance. Intervals are exploratory, without multiplicity adjustment. Directional agreement applies to the tested specifications only. It cannot establish causality or out-of-sample performance.

The interval plot, estimates JSON and illustrated HTML report include the alternatives. The report describes what changed and which checks were unavailable. Retain the original input versions and runner image for reproduction.

### Test competing explanations

Use the [personal storage runner](#run-from-storage) or an [enabled lab project](lab-compute.md#enable-library-investigations). Ask a question using the names in your CSV, TSV, Parquet file or worksheet. For example, with a project file containing follow-up time, an event indicator, dose and age, ask

> Investigate whether days is associated with dose adjusting for age using event indicator death in @project2/cohort.csv.

The model determines which checks run automatically. **How robust is the finding?** summarizes the direction and uncertainty. **Competing explanations** gives the calculation, counts and limits behind the revised conclusion. The plot, HTML report and JSON export preserve the primary estimate alongside the additional results. Ask “Which conclusions hold up?” to revisit the assessment. Ask “Investigate competing explanations and revise the conclusion” to rerun a supported stored model using the pinned inputs. A time-updated exposure has its own [baseline comparison](#update-a-survival-exposure-over-time).

| Model | What the reader tests | What would change the interpretation |
| --- | --- | --- |
| Linear or logistic regression | Among numeric adjustments with at least five distinct values, select the one whose omission moves the exposure coefficient most on the fitted scale. Retain every adjustment and allow the selected slope to change at its median, with five observations on each side. | A reversal suggests sensitivity to adjustment shape. Data-dependent selection makes the interval exploratory. It cannot identify a causal confounder. |
| Cox regression | Split at the median observed event time. Censor the early fit there. Include events at the split in the early fit. Restart follow-up for the later fit among people still observed beyond the split. Require 12 rows and at least 10 events or twice the number of predictors, whichever event threshold is larger, in each fit. | Opposing hazard ratios call a single direction into question. Risk sets differ. Comparing the two intervals is not a formal test of proportional hazards. |
| Repeated measurements | Compare the marginal coefficient with an analysis of participant-centered measurements and an analysis of participant averages. The former excludes singletons and requires at least 12 participants with changing exposure. It uses clustered intervals. The latter gives each participant equal weight. Both omit invariant controls. | Opposite signs mean a cross-person association may obscure a different pattern within individuals. A fixed exposure cannot establish a within-person association. Neither fit eliminates informative dropout. |

The reader rechecks primary and follow-up exposure estimates and interval limits using separate calculations. Linear models use a pseudoinverse and, for repeated data, participant-level residual contributions. Likelihood models use a fresh score and information calculation at the fitted coefficients. Numerical disagreement stops the result. Unsupported refits are identified as unavailable. Estimates use the same study data and cannot establish independent replication.

### Compare institutions in chat

Use the [personal Podman storage runner](#run-from-storage). Include a site column in the table. Use consistent measurement units, outcome definitions, exposure coding and follow-up rules across institutions.

- Ask “Does dose predict score after adjusting for age in @me/cohort.csv? Compare across hospitals.”
- For a time-to-event table, ask “Does treatment predict time to relapse after adjusting for age in @me/followup.csv? Compare across sites.” Use one record per participant, a duration such as `follow_up_days` and a separate event field such as `relapse`.
- After a saved association investigation, ask “How consistent is this across institutions?” Solvio checks the pinned file versions and retains the exposure, adjustment set and outcome definition. A subsequent adjustment refits the site comparisons too.

A clear single-file request runs directly in chat. A two-file join still requires **Run from storage**. If multiple columns could identify sites, specify one with “Compare across sites using hospital_id”. Keep the grouping field separate from the outcome, predictors, participant ID and join key. Site labels stay in the runner. Site numbers follow first appearance before complete-case exclusions, in first-file order among matched rows for a join.

**Read the figure.** Switch between **Site estimates** and **Leave one site out**. Select a row or use **Inspect site** to see complete counts, estimates and 95% intervals for the site and its complement. The dashed line marks the null. The dotted line marks the overall estimate. Odds and hazard ratios use log axes. Download the current view as SVG, both views in the HTML research report or the structured fits in JSON. Standard errors for ratios are on the log scale.

**Ask why estimates differ.** Try “Why do the hospitals disagree?”, “Which site drives the result?” or “Could case mix or missing data explain the differences?” after a saved site comparison. The answer links back to that analysis and uses its saved aggregates without a model call or another file read. Ask “Why do hospitals disagree?” after an ordinary stored association model to run the additional checks on the pinned inputs. A saved comparison without these checks needs a refit with the [current reader image](system.md#build-with-rootless-podman).

Open **What differs across sites?** under the plot. Choose a field to compare missing counts among all matched rows and distributions among complete rows. For adjusted models, compare three estimates within each site.

1. The crude fit uses every row with the outcome, exposure and any required event or participant field.
2. The second crude fit uses just the rows available for adjustment. A shift here reflects a change of sample.
3. The adjusted fit keeps those same rows. A shift here reflects the model specification. For odds and hazard ratios, conditional and marginal estimates can differ even without confounding.

**How much do exclusions and adjustment explain?** shows how the range of estimates changes across these steps. Solvio uses the same sites with all three fits available and compares log ratios for binary and survival models. The range is sensitive to extremes and precision. A narrower range cannot establish the reason for disagreement.

The distribution check highlights separated interquartile ranges and differences of at least 10 percentage points in the share coded as an event or the comparison category. These are descriptive prompts to check coding, timing, population mix and measurement units. Distributions require at least 12 complete rows per site. Repeated measurements weight each visit equally, and observed follow-up includes censored durations. No unit conversion, imputation or exclusion of a flagged site happens automatically. The HTML report includes all tables regardless of the selected field.

**How to interpret the result.** Solvio fits the same linear, logistic, Cox or participant-clustered linear model to complete records overall, within each site and after omitting each site. The overall fit pools observations without a site adjustment. The primary exposure is compared, with categorical coding fixed before splitting. The largest shift uses the absolute coefficient change, on the log scale for ratios. Omission fits share data and are excluded from heterogeneity calculations.

Cochran’s Q weights each eligible site by its inverse variance around the weighted mean. With `k` eligible sites, the reference distribution is chi-square with `k − 1` degrees of freedom. I² is zero for Q at or below the degrees of freedom and otherwise equals `100 × (Q − k + 1) / Q`. Sparse sites can be systematically different from those retained. With few estimates, a low I² or large p-value gives little assurance of agreement. See the [Cochrane Handbook on heterogeneity](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-10#section-10-10-2).

**Limits.** Use 2–20 sites with complete observations at two or more, up to 100,000 rows, and a nonmissing site code on every matched row. Repeated measurements require globally unique participant IDs that stay in one site. Other designs assume independent records. Fits with fewer than 12 complete rows, too few events or participants, insufficient variation or instability are withheld and explained. Q and I² require two estimable sites. Intervals are exploratory and unadjusted for multiple comparisons. These checks measure the sensitivity of an association to site composition. Assessing prediction at an unseen hospital requires separate validation data.

### Refine an investigation in chat

Start with a library file and the personal Podman runner. For example, ask “Investigate whether score is associated with dose adjusting for age in @me/visits.csv.” Once the investigation appears, type a follow-up using the column names in your data. The composer shows the proposed change and file versions. Sending the message runs the change directly.

| Follow-up | What happens |
| --- | --- |
| “Adjust for smoking too and update the report.” | Keeps age and adds smoking. Solvio checks the column and its coding before refitting. |
| “Compare models with and without smoking.” | Fits the other specification, holding all other adjustment fields fixed. |
| “Replace age with BMI.” | Changes one adjustment while keeping the exposure and other adjustments. |
| “Check subgroup differences by arm.” | Includes arm as a main effect and tests an interaction separately for a two-level arm. “Remove the interaction” keeps the main effect. |
| “Drop smoking and compare with the previous model.” | Refits without smoking. “Run an unadjusted model” keeps only the exposure. |
| “Compare the two models.” | Returns to the saved comparison without starting another calculation. |

Each revision adds a linked result. The original stays in the conversation. Use **Previous investigation** to review it or **Ask about this summary** on an earlier result to branch from it. After reopening the conversation, you can continue from the latest investigation. A result saved without model settings requires a new initial investigation.

**Read the comparison.** Check the number of complete rows for each fit. For example, adding a partially observed field could reduce 96 records to 84. The report compares both models on the same 84 records so you can distinguish a change in adjustment from a change in which records were included. If fewer than 12 complete records overlap or either common fit fails its checks, Solvio withholds the shared estimates. The separate 95% intervals do not test the difference between models. Repeated exploration can produce chance findings.

**Reproduce the revision.** The calculation keeps the model family, outcome, exposure, event or participant field, worksheets, join key and original file versions fixed. This applies even after removing the last adjustment from one side of a join. Use a fresh question with file references to change the study design or input versions. Access to both original versions is required for a two-file refit. Computation uses the storage runner without sending records to a language model. The chat saves aggregate results and model settings. Download the updated SVG, estimates JSON or standalone HTML report with the settings and file fingerprints. Retain the source files for reproduction.

### Compare a stored model with published studies

After a stored investigation or refit, ask **“How does this finding compare with published studies?”** To use different public terms, try **“Compare this result with published studies on smoking and readmission.”** The first concept describes the exposure and the second describes the outcome. For a survival analysis Solvio proposes the event field instead of the duration. For an earlier result, open **Investigate this estimate in PubMed** under its figure and edit the terms there.

Review the two public terms before approving. Replace internal column names, abbreviations and sensitive labels. PubMed receives the approved search terms. The configured model receives the question, public evidence and an aggregate summary of the primary estimate, uncertainty, counts and diagnostic warnings for synthesis. Keep identifying details out of the question and optional study context. The comparison does not send the underlying table, file paths or other rows to the search service or model.

The chat request allows up to three PubMed searches. Both public terms stay fixed. If an abstract reports an interval on the other side of the null, Solvio looks for a design or analysis phrase in that paper to guide a follow-up. The investigation can stop early. Select a numbered source in **Published estimates to review** to inspect the passage.

Open **Check study designs and measurements** under **Published estimates to review** for source-linked questions about how to interpret the comparison. For instance, a published study may count repeated events while the saved model uses only the first event. A difference in average measurements between groups can coexist with similar rates of change. The cues come from wording in the title and abstract and can refer to background material. Inspect the linked passages. A cue cannot validate a claim.

A **Possible cohort overlap** notice means a publication reports a sample size matching the analyzed count. For repeated measures the comparison uses the number of participants. Check recruitment dates, sites, exposures and study identifiers before counting the paper as separate evidence. Different counts also cannot rule out partial overlap. For multi-institution research, ask for results by site before drawing conclusions about generalization.

The numerical screen looks for one explicit matching association and an adjacent 95% interval in an abstract sentence. It distinguishes linear coefficients, odds ratios and hazard ratios. Intervals that include the null leave direction unresolved. Different wording, a table-only result or an ambiguous comparison can leave a relevant study unmarked. Check the reference group, units, population, follow-up and adjustments. Opposite directions can reflect different definitions, and similar directions alone cannot establish replication.

Add **“Include an integrated report”** to the comparison request to open it on completion. You can also ask **“Prepare an integrated research report”** afterward or choose **Integrated research report** in that reply. The inline report combines the linked fit and figure, methods, findings, diagnostic cautions and source passages. It separates numerical leads from claims that passed citation checks. If no claim passes, the discussion states that the comparison remains unresolved. Review private labels, coding and summaries before sharing an export. HTML includes the figure. Markdown and replay JSON let you archive the narrative and reproduce it from the snapshot. Replay does not refit the model or refresh PubMed.

### Check the workflow against R

The [public-data chat evaluation](investigation-evaluation.md#public-data-from-first-question-to-pubmed-report) includes the actual questions, independent R calculations and limitations of the literature comparisons. For a binary outcome, try **“Does smoking increase the odds of low birth weight after accounting for maternal age?”** For a continuous outcome, try **“How much does ozone change with temperature after adjusting for wind speed?”** Use the matching file reference. Check the outcome and exposure on the plan before running it, especially when both variables use 0 and 1. For the literature step, check the measurement units, event definition and study population against the data dictionary. Column names alone cannot establish these details.

[Alternative model tests](../deploy/analysis/test_refinement.py) compare all four designs with independent R calculations of estimates, intervals and curvature contrasts. Separate tests compare changes between fitted predictions on the public R tables `datasets::airquality` and `datasets::trees`. On the 116 complete ozone, temperature and wind records, the fitted ozone change per unit of temperature was 1.63 from 71 to 79 and 2.62 from 79 to 85, holding wind fixed. Both slopes were positive. Their estimated difference was 0.99 (95% interval 0.46 to 1.53). This illustrates a calculation under independent-error assumptions. Temporal dependence and other explanations require separate review.

The [revision tests](../deploy/analysis/test_investigate.py) check shared-record estimates against separate least-squares fits and cover sparse overlap across two linked tables. The [chat journey](../benchmarks/chat_journey.py) adds an adjustment, checks a subgroup, reopens the chat, drops the adjustment and verifies the exported comparison.

[Reference comparisons for the three designs](../deploy/analysis/test_outcomes.py) use generated data and compare primary and interaction estimates and intervals with R. They check logistic regression and Brier error with `glm`, survival estimates and the log-time diagnostic with `coxph` and `cox.zph`, and participant-clustered uncertainty with a separate sandwich calculation from `lm` residuals. Three additional numerical checks use public tables from installed R packages. They compare adjusted odds ratios on `MASS::birthwt`, hazard ratios on `survival::lung` after coding status 2 as an event, and clustered linear coefficients on `nlme::Orthodont`. These checks validate particular calculations. They are not independent validation on external cohorts.

The optional browser test `test_library_public_airquality` in [chat_journey.py](../benchmarks/chat_journey.py) splits R’s public `datasets::airquality` data into a CSV containing ozone measurements and an Excel worksheet containing temperature and wind. It adds a common record ID and reverses the worksheet order. The chat question asks about ozone and temperature adjusted for wind without naming the ID, sheet or method. The test compares the number of complete records, intercept, slopes, 95% intervals and R² with `lm(Ozone ~ Temp + Wind)` on the original table. It also runs an investigation on the same two files, checks that the adjusted fit agrees and exercises missing-outcome and influence scenarios. The [independent reference test](../deploy/analysis/test_investigate.py) compares synthetic complete-case, omission, interaction and sensitivity fits against base R. These checks assess data handling and numerical agreement. They do not assess whether independent errors are appropriate for daily measurements.

### Run a calculation from the library

In a signed-in personal workspace with the corresponding loopback runner enabled, ask in the same conversation.

- **Built-in Python** — “Use Podman to regress cholesterol on age in @me/measure.csv.” Review the [program](chat-analysis.md#check-a-regression-in-a-container) and approve the run to save the verified figure to chat. Supported regression and exploration requests use the small-table limits above. The configured Podman or Docker runner receives selected numeric data. The browser checks the result before displaying it.
- **AnnData** — “Inspect @me/cells.h5ad in Podman.” Choose **Run AnnData inspection** to send the complete file to the [local Podman runner](anndata.md#inspect-in-data-chat). The limit is 32 MiB. Chat records dimensions, matrix storage, layer and annotation counts, missingness and runner provenance. Ask to check the header to skip container execution.

These runner paths check the referenced version and permissions again before dispatch. They are unavailable in shared lab workspaces. Labs can use [shared project pipelines](lab-compute.md) instead, including on remote workers. Solvio does not submit library files directly to a cluster scheduler such as Slurm. Saved questions, summaries and figures may contain research data. Review them before sharing, exporting or asking a model about a result. A chat link grants no access to library bytes.

## Versions and permissions

Open a file on the **Files** page to see its versions, or expand **Versions and details** beside the message box for checksums. Choose **Upload a new version** with a file of the same name. Uploading another file of the same name to the same folder stops with a conflict. Renaming keeps versions together and preserves the extension.

A new mention uses the current version. Saved inspections and runner figures identify their input version and SHA-256 fingerprint. For supported browser model calculations, choose **Reproduce analysis** to retrieve those inputs, then **Recalculate in browser** to check the output. After access ends or files are removed, Solvio cannot retrieve those bytes. If you have an authorized original copy, you can supply it for a fingerprint check. Replacing a file never rewrites saved charts.

[Lab roles](#who-can-change-a-file) and project restrictions apply. Lab activity records uploads, downloads, previews, copies, renames, moves, deletion and restoring by ID. A deleted file can’t be used in new questions or shared analyses until someone restores it. Deleting a file forever removes **all** versions and the project computations that used them. Deleting a project removes its files at once. Chat retention and deletion are separate. Neither removes library files. Removing a file does not recall earlier downloads or remove chart summaries already saved in conversations.

## Configure storage

Back up the database and existing storage before upgrading. Apply all pending migrations with `uv run manage.py migrate`, rebuild using `npm run build --prefix frontend`, and restart Solvio. The [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile) also needs its SQL policy update.

If files uploaded before an upgrade can’t be found by column name, an operator with database maintenance and object access can run `uv run manage.py index_library`. It verifies current objects in the configured store and fills missing column metadata. This optional backfill reads full objects and can incur transfer charges. The command skips previously indexed versions and can retry failures.

Files are kept in a folder on the server or in one private S3 bucket. The features are the same.

| | Folder on the server | S3 bucket |
| --- | --- | --- |
| Suits | One server and a small lab | Several servers, large data, institutional backups |
| Set up | Nothing. It’s the default | The name and region of a bucket |
| When space runs out | Uploads stop while some of the disk is still free | Only the limits below apply |

- **Folder.** Solvio uses `.solvio/library`. To choose another place, set `SOLVIO_LIBRARY_ROOT` to a private, persistent directory outside any static or public document root. Only Solvio should manage that directory. The files in it have random names, and a file that you copy into it doesn’t appear in Solvio. Uploads stop when less than 10% of the disk or 10 GiB is free, whichever is smaller.
- **Sizes.** A file can have 10 GiB, the files of one person 20 GiB, and those of a lab or a project 100 GiB each. Change this with `SOLVIO_MAX_FILE_GIB`, `SOLVIO_PERSONAL_SPACE_GIB` and `SOLVIO_SHARED_SPACE_GIB`. Earlier versions, recently deleted files and unfinished uploads count too. `SOLVIO_LIBRARY_QUOTA_MIB` sets one limit for every space and replaces the last two. It has to be 1 or more.
- **Numbers.** Each space accepts 1,000 files with up to 50 versions each, and 200 folders. A person can have 20 unfinished uploads in each space.
- **Proxies.** A proxy in front of Solvio must accept requests of 32 MB, or of 60 MB if people attach files of up to 50 MB directly to a chat.
- **Recently deleted files** are kept for 30 days. Set `SOLVIO_KEEP_DELETED_DAYS` to a number from 1 to 365 to change this. The worker removes files whose time is over, and unfinished uploads after 7 days. An upload also clears its space of expired files first. With the [restricted PostgreSQL profile](postgres.md), the worker can't read files, so schedule `uv run manage.py clean_library` with a maintenance role.

Use the same settings for every web server and for the cleanup job. **Back up the database and the files together.** The database holds the names, folders and owners, and the folder or bucket holds only the contents. If the removal of a file fails, restore access and run `uv run manage.py clean_library` to try again.

### Use an S3 bucket

One bucket serves the whole installation. Solvio decides who can see which file, so researchers need no AWS account and never get a link to the bucket.

1. Create a private bucket. Block all public access and turn on default encryption, with a key that your institution manages if it requires one.
2. Give the account that runs Solvio the permissions below, through a role where possible. A key that your institution manages also needs `kms:GenerateDataKey` and `kms:Decrypt`.
3. Set the bucket in the environment of the web server and the worker. Solvio finds the credentials in the usual places for AWS, such as a role or `AWS_PROFILE`. For another S3-compatible service, also set `SOLVIO_LIBRARY_ENDPOINT` to its HTTPS address.
4. [Check the storage](#check-the-storage), then restart Solvio.

```sh
SOLVIO_LIBRARY_BUCKET=your-bucket
SOLVIO_LIBRARY_REGION=us-west-2
```

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject",
        "s3:AbortMultipartUpload"
      ],
      "Resource": "arn:aws:s3:::your-bucket/solvio/files/*"
    }
  ]
}
```

Three more settings of the bucket are worth a decision.

- **Unfinished uploads.** Add a lifecycle rule that aborts incomplete multipart uploads after 14 days. Solvio removes them itself, but not if it is switched off for good.
- **Versioning.** If it’s on, the contents of deleted files stay in old versions. Set how long to keep those, and tell researchers.
- **Encrypted connections.** Solvio always uses HTTPS with AWS. A bucket policy that denies `aws:SecureTransport` = `false` refuses anything else.

### Check the storage

```sh
uv run manage.py check_storage
```

The command stores, reads, copies and removes small test files, whole and in parts. For a folder it reports the free space. For a bucket it also looks at public access, encryption, cleanup rules and versioning. Then it checks that the files which people already have are where these settings point. Each line says OK, NOTE or PROBLEM, with what to do. Run it after every change of the storage settings. With the [restricted PostgreSQL profile](postgres.md), use a maintenance role for this command and for `move_files`.

If the account may not read the settings of the bucket, the command says so. Solvio works without that permission. Ask the person who manages the bucket.

### Move from a folder to a bucket

1. Back up the database and the folder.
2. Set the bucket as above, keep `SOLVIO_LIBRARY_ROOT` as it is, and run `check_storage`.
3. Restart Solvio. New files now go to the bucket. Existing files are still read from the folder.
4. Move the existing files. People can keep working.

```sh
uv run manage.py move_files --dry-run
uv run manage.py move_files
```

The first command only shows how much there is to move. The second copies each file, reads the copy back to compare its checksum, and only then uses it. You can stop it at any time and start it again. A file that can’t be copied stays in the folder, and the command names it.

The folder is not deleted. When the command says that nothing in it is needed any more, open a few files in Solvio before you remove it.

### Test your own bucket

Use an empty bucket set aside for testing. These tests upload, replace, download, copy and delete synthetic files through your normal AWS sign-in. Each test then removes the objects that it stored. Nothing else in the bucket is read or changed.

```sh
export SOLVIO_CLOUD_ONLY=1
export SOLVIO_TEST_S3_BUCKET=your-test-bucket
export AWS_PROFILE=your-profile AWS_REGION=us-west-2
uv run pytest -q tests/test_file_spaces.py
uv run pytest -q tests/test_large_uploads.py
uv run pytest -q tests/test_research_files.py -k s3
unset SOLVIO_TEST_S3_BUCKET
```

The tests send about 300 MB in total, so they can take ten minutes or more on a slow connection. They need the [permissions above](#use-an-s3-bucket), and also list the objects and unfinished uploads that they created.

### Repeat the live S3 check

The opt-in [S3 test harness](../benchmarks/live_storage.py) starts a real Versity gateway on a loopback port with a temporary directory, generated keys and a new bucket for each case. The gateway runs only during the test. Use a test checkout with Go, Chromium for Playwright and a filesystem supporting extended attributes.

```sh
export SOLVIO_CLOUD_ONLY=1
test_bin=$(mktemp -d)
CGO_ENABLED=0 GOBIN="$test_bin" go install github.com/versity/versitygw/cmd/versitygw@v1.12.0
export SOLVIO_TEST_VERSITYGW="$test_bin/versitygw"
uv run pytest -q tests/test_research_files.py -k s3
npm run build --prefix frontend
uv run --group website pytest -q benchmarks/chat_journey.py -k 'test_library_discovery or test_library_discover_plot or test_library_chart or test_library_lab_file or test_library_lab_batch'
unset SOLVIO_TEST_VERSITYGW
```

The storage cases cover uploads, replacements, renames, checksum failures, authorization, revocation, large downloads and deferred cleanup. Browser cases exercise a search followed by a chart, ambiguous matches, management, shared files and replay. For Excel, keep the gateway variable set, configure the [rootless analysis image](system.md#build-with-rootless-podman) via `SOLVIO_TEST_BOOTSTRAP_IMAGE` and `SOLVIO_TEST_PODMAN_CONNECTION`, then run `uv run --group website --with openpyxl pytest -q benchmarks/chat_journey.py -k test_library_discover_and_report`. These tests leave the workspace storage configuration in place. Validate the production provider, transport and access policy separately.
