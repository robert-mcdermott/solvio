import type { Mode, Turn } from './api'
import { trialSiteRequest } from './trialInventoryData.ts'
import type { SuggestedPlan } from './toolSuggestions'

type Route = { mode: Mode; tools: string[]; unavailable?: string; reuseFrom?: string }
const discussion: Route = { mode: 'chat', tools: [] }

const references = [
  ['GEO', /\b(?:GEO|GSE\d+|gene expression omnibus)\b/i],
  ['cBioPortal', /\bcBio ?Portal\b/i],
  ['CELLxGENE', /\b(?:CZ )?cell ?x ?gene\b/i],
  ['NCBI Gene', /\bNCBI Gene\b/i],
  ['UniProt', /\bUniProt(?:KB)?\b/i],
  ['Reactome', /\bReactome\b/i],
  ['Ensembl', /\bEnsembl\b/i],
  ['ChEMBL', /\bChEMBL\b/i],
] as const

export function reusesEvidence(q: string, prior?: Turn) {
  if (
    !prior?.sources?.length ||
    prior.status !== 'complete' ||
    !prior.searches.length ||
    !['research', 'papers', 'trials'].includes(prior.mode) ||
    prior.attachment ||
    /\b(?:new|latest|update|search|look up|find|additional|instead|more studies|only use|exclude|without|only|uploaded|attached|my|our|against|with other)\b/i.test(
      q,
    )
  )
    return false
  return (
    /^(?:(?:can|could|would) you |please ){0,2}(?:put|turn|format|reformat|organize|summari[sz]e|compare|tabulate|list|make a table (?:of|from)|make) (?:these|those|them|that|this|the (?:above|previous|same|last) (?:answer|results|studies|sources|papers|datasets))\b/i.test(
      q,
    ) || /^(?:which|how many|do any|did any|are any) of (?:these|those|them)\b/i.test(q)
  )
}

export function noLookup(text: string) {
  return /\b(?:no (?:public |external |database |web )?(?:search(?:es)?|lookups?|retrieval|sources)|(?:don['’]t|do not|never|without|avoid) (?:a |any )?(?:search(?:es|ing)?|brows(?:e|ing)|look(?:ing)? up|query(?:ing)?|retriev(?:e|ing)|us(?:e|ing) (?:the )?(?:web|internet|pubmed|external|public|online|database))|offline only|from (?:your )?memory only|use only (?:my|these|this|our|the(?! (?:pubmed|clinicaltrials\.gov|nih reporter)\b)))\b/i.test(
    text,
  )
}

// Data of other people, unlike “our independent cohort” or “an external cohort that we collected”.
const others =
  /(?<!\b(?:my|our) (?:(?!(?:in|to|for|from|and|or|with|against|across|using|on|at|by|than|is|are)\b)[\w-]+ ){0,3})\b(?:another|other|independent|external|public(?:ly available)?) (?:[\w-]+ ){0,3}(?:stud(?:y|ies)|data ?sets?|cohorts?)\b(?! (?:that |which )?(?:we|i)(?: have| had)? (?!(?:can|could|may|might|should)\b)\w)(?! (?:from|at|in) (?:my|our)\b)/gi
const search = [
  /\b(?:holds?(?: up| true)?|replicate[sd]?|reproduce[sd]?|validated?|confirmed|generali[sz]es?|true|seen|found|present|visible|the same) (?:in|across|with|on|to) (?:an? |any |some |the )?ELSEWHERE/,
  /(?<!\bhow (?:do|should|would) (?:i|we) )\b(?:check|test|validate|verify|replicate|reproduce|confirm|repeat) (?:[\w-]+ ){0,8}(?:in|on|with|using|against|across) (?:an? |any |some |the )?ELSEWHERE/i,
  /\b(?:is|are) there (?:an? |any |some )?ELSEWHERE/i,
  /(?<!\b(?:we|i) )\b(?:find|search|look|looking) (?:for |in |up |me )?(?:an? |any |some |the )?ELSEWHERE/i,
  /\bwhich ELSEWHERE/i,
]
/** Whether a question asks to look for a result in other people’s data, and not only speaks of them. */
function asksElsewhere(q: string) {
  const named = q.replace(others, 'ELSEWHERE')
  return search.some((pattern) => pattern.test(named))
}

// This is a per-message choice. An old answer's retrieval method is not a
// preference for the next question. Explicit source limits are handled upstream.
export function conversationRoute(
  text: string,
  enabled: string[],
  hint?: SuggestedPlan,
  previous?: Turn,
): Route {
  const q = text.trim().replace(/\s+/g, ' ')
  if (!q || noLookup(q)) return discussion
  if (previous && reusesEvidence(q, previous)) {
    const tools = [...new Set(previous.sources.map((s) => s.kind))]
    const unavailable = tools.filter((name) => !enabled.includes(name))
    if (unavailable.length) return { ...discussion, unavailable: unavailable.join(', ') }
    return { mode: 'research', tools, reuseFrom: previous.id }
  }
  if (
    /^(?:please )?(?:translate|proofread|rewrite|rephrase|edit|shorten|draft|format|paraphrase|summari[sz]e (?:this|that|the above|your)|explain (?:this|that|your))\b/i.test(
      q,
    ) ||
    /^(?:hello|hi|hey|thanks?(?: you)?|thank you|okay|ok|great|yes|no|go on|continue|what can you do|who are you)[.!? ]*$/i.test(
      q,
    )
  )
    return discussion

  const sources = new Set(hint?.kind === 'search' ? hint.sources : [])
  if (
    /\b(?:pubmed|papers?|articles?|abstracts?|publications?|literature|published|meta-analys(?:is|es)|systematic reviews?)\b/i.test(
      q,
    )
  )
    sources.add('PubMed')
  if (
    /\b(?:clinicaltrials\.gov|registered trials?|trial registry|recruiting|enrolling|nct\d{8})\b/i.test(
      q,
    ) ||
    trialSiteRequest(q) ||
    (!sources.has('PubMed') && /\bclinical trials?\b/i.test(q))
  )
    sources.add('ClinicalTrials.gov')
  const named = references.filter(([, pattern]) => pattern.test(q)).map(([source]) => source)
  const namedDatabase =
    named.length > 0 || /\b(?:pubmed|clinicaltrials\.gov|nih reporter)\b/i.test(q)
  const grantSchedule =
    /\b(?:[RKUPFT]\d{2}|NIH|NOFO|grants?|fellowships?|funding)\b/i.test(q) &&
    /\b(?:due dates?|deadlines?|when .{0,50}\b(?:due|submit|apply)|submission dates?|application cycles?|receipt dates?|official schedule)\b/i.test(
      q,
    )
  const publicInfo =
    grantSchedule ||
    /\b(?:(?:funding|grants?|application) (?:announcements?|opportunit(?:y|ies)|deadlines?|cycles?|calls?|reporting requirements?)|calls? for proposals|official (?:website|site|guidance)|press releases?|latest (?:news|guidelines|release)|current (?:guidelines|policy|policies)|data sharing polic(?:y|ies))\b/i.test(
      q,
    )
  const webRequest =
    /\b(?:(?:search|check|browse|look (?:up|on)|use|scan) (?:the )?(?:public )?(?:internet|web|online)|web search|online search|on the (?:web|internet)|look .+ up online|find .+ online)\b/i.test(
      q,
    )
  const restricted =
    /\b(?:(?:without|skip|exclude|avoid) (?:the )?(?:web|internet)|(?:pubmed|clinicaltrials\.gov|nih reporter|peer.reviewed (?:papers|studies)) only|only (?:use |search )?(?:pubmed|clinicaltrials\.gov|nih reporter))\b/i.test(
      q,
    )
  const personal =
    /\b(?:private (?:data|datasets?|records?|results?|files?)|confidential|patient id|(?:my|our) (?:[\w-]+ ){0,4}(?:patients?|data|datasets?|results|files?|cohort|tables?|samples?)|uploaded|attached|this file)\b/i.test(
      q,
    )
  // “Our data show X. Does it hold in another dataset?” asks for a public study. The words of the
  // search come from the planner, as for any other question.
  const elsewhere = asksElsewhere(q) && !/\b(?:private|confidential|patient id|uploaded|attached|this file|with (?:my|our))\b/i.test(q)
  if (personal && (elsewhere ? restricted : !namedDatabase || named.length)) return discussion
  if (!webRequest && !sources.size) {
    for (const source of named) sources.add(source)
    if (
      !namedDatabase &&
      !publicInfo &&
      /\b(?:data ?sets?|accessions?|public data|downloadable data)\b/i.test(q)
    ) {
      const expression = /\b(?:expression|transcriptom\w*|rna[ -]?seq|microarray)\b/i.test(q)
      const cells = /\b(?:single[ -]?(?:cell|nucle\w*)|sc[ -]?rna|sn[ -]?rna)/i.test(q)
      const tumors =
        /\b(?:cancers?|tumou?rs?|\w*carcinomas?|\w*sarcomas?|\w*lastomas?|gliomas?|melanomas?|leuka?emias?|lymphomas?|myelomas?|mesotheliomas?)\b/i.test(q) &&
        /\b(?:mutat\w*|mutant|copy number|amplif\w*|surviv\w*|(?:tumou?r|cancer|patient) (?:stud(?:y|ies)|cohorts?))\b/i.test(q)
      const cellular = cells && enabled.includes('CELLxGENE')
      if (cellular) sources.add('CELLxGENE')
      if (tumors && enabled.includes('cBioPortal')) sources.add('cBioPortal')
      // Single cells are measured by RNA sequencing too.
      if (expression && !cellular) sources.add('GEO')
    }
  }
  const publicLookup =
    publicInfo &&
    !namedDatabase &&
    !/\b(?:papers?|articles?|literature|published|studies)\b/i.test(q)
  if (!restricted && !personal && (webRequest || publicLookup)) {
    if (!namedDatabase) sources.clear()
    sources.add('Web search')
  } else {
    const award =
      /\b(?:research grants?|grants|grant awards?|funded projects?|research funding)\b/i.test(q) &&
      !/\b(?:proposal|application|writing|write|draft|apply)\b/i.test(q)
    const nih =
      /\b(?:nih (?:reporter|funding|grants?|awards?)|grants? (?:from|funded by) (?:the )?nih)\b/i.test(
        q,
      )
    if (nih || (award && !publicInfo && !sources.has('PubMed'))) sources.add('NIH RePORTER')
    // A broad discovery request can use both sources. A publication or
    // registry request stays with its specialized source.
    if (
      !sources.size &&
      !restricted &&
      !personal &&
      enabled.includes('Web search') &&
      /\b(?:search|look up|find information (?:on|about))\b/i.test(q) &&
      !/\b(?:evidence|studies|journals?|doi|pmid|peer.reviewed|search (?:strategy|terms|syntax|history|methods?|query))\b/i.test(
        q,
      )
    ) {
      if (enabled.includes('PubMed')) sources.add('PubMed')
      sources.add('Web search')
    }
  }
  if (
    !sources.size &&
    previous?.status === 'complete' &&
    /^(?:and |what about |how about |what if |does that |is that |only |now |show |filter |narrow |which of |among |any |limit |restrict |break |of (?:these|those)|are (?:they|any))\b/i.test(
      q,
    )
  ) {
    const prior = new Set(previous.searches.map((s) => s.kind))
    if (
      prior.size === 1 &&
      prior.has('Web search') &&
      !restricted &&
      /^(?:and |how about |what about |what if |is that |does that )/i.test(q)
    )
      sources.add('Web search')
    for (const source of [
      'PubMed',
      'ClinicalTrials.gov',
      'NIH RePORTER',
      ...references.map(([name]) => name),
    ])
      if (prior.size === 1 && prior.has(source)) sources.add(source)
  }
  if (!sources.size) {
    if (
      /^(?:can you |could you |please )?(?:help me (?:write|draft)|write|brainstorm|make this|give me an example|what (?:is|does) (?:this|that)|explain |tell me more)/i.test(
        q,
      )
    )
      return discussion
    // The existing question planner handles open research questions, including
    // selecting additional registry evidence from the question and conversation.
    return enabled.includes('PubMed') ? { mode: 'research', tools: [] } : discussion
  }
  const unavailable = [...sources].filter((source) => !enabled.includes(source))
  if (unavailable.length) return { ...discussion, unavailable: unavailable.join(', ') }
  if (sources.size === 1 && sources.has('PubMed')) return { mode: 'papers', tools: [] }
  if (sources.size === 1 && sources.has('ClinicalTrials.gov')) return { mode: 'trials', tools: [] }
  return { mode: 'research', tools: [...sources] }
}

export function resumeMode(turn?: Turn): Mode {
  if (
    // A question about a picture never searches. That is no choice for the next one.
    (turn?.plan.noSearch && !turn.plan.pictures) ||
    turn?.mode === 'collection' ||
    Object.keys(turn?.project_context ?? {}).length
  )
    return 'chat'
  return 'research'
}
