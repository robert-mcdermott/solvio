import { useState, type ReactNode } from 'react'
import { download } from './api'
import { jsonFingerprint } from './chatReplay'
import { readDataset } from './dataset'
import {
  mappingLabel,
  mappingCsv,
  reviewDictionaries,
  type DictionaryReview,
} from './dictionaryReview'
import { libraryFile } from './libraryInput'
import type { Snapshot } from './resultSummary'
import './dictionary-card.css'

export async function loadDictionaries(sources: DictionaryReview['sources']) {
  return reviewDictionaries(await readSources(sources))
}
export async function readSources(sources: DictionaryReview['sources']) {
  return Promise.all(
    sources.map(async (pin) => ({
      pin,
      table: await readDataset(
        await libraryFile({ ...pin, format: /\.tsv$/i.test(pin.name) ? 'tsv' : 'csv' }, pin.name),
      ),
    })),
  )
}

export function DictionaryCard({
  result,
  ask,
  replay,
  children,
}: {
  result: Snapshot
  ask?: () => void
  replay: boolean
  children?: ReactNode
}) {
  const [filter, select] = useState('')
  const [message, status] = useState('')
  const review = result.dictionaryReview!
  const { sources, rows, coverage } = review
  const shown = rows.filter((r) => !filter || filter === r.decision)
  async function reproduce() {
    status('Checking…')
    try {
      const rebuilt = await loadDictionaries(sources)
      const digest = (s: Snapshot) => jsonFingerprint([s.chart, s.dictionaryReview, s.text])
      if ((await digest(rebuilt)) !== (await digest(result)))
        throw Error(
          'The proposals differ from the saved review. Check the files and Solvio version.',
        )
      status('All proposals and checks match the saved review.')
    } catch (e) {
      status((e as Error).message)
    }
  }
  return (
    <section className="result-card dictionary-card" aria-label="Cohort harmonization">
      <small>Dictionary review · Proposals only</small>
      <h3>{result.chart.title}</h3>
      <p>Use A as the reference. No files were changed or pooled.</p>
      {sources.slice(0, 2).map((p, i) => (
        <div key={p.id}>
          <strong>{i ? 'B' : 'A'}</strong> · {p.name} v{p.number}
          {sources[i + 2] && ' · ' + sources[i + 2].name + ' v' + sources[i + 2].number}
        </div>
      ))}
      <p>{coverage}</p>
      {sources.length === 4 && replay && (
        <p>
          To test the impact, ask “Apply the reviewed mappings and rerun validation for [outcome]”.
          Name the outcome from A.
        </p>
      )}
      <div className="mapping-options" aria-label="Filter mappings">
        {[{ label: '', value: rows.length }, ...result.chart.rows]
          .filter((r) => r.value)
          .map(({ label, value }) => (
            <button
              type="button"
              className="subtle"
              key={label}
              aria-pressed={filter === label}
              onClick={() => select(filter === label ? '' : label)}
            >
              {label || 'All'} · {value}
            </button>
          ))}
      </div>
      <div className="mapping-list" tabIndex={0} role="region" aria-label="Field proposals">
        {shown.map((r, i) => (
          <article key={i}>
            <div>
              <strong>{mappingLabel(r)}</strong>
              <b>{r.decision}</b>
            </div>
            <div>{r.action}</div>
            <small>{[r.basis, r.checks].filter(Boolean).join(' · ')}</small>
          </article>
        ))}
      </div>
      <details>
        <summary>How to use this review</summary>
        <p>
          Matches use concept IDs, names, labels or definitions. Confirm protocols, measurement
          scales and event definitions before analysis. Aligned fields agree on the metadata checked
          here. This does not establish clinical equivalence.
        </p>
        <p>
          Exclude blanks and documented missing codes before conversion. Check for undocumented
          sentinels and compare distributions after harmonization. Keep original values for
          sensitivity checks.
        </p>
        {sources.map((p) => (
          <p key={p.id}>
            {p.name} v{p.number} · SHA-256 <code>{p.sha256}</code>
          </p>
        ))}
      </details>
      <div className="mapping-options">
        <button
          type="button"
          className="subtle"
          onClick={() => download('cohort-mappings.csv', mappingCsv(review), 'text/csv')}
        >
          Download all mappings
        </button>
        {replay && (
          <button
            type="button"
            className="subtle"
            onClick={reproduce}
            disabled={message === 'Checking…'}
          >
            Reproduce review
          </button>
        )}
        {ask && (
          <button type="button" className="subtle" onClick={() => ask()}>
            Ask about this summary
          </button>
        )}
      </div>
      {message && <p role="status">{message}</p>}
      {children}
    </section>
  )
}
