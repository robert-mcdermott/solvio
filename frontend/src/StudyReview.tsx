import { useState } from 'react'
import { Download, Table2, FolderPlus } from 'lucide-react'
import { api, download, type Source, type Paper, type Project } from './api'
import { StudyTable } from './StudyTable'
import { Modal } from './Dialogs'
import {
  fieldCoverage,
  outcomeQuestions,
  outcomeLabels,
  methodQuestions,
  type OutcomeField,
  type ReviewField,
  passage,
  reviewCsv,
  type ReviewTable,
} from './reviewTable'
import './study-review.css'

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

export function StudyReview({
  projects,
  run,
  screened,
  table,
  sources,
  inspect,
}: {
  run: string
  projects?: Project[]
  screened: boolean
  table: ReviewTable
  sources: Source[]
  inspect: (index: number) => void
}) {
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
        {projects && !!table.rows.length && <SaveReview run={run} projects={projects} />}
      </div>
      <p>
        {screened
          ? 'You selected these abstracts during screening.'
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
