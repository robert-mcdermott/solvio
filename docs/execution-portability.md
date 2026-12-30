# Container engines and browser Python

Solvio uses Podman by default for its optional local container pilots. The same image can run on a local rootless Docker Engine on Linux. In the browser, Solvio runs fixed bootstrap and line-fit routines on demand. A standalone benchmark measures browser Python separately. None of these options runs arbitrary Python. Programs that a model writes run only on [remote workers](lab-compute.md#allow-generated-code-on-a-worker). Keep the options on this page on loopback with public or synthetic data.

For [research computing and HPC](hpc-testing.md), compare the same synthetic bootstrap analysis under Nextflow’s local and Slurm executors. Solvio can’t submit jobs to an institution’s cluster from chat.

## Rootless Docker

**Validation status.** The adapter has not been tested on a real Linux Docker daemon. Its commands and failure handling have automated tests, and the shared image checks and deadline wrapper have run under Podman. The Docker-compatible socket of a Podman machine does not count as a Docker test. [Remote workers](lab-compute.md#solvio-remote-workers) use a separate driver, which has run on Docker.

Use a trusted checkout and a dedicated development account. Require a user-owned Unix socket, rootless Docker Engine, seccomp, cgroups v2 and the systemd driver. [Docker's resource control requirements](https://docs.docker.com/engine/security/rootless/tips/) include delegation of the required controllers. The image verifies the actual CPU, memory, swap and process limits on every invocation before reading the input. If the probe fails, check the daemon configuration and controller delegation. Keep the limits enabled.

From the repository root, install the application dependencies as in the [setup guide](../README.md). Build the standard image with network access, then run the synthetic checks offline.

```sh
socket="${XDG_RUNTIME_DIR:?Set XDG_RUNTIME_DIR}/docker.sock"
docker --host "unix://$socket" info
docker --host "unix://$socket" build --file deploy/analysis/Containerfile --tag solvio-analysis:dev deploy/analysis
id=$(docker --host "unix://$socket" image inspect --format '{{.Id}}' solvio-analysis:dev)
image_id=${id#sha256:}
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m benchmarks.containers --docker-socket "$socket" --image "$image_id"
```

Expect three verified profiles for repeated visits, synthetic scatter and bootstrap. The [check](../benchmarks/containers.py) runs small deterministic calculations without starting a job queue or calling a model. It also works with Podman by replacing `--docker-socket "$socket"` with `--connection podman-machine` or leaving out both options for the default Podman connection.

After checking the image, start one runner per pilot. This example starts bootstrap.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --docker-socket "$socket" --image "$image_id" --bootstrap
```

Use the matching web flag from the [bootstrap](bootstrap-pilot.md), [scatter](scatter-pilot.md) or [visits](visit-pilot.md) guide. Replace `--bootstrap` with `--scatter` for plots or omit it for visits. Review and run buttons identify the configured engine. The optional [figure image builder](analysis-environments.md) still uses Podman. With Docker, use the standard image.

- **Selection.** The administrator selects the engine when starting the runner. The Docker adapter uses a fresh CLI configuration directory to avoid inheriting [proxy settings](https://docs.docker.com/engine/cli/proxy/). It accepts no remote URL or ambient Docker context. Never mount the socket into the analysis container or expose it to the web service.
- **Execution.** The runner checks the immutable image ID and rejects declared volumes. [Docker run](https://docs.docker.com/reference/cli/docker/container/run/) uses no pulls, no network, a read-only root, non-root identity, dropped capabilities, a small temporary filesystem and the same resource limits as Podman. [GNU timeout](https://www.gnu.org/software/coreutils/manual/html_node/timeout-invocation.html) runs inside the image with a 20-second deadline. The host also bounds the CLI invocation and attempts removal after cancellation or error.
- **Upgrades.** Let pending jobs finish before upgrading or switching engines. Stop the previous runner for that pilot. Each engine and its limits contribute to the approved profile fingerprint. Work that was queued under another profile may be marked changed and require a fresh review. A saved profile without an engine field refers to Podman. There is no automatic fallback.

## Browser execution

[Bootstrap in Data Chat](chat-analysis.md#browser-bootstrap) uses the app’s pinned Pyodide dependency. Build with `npm ci --prefix frontend` and `npm run build --prefix frontend`. Serve the complete build, including nested `assets/python-*` directories. The Django asset handler verifies the manifest and file fingerprints and sets the worker policy separately from the main page. Keep that route intact behind a reverse proxy. Use HTTPS or localhost for browser cryptography.

Only approval starts a dedicated module worker. It checks the template and reports its interpreter version before receiving the calculation. The browser verifies this handshake and sends a bounded numeric projection, an enumerated method and a seed. The worker never accepts code strings or package requests. The signed-in page retains its original content security policy. Do not extend this same-origin worker to user or model code.

[Line fits](chat-analysis.md#fit-a-line-in-the-browser) use a separate worker in the same immutable bundle. The page and worker each assemble a Python program from a closed set of estimator and scale options. Before sending complete numeric pairs the page checks the exact source and interpreter versions returned by the worker. Labels, model text and arbitrary scripts never enter the program. The page checks output dimensions, finite values, transformations, fitted values, residuals and RMSE before rendering.

A 30-second deadline covers loading and calculation. Closing the review or leaving the data chat stops active browser work. Solvio checks row counts, estimates and interval bounds before rendering. The worker terminates on success, cancellation or failure. There is no hard per-worker memory quota. In one desktop sample run, summed resident memory for the isolated browser process tree rose by about 179 MiB at the sampled peak. This includes browser overhead and may double-count shared pages. Treat it as a rough observation only. Bootstrap accepts up to 2,000 complete rows. Check memory on devices with little of it.

## Browser Python benchmark

The [benchmark](../benchmarks/browser_python) runs Solvio's bootstrap routine in a [Pyodide module worker](https://pyodide.org/en/stable/usage/webworker.html). It uses a separate dependency lock and serves only fixed files and synthetic fixtures. Running the benchmark does not require the Solvio application. Use a clean browser profile without application cookies.

```sh
npm ci --prefix benchmarks/browser_python --ignore-scripts --no-fund --no-audit
uv run --offline --no-sync -m benchmarks.browser_python.serve
```

Open [the local benchmark](http://127.0.0.1:8437) and choose **Run benchmark**. Compare mean, median, paired change and a constant sample against the same Python script running natively. The worker checks every result field with an absolute tolerance of 1e-10 for numbers. **Stop** terminates the worker. A 30-second watchdog also terminates it. Stop the temporary server with Ctrl+C.

In three local Chromium runs with Pyodide 314.0.8, the worker reported 12.90 MiB of decoded runtime resources and 874–926 ms to readiness. Resampling 2,000 complete pairs 2,000 times took 366–373 ms. All four fixtures matched, including missing-row counts and the absent interval for a constant sample. These are development measurements on one machine. Decoded resource size does not measure peak memory.

Keep native-library and durable runs on the offline container path. A worker alone does not isolate untrusted code.
