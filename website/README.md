# Build and publish the Solvio site

Run the commands from the root of a Git checkout with uv, Node.js 22.12+ and npm. The `website` dependency group is optional. The application needs none of these extra packages to run.

## Preview

```sh
npm ci --prefix frontend
uv run --locked --group website playwright install chromium
uv run --locked --group website website/build.py
uv run --locked --group website website/build.py --check
uv run --no-project python -m http.server 8431 --bind 127.0.0.1 --directory output/site
```

Open [the local site](http://127.0.0.1:8431/solvio/). Use an HTTP server so the search dialog can read its local index. The build replaces `output/site/solvio/`. Keep hand edits in `docs/` and `website/`. Both the generated site and capture cache are ignored on main.

- Edit the [research tutorial](../docs/research.md) and [installation guide](../docs/system.md) as ordinary Markdown. The page list in `build.py` controls which documents are published. Other repository references link to main.
- The build checks generated internal links, page fragments, images and search targets. It does not contact external websites. `--check` also compares the preview with the current inputs and opens the site under its project path in Chromium. It tests wide and narrow layouts, screenshot zoom and keyboard search without saving viewport images.
- Run `uv run --locked --group website website/test_site.py` for reference and publishing tests. The Git tests push only to a disposable repository on disk.

## Refresh screenshots

Each named scene uses one desktop capture at 1340 × 990. The [overview](http://127.0.0.1:8431/solvio/) features a saved volcano plot, a shared-publication preview, a guided example and expandable screenshot collections. Each capture appears once on the overview. Order the entries in `FEATURES` to choose which examples lead each section, and keep the overview text in `overview.html`. The browser check verifies full coverage, expansion and zoom navigation.

The [gallery](http://127.0.0.1:8431/solvio/gallery.html), homepage and guides reuse those images at every width. Filter by Plots, Evidence, Data Chat or Workspace. Open a screenshot to browse the visible set with the arrow keys. Choose Actual size to inspect labels and values.

```sh
uv run --locked --group website website/capture.py evidence
uv run --locked --group website website/capture.py paired fit groups
uv run --locked --group website website/capture.py regression
uv run --locked --group website website/capture.py --readme
uv run --locked --group website website/build.py
```

The regression scene uses the same [synthetic CRP file](../docs/examples/synthetic-crp.csv) as the [statistics walkthrough](../docs/chat-analysis.md#try-statistics-in-chat). The capture checks the complete row count and adjusted estimate. To offer a new example for download, put it in `docs/examples/`, register its filename in `EXAMPLES` in `build.py` and link it from the guide.

Use `--readme` alone to render the paired fatigue analysis and copy the desktop capture to `docs/images/solvio.png`. Omit scene names and flags to refresh all website captures. The cache at `output/website-captures/` records the source fingerprint, destination page and image digest for each scene. A normal build regenerates stale or missing scenes. The check command reports them without changing the cache.

The capture script copies application sources into a temporary directory, builds the UI using the installed frontend dependencies, migrates an empty SQLite database and creates a demonstration user. The chat answer and records are fixed teaching examples. The browser computes the oncology plots and both bootstrap intervals. The capture script does not run a container. Model choices illustrate a sample configuration. No developer database, sign-in session, model credentials or live research queries are used. The demo server listens on an ephemeral loopback port. Browser requests are limited to that origin.

## Social previews

Every build renders two PNGs in `output/site/solvio/assets/`. The renderer uses the local fonts, logo, helix and the application’s synthetic differential expression example. It requires Chromium even if all gallery captures are cached. Update `SITE` in `website/social.py` if the deployment URL changes.

- The website uses `social.png` (1200 × 630) with Open Graph and X card metadata. Edit the titles in `build.py`, the descriptions in `social.py` and the artwork in `social.html`.
- For GitHub repository links, upload `social-github.png` (1280 × 640) under **Settings → General → Social preview** whenever the artwork changes. Publishing Pages does not update that setting.

## Publish to gh-pages

Review and push the source on main first. Use a clean, dedicated publishing checkout with the same origin. The publisher checks the branch, remote revisions and working tree, replaces generated files, stages the output and prints the diff summary. Review with `git diff --cached` from a second terminal in the publishing checkout. Type `publish` to commit, push and verify the remote branch. Pressing Enter leaves changes staged for inspection. No force push is used.

For a first publication with no existing gh-pages branch, start in the main checkout and run

```sh
git clone --no-checkout "$(git remote get-url origin)" ../solvio-pages
git -C ../solvio-pages switch --orphan gh-pages
uv run --locked --group website website/build.py --publish ../solvio-pages
```

For an existing remote branch, create the separate checkout with `git clone --branch gh-pages --single-branch "$(git remote get-url origin)" ../solvio-pages` if needed. For subsequent releases, fast-forward that checkout and use the same publish command. A clean linked gh-pages worktree also works.

Configure GitHub Pages to serve the root of gh-pages. After deployment, open the project URL and verify the guide navigation, keyboard search and the gallery filters and enlarged images. The script verifies the branch commit. Hosting configuration and deployment status are separate.
