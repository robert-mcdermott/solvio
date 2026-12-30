# PostgreSQL workspace policies · staging preview

SQLite stays the default. Standard PostgreSQL deployments keep working with the existing application checks. The optional SQL profile has thirty-five stages after Django migrations. [Workspace policies](../deploy/postgres/workspace.sql) protect shared resources. [Research policies](../deploy/postgres/research.sql) protect conversations, runs and lab activity. [Search policies](../deploy/postgres/search.sql) stop private research runs on lab source changes. [Usage policies](../deploy/postgres/usage.sql) protect model accounting. [Budget policies](../deploy/postgres/budget.sql) restrict the worker to updating balance counters for its leased job's lab. [Chat retention](../deploy/postgres/retention.sql) lets an owner review aggregate counts and remove eligible batches through a scoped function. [Chat hold triggers](../deploy/postgres/holds.sql) protect held conversations and their turns from deletion. [Search checkpoints](../deploy/postgres/checkpoints.sql) release paused jobs and restrict requeueing to the chat author. [Recovery policies](../deploy/postgres/recovery.sql) give the worker one retry during read-only retrieval. [Notification permissions](../deploy/postgres/notifications.sql) restrict read receipts to the current chat author. [Queue permissions](../deploy/postgres/queue.sql) restrict fair scheduling and lease allocation to the worker. [Investigation permissions](../deploy/postgres/investigations.sql) allow a worker to release its assigned run between stages. [Analysis permissions](../deploy/postgres/analysis.sql) allow the web service to record separate model planning calls within the active lab. [Adaptive permissions](../deploy/postgres/adaptive.sql) let a leased worker account for a follow-up planning call. [Follow-up revisions](../deploy/postgres/followup.sql) allow only the owner to update the waiting proposal through a scoped function. [Dataset permissions](../deploy/postgres/datasets.sql) let only the web service issue and consume public import approvals. [Artifact policies](../deploy/postgres/artifacts.sql) protect project analysis versions. [Evidence policies](../deploy/postgres/evidence.sql) restrict project paper reviews and record extraction usage. [Study review](../deploy/postgres/study_review.sql) supports the additional worker stage. [Screening](../deploy/postgres/screening.sql) lets the chat owner select abstracts before extraction. [Branding](../deploy/postgres/branding.sql) grants the web service access to the deployment’s identity settings. [Evidence template policies](../deploy/postgres/templates.sql) protect saved question sets within project boundaries. [Watch policies](../deploy/postgres/watches.sql) limit scheduled search access to due watches. [Digest policies](../deploy/postgres/watch_digests.sql) keep receipts private to the current user. [Reviewer policies](../deploy/postgres/reviewer.sql) bind the review charge to the selected model. [Independent screening policies](../deploy/postgres/screening_rounds.sql) limit access to the project’s lab owner and editors. [Project collaboration policies](../deploy/postgres/project_collaboration.sql) protect final screening decisions and read-only chat versions. [Screening batch policies](../deploy/postgres/screening_batches.sql) allow separately metered extraction calls on the same investigation. [Cohort assessment policies](../deploy/postgres/cohort_assessments.sql) limit project judgments to authorized reviewers. [Conflict review policies](../deploy/postgres/screening_conflicts.sql) restrict cross-screening notes to project reviewers. [Multi-step accounting](../deploy/postgres/multi_step.sql) records a second planning call for an approved investigation. [Trial assessments](../deploy/postgres/trial_assessments.sql) follow the permissions and retention of the private chat. [Runner permissions](../deploy/postgres/execution_policy.sql) let the worker read the deployment policy and the web service edit it. [Runner events](../deploy/postgres/runner_events.sql) let the web and worker services append operational records and only the web service read them. Test the profile on an isolated staging database with synthetic data.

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

This release guards against accidental omissions of filters on the protected tables. A compromised web login can change its transaction settings. It is a trusted service credential and must never be issued to researchers.

## Verify without an existing database

From the repository root, run the following on a host supported by the temporary PostgreSQL launcher.

```sh
uv run --no-project --python 3.12 --with pgserver deploy/postgres/verify.py
```

The launcher uses a disposable cluster and runs the probes with the project's uv environment. It checks the cluster directory before creating roles or migrating. The probes use synthetic data, direct service logins and simulated generation. They cover missing scope, connection reuse after commit and rollback, forbidden writes, membership removal, restricted projects, guest cleanup, reader access, an upgrade with an existing chat, two simultaneous claims, stream reads, expired leases, single-attempt retrieval recovery, late writes, model policy changes and project deletion. No model or organizational identity provider is required.

## Upgrade to v0.14.0

Stop the services, back up the database and apply Django migrations through 0051, which lets steps of one research task run at the same time. The restricted profile needs no new script.

## Upgrade to v0.8.0

Stop the services, back up the database and stored files, and apply Django migrations through 0050. On the restricted profile, apply these scripts once as the migration owner, in this order. Skip any that you applied for a development build.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/library.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/study_releases.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/generated_code.sql
```

Generated code, research tasks and saved methods aren’t available on this profile yet. [generated_code.sql](../deploy/postgres/generated_code.sql) is still required. Django looks for related records when it deletes a chat or an account, and the web role needs permission to ask. The script hides every row, so programs, files and results stay unreadable to both roles. Repeat both role checks before restarting.

## Upgrade for study releases

Apply migrations through 0046. Migration 0045 stores explicit selections of original versions on a watch. Migration 0046 stores an optional chat schedule and its file and column assignments. Existing watches retain their original rules. For the restricted profile, run [study_releases.sql](../deploy/postgres/study_releases.sql) once as the migration owner after the library policies. Skip this script if it was applied for 0044. This allows scoped chat deletion to clean up watch records. Background refits are disabled on this profile because the separate queue role has no direct library access. Keep those restrictions in place. Repeat both role checks before restarting.

## Upgrade for research files

Back up the database and stored objects, drain work and stop services. Apply Django migrations through 0042. On the restricted profile, apply [library.sql](../deploy/postgres/library.sql) once as the migration owner after workspace.sql. For an existing installation with the library policies already applied, grant the additional permission with `GRANT UPDATE (description) ON public.solvio_libraryfile TO solvio_web` as migration owner. Run the optional metadata backfill with a maintenance role that can see and update library versions. Check both service roles before restarting. The web login uses the active account or authorized project. The worker has no file access. See [native file storage and cleanup](data-library.md#configure-storage).

## Upgrade for runner controls

Drain the queue, stop the services and back up the database. Run `uv run manage.py migrate` through `0034_measurement_runner`. For the restricted profile, apply [execution_policy.sql](../deploy/postgres/execution_policy.sql) once as the migration owner after `trial_assessments.sql`, then [runner_events.sql](../deploy/postgres/runner_events.sql), even when the pilots are disabled. Skip the first grant script if you already applied it for migration 0032. Verify both roles before restarting. The worker can read the policy. Only the web role can update it through the application. These grants do not enable execution.

## Project measurement inputs

For the local [project measurement pilot](hpc-testing.md#enable-the-measurement-runner) on the restricted profile only, drain jobs, stop services and back up the database. After `runner_events.sql`, apply [measurement_inputs.sql](../deploy/postgres/measurement_inputs.sql) once as migration owner. Repeat both service role checks before restarting. The worker can read the selected measurement revision during its assigned job and check the project revision without reading project notes. Skipping this script leaves the pilot in review mode on this profile. SQLite and standard PostgreSQL do not need this script.

## Upgrade for trial assessments

Stop the services after draining the queue, back up the database and run `uv run manage.py migrate` through `0030_trial_assessments`. For the restricted PostgreSQL profile, apply [trial_assessments.sql](../deploy/postgres/trial_assessments.sql) once as the migration owner after `multi_step.sql` and verify both roles before restarting. The web service can append and read assessments within the user's private chat. The worker has no access. Deleting a turn through retention also deletes its assessments.

## Upgrade for multi-step research

Only the restricted PostgreSQL profile needs this step. Drain the queue, stop services and back up the database. After `screening_conflicts.sql`, apply [multi_step.sql](../deploy/postgres/multi_step.sql) once as the migration owner and check both roles before restarting. A worker with a lease can record the second follow-up decision only after two completed searches on an approved multi-step investigation. SQLite and standard PostgreSQL need no schema changes for this feature.

## Upgrade for cross-screening reviews

Drain the queue, stop services and back up the database. Apply migration `0029_screening_conflicts` with `uv run manage.py migrate`. Existing screenings have empty shared criteria. For the restricted profile, apply [screening_conflicts.sql](../deploy/postgres/screening_conflicts.sql) once after `cohort_assessments.sql` as the migration owner. Check both service roles before restarting. Reviewers can read and append project conflict notes. Only the owner can remove them with the project. The worker cannot access these notes or shared criteria.

## Upgrade for participant overlap assessments

Drain the queue, stop the services and back up the database. For all installations apply Django migrations through `0028_cohort_assessments` using `uv run manage.py migrate`. For the restricted profile, apply the previous stages through `screening_batches.sql`, then run [cohort_assessments.sql](../deploy/postgres/cohort_assessments.sql) as the migration owner. Verify both service roles before restarting. The web role can read and add assessments for authorized reviewers. Only the lab owner can remove them with the project. The worker reads the private run snapshot and has no access to the assessment table.

## Upgrade for combined screenings

Only the restricted PostgreSQL profile requires an upgrade. Drain the queue, stop the services and back up the database. After applying `project_collaboration.sql`, run [screening_batches.sql](../deploy/postgres/screening_batches.sql) once as the migration owner. It permits the worker to hand off a screening after five or ten extractions and record usage for the next batch under a fresh lease. Repeat both service role checks before restarting. No new Django migration is needed.

## Upgrade for project collaboration

Drain the queue, stop the services and back up the database. Apply Django migrations through `0027_project_collaboration`. For the restricted profile, complete the prior stages through `screening_rounds.sql`. Apply [project_collaboration.sql](../deploy/postgres/project_collaboration.sql) once as the migration owner. Repeat both role checks before restarting. The script adds project-scoped policies, denies worker access to shared copies and makes SQL retention cascade from a deleted original chat to its published version.

## Upgrade for independent screening

Back up the database, drain the queue and stop the services. Apply Django migrations through `0026_screening_round`. On the restricted profile, apply prior stages through `reviewer.sql`, then [screening_rounds.sql](../deploy/postgres/screening_rounds.sql) as the migration owner and repeat both role checks. The worker has no access to the new project copies. The web service enforces masking of pending decisions, with database policies restricting who can write the first and second votes.

## Upgrade for citation reviewers

Back up the database, drain running and waiting turns, then stop both services. Apply Django migrations through `0025_citation_reviewer`. On the restricted profile, apply all prior stages through `watch_digests.sql`, then [reviewer.sql](../deploy/postgres/reviewer.sql) as the migration owner. Repeat both role checks before starting the new services. The worker can record a review charge only for the selected reviewer on its assigned turn. Model policy changes also stop active and waiting turns that lose reviewer access.

## Upgrade for PubMed watches

Back up the database, drain the queue and stop both services. Run Django migrations through `0024_watch_digests`. For the restricted profile, apply any missing stages through [watches.sql](../deploy/postgres/watches.sql) as the migration owner, then apply [watch_digests.sql](../deploy/postgres/watch_digests.sql) and repeat both role checks. Workers may advance due watches and store results. They cannot edit terms, read personal receipts or read project libraries.

On upgrade, each researcher starts with the previously shared unread count. Existing schedules need [fresh approval](search.md#monitor-pubmed) for the higher request limit and catch-up frequency.

## Upgrade for evidence templates

Apply Django migration `0022_evidence_templates` for SQLite and PostgreSQL. For the restricted profile, drain the queue, stop both services and back up the database before upgrading. As the migration owner, run the migration and then apply [templates.sql](../deploy/postgres/templates.sql) after the branding upgrade.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/templates.sql
```

Repeat both service role checks before restarting. Web access follows project visibility. Editors and owners may create templates. Only owners can remove them. Neither service can update saved definitions. The worker receives no template access.

## Upgrade for organization branding

For the restricted profile, drain the queue, stop both services and back up the database. Run `uv run manage.py migrate` as the migration owner through migration 0021. After applying the study review and screening scripts, run the following as the same owner.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/branding.sql
```

Repeat the web and worker role checks below before restarting. Only the web role needs read and update access to the branding row. SQLite and standard PostgreSQL installations need the Django migration only.

## Upgrade for study review

For the restricted profile, pause submissions and let running jobs finish. Stop the services and back up the database. Apply [study_review.sql](../deploy/postgres/study_review.sql) after `evidence.sql` as the migration owner. Follow it with [screening.sql](../deploy/postgres/screening.sql) before the branding upgrade. If you already applied the study review script, continue with the screening script. It restricts selection to the chat owner and prevents a plain search approval from releasing a screening checkpoint. The study review script extends investigation handoffs and permits extraction usage only for a worker’s assigned study review in the matching lab. Complete the [branding upgrade](#upgrade-for-organization-branding) before restarting the services.

## Upgrade for evidence tables

Apply Django migration `0020_paper_evidence` before starting the updated services. For the restricted profile, apply [evidence.sql](../deploy/postgres/evidence.sql) as the migration owner after `artifacts.sql` and repeat both role checks. The web role can update only the review data and version on papers in editable projects. It can record model extraction usage for the active lab. The worker receives no new privileges.

## Optional development check for recovered figures

Only the restricted PostgreSQL profile needs this step to [discuss a recovered synthetic figure in chat](hpc-testing.md#ask-about-a-recovered-figure-in-chat). The default profile keeps all project artifacts inaccessible to the worker. To test the feature in a development database, drain jobs, stop the services and apply [recovered_figures.sql](../deploy/postgres/recovered_figures.sql) once as migration owner after `trial_assessments.sql`. Repeat the web and worker role checks before restarting services.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/recovered_figures.sql
```

The policy lets the worker verify the signed result, including the PNG, for the one synthetic artifact named by its active chat job in the original project. The lease ends on completion. The worker has no access to the table column and cannot write artifacts. The model receives the numeric summary and bin counts. The disposable PostgreSQL checks exercise the default profile first and then verify the optional policy.

## Optional project comparisons in chat

Only the restricted PostgreSQL profile needs this step. Project previews and downloads work with the web role. To [link a verified comparison in chat](hpc-testing.md#share-a-verified-comparison-with-a-project) and ask questions, drain jobs, stop the services and back up the database. Apply [expression_results.sql](../deploy/postgres/expression_results.sql) once as the migration owner after `trial_assessments.sql`. This policy is independent of the recovered figure policy.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/expression_results.sql
```

Run both role checks before restarting. The worker can read the signed comparison for the artifact, project and verification digest named by its leased chat job. It cannot read the TSV column or write artifacts. Preserve the signing key when restoring a backup so existing project links can be verified.

## Enable project pipeline heartbeats

This optional step applies only to the restricted PostgreSQL profile when testing [controlled project launches](hpc-testing.md#run-a-confirmed-proposal) on a development host. SQLite and standard PostgreSQL need no schema change. Drain jobs, stop services and back up the database. Apply [pipeline_execution.sql](../deploy/postgres/pipeline_execution.sql) once as the migration owner after `expression_results.sql`.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/pipeline_execution.sql
```

For automatic takeover after a worker interruption, apply [pipeline_recovery.sql](../deploy/postgres/pipeline_recovery.sql) once as the same owner after the heartbeat function. If heartbeats are already installed, apply only this additional script.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/pipeline_recovery.sql
```

The recovery function releases a stale lease once for a checkpointed workflow. The next worker can only read the original job. Run both role checks before restarting. The heartbeat function checks the project revision for the worker’s assigned job, renews the four-minute lease during progress and allows the verified plot to be saved on that turn. The worker has no direct project read permission or general attachment write permission.

## Upgrade for saved analyses

Apply Django migration `0019_project_artifacts`. For the restricted profile, apply [artifacts.sql](../deploy/postgres/artifacts.sql) as the migration owner after `datasets.sql` and run both role checks. The web role inherits project access for reads, requires edit access for inserts and owner access for deletion. Neither service can update a saved row. Include artifact tables in protected backups.

## Upgrade existing profiles for public dataset imports

Pause submissions, drain jobs, stop the services and back up the database. Apply Django migration `0018_public_dataset_access` as the migration owner. On the restricted profile, also apply [datasets.sql](../deploy/postgres/datasets.sql) before running the role checks. Only the web service can issue and consume review records. They store a one-way fingerprint and an expiry. No file contents are stored. Existing labs start with imports off.

## Upgrade existing profiles for adaptive investigations

SQLite and standard PostgreSQL need no schema changes. For the restricted profile already through `analysis.sql`, pause submissions, drain the queue, stop both services and back up the database. Apply [adaptive.sql](../deploy/postgres/adaptive.sql) followed by [followup.sql](../deploy/postgres/followup.sql) once each using the migration owner, then run both role checks before restarting. If the profile already includes `adaptive.sql`, apply only `followup.sql`. The added policy permits one `followup` ledger entry on an adaptive investigation under the matching worker lease, lab and model route. Earlier profiles should follow the [installation sequence](#install-or-upgrade-a-dedicated-staging-database) in order.

## Upgrade existing profiles for data chat

The optional restricted PostgreSQL profile needs `analysis.sql` after `investigations.sql`. It grants the web role a narrowly scoped policy for recording model plans with no research run ID. SQLite and standard PostgreSQL need no database change for this feature.

For an installation through `investigations.sql`, pause submissions, drain jobs, stop both services and back up the database. Apply the new policy once as the migration owner.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/analysis.sql
```

For older profiles, complete the earlier upgrades in order before applying this policy. Continue with [adaptive permissions](#upgrade-existing-profiles-for-adaptive-investigations) and both role checks before restarting.

## Upgrade existing profiles for investigation stages

Pause submissions and scheduled tasks, drain running and queued jobs, stop both services and back up the database. Run `uv run manage.py migrate --noinput` through migration 0017. SQLite and standard PostgreSQL need only the Django migrations.

For the restricted PostgreSQL profile, continue from the last installed script. Apply every subsequent script in the [installation sequence](#install-or-upgrade-a-dedicated-staging-database) through `investigations.sql` as the same migration owner. If `queue.sql` is installed, start with `deploy/postgres/investigations.sql` and continue through `analysis.sql`. Pending plan approvals can remain saved during this upgrade. Run both role checks before restarting.

The worker calls `solvio_yield_investigation(uuid)` in the same transaction that saves a finished step and any metered usage. Only its assigned, approved investigation can return to the queue. The function clears the claim timestamp and releases the old lease. A new worker must claim the job before continuing. Neither service gets direct write access to claim times.

## Upgrade existing profiles for workspace scheduling

The worker uses `solvio_claim(integer)` with the configured [workspace limit](architecture.md#workspace-scheduling). The old zero-argument function remains as a profile marker with execution revoked from both logins. The web and worker roles have no direct access to the dispatch table. The expiry function prunes inactive workspace entries.

## Upgrade existing profiles for notifications

The web role uses `solvio_acknowledge` to clear a notification only when the expected run status and author access still match. It has no direct update grant on the timestamp. The worker can set the timestamp on an assigned turn and the expiry function records failures. Migration 0016 initializes alerts only for pending approvals.

## Upgrade existing profiles for search recovery

Only the assigned worker can update the temporary retrieval field. The expiry function releases the old lease in the same transaction that requeues an eligible search. The replacement worker rechecks access. A second interruption fails the run. See [search recovery](search.md#recover-an-interrupted-search) for limits.

## Upgrade existing profiles for search review

The worker releases its lease when it saves a plan for approval. The web role can cancel, or request a fresh claim through `solvio_approve_search` within 24 hours of the original claim. It cannot write the plan or claim time directly. The web role can call `solvio_revise_followup` for a matching, unexpired adaptive review. This changes the two terms and query preview, preserves the original terms and rotates the review ID. Approval remains a separate operation. Model and source revocation triggers cover pending decisions. The worker sweep also closes expired plans.

## Upgrade existing profiles for chat holds

The two delete triggers check the current lab hold for individual turns and whole conversations. They also protect the cleanup function. The [daily cleanup command](retention.md#deployment) uses the web role and binds each authorized lab and its active owner for one transaction. Never grant it the migration or inference worker role.

## Upgrade existing profiles for retention

The web login can call `solvio_retention` for the active owner of the bound lab with the configured UTC cutoff. The function checks eligibility and the batch fingerprint before deleting. It exposes counts and a digest and gives the web login no additional access to private chat rows. The service validates the signed preview and typed confirmation, then records the result in the same transaction. Keep the service clocks synchronized. The worker has no execution grant.

## Install or upgrade a dedicated staging database

For an existing installation of `workspace.sql`, skip that script and apply `research.sql`, `search.sql`, `usage.sql`, `budget.sql`, `retention.sql`, `holds.sql`, `checkpoints.sql`, `recovery.sql`, `notifications.sql`, `queue.sql`, `investigations.sql`, `analysis.sql`, `adaptive.sql`, `followup.sql`, `datasets.sql`, `artifacts.sql`, `evidence.sql`, `study_review.sql`, `screening.sql`, `branding.sql`, `templates.sql`, `watches.sql`, `watch_digests.sql`, `reviewer.sql`, `screening_rounds.sql`, `project_collaboration.sql`, `screening_batches.sql`, `cohort_assessments.sql`, `screening_conflicts.sql`, `multi_step.sql`, `trial_assessments.sql`, `execution_policy.sql`, `runner_events.sql`, `library.sql`, `study_releases.sql` and `generated_code.sql` in order. Use the same migration owner. Keep application code, worker and database profile on the same release.

1. Pause submissions, drain the queue, stop both services and take a restorable backup. The second script refuses to run if any turn is still running, including unclaimed jobs. Use a dedicated database with the Solvio tables in `public`. Use a dedicated, unprivileged migration owner with schema creation rights in `public`. Keep the schema writable only by trusted administrators. The installer rejects a migration owner with superuser, row security bypass, replication, role creation or database creation privileges. With the owner's `DATABASE_URL`, run `uv run manage.py migrate --noinput`.
2. Have the database administrator provision fresh login roles named `solvio_web` and `solvio_worker`. Use managed credentials and distinct secrets. Neither role should own objects, belong to other roles, have database or schema creation rights, or have existing grants on application tables. Allow connection to this database only. Check inherited PUBLIC grants. The installer rejects privileged roles, schema creation rights and existing policies on the protected tables.
3. As the migration owner, apply each required script in order through a configured libpq service. Replace the example service name with your own. Each script runs in its own transaction.

```sh
# First installation only
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/workspace.sql

# First installation or upgrade from workspace.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/research.sql

# First installation or upgrade from research.sql after migration 0009
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/search.sql

# First installation or upgrade from search.sql after migration 0010
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/usage.sql

# First installation or upgrade from usage.sql after migration 0011
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/budget.sql

# First installation or upgrade from budget.sql after migration 0012
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/retention.sql

# First installation or upgrade from retention.sql after migration 0013
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/holds.sql
# First installation or upgrade from holds.sql after migration 0014
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/checkpoints.sql

# First installation or upgrade from checkpoints.sql after migration 0015
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/recovery.sql

# First installation or upgrade from recovery.sql after migration 0016
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/notifications.sql
# First installation or upgrade from notifications.sql after migration 0017
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/queue.sql

# First installation or upgrade from queue.sql after migration 0017
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/investigations.sql

# First installation or upgrade from investigations.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/analysis.sql

# First installation or upgrade from analysis.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/adaptive.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/followup.sql
# First installation or upgrade from followup.sql after migration 0018
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/datasets.sql
# First installation or upgrade from datasets.sql after migration 0019
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/artifacts.sql
# First installation or upgrade from artifacts.sql after migration 0020
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/evidence.sql
# First installation or upgrade from evidence.sql with the queue drained
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/study_review.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/screening.sql
# First installation or upgrade from screening.sql after migration 0021
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/branding.sql
# First installation or upgrade from branding.sql after migration 0022
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/templates.sql
# First installation or upgrade from templates.sql after migration 0023
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/watches.sql
# First installation or upgrade from watches.sql after migration 0024
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/watch_digests.sql
# First installation or upgrade from watch_digests.sql after migration 0025
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/reviewer.sql
# First installation or upgrade from reviewer.sql after migration 0026
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/screening_rounds.sql
# First installation or upgrade from screening_rounds.sql after migration 0027
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/project_collaboration.sql
# First installation or upgrade from project_collaboration.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/screening_batches.sql
# First installation or upgrade from screening_batches.sql after migration 0028
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/cohort_assessments.sql
# First installation or upgrade from cohort_assessments.sql after migration 0029
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/screening_conflicts.sql
# First installation or upgrade from screening_conflicts.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/multi_step.sql
# First installation or upgrade from multi_step.sql after migration 0030
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/trial_assessments.sql
# First installation or upgrade from trial_assessments.sql after migration 0032
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/execution_policy.sql
# First installation or upgrade from execution_policy.sql after migration 0033
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/runner_events.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/library.sql
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/study_releases.sql
# First installation or upgrade from study_releases.sql after migration 0050
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/generated_code.sql
```

4. Set `SOLVIO_INLINE_WORKER=0` in both services. Supply each process its own `DATABASE_URL` for the same database. Keep credentials separate. Run the appropriate check as a startup condition in each service environment.

```sh
# Web environment, using solvio_web
uv run manage.py check_db_role web && uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log

# Worker environment, using solvio_worker
uv run manage.py check_db_role worker && uv run manage.py worker
```

The checks inspect the login, selected privileges, policy names, target role, active forced row security, queue permissions and lifecycle triggers. They do not verify SQL expression equivalence. Review the policy definitions and test the deployment with separate accounts. Follow the [HTTPS deployment guidance](architecture.md) and keep the profile limited to public data.

## Upgrade existing profiles for OIDC

When upgrading a database that already has workspace policies from before migration `0008_oidc_identities`, first migrate with the migration owner. Then run this grant once as that owner, even for a local-only deployment. Django checks dependent identity records during guest account cleanup. New installations include the grant in `workspace.sql`.

```sql
GRANT SELECT, INSERT, DELETE ON public.solvio_oidcidentity TO solvio_web;
```

Run both role checks again. The worker must have no access to this table.

## Cross-account maintenance

A lab revision triggers a database check of running jobs against current memberships, project access and model policy. Removing a project clears its chat links while retaining historical project IDs. These operations need access to rows hidden from the lab owner. The migration owner has explicit policies on conversations and turns for these operations and queue functions. The [security definer functions](https://www.postgresql.org/docs/current/sql-createfunction.html#SQL-CREATEFUNCTION-SECURITY) use a fixed search path with temporary objects last and revoke default public execution. Protect the migration credentials accordingly.

## Maintenance

[Forced row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) also applies to ordinary table owners. Superuser and bypass roles can see through it. Keep those credentials out of services. An unscoped administrative query can return zero protected records. Deactivate accounts for offboarding. Deleting users with private materials through Django admin can fail on foreign keys. Plan data migrations, permanent account deletion, backups and restore tests with an authorized database administrator who can verify all rows.

Review table grants after every schema change. Repeat both role checks and exercise revocation through the actual connection pool before resuming traffic. If initial staging validation fails, keep services stopped and restore the preinstallation snapshot before reverting configuration. Never work around a failing check by running the application with migration credentials.
