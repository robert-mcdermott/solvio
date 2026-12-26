import { useEffect, useState, useRef } from 'react'
import { api, download } from './api'
import { reference, versionEntry } from './fileReferences'
import { libraryFile, type Inventory, type Entry } from './libraryInput'
import {
  exactColumns,
  libraryIntent,
  matchesMetadata,
  type LibraryIntent,
} from './libraryDiscovery'

type Result = {
  context: string
  question: string
  files: Entry[]
  message: string
  versions?: boolean
  draft?: string
  action?: { kind: 'rename' | 'delete' | 'describe'; value?: string }
}

export function useLibraryChat(
  context: string,
  text: string,
  edit: (text: string) => void,
  focus: () => void,
  disabled: boolean,
  upload: () => void,
  update: (data: Inventory) => void,
  project?: string,
) {
  const active = useRef(context)
  active.current = context
  const [reply, setReply] = useState<Result>()
  const [limit, setLimit] = useState(6)
  const [saving, setSaving] = useState(false)
  const [error, fail] = useState('')
  const current = reply?.context === context ? reply : undefined
  const intent = libraryIntent(text, !!current?.files.length)
  useEffect(() => {
    setReply(undefined)
    fail('')
  }, [context])
  const clear = () => setReply(undefined)
  function show(result: Result) {
    setLimit(6)
    fail('')
    setReply(result)
    edit('')
    focus()
  }
  function previous(files: Entry[], index?: number) {
    if (!current || (index == null && current.files.length !== 1))
      throw Error('Choose one of the matches by name or position, for example “the first file”.')
    const prior = current.files[index ?? 0]
    const entry =
      prior &&
      files.find(
        (f) =>
          f.id === prior.id &&
          f.mention === prior.mention &&
          f.versions[0].id === prior.versions[0].id,
      )
    if (!entry) throw Error('That result is unavailable or changed. Search your library again.')
    return entry
  }
  async function answer(
    command: LibraryIntent,
    inventory: Inventory,
    files: Entry[],
    valid: () => boolean,
  ) {
    if (saving) throw Error('Wait for the library update to finish.')
    const result = { question: text.trim(), context }
    if (command.kind === 'upload') {
      if (!inventory.write) throw Error('This workspace is read only.')
      edit('')
      clear()
      upload()
      return
    }
    if (command.kind === 'analysis') {
      const f = previous(files, command.index)
      return command.goal + versionEntry(f, f.versions[0]).mention
    }
    if (command.kind === 'plot') {
      const found = files.filter((f) => exactColumns(f, command.columns))
      const only = found.length === 1 ? found[0] : undefined
      // Never silently switch a chat into a different project or guess a file.
      if (
        only &&
        (!only.project || only.project === project) &&
        /\.(csv|tsv)$/i.test(only.name) &&
        only.versions[0].size <= 1024 ** 2
      )
        return command.goal + versionEntry(only, only.versions[0]).mention
      show({
        ...result,
        files: found,
        draft: command.goal,
        message: found.length
          ? 'Choose the file for this plot. Check its project and version.'
          : 'No indexed table has both columns. Check the headings or choose a file with @.',
      })
      return
    }
    if (command.kind === 'search') {
      const prior = new Set(current?.files.map((f) => f.id))
      const pool = command.refine ? files.filter((f) => prior.has(f.id)) : files
      const found = pool.filter((f) => matchesMetadata(f, command.query, true))
      if (command.recent)
        found.sort((a, b) => Date.parse(b.versions[0].created) - Date.parse(a.versions[0].created))
      const missing = pool.filter((f) => !f.columns?.length).length
      show({
        ...result,
        files: found,
        message: !files.length
          ? 'No saved files in this chat’s workspace.'
          : (found.length
              ? found.length + ' matching ' + (found.length === 1 ? 'file' : 'files')
              : 'No matches') +
            ' · ' +
            pool.length +
            ' searched' +
            (missing ? ' · ' + missing + ' without indexed columns' : ''),
      })
      return
    }
    const target = command.target
    const matches = files.filter((f) => f.name === target)
    if (matches.length > 1)
      throw Error('Several files have that name. Use the full @folder/filename reference.')
    const index = ['first', 'second', 'third'].findIndex((word) =>
      target.toLowerCase().includes('the ' + word + ' '),
    )
    const file = target.startsWith('@')
      ? reference(files, target)
      : (matches[0] ??
        (!target.includes('.') ? previous(files, index < 0 ? undefined : index) : undefined))
    if (!file)
      throw Error('That file or version is unavailable in this chat. Check the name and workspace.')
    const version = file.versions[0]
    if (command.kind === 'download') {
      const data = await libraryFile(version, file.name)
      if (!valid()) return
      download(file.name, data)
      show({
        ...result,
        files: [],
        message: 'Download started · ' + file.name + ' · v' + version.number,
      })
      return
    }
    if (file.mention.includes('#'))
      throw Error(
        'Use the unversioned file name for library management. Only downloads accept a specific version.',
      )
    if (command.kind === 'versions' || command.kind === 'details') {
      show({
        ...result,
        files: [file],
        versions: command.kind === 'versions',
        message: command.kind === 'versions' ? 'Saved versions' : 'Current file details',
      })
      return
    }
    if (command.kind === 'delete' ? !inventory.delete : !inventory.write)
      throw Error('You do not have permission to change this file.')
    show({
      ...result,
      files: [file],
      action: { kind: command.kind, value: command.value },
      message:
        command.kind === 'delete'
          ? 'Delete all ' +
            file.versions.length +
            ' versions? Dependent computations will be removed and file replay will stop working.'
          : command.kind === 'describe'
            ? 'Save this description for everyone with access? “' + command.value + '”'
            : 'Rename this file to “' + command.value + '”?',
    })
  }

  async function commit(r: Result) {
    const f = r.files[0],
      action = r.action
    if (!action || saving) return
    setSaving(true)
    fail('')
    try {
      const next = await api<Inventory>(
        'files/' + f.id,
        action.kind === 'delete' ? 'DELETE' : 'PATCH',
        {
          previous: f.versions[0].id,
          expectedName: f.name,
          ...(action.kind === 'describe'
            ? {
                description: action.value,
                previousDescription: f.description ?? '',
              }
            : action.kind === 'rename'
              ? { name: action.value }
              : {}),
        },
      )
      if (r.context !== active.current) return
      update(next)
      setReply({
        ...r,
        action: undefined,
        files: next.files.filter((a) => a.id === f.id),
        message:
          action.kind === 'delete'
            ? 'Deleted ' + f.name + ' and all its versions.'
            : action.kind === 'rename'
              ? 'Renamed ' + f.name + '.'
              : 'Description saved.',
      })
    } catch (e) {
      if (r.context === active.current) fail((e as Error).message)
    } finally {
      setSaving(false)
    }
  }
  function insert(path: string) {
    edit((text.trimEnd() + ' ' + path + ' ').trimStart())
    focus()
  }
  const panel = current && (
    <section className="research-files library-reply" aria-label="Library results">
      <header>
        <strong>{current.question}</strong>
        <button type="button" className="link" disabled={saving} onClick={clear}>
          {current.action ? 'Cancel' : 'Dismiss'}
        </button>
      </header>
      <div role="status">{current.message}</div>
      {current.files.slice(0, limit).map((f) => {
        const v = f.versions[0]
        const pin = versionEntry(f, v).mention
        return (
          <article key={f.id}>
            <div>
              <strong>{f.mention}</strong>
              <small>
                v{v.number} · {new Date(v.created).toLocaleDateString()} · {v.size.toLocaleString()}{' '}
                bytes
              </small>
            </div>
            {f.description && <div>{f.description}</div>}
            {!!f.columns?.length && (
              <div>
                <small>{f.columns.slice(0, 10).join(' · ')}</small>
                {f.columns.length > 10 && (
                  <details>
                    <summary>All {f.columns.length} fields</summary>
                    <small>{f.columns.join(' · ')}</small>
                  </details>
                )}
              </div>
            )}
            {!current.action && (
              <div>
                <button
                  className="link"
                  type="button"
                  disabled={disabled}
                  onClick={() => insert(!text.trim() && current.draft ? current.draft + pin : pin)}
                >
                  {!text.trim() && current.draft ? 'Use for plot' : 'Use in chat'}
                </button>
                {!text.trim() && (
                  <button
                    className="link"
                    type="button"
                    disabled={disabled}
                    onClick={() => insert('Inspect ' + pin)}
                  >
                    Inspect
                  </button>
                )}
                {current.versions &&
                  f.versions.map((old) => (
                    <button
                      key={old.id}
                      className="link"
                      type="button"
                      disabled={disabled}
                      onClick={() => insert(versionEntry(f, old).mention)}
                    >
                      Use v{old.number}
                    </button>
                  ))}
              </div>
            )}
          </article>
        )
      })}
      {current.files.length > limit && (
        <button type="button" className="link" onClick={() => setLimit(limit + 6)}>
          Show more files
        </button>
      )}
      {current.action && (
        <button
          type="button"
          className="subtle"
          disabled={disabled || saving}
          onClick={() => void commit(current)}
        >
          {current.action.kind === 'delete'
            ? 'Delete all versions'
            : current.action.kind === 'rename'
              ? 'Confirm rename'
              : 'Save description'}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      <small>Library results stay out of model context.</small>
    </section>
  )
  return { intent, panel, answer, clear }
}
