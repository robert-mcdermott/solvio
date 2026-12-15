import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  Check,
  ChevronDown,
  Download,
  ExternalLink,
  GitBranch,
  Search,
  X,
} from 'lucide-react'
import { request, download } from './api'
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
      <strong>Explore a completed run · Synthetic data</strong>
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
        <button className="primary" disabled={!save || saving} onClick={add}>
          {saving ? 'Saving…' : 'Add volcano plot to chat'}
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

type ProposalControl = {
  preview?: () => void
  propose?: (fingerprint: string) => void
  proposalHint: string
}
function Catalog({
  propose,
  preview,
  proposalHint,
  catalog,
  initial,
  save,
}: ProposalControl & {
  catalog: Inventory
  initial: string
  save?: SaveExample
}) {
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
        <Example example={demo.example} save={save} />
        <section className="nf-example" aria-label="Propose a project run">
          <strong>Start a new differential abundance run · Lab project</strong>
          {!demo.labReview ? (
            <p>
              Open a lab project to propose a run. The lab owner can approve the tested
              configuration under Pipelines.
            </p>
          ) : !demo.labReview.approved ? (
            <p>
              The lab owner must approve this configuration under Pipelines before you can propose a
              run.
            </p>
          ) : !propose ? (
            <p>{proposalHint}</p>
          ) : (
            <>
              <p>
                Review the plan, confirm it and check runner readiness. Launch requires an enabled
                local runner and a separate authorization.
              </p>
              <div>
                <button className="subtle" onClick={() => propose(demo.labReview!.fingerprint)}>
                  <GitBranch size={16} /> Propose run in chat
                </button>
              </div>
            </>
          )}
        </section>
        {preview && (
          <section className="nf-example" aria-label="Personal Nextflow demo">
            <strong>Try a small Nextflow workflow</strong>
            <p>
              Use 16 synthetic fatigue scores to calculate a mean and plot a histogram. A fresh run
              requires the personal runner. You can review the plan first.
            </p>
            <div>
              <button className="subtle" onClick={preview}>
                Review sample workflow
              </button>
            </div>
          </section>
        )}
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
        Browse locally. Only a lab-approved synthetic example can be proposed for a new run.
        {demo && (
          <>
            {' '}
            <button className="link" onClick={() => setShowExample(true)}>
              Try sample data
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
          <span>Select up to three releases to compare</span>
        )}
      </div>
      {comparing && (
        <>
          <p className="nf-note">
            Save the shortlist before leaving. These selections stay in this tab.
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
                  {selected ? 'Selected' : 'Select'}
                </button>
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
                <ReleaseLink row={p} />
              </details>
              {p.labReview?.approved && (
                <section className="nf-example" aria-label="Propose a project run">
                  <strong>Plan a new run · Synthetic data</strong>
                  <p>
                    Review both comparisons, resource estimates and expected outputs in chat. No job
                    will start.
                  </p>
                  {propose ? (
                    <div>
                      <button className="subtle" onClick={() => propose(p.labReview!.fingerprint)}>
                        <GitBranch size={16} /> Propose run in chat
                      </button>
                    </div>
                  ) : (
                    <p>{proposalHint}</p>
                  )}
                </section>
              )}
              {p.example && <Example example={p.example} save={save} />}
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
  propose,
  preview,
  proposalHint,
  labRevision,
  initial,
  close,
  save,
}: ProposalControl & {
  initial: string
  labRevision?: number
  close: () => void
  save?: SaveExample
}) {
  const [catalog, setCatalog] = useState<Inventory>()
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    request('nfcore', 'GET', undefined, controller.signal)
      .then((r) => r.json())
      .then((data) => {
        if (!controller.signal.aborted) setCatalog(data)
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setCatalog(undefined)
          setError(e.message)
        }
      })
    return () => controller.abort()
  }, [labRevision])
  return (
    <section
      className="nf-catalog"
      aria-label="nf-core pipeline inventory"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !e.defaultPrevented) {
          e.stopPropagation()
          close()
        }
      }}
    >
      <div className="nf-header">
        <GitBranch size={22} />
        <h2>nf-core pipelines</h2>
        <button className="link" onClick={close}>
          <ArrowLeft size={16} />
          Back to chat
        </button>
      </div>
      {catalog ? (
        <Catalog
          preview={preview}
          propose={propose}
          proposalHint={proposalHint}
          initial={initial}
          catalog={catalog}
          save={save}
        />
      ) : error ? (
        <p role="alert" className="notice">
          {error}
        </p>
      ) : (
        <p role="status">Opening local catalog…</p>
      )}
      {catalog && (
        <button className="link nf-close" onClick={close}>
          <X size={16} />
          Close catalog
        </button>
      )}
    </section>
  )
}
