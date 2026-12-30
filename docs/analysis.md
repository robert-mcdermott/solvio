# Explore a CSV or TSV

For a statistical test or an illustrated report, [try the sample questions and tables](chat-analysis.md#try-statistics-in-chat). The guided analyses cover independent two-group mean comparisons, correlations and [adjusted linear regression](chat-analysis.md#adjust-for-multiple-variables). The manual tools below cover descriptive summaries and figure design.

In a new or existing chat, select **Tools → Data** or type `@data`, then choose a public, non-sensitive CSV or TSV. If you drop a table into the conversation instead, it attaches to the message box. Choose **Review settings** there to open it in these tools. An Excel workbook also attaches to the message box, with [each sheet as a table](chat-analysis.md#use-an-excel-workbook). Remove all but one sheet, then choose **Review settings**. The label above the table shows which chat will hold your results. [Ask a question](chat-analysis.md#ask-about-a-table) or select **Choose columns manually** to summarize a column, compare groups or plot two numeric measurements without a model call or file upload.

Select [**Save summary only** or, for correlations and follow-up comparisons, **Save chart to chat**](research.md#bring-a-result-to-chat) to keep the result and ask follow-up questions. **Back to table** returns to the same file. **Close analysis** discards the working table and unsaved results. **Attach as text** sends table text and filename with a regular chat question.

## Try a reproducible example

1. Choose **Tools → Data → Example datasets → Try sample data → Choose columns manually**. Download the synthetic oncology cohort if you want to check the results independently.
2. Select **Week 8 fatigue**. With **Blanks only**, the text `NA` is an observed category. Change **Missing values** to **Blanks, NA, N/A and NULL** to treat those markers as missing, ignoring case.
3. Confirm **Numeric measurement** and select **Run summary**. Of 16 participants, 14 have a week 8 score. The median is 43 points and the middle 50% of observations span quartiles 38 to 54.25.
4. Select the hatched **Missing** bar to see data rows 5 and 14. Row numbers start at 1 after the header and refer to records, even if a quoted cell spans multiple lines.
5. Select **Edit analysis** and choose **Site** for category counts. Select a bar to inspect the corresponding values.

## Compare groups

In the synthetic sample, select **Week 8 fatigue**, count blanks and common missing markers as missing, then set **Group by** to **Site** and choose **Compare groups**. The results should match this table.

| Site | Observed | Missing | Median | Q1 | Q3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| North | 8 | 0 | 47.5 | 42.75 | 58 |
| South | 6 | 2 | 34.5 | 29.5 | 41 |

Select **South** in the summary table to see all eight rows, including the two without scores. Review missingness before comparing the groups. Both missing scores occur at South. A difference between these medians cannot establish a site effect.

- Choose a grouping column with 2 to 12 distinct, nonmissing labels. Labels are case-sensitive and appear in input order. The same missing-value rule applies to both columns. Rows with missing labels appear in an additional group at the end.
- Each group's statistics use its observed measurements. A group without measurements keeps its count and has no plotted values. One observation or a constant range appears as a line. Every row counts once, including repeated visits.
- All boxes share one linear axis. The box spans Q1 to Q3, the dark line marks the median and whiskers extend to the observed minimum and maximum. No extreme values are removed. These summaries do not test differences between groups.
- Use **Figure SVG** to save the preview with editable text at 85 or 175 mm in teal or monochrome. The figure includes observed and total counts, an accessible description of each range, the missing-value rule and the input digest when available. Check long labels against the numbered table. Labels may be shortened visually and retained in full in the SVG description.

## Compare baseline by follow-up status

Choose **Baseline fatigue** as the numeric measurement, count common missing markers as missing and choose **Week 8 fatigue** under **Group by**. Set **Group definition** to **Follow-up recorded or missing** and choose **Compare groups**. [See the expected results in chat](chat-analysis.md#compare-baseline-values-by-follow-up-status).

Both columns must be numeric. The same missing rule applies to both. Zero is a recorded value. The two groups must both have rows. Each row contributes to its group's total even if its baseline value is missing. The box plot and statistics use observed baseline values. Solvio subtracts the recorded group's baseline mean from the missing group's baseline mean. If either group lacks baseline values, the difference is unavailable. The summary CSV identifies the second column as `follow_up_column`.

## Scatter plots and correlation

Choose **Tools → Data → Example datasets → Try sample data → Choose columns manually**. Choose **Scatter & correlation**, select **Baseline fatigue** for X and **Week 8 fatigue** for Y, and include NA in the missing-value rule. Select **Plot pairs**. Of 16 participants, 13 have both values. Row 4 lacks X and rows 5 and 14 lack Y. The sample gives Pearson r ≈ 0.807657 and Spearman ρ ≈ 0.822559.

- Select a point to inspect its data row, including all rows at the same coordinates. Drag a rectangle over the plot to select multiple points. With the plot focused, use the left and right arrows to step through complete pairs in file order, then press Enter. The **Complete pairs** and missing-value buttons expose the same records in paged tables.
- Each row contributes at most one pair. Both axes use the same missing-value rule. Solvio reports rows missing X only, Y only or both separately. Invalid numeric text blocks analysis even if the other field is missing. Check that measurements from the same observation are aligned and that identifiers have not been mistaken for measurements.
- [Pearson r](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.pearsonr.html) summarizes linear association. [Spearman ρ](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html) summarizes monotonic association. Solvio calculates Pearson correlation on ranks for Spearman, assigning [average ranks to ties](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.rankdata.html) after excluding incomplete pairs. Fewer than two complete pairs or a constant axis makes both coefficients unavailable. Two nonconstant pairs always give an absolute correlation of one.
- Selections are for inspection only. The coefficients and figure include every complete pair. Overlapping points, repeated visits, outliers, subsets with different trends and systematic missingness can make one coefficient misleading. This view provides no hypothesis test, adjustment for repeated measurements or causal inference.
- **Figure SVG** includes individual point positions, axis labels, units and a summary at up to four significant digits. Review the preview for shortened labels. Choose 85 or 175 mm and teal or monochrome. **Summary CSV** and **Analysis JSON** include both coefficients at the computed precision, missing counts and any reason a coefficient is unavailable. Neither includes individual coordinates or source row lists. The JSON records both axis settings and the figure style for replay.

## Prepare a table

Use UTF-8, a header of unique nonempty names up to 120 characters each, and the same number of fields in each record. The filename extension selects commas (`.csv`) or tabs (`.tsv`). Double quotes protect delimiters and newlines. Double a quote inside a quoted field. Solvio normalizes line endings and trims whitespace at cell edges. Empty cells remain in the table.

Limits are 1 MiB, 10,000 data rows, 100 columns, 100,000 data cells and 10,000 characters per field. Transpose or subset larger tables outside Solvio and retain a record of that preparation.

## Review the method

Check identifiers, coded categories, missing markers and units before running. The suggested method uses category counts for nonnumeric text or leading-zero codes. You can override it. A unit is a label only. Solvio performs no unit conversions, imputation, weighting, deduplication or adjustments for repeated observations.

- **Numeric measurement** accepts signed decimal numbers and scientific notation. Use at most 64 characters and 15 digits after removing leading and trailing zeros from the mantissa. Nonzero magnitudes must be between `1e-100` and `1e100`. Values such as `<5`, `ND` and `5 mg` block numeric summaries. Review their meaning in the original data.
- **Statistics** use all observed rows. Solvio calculates the arithmetic mean, minimum, quartiles, median and maximum. Quartiles use linear interpolation at zero-based position `(n − 1)p` in sorted observations. Sample standard deviation uses divisor `n − 1` and is unavailable for a single observation. Displayed statistics use up to six significant digits.
- **Numeric bars** divide the observed range into up to `min(12, ceil(1 + log2(n)))` equal intervals, merging coincident boundaries. Each interval includes the lower edge. Only the final interval includes the upper edge. A constant column has one numeric bar.
- **Category counts** use up to 30 distinct case-sensitive labels, ordered by decreasing count and then first appearance. Both charts show missing records separately when present. Counts refer to rows, which may represent multiple visits by the same person.

## Keep a record

**Analysis JSON** records the method version, input dimensions, delimiter, selected column and position, unit, missing-value rule, statistics and group counts. For a single column, **Summary CSV** has one row per bar and repeats the overall statistics. Sum only the bar counts to recover the original row total.

For grouped analyses, **Summary CSV** and **Analysis JSON** contain a separate summary for each group. The grouped CSV uses `missing_label` to distinguish missing labels from literal category names. The JSON records both column positions, with `null` for a missing label or an unavailable statistic. Sum the group row counts to recover the input row total. Exports use the underlying floating-point values. Prefer JSON for exact label text because CSV prefixes potential spreadsheet formulas with an apostrophe and spreadsheet programs may reinterpret codes.

Keep the original file with the export. When browser cryptography is available, the SHA-256 digest identifies the original bytes, including line endings. Otherwise the JSON hash is null.

Exports omit the filename and row lists. Column names, unit labels, category values, small counts and extreme values can still disclose information. Review downloads before sharing. The manual tools on this page are exploratory. They provide no statistical inference or clinical validation.

## Replay an analysis

1. Download **Analysis JSON** from a numeric summary, category count, grouped comparison or scatter plot. Keep the CSV or TSV you started with. A summary CSV or figure cannot replace the input table.
2. In chat, choose **Tools → Data → Choose file** and open the original table. For a report on the oncology example, choose **Example datasets → Try sample data**. For a report on the synthetic visits table, use the [synthetic visits CSV](examples/synthetic-visits.csv).
3. Select **Replay analysis** and choose the JSON export. Solvio accepts UTF-8 JSON up to 2 MiB from `solvio-descriptive-1`, `solvio-grouped-1`, `solvio-followup-1` and `solvio-correlation-1`. Solvio checks the SHA-256 fingerprint, delimiter, table dimensions and column names at their saved positions. Renaming a file with the same extension is fine. Changing line endings, reordering rows or resaving in a spreadsheet can change the fingerprint.
4. Review the column, groups, units and missing-value rule. Select **Recalculate** to compare the new results with the saved report. **Edit settings** starts a separate analysis using the restored choices.
5. For grouped results or scatter plots, select **Figure SVG** to regenerate the figure. The JSON keeps the print width and palette that you had when you downloaded it. If a file has no figure settings, Solvio uses the default width and teal. These presentation settings are separate from the numerical comparison.

A match means the table has the recorded fingerprint and the newly computed report agrees with the saved fields, including counts, group order and full-precision numbers. This check cannot establish authorship, verify units or validate the statistical method. If the table matches but the report differs, Solvio identifies the first field that differs in the JSON report. In field paths such as `groups[0].statistics.q3`, the first group is numbered zero. The displayed results, charts and downloads always come from the new calculation.

Replay requires a fingerprint in the saved export and a browser that supports SHA-256 in the current context. Use HTTPS or localhost. If the export lacks a fingerprint, start a fresh analysis and save a new JSON file. Both files stay in the current tab.
