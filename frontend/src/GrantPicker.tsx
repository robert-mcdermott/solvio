import { useState } from 'react'
import { type GrantChoice, validCore } from './evidenceLinks'

export type FindPapers = (projects: GrantChoice[]) => void

export function useGrantPicker(find: FindPapers | undefined, busy: boolean) {
  const [selected, setSelected] = useState<GrantChoice[]>([])
  const [choosing, setChoosing] = useState(false)
  const controls =
    find &&
    (choosing ? (
      <div className="grant-picker">
        <strong>{selected.length} of 5 core projects</strong>
        {selected.map((g) => (
          <button
            className="link"
            key={g.coreProject}
            aria-label={'Remove ' + g.coreProject}
            onClick={() => setSelected(selected.filter((p) => p !== g))}
          >
            {g.coreProject} ×
          </button>
        ))}
        <button
          className="subtle"
          onClick={() => {
            setChoosing(false)
            setSelected([])
          }}
        >
          Cancel
        </button>
        <button
          className="primary"
          disabled={busy || selected.length === 0}
          onClick={() => find(selected)}
        >
          Find linked papers
        </button>
      </div>
    ) : (
      <button className="subtle" disabled={busy} onClick={() => setChoosing(true)}>
        Compare projects
      </button>
    ))
  function action(applicationId: number, coreProject?: string) {
    if (!find || !coreProject || !validCore(coreProject)) return null
    const grant = { applicationId, coreProject }
    const current = selected.find((p) => p.coreProject === coreProject)
    if (choosing && current && current.applicationId !== applicationId) {
      return (
        <small>
          {coreProject} selected via application {current.applicationId}
        </small>
      )
    }
    return choosing ? (
      <label className="grant-check">
        <input
          type="checkbox"
          checked={!!current}
          disabled={busy || (!current && selected.length >= 5)}
          onChange={() =>
            setSelected(current ? selected.filter((p) => p !== current) : [...selected, grant])
          }
        />
        {coreProject}
      </label>
    ) : (
      <button
        className="link find-papers"
        disabled={busy}
        aria-label={'Find papers for ' + coreProject + ' · Application ' + applicationId}
        onClick={() => find([grant])}
      >
        Find papers · {coreProject}
      </button>
    )
  }
  return { controls, action }
}
