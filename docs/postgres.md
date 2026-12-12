# PostgreSQL workspace policies · staging preview

SQLite stays the default. Standard PostgreSQL deployments keep working with the existing application checks. The optional SQL profile has eight stages after Django migrations. [Workspace policies](../deploy/postgres/workspace.sql) protect shared resources. [Research policies](../deploy/postgres/research.sql) protect conversations, runs and lab activity. [Search policies](../deploy/postgres/search.sql) stop private research runs on lab source changes. [Usage policies](../deploy/postgres/usage.sql) protect model accounting. [Budget policies](../deploy/postgres/budget.sql) restrict the worker to updating balance counters for its leased job's lab. [Chat retention](../deploy/postgres/retention.sql) lets an owner review aggregate counts and remove eligible batches through a scoped function. [Chat hold triggers](../deploy/postgres/holds.sql) protect held conversations and their turns from deletion. [Search checkpoints](../deploy/postgres/checkpoints.sql) release paused jobs and restrict requeueing to the chat author. Test the profile on an isolated staging database with synthetic data.

## What it covers

| Record | Database policy for the web login |
| --- | --- |
| Personal project | Active account, matching owner and explicit personal scope |
| Lab project | Active account and matching lab. The owner always has access. Other members need a current role and, for a restricted project, a grant on that membership. Editors can create and edit. Only the owner can delete. |
| Library record | Requires access to its parent project. Only project editors and owners can add or remove records. |
| Bookmark | Private to the account and selected workspace. Lab bookmarks require current membership or ownership. |
| Chat and turns | Only the author in the selected workspace, subject to membership and access to every project used in the chat. The check covers moved chats and retained restrictions for deleted projects. |
| Model usage | Only the active lab owner can read the ledger. Members can record related terms calls in their own lab. The worker inserts usage only for its leased run and cannot read the ledger. |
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

The launcher uses a disposable cluster and runs the probes with the project's uv environment. It checks the cluster directory before creating roles or migrating. The probes use synthetic data, direct service logins and simulated generation. They cover missing scope, connection reuse after commit and rollback, forbidden writes, membership removal, restricted projects, guest cleanup, reader access, an upgrade with an existing chat, two simultaneous claims, stream reads, expired leases, late writes, model policy changes and project deletion. No model or organizational identity provider is required.

## Upgrade existing profiles for search review

If `holds.sql` is installed, pause submissions and scheduled jobs, drain the queue, stop both services and back up the database. Run `uv run manage.py migrate --noinput` through migration 0014 and apply only `deploy/postgres/checkpoints.sql` as the migration owner. Run both role checks before restarting. SQLite and standard PostgreSQL need only the Django migration.

The worker releases its lease when it saves a plan for approval. The web role can cancel, or request a fresh claim through `solvio_approve_search` within 24 hours of the original claim. It cannot write the plan or claim time. Model and source revocation triggers cover pending decisions. The worker sweep also closes expired plans.

## Upgrade existing profiles for chat holds

If `retention.sql` is installed, pause submissions and any scheduled jobs, drain the queue, stop both services and back up the database. Run `uv run manage.py migrate --noinput` through migration 0014 and apply `deploy/postgres/holds.sql` and then `deploy/postgres/checkpoints.sql` as the migration owner. Run both role checks before restarting. For SQLite and standard PostgreSQL, run the Django migration only.

The two delete triggers check the current lab hold for individual turns and whole conversations. They also protect the cleanup function. The [daily cleanup command](retention.md#deployment) uses the web role and binds each authorized lab and its active owner for one transaction. Never grant it the migration or inference worker role.

## Upgrade existing profiles for retention

If `budget.sql` is already installed, pause submissions, drain the queue, stop both services and back up the database. Run `uv run manage.py migrate --noinput` through migration 0014 and apply `deploy/postgres/retention.sql` followed by `deploy/postgres/holds.sql` and then `deploy/postgres/checkpoints.sql` as the migration owner. Run both role checks before restarting the services. SQLite and standard PostgreSQL require only the Django migration.

The web login can call `solvio_retention` for the active owner of the bound lab with the configured UTC cutoff. The function checks eligibility and the batch fingerprint before deleting. It exposes counts and a digest and gives the web login no additional access to private chat rows. The service validates the signed preview and typed confirmation, then records the result in the same transaction. Keep the service clocks synchronized. The worker has no execution grant.

## Upgrade existing profiles for budgets

If `usage.sql` is in place, pause submissions, drain the queue, stop both services and take a backup. As the migration owner run `uv run manage.py migrate --noinput` through migration 0014 and apply `deploy/postgres/budget.sql`, `deploy/postgres/retention.sql` and `deploy/postgres/holds.sql` and then `deploy/postgres/checkpoints.sql` from step 3 below. Run both role checks before restarting, even if no lab enables a budget. SQLite and standard PostgreSQL need only the Django migration.

## Upgrade existing profiles for model usage

For an installation with `search.sql` already applied, pause submissions, drain the queue, stop both services and take a backup. Run Django migrations through 0014 and apply `deploy/postgres/usage.sql`, `deploy/postgres/budget.sql`, `deploy/postgres/retention.sql` and `deploy/postgres/holds.sql` and then `deploy/postgres/checkpoints.sql` as the migration owner. Run both role checks before restoring service. SQLite and standard PostgreSQL deployments only need the Django migration.

## Upgrade existing profiles for lab limits

For a database that already has both workspace and research policies, pause submissions, drain the queue, stop the web and worker services and back up the database. As the migration owner run `uv run manage.py migrate --noinput` and apply `deploy/postgres/search.sql`, `deploy/postgres/usage.sql`, `deploy/postgres/budget.sql`, `deploy/postgres/retention.sql` and `deploy/postgres/holds.sql` and then `deploy/postgres/checkpoints.sql` in order from step 3 below. Check each service role before restarting. The new trigger stops public searches across members without exposing their private content. SQLite and standard PostgreSQL deployments only need the Django migration.

## Install or upgrade a dedicated staging database

For an existing installation of `workspace.sql`, skip that script and apply `research.sql`, `search.sql`, `usage.sql`, `budget.sql`, `retention.sql`, `holds.sql` and `checkpoints.sql` in order. Use the same migration owner. Keep application code, worker and database profile on the same release.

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
