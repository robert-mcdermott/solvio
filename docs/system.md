# Install Solvio

Start with a single machine, SQLite and local accounts. Keep the development service on loopback. Solvio is for research, not patient care. Before you use internal data or share an installation, [check where data goes](#use-internal-data).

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

## Use internal data

Solvio runs on your own computers, so you can use it for private pilots and research with data that isn’t public. **It is for research only, not for patient care.** Your organization decides which data may be used, and Solvio doesn’t check this.

These are the ways that information can leave your servers, and how to control each one.

| Where it goes | What is sent | How to control it |
| --- | --- | --- |
| The model | Questions, recent chat, attached text, column names, [pictures](data-library.md#ask-about-a-picture) and the text of [PDFs](data-library.md#ask-about-your-pdfs) that you ask about, the text of PDFs in Files whose papers a search finds, and whatever a [generated program](generated-analysis.md) prints or draws, which can include values from your files. In a research task, also the names, descriptions and column names of other files that could help, unless you turn that off on the approval card | Use a provider account that your organization manages, or a model on your own hardware. The default, `ergo:cloud`, runs in Ollama’s cloud. |
| Public databases and web search | Search words that the model writes from a question or a result, including names such as genes or drugs. Your files are never sent. | Set `SOLVIO_SEARCH_SERVICES=` with nothing after it to turn all of them off, or [allow only some](search.md#allowed-services). Most searches run without asking. To see and approve the words first, turn on [**Review searches**](search.md#review-a-search-plan) for a question, or [require it for a lab](search.md#review-first). |
| NCBI and Europe PMC, for [whole papers](search.md#read-whole-papers) | The PubMed Central IDs of open papers that a search found. The text of each paper then goes to the model with your question. | Turn off **Search options → Read whole papers**, or set `SOLVIO_PAPERS_PER_QUESTION=0` for everyone. For [tables](search.md#compare-papers), set `SOLVIO_PAPERS_PER_COMPARISON=0`. |
| NCBI, cBioPortal and CELLxGENE, for [public datasets](search.md#find-public-datasets) | The numbers of studies that a search found or that someone entered. cBioPortal also receives the names of the genes that you save. The public descriptions of the samples then go to the model with the question. | [Leave out `ncbi`, `cbioportal` or `cellxgene`](search.md#allowed-services), or set `SOLVIO_DATASETS_PER_QUESTION=0` and `SOLVIO_DATASET_MAX_GIB=0`. |
| NCBI or Europe PMC, for [your PDFs](data-library.md#ask-about-your-pdfs) | The DOI of each PDF that you add to Files, to look up its citation and retraction notices. A PDF without a DOI isn’t looked up. | [Leave out PubMed](search.md#allowed-services) for everyone, or for one lab. |
| Workers | The files for each analysis | Use [workers](workers.md) that your organization runs. Files of up to 50 MB are deleted there when a run ends. [Copies of larger files](workers.md#copies-of-large-files) stay until the file is deleted or nobody used it for 14 days. A worker that loses its connection may keep files until someone clears them. |

In [research tasks](chat-analysis.md#research-a-question-in-several-steps), Solvio also holds back file names, column names and codes that it finds only in your files, unless you typed them in your question. It compares names, so it can’t judge whether a topic itself is confidential.

To keep a file off the server, say so in the question, for example “do not upload” or “in my browser”. Solvio then won’t offer to write code, which needs the file on the server and a worker. Calling the data confidential or private doesn’t limit what Solvio offers.

Before others use the installation:

- **Limit who can sign in.** Set `SOLVIO_GUESTS=0` and `SOLVIO_SIGNUPS=0`, or run in production mode, where both are off. Use HTTPS on a shared server.
- **Protect the storage.** Solvio doesn’t encrypt its database or files. Put them, and their backups, on encrypted disks.
- **Tell people what is allowed.** Say which data they may use, and with which models.
- **Ask first about regulated data.** Solvio isn’t certified for rules such as HIPAA. If records can identify people, get approval from your privacy or security office. Use de-identified data where you can.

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

### Read PDFs

The Solvio worker reads the [PDFs in Files](data-library.md#ask-about-your-pdfs). This needs Node.js 22.12 or later on the server while Solvio runs, not only for the build. If Node.js isn’t on the path of the service, set `SOLVIO_NODE` to the program, such as `/opt/node/bin/node`. Without Node.js everything else works, and the Files page says that this server can’t read PDFs yet.

A damaged or hostile PDF could harm the program that opens it. Solvio therefore opens each file in a process of its own. The process can’t use the network, start other programs or read other files of the server. It is stopped after 60 seconds or when it needs more than 1.5 GiB of memory. No analysis worker or container is needed.

## Optional Python runners

Browser calculations work without a container. For optional Python pilots, an administrator builds **one shared analysis image** from the repository's [Containerfile](../deploy/analysis/Containerfile). This is the Dockerfile for both engines. It uses a pinned base and installs the [analysis dependencies](../deploy/analysis/pyproject.toml) from a frozen uv lockfile. The model and web service cannot build images or install packages.

Use a trusted checkout and a single-user loopback installation. Leave these pilots disabled on shared servers. The build may use the network. Each analysis runs offline in a fresh container. The runner uses an immutable image ID. Keep engine access in the runner process and out of the web service and containers.

### Build with rootless Podman

From the repository root after local setup, choose a trusted **local** rootless connection from `podman system connection list`. Replace `podman-machine` below with its name. On Linux with local rootless Podman, omit `--connection podman-machine` if the default engine is correct.

```sh
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-analysis:dev deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-analysis:dev)
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m benchmarks.containers --connection podman-machine --image "$image_id"
```

Look for three `"verified": true` results for visits, scatter and bootstrap. To [check regressions and comparisons in R](bootstrap-pilot.md#add-base-r), add `--build-arg WITH_R=1` to the build. [AnnData inspection](anndata.md#enable-data-chat) has a separate check using a file.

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

For your own numeric column, [enable project measurements](hpc-testing.md#enable-the-measurement-runner) with a separate offline Nextflow service. Set `SOLVIO_MEASUREMENT_USER_ID` on web and worker. An optional `SOLVIO_MEASUREMENT_LAB_ID` restricts the account to that lab instead of personal projects. The default is review only. Project members can download saved inputs, so include them in backup and retention planning.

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

Migrations 0051 to 0062 are the only database changes. None of these releases needs a new setting. Apply the notes for every release newer than yours.

| Release | What to check |
| --- | --- |
| v0.19.0 | Run migrations 0061 and 0062. With the [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile), also apply `public_datasets.sql`. Questions about public datasets now search GEO, cBioPortal and CELLxGENE and read the [sample descriptions of up to 12 studies](search.md#find-public-datasets), with one or two more model calls. Researchers can save a study to Files. When they ask about its values or [repeat a finding on it](chat-analysis.md#repeat-a-finding-on-a-public-study), the model first [proposes the groups](chat-analysis.md#ask-about-a-public-study), with one or two more calls. A repeat also compares the samples of both studies on the web server, which takes a few seconds. The server needs to reach `ftp.ncbi.nlm.nih.gov`, `api.cbioportal.org`, `api.cellxgene.cziscience.com` and `datasets.cellxgene.cziscience.com` over HTTPS. If you set `SOLVIO_SEARCH_SERVICES`, add [`cbioportal` and `cellxgene`](search.md#allowed-services) to use the last two. A lab that approved only some sources has to approve them too. To change the numbers or turn either off, set [`SOLVIO_DATASETS_PER_QUESTION` and `SOLVIO_DATASET_MAX_GIB`](search.md#studies-per-question). The **Workers** page offers an update for programs that models write. Workers from v0.17.0 or v0.18.0 keep working, so this can wait. |
| v0.18.0 | Run migrations 0059 and 0060. With the [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile), also apply `open_papers.sql` and `library_papers.sql`. The Solvio worker now needs Node.js 22.12 or later while it runs, to [read PDFs](#read-pdfs). It reads the PDFs that are already in Files once, in the background. Finish pending searches first, because this release changes how searches are described. Chat questions that search PubMed now read up to six [open papers whole](search.md#read-whole-papers), with one more model call for each. [Research tasks](generated-analysis.md#values-from-papers) do the same in each PubMed step. Researchers can also [compare up to 20 papers](search.md#compare-papers) in a table, with one or two model calls for each. To change these numbers or turn them off, set [`SOLVIO_PAPERS_PER_QUESTION` and `SOLVIO_PAPERS_PER_COMPARISON`](search.md#papers-per-question). A lab that approved only some sources gets this only if it approved PubMed Central. The **Workers** page offers an update for programs that models write. Only the version number changed since v0.17.0, so a v0.17.0 worker can wait. |
| v0.17.0 | Run migrations 0054 to 0058. With the [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile), also apply `file_spaces.sql`. Deleted files can now be restored for 30 days and count toward the space until then. [Set another number of days](data-library.md#configure-storage) if your rules need it. Editors can delete files that they uploaded themselves. Files can have 10 GiB, and the space grows to 20 GiB for a person and 100 GiB for a lab or a project. To keep other limits, [set them](data-library.md#configure-storage) before you restart. Solvio no longer starts with `SOLVIO_LIBRARY_QUOTA_MIB=0`. Run `uv run manage.py check_storage` to test where files are kept. Then [update your workers](workers.md#look-after-your-workers), so that programs can read files over 50 MB and [single-cell data](chat-analysis.md#ask-about-single-cell-data). Until then, they keep working for smaller tables. An updated worker keeps up to 50 GB of [copies of large files](workers.md#copies-of-large-files). In a research task, the model can now see the names, descriptions and column names of other files to [suggest one](chat-analysis.md#research-a-question-in-several-steps). Researchers can turn this off on the approval card. They can also ask about a [picture in Files](data-library.md#ask-about-a-picture), and the provider of the chosen model gets a copy. To prevent this, [turn images off for a model](models.md#models-that-can-see-images). |
| v0.16.0 | Run migration 0053. Your workers keep working and appear on the new [Workers page](workers.md). The build script now calls the `worker` image `builtin`. The old name still works. |
| v0.15.0 | Run migration 0052. With the [restricted PostgreSQL profile](postgres.md#upgrade-an-older-profile), also apply `study_records.sql`. In a project, the approval card now offers to [use earlier answers](chat-analysis.md#continue-a-study-over-several-chats). Chats that are already in a project count from the start. |
| v0.14.0 | Run migration 0051. A research task can use up to three job slots. If people wait too long, [adjust the number of slots](architecture.md#workspace-scheduling) or [add a worker](workers.md#add-a-worker). Reports written before the upgrade have no certainty rating or chart. You can download them as Word or PDF. |
| v0.13.0 | Attach a file again to have it checked for [problems in the data](generated-analysis.md#problems-in-the-data). |
| v0.12.0 | With the checkbox on the approval card, research tasks can send names, such as genes and drugs, to [eight databases besides PubMed](chat-analysis.md#look-up-genes-drugs-trials-and-datasets). If your server or a lab shouldn’t reach some of them, [limit the services](search.md#configure-retrieval). |
| v0.11.0 | Files for generated code can be up to 50 MB together. If a proxy in front of Solvio limits the size of requests, raise its limit. |
| v0.10.0 | When a model writes a program and can see images, it also receives up to four of the figures that the program drew. The approval card says so. To keep figures back, [turn this off for a model](models.md#models-that-can-see-images). |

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
