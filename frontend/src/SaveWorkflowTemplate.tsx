import { useState } from 'react'
import { api } from './api'
import { operations } from './dataPlans'
import { spaceOf } from './fileSpaces'
import { libraryFile, type Entry, type Inventory } from './libraryInput'
import type { Snapshot } from './resultSummary'
import { hash } from './visits'
import { makeTemplate, templateLimit, type WorkflowTemplate } from './workflowTemplate'

export function SaveWorkflowTemplate({ snapshot }: { snapshot: Snapshot }) {
  const [draft, setDraft] = useState<{ spec: WorkflowTemplate; file: Entry }>()
  const [name, setName] = useState('')
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const pin = snapshot.run?.files?.[0]
  async function prepare() {
    if (!pin || status) return
    setStatus('Checking the original workflow…')
    setError('')
    setSaved('')
    try {
      const inventory = await api<Inventory>('files')
      const file = inventory.files.find((f) => f.versions.some((v) => v.id === pin.id))
      if (!file || !inventory.write)
        throw Error('This requires the original file and permission to save in its folder.')
      const spec = await makeTemplate(snapshot, await libraryFile(pin))
      setDraft({ spec, file })
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setStatus('')
    }
  }
  async function save() {
    if (!draft || status) return
    const { file, spec } = draft
    const filename = name.trim().replace(/\.workflow\.json$/i, '') + '.workflow.json'
    if (!/^[\p{L}\d_-][\p{L}\d_ .()-]{0,105}\.workflow\.json$/u.test(filename))
      return setError('Choose a short name using letters, digits, spaces, hyphens or underscores.')
    setError('')
    setStatus('Saving template…')
    try {
      const body = JSON.stringify(spec, null, 2)
      const blob = new File([body], filename, { type: 'application/json' })
      if (blob.size > templateLimit) throw Error('The workflow template exceeds 16 KiB.')
      const digest = await hash(body)
      const form = new FormData()
      form.append('file', blob)
      const space = spaceOf(file)
      if (space) form.append('project', space)
      const next = await api<Inventory>('files', 'POST', form)
      const entry = next.files.find(
        (f) => f.project === file.project && !f.folder && f.name === filename,
      )
      const version = entry?.versions.find((v) => v.sha256 === digest)
      if (!entry || !version)
        throw Error('Check Files to confirm the new template before trying again.')
      setSaved(entry.mention + '#v' + version.number)
      setName('')
      setDraft(undefined)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setStatus('')
    }
  }
  return (
    <>
      {!draft && !saved && (
        <button type="button" className="subtle" disabled={!!status} onClick={prepare}>
          Save workflow template
        </button>
      )}
      {draft && (
        <section className="workflow-template" aria-label="Save workflow template">
          <strong>Reuse these steps on another table</strong>
          <ol>
            {draft.spec.steps.map((s, i) => (
              <li key={i}>
                {operations[s.operation]} · {s.x.label}
                {s.y && ' / ' + s.y.label}
                {draft.spec.focus === i && ' · selected figure'}
              </li>
            ))}
          </ol>
          <p>
            {draft.spec.python && 'Includes Python verification. '}Saves the selected column names
            and types, step settings and missing-value rule. Original rows, results and chat stay
            out of the template.
          </p>
          <p>
            {spaceOf(draft.file) === 'lab'
              ? 'Everyone in the lab can read and reuse the template.'
              : draft.file.project
              ? 'Everyone with access to this project can read and reuse the template in ' +
                draft.file.mention.split('/')[0] +
                '.'
              : 'Only you can access this template in your personal files.'}
          </p>
          <label>
            Template name{' '}
            <input
              value={name}
              disabled={!!status}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="subtle"
            disabled={!!status || !name.trim()}
            onClick={save}
          >
            Save to {draft.file.project ? 'project' : 'personal'} files
          </button>
          <button
            type="button"
            className="link"
            disabled={!!status}
            onClick={() => {
              setDraft(undefined)
              setError('')
              setName('')
            }}
          >
            Cancel
          </button>
        </section>
      )}
      {saved && (
        <p role="status">
          Template saved. In a new chat, type <code>Run {saved} on </code> and select a table from
          the same folder with @.
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {status && <p role="status">{status}</p>}
    </>
  )
}
