import { replayCalculation } from './chatReplay.ts'
import { csvCell, csvDownload } from './csv.ts'
import { readDataset } from './dataset.ts'
import { direction, type ExpressionReport } from './expression.ts'
import type { expressionPathways } from './expressionPathways.ts'
import type { Snapshot } from './resultSummary.ts'

export type SavedExpressionInput = Pick<Snapshot, 'chart' | 'text' | 'figure' | 'run'> & {id: string}

export function cohortSources(items: SavedExpressionInput[]) {
  return items.flatMap((saved, i) => {
    const { figure, run } = saved
    if (figure?.kind !== 'volcano' || !figure.pathways) return []
    return [
      {
        label: 'A' + (i + 1),
        saved,
        input: run?.input,
        design: {
          baseline: figure.baseline,
          contrast: figure.contrast,
          alpha: figure.alpha,
          minimum: figure.minimum,
          correction: figure.correction,
          method: run?.settings.kind === 'expression' ? run.settings.plan.method : undefined,
          synthetic: saved.chart.synthetic,
          reference: figure.pathways.library.sha256,
        },
      },
    ]
  })
}
type Source = ReturnType<typeof cohortSources>[number]

export function comparisonIssue(sources: Source[]) {
  if (sources.length < 2 || sources.length > 4)
    return 'Choose two to four expression figures with pathways.'
  if (
    sources.some((s) => !s.input || !s.design.method) ||
    new Set(sources.map((s) => s.input)).size !== sources.length
  )
    return 'Choose distinct input files with saved expression settings. Two views of the same file count once.'
  const first = sources[0].design
  for (const key of Object.keys(first) as (keyof typeof first)[]) {
    if (sources.some((s) => s.design[key] !== first[key])) {
      const names = {
        baseline: 'reference labels',
        contrast: 'comparison labels',
        minimum: 'effect cutoffs',
        alpha: 'adjusted p cutoffs',
        correction: 'correction methods',
        method: 'analysis methods',
        synthetic: 'example status',
        reference: 'pathway libraries',
      }
      return (
        'These results have different ' +
        names[key] +
        '. Choose matching analyses or revise the settings before comparing.'
      )
    }
  }
}

export type Verified = {
  file: string
  report: ExpressionReport
  pathways: ReturnType<typeof expressionPathways>
}

export async function verifyCohort(file: File, sources: Source[], seen: Map<string, Verified>) {
  const table = await readDataset(file, true)
  const source = sources.find((s) => s.input === table.sha256)
  if (!source)
    throw Error(
      'File fingerprint does not match any selected result. Choose an unchanged original table.',
    )
  if (seen.has(source.label))
    throw Error(source.label + ' is already verified. Choose the remaining file.')
  const { rebuilt, pathways } = await replayCalculation(table, source.saved)
  if (rebuilt.kind !== 'expression' || !pathways)
    throw Error('Could not reproduce the pathway analysis.')
  seen.set(source.label, { file: file.name, report: rebuilt.report, pathways })
}

export function compareExpression(sources: Source[], verified: Map<string, Verified>) {
  const issue = comparisonIssue(sources)
  if (issue) throw Error(issue)
  const cohorts = sources.map(({ label, input, saved }) => {
    const v = verified.get(label)
    if (!v || v.report.sha256 !== input) throw Error('Verify each original file before comparing.')
    const { report, pathways } = v
    return {
      label,
      input,
      turn: saved.id,
      output: saved.run!.output,
      summary: pathways.summary,
      genes: new Map(report.genes.map((g) => [g.name, g])),
      background: pathways.universe.background,
      pathways: new Map(pathways.all.map((r) => [r.name, r])),
    }
  })
  const design = sources[0].design
  const background = [...cohorts[0].background].filter((id) =>
    cohorts.every((c) => c.background.has(id)),
  ).length
  const paths = [...cohorts[0].pathways.keys()]
    .map((name) => {
      const values = cohorts.map((c) => {
        const row = c.pathways.get(name)
        if (!row) throw Error('The pathway libraries differ.')
        return row
      })
      const counts = new Map<string, number>()
      for (const row of values)
        for (const symbol of row.matched) counts.set(symbol, (counts.get(symbol) ?? 0) + 1)
      return {
        name,
        values,
        hitCount: counts.size,
        sharedHits: [...counts.values()].filter((n) => n === cohorts.length).length,
        covered: values.every((v) => v.size > 0),
        passing: values.filter((v) => v.size && v.q <= 0.05).length,
        best: Math.min(...values.map((v) => v.q)),
      }
    })
    .sort((a, b) => b.passing - a.passing || a.best - b.best || a.name.localeCompare(b.name))

  // Compare the full eligible gene family, including IDs absent from Reactome.
  const ids = new Set(cohorts.flatMap((c) => [...c.genes.keys()]))
  const genes = [...ids]
    .map((name) => {
      const values = cohorts.map((c) => c.genes.get(name))
      const calls = values.map((g) => g && direction(g, design))
      const passing = calls.filter((d) => d === 'Higher' || d === 'Lower').length
      const status = calls.includes(undefined)
        ? 'Missing'
        : passing !== cohorts.length
          ? 'Below cutoff in one or more'
          : calls.every((d) => d === calls[0])
            ? 'Same direction'
            : 'Mixed directions'
      return {
        name,
        values,
        passing,
        status,
        minimum: Math.min(...values.map((v) => (v ? Math.abs(v.effect) : 0))),
      }
    })
    .sort((a, b) => b.passing - a.passing || b.minimum - a.minimum || a.name.localeCompare(b.name))
  const shared = genes.filter((g) => g.passing === cohorts.length)
  return {
    design,
    cohorts,
    background,
    paths,
    genes,
    shared,
    covered: paths.filter((r) => r.covered).length,
    enriched: paths.filter((r) => r.passing === cohorts.length),
    tested: genes.filter((g) => g.status !== 'Missing').length,
    consistent: shared.filter((g) => g.status === 'Same direction').length,
  }
}
export type Comparison = ReturnType<typeof compareExpression>

export function comparisonCSV(c: Comparison, gene: boolean) {
  const headers = gene
    ? ['log2 FC', 'Raw p', 'Adjusted p', 'Call']
    : ['Mapped size', 'Overlap', 'Upper tail p', 'BH adjusted p']
  const columns = [
    gene ? 'Gene' : 'Pathway',
    'Passing cohorts',
    ...(gene ? ['Direction among shared hits'] : ['Mapped in all', 'Hits in any', 'Hits in all']),
    ...c.cohorts.flatMap((s) => headers.map((h) => s.label + ' ' + h)),
  ]
  return csvDownload(gene ? c.genes.length : c.paths.length, (start, end) => {
    const rows = gene
      ? c.genes
          .slice(start, end)
          .map((r) => [
            r.name,
            r.passing,
            r.status,
            ...r.values.flatMap((v) =>
              v
                ? [v.effect, v.p, v.adjusted, direction(v, c.design)]
                : [null, null, null, 'Missing'],
            ),
          ])
      : c.paths
          .slice(start, end)
          .map((r) => [
            r.name,
            r.passing,
            r.covered ? 'Yes' : 'No',
            r.hitCount,
            r.sharedHits,
            ...r.values.flatMap((v) => [v.size, v.matched.length, v.p, v.q]),
          ])
    if (!start) rows.unshift(columns)
    return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
  })
}
