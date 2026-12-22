# Can a researcher finish the task from chat?

Start in a fresh browser session with default settings. Give the tester the research goal and a public file if needed. Leave the choice of words, file attachment order and follow-up to the tester. Avoid hints about menus, modes, slash commands, column names or databases. Use a new topic or dataset each round.

Record the original question and first outcome before debugging. Mark the task **completed**, **partial**, **blocked** or **incorrect**. Count repeated requests, unnecessary approvals and help needed. Record any recovery separately. Check the actual result against the source or an independent calculation. For reports and figures, inspect the downloaded artifact and reopen the chat. A convincing explanation of how to do the work does not complete an execution request.

## Developer browser check

These observations come from a developer testing the chat with public inputs and live services. Independent first-time users still need to try their own tasks. Registry counts and search results can change.

| Task | First outcome | What was checked |
| --- | --- | --- |
| Chart three years of NIH funding for Brown University | Completed | NIH RePORTER search on Send, fiscal years, separate project counts and dollar figures. The display was checked. Totals were not independently re-audited. |
| Compare tooth length between supplements in R’s `datasets::ToothGrowth`, then adjust for dose | Partial | The first comparison required extra planning. The follow-up asked for the file again. After repair, the question and attachment led to a Welch comparison and HTML report. The saved result supported an adjusted revision with the same input. Both figures survived reload. |
| List breast cancer trials open at Massachusetts General Hospital with registry links | Incorrect scope | The first answer sampled five studies without checking site status. After repair, the registry inventory checked the named location and flagged differences in overall status. This checks registry reporting only. |
| Find official NIH grant application deadline pages | Completed | The web search led to the [NIH Standard Due Dates page](https://grants.nih.gov/grants-process/submit/submission-policies/standard-due-dates). The answer identified the limits of snippets for verifying current dates. |

## Follow-up conversations

These checks used the default composer in an isolated guest session with Haiku 5.5 and live public services. Each row started in a new chat.

| Task | First outcome | Retest or continuation |
| --- | --- | --- |
| Ask for the next R01 application date, then “And for a resubmission?” | Incorrect source. Both questions went to PubMed. | Partial. Both went to web search and the second query retained the grant type. The retrieved snippets did not verify the next date. A table reused the last set of snippets. |
| Find public gene expression datasets for psoriatic skin with healthy controls | Incorrect source. Six articles supplied no accessions. | GEO returned three series descriptions. Asking which of them included healthy controls produced a cited table using the same records. Check the series and sample metadata before selecting a dataset. |
| Locate HBB in the human genome, including the assembly | Partial. Ensembl was selected but the excerpt omitted coordinates. | The revised answer matched the original record for the gene ID, assembly, chromosome, start, end and strand. |
| Ask for the reviewed human protein accession and function of transthyretin without naming the source | Completed. Solvio selected UniProt. | A one-row table reused the records. Asking about papers on “this protein” in the past year switched to PubMed and produced cited titles. The check covered routing and continuity. It did not grade every claim. |

## Direct calculations in the conversation

These Chromium checks use the normal chat endpoint and local browser calculations. They block outbound requests. They exercise the interface and numeric results, without testing model reasoning or measuring researcher satisfaction.

- **Question first, attachment first and a draft with a file.** In a narrow viewport, compare CRP by arm. An incomplete question must leave the file in the composer and create no chat post. For a clear question, verify a single saved result with the original question, group chart and Welch settings. Reload and check that the question is visible in the transcript.
- **Change a model.** Compare tooth length by supplement, then ask for dose adjustment. Check that the original file fingerprint is reused and the automatically saved coefficient and interval match R.
- **Independent institutions.** Compare longitudinal math scores by year and sex. Supply training and held-out tables, then verify site estimates against R. Repeat with reduced measurement precision and missing final visits. Reopen the result, check its fingerprints and ask why the correction increased error at one site.

## One file and four questions

The first attempt used all 189 rows of the public R table `MASS::birthwt`, with the original column names. The first figure worked. The next request treated “age and lwt” as one nonexistent column. The Chromium retest uses the same chat and checks the following sequence.

| Request | Expected result |
| --- | --- |
| Is birth weight (bwt) different for smokers and non-smokers (smoke)? Show me the mean difference with a confidence interval and a figure. | Welch difference for 1 minus 0 of −283.777, 95% CI −488.979 to −78.5749. |
| Can you adjust for age and lwt and show me the adjusted difference? | Coefficient plot. The primary estimate and both limits match `lm(bwt ~ smoke + age + lwt)`, about −269.26 (−477.99 to −60.53). |
| Use low as the outcome instead and give me adjusted odds ratios. | 59 events. The odds ratio and Wald limits match `glm(low ~ smoke + age + lwt, family = binomial)` and exponentiated `confint.default`, about 1.956 (1.033 to 3.704). |
| Using the same data, is age associated with lwt? Plot the association. | Fresh scatter plot. Pearson 0.18007 and Spearman 0.18606 agree with R. No regression terms carry over. |

The test also checks that a missing column stops the fit, the request remains editable, previews generate no chat posts, the revised figures export to SVG and HTML, and all four figures reopen. After reload a file with a changed value fails the fingerprint check. The unchanged input opens a fresh method review. These checks assess calculation and routing on a known dataset. They do not validate a scientific choice of adjustment set.

## Choosing where to run a calculation

These are automated Chromium checks starting in a fresh session. No researcher usability study or external model call was involved.

| Starting point | Observation |
| --- | --- |
| Attach all 189 rows of `MASS::birthwt`, then ask “Estimate the median bwt with a 95% bootstrap CI in the background.” | Solvio selected the installed rootless Podman runner. Review sent no rows. After approval only the birth weights went to the runner. The median was 2,977 g, matching R. The Pyodide replay returned the same unrounded output. The saved interval figure appeared after a reload. |
| Attach a table, then ask for a summary, a comparison by arm and a scatter plot. | All three steps ran in the browser after review. The plot appeared without sending a planning request. |
| Ask for a bootstrap interval and histogram without a configured runner. | Solvio offered the interval plot in browser Python and explained which plot would be missing. Selecting that alternative kept the requested statistic and column. |
| Start a project and ask “Track walk distance on days 0, 14, 28 (±2 days). Compare day 28 with baseline.” | Solvio mapped the visit table locally. Two of three synthetic participants had complete pairs. The project saved the visit grid. With Nextflow disabled, Pyodide returned the expected 15 m mean change in a temporary preview. |

The [container test instructions](../docs/bootstrap-pilot.md#test-the-complete-chat-workflow) cover setup and replay. R independently checks the median. Replaying the same Python template checks reproducibility across runtimes, leaving independent validation of interval coverage for separate work.

## Generated Python in a fresh chat

The automated `test_generated_regression_chat` asks for a sensitivity plot before attaching the public R `airquality` data with `Solar.R` renamed to `solar_r`. The runner received four numeric columns for 111 of 153 rows. The other 42 rows had missing measurements. The reference was `lm(log(Ozone) ~ Temp + Wind + solar_r, data = d)`. The temperature slope was approximately 0.04917 with a 95% interval of 0.03710 to 0.06124, in natural log units per degree Fahrenheit.

Chromium dropped the first status request. Solvio polled the original job, submitted the projection once, verified the estimates and saved one figure. The test reopens it and checks the SVG and HTML exports. The five plotted intervals include two leave-one-covariate-out fits. R checks the main estimate and conventional interval. The independent browser calculation checks all five. This is a numerical test. Daily observations can be serially correlated, so the exercise does not validate the independence assumption or support a causal interpretation.

## Exploratory analysis checks

The automated Chromium test `test_execution_explore_in_chat` starts with a question, then attaches one public table per session. The checks ran with rootless Podman. Each reopens the figure, selects another point and downloads the SVG, HTML report and Python record.

| Public R data | Independent check |
| --- | --- |
| `airquality` | Ozone had 116 observed values, 37 missing and two outside the 1.5 IQR fences. Compare distinct counts and all five distribution summaries with R. |
| `iris` | Three species yielded three pairwise comparisons. The setosa minus versicolor mean sepal length difference was −0.93, with an individual 95% interval of −1.106 to −0.754. Compare the difference, confidence bounds and raw p-value with `t.test`. The interface applies Holm correction over the three pairs. |
| `cars` | Compare the leave-one-out RMSE with R using residuals divided by one minus leverage. The straight line yielded 15.697 and the quadratic 15.589, a reduction of 0.69%. The example tests a small improvement that should be interpreted cautiously. |

The first curve request failed to open the file prompt when the question ended in a question mark followed by “Show diagnostic plots.” That exact wording is now tested. The checks establish behavior for these examples. They do not measure unaided researcher success on new datasets.

## Investigating a table in chat

The Chromium test `test_exploratory_investigation_in_chat` uses the main composer and two public tables from R’s datasets package. It checks both fits against separately written base R calculations, runs the exported script, checks that the illustrated report contains the three plots and verifies replay after a reload. No external search or model access is required.

| Starting point | What the test checks |
| --- | --- |
| Ask first, then attach `PlantGrowth` | The word “Investigate” previously triggered a literature search. The table now stays local. All 30 observations enter the group comparison. Two observations cross within-group fences. Check the control minus treatment 1 difference, confidence limits and raw p-value against Welch tests before and after omission. The difference moves from 0.371 to 0.69325. |
| Attach `airquality` first | Of 153 rows, 116 have both Ozone and Temp. Two cross the complete-pair fences. Check both models’ leave-one-out errors before and after omission against `lm`. Ask to replace Temp with Wind, verify the original and preview the revision without reattaching the table. |

Daily measurements may be serially correlated. These checks test computation and routing. They do not establish independent sampling or estimate how often new users will succeed.

## Comparing adjusted models

The Chromium test `test_multivariable_investigation` checks public data through the composer, HTML report, saved result and reload. It compares estimates, 95% intervals and differences in AIC with separate R fits, then executes the downloaded R script. Both paths require one design review and keep the preview local until the researcher saves it.

- **Question first.** Ask whether smoking predicts `low` and check for confounding. With four columns from `MASS::birthwt`, Solvio suggests age and baseline weight, compares logistic models on 189 rows and checks deletion of the most influential row.
- **File first.** Use Ozone, Temp, Wind and Solar.R (renamed solar) from `datasets::airquality`. Ask for a comparison adjusting for Wind and solar. The complete models have 111 rows. The wider unadjusted calculation has 116. Compare all estimates to `lm` and check the deletion refit.

These are computational comparisons. They cannot validate causal roles, independence of observations or first-time usability with unaided researchers.

## Checking interactions and curvature

`test_pattern_investigation` runs two Chromium journeys with public R tables. It checks the added coefficients, conditional estimates, raw and Holm-adjusted p-values and the deletion refits against independent models using uncentered products. It compares joint estimates and Holm-adjusted p-values against uncentered R fits, downloads the conditional effects SVG and HTML report, executes the exported R script and verifies replay after reload. The script must reproduce the pooled held-out errors for the additive, joint and three reduced models. The sparse subgroup test checks that inadequate support leaves the primary fit available and withholds the joint comparison.

- With `MASS::birthwt`, ask whether weight predicts low adjusting for age and smoking, including interactions, nonlinear effects and subgroup differences. This tests a mobile layout and binary outcome on 189 observations.
- With `datasets::airquality`, regress Ozone on Temp adjusting for Wind and summer (June through August), save the fit, then ask chat to test the patterns together and compare predictive performance on held-out observations. This checks a revised linear analysis on 116 complete rows. Daily observations can be serially correlated. This exercise tests arithmetic and workflow only.

## Checking two cohorts

`test_external_cohort` uses disjoint partitions of two public R tables. Every third row goes to a second file with the columns reversed. The continuous question starts with both files in the requested design. The binary question starts with a saved model and a follow-up in chat. Chromium compares scores and mean predictions against separate R fits, executes the downloaded script, checks both SVG exports and verifies both files on replay. Using the training file again must fail. These partitions test software behavior and cannot establish transportability.

For a population shift check, run the following in R. Use only the three measurement columns for the fit.

```r
d <- with(MASS::crabs, data.frame(width=CW, length=CL, sex, sp))
a <- subset(d, sp=="B")[1:3]
b <- subset(d, sp=="O")[1:3]
write.csv(a, "training.csv", row.names=FALSE)
write.csv(b, "validation.csv", row.names=FALSE)
for (form in list(width ~ length + sex, width ~ length * sex + I(length^2))) {
  e <- predict(lm(form, a), b) - b$width
  print(c(RMSE=sqrt(mean(e^2)), offset=mean(e), share=mean(e)^2/mean(e^2)))
}
```

Ask “Regress width on length in my dataset adjusting for sex. Check interactions and curvature. Validate on another cohort.” Use B for training and O for validation, 100 observations each. The additive and joint models give external RMSE of 1.408 and 1.437 respectively. The joint model overpredicts by 1.319 on average. The two groups come from the same public dataset. This is a numerical check across populations, with no claim of independent replication across studies.

## Testing recalibration

`test_transport_chat` exercises two routes. For a continuous outcome it starts from the composer and three populations in R’s iris dataset. For a binary outcome it starts from a saved two-cohort validation on disjoint partitions of `MASS::birthwt`. The checks compare the third-cohort predictions with separately fitted R models, run the downloaded script, verify the chart and report after reload and reject a substituted test file. The browser tests use public observations for numerical checks. They cannot establish performance across independent research studies.

To repeat the continuous case, create the files in R.

```r
d <- with(iris, data.frame(width=Petal.Width, length=Petal.Length,
                           depth=Sepal.Width, size=Sepal.Length))
write.csv(d[1:50,], "training.csv", row.names=FALSE)
write.csv(d[51:100,], "calibration.csv", row.names=FALSE)
write.csv(d[101:150,], "test.csv", row.names=FALSE)
```

Ask “Regress width on length in my dataset adjusting for depth and size. Recalibrate in a second cohort and test on a third cohort.” These are three species with 50 observations each. The original model’s third-cohort RMSE is 1.058. An adjusted slope helped in three of five calibration folds, so Solvio selected an intercept shift of +0.578. Third-cohort RMSE fell to 0.517, still above the five-fold training reference of 0.102. Every test row lies outside at least one training range. Use this as an extrapolation check.

`frontend/tests/transport.test.mjs` also reverses the outcome shift in a simulated third cohort. The correction and mean prediction must remain identical while the assessment changes from benefit to harm. Additional checks cover inconclusive gains, insufficient support, overlap, fingerprint mismatch and a modified saved result.

## Testing site comparisons

`test_site_chat` uses two public datasets shipped with R and MASS. For the continuous case, use the iris training table from the recalibration check above. Combine the other rows with the original species label as the grouping column.

```r
b <- d[51:150,]
b$site <- iris$Species[51:150]
write.table(b[rev(names(b))], "sites.tsv", sep="\t", row.names=FALSE)
```

Ask “Regress width on length in my dataset adjusting for depth and size. Compare model performance across sites.” RMSE is 0.5931 and 1.0578 across the two groups. Every validation row is outside at least one training predictor range. Both scores improve on the corresponding constant predictions. The second group has higher error by 0.7671 in squared units, with a three-standard-error margin of 0.2351.

The binary check reopens the saved external validation of `MASS::birthwt`. Row numbers modulo four assign residues 0 and 1 to training and the remaining residues to separate validation groups. Ask “How well does this model generalize across hospitals?” The pooled Brier score of 0.2169 is worse than the constant baseline of 0.2134. The second group's observed excess error of 0.03895 is smaller than the three-standard-error margin of 0.13254.

These are species and artificial partitions, respectively. Neither test establishes performance across hospitals. Both check direct R fits, local label handling, reload, chart export, report export, execution of the downloaded R script and browser replay. The browser tests use no live model for calculation.

### Live interpretation checks

Use the public attachments from the two site tests only. Ask where the model performs worse, whether it beats the constant overall and at each site, and what can be concluded about transfer. Check the answer against the R results above. Require correct site and pooled comparisons, a distinction between observed differences and uncertain gaps, and no inference to untested sites. The site-specific constant score must come from the corresponding rows.

A development check used the direct Anthropic provider with response model IDs `claude-haiku-5-5` and `claude-sonnet-5-5`. Each received two aggregate summaries and then the two chat attachments through Solvio’s synthesis path. Both identified the higher-error group and the direction of the pooled comparisons. Haiku inferred a site-specific improvement from a pooled baseline in the initial summary. With baseline scores added, it misread a three-standard-error margin as one standard error and mistook a site count for the pooled count. The saved text now separates the baseline comparisons, gives explicit gap bounds and reports the total outside training ranges.

Two additional Haiku follow-ups explicitly requested Site 2 bounds and total rows outside training ranges. Both recovered the reported values (100/100 and 1/94 outside, respectively). The binary answer called the comparison a flag even though its bounds included zero and the software did not flag excess error. Both answers exceeded the requested 120 words. These are diagnostic examples using two datasets and evolving prompts. They do not measure comparative accuracy or establish readiness for institutional use.

## Independent institution checks

These development checks use source institutions to separate the model fit, correction and test. Neither dataset supplies usable cross-site participant identifiers. Separation by institution is verified in the input tables. Participant independence and comparable measurements across institutions are assumptions. The checks exercise software and numerical agreement only. They do not establish clinical utility.

**Binary outcome.** The [UCI Heart Disease archive](https://archive.ics.uci.edu/dataset/45/heart+disease) contains databases collected in four settings. Use the processed files. Fit logistic regression in Cleveland with recorded disease status (values 1–4 versus 0) as the outcome, maximum heart rate as the primary predictor and age and sex as adjustments. Use Hungary for calibration and reserve Switzerland and VA Long Beach as test sites 1 and 2. Complete rows were 303/303 in training, 293/294 in calibration and 269/323 in testing. Site 2 lacked the heart-rate measurement for 53 of 200 rows. Differences in missingness and patient selection limit comparisons.

**Continuous outcome.** In the [NCCTG lung data from R survival](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/lung.html), estimate patient-rated Karnofsky score from the clinician rating, age and sex with a linear regression. Treat the bounded ratings as numerical for this check. Drop the single row with unknown institution. Use institution codes 2–11 for training, codes above 12 for calibration and codes 1 and 12 for testing, in that order. Complete rows were 80/81, 84/87 and 59/59 respectively with survival 3.8.6. This checks agreement in a score prediction task. It does not model survival.

| Dataset and test group | Complete rows | Original | Recalibrated | Reduction in mean squared error |
| --- | ---: | ---: | ---: | ---: |
| Heart · Switzerland | 122 | 0.13416 | 0.22713 | −0.09297 |
| Heart · VA Long Beach | 147 | 0.17606 | 0.21167 | −0.03562 |
| Heart · pooled Brier score | 269 | 0.15706 | 0.21868 | −0.06163 |
| Lung · institution 1 | 36 | 10.66169 | 10.77912 | −2.51792 |
| Lung · institution 12 | 23 | 12.31005 | 12.31254 | −0.06136 |
| Lung · pooled RMSE | 59 | 11.33282 | 11.40145 | −1.56028 |

Both calibrations selected an intercept adjustment. The heart model overpredicted in calibration and underpredicted on the test data. The correction shifted predictions further down. Pooled error increased, with an approximate paired 95% interval for the reduction of −0.07681 to −0.04644. Both sites also crossed the exploratory threshold for worsening. The lung study interval was −7.049 to 3.928 squared points, so the change is uncertain. The original predictions beat the corresponding constant training means in both studies. These results describe the chosen splits and models.

### Chat interpretation check

In separate live checks, Claude Haiku 5.5 and Sonnet 5.5 received only the aggregate summaries through Solvio. Both distinguished the increase in pooled heart error from uncertainty in the lung results. Initial lung answers exposed two problems. The highest final error could be confused with the largest increase, and rounding could hide a small change. After labeling both rankings and retaining extra digits for close scores, a targeted follow-up asked both models to distinguish the sites. Both identified Site 2 as having the highest final RMSE, Site 1 as having the largest observed increase and the change at Site 2 as 12.31005 to 12.31254. Neither claimed clear worsening at either lung site. Responses exceeded the requested 120 words. These spot checks used a more specific follow-up and cannot measure general accuracy.

### Repeat the institution checks

Download the [public UCI archive](https://archive.ics.uci.edu/static/public/45/heart+disease.zip) to an ignored location. The test checks its SHA-256. Use R with survival, Playwright Chromium and a disposable test database.

```sh
mkdir -p output/validation/institutions
curl --fail --location 'https://archive.ics.uci.edu/static/public/45/heart+disease.zip' -o output/validation/institutions/heart.zip
export SOLVIO_TEST_HEART_ARCHIVE="$PWD/output/validation/institutions/heart.zip"
Rscript --vanilla benchmarks/institution_reference.R "$SOLVIO_TEST_HEART_ARCHIVE" output/validation/institutions
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k test_institution_chat
```

The [independent R script](institution_reference.R) uses base R model formulas and the same deterministic fold assignment as the browser. It generates three input tables and reference scores for each study. The heart check starts from a new chat. The lung check starts from a saved external validation and asks to recalibrate across new sites. Both compare the pooled and site results with R, inspect the aggregate attachment, reload, run the exported script, check mobile layout and replay in the browser. These tests make no live model requests.

## Generalization checks

The two institution splits above are regression checks on previously inspected examples. A separate time split of the [free light chain assay sample](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/flchain.html) tests a new question. Predict measured serum kappa from creatinine, age and sex. Use the original measurement scale. Keep the earliest collection years 1995–96 for fitting, 1997 for choosing the alternative and 1998–2003 for testing. These dates were selected after inspecting year counts and creatinine availability, before inspecting prediction errors. The tables come from one observational study. This checks prediction across collection periods and cannot establish performance at a different institution.

| Test set | Complete rows | Original | Recalibrated | Selected alternative | Alternative score |
| --- | ---: | ---: | ---: | --- | ---: |
| Heart · Brier | 269 | 0.15706 | 0.21868 | Add squared pulse | 0.15415 |
| Lung · RMSE | 59 | 11.33282 | 11.40145 | Add squared clinician rating | 11.31684 |
| Later samples · RMSE | 1,279 | 0.91434 | 0.90403 | Add creatinine × age | 0.91659 |

Each alternative is fitted on the same complete training observations as its original. Only the alternative with the lowest calibration score proceeds to independent scoring. The recalibration is evaluated separately. No test-based model switch is made. The heart alternative reduced MSE by 0.00291 (approximate paired 95% interval 0.00057 to 0.00525). Neither site alone cleared the three-standard-error threshold. The lung alternative moved the two sites in opposite directions and the pooled reduction was uncertain. Comparisons are exploratory, conditional on the fits and unadjusted for multiplicity.

For the later samples, the original model used 4,031 of 4,766 training rows and had 1,214 of 1,381 complete calibration observations. An intercept correction reduced test MSE by 0.01874 (0.01354 to 0.02394). The alternative had an estimated reduction of −0.00413 (−0.01132 to 0.00307). Changing age group proportions contributed −0.03530 to the original model's change in MSE from calibration to test. The change within age groups contributed +0.39648. These components depend on the split and reference weights. They cannot identify a mechanism.

Of 1,727 test observations, 448 lacked creatinine. On those 448 only, inserting the training predictor mean gave RMSE 0.62774 compared with 0.67017 for median filling. The training outcome mean alone scored 0.61329. The simpler reference had the lowest observed error. The paired interval for the difference between filling methods does not test the difference from that reference. The two methods were inconclusive on 54 extra heart rows. The lung test data had no additional rows to compare.

**Reproduction.** Run the institution checks above and the following commands. The [temporal reference script](temporal_reference.R) independently fits model formulas, selects the alternative and scores both filling strategies. The browser check asks the research question in chat, saves results, reloads the conversation, compares the predictions with R and executes the exported R script. The institution checks also compare site-specific errors and uncertainty with the exported R analysis. These checks use public observations locally. The reproduction scripts use the original role order and require the same measurements and independent participants.

```sh
Rscript --vanilla benchmarks/temporal_reference.R output/validation/temporal
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k test_temporal_generalization_chat
```

**Interpretation spot check.** In a separate live test, Haiku 5.5 received the public aggregate summary. Its first answer incorrectly grouped the two filling methods together in the opening. After the summary explicitly separated the additional rows and the constant reference, a repeat identified the mean versus median advantage and the lower constant error. It still described an uncertain interaction comparison too definitively in the opening and exceeded the requested length. Use the paired intervals and comparison tables when checking the interpretation. This single prompt does not measure model accuracy.

## Ridge and imputation checks

The same three browser journeys above compare all five calibration scores, the selected penalty, held-out scores, paired MSE reductions and interval widths with the exported R script. R uses matrix equations for linear ridge and BFGS for logistic ridge. The browser uses Newton updates. Both reproduce the same weighted donor draws in input order.

| Test set | Selected λ | Original → ridge | Separate rows | Mean fill → multiple imputation | Constant on separate rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Heart · Brier | 0.1 | 0.15706 → 0.16845 | 54 | 0.21719 → 0.21869 | 0.26393 |
| Lung · RMSE | 0.001 | 11.33282 → 11.33214 | 0 | — | — |
| Later samples · RMSE | 0.1 | 0.91434 → 0.91254 | 448 | 0.62774 → 0.63874 | 0.61329 |

Ridge increased error on the heart split (paired reduction −0.01139, approximate 95% interval −0.01929 to −0.00349). The other two ridge intervals included zero. Neither multiple imputation comparison showed a clear improvement over mean filling. The constant baseline scored better than all three filling methods on the later samples. These are software checks on previously examined splits.

In two aggregate-only Haiku 5.5 follow-ups on the later samples and the heart split, all five error comparisons per prompt agreed with the independent check of saved scores and interval widths. The automated tests also supply an invented benefit and check that the draft stays out of chat. These checks assess the direction of the comparison conditional on the supplied results. They provide no estimate of broader model accuracy.

## Longitudinal model comparison

Run `uv run pytest benchmarks/chat_journey.py -k test_trajectory_comparison` after building the frontend and installing the browser test dependencies, R and `nlme`. The journeys use [Oxboys](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/Oxboys.html) and [Orthodont](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/Orthodont.html) from R. They ask a question in chat, attach a CSV, inspect the local participant view, verify the saved comparison, preview a different fit, export the report and figure, execute the downloaded R script, replay the analysis and ask which model fit best. The follow-up uses the saved estimates without calling a language model.

| Candidate | Oxboys height AIC | Orthodont distance by sex AIC |
| --- | ---: | ---: |
| Linear with random intercept | 948.569 | **440.639** |
| Quadratic with random intercept | 940.019 | 443.215 |
| Linear with random intercept and slope | 737.968 | 443.806 |
| Quadratic with random intercept and slope | 694.195 | 446.242 |
| Natural cubic spline with random intercept | 940.744 | Insufficient distinct times |
| Natural cubic spline with random intercept and slope | **689.730** | Insufficient distinct times |

| Input | Selected trend | Fitted change | Five-fold RMSE for automatic selection |
| --- | --- | ---: | ---: |
| Oxboys | Natural cubic spline, random intercept and slope | 13.2890 cm | 8.6164 cm |
| Oxboys with ten measurements masked | Natural cubic spline, random intercept and slope | 13.3038 cm | 8.5859 cm |
| Orthodont | Linear, random intercept | 1.8290 mm | 2.3364 mm |
| Orthodont with eight measurements masked | Linear, random intercept | 1.5880 mm | 2.2993 mm |
| Same eight rows removed, shared schedule confirmed | Linear, random intercept | 1.5880 mm | 2.2993 mm |

Oxboys includes 234 measurements on 26 participants at 16 distinct standardized ages. The selected model estimates change over the observed range (conditional 95% CI 11.9806 to 14.5974 cm). The spline with random slopes improved AIC over the quadratic model with random slopes, but their held-out RMSEs were very close (8.61612 and 8.61641 cm). The four-model analysis used in older saved runs selected the quadratic trend and estimated 13.0776 cm. The spline calculation uses R’s [natural spline basis](https://stat.ethz.ch/R-manual/R-devel/library/splines/html/ns.html) as an independent reference.

Orthodont includes 108 measurements on 27 participants. The reported contrast is the difference in changes from age 8 to 14, male minus female. The original standard error is 0.7195 mm. All candidates use maximum likelihood for comparability of different fixed effects. The scheduled analysis below uses restricted maximum likelihood, so its standard error can differ.

The controlled Orthodont masks remove two earlier and six final measurements. Allowing missing conditional means to move independently by group and pattern by up to one residual SD gives a change range of 0.9467 to 2.2292 mm. Direction holds, but the possible shift is larger than the distance of the original lower confidence limit from zero. This warrants further sensitivity analysis. The assigned masks do not establish a real dropout mechanism.

The tests compare each candidate’s AIC, change, standard error, residual variance and random slope SD against an independent `nlme::lme` fit (relative tolerance 0.0002 or absolute 0.00001). They check selection, compare individual slope deviations on Oxboys, reject altered summaries, repeat selection in training folds, and check shift weights against R generalized least squares. Only models fitted in every training fold get candidate RMSEs. Some Orthodont slope models failed this check. These are numerical and workflow checks on public datasets. They do not validate inference after model selection, informative visits or performance in new populations.

## Longitudinal imputation and external validation

The browser test masks known outcomes, saves and reopens the chat, runs the exported R script, and compares all three pooled estimates, interval limits, within and between variances and degrees of freedom. The R implementation fits `nlme` and uses explicit group and participant matrices with a matched random stream. The browser uses sequential whitening. The test also compares explicit and reconstructed shared schedules and rejects changes to saved imputation estimates, variances and interval limits.

| Dataset | Missing at random, estimate (95% CI) | Lower change scenario | Higher change scenario |
| --- | --- | --- | --- |
| Orthodont, eight masked outcomes, difference in changes in mm | 1.627 (−0.079 to 3.332) | 0.985 (−0.758 to 2.729) | 2.268 (0.530 to 4.006) |
| Oxboys, ten masked outcomes, change in cm | 13.298 (11.921 to 14.674) | 13.179 (11.780 to 14.577) | 13.417 (12.023 to 14.811) |

Only the higher change interval excluded zero for Orthodont. All three Oxboys intervals were positive. These artificial masks test implementation and interpretation. They cannot validate the missingness assumptions or the coverage of the intervals.

For the independent cohort check, [prepare the tables](longitudinal_reference.R) using the [Berkeley Child Guidance Study](https://search.r-project.org/CRAN/refmans/sitar/html/berkeley.html) and the [Chard growth data](https://rdrr.io/cran/sitar/man/heights.html) distributed with `sitar`. The comparison uses girls aged 8–16 years and height in cm. The training table has 1,190 measurements from 70 participants. The selected natural spline with participant intercepts and slopes had five-fold selection RMSE 6.371 cm. Scoring 121 measurements from 12 independent participants gave RMSE 6.967 cm, MAE 5.565 cm and average predicted minus observed height 3.415 cm (95% CI −0.294 to 7.124). The small validation cohort leaves considerable uncertainty about systematic error. The internal and external errors alone cannot identify a cause of performance differences.

To run the optional browser check, place [berkeley.rda](https://github.com/cran/sitar/blob/master/data/berkeley.rda) and [heights.rda](https://github.com/cran/sitar/blob/master/data/heights.rda) in a local directory. The test checks both SHA-256 hashes before loading. With R and `nlme` installed, build the UI and run the browser test with the local directory supplied.

```sh
npm run build --prefix frontend
SOLVIO_TEST_GROWTH=/path/to/files uv run --group website pytest benchmarks/chat_journey.py -k trajectory_comparison
```

## Longitudinal transfer across sites

The [US Sustaining Effects panel](https://rdrr.io/cran/mlmRev/man/egsingle.html) contains repeated mathematics scores by school. This nonclinical benchmark exercises real site boundaries. The [preparation script](trajectory_sites.R) sorts school IDs, reserves the first five schools for evaluation and trains on schools 6–15. Training includes 1,077 observations from 248 students. The five reserved schools contribute 724 observations from 172 other students. The test uses year, score and a fixed two-level group. It has no clinical interpretation.

| Site | Students | Original RMSE | Full offset RMSE | Half offset RMSE | Paired interval finding for both corrections |
| --- | ---: | ---: | ---: | ---: | --- |
| 1 | 21 | 1.0532 | 1.1992 | 1.1232 | Higher error |
| 2 | 21 | 0.8387 | 0.8493 | 0.8415 | Uncertain |
| 3 | 41 | 1.0904 | 1.0807 | 1.0854 | Lower error |
| 4 | 36 | 0.9696 | 0.9934 | 0.9782 | Uncertain |
| 5 | 53 | 1.0031 | 1.0015 | 1.0023 | Lower error |

All five original RMSEs were below the internal cross-validation estimate of 1.12. Site 1 already had mean error −0.638. Subtracting the other sites’ mean error of +0.220 worsened that bias. The small improvements at sites 3 and 5 do not justify a general correction. Intervals condition on the other schools’ offsets and do not account for multiple comparisons. These data cannot demonstrate performance in hospitals or establish causes of shifts.

The second run deliberately rounds site 3 scores and hides selected final visits. Its missing fraction rises by 11.9 percentage points. Its RMSE reaches 1.154 and participants with recorded gaps have observed-outcome RMSE 0.244 higher than participants without gaps. This controlled change checks the diagnostics. The two alterations are applied together, so the test cannot separate their effects.

Download [egsingle.csv](https://vincentarelbundock.github.io/Rdatasets/csv/mlmRev/egsingle.csv). The test checks the pinned digest and needs R with `nlme`. It starts in chat, verifies the report and SVG, runs the exported R script and checks site errors, group standardization, gap summaries and paired intervals against participant-level calculations. It then reproduces the analysis after reload and asks two questions about the saved results without a model call.

```sh
npm run build --prefix frontend
SOLVIO_TEST_PANEL=/path/to/egsingle.csv uv run --group website pytest benchmarks/chat_journey.py -k trajectory_sites
```

## Repeated measurements and dropout

The [Orthodont data](https://stat.ethz.ch/R-manual/R-devel/library/nlme/html/Orthodont.html) contain 108 measurements on 27 participants at ages 8, 10, 12 and 14. Run `Rscript --vanilla benchmarks/mixed_reference.R output` to reproduce the original table and a second copy with six final measurements and two earlier measurements deliberately masked. The gaps are an engineering test. They are not evidence of actual dropout.

The `test_mixed_trajectory_chat` journeys in `chat_journey.py` fit distance by age and sex, check the saved contrast, export SVG and HTML, run the downloaded R script, reload the thread, reproduce the result and ask about sensitivity. The follow-up uses no model call. The contrast is change in the male group minus change in the female group over six years.

| Data | Measurements | Difference in changes (mm) | Standard error (mm) | Residual variance (mm²) |
| --- | ---: | ---: | ---: | ---: |
| Original | 108 | 1.82898 | 0.72853 | 1.92205 |
| Deliberately masked | 100 | 1.58961 | 0.80222 | 1.99610 |

Browser estimates agreed with the independent R `nlme::lme` fit within relative tolerance 0.00001 for these three quantities. In the masked run, shifting missing final outcomes by one residual standard deviation in opposite directions gave a contrast range of 0.93938 to 2.23983 mm. A 3.454 mm shift would bring the estimate to zero. This is a sensitivity scenario. The small dataset and artificial gaps do not validate an assumption about real loss to follow-up.

The browser and Python tests also cover a balanced design with known variance components, zero random-intercept variance, duplicate visits, missing baselines, changing group assignment, altered model summaries and replay after changing the sensitivity shift.

## Outcome and missing-data checks

The Chromium journeys in `chat_journey.py` use `survival::lung` for a saved 180-day survival question, a synthetic first-event table for competing risks and `airquality` for automatic selection of pooled regression. The survival test compares Solvio’s reconstructed global log-rank statistic with `survival::survdiff`. The numerical checks in `tests/test_outcome_review.py` also change counts, intervals, model probabilities and matched visit changes to check that inconsistent summaries fail.

For prediction, `temporal_reference.R` creates three tables from `survival::flchain`. Predict kappa using creatinine, age and sex. Train through 1996, select a fill rule on 1997 and test from 1998 onward. The table below covers only rows with an observed outcome and at least one missing predictor. Lower RMSE is better.

| Rule | Calibration, 167 rows | Test, 448 rows |
| --- | ---: | ---: |
| Mean | 0.6681 | 0.6277 |
| Median | 0.6649 | 0.6702 |
| Multiple imputation | 0.6577 | 0.6387 |
| Constant training mean | 0.7122 | 0.6133 |

Multiple imputation won on calibration. The test MSE reduction relative to the constant was −0.03187 (approximate 95% interval −0.06597 to 0.00223). The observed error increased, with no clear direction after accounting for uncertainty. The journey reruns the exported R script and checks the frozen choice, scores and paired comparison. This temporal split cannot establish performance at a different institution. The test cohort must stay out of subsequent model selection.

## Pooled inference in chat

Run `uv run pytest benchmarks/chat_journey.py -k pooled_regression_chat` with a built frontend, Chromium, Rscript and MASS. The browser fits 20 models and exports the report, chart and R script. R independently fits the matched completions with the same draw sequence. The test compares all five coefficients or odds ratios, both limits, both variance components and degrees of freedom. It also reloads the saved result and supplies a deliberately inconsistent interpretation to check that draft text stays hidden.

| Source | Complete / known outcomes | Primary complete-case estimate | Pooled estimate (95% interval) | Donor scores outside range |
| --- | --- | --- | --- | --- |
| R airquality, Temp on Ozone adjusting for Wind | 116 / 153 | 0.17615 | 0.17578 (0.12796 to 0.22361) | Ozone 1 of 740 |
| MASS birthwt, low on smoking adjusting for age and weight | 150 / 188 | 1.41991 | 1.89212 (0.98322 to 3.64120) | age 242 of 380, weight 44 of 760 |

Airquality retains its recorded gaps. The binary exercise masks age every tenth row and weight every fifth row, both starting at the first row. It excludes the final outcome. The odds ratio interval includes one and the age matches warrant particular caution. The exercises establish numerical agreement on two examples. They do not measure coverage or correct for bias. Separate live Haiku 5.5 follow-ups classified all five interval directions consistently with the local check.

## Repeat the regression checks

With Chromium for Playwright, R and the MASS package installed, run in a test environment.

```sh
npm run build --prefix frontend
SOLVIO_CLOUD_ONLY=1 uv run --group website pytest benchmarks/chat_journey.py -k 'test_site_chat or test_transport_chat or test_external_cohort or test_pattern_investigation or test_multivariable_investigation or test_exploratory_investigation_in_chat or first_use or direct_grant or plan_recruiting'
SOLVIO_CLOUD_ONLY=1 uv run pytest tests/test_trial_registry.py tests/test_funding_portfolio.py tests/test_conversation_routing.py
```

The automated search checks use fixtures. The adjustment check uses the 60 public observations and compares the saved estimate and both confidence limits with R’s `lm(len ~ supp + dose)`, taking VC as the reference. The estimated OJ minus VC difference is 3.70 with a 95% interval of 1.51 to 5.89. Check for a skipped test if R is missing. Future first attempts should use different questions from these regression cases.
