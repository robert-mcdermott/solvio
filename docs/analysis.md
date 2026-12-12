# Explore a CSV or TSV

Open **Analyze data** in the sidebar. Use public, non-sensitive tables only. This preview summarizes one column or compares a numeric measurement across groups. It makes no model calls, uploads no table and saves no analysis in chat history. **Change file** and closing the dialog discard the working table. Attaching a file in chat is a separate action that sends its contents with your question.

## Try a reproducible example

1. Choose **Try sample data**. Download the synthetic visits if you want to check the results independently.
2. Select **Survey score**. With **Blanks only**, the text `NA` is an observed category. Change **Missing values** to **Blanks, NA, N/A and NULL** to treat those markers as missing, ignoring case.
3. Confirm **Numeric measurement** and select **Run summary**. Of 16 visits, 14 have an observed score. The median is 80.5 and the middle 50% of observations span quartiles 75.25 to 86.5.
4. Select the hatched **Missing** bar to see data rows 5 and 14. Row numbers start at 1 after the header and refer to records, even if a quoted cell spans multiple lines.
5. Select **Edit analysis** and choose **Group** for category counts. Select a bar to inspect the corresponding values.

## Compare groups

In the synthetic sample, select **Survey score**, count blanks and common missing markers as missing, then set **Group by** to **Group** and choose **Compare groups**. The results should match this table.

| Group | Observed | Missing | Median | Q1 | Q3 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 8 | 0 | 80.5 | 74 | 87 |
| B | 6 | 2 | 81 | 76 | 84.5 |

Select **B** in the summary table to see all eight rows, including the two without scores. Review missingness before comparing the groups. Even a similar median can describe groups with different ranges or different amounts of missing data.

- Choose a grouping column with 2 to 12 distinct, nonmissing labels. Labels are case-sensitive and appear in input order. The same missing-value rule applies to both columns. Rows with missing labels appear in an additional group at the end.
- Each group's statistics use its observed measurements. A group without measurements keeps its count and has no plotted values. One observation or a constant range appears as a line. Every row counts once, including repeated visits.
- All boxes share one linear axis. The box spans Q1 to Q3, the dark line marks the median and whiskers extend to the observed minimum and maximum. No extreme values are removed. These summaries do not test differences between groups.
- Use **Figure SVG** to save the preview with editable text at 85 or 175 mm in teal or monochrome. The figure includes observed and total counts, an accessible description of each range, the missing-value rule and the input digest when available. Check long labels against the numbered table. Labels may be shortened visually and retained in full in the SVG description.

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

Keep the original file with the export. When browser cryptography is available, the SHA-256 digest identifies the original bytes, including line endings. Otherwise the JSON hash is null. To repeat the calculation, reopen the original file, apply the recorded settings and compare the digest and results.

Exports omit the filename and row lists. Column names, unit labels, category values, small counts and extreme values can still disclose information. Review downloads before sharing. This exploratory preview provides no statistical inference or clinical validation.
