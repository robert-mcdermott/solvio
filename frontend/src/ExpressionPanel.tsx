import { usePathways } from './PathwayTable'
import { requestsPathways } from './expressionIntent'
import { SkillSave } from './SkillSave'
import {
  expressionRecord,
  verifySkill,
  type ExpressionRecord,
  type ReusedSkill,
} from './skillHistory'
import type { SaveOptions } from './ProjectArtifacts'
import type { Recalculated } from './chatReplay'
import { volcanoData } from './chatFigures'
import { BringToChat } from './ChatResult'
import { expressionSummary } from './resultSummary'
import { useMemo, useRef, useState } from 'react'
import { ChevronLeft, Download, MonitorCheck, Search } from 'lucide-react'
import type { Dataset } from './dataset'
import { download } from './api'
import {
  analyzeExpression,
  direction,
  expressionCSV,
  expressionExample,
  expressionDraft,
  isExample,
  planProblem,
  reopenExpression,
  runRecord,
  validFilters,
  type ExpressionReport,
  type Filters,
  type Gene,
  type Plan,
} from './expression'
import { VolcanoPlot, SampleProfile, effectLabel, pLabel } from './VolcanoPlot'
import './forest.css'
import './expression.css'

const methods = {
  moderated: 'Moderated t · empirical Bayes',
  welch: 'Welch t · unequal variances',
  import: 'Import log₂ fold changes and raw p-values',
}
function Mapping({
  locked,
  table,
  plan,
  update,
}: {
  table: Dataset
  plan: Plan
  locked?: boolean
  update: (p: Partial<Plan>) => void
}) {
  function column(key: 'gene' | 'effect' | 'p', title: string) {
    return (
      <label key={key}>
        {title}
        <select
          value={plan[key]}
          onChange={(e) => {
            const index = Number(e.target.value)
            update(
              key === 'gene'
                ? {
                    gene: index,
                    reference: plan.reference.filter((i) => i !== index),
                    comparison: plan.comparison.filter((i) => i !== index),
                  }
                : { [key]: index },
            )
          }}
        >
          <option value={-1}>Choose a column</option>
          {table.columns.map((c, i) => (
            <option key={i} value={i}>
              {c}
            </option>
          ))}
        </select>
      </label>
    )
  }
  return (
    <>
      <fieldset className="workflow-controls study-grid" disabled={locked}>
        <label className="wide">
          Input and analysis
          <select
            value={plan.method}
            onChange={(e) => update({ method: e.target.value as Plan['method'] })}
          >
            {Object.entries(methods).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {column('gene', 'Gene identifier')}
        <label>
          Multiple testing
          <select
            value={plan.correction}
            onChange={(e) => update({ correction: e.target.value as Plan['correction'] })}
          >
            <option value="BH">Benjamini–Hochberg</option>
            <option>Bonferroni</option>
          </select>
        </label>
        <label className="wide">
          Reference group
          <input
            placeholder="Reference"
            maxLength={32}
            value={plan.baseline}
            onChange={(e) => update({ baseline: e.target.value })}
          />
        </label>
        <label className="wide">
          Comparison group
          <input
            placeholder="Comparison"
            maxLength={32}
            value={plan.contrast}
            onChange={(e) => update({ contrast: e.target.value })}
          />
        </label>
        {plan.method === 'import' && (
          <>
            {column('effect', 'log₂ fold change')}
            {column('p', 'Raw p-value')}
          </>
        )}
      </fieldset>
      {plan.method === 'import' ? (
        <p>
          Use the full test family before significance filtering. Positive log₂ fold change must
          mean higher expression in the comparison group. Missing raw p-values are reported
          separately.
        </p>
      ) : (
        <>
          <h3>Assign independent samples</h3>
          <p>
            Use one column per biological replicate with continuous, normalized log₂ expression.
            Exclude annotations. Use a separate workflow for raw counts, individual cells, paired
            samples or batch adjustment.
          </p>
          <div className="study-grid de-columns">
            {table.columns.map((name, i) =>
              i === plan.gene ? null : (
                <label key={i}>
                  {name}
                  <select
                    value={
                      plan.reference.includes(i)
                        ? 'reference'
                        : plan.comparison.includes(i)
                          ? 'comparison'
                          : ''
                    }
                    onChange={(e) => {
                      const reference = plan.reference.filter((j) => j !== i),
                        comparison = plan.comparison.filter((j) => j !== i)
                      if (e.target.value === 'reference') reference.push(i)
                      if (e.target.value === 'comparison') comparison.push(i)
                      update({
                        reference: reference.sort((a, b) => a - b),
                        comparison: comparison.sort((a, b) => a - b),
                      })
                    }}
                  >
                    <option value="">Exclude</option>
                    <option value="reference">{plan.baseline || 'Reference'}</option>
                    <option value="comparison">{plan.contrast || 'Comparison'}</option>
                  </select>
                </label>
              ),
            )}
          </div>
          <p>
            {plan.reference.length} reference · {plan.comparison.length} comparison · Positive
            change means higher expression in {plan.contrast || 'the comparison group'}. Incomplete
            genes and genes with no within-group variation are reported separately.
          </p>
        </>
      )}
    </>
  )
}
const pageSize = 10
function Explore({
  pathways,
  initial = 0,
  table,
  report,
  filters,
  setFilters,
}: {
  table: Dataset
  report: ExpressionReport
  filters: Filters
  pathways: boolean
  initial?: number
  setFilters: (f: Filters) => void
}) {
  const { genes, skipped, plan } = report
  const pathway = usePathways(report, filters, pathways)
  const [selected, pick] = useState(genes[initial] ?? genes[0])
  const [query, search] = useState('')
  const [subset, filter] = useState('All')
  const [sort, order] = useState('p')
  const [page, go] = useState(0)
  const [error, fail] = useState('')
  const [alpha, setAlpha] = useState(String(filters.alpha)),
    [minimum, setMinimum] = useState(String(filters.minimum))
  const valid =
    minimum.trim() !== '' && validFilters({ alpha: Number(alpha), minimum: Number(minimum) })
  const record = useMemo(() => runRecord(report, filters), [report, filters])
  const visible = useMemo(() => {
    const matches = genes.filter(
      (g) =>
        g.name.toLowerCase().includes(query.trim().toLowerCase()) &&
        (subset === 'All' || direction(g, filters) === subset),
    )
    if (sort === 'effect') matches.sort((a, b) => Math.abs(b.effect) - Math.abs(a.effect))
    if (sort === 'gene') matches.sort((a, b) => a.name.localeCompare(b.name))
    return matches
  }, [genes, query, subset, filters, sort])
  const pages = Math.ceil(visible.length / pageSize)
  const clipped = genes[0].adjusted < 1e-300
  async function exportFigure() {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      download(
        'solvio-volcano.svg',
        renderToStaticMarkup(<VolcanoPlot report={report} filters={filters} selected={selected} />),
        'image/svg+xml',
      )
    } catch {
      fail('Could not export the volcano plot.')
    }
  }
  function selectPoint(g: Gene) {
    pick(g)
    const index = visible.indexOf(g)
    if (index >= 0) go(Math.floor(index / pageSize))
    else {
      search('')
      filter('All')
      order('p')
      go(Math.floor(genes.indexOf(g) / pageSize))
    }
  }
  return (
    <>
      <div className="de-controls">
        <label>
          Adjusted p ≤{' '}
          <input
            type="number"
            step="any"
            min={0}
            max={1}
            value={alpha}
            onChange={(e) => setAlpha(e.target.value)}
          />
        </label>
        <label>
          |log₂ FC| ≥{' '}
          <input
            type="number"
            step="any"
            min={0}
            value={minimum}
            onChange={(e) => setMinimum(e.target.value)}
          />
        </label>
        <button
          disabled={!valid}
          className="subtle"
          onClick={() => {
            setFilters({ alpha: Number(alpha), minimum: Number(minimum) })
            go(0)
          }}
        >
          Apply cutoffs
        </button>
        <span className="de-count" aria-live="polite">
          {record.tested} tested · <b>{record.counts.Lower} lower</b> ·{' '}
          <b>{record.counts.Higher} higher</b> · {record.excluded} excluded
        </span>
      </div>
      {!valid && (
        <p role="status">
          Choose an adjusted p cutoff above 0 and up to 1 and a nonnegative effect cutoff.
        </p>
      )}
      {valid && (filters.alpha !== Number(alpha) || filters.minimum !== Number(minimum)) && (
        <p role="status">Apply the new cutoffs to update the plot and exports.</p>
      )}
      <div className="de-row">
        <div className="de-chart">
          <VolcanoPlot report={report} filters={filters} selected={selected} pick={selectPoint} />
        </div>
        <section className="de-focus" aria-live="polite">
          <small>SELECTED GENE · ROW {selected.row}</small>
          <h3>{selected.name}</h3>
          <p>
            {direction(selected, filters) === 'Other'
              ? 'Outside screen'
              : direction(selected, filters) + ' in ' + plan.contrast}
          </p>
          <dl>
            <dt>log₂ fold change</dt>
            <dd>{effectLabel(selected.effect)}</dd>
            <dt>Raw p</dt>
            <dd>{pLabel(selected.p)}</dd>
            <dt>{plan.correction} adjusted p</dt>
            <dd>{pLabel(selected.adjusted)}</dd>
          </dl>
          {plan.method === 'import' ? (
            <p>Imported estimate. Individual sample values are unavailable.</p>
          ) : (
            <SampleProfile
              groups={[
                {
                  name: plan.baseline,
                  values: plan.reference.map((j) => Number(table.rows[selected.row - 1][j])),
                },
                {
                  name: plan.contrast,
                  values: plan.comparison.map((j) => Number(table.rows[selected.row - 1][j])),
                },
              ]}
            />
          )}
        </section>
      </div>
      <p>
        Select a point or search the table to inspect a gene. Cutoffs and filters leave the original{' '}
        {genes.length} tests unchanged. {clipped && 'Vertical values above 300 are capped. '}
        {genes.some((g) => g.p === 0) && '0* indicates a reported zero or numerical underflow.'}
      </p>
      <div className="study-actions">
        <button className="primary" onClick={() => void exportFigure()}>
          <Download size={16} />
          Volcano SVG
        </button>
        <button
          className="subtle"
          onClick={() =>
            download('solvio-expression.csv', expressionCSV(report, filters), 'text/csv')
          }
        >
          All results CSV
        </button>
        {table.sha256 && (
          <button
            className="subtle"
            onClick={() =>
              download(
                'solvio-expression.json',
                JSON.stringify(record, null, 2),
                'application/json',
              )
            }
          >
            Run JSON
          </button>
        )}
        {!pathway.pending && (
          <BringToChat
            note={
              pathway.summary
                ? 'Save the chart to keep enrichment. Summary only omits pathways. The file stays local.'
                : undefined
            }
            source={() => ({
              input: report.sha256,
              report,
              settings: {
                kind: 'expression',
                plan: report.plan,
                filters,
                selected: genes.indexOf(selected),
              },
            })}
            plot={() => volcanoData(report, filters, selected, pathway.summary)}
            build={() => expressionSummary(report, filters, selected)}
          />
        )}
        <span>{methods[plan.method]}</span>
      </div>
      {error && <p role="alert">{error}</p>}
      {pathway.panel}
      <h3>Explore genes</h3>
      <div className="de-controls">
        <label>
          <Search size={16} />
          <input
            type="search"
            aria-label="Search genes"
            placeholder="Gene identifier"
            value={query}
            onChange={(e) => {
              search(e.target.value)
              go(0)
            }}
          />
        </label>
        <select
          aria-label="Filter direction"
          value={subset}
          onChange={(e) => {
            filter(e.target.value)
            go(0)
          }}
        >
          <option value="All">All genes</option>
          <option>Higher</option>
          <option>Lower</option>
          <option>Other</option>
        </select>
        <select
          aria-label="Order genes"
          value={sort}
          onChange={(e) => {
            order(e.target.value)
            go(0)
          }}
        >
          <option value="p">Adjusted p</option>
          <option value="effect">Absolute effect</option>
          <option value="gene">Gene name</option>
        </select>
        <span>{visible.length} matches</span>
      </div>
      {visible.length > 0 && (
        <>
          <div className="study-scroll">
            <table aria-label="Differential expression results">
              <thead>
                <tr>
                  <th>Gene</th>
                  <th>log₂ FC</th>
                  <th>Raw p</th>
                  <th>Adjusted p</th>
                  <th>Screen</th>
                </tr>
              </thead>
              <tbody>
                {visible.slice(page * pageSize, (page + 1) * pageSize).map((g) => (
                  <tr key={g.row} className={g === selected ? 'selected' : ''}>
                    <td>
                      <button
                        className="link"
                        aria-pressed={g === selected}
                        onClick={() => pick(g)}
                      >
                        {g.name}
                      </button>
                    </td>
                    <td>{effectLabel(g.effect)}</td>
                    <td>{pLabel(g.p)}</td>
                    <td>{pLabel(g.adjusted)}</td>
                    <td>{direction(g, filters)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <div className="de-controls">
              <button className="subtle" disabled={!page} onClick={() => go(page - 1)}>
                Previous
              </button>
              Page {page + 1} of {pages}
              <button className="subtle" disabled={page + 1 >= pages} onClick={() => go(page + 1)}>
                Next
              </button>
            </div>
          )}
        </>
      )}
      {skipped.length > 0 && (
        <details>
          <summary>Excluded genes · {skipped.length}</summary>
          <p>First {Math.min(20, skipped.length)} shown. The CSV includes every exclusion.</p>
          {skipped.slice(0, 20).map((s) => (
            <p key={s.row}>
              Row {s.row} · {s.name} · {s.reason}
            </p>
          ))}
        </details>
      )}
      <p>
        Exports contain gene and group names. The run record saves settings, counts and a
        fingerprint. Keep the original input to replay it. Adjusted p-values test zero change. The
        effect cutoff is a display filter.
      </p>
      {report.prior && (
        <p>
          Common variance prior · {report.prior.scale.toPrecision(5)} ·{' '}
          {report.prior.df === null
            ? 'Fully pooled'
            : report.prior.df.toPrecision(5) + ' prior degrees of freedom'}
        </p>
      )}
    </>
  )
}

export function ExpressionPanel({
  question = '',
  project,
  saveOptions,
  replay,
  table,
  exit,
  back,
}: {
  table: Dataset
  exit: () => void
  question?: string
  project?: Extract<ReusedSkill, { kind: 'expression' }>
  saveOptions?: SaveOptions
  replay?: Extract<Recalculated, { kind: 'expression' }>
  back?: () => void
}) {
  const pathways = replay ? !!replay.figure?.pathways : !project && requestsPathways(question)
  const [draft] = useState(() => expressionDraft(table, project || replay ? '' : question))
  const [plan, setPlan] = useState(project?.plan ?? replay?.report.plan ?? draft.plan)
  const [filters, setFilters] = useState<Filters>(
    project?.base.snapshot.filters ?? replay?.filters ?? { alpha: 0.05, minimum: 1 },
  )
  const [checked, confirm] = useState(false)
  const [report, show] = useState<ExpressionReport | undefined>(replay?.report)
  const [error, fail] = useState(''),
    [notice, notify] = useState(draft.message ?? '')
  const scroll = useRef<HTMLDivElement>(null),
    picker = useRef<HTMLInputElement>(null)
  const example = useMemo(() => isExample(table), [table])
  const [verified, setVerified] = useState<ExpressionRecord>()
  const [running, setRunning] = useState(false)
  const issue = planProblem(table, plan)
  const matches =
    verified &&
    filters.alpha === verified.filters.alpha &&
    filters.minimum === verified.filters.minimum
  const same = project?.base.snapshot.input === table.sha256
  function update(patch: Partial<Plan>) {
    setPlan({ ...plan, ...patch })
    confirm(false)
    fail('')
    notify('')
  }
  async function run() {
    setRunning(true)
    try {
      const next = analyzeExpression(table, plan)
      if (project) {
        const current = await expressionRecord(table, next, filters)
        await verifySkill(project.base.snapshot, current)
        setVerified(current)
      }
      show(next)
      confirm(false)
      fail('')
      notify('')
      scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
      scroll.current?.scrollTo(0, 0)
    } catch (e) {
      fail((e as Error).message)
    }
    setRunning(false)
  }
  async function reopen(f: File) {
    try {
      if (f.size > 16384) throw Error('Select a smaller run JSON.')
      const saved = reopenExpression(table, await f.text())
      update(saved.plan)
      setFilters(saved.filters)
      notify('File fingerprint and counts match. Review the saved settings again.')
    } catch (e) {
      fail(e instanceof SyntaxError ? 'Choose valid run JSON.' : (e as Error).message)
    }
  }
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          {project ? 'Back to project' : 'Close analysis'}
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
      <div className="transcript" ref={scroll}>
        <div className="study-tool expression">
          <div className="study-actions">
            <h2>Differential expression</h2>
            {report ? (
              <button
                className="subtle"
                onClick={() => {
                  if (project) setFilters(project.base.snapshot.filters)
                  show(undefined)
                  scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
                  scroll.current?.scrollTo(0, 0)
                }}
              >
                Review settings
              </button>
            ) : project ? (
              <small>
                {project.base.item.title} · v{project.base.item.version}
              </small>
            ) : (
              <>
                {example && (
                  <button
                    className="link"
                    onClick={() =>
                      download('synthetic-breast-expression.csv', expressionExample, 'text/csv')
                    }
                  >
                    Example CSV
                  </button>
                )}
                {table.sha256 && (
                  <>
                    <button className="subtle" onClick={() => picker.current?.click()}>
                      Reopen JSON
                    </button>
                    <input
                      hidden
                      type="file"
                      accept=".json"
                      ref={picker}
                      onChange={(e) => {
                        const f = e.target.files?.[0]
                        if (f) void reopen(f)
                        e.target.value = ''
                      }}
                    />
                  </>
                )}
              </>
            )}
          </div>
          <p>
            {example ? 'Synthetic breast tumor profiles · ' : ''}
            {table.name} · {table.rows.length} rows
          </p>
          {notice && <p role="status">{notice}</p>}
          {report ? (
            <>
              {project && !matches && (
                <p>
                  Cutoffs changed. Save a new workflow or restore the saved cutoffs to compare
                  versions.
                </p>
              )}
              <SkillSave
                key={filters.alpha + '-' + filters.minimum}
                options={saveOptions}
                base={matches ? project?.base : undefined}
                checked={matches ? verified : undefined}
                prepare={() => expressionRecord(table, report, filters)}
              />
              <Explore
                pathways={pathways}
                initial={replay?.report === report ? replay.selected : 0}
                report={report}
                table={table}
                filters={filters}
                setFilters={setFilters}
              />
            </>
          ) : (
            <>
              {project && (
                <p>
                  Saved cutoffs · Adjusted p ≤ {filters.alpha} · |log₂ fold change| ≥{' '}
                  {filters.minimum}.{' '}
                  {same
                    ? 'Original file. Check the saved assignments.'
                    : plan.method === 'import'
                      ? 'Confirm the same contrast and raw p-values.'
                      : 'Assign the samples in this matrix to the saved groups.'}
                </p>
              )}
              <fieldset className="workflow-controls" disabled={running || (!!project && same)}>
                <Mapping locked={!!project} table={table} plan={plan} update={update} />
              </fieldset>
              {pathways && (
                <p>
                  Next · Reactome enrichment across both directions. Confirm that each row
                  represents a unique human gene symbol.
                </p>
              )}
              {issue && <p role="status">{issue}</p>}
              <label className="study-confirm">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(e) => confirm(e.target.checked)}
                />
                {plan.method === 'import'
                  ? 'I checked the contrast direction and included the complete test family with raw p-values.'
                  : 'I checked independent biological replicates, normalization on the log₂ scale, sample assignments and comparison direction.'}
              </label>
              <button className="primary" disabled={running || !!issue || !checked} onClick={run}>
                {plan.method === 'import' ? 'Review volcano plot' : 'Analyze expression'}
              </button>
            </>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      </div>
    </div>
  )
}
