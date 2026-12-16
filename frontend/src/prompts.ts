import {
  BookOpen,
  ChartNoAxesCombined,
  Dna,
  GitBranch,
  ListTree,
  FlaskConical,
  Microscope,
  Network,
} from 'lucide-react'
import type { StudyTemplate } from './reviewTable'
import type { Mode, Tool } from './api'

export const modes = {
  research: {
    label: 'Research',
    icon: Microscope,
    detail: 'Search selected public sources',
  },
  deep: {
    label: 'Deep research',
    icon: Network,
    detail: 'Compare sources and check cited claims',
  },
  investigation: {
    label: 'Investigation',
    icon: ListTree,
    detail: 'Review a plan and investigate the evidence',
  },
  papers: {
    label: 'Literature',
    icon: BookOpen,
    detail: 'Search PubMed abstracts',
  },
  trials: {
    label: 'Clinical trials',
    icon: FlaskConical,
    detail: 'Search the ClinicalTrials.gov registry',
  },
  chat: {
    label: 'Fast chat',
    icon: ChartNoAxesCombined,
    detail: 'Discuss without an external search',
  },
}

export const prompts: {
  label: string
  icon: typeof BookOpen
  topic: string
  mode: Mode
  studyTemplate?: StudyTemplate
  question: string
}[] = [
  {
    label: 'Literature review',
    icon: BookOpen,
    topic: 'jade',
    mode: 'papers',
    question:
      'Which studies distinguish T cell exhaustion from transient activation in solid tumors? Compare their evidence.',
  },
  {
    label: 'Variant evidence',
    icon: Dna,
    topic: 'purple',
    mode: 'research',
    question:
      'Which studies replicate colorectal cancer risk associations at 8q24, and which test a mechanism?',
  },
  {
    label: 'Clinical trials',
    icon: FlaskConical,
    topic: 'blue',
    mode: 'trials',
    question:
      'Compare eligibility and primary endpoints in registered CAR T-cell trials for relapsed multiple myeloma.',
  },
  {
    label: 'Biomarkers',
    icon: Microscope,
    topic: 'jade',
    mode: 'papers',
    question:
      'How does ctDNA sampling time vary across studies of recurrence after colorectal cancer surgery?',
  },
  {
    label: 'Outcomes & follow-up',
    icon: ListTree,
    topic: 'blue',
    mode: 'investigation',
    studyTemplate: 'outcomes',
    question:
      'How do oncology studies measure patient-reported fatigue at follow-up? Compare instruments, time points, numbers analyzed and handling of missing scores.',
  },
  {
    label: 'Study design',
    icon: ChartNoAxesCombined,
    topic: 'purple',
    mode: 'chat',
    question:
      'Review a cohort design where exposure begins after enrollment. How could immortal time bias affect the estimate?',
  },
  {
    label: 'Immunology',
    icon: Network,
    topic: 'blue',
    mode: 'research',
    question:
      'Which studies of tumor-associated macrophages in breast cancer report independent validation cohorts?',
  },
  {
    label: 'Clinical trials',
    icon: FlaskConical,
    topic: 'jade',
    mode: 'trials',
    question:
      'Which registered pulmonary fibrosis trials measure forced vital capacity? Compare follow-up schedules and include registry IDs.',
  },
  {
    label: 'Transcriptomics',
    icon: Dna,
    topic: 'purple',
    mode: 'papers',
    question:
      'How do spatial transcriptomics studies of breast tumors account for variation between donors?',
  },
  {
    label: 'Biostatistics',
    icon: ChartNoAxesCombined,
    topic: 'blue',
    mode: 'chat',
    question:
      'For a relapse analysis with death as a competing event, compare the questions answered by cumulative incidence and cause-specific hazards.',
  },
]

export const pipelinePrompts: Record<'personal' | 'project', (typeof prompts)[number]> = {
  personal: {
    label: 'Nextflow sample',
    icon: GitBranch,
    topic: 'blue',
    mode: 'chat',
    question: 'Run the Week 8 fatigue workflow on synthetic data and plot the observed scores.',
  },
  project: {
    label: 'Project pipeline',
    icon: GitBranch,
    topic: 'purple',
    mode: 'chat',
    question:
      'Propose a differential abundance pipeline run on synthetic data to compare Basal and Luminal expression.',
  },
}

export function searchOptions(tools: Tool[]) {
  const pubmed = tools.find((t) => t.name === 'PubMed')?.service
  const trials = tools.some((t) => t.name === 'ClinicalTrials.gov')
  const fullText = tools.some((t) => t.name === 'PubMed Central')
  function available(mode: Mode) {
    if (mode === 'papers' || mode === 'investigation') return !!pubmed
    if (mode === 'trials') return trials
    return mode === 'chat' || tools.length > 0
  }
  const suggestions = prompts.filter((p) => available(p.mode) && (pubmed || p.mode !== 'research'))
  return { pubmed, trials, fullText, available, suggestions }
}

export const WEB = 'Web search'
export function withoutWeb(selected: string[]) {
  return selected.filter((name) => name !== WEB)
}

// The shortcut adds web discovery to the usual literature sources. Explicit
// selections (including web alone) remain available in the source picker.
export function addWeb(tools: Tool[], mode: Mode, selected: string[]) {
  if (
    !['research', 'deep'].includes(mode) ||
    !tools.some((t) => t.name === WEB) ||
    selected.includes(WEB) ||
    selected.length >= 5
  )
    return selected
  const { pubmed, fullText } = searchOptions(tools)
  const base = selected.length
    ? selected
    : [
        ...(pubmed && fullText && mode === 'deep' ? ['PubMed Central'] : []),
        ...(pubmed ? ['PubMed'] : []),
      ]
  return [...base, WEB]
}

export function labReview(tools: Tool[], mode: Mode, selected: string[]) {
  if (mode === 'chat') return { required: [], conditional: false }
  const manual = (mode === 'deep' || mode === 'research') && selected.length > 0
  const planned = manual
    ? selected
    : mode === 'trials'
      ? ['ClinicalTrials.gov']
      : mode === 'deep'
        ? ['PubMed Central', 'PubMed']
        : ['PubMed']
  const review = tools.filter((t) => t.reviewRequired).map((t) => t.name)
  return {
    required: planned.filter((name) => review.includes(name)),
    conditional:
      !manual && (mode === 'deep' || mode === 'research') && review.includes('ClinicalTrials.gov'),
  }
}

// Keep indices in the original string, even if the surrounding text expands in uppercase.
export function trialMention(text: string, id: string) {
  const matches = text.matchAll(/(?<![\p{L}\p{N}_])NCT[0-9]{8}(?![\p{L}\p{N}_])/giu)
  for (const match of matches) {
    if (match[0].toUpperCase() !== id) continue
    const start = match.index!
    const end = start + match[0].length
    return {
      before: (start > 85 ? '…' : '') + text.slice(Math.max(0, start - 85), start),
      id: match[0],
      after: text.slice(end, end + 85) + (text.length > end + 85 ? '…' : ''),
    }
  }
}
