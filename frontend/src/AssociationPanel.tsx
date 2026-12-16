import { useState, useMemo, useRef } from 'react'
import { ChevronLeft, MonitorCheck } from 'lucide-react'
import { download } from './api'
import { BringToChat } from './ChatResult'
import { snapshot } from './resultSummary'
import { parseTable, type Dataset } from './dataset'
import {
  analyzeAssociations,
  regionalExtract,
  associationExample,
  associationSnapshot,
  associationExport,
  variantDetail,
  fields,
  keys,
  suggestColumns,
  threshold,
  score,
  type AssociationFigure,
  type Build,
} from './association'
import type { Settings, Output } from './associationFile'
import { AssociationPlots } from './AssociationPlots'

import { AssociationGenes, annotationNotes, type GeneResult } from './AssociationGenes'
const example = parseTable(associationExample, ',')
export function AssociationPanel({
  table,
  total = table.rows.length,
  regionalFile,
  execute,
  exit,
  back,
}: {
  table: Dataset
  total?: number
  regionalFile?: boolean
  execute?: (...options: Settings) => Promise<Output>
  exit: () => void
  back?: () => void
}) {
  const synthetic = useMemo(
    () =>
      table.rows.length === example.rows.length &&
      JSON.stringify(table.columns) === JSON.stringify(example.columns) &&
      JSON.stringify(table.rows) === JSON.stringify(example.rows),
    [table],
  )
  const plots = useRef<HTMLDivElement>(null)
  const [columns, map] = useState(() => suggestColumns(table))
  const [build, setBuild] = useState<Build | ''>(synthetic ? 'GRCh38' : '')
  const [measure, setMeasure] = useState<AssociationFigure['measure']>(synthetic ? 'beta' : 'none')
  const [annotation, setAnnotation] = useState<GeneResult>()
  const [loadingGenes, setLoadingGenes] = useState(false)
  const [regional, setRegional] = useState(() => regionalFile ?? regionalExtract(table))
  const [confirmed, confirm] = useState(synthetic)
  const [error, fail] = useState('')
  const [result, show] = useState<ReturnType<typeof analyzeAssociations>>()
  const [index, select] = useState(0)
  const [processing, working] = useState(false)
  async function run() {
    try {
      if (!build || !confirmed)
        throw Error('Choose the genome build and confirm the test set first.')
      setAnnotation(undefined)
      working(true)
      show(
        execute
          ? await execute(columns, build, measure, regional)
          : analyzeAssociations(table, columns, build, measure, regional),
      )
      fail('')
      select(0)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      working(false)
    }
  }
  const f = result?.figure
  const counts = useMemo(
    () =>
      f
        ? f.build +
          ' · ' +
          f.tested +
          ' observed tests · ' +
          (f.total - f.tested) +
          ' missing p-values · ' +
          (f.regional
            ? 'regional extract.'
            : f.variants.filter((v) => v.p <= threshold(f.total)).length +
              ' at p ≤ 0.05 / ' +
              f.total +
              '.')
        : '',
    [f],
  )
  const limits =
    'Association does not establish causality. Population structure, relatedness and filtering may affect the plots. Check the underlying analysis and replication.'
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          Close analysis
        </button>
        <span>
          <MonitorCheck size={16} />
          Browser analysis · Save results explicitly
        </span>
        {back && (
          <button className="subtle" onClick={back}>
            Other analyses
          </button>
        )}
      </div>
      <div className="transcript" key={f ? 'plots' : 'setup'}>
        <div className="study-tool expression">
          <div className="study-actions">
            <h2>Variant associations</h2>
            {synthetic && (
              <button
                className="subtle"
                onClick={() =>
                  download('synthetic-associations.csv', associationExample, 'text/csv')
                }
              >
                Download example
              </button>
            )}
            {f && (
              <button className="subtle" disabled={loadingGenes} onClick={() => show(undefined)}>
                Edit columns
              </button>
            )}
          </div>
          <p>
            {synthetic ? 'Synthetic example · ' : ''}
            {total} rows {f && ' · ' + counts}
          </p>
          {processing ? (
            <p role="status">Checking variants and ranking p-values…</p>
          ) : f && result ? (
            <>
              <div ref={plots}>
                <AssociationPlots
                  data={f}
                  index={index}
                  select={select}
                  local
                  annotation={annotation?.map}
                />
              </div>
              <AssociationGenes
                index={index}
                busy={loadingGenes}
                wait={setLoadingGenes}
                f={f}
                report={annotation}
                show={setAnnotation}
                synthetic={synthetic}
                select={(i) => {
                  select(i)
                  plots.current?.scrollIntoView({ block: 'start' })
                }}
              />
              <button
                className="subtle"
                onClick={() =>
                  download(
                    'association-results.csv',
                    associationExport(f, result.missing),
                    'text/csv',
                  )
                }
              >
                Export all tests and exclusions
              </button>
              <p>{limits}</p>
              {!loadingGenes && (
                <BringToChat
                  allowSynthetic={!synthetic}
                  note={
                    annotation
                      ? 'Summary includes selected gene overlaps, up to three pathway memberships and up to three enrichment results when available. Annotation files stay local.'
                      : 'The file stays local.'
                  }
                  plot={() => associationSnapshot(f, index)}
                  build={() =>
                    snapshot(
                      'Variant associations',
                      'Observed −log₁₀ p',
                      [f.variants[index], ...f.variants.slice(0, 8).filter((_, i) => i !== index)]
                        .slice(0, 8)
                        .map((v) => ({ label: v.name, value: score(v.p) })),
                      [
                        counts,
                        ...(annotation ? annotationNotes(annotation, index) : []),
                        f.regional
                          ? 'Regional extract only. Ranks and Q–Q coordinates describe this subset. No genome-wide inference.'
                          : 'Bonferroni over all input rows, including missing tests. Q–Q uses (rank − 0.5) / observed tests.',
                        'Selected ' +
                          f.variants[index].name +
                          ' · ' +
                          variantDetail(f, f.variants[index]),
                        'Selection followed by leading associations.',
                        limits,
                      ],
                      synthetic,
                    )
                  }
                />
              )}
            </>
          ) : (
            <>
              <p>
                Use public summary statistics for a single trait. Choose chromosome, position and
                raw p-value. Optional fields help interpret the selected variant.
              </p>
              <div className="association-map">
                <label>
                  Genome build
                  <select value={build} onChange={(e) => setBuild(e.target.value as Build)}>
                    <option value="">Choose build</option>
                    <option>GRCh37</option>
                    <option>GRCh38</option>
                  </select>
                </label>
                {keys.map((key) => (
                  <label key={key}>
                    {fields[key][0]}
                    <select
                      value={columns[key]}
                      onChange={(e) => {
                        map({ ...columns, [key]: +e.target.value })
                        if (key === 'effect') setMeasure('none')
                      }}
                    >
                      <option value="-1">
                        {['chr', 'bp', 'p'].includes(key) ? 'Choose column' : 'Ignore'}
                      </option>
                      {table.columns.map((name, i) => (
                        <option key={i} value={i}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
                {columns.effect !== -1 && (
                  <label>
                    Estimate scale
                    <select
                      value={measure}
                      onChange={(e) => setMeasure(e.target.value as AssociationFigure['measure'])}
                    >
                      <option value="none">Choose scale</option>
                      <option value="beta">Beta</option>
                      <option value="OR">Odds ratio</option>
                    </select>
                  </label>
                )}
              </div>
              <p>
                One-based positions on chromosomes 1–22, X or Y. Blank, NA, N/A and null p-values
                are excluded from plots and count toward the full-table Bonferroni denominator.
                Avoid hit-only lists and adjusted or transformed p-values.
              </p>
              {!synthetic && (
                <label>
                  Test scope{' '}
                  <select
                    value={regional ? 'regional' : 'complete'}
                    onChange={(e) => {
                      setRegional(e.target.value === 'regional')
                      confirm(false)
                    }}
                  >
                    <option value="complete">Full test set</option>
                    <option value="regional">Regional extract · descriptive only</option>
                  </select>
                </label>
              )}
              <label>
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => confirm(e.target.checked)}
                />{' '}
                This table contains {regional ? 'a regional extract' : 'the full test set'} for one
                analysis, without filtering by significance. I verified the build and column
                meanings.
              </label>
              {error && <p role="alert">{error}</p>}
              <div className="study-actions">
                <button className="primary" onClick={run}>
                  Plot associations
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
