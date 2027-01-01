import { useLibraryChat } from './LibraryChat'
import { matchesMetadata } from './libraryDiscovery'
import { useEffect, useRef, useState } from 'react'
import { FolderOpen, X, Download } from 'lucide-react'
import { api, type Project } from './api'
import {
  hasMention,
  resolveFiles,
  saveFile,
  UnmatchedRequest,
  tableFile,
  workflowChoices,
  type Entry,
  type Inventory,
  type Version,
} from './libraryInput'
import { changedReference, reference, referenceChoices, versionEntry } from './fileReferences'
import { templateName } from './workflowTemplate'
import { uploadLibraryFiles } from './libraryUpload'
import { uploads, useReceived } from './UploadList'
import { sizeText as size, spaceLimit, usedBytes } from './fileSpaces'
import { isPicture, pictureRequest, picturesIn } from './pictures'
import { isPdf, pagesText, paperRequest, papersIn } from './paperFiles'
import './research-files.css'

export type LibraryContext = {
  session: string
  localFollowup?: boolean
  versionSaved?: (id: string) => boolean
  project?: Project
  projects: Project[]
  fresh: boolean
  lab?: string
  storageRunner: boolean
  labInvestigations?: boolean
  // A worker can run a program that a model writes for a question.
  programs?: boolean
  preview?: import('./api').Attachment['inspection']
  schemaRoute?: import('./schemaPlanning').SchemaRoute
  saveStudy: (
    result: import('./resultSummary').Snapshot,
    question: string,
    project?: string,
  ) => Promise<void>
  run: (
    goal: string,
    inputs: Entry[],
    inspect?: boolean,
    model?: import('./storageSummary').StoragePlan,
    resolved?: string,
  ) => Promise<void>
  // Ask a model that sees them about these pictures.
  pictures?: (question: string, files: Entry[]) => Promise<void>
  // Ask a model to read these PDFs.
  papers?: (question: string, files: Entry[]) => Promise<void>
  // Offer to write code for a request that no built-in analysis accepts.
  code?: (question: string, goal: string, inputs: Entry[]) => boolean
  openPage?: () => void
}

function capability(file: Entry, available: boolean, labInvestigations?: boolean) {
  if (file.versions[0].study) return 'Public study'
  if (
    labInvestigations &&
    /\.(?:xlsx|parquet|(?:csv|tsv)(?:\.gz)?)$/i.test(file.name) &&
    !(/\.xlsx$/i.test(file.name) && file.versions[0].size > 32 * 1024 ** 2)
  )
    return 'Project investigation · isolated runner'

  if (/\.xlsx$/i.test(file.name))
    return file.versions[0].size > 32 * 1024 ** 2
      ? 'Excel · over 32 MiB analysis limit'
      : available
        ? 'Excel · inspect sheets or analyze columns'
        : 'Excel · analysis requires the personal Podman runner'
  if (isPicture(file.name)) return 'Picture · needs a model that can see it'
  if (isPdf(file.name))
    return file.paper?.problem ? 'PDF · can’t be read' : ['PDF', pagesText(file.paper?.pages)].filter(Boolean).join(' · ')
  if (templateName(file.name)) return 'Workflow template · checked before use'
  if (tableFile(file)) return 'Table analysis'
  const name = file.name.replace(/\.gz$/i, '')
  if (/\.(fa|faa|fna|fasta)$/i.test(name)) return 'Sequence lengths and N50'
  if (/\.(csv|tsv|jsonl|ndjson)$/i.test(name)) return 'Streaming summaries and histograms'
  if (/\.json$/i.test(file.name)) return 'JSON structure and numeric fields'
  if (/\.vcf$/i.test(name)) return 'Variant and filter counts'
  if (/\.h5ad$/i.test(file.name)) return 'AnnData · full inventory needs local Podman'
  if (/\.(?:h5|hdf5|hdf|parquet)$/i.test(file.name))
    return available
      ? 'Summaries and statistical models from storage'
      : 'Storage analysis requires the personal Podman runner'
  if (/\.(rda|rdata|rds)$/i.test(file.name)) return 'Header check only'
  return 'File metadata only'
}

export function useResearchFiles(
  scope: LibraryContext | undefined,
  text: string,
  edit: (t: string) => void,
  focus: () => void,
  disabled: boolean,
) {
  const [open, show] = useState(false)
  const [data, set] = useState<Inventory>()
  const [error, fail] = useState('')
  const [working, wait] = useState(false)
  const [destination, select] = useState('')
  const [search, filter] = useState('')
  const [release, setRelease] = useState<{file:string; label:string}>()
  const [renaming, rename] = useState('')
  const [newName, change] = useState('')
  const [deleting, remove] = useState('')
  const [selection, selectFiles] = useState<Entry[]>([])
  const [progress, reportProgress] = useState<{
    message: string
    canStop: boolean
  }>()
  const [receipt, reportUpload] = useState('')
  const stop = useRef(false)
  const serial = useRef(0)
  function resetFolder() {
    selectFiles([])
    reportUpload('')
    reportProgress(undefined)
    filter('')
    fail('')
  }
  const project = scope?.project
  const folders = project ? [project] : scope?.fresh ? scope.projects : []
  // A project, or null for the person's own files or the lab's.
  const folder = destination === 'lab' ? null : destination || (scope?.lab ? (project?.id ?? null) : null)
  const token = text.match(/(?:^|[\s(])(@[^\s@]*)$/)?.[1]
  const referenced = hasMention(text)
  const enabled = !!scope
  const active = open || !!token || referenced
  const here = (file: Entry) => !file.project || scope?.fresh || file.project === project?.id
  const files = data?.files.filter(here) ?? []
  const current = files
    .filter((f) => f.project === folder)
    .sort((a, b) => (a.folder ?? '').localeCompare(b.folder ?? '') || a.name.localeCompare(b.name))
  const workflow = scope?.preview && workflowChoices(text, files, project?.id)
  const choosingInput = workflow?.add === false
  const chat = useLibraryChat(
    scope?.session ?? '',
    text,
    edit,
    focus,
    disabled || working,
    () => show(true),
    set,
    project?.id,
    !!(scope?.storageRunner || scope?.labInvestigations),
    scope?.schemaRoute,
  )
  const mentioned = !scope?.localFollowup && (referenced || choosingInput || !!chat.intent)
  const matches =
    token && !disabled && !open ? referenceChoices(files, token, workflow?.accept) : []
  const choices = matches.map((f) => [
    choosingInput && !f.mention.includes('#') ? versionEntry(f, f.versions[0]).mention : f.mention,
    // The title says more about a paper than the name of its file.
    (f.paper?.title ? f.paper.title + ' · ' : '') +
    capability(f, !!scope?.storageRunner, scope?.labInvestigations) +
      ' · v' +
      f.versions[0].number +
      ' · ' +
      size(f.versions[0].size),
  ])
  function choose(path: string) {
    edit(
      (token ? text.slice(0, text.lastIndexOf('@')) : text.trimEnd() + ' ').trimStart() +
        path +
        ' ',
    )
    selectFiles([])
    show(false)
    focus()
  }
  useReceived((next, name) => {
    if (!data) return
    set(next)
    if (name) reportUpload(name + ' is saved.')
  })
  async function load(run: () => Promise<Inventory>) {
    const id = ++serial.current
    wait(true)
    reportUpload('')
    selectFiles([])
    fail('')
    try {
      const next = await run()
      if (id === serial.current) {
        set(next)
        rename('')
        remove('')
      }
    } catch (e) {
      if (id === serial.current) fail((e as Error).message)
    } finally {
      if (id === serial.current) wait(false)
    }
  }
  function refresh() {
    return load(() => api<Inventory>('files'))
  }
  useEffect(() => {
    select('')
    set(undefined)
    show(false)
    resetFolder()
    wait(false)
    return () => {
      serial.current++
    }
  }, [scope?.session, enabled])
  useEffect(() => {
    if (enabled && active) void refresh()
  }, [enabled, active, scope?.session])
  async function submit() {
    if (choosingInput && !text.trimEnd().split(/\s+/).at(-1)?.includes('/'))
      throw Error(
        'Select a CSV or TSV from the workflow folder before sending. No file was opened.',
      )
    if (progress) throw Error('Wait for the upload to finish before using a library file.')
    if (!scope) throw Error('Sign in and open the workspace containing this file.')
    if (disabled) throw Error('Clear the attached context before asking about a library file.')
    const id = serial.current
    const next = await api<Inventory>('files')
    if (id !== serial.current) return
    const shown = scope.pictures && pictureRequest(text, next, project?.id, scope.fresh)
    if (shown) {
      if (shown.some((f) => data && changedReference(data.files, f))) {
        set(next)
        throw Error('A file changed. Check the selected version in Files before sending again.')
      }
      show(false)
      await scope.pictures!(text.trim(), shown)
      chat.clear()
      return
    }
    const asked = scope.papers && paperRequest(text, next, project?.id, scope.fresh)
    if (asked) {
      if (asked.some((f) => data && changedReference(data.files, f))) {
        set(next)
        throw Error('A file changed. Check the selected version in Files before sending again.')
      }
      show(false)
      await scope.papers!(text.trim(), asked)
      chat.clear()
      return
    }
    let request = text
    let linked:
      | {
          reviewed: NonNullable<import('./storageSummary').StoragePlan['reviewed']>
          question: string
        }
      | undefined
    if (chat.intent) {
      set(next)
      show(false)
      const analysis = await chat.answer(
        chat.intent,
        next,
        next.files.filter(here),
        () => id === serial.current,
      )
      if (!analysis || id !== serial.current) return
      if (typeof analysis !== 'string' && 'storage' in analysis) {
        if (data && analysis.inputs.some((f) => changedReference(data.files, f)))
          throw Error('A file changed. Check its version and ask again.')
        await scope.run(
          analysis.storage.objective!,
          analysis.inputs,
          true,
          analysis.storage,
          analysis.question,
        )
        chat.clear()
        return
      }
      if (typeof analysis !== 'string' && analysis.snapshot) {
        await scope.saveStudy(
          analysis.snapshot,
          analysis.question,
          analysis.entry.project ?? undefined,
        )
        chat.clear()
        return
      }
      if (typeof analysis === 'string') request = analysis
      else {
        linked = analysis
        request = analysis.request
      }
    }
    let route: ReturnType<typeof resolveFiles>
    try {
      route = resolveFiles(
        request,
        next,
        project?.id,
        scope.fresh,
        scope.storageRunner || !!scope.labInvestigations,
        scope.preview,
      )
    } catch (e) {
      if (linked || !(e instanceof UnmatchedRequest)) throw e
      if (e.inputs.some((f) => data && changedReference(data.files, f)) ||
          !scope.code?.(text, e.goal, e.inputs)) throw e
      show(false)
      chat.clear()
      return
    }
    const { goal, inputs, inspect, model } = route
    for (const f of inputs) {
      if (data && changedReference(data.files, f)) {
        set(next)
        selectFiles([])
        throw Error('A file changed. Check the selected version in Files before sending again.')
      }
    }
    show(false)
    if (linked) {
      if (!inspect || !model?.objective || inputs.length !== 2)
        throw Error(
          'The reviewed fields could not form a linked investigation. Check the column names.',
        )
      await scope.run(goal, inputs, true, { ...model, reviewed: linked.reviewed }, linked.question)
    } else await scope.run(goal, inputs, inspect, model, request !== text ? request : undefined)
    chat.clear()
  }
  async function upload(files: File[], previous?: Entry) {
    if (working || !data?.write || !files.length) return
    const id = ++serial.current
    resetFolder()
    stop.current = false
    wait(true)
    rename('')
    remove('')
    try {
      const result = await uploadLibraryFiles({
        files,
        data,
        folder,
        lab: !!scope?.lab,
        previous,
        release: previous && release?.file===previous.id ? release.label.trim() : undefined,
        stopped: () => stop.current || id !== serial.current,
        progress: (message, canStop) => reportProgress({ message, canStop }),
        send: (form) => api<Inventory>('files', 'POST', form),
        saved: (next) => {
          if (id === serial.current) set(next)
        },
        background: uploads.add.bind(uploads),
      })
      if (id !== serial.current) return
      const { saved, queued, failures, remaining } = result
      const notes = []
      if (files.length > 1)
        notes.push(
          saved +
            ' of ' +
            files.length +
            ' uploads confirmed.' +
            (remaining ? ' ' + remaining + ' not attempted.' : ''),
        )
      if (queued)
        notes.push(
          (queued === 1 ? 'A large file uploads' : queued + ' large files upload') +
            ' in the background. Follow it on the Files page.',
        )
      if (notes.length) reportUpload(notes.join(' '))
      if (previous && saved) setRelease(undefined)
      if (previous && saved && scope?.versionSaved?.(previous.id)) show(false)
      fail(failures.join('\n'))
    } catch (e) {
      if (id === serial.current) fail((e as Error).message)
    } finally {
      if (id === serial.current) {
        reportProgress(undefined)
        wait(false)
      }
    }
  }
  function manage(f: Entry, method: 'PATCH' | 'DELETE') {
    return load(() =>
      api<Inventory>('files/' + f.id, method, {
        previous: f.versions[0].id,
        name: newName,
      }),
    )
  }
  async function save(f: Entry, v: Version) {
    fail('')
    try {
      await saveFile(v, f.name)
    } catch (e) {
      fail((e as Error).message)
    }
  }
  function picker(f?: Entry) {
    return (
      <label className="subtle library-picker">
        {f ? 'New version' : 'Upload files'}
        <input
          aria-label={f ? 'New version of ' + f.name : 'Upload library files'}
          type="file"
          multiple={!f}
          disabled={working}
          onChange={(e) => {
            const files = Array.from(e.target.files ?? [])
            e.target.value = ''
            void upload(files, f)
          }}
        />
      </label>
    )
  }
  const button = scope && (
    <button
      className="subtle files-button"
      type="button"
      aria-expanded={open}
      aria-label="Data library"
      disabled={!!progress}
      title="Manage files and insert @ references"
      onClick={() => {
        show(!open)
        if (!open && active) void refresh()
      }}
    >
      <FolderOpen size={17} /> Files
    </button>
  )
  const refs = text
    .split(/[\s,;?!():]/)
    .filter((token) => token.startsWith('@'))
    .map((token) => reference(files, token.replace(/\.+$/, '')))
    .filter((f): f is Entry => !!f)
  // A message about pictures only goes to a model. The composer says to which one.
  const pictures = scope?.pictures && refs.every((f) => isPicture(f.name)) ? picturesIn(text, files) : []
  const papers = scope?.papers && refs.every((f) => isPdf(f.name)) ? papersIn(text, files) : []
  const selectedTemplate = selection.find((f) => templateName(f.name))
  const selectedTables = selection.filter(tableFile)
  const draftTemplate =
    !text.trim() &&
    selectedTemplate &&
    selectedTables.length >= 1 &&
    selectedTables.length <= 2 &&
    selection.length === selectedTables.length + 1
  const pinned = (f: Entry) => versionEntry(f, f.versions[0]).mention
  const panel =
    scope && open ? (
      <section className="research-files" aria-label="Data library">
        <header>
          <strong>Data library</strong>
          {scope.openPage && (
            <button type="button" className="link" disabled={working} onClick={scope.openPage}>
              Open the Files page
            </button>
          )}
          <button type="button" className="link" disabled={working} onClick={refresh}>
            Refresh
          </button>
          <button
            type="button"
            className="link"
            aria-label="Close library"
            disabled={!!progress}
            onClick={() => show(false)}
          >
            <X size={18} />
          </button>
        </header>
        {scope.lab && <strong>Shared with members of {scope.lab}</strong>}
        {folders.length ? (
          <select
            aria-label="Save files to"
            value={folder ?? (scope.lab ? 'lab' : '')}
            disabled={working}
            onChange={(e) => {
              select(e.target.value)
              resetFolder()
            }}
          >
            {scope.lab ? (
              <option value="lab">Lab files</option>
            ) : (
              <option value="">Personal files</option>
            )}
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {scope.lab ? 'Shared project' : 'Private project'} · {f.title}
                {folders.filter((other) => other.title === f.title).length > 1
                  ? ' · ' + f.id.slice(0, 8)
                  : ''}
              </option>
            ))}
          </select>
        ) : (
          <strong>
            {scope.lab ? 'Lab files' : 'Personal files'}
          </strong>
        )}
        {working && (
          <div>
            <small role="status">{progress?.message || 'Updating library…'}</small>
            {progress?.canStop && (
              <button
                type="button"
                className="link"
                onClick={() => {
                  stop.current = true
                  reportProgress({
                    message: 'Stopping after this file…',
                    canStop: false,
                  })
                }}
              >
                Stop after this file
              </button>
            )}
          </div>
        )}
        {receipt && <small role="status">{receipt}</small>}
        {error && <p role="alert">{error}</p>}
        {data && (
          <>
            <small>
              {size(usedBytes(data, folder))} of {size(spaceLimit(data, folder))} used ·{' '}
              {data.write
                ? 'Upload files up to ' + size(data.maxSize) + '.'
                : 'Read-only access.'}{' '}
              Type @ to reference a file. Browser models support tables up to 1 MiB.{' '}
              {scope.labInvestigations &&
                'For an investigation, the isolated runner reads complete project files and returns aggregate results.'}
              {scope.storageRunner &&
                'For two stored tables, name the shared ID and the columns to analyze.'}
            </small>
            <div>
              {data.write && picker()}
              <input
                aria-label="Find a file"
                type="search"
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.preventDefault()
                }}
                placeholder="Name, column or description"
                value={search}
                onChange={(e) => filter(e.target.value)}
              />
            </div>
            {current.length === 0 && <small>No saved files here.</small>}
            {current.length > 1 &&
              !disabled &&
              !working &&
              (selection.length ? (
                <div className="library-selection">
                  <small aria-live="polite">
                    In analysis order ·{' '}
                    {selection.map((f) => f.name + ' v' + f.versions[0].number).join(' → ')}
                  </small>
                  <button
                    type="button"
                    className="subtle"
                    onClick={() =>
                      choose(
                        draftTemplate && selectedTemplate
                          ? 'Run ' +
                              pinned(selectedTemplate) +
                              ' on ' +
                              selectedTables.map(pinned).join(' and ')
                          : selection.map(pinned).join(' '),
                      )
                    }
                  >
                    {draftTemplate
                      ? 'Draft workflow request'
                      : 'Insert ' +
                        selection.length +
                        (selection.length === 1 ? ' file' : ' files') +
                        ' in chat'}
                  </button>
                  <button type="button" className="link" onClick={() => selectFiles([])}>
                    Clear selection
                  </button>
                </div>
              ) : (
                <small>For a multi-file question, check up to four files in analysis order.</small>
              ))}
            {current
              .filter((f) => matchesMetadata(f, search))
              .map((f) => (
                <article key={f.id}>
                  <div>
                    {current.length > 1 && !disabled && !working && (
                      <input
                        type="checkbox"
                        aria-label={'Select ' + f.name}
                        checked={selection.includes(f)}
                        disabled={selection.length >= 4 && !selection.includes(f)}
                        onChange={(e) =>
                          selectFiles(
                            e.target.checked
                              ? [...selection, f]
                              : selection.filter((item) => item !== f),
                          )
                        }
                      />
                    )}
                    <strong>
                      {f.folder && <small>{f.folder} / </small>}
                      <span>{f.name}</span>
                    </strong>
                    <small>
                      {capability(f, !!scope?.storageRunner, scope?.labInvestigations)} · v
                      {f.versions[0].number} · {size(f.versions[0].size)}
                    </small>
                    <button
                      type="button"
                      className="link"
                      disabled={disabled || working || !!selection.length}
                      onClick={() =>
                        choose(
                          !text.trim() && templateName(f.name)
                            ? 'Run ' + pinned(f) + ' on'
                            : f.mention,
                        )
                      }
                    >
                      {!text.trim() && templateName(f.name)
                        ? 'Use workflow in chat'
                        : tableFile(f)
                          ? 'Use in chat'
                          : 'Reference in chat'}
                    </button>
                    {!text.trim() && templateName(f.name) && (
                      <button
                        type="button"
                        className="link"
                        disabled={disabled || working || !!selection.length}
                        onClick={() => choose('Preview ' + pinned(f))}
                      >
                        Preview steps in chat
                      </button>
                    )}
                    <button
                      type="button"
                      className="link"
                      aria-label={'Download ' + f.name}
                      onClick={() => save(f, f.versions[0])}
                    >
                      <Download size={16} />
                    </button>
                  </div>
                  <details>
                    <summary>{f.mention} · Versions and details</summary>
                    {f.description && <div>{f.description}</div>}
                    {!!f.columns?.length && <small>Latest fields · {f.columns.join(' · ')}</small>}
                    {f.versions.map((v) => (
                      <div key={v.id}>
                        <button
                          type="button"
                          className="link"
                          disabled={disabled || working || !!selection.length}
                          onClick={() => choose(versionEntry(f, v).mention)}
                        >
                          Use v{v.number} in chat
                        </button>
                        <button type="button" className="link" onClick={() => save(f, v)}>
                          Download v{v.number}
                        </button>
                        <small>
                          {new Date(v.created).toLocaleDateString()} · {size(v.size)}
                        </small>
                        {v.release && <small>Study release · {v.release}</small>}
                        <small>SHA-256 {v.sha256}</small>
                      </div>
                    ))}
                    {data.write && (
                      <div>
                        {/\.(csv|tsv)$/i.test(f.name) && <label>Study release (optional)
                          <input aria-label={'Study release for '+f.name} maxLength={48}
                            value={release?.file===f.id?release.label:''} disabled={working}
                            onChange={e=>setRelease({file:f.id,label:e.target.value})}/>
                        </label>}
                        {picker(f)}
                        <button
                          className="link"
                          type="button"
                          onClick={() => {
                            rename(f.id)
                            change(f.name)
                            remove('')
                          }}
                        >
                          Rename
                        </button>
                        {(f.remove ?? data.delete) && (
                          <button
                            type="button"
                            className="link"
                            onClick={() => {
                              remove(f.id)
                              rename('')
                            }}
                          >
                            Delete
                          </button>
                        )}
                      </div>
                    )}
                    {renaming === f.id && (
                      <div>
                        <input
                          value={newName}
                          aria-label="New filename"
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') e.preventDefault()
                          }}
                          onChange={(e) => change(e.target.value)}
                        />
                        <button
                          className="link"
                          type="button"
                          disabled={working}
                          onClick={() => manage(f, 'PATCH')}
                        >
                          Save name
                        </button>
                      </div>
                    )}
                    {deleting === f.id && (
                      <div>
                        Delete this file? You can restore it for {data.keepDeleted ?? 30} days on the Files page.
                        Until then, saved answers can’t be run again.
                        <button className="link" type="button" onClick={() => remove('')}>
                          Cancel
                        </button>
                        <button
                          className="subtle"
                          type="button"
                          disabled={working}
                          onClick={() => manage(f, 'DELETE')}
                        >
                          Delete file
                        </button>
                      </div>
                    )}
                  </details>
                </article>
              ))}
          </>
        )}
      </section>
    ) : scope?.preview && !disabled && !text.trim() ? (
      <button
        type="button"
        className="link"
        onClick={() => {
          edit('Run it on @')
          focus()
        }}
      >
        Choose data for {scope.preview.name} v{scope.preview.number}
      </button>
    ) : pictures.length || papers.length ? null : choosingInput && !disabled ? (
      <small role="status">
        {working
          ? 'Checking the library…'
          : error ||
            (matches.length
              ? 'Choose a table for this workflow. Type part of the filename to filter.'
              : 'No matching table. Use Files to add a CSV or TSV up to 1 MiB in the same folder.')}
      </small>
    ) : chat.intent?.kind === 'matchSchema' ? (
      <small>
        Send the question and reviewed field metadata to {scope?.schemaRoute?.model} · No
        participant rows
      </small>
    ) : chat.intent?.kind === 'clinicalStudy' ? (
      <small>
        Find linked records and check participant and visit timing on the storage runner
      </small>
    ) : chat.intent?.kind === 'study' || chat.intent?.kind === 'chooseStudy' ? (
      <small>Check saved measurements and fit supported associations · No model call</small>
    ) : chat.intent?.kind === 'studyCheck' ? (
      <small>Check linked records and study rules in storage · No model call</small>
    ) : chat.intent?.kind === 'plot' ? (
      <small>Match saved column names · Plot a unique small table in this workspace</small>
    ) : chat.intent ? (
      <small>Search or manage files here · No model call</small>
    ) : mentioned && !disabled && scope?.programs && refs.some((f) => f.versions[0].study) ? (
      <small role="status">
        Public study · You check the samples before a program uses them ·{' '}
        {refs.map((f) => f.name + ' v' + f.versions[0].number).join(' · ')}
      </small>
    ) : mentioned && !disabled ? (
      <small role="status">
        {refs.length === 1
          ? capability(refs[0], !!scope?.storageRunner, scope?.labInvestigations)
          : 'Files in chat'}{' '}
        · {refs.map((f) => f.name + ' v' + f.versions[0].number).join(' · ') || 'Library file'}
        {scope?.fresh && refs.some((f) => f.project) ? ' · Saves in the referenced project' : ''} ·
        No model call
        {workflow?.add && (
          <button
            type="button"
            className="link"
            onClick={() => {
              edit(text.trimEnd() + ' and @')
              focus()
            }}
          >
            Add a comparison table
          </button>
        )}
      </small>
    ) : null
  return {
    button,
    panel,
    reply: !open && chat.panel,
    choices,
    choose,
    mentioned,
    pictures,
    papers,
    submit,
    choosingInput,
  }
}
