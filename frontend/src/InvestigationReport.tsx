import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import Markdown from 'react-markdown'
import { download, request } from './api'
import { Modal } from './Dialogs'
import './synthesis.css'
import styles from './synthesis.css?inline'

type Report = {
  markdown: string
  counts: { rounds: number; records: number; repeats: number; review: number }
  replay: { sha256: string; snapshot: unknown }
}

function Paper({ report }: { report: Report }) {
  const { counts } = report
  return (
    <article className="sr-paper investigation-paper">
      <div className="sr-kicker">
        <span>Solvio / Research investigation</span>
        <span>For scientific review</span>
      </div>
      <Markdown
        skipHtml
        allowedElements={['h1', 'h2', 'h3', 'p', 'strong', 'a', 'blockquote', 'hr']}
        unwrapDisallowed
        components={{
          h1: ({ children }) => (
            <>
              <h1>{children}</h1>
              <div className="sr-totals">
                <div>
                  <strong>{counts.rounds}</strong>Rounds
                </div>
                <div>
                  <strong>{counts.records}</strong>Distinct records
                </div>
                <div>
                  <strong>{counts.repeats}</strong>Repeat appearances
                </div>
                <div>
                  <strong>{counts.review}</strong>Statements to check
                </div>
              </div>
            </>
          ),
          h3: ({ children }) => {
            const id =
              typeof children === 'string' && /^[EPM]\d+$/.test(children)
                ? children.toLowerCase()
                : undefined
            return <h3 id={id}>{children}</h3>
          },
          a: ({ href, children }) => {
            if (/^#[epm]\d+$/.test(href || '')) return <a href={href}>{children}</a>
            if (href?.startsWith('https://'))
              return (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              )
            return <>{children}</>
          },
        }}
      >
        {report.markdown}
      </Markdown>
    </article>
  )
}

export default function InvestigationReport({ run, close }: { run: string; close: () => void }) {
  const [data, setData] = useState<Report>()
  const [message, warn] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  const path = 'runs/' + run + '/report'
  useEffect(() => {
    const controller = new AbortController()
    request(path, 'GET', undefined, controller.signal)
      .then((response) => response.json())
      .then((result) => {
        if (!controller.signal.aborted) setData(result)
      })
      .catch((error) => {
        if (!controller.signal.aborted) warn(error.message)
      })
    return () => {
      controller.abort()
      pending.current?.abort()
    }
  }, [path])

  async function save(format: 'html' | 'md' | 'json') {
    if (!data || pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    warn('')
    try {
      const render =
        format === 'html' ? (await import('react-dom/server')).renderToStaticMarkup : null
      const current: Report = await (
        await request(path, 'GET', undefined, controller.signal)
      ).json()
      if (controller.signal.aborted) return
      if (current.replay.sha256 !== data.replay.sha256) {
        setData(current)
        warn('The evidence or reviews changed. Check the updated report before downloading.')
        return
      }
      const name = 'solvio-investigation-' + run.slice(0, 8) + '.' + format
      if (render) {
        const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Solvio · Investigation report</title><style>body{margin:0;background:#f3f6f6}${styles}</style></head><body>${render(<Paper report={current} />)}</body></html>`
        download(name, html, 'text/html')
      } else if (format === 'json') {
        download(name, JSON.stringify(current.replay, null, 2), 'application/json')
      } else {
        download(name, current.markdown, 'text/markdown')
      }
    } catch {
      if (!controller.signal.aborted)
        warn('Could not verify this report. Reopen the chat and try again.')
    } finally {
      pending.current = null
      setBusy(false)
    }
  }

  return (
    <Modal title="Investigation report" close={close}>
      <div className="synthesis-tools investigation-tools">
        <div>
          Includes this round and its predecessors. The replay file also contains saved answers and
          source excerpts. Review before sharing.
        </div>
        <div>
          <button className="primary" onClick={() => save('html')} disabled={busy || !data}>
            <Download size={16} />
            HTML
          </button>
          <button className="subtle" onClick={() => save('md')} disabled={busy || !data}>
            Markdown
          </button>
          <button className="subtle" onClick={() => save('json')} disabled={busy || !data}>
            Replay JSON
          </button>
        </div>
      </div>
      {message && <p role="alert">{message}</p>}
      {!data && !message && <p role="status">Checking saved citations and linked rounds…</p>}
      {data && (
        <div
          className="synthesis-preview"
          onClick={(e) => {
            const href = (e.target as HTMLElement).closest('a')?.getAttribute('href')
            if (href && /^#[epm]\d+$/.test(href)) {
              e.preventDefault()
              e.currentTarget.querySelector(href)?.scrollIntoView({ block: 'start' })
            }
          }}
        >
          <Paper report={data} />
        </div>
      )}
    </Modal>
  )
}
