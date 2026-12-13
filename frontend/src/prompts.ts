import {
  BookOpen,
  ChartNoAxesCombined,
  Dna,
  ListTree,
  FlaskConical,
  Microscope,
  Network,
} from 'lucide-react'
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
  question: string
}[] = [
  {
    label: 'Literature review',
    icon: BookOpen,
    topic: 'jade',
    mode: 'papers',
    question: 'What drives T cell exhaustion in solid tumors?',
  },
  {
    label: 'Genomics',
    icon: Dna,
    topic: 'purple',
    mode: 'research',
    question: 'How do BRCA1 and BRCA2 differ in DNA repair?',
  },
  {
    label: 'Clinical trials',
    icon: FlaskConical,
    topic: 'blue',
    mode: 'trials',
    question: 'Find CAR T-cell trials for multiple myeloma.',
  },
  {
    label: 'Biomarkers',
    icon: Microscope,
    topic: 'jade',
    mode: 'papers',
    question: 'What does ctDNA reveal about colorectal cancer recurrence?',
  },
  {
    label: 'Study design',
    icon: ChartNoAxesCombined,
    topic: 'purple',
    mode: 'chat',
    question: 'How can immortal time bias distort a cohort study?',
  },
  {
    label: 'Immunology',
    icon: Network,
    topic: 'blue',
    mode: 'research',
    question: 'How do macrophages shape the tumor microenvironment?',
  },
  {
    label: 'Clinical trials',
    icon: FlaskConical,
    topic: 'jade',
    mode: 'trials',
    question: 'Compare endpoints in melanoma immunotherapy trials.',
  },
  {
    label: 'Transcriptomics',
    icon: Dna,
    topic: 'purple',
    mode: 'papers',
    question: 'What are the limitations of spatial transcriptomics?',
  },
  {
    label: 'Biostatistics',
    icon: ChartNoAxesCombined,
    topic: 'blue',
    mode: 'chat',
    question: 'When should I use a competing risks model?',
  },
]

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
