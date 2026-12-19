import type { Field } from './dataPlans'
import type { PythonPlan } from './pythonDraft'

// Only propose the fixed, one-sample percentile method for the supported
// confidence level. Keep group comparisons and custom designs with the planner.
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
  if (
    !match ||
    /\b(?:slope|regression|effect|correlation|odds|and|by|vs|versus|between|across|paired|adjusted|change|difference|ratio|weighted|stratified|clustered|with|for|only|excluding|where|using|without|from|in|per|then|bootstrap|seed|resamples|interval|ci|mean|median)\b|[%<>=;,]/.test(
      match[2],
    )
  )
    return
  return { statistic: match[1] === 'median' ? 'median' : 'mean', measurement: match[2] }
}

export function bootstrapDraft(question: string, fields: Field[]): PythonPlan | undefined {
  const request = bootstrapRequest(question)
  if (!request) return
  const normalize = (name: string) => name.trim().toLowerCase().replace(/[ _]+/g, ' ')
  const candidates = fields.filter((f) => normalize(f.label) === normalize(request.measurement))
  return {
    operation: request.statistic === 'median' ? 'bootstrap_median' : 'bootstrap_mean',
    x: candidates.length === 1 && candidates[0].kind === 'number' ? candidates[0].id : '',
    y: null,
    missing: 'common',
  }
}
