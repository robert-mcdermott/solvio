# Install Solvio

Start with a single machine, SQLite and local accounts. The local research preview is for public, non-sensitive material. Keep the development service on loopback. Review outbound data flows and institutional requirements before considering a shared installation.

For personal and project files, [configure private filesystem or S3-compatible storage](data-library.md#configure-storage). Include both metadata and stored files in backups.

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

Open [Solvio on this computer](http://127.0.0.1:8430). Try the [oncology example](research.md#check-the-inputs) and confirm that 13 of 16 synthetic participants appear in the plot. Test model access separately with a short **No search** question using public information.

## Configure providers

Copy [the environment example](../.env.example) to `.env` and edit only the settings you need. Keep credentials out of version control. To use only cloud models on a small development machine, set `SOLVIO_CLOUD_ONLY=1`. This still requires the local gateway for Ollama.

[Models and reasoning](models.md) covers Ollama, OpenAI-compatible endpoints, Anthropic and AWS Bedrock. Use the toolbar to select a configured model and supported reasoning level. Restart both web and worker processes after configuration changes. [Configure retrieval](search.md#configure-retrieval) separately to control public database requests.

## Accounts and labs

Local sign-in works without an identity provider. Development enables guests and self-registration by default. Use `uv run manage.py createsuperuser` for the first administrator, then open [the local admin](http://127.0.0.1:8430/admin/). Production defaults to administrator-created accounts. [OpenID Connect](oidc.md) and [Entra ID](entra.md) are optional. Live identity-provider testing is pending.

Review [lab roles and policies](architecture.md#lab-preview), [activity](activity.md) and [retention](retention.md) before inviting anyone. A self-hosted installation can still send prompts, excerpts, attachments or search terms to external services.

Staff can open **Administration** from the account menu in the sidebar. The console at `/admin/` shows the records that their account may manage, including users and groups. Lab owners manage membership and research policies in **Workspaces**. That role alone does not grant access to the deployment console. For local Nextflow pilots, superusers can open **Account → Runner dashboard** to [inspect availability, resource use and blocked launches](hpc-testing.md#monitor-runners-and-launch-decisions). Use [Workspaces → Pipelines](hpc-testing.md#review-a-pipeline-configuration) to review exact pipeline configurations for a lab.

## Workspace appearance

Open **Appearance** near the bottom of the sidebar. **System** follows the computer’s display setting. Choose **Light** or **Dark** to keep one mode throughout the day. Select **Cobalt**, **Violet**, **Copper** or **Solvio teal**, or choose **Default** to follow your organization’s palette.

These choices apply to tabs sharing this browser profile on the same site. They persist across sign-ins on a shared computer when browser storage is available. Publication figures and printable briefs keep their export colors.

## Organization branding

Sign in as a superuser and open **Appearance → Organization branding** or **Administration → Organization branding**. This changes the public workspace identity for the entire deployment, including the sign-in view. All labs share it.

1. Enter a public organization name and choose the default palette. Leave the name blank to use Solvio.
2. Optionally enter separate six-digit hex accents for light and dark backgrounds. The preview checks each against a tinted surface. Each accent needs a contrast ratio of at least 4.5 to 1. Clear an override to use the palette color.
3. Upload a horizontal wordmark for each background, or use one for both. Use a still PNG, JPEG or WebP up to 2 MiB and 2400 × 1200 pixels. Solvio stores a PNG up to 640 × 160 pixels. Check that lettering on transparent logos stays legible in both previews.
4. **Save** and reload the workspace. Choose **Default** to see the organization colors if you previously picked a palette. A wordmark replaces the sidebar name. The organization name remains in the tab title and image description.

The branding settings and logo files are part of the database backup. For installations using restricted PostgreSQL roles, apply the [branding upgrade](postgres.md#upgrade-for-organization-branding) before starting the updated web service.

## Database and workers

Development stores the SQLite database and generated secret in `.solvio/`. For PostgreSQL, create the target database, configure `DATABASE_URL` and run migrations against it. Changing the URL does not move existing data. The [restricted database profile](postgres.md) has additional staged setup and upgrade steps.

The web process runs a worker by default in development. For [separate processes](architecture.md#running-separate-processes), set `SOLVIO_INLINE_WORKER=0` and start `uv run manage.py worker` alongside the web service. Use the same database, session secret and model configuration. Read the [deployment notes](architecture.md#deployment) before exposing the service.

## Optional Python runners

Browser calculations work without a container. For optional Python pilots, an administrator builds **one shared analysis image** from the repository's [Containerfile](../deploy/analysis/Containerfile). This is the Dockerfile for both engines. It uses a pinned base and installs the [analysis dependencies](../deploy/analysis/pyproject.toml) from a frozen uv lockfile. The model and web service cannot build images or install packages.

Use a trusted checkout, public or synthetic data and a single-user loopback installation. Leave these pilots disabled on shared servers. The build may use the network. Each analysis runs offline in a fresh container. The runner uses an immutable image ID. Keep engine access in the runner process and out of the web service and containers.

### Build with rootless Podman

From the repository root after local setup, choose a trusted **local** rootless connection from `podman system connection list`. Replace `podman-machine` below with its name. On Linux with local rootless Podman, omit `--connection podman-machine` if the default engine is correct.

```sh
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-analysis:dev deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-analysis:dev)
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m benchmarks.containers --connection podman-machine --image "$image_id"
```

Look for three `"verified": true` results for visits, scatter and bootstrap. [AnnData inspection](anndata.md#enable-data-chat) has a separate check using a public or synthetic file.

### Build with rootless Docker on Linux

For visits, scatter and bootstrap, the [Docker preview](execution-portability.md#rootless-docker) uses the same build context. Check the socket, controller and isolation requirements there first. Verification against a real Linux Docker daemon is pending. AnnData and the optional Seaborn image builder require Podman.

```sh
socket="${XDG_RUNTIME_DIR:?Set XDG_RUNTIME_DIR}/docker.sock"
docker --host "unix://$socket" build --file deploy/analysis/Containerfile --tag solvio-analysis:dev deploy/analysis
id=$(docker --host "unix://$socket" image inspect --format '{{.Id}}' solvio-analysis:dev)
image_id=${id#sha256:}
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m benchmarks.containers --docker-socket "$socket" --image "$image_id"
```

### Enable a pilot

Building the image does not start a service. Keep the shell with `image_id` open. Start a separate runner for each desired pilot. Restart the web service with the corresponding environment variables set to `1`, then refresh the personal workspace. The individual guides use different example tags for the same base recipe. Reuse the verified image ID from this checkout.

| Pilot | Runner module and options in addition to the engine and image ID | Web flag |
| --- | --- | --- |
| [AnnData](anndata.md#enable-data-chat) and [library summaries, Excel and statistical models](data-library.md#run-from-storage) | `solvio.inspect_anndata --serve` | `SOLVIO_ANNDATA_PILOT` |
| [Bootstrap](bootstrap-pilot.md) | `solvio.podman_runner --bootstrap` | `SOLVIO_BOOTSTRAP_PILOT` |
| [3D scatter](scatter-pilot.md) | `solvio.podman_runner --scatter` | `SOLVIO_SCATTER_PILOT` |
| [Repeated visits](visit-pilot.md) | `solvio.podman_runner` | `SOLVIO_VISIT_PILOT` |

For the [optional histogram environment](analysis-environments.md#build-once), review and approve the additional build separately. After changing the bundle or lockfile, let existing jobs finish, rebuild, rerun the checks and restart the runners with the new ID. If a pilot is missing, check the runner terminal, web flag, personal workspace and loopback address.

## Testing pipelines before cluster access

Solvio requires no cluster account. To evaluate pipeline recovery, follow the [Nextflow and Slurm developer guide](hpc-testing.md). It uses the optional Seaborn image and a disposable single-node scheduler in Podman. The command-line tests use synthetic data. An [optional chat pilot](hpc-testing.md#launch-the-synthetic-workflow-from-chat) supports one synthetic launch per runner startup by default. A local superuser and the runner operator can [allow repeat runs](hpc-testing.md#configure-repeat-runs). It requires the separate `deploy.nextflow.runner` process. Set `SOLVIO_NEXTFLOW_PILOT_USER_ID` to the designated local account’s numeric ID on the web service and worker. Leave it unset on shared systems. No institutional scheduler is connected.

For your own public numeric column, [enable project measurements](hpc-testing.md#enable-the-measurement-runner) with a separate offline Nextflow service. Set `SOLVIO_MEASUREMENT_USER_ID` on web and worker. An optional `SOLVIO_MEASUREMENT_LAB_ID` restricts the account to that lab instead of personal projects. The default is review only. Project members can download saved inputs, so include them in backup and retention planning.

## Back up and upgrade

**Upgrading from v0.13.0 to v0.14.0.** There is one new migration, 0051. There are no new settings or PostgreSQL scripts. Let research tasks finish or pause them, and stop the services. Then update the checkout, repeat the dependency, build and migration commands above, and restart. Existing chats, saved methods and research tasks stay as they are.

- **Reports written before the upgrade.** They keep their text, without a certainty or a chart. You can download them as Word or PDF.
- **More work at once.** A research task can use up to three job slots. If other people wait longer than before, [adjust the number of slots](architecture.md#workspace-scheduling) or add a [second agent](lab-compute.md#solvio-remote-workers).
- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.14.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0.

**Upgrading from v0.12.0 to v0.13.0.** There are no new migrations, settings or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are.

- **Files attached before the upgrade.** Attach a file again to have it checked for [problems in the data](generated-analysis.md#problems-in-the-data).
- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.13.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0.

**Upgrading from v0.11.0 to v0.12.0.** There are no new migrations, settings or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are. Reports written before the upgrade stay uncorrected.

- **Public databases in research tasks.** Research tasks could only search PubMed. With the same checkbox on the approval card, they can now also send names, such as genes and drugs, to [eight more databases](chat-analysis.md#look-up-genes-drugs-trials-and-datasets). If your server or a lab shouldn’t reach some of them, [limit the services](search.md#configure-retrieval).
- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.12.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0.

**Upgrading from v0.10.1 to v0.11.0.** There are no new migrations, settings or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are.

- **Larger files.** Uploads can now be up to 50 MB. If a proxy in front of Solvio limits the size of requests, raise its limit.
- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.11.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0.

**Upgrading from v0.10.0 to v0.10.1.** There are no new migrations, settings or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are.

- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.10.1 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0.

**Upgrading from v0.9.0 to v0.10.0.** There are no new migrations or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are.

- **Figures now go to the model.** When a model writes a program and can see images, it also receives up to four of the figures that the program drew. The approval card says so. To keep figures back, [turn this off for a model](models.md#models-that-can-see-figures).
- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.10.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images. They haven’t changed since v0.8.0. If the image for generated code is older than that, [rebuild it](lab-compute.md#build-the-worker-images).

**Upgrading from v0.8.0 to v0.9.0.** There are no new migrations or PostgreSQL scripts. Update the checkout, repeat the dependency and build commands above, and restart the services. Existing chats, saved methods and research tasks stay as they are.

- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.9.0 checkout, then configure the new image IDs. Only the version number changed, but the runner checks the exact lockfile.
- **Remote workers.** Keep the agent and both images from v0.8.0. If the image for generated code is older than that, [rebuild it](lab-compute.md#build-the-worker-images) to get UMAP and the sequencing methods.

**Upgrading from alpha.4 to v0.8.0.** Run the 16 migrations from `0035_research_library` through `0050_lab_methods`. They add tables for the data library, project computations, remote workers, study releases and generated analyses. Existing chats and projects stay as they are.

- **Data library.** Files are stored under `.solvio/` unless you [configure private or S3-compatible storage](data-library.md#configure-storage). Add that storage to your backups.
- **Restricted PostgreSQL.** Apply `library.sql`, `study_releases.sql` and `generated_code.sql` [in that order](postgres.md#upgrade-to-v080). Without them, deleting a chat or signing in from a guest session fails.
- **Local analysis runners.** [Rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the v0.8.0 checkout, then configure the new image IDs. The runner checks the exact lockfile.
- **Generated code.** It needs a [worker with its own image](lab-compute.md#allow-generated-code-on-a-worker). It stays off until you set one up, and then appears for everyone who is signed in.
- **Workers from a development build.** Rebuild both images and the Go agent from v0.8.0, then update the image IDs in the worker policy.

**Upgrading from alpha.3 to alpha.4.** Run migrations `0031_pipeline_policy` for lab approvals, `0032_pipeline_execution_policy` for local runner controls, `0033_runner_events` for operational history and `0034_measurement_runner` for the project measurement event category. Restart any local runner processes after upgrading. Apply these migrations with the migration step below on SQLite or PostgreSQL. All labs start with zero approved configurations. Restricted PostgreSQL deployments must also [update the web and worker grants](postgres.md#upgrade-for-runner-controls). Review the additional grants for any enabled project pilots.

If you use the optional local analysis runners, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the alpha.4 checkout. The runner checks the exact lockfile. Configure the new image IDs before restarting. Browser-only analysis needs no image.

**Upgrading from alpha.2 to alpha.3.** No new Django migration or PostgreSQL policy script is required for this update. If you use the optional local runners, finish pending jobs and save important exports first. [Rebuild the shared analysis image](#build-with-rootless-podman) from the alpha.3 checkout because the runner checks the exact lockfile. Rebuild the [Seaborn extension](analysis-environments.md) if installed and restart the runners with the new image IDs. The bootstrap runner updates its private queue on startup. Browser-only analysis needs no image.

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
