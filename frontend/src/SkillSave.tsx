import { useState } from 'react'
import { SaveAnalysis, type SaveOptions } from './ProjectArtifacts'
import { WorkflowEstimates } from './WorkflowReview'
import type { SkillRecord } from './skillHistory'
import type { SavedWorkflow, WorkflowItem } from './workflowHistory'
import './workflow.css'

export function SkillSave({
  options,
  base,
  checked,
  prepare,
}: {
  options?: SaveOptions
  base?: SavedWorkflow<SkillRecord>
  checked?: SkillRecord
  prepare: () => Promise<SkillRecord>
}) {
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const [saving, setSaving] = useState<SkillRecord>()
  const [saved, setSaved] = useState<WorkflowItem>()
  async function preview() {
    fail('')
    wait(true)
    try {
      setSaving(checked ?? (await prepare()))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  if (!options && !checked) return null
  return (
    <div className="skill-save">
      {options && !saved && (
        <button className="subtle" disabled={busy} onClick={() => void preview()}>
          {base ? 'Save version' : 'Save workflow to project'}
        </button>
      )}
      {base && checked && (
        <details className="workflow-comparison">
          <summary>
            {checked.input === base.snapshot.input
              ? 'Original result verified'
              : 'Compare with v' + base.item.version}
          </summary>
          <WorkflowEstimates current={checked} previous={base} />
        </details>
      )}
      {saved && (
        <span role="status">
          Saved · {saved.title} · v{saved.version} · Project artifacts
        </span>
      )}
      {error && <p role="alert">{error}</p>}
      {options && saving && (
        <SaveAnalysis
          options={options}
          workflow={saving}
          base={base}
          close={() => setSaving(undefined)}
          done={({ item }: { item: WorkflowItem }) => {
            setSaved(item)
            setSaving(undefined)
          }}
        />
      )}
    </div>
  )
}
