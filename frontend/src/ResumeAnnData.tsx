import { useEffect, useState } from 'react'
import { Check, ChevronLeft } from 'lucide-react'
import { api } from './api'
import { hash } from './visits'
import { resumePaired, type AnnDataItem, type Summary } from './anndataHistory'
import type { SaveOptions } from './ProjectArtifacts'
import { CoverageReview } from './CoverageReview'

type Checkpoint = ReturnType<typeof resumePaired> & { path: string; title: string }

export function ResumeAnnData({
  file,
  options,
  back,
}: {
  file: File
  options: SaveOptions
  back: () => void
}) {
  const { ws, current } = options
  const [project, select] = useState(current || ws.projects[0].id)
  const [items, list] = useState<AnnDataItem[]>()
  const [checkpoint, restore] = useState<Checkpoint>()
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const root = 'projects/' + project + '/artifacts'
  useEffect(() => {
    let active = true
    api<{ items: AnnDataItem[] }>(root)
      .then(({ items }) => {
        if (active) list(items.filter((item) => item.operation === 'ad-summary'))
      })
      .catch((e) => {
        if (active) fail(e.message)
      })
    return () => {
      active = false
    }
  }, [root])

  async function choose(item: AnnDataItem) {
    if (busy) return
    fail('')
    wait(true)
    try {
      const path = root + '/' + item.id
      const saved = await api<Summary>(path)
      const fingerprint = await hash(await file.arrayBuffer())
      restore({ ...resumePaired(saved, fingerprint), path, title: item.title })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }

  if (checkpoint) {
    const { title, report, preview, proposal, mapping, path } = checkpoint
    return (
      <>
        <button className="link" onClick={() => restore(undefined)}>
          <ChevronLeft size={16} /> Choose another review
        </button>
        <h2>{title}</h2>
        <div className="ad-notice">
          <strong>
            <Check size={17} /> Original file matched · Two stages restored
          </strong>
          <p>
            Using the saved inventory and donor summary. Check the mappings and choose both visits
            again. Your original review stays unchanged.
          </p>
          <dl className="ad-checkpoint-fields">
            {Object.entries(mapping)
              .filter(([, field]) => field)
              .map(([role, field]) => {
                const units = report.inventory.fields[field].units
                return (
                  <div key={role}>
                    <dt>{role}</dt>
                    <dd>
                      {field}
                      {units && ' · ' + units}
                    </dd>
                  </div>
                )
              })}
          </dl>
          <small>
            Approval sends the original file to local Podman. Solvio checks project access, the
            analysis image and the visit summaries. No model call.
          </small>
        </div>
        <CoverageReview
          file={file}
          proposal={proposal}
          report={report}
          mapping={mapping}
          checkpoint={{ preview, path }}
        />
      </>
    )
  }

  return (
    <>
      <button className="link" onClick={back}>
        <ChevronLeft size={16} /> Back to inspection
      </button>
      <h2>Resume a paired analysis</h2>
      <p>
        Choose a summary with at least two recorded visits. Solvio checks the file fingerprint in
        this tab. Selecting a review does not upload your file.
      </p>
      <div className="ad-mapping">
        <label>
          Personal project
          <select
            disabled={busy}
            value={project}
            onChange={(e) => {
              list(undefined)
              fail('')
              select(e.target.value)
            }}
          >
            {ws.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {!items && !error && <p role="status">Loading saved reviews…</p>}
      {busy && <p role="status">Checking the selected review and file…</p>}
      {items?.length === 0 && (
        <p>No donor summaries in this project. Try another project or start a new inspection.</p>
      )}
      <div className="ad-checkpoints">
        {items?.map((item) => (
          <button
            className="subtle"
            disabled={busy}
            onClick={() => void choose(item)}
            key={item.id}
          >
            {item.title}
            <small>
              {item.rows.toLocaleString()} observations · {new Date(item.created).toLocaleString()}
            </small>
          </button>
        ))}
      </div>
    </>
  )
}
