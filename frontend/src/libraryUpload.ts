import type { Entry, Inventory } from './libraryInput'
import { PART, type Place } from './backgroundUploads.ts'

type Options = {
  files: File[]
  data: Inventory
  // A project, or null for the person's own files or the lab's.
  folder: string | null
  path?: string
  lab?: boolean
  previous?: Entry
  release?: string
  stopped: () => boolean
  progress: (message: string, canStop: boolean) => void
  send: (form: FormData) => Promise<Inventory>
  saved: (next: Inventory) => void
  // Takes a file that needs more than one request.
  background: (file: File, place: Place) => void
}

// Each request is authorized and committed separately. Never turn a duplicate
// into an implicit new version, even after a lost response or concurrent write.
export async function uploadLibraryFiles(options: Options) {
  const { files, folder, previous } = options
  const path = (previous ? previous.folder : options.path) ?? ''
  let data = options.data
  let saved = 0
  let queued = 0
  const failures: string[] = []
  const names = new Set<string>()
  const ambiguous = new Set<string>()
  for (const file of files) {
    if (names.has(file.name)) ambiguous.add(file.name)
    names.add(file.name)
  }
  for (const [i, file] of files.entries()) {
    if (options.stopped()) break
    options.progress(
      'Uploading ' + (i + 1) + ' of ' + files.length + ' · ' + file.name,
      i + 1 < files.length,
    )
    const existing = data.files.find(
      (f) => f.project === folder && (f.folder ?? '') === path && f.name === file.name,
    )
    let issue = ''
    if (!file.size || file.size > data.maxSize)
      issue = file.size ? 'This file is larger than the limit of this server.' : 'This file is empty.'
    else if (ambiguous.has(file.name))
      issue = 'Multiple selected files have this name. Rename them first.'
    else if (
      previous &&
      (files.length !== 1 || previous.name !== file.name || previous.project !== folder)
    )
      issue = 'Choose one file named ' + previous.name + ' to add a version.'
    else if (!previous && existing) issue = 'Already saved here. To replace it, open the file and add a new version.'
    if (issue) {
      failures.push(file.name + ' · ' + issue)
      continue
    }

    if (file.size > PART) {
      options.background(file, {
        space: folder ?? (options.lab ? 'lab' : undefined),
        folder: path,
        previous: previous?.versions[0].id,
        release: previous && options.release ? options.release : undefined,
      })
      queued++
      continue
    }

    const form = new FormData()
    form.append('file', file)
    if (folder || options.lab) form.append('project', folder ?? 'lab')
    if (path) form.append('folder', path)
    if (previous) form.append('previous', previous.versions[0].id)
    if (previous && options.release) form.append('release', options.release)
    try {
      data = await options.send(form)
    } catch (e) {
      const status = e instanceof Error && 'status' in e ? e.status : undefined
      const message = e instanceof Error ? e.message : 'Upload failed.'
      if (status === 400 || status === 409 || status === 413) {
        failures.push(file.name + ' · ' + message)
        continue
      }
      failures.push(file.name + ' · ' + message + ' Refresh to check before retrying.')
      break
    }
    saved++
    options.saved(data)
    if (!data.write) break
  }
  const remaining = files.length - saved - queued - failures.length
  return { saved, queued, failures, remaining }
}
