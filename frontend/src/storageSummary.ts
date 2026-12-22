import type { Attachment } from './api'
import type { Snapshot } from './resultSummary'
import { summaryField } from './fileScan.ts'

type Source = NonNullable<Attachment['inspection']>
export type StoragePlan = { format: string; field: string | null }
export type StorageReport = {
  image: string
  environment: { script: string; lock: string; numpy: string; h5py: string; pyarrow: string }
  result: {
    plan: StoragePlan & { sha256: string; size: number }
    fields: { name: string; shape: number[]; kind: string }[]
    stats: {
      observed: number
      missing: number
      zeros: number
      mean: number
      sd: number | null
      edges: number[]
      bins: number[]
    } | null
  }
}

export function storagePlan(
  name: string,
  size: number,
  goal: string,
  available: boolean,
): StoragePlan | undefined {
  const format = /\.(h5|hdf|hdf5)$/i.test(name)
    ? 'hdf5'
    : name.match(/\.(parquet|(?:csv|tsv)(?:\.gz)?)$/i)?.[1].toLowerCase()
  if (!format || /\b(docker|nextflow|slurm|python)\b/i.test(goal)) return
  const explicit =
    /\b(?:podman|runner|from storage|on the server|without downloading|no download)\b/i.test(goal)
  if (/\b(?:in (?:the |my )?browser|browser only)\b/i.test(goal)) {
    if (explicit || format === 'parquet')
      throw Error('This request cannot run in the browser. No file was downloaded.')
    return
  }
  if (format === 'hdf5' && /\b(?:header|signature)\b/i.test(goal) && !explicit) return
  const binary = format === 'hdf5' || format === 'parquet'
  if (!binary && !explicit && (size <= 1024 ** 2 || !available)) return
  if (!available) {
    if (
      !explicit &&
      format === 'hdf5' &&
      size <= 1024 ** 2 &&
      /^(?:inspect )?this table[.?!]*$/i.test(goal)
    )
      return
    throw Error(
      'Analyzing this file from storage needs the personal Podman inspection runner. No file was downloaded.',
    )
  }
  const question = goal
    .replace(/[.?!]+$/, '')
    .replace(/^(?:(?:please|can you|could you) )?/i, '')
    .replace(/^show me /i, 'show ')
    .replace(/^(?:use|using|in) (?:the )?(?:podman|runner)(?: to |[,:]? )/i, '')
    .replace(
      /(?: (?:in podman|with podman|using podman|from storage|on the server|no download|without downloading(?: it)?))+$/i,
      '',
    )
    .replace(/^(?:in|using|from) this table,? /i, '')
    .replace(/^(?:what is|what's) (?:inside|in) this table$/i, 'inspect this table')
  if (
    /^(?:(?:inspect|describe|summari[sz]e|profile|inventory) )?this table$|^(?:(?:what|which) |(?:show|list) (?:the )?)?(?:columns|fields|datasets|dimensions|schema)(?: are (?:there )?)? ?(?:of|in|does) this table(?: have)?$|^how many (?:rows|columns|records|datasets)(?: are (?:there )?)? ?(?:in|does) this table(?: have)?$/i.test(
      question,
    )
  )
    return { format, field: null }
  const field = summaryField(question)
    ?.replace(/^(?:dataset|column) /i, '')
    .replace(/^["'\x60]|["'\x60]$/g, '')
  if (!field || field === 'this table' || !/^[\p{L}\p{N}_ .()+%:/-]{1,100}$/u.test(field))
    throw Error('Ask to inspect this file or summarize one exact column or HDF5 dataset path.')
  return { format, field }
}

export function storageSnapshot(
  report: StorageReport,
  source: Source,
  size: number,
  target: StoragePlan,
): Snapshot {
  const {
    result: { plan, fields, stats },
    environment: env,
    image,
  } = report
  const invalid = new Error(
    'The returned file, field or totals did not match this request. No result saved.',
  )
  if (
    plan.size !== size ||
    plan.sha256 !== source.sha256 ||
    plan.field !== target.field ||
    plan.format !== target.format ||
    ![image, env.script, env.lock].every((x) => /^[a-f0-9]{64}$/.test(x)) ||
    !fields.length ||
    fields.length > 64 ||
    (plan.field === null) !== (stats === null)
  )
    throw invalid
  const title = target.format.toUpperCase()
  const proof =
    'Local Podman · NumPy ' +
    env.numpy +
    ' · h5py ' +
    env.h5py +
    ' · PyArrow ' +
    env.pyarrow +
    '\nImage ' +
    image +
    '\nReader ' +
    env.script +
    '\nDependency lock ' +
    env.lock
  const base = { name: 'stored-summary.txt', inspection: source }
  if (!stats) {
    const names = fields.map(
      (f) => f.name + ' · ' + (f.shape.join(' × ') || 'scalar or null') + ' · ' + f.kind,
    )
    const rows = fields
      .slice(0, 8)
      .map((f) => ({ label: f.name, value: f.shape.length ? f.shape[0] : 0 }))
    const note =
      fields.length +
      ' ' +
      (plan.format === 'hdf5' ? 'datasets' : 'columns') +
      ' · To plot a distribution, ask to summarize an exact name from this list in the same file.'
    return {
      ...base,
      chart: { title: title + ' inventory', axis: 'First dimension', synthetic: false, rows },
      text: [note, ...names, proof].join('\n'),
    }
  }
  const { bins, edges, observed, missing, zeros, mean, sd } = stats
  const field = fields[0]
  if (
    fields.length !== 1 ||
    field.name !== target.field ||
    field.kind !== 'numeric' ||
    field.shape.reduce((n, d) => n * d, 1) !== observed + missing ||
    bins.reduce((a, b) => a + b, 0) !== observed ||
    ![1, 8].includes(bins.length) ||
    edges.length !== bins.length + 1 ||
    zeros > observed ||
    !Number.isFinite(mean) ||
    (sd !== null && !Number.isFinite(sd))
  )
    throw invalid
  const rows = bins.map((value, i) => ({
    label:
      bins.length === 1
        ? String(edges[0])
        : i + 1 + '. [' + edges[i] + ', ' + edges[i + 1] + (i === bins.length - 1 ? ']' : ')'),
    value,
  }))
  const note =
    title +
    ' · ' +
    field.shape.join(' × ') +
    ' · Observed ' +
    observed +
    ' · Missing ' +
    missing +
    ' · Zeros ' +
    zeros +
    ' · Mean ' +
    Number(mean.toPrecision(8)) +
    ' · Sample SD ' +
    (sd === null ? 'undefined' : Number(sd.toPrecision(8))) +
    ' · Range ' +
    edges[0] +
    ' to ' +
    edges.at(-1) +
    '. ' +
    (field.shape.length === 2 ? 'All matrix entries pooled. ' : '') +
    (plan.format === 'hdf5'
      ? 'NaNs count as missing. Numeric fill values are included.'
      : plan.format === 'parquet'
        ? 'Nulls and NaNs count as missing.'
        : 'Blanks, NA, N/A, null, NaN and a single dot count as missing.')
  return {
    ...base,
    chart: {
      title: 'Distribution of ' + field.name,
      axis: 'Histogram · records',
      rows,
      synthetic: false,
    },
    text: [note, 'Field ' + field.name, ...rows.map((r) => r.label + ': ' + r.value), proof].join(
      '\n',
    ),
  }
}
