import { useEffect, useRef, useState } from 'react'
import {
  ChartScatter,
  Check,
  ChevronDown,
  Download,
  ExternalLink,
  GitBranch,
  Search,
  X,
} from 'lucide-react'
import { skills, type TableSkill } from './skillCatalog'
import { request, download } from './api'
import { tableTypes } from './tableFiles'
import {
  searchInventory,
  shortlist,
  type Inventory,
  type Pipeline,
  type ExpressionExample,
  type ExpressionSelection,
} from './nfcore'
import './nfcore.css'

const date = (value: string) =>
  new Date(value).toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })
const pageSize = 8
const releaseId = (p: Pipeline) => [p.name, p.version, p.revision].join('@')

function ReleaseLink({ row }: { row: Pipeline }) {
  return (
    <a target="_blank" rel="noreferrer" href={`https://nf-co.re/${row.name}/${row.version}`}>
      View release <ExternalLink size={13} />
    </a>
  )
}
type SaveExample = (selection: ExpressionSelection) => Promise<void>

function Example({ example, save }: { example: ExpressionExample; save?: SaveExample }) {
  const [index, choose] = useState(0)
  const [saving, wait] = useState(false)
  const [error, fail] = useState('')
  const item = example.comparisons[index]
  async function add() {
    if (!save || saving) return
    wait(true)
    fail('')
    try {
      await save({ digest: example.digest, comparison: item.id })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <section className="nf-example" aria-label="Verified synthetic result">
      <strong>Explore a completed run · Precomputed synthetic data</strong>
      <div>
        <select
          aria-label="Comparison direction"
          value={index}
          disabled={saving}
          onChange={(e) => choose(Number(e.target.value))}
        >
          {example.comparisons.map((c, i) => (
            <option key={c.id} value={i}>
              {c.target} vs {c.reference}
            </option>
          ))}
        </select>
        <button className="subtle" disabled={!save || saving} onClick={add}>
          {saving ? 'Saving…' : 'Add precomputed plot to chat'}
        </button>
      </div>
      <p aria-live="polite">
        {item.counts.higher} higher and {item.counts.lower} lower in {item.target} ·{' '}
        {example.features} genes · BH ≤ {example.thresholds.maxBH} · |log₂ FC| ≥{' '}
        {example.thresholds.minAbsLogFC}
      </p>
      <p>Save the interactive plot and run record in this chat. No new job or model call.</p>
      {!save && !saving && <p>Finish the active request or clear other context before saving.</p>}
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </section>
  )
}

type Runner = { scope: 'personal' | 'lab'; status: string }

const blocked: Record<string, string> = {
  disabled: 'Nextflow launches are disabled for this workspace or account.',
  paused: 'The administrator paused Nextflow launches.',
  offline: 'The Nextflow runner is offline. Ask the operator to start it.',
  busy: 'The Nextflow runner is busy. Check again when the current job finishes.',
  'checks only': 'The runner is configured for checks only.',
  exhausted: 'The runner has used all its attempts. Ask the operator to restart it.',
  limited: 'The account has reached the configured attempt limit.',
  changed: 'The runner configuration has changed. Ask the operator to verify it.',
  unknown: 'Solvio could not verify runner availability.',
}

type Controls = {
  preview?: () => void
  propose?: (fingerprint: string) => void
  proposalHint: string
  analyze?: (skill: TableSkill, file?: File) => void
  runner?: Runner
  refresh: () => void
}

function BrowserAnalysis({
  analyze,
  choose = false,
}: Pick<Controls, 'analyze'> & { choose?: boolean }) {
  const file = useRef<HTMLInputElement>(null)
  const [skill, setSkill] = useState<TableSkill>('differential_expression')
  return (
    <section className="nf-analysis" aria-label="Browser analysis">
      <strong>
        <ChartScatter size={18} />{' '}
        {choose ? 'Run in this browser' : 'Differential expression · Runs in this browser'}
      </strong>
      {choose && (
        <select
          aria-label="Analysis method"
          value={skill}
          onChange={(e) => setSkill(e.target.value as TableSkill)}
        >
          {Object.entries(skills)
            .filter(([key]) => key !== 'compare_studies')
            .map(([key, item]) => (
              <option key={key} value={key}>
                {item.title}
              </option>
            ))}
        </select>
      )}
      <p>{skills[skill].description}</p>
      <p>{skills[skill].output}</p>
      {!choose && <p>This uses Solvio’s built-in statistics. It runs independently of Nextflow.</p>}
      {analyze ? (
        <div>
          <input
            type="file"
            hidden
            ref={file}
            aria-label="Analysis table"
            accept={skill === 'association' ? '.csv,.tsv,.csv.gz,.tsv.gz' : tableTypes}
            onChange={(e) => {
              const source = e.target.files?.[0]
              e.target.value = ''
              if (source) analyze(skill, source)
            }}
          />
          <button className="primary" onClick={() => file.current?.click()}>
            {skill === 'association' ? 'Choose CSV or TSV' : 'Choose CSV, TSV or Excel'}
          </button>
          <button className="subtle" onClick={() => analyze(skill)}>
            Try synthetic data
          </button>
        </div>
      ) : (
        <p>Clear other attachments or finish the active request to analyze a table.</p>
      )}
    </section>
  )
}

function Nextflow({
  runner,
  refresh,
  preview,
  propose,
  proposalHint,
  row,
}: Controls & { row?: Pipeline }) {
  const idle = runner?.status === 'idle'
  const personal = idle && runner.scope === 'personal' && preview && !row
  const project = idle && runner.scope === 'lab' && row?.labReview?.approved && propose
  const hint = !runner
    ? ''
    : !idle
      ? (blocked[runner.status] ?? blocked.unknown)
      : runner.scope === 'personal'
        ? row
          ? 'This release requires a lab project and a separately enabled project runner.'
          : 'The developer test runs only in a personal chat outside a project.'
        : !row
          ? 'Runner online. Only a lab-approved synthetic comparison is supported.'
          : !row.labReview?.approved
            ? 'The lab owner must approve this exact synthetic configuration under Pipelines.'
            : proposalHint
  return (
    <section className="nf-example" aria-label="Nextflow availability">
      <strong>
        Nextflow ·{' '}
        {!runner
          ? 'Checking availability…'
          : personal || project
            ? 'Developer test available'
            : idle && !row && runner.scope === 'lab'
              ? 'Project runner online'
              : 'No new run available'}
      </strong>
      {personal ? (
        <>
          <p>Fixed synthetic input only. Review the plan before authorizing a separate launch.</p>
          <button className="subtle" onClick={preview}>
            Review developer test
          </button>
        </>
      ) : project ? (
        <>
          <p>
            Fixed synthetic inputs only. Confirm the proposal, check resources and authorize a
            launch separately.
          </p>
          <button className="subtle" onClick={() => propose(row.labReview!.fingerprint)}>
            Propose test run in chat
          </button>
        </>
      ) : (
        <p role="status">{hint}</p>
      )}
      {runner && (
        <button className="link" onClick={refresh}>
          Refresh availability
        </button>
      )}
    </section>
  )
}

function Catalog({
  catalog,
  initial,
  save,
  ...controls
}: Controls & { catalog: Inventory; initial: string; save?: SaveExample }) {
  const [query, setQuery] = useState(initial)
  const [input, setInput] = useState('')
  const [sort, setSort] = useState<'recent' | 'name'>('recent')
  const [limit, setLimit] = useState(pageSize)
  const [selection, setSelection] = useState<string[]>([])
  const chosen = selection.flatMap((id) => catalog.pipelines.filter((p) => releaseId(p) === id))
  const [compare, setComparing] = useState(false)
  const comparing = compare && chosen.length > 0
  const mapped = catalog.pipelines.filter((p) => p.inputs.length)
  const formats = [...new Set(mapped.flatMap((p) => p.inputs))].sort()
  const days = Math.max(0, Math.floor((Date.now() - Date.parse(catalog.recorded)) / 86400000))
  const rows = comparing ? chosen : searchInventory(catalog.pipelines, query, input, sort)
  const [showExample, setShowExample] = useState(initial === 'differentialabundance')
  const demo = catalog.pipelines.find((p) => p.name === 'differentialabundance' && p.example)
  if (showExample && demo?.example)
    return (
      <>
        <h3>nf-core/differentialabundance · {demo.version}</h3>
        <BrowserAnalysis analyze={controls.analyze} />
        <Nextflow {...controls} row={demo} />
        <Example example={demo.example} save={save} />
        <button
          className="link"
          onClick={() => {
            setShowExample(false)
            filter('')
          }}
        >
          Browse all pipelines
        </button>
      </>
    )
  function toggle(row: Pipeline) {
    if (chosen.includes(row)) {
      setSelection(chosen.filter((p) => p !== row).map(releaseId))
      if (chosen.length === 1) setComparing(false)
    } else if (chosen.length < 3) setSelection([...chosen, row].map(releaseId))
  }
  function filter(text: string, format = '') {
    setQuery(text)
    setInput(format)
    setLimit(pageSize)
    setComparing(false)
  }
  return (
    <>
      <div className="nf-meta">
        <span>{catalog.pipelines.length} pipelines</span>
        <details>
          <summary>
            {{ bundled: 'Bundled', file: 'Imported', download: 'Downloaded' }[catalog.source]} ·{' '}
            {date(catalog.recorded)} ·{' '}
            {days === 0 ? 'Today' : days === 1 ? '1 day ago' : days + ' days ago'}
          </summary>
          <p>
            Latest published numeric tag per active pipeline in this snapshot. An import date may be
            newer than the source data.
          </p>
          <p>
            Source SHA-256 <code>{catalog.sha256}</code>
          </p>
          <a target="_blank" rel="noreferrer" href="https://nf-co.re/pipelines">
            nf-core directory <ExternalLink size={13} />
          </a>
        </details>
      </div>
      <p className="nf-note">
        Reference catalog. Shortlist up to three releases to compare their metadata. Catalog
        releases cannot run on your files.
        {demo && (
          <>
            {' '}
            <button className="link" onClick={() => setShowExample(true)}>
              Differential expression options
            </button>
          </>
        )}
      </p>
      {!comparing && (
        <>
          <div className="nf-filters">
            <label>
              <Search size={17} />
              <input
                autoFocus
                type="search"
                value={query}
                aria-label="Search pipelines"
                placeholder="Search names, tasks or topics"
                onChange={(e) => filter(e.target.value, input)}
              />
            </label>
            <select
              value={input}
              aria-label="Input type"
              onChange={(e) => filter(query, e.target.value)}
            >
              <option value="">All inputs</option>
              {formats.map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
            <select
              value={sort}
              aria-label="Sort pipelines"
              onChange={(e) => {
                setSort(e.target.value === 'name' ? 'name' : 'recent')
                setLimit(pageSize)
              }}
            >
              <option value="recent">Latest release</option>
              <option value="name">Name A–Z</option>
            </select>
          </div>
          <p className="nf-help">
            Input types reviewed for {mapped.length} of {catalog.pipelines.length} releases.{' '}
            {input
              ? 'This filter hides unreviewed releases.'
              : 'Choose an input to see reviewed matches.'}
          </p>
          <div className="nf-topics">
            {['Differential expression', 'RNA-seq', 'Single cell', 'Imaging'].map((t) => (
              <button
                key={t}
                aria-pressed={query === t}
                onClick={() => filter(query === t ? '' : t, input)}
              >
                {t}
              </button>
            ))}
            {(query || input) && (
              <button className="link" onClick={() => filter('')}>
                Clear filters
              </button>
            )}
          </div>
        </>
      )}
      <div className="nf-controls">
        <strong role="status">
          {comparing ? 'Shortlist' : rows.length + ' ' + (rows.length === 1 ? 'match' : 'matches')}
        </strong>
        {chosen.length > 0 ? (
          <>
            <button className="link" onClick={() => setComparing(!comparing)}>
              {comparing ? 'All results' : `Shortlist (${chosen.length}/3)`}
            </button>
            <button
              className="subtle"
              onClick={() =>
                download(
                  'nf-core-shortlist.json',
                  JSON.stringify(shortlist(catalog, chosen), null, 2) + '\n',
                  'application/json',
                )
              }
            >
              <Download size={14} />
              Save JSON
            </button>
          </>
        ) : (
          <span>Shortlist up to three releases to compare</span>
        )}
      </div>
      {comparing && (
        <>
          <p className="nf-note">
            Save the shortlist before closing this catalog. This comparison cannot submit a job.
          </p>
          <div
            className="nf-comparison"
            role="region"
            aria-label="Compare pipeline releases"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">Pipeline</th>
                  {chosen.map((p) => (
                    <th key={p.name} scope="col">
                      {p.name}
                      <button
                        className="link"
                        aria-label={`Remove ${p.name}`}
                        onClick={() => toggle(p)}
                      >
                        <X size={15} />
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ['Task', (p: Pipeline) => p.summary || 'See release'],
                    [
                      'Release',
                      (p: Pipeline) => (
                        <>
                          <strong>{p.version}</strong>
                          <br />
                          {date(p.published)}
                        </>
                      ),
                    ],
                    ['Inputs', (p: Pipeline) => p.inputs.join(', ') || 'Unreviewed'],
                    ['Schema', (p: Pipeline) => (p.schemaAvailable ? 'Listed' : 'Unlisted')],
                    ['Workflow check', (p: Pipeline) => p.workflowCheck || 'Untested'],
                    ['Revision', (p: Pipeline) => <code>{p.revision}</code>],
                    ['Source', (p: Pipeline) => <ReleaseLink row={p} />],
                  ] as const
                ).map(([label, field]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    {chosen.map((p) => (
                      <td key={p.name}>{field(p)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {rows.length === 0 && (
        <p className="nf-empty">
          No matching releases. Try another topic or clear the input filter.
        </p>
      )}
      {!comparing &&
        rows.slice(0, limit).map((p) => {
          const selected = chosen.includes(p)
          return (
            <article className="nf-row" key={p.name}>
              <div className="nf-title">
                <h3>
                  <span>nf-core/</span>
                  {p.name}
                </h3>
                <code>{p.version}</code>
                <button
                  className="nf-pick"
                  aria-pressed={selected}
                  aria-label={`Shortlist ${p.name}`}
                  disabled={!selected && chosen.length >= 3}
                  onClick={() => toggle(p)}
                >
                  {selected ? <Check size={15} /> : null}
                  {selected ? 'Shortlisted' : 'Shortlist'}
                </button>
              </div>
              <div className="nf-access">
                <strong>
                  {p.workflowCheck
                    ? 'Synthetic test only'
                    : 'Reference only · Cannot run in Solvio'}
                </strong>
                <ReleaseLink row={p} />
              </div>
              {p.summary && <p>{p.summary}</p>}
              <div className="nf-info">
                <span>{date(p.published)}</span>
                <span>
                  {p.inputs.length ? 'Inputs · ' + p.inputs.join(', ') : 'Inputs unreviewed'}
                </span>
                {p.workflowCheck && <span>Adapted synthetic example</span>}
                {p.labReview && (
                  <span>
                    {p.labReview.approved ? 'Lab approved' : 'Awaiting lab review'} ·{' '}
                    {p.labReview.profile}
                  </span>
                )}
                <span>{p.schemaAvailable ? 'Schema listed' : 'No schema listed'}</span>
              </div>
              {p.topics.length > 0 && (
                <div className="nf-tags">
                  {p.topics.slice(0, 4).map((t) => (
                    <button key={t} onClick={() => filter(t)}>
                      {t}
                    </button>
                  ))}
                  {p.topics.length > 4 && <span>+{p.topics.length - 4}</span>}
                </div>
              )}
              <details>
                <summary>
                  Release details <ChevronDown size={14} />
                </summary>
                <p>
                  Revision <code>{p.revision}</code>
                </p>
                {p.labReview && (
                  <p>
                    Lab review covers the synthetic configuration only. Fingerprint{' '}
                    <code>{p.labReview.fingerprint}</code>
                  </p>
                )}
                {p.moduleCheck && <p>{p.moduleCheck}</p>}
                <p>{p.workflowCheck || 'Full pipeline untested. Execution disabled.'}</p>
                {p.topics.length > 4 && <p>Other topics · {p.topics.slice(4).join(', ')}</p>}
              </details>
              {p.workflowCheck && <Nextflow {...controls} row={p} />}
              {p.example && (
                <button className="link" onClick={() => setShowExample(true)}>
                  Analyze expression or view precomputed plot
                </button>
              )}
            </article>
          )
        })}
      {rows.length > limit && (
        <button className="subtle nf-more" onClick={() => setLimit(limit + pageSize)}>
          Show more · {rows.length - limit} remaining
        </button>
      )}
    </>
  )
}

export function NfCoreInventory({
  labRevision,
  initial,
  close,
  save,
  open,
  measurement,
  table,
  ...actions
}: Omit<Controls, 'runner' | 'refresh'> & {
  initial: string | null
  labRevision?: number
  close: () => void
  open: (query: string | null) => void
  measurement?: () => void
  table?: () => void
  save?: SaveExample
}) {
  const [catalog, setCatalog] = useState<Inventory>()
  const [error, setError] = useState('')
  const [runner, setRunner] = useState<Runner>()
  const [version, update] = useState(0)
  const controls = {
    ...actions,
    runner,
    refresh: () => {
      setRunner(undefined)
      update((v) => v + 1)
    },
  }
  useEffect(() => {
    const controller = new AbortController()
    request('pipeline-options', 'GET', undefined, controller.signal)
      .then((r) => r.json())
      .then((data) => {
        if (!controller.signal.aborted) setRunner(data)
      })
      .catch(() => {
        if (!controller.signal.aborted) setRunner({ scope: 'personal', status: 'unknown' })
      })
    return () => controller.abort()
  }, [version, labRevision])
  useEffect(() => {
    if (initial === null) return
    const controller = new AbortController()
    request('nfcore', 'GET', undefined, controller.signal)
      .then((r) => r.json())
      .then((data) => {
        if (!controller.signal.aborted) setCatalog(data)
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message)
      })
    return () => controller.abort()
  }, [labRevision, initial])
  return (
    <section
      className="nf-catalog"
      aria-label={initial === null ? 'Analysis options' : 'nf-core pipeline inventory'}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !e.defaultPrevented) {
          e.stopPropagation()
          close()
        }
      }}
    >
      <div className="nf-header">
        <GitBranch size={22} />
        <h2>{initial === null ? 'Pipelines and workflows' : 'nf-core reference catalog'}</h2>
        <button className="link" onClick={close}>
          <X size={16} />
          Close
        </button>
      </div>
      {initial === null ? (
        <>
          <section className="nf-example">
            <strong>Run a workflow on your data</strong>
            {measurement ? (
              <>
                <p>Use a project table for a cohort mean, paired change or repeated visits. Review inputs and authorize each run in chat.</p>
                <button className="primary" onClick={measurement}>Choose project data</button>
              </>
            ) : (
              <p>Table workflows require an editable project and an enabled measurement runner.
                Solvio cannot submit custom pipelines to Slurm or run arbitrary nf-core releases on your files.</p>
            )}
            {table && <button className="subtle" onClick={table}>Analyze a table in this browser</button>}
          </section>
          <Nextflow {...controls} />
          <div className="nf-example">
            <strong>nf-core · Reference catalog</strong>
            <p>
              Compare published releases and explore a precomputed example. Nextflow tests use fixed
              synthetic inputs.
            </p>
            <div>
              <button className="subtle" onClick={() => open('')}>
                Browse releases
              </button>
              <button className="link" onClick={() => open('differentialabundance')}>
                Differential abundance test and saved plot
              </button>
            </div>
          </div>
          <details>
            <summary>Choose a browser analysis instead</summary>
            <BrowserAnalysis choose analyze={actions.analyze} />
          </details>
        </>
      ) : (
        <>
          <button className="link" onClick={() => open(null)}>
            View analysis options
          </button>
          {catalog ? (
            <Catalog {...controls} initial={initial} catalog={catalog} save={save} />
          ) : error ? (
            <p role="alert" className="notice">
              {error}
            </p>
          ) : (
            <p role="status">Opening local catalog…</p>
          )}
        </>
      )}
    </section>
  )
}
