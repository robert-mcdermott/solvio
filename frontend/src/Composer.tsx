import type { StudyTemplate } from './reviewTable'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import {
  ArrowUp,
  Check,
  ClipboardCheck,
  ChevronDown,
  FileText,
  Globe,
  Library,
  Plus,
  Table2,
  Database,
  ListChecks,
  Square,
  X,
} from 'lucide-react'
import type { Attachment, Mode, Tool, Investigation } from './api'
import { readDocument, fileTypes } from './documents'
import { labReview, modes, searchOptions, WEB } from './prompts'

export function Composer({
  input,
  text,
  setText,
  mode,
  setMode,
  file,
  setFile,
  startData,
  anndataPilot,
  openSkills,
  busy,
  send,
  stop,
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
  reviewSearch,
  setReviewSearch,
}: {
  studyTemplate: StudyTemplate
  setStudyTemplate: (value: StudyTemplate) => void
  investigation: Investigation
  setInvestigation: (value: Investigation) => void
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
  text: string
  setText: (t: string) => void
  mode: Mode
  setMode: (m: Mode) => void
  anndataPilot?: boolean
  startData: (file?: File) => void
  openSkills: () => void
  file: Attachment | null
  setFile: (a: Attachment | null) => void
  busy: boolean
  send: () => void
  stop: () => void
  report: (s: string) => void
}) {
  const picker = useRef<HTMLInputElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [parsing, setParsing] = useState(false)
  const [open, setOpen] = useState(false)
  const { pubmed, trials, available } = searchOptions(tools)
  const { required, conditional } = labReview(tools, mode, selectedSources)
  const study = investigation === 'study' || investigation === 'screen'
  const web = tools.find((t) => t.name === WEB)
  const webOn = selectedSources.includes(WEB)
  const mandatory = mode === 'investigation' || required.length > 0
  const Icon = modes[mode].icon
  useLayoutEffect(() => {
    const anchor = menu.current
    const home = anchor?.closest('.home')
    const popup = anchor?.querySelector<HTMLElement>('.mode-menu')
    if (!open || !anchor || !home || !popup) return
    const position = () => {
      const bounds = home.getBoundingClientRect()
      const button = anchor.getBoundingClientRect()
      const above = button.top - bounds.top - 18
      const below = bounds.bottom - button.bottom - 18
      const down = above < popup.scrollHeight && below > above
      popup.style.bottom = down ? 'auto' : '46px'
      popup.style.top = down ? '46px' : 'auto'
      popup.style.maxHeight = Math.min(360, down ? below : above) + 'px'
    }
    position()
    window.addEventListener('resize', position)
    home.addEventListener('scroll', position)
    return () => {
      window.removeEventListener('resize', position)
      home.removeEventListener('scroll', position)
    }
  }, [open])
  useEffect(() => {
    const el = input.current!
    el.style.height = 'auto'
    el.style.height = Math.min(200, el.scrollHeight) + 'px'
  }, [input, text])
  useEffect(() => {
    const outside = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', esc)
    }
  }, [])
  async function attach(f?: File) {
    if (!f) return
    if (/\.(csv|tsv|h5ad)$/i.test(f.name)) {
      startData(f)
      return
    }
    setParsing(true)
    try {
      const result = await readDocument(f)
      if (!picker.current) return
      setFile(result)
      if (!text.trim() && /\.pdf$/i.test(result.name)) setMode('chat')
      input.current?.focus()
    } catch (e) {
      report((e as Error).message)
    } finally {
      setParsing(false)
    }
  }
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy && !parsing && text.trim()) send()
      }}
    >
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
      {parsing && <small role="status">Reading file locally…</small>}
      {file && (
        <div className="file">
          <FileText />
          {file.name}
          {file.name.toLowerCase().endsWith('.pdf') && (
            <small>
              {file.text.includes('Remaining text omitted.') ? 'Excerpt only · ' : ''}
              {file.text.length.toLocaleString()} characters
            </small>
          )}
          <button type="button" title="Remove file" onClick={() => setFile(null)}>
            <X />
          </button>
        </div>
      )}
      <textarea
        ref={input}
        value={text}
        rows={2}
        maxLength={6000}
        aria-label="Ask Solvio"
        placeholder="Ask a biomedical question or describe your research…"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            if (!busy && !parsing && text.trim()) send()
          }
        }}
      />
      <div className="compose-actions">
        <input
          type="file"
          hidden
          ref={picker}
          accept={anndataPilot ? fileTypes + ',.h5ad' : fileTypes}
          onChange={(e) => {
            attach(e.target.files?.[0])
            e.target.value = ''
          }}
        />
        <button
          type="button"
          className="attach"
          title={
            anndataPilot
              ? 'Attach a public document, table or AnnData file'
              : 'Attach a public PDF, text, Markdown, CSV or TSV'
          }
          disabled={parsing}
          onClick={() => picker.current?.click()}
        >
          <Plus size={20} />
        </button>
        <button
          type="button"
          className="source-button data-trigger"
          disabled={busy || parsing || !!file}
          title="Analyze a table in chat"
          onClick={() => startData()}
        >
          <Table2 size={17} />
          <span>Data</span>
        </button>
        <button
          type="button"
          className="source-button"
          title="Research skills"
          aria-label="Research skills"
          disabled={busy || parsing || !!file}
          onClick={openSkills}
        >
          <ListChecks size={17} />
          <span>Skills</span>
        </button>
        {privateMode ? (
          <span className="mode fixed-mode">
            <Library size={16} />
            {privateMode}
          </span>
        ) : (
          <div ref={menu} className="menu-anchor">
            <button
              type="button"
              className="mode"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              <Icon size={17} />
              {modes[mode].label}
              <ChevronDown size={14} />
            </button>
            {open && (
              <div className="mode-menu">
                {(Object.keys(modes) as Mode[]).filter(available).map((m) => {
                  const item = modes[m]
                  return (
                    <button
                      type="button"
                      key={m}
                      onClick={() => {
                        setMode(m)
                        setOpen(false)
                        input.current?.focus()
                      }}
                    >
                      <item.icon size={18} />
                      <span>
                        {item.label}
                        <small>
                          {m === 'papers' ? item.detail + ' via ' + pubmed : item.detail}
                        </small>
                      </span>
                      {m === mode && <Check size={16} />}
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        )}
        {!privateMode && (mode === 'research' || mode === 'deep') && (
          <button
            className="source-button"
            title="Choose research sources"
            type="button"
            onClick={chooseSources}
          >
            <Database size={16} />
            <span>Sources</span>
            {selectedSources.length || null}
          </button>
        )}
        {!privateMode && (mode === 'research' || mode === 'deep') && web && (
          <button
            type="button"
            className="source-button web-toggle"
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
            <span>Web {webOn ? 'on' : 'off'}</span>
          </button>
        )}
        {!privateMode && mode !== 'chat' && !mandatory && (
          <button
            type="button"
            title="Review plan before public search"
            aria-label="Review plan before public search"
            disabled={busy}
            aria-pressed={reviewSearch}
            className="source-button"
            onClick={() => setReviewSearch(!reviewSearch)}
          >
            <ClipboardCheck size={16} />
            <span>Review plan</span>
          </button>
        )}
        {busy ? (
          <button key="stop" className="send" type="button" title="Stop generating" onClick={stop}>
            <Square size={15} fill="currentColor" />
          </button>
        ) : (
          <button
            key="send"
            className="send"
            type="submit"
            title={dismissDataset ? 'Review public datasets' : 'Send message'}
            disabled={!text.trim() || parsing}
          >
            <ArrowUp size={22} strokeWidth={2.3} />
          </button>
        )}
      </div>
      {!privateMode && !busy && mode === 'investigation' && (
        <div className="investigation-kind" role="group" aria-label="Investigation type">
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
            aria-pressed={investigation === 'adaptive'}
            onClick={() => setInvestigation('adaptive')}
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
      {(reviewSearch || mandatory || conditional) && !busy && !privateMode && mode !== 'chat' && (
        <p className="review-hint">
          {mode === 'investigation'
            ? investigation === 'screen'
              ? 'Approve the searches, then choose up to five abstracts to compare. Up to four model calls.'
              : study
                ? 'Review 2–3 PubMed searches before extracting passages from up to five abstracts, comparing findings and checking citations. Up to four model calls.'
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
  )
}
