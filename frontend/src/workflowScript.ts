import type { AnalysisRecord } from './chatReplay.ts'

// Saved plans are untrusted. Keep code generation to fixed operations, positions, format and digest.
export function workflowRecipe(run?: AnalysisRecord) {
  if (
    !run ||
    run.files?.length !== 1 ||
    run.settings?.kind !== 'workflow' ||
    run.settings.checks?.length ||
    !run.settings.rowCoverage ||
    typeof run.input !== 'string' ||
    !/^[a-f0-9]{64}$/.test(run.input)
  )
    return
  const format = run.files[0]?.format
  const steps = run.settings.plan?.steps
  if (
    (format !== 'csv' && format !== 'tsv') ||
    !Array.isArray(steps) ||
    steps.length < 2 ||
    steps.length > 4
  )
    return
  const column = (id: unknown) =>
    typeof id === 'string' && /^c([1-9]\d?|100)$/.test(id) ? Number(id.slice(1)) : 0
  const recipe: [string, number, number][] = []
  for (const step of steps) {
    if (step?.missing !== 'common') return
    const x = column(step.x),
      y = column(step.y)
    const op = step.operation
    const paired = op === 'scatter' || op === 'groups'
    if (!x || (paired ? !y || y === x : step.y !== null)) return
    if (!paired && op !== 'counts' && op !== 'summary') return
    recipe.push([op, x, y])
  }
  return { format, sha256: run.input, steps: recipe }
}

export function comparisonInputs(run: AnalysisRecord) {
  if (run.settings.kind !== 'workflowComparison' || run.files?.length !== 2) return
  const { first, second, external } = run.settings.plan
  const files = run.files
  return [first, second].map((plan, i): AnalysisRecord => ({
    version: run.version,
    input: i ? external : run.input,
    output: run.output,
    files: [files[i]],
    settings: { kind: 'workflow', plan, rowCoverage: true, sharedRows: true },
  }))
}

export function workflowScript(run?: AnalysisRecord): string | undefined {
  if (run?.settings.kind === 'workflowComparison') {
    const parts = comparisonInputs(run)?.map((input, i) => singleScript(input, i ? 2 : 1))
    if (!parts?.[0] || !parts[1]) return
    return [
      '# Rscript --vanilla study.R first.csv second.csv',
      '# Recompute each file separately. For matching labels subtract A from B.',
      'stopifnot(length(commandArgs(trailingOnly=TRUE)) == 2)',
      'cat("File A\\n")',
      parts[0],
      'cat("File B\\n")',
      parts[1],
    ].join('\n')
  }
  return singleScript(run)
}

function singleScript(run?: AnalysisRecord, position?: 1 | 2) {
  const recipe = workflowRecipe(run)
  if (!recipe) return
  const { format, steps, sha256 } = recipe
  const commands: string[] = []
  for (const [i, [op, x, y]] of steps.entries()) {
    const paired = y !== 0
    commands.push(
      'cat("\\nStep ' + (i + 1) + '\\n")',
      'print(names(d)[c(' + (paired ? [x, y] : [x]).join(',') + ')])',
      'x <- d[[' + x + ']]',
      ...(paired ? ['y <- d[[' + y + ']]'] : []),
      op === 'scatter' ? 'ok <- complete.cases(x,y)' : 'ok <- !is.na(x)',
      'shared <- shared & ok',
      'observed <- c(observed, sum(ok))',
      'cat("Observed",sum(ok),"of",nrow(d),"\\n")',
    )
    if (op === 'summary') commands.push('print(describe(x))')
    else if (op === 'counts')
      commands.push(
        'labels <- unique(original[[' + x + ']])',
        'counts <- table(factor(x, levels=labels[!is.na(labels)]))',
        'print(rbind(count=counts, percent=100*prop.table(counts)))',
        'cat("Missing <NA>", sum(is.na(x)), "\\n")',
      )
    else if (op === 'groups')
      commands.push(
        '# Keep missing group labels separate. Coverage counts observed measurements.',
        'for (g in unique(original[[' + y + ']])) {',
        '  print(g)',
        '  print(describe(x[y %in% g]))',
        '}',
      )
    else if (op === 'scatter')
      commands.push(
        'a <- as.numeric(x[ok]); b <- as.numeric(y[ok])',
        'if (length(unique(a)) > 1 && length(unique(b)) > 1) {',
        '  print(c(pearson=cor(a,b), spearman=cor(a,b,method="spearman")))',
        '} else message("Insufficient variation or too few pairs for correlation.")',
      )
    else return
  }
  return [
    position
      ? '# Input ' + position + ' (' + format + ')'
      : '# Rscript --vanilla study.R original.' + format,
    '# Recompute the descriptive estimates using the exact file downloaded from the library.',
    'path <- commandArgs(trailingOnly=TRUE)[' + (position ?? 1) + ']',
    'stopifnot(file.exists(path), !dir.exists(path))',
    'expected <- "' + sha256 + '"',
    'if ("sha256sum" %in% getNamespaceExports("tools")) {',
    '  actual <- unname(tools::sha256sum(path))',
    '} else if (requireNamespace("openssl", quietly=TRUE)) {',
    '  actual <- paste(openssl::sha256(readBin(path, "raw", n=1048577)))',
    '} else stop("Use R with tools::sha256sum or install the openssl package to verify the input.")',
    'if (!isTRUE(actual == expected)) stop("File fingerprint differs from the saved workflow.")',
    'd <- read.table(path, header=TRUE, sep="' +
      (format === 'csv' ? ',' : '\\t') +
      '", quote=\'"\', comment.char="",',
    '  colClasses="character", na.strings=NULL, check.names=FALSE, fileEncoding="UTF-8-BOM", blank.lines.skip=FALSE)',
    'd[] <- lapply(d, function(v) {',
    '  v <- trimws(v)',
    '  v[toupper(v) %in% c("", "NA", "N/A", "NULL")] <- NA_character_',
    '  v',
    '})',
    'describe <- function(v) {',
    '  z <- as.numeric(v[!is.na(v)])',
    '  c(n=length(z), missing=sum(is.na(v)), if(length(z)) c(mean=mean(z), sd=sd(z), quantile(z)))',
    '}',
    'run_steps <- function(d, original) {',
    '  shared <- rep(TRUE,nrow(d))',
    '  observed <- integer()',
    ...commands.map((line) => '  ' + line),
    '  list(shared=shared, observed=observed)',
    '}',
    'full <- run_steps(d, d)',
    'n <- sum(full$shared)',
    'cat(n,"shared across all steps\\n")',
    'if (n == 0) {',
    '  message("No rows available for a shared-row comparison.")',
    '} else if (any(full$observed != n)) {',
    '  cat("\\nMissing-data sensitivity on shared rows\\n")',
    '  invisible(run_steps(d[full$shared,,drop=FALSE], d))',
    '}',
    '',
  ].join('\n')
}
