# Check research tasks from question to exported report

These are browser tests for a development installation. Use an isolated test database, Chromium, the website dependency group and R with `survival` and `jsonlite` installed. The R script writes two public CSV files and independently computes reference results. No project data or credentials belong in the fixtures.

```sh
export SOLVIO_CLOUD_ONLY=1
npm ci --prefix frontend
npm run build --prefix frontend
uv run --group website playwright install chromium
uv run --group website pytest benchmarks/public_research.py -k trial
```

The trial check runs without model calls or external searches. To run all three, configure the development Ollama gateway for `ergo:cloud` and enable public literature access. The live checks send public questions, column descriptions and reviewed evidence to the cloud model and search terms to research services. They simulate the researcher reviewing settings and approving a search. They can incur provider charges.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_LIVE_RESEARCH=1 uv run --group website pytest benchmarks/public_research.py
```

Check the test status first. Exports in `output/playwright/public/` are local and overwritten on reruns. A failed run can leave files from an earlier attempt.

| Task | What the test checks | What a reviewer should check |
| --- | --- | --- |
| Compare survival between two arms of the [Veterans’ Administration lung cancer trial](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/veteran.html) | Risk sets, deaths, censoring, survival and interior log–log confidence limits at every recorded time against R `survfit`. Global log-rank statistic and p-value against `survdiff`. Risk table and median convention in SVG. | The fixture treats time as days from randomization and status 1 as death. Check the codebook before interpreting results. A first crossing and a midpoint can differ when a curve stays at exactly 50%. |
| Compare daily high temperature and afternoon ozone in [New York air-quality measurements](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/airquality.html) | Complete pairs, missing measurements, Pearson and Spearman coefficients against R, labels and units in SVG, saved chart after reload, both terms retained in PubMed searches, recalculation in the exported report. | The two measurements came from different sites. Consider seasonality, missingness and other weather variables. A paper studying a separate health outcome does not measure this correlation. |
| Investigate screening participation following mailed HPV self-sampling kits | Natural-language routing, plan approval, multiple searches, retained records, a finding linked to supporting passages from at least one of two reference trial reports ([US trial](https://pubmed.ncbi.nlm.nih.gov/38015219/) or [iPap](https://pubmed.ncbi.nlm.nih.gov/35313763/)) and report limitations. | Check the study arms and endpoints. A request-only offer differs from direct mailing. Distinguish randomized comparisons, pilot studies and pooled estimates. Check for failed sources and relevant statements held for review. |

The live tests regenerate Markdown from the saved JSON without a second model call. They compare its SHA-256 digest and check record links in HTML and Markdown. Replaying a report verifies the saved record. Live services, model choices and returned literature can vary. A passing test cannot establish complete coverage, unbiased selection or independent scientific agreement.
