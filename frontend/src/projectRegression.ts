import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import { id } from './dataPlans.ts'
import { eventFor } from './regressionPlan.ts'
import type { Execution } from './libraryWorkflow.ts'

function destination(choice?: string): Execution {
  return choice?.startsWith('remote') ? 'remote' : choice?.startsWith('local') ? 'local' : 'auto'
}

export function regressionFollowup(text: string): Execution | undefined {
  const match =
    /^(?:please |now )?(?:check (?:the )?robustness|test competing explanations|run follow[ -]up analyses|verify (?:this |these results |it )?(?:in|with|using) (?:R and Python|Python and R))(?: (?:on|in|using|with) (?:a |the )?(local (?:runner|container)|remote (?:agent|worker|runner)|project runner|shared runner))?[.!?]?$/i.exec(
      text.trim(),
    )
  if (match) return destination(match[1]?.toLowerCase())
}

// Three columns require at least two delimiters and a newline per row.
// Check coverage before downloading any project file that could exceed 10,000 rows.
// Require every requested column to resolve. Never silently drop a modifier.
export function projectRegression(goal: string, bytes = 0) {
  if (goal.length > 1500) return
  const storage = /\b(?:directly )?from storage\b/i.test(goal)
  if (storage) goal = goal.replace(/ (?:directly )?from storage\b/i, '')
  if (
    /\b(?:only|private|not|never|without|don't|don’t|avoid|exclude|filter|browser|local only|paired|repeated|survival|subgroup|within|among|where|weighted|except|offline|slurm|from storage)\b/i.test(
      goal,
    )
  )
    return
  const target =
    /(?:[.?,]?\s+)(?:(?:run|verify|check)(?: it)? )?(?:on|in|using|with) (?:a |the )?(local (?:runner|container)|remote (?:agent|worker|runner)|project runner|shared runner)[.!?]?$/i
  const choice = goal.match(target)?.[1].toLowerCase()
  const execution = destination(choice)
  const question = goal.replace(target, '')
  const engine =
    /[.?,]?\s+(?:and )?(?:(?:verify|check|run|investigate)(?: it| the results?)? )?(?:with|in|using) (?:R and Python|Python and R)[.!?]?$/i
  const follow =
    /[.?,]?\s+(?:and )?(?:test competing explanations|check robustness|run follow[ -]up analyses)[.!?]?$/i
  if (bytes < 30000 && !storage && !choice && !engine.test(question) && !follow.test(question))
    return
  const body = question
    .replace(engine, '')
    .replace(follow, '')
    .replace(/[.?!]+$/, '')
    .replace(/^(?:please |can you |could you )?(?:using |in |from )?this table,? /i, '')
    .replace(/ (?:in|using|from|on) this table$/i, '')
    .replace(/^(?:please )?(?:investigate |check )?(?:whether |how |if )?/i, '')
  const match =
    /^(?:is |does |model |regress )?(.+?) (is associated with|associated with|changes? with|tracks?|varies with|vary with|as a function of|on|predicts?) (.+?),? (?:after )?(?:adjusting|adjusted|controlling) for (.+)$/i.exec(
      body,
    )
  if (!match) return
  const [, first, verb, second, adjust] = match
  const roles = [
    ...(/^predict/i.test(verb) ? [second, first] : [first, second]),
    ...adjust.split(/\s*,\s*(?:and )?| and /i),
  ]
  if (
    roles.length > 6 ||
    !roles.every(
      (s) =>
        /^[\p{L}\p{N}_. ()%-]{1,60}$/u.test(s) &&
        !/\b(?:this table|and|or|remote|run|verify|check|runner|pipeline)\b/i.test(s),
    )
  )
    return
  return { roles, execution, ...(storage ? { storage: true } : {}) }
}

export function projectRoles(table: Dataset, roles: string[]) {
  const columns = profile(table, 'common')
  const [first, ...rest] = roles.map((label) => {
    const found = columns.filter((c) => c.name.toLowerCase() === label.toLowerCase())
    if (found.length !== 1)
      throw Error('Could not identify “' + label + '”. Use the exact column heading.')
    return found[0]
  })
  if (new Set([first, ...rest].map((c) => c.index)).size !== roles.length)
    throw Error('Choose different columns for the outcome, exposure and adjustments.')
  const [exposure, ...adjust] = rest.map((c) => id(c.index))
  return { outcome: id(first.index), exposure, adjust, ...eventFor(first) }
}
