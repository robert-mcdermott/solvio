import { useState, type ReactNode } from 'react'
import { FileArchive } from 'lucide-react'
import { Modal } from './Dialogs'
import { download } from './api'
import { methods, reviewBundle, reviewNotes } from './anndataBundle'
import { roles } from './anndata'
import { missingness, stepNames } from './anndataPlan'
import type { Summary } from './anndataHistory'
import styles from './coverage.css?inline'
import { version } from '../package.json'

type Presentation = {
  review: Summary
  findings?: ReactNode
  figure?: ReactNode
}

function Checks({ review }: { review: Summary }) {
  const notes = reviewNotes(review)
  return (
    <>
      <h3>Quality review</h3>
      {notes.length ? (
        <ul>
          {notes.map((n) => (
            <li key={n.finding}>
              <b>{n.finding}</b> {n.review}
            </li>
          ))}
        </ul>
      ) : (
        <p>No flags from the selected checks. Confirm the study design and units independently.</p>
      )}
    </>
  )
}

function AnnotationTable({ report }: { report: Summary['report'] }) {
  const rows = missingness(report)
  return (
    <article className="ad-findings">
      <p>
        {report.inventory.observations} observations · {rows.length} annotation fields
      </p>
      {!!rows.length && (
        <div className="ad-grid">
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Recorded</th>
                <th>Missing</th>
                <th>Missing share</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.field}>
                  <th scope="row">{r.field}</th>
                  <td>{r.recorded}</td>
                  <td>{r.missing}</td>
                  <td>{((100 * r.missing) / report.inventory.observations).toFixed(2)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}

export async function renderReview({ review, findings, figure }: Presentation) {
  const { renderToStaticMarkup } = await import('react-dom/server')
  const { report, coverage, proposal } = review
  const title = coverage?.plan.pair
    ? 'Within-donor change'
    : coverage?.plan.mapping.measurement
      ? 'Donor-level summary'
      : coverage
        ? 'Donor coverage'
        : 'Annotation completeness'
  const content = renderToStaticMarkup(
    <main className="ad-print">
      <h1>Solvio · {title}</h1>
      {findings ?? <AnnotationTable report={report} />}
      <Checks review={review} />
      <h2>Methods draft</h2>
      {methods(review)
        .trim()
        .split('\n\n')
        .map((line) => (
          <p key={line}>{line}</p>
        ))}
      <h2>Provenance</h2>
      <p>
        Analysis plan v1 · {proposal.source}
        {proposal.edited ? ' · Edited' : ''}
        <br />
        {proposal.intent.steps.map((s) => stepNames[s]).join(' → ')}
      </p>
      {proposal.reusedWorkflowSha256 && (
        <p>Imported workflow SHA-256 · {proposal.reusedWorkflowSha256}</p>
      )}
      {coverage && (
        <p>
          {roles.map((key) => key + ' · ' + (coverage.plan.mapping[key] || 'unmapped')).join(' / ')}
          {coverage.plan.mapping.measurement &&
            ' / measurement · ' + coverage.plan.mapping.measurement}
        </p>
      )}
      <p>
        {coverage?.plan.operation ?? report.schema} · Solvio export {version}
      </p>
      <p>Input SHA-256 · {report.inventory.sha256}</p>
      <p>Image · {report.image}</p>
      <p>Script · {report.environment.script}</p>
      <p>Lockfile · {report.environment.lock}</p>
    </main>,
  )
  return {
    html: `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Solvio · ${title}</title><style>${styles}</style></head><body>${content}</body></html>`,
    svg: figure ? renderToStaticMarkup(figure) : undefined,
  }
}

export function BundleExport({ review, findings, figure }: Presentation) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const { inventory } = review.report
  async function save() {
    setBusy(true)
    setError('')
    try {
      const [{ default: script }, { default: lock }, { default: license }] = await Promise.all([
        import('../../deploy/analysis/h5ad.py?raw'),
        import('../../deploy/analysis/uv.lock?raw'),
        import('../../LICENSE?raw'),
      ])
      const { blob, sourceIncluded } = await reviewBundle(
        review,
        { script, lock, license, version },
        (data) => renderReview({ review: data, findings, figure }),
      )
      download(
        'solvio-' +
          (review.coverage?.plan.pair
            ? 'paired-change'
            : review.coverage?.plan.mapping.measurement
              ? 'donor-summary'
              : review.coverage
                ? 'coverage'
                : 'annotations') +
          '-' +
          inventory.sha256.slice(0, 8) +
          '.zip',
        blob,
      )
      setNotice(
        sourceIncluded
          ? 'Bundle prepared with matching inspector and lockfile.'
          : 'Bundle prepared without source files. The current inspector or lockfile differs from the saved run.',
      )
      setOpen(false)
    } catch {
      setError('Could not build the bundle. Check the workflow and reload any saved review.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button className="subtle" onClick={() => setOpen(true)}>
        <FileArchive size={16} />
        Reproducibility bundle
      </button>
      {notice && <small role="status">{notice}</small>}
      {open && (
        <Modal
          title="Reproducibility bundle"
          close={() => {
            if (!busy) setOpen(false)
          }}
        >
          <div className="ad-bundle">
            <p>
              {inventory.observations.toLocaleString()} observations ·{' '}
              {review.metric
                ? (review.metric === 'Paired change'
                    ? 'Paired change'
                    : review.metric === 'Donor medians'
                      ? 'Donor medians'
                      : review.metric === 'Donors'
                        ? 'Donor counts'
                        : 'Observation counts') + ' (SVG)'
                : 'Tables only'}{' '}
              · Input {inventory.sha256.slice(0, 12)}
            </p>
            <p>
              Includes a printable report, methods draft, aggregate results, quality review,
              reusable workflow, manifest and checksums. The inspector source and dependency lock
              are included when their fingerprints match.
            </p>
            <div className="save-disclosure">
              <b>Check labels before sharing</b>
              <p>
                The ZIP includes field names, units, group labels, aggregate statistics and
                fingerprints. The original file, filename, question and chat stay out of the export.
              </p>
            </div>
            <Checks review={review} />
            <details>
              <summary>Preview methods draft</summary>
              <p>{methods(review)}</p>
            </details>
            {error && <p role="alert">{error}</p>}
            <div className="ad-actions">
              <button className="link" disabled={busy} onClick={() => setOpen(false)}>
                Cancel
              </button>
              <button className="primary" disabled={busy} onClick={save}>
                {busy ? 'Preparing…' : 'Download ZIP'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  )
}
