import { EvidenceTemplates, type SavedTemplate } from './EvidenceTemplates'
import { skills } from './skillCatalog'
import { useEffect, useState } from 'react'
import { BookMarked, ArrowLeft, Download, ScanText, FileText, Plus, Trash2 } from 'lucide-react'
import { api, download, type Paper } from './api'
import { Modal } from './Dialogs'
import type { SearchRoute } from './LibrarySearch'
import { PublicationAlerts } from './PublicationAlerts'
import { callLabel, type CallUsage } from './usage'
import { evidenceBrief } from './evidenceBrief'
import {
  cell,
  decisions,
  evidenceCsv,
  columns,
  customField,
  studyFields,
  type Definition,
  type Field,
  type Review,
  type Study,
} from './studyEvidence'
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
  const definition = customField(row, field)
  const [passage, pick] = useState(
    definition && !review && current.passage === null ? undefined : current.passage,
  )
  const [conflict, flag] = useState(review?.status === 'conflict')
  const [note, write] = useState(review?.note ?? '')
  const status =
    passage === undefined ? undefined : !passage ? 'missing' : conflict ? 'conflict' : 'verified'
  const origin = definition ? definition.origin : row.origin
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
        <h3>{studyFields(row).find(([key]) => key === field)?.[1]}</h3>
        {definition && <p>{definition.question}</p>}
        {definition?.template && (
          <p>
            Template · <strong>{definition.template.name}</strong>
          </p>
        )}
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

type Draft = { targets: Study[]; fields: Definition[]; template?: SavedTemplate }
const blank = { label: '', question: '' }
const normalize = (value: string) => value.normalize().trim().replace(/\s+/g, ' ')

function FieldEditor({
  papers,
  draft,
  update,
  busy,
  model,
  preview,
  manual,
  saveTemplate,
}: {
  papers: Paper[]
  draft: Draft
  update: (draft: Draft) => void
  busy: boolean
  model: boolean
  preview: () => void
  manual: () => void
  saveTemplate: () => void
}) {
  const { targets, fields } = draft
  const capacity = Math.min(...targets.map((row) => 8 - (row.customFields?.length ?? 0)))
  const labels = fields.map((f) => normalize(f.label).toLowerCase())
  const incomplete = fields.some((f) => !f.question.trim() || !f.label.trim())
  const duplicate =
    new Set(labels).size !== labels.length ||
    targets.some((row) =>
      studyFields(row).some(([, label]) => labels.includes(label.toLowerCase())),
    )
  const ready = !busy && !incomplete && !duplicate && fields.length <= capacity
  const canExtract = model && targets.every((row) => row.passages.length <= 100)
  function edit(index: number, value: Partial<Definition>) {
    update({
      ...draft,
      fields: fields.map((field, i) => (i === index ? { ...field, ...value } : field)),
    })
  }
  return (
    <div className="study-editor">
      <h3>{draft.template ? draft.template.name : 'Custom evidence fields'}</h3>
      {draft.template && (
        <p className="fine">
          Saved template · Changing a field creates a separate draft. The original template stays
          unchanged.
        </p>
      )}
      <p>
        Define questions for{' '}
        {targets.length === 1 ? 'this publication' : 'these ' + targets.length + ' publications'}.
        Each answer links to a saved passage. Everyone with project access can see the fields.
      </p>
      <ul>
        {targets.map((row) => (
          <li key={row.id}>{papers.find((p) => p.id === row.id)!.source.title}</li>
        ))}
      </ul>
      {fields.map((field, i) => (
        <div className="study-definition" key={i}>
          <label>
            Field name
            <input
              value={field.label}
              maxLength={60}
              disabled={busy}
              placeholder="Paired observations"
              onChange={(e) => edit(i, { label: e.target.value })}
            />
          </label>
          <label>
            What to look for
            <textarea
              rows={2}
              maxLength={240}
              value={field.question}
              disabled={busy}
              placeholder="How many participants had scores at both baseline and week 8?"
              onChange={(e) => edit(i, { question: e.target.value.replace(/[\r\n\t]/g, ' ') })}
            />
          </label>
          {fields.length > 1 && (
            <button
              className="subtle"
              aria-label={'Remove field ' + (i + 1)}
              disabled={busy}
              onClick={() => update({ ...draft, fields: fields.filter((_, index) => i !== index) })}
            >
              <Trash2 />
            </button>
          )}
        </div>
      ))}
      {fields.length < capacity && (
        <button
          className="subtle"
          disabled={busy}
          onClick={() => update({ ...draft, fields: [...fields, blank] })}
        >
          <Plus />
          Add another field
        </button>
      )}
      {fields.length > capacity && (
        <p role="alert">
          Only {capacity} more fields fit on all selected papers. Remove questions or select fewer
          papers.
        </p>
      )}
      {duplicate && !incomplete && <p role="alert">Choose a distinct name for each new field.</p>}
      <p className="fine">
        Up to eight custom fields per paper. Saved questions are permanent for that paper. Manual
        review sends nothing to a model.
      </p>
      <div className="study-toolbar">
        <button className={canExtract ? 'subtle' : 'primary'} disabled={!ready} onClick={manual}>
          Save for manual review
        </button>
        {canExtract && (
          <button className="primary" disabled={!ready} onClick={preview}>
            <ScanText />
            Preview extraction
          </button>
        )}
        {!draft.template && (
          <button
            className="subtle"
            disabled={busy || incomplete || new Set(labels).size !== labels.length}
            onClick={saveTemplate}
          >
            <BookMarked /> Save as template
          </button>
        )}
        {model && !canExtract && (
          <span>Model extraction requires at most 100 passages per paper.</span>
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
  const [draft, setDraft] = useState<Draft>()
  const [templates, showTemplates] = useState(false)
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
  const fresh = rows.filter((r) => !r.baseStarted && r.passages.length && r.passages.length <= 100)
  const eligible = rows.filter((row) => row.passages.length && (row.customFields?.length ?? 0) < 8)
  const targets = draft?.targets ?? fresh
  const fields = draft?.fields.map((f) => ({
    label: normalize(f.label),
    question: normalize(f.question),
  }))
  function back() {
    showTemplates(false)
    setDraft(undefined)
    focus(undefined)
    showPreview(false)
    setError('')
  }
  async function perform(
    action: 'fields' | 'review' | 'extract' | 'export' | 'brief',
    payload: object,
  ) {
    setBusy(
      action === 'extract'
        ? 'Selecting passages…'
        : action === 'review'
          ? 'Saving review…'
          : action === 'fields'
            ? 'Saving fields…'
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
        {(inspect || preview || draft || templates) && (
          <button className="subtle" disabled={!!busy} onClick={back}>
            <ArrowLeft /> Back to comparison
          </button>
        )}
        {busy && <p role="status">{busy}</p>}
        {error && <p role="alert">{error}</p>}
        {templates ? (
          <EvidenceTemplates
            project={project}
            rows={rows}
            papers={papers}
            editable={editable}
            busy={!!busy}
            setBusy={setBusy}
            saveFields={fields}
            useTemplate={(template) => {
              setDraft({ targets: rows, fields: template.fields, template })
              showTemplates(false)
            }}
            saved={(template) => {
              setDraft({ targets, fields: template.fields, template })
              showTemplates(false)
            }}
            cancel={() => showTemplates(false)}
          />
        ) : inspect ? (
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
        ) : draft && (!preview || !route) ? (
          <FieldEditor
            papers={papers}
            draft={draft}
            busy={!!busy}
            model={!!route}
            update={(next) => {
              setError('')
              setDraft({ ...next, template: undefined })
            }}
            saveTemplate={() => {
              setError('')
              showTemplates(true)
            }}
            preview={() => {
              setError('')
              showPreview(true)
            }}
            manual={() =>
              perform('fields', {
                papers: versions(targets),
                fields,
                templateId: draft.template?.id,
              })
            }
          />
        ) : preview && route ? (
          <>
            <h3>Review excerpts before sending</h3>
            <p>
              Send {fields ? 'these questions and ' : ''}the numbered excerpts in one call to{' '}
              <b>
                {route.model.provider} / {route.model.model}
              </b>{' '}
              (reasoning {route.reasoning || 'default'}). Solvio saves suggested passages to this
              project. Everyone with project access can see them. Check the selections against each
              publication.
            </p>
            {fields && (
              <div className="study-questions">
                {fields.map(({ label, question }, i) => (
                  <p key={i}>
                    <strong>{label}</strong> · {question}
                  </p>
                ))}
                <button
                  className="subtle"
                  disabled={!!busy}
                  onClick={() => {
                    setError('')
                    showPreview(false)
                  }}
                >
                  Edit fields
                </button>
              </div>
            )}
            {targets.map((row) => (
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
                  papers: versions(targets),
                  fields,
                  templateId: draft?.template?.id,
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
                    {rows.reduce((n, row) => n + studyFields(row).length, 0)} fields reviewed
                  </b>
                  <p>
                    Select a cell to {editable ? 'review' : 'inspect'} the saved excerpt. § marks
                    its passage number.
                  </p>
                </div>
                <button
                  className="subtle"
                  disabled={!!busy}
                  onClick={() => {
                    setError('')
                    showTemplates(true)
                  }}
                >
                  <BookMarked /> Templates
                </button>
                {editable && eligible.length === rows.length && (
                  <button
                    className="subtle"
                    disabled={!!busy}
                    onClick={() => setDraft({ targets: rows, fields: [blank] })}
                  >
                    <Plus />
                    Add fields
                  </button>
                )}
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
              {editable && eligible.length !== rows.length && (
                <p className="fine">
                  To add fields, select papers with excerpts and fewer than eight custom fields
                  each.
                </p>
              )}
              {editable && route && !!fresh.length && (
                <p className="fine">
                  Optional extraction covers the built-in fields on papers with 1–100 passages and
                  no prior built-in selection or review.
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
                    {columns(rows).map(([field, name]) => {
                      const definition = rows.map((row) => customField(row, field)).find(Boolean)
                      return (
                        <tr key={field}>
                          <th scope="row">
                            {name}
                            {definition && (
                              <small className="study-question">{definition.question}</small>
                            )}
                          </th>
                          {rows.map((row, index) => {
                            if (!studyFields(row).some(([key]) => key === field))
                              return (
                                <td key={row.id}>
                                  {definition &&
                                  editable &&
                                  eligible.includes(row) &&
                                  !row.customFields?.some(
                                    (f) => f.label.toLowerCase() === name.toLowerCase(),
                                  ) ? (
                                    <button
                                      disabled={!!busy}
                                      onClick={() =>
                                        setDraft({
                                          targets: [row],
                                          fields: [{ label: name, question: definition.question }],
                                        })
                                      }
                                    >
                                      <Plus /> Add to this paper
                                    </button>
                                  ) : (
                                    <small className="outside-template">Outside template</small>
                                  )}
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
                      )
                    })}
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
