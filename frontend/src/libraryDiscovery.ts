import { studyCheckRequest } from './studyCheck.ts'
import { clinicalQuestion, type ClinicalGoal } from './clinicalDiscovery.ts'
import { discoveryText, queryText, studyIntent, type StudyIntent } from './libraryStudy.ts'
import type { Entry } from './libraryInput'

export type LibraryIntent =
  | NonNullable<ReturnType<typeof studyCheckRequest>>
  | StudyIntent
  | { kind: 'clinicalStudy'; goal: ClinicalGoal }
  | { kind: 'prepare'; target: string; dictionary?: string; recipe?: string; reuse?: boolean }
  | { kind: 'audit'; target: string }
  | { kind: 'reviewLink'; index: number }
  | { kind: 'matchSchema'; index?: number }
  | { kind: 'search'; query: string; refine: boolean; recent: boolean }
  | {
      kind: 'versions' | 'download' | 'delete' | 'details' | 'rename' | 'describe'
      target: string
      value?: string
    }
  | { kind: 'analysis'; goal: string; index?: number }
  | { kind: 'plot'; columns: string[]; goal: string }
  | { kind: 'upload' }

const words = (s: string) =>
  s
    .normalize('NFKC')
    .toLowerCase()
    .match(/[\p{L}\p{N}]+/gu) ?? []
const skip = new Set(
  'a an and are any also all both by can column columns contain containing contains data dataset datasets do does field fields file files for from has have in include includes including is library list me my of on our please project recent recently saved show table tables that the these this uploaded variable variables where which with'.split(
    ' ',
  ),
)

// Match each term against the current version. Do not search sample values or use
// model-generated labels. Short measurement names such as "age" require a token.
export function matchesMetadata(file: Entry, query: string, natural = false) {
  const format = file.name.replace(/\.gz$/i, '').split('.').pop()?.toLowerCase() ?? ''
  const aliases: Record<string, string> = {
    xlsx: 'excel',
    fa: 'fasta',
    faa: 'fasta',
    fna: 'fasta',
    h5: 'hdf5',
    hdf: 'hdf5',
    ndjson: 'jsonl',
    rda: 'rdata',
  }
  const fields = [
    aliases[format] ?? '',
    file.name,
    file.description ?? '',
    ...(file.columns ?? []),
    file.paper?.title ?? '',
    file.paper?.doi ?? '',
    file.paper?.citation?.authors ?? '',
    decodeURIComponent(file.mention.split('/').slice(0, -1).join('/')),
  ]
  const terms = words(queryText(query)).filter((w) => !natural || !skip.has(w))
  if (!natural && fields.some((f) => f.toLowerCase().includes(query.trim().toLowerCase())))
    return true
  const tokens = fields.flatMap((f) => words(discoveryText(f)))
  return terms.every((term) =>
    tokens.some((t) => t === term || (term.length >= 4 && t.includes(term))),
  )
}

export function libraryIntent(input: string, prior = false): LibraryIntent | undefined {
  const q = input
    .trim()
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
    .replace(/[?!.]+$/, '')
    .trim()
  if (
    /^(?:upload|add|save) (?:a |my |new |some )*(?:files?|datasets?|data)(?: to (?:my |the )?(?:data )?library)?$/i.test(
      q,
    )
  )
    return { kind: 'upload' }
  const studyCheck = studyCheckRequest(q)
  if (studyCheck) return studyCheck
  const audit = q.match(
    /^(?:show|view|download|export)(?: me)? (?:the )?(?:preparation |cleaning |data )?(?:audit(?: trail)?|recipe|change log) (?:for|of|from) (@[^@\s]+\/[^@\s]+)$/i,
  )
  if (audit) return { kind: 'audit', target: audit[1] }
  const reuse = q.match(
    /^(?:apply|reuse|run) (?:the |a )?(?:cleaning |preparation )?recipe (?:from |of )?(@[^@\s]+\/[^@\s]+) (?:to|on) (@[^@\s]+\/[^@\s]+)$/i,
  )
  if (reuse) return { kind: 'prepare', recipe: reuse[1], target: reuse[2] }
  const again = q.match(
    /^(?:apply|reuse|run) (?:that|this|the same) (?:cleaning |preparation )?recipe (?:to|on) (@[^@\s]+\/[^@\s]+)$/i,
  )
  if (again) return { kind: 'prepare', reuse: true, target: again[1] }
  const guided = q.match(
    /^(?:clean(?: up)?|prepare|check|validate) (@[^@\s]+\/[^@\s]+) (?:using|against|with) (?:the |my )?(?:(?:data dictionary|dictionary|codebook) |(recipe|cleaning recipe) (?:from )?)?(@[^@\s]+\/[^@\s]+)$/i,
  )
  if (guided)
    return guided[2]
      ? { kind: 'prepare', target: guided[1], recipe: guided[3] }
      : { kind: 'prepare', target: guided[1], dictionary: guided[3] }
  const prepare = q.match(
    /^(?:clean(?: up)?|prepare|(?:propose|review|suggest) (?:data )?(?:corrections|cleaning) (?:for|in)|(?:save|make|create|prepare) a clean(?:ed)? copy of) (@[^@\s]+\/[^@\s]+)$/i,
  )
  if (prepare) return { kind: 'prepare', target: prepare[1] }
  const edit = q.match(/^(rename|describe|label) (.+?) (?:to|as) (.+)$/i)
  if (edit && !/\b(?:column|variable|field|row)s?\b/i.test(edit[2]) && isFile(edit[2], prior))
    return {
      kind: edit[1].toLowerCase() === 'rename' ? 'rename' : 'describe',
      target: edit[2],
      value: edit[3],
    }
  const manage = q.match(
    /^(download|delete|remove|(?:list |show (?:me )?)?(?:all )?versions (?:of|for)|(?:show (?:me )?|list )?(?:the )?(?:columns|fields|details|metadata) (?:of|for|in)|what (?:columns|fields) are in) (.+)$/i,
  )
  if (manage && isFile(manage[2], prior)) {
    const op = manage[1].toLowerCase()
    return {
      kind:
        op === 'download'
          ? 'download'
          : /^(delete|remove)$/.test(op)
            ? 'delete'
            : op.includes('versions')
              ? 'versions'
              : 'details',
      target: manage[2],
    }
  }
  if (q.includes('@')) {
    // Explicit references scope both local dictionary review and the model preview.
    const group = q.match(
      /^(?:using|in|with) ((?:@[^\s,]+\.(?:csv|tsv)(?:,? (?:and )?)){1,3}@[^\s,]+\.(?:csv|tsv)),? ((?:how|do|does|is|are|what)\b.+)$/i,
    )
    if (group) {
      const study = studyIntent('Using my data, ' + group[2], group[2])
      const sources = group[1].match(/@[^\s,]+/g)!
      if (
        study?.kind === 'study' &&
        (!study.goal.terms.length || sources.some((f) => /(?:dictionary|codebook)\./i.test(f)))
      )
        return { ...study, sources, objective: group[2] }
    }
    const explicit = q.match(
      /^(?:interpret|match|map) (?:the )?(?:headings|columns|fields) (?:in|of|for) (@\S+?)[,:]? (?:to (?:test|study|assess) (?:whether |if )?|for )?(.+)$/i,
    )
    if (explicit) {
      const request = 'Using my data, ' + explicit[2]
      const study = studyIntent(request, explicit[2])
      if (study?.kind === 'study') return { ...study, source: explicit[1], objective: explicit[2] }
    }
    const scoped = q.match(
      /^(?:using|in|with) (@[^\s,]+?\.(?:csv|tsv)),? ((?:how|do|does|is|are|what)\b.+)$/i,
    )
    if (
      scoped &&
      !/\b(?:choose|select|statistical|runner|storage|across|multiple|model|fit)\b/i.test(q)
    ) {
      const study = studyIntent('Using my data, ' + scoped[2], scoped[2])
      if (study?.kind === 'study' && !study.goal.terms.length)
        return { ...study, source: scoped[1], objective: scoped[2] }
    }
    return
  }
  // Only a request explicitly about saved data may choose a file by column names.
  const objective = q.replace(
    /(?:[.?!,]? (?:and )?(?:show|include|give me|make|prepare|write|produce|create)) (?:a |an )?(?:reproducible |research )?(?:report|figure|plot)(?: and (?:a )?(?:report|figure|plot))?$/i,
    '',
  )
  const local = objective
    .replace(
      /^(?:from|using|in|with) (?:my|our|the project|this project) (?:saved |uploaded |library )?(?:data|files?|datasets?|library),? /i,
      '',
    )
    .replace(
      / (?:from|using|in|with) (?:my|our|the project|this project) (?:saved |uploaded |library )?(?:data|files?|datasets?|library)$/i,
      '',
    )
  const linked = objective.match(
    /^(?:link|combine|join|use) (?:my|our|the project|this project) ((?:(?:saved|uploaded|participant|patient|clinical|records?|data|tables?|files?|datasets?|and|repeated|visits?|laboratory|labs?|measurements?|outcomes?|baseline|follow-up|library)\b[ ,]*)+) (?:to |and )?((?:check|find out|determine|test|investigate|assess|does|is|how)\b.+)$/i,
  )
  const withDictionary = objective.match(
    /^(?:using|with|from) (?:my|our|the project|this project) (?:data|files|datasets) and (?:the |my |our )?(?:data )?(?:dictionar(?:y|ies)|codebooks?),? (.+)$/i,
  )
  const clinical = clinicalQuestion(objective, withDictionary?.[1] ?? linked?.[2] ?? local)
  if (
    clinical &&
    (withDictionary || linked || clinical.event || clinical.repeated || clinical.updated)
  )
    return {
      kind: 'clinicalStudy',
      goal: withDictionary ? { ...clinical, requireDictionary: true } : clinical,
    }
  const study = studyIntent(objective, local)
  if (
    study?.kind === 'study' &&
    clinical &&
    !study.goal.assess &&
    study.goal.terms.length &&
    /\bpredicts?\b/i.test(local)
  )
    return { ...study, clinical }
  if (study) return study
  if (local !== objective) {
    const plot = local.match(
      /^(?:plot|chart|graph) ([a-z][\w.-]*) (by|vs\.?|versus|against) ([a-z][\w.-]*)$/i,
    )
    if (plot && plot[1].toLowerCase() !== plot[3].toLowerCase())
      return {
        kind: 'plot',
        columns: [plot[1], plot[3]],
        goal:
          'Plot ' + plot[1] + (plot[2].toLowerCase() === 'by' ? ' by ' : ' vs ') + plot[3] + ' in ',
      }
  }
  if (prior) {
    const analysis = q.match(
      /^(.+?) (?:in|using|from|on|with) (?:the )?(?:(first|second|third|fourth|fifth|sixth) (?:one|file|dataset)|(?:this|that) (?:file|dataset)|it)$/i,
    )
    if (
      analysis &&
      /^(?:plot|graph|chart|compare|calculate|summari[sz]e|inspect|analy[sz]e|show|fit|estimate|how|what|is|does)\b/i.test(
        q,
      )
    )
      return {
        kind: 'analysis',
        goal: analysis[1] + ' in ',
        index: analysis[2]
          ? ['first', 'second', 'third', 'fourth', 'fifth', 'sixth'].indexOf(
              analysis[2].toLowerCase(),
            )
          : undefined,
      }
    const refine = q.match(
      /^(?:which (?:of (?:these|those)|ones)|filter (?:these|those|results)(?: by)?|only (?:those|ones)) (.+)$/i,
    )
    if (refine) return { kind: 'search', refine: true, recent: false, query: refine[1] }
  }
  const localFilter = q.match(
    /^(?:what|which) (?:files|data|datasets|tables) (?:do (?:we|i) have|are available) (?:that )?(?:with|containing|contain|for|include|about) (.+)$/i,
  )
  if (localFilter && !/\b(?:public|web|published|online)\b/i.test(q))
    return { kind: 'search', query: localFilter[1], refine: false, recent: false }
  const recent = /\b(?:recent|recently|latest|newest)\b/i.test(q)
  const search = (query = ''): LibraryIntent => ({
    kind: 'search',
    refine: false,
    recent,
    query: query.replace(/\b(?:latest|newest)\b/gi, ''),
  })
  if (
    /^(?:(?:what|which) (?:data|files|datasets|tables|data sets) (?:do (?:i|we) have|can (?:i|we|you) (?:access|use|see)|(?:have (?:i|we)|did (?:i|we)) upload|(?:is|are) available)(?: (?:here|to (?:me|us)|in (?:this |the |my |our )?(?:library|project|workspace|lab)))?|what(?:'s| is) in (?:our|my|the|this) (?:data )?library|(?:show|open|list) (?:me )?(?:my|our|the) (?:data )?library)$/i.test(
      q,
    )
  )
    return search()
  const available = q.match(
    /^(?:which|what) (?:datasets?|files?|data|tables?) (?:are|is) (?:in|available in) (?:my|our|this|the) (?:data )?(?:project|workspace|library)(?: (.+))?$/i,
  )
  if (available) return search(available[1])
  const explicit = q.match(
    /^(?:search|find|look (?:in|through)) (?:in )?(?:my|our|the|this) (?:data )?library(?: for)?(?: (.+))?$/i,
  )
  if (explicit) return search(explicit[1])
  const list = q.match(
    /^(?:what|which|show(?: me)?|list|find|search(?: for)?|do (?:we|i) have(?: any)?) ((?:(?:my|our|the|all|project|saved|uploaded|recent|latest|newest|csv|tsv|excel|json|vcf|fasta|hdf5|parquet) )*)(?:files|datasets|data sets|tables|data)(?: (.*))?$/i,
  )
  if (!list || /\b(?:public|online|published|web|pubmed|downloadable|external)\b/i.test(q)) return
  const [, prefix, rest = ''] = list
  if (
    !/\b(?:my|our|project|saved|uploaded|library|files)\b/i.test(q) &&
    !/^(?:with|contain|have|include|has|containing|that|are available here)\b/i.test(rest) &&
    rest
  )
    return
  if (
    !prefix &&
    /\bdata\b/i.test(q) &&
    !/\bdata sets\b/i.test(q) &&
    !/\b(?:library|uploaded|project)\b/i.test(q)
  )
    return
  return search(
    prefix +
      rest.replace(
        /\b(?:in (?:this|my|our|the) (?:library|project|workspace)|available here)\b/gi,
        '',
      ),
  )
}

export function exactColumns(file: Entry, requested: string[]) {
  return requested.every((field) =>
    file.columns?.some((name) => name.toLowerCase() === field.toLowerCase()),
  )
}

function isFile(s: string, prior: boolean) {
  return (
    /^@\S+$/.test(s) ||
    /^[\w .()-]+\.\w{1,16}$/.test(s) ||
    (prior &&
      /^(?:it|(?:this|that) (?:file|dataset)|the (?:first|second|third) (?:file|one|dataset))$/i.test(
        s,
      ))
  )
}
