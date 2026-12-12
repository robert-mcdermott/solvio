# Service boundaries and operations

## Decision

Keep Django for identity, authorization, relational data and staff administration. Use FastAPI for the live stream and an asynchronous worker for each research run. Ship them together for the local preview. Separate the worker process for shared environments. This keeps one schema and one session authority while letting an operator restart the web service without terminating research.

[Django supports async views and long-lived requests under ASGI](https://docs.djangoproject.com/en/5.2/topics/async/). Either framework could handle the transport. The deciding factors are developer familiarity with FastAPI, the admin and account tasks already provided by Django, and a clean separation between the lifetime of a run and the lifetime of a browser connection. We selected the [5.2 LTS series](https://www.djangoproject.com/download/) for its extended maintenance window. Reassess at the next LTS upgrade.

## What runs today

```mermaid
flowchart LR
    UI[React workspace] -->|Session and CSRF| D[Django control plane]
    UI -->|GET run events| F[FastAPI SSE]
    F -->|Session and owner checks| DB[(SQLite or PostgreSQL)]
    D -->|Create, cancel, manage| DB
    W[Async research worker] -->|Claim and persist| DB
    W -->|Search terms and record IDs| E[Enabled services including NCBI, Europe PMC and ClinicalTrials.gov]
    W -->|Plan and synthesize| M[Configured model]
```

- **Control.** Django creates a turn in a transaction and returns HTTP 202 with a run ID and thread ID. A partial unique constraint permits one active turn per thread. The [model catalog](models.md) validates each route and its effort level. Guest access begins on the first project or question. A user can view, stop or delete only their own data. Provider names and destinations are server configuration. User-supplied URLs never become tools.
- **Execution.** The worker claims an unstarted turn with a conditional update. It keeps up to five completed exchanges for synthesis and at most two prior questions for the search planner. It searches at most five selected sources concurrently, records a search plan, removes exact identifier and DOI duplicates, broadens one empty query by dropping extra terms, and stores dated attempts, identifiers and truncated text. A numbered follow-up can reuse a prior set. The query planner skips attachments. Synthesis can see them.
- **Streaming.** FastAPI serves [server-sent events](https://fastapi.tiangolo.com/tutorial/server-sent-events/) at `/api/runs/{id}/events`. The gateway resolves the same database session and checks ownership on every read. First event is an absolute snapshot, then text deltas. Reconnecting replaces partial output. No per-token replay log or browser-side source of truth. Switching back to a tab refreshes the workspace.
- **Research activity.** `GET /api/runs` applies the same author, lab and historical project restrictions as chat reads. Optional `status` values are `all`, `running`, `awaiting`, `complete` and `ended` (failed or stopped). Pass a current `project` UUID to filter. Pages contain at most 20 turns ordered by descending creation time and ID. Pass the returned `next` ID as `before`. A deleted or inaccessible cursor returns 409. The response includes private chat titles, question previews of up to 120 characters and operational details. `GET /api/runs/open` returns current open thread IDs, statuses and a workspace unread count. Both responses disable caching. Neither endpoint writes activity events or triggers inference.
- **Notifications.** A private turn stores its own nullable unread timestamp. Workers write it with the transition to awaiting, complete or failed. Only those three statuses count as unread. `GET /api/notifications` lists the newest 20 with the current chat title and total count. `POST /api/notifications/read` takes an `items` array of up to 20 distinct run IDs and observed statuses, such as `{"items":[{"id":"<run UUID>","status":"awaiting"}]}`. The session, workspace and CSRF checks apply. Acknowledgement requires the same status and current visibility. Repeating a read is harmless and a delayed approval receipt cannot clear a later result. Read state is independent of the lab audit log.
- **Stopping.** A CSRF-protected POST to `/api/runs/{id}/stop` marks a run stopped. The worker checks status and cancels the local task. Conditional writes protect the terminal state. A remote provider may keep computing or billing after the connection closes.
- **Failure.** Queued work waits for a worker. Active jobs have a 210-second execution limit. After four minutes from claim, a worker checks abandoned jobs for [one-time retrieval recovery](search.md#recover-an-interrupted-search). The nullable retrieval field holds temporary responses keyed by source. A non-null value marks the read-only phase. The worker saves the plan and planning usage before lookup, then atomically replaces the temporary responses with deduplicated evidence and clears the field before synthesis. The API exposes source completion names while results are pending. A worker sweep clears leftover temporary data on canceled runs. Abandoned jobs outside this phase fail. Partial output remains reviewable. The user decides whether to retry. A queued request with a removed or changed model route fails without falling back. Context only includes completed turns matching the selected route fingerprint. This avoids silently repeating paid work. Incomplete answers stay out of future context. There is no mid-call replay.

## Private projects

Every personal project belongs to one account or guest session. A conversation can belong to one of its owner's projects. Paper lookups go through that project. The server resolves a copied bookmark from the same user's saved sources. Client requests identify records by ID and supply notes and instruction choices by field name. The server checks the chat's project, current revision and selected IDs in a transaction before recording a turn. A second edit based on an older note revision gets HTTP 409 and cannot overwrite the first.

The worker can finish from that snapshot after changes to the project. A turn with selected project context bypasses the public planner, retrieval and earlier dialogue. The history window stops at a previous turn with project context or a different originating project. Numbered citations keep their original excerpts. Deleting a project detaches conversations and preserves their snapshots. Removing chat copies, bookmarked copies and project copies requires separate actions.

The project library uses bounded, in-browser lexical ranking. A BM25 index scores shared tokens with higher weights for titles and metadata. All-terms mode uses the original conjunctive filter. Both fold case, diacritics and punctuation. Short terms require whole tokens. The server sends the entire project library to its owner when the library is opened. This design fits small personal collections. Larger collections need a paginated, access-filtered index and measurements on representative queries.

The optional related-term action is a single, time-limited request to the model gateway. Only an explicit confirmation sends the query. The server checks project ownership, CSRF, rate, model route, provider and effort before the call. The handler loads the project ID alone and never creates a turn. It accepts a bounded JSON array of short terms. The researcher selects suggestions to use in ranked search. Failure leaves the original local search available. See [search evaluation](retrieval.md).

## Running separate processes

Set `SOLVIO_INLINE_WORKER=0` in the environment and run these in separate terminals against the same database with matching model settings. The [PostgreSQL profile](postgres.md) uses separate service logins.

```sh
uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log
uv run manage.py worker
```

The web process mounts Django behind FastAPI on one origin. For separate deployments the Django ASGI callable is `solvio.asgi:control`. Keep the gateway and control plane on the same trusted database and session secret. A separate trust boundary requires a scoped authorization API or identity tokens and policy checks. A worker can process three runs concurrently by default. Set `SOLVIO_CONCURRENCY` per process. Database polling is appropriate for this preview. Measure connection count, queue time, writes and stream fan-out before scaling. For larger deployments use event notifications with a snapshot fallback.

For an HTTPS staging host, set `SOLVIO_PRODUCTION=1`, a persistent high-entropy `SOLVIO_SECRET_KEY`, explicit comma-separated `SOLVIO_HOSTS` and a PostgreSQL `DATABASE_URL`. This enables secure cookies and defaults to closed registration, no guests and a separate worker. Use an authenticated TLS proxy with explicit trusted forwarding settings, preserve the Host header, disable buffering for SSE and restrict admin access. Use a restricted database role, audited backups, secret management, redacted logging and shared rate limits. The current throttle is per process. Do not expose this preview as a public or clinical service.

## Lab preview

An authenticated request selects a workspace through the lab UUID in the page URL. The browser includes it as `X-Solvio-Lab` on JSON requests and as `lab` on the EventSource URL. The server checks membership separately for each request and stream snapshot. Missing scope selects personal records with a null lab. Invalid scope fails closed. A lab selection is local to its tab. The shared session still identifies the user across tabs.

Owners can narrow the server's public source catalog and set a daily lab request limit. A locked lab row serializes admission with policy edits and concurrent submissions. The daily counter commits with the accepted turn or related terms event. The worker binds the permitted services to each task and checks the running job, model, project, membership and search settings again before external calls. Network waits stay outside the database transaction. See [lab limits](search.md#lab-limits).

Personal projects filter by account. Lab projects require authenticated membership. The lab owner retains access. A project without a restriction is lab-wide. Restricted grants reference membership rows, so removing and later re-adding someone does not restore their grants. Readers may inspect shared material and use approved routes. Editors can modify shared projects and their contents. Only owners manage membership, delete projects or change policy. Chats and bookmarks always filter by both user and workspace. A conversation retains its lab even if the project is deleted. A turn inherits its scope through its conversation, and a paper through its project.

Project restrictions use the same UUID as the original project and remain with the lab after project deletion. The database retains these grants to protect historical turns. The server checks both the current project and the project of every turn in a chat, including after a move. A restriction change stops affected runs. A revoked researcher cannot read or stream those chats, follow up or save a new bookmark from them. Independent saved copies and exports are unaffected. Changing a live project back to lab-wide restores its authors’ access unless another restriction applies.

Lab administration and shared project writes lock the lab row on PostgreSQL. SQLite uses immediate transactions. Policy and membership changes use revision checks. Model approvals bind to a route fingerprint, including its configured destination. A changed route must be approved again. The model catalog is checked at policy submission. Each approved route permits its default behavior and the explicit reasoning levels enabled for the lab. Internal planning can use its own provider-specific settings.

Chat submission checks policy before queueing. Workers recheck membership and policy before starting. Related-term requests also require lab approval. Removing a member or disabling a model stops affected queued and running turns. Polling workers cancel local generation and the stream checks membership again. In-flight provider calls, downloaded data and previously displayed content may persist after revocation.

The owner sees the latest 50 events covering membership, model policy, project changes, library writes, queued runs and related-term requests. The underlying event table retains older entries. It records actor names, timestamps and operational metadata without storing research text. Read access, exports, token usage and cost are outside this log. It is not tamper-evident.

## Identity

Local accounts work with either database, including in production. [Optional Entra sign-in](entra.md) authenticates a researcher against a single configured tenant. An administrator links the tenant and directory object IDs to one Solvio user. Django and the FastAPI stream gateway check this binding on subsequent requests and stream snapshots. [Generic OIDC](oidc.md) supports multiple administrator-configured issuers. Each has a distinct callback path and a separate namespace for subject identifiers. The exact issuer and subject must match a provisioned link. The existing Solvio membership and policy checks apply to all login methods. The model runtime receives no directory tokens.

## Multi-lab design before institutional use

1. **Provision identity and scope.** Add explicit organization and project membership with time-bounded grants for both local and federated accounts. Keep personal chat private. Make sharing an explicit, audited action. Recheck membership when scheduling, reading, streaming and before each tool call. Never choose a tenant from model output.
2. **Enforce isolation.** Add lab foreign keys and composite constraints to all scoped records, including artifacts, runs, bookmarks and audit events. Use [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) with transaction-local tenant context, default denial, forced policies, separate migration ownership and application roles without bypass privileges. Require negative tests for pooled connections, revoked memberships, guessed IDs, workers, exports, files and vector retrieval. SQLite has no equivalent deployment guarantee.
3. **Define policy and accountability.** Maintain lab-specific allowlists for provider, model, tool, destination and data class. Require a recorded authorization decision before every egress operation. Store run and tool metadata, principal, policy version, cost and timestamps with separate access to sensitive content. Set explicit retention and consent rules. Never duplicate raw prompts in general service logs.
4. **Add durable workflows where needed.** Move hours-long searches, approvals and resumable analyses to [Temporal](https://docs.temporal.io/workflow-execution) with versioned workflows, idempotency keys, bounded activities, checkpoints and human review. Keep the run ID and snapshot interface. Test worker termination between steps and rejection after permission changes.
5. **Add reviewed capabilities.** Allow only centrally registered, typed MCP tools with per-lab credentials and bounded egress. Keep code execution in isolated, disposable compute with resource limits, denied network by default and project-scoped artifacts. Add tenant-filtered pgvector only after measured retrieval gains over curated keyword baselines. Evaluate self-hosted inference behind the same provider contract.

The lab preview enforces application access rules on both databases. The optional [PostgreSQL profile](postgres.md) adds forced row policies for projects, papers, bookmarks, conversations, turns and lab events. The web service rebinds each stream snapshot to the session workspace. Workers claim individual runs with four-minute database leases, then recheck access before generating. Login, membership and grant administration still rely on application checks. Keep the initial pilot limited to public questions and evidence.
