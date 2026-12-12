# PostgreSQL workspace policies · staging preview

SQLite stays the default. Standard PostgreSQL deployments keep working with the existing application checks. The [optional SQL profile](../deploy/postgres/workspace.sql) is a separate installation after Django migrations. Test it on an isolated staging database with synthetic data.

## What it covers

| Record | Database policy for the web login |
| --- | --- |
| Personal project | Active account, matching owner and explicit personal scope |
| Lab project | Active account and matching lab. The owner always has access. Other members need a current role and, for a restricted project, a grant on that membership. Editors can create and edit. Only the owner can delete. |
| Library record | Requires access to its parent project. Only project editors and owners can add or remove records. |
| Bookmark | Private to the account and selected workspace. Lab bookmarks require current membership or ownership. |

The web service binds the authenticated account and checked workspace inside a short database transaction using [transaction-local settings](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADMIN-SET). Missing scope returns no protected rows. The term suggestion endpoint closes the database transaction before calling the model. Connections must start without session-level `solvio.actor` or `solvio.workspace` values. Use a session or transaction pool, never statement pooling. Verify the actual pooler during staging.

The independent worker reads queued turns, including copied research content and history across workspaces. It can update job state and output. It has no direct access to original project libraries, bookmarks, passwords or web sessions. The web role still controls lab membership and policy, sessions and authentication. Chat and run authorization stays in the application. This release guards against accidental omissions of filters on the protected tables. A compromised web login can change its transaction settings. It is a trusted service credential and must never be issued to researchers.

## Verify without an existing database

From the repository root, run the following on a host supported by the temporary PostgreSQL launcher.

```sh
uv run --no-project --python 3.12 --with pgserver deploy/postgres/verify.py
```

The launcher uses a disposable cluster and runs the probes with the project's uv environment. It checks the cluster directory before creating roles or migrating. The probes use synthetic data, direct service logins and simulated generation. They cover missing scope, connection reuse after commit and rollback, forbidden writes, membership removal, restricted projects, guest cleanup, reader access, a worker job and project deletion. No model or organizational identity provider is required.

## Install once in a dedicated staging database

1. Take a restorable backup and stop both services. Use a dedicated database with the Solvio tables in `public`. Keep the migration owner separate from both service logins. With the owner's `DATABASE_URL`, run `uv run manage.py migrate --noinput`.
2. Have the database administrator provision fresh login roles named `solvio_web` and `solvio_worker`. Use managed credentials and distinct secrets. Neither role should own objects, belong to other roles, have database or schema creation rights, or have existing grants on application tables. Allow connection to this database only. Check inherited PUBLIC grants. The installer rejects privileged roles, schema creation rights and existing policies on the protected tables.
3. As the migration owner, apply the reviewed script through a configured libpq service. Replace the example service name with your own. The script runs in one transaction.

```sh
PGSERVICE=solvio_migrations psql -X -v ON_ERROR_STOP=1 -f deploy/postgres/workspace.sql
```

4. Set `SOLVIO_INLINE_WORKER=0` in both services. Supply each process its own `DATABASE_URL` for the same database. Keep credentials separate. Run the appropriate check as a startup condition in each service environment.

```sh
# Web environment, using solvio_web
uv run manage.py check_db_role web && uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log

# Worker environment, using solvio_worker
uv run manage.py check_db_role worker && uv run manage.py worker
```

The checks inspect the login, selected privileges, policy names, target role and active forced row security. They do not verify SQL expression equivalence. Review the policy definitions and test the deployment with separate accounts. Follow the [HTTPS deployment guidance](architecture.md) and keep the profile limited to public data.

## Maintenance

[Forced row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) also applies to ordinary table owners. Superuser and bypass roles can see through it. Keep those credentials out of services. An unscoped administrative query can return zero protected records. Deactivate accounts for offboarding. Deleting users with private materials through Django admin can fail on foreign keys. Plan data migrations, permanent account deletion, backups and restore tests with an authorized database administrator who can verify all rows.

Review table grants after every schema change. Repeat both role checks and exercise revocation through the actual connection pool before resuming traffic. If initial staging validation fails, keep services stopped and restore the preinstallation snapshot before reverting configuration. Never work around a failing check by running the application with migration credentials.
