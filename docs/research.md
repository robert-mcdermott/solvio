# Your first analysis

How do survey scores vary with time since enrollment? Follow a question from a source excerpt to a scatter plot. You’ll use 16 synthetic visits and check exactly which rows contribute to the result.

The source panel below is a demonstration with fictional teaching records. You can reproduce the calculation with **Try sample data** in Solvio. That part needs no model, account or public search on a default local installation.

## Read the evidence

For a literature question, choose **Research**, select **Sources** and turn on **Review plan** before sending. Check the proposed terms and destinations. The model receives your question before this review. Use only public, non-sensitive material.

Open a numbered citation. Compare the claim with the excerpt and check the source identifier. In this example the protocol says each row represents a visit. One person may have several visits. This distinction changes what the plotted relationship means.

See [search plans and citations](search.md#review-a-search-plan) for public lookups, limits and publication alerts.

## Check the inputs

Choose **Data → Try sample data**. On a small screen, use the table icon beside the plus button. Select the suggested question **Plot Survey score versus Follow-up (months). Treat NA as missing.** and press Enter.

In the review, check that X is follow-up in months, Y is survey score and the missing rule includes NA. The built-in calculation uses only the current tab. **Ask model to plan** has different sharing rules. [Check what leaves the tab](chat-analysis.md#what-leaves-the-tab).

## Inspect the plot

Choose **Run analysis**. Look for 13 complete pairs out of 16. Row 4 lacks follow-up time. Rows 5 and 14 lack a score. Select a point or use the arrow keys and Enter to inspect the underlying row.

Pearson r is about **0.500** and Spearman ρ is about **0.397**. Scores generally rise across the early visits and then level off or fall. Neither coefficient measures how an individual’s score changed over time. The table contains no participant identifier.

## Save and reproduce

If signed in, choose **Save to project** to store the full table and result. Everyone with project access can view all columns. Reopen the analysis under **Project → Artifacts** after reloading and check for the message that the fingerprint and results match. [Review sharing and version history](chat-analysis.md#save-to-a-project).

For an offline copy, download **Figure SVG**, **Summary CSV** and **Analysis JSON** before leaving the data chat. Keep an unchanged copy of the table. The [sidebar replay guide](analysis.md#replay-an-analysis) explains how to check the same calculation against the original file.

To try another view, ask **Compare by Group** and review the proposed columns. Open **Artifacts → History** to revisit the first plot. For a mean, median or paired change, [review a Python bootstrap run](chat-analysis.md#browser-bootstrap) and [reproduce it in Jupyter](chat-analysis.md#reproduce-in-jupyter).

## Keep a project record

Sign in to retain your work across devices. In a research chat, save a source with its bookmark button. Choose **New project**, open **Library** and add the saved source. In **Notes**, record the question, unit of analysis, exclusions and what the data cannot establish. Use **Add project context** to choose the material sent to the model on each turn.

Keep your downloads separately. Unsaved Data Chat results clear when you leave the tab or reload. [Project storage and access](architecture.md#private-projects) explains what remains after removing material.
