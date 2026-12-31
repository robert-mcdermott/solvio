import type { Entry, Version } from './libraryInput'

// A filename fragment helps people find a file. A complete unscoped filename
// must not become a model prompt or silently bind to another project's file.
export const unscoped = /(?:^|[\s(])@[^\s@/,;?!()]+\.(?:csv|tsv|xlsx|jsonl?|ndjson|txt|h5ad|h5|hdf5?|parquet|rda|rdata|rds|vcf|pdf|png|jpe?g|gif|webp|tiff?|bmp|fa|fasta|faa|fna)(?:\.gz)?(?:#v\d+)?(?=$|[\s),;?!.:])/i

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

export function referenceChoices(
  files: Entry[],
  token: string,
  accept: (f: Entry) => boolean = () => true,
) {
  if (reference(files, token)) return []
  const [name, revision] = token.split('#', 2)
  if (revision !== undefined) {
    const file = files.find((f) => f.mention === name)
    return (
      file?.versions
        .map((v) => versionEntry(file, v))
        .filter((f) => f.mention.startsWith(token) && accept(f))
        .slice(0, 6) ?? []
    )
  }
  const prefix = token.toLowerCase()
  const fragment = prefix.slice(1)
  const scoped = token.includes('/')
  // Keep explicit folder prefixes first. Search human-readable names before
  // limiting results, but insert the full authorized path only on selection.
  const ranked = [[], [], [], [], []] as Entry[][]
  for (const f of files) {
    const name = f.name.toLowerCase()
    const path = f.mention.toLowerCase()
    if (!accept(f)) continue
    if (path.startsWith(prefix)) ranked[0].push(f)
    else if (!scoped && name === fragment) ranked[1].push(f)
    else if (!scoped && name.startsWith(fragment)) ranked[2].push(f)
    else if (!scoped && name.includes(fragment)) ranked[3].push(f)
    else if (
      !scoped &&
      fragment.length >= 2 &&
      [f.description, f.paper?.title, ...(f.columns ?? [])].some((s) => s?.toLowerCase().includes(fragment))
    )
      ranked[4].push(f)
  }
  return ranked.flat().slice(0, 6)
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
