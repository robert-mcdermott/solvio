import { useEffect, useState } from 'react'
import type { Study } from './association.worker'
import type { Preview } from './associationFile'
import { suggestColumns, type AssociationFigure, type Mapping, type Build } from './association'
import { AssociationFields } from './AssociationFields'
import { labels, comparisonSummary, type Comparison, type Status } from './harmonization'
import { download } from './api'

export function StudyComparison({
  study,
  f,
  index,
  busy,
  comparison,
  compare,
  perform,
  hasIDs,
}: {
  hasIDs: boolean
  study: Study
  f: AssociationFigure
  index: number
  busy: boolean
  comparison?: Comparison['summary']
  compare: (c?: Comparison['summary']) => void
  perform: (fn: () => Promise<void>) => Promise<void>
}) {
  const [input, choose] = useState<{ file: File; source: Preview }>()
  const [columns, map] = useState<Mapping>()
  const [measure, setMeasure] = useState<AssociationFigure['measure']>('none')
  const [build, setBuild] = useState<Build | ''>('')
  const [regional, subset] = useState(false)
  const [checked, confirm] = useState(false)
  const [pair, show] = useState<ReturnType<Comparison['match']>>()
  const v = f.variants[index]
  useEffect(() => {
    show(undefined)
    if (!comparison) return
    let active = true
    study('match', v).then((value) => {
      if (active) show(value)
    })
    return () => {
      active = false
    }
  }, [comparison, v, study])
  function open(file: File) {
    choose(undefined)
    compare()
    confirm(false)
    setMeasure('none')
    setBuild('')
    void perform(async () => {
      const source = await study('previewB', file)
      subset(source.regional)
      map(suggestColumns(source.preview))
      choose({ file, source })
    })
  }
  return (
    <details className="association-genes study-comparison">
      <summary>Compare with another GWAS</summary>
      {f.measure === 'none' || !hasIDs ? (
        <p>
          Use Edit columns to map rsIDs, both alleles and beta or odds ratio for this study first.
        </p>
      ) : (
        <>
          <p>
            Study A · {f.build} · {f.measure} · {f.tested.toLocaleString('en-US')} observed tests.
            Match Study B by rsID and position, then align single-base effects to A. Strand
            complements are allowed. Swaps negate beta or take the reciprocal odds ratio. A/T and
            C/G pairs are excluded.
          </p>
          <label>
            Study B · public CSV or TSV, optionally gzip compressed{' '}
            <input
              type="file"
              disabled={busy}
              accept=".csv,.tsv,.csv.gz,.tsv.gz"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) open(file)
                e.target.value = ''
              }}
            />
          </label>
          {input && columns && (
            <>
              <p>
                {input.file.name} · {input.source.total.toLocaleString('en-US')} rows
              </p>
              {!comparison ? (
                <fieldset
                  disabled={busy}
                  onChange={(e) => {
                    if (e.target instanceof HTMLSelectElement) confirm(false)
                  }}
                >
                  <legend>Study B settings</legend>
                  <AssociationFields
                    {...{
                      columns,
                      map,
                      measure,
                      setMeasure,
                      build,
                      setBuild,
                      table: input.source.preview,
                    }}
                  />
                  <label>
                    Test scope{' '}
                    <select
                      value={regional ? 'region' : 'full'}
                      onChange={(e) => subset(e.target.value === 'region')}
                    >
                      <option value="full">Full test set</option>
                      <option value="region">Regional extract</option>
                    </select>
                  </label>
                  <p>
                    <label>
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => confirm(e.target.checked)}
                      />{' '}
                      I checked the builds, allele coding, trait definition, outcome direction,
                      effect scale and units for both studies.
                    </label>
                  </p>
                  <button
                    className="primary"
                    disabled={!checked}
                    onClick={() =>
                      perform(async () => {
                        if (build !== f.build)
                          throw Error(
                            'Choose the same genome build for both studies. No coordinate conversion is performed.',
                          )
                        if (measure !== f.measure || columns.effect < 0 || columns.id < 0)
                          throw Error('Map rsIDs and the same estimate scale as study A.')
                        compare(
                          await study('compare', {
                            ...input,
                            settings: [columns, build, measure, regional],
                          }),
                        )
                      })
                    }
                  >
                    Align studies
                  </button>
                </fieldset>
              ) : (
                <>
                  <p>
                    <strong>{comparisonSummary(comparison)}</strong>
                  </p>
                  <div className="association-map">
                    {(Object.keys(comparison.counts) as Status[]).map((key) => (
                      <div key={key} className="gene-overlap">
                        {labels[key]} <b>{comparison.counts[key]?.toLocaleString('en-US')}</b>
                      </div>
                    ))}
                  </div>
                  <p>
                    One result per observed test in A. Missing p-values excluded from ranking · A{' '}
                    {f.total - f.tested}, B {comparison.missingB}. Direction compares estimates with{' '}
                    {measure === 'OR' ? 1 : 0}. Check uncertainty, ancestry, allele coding and
                    sample overlap before interpreting agreement. No pooled effect or replication
                    test.
                  </p>
                  {pair && (
                    <div className="gene-overlap">
                      <strong>
                        {v.name} · {labels[pair.status]}
                      </strong>
                      <p>
                        A · {v.ea} vs {v.other} · {measure} {v.effect ?? 'missing'}
                      </p>
                      {pair.original && (
                        <p>
                          B · {pair.original.ea} vs {pair.original.other} · {measure}{' '}
                          {pair.original.effect ?? 'missing'}
                        </p>
                      )}
                      {pair.aligned !== undefined && (
                        <p>
                          B aligned to A · {measure} {+pair.aligned.toPrecision(6)} ·{' '}
                          {pair.direction === 'neutral'
                            ? 'at the null'
                            : pair.direction + ' direction'}
                        </p>
                      )}
                    </div>
                  )}
                  <div className="study-actions">
                    <button
                      className="subtle"
                      disabled={busy}
                      onClick={() =>
                        perform(async () =>
                          download('allele-alignment.csv', await study('exportPairs'), 'text/csv'),
                        )
                      }
                    >
                      Export alignment and exclusions
                    </button>
                    <button
                      className="link"
                      disabled={busy}
                      onClick={() => {
                        compare()
                        confirm(false)
                        void study('clearComparison')
                      }}
                    >
                      Edit or remove comparison
                    </button>
                  </div>
                  <p className="fine">
                    Saving to chat adds the comparison counts to the summary. Study B and row-level
                    alignments stay in this browser.
                  </p>
                </>
              )}
            </>
          )}
        </>
      )}
    </details>
  )
}
