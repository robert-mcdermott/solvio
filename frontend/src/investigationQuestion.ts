import type { StoragePlan } from './storageSummary'

export function wantsInvestigation(goal: string) {
  return (
    (/\b(?:adjust(?:ed|ing)? for|controlling for|accounting for)\b/i.test(goal) &&
      /\b(?:is .+? (?:associated with|related to|linked to)|does .+? predict)\b/i.test(goal)) ||
    /\b(?:diagnostics|logistic|binary outcome|survival|cox|time[- ]to[- ]event|longitudinal|repeated (?:measures?|measurements?|visits|observations)|event (?:indicator|column)|cluster(?:ed)? by|investigate|confound(?:ers?|ing)|missing[- ]data sensitivity|sensitivity analys(?:is|es)|alternative explanations?|subgroup (?:analysis|differences?)|interaction (?:with|by))\b/i.test(
      goal,
    )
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
    .replace(
      /[,?.;]? (?:and )?(?:check|include|show|run|with) (?:the )?(?:model )?diagnostics$/i,
      '',
    )
    .replace(/^investigate (?:whether|if) (.+?) is /i, 'is $1 ')
    .replace(/^investigate (?:if )?/i, '')
    .replace(/^how does (.+?) change (?:over|with|by) /i, 'is $1 associated with ')
  const event = q.match(
    /(?:,? (?:with|using|where|and) )(?:the )?event(?: indicator| column)?(?: is| of| =)? ([\w.-]+)(?=[,? ]|$)/i,
  )
  const participant = q.match(
    /,? (?:with |using |and )?(?:repeated (?:visits|measurements?|measures?|observations) (?:per|by|within|for)|cluster(?:ed)? by|participant (?:id|identifier)(?: is| =)?|grouped by) ([\w.-]+)(?=[,? ]|$)/i,
  )
  const survival = !!event || /\b(?:cox|survival|time[- ]to[- ]event)\b/i.test(q)
  const repeated =
    !!participant ||
    /\b(?:longitudinal|repeated (?:measures?|measurements?|visits|observations))\b/i.test(q)
  const logistic = /\b(?:logistic|binary outcome)\b/i.test(q)
  if ([survival, repeated, logistic].filter(Boolean).length > 1)
    throw Error(
      'Combined clustered, binary and survival models are unsupported. Specify one study design.',
    )
  const family = survival ? 'cox' : repeated ? 'repeated' : logistic ? 'logistic' : undefined
  if (event) q = q.replace(event[0], '')
  if (participant) q = q.replace(participant[0], '')
  q = q
    .replace(
      /^(?:fit|run) (?:an? )?(?:logistic regression|cox (?:proportional hazards )?(?:model|regression)|longitudinal model) (?:of|for) /i,
      'regress ',
    )
    .replace(
      /^(?:investigate |analy[sz]e )?(?:survival|time[- ]to[- ]event) (?:using|with|for) (.+?) (?:by|on) /i,
      'compare $1 by ',
    )
    .replace(/^(?:the )?(?:binary outcome|repeated measurements? of|longitudinal) /i, '')
    .replace(/^is (?:the )?(?:binary outcome|longitudinal) /i, 'is ')
    .replace(
      /^does (.+?) predict (.+?)(?=,? (?:adjust|controlling)|$)/i,
      'is $2 associated with $1',
    )
    .replace(
      /,? (?:with |accounting for )?repeated (?:visits|measurements?|measures?|observations)$/i,
      '',
    )
    .trim()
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
  const cols = [
    field,
    ...predictors,
    ...(event ? [event[1]] : []),
    ...(participant ? [participant[1]] : []),
  ]
  if (
    predictors.length > 5 ||
    cols.some(
      (c) => !/^[\p{L}\p{N}_ .()%:/-]{1,100}$/u.test(c) || /\bDATA\b/.test(c) || c === key,
    ) ||
    new Set(cols.map((c) => c.toLowerCase())).size !== cols.length
  )
    throw Error(
      'Name an outcome, one exposure and up to four distinct adjustment fields including the subgroup.',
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
    family,
    event: event?.[1],
    participant: participant?.[1],
    simpleAssociation:
      !/\b(?:investigate|diagnostic|confound|missing|sensitivity|alternative|subgroup|interaction|predict)\w*\b/i.test(
        input,
      ),
    suggestGroup,
    suggestAdjust,
  }
}
