# Inspect an AnnData file

Before comparing cohorts, check whether observations can be linked to donors, samples and visits. The Data Chat and command-line pilots use the same local rootless Podman runner. It accepts **public or synthetic data only**. It is available in the development checkout after v0.7.0-alpha.1.

## Inspect in Data Chat

1. After [enabling the runner](#enable-data-chat), open a personal workspace. Drop a single public or synthetic `.h5ad` file onto chat or use **Data → Choose file**. The attachment button works too.
2. Review the destination and choose **Approve & inspect in Podman**. This sends the entire file to the loopback web service and its private runner. The browser keeps your filename and draft out of the upload. The pilot does not call a model, interpret the draft, or save a run to the database. The web server can temporarily buffer uploads on disk.
3. Check counts, units and missingness. **Download inventory JSON** exports the same verified inventory as the command line. Keep the identifiers of the input and environment for reproducibility.
4. Review the proposed donor, sample, condition and visit fields. Multiple matches and fields with no recorded values stay unmapped. Change any suggestion or leave it unmapped. Select **Confirm mapping** to include your choices in **Download review JSON**. Changing a field requires confirmation again. This step records your choices in the export only. It does not run comparisons or establish the experimental unit.
5. Use **Back to chat** to restore your draft. Leaving or refreshing discards the temporary review.

## Enable Data Chat

Follow [the Podman build instructions](system.md#build-with-rootless-podman) first. From the same shell, start a dedicated runner with the verified image ID. Replace `podman-machine` with your trusted local rootless connection.

```sh
env -i HOME="$HOME" PATH="$PATH" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.inspect_anndata --connection podman-machine --image "$image_id" --serve
```

In a second terminal at the repository root, restart the web service with the pilot enabled. Retain any other web flags you already use.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_ANNDATA_PILOT=1 uv run --locked uvicorn solvio.asgi:application --host 127.0.0.1 --port 8430 --no-access-log --no-proxy-headers
```

Refresh [Solvio](http://127.0.0.1:8430) and inspect a known synthetic file. Check the SHA-256 and counts against the command-line inventory below. One inspection runs at a time. The pilot uses a private Unix socket and has no queue. Keep the installation on loopback without proxies or tunnels. Local guests have access if guest access is enabled. The pilot is unavailable in production and lab workspaces. To disable it, stop the runner and restart the web service without the flag.

## Run the inspection

Start with [local setup](../README.md#run-locally). Use a trusted local rootless Podman connection with seccomp and cgroups v2. Replace `podman-machine` with that connection's name. The file is streamed to the selected engine, so do not choose a remote host. The build needs access to the pinned base image and packages.

```sh
export SOLVIO_CLOUD_ONLY=1
podman --connection podman-machine build --http-proxy=false -t localhost/solvio-inspection:dev deploy/analysis
image_id=$(podman --connection podman-machine image inspect --format '{{.Id}}' localhost/solvio-inspection:dev)
uv run --locked -m solvio.inspect_anndata --connection podman-machine --image "$image_id" public-study.h5ad
```

Replace `public-study.h5ad` with a local file. Add `--json` to print a versioned inventory with the input SHA-256, immutable image ID, inspector and lockfile hashes, and package versions. Save the output locally for comparison when a collaborator sends an updated file. Check the command exit status before using its output. Rebuild the image and refresh the ID after changing the analysis bundle.

## Read the result

A synthetic example with five observations might show the following.

```text
donor_id   1 missing   3 distinct   1 repeated
sample_id   0 missing   4 distinct   1 repeated
visit (week)   1 missing   3 distinct   1 repeated
```

Four observations have a donor ID. Three different IDs appear, so one observation reuses an ID. Repeats count observations beyond the first occurrence of each nonmissing value. They can be expected for multiple cells from one donor. Check the study design before treating any observations as independent. Counts for separate fields cannot tell you whether every donor has paired visits.

- Inspect the dimensions and storage of `X` and each layer. Only explicit `unit` or `units` attributes on those objects or observation columns supply units. A layer name alone cannot establish normalization.
- Review missing and distinct values in each observation annotation. Blank strings, nonfinite numbers, masked entries and categorical code `-1` count as missing. Other text, including literal `NA`, remains a value.
- Check all proposed mappings against the data dictionary. The command matches common field names. It cannot decide which donor identifier or condition to use.
- An absent matrix or missing annotations can still yield an inventory. A successful inspection does not certify the integrity of sparse indices or numerical measurements.

## Scope and limits

The host checks the image against the inspector and lockfile before sending any file bytes. The container receives the file through standard input with no host file mount, no network, a read-only root filesystem, one CPU, 512 MiB of memory and a 20-second runtime limit. Output is capped at 192,000 bytes. The command uses no chat session, application database or model. Keep inventories private because field names, unit labels and fingerprints may identify a study.

The inspector supports a subset of the [AnnData on-disk format](https://anndata.scverse.org/en/stable/fileformat-prose.html), including dense arrays, CSR and CSC matrices, version 0.2.0 data frames, categorical columns and nullable annotations. It reads observation annotations for counts and inspects matrix shapes without loading expression values. It omits row identifiers, individual annotation values and feature names. Other groups such as embeddings, raw matrices and unstructured metadata are outside the inspection.

Limits include 32 MiB per file, 100,000 entries per axis, 64 columns per annotation table, two million observation annotation entries and 16 layers. The pilot restricts labels to 80 characters and rejects unsupported encodings and external storage on inspected paths. For a rejected file, check its format, size and annotations with the data provider. Do not convert unknown uploads on the application host.

## Verify with synthetic data

From the repository root, run the optional format tests and the host checks. This uses an ephemeral AnnData test dependency. The tests generate their own files.

```sh
uv run --locked --with anndata==0.13.5 python -m pytest -q deploy/analysis/test_h5ad.py tests/test_inspect_anndata.py
```
