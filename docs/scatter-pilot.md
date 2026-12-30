# Run a synthetic 3D scatter plot in chat

With this optional feature, the model writes a small NumPy program. You can inspect and edit the code before approving a local run. Solvio renders the returned coordinates in chat. The feature is off by default and works only on a single-user installation on loopback. It is not available in labs or production. Use synthetic data only.

To have a model write a program for other questions, including questions about your own tables, see [write code for a question](chat-analysis.md#write-code-for-a-question). That feature has its own workers and doesn’t need this runner.

## Try it

1. In a personal workspace, open a new chat and ask “Simulate 1,000 fluorescent bead positions in a 3D scatter plot for an imaging calibration demo. Use seed 42, independent standard normal X and Y, and Z = 0.65 X plus Gaussian noise with SD 0.7. Use arbitrary units.” Alternatively, choose **Tools → Data → Example datasets → Try a 3D scatter plot** in an empty composer. This synthetic imaging example illustrates a tilted reference plane with noise. It does not calibrate an instrument.
2. Look for **3D Python pilot** before sending. **Skip pilot** keeps the ordinary conversation mode. Solvio also recognizes these requests in **Auto** without explicit sources or plan review. For a new plot, Solvio sends the current question to the selected model without chat history, project context, files or public searches.
3. Check the proposed count, seed and distributions. Choose **Review code** to validate the exact program and see the execution environment. This step does not start a container job. Choose **Approve & run** to submit it. Editing the program clears the review. A review expires after ten minutes.
4. Drag the plot or use the arrow keys to rotate. Hover over a point to read its row and coordinates. Change **Color by** or reset the view without recomputing. Each axis spans its own observed range, so apparent distances do not preserve the original units.
5. Save the current projection as **SVG**, coordinates as **CSV**, or the executed **Python**. **Run JSON** includes the code, seed, points, code digest, timestamps and runner profile. The Python program produces the coordinates. Solvio draws the figure separately.
6. Choose **Edit & rerun** and replace the Y line with `y = 0.5 * x + rng.normal(0, 0.1, n)`. Check the change and approve again. Switch between completed runs in the same chat. The original draft remains in the transcript and its Markdown export.

The [program format](../deploy/analysis/scatter.py) accepts seven statements with an integer point count from 2 to 2,000, an unsigned 32-bit seed, a uniform or normal draw for each axis, and a final column stack. A draw can include a numeric multiple of one earlier axis. Keep the displayed variable names and use plain decimal literals. Other imports, arbitrary expressions, file access, custom plotting code and package installs are rejected. Check that a valid draft represents what you asked for.

## Revise a plot in chat

In the same chat, try “Reduce the Z noise standard deviation to 0.2 and keep the same tilt” or “Change the seed to 71.” Check the **3D Python pilot** hint before sending. Solvio uses the selected run in **Plot history** on the latest plot card, including any changes made before running it. If there are no runs, it uses the original draft. Finish or discard unsaved edits first.

Revisions send the selected NumPy program and the requested change to the same model. The program becomes part of the new chat turn. Generated coordinates stay out of the model request. Check the new draft, especially the point count, distributions and seed, then choose **Review code → Approve & run**. The new card keeps its own history.

“Run it again” reuses the displayed program without another model call. If an earlier plot edit received an ordinary text answer, the composer can show that recent change for inclusion with the selected program. Check the quoted request before sending. Solvio ignores scripts in ordinary answers. **Skip pilot** sends an ordinary chat message instead. After an unrelated question, start a new plot request or use **Edit & rerun** on the original card.

## Review a suggested edit

Try replacing `x = rng.uniform(0, 1, n)` with `x = rng.random(n)` and choose **Review code**. Solvio shows each original line, its proposed replacement and the reason. **Keep editing** leaves the text alone. **Apply changes** updates the editor. Check the result, choose **Review code** again and approve separately.

The local checker recognizes shorthand for unit uniform and standard normal draws and two equivalent ways to stack the three axes. It only suggests a change if the entire revised program passes validation. Ambiguous calls such as `rng.normal(n)` stay blocked. A suggestion makes no model request and starts no job.

For a failed run, reopen **Plot history**, check the reason and choose **Review retry**. Compare the offline environment and choose **Approve retry** to run the same code and seed once more. **Start separate draft** opens an editable copy for a new analysis. [Retry limits](chat-analysis.md#review-a-failed-run) apply across browser tabs.

## Start on macOS

Complete the [local setup](../README.md#run-locally) and start a rootless Podman machine. Replace `podman-machine` below with the rootless connection name on your machine. The build can use the network. The runner uses an immutable local image ID. Run these commands from the checkout.

```sh
podman system connection list
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-scatter:1 deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-scatter:1)
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --connection podman-machine --image "$image_id" --scatter
```

Keep that process running. In another terminal, replace the standard development web command with the following. This example uses the default inline chat worker. If running an external worker, restart it with the current checkout and set `SOLVIO_INLINE_WORKER=0` on the web process.

```sh
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 SOLVIO_SCATTER_PILOT=1 uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-proxy-headers --no-access-log
```

Refresh [Solvio](http://127.0.0.1:8430) after startup. The [repeated visits runner](visit-pilot.md) has a separate flag, socket and queue. To disable synthetic runs, restart the web service without `SOLVIO_SCATTER_PILOT` and stop the scatter runner. Rebuild the image and restart the runner after changing the execution bundle.

## Scope and recovery

- Keep this installation on loopback with no forwarding, reverse proxy or tunnel. Local guests can make requests when guest access is enabled. Lab and production workspaces cannot use it. It is meant for bounded programs on a trusted machine.
- Review binds the code, owner, chat turn, job ID and runner profile. The web process and worker never execute the generated Python. A separate process launches a fresh non-root container with no host volumes or network, a read-only root, 32 MiB of temporary space, one CPU, 512 MiB of memory, 64 processes and a 20-second deadline. The runner checks the output shape, finite values, seed and code digest. The coordinates stay out of model context.
- Reopen the conversation after a disconnect to check existing runs before retrying. Guest access requires the same browser session. The private runner queue at `.solvio/scatter.sqlite3` permits one active job, eight waiting and 50 retained jobs per turn. Cancel pending work or delete a finished run with the trash button. Interrupted jobs require another review.
- Runs expire 24 hours after submission. Cleanup occurs while the runner is active and on startup. Removing a conversation cuts off access to its runs. Delete the runs first if you want to remove their records immediately. Downloads and backups have independent lifetimes.

For analyses of your own data, see [analysis in chat](chat-analysis.md#run-reviewed-python).
