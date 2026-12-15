# Testing Nextflow and Slurm before cluster access

**Developer test available.** Run one [synthetic workflow](../deploy/nextflow/main.nf) with the Nextflow local executor inside Podman. The test stops the plot task, resumes the same session and compares the result with Solvio’s [bootstrap runner](bootstrap-pilot.md#resume-a-histogram). It takes no study files or prompts. There is no chat command or cluster submission yet.

## Start with a reproducible comparison

Use a rootless Linux Podman engine with seccomp and cgroups v2. On macOS, start the Podman machine. Build the [Seaborn figure image](analysis-environments.md) and keep its full local image ID. The web service and queue can stay stopped. The test uses one CPU and a 512 MiB memory limit per run container. ARM64 has been exercised. The x86-64 pins are included for testing on a second host.

Review the [pinned downloads](../deploy/nextflow/runtime.py) and [build recipe](../deploy/nextflow/Containerfile) first. From the repository root with dependencies installed, replace `FIGURE_IMAGE_ID` below. Adjust the connection name or omit `--connection podman-machine` when using a local Linux socket.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m deploy.nextflow.rehearse --connection podman-machine --image FIGURE_IMAGE_ID --download
```

The first invocation permits the host test command to fetch about 100 MB of pinned files from GitHub Releases and Debian. It checks byte counts and SHA-256 digests before using the files. These include the [Nextflow standalone distribution](https://docs.seqera.io/nextflow/install), a Linux Java runtime and the process utility used for task tracing. Omit `--download` to repeat offline with the cache in `.solvio/nextflow/`. The image build and run have networking disabled. The test image adds a writable, executable temporary work directory for Nextflow. It has no host mounts or container socket.

### What a passing run means

1. The host runs the standard figure calculation on the bundled synthetic fatigue table. Nextflow separately selects Week 8, excludes one blank and one NA, then computes the bootstrap mean and percentile interval using 2,000 resamples and seed 42.
2. The harness deliberately makes the histogram task exit with code 42. It checks the first two outputs, verifies that no plot was published and starts a second Nextflow process with the original session ID. Both processes share a temporary task cache and work directory. They disappear with the container.
3. The second trace must report `CACHED` for projection and estimation and `COMPLETED` for a fresh plot task. The test checks the intermediate hashes, unrounded summary and PNG bytes against the reference. Both paths use the same calculation and plotting code. This tests execution and recovery. Independent statistical validation remains separate.

A successful command prints a new directory under `output/nextflow/`. Open `figure.png` and `manifest.json` there. The manifest includes both task traces, session ID, local process IDs, pinned image and source hashes, settings, output hashes and expected bin counts. Expect 14 complete measurements, a mean of 44.571 points, a 95% interval of 37.214 to 52.216 and four counts of 3, 6, 4 and 1. The local process IDs are specific to this disposable container.

For offline unit checks without Podman, run `uv run pytest -q tests/test_nextflow.py`.

## Run a disposable test cluster

**Planned.** Repeat the same fixture with the Slurm executor. Record scheduler IDs and task states, compare against the local reference and keep raw logs and row data out of model context.

Use a separate Linux VM with a private Podman network. Start small with a [Slurm controller and one compute node](https://slurm.schedmd.com/quickstart_admin.html). Add a submission container with Nextflow and Slurm client tools. The [Nextflow Slurm executor](https://docs.seqera.io/nextflow/reference/executor/slurm) uses the submission host to send tasks through [sbatch](https://slurm.schedmd.com/sbatch.html). Install the same pinned analysis tools in the compute image. This avoids a second container engine inside the worker.

Use a test-only identity, disposable scheduler authentication and a per-run directory mounted at the same absolute path on the submit and compute nodes. Keep the launch directory and work files across test restarts. Publish no scheduler ports. Keep the host engine socket, home directory, real credentials and Solvio database outside the cluster. Do not relax the offline policy of the existing analysis runner. If the VM cannot support the required Slurm services, use a dedicated Linux test host.

## Acceptance checks

| Scenario | Expected behavior |
| --- | --- |
| A second submission arrives during a run | Reconnect to the original job. After a lost acknowledgment, reconcile scheduler IDs before submitting anything else. |
| A task waits for a busy node | Show queued and running states separately. Keep the chat usable after refresh. |
| A user cancels | Stop further scheduling, [cancel outstanding jobs](https://slurm.schedmd.com/scancel.html) and verify terminal states before reporting success. Retain no partial result as complete. |
| The plot fails or the submission process stops | Reconcile active jobs, require a reviewed retry and check which tasks actually ran. [Nextflow resume](https://docs.seqera.io/nextflow/cache-and-resume) needs both task cache metadata and corresponding work outputs. Retain both within the test window. |
| A cached output is missing or changed | Check output hashes separately before reuse. Reject an invalid result and recompute affected work. Require new approval when inputs, parameters, workflow or destination change. |
| Access is revoked or a quota is exhausted | Block new work, restrict artifact retrieval, record the decision and clean up the test workspace according to policy. |

## Validate at a participating institution

Ask a sponsoring investigator and the computing team for an account association, approved launch host, test partition, resource limits, scratch path, retention rules and supported software environment. Confirm how each user's identity will be represented and who can cancel jobs. Use a site-approved submission service with reviewed workflow IDs and typed parameters. Keep credentials and command construction out of chat.

Repeat the synthetic comparison under site supervision. Confirm accounting, filesystem permissions, fair-share behavior, preemption and cleanup there. A laptop rehearsal cannot establish site compatibility or production performance.
