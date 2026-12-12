# Research analysis in chat

**Design and release plan.** Today's [Analyze data](analysis.md) runs fixed calculations in the browser. Chat attachments currently send extracted text to the selected model when a question is submitted. The workflow below is planned. It needs a separate dataset path, a trusted chart renderer and a job runner before it can execute generated Python.

## The experience

A researcher drops a public survey table into a chat and asks “How do scores change with follow-up? Show the missing visits and make a figure I can take to lab meeting.”

Solvio shows a dataset card with the columns, types, dimensions and missingness. It asks whether a row represents a visit or a participant if that changes the analysis. The review shows which fields leave the device, which rows qualify, units, the proposed method and where it will run. The answer includes an interactive chart, a short interpretation with limitations, and links to exact counts, methods and code. Selecting a point highlights its rows in the adjacent table. Saving a figure retains its data lineage.

“Split this by cohort and use the same axes” creates a second version. The researcher can compare the two plots, inspect what changed and restore either one. A caption or palette edit should render immediately without another model call or statistical run. A changed cohort definition creates a new calculation with new denominators.

## 1. Ask about a table

**Next vertical slice.** Start with one CSV or TSV and the current summary, group and correlation engines. No new Python runtime is needed to prove the interaction.

1. Add a drop target and keyboard file picker to the composer. A table defaults to an **Analyze dataset** card, separate from **Attach text to chat**. Show a local preview and fingerprint. A drop never sends a message or uploads a file. Protect the existing attachment path from accidental conversion or truncation.
2. Let the user type the question immediately. Before dispatch, show the exact data projection and provider. By default the planner receives the question, opaque column IDs and approved names/types. No rows, filenames, examples, rare labels or raw attachments enter the prompt by default. Allow renaming sensitive headers or choosing the manual browser tool. Treat all metadata as untrusted text.
3. Request a typed proposal with an operation, column IDs, units, missing-value rule, proposed transforms, chart type and ambiguities. Validate it against the actual local schema and lab capabilities. Reject unknown operations, invented columns, invalid types and unsupported transforms. Clarify consequential choices, including repeated measures and censoring. Avoid a confirmation for cosmetic changes.
4. Present a concise review in the conversation. Run approved calculations against the original in-memory data. Render actual results from the existing engines. Bind every numeric statement to a computed result field. A model explanation sees only approved aggregate outputs. The chart and table are usable without further model access.
5. Add an **Artifacts** panel with a mobile sheet equivalent. Each answer links to **Figure**, **Data**, **Methods** and **History**. Offer **Code** when available. Keep browser-only results ephemeral unless explicitly saved. Persist no raw values in ordinary chat text. After reload, ask for the matching file before rebuilding a local artifact.

**Acceptance demo.** Drop the built-in survey file and ask for a scatter plot of score versus follow-up with NA treated as missing. Review the two axes, see 13 of 16 complete pairs, inspect three excluded visits, and export the same figure and JSON as the manual tool. Change the palette without recomputing. Revise the method and retain the first result. Test cancellation, malformed proposals, a simulated provider outage and a file with instructions embedded in headers. Capture network requests to check the disclosure preview.

## 2. Run reviewed Python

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
