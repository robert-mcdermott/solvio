# Install Solvio

Start with a single machine, SQLite and local accounts. The local research preview is for public, non-sensitive material. Keep the development service on loopback. Review outbound data flows and institutional requirements before considering a shared installation.

## Run locally

Install Git, uv and Node.js 22.12 or later with npm. For the default model, start Ollama and sign in for cloud access. If needed, run `ollama pull ergo:cloud`. The default model uses cloud inference through the local Ollama service. The built-in sample analysis works without a model.

```sh
git clone https://github.com/robert-mcdermott/solvio.git
cd solvio
uv sync --locked
npm ci --prefix frontend
npm run build --prefix frontend
uv run manage.py migrate
uv run manage.py check
uv run uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log
```

Open [Solvio on this computer](http://127.0.0.1:8430). Try the [oncology example](research.md#check-the-inputs) and confirm that 13 of 16 synthetic participants appear in the plot. Test model access separately with a short **Fast chat** question using public information.

## Configure providers

Copy [the environment example](../.env.example) to `.env` and edit only the settings you need. Keep credentials out of version control. To use only cloud models on a small development machine, set `SOLVIO_CLOUD_ONLY=1`. This still requires the local gateway for Ollama.

[Models and reasoning](models.md) covers Ollama, OpenAI-compatible endpoints, Anthropic and AWS Bedrock. Use the toolbar to select a configured model and supported reasoning level. Restart both web and worker processes after configuration changes. [Configure retrieval](search.md#configure-retrieval) separately to control public database requests.

## Accounts and labs

Local sign-in works without an identity provider. Development enables guests and self-registration by default. Use `uv run manage.py createsuperuser` for the first administrator, then open [the local admin](http://127.0.0.1:8430/admin/). Production defaults to administrator-created accounts. [OpenID Connect](oidc.md) and [Entra ID](entra.md) are optional. Live identity-provider testing is pending.

Review [lab roles and policies](architecture.md#lab-preview), [activity](activity.md) and [retention](retention.md) before inviting anyone. A self-hosted installation can still send prompts, excerpts, attachments or search terms to external services.

## Database and workers

Development stores the SQLite database and generated secret in `.solvio/`. For PostgreSQL, create the target database, configure `DATABASE_URL` and run migrations against it. Changing the URL does not move existing data. The [restricted database profile](postgres.md) has additional staged setup and upgrade steps.

The web process runs a worker by default in development. For [separate processes](architecture.md#running-separate-processes), set `SOLVIO_INLINE_WORKER=0` and start `uv run manage.py worker` alongside the web service. Use the same database, session secret and model configuration. Read the [deployment notes](architecture.md#deployment) before exposing the service.

## Optional Python runners

Browser bootstrap calculations work without a container. The [3D scatter pilot](scatter-pilot.md), [bootstrap runner](bootstrap-pilot.md) and [repeated visits pilot](visit-pilot.md) have separate setup steps. These development pilots require explicit approval and an isolated local runner. Leave them disabled on shared servers.

## Back up and upgrade

[Saved analyses](chat-analysis.md#save-to-a-project) include full tables in the database. Include them in backup planning. The optional restricted PostgreSQL profile needs [artifact policies](postgres.md#upgrade-for-saved-analyses) after migration 0019.

1. Record the running commit and configuration. Stop new submissions, let jobs finish and stop the web and worker processes.
2. For SQLite, back up the stopped installation’s `.solvio/` directory and protect it like the research data. For PostgreSQL, take a database backup using your deployment’s backup process. Keep configuration and secrets separately protected. Test a restore on an isolated instance.
3. Review the changes and database policy upgrades for your target revision. Update the checkout, repeat the dependency, build, migration and check commands above, then restart the services. Verify sign-in and a sample calculation before reopening access.
4. If rollback is necessary, restore the matching database backup, application version and configuration together. A source checkout alone cannot reverse a database migration.

## Troubleshoot

- **No interface or old assets.** Rebuild the frontend from the repository root and reload the page.
- **Chat stays queued.** Check that the separate worker is running when inline work is disabled. Confirm the services use the same database.
- **Model unavailable.** Check Ollama sign-in, the configured endpoint and model name. Review [machine policy](models.md#machine-policy) if a local route is missing.
- **No public results.** Inspect Search history for disabled services, failed requests or a query that matched no records. Use [the search guide](search.md#interpret-a-search) to distinguish them.
