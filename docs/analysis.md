# Explore a CSV or TSV

Open **Analyze data** in the sidebar. Use public, non-sensitive tables only. This preview calculates descriptive statistics for one column at a time. It makes no model calls, uploads no table and saves no analysis in chat history. **Change file** and closing the dialog discard the working table. Attaching a file in chat is a separate action that sends its contents with your question.

## Try a reproducible example

1. Choose **Try sample data**. Download the synthetic visits if you want to check the results independently.
2. Select **Survey score**. With **Blanks only**, the text `NA` is an observed category. Change **Missing values** to **Blanks, NA, N/A and NULL** to treat those markers as missing, ignoring case.
3. Confirm **Numeric measurement** and select **Run summary**. Of 16 visits, 14 have an observed score. The median is 80.5 and the middle 50% of observations span quartiles 75.25 to 86.5.
4. Select the hatched **Missing** bar to see data rows 5 and 14. Row numbers start at 1 after the header and refer to records, even if a quoted cell spans multiple lines.
5. Select **Edit analysis** and choose **Group** for category counts. Select a bar to inspect the corresponding values.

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

**Analysis JSON** records the method version, input dimensions, delimiter, selected column and position, unit, missing-value rule, statistics and group counts. **Summary CSV** has one row per bar and repeats the overall statistics. Sum only the group counts to recover the original row total. Exports use the underlying floating-point values. Prefer JSON for exact label text because CSV prefixes potential spreadsheet formulas with an apostrophe and spreadsheet programs may reinterpret codes.

Keep the original file with the export. When browser cryptography is available, the SHA-256 digest identifies the original bytes, including line endings. Otherwise the JSON hash is null. To repeat the calculation, reopen the original file, apply the recorded settings and compare the digest and results.

Exports omit the filename and row lists. Column names, unit labels, category values, small counts and extreme values can still disclose information. Review downloads before sharing. This exploratory preview provides no statistical inference or clinical validation.
