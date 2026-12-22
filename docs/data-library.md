# Research files in chat

**Research preview for public, non-sensitive files.** Sign in and choose **Files** beside the message box. A regular attachment stays separate from the library. Use **Upload file** when you want a reusable copy on the server.

## Ask about a file

1. In a personal workspace, save to **Personal files** or choose a private project. In a lab, check the shared project name before uploading. Everyone authorized to read that project can download its files, including prior versions.
2. Choose **Use in chat** or **Reference in chat**, or type `@` and select a file. Use the suggested spelling. Names with spaces use `%20`. Projects with conflicting names have a unique suffix. A new chat starts in the referenced project. An existing chat can use its own project's files and, in a personal workspace, your personal files.
3. Send the question. Try “Plot CRP by arm in @project2/markers.csv”, “Inspect @me/matrix.h5”, or “How many records are in @me/panel.vcf?” The answer appears in the conversation. The public file itself goes to the storage service at upload. For browser calculations Solvio delivers the file to the browser. The AnnData runner reads a verified copy directly from storage. The initial inspection or calculation makes no model call. The workspace still needs an enabled chat model route to save results.

An unmatched file reference stops the request. A reference is a library lookup, never a disk path, public URL or bucket key. Type `@` again after renaming a project or file. Use the active workspace to switch between labs and personal files.

## What Solvio can do with each format

Solvio keeps each file in its original format. **Upload up to 256 MiB per file** with a name up to 120 characters including the extension. The analysis limits depend on the task.

| File | Available in chat |
| --- | --- |
| CSV, TSV | Count rows and columns, summarize a numeric column and plot its distribution. The [statistical models](chat-analysis.md#1-ask-about-a-table) use uncompressed UTF-8 tables up to 1 MiB, 10,000 rows and 100,000 cells. For external trajectory validation, mention the training file first and the independent file second. |
| JSON | Inspect the top-level structure. Summarize a numeric field in an array of objects. Up to 16 MiB uncompressed. |
| JSON Lines (.jsonl, .ndjson) | Count records and distinct top-level keys. Summarize a numeric field, including a nested field specified by its dotted path. |
| FASTA, FA, FNA, FAA | Count records, repeated identifiers and lengths, including N50 and L50. Unaligned sequences with up to 500,000 records and 16 Mi characters of identifiers. |
| VCF | Count records, sample columns, filter categories, multiallelic records, single-base substitutions and length-changing alleles. The last two counts cover biallelic A/C/G/T records across all filter values. Each multiallelic row counts once. Genotypes and clinical significance are outside this inventory. |
| HDF5, H5, HDF, H5AD | Check the HDF5 signature and superblock version byte in the browser. AnnData (.h5ad) has an optional container inspection described below. |
| RData, RDA, RDS | Identify common wrappers or serialization headers. Solvio does not deserialize R objects or run embedded code. |
| Other extensions | File size, version history and native download. |

### Summarize a large dataset

Ask “Plot a histogram of score in @me/visits.tsv” or “What is the mean of obs.value in @me/visits.jsonl.gz?” Use the column name for a table or the case-sensitive dotted path for JSON. The browser scans all records, reports the number observed and missing, mean, sample standard deviation and range, then draws a histogram. Inspect a bin by pointing at it or using the keyboard. Download the bin counts as CSV or the plot as SVG. The last interval includes its upper bound. A constant field has one bin.

A browser worker reads CSV, TSV, JSON Lines, FASTA and VCF in chunks, including gzip files with a trailing `.gz`. It reads the entire file for each pass. Allow for the full download before scanning. Expanded input is limited to 512 MiB, with up to 1,048,576 characters per line or delimited record and 4,096 columns or distinct top-level keys. Use UTF-8. Numeric summaries count absent keys, null, blank fields, NA, N/A, NaN and a single dot as missing. Other nonnumeric entries stop the calculation. These summaries cover one field across the whole file. Use the small-table models for supported group comparisons or adjustments.

### Run a calculation from the library

In a signed-in personal workspace with the corresponding loopback runner enabled, ask in the same conversation.

- **Generated Python** — “Use Podman to regress cholesterol on age in @me/measure.csv.” Review the [generated program](chat-analysis.md#check-a-regression-in-a-container) and approve the run to save the verified figure to chat. Supported regression and exploration requests use the small-table limits above. The configured Podman or Docker runner receives selected numeric data. The browser checks the result before displaying it.
- **AnnData** — “Inspect @me/cells.h5ad in Podman.” Choose **Run AnnData inspection** to send the complete file to the [local Podman runner](anndata.md#inspect-in-data-chat). The limit is 32 MiB. Chat records dimensions, matrix storage, layer and annotation counts, missingness and runner provenance. Ask to check the header to skip container execution.

These runner paths check the referenced version and permissions again before dispatch. They are unavailable in shared lab workspaces. Direct submission of library files to a cluster is still planned. Saved questions, summaries and figures may contain research data. Review them before sharing, exporting or asking a model about a result. A chat link grants no access to library bytes.

## Versions and permissions

Expand **Versions and details** for checksums, downloads and management. Choose **New version** with a file of the same name. Uploading another file of the same name through the ordinary picker stops with a conflict. Renaming keeps versions together and preserves the extension.

A new mention uses the current version. Saved inspections and runner figures identify their input version and SHA-256 fingerprint. For supported browser model calculations, choose **Reproduce analysis** to retrieve those inputs, then **Recalculate in browser** to check the output. After access ends or files are removed, Solvio cannot retrieve those bytes. If you have an authorized original copy, you can supply it for a fingerprint check. Replacing a file never rewrites saved charts.

Lab readers can list and download, editors can also upload, version and rename, and the owner can delete. Project restrictions apply. Lab activity records uploads, downloads, renames and deletion by ID. Delete removes **all** versions from the library. Deleting a project removes its files. Chat retention and deletion are separate. Neither removes library files. Removing a file does not recall earlier downloads or remove chart summaries already saved in conversations.

## Configure storage

Back up the database and existing storage before upgrading. Apply migration `0035_research_library` with `uv run manage.py migrate`, rebuild using `npm run build --prefix frontend`, and restart Solvio. The [restricted PostgreSQL profile](postgres.md#upgrade-for-research-files) also needs its SQL policy update.

- **Local development** uses `.solvio/library` by default. Set `SOLVIO_LIBRARY_ROOT` to a private, persistent directory outside any static or public document root. Only Solvio should manage that directory. Objects use opaque IDs and extensions. Copying files into it does not register them.
- **S3-compatible storage** uses a private bucket selected by `SOLVIO_LIBRARY_BUCKET`. Set `SOLVIO_LIBRARY_REGION` as needed. For a compatible service, set `SOLVIO_LIBRARY_ENDPOINT` to its HTTPS service URL. With no custom endpoint, boto3 uses its normal AWS endpoint. Custom endpoints use path-style addressing. Configure credentials through the runtime's boto3 credential chain. Limit access to reading, writing and deleting objects under `solvio/files/`. Keep credentials out of chat, the browser and source control.
- **Capacity** defaults to 512 MiB per personal library or project, including previous versions. Override with `SOLVIO_LIBRARY_QUOTA_MIB`. Each library accepts 200 files with up to 50 versions each. Uploads use a single multipart request. Set a reverse proxy limit that allows for multipart overhead. Allow private temporary disk space for concurrent uploads and downloads. Solvio verifies length and SHA-256 in a temporary copy before serving download bytes.

Use consistent storage settings across web instances and the cleanup job. Changing the configured location does not migrate data. Restore the matching settings to read old objects. Back up the database and objects together. If object removal fails, restore access and run `uv run manage.py clean_library` to retry pending deletions. Check bucket versioning, lifecycle and backups separately for physical retention. Before deploying, exercise upload, download, replacement, replay, revocation and deletion using public fixtures against the intended bucket.
