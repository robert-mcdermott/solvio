import type { Mode, Tool, Turn } from './api'
import { trialSiteRequest } from './trialInventoryData.ts'

export type InventoryRoute = {
  source: 'ClinicalTrials.gov' | 'NIH RePORTER' | 'PubMed'
  mode: 'trials' | 'research' | 'papers'
  tools: string[]
  purpose: string
}

const trials: InventoryRoute = {
  source: 'ClinicalTrials.gov',
  mode: 'trials',
  tools: [],
  purpose: 'Registered studies',
}
const grants: InventoryRoute = {
  source: 'NIH RePORTER',
  mode: 'research',
  tools: ['NIH RePORTER'],
  purpose: 'Recipient awards',
}
const papers: InventoryRoute = {
  source: 'PubMed',
  mode: 'papers',
  tools: [],
  purpose: 'Publication inventory',
}

// Local preview only. The server validates scope and workspace policy on Send.
export function inventoryRoute(
  question: string,
  available: Tool[],
  mode: Mode,
  selected: string[],
  previous?: Turn,
): InventoryRoute | undefined {
  if (mode !== 'chat' && (!['research', 'deep'].includes(mode) || selected.length)) return
  const q = question.trim().replace(/\s+/g, ' ')
  if (
    !q ||
    /\b(?:web|online|internet|deadlines?|opportunities|announcements?)\b/i.test(q) ||
    /\b(?:blood|cell|platelet|neutrophil|lymphocyte) counts?\b/i.test(q) ||
    /\b(?:do not|don't|never|without) (?:use|using|search|searching|look|looking|query|querying)\b/i.test(
      q,
    ) ||
    /\b(?:explain|write|translate|compare|summarize|why|outcomes?|eligibility|endpoints?|criteria|patients?|participants?|subjects?|web search)\b/i.test(
      q,
    )
  )
    return
  const recipient = /\b(?:grants?|awards?|funding)\b/i.test(q)
  const publication =
    /\b(?:papers|publications|articles|abstracts|PMIDs|PubMed|bibliography)\b/i.test(q)
  const site = trialSiteRequest(q)
  const trial = /\b(?:trials|ClinicalTrials\.gov)\b/i.test(q) || site
  if (Number(recipient) + Number(publication) + Number(trial) > 1) return
  const publicationTotals =
    /\b(?:how many|count|inventory|export|download|breakdown|(?:list|show|find|get) (?:me )?(?:all|every)|by year|by publication year|bibliography|publication trends?)\b/i.test(
      q,
    )
  if (trial && available.some((t) => t.registrySearch)) {
    if (site) return { ...trials, purpose: 'Recruiting at the named facility' }
    if (
      /\b(?:how many|count|inventory|export|download|breakdown|(?:list|show|find|get) (?:me )?(?:all|every))\b/i.test(
        q,
      )
    )
      return trials
  }
  if (publication && publicationTotals && available.some((t) => t.publicationSearch)) return papers
  if (!available.some((t) => t.recipientSearch)) return
  if (
    recipient &&
    /\b(?:how|who) many (?:active |current |ongoing )?(?:nih )?(?:research )?(?:grants|awards)\b/i.test(
      q,
    )
  )
    return grants
  const period =
    /\b(?:past|last|previous) (?:one|two|three|four|five|[1-5]) (?:completed )?(?:fiscal )?years?\b/i.test(
      q,
    )
  if (
    recipient &&
    /\b(?:university|college|institute|hospital|center|centre|school|foundation|clinic|laborator(?:y|ies))\b/i.test(
      q,
    ) &&
    (period || /\b(?:active|current|currently|ongoing)\b/i.test(q))
  )
    return grants
  const name = previous?.searches[0]?.portfolio?.recipient ?? previous?.plan.portfolio?.recipient
  if (
    name &&
    previous?.status === 'complete' &&
    previous.searches[0]?.portfolio &&
    /^(?:please )?(?:graph|plot|chart|show|count|break down) (?:me |those |these |them |the |grants |awards |funding |counts? |and |amounts? |over |for |in )*(?:past|last|previous) /i.test(
      q,
    ) &&
    period
  )
    return { ...grants, purpose: 'Recipient awards · ' + name }
}
