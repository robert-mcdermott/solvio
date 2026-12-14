import { PopulationExplorer } from './PopulationExplorer'
import { studyPopulation } from './population'
import type { CohortLabel } from './cohortReviews'
import { lazy, Suspense, useState } from 'react'
import { Download, Table2, FolderPlus, FileText } from 'lucide-react'
import { api, download, type Source, type Paper, type Project } from './api'
import { StudyTable } from './StudyTable'
import { Modal } from './Dialogs'
import {
  fieldCoverage,
  outcomeQuestions,
  outcomeLabels,
  methodQuestions,
  studyPairs,
  pairCsv,
  type OutcomeField,
  type ReviewField,
  passage,
  reviewCsv,
  type ReviewTable,
} from './reviewTable'
import './study-review.css'

const SynthesisReport = lazy(() => import('./SynthesisReport'))

function SaveReview({ run, projects }: { run: string; projects: Project[] }) {
  const [open, show] = useState(false)
  const [project, choose] = useState('')
  const [papers, setPapers] = useState<Paper[]>()
  const [busy, working] = useState(false)
  const [error, report] = useState('')
  async function save() {
    working(true)
    report('')
    try {
      const result = await api<{ papers: Paper[] }>('projects/' + project + '/evidence', 'POST', {
        action: 'import',
        run,
      })
      setPapers(result.papers)
      show(false)
    } catch (e) {
      report((e as Error).message)
    } finally {
      working(false)
    }
  }
  return (
    <>
      <button
        className="subtle"
        onClick={() => {
          report('')
          show(true)
        }}
      >
        <FolderPlus size={15} />
        Save to project
      </button>
      {open && (
        <Modal
          title="Save study review"
          close={() => {
            if (!busy) show(false)
          }}
        >
          {projects.length ? (
            <div className="stack">
              <label>
                Destination project
                <select value={project} onChange={(e) => choose(e.target.value)} disabled={busy}>
                  <option value="">Choose a project</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Everyone with project access can see these publications, excerpts, original passage
                choices and model details. Your question, answer, screening notes and skipped papers
                stay in this chat.
              </p>
              <p>
                Opening the evidence table preserves existing corrections and makes no model call.
              </p>
              {error && <p role="alert">{error}</p>}
              <button className="primary" onClick={save} disabled={busy || !project}>
                {busy ? 'Saving…' : 'Save and review evidence'}
              </button>
            </div>
          ) : (
            <p>Create a project in this workspace first, then reopen this chat.</p>
          )}
        </Modal>
      )}
      {papers && (
        <StudyTable project={project} papers={papers} editable close={() => setPapers(undefined)} />
      )}
    </>
  )
}

const methodLabels: Record<string, string> = {
  different_counts: 'Enrollment and analysis',
  larger_count: 'Larger analysis count',
  shared_count: 'Shared count passage',
  denominator: 'Analysis denominator',
  enrollment: 'Enrollment',
  completion: 'Survey completion',
  missing_method: 'Missing data',
  endpoint: 'Endpoint or result',
  planned_only: 'Planned endpoint',
  visit: 'Follow-up timing',
}

function MethodsChecks({
  table,
  inspect,
}: {
  table: ReviewTable
  inspect: (index: number) => void
}) {
  const items = methodQuestions(table)
  const [index, setIndex] = useState(0)
  if (!items.length) return null
  const { row, check } = items[index] ?? items[0]
  return (
    <details className="methods-checks">
      <summary>
        Methods checks · {items.length} {items.length === 1 ? 'question' : 'questions'}
      </summary>
      <p>These rules flag passages to review. Check the full study before drawing conclusions.</p>
      <div role="group" aria-label="Methods questions" className="sample-fields">
        {items.map(({ row: r, check: c }, i) => (
          <button
            key={r.source + '-' + c.code}
            aria-pressed={c === check}
            onClick={() => setIndex(i)}
          >
            [{r.source}] {methodLabels[c.code] ?? 'Check passages'}
          </button>
        ))}
      </div>
      <div className="methods-evidence">
        <strong>{check.question}</strong>
        <dl>
          {check.fields.map((key) => {
            const text = passage(row, key)
            return (
              <div key={key}>
                <dt>
                  {outcomeLabels[key]} {text && '· §' + row.fields[key]}
                </dt>
                <dd>{text ?? <em>No passage selected</em>}</dd>
              </div>
            )
          })}
        </dl>
        <button className="link" onClick={() => inspect(row.source - 1)}>
          Open excerpt [{row.source}]
        </button>
      </div>
    </details>
  )
}

function CrossStudyChecks({
  cohortReviews,
  table,
  sources,
  inspect,
}: {
  cohortReviews?: CohortLabel[]
  table: ReviewTable
  sources: Source[]
  inspect: (index: number) => void
}) {
  const items = studyPairs(table)
  const [index, select] = useState(0)
  if (!items.length) return null
  const { pair, label, rows } = items[index] ?? items[0]
  const overlaps = items.filter((item) => item.pair.signal === 'overlap').length
  const opposing = items.filter((item) => item.pair.signal === 'opposite').length
  const context: [ReviewField, string][] =
    table.template === 'outcomes'
      ? [
          ['population', 'Population'],
          ['instrument', 'Instrument'],
          ['window', 'Assessment window'],
          ['analyzed', 'Analyzed'],
          ['missing', 'Missing data'],
        ]
      : [
          ['population', 'Population'],
          ['design', 'Study design'],
          ['methods', 'Methods'],
          ['size', 'Sample size'],
          ['limitations', 'Limitations'],
        ]
  return (
    <details className="cross-study" open={opposing + overlaps > 0}>
      <summary>
        Cross-study checks · {items.length} {items.length === 1 ? 'pair' : 'pairs'}
        {overlaps > 0 && <span> · {overlaps} with possible overlap</span>}
        {opposing > 0 && <span> · {opposing} with opposite directions</span>}
      </summary>
      <p>
        These checks compare wording in selected results. A difference alone cannot establish a
        contradiction. Check the full reports and whether participants overlap.
      </p>
      {overlaps > 0 && (
        <PopulationExplorer
          data={studyPopulation(table, sources, cohortReviews)}
          current={String(index)}
          choose={(key) => select(Number(key))}
        />
      )}
      <div className="pair-controls">
        <label>
          Study pair
          <select value={index} onChange={(e) => select(Number(e.target.value))}>
            {items.map(({ pair: p, label: l }, i) => (
              <option key={i} value={i}>
                [{p.left}] and [{p.right}] · {l}
              </option>
            ))}
          </select>
        </label>
        <button
          className="subtle"
          onClick={() => download('solvio-study-pairs.csv', pairCsv(table, sources), 'text/csv')}
        >
          <Download size={15} />
          Pairs CSV
        </button>
      </div>
      <div className="pair-finding" aria-live="polite">
        <strong>
          {label}
          {pair.outcome && ' · ' + pair.outcome}
        </strong>
        <div>{pair.reason}</div>
      </div>
      <div className="pair-passages">
        {rows.map((row, i) => {
          const direction = pair.directions?.[i]
          return (
            <section key={row.source}>
              <button className="link" onClick={() => inspect(row.source - 1)}>
                Open excerpt [{row.source}]
              </button>
              <h4>{sources[row.source - 1].title}</h4>
              <div className="pair-quote">
                {row.fields.outcomes ? (
                  <>
                    <b>
                      §{row.fields.outcomes}
                      {direction && (direction === 'up' ? ' · ↑ Increased' : ' · ↓ Decreased')}
                    </b>
                    <div>{passage(row, 'outcomes')}</div>
                  </>
                ) : (
                  <em>No result passage selected</em>
                )}
              </div>
            </section>
          )
        })}
      </div>
      <details className="pair-context">
        <summary>Compare populations and methods</summary>
        {context.map(([key, title]) => (
          <div key={key}>
            <strong>{title}</strong>
            <div className="pair-passages">
              {rows.map((row) => (
                <div key={row.source}>
                  <b>[{row.source}] </b>
                  {passage(row, key) ? (
                    '§' + row.fields[key] + ' ' + passage(row, key)
                  ) : (
                    <em>No passage selected</em>
                  )}
                </div>
              ))}
            </div>
          </div>
        ))}
      </details>
    </details>
  )
}

export function StudyReview({
  cohortReviews,
  projects,
  run,
  screened,
  reportReady,
  table,
  sources,
  inspect,
}: {
  cohortReviews?: CohortLabel[]
  run: string
  projects?: Project[]
  screened: boolean
  reportReady: boolean
  table: ReviewTable
  sources: Source[]
  inspect: (index: number) => void
}) {
  const [report, showReport] = useState(false)
  const outcomes = table.template === 'outcomes'
  const [field, pick] = useState<ReviewField>(outcomes ? 'analyzed' : 'outcomes')
  const covered = table.rows.filter((r) => Object.keys(r.quotes).length > 0).length
  return (
    <section className="review-sample" aria-label="Study review">
      <div className="sample-head">
        <Table2 size={18} />
        <strong>{outcomes ? 'Outcomes & follow-up' : 'Study review'}</strong>
        <span>
          v{table.version} · {covered} of {table.rows.length} abstracts with selections
        </span>
        <button
          className="subtle"
          onClick={() => download('solvio-study-review.csv', reviewCsv(table, sources), 'text/csv')}
        >
          <Download size={15} /> CSV
        </button>
        {reportReady && covered > 0 && (
          <button className="subtle" onClick={() => showReport(true)}>
            <FileText size={15} />
            Synthesis report
          </button>
        )}
        {projects && !!table.rows.length && <SaveReview run={run} projects={projects} />}
      </div>
      {report && (
        <Suspense fallback={<p role="status">Opening report…</p>}>
          <SynthesisReport run={run} close={() => showReport(false)} />
        </Suspense>
      )}
      <p>
        {screened
          ? 'These abstracts were selected through researcher screening.'
          : 'Solvio sampled up to five abstracts across the searches.'}{' '}
        {outcomes && 'Counts show abstracts with a proposed passage per field. '}Check the proposed
        passages against the original records. A missing selection does not mean the paper omitted
        the detail.
      </p>
      {!!table.rows.length && (
        <>
          <div
            role="group"
            aria-label="Study field"
            className={outcomes ? 'outcome-fields' : 'sample-fields'}
          >
            {fieldCoverage(table).map(({ key, label, count }) => (
              <button key={key} aria-pressed={field === key} onClick={() => pick(key)}>
                {label}
                {outcomes && (
                  <span
                    aria-label={count + ' of ' + table.rows.length + ' abstracts with passages'}
                  >
                    {count}/{table.rows.length}
                  </span>
                )}
              </button>
            ))}
          </div>
          {outcomes && (
            <p className="field-question" aria-live="polite">
              {outcomeQuestions[field as OutcomeField]}
            </p>
          )}
          {table.rows.map((row) => {
            const text = passage(row, field)
            return (
              <div key={row.source} className="sample-row">
                <button className="sample-paper" onClick={() => inspect(row.source - 1)}>
                  <b>[{row.source}]</b> {sources[row.source - 1].title}
                </button>
                {text ? (
                  <div>
                    <b>§{row.fields[field]}</b> {text}
                  </div>
                ) : (
                  <em>No passage selected</em>
                )}
              </div>
            )
          })}
        </>
      )}
      <CrossStudyChecks
        cohortReviews={cohortReviews}
        table={table}
        sources={sources}
        inspect={inspect}
      />
      {outcomes && <MethodsChecks table={table} inspect={inspect} />}
      {!!table.skipped.length && (
        <details>
          <summary>Outside the sample · {table.skipped.length}</summary>
          {table.skipped.map((item) => (
            <div key={item.source} className="sample-row">
              <button className="sample-paper" onClick={() => inspect(item.source - 1)}>
                <b>[{item.source}]</b> {sources[item.source - 1].title}
              </button>
              <em>{item.reason}</em>
            </div>
          ))}
        </details>
      )}
    </section>
  )
}
