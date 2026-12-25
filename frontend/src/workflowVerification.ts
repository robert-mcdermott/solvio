import driver from '../browser-python/workflow_compare.py?raw'
import source from '../browser-python/workflow.py?raw'
import type { Runtime } from './browserBootstrap'
import { jsonFingerprint, type AnalysisRecord } from './chatReplay'
import type { Snapshot } from './resultSummary'
import { hash } from './visits'
import { comparisonPython, pythonExport, verifyWorkflow, verifyComparison } from './workflowPython'

declare const __BROWSER_PYTHON__: Runtime

export const workflowCode = (snapshot: Snapshot) =>
  snapshot.run?.settings.kind === 'workflowComparison'
    ? comparisonPython(snapshot.run, source, driver)
    : pythonExport(snapshot, source)

export async function checkWorkflow(
  snapshot: Snapshot,
  file: File,
  signal: AbortSignal,
  second?: File,
) {
  const script = workflowCode(snapshot)
  const run = snapshot.run
  const pin = run?.files?.[0]
  const paired = run?.settings.kind === 'workflowComparison'
  if (!run || !script || !pin || paired !== !!second)
    throw Error('Use the original library files for this workflow.')
  const runtime = __BROWSER_PYTHON__
  const result = second
    ? await verifyComparison(snapshot, [file, second], source, driver, runtime, signal)
    : await verifyWorkflow(snapshot, file, source, runtime, signal)
  const receipt: NonNullable<AnalysisRecord['pythonCheck']> = {
    input: run.input,
    output: run.output,
    fileVersion: pin.number,
    ...(run.settings.kind === 'workflowComparison'
      ? { secondInput: run.settings.plan.external, secondFileVersion: run.files![1].number }
      : {}),
    python: runtime.python,
    runtime: runtime.digest,
    scriptSha256: await hash(script),
    resultSha256: await jsonFingerprint(result),
  }
  signal.throwIfAborted()
  const prior = run.pythonCheck
  const changed =
    prior &&
    (prior.runtime !== receipt.runtime ||
      prior.python !== receipt.python ||
      prior.scriptSha256 !== receipt.scriptSha256)
  if (
    prior &&
    (prior.input !== receipt.input ||
      prior.output !== receipt.output ||
      prior.fileVersion !== receipt.fileVersion ||
      prior.secondInput !== receipt.secondInput ||
      prior.secondFileVersion !== receipt.secondFileVersion ||
      (!changed && prior.resultSha256 !== receipt.resultSha256))
  ) {
    throw Error(
      'The original Python check could not be reproduced. Review the saved settings and the file version.',
    )
  }
  const checkedAt = new Date().toISOString()
  return {
    result,
    checkedAt,
    receipt,
    checked:
      ('changes' in result
        ? 'Python matched both files, the contributing rows and the differences across ' +
          result.changes.length +
          ' steps.' +
          ('composition' in result ? ' The group composition check also matched.' : '')
        : 'Python matched the estimates and contributing rows for all ' +
          result.steps.length +
          ' steps. ' +
          result.shared +
          ' of ' +
          result.rows +
          ' rows contributed to every step.') +
      (changed ? ' The Python runtime or script has changed since the original check.' : ''),
    record: JSON.stringify(
      {
        version: paired ? 'solvio.workflow-comparison-check.v1' : 'solvio.workflow-check.v1',
        ...receipt,
        runtime,
        checkedAt,
        result,
      },
      null,
      2,
    ),
  }
}
