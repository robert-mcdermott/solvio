import { calculateForChat, chatCalculationGoal } from './chatCalculation.ts'
import { recalculate } from './chatReplay.ts'
import type { Dataset } from './dataset.ts'
import { scopeOf, UncoveredRequest } from './requestMatch.ts'

// The closest built-in result, to show beside an answer from generated code.
export type BuiltInReference = {
  method: string
  name: string
  // Words of the question that this result leaves out.
  missing: string[]
  value: number
  low?: number
  high?: number
  p?: number
  null: number
}

const position = (key: string) => Number(key.slice(1)) - 1

// Nothing here may stop the question, so any doubt means no reference.
export async function builtInReference(
  table: Dataset,
  question: string,
): Promise<BuiltInReference | undefined> {
  try {
    if (!table.sha256 || !chatCalculationGoal(question)) return
    let missing: string[] = []
    const found = await calculateForChat(table, question).catch((e) => {
      if (!(e instanceof UncoveredRequest)) throw e
      missing = e.parts
      return calculateForChat(table, question, undefined, undefined, [], missing)
    })
    const settings = found?.run?.settings
    const label = settings && scopeOf(table, settings)?.label
    if (!settings || !label || missing.length > 12) return
    const base = {
      method: (label[0].toUpperCase() + label.slice(1)).slice(0, 200),
      missing: missing.map((part) => part.slice(0, 80)),
    }
    const result = recalculate(table, settings, true)
    if (result.kind === 'table' && 'groups' in result.report) {
      const effect = 'effect' in result.report ? result.report.effect : null
      const [reference, target] = result.report.groups.filter((g) => g.value !== null)
      if (!effect || !settings || settings.kind !== 'table') return
      const outcome = table.columns[position(settings.plan.x)]
      return {
        ...base,
        name: `${target.value} minus ${reference.value} in mean ${outcome}`.slice(0, 200),
        value: effect.difference,
        low: effect.lower,
        high: effect.upper,
        p: effect.p,
        null: 0,
      }
    }
    if (result.kind === 'table' && 'pearson' in result.report) {
      const { pearson } = result.report
      return pearson === null ? undefined : { ...base, name: 'Pearson r', value: pearson, null: 0 }
    }
    if (result.kind === 'regression') {
      const { figure } = result
      const report = result.report as {
        terms?: { estimate: number; lower: number; upper: number; p?: number }[]
      }
      if (!figure || !report.terms) return
      const { estimate, lower, upper, p } = report.terms[0]
      const odds = !!figure.odds
      return {
        ...base,
        name: ((odds ? 'odds ratio for ' : 'coefficient of ') + figure.exposure).slice(0, 200),
        value: estimate,
        low: lower,
        high: upper,
        p,
        null: odds ? 1 : 0,
      }
    }
  } catch {
    return
  }
}
