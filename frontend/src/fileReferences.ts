import type { Entry, Version } from './libraryInput'

// Consumers read the first version. Keep siblings so follow-up validation can
// recognize any earlier input from the same file, even after a rename.
export function versionEntry(file: Entry, version: Version): Entry {
  return {
    ...file,
    mention: file.mention + '#v' + version.number,
    versions: [version, ...file.versions.filter((v) => v.id !== version.id)],
  }
}

export function reference(files: Entry[], key: string): Entry | undefined {
  const [name, revision] = key.split('#', 2)
  const file = files.find((f) => f.mention === name)
  if (!file || revision === undefined) return file
  const version = file.versions.find((v) => key === name + '#v' + v.number)
  if (version) return versionEntry(file, version)
}

export function referenceChoices(files: Entry[], token: string) {
  if (reference(files, token)) return []
  const [name, revision] = token.split('#', 2)
  if (revision !== undefined) {
    const file = files.find((f) => f.mention === name)
    return (
      file?.versions
        .map((v) => versionEntry(file, v))
        .filter((f) => f.mention.startsWith(token))
        .slice(0, 6) ?? []
    )
  }
  return files.filter((f) => f.mention.toLowerCase().startsWith(token.toLowerCase())).slice(0, 6)
}

export function changedReference(before: Entry[], selected: Entry) {
  const prior = reference(before, selected.mention)
  return (
    !!prior &&
    (prior.id !== selected.id ||
      prior.versions[0].id !== selected.versions[0].id ||
      prior.versions[0].sha256 !== selected.versions[0].sha256)
  )
}
