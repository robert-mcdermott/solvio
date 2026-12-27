import { asksPlanner, planningGoal } from './computationalPlan'
import { asksForCode } from './generatedCode'
import { asksForSteps } from './taskSteps'
import { ArrowUp, Paperclip, Plus, X } from 'lucide-react'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { chatCalculationGoal, needsValidationFile } from './chatCalculation'
import { addTables, MAX_TABLES, removeTable, tableTypes, type TableDraft } from './tableFiles'
import { reading } from './workbook'

function HowRead({ file }: { file: File }) {
  const found = reading(file)
  if (!found) return null
  return (
    <>
      {found.warnings.map((w) => (
        <small key={w} className="table-warning">
          {w}
        </small>
      ))}
      {found.notes.length > 0 && (
        <details>
          <summary>How this sheet was read</summary>
          <ul>
            {found.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}

// File-first requests wait for Send. After a goal has been submitted, the
// explicitly labelled file picker can supply the last missing input.
export function TableComposer({
  draft,
  change,
  text,
  edit,
  input,
  attach,
  run,
  review,
  close,
  busy,
  code,
  several,
}: {
  draft: TableDraft
  change: (draft: TableDraft) => void
  text: string
  edit: (q: string) => void
  input: RefObject<HTMLTextAreaElement | null>
  // Reads the files in this browser. Undefined if they could not be read.
  attach: (files: File[]) => Promise<TableDraft | undefined>
  run: (source: File, validation?: File, more?: File[]) => Promise<void>
  review: () => void
  close: () => void
  busy: boolean
  // Solvio can offer to write a program for questions its own methods don't cover.
  code: boolean
  // A program can read more than one table.
  several: boolean
}) {
  const picker = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const el = input.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(200, el.scrollHeight) + 'px'
  }, [input, text])
  const [error, fail] = useState('')
  const { tables = [], spare = [], left = [], opening } = draft
  const [source, ...others] = tables
  const direct = chatCalculationGoal(text) || planningGoal(text)
  const external = !!direct && needsValidationFile(text)
  // The second of two tables tests a model that the first one trains.
  const validation = external && others.length === 1 ? others[0] : undefined
  const missing = !source || (external && !others.length)
  const steps = code && !external && (!!draft.steps || asksForSteps(text))
  const requested = (direct || steps) && draft.submitted === text.trim() && !!draft.submitted
  const limit = several ? MAX_TABLES : external ? 2 : 1
  const working = busy || !!opening
  async function calculate([first, ...rest]: File[]) {
    fail('')
    try {
      if (external && rest.length === 1) await run(first, rest[0])
      else await run(first, undefined, rest)
    } catch (err) {
      fail((err as Error).message)
    }
  }
  function submit() {
    if (working || !text.trim()) return
    if (missing) {
      change({ ...draft, submitted: text.trim() })
      return
    }
    void calculate(tables)
  }
  async function choose(files: File[]) {
    if (!files.length) return
    fail('')
    const next = await attach(files)
    if (!next?.tables?.length) return
    const complete = !external || next.tables.length > 1
    // One choice of two tables doesn't say which of them trains the model.
    if (requested && missing && complete && (!external || source) && !next.spare?.length) void calculate(next.tables)
    else input.current?.focus()
  }
  const label = !source
    ? external
      ? 'Choose training table'
      : 'Choose CSV, TSV or Excel'
    : external && missing
      ? 'Choose independent validation table'
      : 'Add a table'
  const role = (i: number) => (!external || others.length > 1 ? '' : i ? 'Validation · ' : 'Training · ')
  return (
    <form
      className="composer table-composer"
      aria-label="Analyze a table in chat"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      {!source && (
        <div className="row">
          <strong>
            {draft.steps ? 'Research a public table in several steps' : 'Attach a public table'}
          </strong>
          <button className="icon" type="button" title="Remove table request" disabled={working} onClick={close}>
            <X size={16} />
          </button>
        </div>
      )}
      {tables.map((file, i) => (
        <div key={i + file.name} className="table-file">
          <div className="row">
            <span>
              <strong>{role(i) + (reading(file)?.sheet ?? file.name)}</strong>{' '}
              {reading(file) && (
                <small>
                  {reading(file)!.workbook} · {reading(file)!.size}
                </small>
              )}
            </span>
            <button
              className="icon"
              type="button"
              title={
                tables.length === 1 && !spare.length
                  ? 'Remove table request'
                  : validation && i
                    ? 'Remove validation table'
                    : 'Remove ' + file.name
              }
              disabled={working}
              onClick={() => {
                fail('')
                if (tables.length === 1 && !spare.length) close()
                else change({ ...removeTable(draft, file, !!reading(file)), submitted: undefined })
              }}
            >
              <X size={16} />
            </button>
          </div>
          <HowRead file={file} />
        </div>
      ))}
      {opening && <small role="status">Reading {opening}…</small>}
      {spare.length > 0 && (
        <div className="table-spare">
          <small>
            {tables.length >= limit && tables.length > 0
              ? 'Also found. Remove a table to use one of these instead.'
              : tables.length > 0
                ? 'Also found, and not part of this question:'
                : 'Choose what to use:'}
          </small>
          {spare.map((file, i) => (
            <button
              key={i + file.name}
              type="button"
              className="subtle"
              disabled={working || (tables.length >= limit && tables.length > 0)}
              onClick={() =>
                change({
                  ...addTables({ ...draft, spare: spare.filter((f) => f !== file) }, { tables: [file], left: [] }, limit),
                  submitted: undefined,
                })
              }
            >
              <Plus size={14} /> {reading(file)?.sheet ?? file.name}
            </button>
          ))}
        </div>
      )}
      {left.length > 0 && <small>Not read: {left.join(', ')}.</small>}
      <textarea
        ref={input}
        aria-label={source ? 'Ask about this table' : 'Ask Solvio'}
        placeholder="What would you like to find out?"
        rows={2}
        maxLength={6000}
        value={text}
        disabled={busy}
        onChange={(e) => {
          edit(e.target.value)
          fail('')
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            submit()
          }
        }}
      />
      {direct && !steps && !external && !/longitudinal|mixed|repeated|visits?|trajector/i.test(text) && (
        <small>Use independent rows. Check the study design before interpreting estimates.</small>
      )}
      {external && (
        <small>
          Use separate participants, matching units and consistent coding. The first table trains
          the model.{' '}
          {validation && (
            <button
              className="link"
              type="button"
              disabled={working}
              onClick={() => change({ ...draft, tables: [validation, source], submitted: undefined })}
            >
              Swap the tables
            </button>
          )}
        </small>
      )}
      <small>
        Public tables only.{' '}
        {steps
          ? 'Send to review the work before anything runs. Nothing leaves this browser until you approve.'
          : (code && (!direct || asksForCode(text))) || (several && others.length > 0 && !validation)
          ? 'Send to review before a model writes code for this question. Nothing leaves this browser until you approve.'
          : (asksPlanner(text) || (planningGoal(text) && !chatCalculationGoal(text)))
          ? 'Send to review the question and eligible column names before model planning. Calculations stay in this browser.'
          : text.trim() && !direct
          ? 'Send to review the analysis locally.'
          : 'Calculations run in this browser. Chat saves your question, settings, result and plot, including plotted values. No model call.'}
      </small>
      {error && <p role="alert">{error}</p>}
      {busy && <small role="status">Calculating and saving in chat…</small>}
      <div className="compose-actions">
        {(missing || tables.length < limit) && (
          <>
            <input
              hidden
              ref={picker}
              type="file"
              multiple={limit > 1}
              aria-label={!source ? 'Planned analysis table' : external && missing ? 'Validation table' : 'Another table'}
              accept={tableTypes}
              disabled={working}
              onChange={(e) => {
                const files = [...(e.currentTarget.files ?? [])]
                e.currentTarget.value = ''
                void choose(files)
              }}
            />
            <button
              className={missing ? 'subtle' : 'link'}
              type="button"
              disabled={working}
              onClick={() => picker.current?.click()}
            >
              <Paperclip size={15} /> {label}
              {requested && missing && (!external || source) ? (steps ? ' and continue' : ' and analyze') : ''}
            </button>
          </>
        )}
        {others.length === 0 && (
          <button className="link" type="button" onClick={review} disabled={working}>
            Review settings
          </button>
        )}
        {!missing && (
          <button
            className="send"
            type="submit"
            title="Send message"
            disabled={working || !text.trim()}
          >
            <ArrowUp size={22} />
          </button>
        )}
      </div>
    </form>
  )
}
