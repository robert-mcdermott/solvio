# Shared R and Python pipelines

A lab can opt into background computation for its projects. Use public, non-sensitive tables. For repeated observations, use the [longitudinal workflows](#compare-trajectories-across-project-files) with one to three visit files. Other comparisons assume independent observations. The current service fits group comparisons and linear versus quadratic models from a saved [descriptive workflow](data-library.md#run-several-steps-in-one-message). It also verifies adjusted cohort comparisons, including interactions, quadratic terms and multiple imputation. Labs with [Solvio remote workers](#solvio-remote-workers) can also verify Kaplan–Meier curves. The service uses reviewed program generators. It cannot run arbitrary scripts, install packages on demand or submit jobs to Slurm.

For adjusted regression, survival or repeated measurements on stored files, see [library investigations](#enable-library-investigations). These run while the chat is open and can use repeated records.

## In project chat

1. As a lab owner or editor, open a project and upload a CSV or TSV to its library. Use up to 1 MiB for automatic exploration or up to 16 MiB for a descriptive workflow. A [single adjusted model from storage](#investigate-one-adjusted-model) accepts up to 64 MiB. Choose a file with a continuous outcome and a grouping variable or another measurement.
2. Ask a question such as “What stands out about sepal length in @project2/flowers.csv?” Substitute your own file and measurement. To specify the comparisons, ask “Summarize CRP, compare CRP by arm, then plot CRP versus age in @project2/markers.csv.”
3. Include “Verify in R and Python” in the same request or, once the result appears, ask “Run follow-up models in R and Python.” Check the file version, column roles, exclusions, group codes and built-in programs. **Approve and run in project** authorizes the listed steps, the displayed sensitivity rule and their bounded retries. The review expires after ten minutes.
4. You can leave the page. Return to the same conversation for the figures or expand **Project runs** in the project to select a run. **Execution history** shows attempts and transitions. Repeating the request on the same saved analysis opens its existing run. Start a fresh descriptive workflow to run a new investigation.

Each group step uses pairwise Welch comparisons with Holm adjustment within the step. Each curve step compares linear and quadratic fits by leave-one-out prediction error. Observe the residuals and units. Steps use their own complete cases and do not adjust for other predictors or testing across steps. Agreement between implementations checks computation. It cannot resolve confounding, selection bias or nonindependent observations.

### How Solvio chooses where to run

> Summarize CRP, compare CRP by arm, then plot CRP versus age in @project2/markers.csv. Verify in R and Python.

The browser downloads the pinned version, checks the column names and calculates the descriptive results. The first summary identifies the outcome. Each comparison or plot must use that outcome for project verification. This example asks the runner to compare CRP between groups and check linear and quadratic fits for CRP as a function of age. Each step takes complete pairs from the original file. The runner can add sensitivity checks based on those results. Summaries and counts remain browser calculations.

- **Browser.** Ordinary descriptive steps finish in chat. For an eligible project workflow above 1 MiB or 10,000 rows, Solvio also proposes verification. End with “in the browser only” to skip that proposal. Browser results are saved in chat.
- **Local container.** With both services enabled, small inputs normally use the project server’s R and Python runner. Files outside the remote allowlist stay local. To require the local service, end with “Verify in R and Python in a local container.”
- **Remote agent.** Solvio prefers a free, recently connected worker for approved public inputs totaling over 1 MiB. It can also propose the pool for an approved file when local verification is unavailable. To request it explicitly, end with “Verify in R and Python on a remote agent.” Project survival checks require a compatible external worker.

Review the proposed destination before approving. A request for a specific runner never authorizes a different one. If all eligible agents become busy or disconnect, an approved remote job waits for a worker. An unavailable runner leaves the descriptive analysis in chat. To change destinations, start a fresh workflow.

Use public UTF-8 CSV or TSV files with at most 100 columns, 50,000 rows, one million data cells and 16 MiB. Each group or curve step must fit 1,800,000 characters of compact numeric JSON. Solvio stops an oversized check without sampling. These limits apply to explicit single-file workflows with the local runner or Solvio agents. The browser still reads the file. For larger tables, see [storage-based investigations](#enable-library-investigations).

For a directed question such as “How does Marker vary with Age in @project2/panel.csv from storage?”, an enabled [storage pipeline](data-library.md#fit-an-adaptive-curve-from-storage) handles up to 500,000 rows. It reads the pinned file in the local reader, passes pairs to R and uses the returned diagnostics to decide whether to fit another model. The curve, report and replay scripts appear in the conversation.

### Investigate a measurement and write a report

In an enabled project, try “Investigate sepal length in @project2/flowers.csv and write a report.” Solvio checks the descriptive workflow in the browser, then prepares the project review in the same chat. It selects up to one eligible grouping variable and one continuous predictor by complete-pair coverage, breaking ties in column order. Effects and p-values play no role in choosing these columns. Check their scientific relevance before sharing. Alternatively, ask “Check the robustness of these results” after a supported saved workflow.

The review includes a predefined exploratory diagnostic. The worker first verifies the complete-pair result against R. Within groups, it divides each absolute deviation from the group mean by that group’s sample standard deviation. For curves, it chooses the fit with lower leave-one-out root mean squared error (linear on ties), then divides absolute fitted residuals by their root mean square. When the maximum score reaches 2.5, the worker repeats the same program once without that pair, choosing the first maximum in input order. The row number counts complete pairs from one within that step. The check skips negligible residuals and omissions leaving too few observations or distinct values.

The primary estimates always keep the observation. The report compares group differences and changes in sign or Holm p-value classification at 0.05. For curves it compares prediction errors, their ranking and the slope of the linear fit. This is a sensitivity check for a single large deviation. It can miss influential observations, including high-leverage points. Neither a flag nor a threshold crossing establishes a data error or scientific importance. Check the source and consider other explanations.

The completed report appears above the interactive figures. **Download illustrated report** saves a standalone HTML document with static figures, methods, results and fingerprints. Inspect labels and small cells before sharing. **View Python and R code** shows the programs in chat. **Reproduce · ZIP with numeric inputs** also includes individual observations, a manifest, SVGs, checksums and the decision rule for adaptive runs. Handle this archive like the source data. If the approved programs or rule have changed, code export stops.

To replay, inspect the extracted scripts, check `SHA256SUMS` against a trusted copy, and run the following from the extracted directory with Rscript available.

```sh
uv run --no-project --python 3.12 --with "numpy>=2,<3" --with "scipy>=1.14,<2" replay.py
```

Replay verifies the ordered numeric inputs and programs, runs Python with embedded R checks, compares estimates within tolerance and rechecks adaptive decisions and omissions. It starts at the numeric pairs. Keep the original version separately to audit column selection, missing rows and group coding. The report records the original image digest. Local numerical libraries may differ.

### Test alternative analyses in the shared runner

In an enabled lab project, ask a question in chat using a continuous outcome in a project CSV or TSV.

> Investigate CRP in @project2/markers.csv and test alternative analyses on the shared runner.

Or follow a saved project exploration with “Run alternative analyses through the shared runner and tell me which conclusions hold up.” Review the selected columns and built-in Python and R programs in chat. **Approve and run in project** shares the numeric inputs, labels and results with project members. One approval covers the listed analyses and their conditional checks. The programs come from supported templates. The runner receives numeric columns and a program fingerprint, never a free-form script from chat.

The report opens with **Which conclusions hold up?** Read the contrasts and uncertainty alongside that summary.

| Question | Check on the original complete pairs | How to interpret it |
|---|---|---|
| Could extreme values drive a group difference? | Compare mean differences with differences in medians. With at least five observations per group, also compare means after trimming 20% from each end, rounding down. | A reversal warns that the choice of summary matters. Medians and trimmed means measure different aspects of the distributions. Check the reported Welch estimates separately. |
| Does a fitted slope capture the pattern? | Compare its direction with Spearman rank correlation, using average ranks for ties. When quadratic leave-one-out RMSE improves by more than 5% over a non-negligible linear error, repeat the rank analysis on either side of the predictor median. | Opposite local trends can make an overall slope misleading. The lower range includes ties at the median. A local check requires six pairs and three distinct values in each variable. The diagnostic cutoff does not define scientific importance. |

Solvio computes simultaneous bounds for group medians using binomial order statistics and a Bonferroni allocation of 0.05 across the groups in that step. Difference bounds subtract opposite endpoints. Small groups can lack finite bounds. These bounds assume independent sampling. Rank comparisons are descriptive. The direction check also considers the original fit after any eligible single-row omission. Agreement across methods on the same sample cannot establish causality or independent replication.

For supported two-cohort investigations Solvio runs these checks separately in each cohort. Adjusted regression workflows retain their separate R verification. The server checks the alternative estimates against the original numeric pairs after Python and R agree. A mismatch stops the run. Download the illustrated report or replay package in chat to inspect the methods and calculations.

A runner built before these checks can still run the earlier workflows. To enable the new checks, finish pending work, rebuild the R-enabled image and restart the private runner and coordinator from the same checkout. A completed run retains its original programs and results. Start another exploration to apply updated checks.

### Follow up unexpected findings

In a lab project with an R-enabled shared runner, ask in chat using a project file you can share.

> Investigate sepal length in @project2/flowers.csv. Follow up on unexpected findings and revise the report.

After a saved project exploration, you can also ask “Investigate unexpected findings and update the report.” Check **Follow up unexpected findings** in the proposal. It lists the selected measurements, triggers and maximum additional work. **Approve and run in project** covers one conditional round on the same numeric inputs. Project members with read access can see the individual measurements. You can leave the conversation and return to the saved run.

The coordinator waits for verified primary results and any single-observation checks. It applies the following rules to each eligible analysis, including matched analyses across two cohorts. Direction changes require opposite signs with both magnitudes above 10⁻¹².

- **Does the higher mean reflect most observations?** A mean difference can disagree with the median difference, trimmed mean difference, single-row omission or other cohort. Solvio checks the first conflicting pair in group order, prioritizing disagreements across cohorts. With at least five observations per group and three distinct values across the pair, it computes pooled ranks in the original sample. The report gives the fraction of cross-group pairs in which the first observation exceeds the second, counting ties as half. Solvio also counts wins directly on the original measurement scale to verify the estimate.
- **Does the trend change across the predictor range?** A slope can disagree with rank correlation, a single-row omission or the other cohort. A quadratic fit can also lower leave-one-out prediction error by more than 5% as described above. Either finding triggers two local fits, one at or below the predictor median and one above. Each range needs 12 complete pairs, five distinct predictor values and three distinct outcome values. The worker fits linear and quadratic models in each range and checks whether the local slope and rank correlation agree in direction.

Read **What changed after follow-up?** in chat or the illustrated report. It preserves the original result, explains the trigger and reports any remaining disagreement. If either range or the chosen pair lacks enough data, the question remains open. By default this ends the investigation. You can include model-selected checks in the original proposal as described below. These analyses reuse the observations that prompted the question. They describe sensitivity and cannot independently confirm a finding.

The replay ZIP includes `followup_rule.py` and the numeric inputs for each step. Replay reconstructs the choices and checks the follow-up inputs before accepting the results. A rank step uses derived ranks and recoded groups, so it has no **Save step as project CSV** action.

### Let the model choose a sensitivity analysis

In a project with an R-enabled shared runner, try a single request using a continuous measurement.

> Investigate CRP in @project2/markers.csv. Choose and run additional analyses and update the report.

Or ask “Choose and run additional analyses in R and Python and revise the report” after a saved exploration or supported two-cohort comparison, before submitting a project run for that result. If a workflow already has a run, start a fresh exploration. The original run retains its approved scope.

Check **Choose an additional experiment** in the project proposal. One approval covers the initial investigation, the conditional checks above and up to one model-selected experiment on the same inputs. The selected model can stop. It receives a list of feasible checks and qualitative warnings such as a direction reversal after omitting one observation. It receives no rows, measurement values, labels, file names or chat text. The ordinary follow-up rules remain available without this model request.

| Question | Additional analysis |
|---|---|
| Do extreme outcomes drive the mean difference or slope? | Cap the lowest and highest 10% of observed outcomes at the nearest retained values, rounding the number per tail down. Use separate limits for each group, with at least ten observations per group or curve. Refit with all rows. |
| Does the trend depend on extreme predictor values? | Refit within the central predictor range after setting aside 10% at each end, rounding down and retaining all boundary ties. |
| Could different predictor ranges explain discordant slopes? | Refit each cohort within the intersection of the two observed predictor ranges. Inspect both estimates. The populations can still differ within that range. |

Each restricted fit needs at least 12 pairs, five distinct predictor values and three distinct outcomes. Solvio skips transformations that leave the data unchanged or provide insufficient variation. A cohort comparison needs a feasible change in both files. The worker executes the same check separately for each cohort. A change in sign flags sensitivity. Retaining a sign cannot establish equivalence, causation or independent replication. Use the original analysis for inference. The follow-up estimates depend on choices made after inspecting the data.

The chat and illustrated report show original and revised estimates side by side. **Reproduce · ZIP with numeric inputs** includes the option list, selected index, `experiment_rule.py` and per-step scripts and data. Offline replay reconstructs the menu and derived inputs from the original measurements, then verifies the chosen analysis. It uses the recorded selection without repeating the model request.

The coordinator needs the selected model configuration and credentials. Keep model credentials out of the execution containers. Lab model policy, daily request limits and budget controls apply. An invalid response, interrupted call or unavailable model leaves the earlier verified results in the report with an explanation. After an interruption, the coordinator waits up to a minute for the pending decision and avoids a second charge. The private runner continues to accept only approved numeric jobs.

### Investigate competing explanations

> Investigate CRP in @project2/markers.csv. Test competing explanations and revise the report.

You can also ask “Test competing hypotheses” after a saved project exploration or a supported two-cohort comparison. Check **Test competing explanations** in the proposal. Approve once to allow up to three model decisions on the shared runner. Start a new exploration if you already approved a different scope.

Solvio uses the initial diagnostics to formulate competing predictions for the observed mean differences or linear slopes. For example, a few high values might change the sign of a group difference even when most observations follow the opposite pattern. Solvio can limit extreme outcomes within each group. If the sign reverses, it can test high values alone and low values alone. A trend can prompt checks of predictor range, extreme outcomes or the overlap of two cohorts. Each fit starts with the original observations and uses the same rules for both cohorts.

Each request sends the eligible tests, qualitative warnings and prior direction assessments to the approved model. The model selects one permitted check or stops. Solvio runs the numeric job in Python and R, verifies it and rebuilds the choices before the next request. The first choice fixes the comparison. Each decision can add one job per cohort. The run stops when the model stops, no distinct eligible check remains, the three rounds finish or planning becomes unavailable. The same lab policy and budget apply at each decision.

Read **Competing explanations** in the conversation or illustrated report. Compare the original estimate with each check, including changes in magnitude. Solvio treats absolute estimates at or below 10⁻¹² as unresolved for direction. This numerical tolerance does not measure scientific importance. Check the original records before interpreting a reversal. Limiting both ends can mask different effects at each end, and changing a predictor range changes the population being described. These exploratory checks reuse the data and cannot identify a cause.

The replay ZIP adds the recorded options, decisions, prior assessments and `hypothesis_rule.py`. It reconstructs each round from preceding results and verifies the derived inputs and calculations offline. It cannot predict how a fresh model request would respond.

### Verify a two-cohort comparison

Use two files in the same shared project and ask a [cross-cohort question](chat-analysis.md#compare-two-independent-cohorts-in-chat). Solvio can propose a check after the browser comparison. To request one later or reopen a canceled proposal, ask “Check the robustness of these results” in the same chat after an automatically planned comparison.

Check both file names and versions, group codes, column roles and complete-pair counts. The project worker uses a common set of group labels, with at least two variable observations per group, or at least twelve complete pairs with five distinct predictor values for a curve. **Approve and run in project** covers the two primary fits, at most one omission per cohort and any [conditional follow-ups](#follow-up-unexpected-findings) listed in the proposal. Project readers can access numeric pairs from both files. Removing either source version removes the dependent computation.

**Cross-cohort findings** compares matched differences or linear slopes side by side, shows B minus A, and flags changes of direction after refitting. Group reports also compare measured means with means standardized to pooled group counts. Curve reports compare leave-one-out errors within each file. These are exploratory descriptions. They cannot demonstrate replication, rule out population differences or test an interaction between cohort and exposure. The illustrated report and replay bundle identify both input fingerprints.

### Stream large cohorts in project chat

> Does dose predict score after adjusting for age and baseline across @project2/first.csv and @project2/second.csv?

Use one or two public, non-sensitive project files with independent observations. Check that outcome, exposure and adjustment columns have the same meaning and units in both files. Solvio matches headings case-insensitively and allows different column orders. It cannot establish whether the same people occur in both cohorts or whether measurements are comparable.

1. Ask the question with your column names. For two files, Solvio proposes streaming for supported comparisons when either exceeds 1 MiB. It also recognizes a single large correlation or simple linear model. For a single adjusted model, the usual Python and R workflow takes priority within its file and row limits. Add “in batches” to request streaming explicitly on smaller files.
2. Review the pinned files, selected variables and destination in chat. Approve once. The lab must be [enabled](#enable-a-lab) with the coordinator running via `uv run manage.py lab_compute`. This path runs fixed Python routines on the coordinator. It needs temporary disk space for a verified copy of one source at a time. It uses no model calls, remote workers or R runtime.
3. Close the browser if needed. Reopen the chat for progress, pause, cancellation and results. After an interruption the coordinator verifies the current source again, then seeks to the last committed record boundary. The entire storage object is read during verification. Changed bytes or lost access stop progress.
4. Inspect the slope plot and expand **Estimates and cohort profiles**. Download the illustrated HTML report or choose **Reproduce from batch statistics**. To use the complete observations in a new question, save a cohort as a project CSV and copy its versioned `@` reference. For example, ask “What is the correlation between dose and score in @project2/analysis-<id>-1.csv#v1?” Substitute the saved reference.

**Input limits.** Each UTF-8 CSV or TSV can have up to 2,000,000 data rows, 100 columns and 256 MiB. Use one record per line up to 64 KiB. Choose a continuous outcome, one exposure and up to four numeric adjustments. Each cohort needs 100 complete observations and at least three distinct observed outcomes among them. Blanks, NA, N/A and null count as missing. Other nonnumeric values, nonzero magnitudes outside 10⁻¹² to 10¹², collinear predictors or negligible residual variation can stop the fit.

**How follow-ups are chosen.** Each cohort gets complete-case means, standard deviations, Pearson correlation and a linear exposure slope with an intercept. Without adjustments the report includes a 95% interval for Pearson’s r and compares two independent correlations using Fisher’s transformation at the two-sided 5% level. This assumes approximately bivariate normal data. Comparing correlations asks a different question from comparing changes in outcome per unit of exposure. Adjusted models also get a crude slope on the same rows. Missing adjustments trigger a separate crude fit on all available outcome and exposure pairs. With at least five distinct exposure values, Solvio checks for curvature by adding a quadratic term when estimable. Its coefficient has units of outcome per squared exposure unit.

With two or more adjustments, Solvio omits each adjustment in turn if adjustment shifts a slope by at least 20% of the larger absolute slope or the two primary estimates have opposite signs. A trigger in either cohort runs the checks in both. The report flags reversals and compares matching estimates as B minus A, in reference order. Conventional standard errors and approximate 95% normal intervals assume independent observations and constant residual variance. Differences combine independent variances. These exploratory checks have no multiplicity correction. Missing data and confounding can still bias results. Use a separate analysis for repeated measures, binary outcomes or time to event.

**Retention and reuse.** The coordinator saves signed checkpoints every 50,000 records and at file boundaries. Each contains centered sums of products, counts, means and up to three distinct outcome and five exposure values per batch for eligibility checks. The ZIP contains cohort summaries, checksums, the report and Python replay code. Protect these summaries as research data. Replay checks estimates and model selection from summaries. Checking the original parsing requires the pinned files. Saving complete rows rereads the verified source and writes only selected numeric columns to a separate project file, subject to access and storage quotas. This excludes people missing any adjustment even if a later question omits that adjustment.

**Validation.** The Chromium chat test in `benchmarks/chat_journey.py` used two synthetic million-row files with 900,000 complete rows each. It interrupted the scan after 150,000 records, resumed from the checkpoint, compared both adjusted slopes and standard errors with R, replayed the report and used a saved CSV in another question. A separate local scan of a two-million-row synthetic TSV (four numeric fields selected from five) measured 136.8 MiB peak process memory at 50,000 rows and 137.7 MiB at two million. This measurement covers the parser and statistics in a Django process and excludes uploads, database writes and browser activity. Another test compares four fits and a Pearson correlation interval on R’s `airquality` data. Local and simulated S3 storage tests cover file access. Production S3 throughput and concurrent million-row runs remain unmeasured.

### Stream binary outcomes, survival and repeated visits

Use an [enabled lab project](#enable-a-lab) and public, non-sensitive data. Type the column names and one or two project references in chat. For smaller tables up to 1 MiB, add “in batches” to request streaming explicitly. Each file follows the [streaming limits](#stream-large-cohorts-in-project-chat) for bytes, rows, encoding and record width. The clinical methods have their own observation requirements below. Review the outcome, codes and destination before approving. You can leave chat while the job runs.

**Binary outcomes**

> Compare response rates by arm after adjusting for age in @project2/outcomes.csv.

Use one independent record per person. Code response and arm as 0 or 1. The report shows events, observed proportions, the absolute difference in risk and the odds ratio for arm 1 versus 0. Name up to two numeric adjustments for a grouped logistic fit with an intercept and linear main effects. Crude and adjusted calculations use the same complete rows. The difference between the estimates alone cannot establish confounding.

Each arm needs at least 20 complete records. Fewer than five events or non-events in either arm suppresses the odds ratio and risk difference interval. The adjusted fit needs at least ten events and ten non-events per parameter including the intercept. Separation, singularity and convergence checks can withhold that fit. Intervals use large-sample approximations. There can be up to 4,096 distinct complete combinations of arm and adjustment values. The scanner preserves exact observed combinations and stops above this limit.

**Survival**

> Compare survival by arm using days and event in @project2/followup.csv.

Use one independent record per person. Supply nonnegative follow-up times and code events as 1 and right censoring as 0. Omit “by arm” for a single curve. With groups, use 0 and 1. Each group needs 20 complete observations. The limit is 4,096 distinct observed times across groups per file, including censoring. At a tie, events are counted before censoring. Move the time slider to inspect survival and numbers at risk. Median survival is the first time the curve reaches or falls below 50%. The log-rank test needs at least five events per group and positive variance. This approach assumes independent censoring. Delayed entry, competing events, adjusted hazards and repeated events require different analyses.

**Longitudinal observations**

> How does score change over week for each participant id in @project2/visits.csv?

Sort by integer `id`, then strictly increasing numeric `week` within participant. Irregular visits are allowed. Use unique numeric IDs without meaningful leading zeros. Missing IDs or visit times and duplicate visits stop the analysis. Missing outcomes contribute to the missingness count. Solvio estimates one linear slope per participant with at least two observed visits and gives each participant equal weight in the mean. It compares that mean with the mean of first-to-last slopes. At least 30 eligible participants are required. The intervals use between-participant variability and a normal approximation. This is a descriptive sensitivity check. A mixed-effects model, adjustment for dropout or imputation requires a separate analysis.

**Recovery and reproducibility**

The coordinator reads verified bytes in 50,000-row batches and retains a signed checkpoint. For repeated visits this includes the unfinished participant’s numeric ID and running measurements until that participant is complete. No ID is sent to agents or included in the replay. Each cohort is evaluated separately. The report records each completed stage. Use **Reproduce from batch statistics** to download the illustrated report, source and program fingerprints, stage receipts, grouped inputs and a Python replay script. Run `uv run --no-project --python 3.13 replay.py` in the extracted folder. Grouped inputs can disclose a rare observation, especially when a predictor combination or event time occurs once. Keep exports private. A saved complete-row project CSV contains the selected original numeric columns, including the ID if used. It can contain participants without enough visits to estimate a slope.

**Optional distributed stages**

By default all clinical stages run on the project coordinator. To opt in, [enroll Solvio agents](#enroll-on-the-solvio-server) using a rebuilt worker image and Go agent. Add `stream_images` to the private worker policy. Set it to a list of compatible image IDs already in `images`. Include every selected file hash in `public_sources`. A free compatible agent at review time enables the remote proposal. An approved plan stays on that destination. The coordinator retains the file scan and sends only the grouped predictor values and counts, event-time counts or participant slope summaries. No source path, chat text or generated command is sent.

Stages run sequentially. After each checkpoint the scheduler can select a different eligible CPU agent. An offline agent that has received a job retains its job key. Solvio waits for reconnection and stops on unknown status. After each result, the coordinator repeats the fixed calculation, checks agreement and records the job key, image, input digest, output digest and resource usage. This consistency check uses the same program on both sides. Independent statistical checks against R run in the test suite. The Go driver labels its private job input on SELinux hosts and mounts it read-only.

**Validation scope.** Three Chromium investigations each used a million synthetic rows. Two Go agents on one Linux VM executed eight stages in rootless Podman. All three exports replayed offline. Separate tests use R’s `survival::lung` and `ChickWeight` datasets to check adjusted odds, Kaplan–Meier curves, log-rank statistics, individual slopes and uncertainty. The deployment tests cover one host and synthetic data. They do not establish clinical validity or multi-host performance.

### Investigate multiple endpoints in chat

> Investigate all outcomes by arm adjusting for age across @project2/outcomes.csv and @project2/visits.csv and write a unified report.

Use one or two public, non-sensitive CSV or TSV files in the same [enabled project](#enable-a-lab). The [streaming limits](#stream-large-cohorts-in-project-chat) apply. These requests work with small files too. Solvio reads the pinned headers and shows the proposed models, columns and execution destination in chat. Check that the coding and assumptions match your question, then choose **Approve and run in project**. Closing the page leaves the computation running.

| File layout | Recognized columns | Analysis |
| --- | --- | --- |
| One row per participant | `response`, `responder`, `remission` or `readmission` | Binary response risks and logistic odds ratios |
| One row per participant | `days`, `time`, `duration` or a follow-up time such as `followup_days`, plus `event`, `death` or `relapse` | Cox hazard ratios |
| One row per visit | `id` or a participant ID such as `participant_id`, time such as `week`, `visit_day` or `month`, and `score`, `measurement` or `value` | Random-intercept linear mixed model |

Use 0 and 1 for the group and binary indicators. The group defaults to `arm`. Name another group with “by treatment” and up to two numeric baseline adjustments with “adjusting for age and baseline”. Each file must include these columns. Combine response and survival in one file if appropriate. Keep repeated visits separate to avoid counting a participant’s event more than once. Solvio analyzes the files independently without joining records. The header rules recognize one outcome per family per file. Review coverage explicitly. Unrecognized variables are omitted and ambiguous role matches stop planning. To use other column names, request the model directly.

**Survival**

> Fit a Cox model for survival by arm using days and event adjusted for age in @project2/outcomes.csv.

Supply positive follow-up times, with 1 for an event and 0 for right censoring. The model assumes independent participants, conditionally independent censoring and proportional hazards. Solvio fits crude and adjusted estimates on the same records, with Breslow handling of ties. Each fit requires five events per group and ten events per coefficient. The scanner retains up to 12,000 distinct combinations of time, group and adjustments. A continuous predictor with many distinct values can exceed this limit even on a smaller file.

A score test checks the group effect against log time. It cannot rule out other violations. At p < 0.05 Solvio refits through the lower median event time with administrative censoring, then among people still under observation and event-free after that time. The second contrast describes a selected risk set. Both estimates are exploratory. This workflow does not handle delayed entry, competing events or recurrent events.

**Repeated measurements**

> Fit a mixed-effects model for score over week by participant id by arm adjusted for age in @project2/visits.csv.

Use integer participant IDs sorted numerically, followed by strictly increasing observed times. Keep group and baseline columns constant per person. At least 30 people need repeated complete observations, with at least ten per group. The scanner retains summary matrices by visit count for up to 512 distinct counts. Participants with a single complete measurement can contribute to the model.

The participant random intercept uses restricted maximum likelihood. Grouped models include time, group and their interaction. The primary estimate is the slope difference for group 1 minus group 0. Omit “by arm adjusted for age” for a single time slope. The report contrasts the estimate with a slope from participant-centered measurements. Check linearity, conditional residual independence and the missingness assumptions. These models do not correct for informative dropout or include participant-specific random slopes.

**Read and reproduce the report**

Each endpoint uses its own complete records. A sparse, singular or overly diverse fit can be withheld while other estimates remain visible. Invalid coding or an ambiguous input stops the run. The intervals use normal approximations without multiplicity or post-selection correction. Related endpoints may share participants. A consistent direction across endpoints does not establish causation or independent replication.

Use **Download illustrated report** or **Reproduce from batch statistics** in chat. The replay includes both Python modules, summaries, checksums and stage records. The same [privacy and recovery rules](#stream-binary-outcomes-survival-and-repeated-visits) apply. Saved project CSVs contain the intersection of complete rows across selected fields in each source.

The coordinator can run all stages. For optional agents, rebuild the worker image containing `clinical_models.py` and list its approved digest in both `images` and `model_images` in the worker policy. Keep `stream_images` for the earlier clinical workflows. The project must allow each public source checksum. Agents receive grouped counts or cross-products, which can still disclose rare values.

**Validation.** A Chromium chat test submitted two synthetic million-row files, left the page, reopened the result and replayed the exported report. Two Go agents on one rootless Podman VM alternated seven stages. The coordinator recomputed every result. Separate checks use R’s survival package on `lung`, nlme on `ChickWeight` and a synthetic time-varying example. These comparisons check implementations. Clinical validation and multi-host performance remain open.

### Compare trajectories across project files

> Do score trajectories differ by arm across @project2/first.csv and @project2/second.csv? Try natural cubic splines, multiple imputation and participant-level cross-validation. Investigate why findings fail to generalize across cohorts.

Solvio runs the same checks for a short trajectory question. You can omit the method names.

> Do score trajectories differ by arm across @project2/first.csv and @project2/second.csv? Check for nonlinear trends and missing visits.

> How does pain change over time by treatment in @project2/visits.csv?

> Model score over week by participant id by arm with random slopes adjusting for age in @project2/visits.csv.

Use public, non-sensitive CSV or TSV visit files in an [enabled project](#enable-a-lab). Name the outcome and, for a group comparison, the 0/1 group column. For “over time” or “trajectories”, Solvio looks for one time column such as `week`, `month`, `visit_day` or `time` and one participant column such as `id`, `subject` or `participant_id`. Name the columns explicitly if several match. The chat proposal shows the roles and file order before **Approve and run in project**. An explicit random-intercept request still uses the simpler [mixed model](#investigate-multiple-endpoints-in-chat).

**Check the design.** Sort by numeric integer ID and strictly increasing numeric time. Keep group and up to two optional numeric adjustments fixed per person. Adjustments require a group in this workflow. Keep the same column names and coding across cohorts. The analyst must verify participant independence, measurement units and time origin. Different file checksums cannot establish independence.

**Read the curves.** Solvio estimates correlated participant intercepts and time slopes by restricted maximum likelihood. The linear fit estimates average change per time unit. The second model adds a fixed quadratic term. The natural cubic spline model allows a flexible population curve with two interior knots at one third and two thirds of the observed time range. All three keep the individual random slope linear. Grouped analyses include group interactions with the time terms. The plot shows predicted population change from the first time or the difference in that change for group 1 minus group 0. Shading represents pointwise normal 95% intervals. Use the slider to read values in chat. The slope standard deviation describes how rates vary across participants. Individual predictions and identifiers are excluded from the report.

**Assess incomplete follow-up.** The primary fits use available complete visits. A sensitivity analysis repeats the linear fit among participants observed at the earliest and latest usable times with all their recorded rows complete. Check the number retained, the direction and size of the change, and the intervals. Different visit schedules can exclude participants from this check even when they attended every planned visit. A visit absent from the input cannot be counted as missed. Informative dropout can still bias results.

**Multiple imputation.** As a separate sensitivity check, Solvio fills recorded missing outcomes only for people with at least one usable visit, known time and complete predictors for the row. It never creates visits, fills baseline covariates or extrapolates beyond the observed time window. Check the number filled against incomplete rows. Under a missing-at-random assumption it draws fixed effects and jointly samples missing scores conditional on observed scores from the most flexible stable mixed model (spline, quadratic, then linear). The coordinator works on grouped cross-products with Gaussian draws and a Wishart residual term. It refits 20 completed datasets with a reproducible seed and pools changes and pointwise normal intervals using Rubin’s rules. Holding variance components fixed during imputation can understate uncertainty. Compare the pooled endpoint with the same model on observed visits.

**Participant cross-validation.** The coordinator assigns all visits for one participant to the same fold using a deterministic hash of their numeric ID. Each of five training partitions estimates its own time scale, knots and coefficients. Each participant contributes observed visits to one test fold. Every candidate uses the same held-out complete visits inside each training window. The report counts visits outside these windows and excludes them from scoring. Candidates must converge in every fold. A failure can leave fewer models or no valid comparison. The lowest pooled root mean squared error (RMSE) in the first file selects the model. This internal estimate can be optimistic. Neither imputation nor the second file enters selection.

**Check transfer.** With two files, Solvio scores the first cohort’s fixed predictions on complete visits in the second cohort within the training time range. Root mean squared error weights visits equally, so people with more visits contribute more. It has no uncertainty interval. Solvio keeps the selection fixed even if a competing model predicts the second file better. Separate fits in the second file let you compare estimated slopes and curvature. When the windows match, the report also compares the selected model’s end-of-window change (or group difference in change). A similar change can coexist with poor absolute predictions.

**Investigate a loss of accuracy.** Inspect average residuals before and after the training midpoint, overall calibration offset, missingness, participant-level covariate means and differences in pooled standard deviation units. Matching visit frequencies reweights second-cohort squared errors at the exact training times, requiring complete fold coverage and at least ten observations per training time. Removing the target mean error uses target outcomes and only diagnoses a possible offset. Where all visits overlap, compare with the same model refit by participant folds in the second file. None of these checks establish the cause of a discrepancy. Test any proposed correction in new independent data.

**Interpret differences cautiously.** The interval for the second estimate minus the first combines independent standard errors. Overlap with zero does not demonstrate equivalence. The report is exploratory and does not adjust for multiple comparisons.

**Limits and execution.** Each fit requires 30 people with at least three complete visits and, for a group comparison, at least ten such people per group. A singular or unstable model can be withheld separately. The [streaming limits](#stream-large-cohorts-in-project-chat) apply with additional bounds of 24 complete visits per person and 96 distinct combinations of observed visit times and recorded missingness per file. A spline requires at least four distinct observed times. The coordinator limits the additional fold summaries to 480 combinations of fold, observed times and eligible gaps and 100,000 matrix cells. Exceeding these limits withholds cross-validation and imputation while preserving the observed fits. Imputation also requires at most 24 combined visits per contributing person and 96 completed schedules. Solvio preserves exact times. Sorting, coding or schedule errors stop the scan.

The coordinator checkpoints the unfinished participant and aggregates cross-products by schedule. These summaries can reveal rare records. Treat exports as research data. The coordinator works without external agents. The spline, participant folds and imputation run on the coordinator. To distribute the linear, quadratic and retained stages per cohort, add the digest of a rebuilt worker containing `trajectory.py` to both `images` and `trajectory_images`, and list both public file hashes in `public_sources`. Use **Reproduce from batch statistics** in chat to download the report and replay files. Run `uv run --no-project --python 3.13 replay.py` in the extracted directory.

**Validation.** A Chromium chat test used two synthetic files of 100,000 visits each. The 12 stages ran first on the coordinator alone, then with two Go agents on a single local Podman VM sharing six stages. Both runs returned identical statistical reports and the exported results replayed offline. Independent checks against R’s nlme and splines packages cover the spline contrast, standard error, random slope variability and all five held-out errors on synthetic visits. The public Milk dataset supplied 1,337 visits from 79 subjects for a separate check of endpoint change against R. An analytic test also checks the joint distribution of two imputed measurements in a random-intercept model. A separate test recalculates prediction errors directly from individual visits. These checks concern statistical implementation and workflow behavior. They do not establish clinical validity.

### Test a trajectory correction in a third cohort

> Do score trajectories differ by arm across @project2/first.csv, @project2/second.csv and @project2/third.csv? Test the correction in the third cohort.

Or start with two files and follow up in the same chat after the report appears.

> Test the correction on @project2/third.csv

Use three public, non-sensitive visit files in one [enabled project](#enable-a-lab). Follow the [trajectory requirements](#compare-trajectories-across-project-files) above. Verify that the participants are independent and that the outcome, units, group codes and time origin agree. Reserve the third file before exploring the data. Solvio rejects duplicate files and checks the third file and its content hash against retained project computation history. This cannot detect overlapping participants or prior analysis elsewhere.

Check the file order in chat before choosing **Approve and run in project**.

1. **Train on the first file.** Participant-level cross-validation selects the population trajectory. Solvio freezes its time scale and coefficients.
2. **Investigate the second file.** If prediction error increased relative to the first file’s internal estimate, Solvio tests two explanations. Predictions may be off by a constant amount or the discrepancy may change linearly over time. Each correction applies equally to both groups. With full time overlap, Solvio compares five-fold errors on held-out participants, fits the best correction on the second file if it reduces RMSE by at least 5%, and otherwise keeps the original predictions.
3. **Lock the decision.** The coordinator saves the rule before opening the third file. A follow-up reproduces the decision from the pinned earlier versions and checks its fingerprint against the saved result. A mismatch stops the test.
4. **Read the independent test in chat.** Solvio scores the same complete visits with both fixed predictions. At least 30 participants are required and all complete visits must fall within the training window. Support requires at least 5% lower RMSE and a positive lower bound on the paired reduction in mean squared error. The normal 95% interval weights visits equally, clusters by participant and excludes uncertainty in fitting the two models. The 5% threshold is a software default. Decide separately whether an improvement matters scientifically.

The report identifies insufficient evidence, increased error or a supported correction. Check whether corrected error still exceeds the original internal estimate. If the observation windows match and fits are stable, a separate analysis compares mean change or group differences in change across the first and third cohorts. Better predictions alone cannot establish that the scientific effect replicated. The third file never tunes the correction.

The shared coordinator handles the independent test without remote workers. **Reproduce from batch statistics** exports the calculations and grouped summaries. A browser test exercised both prompts using three synthetic cohorts of 100,000 visits each. Separate numerical checks include a reversed shift that makes the proposed correction harmful.

### Investigate one adjusted model

In a lab project, reference a public CSV or TSV and name the outcome, exposure and one to four baseline adjustments.

> Does dose predict score after adjusting for age and baseline in @project2/panel.csv?

For larger project tables, the server verifies the pinned file and counts usable records before any browser download. The chat shows how many rows have complete data, how many lack adjustments and how many lack the outcome or exposure. No runner job starts during this check.

Solvio uses project storage directly above 10,000 rows or 240,000 file bytes with an enabled runner. To request that route on a smaller file, ask “Does dose predict score after adjusting for age and baseline in @project2/panel.csv directly from storage?” On a small table, add “Check robustness” to start from a browser fit.

Use the column headings from your file. For a particular destination, end with “Check robustness on the local runner” or “Check robustness on a remote agent”. You can also ask for these checks after reopening a saved adjusted regression in the same project chat. The original file version must still be accessible.

Review the column order, binary coding, eligible checks and destination before choosing **Approve and run in project**. This shares numeric inputs and results with project members. The [project coordinator](#persistent-services) can continue with the chat closed. Remote execution requires a [Solvio agent](#solvio-remote-workers) and a permitted public source fingerprint. A run stays on its approved backend. A compatible free agent can take the next step.

For storage runs, the server streams a verified copy from the local library or S3-compatible store, keeping just the named columns in memory. Python estimates the linear model with HC3 intervals or fits logistic regression by Fisher scoring with Wald intervals. For browser runs, the browser supplies the independent estimates. The isolated runner executes R on numeric projections. The original file stays out of the browser on a storage run. Exporting the ZIP or saving a step as CSV transfers the corresponding numeric data to the browser. The coordinator compares sample sizes, estimates and interval bounds before choosing another step. A discrepancy stops execution. The decision rules are fixed and require no language model calls. On storage runs the coordinator computes the next Python fit only after verifying the preceding R result. It derives each new input from the original selected records, so a restriction in one check never carries into another by accident.

1. Fit linear regression for a continuous outcome or logistic regression for a recognized binary outcome. Check the unadjusted exposure estimate on the same complete records.
2. If adjustments are missing, compare the unadjusted estimate on all observed outcome and exposure pairs. Browser fits can also pool 20 imputations of missing adjustments when estimable. Storage runs skip imputation. The imputation assumption still needs scientific review.
3. When adjustment changes the slope or log odds coefficient by at least 20% of the larger absolute coefficient, drop each eligible adjustment in turn on the same records. This is an exploratory threshold. A change alone does not establish confounding.
4. Check eligible quadratic and exposure-by-adjustment terms. If either kind of term has a pointwise 95% interval excluding the null and both checks ran, recheck interactions with curvature where estimable.
5. On storage runs with a numeric exposure, a shift at step 3 or a quadratic interval excluding the null triggers a sensitivity check. Sort the complete records by exposure and trim up to 1% from each end, rounding down and keeping ties at the boundaries. Refit the adjusted model on the retained records. The report shows the range and the new estimate. A difference can reflect a change in the study population. It does not establish bias.

The report keeps the primary estimate and separates it from these exploratory checks. Intervals do not account for model selection or multiple testing. The chat lists attempted checks that could not run because of input size or insufficient statistical support.

The conversation shows verified findings as they arrive, followed by an interactive comparison, methods, an illustrated report and a replay ZIP. For a storage investigation, Solvio saves each verified result before preparing the next input. A signed checkpoint binds the rules, numeric inputs and verified results. If the coordinator stops while deciding what to do next, it can repeat the Python calculation without repeating a verified R job. A local interruption can retry the unfinished step up to twice. After remote delivery, Solvio looks up the same job. If its status is unknown, execution stops to avoid a duplicate. To inspect or reuse the data, expand **Steps and numeric inputs**.

Use independent observations and numeric or two-level predictors. The storage workflow accepts one public UTF-8 project CSV or TSV up to 64 MiB, 200,000 rows, 100 columns and five million data cells. Each numeric step must fit 12,000,000 bytes after compact JSON encoding. A wide or high-precision projection can reach that limit earlier. The coordinator still needs enough memory for the selected data and each fit. The database retains the numeric inputs for replay.

Blank cells, NA, N/A and null count as missing. With a binary outcome, 1, yes, true or case is the event in the corresponding two-level coding. The primary fit needs at least 20 complete rows and five per fitted parameter. Binary models also require at least ten observations of each outcome per predictor. Check event direction, independence and the timing of adjustments before interpretation. The replay ZIP includes the Python reference implementation for storage runs. For larger single-predictor questions, see [curves from storage](data-library.md#fit-an-adaptive-curve-from-storage).

### Investigate adjusted models in chat

> Does ozone track temperature across @project2/first.csv and @project2/second.csv after adjusting for sunlight? Test competing explanations and revise the report.

Or ask “Could missing data or confounding explain this?” or “Investigate confounding, interactions, missing data and alternative models” after a saved [adjusted comparison](chat-analysis.md#investigate-interactions-curvature-and-missing-adjustments). Use two distinct files from the same shared project, an enabled R runner and editor access. If a different run has already been approved for that result, start a new comparison. For a new question the model proposes a common outcome, exposure and adjustments from the question and field metadata. Check that units, coding and timing agree across files. Identify baseline adjustments explicitly when possible. Automatic screening cannot determine which variables are confounders.

The browser fits the primary model and computes reference results for possible checks. Review **Test competing explanations** in chat and select **Approve and run in project** once. The proposal shows the maximum job count and makes the selected numeric inputs and results available to project readers. The worker schedules each round from verified R results using fixed rules. It makes no further model calls. The adjusted linear or logistic fit on complete rows remains primary.

1. **Did adjustment or a change of sample move the estimate?** Compare the crude and adjusted fits on the same complete rows. Where adjustments are missing, also compute the crude estimate on all observed outcome and exposure pairs. Compare the adjusted fit with 20 pooled imputations of eligible adjustments when available. Missing outcomes and exposures stay excluded.
2. **Which adjustment matters?** A change in either cohort of at least 20% of the larger absolute coefficient, above a numerical floor of 10⁻¹⁰, prompts omission of one adjustment at a time when two or more are available. Logistic comparisons use log odds ratios. The records stay fixed. This threshold guides follow-up and has no claim to scientific importance.
3. **Could curvature account for apparent effect modification?** Fit a quadratic exposure term and separate exposure-by-adjustment products when estimable in both cohorts. Opposing adjusted directions put interactions first. If any added term has a pointwise 95% interval excluding the null, recheck the interactions individually with the quadratic term included where possible. This combined check supports up to three adjustments.

Read **Revised findings** in chat or download the illustrated report. The figure compares exposure estimates. The table lists added terms separately. A change in odds ratio can occur without confounding. A weakened interaction under another specification leaves the explanation open. Intervals do not account for selection or multiple testing. The two cohorts may have related observations, and a difference in their individual significance levels cannot establish a between-cohort difference.

The investigation stops after the eligible checks, with a ceiling of ten follow-up rounds. The ZIP includes the projected data, programs and `model_trials.py` to reconstruct the chosen sequence, including the stopping decision. See [verification and data access](#verify-adjusted-models-in-r) and [evaluation](investigation-evaluation.md#adjusted-model-investigations).

### Verify adjusted models in R

For a [new adjusted comparison](chat-analysis.md#investigate-interactions-curvature-and-missing-adjustments) from two files in the same shared project, review the proposed checks in the conversation. You can cancel and later ask “Verify these results in R.” Older saved comparisons retain their original calculations. Start a new comparison to include the additional checks.

**Approve and run in project** shares the reviewed numeric inputs, field labels, binary coding and results with project members. Each row contains the observed outcome and exposure followed by adjustments in the displayed order. Missing adjustments remain null. Inputs are bounded to 240,000 serialized characters per cohort. The worker checks the original file versions, project permissions, environment and program digests. A new image built with the current R sources and matching runner and worker code is required.

The isolated program receives the numeric projection, term indices, model family and seed. Python invokes a fixed base R implementation. The R calculation has no access to the browser estimates. The runner and coordinator compare term indices, row counts, estimates and pointwise 95% intervals against the recorded browser calculations. Numerical tolerance is 1 part per million relative or 0.0000000001 absolute. Mismatches prevent successful verification. Each cohort has its own checkpoint.

The report covers the additive model and estimable quadratic, interaction and multiply imputed fits. To check [spline curves and prediction errors](chat-analysis.md#test-a-nonlinear-pattern-in-a-second-population), use **Reproduce in R** in the original chat. The shared worker checks each cohort separately. Cross-cohort interval calculations, variable selection, missingness assumptions and scientific interpretation remain outside this check. The ZIP includes numeric rows and replay programs for these fits. Protect it as research data.

### Reuse a step

For [single-file adjusted models](#investigate-one-adjusted-model), **Save step as project CSV** copies the selected numeric input to a new project file. The first columns are `outcome` and `exposure`, followed by any `adjustment_1`, `adjustment_2` and subsequent columns in step order. The joint check includes the centered squared exposure. A blank adjustment denotes a missing value. The imputation step saves its observed inputs and seed for replay. It does not export twenty filled tables. Use the versioned reference shown in chat and keep the run record for the coding and labels.

For descriptive workflows, **Download numeric input** returns the exact ordered JSON pairs used by that step. The first value is the outcome. For group comparisons the second is the zero-based group code shown in chat. For curve diagnostics it is the predictor. **Download run record** includes the mapping, source and projection fingerprints, image and script identifiers, attempt history and verified results.

For these descriptive steps, owners and editors can use **Save step as project CSV** to create a separate library file with columns `measurement` and `group_code` or `predictor`. Use the displayed versioned `@` reference in a new question. The CSV contains complete pairs only. Keep the run record with it. Row numbers across different steps cannot be used to join participants.

### Access and retention

People who can read the project can see who submitted a run, inspect its results and download its numeric inputs. The project receives no private prompts, conversation history or other table columns. Readers cannot start, pause, resume or remove runs. The submitting editor or lab owner can pause and resume. An already accepted job can finish while paused. A change in the submitter’s membership or project access can block further processing. Restore access before resuming.

Run records and intermediate numeric inputs are stored in the application database, separately from chat retention and file quotas. Deleting a chat leaves project computations in place. Deleting the original library file, project or submitter removes dependent records. The lab owner can remove finished runs from execution history. Separate CSV copies count against the project library quota and remain until deleted there. The private runner spool has a separate 24-hour lifetime. See [architecture](architecture.md) for service boundaries.

### Test predictions in a third cohort

Start with a new two-cohort adjusted investigation in an enabled lab project. Name the outcome, exposure and adjustments. Ask to test competing explanations. After the R checks finish, read **Predictions for a fresh cohort**. If no direction meets the rules, Solvio stops there.

> Does score track dose across @project2/first.csv and @project2/second.csv after adjusting for age and sex? Test competing explanations and revise the report.

> Test these hypotheses in @project2/third.csv

Use an independent CSV or TSV version in the same project with the original column names, coding, units and timing. Use at least 20 complete observations. The project table limits apply. Solvio pins the first eligible test version **before reading it for this comparison**. A canceled review, an incompatible file or an inconclusive result cannot be used to switch cohorts. Repeat the same request to recover the review or existing run. Approval authorizes the bounded project computation. The approved numeric inputs and results are shared with project members.

Solvio checks file fingerprints, common identifier fields and repeated numeric projections. It cannot establish that a cohort has never been examined elsewhere or that similarly named measurements mean the same thing. Confirm provenance and participant independence before requesting a test. This internal prediction record does not constitute public preregistration.

| Finding in A and B | Test in C |
| --- | --- |
| Adjusted estimates have 95% intervals on the same side of the null | Refit the adjusted linear or logistic model on complete observations. |
| A quadratic term has consistent interval direction | Test the centered square of the exposure with the original adjustments. This takes precedence over an interaction. |
| An interaction retains its interval direction with and without curvature | Test the first eligible interaction in adjustment order. Require both specifications to agree again. |
| Both crude point estimates oppose the shared adjusted direction | Refit without adjustments on the identical complete rows. Require both intervals to clear the null in the predicted directions. |

A required interval touching the null leaves the test inconclusive. The null is zero for slopes and one for odds ratios. The 95% intervals are pointwise. Multiple tests, selection, missingness and measurement differences limit interpretation. A recurring direction cannot establish causality. The illustrated report compares A, B and C. Keep both computation archives to reproduce the discovery fits and the independent check. The second archive starts with aggregate discovery evidence and the numeric inputs for C.

> Compare these hypotheses with published evidence.

This follows up with three bounded PubMed searches using public methods terms. Solvio prioritizes gaps and unresolved checks. These passages inform interpretation. They do not count as independent observations in C.

> Compare cohort C with published studies on dose and score.

Supply two explicit, non-sensitive public terms, exposure first. This compares the primary adjusted estimate in C with published estimates and intervals, subject to comparability checks. It cannot directly validate a quadratic term, an interaction or a sign reversal. Search access and the workspace review policy still apply. The evidence report and the numerical replay are separate exports.

## Enable a lab

Apply migrations with `uv run manage.py migrate` and build the UI with `npm run build --prefix frontend`. Copy the lab UUID following `?lab=` in a lab workspace URL. Set `SOLVIO_COMPUTE_LABS` on the web process and coordinator to that UUID or a comma-separated list of lab UUIDs. The default is empty. Use the same allowlist on all processes.

The default backend uses a private numerical runner. No remote agent is needed. To offer both the local service and Solvio agents for the same lab, run the R-enabled service, configure the worker pool and set `SOLVIO_BOOTSTRAP_PILOT=1` on both web and coordinator processes. This also enables the personal bootstrap pilot. The managed launcher sets it with `--runner`. With the pool configured and that flag off, the lab uses remote verification only. Rebuild worker images and update approved image IDs before using larger inputs. To distribute approved public data across machines, [enroll Solvio remote workers](#solvio-remote-workers). A separate [optional adapter](#compufab-pilot) is available for existing external pools.

For the [managed preview](bootstrap-pilot.md#managed-local-startup), set the allowlist in `.env` and start the launcher with a rootless Podman connection. On a machine with a rootless default, omit the connection argument.

```sh
uv run -m solvio.local --runner --connection podman-machine
```

The launcher starts a lab coordinator when the allowlist is present. The personal and shared APIs have separate permission checks. Keep the preview on loopback.

### Enable library investigations

A lab owner or editor can investigate public, non-sensitive project tables in chat. This grants a different kind of access from the background pipeline. The private library reader receives complete files, including unused fields. It returns column profiles and aggregate estimates. The chat retains the result, selected field names, file versions and checksums. A project file stays subject to existing permissions. Starting an analysis does not publish the conversation to other members.

1. Rebuild the standard image and frontend. Configure the lab UUID in both `SOLVIO_COMPUTE_LABS` and `SOLVIO_LIBRARY_COMPUTE_LABS` on the web service. Both lists default to empty. The second list enables schema discovery, association investigations and adaptive curves. Readers, personal files and other projects' inputs cannot be added to a shared investigation.
2. Restart the managed launcher with `--runner` as above. For a supervised installation, start the [private file reader](anndata.md#enable-data-chat) with the matching immutable image and `--serve`. The personal AnnData flag alone gives no lab access.
3. Open the project, upload a table and [ask about the outcome and exposure](data-library.md#test-competing-explanations). Solvio rechecks access before dispatch and again before returning results. Keep the chat open until the result is saved.

These synchronous requests use the isolated Python reader and have a 90-second container limit. They do not create resumable **Project runs** or share numeric inputs in the queue. For adaptive curves the reader needs the R-enabled build that managed startup creates. R and Python check the fits during execution. Other library investigations use Python with independent R comparisons in the test suite.

### Persistent services

For a dedicated single-host installation, supervise the private runner and the coordinator independently of the web service. Use the same checkout, a private persistent `.solvio` directory, and a single coordinator and spool per deployment. The coordinator needs application database access. Keep provider and storage credentials out of the runner environment. The tested setup uses rootless Podman and a pinned image. See the [Docker preview](execution-portability.md#rootless-docker) for Linux requirements and verification limits. On Linux with a rootless default engine, an example setup is

```sh
podman build --http-proxy=false --build-arg WITH_R=1 --iidfile .solvio/compute-image deploy/analysis
image_id=$(cat .solvio/compute-image)
env -i HOME="$HOME" PATH="$PATH" XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" SOLVIO_CLOUD_ONLY=1 uv run --offline --no-sync -m solvio.podman_runner --bootstrap --image "${image_id#sha256:}"
```

Start the coordinator in a second service with `uv run manage.py lab_compute`. Use `--once` for one reconciliation pass. Configure the host service manager to restart both processes on failure. Neither service needs a public port. Do not start a second runner against a live socket. Preserve the original image and spool when restarting. A changed program or image can block a pending step.

The coordinator checks the queue every two seconds. Each lab can have four active pipelines and each project can retain 50 runs. The runner also limits queue depth and 24-hour history. If a run reports no worker update, check the coordinator, its allowlist and database connection. A busy or disconnected runner is retried automatically. Each attempt has a stable key. On restart the worker first looks up that key, then retrieves and verifies completed results before advancing. Definite interruption, queue expiry or a runner failure permits up to two additional attempts for that step. An acknowledged job missing from the spool stops with unknown status. Numerical disagreement stops the pipeline. Check the last verified result before starting a new investigation.

### Test the integration

After [configuring the R test image](bootstrap-pilot.md#add-base-r), run `uv run --group website pytest benchmarks/chat_journey.py -k test_lab_compute` with host R installed. The test uses a temporary library, database and spool, and the public iris table. It leaves the page during computation, reopens the chat, checks both figures and species means, downloads a step, saves it in the library and submits a new question using that versioned CSV. `uv run pytest tests/test_lab_compute.py` exercises permission changes, lost replies, retry limits and integrity failures without contacting a container engine.

For a single regression, use `SOLVIO_TEST_REPLAY=1 uv run --group website pytest benchmarks/chat_journey.py -k test_single_project_models` with the R-enabled test image, host R and cached NumPy and SciPy. The browser tests use synthetic continuous and binary outcomes and the public R `airquality` table. The binary case dismisses the proposal, reloads the conversation and requests the checks again. Each case leaves the page while the coordinator advances, reopens the verified result, selects a point on the plot, saves an intermediate CSV and replays the ZIP.

For `airquality`, the temperature coefficient adjusted for wind and solar radiation matched a separate `lm(Ozone ~ Temp + Wind + Solar.R, data = airquality)` fit at 1.65209 on 111 complete observations. The same-row unadjusted estimate was 2.43911. This exercises calculation and row selection. The daily observations may be serially correlated and the check does not validate the independence assumption.

For the two-file checks and offline replay, use a current R-enabled image and cache NumPy and SciPy for uv first. Leave `SOLVIO_TEST_LIVE_COMPUTATION` unset for a repeatable planning response.

```sh
SOLVIO_TEST_REPLAY=1 uv run --group website pytest benchmarks/chat_journey.py -k 'test_lab_compute or test_cohort_planning'
```

The tests exercise these failure cases through project chat.

- Changing the first iris sepal length from 5.1 to 85.1 reverses two mean comparisons. The medians and trimmed means keep their original order. The report flags the reversals without removing the observation from the primary fit.
- Replacing volume with a simulated U-shaped response on two subsets of the R trees dataset produces opposite rank trends below and above the split. The report warns against summarizing the relationship with one slope.
- Altering a saved alternative estimate, follow-up decision or numeric input makes offline replay fail.

The two-file tests supply a fixed planner response by default. The generated analyses run in the container. These checks exercise computation and reporting on controlled data. They do not measure how well a live model chooses a method or establish replication across institutions.

### Check survival in project chat

Upload a public CSV or TSV to the shared project and ask “Verify Kaplan–Meier survival at 60 days by group in @project/followup.csv with R and Python.” Use the file reference shown in **Files**. The browser computes the initial result. Review the definitions and destination in chat before choosing **Approve and run in project**. The project retains the numeric inputs and the verified result even if you close the chat.

Use one row per participant with a unique ID, elapsed time from a common baseline in a column named Hours, Days, Weeks, Months or Years, and Event or Death coded 1 for an event and 0 for censoring. Both codes must occur. The time requested must use the same units. For separate curves use a Group column with up to four levels and ask for results by group. Omit the grouping request for an overall curve. Resolve missing values and duplicate participants first.

The job receives elapsed time, event indicator and a numeric group code. Participant IDs and group names stay out of the job. Python and base R compute risk sets, event counts, censor counts and survival probabilities at each distinct time. The coordinator independently checks each step and the summary. The median is the first time estimated survival reaches 50% or less. Events at tied times precede censoring. The remote check covers point estimates and counts. The initial browser intervals are outside its scope. Check the censoring assumptions and the common time origin. Competing risks, delayed entry, recurrent events and Cox models require a different analysis.

## Solvio remote workers

Use a dedicated lab with **public, non-sensitive files**. Solvio includes the scheduler, agent, container recipe and verification programs. One Linux node is enough. A second node can take another project job or the next step of an investigation. Each agent connects outward to Solvio. The server needs no SSH login or access to a remote container socket.

Researchers use [project chat](#in-project-chat). For example, ask “Verify survival at 60 days by group on the remote worker using @project2/followup.csv.” Review the data, endpoint and program in chat. **Approve and run in project** shares the calculation with the project. See [required columns](#check-survival-in-project-chat). The same workers handle group comparisons, curves and adjusted linear and logistic models. No worker name or device flag is needed.

### Build on each node

Use the same Solvio revision as the web service. Use a dedicated account with Bash, flock, gzip, coreutils, Python 3.9 or later, Go 1.22 or later and a working Linux Docker or Podman CLI. Anyone with access to the container engine may see job inputs. Keep that access restricted.

Build the images with [one script](#build-the-worker-images), then build the agent:

```sh
python3 deploy/build_images.py worker
install -d -m 700 "$HOME/.config/solvio" "$HOME/.local/bin"
(cd deploy/worker && CGO_ENABLED=0 go build -o "$HOME/.local/bin/solvio-agent" .)
```

The script prints the image ID and the R version for the worker policy. An ID belongs to one build, so expect a different one on each node. The R version has to be the same on all of them. The agent needs the preloaded image and its private enrollment file at runtime. It does not need a source checkout, database password or model credentials.

### Build the worker images

[`deploy/build_images.py`](../deploy/build_images.py) builds, checks and installs the images that a worker needs. There are two:

| Image | What it runs | Checks before it is installed |
| --- | --- | --- |
| `worker` | Built-in analyses verified in R and Python | A survival analysis with a known answer, sent through the worker driver |
| `code` | [Generated programs](#allow-generated-code-on-a-worker) and Solvio's tested methods | The containment check, then the method tests inside the image |

On the node, from a Solvio checkout:

```sh
python3 deploy/build_images.py worker code
```

To build on several nodes at once from another computer, name each one. Nothing has to be installed on them beyond the [worker requirements](#build-on-each-node), and no checkout.

```sh
uv run deploy/build_images.py worker code --host USER@NODE --host USER@OTHER
```

This connects with SSH keys, sends the tracked files under `deploy/` and `solvio/methods/` from your checkout, builds there and removes the copy. Uncommitted edits to tracked files are included, so check out the release you want first. Solvio itself never uses SSH.

- **Podman.** Add `--engine podman`.
- **Security updates.** Builds reuse cached layers. Add `--fresh` to download the operating system packages again. Python packages stay at the versions in the lockfiles.
- **Network.** Building downloads packages from Debian and PyPI, and the method tests download pytest into a temporary container. Programs that run in the finished images have no network.
- **If a check fails.** The script stops with an error and `:local` still points at the image you had. The failed one is tagged `:new` so you can look into it.
- **After it succeeds.** The new image becomes `:local` and the one it replaces becomes `:previous`. The image before that loses its tag, so a cleanup such as `docker image prune` can remove it.

**Point Solvio at the new images.** Workers run an image by its full ID, never by its tag. A rebuild therefore changes nothing until you update the settings, and the script prints the lines to use. It never edits them itself.

1. Add the new IDs to the worker policy on the Solvio server, under `images` for `worker` and `code_images` for `code`. If the policy also has `stream_images`, `model_images` or `trajectory_images`, add the new `worker` ID there too. Leave the old IDs in place.
2. Wait until the worker is idle, then update it:
   - **`code`.** Put that node's own ID under `code` in its private agent file and restart the agent.
   - **`worker`.** A worker is enrolled for one image, and Solvio refuses it if that ID changes. Stop the agent, revoke the old enrollment and [enroll the node again](#enroll-on-the-solvio-server) with the new ID and a new name. If it also runs generated code, include `--code-image`.
3. Once every worker has moved, remove the old IDs from the policy.

To go back to an earlier `code` image, use the ID of `:previous` in the same places.

Other images have their own steps. The local preview [builds the analysis image itself](bootstrap-pilot.md#managed-local-startup). See also the [Seaborn extension](analysis-environments.md), the [CompuFab image](#configure-a-dedicated-lab) and the [Nextflow and Slurm images](hpc-testing.md).

### Enroll on the Solvio server

1. [Enable the lab](#enable-a-lab) and set `SOLVIO_WORKER_CONFIG=/etc/solvio/workers.json` for the web service, management commands and coordinator. The policy covers one lab. Use a private file with permissions 0600. Replace each placeholder below. Include the SHA-256 of the exact public CSV or TSV bytes before upload. Use the R version reported by the image.
2. Use an HTTPS origin that reaches Solvio's `/api/worker` endpoint. Forward Authorization and the X-Solvio headers, allow binary requests and responses up to 2 MB and disable caching. Solvio must see a secure request in production. HTTP is restricted by the agent to loopback development.
3. Register each node separately. Use an alias suitable for project reports. The command writes a new private file and stores only a hash of the bearer token on the server.

```json
{
  "lab": "<lab UUID>",
  "public_sources": ["<64 hex digits>"],
  "images": ["sha256:<64 hex digits>"],
  "r_version": "4.2.2"
}
```

```sh
uv run manage.py compute_agent register --name worker-a \
  --server https://solvio.example.org --engine docker \
  --image 'sha256:<64 hex digits>' --output /private/path/worker-a.json
uv run manage.py compute_agent list
```

Transfer the file securely to `~/.config/solvio/agent.json` on that node. Remove the transfer copy. Keep the file private, with mode 0600. Never reuse an enrollment file or copy an installation identity between nodes. The first authenticated poll binds the credential to the installation in the state directory.

On the node, run the following command as the worker account. Use a private persistent state directory on the host with a simple path containing no spaces. The agent embeds the local driver.

```sh
"$HOME/.local/bin/solvio-agent" -config "$HOME/.config/solvio/agent.json" \
  -state "$HOME/.local/state/solvio-agent"
```

For a persistent systemd user service, stop the foreground agent, install [solvio-agent.service](../deploy/worker/solvio-agent.service) in `~/.config/systemd/user/`, then run `systemctl --user daemon-reload` and `systemctl --user enable --now solvio-agent`. Ensure the user manager stays active after logout and can reach the intended container engine. On the server, run a single `uv run manage.py lab_compute` coordinator alongside the web service. The development launcher starts this coordinator automatically for an enabled pool unless the runner is explicitly disabled.

### Allow generated code on a worker

This is off by default. It lets a worker run Python and R programs, from the command line or [from chat](#offer-it-in-chat). See the [design](generated-analysis.md) for how it works. Use public, non-sensitive data.

1. On the node, [build the second image](#build-the-worker-images). The script prints its full ID.

   ```sh
   python3 deploy/build_images.py code
   ```

2. The script also checks containment, and installs the image only if every check passes. It runs network, memory, disk, process, timer and file attacks through the real driver, along with ordinary Python and R programs. To see each result, or to check again after changing the container engine, run the check on its own. Every line should start with `ok`.

   ```sh
   python3 deploy/code/check_containment.py --image 'sha256:<64 hex digits>'
   ```

3. On the Solvio server, add `"code_images": ["sha256:<64 hex digits>"]` to the private worker policy. For the command line, input files must also be listed in `public_sources`.
4. Enroll the worker with `--code-image 'sha256:<64 hex digits>'`, or add this section to the private file of an enrolled worker and restart its agent. A worker without it refuses generated code, whatever the server sends. The server can shorten the time limit. It can’t change anything else here.

   ```json
   "code": {"image": "sha256:<64 hex digits>", "cpus": 4, "memoryMB": 8192, "seconds": 600}
   ```

5. Submit a program as a lab owner or editor. Read inputs from `in/` and write results to `out/`.

   ```sh
   uv run manage.py code_run submit --user analyst --program fit.py --input dose.csv
   uv run manage.py code_run show RUN_ID --output results
   uv run manage.py code_run cancel RUN_ID
   ```

**Updating the image.** [Rebuild it](#build-the-worker-images) when `deploy/code` changes, then update the settings with the new ID. The image takes about 3 GB. The current version adds UMAP, limma, edgeR, DESeq2, sva and human gene annotation. A worker with an older image runs everything else. It uses t-SNE in place of UMAP, compares sequencing counts on a log scale, can’t test Gene Ontology sets, and says so. Update every worker, because a question goes to whichever one is free.

#### Offer it in chat

Once a worker can run generated code, the option appears in chat for everyone who is signed in. There is nothing more to turn on. It covers personal workspaces and every lab, where owners and editors can ask using a model the lab has approved. Readers and guests never have access. If no worker has connected for a day, the option disappears until one does.

- **Personal switch.** Anyone can turn it off or on for themselves under **Tools → Write and run code**. The choice follows their account.
- **Worker status.** Everyone who is offered generated code sees the names of its workers and [whether each is connected](chat-analysis.md#see-which-workers-are-connected). Choose names at enrollment that are fine to show. A worker that hasn’t connected for a day leaves the list.
- **Limiting it.** To offer it only in some workspaces, list them in the private worker policy. Solvio rereads the file, so no restart is needed. An empty list turns it off for everyone.

  ```json
  "code_workspaces": ["users", "lab:<lab ID>"]
  ```

  `users` covers every signed-in person’s own workspace, `user:<name>` covers one person and `lab:<lab ID>` covers one lab.
- **Approval.** Researchers approve each question and confirm that the data is public. That approval replaces the `public_sources` list, so limit the option to workspaces whose members can make that judgment.
- **What leaves the browser.** The files go to Solvio and the worker. The configured model receives the question, column names and types, and whatever the program prints, reports or [draws](generated-analysis.md#figures).
- **Limits.** A question can use five files, up to 50 MB in total (10 MB after compression), and four runs of ten minutes. Checking an answer adds up to four more runs. Each person can have three questions in progress at once, across all their chats. When one finishes they can ask another, with no limit on the total. A question that finds no free worker within 30 minutes stops.
- **Research tasks and saved methods.** The same switch and worker cover [research in several steps](chat-analysis.md#research-a-question-in-several-steps) and [saved methods](chat-analysis.md#save-a-method-and-use-it-again). A task runs up to eight steps, one after another, and counts as one question in progress. The limits above apply to each step. Unless the researcher clears **Search PubMed when it helps**, PubMed also receives search terms that the model writes.
- **Capacity.** An agent runs one program at a time. On a larger server, enroll several agents, each with its own folder and private file, so that checks don’t queue behind each other.
- **Worker images.** Built-in analyses and generated code use separate images. A worker that serves both needs both, and Solvio rejects a policy that lists one image for both.

#### Limits and recovery

**Limits.** Each program gets its own container with no network, a read-only root and an unprivileged user. A run accepts up to 20 inputs of 50 MB in total (10 MB after compression) and returns up to 20 files and 12 MB from the top level of `out/`. Links, folders and unusual names are listed and left behind. The last 20,000 characters of output and errors are kept.

**Stopping.** The container stops the program at its limit. The agent also removes any container that runs a minute past it, including after an agent restart. If a worker loses a run, Solvio reports it and never starts the program again.

**Stronger isolation.** [gVisor](generated-analysis.md#gvisor-strongly-recommended) is strongly recommended and not required. After installing it, add `"runtime": "runsc"` to the `code` section and repeat step 2 with `--runtime runsc`. If the named runtime is missing, the job stops.

**Upgrading.** Deploy the new agent before enabling generated code. This release also fixes a fault in Podman workers, where checking or stopping a running job waited for its container to end.

### Scheduling, recovery and limits

**Upgrading existing services.** Drain assigned jobs, back up the database and keep the same `SOLVIO_SECRET_KEY` for the web service and coordinator across restarts. Run `uv run manage.py migrate`, restart both services and update the local runner if enabled. For remote runs, rebuild the worker image, update the approved image IDs and deploy the matching Go agent and driver. An older agent cannot take a step above 50,000 included rows or 1.8 MB of numeric input.

- Each agent handles one step at a time. Solvio selects a recently connected, eligible worker by least recent assignment. It can release a reservation if no offer has been issued. Once offered, a step stays tied to its worker and job ID. A lost response can repeat delivery. The driver checks the existing container or cached result before launching. Keep the state directory intact across restarts.
- **Pause pipeline** holds further work. **Cancel computation** requests a stop and waits for the worker’s acknowledgement. A completed step can win that race. A disconnection alone cannot confirm cancellation. Resume or cancel paused runs to release their slots. To retire a worker, finish or cancel assigned work first and run `uv run manage.py compute_agent revoke --name worker-a`. Immediate revocation prevents further polling and may leave an accepted job running locally with an unknown outcome. Inspect the node before resubmitting. Drain jobs before changing the approved images or policy.
- Jobs receive compressed numeric projections, a job identifier and program settings. They exclude chat messages, filenames, participant IDs from survival inputs and column labels. Numeric observations can still be identifying. Keep the host and state volume private. Clean up abandoned job directories and stopped containers after confirming they have no outstanding work.
- Survival input allows up to 16 MiB, 50,000 rows, one million cells, 10,000 group/time combinations and 1.8 MB of serialized numeric observations. Single-file group and curve checks use the same file, row, cell and numeric size limits. Two-file adjusted comparisons retain their 10,000-row limit per file. See [single-file adjusted investigations](#investigate-one-adjusted-model) for the larger storage limits. Remote requests must fit in 14 MB for adjusted models or 2 MB for other jobs before compression.
- Updated agents receive larger compressed requests in 256 KiB chunks. The coordinator keeps a temporary snapshot for the assignment and checks authorization on every request. The agent syncs each chunk to a private `input.partial` in its state directory. On reconnect, the coordinator verifies the job ID, byte count and digest of the saved prefix. A mismatch restarts delivery at byte zero. The agent checks the compressed file and the driver checks the expanded request before submission. The chat shows transfer progress. This covers the coordinator-to-agent transfer only. An interrupted library upload or storage read must restart.
- Keep the state directory and installed identity together. Partial inputs and cached results can contain sensitive measurements. After completion or cancellation the coordinator clears the snapshot when it collects the worker status. A permanently disconnected or revoked worker may retain data. Inspect that host before reuse.
- The approved container uses one CPU, 768 MiB memory, 128 MiB temporary storage, a read-only root filesystem and no network. The analysis program sets a 120-second alarm. **Verified compute** reports elapsed time inside the calculation, CPU seconds, peak memory per process and compressed input size for successful steps. These figures exclude queueing, container startup and failed attempts. They are unsuitable for billing.
- GPU use is optional. Set `"gpu_min_rows": 12000` in the server policy and add `--gpu 0` at enrollment for an available NVIDIA device. The host needs `nvidia-smi` and container device access. Only the tied event and censor counts in a qualifying Kaplan–Meier calculation use CUDA. If no eligible agent advertises a free device, Solvio can use CPU. Device availability is checked again before launch. R and the coordinator verify the curve independently. GPU initialization can take longer than the computation.

### Validation scope

The browser tests used two temporary Linux agents with Docker on arm64 and amd64. They exercised shared project files, adjusted linear and logistic models, a public 228-row survival dataset and a constructed 50,000-row stress case. Both GPU paths matched R’s `survival::survfit` at all 202 group/time points of the stress case. The tests also covered a lost offer, cancellation, chat reload, HTML export and offline replay. The server ran locally behind temporary loopback tunnels. Production TLS deployment, long-term service operation, Podman on remote nodes and institutional scheduling still need field testing.

A synthetic continuous-outcome investigation completed nine Python and R steps in Chromium on 200,000 rows with local Podman (181,818 complete observations). A separate 125,000-row run used two physical Docker hosts (113,636 complete observations). One agent stopped after saving the first 256 KiB of input and another stopped after job delivery. Both restarted with their existing state. The tests checked the returned estimates, one attempt per step, chat reload and offline replay. Local Podman also completed a 12,050-row logistic investigation. These are execution and recovery checks on synthetic data. They do not establish performance on other study designs or production networks.

Earlier single-file adjusted investigations ran through Chromium, local Podman and two physical Linux hosts with native Docker images. Tests used 12,050 synthetic rows for each of a continuous and a binary outcome, with 10,954 complete observations. After an agent accepted a step, the test stopped its process and restarted it with the same state directory. Each investigation completed eight steps using both hosts. The test checked for a disconnect, unique job IDs, a single attempt per step, no browser fetch of the original file, chat reload and offline replay. The 50,000-row linear test also passed on local Podman and across both physical agents after an agent restart. The primary fit used 45,454 complete records. Seven steps passed, including separate curvature and interaction checks. Their combined design exceeded 1.8 MB and was explicitly excluded. The ZIP export verifies the complete run once and includes the inputs only on request. Local files and a simulated S3 store passed checks for changed bytes, project isolation and the row boundary. A live S3 service, permanent node loss and lost worker volumes remain untested.

## CompuFab pilot

A dedicated lab can delegate group comparisons, linear versus quadratic fits, [adjusted linear or logistic regression](#verify-adjusted-models-in-r) across two cohorts, and Kaplan–Meier survival curves to a trusted CompuFab pool. Researchers use the [same project conversation](#in-project-chat). Before approval they see the server, project, resource request and disclosure about numeric inputs. The project run shows the external ID. The illustrated report includes the IDs of verified steps under **Reproduction details**.

**Public data only.** The pool receives the values in the job environment. Administrators, the execution host and anyone with access to the job specification may see them, including after Solvio deletes a run. The pool has its own retention policy. The pilot image runs as a non-root user, but the pool can provide network access and a writable filesystem. Keep private data on an appropriately governed service.

### Configure a dedicated lab

1. [Enable a lab](#enable-a-lab). Use a separate test lab with a dedicated CompuFab member assigned to exactly one project. Use a trusted HTTPS server with a certificate valid for its hostname. Save the public CA certificate separately from any signing key. Preload the same immutable pilot image on every eligible node. A single rootless Podman node is enough.
2. Build from the Solvio repository root on the worker image platform. Use a rootless connection for all commands. Capture the image ID and R version from the last two commands. Rebuild both images when migrating from the original pilot. Drain pending work first, since the updated request format changes the approval fingerprint. Use a separate configuration per architecture. Each deployment pins one image ID, so only agents that allow that exact image are eligible.

```sh
podman build --build-arg WITH_R=1 -t localhost/solvio-analysis:pilot-base deploy/analysis
podman build --network=none --pull=never --build-arg BASE=localhost/solvio-analysis:pilot-base \
  -t localhost/solvio-compufab:pilot -f deploy/compufab/Containerfile deploy
podman image inspect localhost/solvio-compufab:pilot --format '{{.Id}}'
podman run --rm --network=none --entrypoint Rscript localhost/solvio-compufab:pilot \
  --vanilla -e 'cat(as.character(getRversion()))'
```

3. Create a private JSON file outside the checkout with mode `0600`. Replace every placeholder. Use the SHA-256 of the original public CSV or TSV bytes, including the header and line endings. Verify the dataset is public before adding it. A hash alone cannot establish that.

```json
{
  "lab": "<Solvio lab UUID>",
  "public_sources": ["<64 lowercase hex digits>"],
  "server": "https://pool.example.org:8443",
  "project": "public-checks",
  "user": "solvio-checks",
  "token": "<dedicated member API token>",
  "ca": "/etc/solvio/pool-ca.crt",
  "image": "sha256:<64 lowercase hex digits>",
  "r_version": "4.2.2"
}
```

4. Set `SOLVIO_COMPUFAB_CONFIG` to the file's absolute path in the web and `uv run manage.py lab_compute` services. Restart both. For a managed preview with both environment settings, `uv run -m solvio.local` starts the coordinator without needing local Podman. Leave `SOLVIO_LOCAL_RUNNER` unset for a pool-only preview. An explicit `--no-runner` also suppresses managed coordinator startup. A private numerical runner is optional for this lab's delegated checks. Other labs still use the default backend. Personal analyses and whole-file library jobs keep their existing execution paths.

Each job uses a fixed entry point that reconstructs and checks the approved program hash. The request contains numeric rows, coded categories, method settings and job metadata. Missing adjustment values can be null. Solvio omits column names, file names, chat text, browser regression estimates and credentials. Use CSV or TSV files up to 1 MiB, 10,000 rows and 100,000 data cells each. Each step needs at least six rows and may have stricter requirements. The saved numeric projection is limited to 240,000 bytes. Solvio splits the encoded request, including metadata, into environment values of up to 48,000 bytes each with a 256,000-byte total limit. Wide rows and long decimals reduce capacity. It requests one CPU, 512 MiB memory, 128 MiB disk and two minutes per step. A changed pool, project, CA, image or public file list blocks existing runs until the reviewed settings are restored.

A lost acknowledgement can be retried with the same idempotency key for five minutes. Keep pool records available throughout that window. After acknowledgement Solvio polls the saved run ID. Missing jobs stop for review. The pool waits on node loss. Pausing the pipeline prevents new steps and leaves accepted work on the pool. A successful exit still requires matching ownership, specification, attempt, request hash and R version, followed by the standard numerical checks. Treat the pool as trusted infrastructure. These checks cannot attest to a worker's integrity.

### Reproduce the pilot

With a disposable pool, a built frontend, Chromium, R with MASS and survival, and the replay dependencies installed, set `SOLVIO_TEST_COMPUFAB_CONFIG` to the private configuration path. The test substitutes a temporary lab UUID and the exact hash of each public fixture in a private test copy. It creates real pool jobs.

```sh
SOLVIO_CLOUD_ONLY=1 SOLVIO_TEST_R_CHECK=1 SOLVIO_TEST_REPLAY=1 \
  uv run --group website pytest benchmarks/chat_journey.py -k 'test_pool_survival or (test_cohort_planning and (binary or adjusted)) or (test_lab_compute and (True or False))' -rP
```

The single-host pilot used the public R iris table and a second copy with one deliberately altered measurement. The chat test approved each plan, navigated away, discarded the first submission reply and recovered the same job ID. Four steps completed for the original table and seven for the altered table. The latter triggered additional rank and predictor-range checks. Both reports included figures and replayed from the downloaded ZIP.
The extended pilot ran the following checks through Chromium on two physical Linux agents in one temporary pool. One used arm64 and the other amd64. Both used native Docker images and one CPU per job. The tests fixed the regression planner’s response so the same requests ran on each worker. They exercised real submission, retrieval, verification, illustrated reports and ZIP replay.

| Input | Check |
|---|---|
| R airquality, alternating rows | Ozone versus temperature adjusted for sunlight. The two subsets exercise computation on separate files from one study. |
| MASS Pima training and test tables | Logistic regression of diabetes on BMI adjusted for age, with every eleventh age masked for testing. |
| survival lung, 228 records | Two curves compared with R survfit at all 206 group and time combinations. |
| Synthetic follow-up, 10,000 records | Multi-part request, fractional times, ties, and 202 group and time combinations compared with survfit. |

A different native image ID was selected for each test pass. Cross-architecture failover, multi-host failure recovery, cancellation, access revocation at the pool and institutional Slurm submission remain unverified.
