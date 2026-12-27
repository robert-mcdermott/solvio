import { useState } from 'react'
import type { ResearchModel } from './api'
import { fileSize, type CodeLanguage } from './generatedCode'
import { quoted } from './requestMatch'

export type CodeRequest = {
  question: string
  language: CodeLanguage
  files: { name: string; size: number; file?: File; version?: string }[]
  // Words that no built-in method covers.
  parts: string[]
  // Why the built-in analysis stopped, if it did.
  reason?: string
  project?: string
  // An earlier generated analysis to change or repeat.
  parent?: { id: string; question: string; answered: boolean }
}

export type CodeOptions = { language: CodeLanguage; check: boolean; second?: ResearchModel }

// One approval covers the whole question, including corrections.
export function CodeOffer({
  offer,
  model,
  models,
  worker,
  busy,
  status,
  run,
  cancel,
}: {
  offer: CodeRequest
  model: ResearchModel
  models: ResearchModel[]
  worker: { online: boolean; seconds: number }
  busy: boolean
  status: string
  run: (question: string, options: CodeOptions) => void
  cancel: () => void
}) {
  const [question, edit] = useState(offer.question)
  const [language, choose] = useState(offer.language)
  const [check, setCheck] = useState(true)
  const [other, setOther] = useState('')
  const second = check ? models.find((m) => m.id === other) : undefined
  const parent = offer.parent
  const one = offer.files.length === 1
  return (
    <form
      className="task-plan"
      aria-label="Write code for this question"
      onSubmit={(e) => {
        e.preventDefault()
        if (question.trim()) run(question.trim(), { language, check, second })
      }}
    >
      <strong>
        {parent?.answered ? 'Change this analysis' : 'Write code for this question'}
      </strong>
      {parent ? (
        <>
          {parent.answered && <p>Starting from · {parent.question}</p>}
          <textarea
            autoFocus
            rows={2}
            maxLength={6000}
            aria-label={parent.answered ? 'What should change?' : 'Question'}
            placeholder="What should change? For example, women only"
            value={question}
            disabled={busy}
            onChange={(e) => edit(e.target.value)}
          />
        </>
      ) : (
        <p>{question}</p>
      )}
      {offer.reason && <p role="status">The built-in analysis can’t answer this. {offer.reason}</p>}
      {offer.parts.length > 0 && <p>The program must cover {quoted(offer.parts)}.</p>}
      <p>
        {model.model} writes a program for {one ? 'your file' : 'your files'} and Solvio runs it on a
        worker server, in a container with no network. If the program fails or a check doesn’t
        pass, the model corrects it. The limit is 4 runs of{' '}
        {Math.round(worker.seconds / 60)} minutes each.
      </p>
      <p>
        <strong>Public data only.</strong> {offer.files.map((f) => f.name + ' (' + fileSize(f.size) + ')').join(', ')}{' '}
        {one ? 'goes' : 'go'} to the server and the worker. {second ? 'Both models receive' : 'The model receives'}{' '}
        your question, the column names and types, and whatever the program prints or reports, which can include
        values from {one ? 'the file' : 'the files'}.
      </p>
      {!worker.online && (
        <p role="alert">
          No worker is connected right now. The question will wait for up to 30 minutes.
        </p>
      )}
      <label className="code-check">
        <input
          type="checkbox"
          checked={check}
          disabled={busy}
          onChange={(e) => setCheck(e.target.checked)}
        />
        <span>
          <strong>Check the answer</strong> · Solvio runs the program again, tries it on copies with
          a shuffled outcome, and compares it with a second program written without seeing the
          first. You can read the answer while these run. They take up to 4 more runs and usually a
          minute or two.
        </span>
      </label>
      {check && models.length > 1 && (
        <label className="code-language">
          Second program by{' '}
          <select value={other} disabled={busy} onChange={(e) => setOther(e.target.value)}>
            <option value="">{model.model}, in a separate request</option>
            {models
              .filter((m) => m.id !== model.id)
              .map((m) => (
                <option key={m.id} value={m.id}>
                  {m.model}
                </option>
              ))}
          </select>
        </label>
      )}
      <label className="code-language">
        Language{' '}
        <select
          value={language}
          disabled={busy}
          onChange={(e) => choose(e.target.value as CodeLanguage)}
        >
          <option value="auto">Whichever suits</option>
          <option value="python">Python</option>
          <option value="r">R</option>
        </select>
      </label>
      {busy ? (
        <p role="status">{status || 'Sending…'}</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!question.trim()}>
            Write and run code
          </button>
          <button className="link" type="button" onClick={cancel}>
            {parent ? 'Cancel' : 'Edit question'}
          </button>
        </div>
      )}
    </form>
  )
}
