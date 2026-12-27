import { useState } from 'react'
import {
  ArrowLeft,
  ChartNoAxesGantt,
  ChartLine,
  ChartScatter,
  ChevronRight,
  Table2,
  ChartNoAxesCombined,
  Sparkles,
  Upload,
} from 'lucide-react'
import { api, type ResearchModel, type Paper, type Project } from './api'
import { providerNames } from './ResearchOptions'
import { callLabel, type CallUsage } from './usage'
import { PaperList } from './ProjectLibrary'
import { useProject } from './Projects'
import { StudyTable } from './StudyTable'
import { skills, publication, suggestion, type Skill, type TableSkill } from './skillCatalog'
import { associationExample } from './association'
import { proteinExample } from './proteomics'
import { expressionExample } from './expression'
import { survivalExample } from './survival'
import { exampleStudies } from './forest'
import { sampleTable } from './dataset'
import { tableTypes } from './tableFiles'
import './research-skills.css'

type Props = {
  model?: ResearchModel
  reasoning: string
  initial: string
  start?: Skill
  projects: Project[]
  current?: string
  editable: boolean
  openTable: (file: File, sample: boolean, skill: TableSkill) => void
  createProject?: () => void
}

function Publications({
  id,
  model,
  reasoning,
  editable,
}: Pick<Props, 'model' | 'reasoning' | 'editable'> & { id: string }) {
  const { project, error, refresh } = useProject(id)
  const [selected, choose] = useState<Paper[]>([])
  const [open, show] = useState(false)
  if (!project) return <p role="status">{error || 'Opening project library…'}</p>
  const papers = project.papers.filter(publication)
  if (!papers.length)
    return <p>Add saved publications or Zotero records to this project’s Library first.</p>
  return (
    <>
      <div className="skill-start">
        <span>{selected.length} of 5 selected</span>
        <button className="primary" disabled={!selected.length} onClick={() => show(true)}>
          Open evidence table
        </button>
      </div>
      <PaperList papers={papers} selected={selected} choose={choose} />
      {open && (
        <StudyTable
          papers={selected}
          project={id}
          editable={editable}
          guided
          route={model ? { model, reasoning, project: id } : undefined}
          close={(changed) => {
            show(false)
            if (changed) void refresh()
          }}
        />
      )}
    </>
  )
}

const examples = {
  association: {
    csv: associationExample,
    name: 'synthetic-associations.csv',
    label: 'Try synthetic association results',
  },
  proteomics: {
    csv: proteinExample,
    name: 'synthetic-proteomics.csv',
    label: 'Try synthetic protein intensities',
  },
  differential_expression: {
    csv: expressionExample,
    name: 'synthetic-breast-expression.csv',
    label: 'Try synthetic breast tumor profiles',
  },
  kaplan_meier: {
    csv: survivalExample,
    name: 'synthetic-survival.csv',
    label: 'Try 36 synthetic participants',
  },
  forest_plot: {
    csv: exampleStudies,
    name: 'synthetic-fatigue-studies.csv',
    label: 'Try seven synthetic studies',
  },
  paired_outcomes: {
    csv: sampleTable,
    name: 'synthetic-oncology-fatigue.csv',
    label: 'Try 16 synthetic oncology participants',
  },
}
export function skillExample(skill: TableSkill) {
  const { csv, name } = examples[skill]
  return new File([csv], name, { type: 'text/csv' })
}
const icons = {
  association: ChartScatter,
  proteomics: ChartNoAxesCombined,
  differential_expression: ChartScatter,
  kaplan_meier: ChartLine,
  forest_plot: ChartNoAxesGantt,
  compare_studies: Table2,
  paired_outcomes: ChartNoAxesCombined,
}
type Response = {
  toolId: string
  toolVersion: number
  plan: { skill: unknown }
  usage: CallUsage[]
}

export function ResearchSkills({
  model,
  reasoning,
  initial,
  start,
  projects,
  current,
  editable,
  openTable,
  createProject,
}: Props) {
  const [question, write] = useState(initial)
  const [chosen, pick] = useState<Skill | undefined>(start)
  const [project, select] = useState(current ?? '')
  const [suggested, recommend] = useState<Skill | null>()
  const [usage, setUsage] = useState('')
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  async function suggest() {
    if (!model || busy) return
    wait(true)
    fail('')
    recommend(undefined)
    setUsage('')
    try {
      const result = await api<Response>('analysis/plan', 'POST', {
        target: 'skill',
        question: question.trim(),
        route: model.id,
        provider: model.provider,
        model: model.model,
        reasoning,
      })
      recommend(suggestion(result))
      setUsage(result.usage.map(callLabel).join(' · '))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <div className="research-skills">
      {chosen ? (
        <>
          <button
            className="link"
            onClick={() => {
              pick(undefined)
              fail('')
            }}
          >
            <ArrowLeft size={15} /> All skills
          </button>
          <h3>
            {skills[chosen].title} · v{skills[chosen].version}
          </h3>
          {chosen === 'compare_studies' ? (
            <>
              <p>
                Choose publications with comparable endpoints and follow-up windows. Review the
                denominator for each outcome.{' '}
                {editable
                  ? 'Reviews are shared with the project. Model extraction requires a separate preview and approval.'
                  : 'You can inspect and export reviews with read access.'}
              </p>
              {projects.length ? (
                <>
                  <label>
                    Project
                    <select value={project} onChange={(e) => select(e.target.value)}>
                      <option value="">Choose a library</option>
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  {project && (
                    <Publications
                      key={project}
                      id={project}
                      model={model}
                      reasoning={reasoning}
                      editable={editable}
                    />
                  )}
                </>
              ) : (
                <>
                  <p>Start a project and add publications to its Library to compare studies.</p>
                  {createProject && (
                    <button className="primary" onClick={createProject}>
                      New project
                    </button>
                  )}
                </>
              )}
            </>
          ) : (
            <>
              {chosen === 'association' ? (
                <p>
                  Use public summary statistics for a single trait with chromosome, one-based
                  position and raw p-value. Include all tests, even those below the reporting
                  threshold.
                </p>
              ) : chosen === 'proteomics' ? (
                <p>
                  Use one protein or protein group per row, a unique ID and one normalized log₂
                  intensity column per independent biological sample. Keep missing measurements
                  blank. This comparison excludes paired samples and raw spectra.
                </p>
              ) : chosen === 'differential_expression' ? (
                <p>
                  Use one row per gene with normalized log₂ values for independent biological
                  samples, or a complete results table with log₂ fold changes and raw p-values. Raw
                  counts, single cells and paired designs require separate modeling.
                </p>
              ) : chosen === 'kaplan_meier' ? (
                <p>
                  Use one row per participant with a unique ID, elapsed follow-up and a status code.
                  Optionally compare up to four cohorts. Confirm a common time origin, endpoint and
                  right censoring before estimating survival. Optionally select a log-rank test or
                  Cox regression with fixed baseline predictors. With a competing event, review the codes for cumulative incidence.
                </p>
              ) : chosen === 'forest_plot' ? (
                <p>
                  Use one study per row with a label, estimate and two confidence bounds. Check that
                  the outcome, time point, measure and comparison match across rows. No pooled
                  estimate is calculated.
                </p>
              ) : (
                <p>
                  Use one row per participant with a unique ID and two measurements in the same
                  units. Confirm visit order and inspect incomplete pairs before approving a browser
                  Python run.
                </p>
              )}
              <p>
                Choose a public or synthetic {chosen === 'association' ? 'CSV or TSV' : 'CSV, TSV or Excel sheet'} up to{' '}
                {chosen === 'association'
                  ? '256 MiB (also .csv.gz or .tsv.gz, 256 MiB expanded, 2 million rows and 24 million cells)'
                  : chosen === 'differential_expression' || chosen === 'proteomics'
                    ? '16 MiB'
                    : '1 MiB'}
                . The file stays in this browser. This step makes no model calls.
              </p>
              <label className="skill-file">
                <Upload size={17} /> Choose a table
                <input
                  type="file"
                  accept={chosen === 'association' ? '.csv,.tsv,.csv.gz,.tsv.gz' : tableTypes}
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) openTable(file, false, chosen)
                  }}
                />
              </label>
              <button
                className="subtle"
                onClick={() => openTable(skillExample(chosen), true, chosen)}
              >
                {examples[chosen].label}
              </button>
            </>
          )}
        </>
      ) : (
        <>
          <p>
            Choose a workflow directly or ask Solvio which one fits. You review the inputs before
            anything runs.
          </p>
          {model && (
            <section className="skill-suggest">
              <label>
                Research question
                <textarea
                  rows={2}
                  disabled={busy}
                  value={question}
                  placeholder="How did fatigue change between baseline and week 8 for the same participants?"
                  onChange={(e) => {
                    write(e.target.value)
                    recommend(undefined)
                    fail('')
                    setUsage('')
                  }}
                />
              </label>
              <small>
                One model call to {providerNames[model.provider] || model.provider} / {model.model}{' '}
                · {reasoning || 'default'} reasoning. Only the question above is sent. Leave out
                sensitive information.
              </small>
              {question.trim().length > 2000 && <p>Shorten the question to 2,000 characters.</p>}
              <button
                className="subtle"
                disabled={busy || !question.trim() || question.trim().length > 2000}
                onClick={suggest}
              >
                <Sparkles size={16} />
                {busy ? 'Checking…' : 'Suggest a skill'}
              </button>
              {usage && <small>{usage}</small>}
              {error && <p role="alert">{error}</p>}
            </section>
          )}
          <div role="status">
            {suggested === null ? (
              <p>No clear match. Continue in regular chat or choose directly.</p>
            ) : (
              suggested && <p>{skills[suggested].reason} Confirm the fit before continuing.</p>
            )}
          </div>
          {(Object.keys(skills) as Skill[]).map((id) => {
            const item = skills[id],
              Icon = icons[id]
            return (
              <button
                key={id}
                className={'skill-item' + (suggested === id ? ' recommended' : '')}
                disabled={busy}
                onClick={() => pick(id)}
              >
                <Icon size={21} />
                <span>
                  <strong>{item.title}</strong>{' '}
                  <small>
                    v{item.version}
                    {suggested === id ? ' · Suggested' : ''}
                  </small>
                  <span>{item.description}</span>
                  <small>{item.output}</small>
                </span>
                <ChevronRight size={17} />
              </button>
            )
          })}
        </>
      )}
    </div>
  )
}
