import { ScreeningFlow } from './ScreeningFlow'
import { PopulationExplorer } from './PopulationExplorer'
import { studyPopulation } from './population'
import populationStyles from './population.css?inline'
import { assessmentLines } from './cohortReviews.ts'
import { screeningScope, screeningHistory, type ScreeningOrigin } from './screeningDecisions'
import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { download, request, type Claim, type Source, type Turn } from './api'
import { reviewQuestions, verdictLabels } from './citations'
import { alertText } from './publications'
import { methodQuestions, passage, reviewFields, studyPairs, type ReviewTable } from './reviewTable'
import { Modal } from './Dialogs'
import './synthesis.css'
import styles from './synthesis.css?inline'

type Model = Pick<Turn, 'model' | 'provider' | 'reasoning' | 'route'>
type Snapshot = Model &
  Pick<Turn, 'question' | 'answer' | 'searches' | 'sources'> & {
    version: number
    digest: string
    screened: boolean
    fundedProjects?: {
      coreProject: string
      applicationId: number
      time: string
      checked: number
      reported: number
      linked: number
      citations: number[]
    }[]
    screeningReview?: ScreeningOrigin
    table: ReviewTable
    citationCount: number
    assessments: {
      id: string
      created: string
      model: Partial<Model>
      claims: Claim[]
      notice: string
    }[]
  }

function modelLabel(model: Partial<Model>) {
  return model.model
    ? [model.provider, model.model, model.route, 'Reasoning ' + model.reasoning].join(' · ')
    : 'Reviewer settings unavailable'
}

function recordLabel(s: Source) {
  const pmid = /^PMID ([1-9][0-9]{0,10})$/.exec(s.key)?.[1]
  return pmid ? (
    <a href={'https://pubmed.ncbi.nlm.nih.gov/' + pmid + '/'} rel="noreferrer" target="_blank">
      {s.key}
    </a>
  ) : (
    s.key
  )
}

function Report({ data, note }: { data: Snapshot; note: string }) {
  const { table, sources, assessments } = data
  const primary = assessments[0]
  const pairs = studyPairs(table)
  const overlapCount = pairs.filter(({ pair }) => pair.signal === 'overlap').length
  const opposite = pairs.filter((p) => p.pair.signal === 'opposite')
  const methods = methodQuestions(table)
  const included = new Set(table.rows.map((row) => row.source))
  const findings = table.rows.filter((row) => passage(row, 'outcomes'))
  const link = (n: number) =>
    included.has(n) ? (
      <a href={'#paper-' + n}>[{n}]</a>
    ) : (
      <span className="sr-alert">[{n}] outside sample</span>
    )
  const flags = assessments.flatMap((a) => a.claims.filter((c) => c.verdict !== 'support'))
  const citationText = data.answer.replace(/\[(\d{1,8})\](?!\()/g, '[$1](#paper-$1)')
  return (
    <article className="sr-paper">
      <div className="sr-kicker">
        <span>Solvio &nbsp; / &nbsp; Research synthesis</span>
        <span>{primary.created.slice(0, 10)} UTC</span>
      </div>
      <h1>{data.question}</h1>
      <div className="sr-meta">
        {table.template === 'outcomes' ? 'Outcomes & follow-up' : 'General study review'} ·{' '}
        {data.screeningReview
          ? data.screeningReview.rounds
            ? 'Combined project screenings'
            : 'Independent project screening'
          : data.searches.some((s) => s.review)
            ? 'Cross-batch synthesis'
            : data.screened
              ? 'Researcher screening'
              : 'Automatic sample'}{' '}
        · PubMed abstracts
      </div>
      <div className="sr-totals">
        <div>
          <strong>{sources.length}</strong>
          {data.screeningReview || data.searches.some((s) => s.review)
            ? 'Saved records'
            : 'Records retrieved'}
        </div>
        <div>
          <strong>{table.rows.length}</strong>Abstracts sampled
        </div>
        <div>
          <strong>{findings.length}</strong>Results selected
        </div>
        <div>
          <strong>{table.comparison ? opposite.length : '—'}</strong>Opposing pairs
        </div>
      </div>
      <h2>
        Findings <small>Model synthesis</small>
      </h2>
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        allowedElements={[
          'strong',
          'em',
          'p',
          'br',
          'ul',
          'ol',
          'li',
          'code',
          'a',
          'table',
          'thead',
          'tbody',
          'th',
          'tr',
          'td',
        ]}
        unwrapDisallowed
        components={{
          a: ({ href, children }) => {
            const id = href?.match(/^#paper-(\d+)$/)
            return id && children === id[1] ? link(Number(id[1])) : <>{children}</>
          },
        }}
      >
        {citationText}
      </Markdown>
      <div className="sr-limit">
        <b>Scope and limitations</b>
        <p>
          This review covers a sample of abstracts. Check the full reports, uncertainty and
          participant overlap before drawing conclusions. Missing selections describe this review
          only.
        </p>
        {primary.notice && <p>{primary.notice}</p>}
        {!primary.claims.length ? (
          <p>No original citation assessments are available. Verify each claim manually.</p>
        ) : (
          <p>
            The initial review lists {primary.claims.length} of {data.citationCount} cited claim and
            source pairs. Check unresolved and uncited statements manually.
          </p>
        )}
        {flags.length > 0 && (
          <p>
            <a href="#assessments">
              {flags.length} {flags.length === 1 ? 'assessment needs' : 'assessments need'}{' '}
              attention across all checks.
            </a>
          </p>
        )}
        {data.searches.some((s) => s.error) && (
          <p className="sr-alert">A search reported an error. See search coverage below.</p>
        )}
      </div>
      {note.trim() && (
        <section className="sr-note">
          <h2>Researcher assessment</h2>
          <p>{note.trim()}</p>
        </section>
      )}
      {!!data.screeningReview?.cohortReviews?.length && (
        <section>
          <h2>Participant overlap assessments</h2>
          <p>
            Project reviewer judgments at the start of this run. Passage numbers refer to the saved
            excerpts. These judgments do not establish independence.
          </p>
          {assessmentLines(data.screeningReview.cohortReviews).map((line) => (
            <p key={line}>{line}</p>
          ))}
          {Object.entries(data.screeningReview.cohortEvidence ?? {}).map(([key, text]) => (
            <p key={key}>
              <strong>{key}</strong> · {text}
            </p>
          ))}
        </section>
      )}
      <PopulationExplorer
        data={studyPopulation(table, sources, data.screeningReview?.cohortReviews)}
      />
      {pairs.length > 0 && (
        <>
          <h2>
            Cross-study comparisons{' '}
            <small>
              {pairs.length} {pairs.length === 1 ? 'pair' : 'pairs'}
            </small>
          </h2>
          <p>
            {overlapCount > 0 && (
              <strong>
                Possible overlap in {overlapCount} of {pairs.length} pairs. Check participant groups
                before combining findings.{' '}
              </strong>
            )}
            Opposite directions can reflect differences in study design. The comparison rules flag
            questions for a researcher to resolve.
          </p>
          {pairs.map(({ pair, rows, label }, i) => (
            <section className="sr-pair" key={i}>
              <h3 className={pair.signal === 'opposite' ? 'sr-alert' : ''}>
                {label} · {link(pair.left)} and {link(pair.right)}
              </h3>
              <div className="sr-quotes">
                {rows.map((r) => (
                  <div key={r.source}>
                    {link(r.source)}{' '}
                    {passage(r, 'outcomes')
                      ? '§' + r.fields.outcomes + ' ' + passage(r, 'outcomes')
                      : 'No result selected'}
                  </div>
                ))}
              </div>
              <p>{pair.reason}</p>
            </section>
          ))}
        </>
      )}
      <h2>Open questions</h2>
      <ul>
        {methods.map(({ row, check }, i) => (
          <li key={i}>
            {link(row.source)} {check.question}
          </li>
        ))}
        {table.rows
          .filter((r) => !passage(r, 'outcomes'))
          .map((r) => (
            <li key={'missing-' + r.source}>
              {link(r.source)} Is an observed result available in the full report?
            </li>
          ))}
        {opposite.length > 0 && (
          <li>
            Do the comparisons use the same baseline, scoring direction and analysis population?
          </li>
        )}
        <li>Which additional reports or unpublished results could change the synthesis?</li>
      </ul>
      <h2 id="assessments">Citation assessments</h2>
      <p>
        All assessments are provisional. Check each quotation in context. A recheck preserves the
        original review.
      </p>
      {assessments.map((a, i) => (
        <section key={a.id}>
          <h3>
            {i ? 'Recheck ' + i : 'Original review'} · {a.created.slice(0, 10)} UTC
          </h3>
          <div className="sr-meta">
            {modelLabel(a.model)} · {a.id}
          </div>
          {i > 0 && a.notice && <p>{a.notice}</p>}
          {!a.claims.length && <p>No assessed citations.</p>}
          {a.claims.map((c, j) => (
            <div className="sr-claim" key={j}>
              <b className={c.verdict === 'support' ? '' : 'sr-alert'}>
                {verdictLabels[c.verdict]}
              </b>{' '}
              {link(c.source)} {c.claim}
              {c.quote && <blockquote>{c.quote}</blockquote>}
              {c.candidateQuote && <blockquote>Passage to check · {c.candidateQuote}</blockquote>}
              {c.siteContext && <blockquote>Adjacent context · {c.siteContext}</blockquote>}
              {reviewQuestions(c).map((q, k) => (
                <p key={k}>{q}</p>
              ))}
            </div>
          ))}
        </section>
      ))}
      <h2>Evidence by study</h2>
      <p>
        Numbers in brackets identify original records. § marks the selected passage within each
        abstract. Later project edits are separate.
      </p>
      {table.rows.map((row) => {
        const source = sources[row.source - 1]
        return (
          <section key={row.source} id={'paper-' + row.source} className="sr-record">
            <h3>
              [{row.source}] {source.title}
            </h3>
            <div className="sr-meta">
              {recordLabel(source)} ·{' '}
              {[source.authors, source.detail, source.doi].filter(Boolean).join(' · ')}
            </div>
            <table>
              <tbody>
                {reviewFields(table.template).map(([key, label]) => (
                  <tr key={key}>
                    <th scope="row">{label}</th>
                    <td>
                      {passage(row, key) ? (
                        <>
                          §{row.fields[key]} {passage(row, key)}
                        </>
                      ) : (
                        <em>No passage selected</em>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )
      })}
      {data.fundedProjects && (
        <section>
          <h2>Evidence by core project</h2>
          <p>
            NIH RePORTER links apply across award years. Shared publications keep the same citation
            number and cannot independently establish sponsorship.
          </p>
          {data.fundedProjects.map((p) => (
            <section className="sr-search" key={p.coreProject}>
              <h3>
                {p.coreProject} · Application {p.applicationId}
              </h3>
              <p>
                {p.time} · {p.checked} of {p.reported} project links checked · {p.linked} distinct
                IDs
              </p>
              <p>
                Contributing citations · {p.citations.map((n) => '[' + n + ']').join(' ') || 'None'}
              </p>
            </section>
          ))}
        </section>
      )}
      <h2>{data.screeningReview ? 'Screening and selection' : 'Search coverage and selection'}</h2>
      {data.screeningReview && (
        <div className="sr-meta">
          <ScreeningFlow
            input={data.screeningReview}
            selected={data.screeningReview.pmids.length}
            table={data.table}
            report
          />
          {screeningHistory(data.screeningReview).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      )}
      <p>
        {data.screeningReview
          ? screeningScope(data.screeningReview, data.table)
          : data.searches.some((s) => s.review)
            ? 'The researcher combined saved passages from prior reviews. The queries and dates below refer to the original lookups. Bracketed citations are numbered for this comparison. Publication status has not been refreshed.'
            : data.screened
              ? 'The researcher selected the included abstracts during screening. Free-text screening notes are omitted.'
              : 'Solvio sampled up to five eligible abstracts across search topics.'}
      </p>
      {data.searches.map((search, i) => (
        <section key={i} className="sr-search">
          <h3>
            {search.focus || search.kind} · {search.service || search.kind}
          </h3>
          <p>{search.query}</p>
          {search.review && <div className="sr-meta">Original review · {search.review}</div>}
          <div className="sr-meta">
            {search.time} ·{' '}
            {search.error ||
              (search.count ?? 'Unknown') + ' matches · ' + search.kept + ' retained'}{' '}
            {search.citations?.map((n) => '[' + n + ']').join(' ')}
          </div>
        </section>
      ))}
      {!data.screeningReview && <h3>Outside the sample · {table.skipped.length}</h3>}
      {table.skipped.map((item) => {
        const source = sources[item.source - 1]
        return (
          <p key={item.source}>
            [{item.source}] {source.title} · {recordLabel(source)} · <b>{item.reason}</b>{' '}
            {alertText(source)}
          </p>
        )
      })}
      <footer>
        <b>Solvio · Synthesis report v{data.version}</b>
        <div>
          Study review v{table.version}
          {table.comparison && ' · Comparison v' + table.comparison.version} · {modelLabel(data)}
        </div>
        <div>Original run · {primary.id}</div>
        <div>Evidence snapshot · SHA-256 · {data.digest}</div>
        <div>
          The snapshot excludes the optional researcher assessment. Report for research review.
        </div>
      </footer>
    </article>
  )
}

export default function SynthesisReport({ run, close }: { run: string; close: () => void }) {
  const [data, setData] = useState<Snapshot>()
  const [note, edit] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, report] = useState('')
  const pending = useRef<AbortController | null>(null)
  const path = 'runs/' + run + '/synthesis'
  useEffect(() => {
    const controller = new AbortController()
    request(path, 'GET', undefined, controller.signal)
      .then((response) => response.json())
      .then((result) => {
        if (!controller.signal.aborted) setData(result)
      })
      .catch((e) => {
        if (!controller.signal.aborted) report(e.message)
      })
    return () => {
      controller.abort()
      pending.current?.abort()
    }
  }, [path])

  async function save() {
    if (!data || pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    report('')
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      const current: Snapshot = await (
        await request(path, 'GET', undefined, controller.signal)
      ).json()
      if (controller.signal.aborted) return
      if (current.digest !== data.digest) {
        setData(current)
        report('The review changed. Inspect the updated preview before downloading again.')
        return
      }
      const body = renderToStaticMarkup(<Report data={current} note={note} />)
      const html =
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>Solvio · Research synthesis</title><style>body{margin:0;background:#f3f6f6}' +
        styles +
        populationStyles +
        '</style></head><body>' +
        body +
        '</body></html>'
      download('solvio-synthesis-' + run.slice(0, 8) + '.html', html, 'text/html')
    } catch {
      if (!controller.signal.aborted)
        report('Could not verify or export this review. Reopen the chat and try again.')
    } finally {
      pending.current = null
      setBusy(false)
    }
  }
  return (
    <Modal title="Research synthesis" close={close}>
      <div className="synthesis-tools">
        <div>
          Includes your question, saved answer, evidence history and reviews. Check before sharing.
          Open the HTML file to print or save as PDF.
        </div>
        <button className="primary" onClick={save} disabled={!data || busy}>
          <Download size={16} />
          {busy ? 'Checking…' : 'Download HTML'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Checking saved passages…</p>}
      {data && (
        <>
          <details className="synthesis-notes">
            <summary>Add researcher assessment</summary>
            <label>
              Decisions, rationale or unresolved questions. Included only in this download and
              cleared when you close the preview.
              <textarea
                maxLength={3000}
                value={note}
                disabled={busy}
                onChange={(e) => edit(e.target.value)}
              />
            </label>
          </details>
          <div
            className="synthesis-preview"
            onClick={(e) => {
              const href = (e.target as HTMLElement).closest('a')?.getAttribute('href')
              if (href?.startsWith('#')) {
                e.preventDefault()
                document.getElementById(href.slice(1))?.scrollIntoView({ block: 'start' })
              }
            }}
          >
            <Report data={data} note={note} />
          </div>
        </>
      )}
    </Modal>
  )
}
