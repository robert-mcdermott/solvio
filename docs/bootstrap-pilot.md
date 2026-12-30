# Container bootstrap intervals in Data Chat

For browser-only calculations, use [Browser bootstrap](chat-analysis.md#browser-bootstrap). The following instructions cover the optional server runner.

Estimate a mean, median or mean paired change from selected numeric columns. Solvio generates a standalone Python script from a reviewed template. A separate local Podman runner executes the same analysis function with the approved settings. This optional feature accepts public, non-sensitive tables only. It is for a single-user local installation, is off by default and is not available in labs or production.

For an additional distribution plot, the [optional Seaborn environment](analysis-environments.md) adds a 300 dpi PNG, the plotting script and package provenance. It uses the same approved numeric input. [Ask for a histogram](analysis-environments.md#ask-for-a-histogram) or switch environments before reviewing a run.

## Managed local startup

[Shared project pipelines](lab-compute.md) use a separate coordinator and an explicit list of labs. They do not enable the personal bootstrap API for lab accounts.

After [local setup](../README.md#run-locally), start a rootless Podman machine and check its name with `podman system connection list`. Replace the final startup command with

```sh
uv run -m solvio.local --runner --connection podman-machine
```

On Linux with a rootless default engine, omit the connection option. For repeat launches, set `SOLVIO_LOCAL_RUNNER=1` and, for a named connection, `SOLVIO_PODMAN_CONNECTION=podman-machine` in `.env`. Start with `uv run -m solvio.local`. Use `--no-runner` to disable both managed capabilities for one session. Launching Uvicorn directly skips supervision.

The launcher checks rootless execution, seccomp and cgroups v2 before building. The first build needs network access. Subsequent starts can reuse cached layers. The web process starts after both services open their private sockets and the launcher checks the image ID and R and Python generators. Stop all three processes with Ctrl+C. Startup leaves existing services alone. If a service stops later, refresh the workspace and restart the launcher to restore it.

Use this on loopback on a single-user machine with public, non-sensitive data. Local guests can run approved analyses when guest access is enabled. The library reader can receive whole authorized files for storage analyses. Generated regressions and comparisons send only their approved numeric projection. Lab workspaces and production deployments cannot use these personal services. Nextflow and Slurm have separate execution policies.

To verify startup on a development machine after building the frontend, run `SOLVIO_TEST_PODMAN_CONNECTION=podman-machine uv run pytest benchmarks/local_preview.py`. Omit the connection variable for a rootless default. The test uses a temporary database and web port, checks the private sockets and runner capabilities, then checks that the sockets close. Podman keeps the built image.

For a researcher’s view, see [Explore a measurement](data-library.md#explore-a-measurement) and [Fit follow-up models in chat](data-library.md#fit-follow-up-models-in-chat). Open **Tools** in the composer to check the available runtimes.

## Generated regressions

The same standard image and `--bootstrap` runner support [exploratory profiles, group comparisons and curve diagnostics](chat-analysis.md#explore-a-new-table) and [generated regression programs](chat-analysis.md#check-a-regression-in-a-container). After updating Solvio, rebuild the standard image and restart the runner and web app. A matching generator fingerprint is required. The optional histogram image cannot run these programs. The [Docker setup](execution-portability.md) uses the same approval path.

Each program is assembled from a fixed set of operations and validated column roles. The container regenerates the approved program and checks its hash before execution. Neither edited scripts nor arbitrary model output are accepted. The same isolation and queue retention apply. Regression has its own projection limits and independent browser check. The bootstrap instructions below for Pyodide replay, histogram recovery and the Python runs list apply to bootstrap jobs only.

### Add base R

To verify [a linear regression](chat-analysis.md#verify-a-regression-with-r), [linear and quadratic fits](chat-analysis.md#compare-linear-and-quadratic-fits-with-r) or [independent group comparisons](chat-analysis.md#check-group-comparisons-in-python-and-r) with R, add `--build-arg WITH_R=1` to the standard image build below. This installs Debian's base R during the build. Use the new immutable image ID to start the isolated runner. The web service checks the generator fingerprints and the runner probes the R version. Keep the image for exact replay because Debian package updates can change future builds. The default build stays Python-only. The local R installation on the host is never used by the service.

For a disposable Chromium check, build the frontend, set `SOLVIO_TEST_BOOTSTRAP_IMAGE` to the resulting image ID, `SOLVIO_TEST_PODMAN_CONNECTION` to the rootless connection and `SOLVIO_TEST_R_CHECK=1`. Run `uv run --group website pytest benchmarks/chat_journey.py -k 'library_regression_verified_in_r or library_welch_verified_in_r or library_curve_verified_in_r'`. The regression test uploads two versions in a temporary library and runs the first version. The group test uses a host installation of R for a public reference table and independent pairwise comparisons. The curve tests refit each training subset separately in host R to check prediction errors. All tests check the saved figure and program export. Rebuild the image whenever the R generator changes.

## Try the sample

1. Choose **Tools → Data → Example datasets → Try sample data**. For a manual run select **Bootstrap**. To try model planning, ask “Estimate the mean Week 8 fatigue and a 95% bootstrap interval. Treat NA as missing.” Review the question and selected column metadata, then choose **Send for planning**. Planning sends no rows or filename. The model selects a method and columns from the supported choices.
2. Choose **Server container**. Check **Mean**, **Week 8 fatigue** and **Blanks, NA, N/A, NULL**. Enter `points` for the unit and retain seed 42. Check that 14 rows are complete and two excluded.
3. Inspect the Python script. **Review local run** sends only the method, column positions, missing rule, unit, counts, seed and SHA-256 fingerprints of the file, script and numeric projection to the local service. The service checks the pinned runner and signs a ten-minute approval for this owner, job, input and environment. Changing a setting clears it. Hand-edited scripts remain available for download only.
4. Choose **Approve & run in Podman** to send the numeric projection. For a single column this is one number or null per row. For paired change, incomplete rows become two nulls. Headers, filename, unrelated columns and the prompt are absent. The runner receives no model credentials. The model receives no results.
5. The sample gives a mean of **44.571 points** and a 95% percentile interval of **37.214 to 52.216**. Hover over a dot for the data row and value. Choose **Revise analysis** to change the method, columns or seed and review another run.
6. Download the **SVG**, **Python**, **Run JSON** or **Numeric input**. The SVG contains observed values. The run record includes the script, hashes, environment, settings and estimates. The separate numeric input matches the approved projection, including nulls. To reproduce locally, use the recorded Python version and supply that input to the downloaded script on standard input. Or choose **Notebook ZIP** and [reproduce the estimate and observation plot in Jupyter](chat-analysis.md#reproduce-in-jupyter) with the same separate numeric input.

## Interpretation

The [analysis function](../deploy/analysis/bootstrap.py) resamples independent rows with replacement 2,000 times. For paired measurements, each row must contain a matched before and after value in the same unit. It resamples the within-row differences (after minus before). It excludes incomplete rows without imputation. The reported interval uses interpolated 2.5th and 97.5th percentiles. Coincident endpoints are shown as collapsed. The browser checks the fingerprints, complete counts, point estimate and interval bounds. Choose **Verify in browser** and then **Approve & replay in browser** to rerun the same template locally with Pyodide. This checks computational reproducibility across environments. Both runs share the same statistical implementation.

The example demonstrates the software. Verify independence and missingness before interpreting an interval. Repeated observations on one person, small samples or selection bias can undermine this method. The separate [repeated visits example](visit-pilot.md) illustrates how changing the unit of analysis can change conclusions.

## Start the pilot on macOS

Complete [local setup](../README.md#run-locally) and start a rootless Podman machine. From the checkout, replace `podman-machine` with the correct rootless connection name. Image builds may use the network. Analysis runs are offline.

```sh
podman system connection list
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-bootstrap:1 deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-bootstrap:1)
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --connection podman-machine --image "$image_id" --bootstrap
```

In a separate terminal start the web process in place of the regular development command.

```sh
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 SOLVIO_BOOTSTRAP_PILOT=1 uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log --no-proxy-headers
```

Refresh [Solvio](http://127.0.0.1:8430). Keep this single-user installation on loopback without forwarding, proxies or tunnels. Local guests can submit jobs when guest access is enabled. To turn the feature off, stop this runner and restart the web process without the flag. Rebuild the image, UI and runner after template changes.

## Recovery and retention

With the original table and a **Run JSON** export, you can [check a saved calculation in the browser](chat-analysis.md#replay-a-bootstrap-run) after the runner record expires. This compares the estimate and interval. For the original Seaborn plot, keep its PNG download.

- Reopen the identical file and choose **Artifacts → Python runs**. Select a run to restore it without resubmitting values. Pending runs can be canceled. Check here before retrying a disconnected submission. Use the trash button to remove a finished record. Guests need the same browser session. Keep your own downloads before upgrading the template.
- For a failed run, choose **Review retry**. Confirm the original settings and select an installed offline image. You can switch to **Standard** to omit the histogram. Review the environment again and choose **Approve retry**. Only then does the browser resubmit the same numeric input. Changed data or a different template requires a new analysis. See [retry limits](chat-analysis.md#review-a-failed-run).
- The runner uses a private queue at `.solvio/bootstrap.sqlite3`. Its payload holds the approved projection until the run ends. The completed record contains settings, hashes, runner profile and aggregate results. Records expire 24 hours after submission. Cleanup runs at startup and while the runner is active. Protect local files, downloads and backups.
- Limits include 2 to 2,000 complete rows, 10,000 total rows, a single active job, eight queued and 50 stored per owner. The container runs as a non-root user with a read-only filesystem, no host mounts, no network, 1 CPU, 512 MiB memory and a 20-second deadline per container. Nothing is downloaded during a run. To bring in outside data, [import a public dataset](public-datasets.md). To add the histogram package, [build the figure image](analysis-environments.md).

## Resume a histogram

With the [optional figure image](analysis-environments.md), **Bootstrap → Server container → With histogram** runs two offline steps. The first calculates the estimate and interval. The runner checks the counts, estimate and interval bounds against the numeric input before saving a checkpoint. The second container renders the observed measurements or paired changes. A repeated submission with identical settings, input and environment under the same owner is blocked while that run is queued or running.

If rendering stops, reopen the same table and choose **Artifacts → Python runs**. Open the stopped run and choose **Review retry**. Keep the same image, check that the approval says **Resume at step 2**, then choose **Approve retry**. The browser resubmits the numeric values so the runner can check the saved result and draw the plot. A successful retry shows **Estimate restored**. Switching images or retrying a failure before the checkpoint starts the calculation again.

The private checkpoint contains aggregate values and a checksum tied to the owner, input, settings and runner profile. It is never presented as a completed result. The runner clears it on success, cancellation, deletion or expiry. An approved retry takes over the checkpoint and cannot be retried again. If verification fails, review a fresh run. Standard and in-browser calculations run in one step.

## Test the complete chat workflow

Build the standard image as above and run the following from the repository root. The check creates a temporary runner, socket, queue and test account. It uses Chromium to submit a synthetic table through chat, approve the projected measurements and replay the completed server run in Pyodide. It compares the unrounded outputs, seed, settings and input fingerprints and checks that only one job was submitted. It does not turn the feature on for your running application.

```sh
(cd frontend && npm run build)
SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_BOOTSTRAP_IMAGE="$image_id" SOLVIO_TEST_PODMAN_CONNECTION=podman-machine \
  uv run --group website pytest -q benchmarks/chat_journey.py -k 'test_container_bootstrap_replay_in_chat or test_execution_ or test_generated_regression_chat'
```

Install the website test browser first with `uv run --group website playwright install chromium` if needed. The container checks skip when the image ID is unset. For a supported Docker installation, supply its image ID and set `SOLVIO_TEST_DOCKER_SOCKET` to the absolute socket path in place of the Podman connection.

The public data check requires R with MASS installed. It requests a background calculation from a CSV, compares the median with R, checks the numeric projection and replays the interval in browser Python. A separate check requests an engine the test runner does not provide and verifies that no job is submitted.

The regression check requires R and the standard image with the current generator. It compares the full-model temperature coefficient and confidence interval with R on `datasets::airquality`, interrupts a status request and checks the saved plot, report and program download after reload.

The exploratory tests use the public R datasets `airquality`, `iris` and `cars`. They check profile statistics, a Welch comparison and leave-one-out prediction error against R. Each test also selects a diagnostic after reloading the thread and downloads the SVG, illustrated report and run record.
