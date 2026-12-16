import { sampleTable } from './dataset.ts'
import { exampleSchedule, secondStudyExample, studyExample, type Schedule } from './longitudinal.ts'

export type Study = {
  title: string
  label: string
  file: string
  csv: string
  participant: string
  first: string
  second: string
  unit: string
  schedule?: Schedule
  question?: string
  timing?: string
}

export const studies = [
  {
    title: 'Synthetic imaging · Lesion diameter',
    label: 'Lesion diameter',
    timing: 'Week 12',
    file: 'synthetic-imaging.csv',
    participant: 'Participant ID',
    first: 'Baseline lesion diameter (mm)',
    second: 'Week 12 lesion diameter (mm)',
    unit: 'mm',
    question: 'Estimate paired change in lesion diameter in mm from baseline to week 12.',
  },
  {
    title: 'Synthetic spirometry · FEV1',
    label: 'Lung function',
    timing: 'Month 3',
    file: 'synthetic-spirometry.csv',
    participant: 'Subject ID',
    first: 'Baseline FEV1 (L)',
    second: 'Month 3 FEV1 (L)',
    unit: 'L',
    question: 'Estimate paired change in FEV1 in liters from baseline to month 3.',
  },
  {
    title: 'Synthetic hematology · Lymphocytes',
    label: 'Lymphocyte counts',
    timing: '4 visits · Day 56',
    file: 'synthetic-lymphocytes.csv',
    participant: 'Participant',
    first: 'Study day',
    second: 'Absolute lymphocyte count',
    unit: 'cells/µL',
    schedule: {
      days: [0, 14, 28, 56],
      tolerance: 2,
      target: 56,
      endpoint: 'Absolute lymphocyte count',
    },
    question:
      'Track absolute lymphocyte count on days 0, 14, 28, 56 (±2 days). Compare day 56 with baseline.',
  },
] satisfies Omit<Study, 'csv'>[]

const fatigue = {
  title: 'Synthetic fatigue over 12 weeks',
  label: 'Try longitudinal example',
  file: 'synthetic-visits.csv',
  csv: studyExample,
  participant: 'Participant',
  first: 'Study day',
  second: exampleSchedule.endpoint,
  unit: 'points',
  schedule: exampleSchedule,
}
export const fatigueExamples: Study[] = [
  {
    title: 'Synthetic fatigue change',
    label: 'Try paired example',
    file: 'synthetic-fatigue.csv',
    csv: sampleTable,
    participant: 'ID',
    first: 'Baseline fatigue',
    second: 'Week 8 fatigue',
    unit: 'points',
  },
  fatigue,
  {
    ...fatigue,
    title: 'Synthetic fatigue · Site B',
    label: 'Try second cohort',
    file: 'synthetic-site-b.csv',
    csv: secondStudyExample,
  },
]
