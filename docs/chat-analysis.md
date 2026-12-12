# Research analysis in chat

**Preview.** Use [data chat](#1-ask-about-a-table) for four descriptive methods on a public CSV or TSV. The [sidebar tool](analysis.md) offers the same calculations with manual controls and saved analysis replay. An optional [repeated visits pilot](visit-pilot.md) runs a fixed Python script in rootless Podman. Generated Python, persistent project artifacts and managed execution are future releases.

## Design goal

A researcher drops a public survey table into a chat and asks “How do scores change with follow-up? Show the missing visits and make a figure I can take to lab meeting.”

Solvio shows a dataset card with the columns, types, dimensions and missingness. It asks whether a row represents a visit or a participant if that changes the analysis. The review shows which fields leave the device, which rows qualify, units, the proposed method and where it will run. The answer includes an interactive chart, a short interpretation with limitations, and links to exact counts, methods and code. Selecting a point highlights its rows in the adjacent table. Saving a figure retains its data lineage.

“Split this by cohort and use the same axes” creates a second version. The researcher can compare the two plots, inspect what changed and restore either one. A caption or palette edit should render immediately without another model call or statistical run. A changed cohort definition creates a new calculation with new denominators.

## 1. Ask about a table

Use public, non-sensitive data only. Choose **Data → Try sample data** or drop one UTF-8 CSV or TSV on the chat. The plus button also opens this workflow for tables. The file needs a header, at most 1 MiB, 10,000 data rows and 100 columns. [File rules and methods](analysis.md) are the same as in the sidebar.

1. Choose **Plot Survey score versus Follow-up (months). Treat NA as missing.** or type a question. Submit it to review a browser suggestion. Solvio matches simple phrases and column names locally. You can choose a numeric summary, category counts, group comparison or scatter plot with correlation. Unrecognized questions may need manual choices. The browser does no filtering, regression or statistical testing.
2. Check the operation, axes or group, units and missing-value rule. Each row contributes at most once. Repeated visits can give one participant more weight. Verify the unit of analysis before continuing. On this example the review shows 13 complete pairs out of 16 visits.
3. Select **Run analysis**. Explore the scatter plot and its three excluded visits. Inspect the coefficients and source rows. Change the palette or print width without rerunning the calculation. Download the figure as SVG, the summary as CSV or the analysis as JSON.
4. Ask **Compare by Group**. The browser suggests comparing the previous Y measurement across groups. Check that Survey score and Group are selected and run it. In **Artifacts**, open **History** to restore the first result or branch from it. **Figure** displays the active result and exports, **Data** pages through the original table and **Methods** shows the settings and input fingerprint when available.
5. Download any results you need before leaving the data chat or reloading. This clears the table and its in-tab version history. The optional Python pilot has a separate [24-hour run history](visit-pilot.md#recent-runs). To [replay a calculation](analysis.md#replay-an-analysis) later, use the original table and that version's Analysis JSON in the sidebar. The JSON does not restore the conversation.

### What leaves the tab

- Dropping a file, using the default question button, reviewing, calculating and exploring results send no table or question to a model or the Solvio server.
- **Ask model to plan** shows a separate review with the provider, model, reasoning choice, question and each column's ID, editable label and inferred type. Clear a label to omit the column. Check the question too, since a suggested question can include original column names. **Send for planning** sends the reviewed question and remaining column metadata. Rows, example values, filename, chat history and project context are excluded. Never paste sensitive data into the request.
- The model can propose one operation, column IDs and a missing-value rule. Both the server and browser check the response. Review the result before running it. A rejected proposal or provider failure leaves local analysis available. Lab policy, usage accounting and [daily limits](search.md#lab-limits) apply. A cancellation cannot recall information already sent to a provider.
- In the optional [local pilot](visit-pilot.md), **Run in Podman** sends the file fingerprint, column positions, units, missing-value rule, approved numeric pairs and temporary participant numbers to the local web service and its runner. This is a separate disclosure from model planning.
- **Use as a text attachment instead** leaves data chat. Sending the regular chat question then stores and sends the filename and extracted text with the question. The [attachment limits](../README.md) apply.

## 2. Run reviewed Python

**Available in the local pilot.** [Compare repeated visits](visit-pilot.md) covers the fixed-script example, isolated execution, linked views, independent numerical checks and downloads. The local runner queues approved jobs and keeps results in [Recent runs](visit-pilot.md#recent-runs) for 24 hours. The following roadmap extends this to generated code, stronger isolation and longer shared workloads.

Use a new execution capability when a question needs analysis beyond the built-in operations. Keep the current Django control plane, FastAPI stream and asynchronous worker. Execute code only in a separate runner process with a narrowly scoped job interface. Never execute model output inside a web process, a research worker or the signed-in app origin.

- **Plan and review.** Generate readable Python against a documented input contract and an approved library profile. Show assumptions, exclusions, code, dependencies, execution destination, resource limits and the exact data transfer. The user can edit or reject the code. Bind approval to the hashes of the input, code, image and effective policy. Require fresh approval after a material change. Allow a bounded, reviewed repair with a code diff and redacted diagnostics after failure.
- **Prepare.** Use a pinned OCI image built with uv and a lockfile. Start with NumPy, pandas, SciPy, statsmodels, PyArrow and Matplotlib. Record interpreter, architecture, package versions, random seed and thread limits. Add separately tested profiles for survival analysis and larger tables. Disallow in-job installs. Cap concurrency on the laptop and keep inference cloud-only there.
- **Dispatch.** Create an analysis job with its own lease, deadline, cancellation state and idempotency key. Publish queued, preparing, running, validating and terminal events under a run ID. Reconnect chat to persisted job state. Do not reuse the short literature-worker timeout for long analyses. Check access at approval, dispatch, artifact publication and download. On lost contact reconcile by job ID before retrying.
- **Isolate.** Use a dedicated rootless Podman runner for the first single-user development pilot. Stage only approved read-only inputs and a small writable scratch area. Run non-root with a read-only root, dropped capabilities, no privilege escalation, a syscall profile, no network, process and memory caps, CPU budget, output quotas and a wall-clock kill. No host home, project checkout, engine socket, cloud credentials or application tokens inside jobs. Probe enforcement on the actual backend and fail closed when required limits are unavailable. Remove scratch data on stop, failure and expiry.
- **Collect.** Accept bounded typed tables, chart specifications, static images and structured metrics. Validate sizes, types, paths, finite numbers and referenced fields. Reject links outside the output directory, executable HTML, scripts and external resource URLs. Render interactive marks from validated data in trusted components. Generate vector exports from those components. Treat code, logs and model explanations as untrusted text. Results are available for inspection before any optional model summary.

**Acceptance demo.** On a synthetic repeated-visit dataset, compare a descriptive pooled plot with a prespecified participant-level summary. Show the change in unit of analysis, counts, assumptions, script and side-by-side figures. Compare with a separately computed reference. Test deterministic replay, memory and time limits, denied network, cancellation, service restart, unauthorized artifact access, malformed output and cleanup.

## 3. Publish and reproduce

Use immutable dataset versions, analysis revisions and artifacts. Each revision points to the originating turn, parent revision, dataset digest, reviewed plan, code hash, environment, seed, warnings, exclusions, job record and output checksums. Keep render settings separate from computation. A new chart can reuse a permitted result without another job. Recompute if source bytes or analytical choices change.

For explicit project saves, store metadata and grants in SQLite or PostgreSQL and bytes in a private object store with opaque keys. Scope each read and write to user, project and lab. Recheck all input permissions before preview, download or sharing. Define revocation, expiry, deletion and backup rules for derived results as well as raw data. Record audit events without logging cells. Leave guest results transient by default.

Prioritize linked multi-panel cohort plots, forest plots with declared intervals, and reviewed time-to-event views with censoring and at-risk tables. Require independent fixtures and biostatistical review for each new method. Offer editable captions, accessible data tables, publication exports, a methods section and a reproducibility bundle. Require explicit inclusion of source data. Label unavailable inputs and avoid promising exact numerical identity across different environments.

## 4. Offer managed execution

Choose a runner by policy, package needs and data location. Never silently move a local analysis to a remote service or switch providers on failure.

| Option | Recommended use and trade-offs |
| --- | --- |
| Existing TypeScript engines | Fast, inspectable calculations in the tab. Keep these as the default for supported operations and as reference checks for generated scripts. |
| [Pyodide](https://github.com/pyodide/pyodide) in a [worker](https://pyodide.org/en/stable/usage/webworker.html) | Optional lightweight, vetted Python routines when data must stay on device. Check package availability, startup cost, memory pressure and tab lifetime. [Workers can access the network](https://developer.mozilla.org/en-US/docs/Web/API/Web_Workers_API/Using_web_workers). Require a separate restricted origin, no app credentials, bounded messages and termination controls before experimenting with untrusted code. |
| [Podman](https://docs.podman.io/en/latest/markdown/podman-run.1.html) and [Docker](https://docs.docker.com/engine/security/) | First native-library backend for controlled development. Use a common image contract and separate adapters. [Podman on macOS](https://docs.podman.io/en/latest/markdown/podman-machine.1.html) runs in a Linux VM. Verify mounts and limits there. Ordinary containers share a kernel. Require stronger isolation before accepting untrusted jobs from multiple labs. |
| [Amazon Bedrock AgentCore Code Interpreter](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/code-interpreter-session-characteristics.html) | Optional managed backend with a dedicated microVM per session. Use a fresh session per job. Check regional availability, supported packages, file limits, retention, pricing and IAM. [Sandbox mode permits some AWS service access, including S3](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/code-interpreter-resource-management.html). Verify actual egress policy and decline jobs that require unavailable controls. |
| [Firecracker](https://firecracker-microvm.github.io/) on dedicated Linux infrastructure | Evaluate separately for self-hosted multi-tenant isolation when owning the guest image and network policy is worth the operational cost. Budget for patching, scheduling, monitoring and secure teardown. Avoid assuming a specific hypervisor behind a managed service. |

These are public-data pilots. Generated code, model access and remote execution each require separate deployment policy. No runner grants approval to handle sensitive or clinical data.
