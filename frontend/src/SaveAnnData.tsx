import { createContext, useContext, useState } from 'react'
import { FolderPlus } from 'lucide-react'
import { api, type Project } from './api'
import { Modal } from './Dialogs'
import type { SaveOptions } from './ProjectArtifacts'
import { saveRequest, type Summary } from './anndataHistory'

export const AnnDataDestination = createContext<SaveOptions | undefined>(undefined)

export function SaveAnnData({
  snapshot,
  checkpoint = false,
}: {
  snapshot: Summary
  checkpoint?: boolean
}) {
  const options = useContext(AnnDataDestination)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState('')
  if (!options) return null
  if (saved) return <small role="status">Saved in {saved} · Artifacts</small>
  return (
    <>
      <button className="subtle" onClick={() => setSaving(true)}>
        <FolderPlus size={16} />
        {checkpoint ? 'Save checkpoint' : 'Save to project'}
      </button>
      {saving && (
        <SaveDialog
          options={options}
          snapshot={snapshot}
          close={() => setSaving(false)}
          saved={setSaved}
        />
      )}
    </>
  )
}

function SaveDialog({
  snapshot,
  options,
  close,
  saved,
}: {
  snapshot: Summary
  options: SaveOptions
  close: () => void
  saved: (name: string) => void
}) {
  const { ws, current, created } = options
  const [project, setProject] = useState(current || ws.projects[0]?.id || '')
  const [newName, setNewName] = useState('')
  const [title, setTitle] = useState(
    snapshot.coverage?.plan.mapping.measurement
      ? (snapshot.coverage.plan.pair ? 'Paired change · ' : 'Donor medians · ') +
          snapshot.coverage.plan.mapping.measurement
      : snapshot.coverage
        ? 'Donor coverage'
        : 'Annotation completeness',
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return (
    <Modal
      title="Save AnnData review"
      close={() => {
        if (!busy) close()
      }}
    >
      <form
        className="stack"
        onSubmit={async (e) => {
          e.preventDefault()
          if (busy) return
          setBusy(true)
          setError('')
          try {
            const data = saveRequest(title, snapshot)
            let dest = ws.projects.find((p) => p.id === project)
            if (!project) {
              dest = await api<Project>('projects', 'POST', {
                title: newName.trim(),
              })
              created(dest)
              setProject(dest.id)
            }
            if (!dest) throw Error('Choose an available personal project.')
            await api('projects/' + dest.id + '/artifacts', 'POST', data)
            saved(dest.title)
          } catch (e) {
            setError((e as Error).message)
            setBusy(false)
          }
        }}
      >
        <label>
          Personal project
          <select disabled={busy} value={project} onChange={(e) => setProject(e.target.value)}>
            {ws.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
            <option value="">Create a new project</option>
          </select>
        </label>
        {!project && (
          <label>
            Project name
            <input
              disabled={busy}
              maxLength={100}
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
          </label>
        )}
        <label>
          Review name
          <input
            disabled={busy}
            required
            maxLength={100}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <div className="save-disclosure">
          <strong>Private to your account · Public or synthetic data only</strong>
          <p>
            Store the analysis settings, inventory, field names, units, aggregate results
            {snapshot.coverage ? ', group labels and mapping' : ''}, and file and runner
            fingerprints in this project.
          </p>
          <p>
            The original file, filename, chat and research question stay out of the save. No model
            receives this review.
          </p>
        </div>
        {error && <p role="alert">{error}</p>}
        <button
          className="primary"
          disabled={busy || !title.trim() || (!project && !newName.trim())}
        >
          {busy ? 'Saving…' : project ? 'Save review' : 'Create project and save'}
        </button>
      </form>
    </Modal>
  )
}
