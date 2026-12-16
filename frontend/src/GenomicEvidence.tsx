import type { Turn } from './api'
import './association.css'

type Context = NonNullable<NonNullable<Turn['plan']['findingRef']>['genomic']>
export function GenomicEvidence({
  context: c,
  links,
  inspect,
}: {
  context: Context
  links?: Turn['genomicLinks']
  inspect?: (i: number) => void
}) {
  function citations(type: 'genes' | 'pathways' | 'variant', value = '') {
    if (!links || !inspect) return null
    const rows = links.filter((r) => (type === 'variant' ? r.variant : r[type].includes(value)))
    return rows.length ? (
      rows.map(({ source }) => (
        <button className="cite" key={source} onClick={() => inspect(source - 1)}>
          PubMed {source}
        </button>
      ))
    ) : (
      <small> No exact excerpt match</small>
    )
  }
  return (
    <section className="association-genes">
      <strong>Genomic evidence · {c.build}</strong>
      <p>
        {c.map.source} · {c.genes.length} overlapping genes · {c.library.source} · {c.total} pathway
        memberships
      </p>
      {links && <p>Selected rsID {citations('variant')}</p>}
      {c.genes.map((g) => (
        <p key={g}>
          <b>{g}</b> {citations('genes', g)}
        </p>
      ))}
      {!c.genes.length && (
        <p>No protein-coding span overlaps this position. No nearest gene was assigned.</p>
      )}
      {c.total > 0 && (
        <details>
          <summary>
            Pathway memberships · {c.pathways.length} of {c.total} in stable ID order
          </summary>
          {c.pathways.map((p) => (
            <p key={p.id}>
              <b>{p.name}</b> · {p.id} · {p.genes.join(', ')} {citations('pathways', p.id)}
            </p>
          ))}
        </details>
      )}
      <p className="fine">
        {links
          ? 'Links show literal mentions in retained abstracts.'
          : 'Synthesis will include these symbols and up to eight pathway names.'}{' '}
        Verify the uploaded rsID and position. Gene overlap, membership and text matches cannot
        establish mechanism or pathway activity.
      </p>
    </section>
  )
}
