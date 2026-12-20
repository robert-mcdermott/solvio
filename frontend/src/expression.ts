import { samplePrefix } from './samplePrefix.ts'
import { parseTable, type Dataset } from './dataset.ts'
import { isMissing } from './descriptive.ts'
import { csvCell } from './csv.ts'
import {
  adjustP,
  average,
  twoSidedT,
  variance,
  variancePrior,
  type Correction,
} from './expressionStats.ts'

function syntheticMatrix() {
  // Fixed teaching values. Only the first few rows use familiar gene symbols.
  let state = 7917
  const random = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return (state + 0.5) / 4294967296
  }
  const normal = () => Math.sqrt(-2 * Math.log(random())) * Math.cos(2 * Math.PI * random())
  const symbols = [
    'KRT5',
    'ESR1',
    'KRT14',
    'GATA3',
    'KRT17',
    'FOXA1',
    'EGFR',
    'PGR',
    'KRT6A',
    'BCL2',
    'CDH3',
    'KRT18',
  ]
  const rows = [
    'Gene,' +
      Array.from({ length: 12 }, (_, j) => (j < 6 ? 'Luminal_' : 'Basal_') + ((j % 6) + 1)).join(
        ',',
      ),
  ]
  for (let i = 0; i < 600; i++) {
    const base = 5 + random() * 5,
      sd = 0.22 + 0.55 * random()
    const effect = (i % 2 ? -1 : 1) * (i < 12 ? 3.6 - i * 0.14 : i < 92 ? 0.7 + random() * 1.65 : 0)
    const gene = symbols[i] ?? 'SIM' + String(i + 1).padStart(4, '0')
    rows.push(
      [
        gene,
        ...Array.from({ length: 12 }, (_, j) =>
          (base + (j < 6 ? 0 : effect) + normal() * sd).toFixed(3),
        ),
      ].join(','),
    )
  }
  return rows.join('\n') + '\n'
}
export const expressionExample = syntheticMatrix()
export const wantsExpression = (s: string) =>
  /\b(volcano[ -]?plots?|differential (?:gene )?expression|differentially expressed(?: genes)?)\b/i.test(
    s,
  ) || /^\/expression\b/i.test(s.trim())
export type Plan = {
  method: 'moderated' | 'welch' | 'import'
  gene: number
  effect: number
  p: number
  reference: number[]
  comparison: number[]
  baseline: string
  contrast: string
  correction: Correction
}
export type Filters = { alpha: number; minimum: number }
export type Gene = {
  row: number
  name: string
  effect: number
  p: number
  adjusted: number
  means: number[]
  t: number | null
  df: number | null
}
type Skipped = { row: number; name: string; reason: string }
const clean = (s: string) => s.toLowerCase().replace(/[\s_.-]/g, '')
const adjustedHeader = (name: string) =>
  /adj|fdr|qval|bonferroni|corrected|^q$|^bh$|benjamini|log10/.test(
    clean(name).replace('unadjusted', '').replace('uncorrected', ''),
  )
export function isExample(table: Dataset) {
  if (table.rows.length !== 600 || table.columns.length !== 13) return false
  const demo = parseTable(expressionExample, ',')
  return (
    JSON.stringify(table.columns) === JSON.stringify(demo.columns) &&
    JSON.stringify(table.rows) === JSON.stringify(demo.rows)
  )
}
export function initialExpression(table: Dataset): Plan {
  const unique = (aliases: string[]) => {
    const found = table.columns.flatMap((c, i) => (aliases.includes(clean(c)) ? [i] : []))
    return found.length === 1 ? found[0] : -1
  }
  const demo = isExample(table)
  const effect = unique(['logfc', 'log2foldchange', 'log2fc', 'lfc', 'log2fold'])
  const p = unique(['p', 'pvalue', 'pval', 'rawp', 'rawpvalue', 'unadjustedp', 'unadjustedpvalue'])
  return {
    method: effect !== -1 || p !== -1 ? 'import' : 'moderated',
    gene: unique([
      'gene',
      'geneid',
      'genesymbol',
      'symbol',
      'ensembl',
      'ensemblid',
      'ensemblgeneid',
      'feature',
      'featureid',
      'id',
    ]),
    effect,
    p,
    reference: demo ? [1, 2, 3, 4, 5, 6] : [],
    comparison: demo ? [7, 8, 9, 10, 11, 12] : [],
    baseline: demo ? 'Luminal' : '',
    contrast: demo ? 'Basal-like' : '',
    correction: 'BH',
  }
}
// Only assign explicitly named sample sets. Raw imports and ambiguous headers
// require manual review. A directed contrast never implies consent to run.
export function expressionDraft(table: Dataset, question: string): { plan: Plan; message?: string } {
  const plan = initialExpression(table)
  if (!question || plan.method === 'import' || isExample(table)) return { plan }
  const q = question
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/[?.!]$/, '')
  const request = q.match(
    /^(?:(?:can|could|would) you )?(?:please )?(?:make|create|plot|show|generate|run|compare|draw|perform) (?:me )?(?:a |the )?(?:volcano[ -]?plot|differential (?:gene )?expression)(?: (?:for|in|of|between))?[: ]+(.+)$/i,
  )
  if (!request || !/\b(?:vs|versus|against|compared to|compared with)\b/i.test(request[1]))
    return { plan }
  const manual = {
    plan,
    message:
      'Choose both sample sets below. I could not match two complete, distinct groups with at least three numbered samples each.',
  }
  const labels = request[1].split(/ (?:vs\.?|versus|against|compared to|compared with) /i)
  if (
    labels.length !== 2 ||
    labels.some(
      (label) =>
        label.length > 32 ||
        /\b(?:paired|excluding|without|only|adjusted|not|and|or)\b/i.test(label),
    )
  )
    return manual
  function resolve(label: string) {
    const prefixes = table.columns.map(samplePrefix)
    const indices = prefixes.flatMap((prefix, i) =>
      prefix?.replace(/[._ -]$/, '').toLowerCase() === label.toLowerCase() ? [i] : [],
    )
    if (
      indices.length < 3 ||
      indices.includes(plan.gene) ||
      new Set(indices.map((i) => prefixes[i])).size !== 1 ||
      new Set(indices.map((i) => Number(table.columns[i].slice(prefixes[i]!.length)))).size !==
        indices.length
    )
      return
    return indices
  }
  const [contrast, baseline] = labels
  const comparison = resolve(contrast),
    reference = resolve(baseline)
  if (!comparison || !reference || comparison[0] === reference[0]) return manual
  return {
    plan: { ...plan, comparison, reference, contrast, baseline },
    message:
      'Proposed from column names · ' +
      contrast +
      ' minus ' +
      baseline +
      '. Check the assignments and confirm that these are independent samples.',
  }
}

const printable = (s: string, n: number) =>
  typeof s === 'string' &&
  !!s.trim() &&
  s.length <= n &&
  !/[\p{Cc}\p{Cf}\p{Cs}\uFFFE\uFFFF]/u.test(s)
export function planProblem(table: Dataset, plan: Plan) {
  const idx = (n: number) => Number.isInteger(n) && n >= 0 && n < table.columns.length
  if (
    !plan ||
    !['moderated', 'welch', 'import'].includes(plan.method) ||
    !['BH', 'Bonferroni'].includes(plan.correction)
  )
    return 'Choose a valid analysis and correction.'
  if (!idx(plan.gene)) return 'Choose a unique gene identifier column.'
  const { reference: a, comparison: b } = plan
  if (!Array.isArray(a) || !Array.isArray(b) || a.length + b.length > 100)
    return 'Invalid sample selection.'
  if ([...a, ...b].some((i) => !idx(i)) || [plan.effect, plan.p].some((i) => i !== -1 && !idx(i)))
    return 'Invalid column mapping.'
  const selected = plan.method === 'import' ? [plan.effect, plan.p] : [...a, ...b]
  if (
    selected.some((i) => !idx(i)) ||
    new Set([plan.gene, ...selected]).size !== selected.length + 1
  )
    return 'Choose distinct columns for all fields.'
  if (plan.method === 'import') {
    if (adjustedHeader(table.columns[plan.p]))
      return 'Choose unadjusted p-values. Correcting adjusted values again would change the test family.'
  } else if (a.length < 3 || b.length < 3)
    return 'Assign at least three independent biological samples to each group.'
  if (
    !printable(plan.baseline, 32) ||
    !printable(plan.contrast, 32) ||
    plan.baseline.trim().toLowerCase() === plan.contrast.trim().toLowerCase()
  )
    return 'Give the reference and comparison distinct names.'
}
// Preserve round-trip precision from statistical software. Reject underflow
// on input and keep expression values in a range safe for squaring.
function decimal(raw: string, kind: 'expression' | 'p') {
  if (raw.length > 64 || !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(raw)) return null
  const n = Number(raw)
  if (!Number.isFinite(n) || (n === 0 && /[1-9]/.test(raw.split(/[eE]/)[0]))) return null
  if (kind === 'p') return n >= 0 && n <= 1 ? n : null
  return n === 0 || (Math.abs(n) >= 1e-100 && Math.abs(n) <= 1e100) ? n : null
}

export function analyzeExpression(table: Dataset, plan: Plan) {
  const error = planProblem(table, plan)
  if (error) throw Error(error)
  const names = new Map<string, number>()
  const genes: Gene[] = [],
    skipped: Skipped[] = []
  const variances: number[][] = []
  const columns = [...plan.reference, ...plan.comparison]
  let integersOnly = true
  for (const [i, r] of table.rows.entries()) {
    const name = r[plan.gene],
      row = i + 1
    if (!printable(name, 120) || isMissing(name, 'common'))
      throw Error('Data row ' + row + ' needs a gene identifier of 1–120 characters.')
    if (names.has(name))
      throw Error(
        'Repeated gene ID in rows ' + names.get(name) + ' and ' + row + '. Use unique feature IDs.',
      )
    names.set(name, row)
    if (plan.method === 'import') {
      if (isMissing(r[plan.p], 'common')) {
        skipped.push({ name, row, reason: 'No raw p-value' })
        continue
      }
      const p = decimal(r[plan.p], 'p'),
        effect = decimal(r[plan.effect], 'expression')
      if (p === null || effect === null)
        throw Error(
          'Check data row ' +
            row +
            '. Each tested gene needs a finite log₂ fold change and a raw p-value from 0 to 1.',
        )
      genes.push({ row, name, effect, p, adjusted: 1, t: null, df: null, means: [] })
      continue
    }
    const values: number[] = []
    for (const j of columns) {
      if (isMissing(r[j], 'common')) continue
      const x = decimal(r[j], 'expression')
      if (x === null)
        throw Error(
          'Invalid expression at data row ' +
            row +
            ', column ' +
            (j + 1) +
            '. Check decimal values.',
        )
      values.push(x)
    }
    if (values.length !== columns.length) {
      skipped.push({ row, name, reason: 'Incomplete expression' })
      continue
    }
    if (values.some((x) => x < 0 || !Number.isInteger(x))) integersOnly = false
    const a = values.slice(0, plan.reference.length),
      b = values.slice(a.length)
    const va = variance(a),
      vb = variance(b)
    if ((Math.max(...a) === Math.min(...a) && Math.max(...b) === Math.min(...b)) || va + vb === 0) {
      skipped.push({ row, name, reason: 'No within-group variation' })
      continue
    }
    const means = [average(a), average(b)]
    genes.push({
      row,
      name,
      means,
      effect: means[1] - means[0],
      p: 1,
      adjusted: 1,
      t: null,
      df: null,
    })
    variances.push([va, vb])
  }
  if (plan.method !== 'import' && integersOnly)
    throw Error(
      'All selected measurements look like nonnegative counts. Supply continuous normalized log₂ expression or a complete results table.',
    )
  if (!genes.length)
    throw Error('No testable genes remain. Check the measurements or raw p-values.')
  let prior: ReturnType<typeof variancePrior> | null = null
  if (plan.method !== 'import') {
    const n = plan.reference.length,
      m = plan.comparison.length,
      df = n + m - 2
    const pooled = variances.map(([a, b]) => ((n - 1) * a + (m - 1) * b) / df)
    if (plan.method === 'moderated') prior = variancePrior(pooled, df)
    genes.forEach((g, i) => {
      let se2: number
      if (prior) {
        const post =
          prior.df === null
            ? prior.scale
            : (df * pooled[i] + prior.df * prior.scale) / (df + prior.df)
        se2 = post * (1 / n + 1 / m)
        g.df = Math.min(df * genes.length, df + (prior.df ?? Infinity))
      } else {
        const a = variances[i][0] / n,
          b = variances[i][1] / m
        se2 = a + b
        g.df = 1 / ((a / se2) ** 2 / (n - 1) + (b / se2) ** 2 / (m - 1))
      }
      g.t = g.effect / Math.sqrt(se2)
      g.p = twoSidedT(g.t, g.df)
    })
  }
  // Adjust the entire eligible family once. Display filters never enter this computation.
  const adjusted = adjustP(
    genes.map((g) => g.p),
    plan.correction,
  )
  genes.forEach((g, i) => (g.adjusted = adjusted[i]))
  genes.sort(
    (a, b) =>
      a.adjusted - b.adjusted ||
      a.p - b.p ||
      Math.abs(b.effect) - Math.abs(a.effect) ||
      a.row - b.row,
  )
  return { plan, genes, skipped, prior, synthetic: isExample(table), sha256: table.sha256 }
}
export type ExpressionReport = ReturnType<typeof analyzeExpression>
export function direction(g: Pick<Gene, 'effect' | 'adjusted'>, f: Filters) {
  return g.adjusted <= f.alpha && Math.abs(g.effect) >= f.minimum && g.effect !== 0
    ? g.effect > 0
      ? 'Higher'
      : 'Lower'
    : 'Other'
}
export function validFilters(f: Filters) {
  return (
    Number.isFinite(f?.alpha) &&
    f.alpha > 0 &&
    f.alpha <= 1 &&
    Number.isFinite(f.minimum) &&
    f.minimum >= 0
  )
}
export function expressionCSV(report: ExpressionReport, filters: Filters) {
  const { plan, genes, skipped } = report
  const meta = [
    plan.contrast,
    plan.baseline,
    plan.method,
    plan.correction,
    filters.alpha,
    filters.minimum,
    genes.length,
    report.synthetic ? 'Synthetic' : '',
    report.sha256,
  ]
  return (
    [
      [
        'Gene',
        'Row',
        'log2FC',
        'Raw P',
        'Adjusted P',
        'Screen',
        'Reference mean',
        'Comparison mean',
        't',
        'df',
        'Exclusion',
        'Comparison',
        'Reference',
        'Method',
        'Correction',
        'Alpha',
        'Min absolute log2FC',
        'Tests',
        'Example',
        'Input SHA-256',
      ],
      ...genes.map((g) => [
        g.name,
        g.row,
        g.effect,
        g.p,
        g.adjusted,
        direction(g, filters),
        g.means[0] ?? null,
        g.means[1] ?? null,
        g.t,
        g.df,
        '',
        ...meta,
      ]),
      ...skipped.map((g) => [
        g.name,
        g.row,
        null,
        null,
        null,
        'Excluded',
        null,
        null,
        null,
        null,
        g.reason,
        ...meta,
      ]),
    ]
      .map((row) => row.map(csvCell).join(','))
      .join('\r\n') + '\r\n'
  )
}
export function runRecord(report: ExpressionReport, filters: Filters) {
  const counts = { Higher: 0, Lower: 0, Other: 0 }
  for (const g of report.genes) counts[direction(g, filters)]++
  return {
    schema: 'solvio.expression.v1',
    sha256: report.sha256,
    synthetic: report.synthetic,
    plan: report.plan,
    filters,
    counts,
    tested: report.genes.length,
    excluded: report.skipped.length,
  }
}
export function reopenExpression(table: Dataset, text: string) {
  if (text.length > 16384) throw Error('Choose an expression run JSON up to 16 KiB.')
  const raw = JSON.parse(text)
  if (!table.sha256 || raw?.sha256 !== table.sha256)
    throw Error('The input fingerprint differs or is unavailable. Choose the original file.')
  if (!validFilters(raw.filters) || !raw.plan) throw Error('Invalid threshold settings.')
  const { method, gene, effect, p, reference, comparison, baseline, contrast, correction } =
    raw.plan
  const plan = { method, gene, effect, p, reference, comparison, baseline, contrast, correction }
  const { alpha, minimum } = raw.filters
  const filters = { alpha, minimum }
  const rebuilt = runRecord(analyzeExpression(table, plan), filters)
  if (JSON.stringify(rebuilt) !== JSON.stringify(raw))
    throw Error('The saved run or its summary differs. Use the original JSON.')
  return { plan, filters }
}
