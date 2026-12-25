import { libraryFile } from './libraryInput'
import type { Snapshot } from './resultSummary'
import { workflowScript } from './workflowScript'
import { checkWorkflow, workflowCode } from './workflowVerification'

export function workflowProgram(snapshot: Snapshot, language: 'python' | 'r') {
  const content = language === 'r' ? workflowScript(snapshot.run) : workflowCode(snapshot)
  if (!content)
    throw Error('This workflow cannot be exported. Recalculate it from the library files first.')
  const paired = snapshot.run?.settings.kind === 'workflowComparison'
  return { name: language === 'r' ? 'study.R' : paired ? 'comparison.py' : 'workflow.py', content }
}

// Both the result controls and a request in chat must recheck access and replay
// the pinned versions. A receipt from an earlier session alone is insufficient.
export async function recheckWorkflow(
  snapshot: Snapshot,
  signal: AbortSignal,
  bundle: boolean,
  progress: (step: string) => void,
) {
  const pins = snapshot.run?.files
  if (!pins?.length) throw Error('Use a saved workflow with library files.')
  progress(
    pins.length === 2
      ? 'Checking access to both file versions…'
      : 'Checking access to the saved file version…',
  )
  const [file, second] = await Promise.all(pins.map((p) => libraryFile(p, undefined, signal)))
  signal.throwIfAborted()
  progress('Replaying the saved workflow and checking estimates in browser Python…')
  const verification = await checkWorkflow(snapshot, file, signal, second)
  signal.throwIfAborted()
  if (!bundle) return { verification }
  progress('Preparing the checked report and scripts…')
  const { workflowPackage } = await import('./workflowPackage')
  signal.throwIfAborted()
  const content = await workflowPackage(
    snapshot,
    verification,
    workflowProgram(snapshot, 'python').content,
    workflowProgram(snapshot, 'r').content,
  )
  signal.throwIfAborted()
  return { verification, archive: { name: 'solvio-workflow.zip', content } }
}
