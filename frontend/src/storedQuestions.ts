import { investigationQuestion } from './investigationQuestion.ts'
import type { StoragePlan } from './storageSummary'

export function formatOf(name: string) {
  return /\.(h5|hdf|hdf5)$/i.test(name)
    ? 'hdf5'
    : name.match(/\.(xlsx|parquet|(?:csv|tsv)(?:\.gz)?)$/i)?.[1].toLowerCase()
}

export function worksheet(goal: string) {
  let sheet: string | undefined
  const question = goal
    .replace(
      /\b(?:(?:on|from|in|using) (?:the )?)?(?:worksheet|sheet) (?:"([^"]+)"|'([^']+)'|([\w.-]+))(?=[\s,?!]|$)/i,
      (_, a, b, c) => {
        sheet = (a || b || c).replace(/\.$/, '')
        return ''
      },
    )
    .replace(/\s+,/g, ',')
    .replace(/\s+/g, ' ')
    .trim()
  return { question, sheet }
}

export function modelPlan(names: string[], goal: string): StoragePlan | undefined {
  if (!names.length) return
  const format = formatOf(names[0])
  if (!format || names.length > 2 || !names.every(formatOf)) return
  const pair = names.length === 2
  if (
    /\b(?:docker|python|nextflow|slurm|browser|local only|instead|not|except|weighted|paired|spearman|subset|where|filter|among|exclude|without (?!downloading))\b/i.test(
      goal,
    )
  )
    return
  const { question, sheet } = worksheet(goal.replace(/[.!?]+$/, ''))
  let q = question
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
    .replace(/^(?:use podman to |in podman,? |from storage,? )/i, '')
    .replace(
      / (?:in podman|using podman|from storage|on the server|without downloading(?: it)?)$/i,
      '',
    )
    .replace(
      /[?.,!]? (?:and )?(?:give me|write|generate|create|include|prepare|produce|make) (?:a |an )?(?:(?:research|integrated|reproducible|brief|short) )?report$/i,
      '',
    )
    .replace(
      /(?:[?.,!]? (?:and )?(?:show|include|make|draw) (?:a |the )?(?:plot|figure|chart))$/i,
      '',
    )
  let key: string | undefined
  if (pair) {
    const match = q.match(
      /\bthis table(?:,? (?:and|with|to|&) |, )this table,? (?:(?:join(?:ed|ing)?|match(?:ed|ing)?|merg(?:e|ed|ing)) )?(?:on|by|using) (?:the (?:shared )?key )?([\w.-]+)/i,
    )
    const files = match ?? q.match(/\bthis table(?:,? (?:and|with|to|&) |, )this table\b/i)
    if (!files) return
    key = match?.[1]
    q = q.replace(files[0], 'DATA')
  } else q = q.replace('this table', 'DATA')
  q = q
    .replace(
      /^(?:(?:join|merge|match|using|from|in|with|use) )?DATA(?:,? (?:and |then |and then |to )?|[,:] )/i,
      '',
    )
    .replace(/,? (?:in|using|from|across|with|for) DATA$/i, '')
    .replace(
      /^(?:find|show|calculate|compute) (?:me )?the (?:linear )?correlation /i,
      'correlation ',
    )
    .trim()
  const tabular = !names.some((n) => formatOf(n) === 'hdf5')
  if (sheet && !names.some((n) => formatOf(n) === 'xlsx'))
    throw Error('Only Excel workbooks support sheet names.')
  if (
    tabular &&
    /^(?:(?:explore|analy[sz]e|profile|link|join|match|compare) DATA|(?:what (?:can|could|should) (?:we|i|you) (?:study|analy[sz]e|compare)|(?:suggest|recommend) (?:an? )?(?:statistical )?analys(?:is|es)|(?:what|which) analyses (?:are possible|make sense))(?: DATA)?|how (?:do|can) DATA (?:connect|relate|match|be linked))$/i.test(
      q,
    )
  )
    return { format, field: null, discover: 'explore', key, sheet }
  const investigation = tabular && investigationQuestion(q, format, key, sheet)
  if (investigation) return investigation
  if (/\b(?:logistic|cox|survival|repeated measures?|longitudinal)\b/i.test(q)) return
  let method: StoragePlan['method']
  let association = false
  let matches = q.match(
    /^(?:compare (?:the mean of |mean )?(.+?) (?:by|between|across)|does (.+?) differ by) (.+)$/i,
  )
  let field = '',
    predictors: string[] = []
  if (matches) {
    method = 'groups'
    field = matches[1] || matches[2]
    predictors = [matches[3]]
  } else if (
    tabular &&
    (matches = q.match(
      /^(?:is (.+?) (?:associated|related|linked) (?:with|to)|(?:what is |explore |investigate )?(?:the )?(?:association|relationship) between (.+?) and) (.+)$/i,
    ))
  ) {
    field = matches[1] || matches[2]
    predictors = matches[3].split(
      /,?\s+(?:adjust(?:ed|ing)? for|controlling for)\s+|,\s*|\s*\+\s*/i,
    )
    if (predictors.length > 1) {
      if (!/\b(?:adjust(?:ed|ing)? for|controlling for)\b/i.test(matches[3])) return
      predictors = predictors.flatMap((c, i) => (i ? c.split(/\s+and\s+/i) : [c]))
      method = 'regression'
    } else association = true
  } else if ((matches = q.match(/^(?:is |does )?(.+?) (?:correlate|correlated) with (.+)$/i))) {
    method = 'correlation'
    field = matches[1]
    predictors = [matches[2]]
  } else if (
    (matches = q.match(
      /^(?:correlate |(?:what is |calculate |compute |show )?(?:the )?(?:pearson )?correlation (?:between |of )?)(.+?) (?:with|and|vs) (.+)$/i,
    ))
  ) {
    method = 'correlation'
    field = matches[1]
    predictors = [matches[2]]
  } else if (
    (matches = q.match(
      /^(?:regress|(?:fit|run) (?:a )?(?:linear )?regression (?:of|for)) (.+?) (?:on|against) (.+)$/i,
    ))
  ) {
    method = 'regression'
    field = matches[1]
    predictors = matches[2].split(
      /,?\s+(?:adjust(?:ed|ing)? for|controlling for|and)\s+|,\s*|\s*\+\s*/i,
    )
  } else return
  const clean = (name: string) => name.trim().replace(/^["'\x60]|["'\x60]$/g, '')
  field = clean(field)
  predictors = predictors.map(clean)
  const cols = [field, ...predictors]
  if (
    cols.some(
      (c) => !/^[\p{L}\p{N}_ .()%:/-]{1,100}$/u.test(c) || /\b(?:DATA|this table)\b/.test(c),
    ) ||
    predictors.length > 5 ||
    new Set(cols).size !== cols.length ||
    (key && cols.includes(key))
  )
    throw Error(
      'Choose distinct fields and up to five numeric predictors. Keep the join key separate.',
    )
  if (pair && names.some((n) => formatOf(n) === 'hdf5'))
    throw Error('Join two tables with a shared key. HDF5 vectors are supported within one file.')
  const plan = { format, field, method, predictors, key, sheet }
  if (association) return { ...plan, discover: 'association' }
  if ((pair && !key) || (!sheet && names.some((n) => formatOf(n) === 'xlsx')))
    return { ...plan, discover: 'resolve' }
  return plan
}
