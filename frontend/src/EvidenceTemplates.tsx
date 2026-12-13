import { useEffect, useState } from 'react'
import { BookMarked, Trash2 } from 'lucide-react'
import { api, type Paper } from './api'
import type { Definition, Study, TemplateRef } from './studyEvidence'

export type SavedTemplate = TemplateRef & { fields: Definition[]; created: string }
type Catalog = {
  templates: SavedTemplate[]
  sources: { id: string; title: string }[]
  canRemove: boolean
  audience: 'personal' | 'lab' | 'project'
}
const scopeText = {
  personal: 'Only you can see this template. Reuse it in your personal projects.',
  lab: 'Everyone in this lab can see this template. Lab editors can reuse it across lab projects.',
  project:
    'Only people with access to this restricted project can see this template. Use it within this project.',
}

function Questions({ fields }: { fields: Definition[] }) {
  return (
    <ol className="template-questions">
      {fields.map(({ label, question }, i) => (
        <li key={i}>
          <strong>{label}</strong>
          <span>{question}</span>
        </li>
      ))}
    </ol>
  )
}

export function EvidenceTemplates({
  project,
  rows,
  papers,
  editable,
  busy,
  setBusy,
  useTemplate,
  saveFields,
  saved,
  cancel,
}: {
  project: string
  rows: Study[]
  papers: Paper[]
  editable: boolean
  busy: boolean
  setBusy: (message: string) => void
  useTemplate: (template: SavedTemplate) => void
  saveFields?: Definition[]
  saved: (template: SavedTemplate) => void
  cancel: () => void
}) {
  const path = 'projects/' + project + '/evidence/templates'
  const [source, pick] = useState(project)
  const [catalog, load] = useState<Catalog>()
  const [name, setName] = useState('')
  const [error, report] = useState('')
  const [confirm, remove] = useState<string>()
  const [copy, choosePaper] = useState<Study>()
  const [notice, notify] = useState('')
  const fields =
    saveFields ?? copy?.customFields?.map(({ label, question }) => ({ label, question }))
  const originals = rows.filter((row) => row.customFields?.length)
  const applicable = rows.every((row) => row.passages.length && (row.customFields?.length ?? 0) < 8)

  useEffect(() => {
    let active = true
    api<Catalog>(path + '?source=' + source)
      .then((result) => {
        if (active) load(result)
      })
      .catch((e) => {
        if (active) report(e.message)
      })
    return () => {
      active = false
    }
  }, [path, source])
  async function change(id?: string) {
    if (!catalog) return
    report('')
    notify('')
    setBusy(id ? 'Removing template…' : 'Saving template…')
    try {
      if (id) {
        await api(path, 'DELETE', { id })
        load({ ...catalog, templates: catalog.templates.filter((t) => t.id !== id) })
        remove(undefined)
        notify('Template removed. Existing evidence stays in place.')
      } else {
        const template = await api<SavedTemplate>(path, 'POST', {
          name,
          fields,
          audience: catalog.audience,
        })
        if (saveFields) {
          saved(template)
          return
        }
        load({ ...catalog, templates: [template, ...catalog.templates] })
        choosePaper(undefined)
        setName('')
        notify('Saved “' + template.name + '” to this project.')
      }
    } catch (e) {
      report((e as Error).message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="study-editor template-editor">
      <h3>
        <BookMarked size={19} /> {fields ? 'Save as template' : 'Evidence templates'}
      </h3>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!catalog && !error && <p role="status">Opening templates…</p>}
      {catalog &&
        (fields ? (
          <>
            <p>
              Save to <strong>{catalog.sources.find((p) => p.id === project)?.title}</strong>.{' '}
              {scopeText[catalog.audience]}
            </p>
            <label>
              Template name
              <input
                maxLength={80}
                value={name}
                disabled={busy}
                onChange={(e) => setName(e.target.value)}
                placeholder="Fatigue follow-up review"
              />
            </label>
            <Questions fields={fields} />
            <p className="fine">
              Only the name and questions above are saved. Exclude confidential details. Saving a
              template makes no model call and leaves the evidence table unchanged.
            </p>
            <div className="study-toolbar">
              <button className="primary" disabled={busy || !name.trim()} onClick={() => change()}>
                {catalog.audience === 'personal'
                  ? 'Save template'
                  : catalog.audience === 'lab'
                    ? 'Share with lab'
                    : 'Share with project'}
              </button>
              <button
                className="subtle"
                disabled={busy}
                onClick={() => {
                  if (saveFields) cancel()
                  else {
                    choosePaper(undefined)
                    setName('')
                    report('')
                  }
                }}
              >
                Cancel
              </button>
            </div>
          </>
        ) : (
          <>
            <p>
              Reuse a set of questions across papers. Check the fields before choosing manual review
              or model extraction.
            </p>
            {catalog.sources.length > 1 && (
              <label>
                Templates from
                <select
                  value={source}
                  disabled={busy}
                  onChange={(e) => {
                    load(undefined)
                    remove(undefined)
                    notify('')
                    report('')
                    pick(e.target.value)
                  }}
                >
                  {catalog.sources.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title}
                      {item.id === project ? ' · current project' : ''}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {!catalog.templates.length && (
              <p>
                This project has no templates yet.{' '}
                {editable && 'Choose Add fields in the comparison, then Save as template.'}
              </p>
            )}
            {editable && !applicable && (
              <p>Select papers with excerpts and room for more fields to apply a template.</p>
            )}
            {catalog.templates.map((t) => (
              <section className="template-card" key={t.id}>
                <div className="study-toolbar">
                  <div>
                    <strong>{t.name}</strong>
                    <div className="fine">
                      {t.fields.length} {t.fields.length === 1 ? 'question' : 'questions'} · Saved{' '}
                      {new Date(t.created).toLocaleDateString()}
                    </div>
                  </div>
                  {editable && applicable && (
                    <button className="primary" disabled={busy} onClick={() => useTemplate(t)}>
                      Use questions
                    </button>
                  )}
                  {catalog.canRemove && (
                    <button
                      className="subtle"
                      aria-label={'Remove ' + t.name}
                      disabled={busy}
                      onClick={() => remove(t.id)}
                    >
                      <Trash2 />
                    </button>
                  )}
                </div>
                {confirm === t.id && (
                  <div className="study-toolbar">
                    <div>
                      Remove this template for everyone with access? Saved evidence will remain.
                    </div>
                    <button className="subtle" disabled={busy} onClick={() => remove(undefined)}>
                      Cancel
                    </button>
                    <button className="subtle" disabled={busy} onClick={() => change(t.id)}>
                      Remove template
                    </button>
                  </div>
                )}
                <Questions fields={t.fields} />
              </section>
            ))}
            {editable && originals.length > 0 && source === project && (
              <>
                <h4>Save questions from this comparison</h4>
                {originals.map((row) => (
                  <button
                    key={row.id}
                    className="subtle"
                    disabled={busy}
                    onClick={() => {
                      choosePaper(row)
                      notify('')
                      report('')
                      remove(undefined)
                    }}
                  >
                    {papers.find((p) => p.id === row.id)?.source.title} · {row.customFields?.length}{' '}
                    custom
                  </button>
                ))}
              </>
            )}
          </>
        ))}
    </div>
  )
}
