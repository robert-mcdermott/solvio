# How generated code is contained

A [generated analysis](generated-analysis.md) runs a program that a model wrote and nobody has read. It runs on a [worker](workers.md), in a container without a network. This page is for administrators. To set it up, [add a worker](workers.md#add-a-worker).

**Your data stays on your servers here.** The files go from Solvio to the worker and nowhere else. The model receives what a program prints or draws, which can include values from the files. See [how to use internal data](system.md#use-internal-data).

## The container

Every program runs in its own container on standard Docker or Podman, with:

- **No network** and no credentials.
- **An unprivileged user**, no capabilities and no privilege escalation.
- **A read-only root.** The program and its inputs can’t be changed. A size-limited scratch folder takes the output.
- **Limits** on memory, processors, processes, scratch space, output and time. A run in chat has ten minutes.

**The web server can’t choose a command, image, path or container runtime.** The administrator lists allowed environments, the runtime and maximum limits in the worker’s private configuration. A job can only name an environment and ask for limits below those maximums. Without that section, a worker refuses generated code.

**Time is enforced twice.** A small wrapper in the image kills the program at the limit. The worker keeps its own clock and removes any container that overruns, including after a worker restart.

**Output is untrusted.** The wrapper sends back a bounded archive. Solvio accepts PNG figures for display, SVG and PDF as downloads, and CSV tables, up to 20 files and 12 MB in total. It rejects links and unexpected paths, and never renders HTML or scripts from a run.

## Remaining risk

A container shares the server’s kernel. A program that exploited a kernel flaw could gain root on the server. Many production services accept the same risk. Generated programs differ in one way: nobody has reviewed them, and text in a data file can influence what the model writes. Rootless Podman or Docker lowers the risk without new software.

A program can read the server’s kernel version, processor details and the folder path of its own input. Choose a worker state folder whose path reveals nothing private. Podman lets a program create a nested user namespace, which Docker blocks. The program gains no rights over the server or its own container that way, but it can reach more of the kernel.

**Instructions hidden in data.** A cell or column name can contain text aimed at the model. The container has no network, credentials or access to other files, so the likely harm is a wrong answer. Solvio marks program output as untrusted when it goes to the model.

### gVisor (strongly recommended)

Add gVisor to any server that runs generated code, especially one shared by several people or labs. Solvio works the same without it, and no feature depends on it. Solvio’s own tests haven’t covered gVisor.

[gVisor](https://gvisor.dev/docs/architecture_guide/security/) handles a program’s system calls itself instead of passing them to the host kernel. It [runs on x86-64 and ARM64 with Linux 5.9 or later](https://gvisor.dev/docs/user_guide/install/) and [adds a Docker runtime that each container can select](https://gvisor.dev/docs/user_guide/quick_start/docker/). It doesn’t protect against hardware side channels.

- An administrator installs it once with root access and restarts Docker. The restart stops running containers unless live restore is on.
- Name the runtime in the worker’s private file. If it is missing, the worker refuses the job and never falls back to the standard one. Nothing else in Solvio changes.
- After installing it, repeat the [containment checks](workers.md#1-build-the-images), and see that process and memory limits still hold.

## Files and retention

- Files of up to 50 MB in total travel with the job. Above 10 MB in total they are sent compressed, and may take up 10 MB in that form. Text tables shrink to between a half and a fifth, so most tables of 25 MB fit, and many of 50 MB.
- Library files over 50 MB, Parquet and `.h5ad` files, and files that don’t fit together in one job stay in Files. The worker asks Solvio for them, and Solvio gives a worker only the files of the job it has at that moment. The worker checks each file against its checksum and mounts it read-only. A program sees only its own files, as in `in/readings.csv`.
- A new `.h5ad` file goes to a worker as soon as it is uploaded, for its preview. A fixed Solvio program reads it in the same kind of container, because a damaged file could harm the program that opens it.
- [The worker keeps those copies](workers.md#copies-of-large-files) for later questions. They go when the file is deleted from Files.
- The job’s copy of the inputs is deleted when the run ends. Uploads are deleted after 24 hours. Deleting a chat stops its program and removes the code and results.
- [Built-in methods](chat-analysis.md#try-statistics-in-chat) keep attached files in the browser. Writing code sends the original file to the server and the worker, and the approval card says so every time.

## Environment

One image, built from a lockfile and Debian packages, holds [all Python and R packages](generated-analysis.md#how-a-run-works). It takes about 2.9 GB. Runs can’t install packages. A missing package ends the run with its name, so you can see what researchers need. Solvio saves the image digest and package versions with each result. Rebuild the image regularly to pick up security updates.

## Output contract

The program writes figures and tables to `/work/out`, along with a `result.json` like this example.

```json
{
  "status": "answered",
  "method": "Four-parameter logistic, least squares, Wald intervals on log IC50",
  "rows": [{"file": "plate.csv", "read": 62, "used": 60, "excluded": [{"reason": "missing viability", "n": 2}]}],
  "groups": [{"label": "compound A", "file": "plate.csv", "where": {"compound": "A"}, "n": 30}],
  "estimates": [{"name": "IC50, compound A", "value": 11.3, "low": 10.3, "high": 12.4, "level": 95, "unit": "nM"}],
  "requirements": [{"asked": "each compound", "done": true, "how": "separate fit per compound"}],
  "assumptions": ["Wells are independent"],
  "files": [{"path": "curves.png", "caption": "Fitted curves"}]
}
```

`status` can also be `cannot_answer`, with a reason. Solvio displays numbers from this file. If the model’s answer contains a number that isn’t in it, Solvio asks again. After two more tries it removes those sentences, or the whole answer if the first sentence is one of them. The estimates always appear.

## Restarts

The research worker saves its state after each step and lets go while a program runs, so a long program doesn’t hold up other questions. Access is checked again before dispatch, before saving and on download.

- **Stopping the worker normally** doesn’t lose a question. The next worker continues from the last saved step, and finished programs don’t run again.
- **A lost connection to the model is tried again**, after 3 and then 15 seconds, before the question fails. Each try counts toward usage. A wrong key, an unknown model or a rate limit isn’t tried again.
- **A model that was writing is asked again after a restart.** Both calls count toward usage, because the provider may charge for the first one. This happens up to three times for each question or task step.
- **After a crash**, a question whose model was writing ends after about four minutes and asks the researcher to retry. If only the checks were left, it keeps its answer. A question that was waiting for its program continues.
- **In a research task**, planning, analyses and the report continue in the same way. An interrupted literature step can pause the task until the researcher chooses **Continue**.
