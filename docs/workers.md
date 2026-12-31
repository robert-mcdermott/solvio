# Workers

A worker is a Linux server that runs analyses for Solvio. Your workers do the computing, so the machine that runs Solvio doesn’t have to. Researchers never pick one. Each job goes to a worker that is free.

One worker is enough to start. Add more when people have to wait.

This page is for administrators. (Solvio’s own background process is also called a worker in some logs. It starts with Solvio and needs no setup.)

## Add a worker

You need to be a Solvio administrator. That is an account made with `uv run manage.py createsuperuser`, or one with **Superuser status** under **Administration**.

### Step 1. Open the Workers page

In Solvio, open **Tools → Workers**, or choose **Workers** in the account menu. Then choose **Add a worker**.

### Step 2. Fill in the form

Give the worker a name and say how it reaches Solvio. The other choices suit most people as they are. Then choose **Get the setup command**.

- **Name.** Anyone who is offered generated programs can see it, so choose one that is fine to show.
- **How it reaches this Solvio.** Choose **Over SSH from this computer** if Solvio runs on your own computer, and enter the login that you use with `ssh`. Choose **Directly, at Solvio’s web address** if Solvio has an address that starts with `https://`. See [which one to choose](#where-to-run-the-command).
- **What it runs.** Leave **Generated programs** selected. Add **Built-in lab analyses** only if a lab needs them. See [the difference](#what-a-worker-runs).
- **Limits for each generated program.** Open this to change how much of the server one program may use. The standard limits are 4 CPUs, 8 GB of memory and 10 minutes, and 50 GB for [copies of large files](#copies-of-large-files).

### Step 3. Run the command

The page now shows one command. Copy it and run it where the page says. When the page shows **Ready**, the worker is in use.

The command checks the server, builds what the worker needs, tests it and starts it. The first time takes about 10 to 20 minutes, mostly downloads. The page shows each step as it happens. If something is missing, the command says what to fix. Run the same command again and it continues.

### What the server needs

- Linux, on an Intel, AMD or ARM processor
- Docker or Podman, usable by the account that runs the command
- Python 3.9 or later. Bash, curl, flock and gzip are normally there already.
- About 12 GB of free disk space, more if researchers use [large files](#copies-of-large-files), and internet access while it is being set up

Use an ordinary account. The command never asks for administrator rights and puts everything in one folder, `~/.solvio-worker`. Anyone who can use Docker or Podman on that server may be able to read the data of a running job, so choose a server where that is acceptable.

### Where to run the command

This depends on how the worker reaches Solvio, and the page picks the likely one for you.

| Your Solvio | Choose | Run the command |
| --- | --- | --- |
| Runs on your own computer, at `127.0.0.1` | **Over SSH from this computer** | On your own computer, in the Solvio folder |
| Has a web address that starts with `https://` | **Directly, at Solvio’s web address** | On the worker |

**Over SSH.** You need to be able to sign in to the worker with an SSH key, without typing a password. Try `ssh name@server` first. Keep the command running while you use Solvio. From then on, start Solvio and connect all of its workers together with

```sh
uv run solvio --workers
```

If Solvio is already running, use `uv run manage.py connect_worker` instead.

**Directly.** The worker calls Solvio. Solvio never signs in to the worker, and the worker needs no open port. If other machines trust a certificate from your own organization, the worker has to trust it too. If a proxy stands in front of Solvio, let it pass requests of up to 17 MB to `/api/worker` and keep the `Authorization` header and those that start with `X-Solvio-`.

## What a worker runs

A worker can run two kinds of work. Each has its own *container image*, which is a sealed package with Python, R and the libraries for that work. The setup command builds the ones you choose.

| Choice on the page | Image | What it is for | Do you need it? |
| --- | --- | --- | --- |
| **Generated programs** | `code` | Runs the Python or R that a model writes when someone asks a question in chat | Yes, for most people. It is chosen for you. |
| **Built-in lab analyses** | `builtin` | Runs Solvio’s own analyses, such as survival curves and adjusted models, and checks them in both R and Python | Only for a lab that uses [shared pipelines](lab-compute.md) in its projects |

They are separate because a program that a model wrote should never share an environment with Solvio’s own methods.

- **Generated programs** are offered to every signed-in person as soon as one worker is ready. There is nothing else to turn on. See [who can use them](#who-can-use-generated-programs).
- **Built-in lab analyses** serve the projects of one lab. The page asks which. All workers serve the same lab.

## Look after your workers

The Workers page shows the state of each one.

| State | Meaning |
| --- | --- |
| **Ready** | Connected and free |
| **Running a job** | Connected and busy. A worker runs one job at a time. |
| **Paused** | Connected, and takes no new jobs until you choose **Resume** |
| **Not connected** | Not heard from for a minute. Jobs go to other workers. |
| **Waiting for the setup command** | The command has not been run yet. Its code lasts 24 hours. |
| **Setting up** | The command is running. The current step is shown. |
| **Setup stopped** or **Setup failed** | Run the same command again to continue |

- **Pause** a worker before maintenance. It finishes the job it has.
- **Settings** changes what a worker runs, and how much of the server one program may use. The page then shows a command that applies the change.
- **Update.** After you install a new version of Solvio, the page may say that a worker is out of date and show a command. It builds the new version beside the old one, waits for the current job to finish, then switches over. If the new version fails its tests, the old one stays in use.
- **Set up again** gives you a new command for the same worker, for example after you replace the machine.
- **Remove** stops Solvio from accepting the worker. To delete its files as well, run this on the worker:

  ```sh
  python3 ~/.solvio-worker/setup.py --remove
  ```

Adding, updating or removing a worker needs no restart of Solvio and doesn’t disturb jobs on other workers. Changes appear in the lab’s activity log.

## Copies of large files

Files of up to 50 MB travel with each job and are deleted when it ends. For a larger file from the [library](data-library.md), and for Parquet and `.h5ad` files, the worker fetches a copy and keeps it, so that the next question starts at once.

- **Which files.** Solvio gives a worker only the files of the job it has at that moment. The lab, project and person must still have access.
- **How much.** Up to 50 GB unless you change **Space for files** in the worker’s settings. The worker removes the least recently used copies first, and always leaves 10% of the disk or 10 GiB free, whichever is smaller. Enter 0 to keep none. Large files then need another worker.
- **How long.** A copy goes when someone deletes the file from Files, at the worker’s next contact with Solvio. It stays if the same contents are also saved elsewhere, such as in a lab’s files. Copies that nobody used for 14 days go as well.
- **Where.** In `~/.solvio-worker/state/files`, named by checksum and readable by the worker’s account only. Programs see just the files of their own question. An administrator of that server can read them, so choose a server where that is acceptable.

The first question about a file waits for the transfer. A fast connection between Solvio and its workers helps most here. Later questions prefer a worker that has the file.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| “This account can’t use it” about Docker | Ask an administrator of the server to run `sudo usermod -aG docker YOUR-ACCOUNT`. Sign out, sign in and run the command again. |
| “This setup code was used before or has expired” | Choose **Set up again** or **Get a new setup command** on the page |
| `curl` can’t connect | The worker can’t reach that address. Open the address on the worker, or choose **Over SSH** if Solvio runs on your own computer. |
| The worker stops when you sign out | Ask an administrator of the server to run `sudo loginctl enable-linger YOUR-ACCOUNT` |
| “No worker has room for files this large” in a chat | [Update the worker](#look-after-your-workers) if the page offers it. Otherwise give it more **Space for files** in its settings, or free disk space on that server. |
| “No worker can open single-cell files yet” | [Update the worker](#look-after-your-workers). The new version adds the packages for `.h5ad` files. |
| Installed but not connected | On the worker, run `journalctl --user -u solvio-worker -n 20` to see why |
| “No systemd service manager” | The command prints the line that starts the worker. Keep it running with the tool you normally use. |
| “This machine is already a worker” for another Solvio | Remove that one first, or put `SOLVIO_WORKER_DIR=~/.solvio-worker-2` before `SOLVIO_CODE` to have both |

## Who can use generated programs

Every signed-in person can use them in their own workspace, and lab owners and editors in their labs with a model that the lab has approved. Readers and guests can’t. If no worker has connected for a day, the option disappears until one does.

- **Personal switch.** Anyone can turn the option off or on for themselves under **Tools → Write and run code**.
- **Names are visible.** Everyone who is offered generated programs sees the names of the workers and [whether each is connected](chat-analysis.md#see-which-workers-are-connected). Choose names that are fine to show.
- **Approval.** Researchers approve each question after seeing where their files go. Tell them [which data they may use](system.md#use-internal-data).
- **What leaves the browser.** The files go to Solvio and the worker. The configured model receives the question, column names and types, and whatever the program prints, reports or [draws](generated-analysis.md#figures).
- **Limits.** A question can use five files and four runs of ten minutes. Attached files can have 50 MB in total. [Larger ones](#copies-of-large-files) come from the library. Checking an answer adds up to four more runs. Each person can have three questions in progress at once, across all their chats. When one finishes they can ask another, with no limit on the total. A question that finds no free worker within 30 minutes stops.
- **Research tasks and saved methods.** The same switch and workers cover [research in several steps](chat-analysis.md#research-a-question-in-several-steps) and [saved methods](chat-analysis.md#save-a-method-and-use-it-again). A task runs up to eight steps, at most three of them at the same time, and counts as one question in progress. The limits above apply to each step. Unless the researcher clears **Search public databases when it helps**, public services also receive search terms that the model writes, which can include gene or drug names from the results. They are PubMed, ClinicalTrials.gov, GEO, UniProt, NCBI Gene, Ensembl, Reactome, Open Targets and ChEMBL. They never receive the file.

To offer generated programs only in some workspaces, use a [policy file](#limit-who-can-use-generated-programs).

## How it stays safe

- **One-time code.** The command holds a code that works once and expires after 24 hours. The worker exchanges it for a credential of its own, kept in a file that only its account can read. Solvio stores only a hash.
- **The worker sets its limits.** Its own file names the images and the limits. Solvio sends the job. It can’t choose another image, a folder, a command or higher limits.
- **Containers.** Every program runs in its own container with no network, a read-only system and an unprivileged user. The setup tests this with hostile programs before the worker takes jobs. See [how generated code is contained](code-isolation.md).
- **Stronger isolation.** [gVisor](code-isolation.md#gvisor-strongly-recommended) is strongly recommended and not required. After installing it, add `"runtime": "runsc"` to the `code` section of `~/.solvio-worker/agent.json` and restart the worker with `systemctl --user restart solvio-worker`. Do this again after an update.
- **SSH connections** end at a private socket in the worker’s folder, so other people on that server can’t use them. They carry worker requests only.

A program that outlives its limit is stopped by the container, and by the worker if the container fails to. If a worker loses a run, Solvio reports it and never starts the program again. A run returns up to 20 files and 12 MB from the top level of `out/`. Links, folders and unusual names are listed and left behind. The last 20,000 characters of output and errors are kept.

## Set up a worker by hand

You need this only if the setup command doesn’t suit you: to approve every image by its ID, to limit who can use generated programs, to use a GPU for survival curves, or to run several workers on one server over SSH. Workers set up by hand appear on the Workers page, where you can pause or remove them. They change only on the worker itself.

Both kinds can be used together. The policy file then decides the lab, the version of R and which stored files the built-in analyses may use.

### 1. Build the images

On the worker, from a checkout of the same Solvio release:

```sh
python3 deploy/build_images.py code builtin
install -d -m 700 "$HOME/.config/solvio" "$HOME/.local/bin"
python3 deploy/build_images.py agent --agent "$HOME/.local/bin/solvio-agent"
```

To build the images on several workers from another computer, name each one. This connects with SSH keys, sends the files that Git tracks, builds there and removes the copy.

```sh
uv run deploy/build_images.py code builtin --host USER@NODE --host USER@OTHER
```

The script prints the full ID of each image, and the version of R. An ID belongs to one build, so expect a different one on each worker. The version of R has to be the same on all of them.

- **Checks.** `code` is installed only after the containment check and the method tests pass, and `builtin` only after a survival analysis gives the known answer. To repeat the containment check on its own, run `python3 deploy/code/check_containment.py --image 'sha256:<64 hex digits>'`.
- **Podman.** Add `--engine podman`.
- **Security updates.** Builds reuse earlier downloads. Add `--fresh` to fetch the operating system packages again. Python packages stay at the versions in the lockfiles.
- **Earlier images.** The new image becomes `:local` and the one it replaces becomes `:previous`. If a check fails, `:local` doesn’t change and the failed image is tagged `:new`.

Every worker set up by hand needs the `builtin` image to start.

### 2. Write the policy file

On the Solvio server, save this as a private file with mode 0600, such as `/etc/solvio/workers.json`. Copy the lab’s ID from the end of its address in the browser, after `?lab=`.

```json
{
  "lab": "<lab ID>",
  "public_sources": ["<SHA-256 of an approved data file>"],
  "images": ["sha256:<ID of the builtin image>"],
  "code_images": ["sha256:<ID of the code image>"],
  "r_version": "4.2.2"
}
```

Set `SOLVIO_WORKER_CONFIG=/etc/solvio/workers.json` and `SOLVIO_COMPUTE_LABS=<lab ID>` for the web service, the coordinator and management commands, then restart them. Leave out `code_images` to run built-in analyses only. `public_sources` lists the exact files that built-in analyses may use.

#### Limit who can use generated programs

Add a list of workspaces to the policy file. Solvio rereads the file, so no restart is needed. An empty list turns generated programs off for everyone.

```json
"code_workspaces": ["users", "lab:<lab ID>"]
```

`users` covers every signed-in person’s own workspace, `user:<name>` covers one person and `lab:<lab ID>` covers one lab.

### 3. Register each worker

On the Solvio server, register each worker under its own name:

```sh
uv run manage.py compute_agent register --name worker-a \
  --server https://solvio.example.org --engine docker \
  --image 'sha256:<ID of the builtin image>' \
  --code-image 'sha256:<ID of the code image>' \
  --output /private/path/worker-a.json
```

Move the file to `~/.config/solvio/agent.json` on the worker, with mode 0600, and delete the copy. Never use one file on two workers. Then start the worker:

```sh
"$HOME/.local/bin/solvio-agent" -config "$HOME/.config/solvio/agent.json" \
  -state "$HOME/.local/state/solvio-agent"
```

To keep it running, install [solvio-agent.service](../deploy/worker/solvio-agent.service) in `~/.config/systemd/user/` and run `systemctl --user enable --now solvio-agent`.

- **Limits** are in the `code` section of the worker’s file: `"cpus": 4, "memoryMB": 8192, "seconds": 600`.
- **GPU.** Add `--gpu 0` when registering and `"gpu_min_rows": 12000` to the policy. See [scheduling](lab-compute.md#scheduling-recovery-and-limits) for what it is used for.
- **Several workers on one server.** Give each its own private file and state folder.
- **Listing and revoking.** Use `uv run manage.py compute_agent list` and `uv run manage.py compute_agent revoke --name worker-a`.

### Replace an image

Workers run an image by its ID, never by its tag, so a rebuild changes nothing until you update the settings. The script prints the lines to use.

1. Add the new IDs to the policy file and leave the old ones in place. If the policy also has `stream_images`, `model_images` or `trajectory_images`, add the new `builtin` ID there too.
2. Wait until the worker is idle. For `code`, put the new ID in the worker’s private file and restart it. For `builtin`, revoke the worker and register it again, because a registration is tied to one image.
3. When every worker has moved, remove the old IDs.

### Run a program from the command line

Lab owners and editors can submit a program without chat. Its input files must be listed in `public_sources`, if there is a policy file. Read inputs from `in/` and write results to `out/`.

```sh
uv run manage.py code_run submit --user analyst --program fit.py --input dose.csv
uv run manage.py code_run show RUN_ID --output results
uv run manage.py code_run cancel RUN_ID
```
