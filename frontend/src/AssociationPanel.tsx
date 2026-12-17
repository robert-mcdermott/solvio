import { useState, useMemo, useRef } from 'react'
import { ChevronLeft, MonitorCheck } from 'lucide-react'
import { download } from './api'
import { BringToChat } from './ChatResult'
import { snapshot } from './resultSummary'
import { parseTable, type Dataset } from './dataset'
import {
  associationExample,
  associationSnapshot,
  variantDetail,
  suggestColumns,
  score,
  type AssociationFigure,
  type Build,
} from './association'
import type { displayStudy } from './associationFile'
import type { Study } from './association.worker'
import { AssociationFields } from './AssociationFields'
import { ReferencePanel } from './ReferencePanel'
import { StudyComparison } from './StudyComparison'
import type { Comparison } from './harmonization'
import { comparisonSummary } from './harmonization'
import { AssociationPlots } from './AssociationPlots'

import { AssociationGenes, annotationNotes, type GeneResult } from './AssociationGenes'
const example = parseTable(associationExample, ',')
export function AssociationPanel({
  table,
  total = table.rows.length,
  regionalFile,
  study,
  status,
  exit,
  back,
}: {
  table: Dataset
  total?: number
  regionalFile: boolean
  study: Study
  status: string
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
  const [regional, setRegional] = useState(regionalFile)
  const [confirmed, confirm] = useState(synthetic)
  const [error, fail] = useState('')
  const [result, show] = useState<ReturnType<typeof displayStudy>>()
  const [index, select] = useState(0)
  const [processing, working] = useState(false)
  const [comparison, compare] = useState<Comparison['summary']>()
  const [busy, wait] = useState(false)
  async function perform(fn: () => Promise<void>) {
    fail('')
    wait(true)
    try {
      await fn()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  async function run() {
    try {
      if (!build || !confirmed)
        throw Error('Choose the genome build and confirm the test set first.')
      setAnnotation(undefined)
      working(true)
      compare(undefined)
      show(await study('plot', [columns, build, measure, regional]))
      fail('')
      select(0)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      working(false)
    }
  }
  const f = result?.figure
  const sampled = f && f.tested > f.variants.length
  function locate(query: { id: string } | { gene: string }) {
    if (!result || busy || loadingGenes) return
    void perform(async () => {
      const { variant, genes } = await study('locate', query)
      const { figure } = result
      const index = figure.variants.findIndex((v) => v.rank === variant.rank)
      if (index >= 0) select(index)
      else {
        show({ ...result, figure: { ...figure, variants: [...figure.variants, variant] } })
        if (annotation)
          setAnnotation({
            ...annotation,
            map: { ...annotation.map, names: [...annotation.map.names, genes] },
          })
        select(figure.variants.length)
      }
      plots.current?.scrollIntoView({ block: 'start' })
    })
  }
  const counts = useMemo(
    () =>
      f
        ? f.build +
          ' · ' +
          f.tested.toLocaleString('en-US') +
          ' observed tests · ' +
          (f.total - f.tested) +
          ' missing p-values · ' +
          (f.regional
            ? 'regional extract.'
            : result.significant + ' at p ≤ 0.05 / ' + f.total + '.')
        : '',
    [f, result],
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
              <button
                className="subtle"
                disabled={busy || loadingGenes}
                onClick={() => {
                  show(undefined)
                  fail('')
                }}
              >
                Edit columns
              </button>
            )}
          </div>
          <p>
            {synthetic ? 'Synthetic example · ' : ''}
            {total.toLocaleString('en-US')} rows {f && ' · ' + counts}
          </p>
          {processing ? (
            <p role="status">Checking variants and ranking p-values… {status}</p>
          ) : f && result ? (
            <>
              <div ref={plots}>
                <AssociationPlots
                  synthetic={synthetic}
                  data={f}
                  index={index}
                  select={select}
                  local
                  annotation={annotation?.map}
                  requestId={sampled ? (id) => locate({ id }) : undefined}
                />
              </div>
              {error && <p role="alert">{error}</p>}
              {busy && <p role="status">Processing in this browser… {status}</p>}
              {!synthetic && columns.id !== -1 && (
                <ReferencePanel {...{ study, f, index, perform }} busy={busy || loadingGenes} />
              )}
              {!synthetic && (
                <StudyComparison
                  hasIDs={columns.id !== -1}
                  {...{ study, f, index, comparison, compare, perform }}
                  busy={busy || loadingGenes}
                />
              )}
              <AssociationGenes
                study={study}
                perform={perform}
                locateGene={(gene) => locate({ gene })}
                index={index}
                busy={loadingGenes || busy}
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
                disabled={busy || loadingGenes}
                onClick={() =>
                  perform(async () =>
                    download('association-results.csv', await study('exportTests'), 'text/csv'),
                  )
                }
              >
                Export all tests and exclusions
              </button>
              <p>{limits}</p>
              {!loadingGenes && !busy && (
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
                        ...(comparison
                          ? [
                              'Study B · ' +
                                comparison.totalB +
                                ' tests · ' +
                                comparison.missingB +
                                ' missing p-values · ' +
                                (comparison.regionalB ? 'regional' : 'full') +
                                '. ' +
                                comparisonSummary(comparison) +
                                '. Matched by rsID, position and non-palindromic alleles on the same build. Direction alone cannot establish replication.',
                            ]
                          : []),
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
              <AssociationFields
                {...{ columns, map, build, setBuild, measure, setMeasure, table }}
              />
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
