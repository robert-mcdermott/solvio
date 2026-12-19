import type { Field } from './dataPlans'
import type { PythonPlan } from './pythonDraft'

// Require an explicit direction for paired changes. Never discard a filter,
// alternate interval method or custom resampling request to fit the template.
export function bootstrapRequest(question: string) {
  if (question.length > 2000) return
  const q = question
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/[?.!]+$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/, '')
    .replace(
      / (?:from|using|in|on) (?:my|our|this|the) (?:uploaded |attached )?(?:csv|tsv|table|dataset|spreadsheet|data)$/,
      '',
    )
  const interval =
    '(?:95(?: ?%| percent) )?(?:percentile )?(?:bootstrap )?(?:confidence interval|ci|interval)'
  const stat = '(?:the )?(mean|median|average) (?:of |for )?(.+)'
  const verb =
    '(?:calculate|estimate|compute|give me|show me|find|plot|report|generate|run) (?:a |the )?'
  if (!/\bbootstrap\b|\b95(?: ?%| percent) (?:confidence interval|ci)\b/.test(q)) return
  const match =
    q.match(new RegExp('^' + verb + interval + ' for ' + stat + '$')) ??
    q.match(new RegExp('^' + verb + stat + ' (?:with|and) (?:a |the |its )?' + interval + '$')) ??
    q.match(new RegExp('^bootstrap ' + stat + '$'))
  if (!match) return
  const unsupported = (text: string) =>
    /\b(?:slope|regression|effect|correlation|odds|and|by|vs|versus|between|across|paired|adjusted|change|difference|ratio|weighted|stratified|clustered|with|for|only|excluding|where|using|without|from|in|per|then|bootstrap|seed|resamples|interval|ci|mean|median|to|minus|among|afterwards|percent|subgroup)\b|[%<>=;,]/.test(
      text,
    )
  const pair = /^(?:paired |within[- ](?:person|participant) )?change from (.+?) to (.+)$/.exec(
    match[2],
  )
  if (pair) {
    const [, before, after] = pair
    if (match[1] === 'median' || unsupported(before) || unsupported(after) || before === after)
      return
    return { statistic: 'mean paired change', measurement: before, after }
  }
  if (unsupported(match[2])) return
  return { statistic: match[1] === 'median' ? 'median' : 'mean', measurement: match[2] }
}

export function bootstrapDraft(question: string, fields: Field[]): PythonPlan | undefined {
  const request = bootstrapRequest(question)
  if (!request) return
  const normalize = (name: string) => name.trim().toLowerCase().replace(/[ _]+/g, ' ')
  function resolve(label: string) {
    const candidates = fields.filter((f) => normalize(f.label) === normalize(label))
    return candidates.length === 1 && candidates[0].kind === 'number' ? candidates[0].id : ''
  }
  const x = resolve(request.measurement)
  if (request.after) {
    const y = resolve(request.after)
    return { operation: 'paired_change', x, y: y === x ? '' : y, missing: 'common' }
  }
  return {
    operation: request.statistic === 'median' ? 'bootstrap_median' : 'bootstrap_mean',
    x,
    y: null,
    missing: 'common',
  }
}
