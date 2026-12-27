# Generated analysis code (design draft)

**Status.** Stage 1 is built. [Administrators can enable it on a worker](lab-compute.md#allow-generated-code-on-a-worker) and run programs from the command line. Everything researchers would see in chat is still a proposal. This design extends the [container execution plan](chat-analysis.md#container-execution) and marks where it departs from it.

Solvio runs a fixed set of reviewed methods. When a question falls outside them, it now [says which part isn’t covered](chat-analysis.md#when-part-of-a-question-isnt-covered) instead of answering a different question. This design adds the next step. The model writes a Python or R program for the full question, runs it in an isolated container, fixes its own errors, and returns figures, tables, numbers and code in the chat.

## Decisions needed

| Question | Recommendation | Why |
| --- | --- | --- |
| What may the model see? | The program’s own printed output and errors, for public data only. Let a lab restrict this to column names and error types. | Without output the model can’t repair a failure or explain a result. This is a change. Planning sends no rows today, and printed output can contain values from the file. |
| What does the researcher approve? | One approval per question. It covers the files, destination, limits and number of attempts. Offer **Review code first** as an option. | Approving every repair would stall the work, and most researchers can’t judge a container program line by line. The current plan asks for a new approval after each material change. |
| Where does it run first? | **Decided.** A Solvio remote worker on one Linux server, CPU only, with standard Docker or Podman isolation. Public data only. | The worker already handles enrollment, leases, cancellation and reconnection. [gVisor](#gvisor-strongly-recommended) is strongly recommended and not required. |
| Who can use it first? | Selected workspaces, including personal ones, chosen by the administrator. Off by default. | Most questions start with a file dropped into a personal chat. Remote workers currently serve lab projects only. |

## What the researcher sees

> Fit a four-parameter logistic curve of viability on dose for each compound and report the IC50 with a 95% interval.

1. **Choose.** If a built-in method covers the whole question, Solvio runs it as it does today. If one covers part of it, the card offers **Run this analysis instead** and **Write code for the full question**. If none applies, only the second appears.
2. **Approve.** The card names the files that will leave the browser, the server, the model, what the model will see, the time limit and the maximum number of attempts.
3. **Follow along.** The chat shows each step as it happens: writing the program, running, fixing an error, checking the result. The researcher can stop it, or leave the page and come back.
4. **Read the result.** The answer comes first, then figures and tables, sample sizes and exclusions, how each part of the question was handled, and the code.
5. **Continue.** “Use a log scale”, “exclude the vehicle control” and “now do it by batch” revise the saved program and create a new version. Earlier versions stay in the chat.

The program can also decline. If the question asks about smokers and the file has no smoking column, the right answer is to say so.

### Labels

| Label | Meaning |
| --- | --- |
| **Verified method** | A built-in method, tested against independent references. |
| **Generated code · not independently verified** | A model wrote the program for this question. |
| **Generated code · checks passed** | The same, with the completed checks listed. This never becomes “verified”. |

The label is part of the saved result. It appears in reports, exports, shared chats and the text sent with follow-up questions, in the same way as the **Not covered** notice.

The current documentation and interface also use “generated” for programs that Solvio assembles from fixed templates. Rename those to “built-in programs” in the same release, or the label will mislead.

## What exists and what is missing

| Part | Today | Needed |
| --- | --- | --- |
| Model-written code | One pilot accepts a seven-line grammar for synthetic scatter plots. | Any Python or R program. |
| Remote worker | Outbound polling, one job at a time, pinned image, no network, read-only root, dropped capabilities. | A second job type that accepts a program and files. Built in stage 1. |
| Input | One JSON document of numeric rows, up to 14 MB. | Original files, including text and dates. |
| Output | One JSON document on standard output. | Figures, tables and a structured result. |
| Time limit | Built-in programs set a 120-second alarm, which generated code could switch off. | Limits enforced outside the program. Built in stage 1. |
| Resources | 1 CPU, 768 MB of memory. | 4 CPUs and 8 GB by default, set by the server’s administrator. |
| Isolation | Standard container runtime. | The same, with tighter limits. gVisor is strongly recommended and not required. |
| Coordination | The lab coordinator saves checkpoints, calls models and dispatches jobs. | A new run type for chat questions, including personal chats. |

## How a run works

```mermaid
flowchart LR
    Q[Question and files] --> A[Approval]
    A --> C[Lab coordinator]
    C -->|Question, columns, requirements| M[Model]
    M -->|Program| C
    C -->|Program and files| W[Remote worker]
    W --> X[Isolated container]
    X -->|Result, figures, log| W
    W --> C
    C -->|Error or failed check| M
    C --> R[Checked result in chat]
```

**Write.** The model receives the question, column names and types, the list of installed packages with versions, and the output contract. It replies with one program. This works over plain text, so it needs no vendor-specific tool calling and can use any configured provider.

**Carry the requirements forward.** The coverage check already finds the words a built-in method would ignore. Pass those to the model as requirements. The result must say how it handled each one, for example “smokers: kept rows where `smoker` is yes, 41 of 120”. A requirement without an answer fails the run’s checks.

**Run and repair.** A failed run returns the last part of its error output. The model may revise the program up to three times. Each attempt keeps its program, output and timing. When attempts run out, the chat shows the last error and the code.

**Stay durable.** The lab coordinator owns the run, not the web request or the literature worker. Save state after each step so a restart resumes instead of repeating work. Check access again before dispatch, before saving and on download.

### Output contract

The program writes figures and tables to `/work/out`, along with a `result.json` like this example.

```json
{
  "status": "answered",
  "answer": "Compound A is about 23 times more potent than compound B.",
  "method": "Four-parameter logistic, least squares, Wald intervals on log IC50",
  "rows": {"read": 62, "used": 60, "excluded": [{"reason": "missing viability", "n": 2}]},
  "estimates": [{"name": "IC50, compound A", "value": 11.3, "low": 10.3, "high": 12.4, "unit": "nM"}],
  "requirements": [{"asked": "each compound", "done": true, "how": "separate fit per compound"}],
  "assumptions": ["Wells are independent"],
  "files": [{"path": "curves.png", "kind": "figure", "caption": "Fitted curves"}]
}
```

`status` can also be `cannot_answer`, with a reason. Solvio displays numbers from this file. The model’s prose can’t introduce a number that isn’t in it.

Accept PNG figures for display, SVG and PDF as downloads, and CSV tables. Stage 1 allows 20 files and 12 MB in total. A higher limit needs resumable uploads from the worker. Reject links, unexpected paths and anything over the limit. Never render HTML or scripts from a run.

### Worker changes

Keep the rule that protects the server’s owner: **Solvio’s web server can’t choose a command, image, path or container runtime.** The administrator lists allowed environments, the runtime and maximum limits in the worker’s private configuration. A job can only name an environment and ask for limits below those maximums. Without that section, a worker refuses generated code.

- Mount the program and inputs read-only. Give the program a size-limited scratch folder.
- Have a small wrapper in the image start the program, then send back a bounded archive of `/work/out`. Treat every byte as untrusted, since the program can tamper with it.
- Enforce time twice. The wrapper kills the program at the limit. The worker keeps its own clock and removes any container that overruns, including after a worker restart.
- Let the administrator name a container runtime. If one is named and missing, refuse the job. Never fall back to the standard one.
- Stream large files from the library instead of storing them in the job row, up to 64 MB per run. Stage 1 stores them in the row and allows about 10 MB.
- Delete inputs from the server when the run ends. Delete temporary uploads after 24 hours.

### Environments

Build one CPU image from a lockfile, with Python and R. The stage 1 image has NumPy, pandas, SciPy, statsmodels, Matplotlib, seaborn, scikit-learn, lmfit and Biopython, and R with the tidyverse, survival, lme4 and emmeans. Packages that need a source build are excluded. Add a bioinformatics image later.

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

**Uploads.** Attached files stay in the browser today. A generated run sends the original file to the server. State this on the approval card every time.

## Checks

Checks look for wrong answers that run without errors. In a small trial of model-written programs in a no-network container, five questions on a synthetic trial matched separately computed references: a correlation, a Mann-Whitney test, a chi-squared test, a power calculation and a comparison in women only. Three models gave matching IC50 estimates for two compounds. One correct difference of −1.44 came with a t statistic of +3.08, because the program subtracted the groups in opposite orders. Nothing failed, and a reader could easily be misled. This trial is too small to estimate accuracy. It also showed the models the first five rows of each file, which this design would not do unless a program prints them.

**In the first release**, without another model call:

- Rows read match the file as Solvio reads it. Rows used and excluded add up.
- Numbers are finite, intervals contain their estimate and p-values lie between 0 and 1.
- Estimates, test statistics and stated directions agree in sign.
- Every requirement has an answer. Every number in the prose is in the result.

**In the second release:**

- Run the program again and compare the outputs.
- Ask a second model to write its own program without seeing the first. Compare the key estimates and show any disagreement.
- Where a built-in method covers part of the question, use it as a reference.
- For tests and predictive models, shuffle the outcome and confirm that the effect disappears.

These checks catch calculation errors. They can’t show that a method suits the study design. Say so beside the result.

## Reproducing a result

Save every attempt’s program, the input fingerprints, image digest, package versions, seed, limits, model and full output. **Reproduce** runs the saved program on the same bytes and compares the results. The download contains the code, results, figures, environment lockfile and a notebook. Source data is included only on request.

## Turning good analyses into built-in methods

A lab will ask the same kind of question again. Let an owner or editor propose a saved program as a lab method. It needs a description, declared inputs, a synthetic example with a known answer, and approval from a second person. It then runs without a model call under the label **Lab method · reviewed by** and the reviewer’s name.

Later, package Solvio’s own methods so generated programs can call them. A program would then use the tested Welch comparison or Cox model and write new code only for what is missing.

## Stages

| Stage | Scope | Done when |
| --- | --- | --- |
| 1. Contain (built) | New job type, wrapper and time limits on one server. No chat interface. | A set of hostile programs all fail safely: network access, disabling timers, exhausting processes, memory or disk, writing links, flooding output, reading host details. A worker restart leaves nothing running. |
| 2. Answer in chat | Approval card, Python and R, repairs, output contract, first checks, labels, history. Selected workspaces only. | The question set below meets its targets from the browser, including after a page reload, a stop and a server restart. |
| 3. Check | Second program, repeat runs, shuffled outcomes, comparison with built-in methods. | Deliberately broken programs are flagged. The rate of false alarms is published. |
| 4. Reuse | Lab methods, built-in methods callable from programs, bioinformatics image. | A second lab member runs a promoted method and gets the same result. |
| Later | GPUs, Slurm, reviewed network access. | Separate designs. |

Stages 1 and 2 answer the original gap. Release them together, since a contained runner without a chat interface doesn’t help a researcher.

### Question set

Write the questions and compute reference answers separately in R before building stage 2. Keep a third of them unseen during development.

- **Different method.** Mann-Whitney, permutation, quantile regression, Bayesian comparison.
- **Subset or transformation.** Women only, log scale, excluding a batch.
- **No built-in method.** Dose response, power, clustering, enzyme kinetics, time series.
- **Messy files.** Mixed units, repeated headers, dates, values such as `<5`.
- **Unanswerable.** Missing column, too few rows, a design that can’t support the claim.
- **Hostile.** Instructions placed in cells and headers.

| Measure | Proposed target |
| --- | --- |
| Part of a question ignored without saying so | 0 |
| Key estimates within tolerance of the reference | At least 90% |
| Unanswerable questions declined | At least 90% |
| Containers left running after a limit, stop or restart | 0 |

Report time, model cost and repairs per question for each model. The first target blocks a release.

## Risks

- **Confident wrong answers.** Labels and checks reduce this. They don’t remove it. The question set has to include designs that look answerable and aren’t.
- **Researchers stop reading labels.** If most results are generated, the label becomes background. Prefer built-in methods whenever they cover the question, and watch the ratio.
- **Cost.** Repairs and second programs add model calls. Count them against the lab’s existing usage limits and show them on the result.
- **Maintenance.** A larger image needs regular rebuilds and security updates. Name an owner before stage 2.
