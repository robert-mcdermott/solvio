import { useEffect, useState } from 'react'
import { inspectFasta, type FastaStats } from './fasta'

export function FastaPreview({
  file,
  close,
  attach,
}: {
  file: File
  close: () => void
  attach: (stats: FastaStats) => void
}) {
  const [stats, setStats] = useState<FastaStats>()
  const [issue, setIssue] = useState('')
  useEffect(() => {
    let current = true
    inspectFasta(file).then(
      (value) => {
        if (current) setStats(value)
      },
      (err) => {
        if (current)
          setIssue(err instanceof TypeError ? 'Choose a plain UTF-8 FASTA file.' : err.message)
      },
    )
    return () => {
      current = false
    }
  }, [file])
  return (
    <section className="composer fasta-preview" aria-label="FASTA inventory">
      <div className="plot-hint">
        <strong>FASTA inventory</strong> · Browser only
      </div>
      {issue ? (
        <p role="alert">{issue}</p>
      ) : stats ? (
        <div role="status">
          <dl>
            {(
              [
                ['Records', stats.records],
                ['Repeated IDs', stats.repeats],
                ['Total symbols', stats.total],
                ['Shortest', stats.min],
                ['Median length', stats.median],
                ['Longest', stats.max],
              ] as const
            ).map(([term, value]) => (
              <div key={term}>
                <dt>{term}</dt>
                <dd>{value.toLocaleString()}</dd>
              </div>
            ))}
          </dl>
          <small>
            Lengths include *. Repeats count extra records with the same first header field,
            including case. Sequence type and biological validity are unchecked.
          </small>
          <p>
            Only these totals and definitions will be attached. The file name, headers and sequences
            stay in this tab. Review the summary before sending it to the model.
          </p>
        </div>
      ) : (
        <p role="status">Reading FASTA locally…</p>
      )}
      <div className="plot-hint">
        {stats && (
          <button type="button" className="primary" onClick={() => attach(stats)}>
            Attach summary to chat
          </button>
        )}
        <button type="button" className="subtle" onClick={close}>
          Close
        </button>
      </div>
    </section>
  )
}
