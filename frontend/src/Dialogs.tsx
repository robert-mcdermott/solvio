import { studies } from './measurementExamples'
import { PublicationAlerts } from './PublicationAlerts'
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowUpRight,
  Building2,
  Download,
  ExternalLink,
  LogOut,
  Search,
  Server,
  Trash2,
  X,
} from 'lucide-react'
import { api, download } from './api'
import type { Workspace, Source } from './api'
import { references } from './references'
import { prompts, pipelinePrompts, searchOptions } from './prompts'

export type Panel =
  | 'skills'
  | 'methods'
  | 'workers'
  | 'context'
  | 'compact'
  | 'runs'
  | 'notifications'
  | 'labs'
  | 'createProject'
  | 'appearance'
  | 'account'
  | 'sources'
  | 'model'
  | 'privacy'
  | 'help'
  | 'prompts'
  | 'library'
  | 'search'
  | 'edit'
  | 'delete'

export function Modal({
  title,
  children,
  close,
}: {
  title: string
  children: ReactNode
  close: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const outside = useRef(false)
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    el.querySelector<HTMLElement>('input, textarea[data-first]')?.focus()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={(event) => {
        event.preventDefault()
        close()
      }}
      onPointerDown={(e) => {
        outside.current = e.target === dialog.current
      }}
      // Selecting text can end beside the dialog. That doesn't close it.
      onClick={(e) => {
        if (e.target === dialog.current && outside.current) close()
      }}
      aria-label={title}
    >
      <div className="dialog-body">
        <header className="row">
          <h2>{title}</h2>
          <button title="Close" className="icon" onClick={close}>
            <X />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

export function Account({ ws, failed, workers }: {
  ws: Workspace
  failed: boolean
  workers: () => void
}) {
  const [signup, setSignup] = useState(ws.signups && ws.guest && !failed)
  const [error, setError] = useState(
    failed
      ? 'Organization sign-in didn’t finish. Try again or ask your Solvio administrator to check your account link.'
      : '',
  )
  const [working, setWorking] = useState(false)
  const provider = ws.signInProviders.find((item) => item.id === ws.signInProvider)
  async function signInWith(id: string) {
    setWorking(true)
    setError('')
    try {
      const { url } = await api<{ url: string }>(
        'auth/' + encodeURIComponent(id) + '/start',
        'POST',
      )
      window.location.assign(url)
    } catch (err) {
      setError((err as Error).message)
      setWorking(false)
    }
  }
  async function submit(action: string, data?: unknown) {
    setWorking(true)
    try {
      await api('account/' + action, 'POST', data)
      window.location.replace('/')
    } catch (err) {
      setError((err as Error).message)
      setWorking(false)
    }
  }
  if (ws.name)
    return (
      <>
        <p>
          Signed in as <b>{ws.name}</b>. Your chats and saved sources are private to this account.
        </p>
        {provider && (
          <p>
            You signed in with {provider.label}. Signing out of Solvio leaves that session open.
          </p>
        )}
        {ws.staff && (
          <p>
            <a href="/admin/" target="_blank" rel="noreferrer">
              Administration <ExternalLink size={15} />
            </a>
          </p>
        )}
        {ws.canManageWorkers && (
          <p>
            <button className="link" onClick={workers}>
              Workers <Server size={15} />
            </button>
          </p>
        )}
        {ws.canManageRunners && (
          <p>
            <a href="/admin/solvio/runnerevent/" target="_blank" rel="noreferrer">
              Runner dashboard <ExternalLink size={15} />
            </a>
          </p>
        )}
        {ws.canBrand && (
          <p>
            <a href="/admin/solvio/branding/1/change/" target="_blank" rel="noreferrer">
              Organization branding <ExternalLink size={15} />
            </a>
          </p>
        )}
        <button className="primary" disabled={working} onClick={() => submit('logout')}>
          <LogOut />
          Sign out
        </button>
        {error && <p role="alert">{error}</p>}
      </>
    )
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        submit(signup ? 'register' : 'login', Object.fromEntries(new FormData(e.currentTarget)))
      }}
    >
      {ws.branding?.name && <strong>{ws.branding.name}</strong>}
      {ws.guest && (
        <div className="notice">
          {signup
            ? 'Creating an account keeps your guest projects, chats and sources.'
            : 'Signing in to another account deletes this guest workspace.' +
              (ws.signups ? ' Register to keep your work.' : '')}
        </div>
      )}
      {ws.signInProviders.length > 0 && !signup && (
        <>
          {ws.signInProviders.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              className="provider-login"
              onClick={() => signInWith(id)}
              disabled={working}
            >
              <Building2 size={18} aria-hidden="true" /> Sign in with {label}
            </button>
          ))}
          <span className="login-divider">or use a local account</span>
        </>
      )}
      <label>
        Username
        <input name="username" required maxLength={40} autoComplete="username" />
      </label>
      <label>
        Password
        <input
          type="password"
          name="password"
          required
          minLength={signup ? 12 : 1}
          maxLength={256}
          autoComplete={signup ? 'new-password' : 'current-password'}
        />
      </label>
      {signup && <small>Use at least 12 characters. Do not reuse a lab password.</small>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <button className="primary" disabled={working}>
        {signup ? 'Create account' : 'Sign in'}
      </button>
      {ws.signups && (
        <button
          type="button"
          className="link"
          onClick={() => {
            setError('')
            setSignup(!signup)
          }}
        >
          {signup ? 'Sign in to an existing account' : 'Create a new account'}
        </button>
      )}
    </form>
  )
}

export function Catalog({
  pipeline,
  visits,
  ws,
  panel,
  pick,
  open,
  toggle,
}: {
  ws: Workspace
  panel: Panel
  pipeline?: keyof typeof pipelinePrompts
  visits?: boolean
  pick: (p: (typeof prompts)[number]) => void
  open: (id: string) => void
  toggle: (s: Source) => void
}) {
  const [q, setQ] = useState('')
  const has = (s: string) => s.toLowerCase().includes(q.toLowerCase())
  const matches = ws.threads.filter((t) => has(t.title))
  const saved = ws.bookmarks.filter((s) => has([s.key, s.authors, s.title].join(' ')))
  if (panel === 'prompts') {
    const { suggestions } = searchOptions(ws.tools)
    if (pipeline) suggestions.unshift(pipelinePrompts[pipeline])
    if (visits) {
      suggestions.unshift(
        ...studies.map((study) => ({
          ...pipelinePrompts.project,
          label: 'Project visits · ' + study.label,
          question: study.question,
        })),
      )
    }
    return (
      <div className="catalog">
        {suggestions.map((p) => (
          <button key={p.question} onClick={() => pick(p)}>
            <p.icon className={p.topic} />
            <span>
              <small>{p.label}</small>
              {p.question}
            </span>
            <ArrowUpRight />
          </button>
        ))}
      </div>
    )
  }
  return (
    <div className="stack">
      <label className="search">
        <Search size={17} />
        <input
          type="search"
          placeholder={panel === 'search' ? 'Search chat titles' : 'Search saved records'}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </label>
      {panel === 'search' ? (
        <div className="catalog">
          {matches.map((t) => (
            <button key={t.id} onClick={() => open(t.id)}>
              {t.title}
            </button>
          ))}
          {!matches.length && <p>{q ? 'No matching chats.' : 'Your chat history is empty.'}</p>}
        </div>
      ) : (
        <>
          {!!saved.length && (
            <div className="export-options">
              <button
                className="subtle"
                onClick={() =>
                  download(
                    'solvio-sources.txt',
                    saved
                      .map((s) =>
                        [
                          s.title,
                          s.kind === 'Web search'
                            ? 'Unverified web snippet · ' + s.service
                            : s.kind,
                          s.authors,
                          s.detail,
                          s.key,
                          s.url,
                        ].join('\n'),
                      )
                      .join('\n\n'),
                  )
                }
              >
                <Download />
                Text
              </button>
              <button className="subtle" onClick={() => references(saved, 'ris')}>
                RIS
              </button>
              <button className="subtle" onClick={() => references(saved, 'bib')}>
                BibTeX
              </button>
            </div>
          )}
          {saved.map((s) => (
            <section className="saved" key={s.key}>
              <div className="row">
                <small>
                  {s.kind === 'Web search' ? 'Unverified web snippet' : s.key} · {s.detail}
                </small>
                <button
                  className="icon"
                  title="Remove from saved sources"
                  onClick={() => toggle(s)}
                >
                  <Trash2 />
                </button>
              </div>
              <PublicationAlerts source={s} />
              <details>
                <summary>{s.title}</summary>
                <p>{s.excerpt}</p>
              </details>
              {s.url && (
                <a target="_blank" href={s.url} rel="noreferrer">
                  {s.kind === 'Web search'
                    ? 'Open original page'
                    : s.kind === 'Zotero'
                      ? 'Open DOI'
                      : 'Open in ' + s.kind}{' '}
                  <ExternalLink size={14} />
                </a>
              )}
            </section>
          ))}
          {!saved.length && (
            <p>
              {q
                ? 'No matching sources.'
                : 'Open a citation in a chat and select its bookmark to save it here.'}
            </p>
          )}
        </>
      )}
    </div>
  )
}

export function Info({ ws, panel }: { ws: Workspace; panel: Panel }) {
  const { pubmed, trials, fullText } = searchOptions(ws.tools)
  const automatic = pubmed
    ? 'Auto can search PubMed via ' +
      pubmed +
      (trials ? ' and adds ClinicalTrials.gov when relevant.' : '.')
    : ws.tools.length
      ? 'Choose sources manually for research. Automatic PubMed search is disabled.'
      : 'Public search is disabled.'
  if (panel === 'help')
    return (
      <>
        <h3>Research projects</h3>
        <p>
          Use New project to group related chats, import public papers from a Zotero CSL JSON export
          and keep research notes. Choose project context before each question that needs it.
        </p>
        <h3>Start with a research question</h3>
        <p>
          Include the population, comparison and outcome when relevant. Select a prompt to edit it
          before sending. Use Shift + Enter for a new line.
        </p>
        <p>
          Ask for a plot or describe a comparison in your own words. Tools lets you pick a
          method or plan a task. Type /context to see how much history fits with your question.
          Type @ to choose a file, open Data Chat or add context from the current project. Use the
          arrow keys and Enter to select an action.
        </p>
        {ws.tools.length > 0 && (
          <>
            <h3>Follow up on an answer</h3>
            <p>
              Ask for the records you need, such as articles or dataset accessions.
              {ws.publicDatasets &&
                ' Solvio can look up public datasets in ' + ws.publicDatasets.collections.join(', ').replace(/, ([^,]+)$/, ' and $1') + '.'}{' '}
              Ask “Put those in a table with citations.” When you see <strong>Use previous sources</strong>,
              Solvio uses the last answer’s records without another search.
              Ask for new studies to search again.
            </p>
          </>
        )}
        <h3>Choose your evidence</h3>
        <p>
          {automatic}{' '}
          {ws.tools.length > 0 &&
            'Deep research adds a model-assisted review of up to eight cited claims.'}{' '}
          {pubmed &&
            'Investigation lets you compare PubMed searches or choose Adaptive to review one model-proposed follow-up after the first search. '}
          {ws.tools.some((t) => t.toolId === 'search_nih_reporter') &&
            'For active grants or annual funding, name one institution. Solvio checks NIH RePORTER for the matching recipient. '}
          {pubmed === 'NCBI' && ws.tools.some((t) => t.toolId === 'search_nih_reporter') &&
            'Use Find papers on an award or Compare projects to check shared papers and build a cited report. '}
          {pubmed && trials &&
            'If a saved abstract mentions one trial ID, choose Review next to that ID to compare registered and published outcomes. '}
          {ws.tools.some((t) => t.toolId === 'search_web') &&
            'Ask for current announcements or request a web search in chat. Verify snippets on the original sites. '}
          Ask directly for papers, trials or grants. Search options lets you limit sources,
          review queries or choose No search.
        </p>
        <h3>Ask about your PDFs</h3>
        <p>
          Add the PDF of a paper on the Files page. Then type @ in the message box and choose it. The
          model reads the whole paper, and each citation opens the page that it comes from. One
          question can use up to five PDFs. If an answer used only the abstract of a paper, choose Add PDF
          under the answer.
        </p>
        <h3>Explore a table</h3>
        <p>
          In a new or existing chat, choose Tools → Data, type @data or drop a
          CSV, TSV or Excel file into the conversation. Ask a question or choose columns manually. Check
          the columns and missing values before running. Save a chart or summary to keep it in this
          chat. To replay a saved calculation, open the original table and choose Replay analysis
          with its Analysis JSON.
        </p>
        <h3>Check the evidence</h3>
        <p>
          In Deep research and Investigation, choose a citation reviewer and reasoning level above
          the question. The answer model reviews citations by default. Select a citation to read the
          retrieved excerpt. Review search history for terms, retrieval services and result counts.
          To reuse the same evidence, select Auto and refer to “study 2” or “[2]” in your next
          message. Download a chat to keep a Markdown copy with its records.
        </p>
        <p>
          Solvio can make mistakes. It is for research only, not for patient care or medical advice.
          Its answers are exploratory and don’t replace a systematic review.
        </p>
      </>
    )
  return (
    <>
      <h3>{ws.cloud ? 'Cloud inference' : 'Configured model endpoint'}</h3>
      <p>
        {ws.provider === 'ollama' && ws.cloud ? 'This Ollama route uses a remote model. ' : ''}
        The model receives questions, recent context from this model route, attached text (including
        PDF extracts), the text of PDFs and pictures that you ask about, retrieved records, and the output and figures of the programs it writes. Use data that your organization allows in this Solvio and with this model. If you’re not
        sure, ask the person who runs it.
      </p>
      <p>
        In Deep research and Investigation, a separate citation reviewer can receive cited claims
        and source excerpts. Claims can repeat details from your chat or attachments. Check both
        model destinations before submitting a question. An approved investigation with revision checks can also send the question, revised answer and public study excerpts to that reviewer.
      </p>
      <h3>Data library</h3>
      <p>
        Files uploads a complete copy to the server’s private storage. Every member of a lab can
        download the lab files, and members with access to a project can download its files, in
        every version. A deleted file can be restored for a limited time unless someone deletes it
        forever. Deleting a chat leaves these files intact.
        An @ reference retrieves a file for browser inspection or calculation. The question,
        version, summary and any saved chart remain in chat. Asking a model about a result can
        share the summary. A question about a picture sends the model a copy of it.
      </p>
      <h3>Analyze data</h3>
      <p>
        Standard table analyses and browser bootstrap runs start in this tab. Saving a result to
        chat keeps the reviewed summary and any selected chart or settings in the thread. Save to
        project uploads the entire table, settings and results to the server for everyone with
        project access. Leaving the data chat or reloading clears unsaved browser results. Downloads
        can contain column names and values. In data chat, Send for planning shares the reviewed
        question and selected column IDs, labels and types with the model. Attach as text sends and
        stores the table text and filename when you submit a regular question.{' '}
        {ws.bootstrapPilot &&
          'For Server container, review sends settings and fingerprints to Solvio. Approval sends selected numeric values to the offline runner. Container results remain available for 24 hours. '}
        {ws.scatterPilot &&
          'The 3D pilot sends the plot request to the model. Revisions also share the selected program and store it in chat. Check any earlier request quoted in the composer. Coordinates stay local. '}
        {ws.visitPilot &&
          'The repeated visits runner saves numbered pairs locally until the job ends. Run settings and results are available for 24 hours under Tools → Data → Recent runs.'}
      </p>
      {ws.anndataPilot && (
        <p>
          AnnData inspection and coverage each send the entire file to the local Podman runner after
          approval. Model planning shares only the question you review. Save to project keeps the
          inventory, group labels, aggregate counts, settings and fingerprints in a private project.
          The project excludes the original AnnData file and chat.
        </p>
      )}
      {!!ws.datasets?.length && (
        <p>
          Suggest dataset and analysis shares your reviewed question and the listed catalog titles,
          IDs and column descriptions with the model. Importing a public dataset requests a fixed
          file from the listed source, which sees the server’s network address. Public analysis JSON
          includes the complete CSV. Replay verifies and analyzes it in this tab.
        </p>
      )}
      <h3>Public search services</h3>
      <p>
        Library searches run in your browser. If you choose Related terms and confirm, only your
        search text goes to the selected model. Research modes send generated terms and public
        record IDs to selected databases, which are outside your organization. Keep names and
        details that shouldn’t leave it out of those questions. {automatic}{' '}
        {fullText && 'PubMed Central excerpts come from Europe PMC.'}{' '}
        {ws.wholePapers &&
          'To read open papers whole, Solvio asks ' +
            ws.wholePapers.services.join(' or ') +
            ' for them by PubMed Central ID and sends the text to the model you chose. The text is removed after 30 days without use. '}
        {trials &&
          'ClinicalTrials.gov provides study descriptions, recruitment status and planned outcomes.'}{' '}
        {ws.tools.some((t) => t.toolId === 'search_nih_reporter') &&
          'NIH RePORTER receives terms when selected or a recipient and period for a funding inventory. '}
        {ws.tools.some((t) => t.toolId === 'search_web') &&
          'Solvio can select web search for public information and broad search requests. Sending the question sends generated terms to the listed provider. Web snippets go to the model and are labeled unverified. Lab review rules still apply. '}
        No search skips those lookups. The configured model still processes your request. Selecting
        project context turns off public searches for that question. Project materials and the
        answers that used them are excluded from automatic follow-up context.
      </p>
      <h3>Lab workspaces</h3>
      <p>
        Lab owners choose who can see each project, including its instructions, notes and papers.
        Chats and bookmarks stay private to their author within each workspace. Saving an answer to
        shared notes makes it visible to everyone with project access. Lab owners can see activity
        metadata and daily usage by model. Deleting a chat keeps the lab’s accounting records, which
        exclude prompts and answers.
      </p>
      <h3>Workspace storage</h3>
      <p>
        Projects, notes, chats, attached text and saved sources stay in the server database.
        Selected project materials are copied into a chat when you send them. Removing the originals
        keeps those copies. Deleting a chat keeps your bookmarks. Guest access depends on this
        browser session. Register to retain access across devices.
      </p>
    </>
  )
}
