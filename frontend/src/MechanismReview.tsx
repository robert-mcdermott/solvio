import { useState } from 'react'
import type { Turn } from './api'
import './mechanism.css'

type Review = NonNullable<Turn['plan']['referenceReview']>

function PubMed({ id }: { id: string }) {
  return (
    <a href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'} target="_blank" rel="noreferrer">
      PMID {id}
    </a>
  )
}

function TissueProfile({
  profile,
  source,
}: {
  profile: NonNullable<Review['mechanism']>['expression']
  source?: string
}) {
  const [all, expand] = useState(false)
  const rows = profile?.rows
  if (!profile || !rows?.length) return null
  const max = rows[0].ntpm || 1
  return (
    <div className="tissue-profile">
      <strong>Tissue RNA · nTPM</strong>
      <p className="fine">
        Consensus values from HPA and GTEx. Bar lengths are relative to the highest value for this
        gene.
      </p>
      <div className={all ? 'tissue-all' : ''}>
        {rows.slice(0, all ? rows.length : 5).map((row) => (
          <div className="tissue-row" key={row.name}>
            <span>{row.name}</span>
            <span aria-hidden="true">
              <i style={{ width: (100 * row.ntpm) / max + '%' }} />
            </span>
            <b>{row.ntpm.toLocaleString('en-US', { maximumFractionDigits: 3 })}</b>
          </div>
        ))}
      </div>
      <button type="button" className="link" aria-expanded={all} onClick={() => expand(!all)}>
        {all ? 'Show top five' : 'Show all ' + rows.length + ' tissues'}
      </button>
      <p className="fine">
        <a
          href={'https://v26.proteinatlas.org/' + profile.gene + '/tissue'}
          target="_blank"
          rel="noreferrer"
        >
          {source} · {profile.gene}
        </a>{' '}
        ·{' '}
        <a href="https://pubmed.ncbi.nlm.nih.gov/25613900/" target="_blank" rel="noreferrer">
          Uhlén et al. (2015)
        </a>{' '}
        ·{' '}
        <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">
          CC BY 4.0
        </a>
      </p>
    </div>
  )
}

export function MechanismReview({ result, atlas }: { result: Review; atlas?: string }) {
  const review = result.mechanism
  if (!review) return null
  const studies = review.associations
  const protein = result.lookups.find((r) => r.interactions)
  const pairs = protein?.interactions
  return (
    <section className="mechanism-review" aria-label="Biological hypotheses">
      <h3>Evidence grades · {review.trait}</h3>
      <p className="fine">
        Grades describe what each source supports in this investigation. They do not measure causal
        certainty or clinical validity.
      </p>
      {review.grades.map((row) => (
        <div className="evidence-grade" key={row.link}>
          <b>{row.link}</b> <span>{row.level}</span>
          <p>{row.basis}</p>
        </div>
      ))}
      {!!studies?.rows?.length && (
        <details>
          <summary>
            GWAS Catalog via Ensembl · {studies.rows.length} of {studies.total} eligible records
          </summary>
          <p className="fine">
            Exact labels first, then partial and other labels. Check the phenotype and original
            paper. Publication alerts exclude records from the grade.
          </p>
          {studies.rows.map((r, i) => (
            <p key={i}>
              <PubMed id={r.pmid} /> · {r.trait} · {r.match} label · reported p {r.p}
              {r.alert
                ? ' · Publication alert'
                : r.mentioned
                  ? ' · rsID also in retained excerpt'
                  : ''}
            </p>
          ))}
        </details>
      )}
      <TissueProfile profile={review.expression} source={atlas} />
      {pairs && pairs.rows.length > 0 && (
        <details>
          <summary>
            UniProt interactions · {pairs.rows.length} of {pairs.total} eligible partners
          </summary>
          <p className="fine">
            Reported experiments for {protein?.key}. Counts cannot establish direct binding or an
            effect of the variant.
          </p>
          {pairs.rows.map((pair) => (
            <p key={pair.accession + pair.symbol}>
              <a
                href={'https://www.uniprot.org/uniprotkb/' + pair.accession + '/entry'}
                target="_blank"
                rel="noreferrer"
              >
                {pair.symbol} · {pair.accession}
              </a>{' '}
              · {pair.experiments} experiments{' '}
              {pair.pmids.map((id) => (
                <span key={id}>
                  {' '}
                  · Co-mentioned in <PubMed id={id} />
                </span>
              ))}
            </p>
          ))}
        </details>
      )}
      {review.hypotheses.length > 0 && (
        <>
          <h3>Competing hypotheses</h3>
          <p className="fine">
            These explanations remain open and can coexist. Expand one to see what evidence would
            distinguish it.
          </p>
          {review.hypotheses.map((h) => (
            <details key={h.title}>
              <summary>
                {h.title}
                {h.leads?.length
                  ? ' · ' + h.leads.length + (h.leads.length === 1 ? ' passage' : ' passages')
                  : ''}
              </summary>
              <p>{h.basis}</p>
              {!!h.leads?.length && (
                <p className="fine">
                  Text matches only. Check which variant, outcome and direction each passage
                  describes.
                </p>
              )}
              {h.leads?.map((lead) => (
                <blockquote key={lead.pmid}>
                  <PubMed id={lead.pmid} /> ·{' '}
                  {lead.traitMention
                    ? 'Trait phrase in excerpt'
                    : 'Trait phrase absent from excerpt'}
                  <p>{lead.passage}</p>
                </blockquote>
              ))}
              <p>
                <b>What to check</b> · {h.test}
              </p>
            </details>
          ))}
        </>
      )}
    </section>
  )
}
