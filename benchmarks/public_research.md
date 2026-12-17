# Check research tasks from question to exported report

These are browser tests for a development installation. Use an isolated test database, Chromium, the website dependency group and R with `survival` and `jsonlite` installed. The R script writes CSV files from public datasets and independently computes reference results. No project data or credentials belong in the fixtures.

```sh
export SOLVIO_CLOUD_ONLY=1
npm ci --prefix frontend
npm run build --prefix frontend
uv run --group website playwright install chromium
uv run --group website pytest benchmarks/public_research.py
```

The three default tests run without model calls or external searches. To include both live checks, configure the development Ollama gateway for `ergo:cloud` and enable public literature access. The live checks send public questions, column descriptions and reviewed evidence to the cloud model and search terms to research services. They simulate the researcher reviewing settings and approving a search. They can incur provider charges.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_LIVE_RESEARCH=1 uv run --group website pytest benchmarks/public_research.py
```

Check the test status first. Exports in `output/playwright/public/` are local and overwritten on reruns. A failed run can leave files from an earlier attempt.

| Task | What the test checks | What a reviewer should check |
| --- | --- | --- |
| Open the [sleep study](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/sleep.html) in chat | Warn about repeated IDs, withhold an automatic group comparison and leave ID blank for model review. | Each person appears twice. Check pairing before any comparison. |
| Choose two measures from the full air-quality table | Review complete pairs, run three steps without model planning, check both correlations against R and export an HTML report with a recalculated figure. A separate file-first request checks that a literature goal survives reload without starting an investigation. | Confirm that missing solar radiation does not exclude days from the temperature and ozone comparison. |
| Compare survival between two arms of the [Veterans’ Administration lung cancer trial](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/veteran.html) | Risk sets, deaths, censoring, survival and interior log–log confidence limits at every recorded time against R `survfit`. Global log-rank statistic and p-value against `survdiff`. Risk table and median convention in SVG. | The fixture treats time as days from randomization and status 1 as death. Check the codebook before interpreting results. A first crossing and a midpoint can differ when a curve stays at exactly 50%. |
| Compare daily high temperature and afternoon ozone in [New York air-quality measurements](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/airquality.html) | Complete pairs, missing measurements, Pearson and Spearman coefficients against R, labels and units in SVG, saved chart after reload, both terms retained in PubMed searches, recalculation in the exported report. | The two measurements came from different sites. Consider seasonality, missingness and other weather variables. A paper studying a separate health outcome does not measure this correlation. |
| Investigate screening participation following mailed HPV self-sampling kits | Natural-language routing, plan approval, multiple searches, retained records, a finding linked to supporting passages from at least one of two reference trial reports ([US trial](https://pubmed.ncbi.nlm.nih.gov/38015219/) or [iPap](https://pubmed.ncbi.nlm.nih.gov/35313763/)) and report limitations. | Check the study arms and endpoints. A request-only offer differs from direct mailing. Distinguish randomized comparisons, pilot studies and pooled estimates. Check for failed sources and relevant statements held for review. |

The live tests regenerate Markdown from the saved JSON without a second model call. They compare its SHA-256 digest and check record links in HTML and Markdown. Replaying a report verifies the saved record. Live services, model choices and returned literature can vary. A passing test cannot establish complete coverage, unbiased selection or independent scientific agreement.

## Two matched measurements in one report

Use the public [mixOmics breast cancer teaching subset](https://rdrr.io/cran/mixOmics/man/breast.TCGA.html). The test verifies the file digest before R loads it. If the upstream data change, review the new dataset before changing the expected digest.

```sh
mkdir -p output/playwright/paired
curl -fLSs https://raw.githubusercontent.com/mixOmicsTeam/mixOmics/master/data/breast.TCGA.rda -o output/playwright/paired/breast.TCGA.rda
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/paired_research.py
```

R checks sample order, removes row identifiers and writes two tables from the same 150 training samples. Chromium saves both analyses, reloads the conversation, requests a report and opens the downloaded HTML offline. The test checks Pearson and Spearman coefficients against R, the saved pair counts, the two rendered plots and exact Markdown replay. The default check substitutes a deterministic column selection for the model.

Set `SOLVIO_TEST_LIVE_RESEARCH=1` for cloud planning and a separate reviewed investigation of proliferation markers in breast cancer subtypes. The report includes published evidence alongside both calculations. Review the retrieved passages and endpoints yourself. Neither comparison is a replication study. These preselected, processed data test numerical agreement and document assembly. They cannot establish a biological mechanism or predictive performance in a new cohort.
