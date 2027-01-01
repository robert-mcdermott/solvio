import { useEffect, useState } from 'react'
import { ChevronDown, Copy, Download } from 'lucide-react'
import { api, download } from './api'
import { DatasetFacts } from './PublicDatasets'
import type { DatasetOrigin } from './geoStudies'
import { sources, type Origin, type OriginInput, type OriginProgram } from './savedResult'
import type { Version } from './libraryInput'

const when = (value: string) =>
  new Date(value).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })

// What made a file that was saved from a chat, or the public study that a table came from.
export function FileOrigin({ version, current, show, openChat, place, showStudy }: {
  version: Version
  // Whether this is the newest version.
  current: boolean
  // Open another file on this page.
  show: (file: string) => void
  openChat: (chat: string, turn: string) => void
  // Where a newer version of a public study can be added.
  place?: { project: string | null; folder: string }
  showStudy?: (accession: string) => void
}) {
  const [answer, setFound] = useState<Origin | DatasetOrigin>()
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let live = true
    setProblem('')
    api<Origin | DatasetOrigin>('files/versions/' + version.id + '/origin')
      .then((o) => live && setFound(o))
      .catch((e: Error) => {
        if (!live) return
        setFound(undefined)
        setProblem(e.message)
      })
    return () => {
      live = false
    }
  }, [version.id])
  const study = answer?.kind === 'dataset' ? answer : undefined
  const found = answer?.kind === 'dataset' ? undefined : answer
  const from = found && sources(found.programs)
  return (
    <section className="file-origin">
      <h3>{current ? 'Where it came from' : 'Where version ' + version.number + ' came from'}</h3>
      {!answer && <p role="status">{problem || 'Looking it up…'}</p>}
      {study && (
        <DatasetFacts from={study} at={current ? place : undefined} sha256={version.sha256} show={showStudy} />
      )}
      {found && (
        <>
          <dl>
            <div>
              <dt>{found.kind === 'report' ? 'Report on' : 'Question'}</dt>
              <dd>
                {found.goal ?? found.asked}{' '}
                {found.thread && (
                  <button type="button" className="link" onClick={() => openChat(found.thread!, found.turn)}>
                    Open the chat
                  </button>
                )}
              </dd>
            </div>
            {found.goal && (
              <div>
                <dt>Step</dt>
                <dd>
                  <Long text={found.asked} />
                </dd>
              </div>
            )}
            {!!from?.length && (
              <div>
                <dt>Made from</dt>
                <dd>
                  {from.map((i) => (
                    <Input key={(i.version ?? '') + i.name + i.sha256} input={i} show={show} />
                  ))}
                </dd>
              </div>
            )}
            {found.kind === 'report' && (
              <div>
                <dt>Written by</dt>
                <dd>
                  {found.model}
                  {found.planner && found.planner !== found.model && '. ' + found.planner + ' planned the steps'}
                </dd>
              </div>
            )}
          </dl>
          {found.programs.map((p, i) => (
            <Program key={p.turn} made={p} alone={found.kind === 'result' && i === 0} />
          ))}
        </>
      )}
    </section>
  )
}

// The model writes long questions for its steps.
function Long({ text }: { text: string }) {
  const [all, setAll] = useState(text.length < 180)
  if (all) return <>{text}</>
  return (
    <>
      {text.slice(0, 140).replace(/\s+\S*$/, '')}…{' '}
      <button type="button" className="link" onClick={() => setAll(true)}>
        Show all
      </button>
    </>
  )
}

function Input({ input, show }: { input: OriginInput; show: (file: string) => void }) {
  return (
    <span className="origin-input">
      {input.file ? (
        <button type="button" className="link" onClick={() => show(input.file!)}>
          {input.name}
        </button>
      ) : (
        input.name
      )}
      <small>
        {input.number
          ? 'Version ' +
            input.number +
            (input.newest && input.newest > input.number ? '. Version ' + input.newest + ' is newer' : '') +
            (input.file ? '' : '. No longer available to you')
          : 'Attached in the chat, not kept in Files'}
      </small>
    </span>
  )
}

function Program({ made, alone }: { made: OriginProgram; alone: boolean }) {
  const [copied, setCopied] = useState(false)
  const language = made.language === 'r' ? 'R' : 'Python'
  return (
    <div className="origin-program">
      {!alone && (
        <p>
          <Long text={made.asked} />
        </p>
      )}
      <small>
        {made.method
          ? `Saved method “${made.method.name}”, version ${made.method.version}${made.model && `. ${made.model} wrote its program`}`
          : `${language} program by ${made.model}`}
        {made.ran && ' · ' + when(made.ran)}
        {made.label && ' · ' + made.label}
      </small>
      {!!made.warnings.length && (
        <div className="notice">
          <strong>Check before using this result</strong>
          <ul>
            {made.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}
      <details className="trace">
        <summary>
          <ChevronDown size={15} /> Show the program
        </summary>
        <pre tabIndex={0} aria-label="Program">
          {made.program}
        </pre>
        <div className="file-go">
          <button
            type="button"
            className="link"
            onClick={() => {
              void navigator.clipboard.writeText(made.program).then(() => {
                setCopied(true)
                setTimeout(() => setCopied(false), 1800)
              })
            }}
          >
            <Copy size={14} /> {copied ? 'Copied' : 'Copy'}
          </button>
          <button
            type="button"
            className="link"
            onClick={() => download(made.language === 'r' ? 'analysis.R' : 'analysis.py', new Blob([made.program]))}
          >
            <Download size={14} /> Download
          </button>
        </div>
      </details>
    </div>
  )
}
