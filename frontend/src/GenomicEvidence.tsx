import type { Turn } from './api'
import { MechanismReview } from './MechanismReview'
import './association.css'

type Context = NonNullable<NonNullable<Turn['plan']['findingRef']>['genomic']>
export function GenomicEvidence({
  context: c,
  validation,
  result,
  complete,
  links,
  inspect,
}: {
  context: Context
  validation?: NonNullable<Turn['plan']['findingRef']>['validation']
  result?: Turn['plan']['referenceReview']
  complete?: boolean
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
      {validation && (
        <div>
          {result ? (
            <>
              <p className={result.usable ? '' : 'notice'}>
                <a href={result.url} target="_blank" rel="noreferrer">
                  Ensembl · {validation.id}
                </a>{' '}
                · {result.time.slice(0, 10)}
                <br />
                <b>{result.reason}</b>
              </p>
              {result.alleles && (
                <p>
                  Forward mapping · {result.chrom}:{result.position} · {result.alleles.join('/')}
                  <br />
                  No study effect was verified or recoded.
                </p>
              )}
              <MechanismReview result={result} atlas={validation.atlas?.source} />
              {result.decision && !result.mechanism && (
                <>
                  <strong>Unresolved mechanism</strong>
                  <p>{result.decision}</p>
                </>
              )}
              {result.lookups.map((row) => (
                <details key={row.kind}>
                  <summary>
                    {row.kind} · {row.error || row.key}
                  </summary>
                  {row.key && (
                    <>
                      <p>
                        <a href={row.url} target="_blank" rel="noreferrer">
                          {row.title}
                        </a>{' '}
                        · {row.time.slice(0, 10)}
                      </p>
                      <p>{row.excerpt}</p>
                      {row.citations && (
                        <>
                          <p>
                            Function excerpt · {row.citations.pmids.length} distinct PubMed IDs ·{' '}
                            {row.citations.matched.length} in unflagged search results ·{' '}
                            {row.citations.variant.length} also naming the variant in the excerpt
                          </p>
                          {row.citations.pmids.map((id) => (
                            <span key={id}>
                              <a
                                href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'}
                                target="_blank"
                                rel="noreferrer"
                              >
                                PMID {id}
                              </a>
                              {row.citations?.variant.includes(id)
                                ? ' (variant mentioned)'
                                : row.citations?.matched.includes(id)
                                  ? ' (retrieved)'
                                  : ''}{' '}
                            </span>
                          ))}
                        </>
                      )}
                    </>
                  )}
                </details>
              ))}
              {result.lookups.some((hit) => hit.key) && (
                <p className="fine">
                  These summaries describe function. Whether this variant changes it remains
                  unresolved.
                </p>
              )}
            </>
          ) : complete ? (
            <p>No completed reference check.</p>
          ) : (
            <>
              <p>
                <b>Additional lookups after approval</b> · Check {validation.chrom}:
                {validation.position} locally against the Ensembl response.
              </p>
              {validation.trait && (
                <p>
                  Compare Ensembl phenotype records with “{validation.trait}” locally. For one
                  verified position with one eligible gene, inspect {validation.atlas?.source}{' '}
                  tissue RNA offline
                  {validation.databases.includes('UniProt')
                    ? ' and include interaction fields in the UniProt lookup'
                    : ''}
                  . Grades and hypotheses are assembled locally.
                </p>
              )}
              {validation.routes.map((r) => (
                <p key={r.kind}>
                  <b>{r.kind}</b> · {r.destination} · {r.query} · up to {r.requestLimit}{' '}
                  {r.requestLimit === 1 ? 'request' : 'requests'}
                  {r.identifiers && ' including returned ' + r.identifiers}
                </p>
              ))}
              {validation.databases.length > 0 && (
                <p>
                  {validation.symbol
                    ? validation.trait
                      ? 'Approved gene lookups run after the position check.'
                      : 'Function lookups run only for an unresolved link after the position check.'
                    : 'No single eligible gene overlaps. Only the position check will run.'}
                </p>
              )}
            </>
          )}
        </div>
      )}
      {validation && (complete || result) && !result?.usable ? (
        <p>Gene and pathway interpretation withheld.</p>
      ) : (
        <>
          <p>
            {c.map.source} · {c.genes.length} overlapping genes · {c.library.source} · {c.total}{' '}
            pathway memberships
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
            {!validation && 'Verify the uploaded rsID and position. '}Gene overlap, membership and
            text matches cannot establish mechanism or pathway activity.
          </p>
        </>
      )}
    </section>
  )
}
