import { useEffect, useRef, useState } from 'react'
import { SaveWorkflowTemplate } from './SaveWorkflowTemplate'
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
  const paired = run?.settings.kind === 'workflowComparison'
  if (!script || !pin || !run) return null
  async function check(bundle = false) {
    if (!pin || !script || !run?.files || task.current) return
    const controller = new AbortController()
    task.current = controller
    const { signal } = controller
    setState({
      progress: paired
        ? 'Checking access to both file versions…'
        : 'Checking access to the saved file version…',
    })
    try {
      const [file, second] = await Promise.all(
        run.files.map((p) => libraryFile(p, undefined, signal)),
      )
      signal.throwIfAborted()
      setState({
        progress: 'Replaying the saved workflow and checking estimates in browser Python…',
      })
      const verification = await checkWorkflow(snapshot, file, signal, second)
      signal.throwIfAborted()
      if (bundle) {
        setState({ progress: 'Preparing the checked report and scripts…' })
        const { workflowPackage } = await import('./workflowPackage')
        const zip = await workflowPackage(snapshot, verification, script, rScript)
        signal.throwIfAborted()
        download('solvio-workflow.zip', zip)
      }
      const { receipt, checked, record } = verification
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
          title="Reopen saved inputs and compare calculations locally using Pyodide"
          onClick={() => check()}
        >
          Verify with Python
        </button>
      )}
      {!paired && <SaveWorkflowTemplate snapshot={snapshot} />}
      <details>
        <summary>R and Python scripts</summary>
        <p>
          {paired
            ? 'Use both original files in order, A then B. The scripts check both fingerprints.'
            : 'Use the original library download. Both scripts check its fingerprint before computing the estimates.'}
        </p>
        <button type="button" className="subtle" onClick={() => download('study.R', rScript)}>
          Reproduce in R
        </button>{' '}
        <button
          type="button"
          className="subtle"
          onClick={() => download(paired ? 'comparison.py' : 'workflow.py', script)}
        >
          {paired ? 'Download Python comparison' : 'Download Python'}
        </button>
        <p>
          Recheck in browser Python and package both scripts, a report, coverage figure and
          verification files. Includes labels and group summaries that may reveal small groups.
          Original tables and individual scatter points stay out. R runs separately.
        </p>
        <button
          type="button"
          className="subtle"
          disabled={!!state.progress}
          onClick={() => check(true)}
        >
          Download checked workflow ZIP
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
