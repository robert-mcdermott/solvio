import type { Paper } from './api'
import type { Dataset } from './dataset'
import { isMissing } from './descriptive.ts'
import type { PythonPlan } from './pythonDraft'
import { index } from './dataPlans.ts'

export const skills = {
  compare_studies: {
    version: 1,
    title: 'Compare studies',
    description:
      'Trace study designs, denominators and findings to quoted passages in a project library.',
    output: 'Reviewed evidence table and CSV',
    reason: 'This question calls for a side-by-side review of published evidence.',
  },
  forest_plot: {
    version: 1,
    title: 'Forest plot',
    description:
      'Compare reported estimates and confidence intervals across studies from CSV or TSV.',
    output: 'Interactive figure, SVG, row review and replay JSON',
    reason: 'This question calls for plotting reported study estimates and their intervals.',
  },
  kaplan_meier: {
    version: 1,
    title: 'Kaplan–Meier survival',
    description:
      'Estimate survival over time from individual event or right-censoring times in CSV or TSV.',
    output: 'Interactive curves, numbers at risk, SVG and event table CSV',
    reason: 'This question calls for a descriptive time-to-event analysis with right censoring.',
  },
  paired_outcomes: {
    version: 1,
    title: 'Check paired outcomes',
    description:
      'Check participant IDs and estimate mean change between two visits in a CSV or TSV.',
    output: 'Paired plot, 95% bootstrap interval and run record',
    reason: 'This question calls for comparing two measurements on the same participants.',
  },
} as const
export type Skill = keyof typeof skills
export type TableSkill = Exclude<Skill, 'compare_studies'>
export function suggestion(response: {
  toolId: string
  toolVersion: number
  plan: { skill: unknown }
}): Skill | null {
  const choice = response.plan?.skill
  if (
    response.toolId !== 'suggest_skill' ||
    response.toolVersion !== 1 ||
    (choice !== null && (typeof choice !== 'string' || !Object.hasOwn(skills, choice)))
  )
    throw Error('Unrecognized skill suggestion. Choose a skill directly.')
  return choice as Skill | null
}
export function publication(paper: Paper) {
  return ['PubMed', 'PubMed Central', 'OpenAlex', 'Semantic Scholar', 'Zotero'].includes(
    paper.source.kind,
  )
}

// The ID stays in this tab. Neither its label nor its values are exported.
export function checkParticipants(table: Dataset, key: string, plan: PythonPlan) {
  if (!key) return 'Select a participant ID column to check pairing.'
  if (key === plan.x || key === plan.y)
    return 'Use a participant ID distinct from both measurements.'
  const ids = new Map<string, number>()
  for (const [i, row] of table.rows.entries()) {
    const id = row[index(key)]?.trim()
    if (!id || isMissing(id, 'common'))
      return 'Missing participant ID in data row ' + (i + 1) + '. Check the input before pairing.'
    if (ids.has(id))
      return (
        'Repeated participant ID in data rows ' +
        ids.get(id) +
        ' and ' +
        (i + 1) +
        '. Use one row per participant.'
      )
    ids.set(id, i + 1)
  }
  return ''
}
