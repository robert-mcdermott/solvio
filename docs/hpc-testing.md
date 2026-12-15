# Testing Nextflow and Slurm before cluster access

**Planned development work.** Solvio cannot submit cluster jobs yet. The first target is one reviewed workflow with synthetic data. The [bootstrap runner](bootstrap-pilot.md#resume-a-histogram) provides a local reference for stage progress, cancellation and explicit retries.

## Start with a reproducible comparison

1. Pin the workflow revision, Nextflow version, interpreter and test images. Run the workflow with the local executor inside a disposable Podman environment. Use the bundled 16-row synthetic fatigue table, select Week 8 and treat NA as missing.
2. Validate the input, calculate the mean and bootstrap interval with seed 42, then render a distribution of the observed values. Expect 14 complete measurements and two exclusions. Compare the unrounded summary against the local runner and check that histogram counts total 14. The displayed mean should be 44.571 points.
3. Repeat with the Slurm executor. Capture the approved settings, input and output hashes, workflow run ID, task attempts, scheduler IDs and final states. Compare results across executors. Keep row data and raw logs out of model context.

## Run a disposable test cluster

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
