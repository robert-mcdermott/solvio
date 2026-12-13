import { skills } from './skillCatalog'
import { useEffect, useState } from 'react'
import { ArrowLeft, Download, ScanText, FileText } from 'lucide-react'
import { api, download, type Paper } from './api'
import { Modal } from './Dialogs'
import type { SearchRoute } from './LibrarySearch'
import { PublicationAlerts } from './PublicationAlerts'
import { callLabel, type CallUsage } from './usage'
import { reviewFields, type ReviewField as Field } from './reviewTable'
import { evidenceBrief } from './evidenceBrief'
import { cell, decisions, evidenceCsv, columns, type Review, type Study } from './studyEvidence'
import './study-table.css'

type Result = { rows: Study[]; usage: CallUsage[] }
type Position = { index: number; field: Field }
type Edit = Pick<Review, 'passage' | 'note' | 'status'> & {
  stage: 'single' | 'first' | 'second' | 'resolve'
}
const versions = (rows: Study[]) => rows.map(({ id, version }) => ({ id, version }))

function PaperTitle({ paper }: { paper: Paper }) {
  const s = paper.source
  return (
    <div className="study-source">
      <small>
        {s.kind}
        {s.type && ' · ' + s.type}
        {s.publicationYear ? ' · ' + s.publicationYear : ''}
      </small>
      {s.url ? (
        <a href={s.url} target="_blank" rel="noreferrer">
          {s.title}
        </a>
      ) : (
        <strong>{s.title}</strong>
      )}
      <PublicationAlerts source={s} />
    </div>
  )
}

function Inspect({
  row,
  field,
  paper,
  save,
  busy,
}: {
  row: Study
  field: Field
  paper: Paper
  save?: (data: Edit) => void
  busy: boolean
}) {
  const current = cell(row, field)
  const review = row.reviews[field]
  const [requestSecond, request] = useState(false)
  const pair = row.pairs?.[field]
  const pending = pair?.state === 'pending'
  const resolving = pair?.state === 'disputed'
  const edit =
    save && (!pair || resolving || (pair.state === 'pending' && pair.canSecond)) ? save : undefined
  const stage: Edit['stage'] = pending
    ? 'second'
    : resolving
      ? 'resolve'
      : requestSecond
        ? 'first'
        : 'single'
  const [passage, pick] = useState(current.passage)
  const [conflict, flag] = useState(review?.status === 'conflict')
  const [note, write] = useState(review?.note ?? '')
  const status =
    passage === undefined ? undefined : !passage ? 'missing' : conflict ? 'conflict' : 'verified'
  const origin = row.origin
  return (
    <div className="study-inspect">
      <div>
        <PaperTitle paper={paper} />
        <p>{edit ? 'Choose the passage that supports this field.' : 'Saved excerpt'}</p>
        <div className="study-passages">
          {(edit || current.passage === null
            ? [...row.passages, 'Not reported in excerpt']
            : row.passages
          ).map((text, i) => {
            const id = i === row.passages.length ? null : i + 1
            return (
              <label key={i} className={passage === id ? 'chosen' : ''}>
                {edit && (
                  <input
                    type="radio"
                    name="passage"
                    checked={passage === id}
                    disabled={busy}
                    onChange={() => pick(id)}
                  />
                )}
                <span>
                  {id && <b>§{id} </b>}
                  {text}
                </span>
              </label>
            )
          })}
        </div>
      </div>
      <div className="study-review">
        <h3>{reviewFields(row.template).find(([key]) => key === field)?.[1]}</h3>
        {pair && (
          <div className="study-decisions">
            <b>{current.label}</b>
            {pending && (
              <p>
                {edit
                  ? 'Choose a passage independently. The first decision and the model selection stay hidden until you submit.'
                  : 'Another lab editor must complete this review. The first decision stays hidden until then.'}
              </p>
            )}
            {decisions(pair).map((decision, i) => (
              <div key={i}>
                <strong>
                  Review {i + 1} · {decision.by}
                </strong>{' '}
                · {decision.status} · {new Date(decision.at).toLocaleString()}
                {decision.passage && (
                  <p>
                    §{decision.passage} {row.passages[decision.passage - 1]}
                  </p>
                )}
                {decision.note && <p>{decision.note}</p>}
              </div>
            ))}
            {resolving && edit && (
              <p>
                Choose the best supported conclusion and explain your decision. Both reviews will be
                retained.
              </p>
            )}
          </div>
        )}
        {origin && !pending && (
          <>
            <small>
              {origin.record ? 'Review run · record [' + origin.record + ']' : 'Original selection'}{' '}
              · {origin.provider} / {origin.model} · {new Date(origin.at).toLocaleString()}
            </small>
            <p>
              {current.originalText
                ? '§' + row.original[field] + ' ' + current.originalText
                : 'No passage selected'}
            </p>
          </>
        )}
        {!origin && !review && !pair && <p>Unreviewed</p>}
        {review && pair?.state !== 'agreed' && (
          <>
            <small>
              {current.label}
              {review.passage && ' · §' + review.passage} · {review.by} ·{' '}
              {new Date(review.at).toLocaleString()}
            </small>
            <p>{review.note}</p>
          </>
        )}
        {edit && (
          <>
            {row.collaborative && !review && !pair && (
              <label>
                <input
                  type="checkbox"
                  checked={requestSecond}
                  disabled={busy}
                  onChange={(e) => request(e.target.checked)}
                />{' '}
                Request an independent second review
              </label>
            )}
            <label>
              <input
                type="checkbox"
                checked={!!passage && conflict}
                disabled={!passage || busy}
                onChange={(e) => flag(e.target.checked)}
              />{' '}
              Flag conflicting evidence
            </label>
            <label>
              {resolving ? 'Resolution rationale' : 'Reviewer note'}{' '}
              {resolving || status === 'conflict' ? '(required)' : '(optional)'}
              <textarea
                value={note}
                maxLength={500}
                disabled={busy}
                rows={4}
                onChange={(e) => write(e.target.value)}
                placeholder="Explain discrepancies or clarify the denominator."
              />
            </label>
            <p>
              {requestSecond ? (
                'Your decision stays hidden until another lab editor reviews this field. Ask them to open the same paper in the project library.'
              ) : pair ? (
                'Submitting locks this decision in the project record.'
              ) : status ? (
                <>
                  Save as{' '}
                  {status === 'missing'
                    ? 'not reported in excerpt'
                    : status === 'conflict'
                      ? 'conflict'
                      : 'verified'}{' '}
                  for everyone with project access. This replaces the previous review.
                </>
              ) : (
                'Choose a passage or mark the field as not reported in this excerpt.'
              )}
            </p>
            <button
              className="primary"
              disabled={!status || busy || ((resolving || status === 'conflict') && !note.trim())}
              onClick={() =>
                status && passage !== undefined && edit({ stage, status, passage, note })
              }
            >
              {resolving
                ? 'Resolve disagreement'
                : pending
                  ? 'Submit second review'
                  : requestSecond
                    ? 'Submit first review'
                    : 'Save review'}
            </button>
          </>
        )}
      </div>
    </div>
  )
}

export function StudyTable({
  guided = false,
  papers,
  project,
  editable,
  route,
  close,
}: {
  guided?: boolean
  papers: Paper[]
  project: string
  editable: boolean
  route?: SearchRoute
  close: (changed: boolean) => void
}) {
  const endpoint = 'projects/' + project + '/evidence'
  const [rows, setRows] = useState<Study[]>([])
  const [inspect, focus] = useState<Position>()
  const [preview, showPreview] = useState(false)
  const [busy, setBusy] = useState('Opening table…')
  const [error, setError] = useState('')
  const [usage, setUsage] = useState<CallUsage[]>([])
  const [changed, setChanged] = useState(false)
  useEffect(() => {
    let active = true
    api<Result>(endpoint, 'POST', {
      action: 'open',
      papers: papers.map((p) => ({ id: p.id, version: 0 })),
    })
      .then((data) => {
        if (active) setRows(data.rows)
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
      .finally(() => {
        if (active) setBusy('')
      })
    return () => {
      active = false
    }
  }, [endpoint, papers])
  const fresh = rows.filter((r) => !r.version && r.passages.length && r.passages.length <= 100)
  function back() {
    focus(undefined)
    showPreview(false)
    setError('')
  }
  async function perform(action: 'review' | 'extract' | 'export' | 'brief', payload: object) {
    setBusy(
      action === 'extract'
        ? 'Selecting passages…'
        : action === 'review'
          ? 'Saving review…'
          : 'Preparing export…',
    )
    setError('')
    try {
      const data = await api<Result>(
        endpoint + (action === 'extract' ? '/extract' : ''),
        'POST',
        action === 'extract'
          ? payload
          : { action: action === 'brief' ? 'export' : action, ...payload },
      )
      if (action === 'brief') {
        download('solvio-evidence-brief.html', evidenceBrief(papers, data.rows), 'text/html')
        return
      }
      if (action === 'export') {
        download(
          'solvio-evidence.csv',
          evidenceCsv(
            papers,
            data.rows,
            guided ? 'compare_studies v' + skills.compare_studies.version : '',
          ),
          'text/csv',
        )
        return
      }
      setRows(rows.map((row) => data.rows.find((r) => r.id === row.id) ?? row))
      if (data.usage.length) setUsage(data.usage)
      setChanged(true)
      back()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }
  return (
    <Modal
      title="Evidence table"
      close={() => {
        if (!busy) close(changed)
      }}
    >
      <div className="study-table">
        {(inspect || preview) && (
          <button className="subtle" disabled={!!busy} onClick={back}>
            <ArrowLeft /> Back to comparison
          </button>
        )}
        {busy && <p role="status">{busy}</p>}
        {error && <p role="alert">{error}</p>}
        {inspect ? (
          <Inspect
            row={rows[inspect.index]}
            field={inspect.field}
            paper={papers[inspect.index]}
            busy={!!busy}
            save={
              editable
                ? (edit) =>
                    perform('review', {
                      ...versions(rows)[inspect.index],
                      field: inspect.field,
                      ...edit,
                    })
                : undefined
            }
          />
        ) : preview && route ? (
          <>
            <h3>Review excerpts before sending</h3>
            <p>
              Send these numbered excerpts in one call to{' '}
              <b>
                {route.model.provider} / {route.model.model}
              </b>{' '}
              (reasoning {route.reasoning || 'default'}). Solvio saves suggested passages to this
              project. Everyone with project access can see them. Check the selections against each
              publication.
            </p>
            {fresh.map((row) => (
              <details key={row.id}>
                <summary>
                  {papers.find((p) => p.id === row.id)!.source.title} · {row.passages.length}{' '}
                  passages
                </summary>
                {row.passages.map((text, i) => (
                  <p key={i}>
                    §{i + 1} {text}
                  </p>
                ))}
              </details>
            ))}
            <button
              className="primary"
              disabled={!!busy}
              onClick={() =>
                perform('extract', {
                  papers: versions(fresh),
                  route: route.model.id,
                  model: route.model.model,
                  provider: route.model.provider,
                  reasoning: route.reasoning,
                })
              }
            >
              Extract and save
            </button>
          </>
        ) : (
          !!rows.length && (
            <>
              {guided && (
                <div className="draft-contract">
                  <strong>Compare studies · v{skills.compare_studies.version}</strong>
                  <div>
                    Check enrolled and analyzed counts separately. Compare follow-up windows,
                    outcome definitions and missing data before flagging a conflict.
                  </div>
                </div>
              )}
              <div className="study-toolbar">
                <div>
                  <b>
                    {rows.length} {rows.length === 1 ? 'publication' : 'publications'} ·{' '}
                    {rows.reduce((n, row) => n + Object.keys(row.reviews).length, 0)} of{' '}
                    {rows.reduce((n, row) => n + reviewFields(row.template).length, 0)} fields
                    reviewed
                  </b>
                  <p>
                    Select a cell to {editable ? 'review' : 'inspect'} the saved excerpt. § marks
                    its passage number.
                  </p>
                </div>
                <button
                  className="subtle"
                  disabled={!!busy}
                  onClick={() => perform('export', { papers: versions(rows) })}
                >
                  <Download /> CSV
                </button>
                <button
                  className="subtle"
                  disabled={!!busy}
                  onClick={() => perform('brief', { papers: versions(rows) })}
                >
                  <FileText /> Printable brief
                </button>
                {editable && route && !!fresh.length && (
                  <button className="primary" disabled={!!busy} onClick={() => showPreview(true)}>
                    <ScanText /> Preview extraction ({fresh.length})
                  </button>
                )}
              </div>
              {editable && route && !!fresh.length && (
                <p className="fine">
                  Model extraction is optional. Only new papers with 1–100 passages qualify. Saving
                  a manual review first skips extraction for that paper.
                </p>
              )}
              {usage.map((u, i) => (
                <p key={i}>{callLabel(u)}</p>
              ))}
              <div
                className="study-scroll"
                tabIndex={0}
                role="region"
                aria-label="Compare publications"
              >
                <table style={{ minWidth: 130 + rows.length * 258 }}>
                  <thead>
                    <tr>
                      <th scope="col">Study field</th>
                      {papers.map((p) => (
                        <th key={p.id} scope="col">
                          <PaperTitle paper={p} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {columns(rows).map(([field, name]) => (
                      <tr key={field}>
                        <th scope="row">{name}</th>
                        {rows.map((row, index) => {
                          if (!reviewFields(row.template).some(([key]) => key === field))
                            return (
                              <td key={row.id}>
                                <small className="outside-template">Outside template</small>
                              </td>
                            )
                          const { text, label, passage } = cell(row, field)
                          const review = row.reviews[field]
                          return (
                            <td key={row.id}>
                              <button
                                disabled={!row.passages.length || !!busy}
                                data-status={review?.status ?? row.pairs?.[field]?.state}
                                onClick={() => focus({ index, field })}
                              >
                                <small>
                                  {label}
                                  {passage ? ' · §' + passage : ''}
                                </small>
                                {text && <span>{text}</span>}
                                {review?.note && <em>{review.note}</em>}
                              </button>
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="fine">
                Missing information refers only to the saved excerpt. Check the full paper before
                drawing conclusions.
              </p>
            </>
          )
        )}
      </div>
    </Modal>
  )
}
