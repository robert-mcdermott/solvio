import type { Mode, Turn } from './api'
import type { SuggestedPlan } from './toolSuggestions'

type Route = { mode: Mode; tools: string[]; unavailable?: string }
const discussion: Route = { mode: 'chat', tools: [] }

export function noLookup(text: string) {
  return /\b(?:no (?:public |external |database |web )?(?:search(?:es)?|lookups?|retrieval|sources)|(?:don['’]t|do not|never|without|avoid) (?:a |any )?(?:search(?:es|ing)?|brows(?:e|ing)|look(?:ing)? up|query(?:ing)?|retriev(?:e|ing)|us(?:e|ing) (?:the )?(?:web|internet|pubmed|external|public|online|database))|offline only|from (?:your )?memory only|use only (?:my|these|this|our|the(?! (?:pubmed|clinicaltrials\.gov|nih reporter)\b)))\b/i.test(
    text,
  )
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
    (!sources.has('PubMed') && /\bclinical trials?\b/i.test(q))
  )
    sources.add('ClinicalTrials.gov')
  if (
    /\b(?:nih (?:reporter|funding|grants?|awards?)|grants? (?:from|funded by) (?:the )?nih)\b/i.test(
      q,
    )
  )
    sources.add('NIH RePORTER')
  if (
    !sources.size &&
    previous?.status === 'complete' &&
    /^(?:and |what about |how about |only |now |show |filter |narrow |which of |among |any |limit |restrict |break |of (?:these|those)|are (?:they|any))\b/i.test(
      q,
    )
  ) {
    const prior = new Set(previous.searches.map((s) => s.kind))
    for (const source of ['PubMed', 'ClinicalTrials.gov', 'NIH RePORTER'])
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
    turn?.plan.noSearch ||
    turn?.mode === 'collection' ||
    Object.keys(turn?.project_context ?? {}).length
  )
    return 'chat'
  return 'research'
}
