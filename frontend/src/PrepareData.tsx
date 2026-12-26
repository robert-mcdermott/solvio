import { StudyChecks } from './PreparationAudit'
import { useEffect, useRef, useState } from 'react'
import { api, type Attachment } from './api'
import type { Entry, Inventory } from './libraryInput'
import type { Snapshot } from './resultSummary'
import type { submitStorage } from './LibraryTask'
import { availableRules, changeLabel, compareCopies, pinOf, type Review } from './dataPreparation'

type Props = {
  inputs: Entry[]
  guide?: { kind: 'dictionary' | 'recipe'; file: Entry }
  cancel: () => void
  stored?: {
    source: Attachment
    save: (snapshot: Snapshot) => Promise<void>
    submit: typeof submitStorage
  }
  onCopy?: (inventory: Inventory, copy: Entry) => void
}
type Prepared = { index: number; file: Entry; reason: string }
const endpoint = (file: Entry) => 'files/versions/' + file.versions[0].id + '/prepare'

export function PrepareData({ inputs, cancel, stored, onCopy, guide }: Props) {
  const [reviews, setReviews] = useState<(Review | string)[]>()
  const [busy, setBusy] = useState('')
  const [problem, fail] = useState('')
  const [prepared, setPrepared] = useState<Prepared>()
  const active = useRef(true)
  const recipe = guide?.kind === 'recipe'
  const guidance = guide ? { [guide.kind]: pinOf(guide.file) } : {}
  const identity = inputs.map((f) => f.versions[0].id).join(',') + JSON.stringify(guidance)
  useEffect(() => {
    active.current = true
    let live = true
    async function inspect() {
      const results: (Review | string)[] = []
      for (const file of inputs) {
        if (!live) return
        try {
          results.push(
            await api<Review>(endpoint(file), 'POST', { source: pinOf(file), ...guidance }),
          )
        } catch (e) {
          results.push((e as Error).message)
        }
      }
      if (live) setReviews(results)
    }
    void Promise.resolve().then(inspect)
    return () => {
      live = false
      active.current = false
    }
  }, [identity])

  async function rerun(copy: Prepared) {
    if (!stored) return
    setBusy('Refitting the original and prepared data with the same model…')
    fail('')
    try {
      const revised = inputs.map((f, i) => (i === copy.index ? copy.file : f))
      const snapshot = await compareCopies(
        inputs,
        revised,
        stored.source,
        copy.reason,
        stored.submit,
        () => active.current,
      )
      if (snapshot && active.current) await stored.save(snapshot)
    } catch (e) {
      if (active.current) fail((e as Error).message)
    } finally {
      if (active.current) setBusy('')
    }
  }

  async function apply(index: number, review: Review, selected: number[]) {
    if (busy || prepared) return
    if (!selected.length || selected.length > 12)
      return fail('Select one to twelve corrections for this copy.')
    setBusy('Verifying the original version and saving a separate copy…')
    fail('')
    try {
      const file = inputs[index]
      const next = await api<Inventory & { prepared: string }>(endpoint(file), 'POST', {
        source: pinOf(file),
        ...guidance,
        review: review.review,
        apply: selected,
      })
      if (!active.current) return
      const copy = next.files.find((f) => f.versions[0].id === next.prepared)
      if (!copy || copy.id === file.id || copy.project !== file.project)
        throw Error('Check the library before retrying. I could not verify the new copy.')
      const reason =
        'Prepared from ' +
        file.name +
        ' v' +
        file.versions[0].number +
        ' (SHA-256 ' +
        file.versions[0].sha256 +
        '). Changes by original row count · ' +
        selected.map((i) => changeLabel(review.rules[i], review)).join(', ') +
        (guide
          ? ' · ' +
            guide.kind +
            ' ' +
            guide.file.name +
            ' v' +
            guide.file.versions[0].number +
            ' (SHA-256 ' +
            guide.file.versions[0].sha256 +
            ')'
          : '') +
        '. Other inputs and the original files are unchanged.'
      const saved = { index, file: copy, reason }
      setPrepared(saved)
      onCopy?.(next, copy)
      if (stored) await rerun(saved)
    } catch (e) {
      if (active.current) fail((e as Error).message)
    } finally {
      if (active.current) setBusy('')
    }
  }
  return (
    <section className="research-files library-reply" aria-label="Data preparation">
      <header>
        <strong>Prepare a separate dataset</strong>
        <button className="link" type="button" disabled={!!busy} onClick={cancel}>
          {prepared ? 'Done' : 'Cancel'}
        </button>
      </header>
      {prepared ? (
        <p>Saved {prepared.file.mention} · v1. The original is unchanged.</p>
      ) : !reviews ? (
        <p role="status">Checking source versions and looking for corrections…</p>
      ) : (
        <>
          {guide && (
            <p>
              {recipe ? 'Saved recipe' : 'Study dictionary'} · {guide.file.name} v
              {guide.file.versions[0].number}
              {recipe && ' · Check that units and coding match. The saved steps will run together.'}
            </p>
          )}
          <p>
            Review each change against your codebook and study protocol. Only checked changes will
            be applied.{' '}
            {stored && 'Change one input at a time to isolate its effect on the estimate.'}
          </p>
          {reviews.map((review, index) => {
            const file = inputs[index]
            const rules =
              typeof review === 'string'
                ? []
                : availableRules(review, index, stored?.source.storedPlan)
            return (
              <article key={file.id}>
                <strong>
                  {file.name} · v{file.versions[0].number}
                </strong>
                {typeof review === 'string' ? (
                  <p role="alert">{review}</p>
                ) : (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      void apply(
                        index,
                        review,
                        recipe
                          ? rules.map(({ i }) => i)
                          : new FormData(e.currentTarget).getAll('rule').map(Number),
                      )
                    }}
                  >
                    <p>
                      {review.rows} rows ·{' '}
                      {file.project
                        ? 'Copies are visible to the same project.'
                        : 'Copies stay in your personal library.'}
                    </p>
                    {review.study && review.validation && (
                      <StudyChecks
                        study={review.study}
                        checks={review.validation}
                        violations={review.violations}
                      />
                    )}
                    {!!review.conflicts && (
                      <p>
                        {review.conflicts} keys have conflicting records. Resolve them at the source
                        before linking. No rows will be removed.
                      </p>
                    )}
                    {recipe && rules.length !== review.rules.length ? (
                      <p role="alert">
                        This recipe would alter a protected study key or unit. Check the mapping
                        before preparing this file.
                      </p>
                    ) : !rules.some(({ rule }) => rule.count) ? (
                      <p>
                        No supported changes found. Extreme measurements and missing lab results are
                        left as recorded.
                      </p>
                    ) : (
                      <>
                        {rules.map(({ rule, i }) => (
                          <label key={i} style={{ display: 'block', marginBlock: '.6rem' }}>
                            <input
                              name="rule"
                              type="checkbox"
                              value={i}
                              disabled={!!busy || recipe}
                              defaultChecked={
                                recipe ||
                                rule.kind === 'missing' ||
                                rule.kind === 'blank' ||
                                rule.kind === 'encode'
                              }
                            />{' '}
                            {changeLabel(rule, review)}
                            <small>
                              {rule.kind === 'blank' || rule.kind === 'encode'
                                ? ' Exact dictionary matches only.'
                                : rule.kind === 'duplicates'
                                  ? ' Confirm these are duplicate entries rather than independent replicates.'
                                  : rule.kind === 'missing'
                                    ? ' Standard NA, N/A, NaN, null or dot tokens in numeric fields.'
                                    : rule.kind === 'binary'
                                      ? ' Confirm the meaning of both levels.'
                                      : ' Possible missing code among otherwise nonnegative numbers. Confirm its meaning first.'}
                            </small>
                          </label>
                        ))}
                        <button type="submit" disabled={!!busy || !!review.violations}>
                          {stored ? 'Save copy and compare results' : 'Save cleaned copy'}
                        </button>
                      </>
                    )}
                  </form>
                )}
              </article>
            )
          })}
        </>
      )}
      {busy && <p role="status">{busy}</p>}
      {problem && <p role="alert">{problem}</p>}
      {prepared && stored && !busy && problem && (
        <button type="button" onClick={() => void rerun(prepared)}>
          Retry comparison
        </button>
      )}
    </section>
  )
}
