import type { StoragePlan } from './storageSummary'

// In "Does X increase the odds of Y?" the first variable is the exposure.
// Keep the same roles in the browser and in the stored-data runner.
export const exposureFirstOdds =
  /\bdoes (.+?) (?:increase|decrease|lower|raise|reduce|change|affect|predict) (?:the )?odds of (.+)$/i

// A site is a grouping field, never an automatic numeric adjustment.
const siteNoun = '(?:site|institution|hospital|cent(?:er|re)|clinic)'
const sitePhrase = [
  '(?:across|between|by|at each) (?:the )?' + siteNoun + 's?',
  siteNoun + '[- ]specific (?:effects?|estimates?)',
  'leave[- ]one[- ]' + siteNoun + '[- ]out(?: sensitivity)?(?: checks?| analysis)?',
  'cross[- ]institution(?:al)? validation',
].join('|')
const explainSites = new RegExp(
  '(?:^|[,?.;]? (?:and |then )?)' +
    '(?:why (?:do|did|might|would|are) (?:the |these |our )?' +
    siteNoun +
    's (?:disagree|differ|vary|different|so different)' +
    '|(?:explain|investigate|what (?:could )?(?:explain|explains|drives|causes)|could (?:case mix|missing(?:ness| data)|measurement differences) explain) (?:the |these )?(?:differences?|variation|disagreements?|heterogeneity) (?:across|between) (?:the |our )?' +
    siteNoun +
    's' +
    '|why (?:do|did|might) (?:the |our )?(?:effects|estimates|results|findings|outcomes) (?:differ|vary|disagree) (?:across|between) (?:the )?' +
    siteNoun +
    's' +
    '|which ' +
    siteNoun +
    ' (?:drives|drove|is driving|changes) (?:the |our )?(?:overall |pooled )?(?:result|estimate|association)s?(?: the most)?' +
    '|are (?:the )?measurements comparable across ' +
    siteNoun +
    's)[?.!]*$',
  'i',
)
const siteIntent = new RegExp('\\b(?:' + sitePhrase + ')\\b', 'i')
const siteSuffix = new RegExp(
  '(?:^|[,?.;]? )(?:(?:and|then) )?' +
    '(?:(?:do|check|show|test|compare|validate|investigate|assess|run|include|plot|look for) )?' +
    '(?:(?:the )?(?:this|it|these results|results|effects|estimates|consistency|heterogeneity|this association|association|consistently) )?' +
    '(?:' +
    sitePhrase +
    '|heterogeneity)$',
  'i',
)

export function siteRequest(input: string) {
  if (
    explainSites.test(input) &&
    !/\b(?:do not|don[’\x27]t|never|avoid|skip|without)\b/i.test(input)
  ) {
    const question = input.replace(explainSites, '').trim()
    return { question, site: undefined, explain: true }
  }
  if (!siteIntent.test(input)) return
  const explicit = input.match(/\busing (?:the )?(?:site column |column )?([\w.-]+)$/i)
  const base = explicit ? input.slice(0, explicit.index).trim() : input
  let q = base
    .replace(
      /,? across (?:sites|institutions|hospitals|centers|centres|clinics)(?=,? (?:after )?(?:adjust(?:ing|ed)?|controlling|accounting) for\b)/i,
      '',
    )
    .replace(/^across (?:sites|institutions|hospitals|centers|centres|clinics),? /i, '')
    .replace(
      /^(?:is|are) (?:this|that|the) (?:effect|result|association|findings?) (?:consistent|similar) /i,
      '',
    )
    .replace(
      /^(?:how consistent (?:is|are) (?:this|it|these|the (?:results?|findings?|association))|does (?:it|this|the effect) (?:hold(?: up)?|vary)) /i,
      '',
    )
    .replace(
      /^(?:how )?does (?:the )?association between (.+?) (?:vary|differ) across /i,
      'association between $1 across ',
    )
  // Allow a request for several checks without dropping arbitrary trailing filters.
  for (let n = 0; n < 3; n++) q = q.replace(siteSuffix, '').trim()
  if (q === base || /\b(?:do not|don[’']t|never|avoid|skip|without)\b/i.test(base)) return
  return { question: q, site: explicit?.[1] }
}

export function wantsInvestigation(goal: string) {
  return (
    siteIntent.test(goal) ||
    explainSites.test(goal) ||
    exposureFirstOdds.test(goal) ||
    /\b(?:predict|affect|associated with) time to\b/i.test(goal) ||
    (/\b(?:adjust(?:ed|ing)? for|controlling for|accounting for)\b/i.test(goal) &&
      /\b(?:is .+? (?:associated with|related to|linked to)|does .+? predict|how (?:much )?does .+? change (?:with|over))\b/i.test(
        goal,
      )) ||
    /\b(?:diagnostics|logistic|binary outcome|survival|cox|time[- ]to[- ]event|longitudinal|repeated (?:measures?|measurements?|visits|observations)|event (?:indicator|column)|cluster(?:ed)? by|investigate|confound(?:ers?|ing)|missing[- ]data sensitivity|sensitivity analys(?:is|es)|(?:alternative|competing) explanations?|subgroup (?:analysis|differences?)|interaction (?:with|by))\b/i.test(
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
  const clean = input
    .replace(/,? (?:in|using|from|across|with|for) DATA\b/i, '')
    .replace(
      /[,?.;]? (?:and |then )?(?:investigate|test|check|evaluate|explore|run|compare) (?:the )?(?:(?:competing|alternative) explanations|alternative (?:models|analyses)|which (?:results|conclusions) hold up)(?:,? (?:and |then )revise (?:the |our )?conclusions?)?$/i,
      '',
    )
  const sites = siteRequest(clean)
  let q = (sites?.question ?? clean)
    .replace(
      /[,?.;]? (?:and )?(?:check|include|show|run|with) (?:the )?(?:model )?diagnostics$/i,
      '',
    )
    .replace(/^investigate (?:whether|if) (.+?) is /i, 'is $1 ')
    .replace(/^investigate (?:if )?/i, '')
    .replace(/^how (?:much )?does (.+?) change (?:over|with|by) /i, 'is $1 associated with ')
    .replace(/\s+after (?=(?:adjusting|controlling|accounting) for\b)/i, ' ')
  const odds = q.match(exposureFirstOdds)
  if (odds?.index === 0) q = q.replace(exposureFirstOdds, 'does $1 predict $2')
  const event = q.match(
    /(?:,? (?:with|using|where|and) )(?:the )?event(?: indicator| column)?(?: is| of| =)? ([\w.-]+)(?=[,? ]|$)/i,
  )
  const participant = q.match(
    /,? (?:with |using |and )?(?:repeated (?:visits|measurements?|measures?|observations) (?:per|by|within|for)|cluster(?:ed)? by|participant (?:id|identifier)(?: is| =)?|grouped by) ([\w.-]+)(?=[,? ]|$)/i,
  )
  // A named event is not the duration. Resolve a unique duration from the schema.
  const timeTo = q.match(
    /^(?:does (.+?) (?:predict|affect) time to (.+?)|is time to (.+?) associated with (.+?))(?=,? (?:adjust(?:ed|ing)?|controlling|accounting) for\b|$)/i,
  )
  if (timeTo && event) throw Error('Name the event once and check the follow-up column.')
  const endpoint = timeTo ? (timeTo[2] ?? timeTo[3]) : event?.[1]
  if (timeTo) q = 'is time associated with ' + (timeTo[1] ?? timeTo[4]) + q.slice(timeTo[0].length)
  const survival = !!endpoint || /\b(?:cox|survival|time[- ]to[- ]event)\b/i.test(q)
  const repeated =
    !!participant ||
    /\b(?:longitudinal|repeated (?:measures?|measurements?|visits|observations))\b/i.test(q)
  const logistic = !!odds || /\b(?:logistic|binary outcome)\b/i.test(q)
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
      /^does (.+?) predict (.+?)(?=,? (?:adjust|controlling|accounting)|$)/i,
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
    ...(timeTo ? [] : [field]),
    ...predictors,
    ...(endpoint ? [endpoint] : []),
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
    field: timeTo ? null : field,
    predictors,
    key,
    sheet,
    method: 'investigation',
    discover: 'resolve',
    subgroup,
    family,
    event: endpoint,
    participant: participant?.[1],
    ...(sites ? { compareSites: true, site: sites.site } : {}),
    simpleAssociation:
      !sites &&
      !/\b(?:investigate|diagnostic|confound|missing|sensitivity|alternative|subgroup|interaction|predict|change|odds)\w*\b/i.test(
        input,
      ),
    suggestGroup,
    suggestAdjust,
  }
}
