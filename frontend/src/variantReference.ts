import { chrLabel, lengths, type AssociationFigure, type Variant } from './association.ts'
import { scanAssociations } from './associationFile.ts'
import { csvCell, csvDownload } from './csv.ts'

export const verdicts = {
  forward: 'Forward allele set',
  complement: 'Complement only',
  ambiguous: 'Palindromic pair',
  positionOnly: 'Position only · no study alleles',
  different: 'Incompatible allele set',
  position: 'Position mismatch',
  complex: 'Complex study alleles',
  multiple: 'Multiple reference rows',
  absent: 'Absent from reference',
  invalid: 'No rsID',
}
type Code = keyof typeof verdicts
type Mapping = { chr: number; bp: number; ref: string; alt: string }
const complement: Record<string, string> = { A: 'T', T: 'A', C: 'G', G: 'C' }
const rs = /^rs[1-9]\d{0,11}$/i
function verdict(v: Variant, m: Mapping | null | undefined): Code {
  if (!rs.test(v.name)) return 'invalid'
  if (m === undefined) return 'absent'
  if (m === null) return 'multiple'
  if (v.chr !== m.chr || v.bp !== m.bp) return 'position'
  if (!v.ea) return 'positionOnly'
  if (v.ea.length !== 1 || v.other.length !== 1) return 'complex'
  const matches = (a: string, b: string) =>
    (a === m.ref && b === m.alt) || (a === m.alt && b === m.ref)
  if (matches(v.ea, v.other)) return complement[v.ea] === v.other ? 'ambiguous' : 'forward'
  return matches(complement[v.ea], complement[v.other]) ? 'complement' : 'different'
}

export async function checkReference(
  f: AssociationFigure,
  file: File,
  progress?: (n: number) => void,
) {
  const index = new Map<string, number>()
  const mappings = new Array<Mapping | null | undefined>(f.tested)
  for (const v of f.variants) if (rs.test(v.name)) index.set(v.name.toLowerCase(), v.rank - 1)
  if (!index.size) throw Error('Map a column containing rsIDs before comparing a reference.')
  let n = 0
  await scanAssociations(file, progress, ({ columns, rows }) => {
    if (
      columns.map((x) => x.toLowerCase()).join(',') !== 'rsid,build,chr,bp,ref,alt' ||
      columns.length !== 6
    )
      throw Error('Use exactly these reference columns in order — rsid, build, chr, bp, ref, alt.')
    for (const [name, build, c, pos, r, a] of rows) {
      n++
      if (build !== f.build)
        throw Error(
          'Reference row ' + n + ' must use ' + f.build + '. No build conversion is performed.',
        )
      const label = c.toUpperCase().replace(/^CHR/, '')
      const chr = label === 'X' ? 23 : label === 'Y' ? 24 : Number(label)
      const bp = Number(pos),
        ref = r.toUpperCase(),
        alt = a.toUpperCase()
      if (
        !rs.test(name) ||
        !/^([1-9]|1\d|2[0-2]|X|Y)$/.test(label) ||
        !/^[1-9]\d*$/.test(pos) ||
        bp > lengths[f.build][chr - 1] ||
        ref === alt ||
        !(/^[ACGT]$/.test(ref) && /^[ACGT]$/.test(alt))
      )
        throw Error(
          'Check reference row ' +
            n +
            '. Use an rsID, a one-based chromosome position and two distinct single bases.',
        )
      const i = index.get(name.toLowerCase())
      if (i !== undefined) mappings[i] = mappings[i] === undefined ? { chr, bp, ref, alt } : null
    }
  })
  const counts: Partial<Record<Code, number>> = {}
  for (const v of f.variants) {
    const status = verdict(v, mappings[v.rank - 1])
    counts[status] = (counts[status] ?? 0) + 1
  }
  return {
    summary: { counts, total: n },
    lookup(rank: number) {
      const v = f.variants[rank - 1]
      return verdicts[verdict(v, mappings[rank - 1])]
    },
    exportChecks() {
      return csvDownload(f.tested, (start, end) => {
        const lines = start
          ? []
          : [
              [
                'rsID',
                'Build',
                'Study chr',
                'Study bp',
                'Effect allele',
                'Other allele',
                'Reference chr',
                'Reference bp',
                'REF',
                'ALT',
                'Check',
              ]
                .map(csvCell)
                .join(','),
            ]
        for (const v of f.variants.slice(start, end)) {
          const m = mappings[v.rank - 1]
          lines.push(
            [
              v.name,
              f.build,
              chrLabel(v.chr),
              v.bp,
              v.ea,
              v.other,
              m ? chrLabel(m.chr) : '',
              m?.bp ?? '',
              m?.ref ?? '',
              m?.alt ?? '',
              verdicts[verdict(v, m)],
            ]
              .map(csvCell)
              .join(','),
          )
        }
        return lines.join('\r\n')
      })
    },
  }
}
export type ReferenceCheck = Awaited<ReturnType<typeof checkReference>>
