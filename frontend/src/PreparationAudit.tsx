import { useState } from 'react'
import { api, download } from './api'
import type { Checks, PreparationAudit, StudyRule } from './dataPreparation'
import { changeLabel } from './dataPreparation'

export function StudyChecks({
  study,
  checks,
  violations = 0,
}: {
  study: Record<string, StudyRule>
  checks: Checks
  violations?: number
}) {
  const pending = checks.fields.reduce((n, f) => n + (f.encode ?? 0), 0)
  return (
    <div>
      <strong>
        Study checks · {checks.fields.length} fields · {checks.rows} rows
      </strong>
      <p role={violations ? 'alert' : 'status'}>
        {violations
          ? violations +
            ' unresolved values. Check the source or dictionary before saving. No copy will be written.'
          : pending
            ? pending + ' labels must be encoded to meet the study rules.'
            : 'No violations of the declared rules.'}
      </p>
      <details open={!!violations}>
        <summary>Field rules and missing values</summary>
        {checks.fields.map((f) => {
          const rule = study[f.field]
          const details = [
            rule.type,
            rule.unit,
            rule.required ? 'required' : 'optional',
            rule.min && 'minimum ' + rule.min,
            rule.max && 'maximum ' + rule.max,
            rule.missing.length ? 'missing codes ' + rule.missing.join(', ') : '',
            Object.entries(rule.coding)
              .map(([code, label]) => code + ' = ' + label)
              .join(', '),
          ]
          const issues = [
            f.required && f.required + ' required values missing',
            f.invalid && f.invalid + ' invalid numbers',
            f.outside && f.outside + ' outside bounds',
            f.unknown && f.unknown + ' unknown codes',
            f.encode && f.encode + ' labels to encode',
          ]
          return (
            <p key={f.field}>
              <strong>{f.field}</strong> · {details.filter(Boolean).join(' · ')}
              <br />
              {[...issues, (f.missing ?? 0) + ' missing'].filter(Boolean).join(' · ')}
            </p>
          )
        })}
      </details>
    </div>
  )
}

export function AuditTrail({ audit }: { audit: PreparationAudit }) {
  const [status, setStatus] = useState('')
  const [checking, setChecking] = useState(false)
  async function verify() {
    setChecking(true)
    setStatus('Rebuilding the copy from the original version…')
    try {
      const result = await api<{ sha256: string }>(
        'files/versions/' + audit.output.id + '/verify-preparation',
        'POST',
        {},
      )
      if (result.sha256 !== audit.output.sha256)
        throw Error('The checksum differs from this audit.')
      setStatus('Reproduced the recorded changes and matched the saved file byte for byte.')
    } catch (e) {
      setStatus('Verification failed. ' + (e as Error).message)
    } finally {
      setChecking(false)
    }
  }
  const columns = audit.steps.map((s) => s.field ?? '')
  return (
    <section aria-label="Preparation audit">
      <strong>
        Preparation audit · {audit.output.name} v{audit.output.number}
      </strong>
      <p>
        {audit.source.name} v{audit.source.number} · {audit.rows} original rows · {audit.outputRows}{' '}
        saved · {new Date(audit.created).toLocaleString()}
      </p>
      {audit.dictionary && (
        <p>
          Dictionary · {audit.dictionary.name} v{audit.dictionary.number}
        </p>
      )}
      {audit.recipe && (
        <p>
          Recipe from {audit.recipe.name} v{audit.recipe.number}
        </p>
      )}
      <ol>
        {audit.steps.map((s, i) => (
          <li key={i}>
            {changeLabel(
              { column: s.field == null ? null : i, kind: s.kind, count: s.changed },
              { columns, study: audit.study },
            )}
            <small>
              {' '}
              · {s.matched} matched · {s.changed} changed
            </small>
          </li>
        ))}
      </ol>
      {audit.study && audit.after && <StudyChecks study={audit.study} checks={audit.after} />}
      <button
        type="button"
        className="subtle"
        onClick={() =>
          download(
            audit.output.name + '.audit.json',
            JSON.stringify(audit, null, 2),
            'application/json',
          )
        }
      >
        Download audit JSON
      </button>{' '}
      <button type="button" className="subtle" disabled={checking} onClick={verify}>
        Replay and verify
      </button>
      {status && <p role="status">{status}</p>}
      <p>
        <small>
          Includes version checksums, rules and affected original row numbers, starting at 1 after
          the header.
        </small>
      </p>
    </section>
  )
}
