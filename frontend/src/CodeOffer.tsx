import { useEffect, useRef, useState } from 'react'
import { api, labId, type ResearchModel } from './api'
import { MAX_ASK, otherFiles } from './fileSpaces'
import type { Inventory } from './libraryInput'
import { fileSize, type CodeLanguage, type CodeWorker } from './generatedCode'
import { isCells, isKept, keptProblem } from './tableFiles'
import { SampleGroups, useGroups, type StudyRequest } from './SampleGroups'
import { confirmedOf, wishOf } from './studyGroups'
import { WorkerStatus } from './WorkerStatus'
import { quoted } from './requestMatch'

export type CodeRequest = {
  question: string
  language: CodeLanguage
  // study is the number of the public study that a table was saved from, or nothing if it isn't one.
  files: { name: string; size: number; file?: File; version?: string; study?: string }[]
  // Words that no built-in method covers.
  parts: string[]
  // Why the built-in analysis stopped, if it did.
  reason?: string
  project?: string
  // Preselect several steps for an open question.
  steps?: boolean
  // Run one of Solvio's own methods in the browser instead, where one may fit.
  builtIn?: () => void
  // An earlier generated analysis to change or repeat.
  parent?: { id: string; question: string; answered: boolean }
}

export type CodeOptions = {
  language: CodeLanguage
  check: boolean
  second?: ResearchModel
  // Use the project's instructions and, for several steps, its earlier answers.
  remember: boolean
  // The samples of a public study as they were confirmed, or the choice to go on without that.
  groups?: ReturnType<typeof confirmedOf>
  unconfirmed?: boolean
  // Work through several steps instead of one analysis.
  steps?: { literature: boolean; databases: boolean; review: boolean; suggest: boolean }
}

const listed = (names: string[]) =>
  names.length < 2 ? names.join() : names.slice(0, -1).join(', ') + ' and ' + names.at(-1)

// One approval covers the whole question, including corrections.
export function CodeOffer({
  offer,
  study,
  reasoning,
  model,
  models,
  worker,
  refresh,
  searches,
  busy,
  status,
  run,
  renew,
  cancel,
}: {
  offer: CodeRequest
  // Set if a file comes from a public study. Its samples are confirmed before anything runs.
  study?: StudyRequest
  reasoning: string
  model: ResearchModel
  models: ResearchModel[]
  worker: { online: boolean; workers: CodeWorker[]; seconds: number; space: number; cells: number }
  refresh: () => Promise<unknown>
  // The public databases that a task may search in this workspace.
  searches: string[]
  busy: boolean
  status: string
  run: (question: string, options: CodeOptions) => void
  // Uses newer versions of the files.
  renew: (files: CodeRequest['files']) => void
  cancel: () => void
}) {
  const [question, edit] = useState(offer.question)
  const [language, choose] = useState(offer.language)
  const [check, setCheck] = useState(true)
  const [other, setOther] = useState('')
  const [several, setSeveral] = useState(!!offer.steps)
  const [search, setSearch] = useState(true)
  const [review, setReview] = useState(false)
  const [remember, setRemember] = useState(true)
  // Whether the planner may ask for other saved files, and how many there are.
  const [suggest, setSuggest] = useState(true)
  const [others, setOthers] = useState(0)
  useEffect(() => {
    if (!several || offer.files.length >= MAX_ASK) return
    let live = true
    api<Inventory>('files')
      .then((d) => live && setOthers(otherFiles(d, offer.project, offer.files.map((f) => f.version)).length))
      // Without the list, the task uses the attached files.
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [several])
  const second = check ? models.find((m) => m.id === other) : undefined
  const parent = offer.parent
  const groups = useGroups(study, { route: model.id, reasoning, modelVersion: model.version, name: model.model })
  const asked = question.trim()
  // A change to an earlier answer starts from the groups that it used.
  const before = study?.earlier
  const whole = parent?.answered ? (before?.question ?? parent.question) + '\n\nThe change: ' + asked : asked
  function chooseSamples(withoutGenes = false) {
    groups.skip(false)
    const same = before?.question === asked
    void groups.send(
      {
        question: whole,
        rules: before?.rules,
        comment: !before || same ? undefined : parent?.answered ? wishOf(asked) : 'Choose the samples that this question needs.',
        withoutGenes,
      },
      asked,
    )
  }
  const begun = useRef(false)
  useEffect(() => {
    if (!study || !asked || begun.current) return
    begun.current = true
    chooseSamples()
  }, [])
  // The study was saved again with more genes.
  const versions = study?.files.join() ?? ''
  const read = useRef(versions)
  useEffect(() => {
    if (!versions || read.current === versions) return
    read.current = versions
    chooseSamples()
  }, [versions])
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])
  async function newer(saved: { file: string; name: string }[]) {
    const { files } = await api<Inventory>('files')
    // Another chat can be open by now.
    if (!live.current) return
    const next = offer.files.map((f) => {
      const file = f.version && files.find((x) => x.name === f.name && saved.some((s) => s.file === x.id))
      return file ? { ...f, version: file.versions[0].id, size: file.versions[0].size } : f
    })
    // A gene without any value changes no table. The answer then says so.
    if (next.every((f, i) => f.version === offer.files[i].version)) chooseSamples()
    else renew(next)
  }
  // The question changed since the samples were chosen, or they were never chosen.
  const unchosen =
    !!study && !!asked && !groups.work && !groups.skipped && groups.asked !== asked &&
    !(groups.problem && groups.failed === asked)
  const settled = groups.settled(asked)
  const confirmed = settled && !groups.skipped && groups.card
  const start = review ? 'Plan the steps' : 'Start research'
  const files = [...offer.files, ...(groups.card?.add ?? [])]
  const one = files.length === 1
  const kept = files.filter(isKept)
  const cells = files.some((f) => isCells(f.name))
  const noRoom = keptProblem(files, worker)
  // A change to one analysis stays one analysis.
  const choice = !parent?.answered
  return (
    <form
      className="task-plan"
      aria-label={several ? 'Research this question' : 'Write code for this question'}
      onSubmit={(e) => {
        e.preventDefault()
        if (unchosen) return chooseSamples()
        if (asked && settled)
          run(asked, {
            ...(groups.skipped ? { unconfirmed: true } : confirmed && { groups: confirmedOf(confirmed) }),
            language,
            check,
            second,
            remember,
            steps: several
              ? {
                  literature: search && searches.includes('PubMed'),
                  databases: search && searches.some((s) => s !== 'PubMed'),
                  review,
                  suggest: suggest && others > 0,
                }
              : undefined,
          })
      }}
    >
      <strong>
        {parent?.answered
          ? 'Change this analysis'
          : several
            ? 'Research this question'
            : 'Write code for this question'}
      </strong>
      {parent ? (
        <>
          {parent.answered && <p>Starting from · {parent.question}</p>}
          <textarea
            autoFocus
            rows={2}
            maxLength={6000}
            aria-label={parent.answered ? 'What should change?' : 'Question'}
            placeholder={
              parent.answered
                ? 'What should change? For example, women only'
                : 'What do you want to find out?'
            }
            value={question}
            disabled={busy}
            onChange={(e) => edit(e.target.value)}
          />
        </>
      ) : (
        <p>{question}</p>
      )}
      {offer.reason && <p role="status">The built-in analysis can’t answer this. {offer.reason}</p>}
      {choice && (
        <fieldset className="code-scope" disabled={busy} aria-label="How much to do">
          <label>
            <input
              type="radio"
              name="scope"
              checked={!several}
              onChange={() => setSeveral(false)}
            />
            <span>
              <strong>One analysis</strong>
              <small>Answers one question, usually in a minute or two</small>
            </span>
          </label>
          <label>
            <input type="radio" name="scope" checked={several} onChange={() => setSeveral(true)} />
            <span>
              <strong>Several steps</strong>
              <small>Plans, runs, adapts and ends with a report</small>
            </span>
          </label>
        </fieldset>
      )}
      {unchosen && <p>These files come from a public study. You confirm which of its samples to use before anything runs.</p>}
      {study && !unchosen && (
        <SampleGroups groups={groups} model={model.model} question={whole} busy={busy} fresh={chooseSamples} renew={parent ? undefined : newer} />
      )}
      {!several && offer.parts.length > 0 && (
        <p>The program must cover {quoted(offer.parts)}.</p>
      )}
      {several && (
        <p>
          {model.model} plans two to six steps. Up to three that don’t need each other run at the same
          time. After each result it decides whether to follow the plan, change it, add a step or
          stop. You see each change and the reason, and you can guide or pause the work at any time.
          It usually takes 3 to 10 minutes, and you can leave this page.
        </p>
      )}
      <p>
        {several ? 'For each analysis, the model' : model.model} writes a program for {one ? 'your file' : 'your files'} and Solvio runs it on a
        worker server, in a container with no network. If the program fails or a check doesn’t
        pass, the model corrects it. The limit is 4 runs of{' '}
        {Math.round(worker.seconds / 60)} minutes each.
      </p>
      <p>
        <strong>Where your data goes.</strong> {files.map((f) => f.name + ' (' + fileSize(f.size) + ')').join(', ')}{' '}
        {one ? 'goes' : 'go'} to the server and the worker. {second ? 'Both models receive' : 'The model receives'}{' '}
        your question, the column names and types,{' '}
        {study && 'what the study recorded about its samples, '}
        {cells && 'the labels of cells and donors, such as cell types and diagnoses, with their numbers, '}
        and whatever the program prints, reports or draws, which can include values from {one ? 'the file' : 'the files'}.
        {kept.length > 0 && (
          <> The worker fetches {listed(kept.map((f) => f.name))} before the first question and keeps a copy for later
          ones. The copy is removed when the file is deleted from Files, or after 14 days without use.</>
        )}
      </p>
      {noRoom && <p role="alert">{noRoom}</p>}
      <WorkerStatus workers={worker.workers} refresh={refresh} />
      {!worker.online && (
        <p role="alert">
          No worker is connected right now. The question will wait for up to 30 minutes.
        </p>
      )}
      {several && searches.length > 0 && (
        <label className="code-check">
          <input
            type="checkbox"
            checked={search}
            disabled={busy}
            onChange={(e) => setSearch(e.target.checked)}
          />
          <span>
            <strong>Search public databases when it helps</strong> · {listed(searches)} can receive
            search terms that the model writes. These can include gene or drug names from your
            results, never your file.
          </span>
        </label>
      )}
      {offer.project && (
        <label className="code-check">
          <input
            type="checkbox"
            checked={remember}
            disabled={busy}
            onChange={(e) => setRemember(e.target.checked)}
          />
          <span>
            {several ? (
              <>
                <strong>Build on this project</strong> · {model.model} also receives the project’s
                instructions and up to 10 of your earlier questions and answers from its chats.
              </>
            ) : (
              <>
                <strong>Follow the project’s instructions</strong> · {model.model}
                {second && ' and ' + second.model} also {second ? 'receive' : 'receives'} them, if there are any.
              </>
            )}
          </span>
        </label>
      )}
      {several && others > 0 && (
        <label className="code-check">
          <input
            type="checkbox"
            checked={suggest}
            disabled={busy}
            onChange={(e) => setSuggest(e.target.checked)}
          />
          <span>
            <strong>Suggest other files when they help</strong> · {model.model} also receives the names, descriptions
            and column names of {others === 1 ? 'one other file' : (others > 40 ? '40 of ' : '') + others + ' other files'} in{' '}
            {labId ? 'Lab files' : 'My files'}
            {offer.project && ' and this project'}. It asks you before a program reads one.
          </span>
        </label>
      )}
      {several && (
        <label className="code-check">
          <input
            type="checkbox"
            checked={review}
            disabled={busy}
            onChange={(e) => setReview(e.target.checked)}
          />
          <span>
            <strong>Show me the plan first</strong> · You can edit the steps before anything runs.
          </span>
        </label>
      )}
      <label className="code-check">
        <input
          type="checkbox"
          checked={check}
          disabled={busy}
          onChange={(e) => setCheck(e.target.checked)}
        />
        <span>
          <strong>{several ? 'Check each answer' : 'Check the answer'}</strong> · Solvio runs the program again
          {kept.length ? ' and' : ', tries it on copies with a shuffled outcome, and'} compares it with a second
          program written without seeing the first. You can read the answer while these run. They take up to 4 more runs
          and {kept.length ? 'longer for a large file' : 'usually a minute or two'}.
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
      {!cells && (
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
      )}
      {busy ? (
        <p role="status">{status || 'Sending…'}</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!asked || !!noRoom || !(settled || unchosen)}>
            {unchosen ? 'Choose the samples' : confirmed ? 'Use these samples and ' + (several ? start.toLowerCase() : 'run code') : several ? start : 'Write and run code'}
          </button>
          <button className="link" type="button" onClick={cancel}>
            {parent ? 'Cancel' : 'Edit question'}
          </button>
          {offer.builtIn && (
            <button className="link" type="button" onClick={offer.builtIn}>
              Use a built-in method in this browser
            </button>
          )}
        </div>
      )}
    </form>
  )
}
