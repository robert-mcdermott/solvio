# Import a public dataset

Use **Data → Import a public dataset** to bring a verified table into [Data Chat](chat-analysis.md). This preview supports two teaching datasets. It works without a model or a container runtime. The option appears only when the current workspace has access.

## Ask for a table in chat

In Fast chat or the default research composer with no sources selected, try “Load Palmer penguins and plot body_mass_g versus flipper_length_mm. Treat NA as missing.” When **Public data** appears, pressing Enter opens a review. Solvio can recognize named tables locally. **Use regular chat** sends the next submission through your selected chat mode instead. For projects, attachments or other modes, open the picker with **Data → Import a public dataset**.

To find a table by its measurements, try “Find a public dataset and compare petal length by species. Show a grouped box plot.”

1. Open **Match a table with** your selected model. Review the question and catalog, then choose **Suggest dataset and analysis**. This optional call shares the question, dataset IDs, titles, column IDs, labels and types. It excludes table rows, file URLs, versions and chat history. Lab model limits apply.
2. Check the suggestion. For this example, choose **Iris measurements**. Solvio validates the table and columns against your workspace catalog and binds the proposal to its version. The model cannot supply a download address or approve a fetch. If a suggestion is unavailable, select a table manually.
3. Review the file and follow your workspace’s fetch steps. Choose **Open in Data Chat**. Check the analysis and missing values, then select **Run analysis**. For the Iris example, use **Group comparison**, **petal_length_cm** and **species**. Expect three groups of 50 rows. A request to load a dataset alone can open the table without a calculation.

## Replay a public analysis

After a browser summary, count, grouped comparison or scatter plot, choose **Public analysis JSON** under the result. This file includes the full public CSV, version, retrieval time, source credit, license, checksums, calculation and saved results. It omits your question, chat history and approval. Figure settings are included for grouped comparisons and scatter plots. For Python runs, use their separate run records.

To reopen, go to **Data → Import a public dataset → Replay a public analysis from JSON** and select the file. The workspace must still list the same registered version. The browser checks the CSV against the catalog fingerprint and the saved input, recalculates the results and flags differences. Source links and attribution come from the workspace catalog. The saved retrieval time and user-selected settings are editable metadata. A matching result confirms reproducibility for those settings. It does not authenticate the author or establish that the method was appropriate. No table download, model request or upload is needed for replay.

## Try it

1. Choose **Palmer penguins**. Check the source URL, attribution, license and size. Choose **Review request → Approve & fetch**, or **Fetch dataset** if your workspace allows the file without a second prompt.
2. Select **Open in Data Chat**. Expand **Verified source** and download **Table CSV** and **Source JSON** together. Keep these files if you need the same input later. The import stays in the tab until you leave or reload.
3. Ask “Plot bill_depth_mm versus bill_length_mm. Treat NA as missing.” Check the axes and exclusions, then run the analysis in the browser.
4. Optionally, with the [bootstrap pilot](bootstrap-pilot.md) enabled in a personal development workspace, choose **Bootstrap → Mean**. Select `body_mass_g`, include `NA` among missing values and use `g` as the unit. Review and approve the offline run separately. Expect 342 complete rows, two exclusions and a pooled mean of 4,201.8 g. This combines species and assumes independent rows. It does not estimate a species-specific mean.

## Enable imports

Apply migration `0018_public_dataset_access` with `uv run manage.py migrate` before starting the updated services, even if imports stay off. For restricted PostgreSQL roles, follow the [profile upgrade](postgres.md#upgrade-existing-profiles-for-public-dataset-imports).

The default is `SOLVIO_DATASET_ACCESS=offline`. To require review for both files, configure the services and restart them with

```dotenv
SOLVIO_DATASET_ACCESS=review
SOLVIO_PUBLIC_DATASETS=penguins,iris
```

| Installation setting | What the researcher can do |
| --- | --- |
| `offline` | Work with local files and built-in samples. Public imports are disabled. |
| `review` | Inspect the request and approve one download within ten minutes. A failed download also consumes the approval. |
| `restricted` | Explicitly fetch a listed file without the additional approval step, unless the lab requires review. |

Both enabled modes require a list of registered IDs. Personal workspaces and enabled guests can use the installation list. **Labs start offline.** A lab owner can open **Labs → Limits → Public dataset access**, choose access per file and select **Save dataset access**. A lab can require stricter review or disable a file. A new source version requires a fresh lab grant. This setting is independent of literature search, model routing and the Podman pilots.

## Sources and reproducibility

| ID | Source and attribution | License | Table |
| --- | --- | --- | --- |
| `penguins` | [Palmer penguins](https://allisonhorst.github.io/palmerpenguins/), Horst, Hill & Gorman (2020), Palmer Station LTER | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | 344 rows × 8 columns |
| `iris` | [Iris](https://archive.ics.uci.edu/dataset/53/iris), Fisher (1936), UCI Machine Learning Repository, [DOI](https://doi.org/10.24432/C56C76) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 150 rows × 5 columns |

In **Source JSON**, `source.sha256` identifies the upstream bytes and `sha256` identifies the downloadable CSV. For Iris, Solvio adds column names and removes trailing blank lines. Retain the attribution, license and description of changes when sharing the modified table. The record also includes the URL, source version and retrieval time.

## What the server sends and stores

The web service makes one HTTPS GET to the [registered file](../solvio/dataset_catalog.py). The host sees the request and server IP. No Solvio cookies, account details, chat text or uploaded values accompany it. The importer accepts no custom URL, query, request body or caller-supplied headers. It ignores environment proxies, checks resolved addresses, connects to one vetted address with TLS for the original hostname and refuses redirects. Allow direct HTTPS to `raw.githubusercontent.com` for penguins or `archive.ics.uci.edu` for Iris if your deployment permits it.

The transfer has a 12-second deadline. Unexpected size, encoding, checksum or table shape stops the import. If the source changed, check the upstream version before updating the catalog. The browser checks the resulting CSV fingerprint and dimensions again. Use HTTPS or localhost for browser verification.

Approvals are bound to the session, account, workspace, lab revision, source version and access mode. The database stores a one-way approval fingerprint and expiry. The service checks access again before returning the table. Lab activity records policy changes and import decisions. The importer does not persist the CSV in the database. [Model planning and local Python runs](chat-analysis.md#what-leaves-the-tab) have separate disclosures and approvals. All analysis containers remain offline.
