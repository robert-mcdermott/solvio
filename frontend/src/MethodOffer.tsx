import { useEffect, useState } from 'react'
import type { CodeRequest } from './CodeOffer'
import type { ResearchModel } from './api'
import { fileSize, type CodeWorker } from './generatedCode'
import { WorkerStatus } from './WorkerStatus'
import { MAX_BYTES, openTables, tableTypes } from './tableFiles'
import {
  complete,
  entries,
  match,
  matchValues,
  readColumns,
  untested,
  type LabMethod,
  type Match,
  type MethodInput,
  type MethodTable,
} from './methodMatch'

export type MethodFile = CodeRequest['files'][number]
export type MethodRequest = {
  method: string
  question: string
  files: MethodFile[]
  // Solvio found the method itself, so say why it is here.
  suggested?: boolean
  project?: string
}
export type MethodChoice = { file: MethodFile; match: Match }

function InputMatch({
  input,
  file,
  table,
  chosen,
  busy,
  change,
}: {
  input: MethodInput
  file: MethodFile
  table: MethodTable
  chosen: Match
  busy: boolean
  change: (next: Match) => void
}) {
  // Once open, stay open, so that a choice can be corrected.
  const [open, setOpen] = useState(!complete(input, chosen))
  const unknown = complete(input, chosen) ? untested(input, chosen, table) : []
  const note = !!unknown.length && (
    <p className="notice">
      The method wasn’t tested with: {unknown.join('; ')}. It may leave rows out, count them in
      another group or stop. To be sure, keep only the groups you want to compare in the file.
    </p>
  )
  if (!open)
    return (
      <>
        <p>
          {file.name} has the columns this method reads:{' '}
          {input.columns.map((c) => c.name).join(', ')}.{' '}
          <button type="button" className="link" disabled={busy} onClick={() => setOpen(true)}>
            Change columns
          </button>
        </p>
        {note}
      </>
    )
  return (
    <>
      <fieldset className="method-match" disabled={busy}>
        <legend>Match {file.name} to the method</legend>
        {input.columns.map((c) => (
          <div key={c.name}>
            <label>
              <span>
                {c.about || c.name}
                <small>
                  {c.name} · {c.type}
                </small>
              </span>
              <select
                required
                value={chosen.columns[c.name]}
                onChange={(e) =>
                  change({
                    columns: { ...chosen.columns, [c.name]: e.target.value },
                    values: c.values
                      ? { ...chosen.values, [c.name]: matchValues(c, table, e.target.value) }
                      : chosen.values,
                  })
                }
              >
                <option value="">Choose a column</option>
                {table.columns.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            {!!chosen.columns[c.name] &&
              c.values?.map((v) => (
                <label key={v} className="method-value">
                  <span>{v}</span>
                  <select
                    required
                    value={chosen.values[c.name]?.[v] ?? ''}
                    onChange={(e) =>
                      change({
                        ...chosen,
                        values: {
                          ...chosen.values,
                          [c.name]: { ...chosen.values[c.name], [v]: e.target.value },
                        },
                      })
                    }
                  >
                    <option value="">Choose an entry</option>
                    {entries(table, chosen.columns[c.name]).map((name) => (
                      <option key={name}>{name}</option>
                    ))}
                  </select>
                </label>
              ))}
          </div>
        ))}
      </fieldset>
      {note}
    </>
  )
}

export function MethodOffer({
  offer,
  methods,
  worker,
  refresh,
  busy,
  status,
  read,
  run,
  write,
  cancel,
}: {
  offer: MethodRequest
  methods: LabMethod[]
  worker: { online: boolean; workers: CodeWorker[] }
  refresh: () => Promise<unknown>
  busy: boolean
  status: string
  // Open a project file here to look at its columns. Nothing is sent.
  read: (file: MethodFile) => Promise<File>
  run: (method: LabMethod, question: string, files: MethodChoice[], check: boolean) => void
  write?: () => void
  cancel: () => void
}) {
  const [id, choose] = useState(offer.method)
  const [files, setFiles] = useState<(MethodFile | undefined)[]>(offer.files)
  const [attached, setAttached] = useState<number[]>([])
  const [tables, setTables] = useState<(MethodTable | undefined)[]>([])
  const [matches, setMatches] = useState<(Match | undefined)[]>([])
  const [check, setCheck] = useState(true)
  const [error, fail] = useState('')
  const method = methods.find((m) => m.id === id)
  const inputs = method?.inputs ?? []
  useEffect(() => {
    let current = true
    fail('')
    void Promise.all(
      inputs.map(async (_, i) => (files[i] ? readColumns(await read(files[i])) : undefined)),
    ).then(
      (found) => {
        if (!current) return
        setTables(found)
        setMatches(found.map((t, i) => t && match(inputs[i], t)))
      },
      (e) => current && fail((e as Error).message),
    )
    return () => {
      current = false
    }
  }, [id, files])
  if (!method) return null
  async function attach(i: number, chosen: File) {
    fail('')
    try {
      const { tables: sheets } = await openTables([chosen])
      // Take the sheet that has the columns this method reads.
      let file = sheets[0]
      for (const sheet of sheets.length > 1 ? sheets : [])
        if (complete(inputs[i], match(inputs[i], await readColumns(sheet)))) {
          file = sheet
          break
        }
      // The file input shows the name of a file chosen here, but not of a sheet.
      setAttached(file === chosen ? [...attached, i] : attached.filter((n) => n !== i))
      setFiles((now) => inputs.map((_, n) => (n === i ? { name: file.name, size: file.size, file } : now[n])))
    } catch (e) {
      fail((e as Error).message)
    }
  }
  const picked = inputs.map((_, i) => files[i])
  const total = picked.reduce((sum, f) => sum + (f?.size ?? 0), 0)
  const fits =
    total <= MAX_BYTES &&
    inputs.every((input, i) => files[i] && matches[i] && complete(input, matches[i]!))
  const others = methods.filter((m) => m.can.includes('run'))
  return (
    <form
      className="task-plan"
      aria-label="Run a saved method"
      onSubmit={(e) => {
        e.preventDefault()
        if (fits)
          run(
            method,
            offer.question,
            inputs.map((_, i) => ({ file: files[i]!, match: matches[i]! })),
            check,
          )
      }}
    >
      <strong>
        {offer.suggested ? 'A saved method answers this kind of question' : 'Run a saved method'}
      </strong>
      {offer.question && <p>{offer.question}</p>}
      {others.length > 1 && (
        <label className="code-language">
          Method{' '}
          <select value={id} disabled={busy} onChange={(e) => choose(e.target.value)}>
            {others.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <p>
        <strong>{method.name}</strong> · {method.label}
        {method.version > 1 && ' · version ' + method.version}
        <br />
        {method.about}
      </p>
      {inputs.map((input, i) => (
        <div key={id + i} className="method-input">
          <label className="method-file">
            <span>
              {inputs.length > 1 ? 'File ' + (i + 1) + ' · ' : 'File · '}
              {input.about || input.name}
            </span>
            {files[i] && !attached.includes(i) ? (
              <span>
                {files[i]!.name} ({fileSize(files[i]!.size)})
              </span>
            ) : null}
            <input
              type="file"
              accept={tableTypes}
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) void attach(i, file)
              }}
            />
          </label>
          {files[i] && tables[i] && matches[i] && (
            <InputMatch
              key={files[i]!.name + files[i]!.size}
              input={input}
              file={files[i]!}
              table={tables[i]!}
              chosen={matches[i]!}
              busy={busy}
              change={(next) => setMatches(matches.map((m, n) => (n === i ? next : m)))}
            />
          )}
        </div>
      ))}
      {total > MAX_BYTES && <p role="alert">Use files of up to 50 MB in total.</p>}
      {error && <p role="alert">{error}</p>}
      <p>
        <strong>Where your data goes.</strong> The {inputs.length > 1 ? 'files go' : 'file goes'} to the
        server and a worker, which runs the saved program in a container with no network. No model
        receives anything.
      </p>
      <WorkerStatus workers={worker.workers} refresh={refresh} />
      {!worker.online && (
        <p role="alert">
          No worker is connected right now. The run will wait for up to 30 minutes.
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
          <strong>Check the answer</strong> · Solvio runs the program again and on copies with a
          shuffled outcome. You can read the answer while this runs.
        </span>
      </label>
      {busy ? (
        <p role="status">{status || 'Sending…'}</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!fits}>
            Run method
          </button>
          {write && (
            <button className="link" type="button" onClick={write}>
              Answer another way
            </button>
          )}
          <button className="link" type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
    </form>
  )
}

export type SaveRequest = { turn: string; question: string; base: boolean }

export function MethodSave({
  offer,
  model,
  lab,
  busy,
  save,
  cancel,
}: {
  offer: SaveRequest
  model: ResearchModel
  lab: boolean
  busy: boolean
  save: (options: { name: string; note: string; replaces: boolean }) => void
  cancel: () => void
}) {
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [replaces, setReplaces] = useState(offer.base)
  return (
    <form
      className="task-plan"
      aria-label="Save as a method"
      onSubmit={(e) => {
        e.preventDefault()
        save({ name: name.trim(), note: note.trim(), replaces })
      }}
    >
      <strong>Save as a method</strong>
      <p>{offer.question}</p>
      <p>
        Keep this program and run it on new files without a model. {model.model} describes it and
        makes example data with a known answer. The program is saved only if it finds that answer on
        a worker. This usually takes a minute.
      </p>
      <label className="method-field">
        Name <small>Optional. The model suggests one.</small>
        <input
          maxLength={80}
          value={name}
          disabled={busy}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <label className="method-field">
        What should people know before they use it? <small>Optional</small>
        <textarea
          rows={2}
          maxLength={400}
          placeholder="For example, only for one measurement per participant"
          value={note}
          disabled={busy}
          onChange={(e) => setNote(e.target.value)}
        />
      </label>
      {offer.base && (
        <label className="code-check">
          <input
            type="checkbox"
            checked={replaces}
            disabled={busy}
            onChange={(e) => setReplaces(e.target.checked)}
          />
          <span>
            Save as the next version of the method it started from
            {lab && '. The earlier version retires once this one is approved'}
          </span>
        </label>
      )}
      <p>
        {lab
          ? 'Only you can see it until you share it for review. Your lab then sees the program, its description and the example, and never your files, results or chat.'
          : 'Only you can see it. The example holds made-up data, and your files are not kept with the method.'}
      </p>
      {busy ? (
        <p role="status">Starting…</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit">
            Test and save
          </button>
          <button className="link" type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
    </form>
  )
}
