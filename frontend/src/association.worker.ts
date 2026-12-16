import {
  analyzeAssociations,
  regionalExtract,
  associationExport,
  type Variant,
} from './association'
import {
  scanAssociations,
  rankFile,
  displayStudy,
  type Output,
  type Preview,
  type Settings,
} from './associationFile'
import { annotate, geneExport, type Annotation } from './locus'
import { harmonize, type Comparison } from './harmonization'
import type { Dataset } from './dataset'

import { checkReference, type ReferenceCheck } from './variantReference'

let reference: ReferenceCheck | undefined
let input: File | Dataset
let preview: Preview
let result: Output
let map: Annotation | undefined
let comparison: Comparison | undefined
const progress = (count: number) => self.postMessage({ count })

const commands = {
  async open(source: File | Dataset) {
    input = source
    preview =
      source instanceof File
        ? await scanAssociations(source, progress)
        : { preview: source, total: source.rows.length, regional: regionalExtract(source) }
    return preview
  },
  async plot(settings: Settings) {
    reference = undefined
    map = undefined
    comparison = undefined
    result =
      input instanceof File
        ? await rankFile(input, preview, settings, progress)
        : analyzeAssociations(input, ...settings)
    return displayStudy(result.figure)
  },
  exportTests() {
    return associationExport(result.figure, result.missing)
  },
  annotate({ genes, ranks }: { genes: Annotation['genes']; ranks?: number[] }) {
    map = annotate(result.figure, genes)
    return ranks ? { ...map, names: ranks.map((r) => map!.names[r - 1]) } : map
  },
  exportGenes() {
    if (!map) throw Error('Reopen the gene map.')
    return geneExport(result.figure, map)
  },
  locate(query: { id: string } | { gene: string }) {
    const key = 'id' in query ? query.id.trim().toLowerCase() : ''
    const index =
      'gene' in query
        ? (map?.names.findIndex((row) => row.includes(query.gene)) ?? -1)
        : result.figure.variants.findIndex((v) => v.name.toLowerCase() === key)
    if (index < 0) throw Error('No observed test matched that identifier.')
    return { variant: result.figure.variants[index], genes: map?.names[index] ?? [] }
  },
  async reference(file: File) {
    reference = undefined
    reference = await checkReference(result.figure, file, progress)
    return reference.summary
  },
  checkRank(rank: number) {
    return reference?.lookup(rank) ?? ''
  },
  exportReference() {
    if (!reference) throw Error('Choose a reference first.')
    return reference.exportChecks()
  },
  previewB(file: File) {
    comparison = undefined
    return scanAssociations(file, progress)
  },
  async compare({ file, source, settings }: { file: File; source: Preview; settings: Settings }) {
    comparison = undefined
    const b = await rankFile(file, source, settings, progress)
    comparison = harmonize(result.figure, b.figure, b.missing)
    return comparison.summary
  },
  match(v: Variant) {
    return comparison?.match(v)
  },
  exportPairs() {
    if (!comparison) throw Error('Compare the studies first.')
    return comparison.exportPairs()
  },
  clearComparison() {
    comparison = undefined
  },
}

type Commands = typeof commands
export type Study = <K extends keyof Commands>(
  method: K,
  ...args: Parameters<Commands[K]>
) => Promise<Awaited<ReturnType<Commands[K]>>>
self.onmessage = async ({
  data: { id, method, args },
}: MessageEvent<{ id: number; method: keyof Commands; args: unknown[] }>) => {
  try {
    const value = await Reflect.apply(commands[method], null, args)
    self.postMessage({ id, value })
  } catch (e) {
    self.postMessage({ id, error: (e as Error).message })
  }
}
