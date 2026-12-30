# Install Solvio

Start with a single machine, SQLite and local accounts. Use Solvio for public, non-sensitive material. Keep the development service on loopback. Review outbound data flows and institutional requirements before considering a shared installation.

For personal and project files, [configure private filesystem or S3-compatible storage](data-library.md#configure-storage). Include both metadata and stored files in backups.

## Run locally

Install Git, uv and Node.js 22.12 or later with npm. To ask questions you also need [access to one model](#choose-a-model), from any supported provider. The built-in sample analysis works without a model.

```sh
git clone https://github.com/robert-mcdermott/solvio.git
cd solvio
uv sync --locked
npm ci --prefix frontend
npm run build --prefix frontend
uv run manage.py migrate
uv run manage.py check
```

[Choose a model](#choose-a-model), then start Solvio:

```sh
uv run solvio
```

Open [Solvio on this computer](http://127.0.0.1:8430). Try the [oncology example](research.md#check-the-inputs) and confirm that 13 of 16 synthetic participants appear in the plot. Test model access separately with a short **No search** question using public information.

`uv run solvio` starts everything that Solvio needs on your own computer. Keep the terminal open while you use it, and press Ctrl+C to stop. From then on, this is the only command you need.

- **With workers.** If you [added servers over SSH](workers.md#where-to-run-the-command), use `uv run solvio --workers` to connect them too.
- **Another port.** Add `--port 8440`, for example.
- **On a shared server.** Run [each part as a separate service](architecture.md#running-separate-processes) instead.

## Choose a model

Solvio needs one model to answer questions. Choose the provider that you or your organization already use. **You need Ollama only for models that run through Ollama**, such as `ergo:cloud`, Kimi, DeepSeek or a model on your own hardware.

| Provider | What you need | Runs |
| --- | --- | --- |
| Anthropic | An API key | In the provider’s cloud |
| OpenAI | An API key | In the provider’s cloud |
| AWS Bedrock | AWS credentials with access to the model | In your AWS region or those its inference profile covers |
| Ollama | The Ollama app. Sign in to use its cloud models. | In Ollama’s cloud, or on your own hardware |
| OpenAI-compatible service | Its address, and a key if it asks for one | Wherever the service runs |

Create a file named `.env` in the Solvio folder with the lines for **one** provider. Git ignores this file. Keep the key private.

**Anthropic**

```dotenv
SOLVIO_PROVIDER=anthropic
SOLVIO_MODEL=claude-haiku-5-5
SOLVIO_API_KEY=your-key
```

**OpenAI**

```dotenv
SOLVIO_PROVIDER=openai
SOLVIO_MODEL=gpt-6.2-sol
SOLVIO_API_KEY=your-key
```

**AWS Bedrock.** Solvio uses the AWS credentials already set up on this computer, for example with `aws configure`. Check in AWS which models your account can use in your region.

```dotenv
SOLVIO_PROVIDER=bedrock
SOLVIO_MODEL=us.anthropic.claude-haiku-5-5
AWS_REGION=us-west-2
```

To use a named AWS profile, add `AWS_PROFILE=your-profile`. If the profile signs in through your organization, run `aws sso login --profile your-profile` first, and again when the sign-in expires.

**Ollama.** Start the Ollama app, sign in for cloud models and run `ollama pull ergo:cloud`. This is what Solvio uses if you set nothing, so these lines are optional.

```dotenv
SOLVIO_PROVIDER=ollama
SOLVIO_MODEL=ergo:cloud
```

To run a model on your own hardware, use the name of a model that you installed in Ollama instead. The machine needs enough memory for it.

**OpenAI-compatible service**

```dotenv
SOLVIO_PROVIDER=openai
SOLVIO_BASE_URL=https://inference.example.org/v1
SOLVIO_MODEL=your-model
SOLVIO_API_KEY=your-key
```

Restart Solvio after you change `.env`. The model’s name appears above the chat.

### Offer more than one model

The model above is the default. You can add others and choose between them in the toolbar.

List their names in `.env`, separated by commas, for any of these providers:

```dotenv
ANTHROPIC_API_KEY=your-key
SOLVIO_ANTHROPIC_MODELS=claude-haiku-5-5,claude-sonnet-5-5

OPENAI_API_KEY=your-key
SOLVIO_OPENAI_MODELS=gpt-6.2-sol

AWS_REGION=us-west-2
SOLVIO_BEDROCK_MODELS=us.anthropic.claude-haiku-5-5,us.anthropic.claude-sonnet-5-5
```

Added Claude and OpenAI models take their keys from `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`, while the default model uses `SOLVIO_API_KEY`. Bedrock models use your AWS credentials.

To add Ollama models or OpenAI-compatible services, or to set reasoning levels, prices or a region for one model, use a [models file](models.md#configure-multiple-providers). Most installations don’t need one.

[The environment example](../.env.example) lists every setting. To rule out models on this machine, set `SOLVIO_CLOUD_ONLY=1`. Ollama’s cloud models still go through the Ollama app.

[Models and reasoning](models.md) explains the settings of each provider. Use the toolbar to select a configured model and supported reasoning level. Restart both web and worker processes after configuration changes. [Configure retrieval](search.md#configure-retrieval) separately to control public database requests.

## Accounts and labs

Local sign-in works without an identity provider. Development enables guests and self-registration by default. Use `uv run manage.py createsuperuser` for the first administrator, then open [the local admin](http://127.0.0.1:8430/admin/). Production defaults to administrator-created accounts. [OpenID Connect](oidc.md) and [Entra ID](entra.md) are optional. They have been tested with simulated providers only, so check yours on a staging server first.

Review [lab roles and policies](architecture.md#labs-and-access), [activity](activity.md) and [retention](retention.md) before inviting anyone. A self-hosted installation can still send prompts, excerpts, attachments or search terms to external services.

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

The branding settings and logo files are part of the database backup. For installations using restricted PostgreSQL roles, `branding.sql` must be [installed](postgres.md#install-or-upgrade-a-dedicated-staging-database) before the web service starts.

## Database and workers

Development stores the SQLite database and generated secret in `.solvio/`. For PostgreSQL, create the target database, configure `DATABASE_URL` and run migrations against it. Changing the URL does not move existing data. The [restricted database profile](postgres.md) has additional setup and upgrade steps.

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

Look for three `"verified": true` results for visits, scatter and bootstrap. To [check regressions and comparisons in R](bootstrap-pilot.md#add-base-r), add `--build-arg WITH_R=1` to the build. [AnnData inspection](anndata.md#enable-data-chat) has a separate check using a public or synthetic file.

### Build with rootless Docker on Linux

For visits, scatter and bootstrap, [rootless Docker](execution-portability.md#rootless-docker) uses the same build context. Check the socket, controller and isolation requirements there first. This path hasn’t been verified against a real Linux Docker daemon. AnnData and the optional Seaborn image builder require Podman.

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

1. Record the running commit and configuration. Stop new submissions, let jobs finish or pause them, and stop the web and worker processes.
2. For SQLite, back up the stopped installation’s `.solvio/` directory and protect it like the research data. For PostgreSQL, take a database backup using your deployment’s backup process. If you use [separate file storage](data-library.md#configure-storage), back that up too. Keep configuration and secrets separately protected. Test a restore on an isolated instance.
3. Read the notes below for every release between yours and the target. Update the checkout, repeat the dependency, build, migration and check commands [above](#run-locally), then restart the services. Verify sign-in and a sample calculation before reopening access.
4. If rollback is necessary, restore the matching database backup, application version and configuration together. A source checkout alone cannot reverse a database migration.

Existing chats, projects, saved methods and research tasks stay as they are. [Saved analyses](chat-analysis.md#save-to-a-project) include full tables in the database, so allow for them in the size of your backups.

### After every upgrade

- **Local analysis runners.** If you use them, [rebuild the shared image](#build-with-rootless-podman) and any [Seaborn extension](analysis-environments.md) from the new checkout, configure the new image IDs and restart the runners. The runner checks the exact lockfile, which changes with every release. Browser-only analysis needs no image.
- **Workers.** Open the Workers page. If a worker needs an update, the page [shows the command](workers.md#look-after-your-workers). Workers that were set up by hand keep working if their images were built from v0.8.0 or later. If they are older, [replace the images](workers.md#replace-an-image).

### From v0.8.0 or later

Migrations 0051 to 0053 are the only database changes. None of these releases needs a new setting. Apply the notes for every release newer than yours.

| Release | What to check |
| --- | --- |
| v0.16.0 | Run migration 0053. Your workers keep working and appear on the new [Workers page](workers.md). The build script now calls the `worker` image `builtin`. The old name still works. |
| v0.15.0 | Run migration 0052. With the [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile), also apply `study_records.sql`. In a project, the approval card now offers to [use earlier answers](chat-analysis.md#continue-a-study-over-several-chats). Chats that are already in a project count from the start. |
| v0.14.0 | Run migration 0051. A research task can use up to three job slots. If people wait too long, [adjust the number of slots](architecture.md#workspace-scheduling) or [add a worker](workers.md#add-a-worker). Reports written before the upgrade have no certainty rating or chart. You can download them as Word or PDF. |
| v0.13.0 | Attach a file again to have it checked for [problems in the data](generated-analysis.md#problems-in-the-data). |
| v0.12.0 | With the checkbox on the approval card, research tasks can send names, such as genes and drugs, to [eight databases besides PubMed](chat-analysis.md#look-up-genes-drugs-trials-and-datasets). If your server or a lab shouldn’t reach some of them, [limit the services](search.md#configure-retrieval). |
| v0.11.0 | Files for generated code can be up to 50 MB together. If a proxy in front of Solvio limits the size of requests, raise its limit. |
| v0.10.0 | When a model writes a program and can see images, it also receives up to four of the figures that the program drew. The approval card says so. To keep figures back, [turn this off for a model](models.md#models-that-can-see-figures). |

### From before v0.8.0

Run all migrations. On restricted PostgreSQL, also apply every [policy script](postgres.md#upgrade-an-older-profile) that your profile lacks. Without the scripts for v0.8.0, deleting a chat or signing in from a guest session fails.

- **Data library.** Files are stored under `.solvio/` unless you [configure private or S3-compatible storage](data-library.md#configure-storage). Add that storage to your backups.
- **Generated code.** It needs a [worker](workers.md#add-a-worker). It stays off until you add one, and then appears for everyone who is signed in.
- **Pipelines.** Every lab starts with no approved pipeline configurations. Review the [additional grants](postgres.md#optional-features) for any project pilot that you enable.

## Troubleshoot

- **No interface or old assets.** Rebuild the frontend from the repository root and reload the page.
- **Chat stays queued.** Check that the separate worker is running when inline work is disabled. Confirm the services use the same database.
- **Model unavailable.** Check the provider, model name and key in `.env`. A default model needs its key in `SOLVIO_API_KEY`. For Ollama, check that the app is running and signed in. Review [machine policy](models.md#machine-policy) if a local route is missing.
- **No public results.** Inspect Search history for disabled services, failed requests or a query that matched no records. Use [the search guide](search.md#interpret-a-search) to distinguish them.
