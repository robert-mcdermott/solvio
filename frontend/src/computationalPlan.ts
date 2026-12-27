import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, reproduce, type Settings } from './chatReplay.ts'
import { columnKind, id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile, sum } from './descriptive.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { eventFor, regressionInput, unmatchedTerms, type RegressionPlan } from './regressionPlan.ts'
import { requireCoverage, scopeOf, withCoverage } from './requestMatch.ts'
import type { Snapshot } from './resultSummary.ts'
import { independentRisk } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'

export type Field = { id: string; label: string; kind: 'continuous' | 'binary' | 'category' }
type Method = 'groups' | 'curve' | 'linear' | 'logistic'
type Diagnostic = 'incomplete' | 'reversal' | 'influence' | 'curvature' | 'sparse'
type Check = 'retain' | 'compare' | 'curvature' | 'interactions'
export type ComputationTrace = {
  method: Method
  diagnostics: Diagnostic[]
  action: Check | 'automatic' | 'unavailable' | 'unstable'
}
type Selection = { method: Method; outcome: string; exposure: string; adjust: string[] }
type Request =
  | { question: string; target: 'computation'; columns: Field[] }
  | {
      question: string
      target: 'refinement'
      family: 'linear' | 'logistic'
      diagnostics: Diagnostic[]
      options: Check[]
    }

export function planningGoal(text: string) {
  const q = text.trim()
  if (
    !q ||
    q.length > 2000 ||
    q.startsWith('/') ||
    /\b(?:r|log\d*|sqrt|transform\w*|spline\w*|random effects?|multilevel|pearson|spearman|correlation|t[- ]test|poisson|fisher|chi[- ]square\w*|if|within|(?:in|for) (?:women|men|adults|children)|visits?|threshold\w*)\b/i.test(
      q,
    ) ||
    /^(?:what is (?:an? )?|explain )(?:linear |logistic )?regression\b/i.test(q) ||
    /[<>=@]|\b(?:only|not|no|never|except|without|don['’]t|avoid|private|sensitive|confidential|local|offline|filter\w*|subset\w*|exclud\w*|among|where|restrict\w*|aged|older|younger|over \d+|under \d+|before|after treatment|paired|cluster\w*|longitudinal|repeated|matched|time[- ]to|survival|cox|hazard\w*|caus\w*|predict\w*|imput\w*|bootstrap|median|rank|weighted|stratif\w*|ANOVA|log[- ]transform\w*|literature|evidence|pubmed|papers?|python|rscript|slurm|docker|podman|pipeline|server|storage|code|scripts?|genom\w*|proteom\w*|validation|external|search|subgroup\w*)\b/i.test(
      q,
    )
  )
    return false
  return (
    /\b(?:choose|pick|select|decide|determine|suitable|appropriate|best|what|which|does|do|is|are|whether|explor\w*|investigat\w*|understand|assess|examine|test)\b/i.test(
      q,
    ) &&
    /\b(?:method|statistic\w*|analysis|approach|test|model|linked|relat\w*|connected|differ\w*|associat\w*|vary|varies|variation|track\w*|explain\w*|account\w*|adjust\w*|control\w*|goes up|go together|higher|lower|likely|odds|tend\w*)\b/i.test(
      q,
    )
  )
}

export function asksPlanner(q: string) {
  return (
    planningGoal(q) &&
    /\b(?:(?:choose|pick|select|decide)\b.{0,65}\b(?:analysis|test|method|approach|model|statistics)|(?:appropriate|suitable|best) (?:statistical )?(?:analysis|test|approach|method|model)|use (?:the )?ai)\b/i.test(
      q,
    )
  )
}

export function planningFields(table: Dataset): Field[] {
  const cols = profile(table, 'common')
  const risk = independentRisk(table, cols)
  if (risk) throw Error(risk)
  const fields: Field[] = []
  for (const c of cols) {
    if (
      privateColumn(c.name) ||
      /[\p{Cc}\p{Cf}@]|\b(?:address|email|name|identifier|phone|date|dob|zip|index|record|url)\b/iu.test(
        c.name.replace(/[_-]/g, ' '),
      ) ||
      c.name.length > 60 ||
      c.distinct < 2
    )
      continue
    const coded =
      /^(?:arm|group|treatment|cohort|condition|site|sex|stage|class|treatment arm|treatment group|study arm)$/i.test(
        c.name.replace(/[_-]/g, ' '),
      )
    const kind =
      c.distinct === 2 ? 'binary' : !coded && columnKind(c) === 'number' ? 'continuous' : 'category'
    if (kind === 'category' && c.distinct > 8) continue
    fields.push({ id: id(c.index), label: c.name, kind })
  }
  if (fields.length < 2)
    throw Error('Choose a table with at least two eligible measurements and independent rows.')
  return fields
}

const words = (s: string) =>
  ' ' +
  s
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim() +
  ' '
export function checkedSelection(
  raw: unknown,
  fields: Field[],
  question: string,
  table: Dataset,
): Extract<Settings, {kind:'exploratory'|'regression'}> {
  const invalid = () =>
    Error(
      'I could not match the full objective. Name one outcome, one predictor and any adjustment columns. No result was saved.',
    )
  if (
    !raw ||
    typeof raw !== 'object' ||
    Object.keys(raw).sort().join() !== 'adjust,exposure,method,outcome'
  )
    throw invalid()
  const { method, outcome, exposure, adjust } = raw as Selection
  if (
    !Array.isArray(adjust) ||
    adjust.length > 4 ||
    !['groups', 'curve', 'linear', 'logistic'].includes(method)
  )
    throw invalid()
  const keys = [outcome, exposure, ...adjust]
  const columns = keys.map((k) => fields.find((f) => f.id === k))
  if (new Set(keys).size !== keys.length || columns.some((c) => !c)) throw invalid()
  const [response, predictor, ...covariates] = columns as Field[]
  const q = words(question)
  const label = (c: Field) => words(c.label.replace(/\s*\([^()]+\)$/, ''))
  const x = label(predictor),
    y = label(response)
  const a = q.indexOf(x),
    b = q.indexOf(y)
  // Reject explicit role reversals even when both columns are continuous.
  // Allow semantic mappings such as temperature to Temp.
  const reversed =
    a !== -1 &&
    b !== -1 &&
    (a < b
      ? /^(?:(?:is|are) )?(?:tracks?|varies (?:by|with)|differs? by|depends? on|associated with|linked to|related to|on)$/.test(
          q.slice(a + x.length, b).trim(),
        )
      : /^(?:explains?|influences?|accounts? for)$/.test(q.slice(b + y.length, a).trim()))
  const adjustment =
    /\b(?:adjust\w* (?:for|by)|control\w* for|account\w* for|with covariates?)\b/i.test(question)
  if (
    reversed ||
    (a === -1 && b === -1) ||
    adjustment !== !!adjust.length ||
    unmatchedTerms(
      question,
      covariates.map((c) => c.label),
    ) ||
    covariates.some((c) => !q.includes(label(c))) ||
    fields.some((f) => !keys.includes(f.id) && q.includes(words(f.label))) ||
    response.kind !== (method === 'logistic' ? 'binary' : 'continuous') ||
    (/\b(?:odds|logistic)\b/i.test(question) && method !== 'logistic') ||
    (/\b(?:interactions?|effect modification)\b/i.test(question) && !adjust.length) ||
    (/\b(?:non[- ]?linear\w*|curvature|quadratic)\b/i.test(question) &&
      !adjust.length &&
      method !== 'curve')
  )
    throw invalid()
  if (method === 'groups' || method === 'curve') {
    if (adjust.length || (method === 'curve') !== (predictor.kind === 'continuous')) throw invalid()
    return { kind: 'exploratory', plan: { outcome, predictor: exposure, method } }
  }
  if (
    predictor.kind === 'category' ||
    covariates.some((c) => c.kind === 'category') ||
    (method === 'linear' && !adjust.length)
  )
    throw invalid()
  const plan = { outcome, exposure, adjust, ...eventFor(profile(table, 'common')[index(outcome)]) }
  regressionInput(table, plan)
  return { kind: 'regression', plan }
}

// Only categorical diagnostic signals may leave the tab. Neither estimates nor
// observations can be sent to the model or supplied by it.
function diagnosticsFor(table: Dataset, plan: RegressionPlan, question: string) {
  const { values, selected, n } = regressionInput(table, plan)
  const [y, x, ...rest] = values
  const diagnostics: Diagnostic[] = []
  const binary = plan.event !== undefined
  const fit = binary ? logisticModel(y, [x, ...rest]) : linearModel(y, [x, ...rest])
  const full = fit.terms[0].estimate
  const pairs = table.rows.filter((row) =>
    selected.slice(0, 2).every((c) => !isMissing(row[c.index], 'common')),
  )
  if (pairs.length > n) diagnostics.push('incomplete')
  if (fit.cooks.some((v) => v > 4 / n)) diagnostics.push('influence')
  if (binary && Math.min(sum(y), n - sum(y)) < 10 * fit.terms.length) diagnostics.push('sparse')
  try {
    const base = binary ? logisticModel(y, [x]) : linearModel(y, [x])
    const neutral = binary ? 1 : 0
    if ((base.terms[0].estimate - neutral) * (full - neutral) < 0) diagnostics.push('reversal')
  } catch {
    /* An unstable crude fit provides no direction check. */
  }
  const canCurve = new Set(x).size >= 5 && n >= 30
  if (canCurve && 'residuals' in fit) {
    const center = sum(x) / n
    const xx = x.map((v) => (v - center) ** 2)
    const mean = sum(xx) / n
    const z = xx.map((v) => v - mean)
    const r = fit.residuals
    const scale = Math.sqrt(sum(z.map((v) => v * v)) * sum(r.map((v) => v * v)))
    if (scale > 0 && Math.abs(sum(z.map((v, i) => v * r[i]))) / scale >= 0.2)
      diagnostics.push('curvature')
  }
  const requestedCurve = /\b(?:non[- ]?linear\w*|curvature|quadratic)\b/i.test(question)
  const interaction = /\b(?:interactions?|effect modification)\b/i.test(question)
  const sparse = diagnostics.includes('sparse')
  if (
    (requestedCurve && (!canCurve || interaction || sparse)) ||
    (interaction && (n < 30 || sparse))
  )
    throw Error(
      'The requested pattern check needs a supported design and sufficient observations. Ask for a single additive model or one supported pattern.',
    )
  const options: Check[] = requestedCurve
    ? ['curvature']
    : interaction
      ? ['interactions']
      : ['retain', 'compare']
  if (!requestedCurve && !interaction && !sparse && diagnostics.includes('curvature'))
    options.push('curvature')
  return { diagnostics, options }
}

export async function calculate(table: Dataset, settings: Settings) {
  const { snapshot, figure, report } = recalculate(table, settings, true)
  if (!figure || !fitsChat(figure))
    throw Error('This figure cannot be saved in chat. Try fewer variables.')
  const run = await makeRecord({ input: table.sha256, settings, report })
  const result = { ...snapshot, figure, run }
  await reproduce(table, result)
  return result
}

// The words a researcher agreed to leave out. A reviewed selection is reused so
// the calculation cannot change between the notice and the result.
export type Accepted = { parts: string[]; selection?: unknown }

export async function planComputation(
  table: Dataset,
  question: string,
  ask: (request: Request) => Promise<unknown>,
  status: (s: string) => void,
  accepted?: Accepted,
): Promise<Snapshot> {
  if (!planningGoal(question) || !table.sha256)
    throw Error('Use a supported association question and an unchanged table.')
  const columns = planningFields(table)
  status('Choosing a method from the question and eligible columns…')
  const raw = accepted?.selection ?? (await ask({ target: 'computation', question, columns }))
  const settings = checkedSelection(raw, columns, question, table)
  const parts = requireCoverage(question, table, scopeOf(table, settings), accepted?.parts, raw)
  const trace: ComputationTrace = {
    method: (raw as Selection).method,
    action: 'automatic',
    diagnostics: [],
  }
  status('Calculating and checking the primary analysis in this browser…')
  let result = await calculate(table, settings)
  if (settings.kind === 'regression' && settings.plan.adjust.length) {
    const { diagnostics, options } = diagnosticsFor(table, settings.plan, question)
    trace.diagnostics = diagnostics
    status('Checking diagnostics and selecting a follow-up…')
    let choice: Check | undefined
    try {
      const response = await ask({
        target: 'refinement',
        family: settings.plan.event === undefined ? 'linear' : 'logistic',
        question,
        diagnostics,
        options,
      })
      const action = (response as { action: Check })?.action
      if (action && options.includes(action) && Object.keys(response as object).length === 1)
        choice = action
    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') throw e
      // Failure to select an optional diagnostic must not erase a checked primary fit.
    }
    trace.action = choice ?? 'unavailable'
    if (choice && choice !== 'retain') {
      const plan: RegressionPlan = { ...settings.plan, investigation: true }
      if (choice !== 'compare') plan.patterns = choice
      try {
        const next = await calculate(table, { kind: 'regression', plan })
        const primary = result.figure,
          refit = next.figure
        if (
          primary.kind !== 'regression' ||
          refit.kind !== 'regression' ||
          primary.n !== refit.n ||
          ['estimate', 'lower', 'upper'].some((key) => {
            const k = key as 'estimate' | 'lower' | 'upper'
            return primary.intervals[0][k] !== refit.intervals[0][k]
          })
        )
          throw Error('Primary estimate changed')
        result = next
      } catch {
        trace.action = 'unstable'
      }
    }
  }
  return withCoverage({ ...result, run: { ...result.run, planning: trace } }, parts)
}

export function planNotes(t: ComputationTrace) {
  const method = {
    linear: 'Adjusted linear regression',
    logistic: 'Logistic regression',
    curve: 'Linear and quadratic fits',
    groups: 'Welch group comparisons',
  }[t.method]
  const signal = {
    incomplete: 'missing adjustment values',
    reversal: 'a direction reversal after adjustment',
    influence: 'high Cook’s distance',
    curvature: 'a possible curved residual pattern',
    sparse: 'a small outcome class',
  }
  const action = {
    automatic:
      t.method === 'logistic'
        ? 'Checked binary event coding and fit diagnostics.'
        : 'Checked complete pairs and sensitivity to unusual observations.',
    compare: 'Compared adjustment sets and available pairs while retaining the primary model.',
    interactions: 'Checked exposure interactions while retaining the additive estimate.',
    curvature: 'Checked a quadratic exposure term while retaining the additive estimate.',
    retain: 'Kept the primary fit and its diagnostics.',
    unavailable: 'Follow-up selection was unavailable. Only the checked primary fit is shown.',
    unstable:
      'The extra check failed verification or was unstable. Only the checked primary fit is shown.',
  }[t.action]
  return (
    method +
    '. ' +
    (t.diagnostics.length
      ? 'Screening flagged ' + t.diagnostics.map((d) => signal[d]).join(', ') + '. '
      : '') +
    action
  )
}
