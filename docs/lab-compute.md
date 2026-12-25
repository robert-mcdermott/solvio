# Shared R and Python pipelines

A lab can opt into background computation for its projects. Use public, non-sensitive tables with one independent observation per row. The current service fits group comparisons and linear versus quadratic models from a saved [descriptive workflow](data-library.md#run-several-steps-in-one-message). It uses reviewed program generators. It cannot run arbitrary scripts, install packages on demand or submit jobs to Slurm.

## In project chat

1. As a lab owner or editor, open a project and upload a CSV or TSV of up to 1 MiB to its library. Choose a file with a continuous outcome and a grouping variable or another measurement.
2. Ask a question such as “What stands out about sepal length in @project2/flowers.csv?” Substitute your own file and measurement. To specify the comparisons, ask “Summarize CRP, compare CRP by arm, then plot CRP versus age in @project2/markers.csv.”
3. After the checked result appears, ask “Run follow-up models in R and Python.” Check the file version, column roles, exclusions, group codes and generated programs. **Approve and run in project** authorizes all listed steps and their bounded retries. The review expires after ten minutes.
4. You can leave the page. Return to the same conversation for the figures or expand **Project runs** in the project to select a run. **Execution history** shows attempts and transitions. Repeating the request on the same saved analysis opens its existing run. Start a fresh descriptive workflow to run a new investigation.

Each group step uses pairwise Welch comparisons with Holm adjustment within the step. Each curve step compares linear and quadratic fits by leave-one-out prediction error. Observe the residuals and units. Steps use their own complete cases and do not adjust for other predictors or testing across steps. Agreement between implementations checks computation. It cannot resolve confounding, selection bias or nonindependent observations.

### Reuse a step

**Download numeric input** returns the exact ordered JSON pairs used by that step. The first value is the outcome. For group comparisons the second is the zero-based group code shown in chat. For curve diagnostics it is the predictor. **Download run record** includes the mapping, source and projection fingerprints, image and script identifiers, attempt history and verified results.

Owners and editors can use **Save step as project CSV** to create a separate library file with columns `measurement` and `group_code` or `predictor`. Use the displayed versioned `@` reference in a new question. The CSV contains complete pairs only. Keep the run record with it. Row numbers across different steps cannot be used to join participants.

### Access and retention

People who can read the project can see who submitted a run, inspect its results and download its input pairs. The project receives no private prompts, conversation history or other table columns. Readers cannot start, pause, resume or remove runs. The submitting editor or lab owner can pause and resume. An already accepted job can finish while paused. A change in the submitter’s membership or project access can block further processing. Restore access before resuming.

Run records and intermediate numeric inputs are stored in the application database, separately from chat retention and file quotas. Deleting a chat leaves project computations in place. Deleting the original library file, project or submitter removes dependent records. The lab owner can remove finished runs from execution history. Separate CSV copies count against the project library quota and remain until deleted there. The private runner spool has a separate 24-hour lifetime. See [architecture](architecture.md) for service boundaries.

## Enable a lab

Apply migrations with `uv run manage.py migrate` and build the UI with `npm run build --prefix frontend`. Copy the lab UUID following `?lab=` in a lab workspace URL. Set `SOLVIO_COMPUTE_LABS` on the web process and coordinator to that UUID or a comma-separated list of lab UUIDs. The default is empty. Use the same allowlist on all processes.

For the [managed preview](bootstrap-pilot.md#managed-local-startup), set the allowlist in `.env` and start the launcher with a rootless Podman connection. On a machine with a rootless default, omit the connection argument.

```sh
uv run -m solvio.local --runner --connection podman-machine
```

The launcher starts a lab coordinator when the allowlist is present. The personal and shared APIs have separate permission checks. Keep the preview on loopback.

### Persistent services

For a dedicated single-host installation, supervise the private runner and the coordinator independently of the web service. Use the same checkout, a private persistent `.solvio` directory, and a single coordinator and spool per deployment. The coordinator needs application database access. Keep provider and storage credentials out of the runner environment. The runner needs the rootless Podman runtime and the pinned image. On Linux with a rootless default engine, an example setup is

```sh
podman build --http-proxy=false --build-arg WITH_R=1 --iidfile .solvio/compute-image deploy/analysis
image_id=$(cat .solvio/compute-image)
env -i HOME="$HOME" PATH="$PATH" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --bootstrap --image "${image_id#sha256:}"
```

Start the coordinator in a second service with `uv run manage.py lab_compute`. Use `--once` for one reconciliation pass. Configure the host service manager to restart both processes on failure. Neither service needs a public port. Do not start a second runner against a live socket. Preserve the original image and spool when restarting. A changed program or image can block a pending step.

The coordinator checks the queue every two seconds. Each lab can have four active pipelines and each project can retain 50 runs. The runner also limits queue depth and 24-hour history. If a run reports no worker update, check the coordinator, its allowlist and database connection. A busy or disconnected runner is retried automatically. Each attempt has a stable key. On restart the worker first looks up that key, then retrieves and verifies completed results before advancing. Definite interruption, queue expiry or a runner failure permits up to two additional attempts for that step. An acknowledged job missing from the spool stops with unknown status. Numerical disagreement stops the pipeline. Check the last verified result before starting a new investigation.

### Test the integration

After [configuring the R test image](bootstrap-pilot.md#add-base-r), run `uv run --group website pytest benchmarks/chat_journey.py -k test_lab_compute` with host R installed. The test uses a temporary library, database and spool, and the public iris table. It leaves the page during computation, reopens the chat, checks both figures and species means, downloads a step, saves it in the library and submits a new question using that versioned CSV. `uv run pytest tests/test_lab_compute.py` exercises permission changes, lost replies, retry limits and integrity failures without contacting a container engine.
