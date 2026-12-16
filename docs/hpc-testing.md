# Research computing and HPC with Nextflow and Slurm

**Can I submit an analysis to my cluster from chat?** Solvio does not yet connect chat to an institutional high-performance computing (HPC) cluster. Researchers can run supported analyses in the browser. A [local project workflow](#reuse-a-project-measurement) can estimate a cohort mean from your own public table. Two other local pilots run fixed synthetic workflows. Project chat can launch an approved differential expression comparison in rootless Podman. A separate personal example runs on a disposable Slurm node. Neither requires a cluster account.

| Where it runs | Status | What you can do |
| --- | --- | --- |
| [nf-core inventory](#browse-nf-core-pipelines) | Read-only | Find released pipelines by research task, compare versions and save a shortlist without a runner or model. |
| [Lab pipeline approvals](#review-a-pipeline-configuration) | Lab owners | Approve or revoke a specific tested configuration and check its status in the inventory. Execution stays disabled. |
| [Project run proposals](#propose-a-run-in-project-chat) | Review only | Check the lab approval, inspect task timings and confirm or decline a synthetic run in chat. |
| [Runner readiness](#check-runner-readiness) | Optional local check | Compare a confirmed plan with the software, cached images and resources on a Podman host. |
| [Execute a confirmed proposal](#run-a-confirmed-proposal) | Local development pilot | Authorize one run, follow the task count and inspect a verified volcano plot in the same chat. |
| [Verified differential expression result](#open-a-verified-result-in-chat) | Available | Save a completed synthetic comparison, explore its volcano plot and download its run record. |
| [Synthetic differential expression workflow](#run-the-complete-expression-example) | Developer test | Follow a fixed log₂ matrix through validation, limma, plots and reporting in Podman. |
| [Data Chat in the browser](chat-analysis.md#browser-bootstrap) | Available | Estimate a mean and its bootstrap interval from a public table. Review the inputs and download the results. |
| [Local Podman runner](bootstrap-pilot.md#try-the-sample) | Optional single-user pilot | Run a reviewed calculation in the background. With the Seaborn image, [retry a failed histogram](bootstrap-pilot.md#resume-a-histogram) using the saved estimate. |
| [Project measurements](#reuse-a-project-measurement) | Local development pilot | Estimate a cohort mean or [paired change](#analyze-paired-visits), or [explore longitudinal visits](#explore-longitudinal-visits). |
| [Cohort research reports](#save-and-replay-a-cohort-report) | Local development pilot | Save a printable figure, aggregate tables, methods and a numerical replay record from a comparison in chat. |
| [Review a Nextflow plan in chat](#review-a-nextflow-plan-in-chat) | Developer test | Inspect the synthetic workflow, download its plan and record a decision in the transcript. No job runs. |
| [Run the example from chat](#launch-the-synthetic-workflow-from-chat) | Optional local pilot | Confirm a separate launch, follow progress and download the verified histogram and run record from your chat. |
| [Local Nextflow pipeline](#start-with-a-reproducible-comparison) | Developer test | Run a fixed synthetic example from the command line. Interrupt plotting, resume and compare the result with the Podman runner. |
| [Slurm in Podman](#run-a-disposable-test-cluster) | Developer test | Submit real batch jobs on a disposable node. Cancel a job and recover a lost job ID without submitting twice. |
| [Discuss a recovered figure](#ask-about-a-recovered-figure-in-chat) | Developer test | Link the verified synthetic result to a new or existing project chat. Ask about the estimate, missing scores and histogram. |
| [Institutional HPC](#validate-at-a-participating-institution) | Planned | The goal is to launch approved pipelines from chat, follow progress and reopen verified results under the institution’s access rules. |

## Try a sample in chat

Use **Fast chat** or **Research** with automatic sources. Clear file attachments and project selections. Look for **Workflow review** as you type. You can choose **Use regular chat** if you meant to ask a question about a method.

| What you want | What to type | What happens |
| --- | --- | --- |
| A small live test | “Run a Nextflow demo with sample data.” | In Personal workspace outside a project, review the Week 8 plan. With the [personal runner enabled](#launch-the-synthetic-workflow-from-chat), choose **Approve plan**, then **Run synthetic workflow** to get a histogram. |
| A new differential abundance run | “Run the Nextflow differential abundance pipeline on synthetic data.” | In a lab project you can edit, confirm the approved proposal, [check readiness and authorize the run](#run-a-confirmed-proposal). Otherwise Solvio shows how to get approval or explore a completed run. |
| The existing interactive plot | `/nfcore differentialabundance` | Choose **Add volcano plot to chat** to save a [verified example](#open-a-verified-result-in-chat) from 12 synthetic samples without a new job. |

The **Prompt library** also has a sample request for eligible personal chats and a project pipeline request for lab editors. You can edit it before sending. In a lab, a generic sample request opens the differential abundance example. Name the Week 8 workflow to review that plan specifically.

Solvio recognizes these requests locally. The original prompt stays in the review turn. These sample commands use fixed inputs. For your own public table, use [project measurements](#reuse-a-project-measurement). The request makes no model call, sends nothing to public search and grants no launch permission. Typing “run it” while a decision is pending points back to the controls. Use the buttons to confirm.

Prefer shortcuts? Use `/pipeline` for the personal sample plan. Use `/nfcore` and choose **Try sample data** to see the differential abundance options.

## Browse nf-core pipelines

In any chat, type `/nfcore` or try `/nfcore differential expression`. The catalog opens in the conversation. It uses a local snapshot of the [nf-core directory](https://nf-co.re/pipelines). You can browse without a model, Nextflow installation or network access to nf-core.

1. Search by name, topic or task. Try “RNA-seq” and sort by name or most recent release. The date at the top shows when Solvio recorded the snapshot. An imported file may contain older data.
2. Use **All inputs** to narrow the results to entries with a reviewed input type. The bundled snapshot covers 109 pipelines with four input reviews. The [differentialabundance guide](https://nf-co.re/differentialabundance/2.0.0/docs/usage) describes a feature matrix. The [rnaseq](https://nf-co.re/rnaseq/3.28.0), [scrnaseq](https://nf-co.re/scrnaseq/4.2.0) and [molkart](https://nf-co.re/molkart/1.2.0) guides describe different starting materials. Labels are specific to a release and revision. They cannot establish that a particular file is suitable.
3. Choose **Select** on up to three releases, then **Shortlist**. Compare tasks, input types, publication dates and exact revisions. **Schema listed** means the directory reports a parameter schema. **Workflow check** identifies the synthetic example Solvio tested and any adaptations. A successful example does not qualify a pipeline for lab use.
4. **Save JSON** downloads the selected metadata, snapshot date and source checksum. **Back to chat** closes the catalog. Closing or reloading clears the shortlist. Browsing creates no chat messages and sends no query to a model or external service. **View release** opens the public nf-core site.

The catalog cannot launch jobs or grant permission to a workflow. The separate `/pipeline` developer pilot below uses a fixed synthetic example.

### Refresh the local inventory

The bundled snapshot works out of the box. From the repository root, an administrator can check and replace it using the [public catalog feed](https://nf-co.re/pipelines.json). The first command checks the incoming count and checksum without changing the installed snapshot.

```sh
uv run manage.py refresh_nfcore --fetch --dry-run
uv run manage.py refresh_nfcore --fetch
```

For an offline installation, transfer a trusted copy of the feed or an unfiltered [nf-core CLI export](https://nf-co.re/docs/nf-core-tools/cli/pipelines/list) from `nf-core pipelines list --json`. The CLI file can contain local paths. Protect the original file. Solvio uses only selected fields from `remote_workflows`.

```sh
uv run manage.py refresh_nfcore --file pipelines.json --dry-run
uv run manage.py refresh_nfcore --file pipelines.json
```

Each refresh replaces the whole catalog for this deployment. A partial file produces a partial inventory. Solvio retains the latest published numeric tag per active pipeline by publication date, excluding archived repositories, development tags, drafts and prereleases. Releases require a revision hash. New revisions lose any prior input review. The command validates the snapshot before replacing `.solvio/nfcore.json`. Make that file available to every web instance. Reopen the inventory to see changes. Refreshing the catalog does not install code, alter approved plans or change runner images.

## Review a pipeline configuration

Lab approvals start empty. Only the lab owner can change them. The first eligible configuration is **nf-core/differentialabundance 2.0.0**, using the [adapted synthetic comparison](#run-the-complete-expression-example) with the `generic_matrix,podman` profile. Approval records the lab’s review of this example. It grants no permission to run code, upload study data or submit jobs.

1. Switch to the lab. Click the lab name in the sidebar and choose **Pipelines** in **Workspaces**.
2. Review the revision, synthetic sample and gene counts, thresholds, runtime and adaptations. Expand **Configuration details** and download **Configuration JSON** to inspect the input checksums, workflow, container image digests and verification record checksum.
3. Choose **Approve configuration** and **Confirm approval**. Solvio checks the current release, both result tables and the configuration fingerprint again. If another owner session changed the settings, reopen the panel to review the current state.
4. Members can reopen `/nfcore differentialabundance` in that lab to see the status. In **Browse all pipelines**, **Release details** shows the fingerprint. The exported shortlist omits lab decisions. The owner can check the actor, time and decision under **Activity** and export the full fingerprint there.
5. To withdraw a decision, choose **Revoke approval** and **Confirm revocation**. Existing plots and saved comparisons keep their own access rules.

An update to the release, revision or tested settings never inherits approval. A missing or mismatched configuration appears under **Pipelines** as **Inactive**. An inactive approval applies again if the exact configuration returns. The owner can revoke it even when the catalog is unavailable. Browsing, exploring an example and the separate personal `/pipeline` pilot are independent of this lab decision.

## Propose a run in project chat

After the owner [approves the configuration](#review-a-pipeline-configuration), an owner or editor with access to a lab project can review a proposed run in their own project chat. This preview covers only the fixed synthetic differentialabundance 2.0.0 example. No model call, upload or runner is needed.

1. Open the lab project or a chat in it. Clear any attached context, type `/nfcore differentialabundance` and choose **Propose run in chat**. To inspect a completed comparison instead, use [Add volcano plot to chat](#open-a-verified-result-in-chat).
2. Check the inputs, both comparison directions and expected outputs. Expand **Task timings and configuration** for the stage breakdown, thresholds, revision, approved configuration fingerprint and proposal checksum. **Download proposal JSON** includes the exact configuration, lab and project identifiers, review deadline and resource estimates.
3. Choose **Confirm proposal** or **Decline** within 30 minutes while the proposal is the latest turn. Solvio saves your decision with a link back to the plan. Neither choice starts a job. Lab owners can review the actor, decision and checksum in **Activity**.

Solvio checks the approved configuration and project access when creating the proposal and again when recording the decision. Changing lab settings, revising the project, moving the chat or sending another message requires a fresh proposal. The worker checks access, approval and the proposal checksum again before saving the turn. A recorded confirmation cannot launch a job.

**Reading the estimate.** The [reference trace](../solvio/examples/differentialabundance/task-trace.tsv) from one verified synthetic run records 14 serial tasks totaling 706.3 seconds, about 12 minutes. Each task was limited to one CPU, 2 GiB of memory and 15 minutes. These limits exclude the workflow engine and host. Queue time, setup and different hardware can change total runtime. The trace provides no cost estimate or measured peak memory.

## Check runner readiness

In the project chat where you [confirmed the proposal](#propose-a-run-in-project-chat), choose **Check runner readiness**. The confirmation or most recent check must still be the last turn. **Check again** takes a new reading within the original 30-minute window. It does not extend the deadline. If you continue the conversation or the plan expires, start again with `/nfcore differentialabundance`.

Each check adds a timestamped result to the chat. **View original plan** returns to the reviewed configuration. **Download check JSON** saves the result with the proposal checksum and confirmation ID. The worker verifies access and lab approval before contacting the service and again before saving its answer. The check reserves no resources and cannot submit a job.

| Result | How to interpret it |
| --- | --- |
| Checks passed | Java 21, the pinned Nextflow distribution and plugin, workflow, settings, synthetic inputs and seven Linux AMD64 image digests matched. The rootless Podman host reported seccomp, cgroups v2 and enough CPU and free memory for the task limits. |
| Needs review | The host may need AMD64 emulation, or reported free memory is below 2 GiB. Free memory excludes reclaimable cache. The check cannot prove that emulation works or predict peak usage. |
| Checks blocked | Inspect the unmet or unverified requirements. A missing cache entry can prevent verification of multiple workflow files. Check the operator setup below before retrying. |
| Runner unavailable, busy or invalid response | The service was unreachable, handling another request or returned an unverifiable response. Retry after the operator checks the service. |

### Start the private readiness service

Use a trusted development checkout with Node.js 22.12+, Java 21 and the [complete expression example](#run-the-complete-expression-example) cached locally. Use the same rootless Podman connection that holds its images. The operator starts this optional service in a separate terminal under the same local OS account as the worker. Keep `.solvio` private to that account. Replace the Java path and connection name for your host. Omit `--connection podman-machine` if your default connection is rootless.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.readiness --java-home /path/to/java-home --connection podman-machine
```

The service listens on `.solvio/pipeline-check.sock` until you press Ctrl+C. Each request contains a random challenge. Chat text, project data and uploads stay out of the request. The service checks Java, reconstructs the fixed synthetic files in a temporary directory and reads Podman host and image metadata. It never pulls images, starts containers or invokes Nextflow. Only enable it where lab owners and editors may see the host architecture, CPU count, memory readings and check outcomes.

## Run a confirmed proposal

This optional pilot runs only the reviewed **nf-core/differentialabundance 2.0.0** comparison on the fixed synthetic inputs. It uses Nextflow with rootless Podman on a development host. The catalog, the model and the chat cannot supply scripts, arguments, paths or replacement datasets. Production deployments keep this pilot disabled.

1. In a lab project, [confirm the proposal](#propose-a-run-in-project-chat) and [check readiness](#check-runner-readiness). A lab owner or editor needs access to the original project and the operator must have enabled their account.
2. When the latest check passes, choose **Review launch**. Read the task limits and verify the original plan. Choose **Cancel** to return without submitting anything. **Authorize and run once** permits one attempt. The check is valid for two minutes or until the original review window ends, whichever comes first. If needed, choose **Check again**.
3. Follow the task count in the chat. You can close the tab and return. The worker checks project access, project revision, lab approval and runner identity before dispatch. The runner stages the exact inputs offline and checks software, images and resources again. A changed runner, a failed check or a **Needs review** result prevents launch. CPU and memory readings are snapshots, so a later resource shortage can still interrupt a task.
4. After all 14 tasks finish, Solvio verifies the trace, both comparison tables, plots and report. It checks the tables against the reviewed example by SHA-256 before displaying the interactive Basal vs Luminal volcano plot. Open **Execution details** for the run ID and launch measurements. Download the new verification record from the plot, select a gene or [share the comparison](#share-a-verified-comparison-with-a-project). The other outputs stay on the runner.

### Recover an interrupted run

Closing the browser does not stop a run. Return to the same project chat to follow progress. If the connection to the runner drops, the worker tries twice to read the original run. If the worker disappears after saving the launch checkpoint, a replacement can take over once after four minutes without progress. Restricted PostgreSQL deployments need the [optional recovery function](postgres.md#enable-project-pipeline-heartbeats) for automatic takeover.

If the turn fails, use **Reconnect to run** while it is still the latest turn in the original chat. Solvio checks the project, account and lab approval again and looks up the original run ID. It can follow a running workflow or retrieve a finished result after verifying its checksum and comparison tables. Reconnecting never submits the workflow again, even after the launch window closes.

**For the operator.** A separate process supervises the workflow. If the private service restarts, use the same checkout, OS account, output storage and `--allow-launch` setting. Preserve the launch directory under `.solvio/pipeline-launches/` and the matching folder under `output/differentialabundance/`. An interrupted connection does not prove that a job failed. A missing receipt, stale heartbeat or damaged result blocks recovery. Check the job and Podman before considering a new proposal. Recovery cannot restart a terminated workflow or reconstruct runs made before these receipts were available.

**Stop** prevents publication and requests cancellation. Access changes also stop observation at the next check. If the runner is unreachable, the workflow may continue. Verify termination on the host.

### Enable the project runner

Use a trusted local checkout, a private development account, Java 21, Node.js 22.12+ and the [cached full benchmark](#run-the-complete-expression-example). Use a native AMD64 Podman host with at least 2 GiB free for the task plus headroom for Nextflow and the host. ARM64 remains review-only. Keep the service and worker on the same machine under the same OS account.

1. Set `SOLVIO_PROJECT_PIPELINE_LAB_ID` to the UUID in the downloaded proposal’s `spec.lab` field and `SOLVIO_PROJECT_PIPELINE_USER_ID` to the designated account’s numeric ID in both the web and worker environments. You can look up the latter with `uv run manage.py shell -c 'from django.contrib.auth.models import User; print(User.objects.get(username="reviewer").pk)'` after substituting the username. For restricted PostgreSQL, [install the optional project lease function](postgres.md#enable-project-pipeline-heartbeats) first.
2. Restart Solvio and its worker. Stop any read-only readiness service. From the checkout, start the private service below with your Java path and rootless connection. Omit the connection option if the default is rootless.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.readiness --java-home /path/to/java-home --connection podman-machine --allow-launch
```

The private socket accepts one staged job at a time. The worker sends a challenge and a short-lived ticket carrying opaque identifiers. The runner records consumption in `.solvio/pipeline-launches/<run-id>/` before starting Nextflow. Keep these markers across restarts. The `directory` file gives the folder name under `output/differentialabundance/`. Keep logs and working files private and monitor disk usage as runs accumulate. The overall workflow timeout is 90 minutes. To disable execution, stop the service, remove both settings and restart the app and worker. You can restart the service without `--allow-launch` for read-only checks.

## Open a verified result in chat

Type `/nfcore differentialabundance` in a new or existing chat. The bundled example comes from a completed [Podman run](#run-the-complete-expression-example) of version 2.0.0. You can explore it without installing Nextflow or uploading a file.

1. Under **Explore a completed run**, choose **Basal vs Luminal** or **Luminal vs Basal**. The second group is the reference. With Basal first, 38 genes have higher expression and 39 lower expression at BH ≤ 0.05 and |log₂ fold change| ≥ 1.
2. Choose **Add volcano plot to chat**. Solvio checks the catalog revision, verification record and complete table checksum. It saves all 600 plotted estimates and the run record in this conversation without starting a job or calling a model.
3. Search the plot for **KRT5**. Its synthetic log₂ fold change is about +3.84 for Basal vs Luminal and −3.84 in the reverse comparison. Choose **Ask about selection** and try “Which group is the reference, and what does the sign mean?” Sending the question includes the summary and selected estimate. The plotting array and run record stay out of model context.
4. Expand **Verified run** to inspect the comparison, analysis settings, adaptations, revision and checksums. Download **Run record JSON** for provenance or **Volcano SVG** for the current selection.

The example uses simulated measurements. The verification applies to this specific run and its tables. A catalog update that replaces the reviewed revision removes the option to add new copies. Saved plots remain available in their original chats. For other results, use [manual table import](research.md#open-a-limma-table-in-chat).

## Share a verified comparison with a project

A project can keep a copy of either [verified synthetic comparison](#open-a-verified-result-in-chat). This feature accepts only the reviewed differentialabundance example. It does not run a pipeline or accept uploaded tables.

1. In a lab chat, add the volcano plot. As a lab editor or owner, choose **Share with project** beneath the plot. Check the destination and choose **Share comparison**. A chat already in a project can share only with that project. In a personal workspace, **Save to project** keeps the copy private to your account.
2. Open the project’s **Artifacts** tab and select the comparison. Everyone with project access, including readers, can explore all 600 genes. Under **Verified run**, download the full limma table with **Results TSV**, the original verification record with **Run record JSON** or a plot highlighting the current selection with **Volcano SVG**.
3. Choose **Open in chat** to discuss the result privately. To keep working in an existing project thread, choose **Add project context → Project figures**, select the comparison and choose **Link to this chat**. Linking stores a reference without calling a model. It gives colleagues no access to your original conversation or notes.
4. Choose **Ask about this result** for a summary or find a gene and choose **Ask about selection**. Try “How should I interpret the sign and adjusted p-value for this gene?” Solvio sends the summary and optional selected estimate with the question. Changing the selection starts a fresh discussion context for that estimate. The full table and run record stay out of the model request.

Solvio checks access and verifies the signed result on opening, downloading and asking a question. The worker checks again before processing a queued question. A lab owner can delete the project copy in **Artifacts**. Deleting the original chat leaves that copy intact. Deleting the copy retires its links, even if someone shares the same comparison later. Revocation cannot recall previously displayed data, downloaded files or answers already delivered.

The [restricted PostgreSQL profile](postgres.md#optional-project-comparisons-in-chat) needs an extra worker policy for chat links and questions. SQLite and standard PostgreSQL need no additional setup.

## Check the differential expression module

In chat, enter `/nfcore differentialabundance` and open **Release details**. The check applies only to version 2.0.0 at revision `30ed7741fc392127156c2fb10cfa3d69d216b54b`. The comparison and JSON shortlist identify the adapted workflow for this revision. A new version or revision loses the check. Execution from the catalog remains disabled.

### What matched

We compared the [generic matrix profile](https://nf-co.re/differentialabundance/2.0.0/docs/usage#generic-pre-scaled-matrix) with [Solvio’s volcano plot example](research.md#explore-differential-expression). Both used 600 synthetic genes and six samples per group on a normalized log₂ scale. The sample sheet alternated groups while matrix columns were grouped together. This tests matching by sample ID. The example represents two independent groups, with no pairing or additional covariates.

Nextflow ran the release’s `LIMMA_DIFFERENTIAL` module twice. For each gene, Solvio checked the log₂ fold change, raw p-value and Benjamini–Hochberg (BH) adjusted p-value against its independent TypeScript calculation. The display thresholds were BH ≤ 0.05 and absolute log₂ fold change ≥ 1. Adjustment covered all 600 genes before applying these thresholds.

| Comparison | Higher | Lower | Outside thresholds |
| --- | ---: | ---: | ---: |
| Basal minus Luminal | 38 | 39 | 523 |
| Luminal minus Basal | 39 | 38 | 523 |

The largest absolute difference in log₂ fold change was below 1.1 × 10⁻¹⁴. The largest relative difference for either probability was below 6.5 × 10⁻¹⁴. These are checks on one synthetic dataset. They do not establish accuracy on patient data, raw counts or other study designs.

### Repeat the module check

Use a development checkout with uv, Node.js 22.12+ and rootless Podman capable of running Linux amd64 images. The initial setup downloads the pinned source archive, the module image and any missing Java and Nextflow files. Select the same Podman connection for the image pull and the benchmark. For a named connection add `--connection NAME` after `podman` and after the benchmark archive argument.

```sh
mkdir -p output
curl -fL https://codeload.github.com/nf-core/differentialabundance/tar.gz/30ed7741fc392127156c2fb10cfa3d69d216b54b -o output/differentialabundance.tar.gz
podman pull --platform linux/amd64 community.wave.seqera.io/library/bioconductor-edger_bioconductor-limma@sha256:808b7caaf6113abb485a489a934a57c5ddfbd48353c089a9ace18524ffc84baf
uv run -m benchmarks.differentialabundance output/differentialabundance.tar.gz --download
```

For a repeat run, omit `--download` and use `uv run --offline`. The benchmark checks SHA-256 hashes for nine release files, checks the relevant schema fields and runs the pinned module in a network-disabled container with one CPU, 1 GiB of memory and temporary storage. No host directory is mounted. The script accepts only the built-in synthetic data. A successful run prints JSON with input fingerprints, image ID, comparison counts and maximum errors. It rejects missing or duplicated genes, absolute effect errors above 10⁻¹⁰ and relative probability errors above 10⁻⁸.

The test harness supplies the module inputs and uses the release defaults, profile and limma options. It bypasses the full workflow’s plugin validation, preprocessing, filtering, quality control and reporting. Use the separate test below to include those stages.

## Run the complete expression example

**Developer benchmark.** This runs [differentialabundance 2.0.0](https://nf-co.re/differentialabundance/2.0.0/docs/usage) with `generic_matrix` and Podman on the same synthetic data. It covers one two-group comparison and its reverse. The benchmark accepts no uploads or arbitrary pipeline names. Other profiles, raw counts, live studies and institutional clusters are outside this test.

### Requirements and command

Use a private development checkout with uv, Node.js 22.12+, a Java 21 runtime and rootless Podman with Linux amd64 support. Nextflow runs on the host. The VM needs access to the checkout for staging. Allow space for seven container images, about 3.1 GB compressed in total, plus the working directory. The first run requires access to GitHub and the image registry. The benchmark pins the source archive, Nextflow distribution and nf-schema plugin by SHA-256 and the images by digest.

```sh
uv run -m benchmarks.differentialabundance_full --download
```

Set `JAVA_HOME` or pass `--java-home /path/to/java-home`. For a named Podman connection, add `--connection NAME`. After caching the assets, repeat with `uv run --offline -m benchmarks.differentialabundance_full`. Each run creates a private directory under `output/differentialabundance/`. Keep that directory local. The logs and report bundle can contain absolute paths. Tasks use one CPU, up to 2 GiB and a 15-minute timeout each. The runner schedules one task at a time with container networking disabled. Emulation on an ARM laptop can take several minutes per task.

The pinned runtime warns about two unrecognized settings, `validation.defaultIgnoreParams` and `validation.monochromeLogs`. The schema plugin still checks the sample and contrast sheets. Look for the schema checks in `.nextflow.log` and the completed `VALIDATOR` task in the trace.

### Check the comparison before using the plots

The original release produced correct tables for this example but exposed two presentation errors. Both corrections are specific to this benchmark.

- Both ends of the standalone volcano plot were labeled “higher in null.” Solvio passes the comparison’s reference and target directly to the plot task. The test checks each staged command against the corresponding results filename.
- In the generated Shiny app the contrast sheet and result files arrived in different orders. In the reverse comparison, KRT5 appeared at +3.839 instead of −3.839 on the log₂ scale. The benchmark modifies the temporary workflow copy to order the Shiny tables by contrast ID. It reads the generated R object inside a separate offline container and checks every gene in both comparisons. It does not deploy or start a Shiny server.

The model fit and filtering thresholds are unchanged. The standalone PNG legend uses the linear fold-change cutoff of 2 while the plotted log₂ cutoffs are −1 and +1. For a labeled, interactive view use [the complete results table in chat](research.md#open-a-limma-table-in-chat).

### Read the output

Treat the run as incomplete until it writes `verified.json`. The verifier checks the 14 tasks, pinned images, sample assignments, comparison directions, complete and filtered results, annotated tables, plots, Shiny data and report bundle. It checks both count tables embedded in the Quarto report. For Basal relative to Luminal, 40 higher and 42 lower before adjustment become 38 higher and 39 lower after BH correction. The JSON records checksums and errors relative to Solvio’s calculation. Review the following files under the run’s `out/` directory.

| File or directory | What to check |
| --- | --- |
| `tables/differential/generic_matrix/` | Each full limma table has 600 genes. The two filtered tables contain the same 77 genes with reversed directions. |
| `plots/exploratory/generic_matrix/` | Inspect the distributions, sample clustering and principal components. |
| `plots/differential/generic_matrix/` | Check group labels against the corresponding forward or reverse comparison. |
| `report/generic_matrix/` | Open the Quarto HTML report. The ZIP contains source material and inputs for the report. |
| `pipeline_info/` | Review task status, software versions and timing. |

### Use a fresh synthetic run in development

To test the handoff from a new benchmark, review its outputs, then copy the printed `SOLVIO_EXPRESSION_EXAMPLE` setting into the development checkout’s `.env` and restart Solvio. The setting identifies a run directory under `output/differentialabundance/` and the SHA-256 of its verification record. Only use a trusted, completed synthetic run. Its verification record will be available to every user of this development instance.

The inputs, configuration, comparison statistics and full table digests must match the bundled example. A missing or mismatched pin disables the example or blocks saving. Remove the setting and restart to restore the bundled run. Production ignores this development setting.

## Reuse a project measurement

**Local development after alpha.3.** For example, estimate the mean fatigue score at week 8 in two independent cohorts. Use one score per participant in each table. **Cohort mean** assumes independent rows. For two measurements from the same participant, use [Paired change](#analyze-paired-visits). Neither approach adjusts for related participants or selection bias from missing assessments.

1. Sign in, open a **project** and type `/workflow` in its chat, or choose **Data → Project workflow**. You can also ask “Run my project workflow with a CSV” in Fast chat or Research with automatic sources. Clear any other attachments or selected context first.
2. Choose **New workflow**. Drop a public, non-sensitive UTF-8 CSV or TSV into the workflow card. Select a measurement column, name the workflow (for example, “Week 8 fatigue”) and specify units such as “points”. Check the observed and missing counts.
3. Choose **Save to project and review**. This saves the name, column header, units, ordered numeric values and missing positions in the project. Anyone with project access can download this input from **Artifacts**. Other columns stay in your browser. The lab owner creates the first version. Editors can add versions. In personal projects you control the series.
4. Check the input version, units, missing count and runner details. **Review only** means you can inspect the plan but cannot launch it. After [runner setup](#enable-the-measurement-runner), choose **Refresh review** or reopen the saved version. **Approve and run** authorizes one attempt. The review must be the latest turn and expires after 30 minutes. A change to the execution policy, project revision, method, input or runner can invalidate it.
5. Follow progress in the same chat. On success, inspect the mean, 95% percentile bootstrap interval and histogram. Download **Save PNG** and **Run JSON** separately. The record includes checksums, counts and unrounded estimates. **Draft follow-up** puts a text summary and question into the composer for you to edit. Saving, running and drafting make no model call. Sending the draft shares its text with the selected model.
6. Choose **Review another run** to repeat those exact inputs. To use a second cohort, open `/workflow`, choose the latest saved version, supply the next table and confirm the column represents the same endpoint and units. Choose **Save new version and review**. Each version has its own input and each run needs fresh approval. Deleting the series removes the project inputs. Existing chat summaries and histograms remain. Trajectories need the saved input.

Use a header and 2–2,000 data rows with at least two observations, at most 100 columns and a 1 MiB file limit. Values must be zero or finite decimals with absolute magnitude from 10⁻¹² through 10¹². Blank cells, NA, N/A and null count as missing. The browser rejects ambiguous numbers and the server validates the selected values again. Solvio cannot verify independence or units from the numbers alone.

The [fixed Nextflow workflow](../deploy/nextflow/measurement.nf) uses 2,000 resamples with seed 42. When the percentile limits coincide the interval is unavailable. Intervals can be unstable in small samples. A separate container repeats the same calculation. The runner verifies the two completed tasks and matches the summary and PNG exactly. This checks reproducibility. It does not validate the scientific design or test for a difference between cohorts.

### Try three synthetic studies

In local development, open a personal project or a lab project you own. Type `/workflow` in chat and choose a study. Each CSV contains invented observations. Use these examples to check your calculations. They provide no evidence about real patients, interventions or typical values.

| Example and input | Question to check | Expected result |
| --- | --- | --- |
| [Lesion diameter](examples/synthetic-imaging.csv) | How did a single measured diameter change from baseline to week 12? The table also has week 6 scans. | 10 of 12 complete pairs. Mean change −3 mm. A participant missing only week 6 still contributes. |
| [Lung function](examples/synthetic-spirometry.csv) | What was the mean change in forced expiratory volume in one second (FEV1) at month 3? The table also has forced vital capacity (FVC) in liters. | 8 of 10 complete FEV1 pairs. Mean change +0.1225 L. The FVC measurements cannot fill missing FEV1 values. |
| [Lymphocyte counts](examples/synthetic-lymphocytes.csv) | How did absolute lymphocyte count change from day 0 to day 56? Review days 0, 14, 28 and 56 with a ±2 day window. | 7 of 10 complete pairs. Mean change +91.43 cells/µL. A day 60 measurement lies outside the window. |

Choose **Download synthetic CSV** to inspect the original rows. Check the prefilled fields, confirm and choose **Save to project and review**. Select **Calculate in browser** for a temporary result. No model or runner is required. Saving shares the reviewed input with everyone who can access the project.

To test the model instead, choose **Plan paired or longitudinal analysis** before saving. Each study supplies a question you can edit. The project **Prompt library** also includes these requests. Review the destination and choose **Send for planning**. Before offering a complete proposal, the browser checks the original headers, participant IDs, missing pairs and visit windows. It can catch some reversed visits, inconsistent units, mismatched outcomes and unsupported requests. For example, proposing FVC for the FEV1 question triggers a warning even if both selected columns use liters. Ambiguous fields may stay blank. The checks cannot establish scientific equivalence, independence or whether your study design supports the analysis.

### Replay a project measurement

Each project measurement card offers a methods summary built from the reviewed settings and recorded calculations. No model writes the summary.

- **Planned methods** describes the reviewed input and intended calculation. It contains no bootstrap result.
- **Browser methods** appears after **Calculate in browser**. Download it before leaving the preview.
- **Verified methods** appears after a successful Nextflow run. Its record includes the runner image, session and histogram checksum.

Choose **Save methods** for text or **Methods JSON** for replay. These files include the workflow title, measurement labels, units, counts, checksums and any available aggregate result. Review these details before sharing. The files omit individual observations, prompts and participant identifiers.

For an offline numerical check, download the **matching input version** separately from **Project → Artifacts**. This file contains individual measurements. Store it privately. From the matching Solvio checkout, run the following command with your filenames.

```sh
uv run --locked manage.py replay_measurement methods-pyodide-v1.json measurement-v1.json
```

For a verified run, use `methods-nextflow-v1.json`. For a plan, use `methods-plan-v1.json`. The command checks the saved numeric input, units, exclusions, pairing and schedule where applicable, then repeats the fixed bootstrap calculation using repository code. It reports `matched` only when the unrounded mean and interval agree with the saved result. With a plan it reports `calculated from plan`. A mismatch stops replay. This check covers numerical agreement. It does not re-run the workflow environment, authenticate authorship or recover the raw table. Retain the original CSV and protocol to audit the mapping.

### Plan a visit analysis

In a personal project or as the lab owner, start a new workflow from a question in **Fast chat** or **Research** with automatic sources. Try this request in a local development chat.

> Track absolute lymphocyte count on days 0, 14, 28, 56 (±2 days). Compare day 56 with baseline.

1. Choose **Lymphocyte counts** or drop a public CSV or TSV into the card. If you already opened a table in project chat, choose **Project visits** before starting another analysis. You can also type `/workflow` followed by your question.
2. Review the question, model and labels. Rename a label for planning or clear it to omit that column. **Send for planning** sends one request containing the question and the displayed nonempty column IDs, labels and inferred types. Solvio excludes the filename, data rows and chat history. Keep sensitive details out of the question and labels. **Map manually** skips the model.
3. Check the proposed roles against the original headers. **Apply mapping** fills the editable fields. Supply missing or ambiguous roles yourself. The browser can read an explicit schedule like the one above from the question. Otherwise, enter the scheduled days, window and follow-up from your study protocol. A model can mistake an identifier for a score or reverse the visit order.
4. Review the units, exclusions and complete pairs. Enter a name and units for your own table. Confirm the mapping and choose **Save to project and review**. The synthetic example has 7 complete pairs at day 56. You can review trajectories without a runner. Each Nextflow run requires its own **Approve and run** decision.

For a table with one row per participant, try “Estimate paired fatigue change in points from baseline to week 8 for each participant.” Choose **Try paired example**. Check that week 8 is the follow-up and 13 pairs contribute. The planner supports the two visit layouts described below. It cannot choose new methods, execute code or approve a run. The question and proposal are temporary. The project stores the reviewed input when you save it.

### Evaluate measurement plans across providers

From a source checkout with Node 22.17 or later, run the fixed synthetic cases without a model first.

```sh
uv run --locked manage.py benchmark_measurement_plans
```

The reference run checks four usable mappings, three questions that require abstention and one valid column mapping with too few complete pairs. The challenge run supplies deliberately unsuitable proposals. All eight should stop before a full mapping is ready. Cases cover competing endpoints, reordered visits, a misleading header, an elapsed day column alongside a visit number, an unspecified follow-up, percent change, mismatched units and insufficient pairs.

To compare configured providers, substitute route IDs from your model catalog. This example assumes routes named `default` and `reviewer`.

```sh
uv run --locked manage.py benchmark_measurement_plans --live --route default --route reviewer > plans.json
```

This operator command makes eight potentially billable requests per route outside lab accounting. It uses the same prompt, timeout, response schema and local checks as project measurement planning. Each model receives the synthetic question and column IDs, labels and types. Rows and reference answers stay local. Ollama, OpenAI-compatible, Anthropic and Bedrock routes use their usual adapters. Set `--effort` only to a level supported by every selected route. Keep `SOLVIO_CLOUD_ONLY=1` on a cloud-only development machine.

Compare runs with matching suite and prompt hashes. Save the checkout revision with the JSON. The report records the route, model, requested effort, elapsed milliseconds and available token counts. The generation ceiling is 2,048 tokens subject to context limits. Solvio still rejects plan text longer than 1,024 characters.

- **Proposal** compares the operation and three roles to the reference. A partial mapping or a refusal to map is an abstention. Five cases have an expected full mapping.
- **Decision** checks whether the browser can calculate coverage from that proposal. Four cases should produce the correct mapping and pair count. Four should be withheld. A missed mapping blocks an eligible case. An incorrect mapping reaches coverage with wrong roles, a wrong count or an ineligible case.
- **Failures** remain in the attempted count. Invalid responses and provider errors earn no credit for abstention or withholding.

These are development checks. They cannot establish accuracy on new studies or replace researcher review. The command never saves a project or launches a workflow.

### Validate plans against public studies

Run the public suite with Node and R installed, including the R packages `nlme`, `boot` and `jsonlite`. It reads the tables from those installations. The first command tests reference and deliberately unsuitable mappings offline. The optional second command makes eight model requests for each named route under the same conditions as the [synthetic evaluation](#evaluate-measurement-plans-across-providers).

```sh
uv run --locked manage.py benchmark_measurement_plans --public
uv run --locked manage.py benchmark_measurement_plans --public --live --route default > public-plans.json
```

R computes reference changes directly from the source tables. Separately, the browser code builds pairs from the proposed columns. Solvio’s fixed paired estimator calculates the mean change. Counts, exclusions and out-of-window rows must match exactly. Mean changes must agree to an absolute or relative tolerance of 1e-12. Only questions and column metadata go to a model. The JSON includes aggregate checks, R package versions and a digest of the cases.

| Public table | Check | Reference result |
| --- | --- | --- |
| [Orthodont](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/Orthodont.html) | Match subjects across ages 8 and 14, with age 12 as a competing follow-up | 27 pairs, +3.9074 mm |
| [BodyWeight](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/BodyWeight.html) | Set the first measurement to elapsed day 0 and compare day 63 with baseline across all diets | 16 pairs, +38.125 g, 16 rows outside the weekly schedule |
| [CD4](https://stat.ethz.ch/R-manual/R-devel/library/boot/html/cd4.html) | Use the original paired rows with generated row keys | 20 pairs, +0.805 in hundreds |
| Modified CD4 | Mask baseline rows 1–3 and follow-up rows 3–5 | 15 of 20 pairs, +0.7193 in hundreds |
| [Theoph](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/Theoph.html) | Request a day schedule with only elapsed hours available | Withhold the mapping |

Three further cases require abstention for an ambiguous follow-up, diet adjustment and percent change. The masked rows are an artificial test of exclusions. The changes are arithmetic checks and do not establish treatment effects.

These tables were new to Solvio’s measurement benchmark. In the first run across three Ollama cloud models, all 12 eligible proposals matched R. One model proposed hours for days. The browser blocked that proposal and the other 11 ineligible requests were declined. After adding an explicit time-unit rule, the same models declined all 12 ineligible requests on a repeat run. Treat repeats as regression checks. The eight cases share four tables, the reference calculations were implemented within this project and prior model exposure is unknown. Independent reviewer assessment and validation on additional unseen studies remain open.

### Analyze paired visits

To try it without a runner, open a personal project chat and enter `/workflow`. Choose **Try paired example**. This loads synthetic fatigue scores from 16 participants. You can also ask “Run a paired change workflow” and supply your own public table.

1. Choose **Paired change** for a new workflow. Use one row per participant. Select **Participant ID**, **Baseline column** and **Follow-up column**. The browser checks all IDs before excluding incomplete rows. IDs are case-sensitive after trimming spaces. Blank, NA, N/A, null and repeated IDs block saving. The server receives no ID column and relies on your confirmation of the pairing.
2. Check that both columns measure the same endpoint on the same scale. Confirm the visit order and missing counts. At least two pairs must be complete. Choose **Save to project and review**. Everyone with project access can download the saved input. It contains the complete pairs in row order, missing visit flags, column names, units and confirmation. The other score in an incomplete pair is discarded. Use only public, non-sensitive data.
3. Choose **Calculate in browser** on the review card for a temporary Pyodide preview. The project input stays saved. With the [measurement runner](#enable-the-measurement-runner) available, **Approve and run** sends one difference per participant and missing positions to Nextflow. The verified result persists in chat and qualifies for cohort comparisons. These actions make no model calls.
4. Hover over a line or ranked bar, or focus the figure and use the arrow keys. **Missing visits by data row** counts the first row after the header as row 1. **Save trajectories SVG** includes individual measurements and row numbers. Removing the project input prevents the plot from loading again. Verified summaries and histograms stay in the private chat.

In the synthetic example, row 4 lacks a baseline score and rows 5 and 14 lack a week 8 score. Of the 13 complete pairs, nine scores decreased, one stayed the same and three increased. Mean change is −7.92 points (95% percentile bootstrap confidence interval approximately −14.00 to −2.00). The simulation illustrates the calculation and provides no evidence of treatment efficacy.

Solvio computes follow-up minus baseline for each complete pair. It resamples participants with replacement 2,000 times using seed 42. The interval describes uncertainty in the **mean change**. Individual lines show observed scores. Review why visits are missing before generalizing to everyone enrolled. This two-visit workflow performs no imputation or adjustment for additional visits, clustering or confounders.

### Explore longitudinal visits

In a local project chat, enter `/workflow` and choose **Try longitudinal example**. The synthetic table tracks fatigue over 12 weeks. Check the schedule, tick the confirmation and choose **Save to project and review**. The trajectories and coverage table appear in chat even without a runner.

For your own public CSV or TSV, ask “Run a longitudinal analysis” or select **Longitudinal visits** under **Analysis**. Use a separate row for each participant visit. For example, these are the first two participants from the synthetic table.

```csv
Participant,Study day,Fatigue
P01,0,34
P01,29,31
P01,56,24
P01,82,20
P02,0,52
P02,27,46
P02,56,NA
P02,84,39
```

1. Select the ID, integer study day relative to baseline and numeric score. Use the same day origin, instrument and scale for everyone. IDs are case-sensitive after trimming. A missing ID or invalid day blocks saving. Rows may be out of order.
2. Enter 3–10 increasing target days beginning at 0, for example `0, 28, 56, 84`. A tolerance of 3 includes days 25 through 31 for day 28. Windows include both edges and cannot overlap. Resolve two records from the same participant in one window before saving, even if one score is blank. The browser counts out-of-window records and omits their days and scores.
3. Choose one follow-up day to compare with day 0. This contrast requires at least two independent participants with both scores. Confirm the mapping, excluded counts and units. The workflow accepts up to 2,000 participants and 10,000 records within the table limits of 1 MiB and 100,000 cells. The saved visit grid is limited to 250,000 bytes.
4. Switch between **Observed scores** and **Change from baseline**. Hover, use the arrow keys or choose **Inspect participant**. Numbers follow the order of first appearance. The axis spaces scheduled visits equally. Inspection shows recorded days. Lines break across missing scores. Diamonds show the mean for participants contributing to the displayed measure at each visit.
5. Use **Calculate in browser** for a temporary interval or **Approve and run** with a configured Nextflow runner for a verified result. Only the chosen contrast goes to the runner. The other visits are descriptive. **Save visit SVG** contains individual trajectories. **Coverage JSON** contains aggregate visit summaries. Review **Draft coverage follow-up** before sending any summaries to a model.

**Reading the table.** The denominator for coverage is everyone represented in the file, including participants with only out-of-window records. An absent visit means there was no record in that window. A missing score means a record was present with a blank, NA, N/A or null score. The retention denominator is everyone with a baseline score. In the full example, 12 of 16 participants had a day 84 score and 11 of 15 baseline participants also had a day 84 score. Only those 11 contribute to the mean paired change of −12.36 points. Eight participants had scores at every visit.

An internal gap falls between observed scores. Missing assessments at the end can occur in the same participant. Neither establishes withdrawal. There is no imputation, repeated-measures model or inference about a treatment effect. Changing sample composition can shift visit means.

**Project access.** IDs stay in the browser. Anyone with access to the project can download grouped in-window scores, relative days, missing positions, schedule, endpoint, units, confirmation and the excluded record count. These data can still be identifying. Use only public, non-sensitive inputs. Removing the input prevents future trajectory loads. Aggregate summaries remain in the private chat. New versions and verified comparisons must use the same endpoint, units, schedule, windows and selected follow-up.

### Compare longitudinal cohorts

Use **Compare visits** to check one cohort or compare up to eight saved reviews from your own chats in the same project. This descriptive analysis runs without a model or Nextflow. Each review must still have its saved input and use the same score column, units, workflow method, scheduled days, tolerance and selected follow-up.

1. In a local project chat, enter `/workflow`, choose **Try longitudinal example**, confirm the mapping and choose **Save to project and review**. Repeat with **Try second cohort** in the same project.
2. Choose **Compare visits** on a review or ask “Compare longitudinal cohorts”. The button preselects that review. Choose the other cohort and give them distinct labels. Check the number with scores on each day, including intermediate visits. Confirm your review and choose **Add comparison to chat**.
3. Select a day on the plot or use **Follow-up**. Each blue point shows the mean change among participants with both baseline and that visit. The orange diamonds restrict the same calculation to participants with scores at every scheduled visit. The last table column subtracts the available-pair mean from the complete-case mean. Fewer than two participants produces a gap and an unavailable mean.
4. Choose **Retention** to compare the proportion of participants with a baseline score who also have a score at each follow-up. The complete-case proportion uses the same baseline denominator and stays constant. **Reference cohort** changes the group subtracted from each other cohort. Differences in proportions are in percentage points.
5. **Save comparison SVG** saves the displayed plot. **Visit comparison JSON** includes the aggregate snapshot, source checksums, selected day, measure, reference and differences. **Draft sensitivity follow-up** prepares a question about the displayed estimates. Review the text before sharing it with your model.

The second synthetic cohort illustrates why the populations matter. At day 84, the nine available pairs have a mean change of −4 points. The six complete cases have a mean change of +1.5 points. Solvio flags the reversal. Check whether the participants who missed visits differ from those with complete follow-up. Neither estimate establishes a treatment effect or rules out selection bias. Solvio performs no imputation and cannot determine whether cohorts overlap.

The saved comparison contains aggregate summaries and remains readable after an input is removed. Creating another comparison requires access to the original inputs. Earlier comparisons keep their original content. To see the sensitivity analysis on previously verified longitudinal runs, create a fresh [verified comparison](#compare-verified-cohorts) and open **Compare all visits and complete cases**. Bootstrap intervals there apply only to the original verified follow-up estimates.

### Compare verified cohorts

Suppose three sites used the same fatigue scale at week 8. In the project chat, choose **Compare cohorts** on a verified result, type “Compare my verified results”, or open **`/workflow` → Compare verified results**. The comparison uses existing results. The runner can be offline.

1. Select two to eight inputs from your own chats in this project. The first selection sets the reference. You see the latest verified run per retained input version, including runs from separate workflows. The picker excludes results from other members’ chats, deleted inputs and runs that fail verification.
2. Give each group a distinct label, such as “North” or “Central”. Solvio requires an exact match on column name, units and calculation method. Paired results require the same baseline and follow-up columns in the same order. They cannot be mixed with single-visit means. Solvio performs no unit conversion. Check that the labels describe the same endpoint, visit, instrument, scale direction and unit of observation. If columns differ, verify their definitions before preparing comparable inputs.
3. Review the number and fraction of missing observations in each cohort. If there are missing rows, confirm the review before choosing **Add comparison to chat**. Solvio flags differences in missing rates, identical input values and unavailable intervals. An identical input can indicate a duplicated cohort.
4. Choose **Mean and interval** or **Missing data**. Select a row or use **Reference** to change the baseline for the differences table. Each difference is the row value minus the reference value. Missing rates use all input rows as the denominator and their differences are in percentage points. **Save SVG** exports the current figure. **Comparison JSON** includes unrounded summaries, selected view, reference, versions and source checksums.
5. **Draft follow-up** puts the summaries and interpretation limits in the composer. Review the contents before sending them to a model. Saving a comparison copies the summaries to the private chat. It does not copy input values or launch another calculation. A saved snapshot remains after you remove a source input.

The intervals describe individual means. Their overlap cannot establish a between-group effect. A newer input version could include some of the same participants. Solvio has no participant identifiers in this workflow and cannot determine overlap, pairing across cohorts or independence. Check whether missingness or different eligibility criteria could explain the pattern before interpreting the differences.

### Interpret verified cohorts with PubMed

In a local project chat, [compare verified cohorts](#compare-verified-cohorts) and select a reference group. Use **Interpret with PubMed** below the comparison table. In Fast chat or default Research mode, try “Compare these results with the literature” or “Draft a discussion using PubMed on walking distance, rehabilitation”. This opens the latest verified comparison in this chat and lets you edit the terms. To use an earlier comparison, open its own control. This requires PubMed access and an editable project. Saved visit reviews alone do not qualify.

1. Enter up to three public search phrases separated by commas. For a walking-distance study, try `six minute walk, pulmonary rehabilitation`. Describe the population, measurement scale or follow-up in the model question if needed. Keep both fields free of private information.
2. Confirm the numbered groups and whether the comparison uses synthetic data. Choose **Review PubMed query**. Solvio rechecks the original comparison against the saved inputs and verified results. A missing input or changed result blocks a new request.
3. Inspect the exact query and any fallback before **Approve and search**. Cancel to stop without a lookup or model call. Only search terms go to the configured PubMed service. General web search stays off.
4. After approval, the selected model receives your question, endpoint and units, method, available visit window, numbered aggregate estimates, intervals, differences, counts and eligible abstract passages. Solvio omits the original cohort names, individual observations, project notes and earlier chat messages. Avoid entering those details yourself.
5. Solvio drafts a discussion. If it selects any findings, a second call to the same model checks each proposed finding against its exact sentence and the comparison against the group summaries. It also looks for contrary findings elsewhere in the retrieved sample. Neither step runs a new search.
6. Open **Citation checks** below the discussion. Inspect each finding, proposed comparison, source passage, decision and reason. Select the passage link to read more context. **Verified cohort comparison** returns to the chart.

### Review and replay a discussion

Only findings with suggested support enter the literature section. The model can select up to three publications or abstain. Solvio withholds unclear and contradicted claims. It checks selected numbers, denominators and wording for overstatement and can override an optimistic model judgment. If review fails, the local summary remains available and the proposed claims stay out of the discussion. Older one-call interpretations keep their original passage links.

Compare each flagged pair in context. Solvio also checks other eligible passages for explicit changes in opposite directions for the same named outcome. A possible conflict requires matching stated units and visits. Shared identifiers, mismatched measures and ambiguous wording need further review. At most three candidate passages appear per selected paper. These checks can miss differences or flag unrelated findings. The local interpretation and the model’s judgments still need independent scientific review. Look for overlapping cohorts, selection bias, confounding and different scale directions. The displayed intervals describe individual means. No pooling or between-group significance test is implied.

- **Save discussion** downloads the Markdown draft, limitations, numbered references, review decisions and checksums.
- **Save replay JSON** includes the question, unrounded aggregate inputs, retrieved records, search history, model settings, proposals (including withheld text) and review judgments. Keep this file private.

From the same Solvio version, run `uv run --locked manage.py replay_discussion solvio-discussion.json > replay.md`. Compare the result with the saved Markdown using `cmp solvio-discussion.md replay.md`. Replay checks the snapshot digest, reapplies the passage and wording checks and regenerates the text without network access or inference. This detects inconsistent edits. It cannot authenticate the author or prove the saved interpretation is correct. Use the [cohort report](#save-and-replay-a-cohort-report) separately to recompute the original numerical results.

### Save and replay a cohort report

In a local project chat, open a [visit comparison](#compare-longitudinal-cohorts) or [verified comparison](#compare-verified-cohorts). Choose the reference cohort, chart and, for visits, follow-up day. Expand **Research report and reproducible methods** directly below the results.

1. **Save printable report** downloads a standalone HTML file with the current chart, results, methods, limitations and source versions. Open it offline and use the browser’s Print command to create a PDF.
2. **Save replay JSON** downloads unrounded results and the methods for every cohort. A verified report covers the original estimates, percentile intervals and differences in means and missing rates. A visit report covers every scheduled day, including paired and complete-case changes, missing assessments, retention differences and direction reversals. The original planned follow-up may differ from the selected day. The descriptive visit report does not transfer an interval to another day.
3. From project **Artifacts**, download each listed measurement version separately. Preserve the original inputs before removing a project artifact. Files can be renamed and supplied in any order. Use one input per cohort.

```sh
uv run --locked manage.py replay_comparison cohort-report.json north.json south.json
uv run --locked manage.py replay_comparison visit-report.json south.json north.json
```

Use the command matching your report. Replay matches inputs by checksum, validates the endpoint, units, method, pairing and schedule, and recalculates the numerical results offline. It stops on missing inputs or numerical disagreement. A `matched` result verifies agreement with the supplied data. It cannot authenticate the labels, snapshot, execution history or printed file. Keep the raw tables, protocol and original Solvio revision for an audit.

Neither export includes participant rows. Check titles, labels and small aggregate counts before sharing. The separate measurement files contain individual observations and should stay private.

### Enable the measurement runner

Use a private local checkout, loopback-only web server and rootless Podman. Complete [the offline rehearsal](#start-with-a-reproducible-comparison) first to prepare the pinned Nextflow archives and Seaborn image. Restricted PostgreSQL users also need the [measurement input policy](postgres.md#project-measurement-inputs).

Set `SOLVIO_MEASUREMENT_USER_ID` to one account’s numeric ID on the web service and worker. Leave `SOLVIO_MEASUREMENT_LAB_ID` unset for that account’s personal projects, or set it to a single lab UUID for that lab only. Restart both processes. Leave these settings unset on shared hosts. Production disables the pilot.

In a separate terminal, substitute the full local Seaborn image ID and adjust the Podman connection as in the rehearsal.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.measurement --connection podman-machine --image FIGURE_IMAGE_ID --max-runs 3
```

The private runner accepts one job at a time, with 1–100 attempts per startup (default 1). It receives only numeric values, missing markers and verification fields. Nextflow uses a local executor in an offline container with 1 CPU, 512 MiB and 120 seconds. Verification runs separately. No arbitrary code, additional pipelines or cluster access are enabled. A stopped or failed attempt can consume a slot. There is no automatic retry. Use **Runner dashboard** to check availability. **Pause new project launches** covers measurement and differential abundance jobs. Personal Week 8 limits apply only to that example.

## Review a Nextflow plan in chat

In a [local development checkout](system.md#run-locally), sign in and start a new chat or open an existing one. For a lab project you need the owner or editor role. Keep the worker running and a model route configured as for regular chat. This review uses no model calls or model quota.

1. Ask “Run the Week 8 fatigue workflow on synthetic data” or type `/pipeline` and select the workflow review. Check the status on the card. **Runner available** means the private runner matched the plan when requested. **Review only** explains any missing setup. A status check reserves no resources. The only input is the bundled synthetic fatigue table. The review accepts no uploads or custom code.
2. Check which scores are missing and how the workflow calculates the estimate. Open **Software, inputs and expected files** to see versions, the resampling seed and checksums. Choose **Download plan JSON** to keep the specification.
3. Choose **Approve plan** or **Decline** before the review expires (30 minutes by default) while the preview is the latest turn. The decision stays in your private transcript. Use **View original plan** to revisit the exact proposal. Request a fresh preview after another turn, a project change or an expired review.

**Approval records your review only.** It gives no permission to launch a job. The optional launch pilot requires a second confirmation. The review does not send the plan to a model or include it in a shared chat copy.

## Launch the synthetic workflow from chat

**Development only, after alpha.3.** This pilot runs the fixed Week 8 example once per runner startup by default. [Repeat runs](#configure-repeat-runs) are optional. It requires a local checkout, a named account, a loopback-only web server and a private operating system account. Leave the setting unset on shared systems. Lab workspaces, projects, guest sessions and production deployments cannot launch it.

1. Run the [disposable cluster test](#run-a-disposable-test-cluster) once with `--download` to prepare the archives and Podman layers. Repeat without `--download` to check the offline cache. Keep the same local figure image ID.
2. Set `SOLVIO_NEXTFLOW_PILOT_USER_ID` to the numeric ID of your existing Solvio account in the web and worker environments. To look it up, substitute your username for `reviewer` in `uv run manage.py shell -c "from django.contrib.auth.models import User; print(User.objects.get(username='reviewer').pk)"`. Restart those processes. Leave model and cluster credentials out of the runner environment.
3. In a separate terminal at the repository root, replace `FIGURE_IMAGE_ID` below with the full 64-character image ID. Omit `--connection podman-machine` for the default local engine.

   ```sh
   env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.runner --connection podman-machine --image FIGURE_IMAGE_ID
   ```

4. Wait for the runner to finish startup. In **Personal workspace**, open a chat outside a project. Ask “Run a Nextflow demo with sample data” or use `/pipeline`. Check the attempt number and choose **Approve plan**. Check **Image IDs and limits** against the runner’s Slurm image. Choose **Run synthetic workflow** while the approval is the latest turn and the review is still valid. If you only see a recorded decision, check the account, workspace and runner and request a fresh preview.
5. Follow progress in chat. You can reload the page while the worker is running. **Stop workflow** requests cancellation and discards the result. On success, check the estimate and histogram. **Save PNG** downloads the figure and **Run JSON** downloads the plan digest, runner details, Nextflow session, four Slurm job IDs, summary and figure checksum. **Draft follow-up** puts the summary and an editable question in the composer. Only sending the draft requests a model response.

The worker sends two fingerprints over a private Unix socket. The runner receives no uploaded data, chat messages, commands or user-selected paths. It verifies the fixed plan and uses the exact reviewed image IDs. The Slurm container has one CPU, 512 MiB of memory, a private network and a 120-second lifetime. The runner then checks the estimate and PNG bytes against a separate offline reference calculation. The scheduler job IDs include the planned plotting failure and its successful retry.

**When finished**, stop the runner with Ctrl+C. A browser reload can reconnect to the worker. Worker or runner failure does not trigger automatic resubmission. The transcript holds the verified result in the private chat. The [project import](#review-a-recovered-figure-in-a-project) requires the separate host restart test.

### Configure repeat runs

To try three personal runs without restarting the runner, use the setup above with two changes.

1. As a local superuser, open **Administration → Pipeline execution policy → Local Nextflow runners** at `/admin/solvio/pipelineexecutionpolicy/1/change/`. Set **Personal attempts per runner startup** to **3** and save. Optionally shorten the **Personal review window** from 30 minutes to 1–30 minutes. The clock starts when the plan is created.
2. Append `--max-runs 3` to the runner command. The smaller of the two limits applies. Each defaults to one and can go up to 100. The runner accepts one job at a time. Once it accepts a launch, even a cancelled or failed attempt counts. Viewing or declining a plan spends no attempts.

After the first verified result, choose **Review another run** or type “Run it again” as the next message. Check **Attempt 2 of 3**, approve the new plan and confirm the launch. Each attempt has a fresh identity. Only one of two competing launches for the same attempt can succeed. Restarting the runner resets its count and invalidates earlier offers. This limit applies per process startup, not per day or per chat.

Set the personal limit to **0** to pause new personal launches. **Pause new project launches** separately blocks new differential abundance jobs while keeping readiness checks and recovery available. Saving the policy takes effect without a web restart and invalidates outstanding launch permissions, including queued requests that have yet to pass the worker check. Running jobs can finish. Request a fresh personal plan or repeat the project readiness check after a change.

The policy applies to local development only. It cannot start a service, designate an account or lab, override a lab approval or increase the runner’s resource limits. Django records edits in the admin history.

### Monitor runners and launch decisions

In a local development installation, sign in as a superuser and open **Account → Runner dashboard** or **Administration → Runner dashboard** at `/admin/solvio/runnerevent/`. The **Execution policy** link opens [the launch controls](#configure-repeat-runs). The dashboard itself is read-only.

- **Refresh status** checks the three private sockets. An idle service can still require an eligible account, lab approval, an unexpired plan and a resource check. The project status probe skips staging, image inspection and job reservation. If it shows **Unknown**, check that the project service has been restarted with the dashboard release.
- **Last 24 hours** summarizes all pilots regardless of the history filters. Verified results include recovered project results. A review-only preview can explain a disabled or exhausted runner without counting as a blocked submission. The blocked count includes rejected launch requests and failed readiness checks.
- **Execution history** lists events in UTC with filters for workflow and event. Follow a short reference from queueing to the outcome. A reconnect keeps the original reference. A queued request alone does not establish that the runner started a job. Check the original chat after an unexpected interruption.
- **Resource usage** includes the verified task count and elapsed worker time from dispatch checks through verification. A recovered result has no continuous timer. For the Week 8 example, the four tasks include the planned plot failure and retry. When the isolated container exposes matching cgroup limits and counters, Solvio records cumulative CPU seconds and peak memory for the Slurm container through the end of the test. The separate reference calculation is excluded. The daily cards show total measured CPU time and the largest single memory peak. Project task limits describe the configuration. Project CPU and memory measurements are unavailable. A dash means no reading.

History begins after migration `0033_runner_events`. Existing chats are never scanned for past runs. The operational log keeps timestamps, workflow and outcome codes, reason categories, short references, attempt numbers and measurements separately from chats. It excludes names, prompts, inputs, results, host paths and launch credentials. Deleting a chat leaves the event history intact. There is no automatic event expiry in this pilot.

## What happens when a plot fails?

The [example pipeline](../deploy/nextflow/main.nf) asks for the mean week 8 fatigue score in a synthetic cohort. Nextflow manages the order of the tasks and remembers completed work. With the Slurm executor, Slurm schedules each new task as a batch job.

| Task | First attempt | After Nextflow resumes |
| --- | --- | --- |
| Select measurements | Keep 14 of 16 scores | Reuse the same 14 scores |
| Estimate the mean | 44.571 points with a 95% bootstrap interval of 37.214 to 52.216 | Reuse the estimate and interval |
| Draw the histogram | Stop deliberately before writing the plot | Run only this task again and verify the PNG |

The commands below accept only the bundled example. They take no prompts, uploaded tables or user-supplied pipelines. For a comparable calculation with your own public data, [try the bootstrap example in chat](bootstrap-pilot.md#try-the-sample).

## Start with a reproducible comparison

Complete [local setup](system.md#run-locally) and use a rootless Linux Podman engine with seccomp and cgroups v2. On macOS, start the Podman machine. Build the [Seaborn figure image](analysis-environments.md#build-once) and keep its full local image ID. The web service and queue can stay stopped. The test uses one CPU and a 512 MiB memory limit per run container. ARM64 has been exercised. The x86-64 pins are included for testing on a second host.

Review the [pinned downloads](../deploy/nextflow/runtime.py) and [build recipe](../deploy/nextflow/Containerfile) first. From the repository root with dependencies installed, replace `FIGURE_IMAGE_ID` below. Adjust the connection name or omit `--connection podman-machine` when using a local Linux socket.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --download
```

The first invocation permits the host test command to fetch about 100 MB of pinned files from GitHub Releases and Debian. It checks byte counts and SHA-256 digests before using the files. These include the [Nextflow standalone distribution](https://docs.seqera.io/nextflow/install), a Linux Java runtime and the process utility used for task tracing. Omit `--download` to repeat offline with the cache in `.solvio/nextflow/`. The local executor image build and run have networking disabled. The test image adds a writable, executable temporary work directory for Nextflow. It has no host mounts or container socket.

### What a passing run means

1. The host runs the standard figure calculation on the bundled synthetic fatigue table. Nextflow separately selects Week 8, excludes one blank and one NA, then computes the bootstrap mean and percentile interval using 2,000 resamples and seed 42.
2. The harness deliberately makes the histogram task exit with code 42. It checks the first two outputs, verifies that no plot was published and starts a second Nextflow process with the original session ID. Both processes share a temporary task cache and work directory. They disappear with the container.
3. The second trace must report `CACHED` for projection and estimation and `COMPLETED` for a fresh plot task. The test checks the intermediate hashes, unrounded summary and PNG bytes against the reference. Both paths use the same calculation and plotting code. This tests execution and recovery. Independent statistical validation remains separate.

A successful command prints a new directory under `output/nextflow/`. Open `figure.png` and `manifest.json` there. The manifest includes both task traces, session ID, local process IDs, pinned image and source hashes, settings, output hashes and expected bin counts. Expect 14 complete measurements, a mean of 44.571 points, a 95% interval of 37.214 to 52.216 and four counts of 3, 6, 4 and 1. The local process IDs are specific to this disposable container.

For offline unit checks without Podman, run `uv run pytest -q tests/test_nextflow.py`.

## Run a disposable test cluster

The [test image](../deploy/slurm/Containerfile) runs one Slurm controller, one compute daemon, MUNGE and the Nextflow submitter as separate processes in the same rootless container. They share a temporary working directory. The [Slurm executor](https://docs.seqera.io/nextflow/reference/executor/slurm) submits actual batch jobs. The test uses one CPU, 512 MiB of memory and at most 256 processes. The container expires after 120 seconds.

Use the same figure image and Podman connection as above. Review the [Slurm configuration](../deploy/slurm/slurm.conf), [rehearsal script](../deploy/slurm/cluster.py) and [host command](../deploy/nextflow/rehearse.py) first.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --slurm --download
```

With `--download`, the host fetches the pinned Slurm 26.05.6 archive from SchedMD and checks its size and SHA-256. The Slurm build also installs Debian packages over HTTPS. These packages follow the Bookworm repositories, so clean builds may differ. The first build compiles Slurm and can take several minutes. Omit `--download` for subsequent offline builds while the archives and Podman build layers are cached. If layers were removed or the base changed, repeat with `--download`.

**Isolation.** Slurm needs an interface beyond loopback on the tested VM. Each run gets a temporary [internal Podman network](https://docs.podman.io/en/latest/markdown/podman-network-create.1.html#internal) with DNS disabled and no published ports. The harness checks for a default IPv4 route before starting Slurm. The controller, node and job all use the same non-root test identity and a freshly generated MUNGE key. Podman enforces resource limits on the whole container. The [Slurm cgroup plugin](https://slurm.schedmd.com/cgroup.conf.html) is disabled inside it. This configuration is only for the synthetic test. Keep the host socket, home directory, real credentials, research data and application database outside. The production and local analysis runners retain their own network policies.

### Recover a lost submission receipt

The [test submitter](../deploy/slurm/submission.py) records a run ID, task directory and script checksum in SQLite before calling `sbatch`. Slurm accepts the first workflow task on hold. The submitting process deliberately exits before recording the returned job ID. A second process must find one matching scheduler job by run and attempt, verify the test user, partition and working directory, then save the original job ID before releasing the hold. If the job is missing, ambiguous or mismatched, the test stops without submitting another copy.

This checks loss of a submitting process while both the journal and Slurm controller survive. The journal lives in temporary container storage. It cannot recover a deleted container, a lost scheduler database or an entire deployment. The later plot failure separately tests Nextflow’s cached task recovery.

### Restart the job observer

**Development check after alpha.3.** What if the process monitoring a queued job exits before it lets that job run? After the first successful Slurm test, use the same local image and cached build inputs. Add `--reconnect` to the Slurm command.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --slurm --reconnect
```

1. The host starts a detached, disposable cluster. The first projection job stays on hold after the submitter recovers its ID. An observer checks the live job, writes its run and task identity to a private temporary file on the host and exits with code 75.
2. A new observer reads that checkpoint through standard input. It checks the journal, working directory, script digest, job ID, test user, partition and user hold against the surviving scheduler. A missing or ambiguous match stops the test. Neither observer submits a new job.
3. The replacement records its claim in SQLite before releasing the original job. A second attempt cannot release it again, even if the first release reply is lost. An uncertain release stops the test and requires investigation.
4. The host compares the checkpoint with the final submission receipt and Nextflow trace before saving the verified result. It removes the temporary checkpoint, test container and private network on exit.

This exercises two separate observer processes in the same disposable container. The host command, Nextflow process, scheduler and journal stay alive during the handoff. The test does not cover a host restart, application permissions or a production cluster.

### Restart the host command

**Development check after alpha.3.** Start a workflow and exit while the first projection job is on hold. A fresh command can recover that task while Nextflow, Slurm and the submission journal survive inside the detached Podman container.

Prepare the [single-node test](#run-a-disposable-test-cluster) first. Replace `FIGURE_IMAGE_ID` in both commands. The container expires **120 seconds after launch**, including scheduler startup. Run the second command immediately with the checkpoint ID printed by the first.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --slurm --pause-host
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --slurm --resume-host CHECKPOINT_ID
```

The first command writes a private file under `.solvio/nextflow/handoffs/`. Its ID is a SHA-256 digest of the checkpoint. Use the same trusted checkout, Podman connection and figure image. The second command checks the file, runner profile, workflow sources, runtime versions, container identity and network. It reconnects without rebuilding images or submitting a replacement workflow.

Only one process can claim the checkpoint. After that claim a failure ends the test. If the container has already expired, run the resume command once to remove the matching labeled network and checkpoint. Abandoning the test without resuming can leave those two resources behind.

This covers a host process exit **after** the checkpoint is written. A machine reboot, loss of the Podman VM or a second interruption during collection is outside this test. The checkpoint grants no access to Solvio projects.

### Check the scheduler report

Open the printed output directory. In `manifest.json`, confirm `executor` is `slurm` and inspect `scheduler` alongside the two Nextflow traces.

| Check | Expected record |
| --- | --- |
| Cancellation | A separate held job moves from pending to running, creates a marker, then reaches cancelled after `scancel`. The queue drains. |
| Lost receipt | The first entry in `scheduler.receipts` shows `PENDING` under `recovered`. Its job ID matches the first projection task. |
| Observer restart (with `--reconnect`) | `scheduler.reconnect.observerExit` is 75. The recorded job matches `first.PROJECT.native_id`. The manifest retains the SHA-256 digest of the temporary checkpoint. |
| Host command restart (with `--resume-host`) | The same observer checks pass. `scheduler.reconnect.hostCheckpoint` matches the ID printed by the first command. Reusing that ID fails. |
| First attempt | Projection and estimation complete. The histogram fails with exit code 42. No figure is published. |
| Resume | The two cached steps keep their original scheduler IDs. The histogram gets a new ID and completes. |
| Reconciliation | All four workflow jobs and the cancellation probe are accounted for. No extra jobs remain. Task exit codes agree with Slurm. The summary and PNG match the reference runner. |

Run `uv run pytest -q tests/test_nextflow.py tests/test_slurm.py tests/test_recovered.py` for offline checks. These tests use simulated scheduler responses. The developer command above is the live integration check.

### Review a recovered figure in a project

**Development only, after alpha.3.** A trusted operator can import the synthetic Week 8 fatigue result from a successful `--resume-host` run. Keep the **Recovered manifest SHA-256** value printed by that command separately from the output files. A checksum calculated from a copy of the files cannot establish their origin. If you lost the trusted value, repeat the test.

Open the destination project. Copy the project UUID after `#project/` and, for a lab project, the lab UUID after `?lab=`. Replace the placeholders below. Use the directory name beginning with `run-` under `output/nextflow/`. Use an active lab owner or editor account with access to the project. For a personal project, use its owner and omit `--lab LAB_UUID`.

```sh
uv run manage.py import_rehearsal RUN_DIRECTORY --manifest-sha256 MANIFEST_DIGEST --user USERNAME --project PROJECT_UUID --lab LAB_UUID
```

The command checks permissions before reading files and again before saving. It checks the manifest, scheduler receipts, task traces, reference statistics and figure bytes. The project stores a signed summary and PNG with their verification details. Logs, host paths and checkpoints stay outside the project. The command records the named account in lab activity and accepts a run only once per project while it remains saved.

Refresh the project and open **Artifacts → Week 8 fatigue · Synthetic cohort**. Check the mean of 44.571 points for 14 participants and the two missing scores. Use **Verification details** to compare digests or **Download PNG** to save the figure. Each preview and download checks project permissions and the saved signature. Removing access prevents future reads. Previously downloaded files remain with their recipients.

### Ask about a recovered figure in chat

This development test requires a signed-in project member, an enabled model and the [imported synthetic result](#review-a-recovered-figure-in-a-project). SQLite and standard PostgreSQL need no extra setup. For the restricted PostgreSQL profile, first enable the [optional figure policy](postgres.md#optional-development-check-for-recovered-figures).

- **Start a new project chat.** Expand the verified result in **Artifacts** and choose **Open in chat**.
- **Keep the current project chat.** Choose **Add project context → Recovered figures**, expand the result and select **Link to this chat**. Clear any other selection or attachment first.

The histogram appears in the transcript without calling a model. Try asking *How many scores contributed to the estimate, and what would we need to know about the missing scores before interpreting the mean?*

While the figure is selected, each Fast chat question sends the verified summary and bin counts to your selected model. The model can also see recent discussion of that same result. The PNG, individual scores and run files stay out of the prompt. Remove the selection with **×** to ask an unrelated question. After reopening the thread, choose **Ask about this figure** to select it again.

The chat stores a link to the project artifact and its manifest digest. Solvio checks access and integrity again when loading the figure, downloading it or preparing an answer. Moving the chat to another project or deleting the artifact prevents further use of the link. Previous answers may quote values and remain in the private transcript. Solvio excludes these exchanges from automatic history for unrelated questions, compact briefs and shared chat previews.

Submitting work from chat to an institutional cluster remains planned.

## Acceptance checks

**Planned checks for institutional use.** The [roadmap](roadmap.md#remaining-work) includes application-level submission and recovery, multi-node storage and site-specific testing. A local rehearsal does not establish multi-user isolation or institutional readiness.

| Scenario | Expected behavior |
| --- | --- |
| The application restarts during a submission | Reopen the journal outside the worker container. Reconcile scheduler IDs and permissions before scheduling more work. |
| A task waits for a busy node | Show queued and running states separately. Keep the chat usable after refresh. |
| A user cancels | Stop further scheduling, [cancel outstanding jobs](https://slurm.schedmd.com/scancel.html) and verify terminal states before reporting success. Retain no partial result as complete. |
| The plot fails or the submission process stops | Reconcile active jobs, require a reviewed retry and check which tasks actually ran. [Nextflow resume](https://docs.seqera.io/nextflow/cache-and-resume) needs both task cache metadata and corresponding work outputs. Retain both within the test window. |
| A cached output is missing or changed | Check output hashes separately before reuse. Reject an invalid result and recompute affected work. Require new approval when inputs, parameters, workflow or destination change. |
| Access is revoked or a quota is exhausted | Block new work, restrict artifact retrieval, record the decision and clean up the test workspace according to policy. |

## Validate at a participating institution

Ask a sponsoring investigator and the computing team for an account association, approved launch host, test partition, resource limits, scratch path, retention rules and supported software environment. Confirm how each user's identity will be represented and who can cancel jobs. Use a site-approved submission service with reviewed workflow IDs and typed parameters. Keep credentials and command construction out of chat.

Repeat the synthetic comparison under site supervision. Confirm accounting, filesystem permissions, fair-share behavior, preemption and cleanup there. A laptop rehearsal cannot establish site compatibility or production performance.
