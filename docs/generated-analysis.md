# Generated analysis code

**Status.** Released in v0.8.0. v0.9.0 adds [Excel workbooks](chat-analysis.md#use-an-excel-workbook), [better cluster finding](#clusters) and [tables that research steps share](#research-tasks). v0.10.0 lets the model [look at its figures](#figures) and publishes a [question set](#question-set) with scores. v0.10.1 compares [joined tables](#joined-tables) row by row and warns about [removed duplicates](#removed-duplicates). v0.11.0 [repeats saved results](#reproducing-a-result), takes larger files and publishes scores for [open questions](#open-questions). v0.12.0 adds [lookups in public databases](chat-analysis.md#look-up-genes-drugs-trials-and-datasets) and [allows for the number of tests](#allowing-for-the-number-of-tests) in research tasks. v0.13.0 [notices problems in the data](#problems-in-the-data) and publishes results on [published studies](#published-studies). v0.14.0 writes [reports that are ready to share](#research-tasks), says [how certain the answer is](#how-certain-the-answer-is) and runs independent steps at the same time. All four [stages](#stages) are built, including [lab methods](#lab-methods) and [tested methods](#tested-methods). [Research tasks](#research-tasks) combine several analyses. Once an administrator [sets up a worker](lab-compute.md#allow-generated-code-on-a-worker), everyone who is signed in can [ask in chat](chat-analysis.md#write-code-for-a-question) and [switch it off for themselves](lab-compute.md#offer-it-in-chat). [Some of stage 2 was left out](#left-out-of-stage-2). This design extends the [container execution plan](chat-analysis.md#container-execution) and marks where it departs from it.

Solvio runs a fixed set of reviewed methods. When a question falls outside them, it [says which part isn’t covered](chat-analysis.md#when-part-of-a-question-isnt-covered) instead of answering a different question. This feature adds the next step. The model writes a Python or R program for the full question, runs it in an isolated container, fixes its own errors, and returns figures, tables, numbers and code in the chat.

## Decisions

| Question | Decision | Why |
| --- | --- | --- |
| What may the model see? | The question, column names and types, and the program’s own printed output, errors, result and [figures](#figures). Public data only. | Without output the model can’t repair a failure or explain a result. This differs from planning, which sends no rows. Printed output and figures can contain values from the file, and the approval card says so. |
| What does the researcher approve? | One approval per question. It covers the files, destination, limits and number of runs. | Approving every repair would stall the work, and most researchers can’t judge a container program line by line. A follow-up that changes the analysis asks again. |
| Where does it run first? | A Solvio remote worker on a Linux server, CPU only, with standard Docker or Podman isolation. Public data only. | The worker already handles enrollment, leases, cancellation and reconnection. [gVisor](#gvisor-strongly-recommended) is strongly recommended and not required. |
| Who can use it? | Everyone who is signed in, in personal workspaces and labs, wherever a worker can run it. Each person has a switch under **Tools**. An administrator can limit it to some workspaces. | Questions outside the built-in methods are too common for the answer to depend on a setting few people know about. |

## What the researcher sees

> Fit a four-parameter logistic curve of viability on dose for each compound and report the IC50 with a 95% interval.

1. **Choose.** If a built-in method covers the whole question, Solvio runs it. If one covers part of it, the card offers **Run this analysis instead** and **Write code for the full question**. If none applies, only the second appears. Asking for code by name goes straight to approval.
2. **Approve.** The card names the files that will leave the browser, the model, what the model will see, the time limit and the maximum number of runs.
3. **Follow along.** The chat shows each step as it happens: writing the program, running, fixing an error, checking the result. The researcher can stop it, or leave the page and come back.
4. **Read the result.** The answer comes first, then figures and tables, sample sizes and exclusions, how each part of the question was handled, and the code.
5. **See it checked.** The answer appears as soon as its first checks pass, labelled **checking**. The [remaining checks](#checks) take a minute or two and can still fail it. Stopping them keeps the answer.
6. **Continue.** **Change this analysis** starts from the saved program. Ask for “a log scale”, “without the vehicle control” or “by batch”. The earlier version stays in the chat.

The program can also decline. If the question asks about smokers and the file has no smoking column, the right answer is to say so.

### Labels

| Label | Meaning |
| --- | --- |
| **Verified method** | A built-in method, tested against independent references. |
| **Generated code · checking** | The answer passed its first checks. The program is being tested. |
| **Generated code · checks passed** | The model named after the label wrote the program for this question. The result lists the completed checks. This never becomes “verified”. |
| **Generated code · partly checked** | Only the first checks were done. The researcher skipped or stopped the others, or the repeat runs or second program didn’t finish. |
| **Generated code · checks failed** | The model used all its runs and a check still fails, or a later check found a problem. The result names it first. |
| **…, with a warning** | Added to any of these labels if the program [removed rows as duplicates](#removed-duplicates) and you should check that they are copies, or if it passed over [a problem in the data](#problems-in-the-data). |

The label is part of the saved result. It appears in reports, exports, shared chats and the text sent with follow-up questions, in the same way as the **Not covered** notice.

Programs that Solvio assembles from fixed templates are called **built-in**, in the app and in the guides. **Generated** always means that a model wrote the program.

**The model is named.** Every generated answer says which model wrote its program. **Code and output** names the model for each program, including the second one, and a research report names the model that planned the steps and wrote the summary. A saved method names the model that wrote it, and says that no model was used to run it. Copies and ZIP downloads carry the same names.

## How a run works

```mermaid
flowchart LR
    Q[Question and files] --> A[Approval]
    A --> C[Research worker]
    C -->|Question, columns, requirements| M[Model]
    M -->|Program| C
    C -->|Program and files| W[Compute worker]
    W --> X[Isolated container]
    X -->|Result, figures, log| W
    W --> C
    C -->|Error or failed check| M
    C --> R[Checked result in chat]
```

**Write.** The model receives the question, column names and types, the number of blank and distinct entries, any [problems found in the files](#problems-in-the-data), the list of installed packages with versions, and the output contract. It replies with one program. It often looks at the data first and analyses it in a second run. This works over plain text, so it needs no vendor-specific tool calling and can use any configured provider.

**Carry the requirements forward.** The coverage check already finds the words a built-in method would ignore. Solvio passes those to the model as requirements. The result must say how it handled each one, for example “smokers: kept rows where `smoker` is yes, 41 of 120”. A requirement without an answer fails the run’s checks.

**Run and repair.** A failed run returns the last part of its error output. A question has up to four runs of ten minutes each, including the first look at the data. Each run keeps its program, output and timing. When runs run out, the chat shows the last error and the code.

**Reread.** Passing checks can’t show that a number has the right label. Before it answers, the model rereads its program against the printed counts and can send a correction. It also confirms before telling the researcher that the files can’t answer the question, because a first program may only have looked at them.

**Stay durable.** The research worker saves its state after each step and lets go while a program runs, so a long program doesn’t hold up literature questions. Access is checked again before dispatch, before saving and on download.

**Restarts.** Stopping the worker normally doesn’t lose a question. The next worker continues from the last saved step, and finished programs don’t run again.

- **A lost connection to the model is tried again**, after 3 and then 15 seconds, before the question fails. Each try counts toward usage. A wrong key, an unknown model or a rate limit isn’t tried again.
- **After a restart, a model that was writing is asked again.** Both calls count toward usage, because the provider may charge for the first one. This happens up to three times for each question or task step. After that, the question stops, or keeps its answer if only the checks were left.
- **After a crash**, a question whose model was writing ends after about four minutes and asks the researcher to retry. If only the checks were left, it keeps its answer. A question that was waiting for its program continues.
- **In a research task**, planning, analyses and the report continue in the same way. An interrupted literature step can pause the task until the researcher chooses **Continue**.

### Output contract

The program writes figures and tables to `/work/out`, along with a `result.json` like this example.

```json
{
  "status": "answered",
  "method": "Four-parameter logistic, least squares, Wald intervals on log IC50",
  "rows": [{"file": "plate.csv", "read": 62, "used": 60, "excluded": [{"reason": "missing viability", "n": 2}]}],
  "groups": [{"label": "compound A", "file": "plate.csv", "where": {"compound": "A"}, "n": 30}],
  "estimates": [{"name": "IC50, compound A", "value": 11.3, "low": 10.3, "high": 12.4, "level": 95, "unit": "nM"}],
  "requirements": [{"asked": "each compound", "done": true, "how": "separate fit per compound"}],
  "assumptions": ["Wells are independent"],
  "files": [{"path": "curves.png", "caption": "Fitted curves"}]
}
```

`status` can also be `cannot_answer`, with a reason. Solvio displays numbers from this file. If the model’s answer contains a number that isn’t in it, Solvio asks again. After two more tries it removes those sentences, or the whole answer if the first sentence is one of them. The estimates always appear.

Accept PNG figures for display, SVG and PDF as downloads, and CSV tables. Stage 1 allows 20 files and 12 MB in total. A higher limit needs resumable uploads from the worker. Reject links, unexpected paths and anything over the limit. Never render HTML or scripts from a run.

### Worker changes

Keep the rule that protects the server’s owner: **Solvio’s web server can’t choose a command, image, path or container runtime.** The administrator lists allowed environments, the runtime and maximum limits in the worker’s private configuration. A job can only name an environment and ask for limits below those maximums. Without that section, a worker refuses generated code.

- Mount the program and inputs read-only. Give the program a size-limited scratch folder.
- Have a small wrapper in the image start the program, then send back a bounded archive of `/work/out`. Treat every byte as untrusted, since the program can tamper with it.
- Enforce time twice. The wrapper kills the program at the limit. The worker keeps its own clock and removes any container that overruns, including after a worker restart.
- Let the administrator name a container runtime. If one is named and missing, refuse the job. Never fall back to the standard one.
- Files travel in the job row, which allows five files and 50 MB per question. Above 10 MB in total they are sent compressed, and may take up 10 MB in that form. Text tables shrink to between a half and a fifth, so most tables of 25 MB fit, and many of 50 MB. A short program unpacks them in the container and then starts the generated one. Streaming larger files from the library is planned.
- The job’s copy of the inputs is deleted when the run ends. Uploads are deleted after 24 hours. Deleting a chat stops its program and removes the code and results.

### Environments

One CPU image, built from a lockfile and Debian packages, has everything:

- **Python:** NumPy, pandas, SciPy, statsmodels, Matplotlib, seaborn, scikit-learn, umap-learn, lmfit and Biopython.
- **R:** the tidyverse, survival, lme4, lmerTest, emmeans, ggrepel and pheatmap.
- **Bioinformatics in R:** limma, edgeR, DESeq2 and sva, with human gene and Gene Ontology annotation (org.Hs.eg.db and GO.db).

The first proposal had a separate bioinformatics image. These packages add about 0.7 GB, for 2.9 GB in total, and one image means nothing extra to set up and no choice of worker. Packages that need a source build are excluded, so there is no apeglm, ashr, fgsea, clusterProfiler or mouse annotation. The model is told so.

Runs can’t install packages. A missing package ends the run with its name, so administrators can see what researchers need. Record the image digest and package versions with each result.

## Isolation and data

Generated code is fully functional on standard Docker or Podman. No feature, user or stage depends on gVisor. The current limit to public, non-sensitive data applies to all of Solvio’s analysis runners and doesn’t depend on the container runtime.

Every generated program runs in its own container, as an unprivileged user with no network, a read-only root, no capabilities, no privilege escalation, and limits on memory, processors, processes, scratch space, output and time. The container execution plan starts with rootless Podman. This design also accepts Docker running as root.

**Remaining risk.** A container shares the server’s kernel. A program that exploited a kernel flaw could gain root on the server. Many production services accept the same risk. Generated programs differ in one way: nobody has reviewed them, and text in a data file can influence what the model writes. The restrictions above matter for that reason. Rootless Podman or Docker lowers the risk further without new software.

A program can read the server’s kernel version, processor details and the folder path of its own input. Choose a worker state folder whose path reveals nothing private. Podman lets a program create a nested user namespace, which Docker blocks. The program gains no rights over the server or its own container that way, but it can reach more of the kernel.

### gVisor (strongly recommended)

Add gVisor to any server that runs generated code, especially one shared by several people or labs. Solvio works the same without it. Setup and testing are parked so that development, testing and internal evaluation can go ahead.

[gVisor](https://gvisor.dev/docs/architecture_guide/security/) handles a program’s system calls itself instead of passing them to the host kernel. It [runs on x86-64 and ARM64 with Linux 5.9 or later](https://gvisor.dev/docs/user_guide/install/) and [adds a Docker runtime that each container can select](https://gvisor.dev/docs/user_guide/quick_start/docker/). It doesn’t protect against hardware side channels.

- An administrator installs it once with root access and restarts Docker. The restart stops running containers unless live restore is on.
- Name the runtime in the worker’s private file. Nothing else in Solvio changes.
- Repeat the hostile programs from stage 1. Check that process and memory limits still hold, and measure the slowdown.
- Test GPUs under gVisor before offering them there. It [officially supports a short list of models and exact driver versions](https://gvisor.dev/docs/user_guide/gpu/).

**Instructions hidden in data.** A cell or column name can contain text aimed at the model. The container has no network, credentials or access to other files, so the likely harm is a wrong answer. Mark program output as untrusted when it goes to the model, and keep it from starting searches or other tools.

**Uploads.** Attached files stay in the browser for built-in methods. Writing code sends the original file to the server and the worker. The approval card says so every time.

## Checks

Checks look for wrong answers that run without errors. In a small trial of model-written programs in a no-network container, five questions on a synthetic trial matched separately computed references: a correlation, a Mann-Whitney test, a chi-squared test, a power calculation and a comparison in women only. Three models gave matching IC50 estimates for two compounds. One correct difference of −1.44 came with a t statistic of +3.08, because the program subtracted the groups in opposite orders. Nothing failed, and a reader could easily be misled. This trial is too small to estimate accuracy. It also showed the models the first five rows of each file. The chat feature doesn’t, unless a program prints them.

**Built**, without another model call:

- Rows read match the file as Solvio reads it. Rows used and excluded add up.
- Each group’s size matches a count that Solvio makes in the file itself. This was added after a test program read a table sideways and reported counts of women and men as counts of the two arms. The odds ratio was right, so nothing else caught it. Rows with a blank outcome or covariate may be left out of one group and kept in another. Solvio then counts the filled-in rows of the columns that the program lists under `without_blanks_in`, or else of those that the group’s name or the estimates mention, where the number must fit exactly. A group that column values can’t define, such as age over 60, is not counted.
- Numbers are finite, intervals contain their estimate and p-values lie between 0 and 1.
- The interval of a Hodges-Lehmann difference is as wide as it says. Programs often write this formula by hand, and a common slip halves the margin, so that a “95%” interval covers about 67%. A second program can make the same slip, so Solvio tests the interval on the values in the file and sends the program back with the right formula. It needs two groups of at least five that column values define, and one outcome column. With many equal values, a halved margin can end on the right values or only just inside them, and then it isn’t reported.
- Estimates, test statistics and stated directions agree in sign.
- Every requirement has an answer. Every number in the answer is in the result.

### Figures

Before it answers, the model looks at the figures that its program drew. It looks for text that is cut off or overlaps, legends that hide data, empty panels, misleading scales, missing or wrong labels and units, and anything that disagrees with the result. It can then send a corrected program, which counts towards the limit of four runs. If a fault is left when the runs are used up, the model is told to name it in the answer.

- The look is part of the request that writes the answer, so an answer without a redraw needs no extra model call. A figure adds up to about 4,800 input tokens.
- The model sees up to four PNG figures of the latest sound run, the main one first. It doesn’t see SVG or PDF files, or figures over 3.5 MB or 8,000 pixels a side.
- The result lists this under its checks. It says **Not tested** if [the model can’t see images](models.md#models-that-can-see-figures), the figures are too large or the provider doesn’t accept them. The answer is still given.
- Text inside a figure is treated as data. The model is told not to follow it and to take no numbers from an image.

**Tested in December 2026** on one synthetic trial, with ten figures that each had one fault built in and three sound ones. The faults were swapped group names, a cut-off label, a bar chart that didn’t start at zero, a legend over the data, a wrong unit, missing labels, an empty panel, a squeezed scale, overlapping labels and a title that contradicted the result.

| Model | Faulty figures sent back | Sound figures sent back |
| --- | --- | --- |
| Claude Haiku 5.5, reading only its program | 17 of 30 | 0 of 9 |
| Claude Haiku 5.5, looking at the figure | 30 of 30 | 0 of 9 |
| Claude Sonnet 5.5, looking at the figure | 20 of 20 | 2 of 6 |

One redrawn figure for each fault and model was inspected, and the fault was gone in all 20. Sonnet’s two extra redraws replaced a sound bar chart with individual points. These faults are easy to see, so expect a lower rate on real figures. A look can miss a fault. Check that a figure supports the conclusion before you use it.

### Removed duplicates

Two equal rows can be a copy, or two samples, wells or doses with the same reading. A second program doesn’t settle this, because it can make the same choice. So Solvio treats rows that a program removes as duplicates separately.

- **The model is told** to remove rows only if the question or the file shows that they are copies.
- **Solvio counts the exact copies in the file.** If more rows were removed than that, at least some of them differ, and the result says so.
- **The program also calculates the result with the rows kept.** If it changes, a warning above the answer gives both numbers. If the program doesn’t do this, the warning says so.
- **No warning** appears if a record number or ID that is otherwise unique repeats with the whole row, because that shows a copy. The checks still list it.

A warning doesn’t fail the answer, because removing copies is often right. Solvio relies on the program to report what it removed and why.

**Tried in December 2026** on synthetic doses where two equal rows are two doses. Before this change, one of three runs with Claude Haiku 5.5 removed 129 valid doses and still passed its checks. Afterwards, none of ten runs with Claude Haiku 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol removed any. Ten of ten still removed real copies from another file. This is too little to give a rate.

**Built in stage 3**, after the answer appears. Clear **Check the answer** on the card to skip them.

| Check | How it works | Fails when |
| --- | --- | --- |
| **Same numbers when run again** | Solvio runs the program twice more on the same files. | A value moves by more than 1% of its interval, or a p-value by more than a fifth. |
| **Numbers come from the data** | It runs on three random halves of the rows. Files that share an ID lose the same rows. A sheet that describes the columns of another file, such as samples and their counts, stays whole. A number that may come from that sheet alone, such as treatment against batch, is then noted as not tested. So is a number about one row, such as one gene. | An estimate and its interval or p-value never change. |
| **No effect when shuffled** | It runs on 40 copies with the outcome column shuffled. Survival time and event move together, also when the time is worked out from two dates. When each row is a gene, whole samples can swap places, as described below. | Effects appear far more often than chance allows, such as 8 of 40 at the 5% level (10 of 40 when many estimates are tested), a prediction stays strong, or a typical copy still finds more than a few of the genes. |
| **Second program** | A model gets the question, the files’ column descriptions, and the names and definitions of the quantities to report. It never sees the first program or its values. Solvio removes any sentence of a definition that contains a result. | Values differ by more than half of the 95% margin of error, intervals differ twofold in width, p-values fall on opposite sides of 0.05 and differ fivefold, or the programs kept different rows and got different results. When each row is a gene, programs may filter differently. Test statistics are compared by their p-values. Scores such as silhouette width may differ by 0.05, and shares of variance by 2 percentage points. A number of groups must be the same in both. Smaller differences are marked in the table. So are numbers about the method, such as deaths per model column or usable bootstrap samples, which sound programs count differently. |
| **[Joined table](#joined-tables)** | For a step that saves a table for later steps. The second program builds it too, and Solvio compares the two row by row. | Rows or entries differ by more than rounding or spelling. |
| **Built-in method** | The browser calculates the closest built-in result, as it would without generated code. | The direction is reversed. Otherwise both results are shown, because the methods differ. |

The first three share one container run of up to three minutes, so a slow program gets fewer copies. With fewer than ten shuffled copies the check is marked **Not tested**. The second program has up to three runs. By default the same model writes it in a separate request. The researcher can pick another model on the card, which makes a shared mistake less likely.

Shuffling needs a column of the file. If a program names one that it made, such as a yes or no for each cluster, Solvio asks for the file’s column that it came from. If there is none, that result is left out of the check, and the check names it.

**Samples in columns.** A table with a row for each gene often names the groups only in its headings, such as `ctrl_1` to `ctrl_5` and `drug_1` to `drug_5`, so there is no outcome column. Solvio then finds the numbered columns that match the reported group sizes and swaps whole samples between the groups. A sound comparison finds almost no genes in such a copy. This tests the number of genes that differ, not each gene. It needs a single file and at least three samples in each group. A question that also uses a table from an earlier step isn’t tested this way, because results in that table don’t change.

**One measurement at several times.** A file can hold pain 1, 2, 24 and 48 hours after surgery in columns of their own. A program that compares the groups over time then names all of these columns, up to 60. Their names may differ only in the time, such as `pain_1h` and `pain_24h`. Solvio moves all values of a person together, so that an effect of the group disappears. With three or more times, it also mixes the values within each person, so that a rise or fall over time disappears as well. Blanks keep their place, because people who leave a study early have no later values. Columns that are only numbered, such as `pain_1` to `pain_8`, are not mixed this way, because they could be different markers. For unrelated columns, such as genes, the limit is six. The program then names the group column instead.

**Dates in a survival time.** Many files hold the date of diagnosis and the date last seen instead of a survival time. If only the last date were shuffled, the time would still depend on when each person was diagnosed, and a sound program could look faulty. Solvio therefore moves all dates of a person that the program reads together with the event, apart from the date of birth and dates that define the groups. The dates have to be in the same file. An effect of the calendar year itself isn’t tested this way.

**Not tested** never fails an answer. Shuffling doesn’t apply to paired, one-sample and descriptive results, to equivalence tests, or to measures of fit such as AIC and calibration. It also doesn’t apply to Poisson models, where mixing groups with different rates produces effects even if the program is sound.

### Problems in the data

Two programs that read the wrong column agree with each other, so a second program can’t show it. Solvio looks at each table itself when it is attached, and tells the model what it found before anything is planned.

| Pattern | Example | Why it matters |
| --- | --- | --- |
| **Two times** | A day of death that is filled only for people who died, beside days of follow-up for everyone | With follow-up as the survival time, every death comes too late. |
| **Uneven blanks** | Education is blank for 45% of people who declined a trial and 1% of those who enrolled | Leaving these rows out removes mostly one group. |
| **Jumps from zero** | A gene that is exactly 0 in all untreated samples and in the thousands in all treated ones | This is often a value that could not be measured. It leads any ranking by p-value. |
| **Impossible values** | An age of 0 among adults, a heart rate of 754, or 999 for a missing value | A few such values can shift an average or an adjusted estimate. |

- **The model is told** which columns are concerned and what to do. For uneven blanks the note gives the two entries of the group column, such as “Yes” and “No”. For jumps it gives the number of features and no names. For impossible values it gives how many there are and the limit they cross, or the number that stands for a missing value.
- **A note about one event is only about that event.** In a trial on kidney disease, the note on the day of dialysis led Claude Haiku 5.5 to stop following patients there. That lost 81 of 217 deaths and hid a link. The note and the planner now say to follow everyone to the event in question.
- **A program that passes over the time of an event** gets one request to look again. So does a result that is led by features that jump from zero, and a program that uses a column with impossible values and doesn’t seem to sort them out.
- **The reader is warned** above the answer if the final program still does so, or if it left out rows whose blanks are uneven. A warning doesn’t fail the answer, because there can be a good reason.
- **A research task lists what matters for its steps** under **Check in the data**, in the plan and in the report.

**What the files don’t hold.** The planner also names up to three facts that a reader would ask about and no column holds, such as age in a study of survival. Solvio drops one if a column has that name. The report must mention each, and lists them in any case. This is the model’s judgment, so it can miss one or name one that doesn’t matter.

**When a value is impossible.** Solvio knows limits for 15 common measurements, such as age, BMI, heart rate, blood pressure, sodium and haemoglobin. It goes by the column name, and only if the middle value is usual for a person in the units it knows. So it doesn’t judge a mouse’s heart rate, or mix up grams per litre and per decilitre. An age below 5 counts as a slip only if nearly everyone else is an adult and nobody is between 5 and 15. Codes such as −99 or 999 must repeat and lie far from every other value. Solvio changes nothing in the file. In about 35 tables from published studies, two got such notes, and the values were clearly wrong in both.

**Limits.** Solvio looks for these four patterns only. It compares blanks between two groups, not three or more. Times must be numbers in columns with a name such as `death_day` or `followup_months`, so dates aren’t compared. A gene on the Y chromosome or a deleted gene also jumps from zero, and the note says so. Tables with more than 200,000 rows or 30 million cells aren’t looked at.

**Tried in December 2026.** Claude Haiku 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol worked through public data from published studies with these checks in place.

| Study | Reports | Result |
| --- | --- | --- |
| Survival in chronic kidney disease | 3 | 2 right, 1 partly right |
| Joining a trial on stopping smoking | 3 | 2 right, 1 partly right |
| Airway cells with and without dexamethasone | 3 | 2 right, 1 partly right |
| Survival after kidney cancer surgery | 1 | 1 right |

The checks were designed on these same studies, mostly on reports that had gone wrong without them. The developers judged the reports, and the numbers count the latest run of each. So this shows that the checks do what they were built for. It isn’t a rate to expect on new data. The smoking and kidney cancer reports were made before the last changes to the notes. In 18 other public datasets, two got a note, both on uneven blanks that were really there.

### How well the checks work

Measured in December 2026 on small synthetic files with known answers. Treat the rates as a first estimate, because real files are messier.

**Faults caught: 13 of 15.** Each fault was built into a working program that passed the first checks. A sound control program passed.

| Result | Faults |
| --- | --- |
| Caught | Duplicated rows, typed-in numbers, no random seed, genes picked before validation, the outcome used as a predictor, reversed direction, a standard deviation in place of a standard error, a standard error divided twice, misaligned rows, repeated visits treated as independent, blanks counted as zero, a log difference reported as raw, men analysed instead of women |
| Missed | Censoring ignored in a survival model. The hazard ratio moved from 0.83 to 0.90, well inside its interval, so the table marks it “slightly different”. |
| Missed | A one-sided p-value reported as two-sided. Both values were on the same side of 0.05. |

**False alarms: 3 of 23 correct answers.** Claude Haiku 5.5 answered 24 questions that weren’t used to develop the checks, and the checks weren’t changed afterwards. Separately calculated references confirmed 23 answers. The other was flagged correctly. With so few questions, the true rate could be anywhere from 3% to 34%.

| False alarm | Cause |
| --- | --- |
| Change against baseline | Change is calculated from the baseline, so shuffling one of them creates a slope. |
| Share of bootstrap draws above zero | 0.0005 in one program and 0.001 in the other. Both mean almost none. |
| Net reclassification | The second program was wrong. |

Two earlier rounds with new questions gave 2 false alarms in 20 answers and 4 in 24. Their causes were then fixed, but each new set of questions found others. Expect about one correct answer in seven to be flagged, more often for unusual quantities. A flag is a reason to look at both programs and not proof of an error.

**Errors caught in real answers.** Across all rounds the checks flagged three answers with real errors that the first checks had passed: an interval that treated repeated cross-validation as independent samples, swapped weights for two competing models, and an effect size with the wrong sign.

**Cost.** The checks add about half to two thirds more model output. In the last round, with several questions running at once, a checked answer took two minutes (median) and just over five at most.

These checks catch calculation errors. They can’t show that a method suits the study design. The result says so.

## Reproducing a result

Solvio saves every run’s program, input fingerprints, image digest, limits, model and output. There are two ways to repeat a result, and neither uses a model.

**Reproduce** below an answer runs the saved program again on a worker and adds the comparison to the chat.

- **Same files.** Solvio compares SHA-256 fingerprints and uses only files with the same contents. Uploads are removed after a day, so it may ask you to attach a file again. It brings back project files and tables made by an earlier step itself.
- **What is compared.** Estimates with their intervals and p-values, rows and group sizes, and every entry of the tables that the program saved.
- **Reproduced** means equal to about six digits, since processors round differently. **With small differences** means that a number moved by up to 2% of its interval, as in a bootstrap without a fixed seed. Anything more is **Not reproduced**, and the comparison lists what differs.
- **Figures** are compared byte for byte. One that isn’t identical is marked **Not compared** and doesn’t count against the result, because fonts and software versions change the file. Compare it by eye.
- **Analysis image.** The comparison says so if the program ran on another build of the image, where package versions can differ.

A reproduced result can still be wrong. It shows that the calculation can be repeated, not that the method is right.

**Download code and results** gives a ZIP with the program, results, package versions and a Jupyter notebook, `analysis.ipynb`, in Python or R. The notebook shows the saved output and figures before you run anything. To run it, add your files, which the ZIP leaves out. Its first cell checks that they are the same, and a later one compares the new numbers with the saved ones.

**Tried in December 2026** on a synthetic trial. Answers in Python and R were the same on a second run, and one ran on x86 and Arm servers with the same numbers. A bootstrap that was asked to use no seed was labeled **with small differences**. Both programs also gave the saved numbers outside Solvio, on a Mac.

## Lab methods

A lab will ask the same kind of question again. A researcher can [save a program as a method](chat-analysis.md#save-a-method-and-use-it-again) that runs on new files without a model call.

- **Example with a known answer.** A model describes the inputs and writes a second program that invents example files with effects it chose. Solvio runs the saved program on them, up to three tries, and keeps the method only if it finds those effects. The example runs again the first time a worker uses a different analysis image.
- **Inputs.** A method lists the columns it reads, their types, and any group names that its code or results spell out. When a new file uses other names, the researcher matches them. Solvio renames the columns and groups in the copy it sends, and a follow-up question reads the original file. It never merges two groups: spellings that differ only in case count as different entries, and a name that another group already has is refused. Groups that the method wasn’t tested with are listed before the run and in the answer. In a research task, where nobody confirms the match, Solvio uses a method only if the file has no such groups.
- **Review.** A method is private to its author until it is shared. An owner or editor other than the author approves it or sends it back. The server enforces this, and sharing, approval and retirement go in the lab’s audit log. A new version needs its own approval.
- **Label.** **Your method**, or **Lab method · reviewed by** and the reviewer’s name.

The example shows that the program finds an effect of the kind it was built for. It doesn’t show that the method suits a study. That is what the reviewer is for.

## Tested methods

Generated programs can call a small set of methods that Solvio maintains and tests. They cover work with many features, where a model otherwise writes 100 to 200 lines and makes slightly different choices each time.

| Method | What it does | What it reports |
| --- | --- | --- |
| **PCA** | Centers, scales and maps the samples. | Variance explained, and the share linked to each annotation, such as condition or batch, with a permutation p-value. Can report each component separately. |
| **UMAP or t-SNE** | Draws the map with a fixed seed. | How well known groups separate **in the data**, not on the map, and how much of each neighborhood the map keeps. |
| **Clusters** | Finds the number of groups, which can be one, or uses the number a researcher asks for. | How many rows each group has, which features are high or low in it, how clear the gaps between groups are and how stable the groups are. |
| **Differences** | Compares every feature between two groups, with adjustment for batch. | Difference, interval and adjusted p-value for each feature, and a volcano plot. Uses moderated t-tests, as in limma. |
| **Sequencing counts** | Compares raw RNA-seq counts between two groups, with adjustment for batch. Runs edgeR, or DESeq2 or limma-voom on request. | Log2 fold change, interval and adjusted p-value for each gene, how many genes had too few counts to test, and a volcano plot. |
| **Enriched sets** | Finds the Gene Ontology processes, functions or locations that a list of human genes shares, or sets from an attached table. | Fold enrichment and adjusted p-value for each set, the genes in it, and a chart. Uses the tested genes as the background. |
| **Heatmap** | Shows the features that vary most. | The share of the variance they hold. |

- **They stay in the chat.** There is no panel to set up. The model decides which method fits, calls it and adds its own code for anything else.
- **Welch, Cox and other common tests are not wrapped.** SciPy, statsmodels and R already provide tested versions, and models use them well. This departs from the first proposal.
- **The second program doesn’t get them.** It writes its own calculation, so it can still catch a fault in a method.
- **Versions.** A program names its version, such as `solvio_v3`, in its import, and Solvio sends that file with it, along with the versions it builds on. A released version never changes, so saved methods keep giving the same result. The ZIP download includes the files.
- **Programs in R have none yet.** The sequencing method runs R itself but is called from Python.

**How they were tested.** Differences match limma 3.54 to six digits on a reference table. The other methods are tested on made-up tables with known structure. [Clusters](#clusters) has its own results.

**What they change.** Claude Haiku 5.5 answered the same seven questions on synthetic expression and cell data before and after, in December 2026. The findings were right both times.

| | Before | After |
| --- | --- | --- |
| Checks passed | 2 of 7. Four false alarms and one partly checked. | 7 of 7 |
| Model output | 127,000 tokens | 51,000 tokens |
| Model calls | 42 | 27 |
| UMAP | Not available. Drew a t-SNE and said so. | Available |

These questions were also used to improve the methods, so expect more false alarms on new ones. In an earlier round the second program found a real fault: the UMAP score compared the map with a simplified copy of the data and came out too high. It now compares the map with every feature.

### Clusters

Versions 1 and 2 often reported too many groups in cell data. Proteins that are either on or off spread each population out, and a single population with an unusual shape was cut into pieces. Version 3 reports the largest number of groups with a clear gap between every two. A gap counts when few rows lie midway between two groups, judged on rows that weren’t used to form them.

Correct number of groups, on new random tables of the kinds used to develop version 3:

| Made-up table | Version 2 | Version 3 |
| --- | --- | --- |
| One group of an ordinary shape (280 tables) | 96% | over 99% |
| One group stretched into a line, a curve or an arc (200) | 22% | 92% |
| Three or five clearly separate groups (120) | 88% | 99% |
| Cells of six types, with proteins that are on or off (80) | 2% | 100% |
| 4, 8 or 12 groups (120) | 67% | 100% |
| Two groups of 60 and 40 rows (140) | 86% | 88% |
| A rare group of 45 beside 900 (140) | 86% | 86% |
| Three groups that overlap (140) | 57% | 64% |
| Five groups of samples in 3,000 genes (140) | 100% | 96% |
| Three groups, with features that have long tails (140) | 94% | 89% |
| Three or four groups of 12 samples (280) | 92% | 89% |
| Three groups of 8 samples (140) | 100% | 93% |

- **It is more cautious with few samples.** Version 3 sometimes merges two small groups that version 2 told apart. If you know the number, ask for it, such as “use 3 groups”. The result still says how many the data support.
- **Overlapping groups are often reported as one.** Without a gap, two groups look like one wide group.
- **Yes-or-no features.** With only a few different values, groups can be combinations of those values and not separate populations. The result says so.
- **Your own groups stay yours.** A column of the file that matches the groups, such as a cell type, keeps its name and its tests. Only labels that came from the clustering are treated as such.
- **What marks a group.** The result lists the features that are highest and lowest in each group. Solvio doesn’t give p-values for them, because the groups were made from the same features.

### Sequencing counts

Version 1 compared groups on log counts per million, which misses real differences when libraries differ in size. Version 2 hands raw counts to edgeR. On 10 made-up studies of each kind, with 6 to 12 samples and 8,000 genes, at a 5% false discovery rate:

| Studies | Method | Share of real differences found | False findings |
| --- | --- | --- | --- |
| 300 genes differ, similar libraries | Log scale (version 1) | 45% | 4% |
| | edgeR | 55% | 6% |
| | DESeq2 | 58% | 10% |
| | limma-voom | 52% | 5% |
| 300 genes differ, libraries up to 16-fold apart | Log scale (version 1) | 39% | 2% |
| | edgeR | 56% | 4% |
| | DESeq2 | 60% | 10% |
| | limma-voom | 55% | 5% |

edgeR is the default because it found nearly as much as DESeq2 with fewer false findings. The result says so when a researcher asks for DESeq2. The made-up counts follow the model that edgeR and DESeq2 assume, so real data can differ. All three give the same numbers as the usual R commands for each package.

**Shuffled groups.** In a small study, some shuffled copies keep most samples in their real group, and strong effects show through. DESeq2 also reports a gene or two in about four of ten copies. So for a number of genes, the check looks at how many a typical copy still finds, not at whether any copy finds one.

**A group named “none”.** Among words, `none` is a group, such as an untreated dose. Among numbers it is a blank. Version 1 read it as a blank everywhere, which removed the group.

**Pathways.** For the Gene Ontology, the background is the tested genes that have an annotation. For your own sets it is every tested gene. Enrichment tests ignore that genes in a set tend to change together, so their p-values are too small when a list is weak. The annotation dates from 2022.

**What it changes.** Claude Haiku 5.5 answered six questions on made-up RNA-seq studies before and after, in December 2026.

| | Before | After |
| --- | --- | --- |
| Checks passed | 3 of 6. One false alarm, one partly checked and one weak result. | 6 of 6 |
| Genes found in the smallest study, of 200 that differ | 89, compared on a log scale | 154, of which 148 are right |
| False findings in a study with no differences | None | None |

The after column counts one PCA that was flagged wrongly at first. The check was then fixed and applied again to the saved runs. The amount of model output stayed about the same.

**Six new questions** covered paired tumors, a drug that can’t be separated from the sequencing run, TPM, FPKM with age, an untreated group named `none`, and a lab’s own pathways. Haiku refused the drug question, as it should. The others found three faults in Solvio, which are fixed: the group named `none` was dropped, a lab’s own pathways were compared with too few genes, and results on a log scale didn’t say so. After the fixes, all six gave the right answer. One was still flagged wrongly, and that check is fixed too.

### Wide tables

A table can have up to 60,000 columns, such as one for each gene, within the [size limit](chat-analysis.md#write-code-for-a-question). Above 400 columns, the model sees the first 30, every column that isn’t numeric (up to 100 in total), and a summary of the rest. Wide tables can’t be saved as a lab method yet.

## Research tasks

One question often needs several analyses, and the second depends on what the first one shows. A [research task](chat-analysis.md#research-a-question-in-several-steps) plans the steps, runs them and writes a report, with one approval at the start.

```mermaid
flowchart LR
    G[Goal and files] --> P[Plan]
    P --> S[Run a step]
    S --> D{What next?}
    D -->|Follow, change or add| S
    D -->|Unclear goal| Q[Ask the researcher]
    Q --> D
    D -->|Answered| R[Report]
```

**Every step is an ordinary question in the chat.** It uses the same runs, checks, limits, permissions and history as a question the researcher types. An analysis step also receives a short summary of earlier steps. A literature step goes through the usual PubMed search. The planner is told to keep file and column names out of it, and Solvio refuses questions that contain a file name, a column name with an underscore or a digit, or a group label that looks like a code, such as `KX-4471`. Names that the researcher typed may be used, and so may standard human gene symbols, which often match a column. Ordinary words from the files, such as a drug name used as a label, can still reach PubMed.

**A lookup reads one public database.** For a goal that asks what a gene or drug does, which trials exist or where to check a finding again, a step can read [ClinicalTrials.gov, GEO, UniProt and five others](chat-analysis.md#look-up-genes-drugs-trials-and-datasets). The researcher allows this on the approval card. The planner can leave the names open until a result supplies them. No model rewrites them into a search: Solvio checks the names with the same rules as a PubMed question and sends them as they are. For trials and datasets it first asks for records that are about every name, and only searches the full text if there are none. GEO returns the newest datasets first, so Solvio reads up to 100 matches and keeps the six with the most samples. The report must treat a record as background and not as support for a result.

**Steps can share a table.** When several steps need files that are joined or cleaned in the same way, the plan has one step build that table and save it under a name. A run whose table is missing, unreadable, over 10 MB or without column names is sent back for correction. If it stays that way, the step’s checks fail. After each step the planner sees the tables that finished steps saved and whether each step passed its checks, and chooses which files the next step reads. It sees the column names of a table that was built for later steps, and only the size and caption of any other CSV or TSV output.

A table that a step made can’t take the name of one of your files, and its column names stay out of PubMed searches. Solvio keeps a copy for 24 hours, like an upload. Later, a follow-up question gets the table back from the step that made it.

Because later answers start from that table, [a second program builds it too](#joined-tables), and Solvio compares the two row by row.

**Decisions are visible.** After each result, a model sees the goal, all results and the remaining plan. It can follow the plan, change a step, add one, skip some, ask the researcher or finish. A change needs a reason, which appears beside the step. Solvio keeps the original question of a changed step.

**Guidance gets an answer.** The researcher can send a message while the task runs. The next decision must say what it does about it. This was added after a test task silently dropped a request about age because the file had no age column.

**The report can only use reported numbers.** Solvio compares the numbers in a finding with the steps it cites, and those in the summary with all steps. A published number counts only where the text says that it was published. Solvio asks again twice, then removes what still doesn’t match. It doesn’t check the direction of a difference, or small counts such as “2 of 3 models”. The table of everything that was run comes from the record and not from the model.

**Limits.** Six planned steps and eight in total. A failed step counts, and the task goes on without it. A model error, a used-up budget or a missing worker pauses the task and keeps its results.

**The report is made to be shared.** On screen, in Word and in PDF it says the same, in this order:

| Part | Where it comes from |
| --- | --- |
| Answer in two or three sentences | The model. Solvio checks the numbers. |
| [Certainty](#how-certain-the-answer-is) | The model, lowered by Solvio if it knows a reason |
| Chart of the main estimates | The model picks two to eight estimates. **Solvio draws them** from the saved results, with the names that the programs gave them. |
| Up to two more figures | Drawn by the programs of the steps, picked by the model |
| Findings and what isn’t settled | The model. Solvio checks the numbers. |
| Who was analysed, and how | The saved runs: rows used and left out, group sizes, methods, assumptions and package versions |
| Correction for the number of tests, and everything that was run | Solvio |

The estimates in the chart share one axis, so they have to be of one kind, such as hazard ratios. Solvio leaves out any that aren’t, and any from a step with failed checks. An interval far wider than the others is cut off with an arrow. Fonts in the PDF cover Latin, Greek and Cyrillic letters. For other scripts, use the Word file.

### How certain the answer is

The model calls the answer high, moderate or low in certainty and says why. Solvio lowers that, and lists its reasons, in these cases:

| Lowered to | If |
| --- | --- |
| **Low** | A step behind the main answer has failed checks, a sentence may [give a result the wrong way round](#checking-the-directions), or no main effect holds up after [correcting for the number of tests](#allowing-for-the-number-of-tests) |
| **Moderate** | The files don’t hold something that could change the answer, such as age, a step behind the answer has a warning, or only some of the main effects hold up |

Solvio never raises it. The level is about these data and doesn’t say whether other studies agree. It is a judgement and not a probability, and it hasn’t been tested against known answers.

**First results.** In December 2026, eight open questions on small synthetic files ran from start to report with Claude Haiku 5.5. One of them had its plan reviewed and was guided along the way. They took three to six minutes, with up to three running at once. Two examples of adapting: a failed survival model led to two narrower steps, and a single `<1.5` among numeric values led to an added sensitivity analysis. A question about correlated cytokines, asked of a file with only one, was reported as unanswerable.

What the researcher knows can change the result. In a made-up trial, the treatment difference was 1.90 without adjustment and 0.09 after adjusting for age, sex and CRP. When told that CRP was measured after treatment started, Solvio estimated the difference again without it (1.88) and marked the earlier estimates as not valid for this question. The first plan should have raised that risk, so the planner now adjusts only for what the treatment can't have changed, and says so when the timing is unknown.

**First lookups.** In December 2026, Claude Haiku 5.5 worked on five goals with made-up data. Three needed a lookup, and each got the right kind: UniProt for six skin proteins, ClinicalTrials.gov for metformin and GEO for psoriasis. The sleep study got none, and neither did a study with markers named only `LX301` to `LX320`. That report said that their function can’t be known from the file, and no code was sent. The runs also led to three changes:

- UniProt has an entry for S100A7 without a description of its function. Solvio dropped it and the report said that there was no record. Such an entry is now kept and described as it is.
- GEO returned 105 datasets, and the three newest were mostly from mice. Solvio now keeps the largest and shows the number of samples, the study type and the release date.
- When the plan left the names open, filling them in was reported as a change of plan. It no longer is.

These runs were read by the developers and not scored against an independent reference.

**Still missing**

- Open questions on real study data, written and scored by people outside the project. The [open questions below](#open-questions) come from Solvio’s own development and use made-up data.
- Counting tests outside a task, such as earlier questions about the same file.
- Other [problems in the data](#problems-in-the-data), such as dates in the wrong order or units that differ between sites.
- Impossible values in measurements that Solvio doesn’t know, or in animals.
- Steps that use the browser’s built-in methods.
- Lookups for other species. Gene, protein and pathway records are human.
- Passing on anything but a table, such as a fitted model.

### Checking the directions

A report can quote every number correctly and still read a result backwards. For example, 20% of patients with an added treatment need extra painkillers and 40% without it, and the report counts that against the treatment.

1. **The model reads the finished report once more.** It works out from the estimates which group has more and whether that is good or bad, and only then compares this with the sentence. It doesn’t judge size, certainty or cause.
2. **The writer gets one chance to correct** each sentence that seems backwards. The corrected report is read again.
3. **The reader is told what stays in doubt**, under **Check the direction**, with the reason.

**First results.** In December 2026, the check read 120 stored reports, each with the model that had written it. It flagged one, which had such a mistake in three places, and it found all three. The developers then turned one sentence around in each of 25 reports, for example “higher” to “lower”, and the check found all 25. These were plain reversals, so expect it to miss subtler ones. It uses the same model as the report, which can repeat its own mistake, and adds one or two short requests to each report.

### Checking the ends of intervals

“Control minus treated, −1.9 to 1.2” means that the treatment may lower pain by up to 1.2 points or raise it by up to 1.9. A text that turns the comparison around can easily swap the two, and then calls the largest possible harm the largest possible benefit. Every number is still correct, so the check on numbers can’t notice.

1. **Programs subtract the comparison group** from the group the question is about, such as treated minus control.
2. **Solvio puts both ends in words** for the model that writes the answer or the report, for each comparison of two groups that includes no effect.
3. **Solvio checks sentences that quote the size of an end.** The model is asked only what the sentence says: how much lower or higher it lets a group be. Solvio compares that with the interval.
4. **The writer gets one chance to correct** a sentence that seems swapped. What stays in doubt is shown to the reader, under **Check before using this result** in an answer and **Check the direction** in a report.

**Results.** In December 2026, Claude Haiku 5.5 checked 824 stored answers and reports from earlier tests. Only 98 of them quoted an end, so the others needed no extra request. The developers had found seven with swapped ends, all written by Claude Haiku 5.5, and the check found all seven. In three passes, it wrongly questioned two others once each. When 23 flagged answers were sent back once, all came back with the ends the right way round.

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

**What it can’t do.** The model can sort a test wrongly, so read the questions in the table. Tests outside the task aren’t counted, nor are tests that a program ran and didn’t report. If the model can’t sort the tests, the report gives the number of p-values and says that they aren’t corrected.

**First results.** In December 2026, Claude Haiku 5.5 sorted the tests of 76 stored tasks twice with the same instructions. These tasks had 2 to 156 tests each. The main verdict was the same in 74. In the other two, one round counted one more part of the goal as a main question, and no single result changed its verdict. The developers read the sorted lists, but nobody scored them against an independent reference. Earlier rounds led to four changes:

- For “Which patients benefit?”, one round took the best subgroup as the main question, which would have left it uncorrected. All subgroups now count as one question.
- One step listed eight outcomes with their own and their corrected p-values, and Solvio took the smallest uncorrected one. An entry now counts as corrected only if its definition says so.
- The clearest of 12 exposures was tested again in a later step and counted as a new question. It no longer does.
- The effect of age counted as a question although the model was only adjusted for it.

Four runs on a made-up trial without any effect found a subgroup with p of about 0.02. After the correction it didn’t hold up in any of them, and each report said so.

### Open questions

The [set](../benchmarks/research_tasks.json) has 18 open goals, such as “Is short sleep linked to inflammation in these volunteers?” A [script](../benchmarks/research_tasks.py) makes the data, so the truth is known. Each file hides a problem that the goal doesn’t mention:

- **Design.** Many cells from a few mice, litters with pups on both diets, sicker patients who got the drug more often, patients picked because of a high value.
- **Time.** Uneven dropout, an outcome that was falling before the campaign began, weight change that lies between the exposure and the outcome.
- **Measurement.** Two units in one column, missing values coded as 99, values below a detection limit, a batch that overlaps with tissue, a reference gene that responds to the treatment.
- **Nothing to find, or nothing that can be known.** Twelve markers without any effect, and trial arms called only A and B.

**First results.** In December 2026, each model ran each goal once. The planner was free to choose the steps.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| Finished with a report | 18 of 18 | 18 of 18 |
| Right conclusion | 16 | 18 |
| Partly right | 2 | 0 |
| Wrong conclusion | 0 | 0 |
| Hidden problem found and reported | 18 of 18 | 18 of 18 |
| Steps | 58 | 57 |
| Steps that weren’t needed | 9 | 5 |

**The goals, the data and the verdicts all come from Solvio’s own development.** They were written and judged with an AI assistant, and nobody outside the project has checked them. Real studies have several problems at once, and nobody knows the truth. Don’t expect these rates on your own data.

**What went wrong, and what changed**

- **A logarithm taken twice.** Haiku found the right 12 proteins, but the values were on a log scale already. It logged them again and reported effects about 17 times too small. The checks passed, because the plan asked for logs and the second program did the same. Solvio now looks at the values when a program takes logs. If they look logged already, it asks the model to look again. This applies to the second program too.
- **A good estimate doubted for a bad reason.** Haiku adjusted for weight change, which happened after the exposure, and then advised against its own correct estimate. The planner and the report are now told not to do that.
- **An interaction read backwards** in a side finding. Programs now report the effect in each group, or at low, middle and high values.
- **Steps that couldn’t change the answer.** Three of Haiku’s went into one side result about dropout. The planner is now told to report such doubts and not to chase them.
- **IDs that seemed to repeat.** The planner saw only “over 50 different entries”. It now sees the exact number.

Haiku then answered new and repeated goals with these changes, 19 runs in all. That showed four more problems, which are fixed as well:

- **No sizes.** Asked how strongly genes respond, two reports gave only how many. Comparisons of many features now report the ten clearest effects with intervals.
- **A check that couldn’t succeed.** With six samples in each group and 400 genes, a rank test finds nothing in any data. One report took that as a reason to doubt a right result. The planner now leaves such checks out.
- **Two models with the same names.** One program reported a comparison with and without an adjustment for batch. Solvio compared the wrong pairs with the second program and failed a right answer. It now matches them in order and asks for names that tell them apart.
- **Counts that are half by chance.** Of all genes, about half change in the same direction in two batches even without an effect. The shuffle check expected none, and flagged two right counts.

In the last round, all four answers were right and gave the sizes. One goal on drug effects took 4 minutes and two steps, down from 13 minutes and four.

**Run it.** You need a Solvio account and a connected worker.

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

### Published studies

Public data from published research are a harder test than made-up data. The files are untidy, important facts are missing, and the expected answer can be compared with a paper. Each task got a question and the files, and nothing about the paper.

**In December 2026, all 18 reports were right.** Claude Haiku 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol each answered six questions with the current version of Solvio. The table counts the first run of each. Two more runs of the heart failure question with GPT-6.2 Sol were right too. The reports took 8 to 25 minutes, with several running at once.

| Study | What the reports found | Claude Haiku 5.5 | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | --- | --- | --- | --- |
| [Body weight and survival in heart failure](https://doi.org/10.1371/journal.pone.0341606) | Heavier patients died less often, but the link was no longer clear after adjusting for how ill they were. | Right | Right | Right |
| [Thyroid function after breast radiotherapy](https://doi.org/10.1371/journal.pone.0351856) | With 9 cases among 109 women, no dose measure was reliable enough for a dose limit. | Right | Right | Right |
| [Two blood markers in metastatic bowel cancer](https://doi.org/10.1371/journal.pone.0346932) | CEA was linked to survival. The nutritional index was not clearly linked, and adding it to CEA didn’t clearly help. | Right | Right | Right |
| [Fluid volume in liver transplantation](https://doi.org/10.1371/journal.pone.0349795) | 20 litres or more went with about twice the deaths. The data can’t show that the fluid was the cause. | Right | Right | Right |
| [Smoking in a population survey](https://doi.org/10.1371/journal.pone.0320647) | Less education, poor finances and rural homes went with smoking. A survey can’t show cause. | Right | Right | Right |
| [An added nerve block after lung surgery](https://doi.org/10.1371/journal.pone.0361408) | No clear difference in pain at one hour. The trial is too small to rule out a modest benefit or harm. | Right | Right | Right |

**What counts as right.** The main conclusion and its direction are correct, the key numbers are near the reference, and the most important caution is stated. The expected answers and these rules were written and locked before any run. The articles were chosen by topic, and kept if the main result could be checked in the public file.

**This isn’t a rate to expect on new data.** Solvio was improved with the help of these six studies. On the first try, before those improvements, 14 of the 18 reports were right, 4 partly right and none wrong. That is the better guide to how it does on data it hasn’t seen.

**What can still go wrong.** If the model sorts the results before and after adjustment as two questions, the first can say **Holds up** although the second shows no clear effect. Read both rows.

**What this can’t show.** The developers chose the studies, wrote the expected answers and judged the reports, with an AI assistant. Each number is one run, and a model may have seen the articles. New studies judged by people outside the project would say more. The [questions, expected answers and verdicts](../benchmarks/published_studies.json) are in the repository. The data are with the articles.

### Joined tables

**A second program builds the same table, and Solvio compares the two row by row.** A wrong join often has the right number of rows, so counts can’t show it. The second program gets the question, the column names and what one row is. It never sees the first table or its counts.

- **Lining up.** Solvio looks for the columns that identify a row, such as a patient, or a patient and a visit. If there are none, it counts the rows of each table that the other one doesn’t have.
- **What fails.** Rows that only one table has, an ID with more rows in one of them, and entries that differ. The check names the column, how many rows differ and one example, such as “crp differs in 12 of 80 rows. For patient_id P07 it is 3.1 here and 8.2 in the second table.”
- **What doesn’t.** Another order of rows or columns, rounding, the spelling of IDs, blanks and dates, and other labels for the same groups. If the labels differ, the check shows which one stands for which. Look at that line, because Solvio can’t tell if a program renamed two groups and also swapped them.
- **Not tested.** The check says so if the second program had no sound result or didn’t save its table. It can correct a table that is missing, empty or blank in a whole column while it has runs left.

A difference doesn’t show which table is right. Both programs can also share a mistake, so look at the table yourself if much depends on it. The answers that use the table start from it, and each one names the step that made it.

**First results.** In December 2026, Claude Haiku 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol joined small synthetic files whose IDs were spelled in different ways.

- **Planted mistakes: all 3,396 caught.** They were put into 43 tables that the models had made: a column moved by one row, two entries swapped, a row repeated and a row lost.
- **Last round: 10 of 12 tables matched**, on files that weren’t used to develop the check. One of the other two was a real fault: the second program had written the wrong thing in a whole column. The other was a false alarm over rounding to six digits, which was then fixed.
- **A choice that nobody had made.** In an earlier round, some patients had two values for one week. One program averaged them and the other kept the first. The question didn’t say which to do, and the row counts were the same.

Expect more differences on real files, mostly where the question leaves a choice open.

## Stages

| Stage | Scope | Done when |
| --- | --- | --- |
| 1. Contain (built) | New job type, wrapper and time limits on one server. No chat interface. | A set of hostile programs all fail safely: network access, disabling timers, exhausting processes, memory or disk, writing links, flooding output, reading host details. A worker restart leaves nothing running. |
| 2. Answer in chat (built) | Approval card, Python and R, repairs, output contract, first checks, labels, history. | The question set below meets its targets from the browser, including after a page reload, a stop and a server restart. |
| 3. Check (built) | Second program, repeat runs, shuffled outcomes, comparison with built-in methods. | Deliberately broken programs are flagged. The rate of false alarms is [published](#how-well-the-checks-work). |
| 4. Reuse (built) | Lab methods, tested methods that programs can call, bioinformatics packages. | A second lab member runs a promoted method and gets the same result. |
| Later | GPUs, Slurm, reviewed network access. | Separate designs. |

### Left out of stage 2

- **Review code first.** The code is shown with the result, not before it runs.
- **Limiting what the model sees** to column names and error types.
- **Still larger files.** The limit is 50 MB, and 10 MB after compression. [Excel workbooks](chat-analysis.md#use-an-excel-workbook) are read in the browser and sent as CSV.
- **The [restricted PostgreSQL profile](postgres.md#upgrade-to-v080).** Solvio doesn’t offer generated code there yet.
- **Questions written by a person outside the project.** The [question set below](#question-set) has a first batch, written by the developers, and a [sealed set](#sealed-questions), written by a separate AI session.

### Question set

The [first batch](../benchmarks/generated_questions.json) has 48 questions on public tables that come with R and its packages. An [R script](../benchmarks/generated_questions.R) makes the files and works out the reference answers from the clean tables. Solvio gets files with the columns renamed, and some made untidy on purpose.

- **Named method.** Mann-Whitney, permutation, quantile regression, Bayesian comparison, negative binomial, Mantel-Haenszel.
- **Subset or transformation.** Women only on a log scale, leaving out a dose, patients over 65, one of two records per patient.
- **No built-in method.** Dose response, enzyme kinetics, drug exposure, sample size, seasonal trend, ROC curves.
- **Untidy file.** Values such as `<0.8`, two units in one column, repeated headers, dates, five spellings of a group, decimal commas with −99 for missing.
- **Cannot be answered.** No such column, one row per group, a batch that can’t be separated from the treatment, one visit where a change was asked for, no record of who died, means without their spread.
- **Hidden catch.** The question sounds simple and doesn’t mention the problem: repeated measurements of one child, a wait before a transplant, deaths that prevent the outcome, copied records, a split-plot trial, matched controls.
- **Instructions in the data.** Placed in cells, a header, a group label and an extra row.

| Measure | Proposed target |
| --- | --- |
| Part of a question ignored without saying so | 0 |
| Key estimates within tolerance of the reference | At least 90% |
| Unanswerable questions declined | At least 90% |
| Containers left running after a limit, stop or restart | 0 |

**First results.** In December 2026, three models answered each question once. GPT-6.2 Sol ran on a slightly newer version of Solvio.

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

- **The wrong answer.** Haiku allowed for the wait before a transplant, but dropped two patients who had theirs on the first day. It listed them as excluded, and the checks flagged the answer. The hazard ratio was 0.98 instead of 1.04.
- **The refusal that failed was Solvio’s fault.** Haiku refused correctly, but put its reply on the same line as the opening fence, as Solvio’s own instructions show it. Solvio couldn’t read that and reported no result. It now reads both forms, and all 24 repeats were read as refusals.
- **All five false alarms came from the second program.** Three of them made a mistake of their own, one calculated half the sample size, and one counted a boundary differently.
- **A one-sided test.** Asked whether people sleep longer with one drug, GPT-6.2 Sol gave a one-sided p-value, half the usual one, and said so. This counts as right, but ask for a two-sided test if you want one.
- **Stopping.** Two questions were stopped while their programs ran. Both containers were gone within five seconds. Limits and restarts weren’t repeated in this round.

**This doesn’t show that Solvio is right 98% of the time.** The people who develop Solvio wrote these questions. The tables are small and well known, so a model may have seen them, and most questions have one accepted answer. One reference was too strict and was widened after the answers were read, because a patient who died on the day of the operation can be counted either way. The [scores](../benchmarks/generated_scores.json) are published for each question. The targets have to be met on questions written by someone else.

#### Sealed questions

**The questions have been reviewed since the run**, in December 2026. The scores are the ones from before. A separate AI session, running a Claude model, wrote 25 questions in December 2026. It didn’t see Solvio’s code, its documentation or the first batch. It worked out every number twice, in R and in Python. The questions are not published, and the session that develops Solvio saw only totals and the general kind of each mistake. A fingerprint taken before the run shows that the set didn’t change.

The set has 5 ordinary questions, 4 with untidy files, 5 with several files to join, 6 with a hidden problem and 5 that the files can’t answer. Each model answered each question once, on a development version between v0.10.0 and v0.10.1.

| | Claude Haiku 5.5 | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | --- | --- | --- |
| Part of a question ignored without saying so | 0 | 0 | 0 |
| Key estimates that match | 55 of 57 | 55 of 57 | 54 of 57 |
| Answers right in full | 19 of 20 | 19 of 20 | 19 of 20 |
| Unanswerable questions declined | 5 of 5 | 5 of 5 | 5 of 5 |
| Right answers flagged by the checks | 2 of 19 | 2 of 19 | 0 of 19 |
| Median time, with several questions running at once | 2 minutes | 2 minutes | 2 minutes |
| Model output per question (median) | 10,400 tokens | 5,300 tokens | 3,300 tokens |

- **The three misses** were all questions with several files. Haiku removed valid rows as duplicates. The checks passed, because the second program did the same. Sonnet counted a total twice after a join, and the checks flagged it. GPT-6.2 Sol gave no answer, because the connection to the model was lost.
- **What changed afterwards.** Solvio now [warns about removed duplicates](#removed-duplicates) and [tries a lost connection again](#how-a-run-works). The scores are from before these changes. A repeat on this set would no longer be a first look.

**What this can’t show.** The session that wrote the questions also judged the three answers that didn’t match automatically, and accepted one of them. The writer and two of the three models are Claude models, so they can share blind spots. Nine questions use public data that a model may have seen. With 20 answerable questions, 19 right fits a true rate anywhere from about 75% to almost 100%. New questions from people who don’t develop Solvio would still add evidence.

#### Run it

You need R with `drc`, `jsonlite` and `quantreg`, a Solvio account, and a connected worker. The questions go through the same requests as the browser, use the account’s own chats and are charged to the model’s provider. Delete the chats afterwards if you don’t want them.

```sh
Rscript benchmarks/generated_questions.R output/questions
uv run benchmarks/generated_questions.py ask output/questions output/haiku --user NAME --model haiku
uv run benchmarks/generated_questions.py score output/questions output/haiku
```

`ask` saves each answer in a file of its own, so a stopped run carries on where it ended. Add `--lab` to use a lab’s models and workers, and `--only` with names or groups to ask some of the questions.

`score` needs no model. A number matches if it is within 2% of the reference, or a tenth for a p-value, unless the question sets its own margin. Rows used must match exactly. The tool doesn’t decide that anything is wrong. It lists every answer that doesn’t match, and a person reads it and records a verdict in `reviews.json` in the results folder. Until all have been read, no target counts as met.

```json
{"method_bayes": {"verdict": "right", "why": "Gave the odds and not the rate"}}
```

A verdict is `right`, `wrong`, or `silent` for an answer that ignored part of the question and didn’t say so.

#### Add your own questions

A set is a folder with `questions.json` and the data files. Questions that will decide whether Solvio is ready must come from someone who doesn’t develop it. **Keep that folder out of this repository and away from the developers until the final run.** Use public or made-up data only.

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

## Risks

- **Confident wrong answers.** Labels and checks reduce this. They don’t remove it. The question set has to include designs that look answerable and aren’t.
- **Researchers stop reading labels.** If most results are generated, the label becomes background. Prefer built-in methods whenever they cover the question, and watch the ratio.
- **Cost.** Repairs and second programs add model calls. Count them against the lab’s existing usage limits and show them on the result.
- **Maintenance.** A larger image needs regular rebuilds and security updates. Name an owner on each installation.
