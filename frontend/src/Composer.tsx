import { useResearchFiles, type LibraryContext } from './ResearchFiles'
import { PictureNote } from './PictureNote'
import { picturesFor, type Picture } from './pictures'
import { PaperNote } from './PaperNote'
import { papersFor, type PaperFile } from './paperFiles'
import { chatSkill, chatMenu, skills, type Skill, type TableSkill } from './skillCatalog'
import type { StudyTemplate } from './reviewTable'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode, RefObject } from 'react'
import {
  ArrowUp,
  BookMarked,
  BookOpenText,
  Check,
  ClipboardCheck,
  ChevronDown,
  FileText,
  Globe,
  Library,
  Plus,
  Table2,
  SlidersHorizontal,
  Wrench,
  Database,
  ListChecks,
  ListTree,
  Route,
  Server,
  Square,
  X,
  CodeXml,
} from 'lucide-react'
import { api, databases } from './api'
import type { Catalog } from './bootstrap'
import type { CodeWorker } from './generatedCode'
import { WorkerStatus } from './WorkerStatus'
import { engineName, generatedRunner } from './runner'
import type { Attachment, Mode, Tool, Investigation, Discovery, PublicationScreen } from './api'
import { fastaFile, fastaTypes } from './fasta'
import { readDocument, fileTypes } from './documents'
import { isTable, tableTypes } from './tableFiles'
import { labReview, modes, searchOptions, WEB } from './prompts'

function ComputeStatus({ enabled, storage }: { enabled?: boolean; storage?: boolean }) {
  const [runner, setRunner] = useState(enabled ? 'Checking analysis runner…' : '')
  useEffect(() => {
    let current = true
    if (!enabled) setRunner('')
    else api<Catalog>('analysis/bootstrap/environments').then(
      ({ options }) => {
        if (!current) return
        const available = options.filter(item => generatedRunner(item))
        const match = available.find(item => item.r_version) ?? available[0]
        setRunner(match
          ? engineName(match) + ' · Python' + (match.r_version ? ' and R ' + match.r_version : '')
          : 'Built-in Python unavailable')
      },
      () => { if (current) setRunner('Analysis runner unavailable') },
    )
    return () => { current = false }
  }, [enabled])
  return <small>Browser analysis{runner ? ' · ' + runner : ''}{storage ? ' · Storage reader' : ''}</small>
}

function ComposerMenu({
  label,
  icon,
  children,
  active = false,
}: {
  label: string
  icon: ReactNode
  children: ReactNode
  active?: boolean
}) {
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  useLayoutEffect(() => {
    const anchor = menu.current
    const home = anchor?.closest('.home')
    const popup = anchor?.querySelector<HTMLElement>('.mode-menu')
    if (!open || !anchor || !popup) return
    const position = () => {
      const bounds = home?.getBoundingClientRect() ?? {
        top: 0,
        bottom: window.innerHeight,
      }
      const button = anchor.getBoundingClientRect()
      popup.style.left =
        Math.max(
          12 - button.left,
          Math.min(0, window.innerWidth - 12 - popup.offsetWidth - button.left),
        ) + 'px'
      const above = button.top - bounds.top - 18
      const below = bounds.bottom - button.bottom - 18
      const down = above < popup.scrollHeight && below > above
      popup.style.bottom = down ? 'auto' : '46px'
      popup.style.top = down ? '46px' : 'auto'
      popup.style.maxHeight = Math.min(360, down ? below : above) + 'px'
    }
    position()
    window.addEventListener('resize', position)
    home?.addEventListener('scroll', position)
    return () => {
      window.removeEventListener('resize', position)
      home?.removeEventListener('scroll', position)
    }
  }, [open, children])
  useEffect(() => {
    const outside = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (open && e.key === 'Escape') {
        setOpen(false)
        menu.current?.querySelector('button')?.focus()
      }
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  return (
    <div
      ref={menu}
      className="menu-anchor"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
          setOpen(false)
      }}
    >
      <button
        type="button"
        className="mode"
        data-active={active}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {icon}
        {label}
        <ChevronDown size={14} />
      </button>
      {open && (
        <div
          className="mode-menu"
          role="group"
          aria-label={label}
          onClick={(event) => {
            // A switch shows its new state, so keep the menu open.
            if ((event.target as HTMLElement).closest('button:not([role=switch])')) setOpen(false)
          }}
        >
          {children}
        </div>
      )}
    </div>
  )
}

export function Composer({
  library,
  pictures,
  papers,
  input,
  text,
  setText,
  mode,
  setMode,
  file,
  setFile,
  startData,
  attachTables,
  measurement,
  previewPipeline,
  browsePipelines,
  anndataPilot,
  bootstrapPilot,
  code,
  wholePapers,
  manageWorkers,
  researchTable,
  methods,
  openSkills,
  plan,
  suggestion,
  skill,
  revision,
  localAction,
  shortcuts,
  allowInvestigation,
  autoQuestion,
  inventoryPreview,
  continuing,
  startNewReport,
  initialTerms,
  setInitialTerms,
  discovery,
  setDiscovery,
  inspect,
  historyLabel,
  warning,
  projectSelection,
  chooseProject,
  chooseResult,
  regular,
  chooseStudies,
  trySkill,
  busy,
  send,
  stop,
  guide,
  stoppingPipeline,
  report,
  tools,
  selectedSources,
  privateMode,
  dismissScatter,
  plotHint,
  dismissDataset,
  chooseSources,
  toggleWeb,
  investigation,
  setInvestigation,
  studyTemplate,
  setStudyTemplate,
  publicationScreen,
  setPublicationScreen,
  reviewSearch,
  setReviewSearch,
}: {
  studyTemplate: StudyTemplate
  setStudyTemplate: (value: StudyTemplate) => void
  investigation: Investigation
  setInvestigation: (value: Investigation) => void
  publicationScreen?: PublicationScreen
  setPublicationScreen: (value?: PublicationScreen) => void
  reviewSearch: boolean
  setReviewSearch: (value: boolean) => void
  privateMode?: string
  plotHint?: string
  dismissScatter?: () => void
  dismissDataset?: () => void
  tools: Tool[]
  selectedSources: string[]
  chooseSources: () => void
  toggleWeb: () => void
  input: RefObject<HTMLTextAreaElement | null>
  library?: LibraryContext
  // The PDFs of the last question, and the model that would get the text of the next ones.
  papers?: {
    kept?: PaperFile[]
    model: string
    leave: () => void
    ask: (question: string, papers: PaperFile[]) => Promise<void>
  }
  // How to ask about pictures in the library.
  pictures?: Omit<Parameters<typeof PictureNote>[0], 'pictures' | 'leave'> & {
    // Those of the last question, for a follow-up.
    kept?: Picture[]
    leave: () => void
    ask: (question: string, pictures: Picture[]) => Promise<void>
  }
  text: string
  setText: (t: string) => void
  mode: Mode
  setMode: (m: Mode) => void
  anndataPilot?: boolean
  bootstrapPilot?: boolean
  // Work through a question about a table in several steps.
  researchTable?: () => void
  // Absent where no worker can run generated code.
  code?: {
    enabled: boolean
    workers: CodeWorker[]
    change: (enabled: boolean) => void
    refresh: () => Promise<unknown>
  }
  // Absent where papers can't be read whole, or without a personal switch.
  wholePapers?: { enabled: boolean; limit: number; change: (enabled: boolean) => void }
  manageWorkers?: () => void
  methods?: { count: number; waiting: number; open: () => void }
  browsePipelines?: (query: string) => void
  measurement?: () => void
  previewPipeline?: () => void
  startData: (file?: File) => void
  attachTables: (files: File[]) => void
  openSkills: () => void
  plan?: () => void
  suggestion?: {
    localTable?: boolean
    action?: string
    label: string
    // What Send does, where the usual text doesn't fit.
    note?: string
    table: boolean
    search: boolean
    open: () => void
    submit?: () => void
  }
  localAction?: string
  revision?: {
    title: string
    example: string
    preview?: () => void
    restart?: () => void
    request?: { error: string } | { note: string; newStudy?: boolean }
    skip: () => void
  }
  skill?: Skill
  shortcuts: boolean
  allowInvestigation: boolean
  autoQuestion: boolean
  inventoryPreview?: { source: string; purpose: string; review?: boolean }
  continuing: boolean
  startNewReport?: () => void
  initialTerms?: [string, string]
  setInitialTerms: (terms?: [string, string]) => void
  discovery?: Discovery
  setDiscovery: (value?: Discovery) => void
  inspect: (compact?: boolean) => void
  historyLabel?: string
  warning?: boolean
  projectSelection: boolean
  chooseProject?: () => void
  chooseResult?: () => void
  regular: () => void
  chooseStudies: () => void
  trySkill: (skill: TableSkill) => void
  file: Attachment | null
  setFile: (a: Attachment | null) => void
  busy: boolean
  send: () => void
  stop: () => void
  // A research task takes messages while it runs, and answers when it asks.
  guide?: {
    label: string
    placeholder: string
    send: (text: string) => Promise<boolean>
    skip?: () => void
  }
  stoppingPipeline?: boolean
  report: (s: string) => void
}) {
  const skillFile = useRef<HTMLInputElement>(null)
  const [parsing, setParsing] = useState(false)
  const [unsent, setUnsent] = useState<string>()
  const [item, highlight] = useState(0)
  const [dismissed, dismiss] = useState<string>()
  const files = useResearchFiles(library, text, setText, () => input.current?.focus(),
    busy || parsing || projectSelection || !!(file && !file.chart))
  const followsPicture = !!pictures?.kept?.length && !files.mentioned && !guide && !busy
  const followsPaper = !!papers?.kept?.length && !files.mentioned && !guide && !busy
  const cited = files.papers.length || followsPaper ? papersFor(text, files.papers, papers?.kept) : []
  const seen = files.pictures.length || followsPicture
    ? picturesFor(text, files.pictures, pictures?.kept) : []
  const shortcutsList =
    busy || files.choosingInput || dismissed === text
      ? []
      : chatMenu(
          text,
          !!chooseProject,
          file?.chart ? 'result' : !!file,
          shortcuts && !skill,
          !!chooseResult && !parsing,
          !!previewPipeline && !parsing,
          !!browsePipelines && !parsing,
          !!measurement && !parsing,
          allowInvestigation && !parsing,
          !!plan && !parsing,
        )
  const choices = busy || guide || dismissed === text ? [] : [...shortcutsList, ...files.choices]
  const selected = item < choices.length ? item : 0
  function choose(cmd: string) {
    input.current?.focus()
    if (cmd.includes('/') && cmd.startsWith('@')) {
      highlight(0)
      return files.choose(cmd)
    }
    if (cmd === '/investigate') {
      setText('')
      setMode('investigation')
      setInvestigation('auto')
      return
    }
    if (cmd === '/plan') return plan?.()
    if (cmd === '/workflow') return measurement?.()
    if (cmd === '/nfcore') return browsePipelines?.('')
    if (cmd === '/pipeline') return previewPipeline?.()
    if (cmd.startsWith('@')) setText(text.slice(0, text.lastIndexOf('@')))
    else if (cmd === '/context' || cmd === '/compact') setText('')
    else return setText(cmd + ' ')
    if (cmd === '@result') chooseResult?.()
    if (cmd === '@project') chooseProject?.()
    if (cmd === '@data') startData()
    if (cmd === '@file') picker.current?.click()
    if (cmd === '/context' || cmd === '/compact') inspect(cmd === '/compact')
  }
  function submit() {
    if (parsing || !text.trim()) return
    if (guide) {
      setParsing(true)
      void guide.send(text.trim()).then((sent) => sent && setText('')).finally(() => setParsing(false))
      return
    }
    if (busy) return setUnsent(text)
    setUnsent(undefined)
    if (choices.length) return choose(choices[selected][0])
    if (files.mentioned) {
      setParsing(true)
      report('')
      void files.submit().catch((e) => report((e as Error).message)).finally(() => setParsing(false))
      return
    }
    if (followsPicture) {
      setParsing(true)
      report('')
      void pictures!.ask(text.trim(), seen).catch((e) => report((e as Error).message)).finally(() => setParsing(false))
      return
    }
    if (followsPaper) {
      setParsing(true)
      report('')
      void papers!.ask(text.trim(), cited).catch((e) => report((e as Error).message)).finally(() => setParsing(false))
      return
    }
    if (suggestion?.table) return (suggestion.submit ?? suggestion.open)()
    if (/^\/plan\b/i.test(text.trim())) {
      if (plan) return plan()
      return report(
        'To plan a standalone question, sign in, choose a model and clear any attached context.',
      )
    }
    if (/^\/workflow\b/i.test(text.trim())) {
      if (measurement) return measurement()
      return report('Use /workflow in an editable local project chat with no attachments.')
    }
    if (/^\/nf-?core\b/i.test(text.trim())) {
      if (!browsePipelines) return report('Finish the current request before browsing pipelines.')
      return browsePipelines(
        text
          .trim()
          .replace(/^\/nf-?core\b/i, '')
          .trim(),
      )
    }
    if (/^\/pipelines?\b/i.test(text.trim())) {
      const name = text.trim().replace(/^\/pipelines?\b\s*/i, '').replace(/^nf-?core\//i, '')
      if (name && browsePipelines) return browsePipelines(name)
      if (!name && previewPipeline) return previewPipeline()
      return report('Finish the current request before checking pipeline availability.')
    }
    if (/^\/investigate\b/i.test(text.trim()) || autoQuestion || localAction) return send()
    if (!chooseResult && dismissed !== text && /(?:^|\s)@result$/i.test(text))
      return report(
        'Choose a chat with a saved result and clear any document or project selection first.',
      )
    if (!skill && (file || projectSelection) && chatSkill(text, true))
      return report('Remove the attachment or project selection to start a skill.')
    if (!chooseProject && dismissed !== text && /(?:^|\s)@project$/i.test(text))
      return report('Open a project chat to select project context.')
    if (skill === 'compare_studies') return chooseStudies()
    if (skill) return skillFile.current?.click()
    send()
  }
  const picker = useRef<HTMLInputElement>(null)
  const { pubmed, trials, available } = searchOptions(tools)
  const { required, conditional } = labReview(tools, mode, selectedSources)
  const adaptive = investigation === 'adaptive' || investigation === 'multi'
  const study = investigation === 'study' || investigation === 'screen'
  const web = tools.find((t) => t.name === WEB)
  const webOn = selectedSources.includes(WEB)
  const inventoryReview = inventoryPreview?.review || reviewSearch ||
    tools.some((tool) => tool.name === inventoryPreview?.source && tool.reviewRequired)
  const mandatory = mode === 'investigation' || required.length > 0
  const extra = discovery?.databases ?? []
  const options = databases.filter((name) => tools.some((t) => t.name === name))
  const reviewEach = tools.some(
    (t) => (t.name === 'PubMed' || extra.includes(t.name)) && t.reviewRequired,
  )
  const auto = autoQuestion || (mode === 'investigation' && investigation === 'auto')
  const Icon = modes[mode].icon
  const manual = mode === 'research' && selectedSources.length > 0
  const optionsLabel = webOn
    ? 'Web on'
    : manual
      ? 'Sources · ' + selectedSources.length
      : mode !== 'research'
        ? modes[mode].label
        : reviewSearch
          ? 'Review searches'
          : 'Search options'
  useEffect(() => {
    const el = input.current!
    el.style.height = 'auto'
    el.style.height = Math.min(200, el.scrollHeight) + 'px'
  }, [input, text])
  async function attach(f?: File) {
    if (!f) return
    if (fastaFile(f.name) || isTable(f.name) || /\.((csv|tsv)\.gz|h5ad)$/i.test(f.name)) {
      startData(f)
      return
    }
    setParsing(true)
    try {
      const result = await readDocument(f)
      if (!picker.current) return
      setFile(result)
      input.current?.focus()
    } catch (e) {
      report((e as Error).message)
    } finally {
      setParsing(false)
    }
  }
  return (
    <>
    {files.reply}
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      {files.panel}
      {guide?.skip && (
        <div className="chat-skill" role="group" aria-label="Research task">
          <strong>
            <ListChecks size={16} /> {guide.label}
          </strong>
          <button type="button" className="link" onClick={guide.skip}>
            Ask something else
          </button>
        </div>
      )}
      {unsent && unsent === text && (
        <small role="status">
          {busy
            ? 'Draft retained. Wait for the current task to finish or resolve its review before sending.'
            : 'Ready to send your draft. Press Enter to send.'}
        </small>
      )}
      {historyLabel && !busy && !skill && !choices.length && !projectSelection && (
        <button
          type="button"
          className="link history-limit"
          data-warning={warning}
          onClick={() => inspect(false)}
        >
          {historyLabel}
        </button>
      )}
      {choices.length > 0 && (
        <div className="chat-skill chat-commands" role="group" aria-label="Chat shortcuts">
          {choices.map(([cmd, label], i) => (
            <button
              className={/^@[^/]*\//.test(cmd) ? 'link file-choice' : 'link'}
              key={cmd}
              type="button"
              aria-label={cmd + ' ' + label}
              aria-current={selected === i}
              onClick={() => choose(cmd)}
            >
              <strong>{cmd}</strong> {label}
            </button>
          ))}
        </div>
      )}
      {pictures && !!seen.length && !busy && !choices.length && (
        <PictureNote
          pictures={seen}
          model={pictures.model}
          models={pictures.models}
          seeing={pictures.seeing}
          blocked={pictures.blocked}
          choose={pictures.choose}
          leave={seen.some((p) => pictures.kept?.includes(p)) ? pictures.leave : undefined}
        />
      )}
      {papers && !!cited.length && !busy && !choices.length && (
        <PaperNote
          papers={cited}
          model={papers.model}
          leave={cited.some((p) => papers.kept?.includes(p)) ? papers.leave : undefined}
        />
      )}
      {!files.mentioned && !followsPicture && !followsPaper && !guide && suggestion && !choices.length && !parsing && (
        <div className="chat-skill tool-preview" role="group" aria-label="Suggested research tools">
          <strong>
            <Route size={16} /> {suggestion.label}
          </strong>
          <button type="button" className="link" onClick={regular}>
            {suggestion.search ? 'Skip search' : 'Use regular chat'}
          </button>
          <button type="button" className="subtle" onClick={suggestion.open}>
            {suggestion.action ?? (suggestion.localTable ? 'Review settings' : suggestion.submit ? 'Edit goal' : 'Preview plan')}
          </button>
          {suggestion.note ? (
            <small>{suggestion.note}</small>
          ) : suggestion.localTable ? (
            <small>Send to choose a table and calculate in this browser. No model call.</small>
          ) : suggestion.submit && (
            <small>
              Send asks the model to choose a method using only this goal. No files or database
              searches.
            </small>
          )}
        </div>
      )}
      {skill && !choices.length && (
        <div className="chat-skill" role="group" aria-label="Suggested skill">
          <strong>
            <ListChecks size={16} />
            {skills[skill].title}
          </strong>
          <button type="button" className="link" onClick={regular}>
            Use regular chat
          </button>
          <small>
            {skill === 'compare_studies'
              ? 'Choose project publications to review.'
              : skill === 'association'
                ? 'CSV or TSV, optionally gzip compressed. Up to 2 million rows, 24 million cells and 256 MiB expanded. Reviewed in this browser.'
                : 'Choose or drop a CSV, TSV or Excel table. Review in this browser before running.'}{' '}
            No model call.
          </small>
          <button type="button" className="subtle" disabled={parsing} onClick={submit}>
            {skill === 'compare_studies' ? 'Choose publications' : 'Choose a table'}
          </button>
          {skill !== 'compare_studies' && (
            <>
              <input
                ref={skillFile}
                type="file"
                aria-label="Choose a skill table"
                hidden
                accept={skill === 'association' ? '.csv,.tsv,.csv.gz,.tsv.gz' : tableTypes}
                onChange={(e) => {
                  const data = e.target.files?.[0]
                  if (data) startData(data)
                  e.target.value = ''
                }}
              />
              <button
                type="button"
                className="link"
                disabled={parsing}
                onClick={() => trySkill(skill)}
              >
                Try synthetic data
              </button>
            </>
          )}
        </div>
      )}
      {inventoryPreview && (
        <div className="plot-hint" role="status">
          <strong>{inventoryPreview.source}</strong> · {inventoryPreview.purpose}.{' '}
          {inventoryReview ? 'Review filters before lookup.' : 'Search on send.'}{' '}
          <button type="button" className="link" onClick={regular}>
            Skip search
          </button>
        </div>
      )}
      {autoQuestion && (
        <div className="plot-hint" role="status">
          {startNewReport ? (
            <>
              Compare with the previous investigation in one report. Review the plan and saved
              papers before searching.{' '}
              <button type="button" className="link" onClick={startNewReport}>
                Start a separate report
              </button>{' '}
            </>
          ) : (
            <>
              Auto investigation ·{' '}
              {discovery?.priority === 'conflicts'
                ? 'I’ll screen studies and look for counterevidence. Review the plan before searching.'
                : 'Review the investigation plan before any lookup.'}{' '}
            </>
          )}
          {!text.trim().startsWith('/') && (
            <button type="button" className="link" onClick={regular}>
              Use regular chat
            </button>
          )}
        </div>
      )}
      {localAction && (
        <div className="plot-hint" role="status">
          {localAction} · No model call{' '}
          <button type="button" className="link" onClick={regular}>
            Use regular chat
          </button>
        </div>
      )}
      {dismissDataset && (
        <div className="plot-hint">
          Review approved tables first · No automatic download{' '}
          <button type="button" className="link" onClick={dismissDataset}>
            Use regular chat
          </button>
        </div>
      )}
      {dismissScatter && (
        <div className="plot-hint">
          {plotHint ?? 'Draft from this prompt only'} · Review before running{' '}
          <button type="button" className="link" onClick={dismissScatter}>
            Skip pilot
          </button>
        </div>
      )}
      {parsing && <small role="status">{seen.length ? 'Opening the picture…' : cited.length ? 'Opening the PDF…' : files.mentioned ? 'Checking library access and file version…' : 'Reading file locally…'}</small>}
      {file && (
        <div className="file">
          <FileText />
          {file.publishedPoint
            ? 'Ask about · ' + file.name.replace(/\.txt$/, '') + ' · Saved evidence only'
            : file.chart
            ? 'Ask about · ' +
              file.chart.title +
              (file.selection ? ' · ' + file.selection.label : '')
            : file.name}
          {file.name.toLowerCase().endsWith('.pdf') && (
            <small>
              {file.text.includes('Remaining text omitted.') ? 'Excerpt only · ' : ''}
              {file.text.length.toLocaleString()} characters
            </small>
          )}
          <button
            type="button"
            title={file.publishedPoint ? 'Remove published point' : file.recovered ? 'Remove project figure' : 'Remove file'}
            onClick={() => setFile(null)}
          >
            <X />
          </button>
        </div>
      )}
      {!busy && revision && (!text.trim() || revision.request) && (
        <div className="plot-hint" role="status">
          {revision.request ? (
            <>
              {'error' in revision.request
                ? revision.request.error
                : revision.preview
                  ? 'Send to recalculate and save the figure in chat · No model call'
                  : revision.request.newStudy
                  ? 'New analysis on the same table · No model call'
                  : 'Review change · ' + revision.title + ' · No model call'}
              {revision.preview && (
                <button type="button" className="link" onClick={revision.preview}>
                  Review first
                </button>
              )}
              {revision.restart && (
                <button type="button" className="link" onClick={revision.restart}>
                  Start expression analysis
                </button>
              )}
              <button type="button" className="link" onClick={revision.skip}>
                Discuss this result
              </button>
            </>
          ) : (
            <>
              Try a revision
              <button
                type="button"
                className="link"
                onClick={() => {
                  setText(revision.example)
                  input.current?.focus()
                }}
              >
                {revision.example}
              </button>
            </>
          )}
        </div>
      )}
      <textarea
        ref={input}
        value={text}
        rows={2}
        maxLength={6000}
        aria-label="Ask Solvio"
        readOnly={parsing && files.mentioned}
        placeholder={guide
          ? guide.placeholder
          : busy
          ? 'Draft a follow-up. Send it when the current task finishes.'
          : 'Ask a research question or drop a file to analyze…'}
        onChange={(e) => {
          setUnsent(undefined)
          highlight(0)
          dismiss(undefined)
          setText(e.target.value)
        }}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return
          if (choices.length && !e.shiftKey) {
            if (e.key === 'Escape') {
              e.preventDefault()
              dismiss(text)
              return
            }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault()
              highlight(
                (selected + (e.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length,
              )
              return
            }
          }
          if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault()
            submit()
          }
        }}
      />
      <div className="compose-actions">
        <input
          type="file"
          hidden
          multiple
          ref={picker}
          accept={fileTypes + ',.xlsx,.xlsm,' + fastaTypes + (anndataPilot ? ',.h5ad' : '')}
          onChange={(e) => {
            const chosen = [...(e.target.files ?? [])]
            e.target.value = ''
            if (chosen.length > 1) attachTables(chosen)
            else attach(chosen[0])
          }}
        />
        <button
          type="button"
          className="attach"
          title={
            anndataPilot
              ? 'Attach a document, table, FASTA or AnnData file'
              : 'Attach a PDF, text, Markdown, CSV, TSV, Excel or FASTA file'
          }
          disabled={parsing || !!file?.chart || !!file?.recovered || !!file?.publishedPoint}
          onClick={() => picker.current?.click()}
        >
          <Plus size={20} />
        </button>
        {files.button}
        <ComposerMenu label="Tools" icon={<Wrench size={16} />}>
          <button
            type="button"

            disabled={busy || parsing || (!!file && !file.chart)}
            aria-label="Data"
            title="Analyze a table in this chat"
            onClick={() => startData()}
          >
            <Table2 size={17} />
            <span>
              Data<ComputeStatus enabled={bootstrapPilot} storage={anndataPilot} />
            </span>
          </button>
          <button
            type="button"

            title="Research skills"
            aria-label="Research skills"
            disabled={busy || parsing || !!file}
            onClick={openSkills}
          >
            <ListChecks size={17} />
            <span>
              Research skills
              <small>Choose a statistical method or figure</small>
            </span>
          </button>
          {code && (
            <button
              type="button"
              role="switch"
              aria-checked={code.enabled}
              onClick={() => code.change(!code.enabled)}
            >
              <CodeXml size={17} />
              <span>
                Write and run code
                <small>When no built-in method fits. Asks you first.</small>
              </span>
              <span className="switch" aria-hidden="true" />
            </button>
          )}
          {code?.enabled && <WorkerStatus workers={code.workers} refresh={code.refresh} />}
          {manageWorkers && (
            <button type="button" onClick={manageWorkers}>
              <Server size={17} />
              <span>
                Workers
                <small>
                  {code ? 'Add or change the servers that run code' : 'Add a server so Solvio can run code'}
                </small>
              </span>
            </button>
          )}
          {plan && (
            <button
              type="button"

              disabled={busy || parsing}
              onClick={plan}
              aria-label="Plan a task"
              title="Choose a tool for a standalone question"
            >
              <Route size={17} />
              <span>
                Plan a task<small>Ask Solvio to propose the steps</small>
              </span>
            </button>
          )}
          {researchTable && (
            <button type="button" disabled={busy || parsing} onClick={researchTable}>
              <ListTree size={17} />
              <span>
                Research a table
                <small>Plans steps, runs them and writes a report</small>
              </span>
            </button>
          )}
          {methods && (
            <button type="button" onClick={methods.open}>
              <BookMarked size={17} />
              <span>
                Saved methods
                <small>
                  {methods.waiting
                    ? methods.waiting + ' waiting for your review'
                    : methods.count
                      ? methods.count + ' to run without a model'
                      : 'Run a program again on new files'}
                </small>
              </span>
            </button>
          )}
        </ComposerMenu>
        {privateMode ? (
          <span className="mode fixed-mode">
            <Library size={16} />
            {privateMode}
          </span>
        ) : (
          <ComposerMenu
            label={optionsLabel}
            active={optionsLabel !== 'Search options'}
            icon={mode === 'research' ? <SlidersHorizontal size={16} /> : <Icon size={16} />}
          >
            {(mode === 'research' || mode === 'deep') && (
              <button title="Choose research sources" type="button" onClick={chooseSources}>
                <Database size={16} />
                <span>
                  Sources {selectedSources.length || null}
                  <small>{selectedSources.join(', ') || 'Choose research databases'}</small>
                </span>
              </button>
            )}
            {(mode === 'research' || mode === 'deep') && web && (
              <button
                type="button"
                className="web-toggle"
                aria-label="Include general web search for this question"
                aria-pressed={webOn}
                title={
                  !webOn && selectedSources.length >= 5
                    ? 'Select fewer than five sources to add web search'
                    : (webOn ? 'Remove' : 'Add') +
                      ' general web search via ' +
                      web.service +
                      ' for this question'
                }
                disabled={busy || (!webOn && selectedSources.length >= 5)}
                onClick={toggleWeb}
              >
                <Globe size={16} />
                <span>General web search · {webOn ? 'Included' : manual || mode !== 'research' ? 'Off' : 'Auto'}</span>
              </button>
            )}
            {wholePapers && (mode === 'research' || mode === 'deep' || mode === 'papers') && (
              <button
                type="button"
                role="switch"
                aria-checked={wholePapers.enabled}
                onClick={() => wholePapers.change(!wholePapers.enabled)}
              >
                <BookOpenText size={16} />
                <span>
                  Read whole papers
                  <small>
                    {wholePapers.enabled
                      ? 'Up to ' + wholePapers.limit + ' open papers for each question'
                      : 'Off. Answers use abstracts, which is faster'}
                  </small>
                </span>
                <span className="switch" aria-hidden="true" />
              </button>
            )}
            {!file && mode === 'papers' && tools.some((t) => t.publicationSearch) && (
              <button
                type="button"

                title="Screen PubMed titles and abstracts by phrase"
                aria-label="Screen PubMed titles and abstracts by phrase"
                disabled={busy}
                aria-pressed={!!publicationScreen}
                onClick={() =>
                  setPublicationScreen(publicationScreen ? undefined : { priority: '', flag: '' })
                }
              >
                <ListChecks size={16} />
                <span>Screen phrases</span>
              </button>
            )}
            {mode !== 'chat' && !mandatory && !inventoryPreview?.review && (
              <button
                type="button"
                title="Review plan before public search"
                aria-label="Review searches before public lookup"
                disabled={busy}
                aria-pressed={reviewSearch}

                onClick={() => setReviewSearch(!reviewSearch)}
              >
                <ClipboardCheck size={16} />
                <span>Review searches · {reviewSearch ? 'On' : 'Off'}</span>
              </button>
            )}
            <div className="search-heading">Search preference</div>
            {(Object.keys(modes) as Mode[]).filter(available).map((m) => {
              const item = modes[m]
              return (
                <button
                  type="button"
                  key={m}
                  onClick={() => {
                    if (m !== mode) setPublicationScreen(undefined)
                    setMode(m)
                    input.current?.focus()
                  }}
                >
                  <item.icon size={18} />
                  <span>
                    {item.label}
                    <small>{m === 'papers' ? item.detail + ' via ' + pubmed : item.detail}</small>
                  </span>
                  {m === mode && !manual && <Check size={16} />}
                </button>
              )
            })}
          </ComposerMenu>
        )}
        {busy && !(guide && text.trim()) ? (
          <button
            key="stop"
            className="send"
            type="button"
            title={stoppingPipeline ? 'Stop workflow' : guide ? 'Pause task' : 'Stop generating'}
            onClick={stop}
          >
            <Square size={15} fill="currentColor" />
          </button>
        ) : (
          <button
            key="send"
            className="send"
            type="submit"
            title={
              guide ? guide.label :
              seen.length ? 'Ask about the picture' :
              cited.length ? 'Ask about the PDF' :
              files.mentioned ? 'Use the data library' :
              inventoryPreview
                ? (inventoryReview ? 'Preview ' : 'Search ') + inventoryPreview.source
                : (localAction ??
                  (skill
                    ? 'Start ' + skills[skill].title
                    : choices.length
                      ? 'Choose shortcut'
                      : dismissDataset
                        ? 'Review public datasets'
                        : revision?.request && !revision.preview
                          ? 'Review analysis change'
                          : 'Send message'))
            }
            disabled={
              !text.trim() || parsing || (!files.mentioned && !!(revision?.request && 'error' in revision.request))
            }
          >
            <ArrowUp size={22} strokeWidth={2.3} />
          </button>
        )}
      </div>
      {!privateMode && !busy && mode === 'investigation' && (
        <div className="investigation-kind" role="group" aria-label="Investigation type">
          <button
            type="button"
            aria-pressed={investigation === 'auto'}
            onClick={() => setInvestigation('auto')}
          >
            Auto
          </button>
          <button
            type="button"
            aria-pressed={investigation === 'compare'}
            onClick={() => setInvestigation('compare')}
          >
            Compare searches
          </button>
          <button
            type="button"
            aria-pressed={study}
            onClick={() => !study && setInvestigation('study')}
          >
            Study review
          </button>
          <button
            type="button"
            aria-pressed={adaptive}
            onClick={() => !adaptive && setInvestigation('adaptive')}
          >
            Adaptive
          </button>
          {trials && (
            <button
              type="button"
              aria-pressed={investigation === 'trial'}
              onClick={() => setInvestigation('trial')}
            >
              Trace a trial
            </button>
          )}
        </div>
      )}
      {!privateMode && !busy && mode === 'investigation' && adaptive && (
        <div className="study-options">
          <label className="screen-toggle">
            <input
              type="checkbox"
              checked={investigation === 'multi'}
              onChange={(e) => setInvestigation(e.target.checked ? 'multi' : 'adaptive')}
            />
            Multi-step research · up to 3 searches
          </label>
        </div>
      )}
      {!privateMode && !busy && mode === 'investigation' && study && (
        <div className="study-options">
          <label>
            Extraction template
            <select
              value={studyTemplate}
              onChange={(e) =>
                setStudyTemplate(e.target.value === 'outcomes' ? 'outcomes' : 'general')
              }
            >
              <option value="general">General study review</option>
              <option value="outcomes">Outcomes &amp; follow-up</option>
            </select>
          </label>
          <label className="screen-toggle">
            <input
              type="checkbox"
              checked={investigation === 'screen'}
              onChange={(e) => setInvestigation(e.target.checked ? 'screen' : 'study')}
            />
            Screen studies before extraction
          </label>
        </div>
      )}
      {publicationScreen && mode === 'papers' && !busy && !file && !privateMode && (
        <fieldset className="publication-screen">
          <legend>Screen titles and abstracts</legend>
          <label>
            Prioritize any of
            <input
              maxLength={300}
              placeholder="immunotherapy, checkpoint blockade"
              value={publicationScreen.priority}
              onChange={(e) =>
                setPublicationScreen({
                  ...publicationScreen,
                  priority: e.target.value,
                })
              }
            />
          </label>
          <label>
            Flag for review
            <input
              maxLength={300}
              placeholder="mouse model, in vitro"
              value={publicationScreen.flag}
              onChange={(e) =>
                setPublicationScreen({
                  ...publicationScreen,
                  flag: e.target.value,
                })
              }
            />
          </label>
          <small>
            Up to five phrases per field, separated by commas. Solvio checks matches locally for
            this inventory. No papers are removed.
          </small>
        </fieldset>
      )}
      {auto && !privateMode && !busy && allowInvestigation && (
        <details className="investigation-settings" open={!!initialTerms}>
          <summary>
            {continuing ? 'Continuing this report' : 'Search limits'}
            {discovery ? ' · Up to ' + discovery.limit + ' searches' : ' · Fixed plan'}
            {continuing && ' · Send to review the plan'}
          </summary>
          <div className="discovery-controls" role="group" aria-label="Auto investigation limits">
            <label>
              <input
                type="checkbox"
                checked={!!discovery}
                onChange={(e) =>
                  setDiscovery(
                    e.target.checked
                      ? { limit: 3, priority: 'gaps', review: reviewEach }
                      : undefined,
                  )
                }
              />
              Follow evidence
            </label>
            {discovery ? (
              <>
                {continuing && (
                  <small role="status">
                    Edit the question to continue. Planning uses earlier public queries. Review any
                    saved papers for comparison before approving. Turn off Follow evidence to start
                    fresh.
                  </small>
                )}
                <select
                  aria-label="Investigation priority"
                  value={discovery.priority}
                  onChange={(e) =>
                    setDiscovery({
                      ...discovery,
                      priority: e.target.value === 'gaps' ? 'gaps' : 'conflicts',
                    })
                  }
                >
                  <option value="gaps">Pursue open questions</option>
                  <option value="conflicts">Check conflicting findings</option>
                </select>
                <select
                  aria-label="Search limit"
                  value={discovery.limit}
                  onChange={(e) =>
                    setDiscovery({
                      ...discovery,
                      limit: e.target.value === '2' ? 2 : 3,
                    })
                  }
                >
                  <option value="2">2 searches max</option>
                  <option value="3">3 searches max</option>
                </select>
                <label>
                  <input
                    type="checkbox"
                    checked={reviewEach || discovery.review}
                    disabled={reviewEach}
                    onChange={(e) => setDiscovery({ ...discovery, review: e.target.checked })}
                  />
                  Review each query{reviewEach && ' · Lab policy'}
                </label>
                {options.length > 0 && (
                  <div className="database-options" role="group" aria-label="Follow-up databases">
                    <strong>PubMed</strong>
                    {options.map((name) => (
                      <label key={name}>
                        <input
                          type="checkbox"
                          checked={extra.includes(name)}
                          onChange={(e) =>
                            setDiscovery({
                              ...discovery,
                              databases: e.target.checked
                                ? [...extra, name]
                                : extra.filter((item) => item !== name),
                            })
                          }
                        />
                        {name}
                      </label>
                    ))}
                  </div>
                )}
                <label>
                  <input
                    type="checkbox"
                    checked={!!initialTerms}
                    onChange={(e) => setInitialTerms(e.target.checked ? ['', ''] : undefined)}
                  />
                  Set PubMed terms
                </label>
                {initialTerms && (
                  <div className="initial-terms">
                    <label>
                      Topic
                      <input
                        value={initialTerms[0]}
                        maxLength={55}
                        placeholder="Pulmonary rehabilitation"
                        onChange={(e) => setInitialTerms([e.target.value, initialTerms[1]])}
                      />
                    </label>
                    <label>
                      Second concept
                      <input
                        value={initialTerms[1]}
                        maxLength={55}
                        placeholder="Walking distance"
                        onChange={(e) => setInitialTerms([initialTerms[0], e.target.value])}
                      />
                    </label>
                    <small>
                      Enter two public concepts. Solvio joins them with AND and shows the query for
                      approval without a planning call.
                    </small>
                  </div>
                )}
                <small>
                  Approve a PubMed topic first. Solvio{' '}
                  {reviewEach || discovery.review ? 'proposes' : 'automatically searches for'} new
                  terms from retrieved records in the selected databases. The plan you approve shows
                  the largest number of model calls.
                </small>
              </>
            ) : (
              <span>Use only the searches you approve in the initial plan.</span>
            )}
          </div>
        </details>
      )}
      {!auto &&
        !inventoryPreview &&
        (reviewSearch || mandatory || conditional) &&
        !busy &&
        !privateMode &&
        mode !== 'chat' && (
          <p className="review-hint">
            {mode === 'investigation'
              ? investigation === 'screen'
                ? 'Approve the searches, then choose up to five abstracts to compare. Up to four model calls.'
                : study
                  ? 'Review 2–3 PubMed searches before extracting passages from up to five abstracts, comparing findings and checking citations. Up to four model calls.'
                  : investigation === 'multi'
                    ? 'Start with PubMed. Solvio can reassess new evidence twice. Approve each search separately. Up to five model calls.'
                    : investigation === 'adaptive'
                      ? 'Start with PubMed. One extra model call can suggest a follow-up search or ask for clarification. Review each search before it runs.'
                      : investigation === 'trial'
                        ? 'Review one PubMed search. If the abstracts mention a single trial ID, you can approve a separate ClinicalTrials.gov lookup.'
                        : 'The model proposes 2–3 PubMed searches. Review them before Solvio searches and compares findings.'
              : webOn && web
                ? 'This question will use ' +
                  selectedSources.join(', ') +
                  '. Review the terms before sending them to ' +
                  web.service +
                  '. Web snippets are unverified.'
                : required.length
                  ? 'Review the plan before searching ' +
                    required.join(', ') +
                    '. The model receives your question first.'
                  : reviewSearch
                    ? 'The model receives your question first. Public searches wait for your approval.'
                    : 'Your lab requires review if the plan includes ClinicalTrials.gov.'}
          </p>
        )}
    </form>
    </>
  )
}
