import type { Inventory } from './libraryInput'
import type { Place as UploadPlace, Upload } from './backgroundUploads'
import { PART } from './backgroundUploads.ts'
import { FOLDER, isPdf } from './paperFiles.ts'
import { fileAt, fileName, freeName } from './savedResult.ts'

type Options = {
  file: File
  // A project, or null for the person's own files or the lab's.
  project: string | null
  lab: boolean
  files: () => Promise<Inventory>
  send: (form: FormData) => Promise<Inventory>
  // Takes a file that needs more than one request, and says when a file has arrived.
  background: (file: File, place: UploadPlace) => void
  received: (receive: (next: Inventory, name: string) => void) => () => void
  // The uploads that aren't finished, and a call after each change to them.
  unfinished: () => Upload[]
  subscribe: (read: () => void) => () => void
}

/** Keep a PDF in the folder for papers. Returns its version there. */
export async function addPdf({ file, project, lab, files, send, background, received, unfinished, subscribe }: Options) {
  if (!isPdf(file.name)) throw Error('Choose a PDF.')
  const place = { project, folder: FOLDER }
  const before = await files()
  if (!before.write) throw Error('You can read files here, but not add any.')
  if (!file.size) throw Error('This file is empty.')
  if (file.size > before.maxSize) throw Error('This file is larger than the limit of this server.')
  const wanted = fileName(file.name, '.pdf')
  const there = fileAt(before, place, wanted)
  // Publishers call many papers the same. A file with the same name and size is taken as the same.
  if (there?.versions[0].size === file.size) return there.versions[0].id
  const name = freeName(before, place, wanted)
  const find = (next: Inventory) => fileAt(next, place, name)?.versions[0].id
  const copy = new File([file], name, { type: 'application/pdf', lastModified: file.lastModified })
  const space = project ?? (lab ? 'lab' : undefined)
  if (file.size > PART)
    return new Promise<string>((done, refuse) => {
      let started = false
      const stops = [
        received((next) => {
          const version = find(next)
          if (version) end(() => done(version))
        }),
        subscribe(() => {
          const item = unfinished().find(
            (u) => u.name === name && u.size === file.size && u.folder === FOLDER && u.space === space,
          )
          if (item) started = true
          if (item?.state === 'failed' || item?.state === 'changed')
            end(() => refuse(Error(item.message || 'The upload failed.')))
          // An upload also leaves the list when it is complete, just before the file is there.
          else if (!item && started)
            setTimeout(() => end(() => refuse(Error('The upload was canceled.'))))
        }),
      ]
      function end(settle: () => void) {
        stops.forEach((stop) => stop())
        settle()
      }
      background(copy, { space, folder: FOLDER })
    })
  const form = new FormData()
  form.append('file', copy)
  if (space) form.append('project', space)
  form.append('folder', FOLDER)
  const version = find(await send(form))
  if (!version) throw Error('The file was saved under another name. Open Files to see it.')
  return version
}
