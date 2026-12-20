import { index, type Plan } from './dataPlans.ts'
import type { StudyMethod } from './studyAnalysis.ts'

// Only validated column positions enter code. File names, labels and data never do.
export function studyScript(plan: Plan, method: StudyMethod) {
  const cols = [index(plan.x) + 1, index(plan.y ?? '') + 1]
  if (cols.some((n) => !Number.isInteger(n) || n < 1 || n > 100)) throw Error('Invalid columns.')
  const group = method !== 'correlation'
  const commands = group
    ? [
        'labs <- unique(d[[2]][!is.na(d[[2]])])',
        'by_group <- split(x, factor(y, levels = labs))',
        'print(lapply(by_group, function(z) c(n=length(z), mean=mean(z), sd=sd(z))))',
        ...(method === 'welch'
          ? [
              'stopifnot(length(labs) == 2L)',
              'print(t.test(by_group[[2]], by_group[[1]], var.equal=FALSE, conf.level=0.95))',
            ]
          : []),
        'boxplot(by_group, range=0, ylab=names(d)[1])',
      ]
    : [
        'print(c(pearson=cor(x,y), spearman=cor(x,y,method="spearman")))',
        'plot(x,y,xlab=names(d)[1],ylab=names(d)[2])',
      ]
  return [
    '# Rscript study.R original.csv   (or original.tsv)',
    '# Recalculate estimates on complete rows. Graph styling and quartile conventions can differ.',
    'path <- commandArgs(trailingOnly=TRUE)[1]',
    'sep <- if (endsWith(tolower(path), ".tsv")) "\\t" else ","',
    'd <- read.table(path, header=TRUE, sep=sep, quote=\'"\', comment.char="",',
    '                colClasses="character", na.strings=NULL, check.names=FALSE, fileEncoding="UTF-8-BOM")',
    'd <- d[c(' + cols.join(',') + ')]',
    'd[] <- lapply(d, function(v) {',
    '  v <- trimws(v)',
    '  v[toupper(v) %in% c("", "NA", "N/A", "NULL")] <- NA_character_',
    '  v',
    '})',
    'ok <- complete.cases(d)',
    'print(c(included=sum(ok), excluded=sum(!ok)))',
    'x <- as.numeric(d[[1]][ok])',
    group ? 'y <- d[[2]][ok]' : 'y <- as.numeric(d[[2]][ok])',
    ...commands,
    '',
  ].join('\n')
}
