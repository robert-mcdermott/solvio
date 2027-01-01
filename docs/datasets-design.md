# Design: Public datasets

All [steps](#order-of-work) are built: [find a study in chat](search.md#find-public-datasets), [save it to Files](data-library.md#save-a-public-study), [ask about it with groups that you confirm](chat-analysis.md#ask-about-a-public-study) and [repeat a finding on it](chat-analysis.md#repeat-a-finding-on-a-public-study). The studies come from GEO, cBioPortal and CELLxGENE, and a repeat works with GEO only. [Twelve published findings](accuracy.md#known-findings-in-public-data) were then repeated to see how accurate it is. Open the [clickable mockup](datasets-mockup.html) in a browser to try the whole design.

## Goal

You ask whether a finding holds in someone else’s data. Solvio finds a public study, shows you what it measured and in whom, saves it to your Files when you agree, and runs the analysis with groups that you confirmed.

## What changes

| Gap | Today | With this design |
| --- | --- | --- |
| Finding a dataset | A lookup lists GEO studies by title, with their number of samples | Solvio reads the sample descriptions and says which studies can answer your question, and why the others can’t |
| Getting the data | You download and convert it yourself. Only two teaching tables can be imported | You choose a space, and Solvio saves two plain tables there: the samples and the values |
| Groups | You work them out from the authors’ notes | Solvio proposes them and shows who is in, who is out and why. You confirm |
| Data behind a paper | A GEO number in the text | A link that opens the dataset |
| Repeating a finding | You bring the new files | **Find a public dataset** does it from the [study record](chat-analysis.md#repeat-a-finding-on-new-data) |
| The same people in two public studies | Noticed only if the rows of the two files match | Also checked by sample number and by the values before anything runs |

The first version covered gene expression studies in GEO, NCBI’s public database. [Step 4](#order-of-work) added cBioPortal for tumors and CELLxGENE for single cells.

## What a small trial showed

Measured on December 31, 2026, on breast, prostate and ovarian cancer, bowel polyps, kidney disease, smokers’ airways and exercise.

| Question | Result | What it means for the design |
| --- | --- | --- |
| Is there a table that a program can read? | Yes for 61 of the 63 largest studies, and for 40 of the 61 newest. Most others had only raw files or R objects | Say so before anyone saves anything |
| Where is it? | In 41 of the 63 it came with the GEO record. For 13, NCBI had counted the sequencing reads itself. For 7, only the authors’ own file existed | Try them in this order. The first two always have the same layout |
| Are the genes named? | Rarely. In 38 of the 41 ready tables the rows are codes, such as `1007_s_at`. NCBI has a gene list for the chips of 24 studies | Add gene names from NCBI’s list, or from the maker’s |
| How large are they? | Typically 41 MB packed, and up to 516 MB | They fit in Files and can be read by programs as they are |
| Can a model find the groups? | For 16 questions, Claude Sonnet 5.5 found 13 on the first try. When we also showed patterns in the titles and the samples that were left over, it found all 16, twice. Claude Haiku 5.5 found 11, then 12 and 14, and half of these later mistakes were the two groups in reverse order | Always show the leftover samples, to the model first and then to you. Name both groups, so that a reversed order is easy to see |
| Can a person? | Not always. Our own answer for one study missed 20 samples that carried their group in a second field. Both models found them | The leftover list helps you as much as the model |
| Do studies share people? | Yes. All 189 samples of one breast cancer study are also in another | Refuse to “repeat” a finding on the same samples |
| Can we rely on one service? | No. GEO’s web pages asked our program for a browser check, while its search service and file server worked. CELLxGENE didn’t answer in four tries | Use only the routes meant for programs, and say when one is down |

The developers chose the questions and wrote the answers. [Later tests](accuracy.md#groups-in-public-studies) used more studies.

## How it works

```mermaid
flowchart LR
    accTitle: From a question to a result in public data
    accDescr: Solvio searches GEO and reads the sample descriptions. You choose a study and save it to Files. A model proposes the groups, a program applies them, and you confirm. Then the analysis runs and the result is compared with yours.
    Q[Question or finding] --> F[Find studies]
    F --> D[Read the descriptions]
    D --> Y{You save it}
    Y --> G[Propose groups]
    G --> C{You confirm}
    C --> R[Run and compare]
```

1. **Find.** Solvio searches GEO with a few words that you can see, reads the descriptions of up to 12 studies and shows the ones that fit. No data is copied yet.
2. **Look.** Each study shows its samples, the recorded facts, the paper, the size and what is missing for your question.
3. **Save.** You choose a space in Files. Solvio copies the study, checks it and saves two tables.
4. **Group.** The model writes a rule for each group, such as “smoking is *current*”. A program applies the rules and counts. The model sees what was left over and can correct itself once. Then you see the same list and confirm.
5. **Run.** The analysis is an ordinary [generated analysis](generated-analysis.md) with all its checks. If it repeats a finding, the [plan is fixed first](generated-analysis.md#repeating-a-finding).

**The model never sorts samples one by one.** It writes rules that you can read, and a program applies them. The same rules give the same groups every time, and the report lists them.

## What the researcher sees

- **In chat.** “Does this hold in another study?” gives a short list. Studies that fit come first. The others say in one line why they don’t, such as “No one who never smoked”.
- **The dataset.** It opens beside the chat with the samples, the facts recorded for them and a link to the paper. If the paper is open, Solvio [reads it](search.md#read-whole-papers) for what a code such as `er: 1` means, and links to the passage.
- **The groups.** Two groups side by side, with the number of samples and people. Below them, everything that was left out, sorted by kind. You can move a kind into a group. **Nothing runs until you confirm.**
- **The result.** Your estimate and the new one, in one chart with the verdict. A number from a paper as a third row is not built yet.
- **In Files.** A folder for each study under **Public data**, and **Add public dataset** for a GEO number that you already know.
- **In a paper.** A GEO number in the text or the data statement opens the dataset.

A [research task](generated-analysis.md#research-tasks) can suggest a dataset. Saving it needs your yes, as for [other files](generated-analysis.md#research-tasks) today.

## What gets saved

| File | Content |
| --- | --- |
| `GSE994_samples.csv` | One row per sample, with every recorded fact in its own column. The original words stay as they are |
| `GSE994_values.csv.gz` | One row per gene or probe and one column per sample. The numbers stay as they are. Gene names are added |

The values are compressed CSV and not Parquet. The digits stay exactly as GEO has them, both Python and R read the file without another package, and the server needs no new software.

The details of both files show the GEO number, the link, the date, the paper to cite and a checksum. The files stay the same even if GEO changes later. **Check for a new version** saves a changed study as version 2.

If a study used two kinds of chip, each gets its own pair of files, because their values can’t be compared directly.

## Checks before anything runs

| Check | If it fails |
| --- | --- |
| Every sample in the record is in both tables | The study isn’t saved |
| The file arrived whole | Solvio continues where it stopped, or says that it couldn’t |
| Both groups have samples, and no sample is in both | The model corrects its rule, or you do |
| Several samples from one person | They count as one person, as [donors](generated-analysis.md#single-cell-data) do today. If the record doesn’t say, the report does |
| No sample is also in the first study. Public studies are compared by sample number and by their values, your own files row by row | Shared samples are left out, or the repeat is refused if too few remain |
| One group from one hospital or method, the other from another | A warning beside the groups. No analysis can separate the two |
| Values that look already log-transformed, or not | The program is told which, and the report says it |

## Where data goes

| What | Goes to |
| --- | --- |
| Search words and GEO numbers | NCBI, by the [same rules](chat-analysis.md#look-up-genes-drugs-trials-and-datasets) as today. Your own codes and names stay here |
| Numbers of tumor studies and single-cell datasets that are opened, and the genes that you save | cBioPortal and CELLxGENE. They don’t receive search words |
| Sample descriptions of the public study | The model you chose |
| The dataset | Your Files, and a worker while a program runs |
| Your own data | Nowhere new. NCBI never receives it |

Only open data is used. Solvio doesn’t sign in anywhere, so studies that need an application, such as those in dbGaP, are named with a link and not fetched.

## Limits

- Gene expression in the first version, from chips or sequencing. Other kinds of GEO studies are shown and can’t be saved.
- The authors’ own files come in every layout. Solvio uses one only if it is a single table whose columns match the samples. Otherwise it says so.
- Raw files, such as sequencing reads, are never processed.
- Datasets count toward the space of your Files, like any upload.
- A public study was made to answer another question. The people, the tissue and the methods can differ from yours, and the report names the differences it knows.

## Changes in the code

| Part | Change |
| --- | --- |
| Search | GEO lookups read the sample descriptions of the best matches, not only the titles |
| Datasets | A new table for studies, with their samples, source and state. It replaces the two teaching tables’ [separate import](public-datasets.md), which stay as examples |
| Copying | A background job that writes to Files in pieces, continues after an interruption and works with folder and S3 storage. A separate process with limits and without a network reads the files, as for PDFs |
| Groups | Rules, a program that applies them, and a panel to confirm them |
| Repeats | A public dataset can be the new data. A check for shared samples |
| Papers | GEO numbers become links |

The [restricted PostgreSQL profile](postgres.md) can’t use Files, so it shows datasets but can’t save them.

## Order of work

Each step is useful alone and gets its own review.

| Step | What you get | Done when |
| --- | --- | --- |
| **1. Find and save** | Search, the dataset panel, **Save to Files** and **Add public dataset** | For 40 studies of all layouts, every sample and 1,000 random values match the source. An interrupted copy continues. A study that can’t be used says why |
| **2. Groups and analysis** | Proposed groups that you confirm, then any question about the data | For 40 questions with answers written beforehand, no group is wrong without a sign on the screen |
| **3. Repeat a finding** | **Find a public dataset** in the study record, links from papers, suggestions in research tasks | Real pairs of studies give the verdict that a separate calculation gives. At least one is a finding that didn’t repeat, and one pair with shared samples is refused |
| **4. More collections** | CELLxGENE for single cells, cBioPortal for tumors with survival | Each passes the checks of steps 1 and 2. One service can be down without stopping the others |
| **5. Accuracy, guides and release** (built) | Version 0.19.0 | Published results of known findings in public data, whatever they are. Guides, website and screenshots show the feature |

GEO’s terms of use didn’t open for our program, so a person read them in a browser and agreed to them.

### How step 4 is built

- **cBioPortal.** You name the genes, because the service gives values by gene and not as one table. One table has the patients with their survival and the state of each gene. A sample that wasn’t tested stays blank.
- **CELLxGENE.** Its list doesn’t say which donor has which disease. That is written inside each data file, so Solvio reads only those parts of the file, a few megabytes. Saving copies the original file. Groups are made of donors.
- **Finding.** Solvio keeps the list of everything that both services hold and searches it on your server. The words of a question aren’t sent to them.
- **When one is down.** The others still answer. CELLxGENE’s list often didn’t answer while we built this, so a list that is older than a week stays in use until a new one arrives.

## Choices to confirm

| Choice | Proposed |
| --- | --- |
| Who can use it | Everyone who can search GEO today. Saving needs no extra approval. Administrators and lab owners can turn it off or ask for approval |
| Confirming the groups | Always, also in research tasks. A wrong group is the mistake that no later check can see |
| Several probes for one gene | Keep all. If a program needs one value per gene, it takes the probe with the highest average and says so |
| Where datasets are saved | The space you choose, in **Public data**. A lab can keep one copy for everyone |
