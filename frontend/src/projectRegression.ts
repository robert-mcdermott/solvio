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
  return parseRegression(goal, bytes, false)
}

function parseRegression(goal: string, bytes: number, allowPair: boolean) {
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
  const adjustment = /,? (?:after )?(?:adjusting|adjusted|controlling) for (.+)$/i.exec(body)
  if (!adjustment && !allowPair) return
  const match =
    /^(?:is |does |model |regress )?(.+?) (is associated with|associated with|changes? with|tracks?|varies with|vary with|as a function of|on|predicts?) (.+)$/i.exec(
      adjustment ? body.slice(0, adjustment.index) : body,
    )
  if (!match) return
  const [, first, verb, second] = match
  const roles = [
    ...(/^predict/i.test(verb) ? [second, first] : [first, second]),
    ...(adjustment ? adjustment[1].split(/\s*,\s*(?:and )?| and /i) : []),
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

// A comparison preserves the order of the references and never joins participants.
export function streamingRoles(goal: string, sizes: number[], force = false) {
  if (goal.length > 1500 || sizes.length < 1 || sizes.length > 2) return
  const explicit = /\b(?:streaming|stream the data|in batches)\b/i.test(goal)
  const large = Math.max(...sizes) > 1024 ** 2
  if (!explicit && !force && !large) return
  if (
    /\b(?:merge|join|pool|combine|paired|logistic|binary|repeated|remote|runner|podman|docker|slurm|browser|python|odds|risk|hazard|robust|weighted|without|do not|exclude|only|subgroup|interaction|within|stratified|matched|verify|bootstrap|impute|sensitivity|conditional|subset|residual|filter|R)\b/i.test(
      goal,
    )
  )
    return
  const body = goal
    .replace(/(?:using )?(?:streaming(?: analysis)?|stream the data|in batches)[,:]?\s*/i, '')
    .replace(/\s+([.?!]|$)/g, '$1')
    .replace(
      /[.?!]?\s*(?:and )?(?:compare (?:the )?(?:cohorts|results)|(?:include|produce|generate) (?:a )?(?:plot|report)(?: and (?:a )?report)?)[.?!]?$/i,
      '',
    )
    .replace(/\bthis table(?:,?\s*(?:and|vs\.?|versus|with|,)\s*this table)?/gi, 'this table')
    .replace(/^(?:across|using|in|from|compare) this table[,:]?\s+/i, '')
    .replace(
      /\s+(?:across|between|in|using|from|on) this table(?=[?,.!]| (?:after |adjusting |controlling )|$)/i,
      '',
    )
    .replace(/[.?!]+$/, '')
    .trim()
  if (/this table/i.test(body)) return
  const adjusted = projectRegression(body, 30000)
  if (adjusted?.execution === 'auto') {
    // Keep the independent Python/R route where its limits permit. The coverage
    // endpoint can still request a streaming review before any file download.
    if (!explicit && !force && sizes.length === 1 && sizes[0] <= 64 * 1024 ** 2) return
    return adjusted.roles
  }
  const correlation =
    /^(?:(?:what is|compare|calculate|show) (?:the )?(?:pearson )?correlations? between|correlate) ([\w.%-]+) (?:and|with) ([\w.%-]+)$/i.exec(
      body,
    )
  if (correlation) return [correlation[2], correlation[1]]
  if (
    /\b(?:adjust|adjusting|adjusted|controlling|control|and|or|for|with covariates)\b/i.test(body)
  )
    return
  return parseRegression(body, 30000, true)?.roles
}

// Require explicit endpoint roles. A column with two observed values could also be
// an arm or a censoring indicator, so never infer its meaning from cardinality.
export function clinicalStream(goal: string, sizes: number[]) {
  if (goal.length > 1000 || !sizes.length || sizes.length > 3) return
  goal = goal.replace(
    /\b(?:multiply )?impute missing (?:scores|outcomes)\b/i,
    'use multiple imputation',
  )
  if (
    /\b(?:never|do not|don't|only|without|exclude|merge|join|pool|filter|subgroup|weighted|matched|paired|competing|verify|python|R|browser|local|remote|container|agent|bootstrap|impute)\b/i.test(
      goal,
    )
  )
    return
  if (sizes.length === 3) {
    // File order defines training, calibration and confirmation. Never silently
    // drop an unrelated third input, or accept a requested alternative order.
    goal = goal
      .replace(/\bthis table\s*,\s*this table(?:\s*,\s*(?:and )?| and )this table\b/i, 'this table')
      .replace(
        /[,.;? ]+(?:and |then )?(?:test|validate|check|evaluate) (?:the |a |any )?(?:proposed |locked )?(?:corrections?|recalibration|corrected model)(?: on| in| against) (?:this table|the third cohort)[.?!]?$/i,
        '',
      )
      .replace(
        /[,.;? ]+(?:and |then )?(?:try|test|propose|validate|evaluate) (?:a |the |any )?(?:corrections?|recalibration)[.?!]?$/i,
        '',
      )
  }
  const explicit = /\b(?:in batches|streaming|stream)\b/i.test(goal)
  const body = goal
    .replace(/(?:using )?\b(?:in batches|streaming(?: analysis)?|stream)\b[,:]?/i, '')
    .replace(/\bthis table(?:,?\s*(?:and|vs\.?|versus|with|,)\s*this table)?/gi, 'this table')
    .replace(/^(?:(?:across|using|in|from) )?this table[,:]?\s+/i, '')
    .replace(/\b(?:across|in|using|from|on) this table\b/i, '')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[.?!]+$/, '')
    .replace(/^(?:please |can you |could you )/i, '')
    .trim()
  const trajectory = trajectoryRequest(body, sizes.length)
  if (trajectory || sizes.length === 3) return trajectory
  const model = endpointModel(body)
  if (model) return model
  if (!explicit && Math.max(...sizes) <= 1024 ** 2) return
  if (/\b(?:cox|hazard|mixed)\b/i.test(body)) return
  const binary =
    /^(?:compare|model|analy[sz]e|estimate) (?:the )?(?:binary (?:outcome )?|odds of )?([\w.%-]+)(?: rates?| risks?)? by ([\w.%-]+)(?:,? (?:after )?(?:adjusting|adjusted|controlling) for ([\w.%-]+)(?:(?:, | and )([\w.%-]+))?)?$/i.exec(
      body,
    )
  if (binary && /\b(?:binary|odds of|rates?|risks?)\b/i.test(body))
    return { kind: 'binary' as const, roles: binary.slice(1).filter(Boolean) }
  const logit =
    /^(?:does )?([\w.%-]+) predict(?:s)? (?:the )?binary (?:outcome )?([\w.%-]+)(?:,? (?:after )?(?:adjusting|adjusted|controlling) for ([\w.%-]+)(?:(?:, | and )([\w.%-]+))?)?$/i.exec(
      body,
    )
  if (logit)
    return {
      kind: 'binary' as const,
      roles: [logit[2], logit[1], ...logit.slice(3).filter(Boolean)],
    }
  const survival =
    /^(?:plot|compare|analy[sz]e|estimate|show) (?:kaplan[-– ]meier )?survival(?: curves?)?(?: by ([\w.%-]+))? (?:using|with) (?:time )?([\w.%-]+) (?:and|with) (?:event )?([\w.%-]+)(?: by ([\w.%-]+))?$/i.exec(
      body,
    )
  if (survival && !(survival[1] && survival[4]))
    return {
      kind: 'survival' as const,
      roles: [survival[2], survival[3], survival[1] || survival[4]].filter(Boolean),
    }
  const longitudinal =
    /^(?:how does|model|estimate|analy[sz]e|plot) (?:longitudinal )?([\w.%-]+)(?: change| trajectories)? over ([\w.%-]+) (?:for each|by|per|within) (?:(?:participant|patient|subject) )?([\w.%-]+)$/i.exec(
      body,
    )
  if (longitudinal) return { kind: 'longitudinal' as const, roles: longitudinal.slice(1) }
}

// Keep grouping and adjustment choices explicit. In an outcomes request, the
// coordinator resolves endpoint roles from the pinned headers before review.
function endpointModel(body: string) {
  const question = body.replace(
    /[,.]? (?:and )?(?:write|prepare|produce|create|give me|include|generate) (?:a |one )?(?:(?:unified|integrated|scientific|single) )*report(?: in chat)?$/i,
    '',
  )
  const adjust =
    /,? (?:after )?(?:adjusting|adjusted|controlling|adjust|control) for ([\w.%-]+)(?:(?:, | and )([\w.%-]+))?$/i.exec(
      question,
    )
  const cov = adjust?.slice(1).filter(Boolean) ?? []
  const main = (adjust ? question.slice(0, adjust.index) : question)
    .replace(
      /^(?:how )?do (?:the )?((?:clinical )?(?:outcomes|endpoints)) (?:differ|vary|compare) (?:by|across|between) /i,
      'Compare $1 by ',
    )
    .replace(/\bby (?:the )?(?:treatment )?arms$/i, 'by arm')
    .replace(
      /^(?:how )?does ([\w.%-]+) (?:affect|predict|relate to) (?:the )?((?:clinical )?(?:outcomes|endpoints))$/i,
      'Compare $2 by $1',
    )
    .replace(/\b(response,? survival), and /i, '$1 and ')
    .replace(
      /^how does ([\w.%-]+) change over ([\w.%-]+) by ([\w.%-]+) (?:within|for each) (?:participant |patient |subject )?([\w.%-]+)$/i,
      'Model $1 over $2 within $4 by $3',
    )
  const multi =
    /^(?:compare|investigate|analy[sz]e|evaluate|model|assess) (?:the )?(?:(?:all|multiple|clinical|all clinical) )?(?:outcomes|endpoints|response,? survival and (?:repeated measures|longitudinal (?:scores|outcomes)))(?: (?:by|across) ([\w.%-]+))?$/i.exec(
      main,
    )
  if (multi) return { kind: 'outcomes' as const, roles: [multi[1] || 'arm', ...cov] }
  const cox =
    /^(?:(?:fit|run|use) (?:a )?cox(?: proportional hazards?)?(?: model| regression)?(?: for survival)?|(?:compare|model|analy[sz]e|estimate|assess) survival)(?: by ([\w.%-]+))? (?:using|with) (?:time )?([\w.%-]+) (?:and|with) (?:event )?([\w.%-]+)(?: by ([\w.%-]+))?$/i.exec(
      main,
    )
  if (cox && (cov.length || /\bcox\b/i.test(main)) && !!cox[1] !== !!cox[4])
    return { kind: 'cox' as const, roles: [cox[2], cox[3], cox[1] || cox[4], ...cov] }
  const mixed =
    /^(?:(?:fit|run|use) (?:a )?(?:linear )?(?:mixed(?:[- ]effects?)?|random[- ]intercept) model for |(?:compare|model|analy[sz]e) (?:longitudinal )?)([\w.%-]+)(?: change| trajectories)? over ([\w.%-]+) (?:for each|by|per|within) (?:(?:participant|patient|subject) )?([\w.%-]+)(?: (?:by|across|between) ([\w.%-]+))?(?: with (?:a )?random intercept)?$/i.exec(
      main,
    )
  if (mixed && (mixed[4] || (!cov.length && /\b(?:mixed|random)\b/i.test(main))))
    return { kind: 'mixed' as const, roles: [...mixed.slice(1).filter(Boolean), ...cov] }
}

// Extract supported modifiers independently. Unconsumed restrictions must
// never silently disappear from a proposed analysis.
function trajectoryRequest(body: string, files: number) {
  let query = body.toLowerCase().replace(/\s+([,.?!])/g, '$1')
  const review =
    /[,.;? ]+(?:and |then ){0,2}(?:please )?(?:with |using |try |use |include |check |run |compare |fit )?(?:(?:flexible |natural (?:cubic )?|cubic )?splines?(?: trajectories)?|multiple imputation(?: for missing (?:outcomes|visits))?|participant[- ]level (?:cross[- ]validation|cv)|cross[- ]validat(?:e|ion) by (?:participant|patient|subject))$/
  const transfer =
    /[,.;? ]+(?:and |then )?(?:investigate|explain|check|see) (?:why|whether|if) (?:the )?(?:findings|results|trajectories|model) (?:(?:fail to |fails to |do not |does not )?generali[sz]e[s]?|hold[s]? up)(?: (?:across cohorts|in the second cohort))?$/
  const explicit =
    /\b(?:splines?|multiple imputation|cross[- ]validat\w*|participant[- ]level cv|random[- ]slopes?|non[- ]?linear|quadratic|missing (?:data|visits?)|dropout|individual (?:rates|slopes)|participant-specific slopes?)\b/.test(
      query,
    )
  const validating = /\b(?:validat\w*|replicat\w*|holds? up|generali[sz]e[s]?)\b/.test(
    query.replace(/cross[- ]validat\w*/g, ''),
  )
  if (validating && files < 2) return
  if (
    !validating &&
    /\b(?:within|for each|per) (?:participant |patient |subject )?[\w.%-]+$/i.test(query) &&
    !explicit
  )
    return
  query = query
    .replace(/^(?:please |can you |could you )/, '')
    .replace(
      /^(?:fit|use|model) (?:a )?(?:natural (?:cubic )?|flexible |cubic )?splines?(?: model)? (?:for|of|to) /,
      'model ',
    )
    .replace(
      /^(?:plot|show|graph) (?:me )?(?:how )?([\w.%-]+) (?:changes? )?over time/,
      'model $1 over time',
    )
    .replace(
      /^is (?:the )?change in ([\w.%-]+) over time (?:different|similar)/,
      'model $1 over time',
    )
    .replace(
      /^(?:how )?do (?:the )?(?:treatment )?arms differ in ([\w.%-]+) over time/,
      'model $1 over time by arm',
    )
    .replace(
      /[,?.; ]+(?:and |then )?(?:validate|replicate|test|check)(?: (?:it|the model|the results|the findings|whether (?:it|they) (?:holds? up|replicates?)))? (?:on|against|in|using) (?:this table|the second cohort)$/,
      '',
    )
    .replace(
      /[,?.; ]+(?:and )?(?:write|produce|give me|include|generate) (?:a |one )?(?:unified |scientific )?report$/,
      '',
    )
    .replace(
      /^(?:fit|run|use) (?:a )?(?:(?:linear |nonlinear )?mixed(?:[- ]effects?)?|random[- ]slope) model for /,
      'model ',
    )
    .replace(
      /^(?:explore|compare|model|investigate|analy[sz]e) (?:the )?(?:non[- ]?linear |longitudinal )?trajectories (?:of|for) /,
      'model ',
    )
    .replace(
      /^(?:do|does|how (?:do|does)) ([\w.%-]+) (?:change|evolve|vary)(?: differently)? over time/,
      'model $1 over time',
    )
    .replace(/^(?:how )?(?:do|does) ([\w.%-]+) trajectories (?:differ|vary)/, 'model $1 over time')
    .replace(
      /^(?:how )?(?:do|does) ([\w.%-]+) (?:change|evolve|vary)(?: differently)? over /,
      'model $1 over ',
    )
    .replace(transfer, '')
    .replace(/(?:between|across|by) (?:the )?(?:treatment )?arms\b/, 'by arm')
    .replace(/\b(?:between|across) ([\w.%-]+)\b/, 'by $1')
    .replace(/ by ([\w.%-]+) over time/, ' over time by $1')
    .replace(/ over time by (?:the )?groups?\b/, ' over time by group')
    .replace(/^(?:can you |please )/, '')
  const cov: string[] = []
  for (let i = 0; i < 10; i++) {
    const prior = query
    query = query.replace(review, '').replace(transfer, '')
    if (prior !== query) continue
    const adjust =
      /[,.;? ]+(?:and )?(?:after )?(?:adjust|adjusted|adjusting|controlling) for ([\w.%-]+)(?:(?:, | and )([\w.%-]+))?$/.exec(
        query,
      )
    if (adjust && !cov.length) {
      cov.push(...adjust.slice(1).filter(Boolean))
      query = query.slice(0, adjust.index)
    } else
      query = query.replace(
        /[,.;? ]+(?:and |then )?(?:with |including |allow(?:ing)? (?:for )?|check (?:for )?|test (?:for )?|investigate |use |include )?(?:(?:participant-specific |individual )?(?:random slopes?|rates of change|slopes)|non[- ]?linear(?:ity| trends?| effects?| trajectories)|quadratic (?:time|trends?)|missing (?:data|visits?)(?: sensitivity)?|dropout|(?:whether |if )?(?:missing visits|dropout) (?:matter|changes? (?:the )?(?:results?|conclusions?)))$/,
        '',
      )
    if (prior === query) break
  }
  const m =
    /^(?:model|compare|investigate|analy[sz]e|explore) ([\w.%-]+)(?: trajectories)?(?: over ([\w.%-]+))?(?: (?:by|within|per|for each) (?:participant |patient |subject )?([\w.%-]+))?(?: by ([\w.%-]+))?$/.exec(
      query,
    )
  if (!m) return
  const [, y, t, idOrGroup, group] = m
  if (!explicit && !validating && /random[- ]intercept|mixed(?:[- ]effects?)? model/i.test(body))
    return
  if (
    t &&
    idOrGroup &&
    (explicit || validating || files >= 2) &&
    ((t !== 'time' && !/^(?:arm|group|treatment|sex|condition)$/.test(idOrGroup)) ||
      /^(id|pid|patient_id|participant_id|subject_id)$/.test(idOrGroup) ||
      group ||
      /\b(?:within|per|for each|participant|patient|subject)\b/.test(query))
  ) {
    if (cov.length && !group) return
    return {
      kind: 'trajectory' as const,
      roles: [y, t, idOrGroup, ...(group ? [group] : []), ...cov],
    }
  }
  if (idOrGroup && /^(?:id|pid|patient_id|participant_id|subject_id)$/.test(idOrGroup)) return
  if (group || (t && t !== 'time') || (cov.length && !idOrGroup)) return
  if (!t && !/\btrajectories\b/.test(body.toLowerCase())) return
  if (!explicit && !validating && !/\b(?:over time|trajectories)\b/i.test(body)) return
  return { kind: 'trajectoryAuto' as const, roles: [y, ...(idOrGroup ? [idOrGroup] : []), ...cov] }
}
