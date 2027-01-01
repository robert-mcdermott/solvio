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
- Mermaid diagrams in the guides become SVG files in `website/diagrams/`. Commit them with the guide. Each diagram needs `accTitle` and `accDescr`. The first build that draws one downloads Mermaid with npm into `output/`.
- The build checks generated internal links, page fragments, images and search targets. It does not contact external websites. `--check` also compares the preview with the current inputs and opens the site under its project path in Chromium. It tests wide and narrow layouts, screenshot zoom and keyboard search without saving viewport images.
- Run `uv run --locked --group website website/test_site.py` for reference and publishing tests. The Git tests push only to a disposable repository on disk.

## Refresh screenshots

Each named scene uses one desktop capture at 1340 × 990. The [overview](http://127.0.0.1:8431/solvio/) opens with a dose–response answer, then shows generated analyses, how they were checked, papers, public data, files, accuracy scores, a guided example and expandable screenshot collections. Each capture appears once on the overview. The `asked` and `checked` lists in `overview.html` place the generated analyses. For other sections, order the entries in `FEATURES` to choose which examples come first. Keep the overview text in `overview.html`. Its accuracy table repeats the scores in the [guide](../docs/accuracy.md#question-set), so update them together. The version comes from `pyproject.toml`. The browser check verifies full coverage, expansion and zoom navigation.

The [gallery](http://127.0.0.1:8431/solvio/gallery.html), homepage and guides reuse those images at every width. Filter by Generated analyses, Papers, Public data, Files, Plots, Evidence, Data Chat or Workspace. Open a screenshot to browse the visible set with the arrow keys. Choose Actual size to inspect labels and values.

```sh
uv run --locked --group website website/capture.py evidence
uv run --locked --group website website/capture.py paired fit groups
uv run --locked --group website website/capture.py regression
uv run --locked --group website website/capture.py --readme
uv run --locked --group website website/build.py
```

The regression scene uses the same [synthetic CRP file](../docs/examples/synthetic-crp.csv) as the [statistics walkthrough](../docs/chat-analysis.md#try-statistics-in-chat). The capture checks the complete row count and adjusted estimate. To offer a new example for download, put it in `docs/examples/`, register its filename in `EXAMPLES` in `build.py` and link it from the guide.

Use `--readme` alone to render the dose–response answer and copy the desktop capture to `docs/images/solvio.png`. Omit scene names and flags to refresh all website captures. The cache at `output/website-captures/` records the source fingerprint, destination page and image digest for each scene. A normal build regenerates stale or missing scenes. The check command reports them without changing the cache.

The capture script copies application sources into a temporary directory, builds the UI using the installed frontend dependencies, migrates an empty SQLite database and creates a demonstration user. The chat answer and records are fixed teaching examples. The browser computes the oncology plots and both bootstrap intervals. The capture script does not call a model or run a container. Model choices illustrate a sample configuration. No developer database, sign-in session, model credentials or live research queries are used. The demo server listens on an ephemeral loopback port. Browser requests are limited to that origin.

### Saved answers

The generated analyses and the answers about papers are real, saved in `website/answers/`. Each JSON file holds the questions, answers, programs, results and printed output of one chat, with its figures beside it. The demonstration also registers two workers so that the approval card appears, but nothing runs on them.

To replace one, ask the question in your own Solvio with a synthetic file. Copy the conversation ID from the address and save it under the name of the file to replace.

```sh
uv run --locked website/answers.py CONVERSATION_ID curves
uv run --locked --group website website/capture.py curves
```

The script leaves out worker names. Read the JSON before you commit it, because a program’s output can include values and paths. Captions in `capture.py` and `overview.html` quote these answers, so update them together.

To save only some questions of a chat, add their IDs after the name.

### Example papers

The chat `fatigue` holds an answer about published papers and a table of eight of them. For the paper that the `wholepaper` scene opens, the file also has its headings and the passages around the cited ones.

> Hiensch AE, Depenbusch J, Schmidt ME, and others. Supervised, structured and individualized exercise in metastatic breast cancer: a randomized controlled trial. *Nature Medicine* 2024. [doi:10.1038/s41591-024-03143-y](https://doi.org/10.1038/s41591-024-03143-y). Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Solvio shows an excerpt as plain text.

`SHOWN` in `answers.py` names this paper. The export stops if its license isn’t CC BY 4.0. For papers that weren’t read whole, it keeps short quotes and the start of the abstract.

The PDF `evening-messages.pdf` in the chat `messages` describes a made-up trial.

### Example files

The Files scenes show a made-up researcher whose files are in `website/files/`. The tables and the picture are complete. For the single-cell file, `airway_cells.json` holds only its size, its checksum and what Solvio read in it, because the file of 294 MiB is too large for the repository. The demonstration therefore can’t open it. The large upload is an empty file whose last parts are held back.

The chats `messages`, `fatigue`, `pain`, `smoking`, `suggested`, `picture` and `kidney` belong to that researcher. When you export one of them again, keep the filenames of `FILES` in `answers.py`.

### Example study

The chat `kidney` asks about a real public study of kidney tumors, `kirc_tcga_pub` in [cBioPortal](https://www.cbioportal.org/study/summary?id=kirc_tcga_pub). The results come from TCGA.

> The Cancer Genome Atlas Research Network. Comprehensive molecular characterization of clear cell renal cell carcinoma. *Nature* 2013. [doi:10.1038/nature12222](https://doi.org/10.1038/nature12222).

The repository doesn’t hold the table of patients. `kidney_study.json` has only the names, columns, sizes, checksums and origin of the two saved files, so the demonstration can’t open them. `kidney_groups.json` is the card with the groups that the model proposed. The `samples` scene shows it, because the demonstration calls no model.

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
