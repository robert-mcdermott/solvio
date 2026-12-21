import { id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import { eventFor, maxAdjust, regressionFields, type RegressionPlan } from './regressionPlan.ts'

type Scale = 'odds' | 'difference'
export type ModelChange = {
  action: 'add' | 'remove' | 'outcome'
  fields: string
  scale?: Scale
}

// Only discard a complete presentation request that the figure actually satisfies.
export function modelChange(q: string): ModelChange | undefined {
  const output = q.match(
    /(?:,? (?:and |then )?|[?.] )(?:show|give|report|plot|graph|draw)(?: me)? (?:the |an? )?(?:adjusted )?(odds[ -]ratios?|(?:mean )?difference|result|estimate|effect|plot|figure|chart)(?: plot| chart| figure)?(?: with (?:a )?(?:95% )?(?:ci|confidence intervals?))?$/,
  )
  const scale = output?.[1].startsWith('odds')
    ? 'odds'
    : output?.[1].endsWith('difference')
      ? 'difference'
      : undefined
  const request = q
    .slice(0, output?.index)
    .replace(/^(?:now |then )/, '')
    .replace(
      /^(?:what (?:happens )?if|does (?:that|this|it|the (?:result|estimate|difference)) change if) we /,
      '',
    )
    .replace(
      /^(?:does|how does) (?:this|that|it|the (?:result|estimate|difference)) change (?:after|when) /,
      '',
    )
    .replace(/^also /, '')
    .replace(/ and (?:plot|graph) (?:it|the results)$/, '')
  const adjustment = request.match(
    /^(?:adjust(?:ing| (?:it|this|the model))? for|control(?:ling)? for|account(?:ing)? for|refit (?:adding|with|without)|add(?= .+ to the model$)|remove(?= .+ from the model$)) (.{1,300})$/,
  )
  if (adjustment) {
    const fields = adjustment[1].replace(/ (?:to|from) the model$/, '').replace(/^both /, '')
    return { action: /^(?:refit without|remove) /.test(request) ? 'remove' : 'add', fields, scale }
  }
  const outcome =
    request.match(/^use (.{1,100}) as (?:my |the |our )?(?:new )?outcome(?: instead)?$/) ??
    request.match(/^(?:change|switch) (?:the )?outcome to (.{1,100})$/)
  if (outcome) return { action: 'outcome', fields: outcome[1], scale }
}

// Resolve only against the verified input. Never guess a covariate from a near
// match, silently skip a field, or reinterpret a column containing a separator.
export function reviseModel(table: Dataset, plan: RegressionPlan, change: ModelChange) {
  const cols = profile(table, 'common')
  const eligible = regressionFields(cols)
  const key = (v: string) => v.toLowerCase().replace(/[ _]+/g, ' ').trim()
  const { fields, action, scale } = change
  const names =
    action === 'outcome' ? [fields] : fields.split(/\s*,\s*(?:and )?|\s*\+\s*|\s+(?:and|plus)\s+/)
  if (names.length > maxAdjust)
    throw Error('Use up to four adjustment columns. No variables were dropped.')
  if (names.length > 1 && cols.some((c) => key(c.name) === key(fields)))
    throw Error(
      'The list also matches a single column. Use a different separator to distinguish them.',
    )
  const keys = names.map((name) => {
    if (action === 'remove' && name === 'the last covariate' && plan.adjust.length)
      return plan.adjust.at(-1)!
    const matches = cols.filter((c) => key(c.name) === key(name))
    if (matches.length !== 1 || !eligible.includes(matches[0])) {
      const options = eligible.filter((c) => {
        const k = id(c.index)
        return (
          k !== plan.outcome &&
          k !== plan.exposure &&
          plan.adjust.includes(k) === (action === 'remove')
        )
      })
      throw Error(
        'Cannot use “' +
          name +
          '”. Choose an eligible column by its exact name.' +
          (options.length
            ? ' Available columns include ' +
              options
                .slice(0, 8)
                .map((c) => c.name)
                .join(', ') +
              '.'
            : ''),
      )
    }
    return id(matches[0].index)
  })
  if (
    new Set(keys).size !== keys.length ||
    keys.some((k) => k === plan.outcome || k === plan.exposure)
  )
    throw Error('Choose distinct columns. Leave out the current outcome and primary predictor.')
  let next = plan
  if (action === 'outcome') {
    const outcome = keys[0]
    if (plan.adjust.includes(outcome))
      throw Error('That column is already an adjustment. Remove it before changing the outcome.')
    const column = cols[index(outcome)]
    const event = eventFor(column)
    if (column.distinct === 2 && event.event === undefined)
      throw Error('The event is ambiguous. Reopen the model and select the event level.')
    next = {
      exposure: plan.exposure,
      adjust: plan.adjust,
      outcome,
      ...event,
      ...(plan.investigation ? { investigation: true, patterns: plan.patterns, refine: plan.refine } : {}),
    }
  } else {
    if (action === 'remove' && keys.some((k) => !plan.adjust.includes(k)))
      throw Error('Only current adjustment columns can be removed.')
    const adjust =
      action === 'remove'
        ? plan.adjust.filter((k) => !keys.includes(k))
        : [...new Set([...plan.adjust, ...keys])]
    if (adjust.length === plan.adjust.length) throw Error('These columns are already in the model.')
    if (adjust.length > maxAdjust)
      throw Error('The model would exceed four adjustments. Remove a covariate first.')
    next = { ...plan, adjust }
  }
  if (scale === 'odds' && next.event === undefined)
    throw Error('Odds ratios need a two-level outcome. No model was changed.')
  if (scale === 'difference' && next.event !== undefined)
    throw Error(
      'A logistic model estimates odds ratios. Choose a continuous outcome for mean differences.',
    )
  if (!next.adjust.length && next.investigation)
    throw Error(
      'The comparison needs at least one adjustment. Choose Unadjusted in the saved plot for the unadjusted fit on the same rows.',
    )
  if (!next.adjust.length && next.event === undefined)
    throw Error(
      'This linear model needs an adjustment. The current plot includes the unadjusted estimate on the same rows.',
    )
  return next
}
