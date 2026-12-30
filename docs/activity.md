# Lab activity

Open **Workspaces → Activity** as a lab owner. Choose **All events**, **Project data access** or **Project exports**. Select a project to narrow the list. Refresh to see the latest entries. **Show older events** adds up to 50 earlier entries without shifting the page when new events arrive.

**Export shown (JSON)** saves only the events loaded in this panel. The file includes the lab ID, filters, export time, a cursor for earlier matches and the event details. A nonempty `next` means older matches were available. Times in the panel are local. The JSON timestamps use UTC. Treat actor names, access changes and operational identifiers in this file as internal data.

## How to interpret the events

| Event | What Solvio recorded |
| --- | --- |
| Project data served | A successful request for shared materials. An artifact ID and version identify a saved analysis read. An artifacts count identifies a listing of saved versions. For notes and instructions, the event includes a revision. The record count indicates whether the response included a library. A null count means the library was omitted. A zero means it was empty. |
| Analysis saved or deleted | Project ID, analysis revision ID and version. Deletes include every version of that analysis. No table values, names or calculations appear in the event. |
| Run queued | When a researcher explicitly selects shared materials, this includes the project ID, kinds of context selected, applicable revision and number of records. For a synthesis of final inclusions, the event identifies the screening IDs and number of selected records. A job may be stopped before it reaches a provider. |
| Project export prepared | The server checked current membership and project access, then prepared the download. This covers notes in Markdown, citation metadata for the library, an evidence table, the checks of a PubMed watch, and shared pipeline results and figures. The browser formats the RIS file. Stale selections require a reload. |
| Cohort assessed | The event records the project, assessment ID and revision. The judgment, passage references and rationale stay out of the activity log. |
| Screenings compared | A combined preview records the project, screening IDs and number of distinct PMIDs. It makes no model calls. |
| Screening shared, saved, resolved or removed | The project and screening IDs identify a review. The resolution event counts adjudicated papers. Votes and rationales stay out of the activity log. |
| Chat shared or unshared | The project and version IDs identify a read-only copy. Replacement records withdrawal and publication separately. Project data events count search matches or identify the opened version. Private follow-ups record the version with the queued run. |
| Generated code approved, Research task approved, Lab method run | The run ID and the number of files. An approval also records the model route. |
| Names starting with `library.` or `compute.` | Changes to stored project files and shared computations, with project, file or run IDs. |
| Other events | The full history also includes changes to membership, project grants, shared materials, lab policies, retention and watches, dataset imports, other queued runs and related term requests. |

Project loads, refreshes and context pickers can fetch many items in one request. These events cannot establish which items a researcher read or whether a download reached disk. Copying text, private chat and bookmark exports, personal workspaces, rejected requests and sign-in attempts fall outside this history. Previously delivered material cannot be recalled.

The log excludes project titles, prompts, answers, generated queries, note text, filenames and excerpts. The panel matches project IDs to current names in the owner's workspace. After deletion, earlier entries remain under **All projects** as **Unavailable project** with the start of the project ID. There is no automatic event expiry or tamper-proof archive.

## API

`GET /api/lab/activity` uses the active session and the `X-Solvio-Lab` header. Only the owner can read it. Optional parameters are `kind` (`all`, `access` or `exports`), `project` (UUID) and `before` (the previous response's `next` cursor). Keep filters unchanged when paging. Each page returns `events` in descending ID order and `next`, which is null on the last page. Refresh to start a new review. The export is a snapshot of the browser's loaded pages.

Shared project downloads use `POST /api/projects/<id>/export` with the same session, lab header and CSRF protection as other lab changes. Send `format` equal to `markdown` with the current integer `revision`, or `ris` with the complete array of displayed record IDs in `papers`. The latter returns only the fields used for citation formatting. A changed revision or library returns HTTP 409. Removed access returns HTTP 404.
