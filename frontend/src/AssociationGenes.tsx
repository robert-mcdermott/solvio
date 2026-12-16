import type { Study } from './association.worker'
import { useState } from 'react'
import { download } from './api'
import { catalog, referenceText } from './referenceBundle'
import { parseTable, readDataset } from './dataset'
import type { AssociationFigure } from './association'
import {
  readGenes,
  readSets,
  annotate,
  enrich,
  geneExport,
  pathwayCSV,
  type Annotation,
  type Pathways,
} from './locus'

export type GeneResult = {
  map: Annotation
  rows?: Pathways
  genesHash?: string | null
  setsHash?: string
  builtIn?: string
  reactome?: ReturnType<typeof readSets>
}

function selectedPathways(report: GeneResult | undefined, index: number) {
  const names = report?.map.names[index]
  if (!names?.length) return []
  return report?.reactome?.filter((s) => names.some((g) => s.ids.includes(g))) ?? []
}
export function annotationNotes(report: GeneResult, index: number) {
  const { map: a, rows } = report
  const memberships = selectedPathways(report, index)
  return [
    ...(report.builtIn
      ? [
          'Human protein-coding spans · ' +
            report.builtIn +
            (report.reactome ? ' · ' + catalog.pathways.source : ''),
        ]
      : []),
    'One-based gene spans · ' +
      a.mapped +
      ' variants overlap ' +
      a.background.size +
      ' distinct genes. Selected overlap: ' +
      (a.names[index].slice(0, 5).join(', ') || 'none') +
      (a.names[index].length > 5 ? ' (first five)' : '') +
      '. Positional overlap does not identify a causal gene.',
    ...(report.genesHash ? ['Gene map SHA-256 ' + report.genesHash] : []),
    ...(report.setsHash ? ['GMT SHA-256 ' + report.setsHash] : []),
    ...(memberships.length
      ? [
          memberships.length +
            ' Reactome memberships for the selected overlap (up to three in library order) · ' +
            memberships
              .slice(0, 3)
              .map((s) => s.name)
              .join(' / ') +
            '. Membership alone does not show activity.',
        ]
      : []),
    ...(rows
      ? [
          'Exploratory pathway enrichment · ' +
            a.hits.size +
            ' genes with Bonferroni hits among ' +
            a.background.size +
            ' observed mapped genes. Upper-tail hypergeometric, BH across all ' +
            rows.length +
            ' sets. Linkage, gene size and uneven coverage can bias results.',
          ...rows
            .filter((r) => r.matched.length)
            .slice(0, 3)
            .map(
              (r) =>
                r.name +
                ' · ' +
                r.matched.length +
                ' of ' +
                r.size +
                ' mapped genes overlap · p ' +
                r.p.toPrecision(4) +
                ' · BH ' +
                r.q.toPrecision(4),
            ),
        ]
      : []),
  ]
}

export function AssociationGenes({
  study,
  perform,
  locateGene,
  f,
  index,
  report,
  show,
  synthetic,
  select,
  busy,
  wait,
}: {
  study: Study
  perform: (fn: () => Promise<void>) => Promise<void>
  locateGene: (gene: string) => void
  busy: boolean
  wait: (v: boolean) => void
  f: AssociationFigure
  index: number
  report?: GeneResult
  show: (r?: GeneResult) => void
  synthetic: boolean
  select: (i: number) => void
}) {
  const [error, fail] = useState('')
  const [query, filter] = useState('')
  const [page, setPage] = useState(0)
  const a = report?.map
  const rows = report?.rows
  const matches = rows?.filter((r) => r.name.toLowerCase().includes(query.trim().toLowerCase()))
  const installed = catalog[f.build]
  const memberships = selectedPathways(report, index)
  function mapGenes(genes: Annotation['genes']) {
    return study('annotate', {
      genes,
      ranks: f.variants.length < f.tested ? f.variants.map((v) => v.rank) : undefined,
    })
  }
  async function install() {
    fail('')
    wait(true)
    filter('')
    setPage(0)
    show(undefined)
    try {
      const [text, gmt] = await Promise.all([referenceText(f.build), referenceText('pathways')])
      const map = await mapGenes(readGenes(parseTable(text, '\t', true), f.build))
      const reactome = readSets(gmt)
      const installedMap = {
        map,
        reactome,
        builtIn: installed.source,
        genesHash: installed.sha256,
        setsHash: catalog.pathways.sha256,
      }
      show(installedMap)
      if (!f.regional && map.hits.size && map.hits.size < map.background.size)
        show({ ...installedMap, rows: enrich(map, reactome) })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  async function load(file: File, library: boolean) {
    fail('')
    wait(true)
    filter('')
    setPage(0)
    try {
      if (library && report) {
        show({ map: report.map, builtIn: report.builtIn, genesHash: report.genesHash })
        if (file.size > 8388608) throw Error('Use a GMT file up to 8 MiB.')
        const bytes = await file.arrayBuffer()
        const sets = readSets(new TextDecoder('utf-8', { fatal: true }).decode(bytes))
        const hash = await globalThis.crypto?.subtle?.digest('SHA-256', bytes)
        show({
          map: report.map,
          builtIn: report.builtIn,
          genesHash: report.genesHash,
          rows: enrich(report.map, sets),
          setsHash:
            hash &&
            Array.from(new Uint8Array(hash), (x) => x.toString(16).padStart(2, '0')).join(''),
        })
      } else {
        show(undefined)
        const table = await readDataset(file, true)
        show({ map: await mapGenes(readGenes(table, f.build)), genesHash: table.sha256 })
      }
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function demo() {
    // Fictional intervals and pathways are only offered for the embedded example.
    const genes = f.variants.map((v) => ({
      symbol: 'G' + v.name.slice(4),
      chr: v.chr,
      start: v.bp,
      end: v.bp + 100,
    }))
    const map = annotate(f, genes)
    const sets = readSets(
      'Example set A\tna\tG130\tG429\tG131\tG428\tG87\nExample set B\tna\tG429\tG207\tG380\tG556\nExample set C\tna\tG61\tG115\tG273',
    )
    show({ map, rows: enrich(map, sets) })
    filter('')
    setPage(0)
    fail('')
  }
  return (
    <details className="association-genes">
      <summary>
        Gene annotation{f.regional ? ' and pathway membership' : ' and pathway enrichment'}
      </summary>
      {!synthetic && (
        <div className="gene-overlap">
          <strong>
            Human · {f.build} · {installed.source} · {catalog.pathways.source}
          </strong>
          <p>
            {installed.count.toLocaleString('en-US')} unique protein-coding gene symbols and{' '}
            {catalog.pathways.count.toLocaleString('en-US')} pathways. Loaded from this
            installation. Exact symbol matches only.
          </p>
          <button className="subtle" type="button" disabled={busy} onClick={install}>
            Use built-in references
          </button>
        </div>
      )}
      <p>
        For custom annotation use a CSV or TSV with one row per gene and columns{' '}
        <code>gene, chromosome, start, end, build</code>. Coordinates are one-based, inclusive and
        on {f.build}. Overlap alone does not establish function.
      </p>
      <div className="study-actions">
        {synthetic ? (
          <button className="subtle" onClick={demo}>
            Try fictional gene sets
          </button>
        ) : (
          <label>
            Gene map{' '}
            <input
              type="file"
              disabled={busy}
              accept=".csv,.tsv"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) void load(file, false)
                e.target.value = ''
              }}
            />
          </label>
        )}
        {a && (
          <>
            <button
              className="subtle"
              disabled={busy}
              onClick={() =>
                perform(async () =>
                  download(
                    'gene-overlaps.csv',
                    synthetic ? geneExport(f, a) : await study('exportGenes'),
                    'text/csv',
                  ),
                )
              }
            >
              Export overlaps
            </button>
            <button
              disabled={busy}
              className="subtle"
              onClick={() => {
                show(undefined)
                fail('')
              }}
            >
              Remove annotation
            </button>
          </>
        )}
      </div>
      {busy && <p role="status">Checking file…</p>}
      {error && <p role="alert">{error}</p>}
      {a && (
        <>
          <p>
            {report?.builtIn && (
              <b>
                {report.builtIn}
                {report.reactome ? ' · ' + catalog.pathways.source : ''} ·{' '}
              </b>
            )}
            {a.mapped} of {f.tested} observed variants overlap {a.background.size} of{' '}
            {a.genes.length} genes.{' '}
            {f.regional
              ? 'Enrichment requires the full test set.'
              : a.hits.size + ' genes contain at least one Bonferroni hit.'}
          </p>
          {report.reactome && (
            <details className="gene-overlap">
              <summary>
                {f.variants[index].name} · {a.names[index].join(', ') || 'No overlap'} ·{' '}
                {memberships.length} pathway memberships
              </summary>
              <p>
                Membership follows gene overlap alone. It cannot establish pathway activity or
                enrichment.
              </p>
              <ul>
                {memberships.map((s) => (
                  <li key={s.name}>
                    {s.name} · {a.names[index].filter((g) => s.ids.includes(g)).join(', ')}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!f.regional && (
            <>
              <p>
                Exploratory over-representation uses all genes with an observed variant as
                background. One-sided hypergeometric test with Benjamini–Hochberg (BH) across all
                supplied sets. Linkage, gene size and coverage can bias these results.
              </p>
              {!synthetic &&
                (a.hits.size > 0 && a.hits.size < a.background.size ? (
                  <label>
                    Custom pathways · GMT with matching, case-sensitive gene IDs{' '}
                    <input
                      type="file"
                      disabled={busy}
                      accept=".gmt,.txt"
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) void load(file, true)
                        e.target.value = ''
                      }}
                    />
                  </label>
                ) : (
                  <p>Both hit and non-hit genes are needed for enrichment.</p>
                ))}
              {rows && matches && (
                <>
                  <div className="study-actions">
                    <input
                      aria-label="Filter pathways"
                      placeholder="Filter pathways"
                      value={query}
                      onChange={(e) => {
                        filter(e.target.value)
                        setPage(0)
                      }}
                    />
                    <button
                      className="subtle"
                      onClick={() => download('pathways.csv', pathwayCSV(a, rows), 'text/csv')}
                    >
                      Export all pathways
                    </button>
                  </div>
                  <p>
                    {matches.length} of {rows.length} sets · {rows.filter((r) => !r.size).length}{' '}
                    without background matches. Select a gene to inspect its strongest variant.
                  </p>
                  <div className="pathway-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Set</th>
                          <th>Hits / mapped</th>
                          <th>p</th>
                          <th>BH</th>
                          <th>Hit genes</th>
                        </tr>
                      </thead>
                      <tbody>
                        {matches.slice(page * 10, page * 10 + 10).map((r) => (
                          <tr key={r.name}>
                            <th scope="row">{r.name}</th>
                            <td>
                              {r.matched.length} / {r.size}
                            </td>
                            <td>{+r.p.toPrecision(4)}</td>
                            <td>{+r.q.toPrecision(4)}</td>
                            <td>
                              {r.matched.slice(0, 6).map((g) => (
                                <button
                                  className="link"
                                  key={g}
                                  onClick={() =>
                                    f.tested > f.variants.length
                                      ? locateGene(g)
                                      : select(a.names.findIndex((names) => names.includes(g)))
                                  }
                                >
                                  {g}
                                </button>
                              ))}
                              {r.matched.length > 6 ? ' +' + (r.matched.length - 6) : ''}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {matches.length > 10 && (
                    <div className="study-actions">
                      <button className="subtle" disabled={!page} onClick={() => setPage(page - 1)}>
                        Previous
                      </button>
                      Page {page + 1} of {Math.ceil(matches.length / 10)}
                      <button
                        className="subtle"
                        disabled={(page + 1) * 10 >= matches.length}
                        onClick={() => setPage(page + 1)}
                      >
                        Next
                      </button>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </>
      )}
    </details>
  )
}
