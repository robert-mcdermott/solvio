import { useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { ArrowUp, Check, ChevronDown, FileText, Plus, Square, X } from 'lucide-react'
import type { Attachment, Mode } from './api'
import { modes } from './prompts'

export function Composer({
  input,
  text,
  setText,
  mode,
  setMode,
  file,
  setFile,
  busy,
  send,
  stop,
  report,
}: {
  input: RefObject<HTMLTextAreaElement | null>
  text: string
  setText: (t: string) => void
  mode: Mode
  setMode: (m: Mode) => void
  file: Attachment | null
  setFile: (a: Attachment | null) => void
  busy: boolean
  send: () => void
  stop: () => void
  report: (s: string) => void
}) {
  const picker = useRef<HTMLInputElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const Icon = modes[mode].icon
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
    if (!/\.(txt|md|csv|tsv)$/i.test(f.name) || f.size > 160000 || f.name.length > 160)
      return report('Choose a small public TXT, MD, CSV or TSV file.')
    const content = await f.text()
    if (!content.trim() || content.includes('\0') || content.length > 40000)
      return report('Use a plain text file with up to 40,000 characters.')
    setFile({ name: f.name, text: content })
    input.current?.focus()
  }
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault()
        if (!busy && text.trim()) send()
      }}
    >
      {file && (
        <div className="file">
          <FileText />
          {file.name}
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
            if (!busy && text.trim()) send()
          }
        }}
      />
      <div className="compose-actions">
        <input
          type="file"
          hidden
          ref={picker}
          accept=".txt,.md,.csv,.tsv"
          onChange={(e) => {
            attach(e.target.files?.[0])
            e.target.value = ''
          }}
        />
        <button
          type="button"
          className="attach"
          title="Attach public text, Markdown, CSV or TSV"
          onClick={() => picker.current?.click()}
        >
          <Plus size={20} />
        </button>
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
              {(Object.keys(modes) as Mode[]).map((m) => {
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
                      <small>{item.detail}</small>
                    </span>
                    {m === mode && <Check size={16} />}
                  </button>
                )
              })}
            </div>
          )}
        </div>
        {busy ? (
          <button key="stop" className="send" type="button" title="Stop generating" onClick={stop}>
            <Square size={15} fill="currentColor" />
          </button>
        ) : (
          <button
            key="send"
            className="send"
            type="submit"
            title="Send message"
            disabled={!text.trim()}
          >
            <ArrowUp size={22} strokeWidth={2.3} />
          </button>
        )}
      </div>
    </form>
  )
}
