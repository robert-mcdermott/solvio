# Solvio

Solvio is an open-source, self-hosted AI assistant for biomedical research. Search PubMed and trial records, compare study findings and run statistical analyses in chat. Explore interactive plots, ask about selected values and share reviewed evidence in lab projects.

[Product overview](https://robert-mcdermott.github.io/solvio/) · [Screenshot gallery](https://robert-mcdermott.github.io/solvio/gallery.html) · [Researcher guide](https://robert-mcdermott.github.io/solvio/research.html) · [Installation](https://robert-mcdermott.github.io/solvio/system.html) · [Roadmap](docs/roadmap.md) · [Releases](https://github.com/robert-mcdermott/solvio/releases)

![Solvio showing paired fatigue scores at baseline and week 8, individual changes and a bootstrap interval in a synthetic oncology cohort](docs/images/solvio.png)

**Try the figure.** How did fatigue change by week 8? Choose **Tools → Data → Example datasets → Try sample data → Review paired change**. Inspect the Python, select **Review browser run** and approve it. Follow a participant across both panels and check which three rows lack a complete pair. The [oncology tutorial](docs/research.md) runs in your browser with synthetic data and needs no model or account.

**Reuse research files.** [Save personal files or share them in a project](docs/data-library.md). Type `@` to reference a file in chat. Store files up to 256 MiB, plot a numeric column or nested JSON field, inspect compressed FASTA or VCF, or check an HDF5 or R file header. With a personal Podman runner, [read Excel worksheets, HDF5 and Parquet from storage](docs/data-library.md#run-from-storage). [Investigate two related files in chat](docs/data-library.md#investigate-two-linked-files). Solvio checks the shared IDs, compares matched and unmatched records and follows up on changes in direction after adjustment. [Link participant, visit, lab and outcome files](docs/data-library.md#link-participants-and-visits) to estimate visit trends or analyze one endpoint per person. [Align irregular labs and fit mixed models](docs/data-library.md#investigate-time-varying-exposure) to separate within-person changes from differences between participants and check sensitivity to missing visits. [Investigate whether adjustment, missing data, subgroup differences or influential records change an association](docs/data-library.md#investigate-an-association). [Check model selection and diagnostics](docs/data-library.md#choose-the-model-in-chat) for binary outcomes, survival and repeated measurements. Solvio [checks whether the finding holds up](docs/data-library.md#check-which-findings-hold-up) against curved relationships, alternative intervals or unequal visit counts. [Refine a model in the same chat](docs/data-library.md#refine-an-investigation-in-chat) and compare both estimates on the same records. Download an illustrated report, estimates and figures from chat. Small tables also support reviewed Python analysis, and AnnData has a dedicated inventory.

**[Explore a measurement in chat](docs/data-library.md#explore-a-measurement).** Ask “What stands out about body mass in @me/birds.csv?” Solvio chooses comparisons by data coverage and checks them in browser Python. The optional personal runner can follow up with group tests and curve diagnostics in R and Python.

**Compare a finding with the literature.** After a stored investigation, ask “How does this result compare with published studies?” Review the proposed public terms. Solvio can follow up apparent disagreements in PubMed and [combine your model figure, methods and cited evidence in a report in chat](docs/data-library.md#compare-a-stored-model-with-published-studies).

**Explore a new table.** Attach a public CSV or TSV and ask “What stands out in my dataset?” or name two variables. [Inspect missing values, compare independent groups and check nonlinear relationships](docs/chat-analysis.md#explore-a-new-table). Save interactive diagnostics, export an SVG or download a report. An optional local runner supports independent checks of generated Python results.

**Investigate a result.** Ask “Investigate whether CRP differs by arm in my CSV. Check sensitivity and prepare a report.” Solvio [profiles the table, fits the comparison and tests how unusual observations affect it](docs/chat-analysis.md#investigate-a-table-in-chat). Inspect both fits, download an illustrated report and R script, or change the predictor in the same chat.

**[Ask Solvio to choose a statistical method](docs/chat-analysis.md#ask-solvio-to-choose-a-statistical-method).** Attach a public table and describe a comparison or association. Review which column names the model will see. The browser fits the model and checks the result. Follow the diagnostic decisions in chat and export the report and R code.

**[Investigate differences between populations](docs/chat-analysis.md#compare-adjusted-associations).** Ask whether an association differs between two library datasets after accounting for other variables. Compare slopes or odds ratios, investigate interactions and curvature, and assess missing adjustments with multiple imputation. Export the figure, report and R script or [verify the fits in a shared project](docs/lab-compute.md#verify-adjusted-models-in-r).

**[Compare two cohorts](docs/chat-analysis.md#compare-two-independent-cohorts-in-chat).** Reference two library files in one question. Compare differences between groups or associations between measurements directly in chat. In an enabled lab project, review an isolated R and Python check and see how each result responds to unusual observations.

**Try statistics in chat.** [Download a synthetic table and follow the worked examples](docs/chat-analysis.md#try-statistics-in-chat). Ask “Does CRP differ by treatment arm?” or “Is ozone concentration associated with temperature?” Review the comparison, inspect the plot and download an illustrated report and R script. After the CRP comparison, save the chart and settings and ask [“Can you adjust for age and BMI and show me the adjusted difference?”](docs/research.md#adjust-a-group-comparison-in-the-same-chat) For [binary outcomes](docs/chat-analysis.md#model-a-binary-outcome), check event coding, inspect adjusted odds ratios and review influence diagnostics in the same chat.

**Explore other studies.** In a local project chat, type `/workflow` to [compare lesion diameters, analyze lung function or track lymphocyte counts](docs/hpc-testing.md#try-three-synthetic-studies). Check the synthetic data, review the visit mapping and [replay the estimate](docs/hpc-testing.md#replay-a-project-measurement) from the saved methods and input.

**Local research preview.** Use public, non-sensitive material only. The default `ergo:cloud` model uses [Ollama cloud inference](https://docs.ollama.com/cloud) through a local service. Questions, recent chat history, excerpts and attachments can leave your machine. Generated terms go to the selected public databases. Do not enter PHI, confidential or unpublished work. Verify findings independently. Solvio has no clinical validation or institutional approval.

Solvio is available under the [Apache License 2.0](LICENSE). You choose where to host it, which model endpoints to enable and which public sources to query. External models, datasets and optional tools have their own terms. See [what shipped in alpha.4](docs/roadmap.md#released-in-alpha4) and [what has changed since](docs/roadmap.md#in-development-after-alpha4).

Start with [installation and configuration](docs/system.md) or [your first analysis](docs/research.md). The [website guide](website/README.md) covers building the searchable documentation, refreshing desktop screenshots and publishing to GitHub Pages.

## Run locally

Install uv, Node.js 22.12+ with npm, and Ollama. Start the Ollama app and sign in to use cloud models. If needed, run `ollama pull ergo:cloud`. From the project root run

```sh
uv sync --locked
npm ci --prefix frontend
npm run build --prefix frontend
uv run manage.py migrate
uv run -m solvio.local
```

Open [Solvio](http://127.0.0.1:8430). SQLite, a development secret and session data live in the ignored `.solvio/` directory. The web process starts an async worker by default. To develop the UI with hot reload, keep the backend running and run `npm run dev --prefix frontend` in another terminal.

For [managed local analysis](docs/bootstrap-pilot.md#managed-local-startup), start rootless Podman and replace the last command with `uv run -m solvio.local --runner --connection podman-machine`. This builds the R and Python image and supervises the private runner, file reader and web preview. The standard preview works without Podman.

For [shared R and Python pipelines](docs/lab-compute.md), enable the worker for selected labs. Ask “Investigate sepal length in @project2/flowers.csv and write a report.” Review the proposed comparisons and one-observation sensitivity rule in chat. After approval, the worker checks results in both languages and returns a report with interactive figures, estimates, methods and a downloadable replay package.

Workers [share capacity across workspaces](docs/architecture.md#workspace-scheduling). Set `SOLVIO_WORKSPACE_CONCURRENCY` on every worker to cap active jobs per lab or personal account. The default is uncapped.

### Choose a research skill

**[Compare data dictionaries before validation](docs/data-library.md#compare-cohort-dictionaries).** Ask “Can we harmonize @me/a_dictionary.csv and @me/b_dictionary.tsv?” Check proposed unit conversions and category mappings against both data files in chat. Review conflicting measurements before scoring.

**[Apply mappings and rerun validation](docs/data-library.md#apply-mappings-and-rerun-validation).** After checking both cohorts, ask “Apply the reviewed mappings and rerun validation for disease. Did the conclusions change?” Compare errors and predictor support in chat, then download the separate analysis tables, mapping record and R script.

**[Test the mappings on a third cohort](docs/data-library.md#lock-mappings-for-a-third-cohort).** Register the file version and the smallest improvement that matters for the study before opening the test data. Check whether the gain holds up and whether the aligned model beats a simple benchmark.

**[Investigate a failed replication](docs/data-library.md#investigate-a-failed-replication).** If either check falls short or remains uncertain, Solvio compares the cohorts in chat. Inspect missing measurements, average prediction errors and the influence of individual sites. The original test decision stays fixed.

**[Test the explanations on fresh data](docs/data-library.md#test-explanations-on-fresh-data).** Solvio proposes directional predictions from the failed replication. Register them in chat before opening a fourth cohort. See which patterns recur, which reverse and which the data cannot resolve. Export the checks and R code.

**[Compare explanations with published evidence](docs/data-library.md#compare-replication-findings-with-published-evidence).** Ask “Why did our model fail to generalize?” after a failed cohort check. Solvio searches PubMed for external validation studies and pairs the saved estimates with relevant abstract passages. The report distinguishes exploratory findings, registered checks and remaining uncertainties.

**[Compare a saved estimate with published studies](docs/chat-analysis.md#compare-estimates-with-published-studies).** Ask “Does this estimate agree with the published literature?” Solvio searches PubMed, checks reported intervals against the saved result and investigates possible disagreements. The chat report links each candidate estimate to its source and [checks study comparability](docs/chat-analysis.md#which-studies-support-our-result) across populations, exposure definitions, units and adjustment variables. When linked full text is available, Solvio can [check adjusted estimates and subgroup results](docs/chat-analysis.md#check-adjusted-estimates-and-subgroups) against printed table cells and Results passages. For supported regressions, Cox models and longitudinal trends, Solvio can [rerun sensitivity checks in chat](docs/chat-analysis.md#rerun-analyses-to-investigate-a-disagreement). A saved two-cohort regression can show whether the same change reverses the finding in both cohorts.

**[Find predictors in an unfamiliar table](docs/data-library.md#compare-predictors-in-chat).** Ask “What predicts score in @me/study.csv?” Solvio inspects the table, checks predictions on held-out rows and plots how much each factor contributes. Ask “Remove age and compare” to see how the conclusion changes, or “[Validate these predictors on @me/validation.csv](docs/data-library.md#test-predictors-in-an-independent-cohort)” to investigate how well the findings transfer.

**[Investigate competing explanations](docs/chat-analysis.md#compare-adjusted-models-in-chat).** Attach a public CSV or TSV and ask whether an association changes after adjustment. Review potential confounders, compare models on the same rows and check the influence of missing data and individual observations. Keep the plot and reproducible report in chat. Ask “Check for interactions and nonlinear effects and update the report” to [compare conditional estimates](docs/chat-analysis.md#check-interactions-and-curvature), inspect subgroup support and repeat the checks after omitting the most influential row. Solvio also [fits the terms together](docs/chat-analysis.md#refine-a-model-in-chat) and checks which ones improve predictions on held-out observations. Ask “Validate this model on another cohort” to [score a second file](docs/chat-analysis.md#validate-a-model-on-another-cohort), examine population differences and see which predictive gains persist. With a third independent cohort, [test whether recalibration helps](docs/chat-analysis.md#test-recalibration-on-a-third-cohort).

**[Test a proposed correction on a third cohort](docs/data-library.md#test-a-correction-on-a-third-cohort).** After validating predictors, ask “Try corrective strategies and test the best one on @me/test.csv”. Solvio checks whether the improvement survives on new data and revises the conclusion in chat.

**[Validate survival predictions across cohorts](docs/data-library.md#validate-a-survival-model-in-another-cohort).** Reference two independent tables in chat. Compare frozen Cox predictions with observed risk, check calibration and ranking, and see whether simpler or transformed models change the findings. Download the figure, report and R calculation.

**[Model linked visits and clinical endpoints](docs/data-library.md#select-a-trajectory-in-chat).** Ask about changes over time using saved files. Compare linear and curved trajectories, participant-specific slopes and estimates pooled across imputed outcomes. [Compare time-updated exposure with baseline](docs/data-library.md#update-a-survival-exposure-over-time) for a single survival endpoint.

**[Compare longitudinal trajectories](docs/chat-analysis.md#compare-longitudinal-trajectories-in-chat).** Ask how a measurement changes when participants return at different times. Compare linear, quadratic and natural spline trends. Check predictions on held-out participants. [Pool uncertainty from missing visits and validate on an independent cohort](docs/chat-analysis.md#pool-missing-visits-and-validate-on-a-second-cohort). [Investigate why prediction error varies across institutions](docs/chat-analysis.md#investigate-longitudinal-prediction-errors-across-institutions) and test whether corrections transfer. Download an illustrated report and refit the models independently in R.

**[Model repeated measurements in chat](docs/chat-analysis.md#model-repeated-measurements-in-chat).** Compare continuous trajectories, inspect missed visits and assess how much missing final outcomes would have to differ to change the conclusion. Save the checked result and export vector figures, an illustrated report and R code.

**[Check survival and visit results](docs/chat-analysis.md#verify-survival-and-visit-results-in-chat).** Ask about survival at a specific time, competing events, hazard ratios or missing visits. Solvio checks the saved counts and model summaries before answering.

**[Choose a missing-data strategy](docs/chat-analysis.md#choose-a-missing-data-strategy).** Ask Solvio to handle missing predictors in a regression or select a prediction rule on one cohort and check it on another.

**[Fit regressions with missing predictors](docs/chat-analysis.md#fit-and-pool-regressions-with-missing-predictors).** Ask for multiple imputation on one table. Compare pooled coefficients or odds ratios with complete cases, inspect uncertainty and [check the interpretation in chat](docs/chat-analysis.md#check-an-interpretation-in-chat).

**[Test whether a model change helps](docs/chat-analysis.md#compare-model-specifications-on-independent-data).** Give Solvio a training table, a calibration cohort and an untouched test cohort. Compare alternative specifications, ridge regression and recalibration. Evaluate multiple imputation on additional rows with missing predictors. Ask which changes helped and see the agent’s interpretation checked against the saved scores and paired intervals.

**[Compare predictions across sites](docs/chat-analysis.md#compare-model-performance-across-sites).** Ask how a saved regression performs across hospitals or populations. Use one independent table with a site column to see where prediction errors increase, compare each site with a constant baseline and export the figure, report and R script. [Test recalibration on fresh sites](docs/chat-analysis.md#test-recalibration-across-sites) to see whether an update improves predictions or increases error in specific populations.

**Compare data with published work.** In the main chat, type “Plot the correlation between exercise and sleep in my CSV, then compare with published studies.” [Preview the plan](docs/research.md#compare-an-uploaded-result-with-published-evidence), review the calculation and save the result. Pick one statistic and approve the public search before Solvio retrieves papers.

**Unsure which tool to use?** Choose [**Tools → Plan a task**](docs/research.md#plan-a-task-in-chat) in chat or try `/plan Summarize baseline, count sites and plot baseline against final scores in my CSV.` Review the suggested method before choosing a table. The planner can also suggest a public search or a multi-step investigation.

Type `/` in [main chat](docs/research.md#start-a-skill-in-chat) or open **Tools → Research skills**. Try `/expression` with synthetic breast tumor profiles to [explore gene expression](docs/research.md#explore-differential-expression) in a volcano plot with multiple-testing correction and sample-level detail. Type `@` for files and project context or `/context` to check the chat history limits.

**[New in alpha.4](docs/roadmap.md#released-in-alpha4)** · [Investigate a question across several searches](docs/search.md#auto-investigation), [screen papers shared by funded projects](docs/search.md#screen-linked-publications-across-projects) or [try a reviewed Nextflow workflow](docs/hpc-testing.md#try-a-sample-in-chat) in a local pilot. Read the [upgrade steps](docs/system.md#back-up-and-upgrade) before restarting services.

**Cohort review.** [Compare baseline characteristics and missing scores across visits](docs/chat-analysis.md#compare-baseline-characteristics-and-visit-coverage). Try **Tools → Data → Example datasets → Try cohort review** for a synthetic Table 1, standardized differences and interactive visit patterns. Save the chart to chat and ask which scores were recorded after a gap.

[Plan a multi-step analysis](docs/chat-analysis.md#plan-a-table-workflow) from one question or build the plan yourself. Review the columns, missing values and row counts for each step before running the calculations in your browser. When observations are missing, [review follow-up checks](docs/chat-analysis.md#review-next-checks) to see which measurements or groups account for a difference in sample size. [Compare baseline measurements](docs/chat-analysis.md#compare-baseline-values-by-follow-up-status) for participants with and without follow-up scores and explore the box plot in chat. [Reuse a workflow](docs/chat-analysis.md#reuse-a-workflow-across-tables) to match columns in another table and compare results across runs without uploading the source rows. [Download a workflow manifest](docs/chat-analysis.md#verify-or-reuse-a-workflow-file) to let a colleague verify each step against their copy of the table. You can also [reuse expression and survival workflows](docs/chat-analysis.md#reuse-a-research-skill).

[Analyze time to an event](docs/research.md#estimate-survival-over-time) in chat. Review adjusted hazard ratios and proportional hazards checks, or estimate [cumulative incidence with a competing event](docs/research.md#estimate-cumulative-incidence). Fit [Fine–Gray and cause-specific models](docs/research.md#model-competing-events) and inspect observed and standardized curves with bootstrap bands. Check how estimates change with adjustment, [investigate a selected estimate in PubMed](docs/research.md#investigate-an-estimate-in-pubmed) or [report multiple outcomes together](docs/research.md#prepare-a-report-in-chat).

Run a table skill directly in the transcript. Choose [**Save chart to chat**](docs/research.md#bring-a-result-to-chat) to [explore volcano plots, survival curves, forest plots or scatter plots in the transcript](docs/research.md#explore-a-saved-chart). Use [**Results** or `@result`](docs/research.md#find-a-saved-result) to find an earlier chart. Select a gene, time, study or point and ask a text-only model about its values. Opt in to [reproduce an analysis](docs/research.md#reproduce-and-revise-an-analysis) from the original table and [request a change in chat](docs/research.md#request-a-revision-in-chat). Review the regenerated figure before saving a linked revision. Use [`/compact`](docs/research.md#what-the-model-sees) to review an editable brief for longer conversations while keeping the original transcript.

**Compare studies** opens a project library for passage-by-passage review. **[Forest plot](docs/research.md#compare-reported-estimates)** displays study estimates and confidence intervals from a reviewed table. **[Kaplan–Meier survival](docs/research.md#estimate-survival-over-time)** plots right-censored follow-up with numbers at risk and offers [log-rank tests and Cox regression](docs/research.md#compare-survival-across-cohorts). **Check paired outcomes** checks participant IDs, then prepares a browser analysis for approval. Choose directly or ask the selected model to [suggest a skill](docs/research.md#choose-a-research-skill) using only a question you review.

### Try an evidence review

1. Choose a prompt or ask “What does postoperative ctDNA predict about colorectal cancer recurrence?” Review the text before sending. Shift + Enter adds a line.
2. Ask “What papers have been published on AI in medical imaging in the past year?” **Auto** selects the search tools for each question. Review the cited examples or open all matching results on PubMed. Choose **No search** for discussion without database retrieval. **Sources** and [**Review searches**](docs/search.md#review-a-search-plan) give you control over queries and destinations. **Deep research** adds citation review. For a multi-step plan, ask Solvio to [investigate](docs/search.md#investigation) a question. Follow progress from **Research activity**.
3. Open **Search history** to inspect search terms, timestamps, limits and match counts. Select a numbered citation for the exact excerpt, stable identifier, original link and bookmark. Open the [**Publication timeline**](docs/search.md#publication-timeline) below the answer to filter by year, inspect the matching papers and export the visible records as CSV. [Compare papers](docs/search.md#compare-publications) side by side or [download an SVG figure](docs/search.md#publication-figures) of the filtered counts.
4. In **Auto**, ask “What are the limitations of study 2?” to reuse the prior evidence set. A new subject triggers a fresh search. **Stop** ends the run. Closing the tab leaves it running. Open the same chat again to reconnect. If a worker stops mid-search, Solvio can [resume unfinished public lookups](docs/search.md#recover-an-interrupted-search) once and keep saved source responses.
5. Export a transcript as Markdown with source excerpts and query history. Attachments are omitted from the export. Saved sources survive deleting a chat and can be exported separately as text, RIS or BibTeX. Verify author lists and truncated fields before importing into a manuscript.

Open **Sources** to check [publication alerts](docs/search.md#publication-alerts) for corrections, concerns and conflicting identifiers. Follow the linked notices before citing a finding. In Deep research and Investigation, you can [select a separate citation reviewer](docs/models.md#choose-a-citation-reviewer) and reasoning level before sending. Open [**Citation review**](docs/search.md#check-quantitative-claims) to check outcome values, visit timing, site coverage and [potential overclaims](docs/search.md#check-for-overclaims) with the quoted passage and download the review as CSV. [Recheck citations](docs/models.md#recheck-citations) with the same reviewer or another model while keeping the original answer and evidence.

For a [PubMed inventory](docs/search.md#pubmed-inventories), choose **Literature** and ask “How many melanoma papers list Stanford University as an affiliation from 2021 to 2025? Graph by year.” With direct NCBI search, inspect the matching publications by year, review metadata alerts and download all checked PMIDs as CSV. Select **Screen phrases** to prioritize titles and abstracts and see the matched phrases beside each paper. Choose [Review abstracts](docs/search.md#review-selected-publications) to screen up to ten papers with optional AI suggestions, record your decisions and synthesize up to five included publications in the same chat. Queries above 2,000 matches return a count and the exact query.

[Check reference coverage](docs/search.md#check-reference-coverage) against a list of known relevant PMIDs. Compare searches in the same chat, inspect missing papers and export the audit. [Check for possible participant overlap](docs/search.md#compare-study-results) before treating publications as independent studies. Use the [study population explorer](docs/search.md#explore-study-populations) to inspect related reports and check possible subgroups in chat. Project reviewers can [record their assessment](docs/search.md#assess-participant-overlap) with supporting passages from both reports.

[Combine completed reviews](docs/search.md#combine-completed-reviews) to compare up to 15 included papers across batches in the same inventory. In a lab project, [request an independent screening](docs/search.md#independent-screening-in-a-lab-project) to compare votes, resolve disagreements with a recorded rationale and export final decisions without sharing the private chat. [Synthesize final inclusions](docs/search.md#synthesize-final-inclusions) directly from the project to compare selected passages and check claims in a new private chat. [Combine finalized screenings](docs/search.md#combine-finalized-screenings) from different inventories to compare up to 15 papers. [Compare conflicting decisions, criteria and excerpts](docs/search.md#review-conflicts-across-screenings) and record a follow-up for held-out papers. [Trace screening flow](docs/search.md#trace-screening-flow) from repeated PubMed IDs to selected passages and download the figure as SVG or its counts as CSV. [Inspect the papers behind each count](docs/search.md#inspect-screening-records) and export the full screening history as a project CSV.

For a [trial inventory](docs/search.md#clinical-trial-inventories), select **Clinical trials** and ask “How many trials are recruiting at Stanford University?” Filter by overall study status, inspect the matching facilities and export the registry records as CSV.

For an [institutional funding overview](docs/search.md#recipient-awards), ask “Graph grants and funding at Stanford University for the past five years.” Inspect the annual counts and amounts, filter the award table or download all included applications. The search uses the exact recipient name and covers completed federal fiscal years.

For a funding review, ask [NIH RePORTER](docs/search.md#research-funding) “Which funded projects study early detection of pancreatic cancer?” Inspect the recipients, contact investigators and individual fiscal-year amounts. Export the award records as CSV. Choose [**Find papers**](docs/search.md#find-papers-linked-to-a-project) for one award or **Compare projects** to explore shared publications across up to five core projects. Select up to ten abstracts for a cited report or [preview titles and years](docs/search.md#screen-linked-publications-across-projects), screen papers in batches and combine the evidence with links back to each project.

[General web search](docs/search.md#general-web-search) can run automatically for public information and broad search requests. Ask for a web search directly or limit sources under **Search options**. Personal searches run on Send unless you request review. Lab web searches require review. Solvio labels unverified web snippets separately from indexed abstracts and trial registrations. Choose DuckDuckGo without a key, configure Serper or disable web search for the installation.

[**Project → Watches**](docs/search.md#monitor-pubmed) runs approved daily or weekly PubMed searches. Review newly found abstracts in the project digest and add relevant studies to your library. Each check covers up to 60 matches. The bell links to each updated digest and tracks unread matches separately for every researcher. Review and export the last 30 checks to identify incomplete searches.

Choose [**Investigation → Study review**](docs/search.md#study-review) to approve PubMed searches, extract passages from up to five abstracts, compare findings and check citations in one chat. Use the automatic sample or [screen studies](docs/search.md#screen-studies) yourself and export your decisions. Use [Cross-study checks](docs/search.md#compare-study-results) to inspect opposing changes, compare populations and methods, and export pairs of quoted results. Open [Synthesis report](docs/search.md#prepare-a-research-synthesis) for a printable summary with linked evidence, open questions and the history of citation checks. The [Outcomes & follow-up template](docs/search.md#compare-outcomes-and-follow-up) separates enrollment from analysis denominators and planned endpoints from observed results. Expand **Methods checks** to compare the passages behind each review question. Verify the source text, [save the selections to a project](docs/search.md#save-and-review-evidence), [add your own evidence questions](docs/research.md#custom-evidence-fields), [save a reusable template](docs/research.md#reuse-evidence-templates) and export a corrected CSV or printable evidence brief. Lab members can [compare two independent passage selections](docs/research.md#resolve-reviewer-disagreements) and record a resolution. Restricted PostgreSQL installations need the [study review upgrade](docs/postgres.md#upgrade-for-study-review).

Choose [**Investigation → Adaptive**](docs/search.md#adaptive-investigation) to let the model assess the first PubMed results and propose one additional search. Inspect the paper that prompted it, [revise the terms](docs/search.md#revise-a-follow-up) if needed, and approve or decline the lookup. Enable [**Multi-step research**](docs/search.md#multi-step-research) to let Solvio reassess new evidence and propose a third search. For a trial comparison it can select a paper, show the registration ID in its abstract and check the exact ID against ClinicalTrials.gov with your approval. Open [**Claim review**](docs/search.md#review-multi-step-claims) to compare citations for each statement, filter for conflicting or incomplete evidence and export the review. [**Investigate claim**](docs/search.md#investigate-a-flagged-statement) starts a fresh search from a flagged statement in the same chat and marks records that appeared in the original search. Restricted PostgreSQL deployments need the [multi-step accounting policy](docs/postgres.md#upgrade-for-multi-step-research).

To check a study against its registration, use [**Investigation → Trace a trial**](docs/search.md#trace-a-trial). Review a PubMed search, inspect the highlighted trial ID in the retrieved abstracts and decide whether to look it up on ClinicalTrials.gov. Each search needs separate approval. After an exact lookup, [compare primary outcomes and timing in chat](docs/search.md#review-registered-and-published-outcomes), check the supporting passages and record your assessment.

For a [descriptive summary](docs/analysis.md), choose **Tools → Data** in chat, open **Example datasets → Try sample data** or a public CSV or TSV, then select **Choose columns manually**. Review the missing values and column type, run the summary and select a bar to inspect its rows. For numeric measurements, [compare groups](docs/analysis.md#compare-groups) or [explore correlations](docs/analysis.md#scatter-plots-and-correlation) and export a vector box plot or scatter plot. Save **Analysis JSON** and keep the original file to [replay the analysis](docs/analysis.md#replay-an-analysis) and check the results later. This tool keeps the table in your browser and makes no model calls.

To [ask about a table](docs/chat-analysis.md#ask-and-calculate-in-chat), attach a public CSV or TSV with **+** or drop it into chat. Ask “Does CRP differ by treatment arm?” using your column names and press **Send**. For supported questions, Solvio calculates locally and saves the result and figure in the conversation. Plotted values can include individual observations. Keep the original file for replay.

For local review before saving, choose **Review settings** or **Tools → Data**. **Artifacts** keeps the figure, source rows, method and versions in this tab until you leave the data chat or reload. Download results or, when signed in, choose [**Save to project**](docs/chat-analysis.md#save-to-a-project) for built-in analyses on local tables. This uploads the full table and result to the server. Everyone with project access can reopen the analysis under **Artifacts**.

For a public GWAS, use **/gwas** and save a selected variant to chat. Open **Investigate in PubMed** and choose [**Compare biological hypotheses**](docs/search.md#compare-biological-hypotheses). Review reported trait associations, tissue RNA levels and protein interactions alongside alternative explanations and the papers that could help distinguish them.

For a public single-cell dataset, [inspect an AnnData file](docs/anndata.md) in Data Chat or from the command line. [Build the analysis image](docs/system.md#optional-python-runners) and enable the local Podman pilot first. In Data Chat, ask “How many study participants have data at every visit in each cohort?” [Review the proposed checks](docs/anndata.md#plan-from-a-question), approve the field mapping and coverage run, then export a vector figure or printable quality report. For numeric observation annotations, [plot donor medians and quartiles by cohort and visit](docs/anndata.md#summarize-donor-medians) or [compare changes within participants](docs/anndata.md#compare-two-visits). You can [save a checkpoint and resume in chat](docs/anndata.md#resume-a-paired-analysis) before selecting two visits. [Save an interactive AnnData chart in chat](docs/anndata.md#discuss-an-anndata-result) and ask about a selected group. [Download and verify a reproducibility bundle](docs/anndata.md#export-and-verify-a-bundle) to share the results, methods draft and workflow.

Administrators can enable [public dataset imports](docs/public-datasets.md) for Data Chat. [Ask for a table in chat](docs/public-datasets.md#ask-for-a-table-in-chat), review the source and license, then fetch a verified table. Download **Public analysis JSON** to replay a browser calculation with the same CSV. Imports default to offline. Podman jobs have no network access.

The browser suggests a calculation without sending the file or question. **Ask model to plan** lets you review and send the question and selected column IDs, names and types to the chosen model. The four built-in methods run in the browser. The optional [rootless Podman pilot](docs/visit-pilot.md) compares pooled visits with participant means in two linked plots after a separate review. Reopen a background job under **Tools → Data → [Recent runs](docs/visit-pilot.md#recent-runs)** for 24 hours with the original table. Choose **[Bootstrap](docs/chat-analysis.md#browser-bootstrap)** to estimate a mean, median or paired change with Python in this tab. Check the measurements, unit and seed, then select **Review browser run → Approve & run in browser**. Download the plot, script, run record or numeric input. Free-form edits are download-only.

The optional [container pilot](docs/bootstrap-pilot.md) adds **Server container** for background runs, 24-hour recovery and [histograms](docs/analysis-environments.md#ask-for-a-histogram). You can reopen either type of result under **Artifacts → Python runs**. Browser results clear when you leave the data chat or reload. Keep the original table and **Run JSON** to [replay a bootstrap run](docs/chat-analysis.md#replay-a-bootstrap-run) and compare the saved estimate and interval with a fresh calculation in your browser. For [independent reproduction in Jupyter](docs/chat-analysis.md#reproduce-in-jupyter), download **Notebook ZIP** and **Numeric input** separately. The ZIP leaves out measurements and saved results.

For the optional Linux Docker adapter and the standalone Pyodide benchmark, see [analysis engine previews](docs/execution-portability.md).

For a [3D imaging simulation](docs/scatter-pilot.md), enable the optional single-user Podman pilot. Choose **Tools → Data → Example datasets → Try a 3D scatter plot** to simulate fluorescent bead positions with a known tilt. Review the restricted NumPy program, approve the run and rotate the plot to inspect the tilt. Solvio can [suggest edits](docs/scatter-pilot.md#review-a-suggested-edit) for common NumPy shorthand. Failed scatter and bootstrap jobs allow [one reviewed retry](docs/chat-analysis.md#review-a-failed-run).

In regular chat, the plus button accepts UTF-8 TXT or Markdown up to 40,000 characters, or a public text-based PDF up to 12 MiB. Choosing a CSV or TSV opens the data chat. To send its text with a regular question, choose **Use as a text attachment instead** (40,000 characters maximum). PDF.js extracts up to 80 pages and approximately 40,000 characters in the browser. Only the extracted text and filename are stored and sent with the question. Image-only PDFs require OCR elsewhere. In regular document chat the model reads extracted text. Calculations require a separate analysis workflow.

### Track work across chats

Open **Research activity** in the sidebar. The badge counts runs in progress and plans awaiting review in your current workspace. Filter by status or project and select a question to open that exact turn. **Review** takes you to the saved plan so you can check the destinations and queries before approving. These [private run details](docs/search.md#research-activity) are visible only to the chat author in Solvio.

Use the **Notifications** bell for unread answers, failed runs and [plans awaiting review](docs/search.md#notifications). Select an alert to open the exact turn. Read status follows your account across devices within the same workspace. Marking an alert as read leaves the approval decision to you.

### Start a research project

1. Choose **New project** in the sidebar. Ask a question in **Chats**, or open **Manage chat** beside an existing chat to move it into the project.
2. Open **Library** and add a saved citation, upload a public document, or import a Zotero collection exported as **CSL JSON**. The import is a one-time copy of citation details and abstract excerpts. Select up to 100 records and 200 KiB per file. Each project holds 200 records. Solvio ignores attachment paths and supplied URLs. It builds DOI links from recognized identifiers.
3. Search by topic, title, author, DOI or text. **Ranked** puts likely matches first, even when a record lacks some terms. **All terms** requires each word. Narrow by source or expand a title to inspect the full saved excerpt. Select up to five records totaling at most 60,000 excerpt characters, then choose **Ask Solvio**. For additional context, select the record count above the composer.
4. Save observations in **Notes** or use **Add answer to project notes** under a completed response to review and save the answer with numbered references. Download notes as Markdown and the library as RIS. Use **Project settings** for instructions, renaming and deletion.

**[Evidence tables](docs/research.md#build-an-evidence-table).** Select up to five publications in the project Library and choose **Evidence table**. Compare study design, populations, sample sizes, methods, findings and limitations. Review exact passages manually or preview a model request, flag conflicts and export an annotated CSV. The project keeps the original suggestions and latest reviews alongside each record.

**Related terms.** Ordinary library search runs in the browser. Choose **Related terms** to review a query and its destination. **Send search to model** sends the query text alone to the selected model with a request for synonyms. Review suggested terms individually. Accepted terms broaden the ranked search, and editing the query clears them. Model calls may incur charges.

**What gets sent.** Project membership alone adds no context. Use **Add project context** to include specific notes, instructions or papers for one question. That turn skips public search and earlier dialogue. The configured model receives the question, selection and any attachment. Select materials again for a follow-up. The next turn starts with fresh history. Normal search modes can send generated terms to public databases.

**What remains.** Each question keeps a copy of the materials used. Removing a library record leaves those copies intact. Deleting a project removes the library, notes and instructions and keeps its chats under Recent chats. Bookmarks remain independent. Transcript exports include cited excerpts, which may contain uploaded text. Review them before sharing.

### Try a lab workspace

Sign in or register, then open **Personal workspace → New lab** above New chat. Give the lab a name. Use the workspace switcher to return to your own projects or work in another lab. The switcher appears only for registered accounts. Save drafts before switching.

Under **Members**, the lab owner can add a registered researcher by exact username. This immediately grants access to projects shared with the whole lab. Solvio sends no email or invitation. Check the username and role before adding someone.

| Capability | Reader | Editor | Owner |
| --- | --- | --- | --- |
| Inspect and export shared project materials | Yes | Yes | Yes |
| Ask questions with approved models in private lab chats | Yes | Yes | Yes |
| Create projects, edit instructions and notes, add or remove library records | | Yes | Yes |
| Delete projects, manage members, models and limits, view lab activity | | | Yes |

**Project access.** Existing lab projects remain visible to everyone in the lab. Owners can select **Start with owner access only** when creating a project. Under **Workspaces → Projects**, select a project, choose **Owner and selected members**, check the names and save. An empty selection limits access to the owner. Each member retains their lab role. Editors create lab-wide projects.

**Sharing.** Everyone with project access can read its library, notes and instructions. Chats and bookmarks start private. Editors and lab owners can [share a read-only chat version](docs/search.md#shared-project-chats) through a chosen answer. Members can search shared versions and start a private follow-up from one answer or source. Saving an answer to shared notes or adding a bookmark to a lab library shares the copy. The owner can see activity metadata, including who started a run. Switching labs keeps histories and bookmarks separate. Existing personal data remains personal after migration.

**Activity.** Under **Workspaces → Activity**, owners can [review project access and exports](docs/activity.md), filter by project and save the displayed events as JSON. Opening a shared project or loading its context records a data request. Solvio checks current access again before preparing a shared notes or RIS export.

**Models.** A new lab starts with the server’s default route and default reasoning. Under **Models**, approve additional models and optional reasoning settings. Deselect every model to pause new model requests. These controls apply to this lab alone. Downloaded exports and personal workspaces need separate governance.

**Limits.** Owners can open **Workspaces → Limits** to restrict public search sources and set a shared daily request limit. Under **Only selected sources**, choose **Review first** to require researchers to approve their own queries before Solvio contacts a particular source. Labs inherit server search settings and have unlimited requests by default. A blank limit allows unlimited requests and zero pauses new requests. Review [lab permissions and counting rules](docs/search.md#lab-limits) before changing access.

**Model usage.** Review provider-reported tokens in each answer and in Markdown exports. Lab owners can see daily totals and optionally [set a daily model budget](docs/models.md#daily-model-budgets) under **Workspaces → Limits**. Cost estimates require [operator-supplied rates](docs/models.md#usage-and-cost-estimates). Each call can exceed its reserve.

**Chat retention.** Under **Workspaces → Limits → Chat retention**, owners can block deletion with a lab-wide hold, review a one-time cleanup, or authorize [daily cleanup](docs/retention.md). Cleanup covers private lab chats of current and former members. Scheduling starts off and requires a server job. Placing a hold switches scheduling off.

**Access changes.** Removing a member blocks new access and stops their pending lab runs. Previous exports and data already sent to providers cannot be recalled. Removing a member keeps their workspace history in the database. Re-adding that account restores access to surviving unrestricted history. Restricted projects need a new grant. Removing project access stops affected runs and hides private chats that used that project, including moved chats. This protection persists after project deletion. Previously saved bookmarks are independent copies.

This is a public-data preview. The optional [PostgreSQL profile](docs/postgres.md) adds database row policies for projects, papers, bookmarks, chats, runs and lab activity. Workers receive short-lived access to claimed jobs. Authentication, membership and grant administration still rely on application checks. Live identity provider validation, broader database isolation, expanded auditing and backup restore drills remain on the [roadmap](docs/roadmap.md#remaining-work).

### Accounts and data

Each guest session gets a private history after creating a project or asking the first question. Register from the sidebar to keep it across devices. Signing into a different account discards guest work. Guest application data can persist after browser session expiry. Guest data has no automatic retention schedule. Keep the development server on loopback.

**Local accounts are the default for every deployment.** Development allows self-registration. Production defaults to administrator-created accounts with guests and registration disabled. Small organizations can run entirely with usernames and passwords. An administrator can optionally enable [Microsoft Entra ID](docs/entra.md), one or more [OpenID Connect providers](docs/oidc.md), or both. Each identity requires explicit linking to a Solvio account. Offline tests cover simulated issuers. Live provider pilots are pending.

Create an administrator with `uv run manage.py createsuperuser` and visit [Django admin](http://127.0.0.1:8430/admin/). Staff can also open **Administration** from the account menu. In [Appearance](docs/system.md#workspace-appearance), researchers can follow their system display or choose a light or dark theme and palette. Superusers can [configure the organization name, wordmarks and colors](docs/system.md#organization-branding) for the installation.

Use lowercase usernames for researcher accounts. The admin includes users and groups. It also shows read-only run metadata on installations without the optional PostgreSQL policies. Research content is stored in the database and accessible to its operators.

## Configuration

[Inspect the tool registry](docs/search.md#tool-registry) with `uv run manage.py inspect_tools` offline. [Configure public search services](docs/search.md) to use direct NCBI PubMed (default) or Europe PMC for abstracts. Limit outbound searches by service or disable them altogether. [Review destinations and limits](docs/search.md#public-request-limits) before sending queries. Search history and Markdown exports show the host, elapsed time, retries and request count for each lookup.

Copy [.env.example](.env.example) to `.env` if needed. Restart the web service and workers together after changes. The server defines a list of enabled models. Select one and its supported reasoning setting from the toolbar. See [model configuration and controls](docs/models.md). Use a model that can stream text, follow JSON search instructions and handle the document context.

| SOLVIO_PROVIDER | Configuration |
| --- | --- |
| `ollama` | Defaults to `SOLVIO_MODEL=ergo:cloud` and `SOLVIO_BASE_URL=http://localhost:11434`. Local inference is available for capable hosts with cloud-only mode disabled. |
| `openai` | Set `SOLVIO_MODEL`, `SOLVIO_BASE_URL` including a version path such as `https://api.openai.com/v1`, and `SOLVIO_API_KEY` where needed. Uses streaming Chat Completions with optional bearer authentication. |
| `anthropic` | Set `SOLVIO_MODEL` and `SOLVIO_API_KEY`. Uses streaming Messages under `https://api.anthropic.com/v1`. |
| `bedrock` | Set `SOLVIO_MODEL` to a ConverseStream-compatible model or inference profile ID and `AWS_REGION`. Uses the AWS SDK credential chain. |

For PostgreSQL, set `DATABASE_URL=postgresql://user:password@host:5432/solvio` and run `uv run manage.py migrate` against an existing database. For restricted database roles, follow the [profile upgrade instructions](docs/postgres.md#upgrade-for-pubmed-watches) before restarting either service. Changing the URL does not transfer records. SQLite is intended for local development. See the [architecture guide](docs/architecture.md) before any network deployment.

## Verification

```sh
uv run pytest -q
uv run ruff check
uv run ruff format --check
uv run manage.py check
uv run manage.py makemigrations --check
npm test --prefix frontend
npm run build --prefix frontend
```

Tests use a separate Django test database, simulated model responses and synthetic records. To repeat against PostgreSQL, point `DATABASE_URL` at an isolated development server with permission to create a test database. Keep live credentials out of tests.

The offline suite tests authorization, evidence handling, provider request formats, worker behavior and deployment policy. Run `uv run manage.py benchmark_review --offline` to check for missed errors and false alarms on 20 pairs of fictional claims. To score a configured model on six synthetic citation cases, run `uv run manage.py benchmark_review`. This optional command makes a live inference request and may incur charges. The examples test a few expected behaviors. Human evaluation is still required before scientific use.

Run `uv run manage.py benchmark_investigations` to [compare Fixed and Adaptive investigations](docs/investigation-evaluation.md) on eight synthetic cases offline. Add `--suite trials` to check [multi-step trial selection and passage suggestions](docs/investigation-evaluation.md#multi-step-trial-benchmark) on 12 synthetic scenarios. Use `--json` for per-case traces. Adding `--route` sends synthetic content to the chosen model and may incur charges.

The [public trial benchmark](docs/investigation-evaluation.md#public-trial-review) checks registry links, passage suggestions and citation warnings on four published studies. It supports separate reviewer packets and offline replay after the first download.

With R installed, run `Rscript --vanilla benchmarks/cohort.R` to [compare the cohort chart and CSV with independent R calculations](docs/chat-analysis.md#check-cohort-results-against-r) on public longitudinal data. This optional check runs offline.

**[Analyze a table in chat](docs/research.md#bring-a-result-to-chat).** Attach a public CSV or TSV and describe the analysis you need. Review the method and save the result with settings to revise it later. For example, ask “Can you tighten the FDR to 1% and redraw the plot?” after saving a differential expression comparison.

**[Research computing and HPC](docs/hpc-testing.md).** Use `/nfcore` to compare published releases. The catalog cannot execute pipelines on your files. [Explore a precomputed synthetic comparison](docs/hpc-testing.md#open-a-verified-result-in-chat) or inspect [Nextflow availability](docs/hpc-testing.md#try-a-sample-in-chat) in chat. Configured development runners support fixed synthetic tests with explicit authorization. [Project recovery](docs/hpc-testing.md#recover-an-interrupted-run) and [single-node Slurm tests](docs/hpc-testing.md#run-a-disposable-test-cluster) are developer pilots. Institutional submission remains planned.

For the reproducible SciFact benchmark and instructions for scoring a lab reading list, see [Evaluating library search](docs/retrieval.md).

See [product design, research and release waves](docs/product.md) and [service boundaries and operations](docs/architecture.md).
