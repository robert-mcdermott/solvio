import { useState } from 'react'
import { api } from './api'
import { sizeText } from './fileSpaces'
import type { SuggestedFile, TaskAction } from './taskSteps'

const plural = (n: number, word: string) => n + ' ' + word + (n === 1 ? '' : 's')

// Files that the planner asks for. Nothing opens them before the researcher adds them.
export function SuggestedFiles({ files, model, act }: {
  files: SuggestedFile[]
  model: string
  // Absent for readers and in a chat that has moved on.
  act?: (action: TaskAction) => Promise<boolean>
}) {
  const [left, leave] = useState<string[]>([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const chosen = files.filter((f) => !left.includes(f.version))
  async function go(picks: SuggestedFile[]) {
    if (!act || busy) return
    setError('')
    try {
      const ids: string[] = []
      for (const f of picks) {
        setBusy('Adding ' + f.name + '…')
        ids.push((await api<{ id: string }>('code/inputs', 'POST', { version: f.version })).id)
      }
      setBusy('Planning…')
      await act({ action: 'continue', files: ids })
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy('')
  }
  const one = files.length === 1
  return (
    <section className="suggested-files" aria-label="Suggested files">
      <strong>
        {model} suggests {one ? 'another file' : 'other files'}
      </strong>
      <ul>
        {files.map((f) => (
          <li key={f.version}>
            <label>
              {act && !one && (
                <input
                  type="checkbox"
                  checked={!left.includes(f.version)}
                  disabled={!!busy}
                  onChange={(e) =>
                    leave((list) => (e.target.checked ? list.filter((v) => v !== f.version) : [...list, f.version]))
                  }
                />
              )}
              <span>
                <b>{f.name}</b>{' '}
                <small>
                  {[f.place, sizeText(f.size), f.columns ? plural(f.columns, 'column') : '']
                    .filter(Boolean)
                    .join(' · ')}
                </small>
                {f.why && <span className="why">{f.why}</span>}
              </span>
            </label>
          </li>
        ))}
      </ul>
      <p>
        <small>
          It chose from names, descriptions and column names. Nothing has read {one ? 'this file' : 'these files'} yet.
          If you add {one ? 'it' : 'them'}, programs can read {one ? 'it' : 'them'} like the files you attached.
        </small>
      </p>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {act &&
        (busy ? (
          <p role="status">{busy}</p>
        ) : (
          <div className="task-actions">
            <button type="button" className="primary" disabled={!chosen.length} onClick={() => void go(chosen)}>
              Add and continue
            </button>
            <button type="button" className="link" onClick={() => void go([])}>
              Go on without {one ? 'it' : 'them'}
            </button>
          </div>
        ))}
    </section>
  )
}
