import { useEffect, useState } from 'react'
import type { Study } from './association.worker'
import type { AssociationFigure } from './association'
import { verdicts, type ReferenceCheck } from './variantReference'
import { download } from './api'

export function ReferencePanel({
  study,
  f,
  index,
  busy,
  perform,
}: {
  study: Study
  f: AssociationFigure
  index: number
  busy: boolean
  perform: (fn: () => Promise<void>) => Promise<void>
}) {
  const [report, show] = useState<{ name: string } & ReferenceCheck['summary']>()
  const [selected, set] = useState('')
  const v = f.variants[index]
  useEffect(() => {
    set('')
    if (!report) return
    let active = true
    study('checkRank', v.rank).then((value) => {
      if (active) set(value)
    })
    return () => {
      active = false
    }
  }, [study, v, report])
  return (
    <details className="association-genes study-comparison">
      <summary>Check against a reference table</summary>
      <p>
        Compare every observed test with a trusted public {f.build} SNP table in this browser. Use
        one-based positions and forward-strand alleles. No data is sent or recoded.
      </p>
      <p>
        CSV or TSV, optionally gzip compressed · columns in order{' '}
        <code>rsid,build,chr,bp,ref,alt</code>
      </p>
      <label>
        Reference table{' '}
        <input
          type="file"
          disabled={busy}
          accept=".csv,.tsv,.csv.gz,.tsv.gz"
          onChange={(e) => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (!file) return
            show(undefined)
            void perform(async () => show({ name: file.name, ...(await study('reference', file)) }))
          }}
        />
      </label>
      {report && (
        <>
          <p>
            {report.name} · {report.total.toLocaleString('en-US')} reference rows ·{' '}
            {f.tested.toLocaleString('en-US')} observed tests
          </p>
          <p>
            <strong>{v.name}</strong> · {selected}
          </p>
          {Object.entries(verdicts).map(([key, label]) => {
            const count = report.counts[key as keyof typeof verdicts]
            return count ? (
              <p key={key}>
                {label} · {count.toLocaleString('en-US')}
              </p>
            ) : null
          })}
          <p>
            Review mismatches before comparing studies. This check uses the supplied reference as
            given. It does not filter alignments or validate effect estimates. Export before leaving
            this analysis.
          </p>
          <button
            className="subtle"
            disabled={busy}
            onClick={() =>
              perform(async () =>
                download('reference-checks.csv', await study('exportReference'), 'text/csv'),
              )
            }
          >
            Export reference checks
          </button>
        </>
      )}
    </details>
  )
}
