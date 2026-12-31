# Design: Whole papers

All five steps are built: [open-access papers in chat](search.md#read-whole-papers), [your PDFs](data-library.md#ask-about-your-pdfs), [values from papers in a research task](generated-analysis.md#values-from-papers) and [tables of up to 20 papers](search.md#compare-papers). The answers have been [tested](accuracy.md#questions-about-papers) on 100 questions. Open the [clickable mockup](papers-mockup.html) in a browser to see the first draft.

## Goal

Solvio reads whole papers, both open-access articles and the PDFs in your Files. Every statement in an answer links to the exact passage or table row it comes from, and you can open the paper there to check it.

## What changes

| Gap | Before | With this design |
| --- | --- | --- |
| Papers in a research task | PubMed abstracts | The whole paper where it’s available, up to six per step |
| Open-access papers in chat | Excerpts from up to two, about a tenth of the text | All sections, tables, figure captions and the data statement |
| Your PDFs | A copy of the first 40,000 characters, without a page view | A file in Files, read to the end, with its pages |
| Citations | Point to an abstract or excerpt | Point to a passage, table row or page |
| “Not reported” | Can only mean “not in the abstract” | Says whether the whole paper was read |
| Comparing papers | Five papers, from saved excerpts | Twenty papers, from the whole text |
| When Europe PMC is down | No full text | NCBI is asked first, Europe PMC second |

## What a small trial showed

Measured on December 30, 2026, with public papers on quitting smoking, kidney transplants, airway cells, bowel cancer screening and exercise.

| Question | Result | What it means for the design |
| --- | --- | --- |
| How many papers can be read freely? | Of 146 top PubMed results, 58 (40%) were open access. At least 8 more had an author manuscript | Your own PDFs belong in the first release |
| How much do we miss today? | A typical paper had 36,000 characters. The longest excerpt that Solvio can keep covers 9% of that | Read everything, then choose |
| Are tables usable? | All 76 tables in 24 papers came as rows and cells. Cells with several lines ran together when read simply | Keep each line of a cell apart, or numbers merge |
| Can a model quote exactly? | Claude Haiku 5.5 answered 43 of 48 questions from six whole papers, and 30 from their abstracts. All 73 quotes matched word for word | Check every quote by program |
| Is a true quote enough? | No. For one paper, the quote was real but gave a different result from the one in the title | Collect every result that bears on the question, and keep the review of each statement |
| Can we rely on one service? | No. Europe PMC’s full-text service failed for all 18 papers tried that day. NCBI returned every paper asked for | Use two services |

A [later test](accuracy.md#questions-about-papers) with 20 papers and 100 questions marked the answers too.

## How Solvio reads

```mermaid
flowchart LR
    accTitle: From a question to a checked answer
    accDescr: A search finds papers. Solvio gets the text of the best ones from NCBI, Europe PMC or the researcher's Files. The model reads each paper separately and takes notes with quotes. Solvio checks the quotes against the paper. The answer uses only checked notes.
    Q[Question] --> F[Find papers]
    F --> G[Get the text]
    G --> R[Read each paper]
    R --> C{Quote in the paper?}
    C -->|yes| A[Answer with links]
    C -->|no| X[Left out]
```

1. **Find.** The search works as today. The model picks up to six papers whose abstracts fit the question.
2. **Get.** Solvio looks in your Files first, by DOI, then asks NCBI and then Europe PMC. If none has the text, it uses the abstract and says so.
3. **Read.** Each paper gets its own model call with numbered passages and table rows. The model returns notes: what the paper says, the passage and the exact words. It lists every result that bears on the question, including results that disagree.
4. **Check.** Solvio compares each quote with the passage, word for word, and each number in the note with the quote. A note that fails is left out.
5. **Answer.** The model writes from the checked notes. The present [review of statements](search.md#check-the-conclusion-in-chat) then runs against the passages instead of the abstracts.

Reading papers separately keeps each call small, so it also works with models that can’t hold several papers at once. In the trial, a paper took about 22,000 tokens and 7 to 9 seconds, and several can be read at the same time.

**A matching quote shows that the words are in the paper. It doesn’t show that they answer the question.** The interface says “Quote matches the paper”, never “Verified”.

## What the researcher sees

- **While it reads.** One line per paper, with what is being read and where the text came from.
- **The answer.** Citations open the paper beside the chat, at the passage. A citation that rests on an abstract looks different.
- **Papers behind this answer.** Which papers were read whole, which only as abstracts, and which were left out. **Add PDF** next to an abstract reads your copy and offers to update the answer. **Read more papers** continues with the next ones.
- **The paper.** Sections, text and tables, with the passages used marked. Your PDFs open on the original page, and **Text** shows the plain text.
- **Ask about a paper.** Mention a PDF with `@`, or choose **Ask about this paper**. Up to five papers fit in one question.
- **Compare papers.** A [table](search.md#compare-papers) opens from an answer or from Files and fills each column from the whole text. The researcher writes the columns, or the model suggests them. Each cell opens its passage and can be marked as checked. An empty cell says “Not in the paper” or “Only the abstract was read”.

In a [research task](generated-analysis.md#research-tasks), literature steps read whole papers in the same way. Later steps can use what was found, such as a dose or how a group was defined. The model names the passage of each value, and Solvio accepts it only if every number of the value is in that passage.

## Your PDFs

- They are normal [files](data-library.md#keep-files-in-one-place), with the same spaces, sharing, versions and deletion.
- After the upload, Solvio reads the title, the DOI and the text, and shows the number of pages. If public search is on, it looks up the DOI in PubMed for the citation and for retraction notices. A manuscript without a DOI isn’t looked up.
- A separate process with limits on time and memory, and without a network, opens the PDF, because a damaged file could harm the program that reads it. No worker is needed.
- Tables in a PDF have no rows, only words at positions. If Solvio can’t tell the rows apart, it marks the values “Check on the page” and shows the page.
- A scan has no text. Solvio says so and suggests a copy with text.

### How well PDFs are read

Measured on December 31, 2026, with 48 open papers from 18 journals of three publishers. Each exists as a PDF and as structured text from the journal, so a program could compare the two.

| | Result |
| --- | --- |
| Words | 99.0% of 312,327 words came out in the right order. The goal was 98% |
| Table rows with several values | 1,920 rows in 141 tables. In 1,425 every value and column title was right, and in 345 the values were right but marked “Check on the page”. 43 were wrong, and all of these were marked |
| Column titles | In 93 more rows the values were right but a column title was worded differently, missing or in another place. In some of them the PDF has a title that the journal’s text lacks |
| Different and not marked | 14 rows. Most differ by a hyphen or a reference number, and the others are divided differently. None has a value in the wrong row |
| Missing | Three more tables, with 52 rows, weren’t recognized as tables |
| Damaged files | 712 files with random damage or made to do harm. Each gave a paper or a reason within 90 seconds, without a crash |
| Quotes by a model | Claude Haiku 5.5 read 20 of the PDFs for one question. Of its 263 notes, 255 matched the journal’s text word for word. The other 8 were table rows already marked “Check on the page” |

The reader was improved with these same papers, so expect more errors in other layouts. The numbers show that the text is right, not that answers are.

### Tables of papers

Measured on December 31, 2026, with papers on quitting smoking and kidney transplants. The model suggested six columns for each table.

| | Claude Haiku 5.5, 20 papers | Claude Sonnet 5.5, 10 papers |
| --- | --- | --- |
| Time | 55 seconds | 48 seconds |
| Cells with a value and a matched passage | 92 of 120 | 43 of 60 |
| No answer in the text that was read | 27 | 16 |
| Value that couldn’t be matched | 1 | 1 |
| Model calls | 28 | 15 |
| Tokens in and out | 340,000 and 36,000 | 162,000 and 12,000 |

Of the 20 papers, 9 were read whole and 1 in part. Of the 10, 5 were read whole. For the others only the abstract was open, which explains most of the empty cells. In a second run the worker was stopped after 18 of the 20 papers. The table went on by itself four minutes later and finished all 120 cells. These numbers show that values come from the papers, not that they are the right ones.

In a research task about home exercise, the first search found no paper that fit. A second one did, and the model took a gain of 20 meters in six-minute walking distance as the smallest that matters. The program used this value, and the report links to the sentence in the paper.

## Where the text goes

| What | Goes to |
| --- | --- |
| Search terms and article numbers | NCBI, or Europe PMC as backup |
| The DOI of your PDF | NCBI, or Europe PMC where that is the route for PubMed, if public search is on |
| The text of papers and PDFs | The model you chose, as for any file you ask about |
| Your PDFs | Nowhere else. They stay in your Files |

The note under the question names the model. Some journal subscriptions have rules about AI services, so [the guide](data-library.md#ask-about-your-pdfs) suggests asking your library.

**Kept text.** The text of an open paper is stored once, with its license and date, and removed after 30 days without use. The text of a PDF is deleted with the file. An answer keeps the passages it cites, as it does with excerpts today. Exports contain those passages and links, not whole papers.

**Rules of the services.** PMC allows automated reading of its open-access articles and author manuscripts [through NCBI’s E-utilities](https://pmc.ncbi.nlm.nih.gov/tools/developers/), which Solvio already uses for PubMed. Solvio asks only for papers that a question needs, at the present pace. It never signs in to a publisher or works around a paywall.

## Limits

- Six papers per question or step, and 20 in a comparison. An administrator can change both.
- Very long documents, such as a thesis, are read in the parts that fit the question. The answer names the parts.
- Figure captions are read, but not the figures.
- Not in this design: supplementary files, scans, and copies on other websites.

If a paper names a dataset, such as a GEO number, the paper view shows it as a link. Bringing that dataset into Files is the next project.

## Changes in the code

| Part | Change |
| --- | --- |
| Search | NCBI as a second route for PubMed Central. A lab needs to have approved PubMed Central, and PubMed through NCBI for that route |
| Papers | A new table for text in numbered passages, with source, license and date |
| Reading | One reader for structured articles and one for PDFs. Both give the same passages |
| Sources in an answer | A citation can name a passage. Saved answers keep working with their excerpts |
| Files | PDF details, page view and `@` in questions about papers |
| Research tasks | Literature steps read, and pass on what they found |

The [restricted PostgreSQL profile](postgres.md) can’t read Files, so it gets open-access papers but not PDFs.

## Order of work

Each step is useful alone and gets its own review.

| Step | What you get | Done when |
| --- | --- | --- |
| **1. Open-access papers** (built) | Whole papers in chat research, and the paper beside the answer | In 50 papers, every section and table row matches the source. Changed words or numbers in a quote are caught. One service can fail without stopping a question |
| **2. Your PDFs** (built) | Upload, page view, questions with `@`, **Add PDF** | For 30 papers that exist in both forms, the PDF gives at least 98% of the words in order, and every table value is right or marked. Damaged files fail with a clear message |
| **3. Tasks and comparisons** (built) | Whole papers in research tasks, and tables of up to 20 papers | A task uses a value from a paper in a later step and links to it. A comparison of 20 papers survives a restart |
| **4. Accuracy** (built) | [Published results](accuracy.md#questions-about-papers) | Questions and answers written before the test, for 20 papers. Some questions have no answer in the paper, and in some the abstract and tables differ. The results are published whatever they are |
| **5. Guides and release** (built) | Version 0.18.0 | Guides, website and screenshots show the feature |

Step 1 was compared with the source files of 78 open papers. All 5,471 table rows and 1,344 sections matched. This shows that the text is complete. Whether answers are right is the subject of step 4, where two models had 99 and 100 of 100 questions right.

## Choices

| Choice | Decision |
| --- | --- |
| Papers read per question | Six to start. With up to twelve, the conclusion stayed the same for all seven questions that had more papers |
| PDFs and the model | The text goes to the model you chose, with a note and no extra approval |
| How long open papers are kept | 30 days after the last use |
