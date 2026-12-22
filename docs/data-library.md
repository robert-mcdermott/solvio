# Research files in chat

**Research preview for public, non-sensitive files.** Sign in and choose **Files** beside the message box. A regular attachment stays separate from the library. Use **Upload file** when you want a reusable copy on the server.

## Ask about a file

1. In a personal workspace, save to **Personal files** or choose a private project. In a lab, check the shared project name before uploading. Everyone authorized to read that project can download its files, including prior versions.
2. Choose **Use in chat** or **Reference in chat**, or type `@` and select a file. Use the suggested spelling. Names with spaces use `%20`. Projects with conflicting names have a unique suffix. A new chat starts in the referenced project. An existing chat can use its own project's files and, in a personal workspace, your personal files.
3. Send the question. Try “Plot CRP by arm in @project2/markers.csv”, “Inspect @me/matrix.h5”, or “How many records are in @me/panel.vcf?” The answer appears in the conversation. The public file itself goes to the storage service at upload. The browser retrieves it through Solvio on use. The initial inspection or calculation makes no model call. The workspace still needs an enabled chat model route to save results.

An unmatched file reference stops the request. A reference is a library lookup, never a disk path, public URL or bucket key. Type `@` again after renaming a project or file. Use the active workspace to switch between labs and personal files.

## What Solvio can do with each format

The library preserves the original bytes, including for file types without a built-in reader. **Storage limit per file is 16 MiB.** Names can be up to 120 characters with an extension. In-chat readers have their own limits.

| File | Available in chat |
| --- | --- |
| CSV, TSV | Inspect dimensions or [calculate and plot supported statistics](chat-analysis.md#1-ask-about-a-table). UTF-8, up to 1 MiB, 10,000 rows and 100,000 cells. For external trajectory validation, mention the training file first and the independent file second. |
| JSON | Inspect the top-level shape, including object counts and distinct keys for arrays. No automatic flattening of nested data. |
| FASTA, FA, FNA, FAA | Count records, repeated identifiers and sequence lengths. Uncompressed, unaligned input up to 5 MiB and 50,000 records. |
| VCF | Count rows, sample columns and FILTER categories in plain text. Multiallelic rows count once. No genotype interpretation. |
| HDF5, H5, H5AD, HDF | Check the HDF5 signature and superblock version byte. No matrix traversal. The separate [AnnData pilot](anndata.md) has its own runtime and approval requirements. |
| RData, RDA, RDS | Identify common wrapper or serialization headers. Solvio does not deserialize R objects or run embedded code. |
| Other extensions, including compressed VCF | File metadata and native download. No decompression or scientific analysis. |

For formats with inspection support, a mention yields a file summary. It does not run a statistical test, pipeline or model on the contents. Saved questions, summaries and figures may themselves contain research data. Check them before sharing, exporting or asking a model about a result. A chat link grants no access to library bytes.

## Versions and permissions

Expand **Versions and details** for checksums, downloads and management. Choose **New version** with a file of the same name. Uploading another file of the same name through the ordinary picker stops with a conflict. Renaming keeps versions together and preserves the extension.

A new mention uses the current version. A saved calculation pins the exact version IDs and SHA-256 fingerprints. Choose **Reproduce analysis** to retrieve those inputs, then **Recalculate in browser** to check the output. After access ends or files are removed, Solvio cannot retrieve those bytes. If you have an authorized original copy, you can supply it for a fingerprint check. Replacing a file never rewrites saved charts.

Lab readers can list and download, editors can also upload, version and rename, and the owner can delete. Project restrictions apply. Lab activity records uploads, downloads, renames and deletion by ID. Delete removes **all** versions from the library. Deleting a project removes its files. Chat retention and deletion are separate. Neither removes library files. Removing a file does not recall earlier downloads or remove chart summaries already saved in conversations.

## Configure storage

Back up the database and existing storage before upgrading. Apply migration `0035_research_library` with `uv run manage.py migrate`, rebuild using `npm run build --prefix frontend`, and restart Solvio. The [restricted PostgreSQL profile](postgres.md#upgrade-for-research-files) also needs its SQL policy update.

- **Local development** uses `.solvio/library` by default. Set `SOLVIO_LIBRARY_ROOT` to a private, persistent directory outside any static or public document root. Only Solvio should manage that directory. Objects use opaque IDs and extensions. Copying files into it does not register them.
- **S3-compatible storage** uses a private bucket selected by `SOLVIO_LIBRARY_BUCKET`. Set `SOLVIO_LIBRARY_REGION` as needed. For a compatible service, set `SOLVIO_LIBRARY_ENDPOINT` to its HTTPS service URL. With no custom endpoint, boto3 uses its normal AWS endpoint. Custom endpoints use path-style addressing. Configure credentials through the runtime's boto3 credential chain. Limit access to reading, writing and deleting objects under `solvio/files/`. Keep credentials out of chat, the browser and source control.
- **Capacity** defaults to 512 MiB per personal library or project, including previous versions. Override with `SOLVIO_LIBRARY_QUOTA_MIB`. Each library accepts 200 files with up to 50 versions each. Set an appropriate request limit at the reverse proxy, allowing room for multipart overhead.

Use consistent storage settings across web instances and the cleanup job. Changing the configured location does not migrate data. Restore the matching settings to read old objects. Back up the database and objects together. If object removal fails, restore access and run `uv run manage.py clean_library` to retry pending deletions. Check bucket versioning, lifecycle and backups separately for physical retention. Before deploying, exercise upload, download, replacement, replay, revocation and deletion using public fixtures against the intended bucket.
