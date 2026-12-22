import type { StoragePlan } from './storageSummary'

export function wantsInvestigation(goal: string) {
  return /\b(?:investigate|confound(?:ers?|ing)|missing[- ]data sensitivity|sensitivity analys(?:is|es)|alternative explanations?|subgroup (?:analysis|differences?)|interaction (?:with|by))\b/i.test(
    goal,
  )
}

// Parse only explicit outcome/exposure questions. The profiler resolves actual columns.
export function investigationQuestion(
  input: string,
  format: string,
  key?: string,
  sheet?: string,
): StoragePlan | undefined {
  if (!wantsInvestigation(input) || format === 'hdf5') return
  let q = input
    .replace(/,? (?:in|using|from|across|with|for) DATA\b/i, '')
    .replace(/^investigate (?:whether|if) (.+?) is /i, 'is $1 ')
    .replace(/^investigate (?:if )?/i, '')
  const group = q.match(
    /(?:[,?.;]? (?:(?:and|with) )?(?:(?:check|investigate|compare|test|examine|explore) (?:for )?)?(?:subgroup (?:differences?|analysis|effects?) (?:by|across|for)|subgroups? by|(?:an? )?interaction (?:with|by)|stratified by) )([\w .-]+)$/i,
  )
  if (group) q = q.slice(0, group.index).trim()
  const subgroup = group?.[1].trim()
  const suggestAdjust =
    !!subgroup &&
    /\bconfound(?:ing|ers?)\b/i.test(q) &&
    !/\b(?:adjust(?:ed|ing)? for|controlling for|accounting for)\b/i.test(q)
  const suggestGroup = !subgroup && /\bsubgroup (?:differences?|analysis|effects?)\b/i.test(q)
  q = q
    .replace(
      /[,.?;]? (?:and )?(?:(?:check|assess|investigate|examine|explore|test|consider|include) (?:for )?)?(?:(?:potential )?confound(?:ing|ers?)|missing[- ]data(?: sensitivity)?|sensitivity analys(?:is|es)|alternative explanations?|subgroup (?:differences?|analysis|effects?))(?:(?:,? (?:and )?)(?:missing[- ]data(?: sensitivity)?|alternative explanations?|subgroup (?:differences?|analysis|effects?)))*$/i,
      '',
    )
    .trim()
  const parts = q.split(
    /[,?.;]? (?:and )?(?:adjust(?:ed|ing)? for|controlling for|accounting for|controlling for the effects of) /i,
  )
  if (parts.length > 2) return
  const match = parts[0].match(
    /^(?:is (.+?) (?:associated with|related to|linked to)|(?:the )?(?:association|relationship) between (.+?) and|regress (.+?) on|does (.+?) differ by|compare (.+?) by) (.+)$/i,
  )
  if (!match) return
  const field = match.slice(1, 6).find(Boolean)!.trim()
  const exposure = match[6].trim()
  const adjust = parts[1]?.split(/,\s*(?:and )?|\s+(?:and|\+)\s+/i).map((v) => v.trim()) ?? []
  const predictors = [
    exposure,
    ...adjust.filter((v) => !subgroup || v.toLowerCase() !== subgroup.toLowerCase()),
    ...(subgroup ? [subgroup] : []),
  ]
  const cols = [field, ...predictors]
  if (
    predictors.length > 5 ||
    cols.some(
      (c) => !/^[\p{L}\p{N}_ .()%:/-]{1,100}$/u.test(c) || /\bDATA\b/.test(c) || c === key,
    ) ||
    new Set(cols.map((c) => c.toLowerCase())).size !== cols.length
  )
    throw Error(
      'Name a numeric outcome, one exposure and up to four distinct adjustment fields including the subgroup.',
    )
  return {
    format,
    field,
    predictors,
    key,
    sheet,
    method: 'investigation',
    discover: 'resolve',
    subgroup,
    suggestGroup,
    suggestAdjust,
  }
}
