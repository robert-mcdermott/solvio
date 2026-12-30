# Inspect an AnnData file

Before comparing cohorts, check whether observations can be linked to donors, samples and visits. You can inspect a file in Data Chat or from the command line. Both use a local rootless Podman runner and accept **public or synthetic data only**. Inspection in Data Chat is optional, off by default and limited to personal workspaces on a single-user local installation. It is not available in labs or production. Build the analysis image from the checkout that you run.

## What is a donor?

A **donor** is the individual whose cells or tissue were sampled. In a human study this is usually a participant or patient. For example, a study of immune cells might record fluorescence in blood samples collected from the same participants at two visits.

| Level | Example | What to check |
| --- | --- | --- |
| Donor | One study participant | The ID stays the same across visits and identifies only one individual. |
| Visit | Week 0 or week 4 | Confirm the schedule and units. |
| Sample | One blood specimen | A participant can provide multiple specimens. |
| Observation | One measured cell | Confirm what each row represents in this file. |

If 20 participants each contribute 500 cells, the study has 10,000 cell measurements from 20 people. Counting all those cells as independent participants would overstate the size of the study. For a participant-level question, first summarize the cells for each person. For a question about change over time, [compare measurements within the same people](#compare-two-visits).

## Inspect in Data Chat

1. After [enabling the runner](#enable-data-chat), open a personal workspace. Drop a single public or synthetic `.h5ad` file onto chat or use **Tools → Data → Choose file**. The attachment button works too.
2. Review the destination and choose **Approve & inspect in Podman**. This sends the entire file to the loopback web service and its private runner. The browser keeps your filename and draft out of the upload. Inspection uses no model and saves no run to the database. The web server can temporarily buffer uploads on disk.
3. Check counts, units and missingness. **Download inventory JSON** exports the same verified inventory as the command line. Keep the identifiers of the input and environment for reproducibility.
4. [Plan from a question](#plan-from-a-question) or review the proposed donor, sample, condition and visit fields manually. Multiple matches and fields with no recorded values stay unmapped. Change any suggestion or leave it unmapped. Select **Confirm mapping** to include your choices in **Download review JSON**. Changing a field requires confirmation again. Confirmation alone makes no further request.
5. Optionally [check donor coverage](#check-donor-coverage) or [summarize a numeric measurement](#summarize-donor-medians) and download the results.
6. Choose [**Save chart to chat** or **Save summary only**](#discuss-an-anndata-result) to keep a result in the conversation. **Close analysis** restores your draft. Leaving or refreshing discards unsaved results. Signed-in researchers can also [save completed reviews](#save-and-compare-reviews) to a personal project.

## Discuss an AnnData result

Try the [synthetic longitudinal example](#compare-two-visits). After the paired run, select **Paired change** and open **Review summary and settings**. Check the units, visit order, group labels and small counts. Check **Mark as synthetic example** for the tutorial file. Solvio does not infer whether uploaded data are synthetic.

- **Save chart to chat** keeps the summary and all displayed groups for the selected metric. Counts distinguish observations from distinct donor IDs. For donor medians and paired changes, the chart retains the contributing and total counts, medians and quartiles. With fewer than two contributors, estimates stay unavailable. The original file, inventory, draft and individual identifiers are excluded. Group names and small counts can still be sensitive.
- **Save summary only** keeps up to eight estimates plus context about the calculation. Annotation checks summarize the fields with the most missing observations. To get the full plot later, open a saved project review or approve a new run with the original file. An abbreviated summary cannot verify a recalculation.
- Select a group and choose **Ask about selection**. Try “Which visits were compared and how many donors contributed?” The model receives the summary and selected values when you send the follow-up. Saving alone makes no model call. Ask “Show the paired change chart again” to return to a saved chart.
- A saved AnnData review in **Artifacts** can start a new chat in its project without another upload. Saving to chat stores a separate copy under chat retention rules. Keep your [reproducibility bundle](#export-and-verify-a-bundle) and source file for replay.

## Plan from a question

Try “How many donors have data at every visit in each cohort? Plot the donor counts.” Type it in chat before attaching the file or use **Plan an analysis** after inspection. The browser proposes steps for recognized drafts using local rules. Use **Plan in browser** to try another question.

For optional model assistance, select **Ask model to plan**. Check the model and the exact question (up to 2,000 characters). Remove any sensitive details you typed before choosing **Send question only**. Solvio sends one planning request without adding the file, field names, counts or chat history. The model can propose only the supported checks and figures. It cannot start a run.

Review the grouping, figure and checks. **Check every visit** requires at least two recorded visit levels. **Check sample IDs** looks for a sample associated with multiple donors. Resolve any missing mappings, confirm them and [approve the coverage run](#check-donor-coverage) separately. One offline Podman run computes the grouped counts and any requested single-visit summaries. Comparing two visits adds a second approved run. The browser prepares the figure and report. Coverage JSON retains the full aggregate result, including all-visit counts even when you omit that display step, and records the versioned plan, its source and whether you edited it. It omits the question.

For “Which annotation fields have missing values?” choose **Run annotation check in browser**. This ranks fields by missing observations using the existing inventory. It requires no second upload. Download the results before editing the question, plan or mapping, since edits clear temporary results.

These checks cover the entire file. They cannot select a subset of observations, list individual donors, evaluate expression or execute generated code.

## Summarize donor medians

Try “Plot donor medians of fluorescence by cohort and visit.” Use the [synthetic cohort](#try-a-synthetic-cohort).

1. Inspect the file and select **Try donor summaries** or plan your own question. You can also select **Summarize donor medians** in a grouped plan. Choose **Condition and visit** to keep visits separate. Selecting just one dimension pools observations across the other.
2. Check the donor, condition and visit mappings. Under **Measurement**, select `fluorescence` (AU). Confirm that the field measures the same quantity on the same scale across groups. Never choose identifiers or category codes as measurements. Solvio offers recorded numeric observation columns, including nullable integers. The inspector excludes booleans, text and categoricals. Measurement magnitudes must be at most 10¹⁰⁰ and integers must fall within ±(2⁵³ − 1).
3. Choose **Confirm mapping**, review the exclusions and select **Approve & run donor summary**. The local runner computes one median per recorded donor ID in each group, pooling all usable observations from that donor across samples. Donors receive equal weight in the group summary. Rows without a donor ID or finite measurement remain in coverage counts. They contribute no value to the distribution.
4. Read the used and total donor and observation counts together. Missing measurement counts include missing measurements on rows without donor IDs. Groups with fewer than two contributing donors show counts alone. Small groups can still reveal individual measurements. Use public or synthetic data only.
5. The **Donor medians** figure shows the median across donors as a dot and the middle 50% as a line. The table adds the mean and sample standard deviation of the donor medians. Quartiles use linear interpolation between sorted donor medians at zero-based rank (n − 1)p. **Summary JSON** retains full precision. Use **Figure SVG**, **Printable report** or a [reproducibility bundle](#export-and-verify-a-bundle) for sharing.

For the example, Cohort A at week 4 has 10 recorded donors. Nine have usable measurements. The median of their medians is 126 AU, with quartiles of 118 and 134 AU. Cohort B has no observations at week 8. An empty group has no estimate.

The distribution describes the donors available in each group. **Check every visit** adds a coverage check and leaves these summaries unchanged. Visit-to-visit differences can reflect which donors contributed. For change within participants, use the paired analysis below. These checks do not test hypotheses or read expression matrix values.

## Compare two visits

Try “Plot changes in cell fluorescence within each participant from week 0 to week 4 by cohort.” The following command creates a fictional longitudinal dataset with unequal cell counts and incomplete follow-up.

```sh
uv run --locked --with anndata==0.13.5 docs/examples/synthetic_anndata.py --longitudinal longitudinal.h5ad
```

1. [Enable the local runner](#enable-data-chat) with the current analysis image. Inspect the file and choose **Try paired changes**. You can also enable **Compare two visits** in a donor summary grouped by visit or by condition and visit.
2. Map `donor_id`, `condition`, `visit` and the measurement `fluorescence`. Confirm the mapping and approve the donor summary. Check that the ID represents the same participant across visits and that the units and scales are comparable.
3. Choose **0** as the baseline and **4** as follow-up. The direction is always follow-up minus baseline. Solvio leaves both choices to you, even if your question mentions specific weeks. Confirm the direction and select **Approve & run paired change**. This sends the original file to the local runner again.
4. Compare **Both visits** with **Used**. The former counts IDs recorded at both visits. The latter counts those with usable measurements at both. The runner subtracts each participant’s baseline median from their follow-up median before summarizing the differences. Each usable pair gets equal weight. No missing values are imputed. Groups with fewer than two usable pairs show counts alone.

In this example, Cohort A has 10 participants recorded at both visits. One lacks a usable measurement, leaving nine pairs with median change +6 AU. Cohort B has seven pairs with median change −3 AU. The lines show the middle 50% of changes. These descriptive results cannot establish a treatment effect.

When condition is mapped, the runner matches IDs within each named condition and excludes missing condition labels from pairing. With visit alone, it matches IDs across the file. Missing visit labels are always excluded from pairing. Other visits are irrelevant to eligibility. Single-visit summaries still include all available observations.

The selected visit labels and direction are recorded in the report, saved review and reproducibility bundle. A reusable workflow contains the paired step and field mappings. Choose both labels again for each new file.

## Resume a paired analysis

If you need to check the visit schedule with a colleague, save your progress before choosing the two visits. Sign in to a personal workspace with [AnnData inspection](#enable-data-chat) enabled. Only use public or synthetic data.

1. In [Compare two visits](#compare-two-visits), finish the donor summary. At **Choose two visits for paired change**, choose **Save checkpoint**, select or create a personal project and save the review. Wait for the saved confirmation before closing or refreshing the tab.
2. In any chat, attach the unchanged `.h5ad` file and choose **Resume from project**. Select the project and review. An existing donor summary or paired result also works if the summary includes at least two recorded visits. The browser checks the original file fingerprint before uploading anything.
3. Review the restored field assignments, measurement units and donor summary. Select baseline and follow-up again. Check the subtraction order, then choose **Approve & run paired change**. The runner needs the complete original file to match individuals. Group medians alone cannot recover within-person differences.
4. Choose **Save chart to chat** to discuss the result, or **Save to project** to keep a separate review. The checkpoint stays unchanged.

The [saved review](#save-and-compare-reviews) holds the verified inventory, mappings and aggregate summaries. It omits the original file and individual measurements. The checkpoint records completed work only. Unsaved selections and in-flight calculations cannot be recovered.

Resuming skips the separate inspection and donor summary requests. The paired calculation recomputes visit summaries from the file and checks them against the saved values. Solvio checks project access before dispatch and again before returning results. A deleted review, changed file, different image or conflicting summary prevents recovery. Start a fresh inspection to change the data or mappings. Use [a saved workflow](#reuse-a-workflow) for a different dataset.

## Reuse a workflow

To repeat a quality review on another public or synthetic file, start with a [plan from a question](#plan-from-a-question). Use **Try example** to practice on the [synthetic cohort](#try-a-synthetic-cohort).

1. Choose **Save workflow** after confirming a coverage mapping or running the browser annotation check. Keep the downloaded `solvio-anndata-workflow.json` with your analysis notes. Inventory, review and result files serve different purposes and cannot be loaded as workflows.
2. Inspect the next file. Choose **Load workflow** in **Plan an analysis** and select the saved JSON. The browser checks the steps, required fields and runner versions locally. If the image, inspection script or dependency lock differs, make a new plan for this environment.
3. Check the preview and choose **Apply for review**. This clears the current analysis question and temporary results. A saved field must have the same name and units and contain recorded values to be preselected. Resolve any missing mappings and check the study design, even if every field matches.
4. Confirm the mapping and approve the coverage run again. For an annotations-only workflow choose **Run annotation check in browser**. Result downloads record the imported workflow’s SHA-256 and whether the plan was edited. Keep the original workflow to interpret that fingerprint.

For example, a second study may use `participant_id` for donors and record visits in days instead of weeks. Confirm that the identifier refers to the same experimental unit and check the visit schedule before remapping. Solvio does not convert units or pool studies.

Workflow JSON (up to 16 KiB) contains the versioned steps, grouping, mapped field names and units, and fingerprints of the runner image, script and dependency lock. It excludes observations, file identifiers, questions, results and approvals. Check field names before sharing. Downloading a workflow does not save it to your account.

## Save and compare reviews

Sign in to a personal workspace before inspecting a public or synthetic dataset. After an annotation check or coverage run, choose **Save to project**. Choose or create a private project, name the review and confirm the save. Save within 24 hours of inspection. If verification expires, inspect the file and rerun the checks.

Solvio keeps the inventory, field names, units, aggregate results, group labels, mappings, analysis settings and file and runner fingerprints. Keep sensitive details out of names and labels. The original file, filename, individual donor and sample IDs, research question and chat stay out of the saved review. Guests and lab workspaces cannot save AnnData reviews.

1. Open the project and select **Artifacts**. Choose a review to reopen the saved results without another upload, model call or Podman run. Coverage reviews support printable reports and JSON downloads. If a figure was requested, switch metrics and export SVG. **Save workflow** downloads the reviewed settings for use on another inspection.
2. With two or more reviews, choose **Compare with**. Check whether the inputs, runner images, steps and field units match. A dash indicates an unused check or mapping. Zero is a measured count. The comparison keeps each study’s groups and visit schedule separate. Matching names alone cannot establish comparable cohorts.
3. Each save creates an independent snapshot and counts toward the project limit of 50 saved analysis versions. Use the trash button beside a review and confirm to delete it. Removing a project also removes its reviews. Downloads remain on your device.

The server verifies the stored report when you open it. To repeat the computation, inspect the original file, check its SHA-256, [load the workflow](#reuse-a-workflow) and approve the run.

## Export and verify a bundle

Open a completed annotation or coverage review in Data Chat or reopen a saved review in **Artifacts**. If the plan includes a figure, select **Donors**, **Observations**, **Donor medians** or **Paired change** as available first. Choose **Reproducibility bundle**, read the quality flags, open **Preview methods draft** and select **Download ZIP**. The browser prepares the archive without another upload or model call.

Check the field names, units, group labels and fingerprints before sharing. The ZIP excludes the original file, filename, individual donor and sample IDs, question and chat. Keep the original public or synthetic file separately for replay.

- Read `report.html` offline or print it. A figure plan also includes the selected view as `figure.svg`.
- Check `methods.txt` against your study design before using it in a manuscript. The rules in the quality review flag issues such as empty groups and incomplete visits. Each entry in `review.json` points to the supporting aggregate in `summary.json`. These checks cannot establish that the groups are suitable for statistical comparison.
- Use `workflow.json` with [Load workflow](#reuse-a-workflow) to review the same steps on a new file.
- Keep `manifest.json` and `SHA256SUMS` with the results. The inspector source, dependency lock and license appear under `runner/` only when both source and lock fingerprints match the recorded run. Otherwise the ZIP leaves these reference files out.

From the repository root, replace `review.zip` with the downloaded path. The first command checks the archive checksums and consistency of the recorded results, workflow and environment. The second also checks the fingerprint of the separate [synthetic cohort](#try-a-synthetic-cohort) file. Both work without the runner.

```sh
uv run --locked -m solvio.verify_anndata review.zip
uv run --locked -m solvio.verify_anndata review.zip --input cohort-visits.h5ad
```

For an independent recomputation, [start the local AnnData runner](#enable-data-chat) with the matching image and environment. Replay sends the original file to that runner after verifying the input fingerprint. It compares the inventory and environment before repeating any coverage checks and requires an exact match of the aggregate counts and statistics. It never executes code from the ZIP.

```sh
uv run --locked -m solvio.verify_anndata review.zip --input cohort-visits.h5ad --replay
```

Checksums can detect accidental changes. They cannot identify who created the bundle or validate the scientific interpretation. Confirm the source independently.

## Check donor coverage

Use this check before comparing groups. Map a donor identifier and at least one condition or visit field. A sample field is optional. Use unique donor IDs across the entire file. If the same ID is reused for different people in different cohorts, the pooled count will be misleading.

1. Confirm the mapping and review the proposed grouping. Make sure the condition and visit fields contain only public category labels. The results and downloads show those labels. Never use personal identifiers as group labels.
2. Select **Approve & run coverage checks**. The browser resends the complete file and reviewed mapping to the local runner. The operation checks the file fingerprint and image ID. A changed mapping clears the results and requires approval again.
3. Switch between **Donors** and **Observations** to see whether similar numbers of observations come from similar numbers of donors. Inspect the table for observations without donor or sample IDs. A sample ID associated with several donor IDs prompts a review of the sample annotations.
4. Use **Figure SVG** for an editable vector figure or **Printable report** for a standalone HTML file containing the selected chart, counts, methods and provenance. Print it or save as PDF. **Coverage JSON** preserves the inventory, versioned operation, reviewed mapping, aggregate counts and tool fingerprints.

### How to read the report

Each observation contributes once. Within each condition and visit, each recorded donor or sample ID counts once regardless of the number of observations. A missing donor ID still contributes to the observation count. A donor can appear in multiple groups. The overall count uses unique IDs across the file.

Unmapped dimensions are pooled. Mapped fields have a separate missing category when needed. The report displays every combination of observed conditions and visits, including empty combinations. Numeric visits sort numerically and text labels sort as text. It supports up to eight nonmissing values per grouping field and simple, nonblank labels of up to 40 characters.

**At every visit** counts donors with at least one observation at each nonmissing visit level seen anywhere in the file, within a condition. With only one visit level the report shows a dash. A zero can reflect a different visit schedule or missing metadata. Check the study design before attributing it to loss to follow-up. This descriptive check does not assess expression values or establish independent replication.

### Try a synthetic cohort

From the repository root, create a fictional dataset using a temporary test dependency. Choose a new output path. The generator creates observation annotations, a synthetic fluorescence measurement with 12 missing values and a placeholder matrix.

```sh
uv run --locked --with anndata==0.13.5 docs/examples/synthetic_anndata.py cohort-visits.h5ad
```

Drop the file into Data Chat. Map `donor_id`, `sample_id`, `condition` and `visit` to their corresponding roles. Expect 724 observations and 22 distinct donors. One observation lacks both identifiers and one lacks a visit. Eight donors in Cohort A appear at weeks 0, 4 and 8. Cohort B has no week 8 observations.

## Enable Data Chat

[Managed local startup](bootstrap-pilot.md#managed-local-startup) builds the image, starts this runner and enables AnnData inspection for you. To start the runner yourself, follow [the Podman build instructions](system.md#build-with-rootless-podman) first. From the same shell, start a dedicated runner with the verified image ID. Replace `podman-machine` with your trusted local rootless connection.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.inspect_anndata --connection podman-machine --image "$image_id" --serve
```

In a second terminal at the repository root, restart the web service with AnnData inspection enabled. Retain any other web flags you already use.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_ANNDATA_PILOT=1 uv run --locked uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log --no-proxy-headers
```

Refresh [Solvio](http://127.0.0.1:8430) and inspect a known synthetic file. Check the SHA-256 and counts against the command-line inventory below. One inspection runs at a time. The runner uses a private Unix socket and has no queue. Keep the installation on loopback without proxies or tunnels. Local guests have access if guest access is enabled. AnnData inspection is unavailable in production and lab workspaces. To disable it, stop the runner and restart the web service without the flag.

## Run the inspection

Start with [local setup](../README.md#run-locally). Use a trusted local rootless Podman connection with seccomp and cgroups v2. Replace `podman-machine` with that connection's name. The file is streamed to the selected engine, so do not choose a remote host. The build needs access to the pinned base image and packages.

```sh
export SOLVIO_CLOUD_ONLY=1
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-inspection:dev deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-inspection:dev)
uv run --locked -m solvio.inspect_anndata --connection podman-machine --image "$image_id" public-study.h5ad
```

Replace `public-study.h5ad` with a local file. Add `--json` to print a versioned inventory with the input SHA-256, immutable image ID, inspector and lockfile hashes, and package versions. Save the output locally for comparison when a collaborator sends an updated file. Check the command exit status before using its output. Rebuild the image and refresh the ID after changing the analysis bundle.

## Read the result

A synthetic example with five observations might show the following.

```text
donor_id   1 missing   3 distinct   1 repeated
sample_id   0 missing   4 distinct   1 repeated
visit (week)   1 missing   3 distinct   1 repeated
```

Four observations have a donor ID. Three different IDs appear, so one observation reuses an ID. Repeats count observations beyond the first occurrence of each nonmissing value. They can be expected for multiple cells from one donor. Check the study design before treating any observations as independent. Counts for separate fields cannot tell you whether every donor has paired visits.

- Inspect the dimensions and storage of `X` and each layer. Only explicit `unit` or `units` attributes on those objects or observation columns supply units. A layer name alone cannot establish normalization.
- Review missing and distinct values in each observation annotation. Blank strings, nonfinite numbers, masked entries and categorical code `-1` count as missing. Other text, including literal `NA`, remains a value.
- Check all proposed mappings against the data dictionary. The command matches common field names. It cannot decide which donor identifier or condition to use.
- An absent matrix or missing annotations can still yield an inventory. A successful inspection does not certify the integrity of sparse indices or numerical measurements.

## Scope and limits

The host checks the image against the inspector and lockfile before sending any file bytes. The container receives the file through standard input with no host file mount, no network, a read-only root filesystem, one CPU, 512 MiB of memory and a 20-second runtime limit. Output is capped at 192,000 bytes. The command uses no chat session, application database or model. Keep inventories private because field names, unit labels and fingerprints may identify a study.

The initial inventory supports a subset of the [AnnData on-disk format](https://anndata.scverse.org/en/stable/fileformat-prose.html), including dense arrays, CSR and CSC matrices, version 0.2.0 data frames, categorical columns and nullable annotations. It reads observation annotations for counts and inspects matrix shapes without loading expression values. It omits row identifiers, individual annotation values and feature names. The separately approved report includes condition and visit labels and any requested aggregate measurement statistics. Other groups such as embeddings, raw matrices and unstructured metadata are outside the inspection.

Limits include 32 MiB per file, 100,000 entries per axis, 64 columns per annotation table, two million observation annotation entries and 16 layers. Labels can have up to 80 characters. The inspector rejects unsupported encodings and external storage on inspected paths. For a rejected file, check its format, size and annotations with the data provider. Do not convert unknown uploads on the application host.

## Verify with synthetic data

From the repository root, run the optional format tests and the host checks. This uses an ephemeral AnnData test dependency. The tests generate their own files.

```sh
uv run --locked --with anndata==0.13.5 python -m pytest -q deploy/analysis/test_h5ad.py tests/test_inspect_anndata.py tests/test_anndata_pilot.py
```
