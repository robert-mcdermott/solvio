# Your first analysis

How did fatigue change between enrollment and week 8? Prepare a figure and a short note for an oncology research meeting using a synthetic cohort of 16 participants at two sites. The fictional 0–100 scale assigns higher scores to greater fatigue. This demonstration contains no patient data and uses no validated questionnaire.

The example records are fictional. The calculations run in your browser without an account, model or public search on a default local installation.

## Read the evidence

Before analyzing a table, check its protocol. Here, one row represents one participant and both columns use the same scale. The question calls for a difference within each person. Compare those rules with the source passage behind the citation.

To explore published methods separately, try “How do oncology studies report missing patient-reported fatigue scores at follow-up? Identify the denominator and missing-data approach in each paper. Mark unreported details.” Choose **Research → Sources → Review plan** to inspect search terms before public lookup. The model receives the question first. Check each cited excerpt and consult the original methods where necessary. [Review search limits](search.md#review-a-search-plan).

## Measure within-person change

Choose **Data → Try sample data → Review paired change**. Check **Mean paired change**, **Baseline fatigue** before, **Week 8 fatigue** after, common missing markers, points and seed 42. Inspect the Python. Select **Review browser run → Approve & run in browser**.

Follow a line or a bar with the pointer, or focus the plot and use the arrow keys. The first person went from 62 to 46, a change of −16 points. Bars are sorted by change. Each participant with both scores contributes one difference to the mean.

**For the meeting note** — Of 16 synthetic participants, 13 had both assessments. Nine reported lower fatigue, three higher and one the same. The mean paired change was −7.92 points (95% percentile bootstrap interval −14.00 to −2.00, 2,000 resamples). This small descriptive example has no control group. It cannot establish a treatment effect or clinical significance.

Download the SVG, Python, run record and numeric input before leaving. The figure contains individual observations. The [bootstrap guide](chat-analysis.md#paired-measurements) covers replay and sharing.

## Check the inputs

Open **View data**. Row 4 lacks baseline fatigue. Rows 5 and 14 lack week 8 fatigue. All three are from South. The missingness pattern is a reason to check follow-up procedures before generalizing the result.

Choose **Data → Try sample data** in a fresh chat. Select **Plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing.** and press Enter. Confirm baseline on X, week 8 on Y and the common missing markers. The built-in calculation stays in this tab. [Model planning has a separate disclosure](chat-analysis.md#what-leaves-the-tab).

## Inspect the plot

Choose **Run analysis**. The scatter plot should contain the same 13 participants. Select a point or use the arrow keys and Enter to inspect the underlying row.

Pearson r is about **0.808** and Spearman ρ is about **0.823**. Participants with higher baseline scores tended to have higher week 8 scores. This association can coexist with a decrease in average fatigue. Correlation alone cannot answer the original question.

Ask **Compare by Site**. Review the proposed columns before running. There are 14 observed week 8 scores because this comparison includes the person missing baseline. Check the [site-specific denominators](analysis.md#compare-groups) and use **Artifacts → History** to revisit the scatter plot.

## Save and reproduce

For the scatter plot or site comparison, sign in and choose **Save to project** to store the full table and result. Everyone with project access can view all columns. Reopen the analysis under **Project → Artifacts** after reloading and check for the message that the fingerprint and results match. [Review sharing and version history](chat-analysis.md#save-to-a-project).

For an offline copy, download **Figure SVG**, **Summary CSV** and **Analysis JSON** before leaving the data chat. Keep an unchanged copy of the table. The [sidebar replay guide](analysis.md#replay-an-analysis) explains how to check the same calculation against the original file.

For a mean, median or paired change, [review a Python bootstrap run](chat-analysis.md#browser-bootstrap) and [reproduce it in Jupyter](chat-analysis.md#reproduce-in-jupyter).

## Keep a project record

Sign in to retain your work across devices. In a research chat, save a source with its bookmark button. Choose **New project**, open **Library** and add the saved source. In **Notes**, record the question, unit of analysis, exclusions and what the data cannot establish. Use **Add project context** to choose the material sent to the model on each turn.

Keep your downloads separately. Unsaved Data Chat results clear when you leave the tab or reload. [Project storage and access](architecture.md#private-projects) explains what remains after removing material.

## Plan the next review

Open **Prompt library**. Adapt a question to the study population, time point and outcome your group needs. For example, ask “Which registered melanoma trials list patient-reported fatigue as an outcome? Report the registry ID, instrument and planned assessment window where available.” Check each registration before using it in a research memo.

A trial registration describes planned measurements. To check what was reported, search the literature for the registry ID. Record discrepancies and unanswered questions alongside the citations. [Trace a trial](search.md#trace-a-trial) also supports starting from a published abstract and reviewing the registry lookup.
