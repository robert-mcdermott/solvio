# Analysis engine previews

Solvio uses Podman by default for its optional container pilots. The same image can be tested with a local rootless Docker Engine on Linux. The browser benchmark is a separate experiment. Neither option enables arbitrary Python or shared lab execution. Keep these previews on loopback with public or synthetic data.

## Rootless Docker

**Validation status.** The adapter has automated command and failure tests. The shared image checks and deadline wrapper have run under Podman. Verification on a real Linux Docker daemon is still pending. The Docker-compatible socket provided by a Podman machine does not qualify as a Docker test.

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

Use the matching web flag from the [bootstrap](bootstrap-pilot.md), [scatter](scatter-pilot.md) or [visits](visit-pilot.md) guide. Replace `--bootstrap` with `--scatter` for plots or omit it for visits. Review and run buttons identify the configured engine. The optional [figure image builder](analysis-environments.md) still uses Podman. Start with the standard Docker image for this preview.

- **Selection.** The administrator selects the engine when starting the runner. The Docker adapter uses a fresh CLI configuration directory to avoid inheriting [proxy settings](https://docs.docker.com/engine/cli/proxy/). It accepts no remote URL or ambient Docker context. Never mount the socket into the analysis container or expose it to the web service.
- **Execution.** The runner checks the immutable image ID and rejects declared volumes. [Docker run](https://docs.docker.com/reference/cli/docker/container/run/) uses no pulls, no network, a read-only root, non-root identity, dropped capabilities, a small temporary filesystem and the same resource limits as Podman. [GNU timeout](https://www.gnu.org/software/coreutils/manual/html_node/timeout-invocation.html) runs inside the image with a 20-second deadline. The host also bounds the CLI invocation and attempts removal after cancellation or error.
- **Upgrades.** Let pending jobs finish before upgrading or switching engines. Stop the previous runner for that pilot. Each engine and its limits contribute to the approved profile fingerprint. Old queued work may be marked changed and require a fresh review. Previously saved profiles without an engine field refer to Podman. There is no automatic fallback.

## Browser Python benchmark

The [benchmark](../benchmarks/browser_python) runs Solvio's existing bootstrap routine in a [Pyodide module worker](https://pyodide.org/en/stable/usage/webworker.html). It uses a separate dependency lock and serves only fixed files and synthetic fixtures. The Solvio frontend does not download this runtime. Use a clean browser profile without application cookies.

```sh
npm ci --prefix benchmarks/browser_python --ignore-scripts --no-fund --no-audit
uv run --offline --no-sync -m benchmarks.browser_python.serve
```

Open [the local benchmark](http://127.0.0.1:8437) and choose **Run benchmark**. Compare mean, median, paired change and a constant sample against the same Python script running natively. The worker checks every result field with an absolute tolerance of 1e-10 for numbers. **Stop** terminates the worker. A 30-second watchdog also terminates it. Stop the temporary server with Ctrl+C.

In three local Chromium runs with Pyodide 314.0.8, the worker reported 12.90 MiB of decoded runtime resources and 874–926 ms to readiness. Resampling 2,000 complete pairs 2,000 times took 366–373 ms. All four fixtures matched, including missing-row counts and the absent interval for a constant sample. These are development measurements on one machine. Decoded resource size does not measure peak memory.

**Recommendation.** Load browser Python on demand for reviewed standard-library bootstrap routines. Before enabling it in chat, measure peak memory on constrained devices, bind the script and runtime versions to the review, test cancellation and tab loss, and verify that input rows never leave the device. Keep native-library and durable runs on the offline container path. A worker alone does not isolate untrusted code.
