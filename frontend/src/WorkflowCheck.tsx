import { useEffect, useRef, useState } from 'react'
import { download } from './api'
import { libraryFile } from './libraryInput'
import type { Snapshot } from './resultSummary'
import { checkWorkflow, workflowCode } from './workflowVerification'

export function WorkflowCheck({ snapshot, rScript }: { snapshot: Snapshot; rScript: string }) {
  const task = useRef<AbortController | null>(null)
  const [state, setState] = useState<{
    progress?: string
    error?: string
    checked?: string
    python?: string
    record?: string
  }>({})
  useEffect(() => () => task.current?.abort(), [])
  const script = workflowCode(snapshot)
  const run = snapshot.run
  const pin = run?.files?.[0]
  if (!script || !pin || !run) return null
  async function check() {
    if (!pin || !script || !run || task.current) return
    const controller = new AbortController()
    task.current = controller
    const { signal } = controller
    setState({ progress: 'Checking access to the saved file version…' })
    try {
      const file = await libraryFile(pin, undefined, signal)
      signal.throwIfAborted()
      setState({
        progress: 'Replaying the saved workflow and checking estimates in browser Python…',
      })
      const { receipt, checked, record } = await checkWorkflow(snapshot, file, signal)
      signal.throwIfAborted()
      setState({ checked, record, python: receipt.python })
    } catch (e) {
      if (!signal.aborted) setState({ error: (e as Error).message })
    } finally {
      if (task.current === controller) task.current = null
    }
  }
  return (
    <>
      {state.progress ? (
        <button
          type="button"
          className="subtle"
          onClick={() => {
            task.current?.abort()
            task.current = null
            setState({})
          }}
        >
          Stop Python check
        </button>
      ) : (
        <button
          type="button"
          className="subtle"
          title="Reopen the library version and compare calculations locally using Pyodide"
          onClick={check}
        >
          Verify with Python
        </button>
      )}
      <details>
        <summary>R and Python scripts</summary>
        <p>
          Use the original library download. Both scripts check its fingerprint before computing the
          estimates.
        </p>
        <button type="button" className="subtle" onClick={() => download('study.R', rScript)}>
          Reproduce in R
        </button>{' '}
        <button type="button" className="subtle" onClick={() => download('workflow.py', script)}>
          Download Python
        </button>
      </details>
      {state.error && <p role="alert">{state.error}</p>}
      {state.progress && <p role="status">{state.progress}</p>}
      {state.checked && (
        <p role="status">
          {state.checked} Python {state.python} · this tab only.{' '}
          <button
            type="button"
            className="link"
            onClick={() => download('workflow-check.json', state.record!, 'application/json')}
          >
            Download verification JSON
          </button>
        </p>
      )}
    </>
  )
}
