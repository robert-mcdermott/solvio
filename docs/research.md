# Your first analysis

How did fatigue change between enrollment and week 8? Prepare a figure and a short note for an oncology research meeting using a synthetic cohort of 16 participants at two sites. The fictional 0–100 scale assigns higher scores to greater fatigue. This demonstration contains no patient data and uses no validated questionnaire.

The example records are fictional. The calculations run in your browser without an account, model or public search on a default local installation.

## Choose a starting point

Use the same chat for the question, analysis and follow-up. These guides describe the inputs and any approvals needed for each task.

| Research question | Start here |
| --- | --- |
| Do two groups differ, and does adjustment change the estimate? | [Download sample tables](chat-analysis.md#try-statistics-in-chat), run a comparison and [check model sensitivity](chat-analysis.md#adjust-for-multiple-variables). |
| Which observations are missing at follow-up? | Review [baseline characteristics and visit coverage](chat-analysis.md#compare-baseline-characteristics-and-visit-coverage) or [paired measurements](chat-analysis.md#paired-measurements). |
| How do outcomes vary over time? | For time to an event, [estimate survival](#estimate-survival-over-time) and [compare cohorts](#compare-survival-across-cohorts). For repeated scores, see [longitudinal workflows](hpc-testing.md#compare-longitudinal-cohorts). |
| Do assay results agree across studies? | Check [protein abundance](#compare-protein-abundance), [GWAS summary statistics](#compare-two-gwas-studies) or [expression pathways across cohorts](#compare-pathways-and-cohorts-in-one-investigation). |
| What could explain conflicting results? | [Compare an uploaded result with papers](#compare-an-uploaded-result-with-published-evidence), [inspect study estimates](search.md#compare-retained-studies-in-chat) and [check for corrections](search.md#check-a-publication-correction). |
| What do the papers say beyond their abstracts? | [Ask in chat](search.md#read-whole-papers). Solvio reads up to six open papers whole and opens each citation at its passage or table row. |
| Does my result hold in other people? | [Repeat the finding](chat-analysis.md#repeat-a-finding-on-new-data) on your own new data or on a [public study](chat-analysis.md#repeat-a-finding-on-a-public-study). The plan is fixed before the new result is known. |
| Has someone else measured this? | [Ask for a public dataset](search.md#find-public-datasets). Solvio reads the samples of studies in GEO, cBioPortal and CELLxGENE, says which ones fit and saves the one you choose. |
| How do these studies differ? | [Compare up to 20 papers](search.md#compare-papers) in a table with your own columns. Each value opens the paper where it was found. |
| How do I review a large body of evidence? | [Screen abstracts](search.md#screen-titles-and-abstracts), [compare independent reviews](search.md#independent-screening-in-a-lab-project) and [synthesize inclusions](search.md#synthesize-final-inclusions). |
| Which trials or awards match my question? | Check the scope of a [trial inventory](search.md#clinical-trial-inventories) or [funding search](search.md#research-funding) before interpreting a count. |
| What if no built-in method covers my question? | [Ask Solvio to write a program](chat-analysis.md#write-code-for-a-question). Your administrator must connect a worker first. |
| How do I work through an open question about my data? | [Research it in several steps](chat-analysis.md#research-a-question-in-several-steps). This uses the same worker. |
| Where do I keep my data and results? | [Save files for yourself, your lab or a project](data-library.md#keep-files-in-one-place) and type `@` to use them in chat. They can be [large tables](chat-analysis.md#ask-about-a-large-file), [single-cell data](chat-analysis.md#ask-about-single-cell-data) or [pictures](data-library.md#ask-about-a-picture). |
| Can I run a workflow again? | [Reuse a table workflow](chat-analysis.md#reuse-a-workflow-across-tables), [save a method](chat-analysis.md#save-a-method-and-use-it-again) or check [project pipeline requirements](hpc-testing.md#propose-a-run-in-project-chat) for a configured runner. |
| How do I share the findings? | [Prepare a report from saved analyses](#prepare-a-report-in-chat), [export an investigation](search.md#investigation-report) or [share a project chat](search.md#shared-project-chats). |

## Plan a task in chat

Type the question or drop a file into chat. Solvio chooses tools for each message. You can ask for papers, a figure or a comparison with published evidence in the same thread. **Search options** defaults to **Auto**. Use it to restrict sources, review searches or turn public lookup off. Auto can use [web search](search.md#general-web-search) for public information and broad discovery. Web snippets carry a separate unverified label.

A suggestion appears as you type when Solvio recognizes a task. Typing makes no network request. For a specific method, check the requested input and choose a table. If you see **Plan an analysis**, Send asks the selected model to suggest a method using just the goal and the available tools. You can edit the goal first. Solvio waits for your review before running calculations or searching from a proposed plan.

For other questions, choose **Tools → Plan a task** in the main composer. You can also enter `/plan` followed by a goal. This works in any chat mode. Clear attachments and selected project context first. Describe the comparison you need.

| Try a goal | What to check before continuing |
| --- | --- |
| `/plan Summarize baseline, count sites and plot baseline against final scores in my CSV.` | Choose a table, then omit or rename sensitive column labels. Check the steps and missing-value rules. Run the reviewed steps in this browser. |
| `/plan Which transcripts stand out between my two independent sets of normalized log2 samples?` | Check that the proposed method fits your data. Supply a table or explicitly choose synthetic data. Review group assignments before calculating. |
| `/plan What trials are recruiting at Stanford University?` | Prepare the search for review. Verify the facility and recruitment status before approving the lookup. |
| `/plan Investigate conflicting published results on exercise and sleep duration and follow up on gaps.` | Inspect the proposed sources and search terms. After approval, the [investigation](search.md#auto-investigation) can select among those searches based on what it finds. |

**Suggest a plan** sends the current goal (up to 2,000 characters) and the permitted tool descriptions to the displayed model once. This selection step excludes files, chat history and the general web. It considers the workspace’s available research databases independently of the current mode and source picker. If you need a particular source, name it in the goal and check the proposal. To keep research strictly within a manual selection, use the regular search controls instead.

A proposed method is a draft. Edit the goal to clarify it or try another approach. You can also choose a table method yourself. For descriptive analyses a second request can propose calculations from your question and reviewed column labels, IDs and types. No rows are sent. If the steps are invalid, retry or choose **Build steps manually** for a workflow. Review the calculated results and [save to chat](#bring-a-result-to-chat) to retain them.

**Prepare searches for review** creates a research turn. Standard search planning can use prior questions in this chat. Inspect the queries before approving any public lookup. Decline if the proposed scope is wrong. The planner cannot launch pipelines or execute arbitrary code.

### Start with a table in chat

[Try four statistical questions with downloadable CSV files](chat-analysis.md#try-statistics-in-chat). Compare treatment arms, explore the relationship between ozone and temperature, or check how a difference changes after adjusting for age and body mass index. Each example includes expected results so you can check your analysis.

Drop a CSV, TSV or [Excel](chat-analysis.md#use-an-excel-workbook) table into chat, type a question using the column headers and press **Send**. For [supported calculations](chat-analysis.md#ask-and-calculate-in-chat), the result appears directly in the conversation. Your question, settings and chart are saved, including individual values displayed in a plot. Keep the original file for later replay.

Choose **Review settings** to inspect the file locally before saving. Solvio checks column names, types, missing cells and repeated participant IDs in the browser. These checks can miss identifiers or misunderstand codes. Check the study design, units and missing-value rule before running anything. In particular, check whether “NA” is a category in your table.

- Ask “What can we learn from this table?” or choose a suggestion to review the method. A table with follow-up time and event status can open survival review. Repeated participant IDs prompt a warning before group comparisons. Repeated visits may need a paired or longitudinal method.
- For a table with several numeric measurements, choose one or two to focus on. For example, select temperature and ozone to see how many days have both readings. **Summarize and plot both measurements** proposes two separate summaries and a scatter plot with Pearson and Spearman correlations. The summaries can use different numbers of days. Check seasonal effects and whether observations are independent.
- Ask your own question or expand **All analysis methods and replay options** to change methods. If you choose **Ask model to plan**, review the proposed labels and question first. Some likely identifiers start blank. Automatic suggestions require no model call.

### Adjust a group comparison in the same chat

Attach a CSV, TSV or Excel table and name the measurement and groups. With the [synthetic CRP table](examples/synthetic-crp.csv), ask “Does CRP differ by treatment arm?” Use independent observations. Check the group order on the saved chart. In the reviewed workflow, choose **Save chart and settings**.

1. Ask “Can you adjust for age and BMI and show me the adjusted difference?” Solvio checks the file fingerprint, reproduces the original comparison and fits an additive linear regression locally. The coefficient plot compares adjusted and unadjusted differences on the same complete rows. The original comparison can include more people.
2. Check the outcome, primary predictor, adjustments and number of complete rows. Numeric adjustments enter linearly. Choose covariates based on the study design. Adjustment alone cannot establish causation. If a name is missing or ambiguous, edit the request using the column headers.
3. A direct adjustment keeps both figures. If you choose **Review first**, select **Save revision to chat** to retain the new figure. Ask “Refit without BMI” to remove a term. The model supports up to four adjustments. Download the illustrated HTML report, SVG or executable R script from the preview or saved result.
4. To ask a different question, try “Using the same table, is age associated with BMI?” Solvio uses the same file for a new analysis and leaves the treatment comparison intact. Check the axes of the new plot.

With a saved regression and a second endpoint in your file, try “Use response as the outcome instead and show adjusted odds ratios.” This preserves the primary predictor and adjustments. For two levels, Solvio can recognize 1 versus 0, yes versus no, true versus false or case versus control. Check which level is the event. Other labels require explicit event selection in the model editor. A continuous endpoint uses linear regression and requires at least one adjustment.

These previews run in your browser without a model call. The most recent file is available while this chat stays open. After a reload, reselect the unchanged file and choose **Verify and preview change** or **Review new analysis**. For an earlier result in the chat, choose **Ask about this result** on its card first.

### Resolve an unclear analysis request

Try “Do pulse and activity track together in our cohort?” in **Auto**. Choose **Check my table** and select a CSV, TSV or Excel table. If you meant a literature question, choose **Look for published evidence instead** and check the public terms before approval. You can also choose **Check my table** after a planning error.

Submit the question with the table open. If two columns represent activity at different visits, choose the intended measurement. When a missing-value marker prevents calculation, Solvio can offer a change with an affected cell count. Confirm that the codes mean missing data and check the complete-pair count before running. Solvio leaves other nonnumeric entries for review. A scatter plot summarizes an association. It cannot estimate an adjusted effect or a change between visits.

### Compare an uploaded result with published evidence

Try “Plot the correlation between exercise and sleep in my CSV, then compare with published studies.” Use a table with numeric measurements. You can start with the question or the file.

If the table is already open, ask “Plot exercise against sleep and treat NA as missing. Compare with published evidence.” When PubMed is enabled and Solvio recognizes both steps, the goal appears above the analysis. **Remove evidence step** keeps the analysis alone. Review the variables and missing-value rule, choose **Run analysis** and continue at step 3. A saved goal does not start a public search.

If you start with the question, follow these steps.

1. Press Enter when the suggestion says it will open a plan. If it misses the request, try **Tools → Plan a task** and **Suggest a plan**. Check that **Compare a saved finding with published evidence** is selected. Clear it for analysis alone.
2. Choose or drop a CSV, TSV or Excel table. Check the analysis question, column labels and types before **Send for planning**. Check the proposed variables and missing-value rule before **Run analysis**. Calculations run in the browser.
3. Inspect the result and choose **Save chart and settings** to keep the goal and result in this chat. This can store plotted measurements and settings on the server. Review the disclosure before saving. Unsaved work can be lost on reload. Built-in synthetic examples are excluded from this comparison.
4. Under **Compare with published evidence**, pick one finding. For a scatter plot, check the selected coefficient. Asking specifically for Spearman preselects ρ. You can switch to Pearson r. Solvio rechecks both coefficients against the stored pairs. Enter a public term for each variable, such as “exercise” and “sleep”. Every follow-up for a correlation keeps both terms and adds a phrase found in a retrieved record. Add study context for interpretation if useful. Choose the search limit and whether to review each follow-up.
5. Choose **Review investigation**, check the public query and the scope for additional searches, then **Approve investigation**. PubMed receives search terms. Follow-ups can use concepts from retrieved records. The model can use the selected finding, analysis title and optional context to interpret the evidence. Check the underlying study designs and measurements before comparing effects.
6. Open **Report with goal and analysis summary** for the linked report. This starts with a summary. Including the plotted data is a separate choice. **Investigation report** starts with the evidence alone.

### Prepare a report in chat

After saving results, ask “Prepare a report with methods and figures from my saved analyses.” To include a completed investigation, ask “Make a cited report with both plots.” You can also choose **Create report** on a saved result when there is no investigation in that chat.

For multiple outcomes, save each chart with its settings in the same chat and ask “Create an integrated report across both outcomes with figures.” With two to four results including a survival or regression run, **Outcomes at a glance** shows each endpoint on its own scale. Choose figures to include the available cohort sizes, follow-up times, estimates and intervals. Check differences in inputs, eligibility and missing observations. Matching sample sizes alone cannot establish a common analysis population. With figures selected, **Interpreting the endpoints** describes regression intervals and compares each cohort with the reviewed reference at the chosen time. Without a reference it uses the first displayed cohort and names both groups. It flags small risk sets, differences in follow-up definitions and changes in direction after standardization. Differences in percentage points are descriptive and have no calculated interval. The report does no pooling or adjustment for multiple outcomes.

- The preview uses up to four of the latest eligible saved results in this chat and project. Ask for “my latest result” to use just one. Open **Analyses from this chat** to change the selection. A summary alone cannot recreate a plot.
- A report starts with summaries unless you ask for figures or select **Summary and figure**. Check the labels, plotted measurements and settings before sharing. A saved figure may show a subset of a large dataset.
- For citations, check the selected investigation under **Evidence**. Solvio includes that round and its predecessors. You can select a published finding for comparison. Including a paper alongside a result does not establish that they agree.
- Download **HTML** for a standalone document with static figures, **Markdown** for editable text or **Replay JSON** to reproduce the text offline with `uv run manage.py replay_investigation report.json --output report.md`. Replay checks the saved snapshot. Recomputing from the original table is a separate check.
- The preview is temporary. Download it before closing or reloading. The saved analyses and investigation rounds remain in chat. Preparing the report makes no model calls or new searches.

## Choose a research skill

Open **Tools → Research skills** in the chat composer. You can choose a workflow directly. If you want help choosing, review the question and select **Suggest a skill**. Solvio sends just that question (up to 2,000 characters) in one call to the displayed model. Files, project records and chat history stay out of the request. Editing this question leaves your chat draft unchanged. The model can suggest a skill or report no clear match. You decide whether to proceed.

**[Variant associations](#explore-variant-associations)** links Manhattan and Q–Q plots for a single trait. Inspect one variant across both plots and return to it by ID in chat.

**[Protein abundance](#compare-protein-abundance)** checks sample coverage and distributions, then compares normalized protein intensities for two independent groups.

**[Differential expression](#explore-differential-expression)** compares two groups of normalized log₂ expression profiles or explores a full results table. Inspect the volcano plot and check individual genes.

**Compare studies** helps answer “Which denominator did each publication use for follow-up?” Choose a project, select up to five publications and open the [evidence table](#build-an-evidence-table). Review the endpoint and time window before comparing counts. Model extraction has its own approval. Exporting from the skill adds its name and version to the CSV.

**[Forest plot](#compare-reported-estimates)** compares reported effect estimates and confidence intervals from a structured table. Select a study to inspect its source and export a vector figure.

**[Kaplan–Meier survival](#estimate-survival-over-time)** plots time to an event for one to four cohorts. Check numbers at risk, inspect survival at a chosen follow-up time or [compare cohorts](#compare-survival-across-cohorts).

**Check paired outcomes** helps answer “What was the mean change in fatigue for the same people between baseline and week 8?” Choose **Try 16 synthetic oncology participants** or supply a CSV, TSV or Excel table. Use one row per participant with an ID and two measurements in the same unit.

1. Choose the ID, before and after columns. Solvio compares trimmed IDs as case-sensitive text across all rows, including incomplete pairs. Blanks, NA, N/A, NULL and repeated IDs stop review. Resolve these in your source table. A unique ID alone cannot establish independent sampling.
2. Check the order of visits, missing-value rule, common unit and number of complete pairs. Confirm the assumptions and select **Review browser run**, then **Approve & run in browser**. The skill runs Python in your browser. In the example, 16 IDs yield 13 complete pairs.
3. Inspect the [paired change plot](#measure-within-person-change). Download **Run JSON** to keep the skill version, ID column index (starting at zero), checked row count and calculation details. ID values stay out of the analysis input. A replay checks the calculation. Repeat the skill to check IDs on a new file.

Use another method for independent groups, clustered samples, adjusted estimates or more than two visits. The skill estimates a mean difference and interval. It does not perform a hypothesis test.

## Start a skill in chat

In a new or existing chat, try “Create a volcano plot comparing basal-like and luminal breast tumor profiles.” Solvio matches clear requests locally in **Auto**. Choose **Try synthetic data**, **Choose a table** or **Use regular chat**. Opening a skill makes no model call. Review the settings and run the analysis in the conversation. **Close analysis** restores the draft. Export the full run before leaving.

Type `/` at the start of the draft and use the arrow keys and Enter, or click an action. Escape closes the shortcut menu. Use `/gwas`, `/proteomics`, `/expression`, `/survival`, `/forest`, `/paired` or `/compare`. The last one opens the project publication picker. You can also open **Tools → Research skills** for an optional model suggestion.

Ask for a specific analysis or attach a table and describe the research goal. Use [`/pipelines`](hpc-testing.md#try-a-sample-in-chat) to check Nextflow availability or open a configured project workflow. The nf-core reference catalog lists releases. It cannot execute arbitrary pipelines on uploaded files.

Use [`/nfcore` to browse pipelines](hpc-testing.md#browse-nf-core-pipelines). Try `/nfcore differential expression` to find a published workflow for an abundance matrix. Search and comparison stay local. The catalog is read-only.

Type `@` on its own or after a space at the end of a question. Choose `@file` for a document, `@data` to analyze a table in this chat, [`@result`](#find-a-saved-result) to choose a saved analysis or, in a project, `@project` to choose notes, instructions and up to five library records. The picker removes the shortcut and keeps your question. Review the selection before sending. Project material applies to one question and disables public search.

### Bring a result to chat

Try `/expression` with synthetic data. Review the groups, run the analysis and select a gene in the volcano plot. This is a local preview in the transcript. Closing it, leaving the conversation or reloading can discard unsaved work.

1. Open **Review summary and settings**. Check the contrast direction, test count, correction, cutoffs and selected gene. Sensitive information can appear in labels and small counts.
2. For a supported chart from your own table, choose **Save chart and settings** to revise the analysis later. This saves settings and fingerprints alongside the chart. **Save chart only** omits replay settings. The separate **Save settings for replay** checkbox inside the disclosure applies to both chart and summary saves and starts checked for synthetic examples. Keep your original file and download any full results you need.
3. Choose **Save chart to chat** to keep the full interactive plot and summary, or **Save summary only** to keep a short summary with up to eight estimates. Read the data disclosure first. Scatter plots contain individual pairs and survival curves can reveal individual events. The original file stays in your browser. Saving stores the result on your Solvio server under chat access and retention rules and calls no model.
4. Ask a follow-up in the same chat. The composer selects the summary for discussion. Clear the attachment to skip sending it. After reopening the conversation, use **Ask about this result** to select it again.

Try “Show the volcano plot again” to return to the saved figure. For a saved summary without a chart, **Restore volcano plot** can reconstruct the default synthetic example when the recomputed summary, estimates and selected gene agree. With saved settings, use the original file to verify and rebuild a plot. Without them, bring the original table back for a new analysis. Solvio never fills in missing genes from a short list of estimates.

### Explore a saved chart

Select a result in the transcript and choose **Ask about selection**. Check the label above the composer before sending. Clicking a point only changes the display. A sent follow-up includes the summary and the selected values as text. The model cannot inspect the entire figure or recalculate from the original file. Use the link above a previous question to return to the same selection.

| Figure | Additional data saved on the server | Try in chat |
| --- | --- | --- |
| Volcano | Selectable feature labels, log₂ fold changes, raw and adjusted p-values, display cutoffs and counts by position and direction for remaining tests. Optional enrichment adds up to eight pathway names, counts, probabilities and library metadata. | Ask “What is the adjusted p-value for gene ESR1?” in the synthetic example. |
| Cumulative incidence | Risk sets, target and competing events, censoring, first-event probabilities and target intervals | Inspect a time within observed follow-up for each cohort. |
| Kaplan–Meier | Cohort names, follow-up times, risk sets, events, censoring, survival and intervals | Move the slider to month 12 and ask “How many participants remained at risk in each cohort? What limits the comparison?” |
| Forest | Included study labels, sample sizes, effects and confidence intervals | Select a study and ask “Does this interval include the null value for this effect measure?” |
| [AnnData](anndata.md#discuss-an-anndata-result) | Group labels and counts for the displayed metric, with medians and quartiles where available | Select a cohort and ask “How many donors contributed to the paired change? Which visit was the baseline?” |
| [Baseline by follow-up status](chat-analysis.md#compare-baseline-values-by-follow-up-status) | Column labels, missing rule, group sizes, observed baseline counts, quartiles and ranges | Select the group missing a follow-up score. Ask “How much can we learn from this difference given the group sizes?” |
| Bootstrap interval | Measurement, unit, estimate, interval, counts, seed, missing rule and calculation engine | Select **Sample and method** and ask “How could these exclusions affect the estimate?” |
| Grouped box plot | Measurement and group labels, counts, missing rule, quartiles and ranges. Small groups can reveal individual values. | Ask “Make a box plot of cholesterol by arm from my CSV.” Save the figure, select an arm and ask “How does missingness affect this comparison?” |
| Correlation scatter | Both coordinates of every complete pair and the axis labels | Click a point or move the slider. Ask “What is the change between these two measurements? Can we tell whether this point drives the correlation?” |
| [Binary logistic regression](chat-analysis.md#model-a-binary-outcome) | Event counts, variable labels, coding, odds ratios, intervals and diagnostic summaries. Fitted probabilities and individual residuals stay in the browser. | Select a predictor and ask “Which level was the reference?” |
| [Adjusted linear regression](chat-analysis.md#adjust-for-multiple-variables) | Coefficient estimates and intervals, variable labels, coding, missing counts and diagnostics. Individual residuals and fitted values stay in the browser. | Select **Adjusted · HC3** and ask “How does the robust interval compare with the conventional interval?” |

Saved interactive charts have a 200 KiB plotting data limit. Large [volcano plots](#explore-differential-expression) use a compact overview. Other limits include 1,200 follow-up steps, 100 studies, 81 AnnData groups or 3,000 pairs. Larger charts keep the summary option. Summary bars also offer selection by label. Summaries cover descriptive statistics, group comparisons, line fits, bootstrap estimates and survival comparisons. Use the download controls in each analysis to keep full results.

### Find a saved result

Open **Results** in the chat toolbar or type `@result` at the end of a draft. Search by chart title, gene, study, group or time. Results appear newest first, with links between revisions indicated by result number. Search runs in your browser and covers completed analyses saved in this conversation and its original project. A summary alone only has the values you saved.

1. After saving the synthetic volcano plot, type “Which group has lower expression? @result” and press Enter. Search for **ESR1**. The full chart has 600 searchable genes, even though the summary lists only five.
2. Choose **Show** to jump to the original chart. To ask a question, choose **Ask about selection** on the chart or in the search results. **Ask about result** selects the summary alone. Choosing a result for a question replaces a previously selected chart and keeps your draft.
3. Check the label above the composer. Sending the question shares the saved summary and any selected values with the model. Searching and viewing make no model call.

You can also type “Show ESR1 on the volcano plot” in **Auto**. Solvio prefers the active chart. If several earlier charts match and none is active, choose one from the list. For a new calculation, open the analysis or request a revision.

### Reproduce and revise an analysis

Try changing the fold-change cutoff in the synthetic breast cancer example. Start with `/expression`, run the analysis, confirm **Save settings for replay** under **Review summary and settings**, then choose **Save chart to chat**.

1. In the saved conversation, choose **Reproduce analysis**. Review **Settings and fingerprints**. Select **Use built-in example** for the synthetic example or choose the unchanged original file. A different row order or line ending changes the input fingerprint.
2. Choose **Recalculate in browser**. Solvio checks the result fingerprint, summary and any saved chart against the new calculation. If they differ, the original stays in chat and Solvio stops. Check the input, settings and software version.
3. Choose **Open full analysis**. Change the minimum absolute log₂ fold change from 1 to 2, apply the cutoffs and review how many genes pass. This changes the display threshold while keeping the original statistical tests.
4. Check **Save settings for replay** and save the result in chat again. The new result links to the previous one in the same chat and project when the input and analysis type match. Open **Compare summaries** to read them side by side.

Replay supports differential expression, forest plots, survival and cumulative incidence, numeric summaries, counts, group comparisons, correlations, adjusted linear regression, binary logistic regression, mixed models for repeated measurements, visit coverage, table workflows and model validation on another cohort. It requires HTTPS or localhost and a result saved with settings. Results saved without settings remain readable. Keep your original file and exports for long-term use.

The chat stores column positions, method settings, selections and SHA-256 fingerprints of the input bytes and the settings with the calculation report. Settings can contain sensitive labels, endpoint names and event codes. Review them before saving. Recalculation runs in the browser without an upload or a model call. Model follow-ups omit the replay record.

Solvio normalizes derived non-integer values to ten significant digits for the fingerprint and numeric comparison. It also checks the displayed summary text exactly. A match shows that Solvio could repeat the calculation. Review the study design, data quality and assumptions separately.

### Request a revision in chat

After saving a chart with settings, ask for one change in the main composer. Try “Can you tighten the FDR to 1% and redraw the plot?” on a volcano plot using Benjamini–Hochberg correction. Choose **Use table from this tab** for the most recent available input, or reselect the unchanged original file after leaving the chat or reloading. Solvio verifies the fingerprint before recalculating. Choose **Verify and preview change**, then **Save revision to chat** to retain both versions.

Ask for one setting at a time. For example, type “Change the fold-change cutoff to 2 and regenerate the volcano plot.” Check that **Review analysis change** appears before pressing Enter. Solvio interprets these short requests in the browser. An ordinary **Send message** goes to the model. Choose **Discuss this result** to discuss a proposed change.

In **Auto**, Solvio can use the last saved result or the result referenced by the most recent follow-up. For an earlier analysis, select **Ask about this result** on its card. An attached result takes priority. Revisions start from the settings saved with the result, even if you have since clicked another point in the chart.

| Saved analysis | Example request | Check before saving |
| --- | --- | --- |
| Differential expression | Change the log2 fold-change cutoff to 2 | The filter is on absolute log₂ fold change. A cutoff of 2 corresponds to a fourfold change in either direction. |
| Multiple testing | Set the adjusted p cutoff to 0.01 | The display filter changes. The original test family stays fixed. |
| Multiple testing | Switch to Bonferroni correction | Solvio recalculates adjusted p-values. You can also switch to BH. |
| Cumulative incidence | Show cumulative incidence at 6 months | Reuse the event definitions and original time unit. |
| Kaplan–Meier | Show survival at 6 months | Use the original time unit and check the risk set at that time. |
| Forest plot | Exclude study row 2 | Count from the first data row in the original file. Confirm the study label and justify exclusions. Use “Restore study row 2” to undo this choice. |
| Correlation | Swap the axes | Units move with the variables. Correlations use the same pairs. |
| Binary logistic regression | Reverse the event | Verify the original file. Check the event count and reciprocal odds ratios before saving the revision. |
| Adjusted linear regression | Refit without age | Check the new complete row count. To add a variable, try “Also adjust for age” using the original column name. |
| [Table workflow](chat-analysis.md#plan-a-table-workflow) | Show step 2 | Verify the chart switches to the second calculation. All step summaries remain in the revision. |
| Table summary | Use blank-only missing values | Text such as NA will remain in the data and can invalidate a numeric column. Use “Use common missing values” to also exclude NA, N/A and null. |

For [model changes](#adjust-a-group-comparison-in-the-same-chat) with the matching file in this tab, **Send** recalculates and saves the new figure in chat. Choose **Review first** to open a preview instead. For other requests, review the proposed settings, choose the original table or built-in example and click **Verify and preview change**. Solvio reproduces the original before recalculating. Check the revised values in the local preview. Close it to keep editing the request without saving anything.

**Save revision to chat** stores the request, summary, replay settings and fingerprints alongside a link to the previous result. Review **Include interactive chart** to decide whether to store the new plotting data. It starts on for model changes, interactive originals and synthetic examples. Use **Compare summaries** to inspect both results. For changes outside the supported requests, use **Reproduce analysis** and edit the settings in the full analysis.

### What the model sees

Type `/context` or click the context indicator to check estimated model input and the reply reserve. If an administrator [configures a window](models.md#context-windows), Solvio also displays the limit and warns when the estimate exceeds it. Actual counts vary by model. **Model usage** shows provider counts when available. **Chat context** below an answer shows how many prior exchanges went into synthesis and how many were dropped to fit.

For ordinary answers Solvio considers up to five recent completed turns with the same model configuration, excluding citation rechecks and saved charts. After you ask about a chart, its summary can appear as prior attachment text in later model-only turns. Prior answers are clipped to 5,000 characters each and prior attachment text to 4,000 each. Earlier citation numbers are removed. Changing the model, turning web search off or selecting project material can further limit history. Selecting project context starts a separate question without prior dialogue. Study review synthesis uses the checked records for that review.

Type `/compact` for a draft made locally from excerpts of up to 20 recent eligible exchanges. Review the originals and edit the brief. Preserve the endpoint, reference group, units, exclusions, denominators, conflicting evidence and unresolved questions. Attachment contents and source passages are omitted, though answers can quote them. The draft is limited to 4,000 characters. Changing models, web searches, plot drafts and project selections can limit the available history.

Choose **Use reviewed brief**. Sending the next model-only question saves the brief and uses it in place of earlier dialogue. The original transcript stays intact. Further model-only questions can use the brief plus recent exchanges while **Brief active** is visible. Choose **Start fresh on next question** in `/context` to omit the brief and earlier dialogue. A separately attached result will still be sent. Verify conclusions against the original data and sources.

## Explore variant associations

Type `/gwas` in chat, choose **Try synthetic data** and click **Plot associations**. Select either peak in the Manhattan plot. The ring in the Q–Q plot moves to the same variant. Search for SIM-429 to inspect the second peak. **Save chart to chat** keeps the interactive plots in your conversation. Try “Show SIM-130 on the Manhattan plot” or select **Ask about selection** to discuss that result.

### Prepare a summary table

Use **Choose a table** with CSV or TSV summary statistics from one analysis. Choose **Full test set** for all tests of one trait. For a genomic interval or a collection of selected loci, choose **Regional extract**. A table filtered by significance will distort the Q–Q plot and change the multiple-testing threshold. Solvio visualizes existing tests. It does not fit a genetic association model or process individual genotypes.

- Select GRCh37 or GRCh38 and map chromosome, one-based position and unadjusted p-value. Solvio checks positions on chromosomes 1–22, X and Y against UCSC [hg19](https://hgdownload.soe.ucsc.edu/goldenPath/hg19/bigZips/hg19.chrom.sizes) and [hg38](https://hgdownload.soe.ucsc.edu/goldenPath/hg38/bigZips/hg38.chrom.sizes) chromosome lengths. It checks recognized build columns for conflicts. Verify provenance yourself when the file omits build metadata. There is no coordinate conversion.
- Use unique IDs or let Solvio label variants by locus. For an effect, map both allele columns and choose beta or odds ratio. Supply sample size when available. Solvio accepts short A/C/G/T allele labels up to 20 characters and rejects repeated loci with identical or reversed allele pairs. Confirm the effect allele using the source metadata. The tool recognizes a subset of [GWAS Catalog summary fields](https://www.ebi.ac.uk/gwas/docs/summary-statistics-format/).
- Supply p-values between 1e-300 and 1 inclusive. For censored or rounded zeros obtain more precise results first. Blank, NA, N/A and null p-values are counted as missing. Open `/gwas` first for larger files. The browser reads UTF-8 `.csv`, `.tsv`, `.csv.gz` and `.tsv.gz` in a worker. Each input can contain up to 2,000,000 rows, 100 columns and 24 million data cells, with a 256 MiB limit both on disk and expanded. Many genome-wide files exceed these limits. Remove unused columns first. Never trim to top hits to fit. Above 50,000 observed tests, overlapping marks of the same color share display pixels. Each observed variant remains searchable and contributes to the calculations.

### Read and save the plots

The Manhattan plot places tests along the represented chromosomes and shows −log₁₀ p vertically. Use **Window around selection** to inspect ±10 kb to ±10 Mb around a variant. Selecting a different point recenters the window. The Q–Q plot keeps the original ranks. Regional extracts have no significance line and describe only the input subset. For complete test sets, the dashed line marks a Bonferroni threshold of 0.05 divided by all input rows, including missing tests. The Q–Q plot uses the observed tests alone. For ascending rank *r* among *m* observations, the expected value is −log₁₀((r − 0.5) / m), matching [R plotting positions](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/ppoints.html) with a = 0.5. Ties retain input order. The dashed line represents equality. Investigate study design, relatedness, population structure and [quality control](https://pmc.ncbi.nlm.nih.gov/articles/PMC13528262/) before interpreting departures. Association alone cannot establish causality.

For more than 500,000 observed tests the browser keeps the full ranking in a worker. The plot displays the top 20,000 ranks, a spread of 20,000 ranks across the distribution, the strongest point per occupied 100 kb interval and the ranks needed for saving. **Find exact ID in all tests** adds an observed variant outside that display. Window counts and point density describe displayed marks only. Use all observations for calibration assessment. Counts, gene annotation and enrichment still use the full input, subject to the two-million-overlap annotation limit. Memory use depends on the number of variants, label lengths and browser.

Use **Export Manhattan SVG** or **Export Q–Q SVG** for editable figures. The Manhattan export follows the selected region. The Q–Q export retains the displayed ranks across regions. Read the counts in the figure before using it, especially for saved or sampled views. Keep the results CSV with the figure.

**Export all tests and exclusions** saves the full ranked results and IDs with missing p-values. **Save summary only** includes counts, the selected variant and up to seven other scores. **Save chart to chat** adds mapped details for up to 600 variants. Larger inputs retain the first 50 ranks, evenly spaced later ranks and the selected point. The saved subset uses the original test counts and ranks. Keep the export for complete coverage. Review any IDs before saving. Only use public results.

### Check a GWAS against a reference table

Plot a public study with an rsID column and open **Check against a reference table**. Choose a trusted, build-specific SNP export. The six column headers in order are **rsid, build, chr, bp, ref, alt**. Use one-based positions on chromosomes 1–22, X or Y and distinct forward-strand A, C, G or T alleles. Every row must use the exact GRCh37 or GRCh38 label chosen for the plot. The same file limits apply as for the study. A second reference row for an rsID makes its mapping ambiguous, even if coordinates match.

Solvio checks all observed tests in the browser, including rows omitted from a sampled display. Select points to inspect their status. **Export reference checks** saves the positions, alleles and discrepancies before you close the analysis. Rows without p-values stay in the separate exclusions export. Keep the reference source and release with your CSV. The check assumes the reference is correct and compares unordered allele sets. It does not infer the effect allele, verify strand, convert builds or filter alignments. Review both studies separately before interpreting their agreement.

For a saved point in chat, the [optional Ensembl check](search.md#investigate-a-saved-result) uses a live public record. The local reference file and its checks stay in the browser.

### Compare two GWAS studies

1. Open `/gwas`, load study A, map its rsIDs, effect and other alleles and choose beta or odds ratio. Choose the assembly and confirm the scope. Plot the results.
2. Open **Compare with another GWAS** and choose study B. Map its columns separately. Confirm both studies measure the same trait in compatible units and with the same outcome direction. Solvio cannot verify this from the column names.
3. Choose **Align studies**. Select a point in A to see the original B estimate and its value in A's coding. **Export alignment and exclusions** gives one row per observed test in A. Results unique to B are outside this comparison. A row with a missing p-value in A stays in the primary exclusion export.
4. **Save chart to chat** includes comparison counts. Row-level study B data stays in this tab. A subsequent PubMed investigation uses the selected study A observation only.

The match requires an identical rsID ignoring case, build, chromosome, position and estimate scale. Only single-base substitutions are eligible. Solvio checks both written allele orders and both strand complements. When effect and other alleles swap, it negates beta or takes the reciprocal odds ratio. For example, an odds ratio of 2 for C versus A becomes 0.5 for A versus C. This follows the [GWAS Catalog's orientation conventions](https://www.ebi.ac.uk/gwas/docs/methods/summary-statistics/) with study A as the comparison reference. Solvio excludes strand-ambiguous A/T and C/G pairs. Alignment runs independently of the optional reference checks. It does no coordinate conversion, frequency inference or multi-study pooling.

The same or opposite direction is relative to zero for beta and one for odds ratios. An estimate at the null has its own count. Check per-study uncertainty, ascertainment, phenotype coding, ancestry and potential sample overlap. Even perfect directional agreement cannot establish replication.

### Annotate genes and explore pathways

Open **Gene annotation and pathway enrichment** under the plots. In the synthetic example, **Try fictional gene sets** adds invented intervals and three example sets. Select a hit gene to jump to its lowest-p variant. For public results select **Use built-in references** or choose a custom gene map. The installed files load on demand from your Solvio host. Your browser verifies their checksums using HTTPS or localhost. No annotation service receives your coordinates.

The built-in map uses one-based, inclusive protein-coding gene spans on chromosomes 1–22, X and Y from [GENCODE v19](https://www.gencodegenes.org/human/release_19.html) for GRCh37 or [GENCODE v47](https://www.gencodegenes.org/human/release_47.html) for GRCh38. Ambiguous symbols are excluded. [Reactome v98](https://reactome.org/download/) supplies 2,841 human pathways with at least one retained symbol across the two builds. Matching is case-sensitive. Solvio does no synonym resolution or build conversion.

Select a variant and expand **pathway memberships** to see the pathways linked to overlapping genes. A positional overlap does not show a causal gene or pathway activity. On a regional extract this is where the analysis stops. On a confirmed full test set, the installed library also runs an exploratory enrichment test when both hit and non-hit genes are present.

To use your own references or review the method, follow these steps.

1. Choose a CSV or TSV gene map with columns `gene,chromosome,start,end,build`. Supply one span per distinct gene ID, including introns, in one-based inclusive coordinates. Each row must use the same build as the associations, exactly `GRCh37` or `GRCh38`. Zero-based BED files need conversion first. Solvio compares the reported variant position to each span and retains all overlaps. A position can match several genes or none. This is a positional annotation, without a functional or causal assignment.
2. Check mapping coverage and select **Export overlaps** to review each observed test. A gene with at least one observed variant enters the background once. A gene with any variant meeting the full-table Bonferroni cutoff enters the hit list once. Regional extracts support overlap and installed pathway membership review only.
3. With both hit and non-hit genes, load a UTF-8 GMT file of up to 8 MiB and 5,000 sets. Each tab-delimited line contains a unique pathway name, a description field and gene IDs matching the map exactly, including case. Duplicates within a set count once. Use consistent identifier systems. Inspect pathway coverage in **Export all pathways**.
4. Solvio uses the upper hypergeometric tail for each hit overlap against the mapped background. Benjamini–Hochberg adjustment includes all supplied sets, even sets with no mapped genes (p = 1). Filtering the display leaves that family unchanged. Treat results as exploratory. Linkage disequilibrium, correlated sets, different gene lengths and uneven marker coverage can bias this simple test. See [strategies for GWAS pathway analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC6391732/).

Review the summary before saving. It can include up to five selected gene overlaps, up to three installed pathway memberships in library order, up to three enrichment results with hits and annotation file fingerprints when available. Export full tables before closing. Interactive annotation requires the original inputs. On a saved non-synthetic chart, select **[Investigate in PubMed](search.md#investigate-a-saved-result)** to compare a point with published evidence.

## Compare protein abundance

Type `/proteomics` in the chat composer and choose **Try synthetic data**. Select **Check samples and compare**. The example contains 80 synthetic protein groups across eight samples. Select B4 to inspect its lower coverage. Search for PG-021 or select a point on the MA plot. Choose **Save chart to chat** to explore it again after a reload. You can also type “Show PG-021 on the MA plot” to locate a saved protein. **Ask about selection** includes the selected protein and summary in your next question.

For your own data, choose **Choose a table** after typing the command. You can also ask “Compare protein abundance between groups” in **Auto** and select a CSV, TSV or Excel table. Save CSV and TSV files as UTF-8. The limits are 16 MiB, 100 columns, 50,000 rows and one million data cells. Use one unique ID per protein or protein group. Prepare one normalized log₂ intensity column per independent biological sample. Assign reference samples to A, comparison samples to B and leave metadata on **Ignore**. Confirm the design and scale. This workflow assumes two independent groups. Raw spectra, peptides, counts, paired designs, technical replicates and batch adjustment require other methods.

Try “Compare protein abundance in Case vs Control” before choosing your table. Solvio proposes **Case minus Control** and shows the sample assignments for review. You can also write “Compare protein intensities, use Control as reference and Case as comparison”. A short name can match the last dot-separated part of a numbered prefix. If several sets match, or a matching column is empty or invalid, choose the samples yourself. The browser matches names locally and waits for confirmation.

For numbered samples such as `Control_1`, `Control_2`, `Case_1` and `Case_2`, choose **Reference prefix** and **Comparison prefix** to assign sets together. Solvio offers sets when at least two prefixes each have two or more numeric columns with observed values. A prefix replaces the assignments in that group. Check each sample against your study design, including any columns omitted because they are empty or contain invalid values. You can adjust individual columns and confirm the updated design.

Before testing, review how many proteins have at least two observations in each group and how many appear in just one group. Missing measurements alone do not establish absence. The final test count can be smaller if variance checks fail. The browser accepts up to 17 significant digits for log₂ intensities.

After saving the chart, ask “Was protein PG-015 significant?” or “What was the adjusted p-value for protein PG-015?” using an ID from your saved plot. Solvio highlights the exact match in the conversation and explains the direction and Benjamini–Hochberg threshold using the saved numbers locally. A result above the threshold does not establish equivalence. If a label is missing, check the complete CSV for exclusions or tests beyond the plot limit. You can use **Ask about selection** for further interpretation.

- **Sample quality** shows recorded values divided by all input proteins, with a second bar spanning the 25th to 75th percentiles of observed intensities. The tick marks the median. Select any sample for exact counts and quartiles. Check group imbalance and sample quality before interpreting results. Blank cells, NA, N/A and null are missing. Zero is observed. Convert missing-value codes before upload.
- **Protein abundance** plots the average of the two group means horizontally and B minus A vertically, both on the log₂ scale. No values are imputed. Each group needs at least two observations for the protein. The estimated difference needs a positive, numerically stable standard error. Exclusions remain in the results CSV. Two-sided [Welch tests](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/t.test.html) use the observed samples per protein. [Benjamini–Hochberg adjustment](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) covers all testable rows before filtering or display. The 0.05 highlight is exploratory. Differential missingness and confounding can bias estimates.
- **Export MA SVG** saves the displayed protein comparison with group sizes, exclusions and the adjusted p-value legend. The file omits selection rings and tooltips. If you reopened a saved subset, the export shows how many tests are displayed.
- **Export sample QC** preserves sample names and assignments locally. **Export all results and exclusions** preserves observed denominators, estimates, probabilities and reasons for exclusion. Keep both with the original file. The saved summary includes group sizes, missingness, the selected result and up to seven other differences. Saving a chart adds per-sample counts and quartiles in input order, plus up to 500 protein results ranked by raw p-value, always including the selected row. Review the labels before saving. Sample names and the original matrix stay in the browser. Choose **Save chart and settings** to store the group of each column with the chart. When **Test an alternative on the original data** appears on the saved result, supply the unchanged matrix to repeat the comparison with median-centered samples.

## Inspect a FASTA file

Drop one public FASTA file into the chat or choose **+** or **Tools → Data → Choose file**. Use an uncompressed UTF-8 file with a `.fa`, `.fasta`, `.fna` or `.faa` extension, up to 5 MiB and 50,000 records. The browser accepts multiline records with letters and optional `*` symbols. Gaps, embedded spaces, digits and empty records stop the preview.

The inventory shows the number of records, repeated identifiers, total symbols and shortest, median and longest lengths. A repeated identifier is an occurrence after the first, using the first case-sensitive field after `>`. Records sharing an identifier still count separately. Lengths include `*`. This check cannot establish molecule type, sequence quality or biological validity.

Choose **Close** to discard the preview or **Attach summary to chat** to prepare a model-only question. Only the aggregate counts and definitions are attached. The input filename, headers and sequences stay in the browser. Review your draft before sending.

## Explore differential expression

With a normalized log₂ expression matrix, type **Make a volcano plot for Case vs Control** and attach the table. For columns such as `Case_1` through `Case_3` and `Control_1` through `Control_3`, Solvio proposes Case minus Control. Check each assignment, the normalization and the independence of the samples before confirming. If the labels are ambiguous, assign the groups yourself.

### Try the example

Type `/expression` in chat, then choose **Try synthetic data**. The fictional example compares six basal-like profiles with six luminal profiles across 600 genes. All measurements are simulated. Familiar symbols are labels for the exercise.

1. Review the sample assignments, normalization and direction. The effect is mean log₂ expression in the comparison group minus the reference mean. Positive values mean higher expression in the comparison group. Confirm the assumptions and choose **Analyze expression**.
2. In the volcano plot, the horizontal axis shows log₂ fold change. Higher points have smaller adjusted p-values. With Benjamini–Hochberg adjustment, adjusted p ≤ 0.05 and absolute log₂ fold change ≥ 1, the example has 38 higher, 39 lower and 523 other genes. These are screening results. The test concerns zero change, even if you set a larger display cutoff.
3. Click a point or search for **KRT5** and select its row. Inspect the individual samples and group means behind its +3.839 log₂ fold change. Compare **GATA3** at −3.322. Changing the search, direction, sort order or cutoffs leaves all 600 tests and adjusted p-values unchanged.
4. Save **Volcano SVG** and **All results CSV**. The CSV includes every tested gene and exclusion, even with an active filter. Both can contain gene or group names. **Run JSON** stores settings, counts and the SHA-256 fingerprint, without sample values. Keep **Example CSV** or your original file. On HTTPS or localhost, open that file and use **Reopen JSON** to recompute and compare the fingerprint and counts. Check settings again. A match cannot authenticate the settings or verify every individual estimate.

### Keep a large volcano plot in chat

Download **All results CSV** and **Volcano SVG** from the analysis for full detail. Select a feature of interest and choose **Save chart and settings**. Above 2,000 tested features or 200 KiB of plotting data, the saved chart keeps the first 128 features ranked by adjusted p-value plus your selection if different. Each remaining test contributes once to a 96 × 48 grid. Darker cells contain more tests. Hover over a cell to inspect counts by direction. Solvio applies the cutoffs to individual tests before grouping them.

Ask **Show KRT5 on the volcano plot** using an ID from your table. If the ID is outside the saved labels, choose **Search full table** for the result you want and supply the unchanged table. Solvio checks the file and repeats the calculation in your browser before showing the estimate. The table stays in the browser. To try a different cutoff, ask **Tighten the FDR to 1% and redraw the plot**. Verify the preview and save the revision to keep both versions in chat.

### Investigate expression pathways and published evidence

If you have a complete table of gene-level results with raw p-values, ask **Which pathways are enriched in my gene expression results and how do they compare with the literature?**

For a matrix of normalized log₂ values, try **Make a volcano plot for Case vs Control in my TSV, run pathway enrichment and compare with published studies.** Use data with one row per human gene symbol. Solvio does not convert probe IDs, transcript IDs or synonyms to gene symbols.

1. Review the proposed analysis and choose your table. Check the comparison direction, sample assignments or imported columns and test family. Run the analysis. For an existing expression plot saved with settings, ask **Run pathway enrichment on this result** and verify the unchanged input. You can also choose **Run Reactome enrichment** under an open volcano plot.
2. Check how many tested genes and cutoff hits matched the installed [Reactome](https://reactome.org/download/) library. Matching is exact and case-sensitive. The background contains every tested symbol present in at least one pathway. A hit has a nonzero effect and passes both applied cutoffs. Higher and lower expression are pooled. Both hits and non-hits must be represented. Check unmapped IDs and the original test family before interpreting the ranking.
3. **All pathways CSV** includes every pathway and its overlapping hit symbols. Download it before leaving the analysis. The preview ranks up to eight pathways with hits by raw p-value. **Save chart and settings** keeps these rows with the volcano plot. Saving the summary alone omits the pathway table.
4. Under **Compare with published evidence** or **Investigate in PubMed**, select a pathway or the selected gene. Check the public search terms and enter a condition, tissue or other comparison term. Long pathway names may need a shorter public description. Review the investigation before approving. For pathways, both terms stay fixed across follow-ups. The model receives the selected overlap, contrast, cutoffs and population counts for interpretation. Public queries omit the original table and its measurements.
5. Choose **Report with pathways and published evidence** after the investigation. The summary includes the selected overlap and library fingerprint. Choose **Summary and figure** to add the volcano plot and leading pathway results. Alternatively, ask **Make a cited report with my latest plot**. Export HTML, Markdown or replay JSON. Replay JSON reproduces the report text. Repeating the calculation requires the original table, saved settings and matching installed library.

Solvio uses the [upper hypergeometric tail](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/Hypergeometric.html) for the observed overlap or more and [Benjamini–Hochberg adjustment](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) across all 2,841 installed sets, including zero overlaps. This adjustment is separate from gene-level correction. Changing the cutoffs changes the hit list and reruns enrichment. Correlated genes, overlapping sets, incomplete annotation and repeated cutoff choices limit interpretation. Over-representation alone cannot establish pathway activity, direction or mechanism. Check the tissue, study design, contrast and measured outcomes in each cited paper.

### Compare pathways and cohorts in one investigation

Ask **Investigate the top two enriched pathways in my expression results and prepare a cited report.** Solvio proposes eligible pathways from the eight leading saved rows. Each needs a pathway-level BH adjusted p-value ≤ 0.05 and a name that fits the public search rules. For a broader plural request the proposal includes up to three pathways. A missing proposal can mean that fewer than two rows qualify. A single finding can still be investigated with a manually reviewed public term.

- **Check the figure.** The dot plot shows −log₁₀ of the pathway-adjusted p-value. The counts show hits among matched members. **Download pathway SVG** exports a 175 mm vector figure with editable labels. The volcano plot shows gene-level results separately.
- **Review searches.** Select **Compare leading pathways** if needed. Adjust the selection and enter a shared public tissue or condition. Check the exact pathway names before approval. Each approved pathway gets one independent PubMed search, even if the previous search found no papers. You can require approval for each search. The model receives the selected overlaps and analysis title at synthesis. The search service gets public terms only.
- **Add another expression result.** With an empty draft, select **Analyze another cohort** on the saved analysis. Check the new file, comparison direction and cutoffs before saving. Repeat this step before starting the literature search if you want both results available in the report. A later cohort is included in the report only when you select it.
- **Compare the evidence.** Open **Report with pathways and published evidence**. Select **Summary and figure** for each contrast. Compare the cited methods, populations and outcomes for each pathway. Shared articles may appear under several headings. Check incomplete screens and publication alerts.

The cross-study table aligns saved human pathway identifiers and displays the first eight characters of each input fingerprint. It requires distinct inputs, the same reference library, matching contrast labels and direction, analysis method, correction and cutoffs, and the same example status. Imported analyses still require a manual methods check. **Outside saved rows** means the pathway's estimate is unavailable in that saved result. Use the original tables to recover it. The comparison is descriptive. The model interprets the selected investigation, while the report compares the other selected charts locally. Shared significance cannot establish replication, and a difference in significance cannot establish a difference in effects.

### Compare full expression tables in chat

After saving at least two expression results with pathways, ask **Compare pathways across my saved expression results** or use the button below the latest result, such as **Compare 2 expression cohorts**. Solvio selects the most recent revision of each distinct input, up to four. Check **Analyses from this chat** to change that selection. To include an existing literature investigation, choose it under **Evidence** before loading the files.

1. Under **Compare full expression tables**, choose the original CSV, TSV or Excel files together or one at a time. The order doesn't matter. Solvio matches SHA-256 fingerprints, verifies the installed library and repeats each calculation and figure check locally. A changed file or mismatched analysis stops the comparison.
2. Search all pathways, including those outside the saved preview. Select the gene hits link in a row, such as **View 12 gene hits**, to see the union of genes meeting both cutoffs in that pathway across cohorts. Compare the effects row by row. Two pathways with equal overlap counts can involve entirely different genes.
3. Choose **All genes** to examine any tested ID, including IDs outside the library. **Missing** means an eligible test was unavailable in at least one cohort. **Shared gene hits** requires both cutoffs in every cohort. The plot shows up to ten of these hits, ordered by the smallest absolute log₂ fold change across cohorts. Check individual signs and effect magnitudes before interpreting agreement.
4. Use **HTML with full comparison** to add methods, counts, leading pathways, gene effects and limitations to the report. The SVG has editable text. Both CSVs include all rows regardless of the current filter. Keep the exports together because A1 through A4 follow report selection order.

The full calculation stays in this browser and clears when the report selection changes or you close the preview. Standard HTML, Markdown and replay JSON retain the saved report only. Keep the original files to regenerate the comparison. Check gene identifiers, preprocessing, sample overlap and contrast coding independently. Pathway tests retain each cohort's mapped background and adjust across the entire library, including sets without hits. No effects are pooled.

### Investigate differences between expression cohorts

Ask **Investigate disagreements across my expression cohorts using published evidence** after saving two to four expression analyses with Reactome pathways in one chat. Choose the original files in the comparison. Solvio repeats the calculations in the browser and proposes up to three public topics under **Investigate cohort differences**. It looks for shared hits with opposite signs, then differences in pathway cutoff calls, then shared enrichment. It requires mapped members in every cohort and a searchable public pathway name. Synthetic examples stay local to the comparison.

1. Check the topics and enter a public tissue or condition. Keep sensitive information out of this field and the saved contrast labels. Select **Review cohort investigation** to save the aggregate comparison and inspect the public search plan.
2. Select **Approve investigation** to start. For two or three pathways Solvio runs one PubMed search per topic. With automatic follow-ups, approval also covers at most one extra query for the entire comparison. Expand **Possible follow-up queries** to see the exact alternatives. If individual review is enabled, approve each topic separately and the extra automatic query stays off. For one pathway Solvio can pursue one additional search within the existing plan.
3. Read **Results** and **Discussion** in the conversation. C1 through C4 identify the linked analyses by input fingerprint. Adjusted pathway p-values and hit counts are shown where the original saved rows support them. Open the source buttons for the cited records. **Full response for review** can include statements that failed the citation checks.
4. Open **Report with pathways and published evidence** for the combined figures, search history, references and passages. Keep the replay JSON and original files. The replay reconstructs the written report. Checking all genes and set memberships again requires the original files and matching library.

**Targeted follow-up** explains what prompted the additional search and what changed. After screening, Solvio looks for opposing wording, missing or isolated process mentions and differences across cohorts. It selects from the approved public terms. A search with few results may use a broader label for context. Solvio skips narrower searches when the original match count already fits within six records. It skips the extra step after a search failure. It ranks up to 48 additional abstracts locally and retains up to six for the same synthesis and citation review. A broader search term never qualifies as an equivalent pathway name. The approved budget includes one shared retry for an interrupted draft or unusable citation review. This retry reuses the same evidence.

Open **Compare populations and designs** under a pathway to inspect the source sentences. Solvio highlights explicit wording about participants, model systems, study designs and assays in the available abstracts and linked Methods passages. These cues can miss details or refer to more than one group. Read the linked methods before interpreting a difference. A new checked reference can extend the discussion or challenge the direction reported earlier. An empty search leaves the question open.

The search service receives public terms. The model receives the condition, pathway labels, contrast labels, thresholds, aggregate results and retrieved literature. This investigation excludes the original files, filenames and per-gene rows from those requests. The server checks the analysis references, saved fingerprints, settings, library and available summary rows. The browser computes the full intersections.

For each selected pathway the discussion separates three questions. Did the same genes pass in all cohorts? Did those genes agree in sign? Did the pathway pass the enrichment cutoff in every cohort? A pathway can meet the cutoff in one cohort while its shared gene hits point in the same direction in both. Check gene coverage, precision, preprocessing, sample overlap and the exact comparisons in cited studies. A difference in cutoff calls alone cannot establish heterogeneity. Missing literature leaves a question open.

Solvio recognizes a limited set of alternate names and spellings. For example, “formation of the cornified envelope” can match “cornified envelope formation.” Check the proposed search and the actual words in each cited passage. A pathway link requires a checked statement and a passage naming that process. **Gene or marker context** identifies evidence that only describes associated genes or markers. Solvio flags potentially overlapping records and opposite regulation language for review. Different tissues, reference groups or measurements can produce different observations without a scientific contradiction. A matching name alone cannot establish comparable effects.

#### Check reference groups and reported estimates

When a plan includes **PubMed Central**, approval covers one request to NCBI for up to two linked article IDs. This option appears automatically for two or three pathways with direct NCBI PubMed, PubMed Central access and delegated follow-ups. Reviewing each search separately keeps the investigation on abstracts. If the archive is unavailable, Solvio continues with the abstracts and records the gap.

Solvio prioritizes papers that name the selected processes and pathways where the cohort results differ. It checks article identifiers against the retrieved abstracts and sends the model selected Methods and Results sentences. If the approved search includes enrichment tables, Solvio can include up to six matching rows per linked article. Papers describing gene set enrichment analysis may report the relevant pathway only in a table. A **PMC** button opens the article excerpt. The abstract and article share a single publication reference in the report. A full-text match alone gives no additional independent support.

- Expand **Check reference groups** to read two passages in the same paper with opposing wording. An increase relative to one control and a decrease relative to another can both be true. These passages are prompts for inspection. They carry no additional citation verdict.
- Expand **Reported estimates** to see the sentence behind a normalized enrichment score (NES) with a false discovery rate (FDR), or a hazard, risk or odds ratio with a confidence interval. Extraction requires a single clearly labelled result in a Results or Findings section and the complete sentence in the supporting passage of every saved citation check used for the report. Select a point in the comparison plot to inspect the source. Ratios with intervals use a logarithmic scale centered on 1. Each measure, endpoint and adjustment label gets its own plot.
- **Published enrichment table** shows matching rows separately from citation-checked sentences. Each point keeps the original gene set name, score, FDR, publication, table number and row number. Solvio can read tables stored separately from the main text, full-width direction headings and repeated blocks with identical column names. A shared cell label applies only within its explicit row span. A blank cell without that information can cause a table to be skipped. Use Tab or click a point to see the caption and group, then choose **Inspect** to check the paper. **Save SVG** downloads that plot.
- These rows are machine transcriptions for review. A printed FDR of 0.000 can reflect rounding. Check the original paper before interpreting it. Different gene set libraries appear separately. Complex headers, ambiguous labels, formulas, figures, supplementary files and rows beyond the extraction limits can be missed.
- Direction comparisons require the same stated order of groups and matching population and design terms. Confirm gene sets, ranking methods, sample independence and the actual comparison in each paper. Scores, cohort hit counts and individual gene effects answer different questions. Solvio keeps estimates separate and leaves gaps open when comparisons cannot be aligned.

#### Ask about a published point

Select a point and choose **Ask about this point**. The composer keeps any question you have started. You can ask, for example, “Does the opposite sign in the other paper indicate a conflict? Check the groups, score direction and reported FDR.” Remove the selection with the × beside it to return to a general question.

When you send, Solvio checks the original chat, project and source policy. It uses the saved excerpts for that panel and numbers the selected publication first. This step makes a model call without another public search. Table rows stay separate from citation-checked prose. A common pathway label alone cannot establish matching experimental conditions.

Open **Selected observation** in the question to read the exact saved value. Choose **Published comparison** to return to the point, even after reloading the conversation. Check any interpretation against the source and verify the cutoff for each analysis.

### Choose the right input

Open the skill first to use a CSV, TSV or Excel table up to 16 MiB, 50,000 rows, 100 columns and one million data cells. Use one unique, nonempty feature ID per row. All calculations stay in this browser. For an already open Data Chat table, ask for a volcano plot.

- **Normalized log₂ matrix** — Assign at least three independent biological sample columns to each group. Leave annotation columns excluded. Missing measurements (blank, NA, N/A or NULL) and genes with no within-group variation are reported separately. The skill rejects all-nonnegative integer matrices. Confirm the input scale yourself. Raw counts, individual cells, paired observations, batch effects and covariate adjustment require a different model.
- **Complete results table** — Map the feature ID, log₂ fold change and raw p-value from one contrast. Name the reference and comparison in the original direction. Include every tested gene before significance filtering. Missing raw p-values are excluded. Never supply adjusted values as raw p-values or only the top hits. The original analysis may have used different filtering or weighting, so compare its test family with the one shown here. Individual measurements are unavailable for imports.

### Open a limma table in chat

To explore the bundled synthetic run, [add the verified comparison directly to chat](hpc-testing.md#open-a-verified-result-in-chat). Solvio fills in the direction and thresholds and keeps the run record. The steps below cover manual imports, which carry no verification badge.

For the [synthetic pipeline example](hpc-testing.md#run-the-complete-expression-example), type `/expression`, select **Choose a table** and open `forward_study.limma.results.tsv`. Solvio recognizes `feature_id`, `logFC` and the raw `P.Value`. It recalculates BH over all tested rows. Use the complete table, leaving `adj.P.Val` for comparison. The filtered export omits 523 tests and would change the adjustment.

Enter **Luminal** as the reference and **Basal** as the comparison. Confirm the direction and test family, then choose **Review volcano plot**. Expect 600 tested genes, 38 higher and 39 lower. In the reverse table, swap the group names and check that the counts also swap. Choose **Save chart and settings** to keep the plot available for follow-up questions. Importing a table does not run the pipeline.

### Check the statistical assumptions

The default two-sided moderated t test pools residual variance across the two groups within a gene and estimates a common empirical Bayes prior across at least ten testable genes. It uses log-variance moments and caps degrees of freedom at the total residual degrees of freedom. With no excess log-variance dispersion it uses the mean variance across genes. The analysis uses a simple unweighted two-group design with no mean–variance trend or robust outlier adjustment. See [variance moderation](https://pmc.ncbi.nlm.nih.gov/articles/PMC5373812/) and [limma](https://bioconductor.org/packages/release/bioc/html/limma.html). Choose the two-sided Welch test for separate group variances without moderation.

Solvio [adjusts raw p-values](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) over all eligible genes in the supplied contrast. Benjamini–Hochberg targets false discovery rate under independence or suitable positive dependence. Bonferroni targets family-wise error. Neither accounts for additional contrasts or repeated analyses. A displayed zero may reflect rounding in an import or numerical underflow. The vertical scale caps −log₁₀ values at 300. Review the design, exclusions and assumptions with a statistician before using findings in a report.

## Estimate survival over time

How many participants were still under observation at 12 months, and what was estimated overall survival then? Choose **Tools → Research skills → Kaplan–Meier survival → Try 36 synthetic participants**. The two fictional oncology cohorts each start with 18 participants. You can also open a CSV, TSV or Excel table in Data Chat and ask “Plot Kaplan–Meier curves by cohort with numbers at risk.” Review and calculation run in this browser.

1. Check the ID, elapsed time, status and optional cohort. Use a single row per participant, up to 10,000 data rows and 1 MiB. **Example CSV** gives the input format. Use nonnegative times in one unit, measured from a common origin. The skill stops on missing or repeated IDs, invalid times, incomplete mapped fields or more than two status codes. IDs are trimmed, case sensitive and checked across cohorts.
2. Check the event definition and codebook. In the example, follow-up starts at enrollment. **1** means death from any cause and **0** means the participant was last observed alive. Choose the codes explicitly for your own table. Asking for a log-rank test preselects it when the detected cohort column has multiple groups. Check the comparison before running it. If there is only one code, assign it to the correct status and leave the other as **None observed**. Check the counts before selecting **Estimate survival**.
3. Click the plot, move the slider or type a time between observations. At month 12, nine participants in A and twelve in B were at risk immediately before the events and censorings at that time. Estimated survival just after month 12 was 52.4% and 76.3% respectively. At month 12.5 the risk counts are eight and eleven. The survival estimates are unchanged. The median is the first time survival reaches 50% or less, 14 and 22 months in this example. If the curve stays exactly at 50% before dropping below it, the panel and SVG description also give the midpoint of that interval. This explains why some software can return a different median for the same curve. **Not reached** means the curve stayed above 50% during observation.
4. Select **Show 95% intervals** to shade the plot. A plus marks censoring. Multiple censorings can share one mark. **Event table CSV** gives the counts at each distinct observed time per cohort. **Export SVG** saves the curves and risk table with the chosen shading. **Run JSON** saves the settings, estimates and file fingerprint. Reopen the same table and choose **Reopen JSON** to recalculate and review the settings again. Replay checks counts and times exactly and allows relative differences up to 10⁻¹² in computed probabilities across browsers. Fingerprinting requires HTTPS or localhost. Exports omit the ID field but can reveal exact follow-up times, labels and small groups.

### How to interpret the curves

At each distinct event time, Solvio multiplies the previous estimate by the fraction of the risk set without an event. Censoring reduces the risk set for subsequent times. Ties use exact numeric equality. Risk counts are taken before the time and survival after it, following the [R survival summary convention](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/summary.survfit.html). Each curve stops at its last observation. The [Greenwood variance and log–log transformation](https://support.sas.com/documentation/cdl/en/statug/67523/HTML/default/statug_lifetest_details02.htm) give pointwise 95% limits. The transformation is undefined at 0% and 100%, so those limits are blank.

Use this method for independent participants with a single event endpoint, common entry at elapsed time zero and non-informative right censoring within cohorts. Solvio cannot verify these assumptions. Small late risk sets warrant caution. Do not use this workflow for delayed entry, competing risks, interval censoring, recurrent events or estimating a treatment effect. The optional comparisons below use the same reviewed rows.

## Estimate cumulative incidence

Attach a CSV, TSV or Excel table in chat and ask “Estimate cumulative incidence of relapse by arm, with death before relapse as a competing event.” Use one row per participant with a unique ID, elapsed time to the first event or last contact, and one status column. An optional cohort column can define up to four groups.

1. Review the suggested method. A competing-risk request or three observed status codes prompts a review of **Account for a competing event**. Check the codebook. An unknown status or a missing value needs resolution before analysis.
2. Confirm the origin, time unit and target endpoint. Map the distinct target, competing and censoring codes. A death after relapse does not replace the earlier relapse in this analysis. Inspect each cohort's counts and confirm the assumptions before selecting **Estimate cumulative incidence**.
3. Inspect the target probability on the curve. Check how many participants were at risk, how many had the competing event and how many remained event-free. Follow-up stops separately for each cohort. Download the event CSV, SVG or run JSON for review.
4. Choose **Save chart and settings**. Ask “Show cumulative incidence at 6 months” and verify the original table to revise the estimate. Competing-risk runs support chat replay. Reusable project workflows accept single-event survival only.

The [Aalen–Johansen estimate](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survfit.formula.html) adds the event-free probability just before each time multiplied by the target event fraction among those at risk. Both event types reduce the event-free probability. Tied events share the same risk set before censoring. Pointwise 95% target intervals use a normal approximation with recursively propagated multinomial variance, bounded to the probability range. Interpret small risk sets and boundary estimates cautiously.

This descriptive analysis assumes independent participants, a common time origin and non-informative right censoring within cohorts. It supports one competing cause. For regression, [review the competing-risk models](#model-competing-events). Gray's test and delayed entry remain outside this workflow. Automated checks compare both first-event probabilities with R on 1,384 records from the public `survival::mgus2` dataset. These checks assess implementation agreement. Study design and interpretation still require independent review.

## Model competing events

Upload a first-event table in chat and ask “Plot cumulative incidence of relapse by arm at 12 months. Treat death before relapse as a competing event. Fit Fine–Gray and cause-specific models adjusting for age.” Use a unique ID, time to first event or last contact, status, arm and baseline age. Verify that the two events are mutually exclusive first outcomes. Check the time unit and observed codes against the study codebook.

1. Under **Model competing events**, select either or both fits. Check the reference cohort and numeric baseline predictors. A cohort with three levels uses two of the six available coefficients. Continuous predictors enter linearly on the log hazard scale. Encode binary predictors explicitly. Missing predictor values block the selected model. Review unmatched terms before confirming.
2. Select **Estimate cumulative incidence**. Inspect the observed Aalen–Johansen plot and the standardized Fine–Gray plot at the same time. Both end at the last observation in each cohort. The risk table shows actual participants still event-free just before each time. The observed plot shows pointwise intervals. The standardized plot shows a simultaneous bootstrap band over the supported times when enough draws succeed. Use **Show 95% intervals** to toggle shading.
3. Read **Competing-risk models**. An **sHR** describes a relative subdistribution hazard. A cause-specific **HR** describes a relative event rate among people still event-free. Neither ratio is a probability ratio. Check the 95% intervals, sparse-event warnings and Cox proportional hazards diagnostics. A change in direction between models can reflect their different risk sets. It does not identify a mechanism.
4. Download **Model estimates CSV**, **Standardized curves CSV**, **Standardized SVG** or **Run JSON**. **Save chart and settings** preserves both plots and the reviewed settings for a report. Reproducing the fit requires the original table. A failed fit is labeled separately and leaves available estimates intact.

### Investigate an estimate in PubMed

1. Choose **Save chart and settings** on your analysis. In the saved chart, choose the follow-up time to investigate. For a linear or logistic regression, select an interval instead.
2. Expand **Investigate this estimate in PubMed**. Enter two public concepts such as an exposure and an outcome. Optionally describe the study population, reference group or timing. Check the selected values and labels for sensitive information. After approval, the configured model can receive the selected summary, analysis title, question, competing event and adjustment labels. The original table stays in the browser.
3. Choose **Review investigation** and check the search limit. **Approve investigation** starts the search. Both public terms stay in every query. Solvio can pursue conflicting findings and methods described in retrieved records, including a targeted follow-up when the planner stops after one search. Select **Review every follow-up** for individual approval.
4. Open **Manuscript draft with figures and evidence** on the answer. Check Methods, Results and Discussion against your study design and source passages. Only published claims that pass the citation checks can appear as evidence in this discussion. An unresolved comparison means the checks could not establish support. It says nothing about whether the effect exists. Review the full search record and make sure the populations, endpoint definitions, times and adjustment sets are comparable before citing a study.

### Methods and limits

- **Fine–Gray** uses the [weighted risk-set approach](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/finegray.html) with Breslow ties. Earlier competing events remain in the risk set with weights based on pooled censoring survival just before each event. Confirm that a common independent censoring distribution is plausible. Participant-level sandwich standard errors treat estimated weights as fixed. Check the proportional subdistribution hazards assumption separately.
- **Standardized curves** average predicted target probabilities over the pooled baseline profiles, assigning each profile to each cohort in turn. Check overlap in baseline characteristics. The browser limits prediction work to 20 million profile, cohort and event-time combinations.
- **Simultaneous bands** use 500 draws with replacement within cohorts, keeping cohort sizes fixed (seed 1729). Each draw refits censoring weights and the Fine–Gray model and standardizes over the resampled participants. Solvio takes the 95th percentile of the largest absolute change across all cohorts and target event times, then clips the probability limits to 0 and 1. This approximate band covers a family of curves. It cannot test a difference between cohorts.
- **Follow-up and stability** limit the band to the first target event through the earliest cohort cutoff. Each cutoff is the last observed time with at least ten participants still at risk just before that time. A usable draw needs a stable fit, target events in every cohort and follow-up through the common cutoff. Solvio withholds the band below 450 usable draws, above 2,000 participants or above 500,000 profile, cohort and target-time combinations. Blank CSV limits indicate unavailable uncertainty. Check the counts and reasons in the model summary.
- **Sensitivity to adjustment** compares the standardized estimate with a cohort-only Fine–Gray refit on the same participants. The shift is adjusted minus cohort-only in percentage points. Check predictor balance, overlap and timing before interpreting a large shift. It cannot establish confounding. The refit requires multiple cohorts and at least one baseline predictor.
- **Cause-specific Cox** fits separate models for the target and competing event, ending follow-up at either first event. It uses Efron ties and checks for time trends on elapsed and pooled Kaplan–Meier time. Each coefficient interval and Wald test is unadjusted for multiple comparisons.
- **Verification** compares coefficients and standard errors against R `survival` on the public `mgus2` data and checks adjusted and cohort-only probabilities at target event times through month 120. A separate R check repeats the 500-draw calculation on simulated participants with tied times and censoring. These checks do not establish the coverage of the bootstrap bands. Agreement on these data cannot validate the design of a new study. Review assumptions, potential confounding and censoring before interpreting associations.

## Compare survival across cohorts

For a single event, upload a table and ask “Fit a Cox model by arm adjusting for age and check proportional hazards.” Solvio suggests the model and matches available numeric baseline predictors. Review the selected terms, reference group, event and censoring codes. Check any unmatched request before fitting. For a descriptive curve ask for survival over time. For an unadjusted global comparison request a log-rank test.

Do the two synthetic oncology cohorts differ in overall survival? How does the estimated association change after adjusting for baseline age? Open **Tools → Research skills → Kaplan–Meier survival → Try 36 synthetic participants**. From the curve view, select **Review settings**. For your own table, a Data Chat prompt such as “Compare these cohorts with a log-rank test and fit a Cox proportional hazards model adjusting for age” opens the same review. You choose the tests, reference and predictors explicitly.

1. Check the event coding and cohort counts. Under **Compare survival**, select **Global log-rank test** and **Cox proportional hazards**. Choose **Cohort A** as the reference. Leave the age field unchecked for a cohort-only model. Confirm the review and choose **Estimate survival**.
2. Inspect **Comparisons**. The [global log-rank test](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survdiff.html) compares two to four unadjusted curves. The example gives χ²(1) = 2.082 and p = 0.1491. Cohort A had 12 events versus 8.825 expected under the null. The test uses the full risk set before each event time, including tied censorings, with a finite-population correction for tied events. Crossing curves or sparse expected counts warrant particular care.
3. Choose **Review settings**, check **Age (years)** and confirm the revised model. The [Cox regression](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/coxph.html) uses Efron ties. For B versus A at the same age the hazard ratio is 0.525 with a 95% Wald interval of 0.214 to 1.291. This interval includes 1. The age coefficient describes a one-year increase. The log-rank result stays the same because it uses no predictors. Switch to **Survival curves** to see the original unadjusted curves.
4. Inspect the model likelihood-ratio test, two-sided coefficient tests and the **Proportional hazards check**. Per-coefficient and global [score tests](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/cox.zph.html) check for trends in log hazard ratios. The checks use elapsed time and a second time scale based on the pooled Kaplan–Meier estimate just before each event. Review flagged terms before interpreting a constant hazard ratio. Limited variation in event times can prevent assessment. A large p-value cannot confirm the assumption or rule out nonlinear changes. Solvio flags p < 0.05 for review. P-values have no multiplicity adjustment.
5. Download **Hazard ratios SVG**, **Comparisons CSV** or **Run JSON**. The CSV includes the method, estimates, test statistics and any failure messages. JSON replay checks the same file and settings, allowing up to 10⁻⁹ relative numerical drift in fitted results. It includes selected predictor names and observed times. It omits participant IDs and individual predictor values. Keep the original table for replay.

### Model limits

Prespecify the endpoint, time origin and predictors. Use independent participants with non-informative right censoring conditional on the model predictors. Check plausibility of proportional hazards and linear log hazards for continuous predictors. Use only baseline numeric measurements or binary indicators. Each non-reference cohort contributes one coefficient. The browser allows up to six coefficients. To model just numeric predictors, select **All participants** for cohort and leave the log-rank option off. Missing values in selected predictors block the run. A singular, separated or nonconverging model may yield no usable estimate. Review sparse groups and few events with a statistician even when a model converges.

The example illustrates associations only. This Cox model does not support time-varying covariates, stratified baseline hazards, clustered observations, delayed entry, competing events, treatment recommendations or individual prognosis. For competing events, use [Fine–Gray and cause-specific models](#model-competing-events). Independent biostatistical review is still pending.

## Compare reported estimates

How do the reported risk ratios for moderate or severe fatigue at week 12 vary across studies of an exercise program versus usual care? Choose **Tools → Research skills → Forest plot → Try seven synthetic studies**. You can also open a CSV, TSV or Excel table in Data Chat and ask for a forest plot. The review and figure run in your browser without a model call.

1. Check the study label, point estimate, lower bound and upper bound columns. Use one row per study, up to 100 rows and 1 MiB. **Example CSV** downloads the template. Include a source locator such as a publication identifier and table number, sample size, measure and confidence level when available.
2. Confirm the outcome, time point and comparison direction. Use one measure and one confidence level (90%, 95% or 99%). Report ratios on their original scale. Risk ratios (RR), odds ratios (OR) and hazard ratios (HR) use a logarithmic axis with a reference line at 1. Mean differences (MD) and standardized mean differences (SMD) use a linear axis with a reference line at 0. Specify the common unit for MD. See the [Cochrane Handbook on effect measures](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-06).
3. Inspect all rows against the reports. Check that populations, outcome definitions, units, adjustment and follow-up are comparable and that studies do not overlap. Solvio can check mapped values and repeated labels. It cannot verify those study design decisions. Clear a checkbox to omit a study. When editing settings, omissions follow data row numbers.
4. Confirm the review and select **Create forest plot**. Six studies appear. Willow 2025 lacks interval bounds and remains in the review table. Select Cedar 2022 to trace its estimate of 1.08 and 95% interval of 0.77 to 1.51 to the fictional source. Each point has the same size. Solvio displays supplied estimates without extracting values from papers, calculating intervals, weighting studies or pooling results.
5. Save **Export SVG** for the figure and **Row review CSV** for inclusions and exclusions. Exports include mapped study and source labels. The SVG includes metadata for plotted rows. Keep the original table with **Replay JSON**. Open the same table and choose **Reopen JSON** to check its SHA-256 fingerprint and recompute the saved selection. Review the settings again. This check cannot authenticate who chose them. Replay requires a secure browser context such as localhost or HTTPS.

## Read the evidence

Before analyzing a table, check its protocol. Here, one row represents one participant and both columns use the same scale. The question calls for a difference within each person. Compare those rules with the source passage behind the citation.

To explore published methods separately, try “How do oncology studies report missing patient-reported fatigue scores at follow-up? Identify the denominator and missing-data approach in each paper. Mark unreported details.” Turn on **Search options → Review searches** to inspect search terms before public lookup. The model receives the question first. Check each cited excerpt and consult the original methods where necessary. [Review search limits](search.md#review-a-search-plan).

## Build an evidence table

To compare whole papers quickly, [make a table in chat](search.md#compare-papers). The evidence table described here is for a project. It works from saved excerpts, and two people can review each field.

Which studies measured a change in fatigue, and which measured whether patients returned a survey? The distinction matters when choosing a denominator. In the fictional comparison, 96 of 120 participants supplied paired scores in one study. In the other, 78 of 100 eligible participants completed the month 12 survey. Only the first study reports a mean change.

If you already have a [study review in chat](search.md#save-and-review-evidence), use **Save to project** to carry its selections into this table. Outcome reviews retain eight fields, including enrolled and analyzed counts. **Outside template** means that a paper used a different set of fields. It does not indicate missing evidence.

1. Save publications from your search, then open the project’s **Library → Saved sources** and add the records. You can also import Zotero CSL JSON. Select up to five publications and choose **Evidence table**. Each column belongs to one paper. The six rows cover design, population, sample size, methods, outcomes and limitations.
2. To work manually, select a cell and read the numbered passages. To ask the selected model first, choose **Preview extraction**. Expand each paper to check the outgoing excerpts and confirm the destination before choosing **Extract and save**. One request sends numbered passages from new records with 1–100 passages each. Project notes, reviewer notes and chat history stay out of the request. Opening the table and reviewing cells manually make no model calls.
3. Check the quotation against its context. The model can suggest a passage from that paper or leave the field empty. It can select the wrong passage. **Not reported in excerpt** says nothing about the rest of the paper. **Unreviewed** means no selection has been made. Records without abstracts may have no excerpt to review.
4. Choose the supporting passage or **Not reported in excerpt**. For conflicting evidence, select a passage, flag the conflict and explain it in a note. Different endpoints alone do not establish a conflict. **Save review** replaces the previous review for that cell and preserves the original model selection. A manual review of a built-in field closes the initial extraction option for that paper. You can still add custom fields.
5. Reopen the same records in **Library** to continue. **CSV** exports one row per field and paper with the source, passage number, quote, status, latest review and original model selection when available. Keep reviewer interpretation separate from the quoted evidence. **Printable brief** downloads a standalone HTML snapshot for printing or saving as PDF, including the original quotation when a reviewer changes the passage.

Reviews belong to the project’s copy of each record. Everyone with project access can read and export them. Lab owners and editors can change them. Removing a record also removes its reviews. If another reviewer saves while you work, reopen the table before editing or exporting.

### Custom evidence fields

In **Library → Evidence table**, choose **Add fields** to ask the same question of up to five papers with saved excerpts. Give each field a distinct name and describe the evidence you need. For example, **Paired observations** could ask “How many participants had fatigue scores at both baseline and week 8?” A paper reporting only how many patients returned a survey may leave this question unanswered.

- Choose **Save for manual review** to add empty cells without a model call. Open a cell to select one supporting passage, flag a conflict or record that the excerpt does not report the answer.
- Choose **Preview extraction** to inspect the new names, questions, numbered excerpts and model destination. **Extract and save** sends those fields and excerpts in one call. This requires a configured model and 1–100 passages per paper. Prior questions, decisions and project notes stay out of the call. A proposed quote can be irrelevant. **No passage selected** means the model returned no suggestion. Check the excerpt before marking a field missing. An explicit count of zero is evidence.
- Each paper can have eight custom fields. Check the wording before saving. Questions are fixed once saved, and you can revise your passage selections through review. Matching names and questions appear in the same row. To extend a question to a new paper, open both records and choose **Add to this paper** in the empty cell.
- Existing selections and independent reviews stay in place. The CSV and printable brief include the question, quote, review status and any model attribution for that field.

### Reuse evidence templates

For a monthly review of fatigue outcomes, save questions about score change and the measurement scale once. Apply the same wording to each new batch of publications.

1. In **Evidence table → Add fields**, enter the questions and choose **Save as template**. To start with custom questions already on a paper, open **Templates** and select the paper under **Save questions from this comparison**.
2. Give the template a distinct name, check the audience and review the wording. Keep confidential information out of the name and questions. Only those definitions are shared. Saving a template leaves the papers unchanged and makes no model call.
3. Open another comparison and choose **Templates**. If other projects have eligible templates, use **Templates from** to select one. Choose **Use questions**, check the papers, then choose **Save for manual review** or **Preview extraction**. The model receives the new questions and numbered excerpts after approval. It receives no template name, ID or previous reviews.
4. Editing a question creates an independent draft. Save it under another name to reuse the change. Applying an unchanged template records its name and unique ID alongside each field in the CSV and printable brief.

Personal templates stay in your personal workspace. Lab editors and owners can share templates, and readers can inspect them. A template follows its project's current visibility. A restricted project's templates can only be used there. Templates in lab-wide projects are available across the lab. Existing copies on papers keep their own project permissions.

Each project holds up to 30 templates. A personal project owner or lab owner can remove a template from its original project. Removing it preserves questions, provenance and reviews already saved on papers.

### Resolve reviewer disagreements

A lab can ask two researchers to select evidence independently for a field. For instance, one reviewer may select the 120 participants enrolled and another may select the 96 with scores at both visits. The right denominator depends on the question.

1. A lab owner or editor opens a field without a saved human review, selects a passage or marks it missing, checks **Request an independent second review** and selects **Submit first review**. The field shows **Awaiting second review**.
2. Ask a different owner or editor with project access to open the same publication and field in the library. They choose independently and select **Submit second review**. Until then, the table and its exports hide the first decision, the note and the model’s selection for that field. Other fields, the original chat and previous downloads may still provide context. This workflow does not ensure complete blinding.
3. Matching passage and status choices show **Agreed**. Different selections and any conflict flag show **Disagreement**. Open the field to read both decisions. A lab owner or editor, including either reviewer, can select a final passage or mark the field missing. Write a rationale and choose **Resolve disagreement**.
4. Both decisions remain in the project record alongside the resolution. CSV and printable briefs include them. Pending and disputed fields do not count as reviewed. Completed paired decisions are locked against replacement. Removing the paper removes its review record.

Personal projects keep the single-review workflow. No model call or external search is involved in saving or resolving a human review.

## Measure within-person change

Choose **Tools → Data → Example datasets → Try sample data → Review paired change**. Check **Mean paired change**, **Baseline fatigue** before, **Week 8 fatigue** after, common missing markers, points and seed 42. Inspect the Python. Select **Review browser run → Approve & run in browser**.

Follow a line or a bar with the pointer, or focus the plot and use the arrow keys. The first person went from 62 to 46, a change of −16 points. Bars are sorted by change. Each participant with both scores contributes one difference to the mean.

**For the meeting note** — Of 16 synthetic participants, 13 had both assessments. Nine reported lower fatigue, three higher and one the same. The mean paired change was −7.92 points (95% percentile bootstrap interval −14.00 to −2.00, 2,000 resamples). This small descriptive example has no control group. It cannot establish a treatment effect or clinical significance.

Download the SVG, Python, run record and numeric input before leaving. The figure contains individual observations. The [bootstrap guide](chat-analysis.md#paired-measurements) covers replay and sharing.

## Check the inputs

Open **View data**. Row 4 lacks baseline fatigue. Rows 5 and 14 lack week 8 fatigue. All three are from South. The missingness pattern is a reason to check follow-up procedures before generalizing the result.

Choose **Tools → Data → Example datasets → Try sample data** in a fresh chat. Select **Plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing.** and press Enter. Confirm baseline on X, week 8 on Y and the common missing markers. The built-in calculation stays in this tab. [Model planning has a separate disclosure](chat-analysis.md#what-leaves-the-tab).

## Inspect the plot

Choose **Run analysis**. The scatter plot should contain the same 13 participants. Select a point or use the arrow keys and Enter to inspect the underlying row.

Pearson r is about **0.808** and Spearman ρ is about **0.823**. Participants with higher baseline scores tended to have higher week 8 scores. This association can coexist with a decrease in average fatigue. Correlation alone cannot answer the original question.

Ask **Compare by Site**. Review the proposed columns before running. There are 14 observed week 8 scores because this comparison includes the person missing baseline. Check the [site-specific denominators](analysis.md#compare-groups) and use **Artifacts → History** to revisit the scatter plot.

## Save and reproduce

For the scatter plot or site comparison, sign in and choose **Save to project** to store the full table and result. Everyone with project access can view all columns. Reopen the analysis under **Project → Artifacts** after reloading and check for the message that the fingerprint and results match. [Review sharing and version history](chat-analysis.md#save-to-a-project).

For an offline copy, download **Figure SVG**, **Summary CSV** and **Analysis JSON** before leaving the data chat. Keep an unchanged copy of the table. The [analysis replay guide](analysis.md#replay-an-analysis) explains how to check the same calculation against the original file.

For a mean, median or paired change, [review a Python bootstrap run](chat-analysis.md#browser-bootstrap) and [reproduce it in Jupyter](chat-analysis.md#reproduce-in-jupyter).

## Keep a project record

Sign in to retain your work across devices. In a research chat, save a source with its bookmark button. Choose **New project**, open **Library** and add the saved source. In **Notes**, record the question, unit of analysis, exclusions and what the data cannot establish. Use **Add project context** to choose the material sent to the model on each turn.

Keep your downloads separately. Unsaved Data Chat results clear when you leave the tab or reload. [Project storage and access](architecture.md#private-projects) explains what remains after removing material.

## Plan the next review

Open **Prompt library**. Adapt a question to the study population, time point and outcome your group needs. For example, ask “Which registered melanoma trials list patient-reported fatigue as an outcome? Report the registry ID, instrument and planned assessment window where available.” Check each registration before using it in a research memo.

A trial registration describes planned measurements. To check what was reported, search the literature for the registry ID. Record discrepancies and unanswered questions alongside the citations. [Trace a trial](search.md#trace-a-trial) also supports starting from a published abstract and reviewing the registry lookup.
