# Compare repeated visits in Data Chat

This optional feature runs one [reviewable Python script](../deploy/analysis/visits.py) in rootless Podman on a single-user machine. Use public or synthetic data only. It is off by default and not available in labs or production. When guest access is enabled, any local browser that can open Solvio can submit a bounded request. Keep the server on loopback, without a reverse proxy, forwarding or tunnels.

## Try the example

1. Choose **Tools → Data → Example datasets → Try repeated visits**. In this separate synthetic activity diary, several visits can belong to the same participant. The survey records self-reported fatigue, with higher scores indicating more fatigue. Choose the suggestion to plot Survey score versus Activity, with NA treated as missing. Review the axes and choose **Run analysis**. The browser identifies 15 complete pairs among 17 visits.
2. Select **Compare participant means** or type that follow-up in the data chat. Confirm the participant ID column. Review the proposed numeric input, Python source, libraries and limits. Opening the review fetches the runner profile without submitting a table.
3. Choose **Run in Podman** to send the reviewed measurements and temporary participant numbers to the local server. The run makes no model request. Watch the queued and running states, choose **Continue in background** or select **Cancel run**. Closing the review or leaving the page after submission keeps the job running.
4. Compare the plots on common axes. Choose a point or brush a region to highlight the matching visits, participant means and source row numbers. Use the arrow keys and Enter for point selection. The selections change the display only.
5. Open **Artifacts → History** to revisit either version. Download **Visits SVG**, **Means SVG**, **Python script** and **Run record** before leaving. The record includes derived measurements, column names, source and projection fingerprints, missing row numbers, settings, script and environment. Treat it and the figures as data. Keep the original table separately. **Replay analysis** accepts the original scatter plot’s Analysis JSON only, not this run record.

## Recent runs

Open **Tools → Data → Recent runs** in the original personal workspace. A signed-in account can reopen its runs from another browser on the same installation. Guest history requires the original browser session. Signing out, clearing cookies or changing accounts can make guest results inaccessible. Runs cannot be shared with a lab.

- **Queued** and **running** entries update automatically while the list is open. Cancel a pending job here. If a connection drops during submission, check the list before starting another run.
- **Completed** entries offer **Open sample** for the built-in example or **Choose original file** for your own table. Solvio verifies the file and numeric projection fingerprints, script hash, counts and correlations. The browser reconstructs the original scatter plot and the linked comparison without a new Podman run or another upload. Display preferences and other chat turns are outside this record.
- **Interrupted** means the runner lost an active job. **Changed** means the approved profile no longer matches the runner. **Expired** means the job waited more than five minutes in the queue. These states, cancellation and other failures require a fresh review to run again. Solvio never automatically repeats an interrupted calculation.
- **Remove** and **Confirm removal** delete the terminal record. This leaves existing downloads and open tab copies intact. Records expire 24 hours from submission. The runner purges expired records on startup and periodically while running. Files on a stopped machine remain until cleanup runs.

The runner uses a private SQLite queue at `.solvio/visits.sqlite3`, independent of the main Solvio database. The queue stores approved numeric rows until the job finishes, fails, expires or is canceled. A completed record includes the file and input hashes, column positions, units, missing-value rule, counts, derived values, execution profile, Python source and timestamps. Restrict access to this directory and its backups. Temporary participant numbers do not anonymize data.

## What the example shows

| Unit | Complete observations | Pearson r | Spearman ρ |
| --- | ---: | ---: | ---: |
| Visit | 15 | 0.572910 | 0.578571 |
| Participant mean | 6 | −0.916436 | −1 |

The synthetic example deliberately reverses the direction of the association. The pooled result weights participants with more visits more heavily and mixes within-person and between-person variation. The second result describes the association between participants' average measurements. Neither estimates within-person change, establishes causality or adjusts for confounding. No p-values or confidence intervals are reported.

Both calculations use exactly the visits with complete X and Y under the selected missing-value rule. A missing participant ID on such a visit blocks execution. Solvio groups identical trimmed ID strings, including case and leading zeros. It numbers participants in order of first complete visit. A participant with one complete visit contributes one point to each panel. Participants with no complete visits contribute to neither. Verify ID uniqueness across sites, units, repeated records and missingness before proceeding. Two participants with distinct X and Y means always give perfect correlation. Constant measurements have undefined coefficients.

## Start the pilot on macOS

Start with a working local Solvio checkout and a running Podman machine. Use [Podman connection list](https://docs.podman.io/en/latest/markdown/podman-system-connection-list.1.html) to select the **rootless** connection. The example uses `podman-machine`. Substitute the correct name in both terminals. The commands leave the default connection alone. Image builds need network access. Jobs use an existing local image ID.

```sh
podman system connection list
podman --connection podman-machine info --format '{{json .Host.Security}} {{.Host.CgroupsVersion}}'
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-visits:1 deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-visits:1)
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --connection podman-machine --image "$image_id"
```

The runner checks the image against the script and uv lockfile, then listens on a private Unix socket under `.solvio`. Use the existing [local setup](../README.md) first to install the app dependencies. In a separate terminal rebuild the UI and start the web process. Keep the existing worker configuration for regular chat.

```sh
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 SOLVIO_VISIT_PILOT=1 SOLVIO_INLINE_WORKER=0 uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-proxy-headers --no-access-log
```

Open [Solvio](http://127.0.0.1:8430) in a personal workspace. Refresh after starting the runner. To disable, stop the runner with Ctrl+C and restart the web service without `SOLVIO_VISIT_PILOT`. The image stays in the rootless Podman store. Rebuild and restart after changing the script or image. After an abrupt shutdown, start the runner again. It removes a leftover socket itself and refuses to start if another runner is active.

## Execution and limits

- The browser sends up to 2,000 complete rows, with at least two participants and one repeated visit. Each row contains a temporary integer and two numbers. No filename, header, original ID field or chat history is included. This is still potentially identifying measurement data.
- Django checks local access, CSRF, rate, input shape, range and projected input SHA-256. It forwards the request over the private socket. The runner verifies that the approved profile still matches the immutable image, script, libraries and launch flags. There is no web parameter for code, mounts, environment variables, image or commands.
- The runner allows one active job and up to eight waiting. History is limited to 50 records per owner. Each [Podman run](https://docs.podman.io/en/v5.6.0/markdown/podman-run.1.html) uses a fresh container, no host volumes, no network, a read-only root, a 32 MiB temporary directory, a non-root user, dropped capabilities, no privilege escalation, seccomp, 64 processes, one CPU, 512 MiB of memory, no swap and a 20-second engine deadline. The [entry point](../deploy/analysis/entry.py) checks the effective isolation settings before reading stdin. Containers share the Linux kernel. This runner is unsuitable for untrusted scripts or shared deployments.
- The runner caps output at 192,000 bytes. The runner validates the result schema and checks counts and means against the submitted pairs. The browser recomputes both correlations and rejects disagreements over 1e-8 or incompatible undefined results. A failed check leaves the original plot intact.
- Results survive a page reload or runner restart. Only the fixed analysis can execute in this runner. The [synthetic 3D plot](scatter-pilot.md) uses a separate runner for restricted generated programs. For programs that a model writes to answer your question, see [write code for a question](chat-analysis.md#write-code-for-a-question).
