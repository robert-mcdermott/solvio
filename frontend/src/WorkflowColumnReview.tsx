import { useState } from 'react'
import type { Settings } from './chatReplay'
import type { Alias, MissingColumn } from './workflowColumns'

export function WorkflowColumns({
  missing,
  question,
  apply,
  cancel,
}: {
  missing: MissingColumn[]
  question: string
  apply: (choices: Alias[]) => void
  cancel: () => void
}) {
  const [choices, setChoices] = useState<string[]>([])
  const aliases = missing.flatMap(({ file, template, candidates }, i) => {
    const chosen = candidates.find((f) => f.id === choices[i])
    return chosen ? [{ file, template, column: chosen.id, header: chosen.label }] : []
  })
  return (
    <section className="workflow-template workflow-columns" aria-label="Match workflow columns">
      <strong>Which columns match the template?</strong>
      <p>{question}</p>
      <p>
        These names were missing. Choose only equivalent measurements with the same units, timing
        and codes. Solvio won’t convert values.
      </p>
      {missing.map(({ file, name, template, candidates }, i) => (
        <label key={i}>
          <span>
            {file} · {name} — {template}
          </span>
          <select
            aria-label={file + ' · ' + template}
            value={choices[i] ?? ''}
            onChange={(event) => {
              const updated = [...choices]
              updated[i] = event.target.value
              setChoices(updated)
            }}
          >
            <option value="">Choose a column</option>
            {candidates.map((f) => (
              <option
                key={f.id}
                value={f.id}
                disabled={choices.some(
                  (id, j) => i !== j && file === missing[j].file && f.id === id,
                )}
              >
                {f.label}
              </option>
            ))}
          </select>
        </label>
      ))}
      <p>Only this run will use your choices. The template and files stay unchanged.</p>
      <button
        type="button"
        className="subtle"
        disabled={aliases.length !== missing.length}
        onClick={() => apply(aliases)}
      >
        Run with these columns
      </button>
      <button type="button" className="link" onClick={cancel}>
        Back to question
      </button>
    </section>
  )
}

export function ReviewedColumns({ settings }: { settings?: Settings }) {
  if (
    (settings?.kind !== 'workflow' && settings?.kind !== 'workflowComparison') ||
    !settings.aliases
  )
    return null
  return (
    <section aria-label="Reviewed columns">
      <strong>Reviewed columns</strong> · Values and units unchanged
      <ul>
        {settings.aliases.map((a) => (
          <li key={a.file + a.column}>
            {a.file} · {a.header} used for {a.template}
          </li>
        ))}
      </ul>
    </section>
  )
}
