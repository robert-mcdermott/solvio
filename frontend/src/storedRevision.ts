import { studyUpdateRequest } from './studyCheck.ts'
import { siteRequest } from './investigationQuestion.ts'
import { conceptError } from './followup.ts'
import type { Attachment, Turn } from './api'
import type { Partner, Source, StoragePlan, StorageReport } from './storageSummary'
import { storageSnapshot, verifyStorage } from './storageSummary.ts'
import { suggestions, verifyMatch } from './storedDiscovery.ts'

type Action =
  | NonNullable<ReturnType<typeof studyUpdateRequest>>
  | { kind: 'literature'; label: string; terms: string[] }
  | { kind: 'siteReview'; label: string }
  | { kind: 'show'; label: string }
  | { kind: 'prepare'; label: string; guide?: { kind: 'recipe' | 'dictionary'; target: string } }
  | { kind: 'edit'; label: string; request: StoragePlan }
  | { kind: 'error'; label: string }

const normalize = (s: string) =>
  s
    .trim()
    .replace(/[_ -]+/g, ' ')
    .toLowerCase()
const same = (a: string, b: string) => normalize(a) === normalize(b)
const invalid = (label: string): Action => ({ kind: 'error', label })
const change =
  /^(?:(?:also |now )?(?:adjust for|control for|add|include)|(?:refit|re-?run)(?: the model| it)? (?:adjusting for|with)) (.+?)(?: too| as well| to (?:the |this )?model)?$/i
const remove =
  /^(?:remove|drop|exclude|(?:refit|re-?run)(?: the model| it)? without) (.+?)(?: from (?:the |this )?model)?$/i
const subgroup =
  /^(?:check|test|add|investigate|compare|look for) (?:for )?(?:an? )?(?:subgroup (?:differences?|effects?|analysis) (?:by|across)|interaction (?:with|by)) (.+)$/i
const replace = /^(?:replace|swap|switch) (.+?) (?:with|for|to) (.+)$/i
const compareAdjustment =
  /^compare (?:(?:the |this )?(?:two )?(?:model|fit|estimate|result)s? )?with and without (?:adjusting for )?(.+)$/i
const show =
  /^(?:compare (?:(?:this|that|it|the results?|this model|the updated model) )?(?:with|to|against) (?:the )?(?:previous|prior|last) (?:model|analysis|one|fit|results?)|compare (?:the )?(?:two |both )?(?:models|fits)|what changed(?: between (?:the )?models)?|show (?:the )?(?:updated |revised )?(?:figure|report|model comparison))$/i

// Only a selected investigation or the current turn's result can be changed implicitly.
export function storedRevision(
  turns: Turn[],
  project: string | undefined,
  selected: string | undefined,
  text: string,
) {
  const update = studyUpdateRequest(text)
  const guided = text
    .trim()
    .replace(/[.!?]+$/, '')
    .match(
      /^(?:(?:could|can|would) you )?(?:please )?(?:clean(?: up)?|prepare) (?:the |these |my )?(?:data|files?|datasets?) (?:using|with) (?:the )?(?:(?:data dictionary|dictionary|codebook) |(recipe) (?:from )?)?(@[^@\s]+\/[^@\s]+) (?:and |then )?(?:compare (?:the )?(?:results|estimates|findings|conclusions)|re-?run (?:the )?(?:model|analysis))$/i,
    )
  const last = turns.at(-1)
  const id =
    selected ??
    (last?.status === 'complete' && (last.project_origin ?? undefined) === project
      ? (last.plan.analysisRef ?? last.id)
      : undefined)
  if (
    !id ||
    !text.trim() ||
    (!guided && !update && text.includes('@')) ||
    /\b(?:do not|don't|never|without saving|local only|browser only)\b/i.test(text)
  )
    return
  const parent = turns.find(
    (t) =>
      t.id === id &&
      t.status === 'complete' &&
      t.plan.savedAnalysis &&
      (t.project_origin ?? undefined) === project,
  )
  const source = parent?.attachment
  if (!source?.inspection || !source.storedFit?.investigation) return
  if (update && source.storedPlan?.method === 'investigation') return { id, source, action: update }
  const action = editModel(source, guided ? 'Clean the data and compare results' : text)
  if (guided && action?.kind === 'prepare')
    action.guide = { kind: guided[1] ? 'recipe' : 'dictionary', target: guided[2] }
  return action && { id, source, action }
}

export function editModel(source: Attachment, text: string): Action | undefined {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:can|could|would) you /i, '')
    .replace(/^please /i, '')
    .replace(/^what if (?:we |you |I )?/i, '')
    .replace(/^(?:adjust|control) for (.+?) instead of (.+)$/i, 'replace $2 with $1')
  const plan = source.storedPlan
  if (
    plan?.method === 'investigation' &&
    /^(?:(?:propose|review|suggest) (?:data )?(?:cleaning|corrections)|(?:clean(?: up)?|prepare) (?:the |my |these |this )?(?:data|datasets?|files?|tables?)|(?:make|create|save|prepare) (?:a )?clean(?:ed)? cop(?:y|ies))(?:,? (?:and |then )?(?:compare (?:the )?(?:results|estimates|conclusions|findings|before and after)(?: before and after(?: cleaning)?)?|re-?run (?:the |this )?(?:analysis|model)))?$/i.test(
      q,
    )
  ) {
    if (plan.unit === 'updated')
      return invalid(
        'Prepare the individual input files by name. Time-updated Cox comparisons across prepared copies are unavailable.',
      )
    return {
      kind: 'prepare',
      label: 'Review corrections and compare the same model on a separate copy',
    }
  }
  if (
    plan?.method === 'investigation' &&
    !source.chart?.synthetic &&
    /\b(?:literature|(?:published|existing|prior|previous|other|conflicting|contradictory) (?:studies|papers|evidence|research|findings|results)|pubmed|(?:studies|papers) (?:that )?(?:agree|disagree|challenge|support|contradict))\b/i.test(
      q,
    ) &&
    /\b(?:compare|consistent|support|agree|disagree|conflict|contradict|challenge|replicate|investigate|check|disagreements?|conflicts|conflicting|compare[sd]|reconcile|validate|corroborate|align|contrast|match|hold up)\b/i.test(
      q,
    ) &&
    (/\b(?:this|these|our|my|it|that|the (?:results?|findings?|model|estimate|association)|conflicting (?:studies|evidence))\b/i.test(
      q,
    ) ||
      /^(?:compare|contrast|check) (?:with|against|to) (?:the )?(?:published |existing |prior )?(?:evidence|studies|literature|papers|pubmed)$/i.test(
        q,
      )) &&
    !/\b(?:avoid|without|never|do not|don['’]t|offline|no search)\b/i.test(q)
  ) {
    const request = q.replace(
      /\s+and (?:write|prepare|create|generate|include|draft) (?:an? |the )?(?:\w+ )*report$/i,
      '',
    )
    const pair = request.match(/\b(?:on|about|for) ([\p{L}\p{N}+_ -]+?) and ([\p{L}\p{N}+_ -]+)$/iu)
    const terms = (pair ? pair.slice(1) : [plan.predictors?.[0], plan.event || plan.field]).map(
      (t) => (t ?? '').replace(/_/g, ' ').trim(),
    )
    if (
      q.length > 600 ||
      conceptError(terms, []) ||
      terms.some((t) => !/[a-z]/i.test(t) || /\b(?:pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(t))
    )
      return invalid(
        'Open “Investigate this estimate in PubMed” below the model to enter two short public terms.',
      )
    return {
      kind: 'literature',
      terms,
      label: 'Review PubMed comparison · ' + terms.join(' and '),
    }
  }
  if (
    /\binstead of\b/i.test(q) ||
    /^(?:add|include|remove|drop|replace) (?:an? |the )?(?:references?|citations?|paragraph|footnote|legend|title|figure|plots?|chart|table|summary|conclusion|report|limitations?|discussion|more details?)\b/i.test(
      q,
    )
  )
    return
  if (
    /^(?:how robust (?:is|are) (?:this|that|these|the)(?: (?:results?|findings?|conclusions?|association|model))?|which (?:findings|results|conclusions) (?:(?:remain|are) robust|hold up)|(?:show|check|review|test|evaluate|compare) (?:the )?(?:model assumptions|robustness|alternative models|sensitivity checks))$/i.test(
      q,
    ) &&
    source.storedFit?.investigation?.refinement
  )
    return {
      kind: 'show',
      label: 'Show robustness checks and alternative models',
    }
  if (show.test(q))
    return {
      kind: 'show',
      label: source.storedFit?.investigation?.comparison
        ? 'Show the saved model comparison'
        : 'Show the crude and adjusted estimates',
    }
  const old = source.storedPlan
  const challenge =
    /^(?:run|check|test|investigate|try|evaluate|compare|explore|re-?run) (?:the |some )?(?:competing explanations|alternative (?:analyses|models|explanations)|sensitivity checks)(?: (?:on|using|with) (?:the )?(?:original data|shared runner))?(?:,? (?:and|then) (?:revise (?:the |our )?conclusions?|tell me which conclusions hold up|update (?:the )?report))?$/i.test(
      q,
    )
  if (challenge && old?.unit === 'updated')
    return { kind: 'show', label: 'Show baseline and time-updated checks' }
  if (/^(?:exclude|drop|remove) (?:all )?incomplete (?:rows|records|visits|observations)$/i.test(q))
    return {
      kind: 'show',
      label:
        'The primary fit already excludes incomplete records · ' +
        source.storedFit!.missing +
        ' excluded',
    }
  let edit = q.replace(
    /[,.;]? (?:and |then |and then )?(?:compare (?:it |that |this )?(?:with |to |against )?(?:the )?(?:previous model|prior model|models)|(?:update|regenerate|refresh) (?:the |my )?(?:report|figure|plot|chart)(?: and (?:the )?(?:report|figure|plot|chart))?)$/i,
    '',
  )
  const sites =
    siteRequest(edit) ??
    (old?.site &&
    /^(?:could|can|does|do|did|might) (?:differences in )?(?:case mix|missing(?:ness| data)|adjustment|population differences|measurement differences)(?: (?:or|and) (?:case mix|missing(?:ness| data)|adjustment))? explain (?:that|this|it|the differences?|these differences|the variation|the disagreement)$/i.test(
      edit,
    )
      ? { question: '', explain: true, site: undefined }
      : undefined)
  const compareSites = sites?.question === ''
  if (compareSites && old?.site) {
    if (sites.site && !same(sites.site, old.site))
      return invalid('Start a new investigation to change the site column.')
    if (!sites.explain) return { kind: 'show', label: 'Show the saved site comparison' }
    if (source.storedFit?.investigation?.sites?.profiles)
      return {
        kind: 'siteReview',
        label: 'Explain site differences from the saved estimates',
      }
  }
  const contrast = edit.match(compareAdjustment)
  if (contrast) {
    const term = contrast[1].trim()
    if (/,|\+|\band\b/i.test(term))
      return invalid('Compare one adjustment at a time or name the fields to add or drop.')
    const included = old?.predictors?.slice(1).some((n) => same(term, n))
    edit = (included ? 'drop ' : 'add ') + term
  }
  const add = compareSites ? null : edit.match(change)
  const drop = edit.match(remove)
  const swap = edit.match(replace)
  const group = edit.match(subgroup)
  const unadjusted = /^(?:refit|run|show) (?:an? |the )?unadjusted model$/i.test(edit)
  if (!(add || drop || swap || group || unadjusted || compareSites || challenge)) return
  if (!old?.field || !old.predictors?.length || !old.categorical)
    return invalid(
      'This result predates saved investigation settings. Ask the original question again with the @ file reference.',
    )
  const [exposure, ...initial] = old.predictors
  let adjust = initial
  let interaction = old.subgroup ?? undefined
  const names = (s: string) =>
    s.split(/,\s*(?:and )?|\s+(?:and|\+)\s+/i).map((n) => n.trim().replace(/^["']|["']$/g, ''))
  if (unadjusted) {
    adjust = []
    interaction = undefined
  } else if (group) {
    interaction = group[1].trim()
    adjust = adjust.filter((n) => !same(n, interaction!))
  } else if (drop && /^(?:the )?(?:subgroup )?interaction$/i.test(drop[1])) {
    if (!interaction) return invalid('There is no interaction in this model.')
    interaction = undefined
  } else {
    if (drop || swap) {
      const removeNames = names((drop ?? swap)![1])
      for (const n of removeNames) {
        if (!adjust.some((a) => same(a, n)))
          return invalid(
            'Choose an adjustment to remove from this model · ' + (initial.join(', ') || 'none'),
          )
        if (interaction && same(n, interaction)) interaction = undefined
        adjust = adjust.filter((a) => !same(a, n))
      }
    }
    if (add || swap) adjust = [...adjust, ...names(add?.[1] ?? swap![2])]
  }
  if (interaction) adjust = [...adjust.filter((n) => !same(n, interaction!)), interaction]
  const predictors = [exposure, ...adjust]
  const all = [
    old.field,
    ...predictors,
    ...[old.key, old.event, old.unit === 'visit' ? undefined : old.participant, old.site].filter(
      (n): n is string => !!n,
    ),
  ]
  if (
    predictors.length > 5 ||
    all.some((n) => !/^[\p{L}\p{N}_ .()%:/-]{1,100}$/u.test(n)) ||
    new Set(all.map(normalize)).size !== all.length
  )
    return invalid(
      'Use up to four distinct adjustment columns. Keep the outcome, exposure and identifiers separate.',
    )
  if (
    !challenge &&
    !compareSites &&
    interaction === (old.subgroup ?? undefined) &&
    adjust.length === initial.length &&
    adjust.every((n) => initial.some((a) => same(a, n)))
  )
    return invalid('That adjustment set is already in the model.')
  const request: StoragePlan = {
    format: old.format,
    field: old.field,
    predictors,
    method: 'investigation',
    discover: 'resolve',
    sheet: old.sheet ?? undefined,
    otherSheet: old.other?.sheet ?? undefined,
    key: old.key ?? undefined,
    visit: old.visit ?? undefined,
    unit: old.unit ?? undefined,
    window: old.window ?? undefined,
    bindings: old.bindings,
    family: old.family ?? undefined,
    event: old.event ?? undefined,
    participant: old.participant ?? undefined,
    subgroup: interaction,
    ...(compareSites || old.site ? { compareSites: true, site: old.site ?? sites?.site } : {}),
    previous: {
      predictors: old.predictors,
      categorical: old.categorical,
      subgroup: old.subgroup ?? null,
    },
  }
  return {
    kind: 'edit',
    request,
    label:
      (challenge ? 'Test competing explanations for ' : 'Refit ') +
      old.field +
      ' on ' +
      exposure +
      ' · ' +
      (adjust.length ? 'Adjust for ' + adjust.join(', ') : 'Unadjusted') +
      (compareSites ? ' · Compare across sites' : '') +
      (interaction ? ' · Interaction by ' + interaction : '') +
      ' · ' +
      source.inspection!.name +
      ' v' +
      source.inspection!.number +
      (source.joinedSource
        ? ' + ' +
          source.joinedSource.name +
          ' v' +
          source.joinedSource.number +
          (source.additionalSources ?? []).map((p) => ' + ' + p.name + ' v' + p.number).join('')
        : ''),
  }
}

export async function refitStored(
  source: Attachment,
  request: StoragePlan,
  submit: (
    pin: Source,
    partner: Partner | undefined,
    plan: StoragePlan,
    discover?: boolean,
  ) => Promise<StorageReport>,
  active: () => boolean,
) {
  const pin = source.inspection!,
    old = source.storedPlan!
  const partner =
    source.joinedSource && old.other
      ? {
          source: source.joinedSource,
          size: old.other.size,
          additional: source.additionalSources?.map((source, i) => ({
            source,
            size: old.additional![i].size,
          })),
        }
      : undefined
  const query = {
    format: old.format,
    field: null,
    key: old.key ?? undefined,
    window: old.window ?? undefined,
    bindings: old.bindings,
  }
  const inventory = await submit(pin, partner, query, true)
  if (!active()) return
  verifyStorage(inventory, pin, old.size, query, partner, true)
  const data = inventory.result.discovery!
  const { automatic, options, guidance } = suggestions(data, request)
  // An unrelated skipped sheet cannot introduce ambiguity once both sheets are pinned.
  const choice = automatic ?? (options.length === 1 ? options[0] : undefined)
  if (!choice) {
    const available = data.tables
      .filter((t) => t.sheet === (t.source ? old.other?.sheet : old.sheet))
      .flatMap((t) =>
        t.columns
          .filter((c) => ['numeric', 'binary', 'binary_numeric'].includes(c.kind))
          .map((c) => c.name),
      )
    throw Error(guidance + ' Available measurements · ' + available.slice(0, 20).join(', '))
  }
  const plan = choice.plan
  if (
    plan.family !== request.family ||
    plan.event !== request.event ||
    plan.participant !== request.participant ||
    plan.key !== request.key ||
    plan.unit !== request.unit ||
    plan.visit !== request.visit ||
    plan.sheet !== request.sheet ||
    plan.otherSheet !== request.otherSheet ||
    plan.predictors?.[0] !== request.predictors?.[0] ||
    plan.field !== request.field
  )
    throw Error('The study design changed. Reopen the original investigation.')
  const report = await submit(pin, partner, plan)
  if (!active()) return
  verifyMatch(choice, report.result.fit)
  return storageSnapshot(report, pin, old.size, plan, partner, choice.reason)
}

export function requestedStoredReport(question: string) {
  return (
    /\b(?:include|generate|create|draft|prepare|write|produce|give me|show me) (?:an? |the )?(?:[\w-]+ ){0,3}report\b/i.test(
      question,
    ) && !/\b(?:without|avoid|omit|no|do not|don['’]t)\b/i.test(question)
  )
}
