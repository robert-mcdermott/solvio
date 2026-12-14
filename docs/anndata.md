# Inspect an AnnData file

Before comparing cohorts, check whether observations can be linked to donors, samples and visits. This command-line pilot runs on a local rootless Podman machine. It accepts **public or synthetic data only**. It is available in the development checkout after v0.7.0-alpha.1.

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
