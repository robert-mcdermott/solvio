# PostgreSQL workspace policies

SQLite is the default. Standard PostgreSQL deployments work with the application's own access checks and need only the Django migrations. This guide covers an optional, restricted profile that adds database policies for separate web and worker logins. SQL scripts in [deploy/postgres](../deploy/postgres/) install it. Test the profile on an isolated staging database with synthetic data.

**Not available on this profile.** Generated code, research tasks, saved methods and background study refits. The database roles have no access to the records that these features need.

## What it covers

| Record | Database policy for the web login |
| --- | --- |
| Personal project | Active account, matching owner and explicit personal scope |
| Lab project | Active account and matching lab. The owner always has access. Other members need a current role and, for a restricted project, a grant on that membership. Editors can create and edit. Only the owner can delete. |
| Library record | Requires access to its parent project. Only project editors and owners can add or remove records. |
| Bookmark | Private to the account and selected workspace. Lab bookmarks require current membership or ownership. |
| Chat and turns | Only the author in the selected workspace, subject to membership and access to every project used in the chat. The check covers moved chats and retained restrictions for deleted projects. |
| Model usage | Only the active lab owner can read the ledger. Members can record related terms and model analysis planning calls in their own lab. The worker inserts usage only for its leased run and cannot read the ledger. |
| Lab activity | Members can record actions under their own username. Only the lab owner can read the lab event log. |

The web service binds the authenticated account and checked workspace inside a short database transaction using [transaction-local settings](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADMIN-SET). Missing scope returns no protected rows. The term suggestion endpoint closes the database transaction before calling the model. Connections must start without session-level `solvio.actor`, `solvio.workspace` or `solvio.lease` values. Use a session or transaction pool, never statement pooling. Verify the actual pooler during staging.

The worker claims a queued job with [row locking and SKIP LOCKED](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE). The database issues a random four-minute lease. Each short worker transaction binds that lease to read the claimed run, completed turns in its chat and the conversation identifiers. Only the assigned run accepts output updates. Pausing for approval, completion, cancellation, expiry and revocation end access. Never log the lease or SQL parameters. Network calls run outside transactions.

The worker reads lab policy, membership and grant records to authorize jobs. It cannot directly read original libraries, bookmarks, account credentials, sessions, the lease table or lab event logs. Treat the worker as trusted to claim queued jobs across labs. The web role still manages membership, grants and accounts. Django's unscoped run administration list is empty with this profile. The owner activity panel provides lab-scoped operational metadata.

The profile guards against accidental omissions of filters on the protected tables. A compromised web login can change its transaction settings. It is a trusted service credential and must never be issued to researchers.

## Verify without an existing database

From the repository root, run the following on a host supported by the temporary PostgreSQL launcher.

```sh
uv run --no-project --python 3.12 --with pgserver deploy/postgres/verify.py
```

The launcher uses a disposable cluster and runs the probes with the project's uv environment. It checks the cluster directory before creating roles or migrating. The probes use synthetic data, direct service logins and simulated generation. They cover missing scope, connection reuse after commit and rollback, forbidden writes, membership removal, restricted projects, guest cleanup, reader access, an upgrade with an existing chat, two simultaneous claims, stream reads, expired leases, single-attempt retrieval recovery, late writes, model policy changes and project deletion. No model or organizational identity provider is required.

## Install or upgrade a dedicated staging database

1. Pause submissions, drain the queue, stop both services and take a restorable backup. `research.sql` refuses to run if any turn is still running, including unclaimed jobs. Use a dedicated database with the Solvio tables in `public`. Use a dedicated, unprivileged migration owner with schema creation rights in `public`. Keep the schema writable only by trusted administrators. The installer rejects a migration owner with superuser, row security bypass, replication, role creation or database creation privileges. With the owner's `DATABASE_URL`, run `uv run manage.py migrate --noinput`.
2. Have the database administrator provision fresh login roles named `solvio_web` and `solvio_worker`. Use managed credentials and distinct secrets. Neither role should own objects, belong to other roles, have database or schema creation rights, or have existing grants on application tables. Allow connection to this database only. Check inherited PUBLIC grants. The installer rejects privileged roles, schema creation rights and existing policies on the protected tables.
3. As the migration owner, apply every script once, in this order, through a configured libpq service. Replace the example service name with your own. Each script runs in its own transaction. The loop stops at the first error.

```sh
for name in workspace research search usage budget retention holds checkpoints recovery \
  notifications queue investigations analysis adaptive followup datasets artifacts evidence \
  study_review screening branding templates watches watch_digests reviewer screening_rounds \
  project_collaboration screening_batches cohort_assessments screening_conflicts multi_step \
  trial_assessments execution_policy runner_events library study_releases generated_code \
  study_records file_spaces open_papers library_papers public_datasets
do
  PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f "deploy/postgres/$name.sql" || break
done
```

4. Set `SOLVIO_INLINE_WORKER=0` in both services. Supply each process its own `DATABASE_URL` for the same database. Keep credentials separate. Run the appropriate check as a startup condition in each service environment.

```sh
# Web environment, using solvio_web
uv run manage.py check_db_role web && uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log

# Worker environment, using solvio_worker
uv run manage.py check_db_role worker && uv run manage.py worker
```

The checks inspect the login, selected privileges, policy names, target role, active forced row security, queue permissions and lifecycle triggers. They do not verify SQL expression equivalence. Review the policy definitions and test the deployment with separate accounts. Follow the [HTTPS deployment guidance](architecture.md).

## Upgrade an older profile

Keep the application code, the worker and the database profile on the same release. A profile installed with v0.8.0 to v0.14.0 needs `study_records`, `file_spaces`, `open_papers`, `library_papers` and `public_datasets`, in this order. One from v0.15.0 or v0.16.0 needs the last four, one from v0.17.0 needs the last three, and one from v0.18.0 needs `public_datasets`. Follow the [general upgrade steps](system.md#back-up-and-upgrade), run the Django migrations as the migration owner and repeat both role checks.

For an older profile, do the following.

1. Pause submissions and scheduled tasks, drain the queue, stop both services and back up the database and stored files.
2. Run `uv run manage.py migrate --noinput` as the migration owner.
3. In the [installation loop](#install-or-upgrade-a-dedicated-staging-database), remove the names of the scripts that your profile already has. Run the rest in order as the same owner. Each script may be applied only once.
4. Run both role checks before restarting.

Some older profiles need one more step.

- **Policies from before migration 0008.** Run `GRANT SELECT, INSERT, DELETE ON public.solvio_oidcidentity TO solvio_web;` once as the migration owner, even for a local-only deployment. Django checks dependent identity records during guest account cleanup. The worker must have no access to this table.
- **Library policies from a development build.** Run `GRANT UPDATE (description) ON public.solvio_libraryfile TO solvio_web;` once as the migration owner if the web role lacks this permission. Run the optional [metadata backfill](data-library.md#configure-storage) with a maintenance role that can see and update library versions.
- **Older PubMed watches.** Schedules need [fresh approval](search.md#monitor-pubmed) for the current request limit and catch-up frequency.

## What each script allows

| Script | What it does |
| --- | --- |
| [workspace](../deploy/postgres/workspace.sql) | Protects accounts' projects, library records and bookmarks |
| [research](../deploy/postgres/research.sql) | Protects conversations, runs and lab activity. The worker reads only its claimed run |
| [search](../deploy/postgres/search.sql) | Stops private research runs when the lab's sources change |
| [usage](../deploy/postgres/usage.sql), [budget](../deploy/postgres/budget.sql) | Protect model accounting. The worker updates only the balance counters for its leased job's lab |
| [retention](../deploy/postgres/retention.sql), [holds](../deploy/postgres/holds.sql) | Let an owner remove eligible chats through one function. Triggers block deletion during a hold |
| [checkpoints](../deploy/postgres/checkpoints.sql), [recovery](../deploy/postgres/recovery.sql) | Release a job that waits for approval. Allow one retry after an interrupted search |
| [notifications](../deploy/postgres/notifications.sql) | Lets the author of a chat clear its notifications |
| [queue](../deploy/postgres/queue.sql), [investigations](../deploy/postgres/investigations.sql) | Restrict scheduling and leases to the worker. Return an investigation to the queue between stages |
| [analysis](../deploy/postgres/analysis.sql) | Lets the web service record model planning calls in the active lab |
| [adaptive](../deploy/postgres/adaptive.sql), [followup](../deploy/postgres/followup.sql), [multi_step](../deploy/postgres/multi_step.sql) | Record follow-up planning calls for an approved investigation. Let the chat owner revise a waiting search |
| [datasets](../deploy/postgres/datasets.sql) | Lets only the web service issue and use public import approvals. They hold a fingerprint and an expiry, without file contents |
| [artifacts](../deploy/postgres/artifacts.sql) | Protects saved analyses. Neither service can change a saved version |
| [evidence](../deploy/postgres/evidence.sql), [templates](../deploy/postgres/templates.sql) | Restrict paper reviews and saved question sets to the project. The worker has no access to templates |
| [study_review](../deploy/postgres/study_review.sql), [screening](../deploy/postgres/screening.sql), [screening_batches](../deploy/postgres/screening_batches.sql) | Let the chat owner select abstracts, and record the extraction calls of an assigned study review |
| [branding](../deploy/postgres/branding.sql) | Lets the web service read and update the organization's identity |
| [watches](../deploy/postgres/watches.sql), [watch_digests](../deploy/postgres/watch_digests.sql) | Let the worker run due PubMed watches and store the results. It cannot change the search terms, or read personal receipts or project libraries |
| [reviewer](../deploy/postgres/reviewer.sql) | Binds a citation review charge to the selected model |
| [screening_rounds](../deploy/postgres/screening_rounds.sql), [screening_conflicts](../deploy/postgres/screening_conflicts.sql), [cohort_assessments](../deploy/postgres/cohort_assessments.sql) | Limit project screening, conflict notes and overlap judgments to the lab owner and editors. The worker has no access |
| [project_collaboration](../deploy/postgres/project_collaboration.sql) | Protects final screening decisions and shared chat versions. A shared version is deleted with its chat |
| [trial_assessments](../deploy/postgres/trial_assessments.sql) | Keeps trial assessments within the private chat. They are deleted with their turn |
| [execution_policy](../deploy/postgres/execution_policy.sql), [runner_events](../deploy/postgres/runner_events.sql) | Protect the local runner policy and its operational log. These grants do not enable execution |
| [library](../deploy/postgres/library.sql) | Limits stored files to the active account or an authorized project. The worker has no file access |
| [file_spaces](../deploy/postgres/file_spaces.sql) | Adds the files and folders of a lab, and uploads in parts. Editors can delete only files whose versions they all uploaded. The worker has no access |
| [open_papers](../deploy/postgres/open_papers.sql) | Lets the worker store and remove the text of open-access papers. The web service can read it. These texts are public and hold no user, lab or question |
| [library_papers](../deploy/postgres/library_papers.sql) | Keeps the text of PDFs out of the database. The worker can’t open files with this profile, so questions about PDFs are unavailable. Django looks at this table when it deletes a file, a project or an account |
| [public_datasets](../deploy/postgres/public_datasets.sql) | Lets the worker store and remove the records of public studies. The web service can show them and ask for a study by its number. The worker can’t write to Files with this profile, so saving a study is unavailable |
| [study_releases](../deploy/postgres/study_releases.sql) | Lets chat deletion clean up study watches |
| [generated_code](../deploy/postgres/generated_code.sql) | Hides every row of generated programs, files and results from both roles. Django looks for these records when it deletes a chat or an account, so the script is required even though the feature is unavailable |
| [study_records](../deploy/postgres/study_records.sql) | Hides every row of project study records from both roles. Django looks for them when it deletes a project or an account |

### Queue, approvals and recovery

The worker claims jobs through `solvio_claim(integer)` with the configured [workspace limit](architecture.md#workspace-scheduling). It returns an approved investigation to the queue with `solvio_yield_investigation(uuid)`, in the same transaction that saves the finished step and its usage. That call releases the lease, so a worker must claim the job again before continuing. Neither service can write claim times or the dispatch table directly.

The worker releases its lease when it saves a plan for approval. The web role can cancel, or request a fresh claim through `solvio_approve_search` within 24 hours of the original claim. It cannot write the plan directly. It can call `solvio_revise_followup` for a matching, unexpired adaptive review. This changes the two terms and query preview, preserves the original terms and rotates the review ID. Approval remains a separate operation. Changes to model or source policy stop pending decisions. The worker also closes expired plans.

After an interrupted search, the old lease is released in the transaction that requeues the job. The replacement worker rechecks access. A second interruption fails the run. See [search recovery](search.md#recover-an-interrupted-search) for limits.

The web role clears a notification through `solvio_acknowledge`, only while the expected run status and author access still match.

### Holds and retention

Two delete triggers check the current lab hold for individual turns and whole conversations. They also protect the cleanup function. The [daily cleanup command](retention.md#deployment) uses the web role and binds each authorized lab and its active owner for one transaction. Never grant it the migration or inference worker role.

The web login can call `solvio_retention` for the active owner of the bound lab with the configured UTC cutoff. The function checks eligibility and the batch fingerprint before deleting. It exposes counts and a digest and gives the web login no additional access to private chat rows. The service validates the signed preview and typed confirmation, then records the result in the same transaction. Keep the service clocks synchronized. The worker has no execution grant.

## Optional features

These scripts are for local development pilots on the restricted profile only. SQLite and standard PostgreSQL don't need them.

### Project measurement inputs

For the local [project measurement pilot](hpc-testing.md#enable-the-measurement-runner) on the restricted profile only, drain jobs, stop services and back up the database. After `runner_events.sql`, apply [measurement_inputs.sql](../deploy/postgres/measurement_inputs.sql) once as migration owner. Repeat both service role checks before restarting. The worker can read the selected measurement revision during its assigned job and check the project revision without reading project notes. Skipping this script leaves the pilot in review mode on this profile. SQLite and standard PostgreSQL do not need this script.

### Optional development check for recovered figures

Only the restricted PostgreSQL profile needs this step to [discuss a recovered synthetic figure in chat](hpc-testing.md#ask-about-a-recovered-figure-in-chat). The default profile keeps all project artifacts inaccessible to the worker. To test the feature in a development database, drain jobs, stop the services and apply [recovered_figures.sql](../deploy/postgres/recovered_figures.sql) once as migration owner after `trial_assessments.sql`. Repeat the web and worker role checks before restarting services.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/recovered_figures.sql
```

The policy lets the worker verify the signed result, including the PNG, for the one synthetic artifact named by its active chat job in the original project. The lease ends on completion. The worker has no access to the table column and cannot write artifacts. The model receives the numeric summary and bin counts. The disposable PostgreSQL checks exercise the default profile first and then verify the optional policy.

### Optional project comparisons in chat

Only the restricted PostgreSQL profile needs this step. Project previews and downloads work with the web role. To [link a verified comparison in chat](hpc-testing.md#share-a-verified-comparison-with-a-project) and ask questions, drain jobs, stop the services and back up the database. Apply [expression_results.sql](../deploy/postgres/expression_results.sql) once as the migration owner after `trial_assessments.sql`. This policy is independent of the recovered figure policy.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/expression_results.sql
```

Run both role checks before restarting. The worker can read the signed comparison for the artifact, project and verification digest named by its leased chat job. It cannot read the TSV column or write artifacts. Preserve the signing key when restoring a backup so existing project links can be verified.

### Enable project pipeline heartbeats

This optional step applies only to the restricted PostgreSQL profile when testing [controlled project launches](hpc-testing.md#run-a-confirmed-proposal) on a development host. SQLite and standard PostgreSQL need no schema change. Drain jobs, stop services and back up the database. Apply [pipeline_execution.sql](../deploy/postgres/pipeline_execution.sql) once as the migration owner after `expression_results.sql`.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/pipeline_execution.sql
```

For automatic takeover after a worker interruption, apply [pipeline_recovery.sql](../deploy/postgres/pipeline_recovery.sql) once as the same owner after the heartbeat function.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/pipeline_recovery.sql
```

The recovery function releases a stale lease once for a checkpointed workflow. The next worker can only read the original job. Run both role checks before restarting. The heartbeat function checks the project revision for the worker’s assigned job, renews the four-minute lease during progress and allows the verified plot to be saved on that turn. The worker has no direct project read permission or general attachment write permission.

## Cross-account maintenance

A lab revision triggers a database check of running jobs against current memberships, project access and model policy. Removing a project clears its chat links while retaining historical project IDs. These operations need access to rows hidden from the lab owner. The migration owner has explicit policies on conversations and turns for these operations and queue functions. The [security definer functions](https://www.postgresql.org/docs/current/sql-createfunction.html#SQL-CREATEFUNCTION-SECURITY) use a fixed search path with temporary objects last and revoke default public execution. Protect the migration credentials accordingly.

## Maintenance

[Forced row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) also applies to ordinary table owners. Superuser and bypass roles can see through it. Keep those credentials out of services. An unscoped administrative query can return zero protected records. Deactivate accounts for offboarding. Deleting users with private materials through Django admin can fail on foreign keys. Plan data migrations, permanent account deletion, backups and restore tests with an authorized database administrator who can verify all rows.

Review table grants after every schema change. Repeat both role checks and exercise revocation through the actual connection pool before resuming traffic. If initial staging validation fails, keep services stopped and restore the preinstallation snapshot before reverting configuration. Never work around a failing check by running the application with migration credentials.
