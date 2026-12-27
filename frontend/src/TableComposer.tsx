import { asksPlanner, planningGoal } from './computationalPlan'
import { asksForCode } from './generatedCode'
import { asksForSteps } from './taskSteps'
import { ArrowUp, Paperclip, X } from 'lucide-react'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { chatCalculationGoal, needsValidationFile } from './chatCalculation'

export type TableDraft = {
  source?: File
  validation?: File
  submitted?: string
  // The researcher chose to work in several steps.
  steps?: boolean
}

// File-first requests wait for Send. After a goal has been submitted, the
// explicitly labelled file picker can supply the last missing input.
export function TableComposer({
  draft,
  change,
  text,
  edit,
  input,
  run,
  review,
  close,
  busy,
  code,
}: {
  draft: TableDraft
  change: (draft: TableDraft) => void
  text: string
  edit: (q: string) => void
  input: RefObject<HTMLTextAreaElement | null>
  run: (source: File, validation?: File) => Promise<void>
  review: () => void
  close: () => void
  busy: boolean
  // Solvio can offer to write a program for questions its own methods don't cover.
  code: boolean
}) {
  const picker = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const el = input.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(200, el.scrollHeight) + 'px'
  }, [input, text])
  const [error, fail] = useState('')
  const { source, validation } = draft
  const direct = chatCalculationGoal(text) || planningGoal(text)
  const external = direct && needsValidationFile(text)
  const missing = !source || (external && !validation)
  const steps = code && !external && (!!draft.steps || asksForSteps(text))
  const requested = (direct || steps) && draft.submitted === text.trim() && !!draft.submitted
  async function calculate(file: File, second?: File) {
    fail('')
    try {
      await run(file, second)
    } catch (err) {
      fail((err as Error).message)
    }
  }
  function submit() {
    if (busy || !text.trim() || (validation && !external)) return
    if (missing) {
      change({ ...draft, submitted: text.trim() })
      return
    }
    if (source) void calculate(source, validation)
  }
  const choose = source
    ? 'Choose independent validation table'
    : external
      ? 'Choose training table'
      : 'Choose CSV or TSV'
  return (
    <form
      className="composer table-composer"
      aria-label="Analyze a table in chat"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="row">
        <strong>
          {source
            ? (external ? 'Training · ' : '') + source.name
            : draft.steps
              ? 'Research a public table in several steps'
              : 'Attach a public table'}
        </strong>
        <button
          className="icon"
          type="button"
          title="Remove table request"
          disabled={busy}
          onClick={close}
        >
          <X size={16} />
        </button>
      </div>
      {validation && (
        <div className="row">
          <strong>Validation · {validation.name}</strong>
          <button
            className="icon"
            type="button"
            title="Remove validation table"
            disabled={busy}
            onClick={() => {
              change({ ...draft, validation: undefined })
              fail('')
            }}
          >
            <X size={16} />
          </button>
        </div>
      )}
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
          the model.
        </small>
      )}
      {validation && !external && (
        <small role="alert">
          Remove the validation file or ask to validate the model on a second cohort.
        </small>
      )}
      <small>
        Public tables only.{' '}
        {steps
          ? 'Send to review the work before anything runs. Nothing leaves this browser until you approve.'
          : code && (!direct || asksForCode(text))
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
        {missing && (
          <>
            <input
              hidden
              ref={picker}
              type="file"
              aria-label={source ? 'Validation table' : 'Planned analysis table'}
              accept=".csv,.tsv"
              disabled={busy}
              onChange={(e) => {
                const file = e.currentTarget.files?.[0]
                e.currentTarget.value = ''
                if (!file) return
                fail('')
                const next = source ? { source, validation: file } : { source: file }
                change({
                  ...next,
                  steps: draft.steps,
                  submitted: requested && !source && external ? text.trim() : undefined,
                })
                if (requested && (!external || source)) void calculate(next.source, next.validation)
                else input.current?.focus()
              }}
            />
            <button
              className="subtle"
              type="button"
              disabled={busy}
              onClick={() => picker.current?.click()}
            >
              <Paperclip size={15} /> {choose}
              {requested && (!external || source) ? (steps ? ' and continue' : ' and analyze') : ''}
            </button>
          </>
        )}
        <button className="link" type="button" onClick={review} disabled={busy}>
          Review settings
        </button>
        {!missing && (
          <button
            className="send"
            type="submit"
            title="Send message"
            disabled={busy || !text.trim() || !!(validation && !external)}
          >
            <ArrowUp size={22} />
          </button>
        )}
      </div>
    </form>
  )
}
