# Optional figure environment

The optional [bootstrap container](bootstrap-pilot.md) can add a Seaborn histogram to Data Chat. This needs an extra image that an administrator builds. Like the bootstrap container, it is only for a single-user installation on loopback. The base runner works without it. Neither the web service nor a model can install packages or start builds.

## Ask for a histogram

Choose **Tools → Data → Example datasets → Try sample data** and ask “Estimate a bootstrap 95% interval for the mean Week 8 fatigue. Treat NA as missing. Include a histogram of the observed scores.” Choose **Ask model to plan → Python draft**, check what will be shared and select **Send for planning**. Alternatively, use **Bootstrap** to choose the method and environment yourself.

The planner can request a histogram of complete measurements or paired changes. Solvio matches that choice to a local image. The model sees no image inventory and cannot supply installation commands, versions or download locations. A histogram of the 2,000 resampled estimates is not available.

For **Server container**, under **Offline environment**, choose **Standard** for the estimate, interval and observation plot or **With histogram** to add the distribution plot. Enter `points` for the unit. With seed 42 both choices give a mean of 44.571 and a 95% interval of 37.214 to 52.216 for the 14 complete sample scores. Changing environments clears any pending run approval. A queued job stops if its exact profile disappears.

If the histogram image is unavailable, choose **Standard** to proceed without it, or select **Download package request**. The JSON file contains only the format, capability, purpose, package, version and checksum. You can give it to your administrator. Solvio takes no action on the file and sends nothing to an administrator.

## Build once

Start with a trusted bootstrap image built from this checkout. Follow the [local setup](bootstrap-pilot.md#start-the-pilot-on-macos) through the step that sets `image_id`. Use a rootless Podman connection. Replace `podman-machine` below if your connection has another name. The builder supports Linux images with Python 3.12 on arm64 or x86-64.

**When to rebuild.** The figure image must match this checkout’s entry point and plotting script. After updating Solvio, rebuild the Seaborn extension and restart the bootstrap runner with the new image ID. The runner rejects an image that doesn’t match.

First inspect the plan. It probes the base image offline and prints the Python version, architecture, image ID, purpose, wheel URL, size and SHA-256, along with hashes of the dependency lock, recipe and figure code.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.build_environment --connection podman-machine --base "$image_id" --package seaborn
```

Review the [recipe and package pin](../solvio/analysis_packages.py), the [plotting script](../deploy/analysis/histogram.py) and the [Seaborn 0.13.2 wheel on PyPI](https://pypi.org/project/seaborn/0.13.2/#files). Only this package is registered. If you approve, replace the placeholder with the full `fingerprint` from that plan.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.build_environment --connection podman-machine --base "$image_id" --package seaborn --approve REVIEWED_FINGERPRINT
```

If you received a package request, replace `--package seaborn` in both commands with `--request /path/to/solvio-histogram-request.json`. The builder compares the file with the registered request before probing the image. A file cannot authorize a build. Review the locally generated fingerprint before supplying `--approve`.

On the first build the administrator command downloads a single wheel from `files.pythonhosted.org`. The outer `uv run --offline` prevents uv from resolving the host environment online. The command itself needs direct HTTPS for this download. It rejects redirects, unexpected sizes and changed bytes. Package retrieval is independent of public dataset access.

The temporary Podman build context contains only the wheel, recipe, build record, entry point and histogram script. The build cannot pull another image. It uses [Podman network isolation](https://docs.podman.io/en/latest/markdown/podman-build.1.html#network-mode-net) and [uv](https://docs.astral.sh/uv/reference/cli/#uv-pip-install) with indexes, dependency downloads and source builds disabled. All dependencies must already be present in the base image. The builder checks compatibility, then tests rendering with synthetic values under the normal non-root runtime limits.

The returned `image` is the immutable local ID. Keep the private JSON receipt in `.solvio/environments/`. Repeating the approved command verifies the saved image offline and returns `reused: true`. A different base, architecture, interpreter, package, recipe, lock or script changes the approval fingerprint. If the saved image was pruned, move its receipt aside, review the plan and build again. Treat the local image store and receipt directory as trusted administrator resources.

## Start and verify

Wait for existing jobs to finish, then stop just the bootstrap runner. Replace `FIGURE_IMAGE_ID` with the returned image ID and use the original base ID for `image_id`. The runner checks that the figure image was built from that base. Restart the runner and the web process after upgrading the application.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --connection podman-machine --image "$image_id" --bootstrap --figure-image FIGURE_IMAGE_ID
```

To offer only the histogram environment, use `--image FIGURE_IMAGE_ID --bootstrap` without the second image option. Both configurations share the same private queue and run one job at a time.

1. Open [Data Chat](chat-analysis.md) and choose **Bootstrap → Server container → With histogram**. Try the [public penguin example](public-datasets.md#try-it) or the bundled sample.
2. Select **Review local run**. Expand **Includes a histogram** to inspect the package version, wheel hash and figure code. The signed approval covers this runner profile. Changing images requires a new review.
3. Approve the offline run. The histogram counts complete observations or within-row changes (after minus before). The interval above it comes from 2,000 bootstrap resamples. The plot uses equal-width bins, rounding the square root of the complete count up and capping it at 30. Constant measurements use one bin.
4. Save **PNG · 300 dpi**, **Histogram Python**, **Numeric input** and **Run JSON**. The 1,800 × 900 PNG uses a generic axis label because column names and units stay outside the container. Include the measurement and unit in your caption. The run record includes the PNG, both programs, package provenance and image ID. The same 24-hour local retention applies to the figure.

For an independent rerender in a matching environment, run `uv run --offline --no-sync histogram.py figure.png < input.json` using the downloaded plot script and numeric projection with those filenames. To return to the standard environment, stop the idle figure runner and restart with the original base image ID. No database changes are needed.
