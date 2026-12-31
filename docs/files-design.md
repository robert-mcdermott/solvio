# Design: Files

All five steps are built: the [Files page](data-library.md#keep-files-in-one-place), [large uploads](data-library.md#upload-a-large-file) with [S3 storage](data-library.md#use-an-s3-bucket), [large files for programs](chat-analysis.md#ask-about-a-large-file), [single-cell data](chat-analysis.md#ask-about-single-cell-data), and [saved results with their origin](data-library.md#save-results-and-see-where-they-came-from). Open the [clickable mockup](files-mockup.html) in a browser to see the first draft of the page.

## Goal

Researchers and labs get one place for their data. They can upload, organize, preview, share and delete files, and mention any of them in chat with `@`. Analysis programs can read those files at full size and save results back.

The same features work with a folder on the server or with an S3 bucket.

## What changes

[Research files](data-library.md) had personal and project spaces, versions, checksums, lab roles, `@` references, search by column name, and storage in a local folder or an S3 bucket. This design keeps all of that. Existing files, references and saved results keep working.

| Gap | Before | With this design |
| --- | --- | --- |
| Finding files | A panel inside the message box | A **Files** page in the sidebar |
| Lab files | Must belong to a project | A space for the whole lab |
| Folders | None | Folders in every space |
| File size | 256 MB | 10 GB, adjustable |
| Space | 512 MB per person or project | 20 GB per person, 100 GB per lab or project, adjustable |
| Uploads | One request. A dropped connection starts over | Sent in parts, and can resume |
| Generated programs | Get up to 50 MB, about 10 MB compressed | Get the whole file, read-only |
| Formats for generated programs | CSV, TSV, Excel | Also `.h5ad`, Parquet and compressed tables |
| Results | Stay in the chat | **Save to Files**, with a record of what made them |
| Folder to S3 | Existing files are left behind | One command moves and checks them |

## The Files page

- **Spaces.** In a personal workspace, **My files** and your projects. In a lab, **Lab files** and the lab’s projects. You see only the spaces you can read, and can copy a file to another space where you can add files.
- **Upload.** Choose files or drop them on the page. Progress shows for each file, with pause and resume.
- **Preview.** The first rows of a table, the sheets of a workbook, the size and labels of single-cell data, or the image. Column names and descriptions are searchable.
- **Ask about this file.** Opens a chat with the reference filled in. It works for several files at once.
- **Recently deleted.** Deleted files can be restored for 30 days. **Delete forever** removes them at once, for data that must not stay.

The **Files** button in the message box and typing `@` stay. The button opens the same spaces in a small picker.

### References

`@me/sleep.csv` works as it does today. Folders add a step, as in `@me/baseline/sleep.csv`. Lab files use `@lab/`, as in `@lab/reference/codebook.csv`. A new message uses the current version, and a saved result keeps the version it used. Renaming or moving a file doesn’t affect saved results.

### Who can do what

| | Read and download | Upload, rename, move | Delete and restore |
| --- | --- | --- | --- |
| My files | You | You | You |
| Lab files | All members | Owner and editors | Owner, and editors for files they uploaded |
| Project files | Members with access to the project | Owner and editors with access | As for lab files |

Editors can delete a file if they uploaded every version of it.

A chat in a lab can use lab files and its project’s files. A chat in a personal workspace can’t use lab files, as today.

## Where files are kept

| | Folder on the server | S3 bucket |
| --- | --- | --- |
| Suits | One server and a small lab | Several servers, large data, institutional backups |
| Set up | Nothing. It’s the default | One bucket name and region in `.env` |
| Space | Uploads stop when less than 10% of the disk or 10 GiB is free, whichever is smaller | The limits set in Solvio |

**One private bucket serves the whole installation.** Solvio decides who sees which file, in the same way for both kinds of storage. Researchers need no AWS account, and no link to the bucket ever reaches a browser. Object names are random IDs, so the bucket shows no filenames or people.

The database is the catalog. It holds names, folders, owners, versions, checksums, descriptions and column names. The bucket or folder holds only the contents. **Back up both together.**

For S3, the [setup guide](data-library.md#use-an-s3-bucket) asks for these settings. The `check_storage` command tests what it can.

- Block all public access, and allow only encrypted connections.
- Turn on encryption with a key that your institution manages, if it requires one.
- Give Solvio access to `solvio/files/` only, through a role where possible.
- Remove unfinished uploads after 14 days with a lifecycle rule. Solvio removes its own after 7 days without a new part.
- If bucket versioning is on, deleted files stay in old versions. Set how long to keep those, and tell researchers.

## Large files

```mermaid
flowchart LR
    accTitle: How a large file travels
    accDescr: The browser sends a file in parts to Solvio, which writes them to a folder or an S3 bucket. A worker asks Solvio for a file it needs, keeps a checked copy, and gives it to the program read-only. Results return to Solvio.
    B[Browser] -->|parts| S[Solvio]
    S <--> F[(Folder or S3)]
    S -->|parts, on request| W[Worker copy]
    W -->|read-only| P[Program without a network]
    P -->|results| S
```

**Uploading.** The browser sends parts of 16 MB. Solvio writes each one to the folder or to an S3 multipart upload. After a dropped connection, only missing parts are sent. When all have arrived, Solvio reads the file once to compute its SHA-256, and only then can it be used.

**Everything goes through Solvio, not directly to S3.** An earlier idea was to let browsers and workers talk to S3 themselves. Going through Solvio gives one path for both kinds of storage, works behind a firewall or an SSH tunnel, and needs no browser access to the bucket. The cost is that Solvio’s network carries every file. If that proves too slow, direct transfers can be added for S3 without changing the page.

**Running a program.** A job carries small files inside the request. Large ones stay in the library, and the worker fetches them.

1. The job names each file by checksum and size.
2. The worker asks Solvio for the files it doesn’t have. Solvio gives a worker only the files of the job it was assigned.
3. The worker checks each file and keeps the copy for later questions.
4. The program sees only its own files, read-only, and has no network and no storage credentials.

**Copies on workers.** A worker keeps up to 50 GB by default and removes the least recently used files first. Unused copies go after 14 days. When a file is deleted, Solvio tells each worker to remove its copy, at once if it’s online and otherwise when it next connects. After a restore, a worker fetches the file again. Before a lab uses a worker, it should know that its files are copied there.

**Memory.** A program has 8 GB by default, and a single-cell file often needs several times its size on disk. Solvio estimates this from the file’s description. If the worker has too little, the Files page says so before the run, and programs read the file in pieces or use a subset. Administrators can raise the limit per worker.

**Older workers.** They keep working for small files. Large files need the new worker version, and the Workers page says which ones to update.

## Single-cell files

- The program image has `anndata` and `scanpy`.
- After upload, a fixed program on a worker reads the number of cells and genes, the labels and the stored results. It runs in the same container as generated programs, because a damaged file could harm the program that opens it. Without a worker, the file can be stored but not previewed.
- The model sees label names, types and counts per label, as it does for tables today. It doesn’t see cells or patient rows.
- Comparisons between groups must count donors, not cells. The tested methods add up counts per donor and cell type and compare the shares of cell types. Solvio warns if a program compares cells directly, or if a result is more certain than its number of donors allows.

## Agents and files

- **Finding files.** In a research task, the model can see the names, descriptions and columns of files in the chat’s spaces and suggest one. The task waits until the researcher adds the file or goes on without it, and nothing is read before that.
- **Saving results.** Tables, figures and reports get **Save to Files**. Solvio suggests a `Results` folder. Nothing is saved without a click, and a program can never change or delete a file.
- **Where a file came from.** Each saved result records its chat, the question, the input versions, the program and the model that wrote it. The Files page shows this, so a table can be traced back months later.

## Moving from a folder to S3

`uv run manage.py move_files` copies each file to the bucket, checks it, and then points the catalog to the new copy. It can be stopped and started again. Solvio keeps running and reads each file from where it is. The old folder stays until the administrator removes it.

## Changes in the code

| Part | Change |
| --- | --- |
| Catalog | A `lab` field and a `folder` on each file, larger sizes, a deletion date and a record of what made a version. The database rules for PostgreSQL change with it |
| Storage | Read in ranges, write in parts, and know two locations during a move |
| Worker | Download files by checksum, keep copies within a limit, and mount them read-only |
| Generated programs | Inputs refer to saved files. The daily copies in the database remain only for files attached without saving |
| Interface | A Files page, and a smaller picker in the message box |

## Order of work

Each step is useful alone and gets its own review.

| Step | What you get | Done when |
| --- | --- | --- |
| **1. Files page** (built) | The page, folders, lab space, previews of tables, recently deleted | Owner, editor and reader each see and change only what the table above allows, on SQLite and PostgreSQL. Today’s references still work |
| **2. Large uploads and S3** (built) | Resumable uploads up to 10 GB, larger limits, `check_storage`, `move_files` | A 10 GB upload survives a dropped connection. A test bucket on AWS passes. A move that is interrupted twice loses nothing |
| **3. Full-size files for programs** (built) | Workers fetch and keep files, Parquet and compressed tables | A question about a 5 GB file runs on both processor types. Deleting the file removes the workers’ copies. One lab can’t reach another’s copy |
| **4. Single-cell data** (built) | `.h5ad` previews and questions | [Known results are found again](accuracy.md#single-cell-data) in a public dataset, counted by donor |
| **5. Results and agents** (built) | Save to Files, where a file came from, agents that suggest files | A saved table leads back to its chat, inputs, program and model |

**Later.** Connect a bucket or shared folder that a lab already has, read-only, without copying it. This needs a rule for files that change outside Solvio.

**Not planned.** Editing files in Solvio, syncing with a desktop folder, or giving researchers direct access to the bucket.

## Questions to settle

1. **Default sizes.** Are 10 GB per file, 20 GB per person and 100 GB per lab or project sensible starting points?
