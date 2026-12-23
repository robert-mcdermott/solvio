# Solvio roadmap

Updated December 22, 2026 · [GitHub releases](https://github.com/robert-mcdermott/solvio/releases) · [Changes since the last tag](https://github.com/robert-mcdermott/solvio/compare/v0.7.0-alpha.4...main) · [Design and verification criteria](product.md)

| Status | Scope |
| --- | --- |
| **Published** | [v0.7.0-alpha.4](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.4) adds [multi-round investigations, linked publication screening and reviewed workflows](#released-in-alpha4). |
| **In progress** | [Wave 2 · Tool selection and planning](#wave-2--tool-selection-and-planning). Connect research goals to reviewed searches and browser calculations in chat. |
| **Awaiting independent evaluation** | [Wave 1 · Complete a task in chat](#wave-1--complete-a-task-in-chat). Validate the analysis, revision and reopening flow with researchers. |
| **Next alpha** | Demonstrate the complete analysis and revision flow on a fresh install with a researcher-provided public table. [Release checks](#next-prerelease) still apply. No tag or date is set. |
| **Deferred** | Additional scientific domains, catalog expansion and institutional execution until the core chat workflow is dependable. |

All current builds are research previews for public, non-sensitive data. Some features require optional services or analysis environments.

## Persistent research files

[Use the data library in chat](data-library.md). A saved file keeps its native bytes. Chat capabilities depend on format and size.

- [x] **Personal and shared project libraries.** Upload, list, rename, version, download and delete files. Apply membership and project restrictions, capacity limits and lab activity logging.
- [x] **Storage adapters.** Use private filesystem storage or S3-compatible storage with opaque keys and database metadata. Retry deferred object deletions.
- [x] **Chat references.** Complete authorized filenames with `@`, calculate supported CSV and TSV results in chat, inspect JSON, FASTA and VCF, and check HDF5 and R file headers. A fresh chat can start in the referenced project.
- [x] **Versioned replay.** Check the pinned version and digest for saved table calculations, including after replacement. Test browser replay, denied access, cross-project isolation, checksums and cleanup.
- [x] **Large file summaries.** Store up to 256 MiB per file, verify downloads in chunks and scan CSV, TSV, JSON Lines, FASTA and VCF in a browser worker, including gzip. Summarize nested numeric fields and export histograms and counts from chat.
- [x] **Local runner integration.** Review and run generated Python against small library tables or inspect AnnData in Podman. Record the input version with the result. Tested in Chromium with an isolated Podman runner.
- [x] **[Analyze from storage](data-library.md#run-from-storage).** Inspect HDF5 and Parquet or summarize a numeric field in those formats and CSV or TSV using an isolated personal Podman runner. Return distributions, exports and provenance to chat without downloading the input to the browser.
- [x] **[Excel and two-file analysis in chat](data-library.md#compare-groups-and-fit-models).** Inspect visible worksheets, select a sheet by name, join two stored tables by unique key, and estimate differences in means, Pearson correlations and linear regressions. Export interval plots and results. Checked against R on synthetic data. Personal Podman runner only.
- [x] **[Discover related tables and recommend analyses](data-library.md#discover-relationships-across-files).** Profile one or two referenced files, locate matching worksheets and validate candidate IDs without exposing the identifiers to chat. Resolve ambiguous matches in the conversation. Offer methods based on field types and save the selected analysis as an illustrated HTML report. Personal storage runner only.
- [x] **[Investigate associations across stored tables](data-library.md#investigate-an-association).** Separate complete-record selection from covariate adjustment, examine alternative adjustment sets and missing-data scenarios, and compare two subgroup slopes with a joint interaction model. Show one report in chat with exportable results. Uses the personal Podman runner.
- [x] **[Select a model from the question and stored data](data-library.md#choose-the-model-in-chat).** Investigate binary outcomes, right-censored survival or repeated continuous measurements in chat. Include model diagnostics, sensitivity checks, subgroup contrasts and an illustrated report. Verify estimates and intervals against R.
- [x] **[Refine stored investigations in conversation](data-library.md#refine-an-investigation-in-chat).** Change adjustments or subgroup checks, compare the original and revised estimates on shared records, and save each figure and report with its model settings and file versions.
- [x] **[Check which findings hold up](data-library.md#check-which-findings-hold-up).** Automatically test exposure curvature, nonlinear adjustments, alternative uncertainty estimates and participant weighting. Explain direction changes and unresolved findings in chat, figures and exports.
- [x] **[Compare a stored model with published studies](data-library.md#compare-a-stored-model-with-published-studies).** Link a saved estimate to a bounded PubMed investigation, follow up possible disagreements and combine the model figure with sourced findings and uncertainty in a chat report.
- [x] **[Test the full chat workflow on two public datasets](investigation-evaluation.md#public-data-from-first-question-to-pubmed-report).** Verify model roles, estimates and intervals against R, run live PubMed comparisons with Anthropic Haiku 5.5 and check report exports and replay.
- [x] **[Compare study designs and measurement scales](investigation-evaluation.md#survival-repeated-measurements-and-multiple-centers).** Test three additional public datasets through chat, check first-event and repeated-measurement interpretations, and flag possible cohort overlap in linked publications.
- [x] **[Compare institutions directly in chat](data-library.md#compare-institutions-in-chat).** Fit an association within each site and after leaving each site out, flag sparse data and compare heterogeneity across eligible estimates. [Checked against R](investigation-evaluation.md#site-comparisons-through-chat) for four model families.
- [x] **[Investigate differences between sites](data-library.md#compare-institutions-in-chat).** Separate row exclusions from adjustment, compare field distributions, explain influential sites and carry the findings into the chat and HTML report. [Independent R and browser checks](investigation-evaluation.md#site-comparisons-through-chat).
- [x] **[Start with a research objective in chat](data-library.md#start-with-a-research-objective).** Inspect a referenced table, clarify the exposure, match a design, run an investigation and compare revisions. Offer question-only model assistance for unfamiliar wording. [Evaluation](investigation-evaluation.md#research-objectives-in-chat).
- [x] **[Investigate two linked datasets in chat](data-library.md#investigate-two-linked-files).** Discover one-to-one links, check unmatched records, clarify the objective and investigate reversals on the same observations. Include both files and the checks in one report. [Browser and R evaluation](investigation-evaluation.md#linked-investigations-in-chat).
- [x] **[Link participants and visits in chat](data-library.md#link-participants-and-visits).** Resolve the analysis unit across two to four files. Align repeated records by participant and visit, cluster estimates by participant and protect single outcomes from duplication. [Browser and R evaluation](investigation-evaluation.md#participant-and-visit-units-in-chat).
- [x] **[Investigate changing exposures across linked files](data-library.md#investigate-time-varying-exposure).** Align labs to outcome visits within a specified lookback, fit participant random intercepts and compare within-person and between-person estimates. Report sensitivity to missing visits and measurement timing in chat. [Browser and R checks](investigation-evaluation.md#linked-mixed-models-and-missing-visits).
- [x] **[Select longitudinal models across linked files](data-library.md#select-a-trajectory-in-chat).** Compare linear and quadratic time, correlated participant slopes and multiple imputation of missing outcomes. Fit [time-dependent Cox models](data-library.md#update-a-survival-exposure-over-time) for a changing exposure. [Independent R comparisons](investigation-evaluation.md#trajectory-selection-and-time-updated-survival).
- [x] **[Validate baseline survival models on independent cohorts](data-library.md#validate-a-survival-model-in-another-cohort).** Score frozen models, compare alternative specifications, inspect calibration, predictor ranges and censoring in chat. [Public cohort tests](investigation-evaluation.md#external-survival-validation) exercise both censoring assumptions and compare exported calculations with R.
- [x] **[Compare candidate predictors in chat](data-library.md#compare-predictors-in-chat).** Start with an outcome, inspect a table, investigate sign reversals, check prediction gains and revise the comparison in one follow-up. [Two checks against R](investigation-evaluation.md#outcome-first-predictor-comparisons) cover continuous and binary outcomes.
- [ ] **Check predictor comparisons on a separate cohort.** Freeze the original terms and coding before scoring, report which findings transfer and distinguish changes in measurement from changes in population.
- [ ] **Extend external validation to linked, time-updated models.** Evaluate new visit schedules, informative loss to follow-up and changing covariates across independent studies. Confirm proposed corrections on a third cohort and test ambiguous requests with first-time researchers.
- [ ] **Larger research files.** Support resumable uploads, range reads and indexed formats. Validate large-file behavior on a live S3-compatible deployment. Extend storage analysis to paired differences and participant-specific trajectories.
- [ ] **Research file priorities.** Support linked Matrix Market, feature and barcode files for sparse counts, BED and GTF/GFF3 for genomic intervals, and library references to existing GMT pathway readers. Evaluate mzTab and FCS with domain-specific checks. Keep large raw reads, alignments, spectra and images in managed external storage pending indexed access and institutional runners.
- [ ] **Execution and governance.** Extend references to approved worker and cluster tasks, recheck permissions at dispatch and execution, and define library-specific retention and hold policies.

## Chat reliability and execution

- [x] [Run a supported table question directly in chat](chat-analysis.md#ask-and-calculate-in-chat). Keep the prompt, interactive figure and replay settings together. Check file-first, prompt-first and two-cohort requests in the browser. Keep review available for uncertain choices.
- [x] Route ordinary funding counts to NIH RePORTER, show the resolved recipient and distinguish project counts from award records. Route broad discovery and time-sensitive public information to labeled web results. Run personal searches on Send unless review is requested.
- [x] Show runner availability, project workflows and catalog limits separately in chat.
- [x] [Select where to calculate from the research request](chat-analysis.md#how-solvio-chooses-where-to-calculate). Match multi-step browser analyses, bootstrap scripts, background containers and scheduled project visits. Check the requested engine before approval and offer a browser alternative when available.
- [x] Run a [first-use check](../benchmarks/first-use.md) in a fresh browser session with public data. Check the adjusted estimate and confidence interval against R, then reopen both figures.
- [x] [Choose research databases from the question](search.md#ask-for-records-and-follow-up-in-chat), carry public web terms into short follow-ups and reuse retained sources for cited tables. Test dataset discovery, gene locations and protein accessions in chat.
- [ ] Observe researchers tackling their own unfamiliar questions without coaching. Record first-attempt completion, misrouting, unnecessary approvals and recovery separately.
- [x] Take a [public birth-weight table](../benchmarks/first-use.md#choosing-where-to-run-a-calculation) through a reviewed bootstrap script, rootless Podman, an independent median check in R, replay in browser Python and a saved chat figure.
- [x] Generate [transformed linear regressions](chat-analysis.md#check-a-regression-in-a-container) in personal chat, verify results independently in the browser and return an interactive coefficient plot. Tested against R on a public table with a dropped status connection.
- [x] [Explore a new table in chat](chat-analysis.md#explore-a-new-table). Use the question and predictor type to select profiling, pairwise group comparisons or linear and quadratic diagnostics. Check public R reference results and reopen interactive figures, reports and code in chat.
- [x] [Investigate a table in chat](chat-analysis.md#investigate-a-table-in-chat). Profile the data, check a continuous outcome against a group or numeric predictor, adapt a sensitivity refit to flagged or influential rows and produce an illustrated report with replay and R code. [Check both fits against R](../benchmarks/first-use.md#investigating-a-table-in-chat).
- [x] [Compare adjusted models in chat](chat-analysis.md#compare-adjusted-models-in-chat). Suggest potential confounders for review, separate adjustment from missing-data and influence checks, and export one illustrated report with R code. [Check both model families against R](../benchmarks/first-use.md#comparing-adjusted-models).
- [x] [Check interactions and curvature](chat-analysis.md#check-interactions-and-curvature) in new or saved adjusted analyses. Retain the primary fit, flag sparse or fragile subgroup comparisons and update the report, conditional effects figure and R script. [Compare the results with independent R fits](../benchmarks/first-use.md#checking-interactions-and-curvature).
- [x] [Refine adjusted models in chat](chat-analysis.md#refine-a-model-in-chat). Fit planned interactions and curvature together, compare held-out prediction errors with each term removed, and revise the report when apparent signals weaken. [Check joint and held-out results in R](../benchmarks/first-use.md#checking-interactions-and-curvature).
- [x] [Validate a fixed model on another cohort](chat-analysis.md#validate-a-model-on-another-cohort). Score a researcher-supplied second table in chat, compare population shifts and errors, and replay both inputs. [Check the calculations against independent R fits](../benchmarks/first-use.md#checking-two-cohorts).
- [x] [Test model recalibration on a third cohort](chat-analysis.md#test-recalibration-on-a-third-cohort). Choose an intercept or slope correction in the second cohort. Evaluate the frozen change on the third, report uncertainty and compare with training performance. [Reproduce the checks](../benchmarks/first-use.md#testing-recalibration).
- [x] [Compare a frozen model across sites](chat-analysis.md#compare-model-performance-across-sites) in chat. Show site-specific baselines, error gaps, bias, training range checks and an exportable report. Check public data partitions against R.
- [x] [Evaluate transfer across institutions](../benchmarks/first-use.md#independent-institution-checks) using the UCI heart disease databases and NCCTG institution codes. Compare browser results, independent R fits and exported scripts on held-out sites.
- [x] [Investigate prediction errors and test corrective strategies](chat-analysis.md#test-recalibration-across-sites) with separate training, calibration and multi-site test data. Explain bias and residual spread, missingness, inconsistent results and uncertainty in chat.
- [x] [Compare alternative specifications, missing predictor strategies and population mix](chat-analysis.md#compare-model-specifications-on-independent-data) in three-cohort chat investigations. [Check predictions on later observations and separate institutions](../benchmarks/first-use.md#generalization-checks) with R and browser replay.
- [x] [Fit and pool 20 additive regressions](chat-analysis.md#fit-and-pool-regressions-with-missing-predictors) with continuous predictors and nested gaps. Compare complete cases, inspect donor support and reproduce the estimates in R.
- [x] [Check statistical interpretations before display](chat-analysis.md#check-an-interpretation-in-chat) for saved regressions, forest plots, bootstrap intervals and group contrasts.
- [x] [Test ridge regression and multiple imputation for prediction](chat-analysis.md#ridge-regression-and-multiple-imputation). Check the agent’s error comparisons against the saved results before publishing an interpretation in chat. [Reproduce three public checks](../benchmarks/first-use.md#ridge-and-imputation-checks).
- [x] [Model repeated measurements in chat](chat-analysis.md#model-repeated-measurements-in-chat) with a participant random intercept, group-by-time contrasts, final outcome sensitivity and independent numerical checks. [Public benchmark](../benchmarks/first-use.md#repeated-measurements-and-dropout).
- [x] [Compare longitudinal trajectories](chat-analysis.md#compare-longitudinal-trajectories-in-chat) at irregular times with participant-specific random slopes, quadratic trends, automatic AIC ranking and [independent R checks](../benchmarks/first-use.md#longitudinal-model-comparison).
- [x] [Check prediction and missing visits](chat-analysis.md#check-prediction-and-missing-visits) with natural cubic splines, five-fold participant validation, earlier and terminal gap scenarios and independent R comparisons.
- [x] [Pool missing visits and validate on a second cohort](chat-analysis.md#pool-missing-visits-and-validate-on-a-second-cohort) in chat. Check pooled uncertainty across three assumptions and compare frozen predictions with observed outcomes in a separate table. [Public data checks](../benchmarks/first-use.md#longitudinal-imputation-and-external-validation) cover masked outcomes and a small independent growth study.
- [x] [Investigate longitudinal prediction errors across institutions](chat-analysis.md#investigate-longitudinal-prediction-errors-across-institutions) in chat. Check recorded group mix, timing, precision and missing outcomes. Compare full and half bias corrections on held-out sites. [Public panel checks](../benchmarks/first-use.md#longitudinal-transfer-across-sites) cover numerical agreement and controlled measurement changes.
- [ ] Evaluate the sensitivity assumptions on externally reviewed incomplete cohorts, including cases where visit timing depends on health status.
- [x] [Verify survival, competing risks and longitudinal results](chat-analysis.md#verify-survival-and-visit-results-in-chat) using saved risk sets, hazard summaries and matched visits.
- [x] [Choose and compare missing-data strategies](chat-analysis.md#choose-a-missing-data-strategy) for single-table inference and three-cohort prediction. [Review public validation](../benchmarks/first-use.md#outcome-and-missing-data-checks).
- [ ] Replicate on partner data with verified cross-site participant separation, harmonized measurements and a prospectively reserved test population. The public benchmarks lack cross-site identifiers.
- [ ] Test unfamiliar researcher-supplied analysis goals beyond the reviewed bootstrap templates. Check script selection, reported assumptions and numerical results against independent analyses.
- [ ] Validate one versioned Nextflow workflow with researcher inputs through institutional Slurm. Confirm authorization, cancellation, recovery without duplicate jobs and return of verified results to chat.

## Delivery plan

Count a task as complete when a researcher can ask in ordinary language, supply data, review the method and permissions, run it, inspect the result, revise it and reproduce both versions after returning to the conversation. Measure this on a clean installation without developer assistance. Record trial data, failures and required services with each result. Track development pilots separately from capabilities available in production.

### Wave 1 · Complete a task in chat

**Implemented in development, awaiting independent evaluation.** Start with a normalized expression table and two independent groups. Keep the question, analysis, figure and revisions in the same conversation.

- [x] Give researchers an available calculation as the first action. Distinguish a release reference, a precomputed result, a developer test and a fresh calculation before any decision. A stopped or unauthorized runner must never lead to a dead-end approval.
- [x] Save an interactive figure and make the choice to retain settings explicit. Show what leaves the browser. Keep raw inputs local and verify them before recalculation.
- [x] Demonstrate a natural follow-up that changes a cutoff, preserves the first result and survives reload. Explain missing replay information and offer a recovery path.
- [ ] Repeat with independent researchers on unfamiliar public inputs. Record where help was needed, misrouted prompts, failure recovery and time to a correct result.

**Development check, December 16.** An isolated browser session opened both catalog examples and the analysis chooser without submitting a job. A fresh 40-row table with six sample columns produced a volcano plot. Changing the FDR cutoff from 5% to 1% retained both versions after reload. Re-selecting the original input allowed verification again. This checks the interaction with synthetic data. Independent public-data trials remain open. After building the frontend and installing Chromium for Playwright, run `uv run --group website pytest benchmarks/chat_journey.py` to repeat the [browser check](../benchmarks/chat_journey.py) against a test database.

### Wave 2 · Tool selection and planning

**In progress.** Start in the chat composer. Send a question to retrieve evidence or open a calculation plan. Choose [Tools → Plan a task](research.md#plan-a-task-in-chat) in any chat mode for model-assisted routing.

- [x] [Continue a statistical analysis in chat](research.md#adjust-a-group-comparison-in-the-same-chat). Reproduce a comparison, adjust for multiple columns, change the outcome and start a new analysis on the same table. [Browser checks](../benchmarks/first-use.md#one-file-and-four-questions) compare the saved estimates and confidence limits with R.
- [x] [Model competing events](research.md#model-competing-events) in chat. Compare Fine–Gray and cause-specific models, inspect standardized curves and interpret multiple endpoints in the same report. Reference checks cover coefficients, standard errors and standardized probabilities on public data. Independent scientific review remains open.
- [x] Show approximate simultaneous bootstrap bands on standardized incidence curves and compare a cohort-only refit. [Investigate selected estimates](research.md#investigate-an-estimate-in-pubmed) in chat and prepare a manuscript draft with figures and citation-checked evidence.
- [ ] Evaluate simultaneous coverage in independent simulations with unequal censoring, ties and sparse events. Have researchers review the comparability of papers and conclusions in manuscript drafts.
- [x] [Analyze time to first event in chat](research.md#estimate-cumulative-incidence). Review survival, log-rank, Cox or competing-risk estimates. Inspect proportional hazards on two time scales and [report several outcomes together](research.md#prepare-a-report-in-chat). R checks cover tied events and public follow-up data.
- [x] [Model a binary outcome in chat](chat-analysis.md#model-a-binary-outcome). Suggest the regression family, review event coding, plot odds ratios and interpret influence, sparse data and in-sample fit. Export HTML, SVG and R and verify revisions in chat. A browser test compares a public dataset with R. Independent scientific validation remains open.
- [x] [Fit adjusted linear models in chat](chat-analysis.md#adjust-for-multiple-variables). Review a continuous outcome, primary predictor and up to four adjustments. Compare estimates on common rows, inspect residuals, variance inflation, robust intervals and influence, then export results, methods, SVG and an R script. Verify the original table to revise the model in chat. Browser checks compare the estimates with R on 189 public observations.
- [x] [Compare researcher-provided measurements in chat](chat-analysis.md#compare-measurements-in-chat). Match a question to columns, check complete rows and study design, calculate a Welch mean difference or descriptive correlations, and export an illustrated report with R code. Browser checks cover both upload orders, saved replay and the public airquality table. Independent review of method selection remains open.
- [x] Open local review for explicit two-column scatter and grouped box plot requests when the table headers match. Researchers can still request model review. Chromium checks cover local rendering and reopening a saved scatter plot.
- [x] Preserve grouped box plots in the transcript and analysis reports with group labels, summary statistics and optional replay settings. Chromium verifies reopening and group selection. Small groups and extremes can reveal individual values.
- [x] Route direct mean and median interval requests to reviewed [browser Python runs](chat-analysis.md#browser-bootstrap). Test Pyodide in Chromium through summary save, including exclusions and seeded interval endpoints.
- [x] [Verify a container result directly in the browser](bootstrap-pilot.md#test-the-complete-chat-workflow). Chromium exercised the approval, offline rootless Podman run and Pyodide replay with a synthetic table. Estimates, interval endpoints, exclusions and seed matched exactly. Docker remains unverified for this journey.
- [x] Save aggregate bootstrap interval plots without the observation arrays. Select the estimate or sample details for follow-up, export print-width SVG and include the figure in analysis reports.
- [x] Draft [multi-step table workflows](chat-analysis.md#plan-a-table-workflow) from explicit column names in chat. Chromium tested review, calculation, project creation, workflow save and chart reload with a synthetic cohort.
- [x] [Reuse a saved workflow on another cohort](chat-analysis.md#reuse-a-workflow-across-tables) directly from the results. Chromium checked reordered columns, recovery from a duplicate mapping, fresh approval, missing pairs, one save per version and chart reload. These are in-browser calculations.
- [x] Open the latest saved table workflow by name or list workflows in project chat. Chromium verified explicit project selection, original-file replay with fresh approval and chart save without creating another version.
- [x] Compare [observed and missing rows](chat-analysis.md#reuse-a-workflow-across-tables) across workflow versions. Chromium tested saving the coverage plot in chat, reloading, selecting a step and exporting SVG and a standalone HTML report.
- [x] Route directed [paired change](chat-analysis.md#paired-measurements) requests to Python with ID checks and explicit review. Chromium verified reversed column order, duplicate ID recovery, three missing-pair patterns and an aggregate chart in chat. An isolated Podman calculation and Pyodide replay matched exactly on a synthetic table.
- [x] Verify [paired mean change on public ChickWeight measurements](chat-analysis.md#paired-measurements) through chat against R with shared bootstrap draws. Show missing visits before approval and preserve the breakdown for follow-up, SVG and reports.
- [x] Review [numbered sample sets and missing intensities](research.md#compare-protein-abundance) before testing. Check the public protein matrix through chat against R, including sample QC, exclusions, effects, adjusted p-values and reloading the saved MA plot.
- [x] Propose reference and comparison sets from directed protein requests in chat. Require review, clear confirmation on edits and leave ambiguous or incomplete groups for manual assignment. Chromium verified the public comparison from named groups through a saved plot.
- [x] Answer directed protein significance and adjusted p-value questions from the saved MA plot. Chromium checked two tested IDs and an excluded ID after reloading the public result, without model calls.
- [x] Inspect [saved steps and compare workflow versions](chat-analysis.md#reuse-a-workflow-across-tables) directly in project chat. Chromium verified the mapped headers, prior and current complete pairs, file differences and approval before replay.
- [x] Export [workflow comparisons](chat-analysis.md#reuse-a-workflow-across-tables) as CSV and JSON with mapped inputs, units, estimates, missingness and fingerprints. Chromium checked both downloads against saved project versions.
- [x] Bring [coverage across saved versions](chat-analysis.md#reuse-a-workflow-across-tables) into project chat without repeating the calculation. Inspect a step after reload and include the comparison in an HTML report.
- [x] Propose numbered sample groups from chat and keep [large volcano plots](research.md#keep-a-large-volcano-plot-in-chat) available for revision. Recover individual estimates from a verified original table. Chromium checked the [public expression matrix](investigation-evaluation.md#public-expression-matrix-check) against limma on a fresh SQLite installation, including cutoff revision, reload and HTML export.
- [x] Connect [expression, Reactome enrichment and reviewed PubMed searches](research.md#investigate-expression-pathways-and-published-evidence) in one chat. Check the full pathway family against R and export the selected comparison in a replayable report. [Evaluation scope](investigation-evaluation.md#expression-pathway-investigation).
- [x] [Compare multiple enriched pathways and cohorts](research.md#compare-pathways-and-cohorts-in-one-investigation) in chat. Review up to three public searches together and export evidence tables, volcano plots and pathway figures. [Two public cohort checks](investigation-evaluation.md#public-expression-cohorts) compare every tested pathway with R.
- [x] [Compare complete expression tables](research.md#compare-full-expression-tables-in-chat) across two to four inputs. Reproduce the saved analyses locally, check which genes drive each overlap, and export the cohort comparison with the research report.
- [x] [Investigate differences between expression cohorts](research.md#investigate-differences-between-expression-cohorts) from chat. Prioritize mixed gene directions and differences in pathway threshold calls, review bounded PubMed searches, and draft Results and Discussion with linked sources and explicit gaps.
- [x] [Recover missing abstract assessments](search.md) within the approved search budget. Link checked statements to named pathways or recognized alternate terms and [compare gene direction, enrichment thresholds and possible discrepancies](research.md#investigate-differences-between-expression-cohorts) in the discussion.
- [x] [Investigate unresolved pathway comparisons](research.md#investigate-differences-between-expression-cohorts) with one approved follow-up across the selected topics. Compare population and design passages and show how newly checked evidence changes the discussion in chat and the replayable report.
- [x] [Inspect linked full text and reported estimates](research.md#check-reference-groups-and-reported-estimates) in multi-pathway cohort investigations. Pair each article with its abstract, expose changes of reference group and keep estimates separate when study designs or contrasts differ.
- [x] [Compare published enrichment tables in chat](research.md#check-reference-groups-and-reported-estimates), inspect individual rows and save an SVG. [Check selected values in four public articles](investigation-evaluation.md#published-enrichment-tables). Keep machine transcriptions separate from citation-checked findings.
- [x] [Ask about an individual published estimate](research.md#ask-about-a-published-point) and compare saved excerpts in chat. Handle repeated headers, grouped contrasts and separately stored article tables. [Track missed rows across eleven public papers](investigation-evaluation.md#published-enrichment-tables).
- [ ] Measure how many eligible estimates Solvio captures and how often it assigns the right comparison on independently annotated publications, including hard negatives with multiple endpoints and results reported only in tables.
- [ ] Next, exercise the complete analysis and revision flow on a fresh installation with an independent researcher and record where the chat interaction still needs guidance.
- [x] Build the menu from enabled research sources and supported table methods. Validate the model’s selection, recheck policy, and exclude general web access, arbitrary code and job launches.
- [x] Ask for missing information, explain the input requirements and hand off to the analysis in chat. Reject invalid steps before calculation and support manual recovery.
- [x] Route focused searches and adaptive investigations through search review before any public lookup. Display proposals separately from results.
- [x] Suggest tools locally for ordinary drafts. Let researchers preview the plan or dismiss the suggestion without sending the draft.
- [x] Connect a [table analysis and PubMed investigation](research.md#compare-an-uploaded-result-with-published-evidence) in one chat. Keep the goal with the saved result, review one finding and search scope, and open a report including the linked summary.
- [x] Route ordinary questions on Send. Verify date-limited PubMed searches, author affiliation filters and recovery when a second source fails. Repeat the live browser tests on a development installation with `SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_LIVE_PUBLICATIONS=1 uv run --group website pytest benchmarks/chat_journey.py -k live_publications`. This uses public example questions, a test database and the cloud model.
- [x] [Prepare reports in chat](research.md#prepare-a-report-in-chat) using up to four saved analyses. Include requested figures, switch between completed investigations and data alone, and verify downloaded Markdown against replay JSON.
- [x] [Start with a table in chat](research.md#start-with-a-table-in-chat). Suggest methods from column roles and missingness, flag repeated participant IDs, and let researchers choose measurements for a report or append a reviewed literature comparison. Check the browser results against [independent R calculations](../benchmarks/public_research.md).
- [x] [Clarify cohort questions](research.md#resolve-an-unclear-analysis-request) in chat. Keep the question after a failed method proposal, ask about ambiguous measurements and offer a reviewed missing-value correction.
- [x] [Revise or retry a topic search](search.md#revise-or-retry-a-topic-search) in PubMed or ClinicalTrials.gov. Distinguish outages from empty results, preserve dates and require approval of the new query. Exercise failures with simulated services in [browser tests](../benchmarks/chat_journey.py).
- [x] [Broaden sparse PubMed searches](search.md#when-a-pubmed-search-is-too-narrow) when the planner added an extra term. Show both queries, retain original evidence and identify additional papers in chat.
- [x] [Rank larger PubMed candidate sets](search.md#explore-ranked-pubmed-abstracts) in chat and approved investigations. Prefer new matching papers on later steps, explain word overlap, and support batch review beyond the six retained abstracts on direct NCBI topic searches.
- [x] [Compare ranking with external screening decisions](investigation-evaluation.md#publication-relevance-benchmark) on 14 diagnostic review topics. Separate abstract screening from full-text inclusion and record missed papers.
- [x] [Compare retained studies in chat](search.md#compare-retained-studies-in-chat) and in reproducible reports. Use section labels, missing terms and possible study overlap to guide approved follow-ups.
- [x] [Screen and synthesize larger abstract sets from chat](search.md#explore-ranked-pubmed-abstracts). Compare up to 48 new PubMed abstracts per approved topic search, surface contrary findings and show source passages, limitations and screening gaps.
- [x] [Replay model screening against four additional externally judged review topics](investigation-evaluation.md#batched-screening-benchmark). Track missed records before screening, during assessment and after selection.
- [x] Use an approved follow-up to check one-sided results against a study design found in a new paper. Keep both original concepts and the researcher's search limits.
- [x] Show possible matches beyond the answer and export screening flow and linked study tables in [investigation reports](search.md#compare-retained-studies-in-chat).
- [x] [Test alternative terminology and adaptive screening](investigation-evaluation.md#retrieval-and-adaptive-screening). Disclose query changes and screening budgets in chat. Measure retrieval separately from final selection.
- [x] [Benchmark synthesis on fixed public evidence](investigation-evaluation.md#conclusion-accuracy). Withhold expert conclusions, record uncertainty errors and prepare blinded review packets.
- [x] [Read the publication evidence without the draft](search.md#check-the-conclusion-in-chat). Flag disagreements, missing direct evidence and uncited passages in chat and reports. [Compare two cloud models on new questions](investigation-evaluation.md#blind-second-reading).
- [x] Select and check source passages before drafting, show them in chat and reports, and highlight additional results found on the second reading.
- [x] Complete the [paired evaluation](investigation-evaluation.md#evidence-before-synthesis) on 60 questions per model across GLM, Kimi, Haiku and Sonnet. Measure conclusion accuracy and coverage of expert-selected passages separately.
- [x] [Compare six models on the same 60 questions](model-comparison.md). Include Ergo and Opus in the evidence-first arm and track how often each model answers Maybe on questions with a definite reference answer.
- [x] Check subgroup effects, simulation, nonsignificance and adjustment against cited text. Retest structured extraction and revised interpretation on both direct Claude routes.
- [x] Detect interrupted responses and share one bounded retry between synthesis and citation review in [approved literature investigations](search.md#recover-an-interrupted-response). Keep interrupted answers out of scoring.
- [x] Check blind result selections against source-specific citation passages and hold disputed conclusions for review. [Test two other cloud readers on complete investigation reports](investigation-evaluation.md#blinded-model-checks-of-investigation-reports).
- [x] Recover [source sentences within broader claims](search.md#check-the-conclusion-in-chat), keep citation boundaries separate and surface labeled Results passages when extraction fails. Preserve the original finding checks.
- [x] Reuse approved public excerpts in a [continued plan](search.md#continue-a-research-plan). Distinguish opposing estimates from differences in interval precision in chat and reports. [Recheck two public comparisons with blinded cloud readers](investigation-evaluation.md#claim-recovery-and-cross-study-comparisons).
- [x] Retry missed primary paper extractions within the approved model budget, retain earlier comparators when searches fill up and [check linked correction notices](search.md#check-a-publication-correction) in eligible PubMed investigations.
- [x] [Evaluate complete answers](investigation-evaluation.md#complete-answers-on-new-questions) on two new pairs of public questions. Check extraction and same-sentence attribution separately from independent model judgments.
- [ ] Verify which outcomes corrections affect with publisher evidence and expert review. Improve extraction for multiple endpoints per passage and check whether independently supported estimates reach the report without unrelated claims.
- [x] [Check for unanswered questions](search.md#check-for-unanswered-questions) before ending an evidence-led search and before reviewing the answer. Reuse approved search capacity, add cited source sentences and flag remaining gaps in chat and reports.
- [x] [Score requested estimates separately in chat and accepted findings](investigation-evaluation.md#answer-coverage-and-report-findings). Repeat the paired regression with the original blinded reader rubric.
- [x] Recover [study estimates within partially supported claims](search.md#check-the-conclusion-in-chat) in chat, research reports and claim exports. Keep broader claims under review and check agreement across saved assessments.
- [x] [Test two unfamiliar trial comparisons](investigation-evaluation.md#recovering-estimates-in-multi-study-answers). Retain an explicit publication year and intervention when an acronym alone leads to an unfocused search.
- [x] Draft estimates separately from definitions and timing. Show [checked estimates in chat](search.md#check-the-conclusion-in-chat) with source passages and report links.
- [x] [Run two three-trial investigations](investigation-evaluation.md#three-trial-investigations). Check earlier-study retention, correction alerts, possible disagreement and each final answer against all three references.
- [x] Follow verified [correction links](search.md#check-a-publication-correction) to open notices within approved search limits. Revisit missing intervals for named studies and saved comparators. Keep affected results under review.
- [x] Add a [whole-answer check](search.md#check-the-whole-answer) to named studies and continued literature investigations. Surface corroborated omissions in chat and retain the assessment in the report.
- [x] [Repeat both three-study investigations](investigation-evaluation.md#checking-complete-investigations). Separate publication alerts from missing estimates, count numerical warnings and grade complete answers with two independent cloud models.
- [x] [Check one private revision before display](search.md#verify-a-revised-conclusion). Recover corroborated omissions, preserve correction warnings and require fresh citation and whole-answer verification. [Compare model performance](model-comparison.md) on saved public cases and controlled errors.
- [x] [Compare ratios and confidence intervals in revised answers](search.md#compare-estimates-during-a-revision). Require a new passage match for each estimate, include design context and [test three reviewers](model-comparison.md#rechecking-the-comparison-against-original-passages) on retained public evidence.
- [x] [Track each explicit question](search.md#check-the-whole-answer) in eligible multi-part investigations. Direct revision toward gaps, recheck every part, and link reviewed answers to sources in chat and reports. [Review the development results](investigation-evaluation.md#multi-part-question-coverage).
- [x] [Test two unfamiliar comparisons and autonomous follow-ups](investigation-evaluation.md#follow-up-searches-and-independent-grading). Separate retrieval, numerical transcription, citation acceptance and whole-answer grading. Preserve the first runs alongside repeats.
- [x] [Test uncertainty and treatment comparisons on new trials](investigation-evaluation.md#interpreting-treatment-comparisons). Check ratio intervals against the null, distinguish noninferiority from superiority and compare opposite point estimates without assuming a conflict.
- [x] [Repair partial citation support](search.md#verify-a-revised-conclusion) while preserving verified references. Exercise both acceptance and withholding in controlled cases and [test two observational cohort comparisons](investigation-evaluation.md#observational-cohort-comparisons) separately.
- [x] [Check grouped estimates and diagnostic accuracy](investigation-evaluation.md#grouped-estimates-and-diagnostic-accuracy) on selected public abstracts. Exercise exposure and reference group swaps, misplaced intervals, test and metric mix-ups, and citations to the wrong study.
- [x] [Run two linked public health and diagnostic investigations](investigation-evaluation.md#public-health-and-diagnostic-investigations) from named review questions through live retrieval, comparison and offline report reproduction. Offer direct comparisons in the same chat with an option to start a separate report.
- [x] [Run open-ended investigations](investigation-evaluation.md#open-ended-investigations) from topic questions through linked reports. Check passage agreement, target missing exposure comparisons and test correction of misplaced citations.
- [x] [Repeat both open-ended investigations](investigation-evaluation.md#following-up-on-unresolved-comparisons) and distinguish reviews withheld for corrections from missing papers. Both reports reproduced. Neither passed the reader’s coverage and comparison checks.
- [x] [Follow up on a single unresolved question in chat](search.md#check-the-whole-answer). Link the next round to the same report, require approval to revisit failed PubMed searches and show when a review is awaiting a correction check.
- [x] [Test two fresh comparisons across study designs and review updates](investigation-evaluation.md#comparing-study-designs-and-review-updates). All four reference papers were retained. Neither comparison passed the separate reader check.
- [x] [Look for missing study designs and reread papers for omitted results](search.md#check-the-conclusion-in-chat). Show recovered passages and check for direct support from earlier and new papers on explicit comparisons.
- [x] [Test two unfamiliar updates and follow-ups](investigation-evaluation.md#following-an-original-report-into-an-update). Both initial reports missed the earlier paper. A retrieval-only recheck found both pairs.
- [x] [Connect related reports in chat](search.md#compare-editions-and-follow-up-reports), retain correction notices alongside trial follow-ups, and check for subgroup substitutions before marking an overall question answered.
- [x] [Repeat the two publication update investigations](investigation-evaluation.md#repeat-results-and-recovery-check). Three of four reference papers were retained. Neither comparison was complete. A separate first-round replay recovered the missing trial and checked both correction notices.
- [x] Show [historical review passages](search.md#compare-editions-and-follow-up-reports) separately in chat, carry confirmed edition links into approved comparisons and disclose a shorter query for eligible searches with zero matches.
- [x] [Run both linked investigations through the chat composer](investigation-evaluation.md#complete-investigations-through-chat). Both reports reproduced and retained all four target publications. Neither comparison passed the separate reader check.
- [x] Keep indexed commentary out of original-result requests, reserve citation review capacity for detached estimates and [check both requested dose groups](search.md#compare-editions-and-follow-up-reports).
- [x] Lead investigations with [individually checked results](search.md#read-the-checked-findings). Rebuild them in the report, preserve unresolved questions and separate recovered estimates from broader claims.
- [x] [Compare two new linked investigations and matched drafts](investigation-evaluation.md#checked-findings-in-linked-chat-investigations). Test full study names, time windows, correction visibility and the effect of changing draft models.
- [ ] Test whether the primary trial stays in the final answer across repeated searches. Distinguish the direction of an effect from whether a follow-up is independent. Evaluate the full comparison after resolving publication notices.
- [ ] Test new populations, changed endpoints, unavailable correction text and failed lookups. Check for misclassified secondary analyses and incorrect counts in the answer. Measure how often recovery closes the original question without introducing a different outcome.
- [ ] Validate open-ended questions without author or year hints with independent subject reviewers. Check exposure contrasts, threshold and age-specific uncertainty, unsupported explanations and unavailable verification. Track findings withheld despite correct estimates.
- [ ] Test successful and rejected revisions on new multi-study comparisons. Score whether the revision answers the comparison itself, preserves each estimate and keeps appropriate qualifications.
- [ ] Improve the availability of complete checks and distinguish appropriate withholding from unexplained omissions with independent expert adjudication. Test open corrections affecting numbers, author details and tables separately.
- [ ] Identify omissions per study and endpoint in independent reviews. Test whether targeted searches close those gaps on new questions. Improve support for study timing and design details without promoting claims whose citations cover only part of the sentence.
- [ ] Validate the revised approach on fresh questions and multi-paper comparisons. Score omissions, unsupported certainty, inappropriate hedging and direction reversals separately. Include extraction failures when comparing providers. Grade what a study detected separately from what its design and precision can rule out.
- [x] [Test uncertainty in research chat and investigations](investigation-evaluation.md#distinguishing-study-findings-from-broader-uncertainty) on separate public questions. Retain the revised investigation writer and surface specific questions to check when two readings disagree.
- [x] [Check individual claims for supporting and opposing passages](search.md#check-the-whole-answer) in eligible investigations. Include the selected reviewer in approval and carry disputed results into the report for inspection.
- [x] Repeat the [revised claim checks](investigation-evaluation.md#revised-claim-verification) with Haiku and Sonnet. Require corroborated counterevidence during revision even when the reviewer omits it from the recovery list. Verify a corrected comparison against its original source.
- [ ] Evaluate claim checks on independently assessed full study comparisons, including inconclusive and genuinely contradictory results. Measure whether revision preserves both correct and corrected outcomes across readers.
- [ ] Improve conclusion accuracy before beta. Distinguish uncertainty about applicability from uncertainty about observed results. Have independent readers grade passage support, direction, bias, derived values and uncertainty across new multi-study questions and providers.
- [ ] Measure recovery of eligible studies on fresh review topics. Check costs, missed counterevidence, ambiguous terms and incomplete screening across providers.
- [ ] Evaluate unseen paraphrases and ambiguous requests across providers and modes. Track incorrect choices, unnecessary clarifications and recovery after failed steps.
- [ ] Test recovery before the first save and during interrupted searches, including permission changes. Evaluate how often suggestions distract researchers or miss their goal in real conversations.

**Research task checks.** Use the [chat journeys](../benchmarks/chat_journey.py) to exercise the composer, numerical results and exported files. Include a natural description without tool names. Keep each failure as a repeatable case. A routing check alone cannot establish that an analysis or answer is correct.

| Research task | Current automated check | Still needed |
| --- | --- | --- |
| Find recent work by topic or affiliation | Live date bounds, PubMed results, citations and link to all matches | Independent relevance review, aliases and coverage of missing abstracts |
| Review clinical and prevention studies | Registry handoff and conflicting evidence with simulated services, forest plot row exclusions and SVG | Compare actual coverage to a manually reviewed set of trials and papers |
| Examine follow-up by cohort | [Public trial](../benchmarks/public_research.md) with R comparisons of risk sets, Kaplan–Meier steps, intervals, median conventions and log-rank results | Delayed entry, competing risks and independent statistical review |
| Inspect genomic and protein results | File input, linked association plots, rank and cutoff, sample missingness, effect direction and editable SVGs | Larger unfamiliar tables, replicate designs and external statistical review |
| Prepare a report for a research meeting | [Public air-quality, matched RNA and protein data, and screening investigations](../benchmarks/public_research.md), R correlation checks, live PubMed, SVG, HTML and Markdown replay | Blinded assessment of claim support, missed studies and conflicting findings |

**Development checks.** The [cloud routing check](../benchmarks/chat_routing.py) uses twelve fixed prompts with no public lookups. Repeat on a local guest-enabled test installation with a cloud default using `SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_CHAT_ROUTING=1 uv run --group website pytest benchmarks/chat_routing.py`. All twelve matched the expected choice in one run on `ergo:cloud`. This measures routing on known prompts only. The [browser checks](../benchmarks/chat_journey.py) use scripted model replies and an isolated database to verify the handoffs and run real browser calculations. One case uploads a generated CSV, saves a correlation, reloads the chat, selects Spearman ρ and checks the approved query and summary-only report. It simulates PubMed results and synthesis. Independent scientific validation remains open.

### Following waves

| Order | Status | Completion test |
| --- | --- | --- |
| 3 · Computational analysis | Local preview | Reviewed bootstrap, regression and exploratory programs run in isolated containers. Extend revision history, cancellation and replay across restarts. Evaluate R execution separately. |
| 4 · Reusable workflows | Planned | Run one approved workflow with validated researcher inputs, recover an interruption without duplicate submission and return verified results to the original chat. Test access revocation and runner outages. |
| 5 · Independent evaluation | Beta gate | Use unseen datasets and blinded scientific review. Measure correctness, unsupported claims, completion without assistance and reproducibility across installations. Publish failures and limits. |

Validation starts in each wave. Keep the [existing backlog](#remaining-work) as supporting work. The order above governs new development.

## In development after alpha.4

| Area | Available in development | Validation still needed |
| --- | --- | --- |
| [Independent report review](investigation-evaluation.md#blinded-claim-review) | Freeze question pairs and expected sources separately from replays. Mask finding decisions for two independent readers. Count empty rounds separately from completed runs. | Independent readers must label fresh cases, resolve disagreements and measure unsupported findings and missed evidence. |
| [Investigation recovery](search.md#auto-investigation) | Start a literature review from chat. Set two initial PubMed terms after planning fails or a search returns no records. The query still requires approval. | Test named-study searches, continuation and zero-result recovery across providers. |
| [Named studies and conflicting evidence](search.md#follow-evidence) | Search direct PubMed by study, topic and publication year. Compare opposing ratio estimates with linked passages and correction notices. | Repeat with unseen studies and independent readers. Check comparator reversals, missed conflicts and citation support. |
| [Variant associations](research.md#explore-variant-associations) | Inspect up to two million public summary rows, including gzip input, with linked Manhattan and Q–Q plots. Save a bounded view in chat and export test results and exclusions. | The [public three-region check](investigation-evaluation.md#public-regional-gwas-check) matches R. Validate full-size independent studies and memory use on additional devices. |
| [Cross-study alignment](research.md#compare-two-gwas-studies) | Harmonize comparable single-base estimates between two studies and export transformations and exclusions. | The [regional comparison](investigation-evaluation.md#cross-study-gwas-benchmark) checks both directions against independent Catalog harmonization. Extend to full studies, odds ratios and frequency checks. |
| [Reference checks](research.md#check-a-gwas-against-a-reference-table) | Check a GWAS against a local SNP table, export discrepancies or validate one selected rsID through Ensembl with approval. | Evaluate build errors, merged IDs and multiallelic coverage across additional reference releases. |
| [Competing biological hypotheses](search.md#compare-biological-hypotheses) | Review GWAS Catalog associations through Ensembl, local human tissue RNA profiles, UniProt partners and abstract passages. Compare evidence grades and competing explanations in chat and replayable reports. | Test trait synonyms and mismatched endpoints against independent labels. Add tissue-specific genetic association and colocalization evidence with allele checks. |
| [Genomic evidence reports](search.md#investigate-a-saved-result) | Connect one approved variant to local gene spans, pathway memberships and retained PubMed passages in a replayable report. Investigate unresolved links with optional NCBI Gene and UniProt searches. | Evaluate missing or misleading links with independent reviewers. |
| [Regional exploration](research.md#annotate-genes-and-explore-pathways) | Zoom to a selected variant, use installed GENCODE and Reactome references or custom maps, inspect memberships and test enrichment on complete panels. | Evaluate coverage on independent gene maps and test linkage-aware methods. |
| [Investigate a saved result](search.md#investigate-a-saved-result) | Connect a selected point to a reviewed PubMed investigation. Follow leads across abstracts, check identifier and effect attribution, compare explicit allele contrasts and return to the source chart. | Validate independent comparisons, evidence retrieval and unsupported claims across new studies and providers. |
| [Statistical claim checks](search.md#check-quantitative-claims) | Check measure labels, neighboring intervals, p-value bounds and adjustment labels before accepting proposed support. | Evaluate sensitivity and false alarms on unseen, independently labeled claims. |
| [Protein abundance in chat](research.md#compare-protein-abundance) | Inspect sample coverage, quartiles and group missingness. Compare two independent groups, explore the MA plot, export exclusions and save a chart to chat. | The [public LFQ check](investigation-evaluation.md#public-protein-intensity-check) agrees with base R. Independent analyst review, more assays and protein group mapping remain open. |
| [FASTA inventory](research.md#inspect-a-fasta-file) | Count records and repeated identifiers and summarize lengths in the browser. Attach only the counts by choice. | Check larger public files and independent parser agreement. No biological interpretation is inferred from file structure. |

### Deferred genomics and proteomics work

Start with public, precomputed research tables. Preserve study design, units and the origin of every imported result.

- **Genomics** · Expand single-table review to larger summary files. Check build, effect definitions and allele alignment before supporting cross-study comparisons.
- **Proteomics** · Inspect sample annotations, intensity units, normalization and missingness by group. Distinguish peptide measurements from protein groups and identify ambiguous mappings. Record which rows and samples contributed to each figure.
- **Validation** · Compare counts and statistics with independently produced reference outputs on public data. Keep raw human sequence files outside model prompts. Carry reviewed findings, plots and limitations into the same chat and exportable report.

## Released in alpha.4

[Release notes](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.4) · [Changes since alpha.3](https://github.com/robert-mcdermott/solvio/compare/v0.7.0-alpha.3...v0.7.0-alpha.4) · [Upgrade guide](system.md#back-up-and-upgrade)

| Start here | What you can do |
| --- | --- |
| [Investigate a research question](search.md#auto-investigation) | Approve a search plan, follow leads across rounds and export a report with source passages, unresolved questions and linked analyses. |
| [Explore a funding portfolio](search.md#screen-linked-publications-across-projects) | Find shared papers, review suggested decisions and synthesize selected abstracts across batches. |
| [Compare cohorts](hpc-testing.md#try-three-synthetic-studies) | Inspect trajectories, missing visits and uncertainty. Replay methods and compare results with published evidence. |
| [Evaluate a local workflow](hpc-testing.md#try-a-sample-in-chat) | Browse the nf-core inventory, inspect verified example results and try approved configurations on a prepared development runner. |

### Local computing and pipeline pilots

The [Slurm observer restart test](hpc-testing.md#restart-the-job-observer) checks the task script and scheduler identity before releasing the original job once. The [host restart test](hpc-testing.md#restart-the-host-command) goes further by reconnecting from a fresh command using a single-use checkpoint. The disposable cluster must stay running. Institutional submission and recovery from chat are still planned.

In the local pilot, an operator can [save the verified synthetic result to a project](hpc-testing.md#review-a-recovered-figure-in-a-project). Project members can inspect the estimate, interval and histogram in **Artifacts**. Members can [link the figure in a project chat](hpc-testing.md#ask-about-a-recovered-figure-in-chat) and ask follow-up questions about its statistics. Each preview, download and follow-up checks access and verifies the result.

Use [`/pipeline` in chat](hpc-testing.md#try-a-sample-in-chat) for Nextflow availability and project workflows. An idle, configured personal runner also offers the developer test. Approval alone does not launch a job.

The [single-user launch pilot](hpc-testing.md#launch-the-synthetic-workflow-from-chat) adds a separate run confirmation for a named local account. It checks the plan, Podman images and resource limits, then runs the example once on a disposable Slurm node. Follow progress in chat, stop the run, download the verified histogram and run record, or draft a follow-up. Production clusters, uploaded data and custom workflows remain outside this pilot.

The [read-only nf-core inventory](hpc-testing.md#browse-nf-core-pipelines) opens with `/nfcore`. Search the local snapshot, compare up to three releases and export a shortlist. The bundled snapshot contains 109 releases and four revision-specific input reviews. Browsing alone grants no execution privileges.

The [limma module check](hpc-testing.md#check-the-differential-expression-module) and [complete Podman example](hpc-testing.md#run-the-complete-expression-example) for differentialabundance 2.0.0 matched Solvio across 600 synthetic genes and 12 samples in both comparison directions. The developer benchmark corrects volcano labels and matches Shiny tables by comparison ID. You can [import the full limma table in chat](research.md#open-a-limma-table-in-chat) and save the interactive plot. This test covers only the synthetic log₂ matrix profile.

Use [`/nfcore differentialabundance`](hpc-testing.md#open-a-verified-result-in-chat) to add either verified synthetic comparison directly to a chat. The plot preserves all 600 estimates, the direction, thresholds and downloadable run record. Selecting a gene lets you ask a focused follow-up.

[Share a verified comparison with a project](hpc-testing.md#share-a-verified-comparison-with-a-project) from its chat card. Project members can explore the plot, export the table, SVG or verification record, and link the result in their own chat. Access is checked again before a queued follow-up reaches the model. This covers the two synthetic comparison directions only.

[Lab pipeline approvals](hpc-testing.md#review-a-pipeline-configuration) let the owner review, export, approve and revoke the exact tested synthetic configuration. Members can see the decision in `/nfcore`. Approval does not enable execution or transfer to a different revision.

[Project run proposals](hpc-testing.md#propose-a-run-in-project-chat) let a lab owner or editor review both synthetic comparisons, inspect measured stage timings and resource limits, download the plan and confirm or decline it in chat. Solvio rechecks lab approval before accepting a decision. After confirmation, [check runner readiness](hpc-testing.md#check-runner-readiness) with the optional local service. Each timestamped result compares the plan with cached software, image digests, Podman isolation and host resources. An [opt-in local execution pilot](hpc-testing.md#run-a-confirmed-proposal) adds separate one-time authorization, repeat checks at dispatch, live task counts and a verified volcano plot. The pilot supports the fixed synthetic comparison only.

[Request a sample workflow in chat](hpc-testing.md#try-a-sample-in-chat) using ordinary language or the prompt library. The personal example checks the runner at preview time. An eligible lab project opens the approved proposal directly. Both require a separate launch decision. [Reconnect to run](hpc-testing.md#recover-an-interrupted-run) follows an existing project job after a connection or worker failure and retrieves its verified result without resubmission. Recovery across a service restart has been tested with simulated computation.

[Reusable local runners](hpc-testing.md#configure-repeat-runs) let a researcher repeat the Week 8 example with a new review and launch confirmation each time. The operator caps attempts per startup. A local superuser can lower the limit, shorten the review window and pause new personal or project launches independently. Two real Nextflow sessions on a disposable Slurm setup returned matching histograms. A third request was blocked at the configured limit.

The [runner dashboard](hpc-testing.md#monitor-runners-and-launch-decisions) shows service status, launch history, block reasons and verified task counts for local pilots. Week 8 runs also report measured container CPU time and peak memory where available. Local superusers can open it from their account menu.

### Cohort analysis and reproducibility

[Reusable project measurements](hpc-testing.md#reuse-a-project-measurement) are available in local development. Type `/workflow` in project chat to save a validated measurement from a public CSV or TSV. Review each input version and approve each run separately. The offline Nextflow runner returns the mean, bootstrap interval when available, missing counts, histogram and downloadable record to chat. General pipeline inputs remain planned.

[Plan a visit analysis](hpc-testing.md#plan-a-visit-analysis) in local project chat. An optional model call proposes paired or longitudinal columns using a reviewed question and column metadata. The researcher resolves ambiguous fields, confirms the mapping and separately approves any run.

[Imaging, lung function and blood count studies](hpc-testing.md#try-three-synthetic-studies) exercise project planning with competing endpoints and missing visits. Local checks flag common mapping errors before confirmation. [Export methods and replay a measurement](hpc-testing.md#replay-a-project-measurement) for a saved review, browser calculation or verified Nextflow result.

[Paired visits](hpc-testing.md#analyze-paired-visits) are available in the local project workflow. Check participant IDs and missing visits, inspect individual trajectories and estimate mean within-participant change with a 95% bootstrap interval. Try the synthetic example in the browser or approve a verified Nextflow run.

[Longitudinal visits](hpc-testing.md#explore-longitudinal-visits) in the local project pilot support 3–10 scheduled days, explicit windows, participant trajectories, missing assessments and baseline retention. Select one follow-up for a paired interval. The remaining visits are descriptive.

[Compare verified cohorts](hpc-testing.md#compare-verified-cohorts) in project chat. Select two to eight verified input versions, check endpoint labels, units, methods and missing observations, then switch the chart between group estimates and missing rates. Change the reference, download the SVG and run summaries, or draft a follow-up. Comparisons are descriptive and do not establish independence or statistical significance.

[Longitudinal cohort comparisons](hpc-testing.md#compare-longitudinal-cohorts) in local project chat compare up to eight saved visit reviews. Inspect retention, compare available pairs with complete cases and check for a reversal in the direction of mean change. The descriptive analysis works without Nextflow.

[Evaluate measurement plans](hpc-testing.md#evaluate-measurement-plans-across-providers) on eight synthetic cases. Offline checks exercise reference and deliberately incorrect proposals. Live evaluation uses explicitly selected model routes and separates model errors from browser decisions. Three cloud models were exercised through Ollama. Other provider adapters have simulated response tests.

[Export a cohort research report](hpc-testing.md#save-and-replay-a-cohort-report) from a verified or longitudinal comparison. Save a printable chart with methods and tables, then replay the aggregate results offline against the original measurement files.

[Public study validation](hpc-testing.md#validate-plans-against-public-studies) compares browser mappings and paired estimates with separate R calculations on four source tables. A time-unit error found in the first run led to stricter checks.

[Interpret verified cohorts with PubMed](hpc-testing.md#interpret-verified-cohorts-with-pubmed) in a local project chat. Review the public search terms, compare numbered group summaries with abstract passages and inspect the selected text alongside the original chart.

[Draft and replay a research discussion](hpc-testing.md#review-and-replay-a-discussion) from that same chat. Solvio checks citation support, looks for contrary findings in the retrieved sample and withholds uncertain comparisons. Inspect passages and download Markdown with its offline replay file.

### Search and investigation reports

[Auto investigation](search.md#auto-investigation) in the main chat turns a question into two or three proposed searches. After one approval, Solvio chooses among them using the retrieved evidence, explains which steps ran and checks citations. Start with `/investigate`.

[Follow evidence](search.md#follow-evidence) lets researchers authorize one or two further searches after PubMed, including searches in selected registries and databases. Choose a priority, inspect the source of each new term and review possible differences in reported outcomes in the same thread. Lab review rules still apply.

[Continue a research plan](search.md#continue-a-research-plan) from Research activity. Each round requires approval, marks repeated records and links back to the earlier evidence. Auto citation review can check up to three passages per record. Unverified text matches remain available for manual inspection when possible.

[Investigation reports](search.md#investigation-report) combine approved Auto rounds in one evidence index. Follow claims to their saved passages, inspect unresolved statements and opposing findings, and export HTML, Markdown or a replay file for offline reproduction.

[Include analyses from this chat](search.md#include-analyses-from-this-chat) in an investigation report. Choose up to four summaries, opt into figures separately and link each result to a published finding and its supporting passages. Offline replay uses the saved estimates and selected figure data.

[Plan analysis with my data](search.md#plan-analysis-with-my-data) starts from a completed Auto round. Review a browser or model proposal against a CSV or TSV, approve the method and columns, and keep the result linked to that round. Try the synthetic walking-distance example.

[Multi-step investigation analyses](search.md#plan-analysis-with-my-data) support two to four descriptive calculations on one table. Review the observed rows shared across steps and approve optional checks prompted by missing data. Save all summaries with one selected chart and include them in the original report.

[Screen publications across funded projects](search.md#screen-linked-publications-across-projects) in chat. Preview up to 2,000 linked PubMed records, filter by project, title and year, review optional AI suggestions, then combine saved decisions across batches. Reports trace supporting passages back to the core projects and count shared papers once.

[Suggested database searches](search.md#suggested-database-searches) offer a PubMed, ClinicalTrials.gov or NIH RePORTER lookup with optional review in chat. A grant follow-up can reuse the last recipient for a new fiscal-year comparison.

[Follow an award to a trial](search.md#find-papers-linked-to-a-project) in the same chat. Choose up to five projects from a recipient inventory or topic search. Review up to 2,000 RePORTER links per core project, export distinct PubMed IDs with shared associations and select up to ten abstracts for a cited Markdown report. A saved abstract with one distinct trial ID can start a [registered outcome comparison](search.md#check-a-registration-from-a-saved-paper). Each database transfer needs approval. The links preserve the original records without implying trial funding.

[Facility recruitment searches](search.md#clinical-trial-inventories) recognize plain-language questions in Auto and Clinical trials. Earlier unsourced answers can offer a reviewed lookup in the same conversation.

[Multi-round report evaluation](investigation-evaluation.md#multi-round-public-reports) tracks which reference studies Solvio retrieves, cites and includes in report findings. Independent reviewer scoring is available.

## Released in alpha.3

[Release notes](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.3) · [Changes since alpha.2](https://github.com/robert-mcdermott/solvio/compare/v0.7.0-alpha.2...v0.7.0-alpha.3) · [Upgrade guide](system.md#back-up-and-upgrade)

| Research task | What works now |
| --- | --- |
| Review a cohort in chat | Open **Tools → Data → Example datasets → Try cohort review**. [Compare baseline characteristics and visit coverage](chat-analysis.md#compare-baseline-characteristics-and-visit-coverage), inspect standardized differences and missing measurements, export Table 1 and save the chart to chat. [Reference checks against R](chat-analysis.md#check-cohort-results-against-r) cover two public datasets and a modified case. |
| Reproduce a table analysis | [Download a workflow file](chat-analysis.md#verify-or-reuse-a-workflow-file), verify individual steps against the original data or map a second table and compare coverage. [Manual analysis and replay](analysis.md) start in the current chat. |
| Resume an analysis | [AnnData checkpoints](anndata.md#resume-a-paired-analysis) restore a personal donor summary. [Background bootstrap jobs](bootstrap-pilot.md#resume-a-histogram) show progress and prevent overlapping duplicates. After a plotting failure, a reviewed retry can reuse the saved estimate. Both require optional local runners. |
| Evaluate evidence review | The [public trial benchmark](investigation-evaluation.md#public-trial-review) includes four study pairs, 16 development claims and two-reviewer scoring. Independent assessment remains open. |

**Developer tests.** The [Nextflow rehearsal](hpc-testing.md#start-with-a-reproducible-comparison) compares a synthetic workflow with the analysis runner. A [single-node Slurm cluster](hpc-testing.md#run-a-disposable-test-cluster) tests cancellation, [lost submission receipts](hpc-testing.md#recover-a-lost-submission-receipt) and resuming after a plot failure. Institutional cluster submission from chat remains planned.

## Released in alpha.2

[Alpha.2 release notes](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.2) · [Alpha.1 research workspace](https://github.com/robert-mcdermott/solvio/releases/tag/v0.7.0-alpha.1)

| Research task | What works now |
| --- | --- |
| Analyze a dataset in chat | [Plan and replay table workflows](chat-analysis.md#plan-a-table-workflow), [review suggested checks](chat-analysis.md#review-next-checks) and [compare baseline values by follow-up status](chat-analysis.md#compare-baseline-values-by-follow-up-status). Save a box plot and ask about a selected group. |
| Explore study results | [Survival curves, log-rank and Cox analyses](research.md#compare-survival-across-cohorts), [forest plots](research.md#compare-reported-estimates) and [differential expression](research.md#explore-differential-expression) with interactive volcano plots. |
| Inspect single-cell data | The optional [AnnData pilot](anndata.md) checks annotations, donor and visit coverage, summarizes measurements by donor, compares paired visits and exports reproducibility bundles. |
| Continue an analysis | [Find and discuss saved charts](research.md#explore-a-saved-chart), [revise calculations](research.md#request-a-revision-in-chat), reuse project workflows and [review context compaction](research.md#what-the-model-sees). |
| Count and screen records | [Award portfolios](search.md#research-funding), [trial inventories](search.md#clinical-trial-inventories) and [PubMed inventories](search.md#pubmed-inventories) use source-specific filters and coverage checks. Review selected abstracts and save inclusion decisions. |
| Collaborate on evidence | [Independent screening and resolution](search.md#independent-screening-in-a-lab-project), [cross-batch synthesis](search.md#combine-finalized-screenings), overlap assessments, screening audits and [opt-in project chat sharing](search.md#shared-project-chats). |
| Investigate a claim | [Multi-step research](search.md#multi-step-research) with approved searches, registry comparisons, [claim review](search.md#review-multi-step-claims) and follow-up searches for flagged statements. |

## Next prerelease

Alpha.4 is a research preview for public, non-sensitive data. The next milestone focuses on validation across deployments and independent review of research outputs.

**Beta readiness.** Before proposing a beta, demonstrate repeatable installation, upgrades and recovery on representative deployments. Compare research outputs with independent judgments on held-out studies and publish the observed limitations. The next prerelease remains an alpha.

Repeat these checks on the revision selected for release.

- [ ] Repeat the [cohort checks against R](chat-analysis.md#check-cohort-results-against-r) on the release candidate, including missing values, repeated identifiers and zero variance.
- [ ] Synchronize the app, analysis environment, lockfile and notebook versions.
- [ ] Run [verification](../README.md#verification), [PostgreSQL checks](postgres.md#verify-without-an-existing-database) and a fresh install and upgrade from alpha.4.
- [ ] Rebuild and test the analysis image. Exercise the workflow in a browser with synthetic data and check saved results and exports.
- [ ] Document changes, limitations and [upgrade steps](system.md#back-up-and-upgrade). Publish and verify the GitHub tag and notes.
- [ ] Regenerate [desktop screenshots and guides](../website/README.md) from the released revision. Verify the preview, publish to `gh-pages` and confirm live navigation, search and gallery behavior.

## Remaining work

| Priority | Deliverable | How to check it |
| --- | --- | --- |
| Deferred | Validate [research routing](search.md#suggested-database-searches) and [screening across funded projects](search.md#screen-linked-publications-across-projects). | Check missed routes and unwanted suggestions. Preserve manual selections and require approval before changing destinations. Evaluate screening decisions and citation support against independent reviews. |
| Deferred | Independently evaluate [multi-round investigation reports](investigation-evaluation.md#multi-round-public-reports) on unseen public questions. | Compare a public research question against independent review. Trace each finding to its passages, deduplicate overlapping records and retain contradictory findings, unanswered questions and failed searches. |
| Deferred | [Independent evaluation](investigation-evaluation.md#public-trial-review) of claim review and registry comparisons using public studies. | Measure missed errors and false alarms against reviewer judgments. Inspect registry history before describing changes over time. |
| Deferred | [Reusable analysis pipelines](product.md#automated-analysis-and-bioinformatics-workflows), interrupted-run recovery, full run manifests and publication figure panels. | Resume a stopped run, check permissions again and reproduce outputs from pinned inputs and tools. |
| Deferred | [Qualify individual nf-core releases](product.md#pipeline-discovery-and-custom-proposals) and check proposed runs against lab approvals. | Test each complete workflow, reject unapproved revisions and keep catalog refreshes independent of active runs. |
| Planned | [Agent-proposed workflows](product.md#pipeline-discovery-and-custom-proposals) assembled from reviewed steps. | Flag missing inputs, show dependencies and resource needs, and keep newly generated code in draft until reviewed and tested. |
| Planned | [Institutional pipeline execution](hpc-testing.md#validate-at-a-participating-institution) with an approved scheduler account and site-specific configuration. | Compare the same synthetic run locally and on a real cluster. Check identity, limits, cancellation, restart and artifact access. |
| Planned | [Private and lab-approved skills](product.md#research-skills), shared chart snapshots, project knowledge, batch and MCP integrations. | Test versioning, restricted inputs and revoked access across every entry point. |
| Evaluation | External figure interpretation, additional public evidence sources, managed compute and interactive scientific illustrations. | Evaluate each pilot separately for scientific accuracy, permissions and resource costs. |
| Before institutional use | [Deployment and scientific review](product.md#release-waves-and-exit-criteria), including live identity and provider checks, isolation, auditing, recovery drills and accessibility. | Complete a prospective public-data pilot with independent scientific and operational review. |

## How progress is tracked

Document each new researcher workflow in the linked user guide alongside the implementation. Include a question a researcher can try, the input format, what requires confirmation, how to check the result, what leaves the browser and how to save or reproduce the work. For calculations, include a public or synthetic example with expected values where practical. Update the [website examples](../website/README.md#refresh-screenshots) when the interface changes.

Update this page with each feature wave. Plan a prerelease when a researcher can complete a new workflow end to end and the release checks pass. Move completed work to **Done on main** with a link to the user guide. At publication, link the GitHub release, reset the checklist for the next candidate and update the comparison link. [Product design](product.md#capabilities-and-verification) holds the detailed scope and verification criteria.

Earlier labels such as `v0.5` and `v0.6` grouped development work. The first published tag was `v0.7.0-alpha.1`. Number successive prereleases of the same target with `alpha.2`, `alpha.3` and so on. Reserve patch numbers such as `v0.7.1` for fixes after `v0.7.0` ships. A new minor release advances the middle number, for example to `v0.8.0`.
