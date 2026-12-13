# Optional figure environment

The [bootstrap pilot](bootstrap-pilot.md) can add a Seaborn histogram to Data Chat. This is an administrator-built image for the single-user, loopback development pilot. The base runner still works without it. Neither the web service nor a model can install packages or start builds.

## Build once

Start with a trusted bootstrap image built from this checkout. Follow the [local setup](bootstrap-pilot.md#start-the-pilot-on-macos) through the step that sets `image_id`. Use a rootless Podman connection. Replace `podman-machine` below if your connection has another name. The preview supports Linux images with Python 3.12 on arm64 or x86-64.

First inspect the plan. It probes the base image offline and prints the Python version, architecture, image ID, purpose, wheel URL, size and SHA-256, along with hashes of the dependency lock, recipe and figure code.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.build_environment --connection podman-machine --base "$image_id" --package seaborn
```

Review the [recipe and package pin](../solvio/analysis_packages.py), the [plotting script](../deploy/analysis/histogram.py) and the [Seaborn 0.13.2 wheel on PyPI](https://pypi.org/project/seaborn/0.13.2/#files). Only this package is registered. If you approve, replace the placeholder with the full `fingerprint` from that plan.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.build_environment --connection podman-machine --base "$image_id" --package seaborn --approve REVIEWED_FINGERPRINT
```

On the first build the administrator command downloads a single wheel from `files.pythonhosted.org`. The outer `uv run --offline` prevents uv from resolving the host environment online. The command itself needs direct HTTPS for this download. It rejects redirects, unexpected sizes and changed bytes. Package retrieval is independent of public dataset access.

The temporary Podman build context contains only the wheel, recipe, build record, entry point and histogram script. The build cannot pull another image. It uses [Podman network isolation](https://docs.podman.io/en/latest/markdown/podman-build.1.html#network-mode-net) and [uv](https://docs.astral.sh/uv/reference/cli/#uv-pip-install) with indexes, dependency downloads and source builds disabled. All dependencies must already be present in the base image. The builder checks compatibility, then tests rendering with synthetic values under the normal non-root runtime limits.

The returned `image` is the immutable local ID. Keep the private JSON receipt in `.solvio/environments/`. Repeating the approved command verifies the saved image offline and returns `reused: true`. A different base, architecture, interpreter, package, recipe, lock or script changes the approval fingerprint. If the saved image was pruned, move its receipt aside, review the plan and build again. Treat the local image store and receipt directory as trusted administrator resources.

## Start and verify

Wait for existing jobs to finish, then stop just the bootstrap runner. Replace the placeholder below with the returned image ID. Keep the other pilot settings unchanged.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --connection podman-machine --image FIGURE_IMAGE_ID --bootstrap
```

1. Open [Data Chat](chat-analysis.md) and choose **Bootstrap**. Try the [public penguin example](public-datasets.md#try-it) or the bundled sample.
2. Select **Review local run**. Expand **Includes a histogram** to inspect the package version, wheel hash and figure code. The signed approval covers this runner profile. Changing images requires a new review.
3. Approve the offline run. The histogram counts complete observations or within-row changes (after minus before). The interval above it comes from 2,000 bootstrap resamples. The plot uses equal-width bins, rounding the square root of the complete count up and capping it at 30. Constant measurements use one bin.
4. Save **PNG · 300 dpi**, **Histogram Python**, **Numeric input** and **Run JSON**. The 1,800 × 900 PNG uses a generic axis label because column names and units stay outside the container. Include the measurement and unit in your caption. The run record includes the PNG, both programs, package provenance and image ID. The same 24-hour local retention applies to the figure.

For an independent rerender in a matching environment, run `uv run --offline --no-sync histogram.py figure.png < input.json` using the downloaded plot script and numeric projection with those filenames. To return to the standard pilot, stop the idle figure runner and restart with the original base image ID. No database changes are needed.
