import { useState } from 'react'
import { Check, Cloud, Monitor } from 'lucide-react'
import { healthLabel, transferLabel, type ResearchModel, type Reviewer, type Tool } from './api'

export const providerNames: Record<string, string> = {
  ollama: 'Ollama',
  anthropic: 'Anthropic',
  openai: 'OpenAI compatible',
  bedrock: 'AWS Bedrock',
}
export const effortName = (level: string) =>
  level === 'xhigh' ? 'Extra high' : level.slice(0, 1).toUpperCase() + level.slice(1)

export function ModelPicker({
  models,
  current,
  reasoning,
  apply,
}: {
  models: ResearchModel[]
  current: ResearchModel
  reasoning: string
  apply: (id: string, level: string) => void
}) {
  const [model, select] = useState(current)
  const [level, setLevel] = useState(reasoning)
  return (
    <div className="stack">
      <div className="options">
        {models.map((m) => (
          <button
            key={m.id}
            aria-pressed={m.id === model.id}
            onClick={() => {
              select(m)
              if (m.id !== model.id) setLevel('default')
            }}
          >
            {m.cloud ? <Cloud /> : <Monitor />}
            <span>
              {m.model}
              <small>
                {providerNames[m.provider]} · {m.cloud ? 'Remote inference' : 'Local endpoint'} ·{' '}
                {m.id}
              </small>
            </span>
            {m.id === model.id && <Check />}
          </button>
        ))}
      </div>
      {!!model.levels.length && (
        <fieldset className="effort">
          <legend>Answer reasoning</legend>
          {['default', ...model.levels].map((value) => (
            <button key={value} aria-pressed={value === level} onClick={() => setLevel(value)}>
              {effortName(value)}
            </button>
          ))}
          <small>
            Higher effort can take more time and cost more. Default uses the model’s own setting.
          </small>
        </fieldset>
      )}
      <small>
        The selected model receives your question, attachments, retrieved records and recent turns
        from the same model route. Switching routes keeps their chat contexts separate.
      </small>
      <button className="primary" onClick={() => apply(model.id, level)}>
        Use model
      </button>
    </div>
  )
}

export function ReviewerPicker({
  models,
  answer,
  choice,
  change,
}: {
  models: ResearchModel[]
  answer?: ResearchModel
  choice?: Reviewer
  change: (value?: Reviewer) => void
}) {
  const model = choice
    ? models.find((m) => m.id === choice.route && m.version === choice.version)
    : answer
  const level = choice?.reasoning ?? (answer?.levels.includes('off') ? 'off' : 'default')
  const valid = model && (level === 'default' || model.levels.includes(level))
  function choose(m: ResearchModel, reasoning: string) {
    change({ route: m.id, version: m.version, provider: m.provider, model: m.model, reasoning })
  }
  return (
    <div className="reviewer-picker">
      <label>
        Citation reviewer
        <select
          value={valid ? model.id : ''}
          onChange={(e) => {
            const next = models.find((m) => m.id === e.target.value)
            if (next) choose(next, next.levels.includes('off') ? 'off' : 'default')
          }}
        >
          {!valid && (
            <option disabled value="">
              Select again
            </option>
          )}
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.id === answer?.id ? 'Answer model' : m.model + ' · ' + m.id}
            </option>
          ))}
        </select>
      </label>
      {valid && model.levels.length > 0 && (
        <label>
          Reviewer reasoning
          <select value={level} onChange={(e) => choose(model, e.target.value)}>
            {['default', ...model.levels].map((v) => (
              <option key={v} value={v}>
                {effortName(v)}
              </option>
            ))}
          </select>
        </label>
      )}
      {choice && answer && (
        <button type="button" className="link" onClick={() => change()}>
          Reset
        </button>
      )}
      {!valid ? (
        <small role="alert">Reviewer settings changed. Select an available reviewer.</small>
      ) : (
        model.id !== answer?.id && (
          <small>
            {providerNames[model.provider]} · {model.cloud ? 'Remote inference' : 'Local endpoint'}{' '}
            · For this question, the reviewer receives cited claims and source excerpts. Claims may
            include details from your chat or files. Approving an investigation with revision checks
            also allows review of the question and revised answer. Reviewer rates apply.
          </small>
        )
      )}
    </div>
  )
}

export function SourcePicker({
  tools,
  selected,
  apply,
}: {
  tools: Tool[]
  selected: string[]
  apply: (sources: string[]) => void
}) {
  const automatic = tools.some((t) => t.name === 'PubMed')
  const [names, set] = useState(selected.filter((name) => tools.some((t) => t.name === name)))
  return (
    <>
      <p>
        Choose up to five sources. Searches send generated terms and public record IDs to the
        selected services.{' '}
        {automatic && !names.length &&
          'For counts or lists, Solvio can suggest a database and let you review the filters before searching. '}
        {names.includes('Web search') &&
          'Web searches send generated terms to the configured provider. Solvio reads unverified snippets. Open the links to check the original pages.'}
      </p>
      <div className="row">
        <button className="link" onClick={() => set([])}>
          {automatic ? 'Reset to automatic' : 'Clear selection'}
        </button>
        <small>
          {names.length ? names.length + ' of 5' : automatic ? 'Automatic' : 'Select a source'}
        </small>
      </div>
      <div className="options source-choices">
        {tools.map((t) => {
          const on = names.includes(t.name)
          return (
            <button
              key={t.name}
              disabled={!on && names.length === 5}
              aria-pressed={on}
              onClick={() => set(on ? names.filter((n) => n !== t.name) : [...names, t.name])}
            >
              <span>
                {t.name}
                <small>
                  {t.description}
                  {t.reviewRequired && ' · Review required'}
                </small>
                {t.destination && (
                  <small className="search-destination">
                    {(t.recipientSearch || t.registrySearch || t.publicationSearch) && 'Topics · '}
                    {transferLabel(t)}
                  </small>
                )}
                {t.publicationSearch && (
                  <small className="search-destination">
                    PubMed inventory · {transferLabel(t.publicationSearch)}
                  </small>
                )}
                {t.registrySearch && (
                  <small className="search-destination">
                    Registry inventory · {transferLabel(t.registrySearch)}
                  </small>
                )}
                {t.recipientSearch && (
                  <small className="search-destination">
                    Recipient only · {transferLabel(t.recipientSearch)}
                  </small>
                )}
                {t.health && <small>{healthLabel(t.health)}</small>}
              </span>
              {on && <Check />}
            </button>
          )
        })}
      </div>
      <button
        className="primary"
        disabled={!automatic && !names.length}
        onClick={() => apply(names)}
      >
        {names.length || !automatic ? 'Apply sources' : 'Use automatic selection'}
      </button>
    </>
  )
}
