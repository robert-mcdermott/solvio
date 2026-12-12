import { BookOpen, ChartNoAxesCombined, Dna, FlaskConical, Microscope, Network } from 'lucide-react'
import type { Mode } from './api'

export const modes = {
  research: {
    label: 'Research',
    icon: Microscope,
    detail: 'Search PubMed and add trials when relevant',
  },
  deep: { label: 'Deep research', icon: Network, detail: 'Compare sources and check cited claims' },
  papers: { label: 'Literature', icon: BookOpen, detail: 'Search PubMed abstracts via Europe PMC' },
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
