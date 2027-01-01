import { useEffect, useRef, useState } from 'react'
import { ArrowLeftRight, TriangleAlert, Users } from 'lucide-react'
import { api } from './api'
import {
  alsoApart,
  geneValues,
  groupWarnings,
  kindText,
  moveKind,
  peopleText,
  sizeOf,
  titlesText,
  type GroupAnswer,
  type GroupCard,
  type Kind,
  type Rules,
} from './studyGroups'
import { studyLabel } from './geoStudies'
import { change, CopyState, useStudies } from './PublicDatasets'
import './sample-groups.css'

// The saved tables of a study that a question reads, and the groups that an earlier answer used.
// Unsure if it isn't known yet whether a file comes from a study.
export type StudyRequest = {
  files: string[]
  unsure?: boolean
  earlier?: { question: string; rules: Rules }
  // The finding that the study should repeat. Then the groups have to be confirmed.
  repeat?: { project: string; entry: string; step: number; estimate: string }
}
export type AskingModel = { route: string; reasoning: string; modelVersion?: string; name: string }
type Wish = { question: string; rules?: Rules; comment?: string; withoutGenes?: boolean }

// Asks for the groups, applies changes and knows which question they were made for.
export function useGroups(study: StudyRequest | undefined, { name, ...model }: AskingModel) {
  const [answer, setAnswer] = useState<GroupAnswer>()
  const [problem, setProblem] = useState('')
  const [work, setWork] = useState<'' | 'asking' | 'changing'>('')
  const [asked, setAsked] = useState('')
  // The question that got no answer, and the model that wrote the rules on the card.
  const [failed, setFailed] = useState('')
  const [author, setAuthor] = useState(name)
  const [skipped, skip] = useState(false)
  // The question for which the researcher goes on without a gene that wasn't saved.
  const without = useRef<string>(undefined)
  const latest = useRef(0)
  useEffect(() => () => void latest.current++, [])

  async function send(wish: Wish, about: string) {
    const n = ++latest.current
    const applying = !!wish.rules && !wish.comment
    if (wish.withoutGenes) without.current = about
    setWork(applying ? 'changing' : 'asking')
    setProblem('')
    try {
      const found = await api<GroupAnswer>('public-datasets/groups', 'POST', {
        files: study!.files, question: wish.question, ...model,
        ...(wish.rules && { rules: wish.rules }), ...(wish.comment && { comment: wish.comment }),
        ...(study!.repeat && { repeat: study!.repeat }), ...(without.current === about && { withoutGenes: true }),
      })
      if (n !== latest.current) return
      // A change of the rules asks no model, so what it said about the first groups stays.
      setAnswer((was) => (applying && found.groups && was?.why ? { ...found, why: was.why } : found))
      if (!applying) setAuthor(name)
      setAsked(about)
      setWork('')
      return true
    } catch (e) {
      if (n !== latest.current) return
      setProblem(e instanceof Error ? e.message : 'The samples could not be read. Try again.')
      setFailed(about)
      setWork('')
    }
  }
  const card = answer?.groups ?? undefined
  return {
    answer, card, problem, work, asked, failed, author, skipped, skip, send,
    unsure: !!study?.unsure && !answer,
    must: !!study?.repeat,
    // Nothing is left to choose for this question.
    settled: (question: string) =>
      !study || (!work && (skipped || (asked === question && !answer?.few && (answer?.kind === 'none' || !!card)))),
  }
}
export type GroupWork = ReturnType<typeof useGroups>

export function SampleGroups({ groups, model, question, busy, fresh, renew }: {
  groups: GroupWork
  model: string
  question: string
  busy: boolean
  // Ask again from the question alone. Without genes, the study stays as it was saved.
  fresh: (withoutGenes?: boolean) => void
  // Takes the new tables of a study to which genes were added.
  renew?: (files: { file: string; name: string }[]) => Promise<void>
}) {
  const { answer, card, problem, work, author, skipped } = groups
  const [wish, setWish] = useState('')
  const still = busy || !!work
  const waiting = work === 'asking' && (
      <p className="sample-wait" role="status">
        <span className="paper-spin" aria-hidden="true" />{' '}
        {groups.unsure
          ? 'Looking at the files…'
          : card
            ? model + ' changes the rules…'
            : (groups.must ? 'Solvio looks for samples that are also in the first data. ' : '') +
              model + ' reads what the study recorded about its samples and proposes which ones to use…'}
      </p>
    )
  if (waiting && !card) return waiting
  if (skipped)
    return (
      <p>
        The program will choose the samples itself, and the answer will say that you didn’t confirm them.{' '}
        <button className="link" type="button" disabled={still} onClick={() => groups.skip(false)}>
          Choose them after all
        </button>
      </p>
    )
  if (!answer)
    return problem ? (
      <Without problem={problem} still={still} again={() => fresh()} skip={groups.must ? undefined : () => groups.skip(true)} />
    ) : null
  if (answer.kind === 'same')
    return (
      <section className="sample-groups" aria-label="Samples to confirm">
        <div>
          <strong>This study can’t repeat the finding</strong>
          <p role="alert">{answer.why}</p>
        </div>
      </section>
    )
  if (answer.kind === 'none') return null
  if (answer.kind === 'genes')
    return <MissingGenes answer={answer} still={still} problem={problem} without={() => fresh(true)} renew={renew} />
  async function change() {
    const text = wish.trim()
    if (!text || still) return
    const done = await groups.send(
      card ? { question, rules: card.rules, comment: text } : { question: question + '\n\nAbout the samples: ' + text },
      groups.asked,
    )
    // What was typed stays if it could not be done.
    if (done) setWish('')
  }
  const correct = (
    <div className="sample-wish">
      <label htmlFor="sample-wish">{card ? 'Is something wrong?' : 'Is it recorded in another way?'}</label>
      <div>
        <input
          id="sample-wish"
          maxLength={1000}
          value={wish}
          disabled={still}
          placeholder={card ? 'For example, women only, or leave out the repeats' : 'For example, the titles say who smokes'}
          onChange={(e) => setWish(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
            // Enter would start the question.
            e.preventDefault()
            void change()
          }}
        />
        <button className="subtle" type="button" disabled={still || !wish.trim()} onClick={() => void change()}>
          {card ? 'Change the rules' : 'Ask again'}
        </button>
      </div>
    </div>
  )
  if (!card)
    return (
      <Without
        problem={problem || answer.why}
        still={still}
        again={() => fresh()}
        skip={groups.must ? undefined : () => groups.skip(true)}
      >
        {answer.kind !== 'several' && correct}
      </Without>
    )
  return (
    <section className="sample-groups" aria-label="Samples to confirm" aria-busy={!!work}>
      <div>
        <strong>{card.groups.length > 1 ? 'Check the groups' : 'Check the samples'}</strong>
        <p>
          {author} wrote these rules, and a program applied them to all {card.total.toLocaleString('en-US')} samples of{' '}
          {studyLabel(card.accession, card.title)}. A wrong group is the one mistake that no later check can find.{' '}
          <button className="link" type="button" disabled={still} onClick={() => fresh()}>
            Propose again
          </button>
        </p>
      </div>
      {answer.same && <p className="sample-same">{answer.same}</p>}
      {answer.why && (
        <p className="sample-same">
          <b>Compared with the first groups, says {author}:</b> {answer.why}
        </p>
      )}
      <Groups card={card} still={still} apply={(rules) => void groups.send({ question, rules }, groups.asked)} />
      {answer.few && <p role="alert">{answer.few}</p>}
      {problem && <p role="alert">{problem}</p>}
      {card.note && <p role="status">{card.note}</p>}
      {correct}
      {waiting}
    </section>
  )
}

// A tumor study holds chosen genes only. The missing ones can be added from here.
function MissingGenes({ answer, still, problem, without, renew }: {
  answer: GroupAnswer
  still: boolean
  problem: string
  without: () => void
  renew?: (files: { file: string; name: string }[]) => Promise<void>
}) {
  const { copies } = useStudies()
  const [asked, setAsked] = useState('')
  const [busy, setBusy] = useState(false)
  const [trouble, setTrouble] = useState('')
  const copy = asked ? copies.find((c) => c.id === asked) : undefined
  const genes = answer.genes ?? []
  const named = genes.length > 3 ? genes.length + ' genes' : genes.join(' and ')
  const told = (e: unknown) => setTrouble(e instanceof Error ? e.message : 'Something went wrong. Try again.')
  const taken = useRef('')
  useEffect(() => {
    if (copy?.state !== 'ready' || taken.current === copy.id || !renew) return
    taken.current = copy.id
    renew(copy.result?.files ?? []).catch(told)
  }, [copy?.state])
  async function add() {
    setBusy(true)
    setTrouble('')
    try {
      const next = await change('public-datasets/copies', 'POST', { accession: answer.study, ...answer.place, genes })
      setAsked(next.copy ?? '')
    } catch (e) {
      told(e)
    }
    setBusy(false)
  }
  return (
    <section className="sample-groups" aria-label="Genes to add">
      <div>
        <strong>
          The {answer.place ? 'saved study lacks' : 'study has no values for'} {genes.length > 1 ? 'genes' : 'a gene'}
        </strong>
        <p>{answer.why}</p>
        {(trouble || problem || copy?.state === 'failed') && <p role="alert">{trouble || problem || copy?.problem}</p>}
      </div>
      {copy?.state === 'waiting' ? (
        <CopyState copy={copy} />
      ) : (
        <div className="task-actions">
          {answer.place && renew && (
            <button className="subtle" type="button" disabled={still || busy} onClick={() => void add()}>
              Add {named} to the study
            </button>
          )}
          <button className="link" type="button" disabled={still || busy} onClick={without}>
            Go on without {genes.length > 1 ? 'them' : 'it'}
          </button>
        </div>
      )}
    </section>
  )
}

function Without({ problem, still, again, skip, children }: {
  problem: string
  still: boolean
  again: () => void
  skip?: () => void
  children?: React.ReactNode
}) {
  return (
    <section className="sample-groups" aria-label="Samples to confirm">
      <div>
        <strong>The samples couldn’t be chosen</strong>
        <p role="alert">{problem}</p>
      </div>
      {children}
      <div className="task-actions">
        <button className="link" type="button" disabled={still} onClick={again}>
          Try again
        </button>
        {skip && (
          <button className="link" type="button" disabled={still} onClick={skip}>
            Go on without confirming the samples
          </button>
        )}
      </div>
    </section>
  )
}

const SHOWN = 6

function Groups({ card, still, apply }: { card: GroupCard; still: boolean; apply: (rules: Rules) => void }) {
  const [every, setEvery] = useState(false)
  // A change replaces the menu that it was made in, so the focus goes to the one that took its place.
  const body = useRef<HTMLDivElement>(null)
  const changed = useRef<{ menu: string; before: GroupCard; said: string }>(undefined)
  const [said, say] = useState('')
  useEffect(() => {
    const last = changed.current
    if (still || !last) return
    const menu = [...(body.current?.querySelectorAll('select') ?? [])].find((s) => s.dataset.menu === last.menu)
    // It may be in the part of the list that isn't shown.
    if (!menu && !every && card.left.length > SHOWN) return setEvery(true)
    changed.current = undefined
    menu?.focus()
    if (card !== last.before) say(last.said)
  }, [still, card, every])
  function change(menu: string, said: string, rules: Rules) {
    changed.current = { menu, before: card, said }
    say('')
    apply(rules)
  }
  const several = card.groups.length > 1
  const names = card.groups.map((g) => g.name)
  const place = (kind: Kind, at: number) => (
    <li key={kind.id}>
      <span>
        {kindText(kind)}
        {kind.moved && <em> · moved by you</em>}
        {titlesText(kind) && <small>{titlesText(kind)}</small>}
      </span>
      <b>{kind.samples.toLocaleString('en-US')}</b>
      {!kind.unusable && !kind.shared && (
        <select
          aria-label={'Where these samples go: ' + kindText(kind)}
          data-menu={kind.id}
          value={at}
          disabled={still}
          onChange={(e) => {
            const to = +e.target.value
            change(
              kind.id,
              kindText(kind) + (to < 0 ? ': left out.' : ': moved to ' + names[to] + '.'),
              moveKind(card.rules, kind, at, to),
            )
          }}
        >
          {names.map((n, i) => (
            <option key={i} value={i}>
              {n}
            </option>
          ))}
          <option value={-1}>Left out</option>
        </select>
      )}
    </li>
  )
  const numbered = JSON.stringify([card.groups, card.left, card.every]).includes('#')
  const left = every ? card.left : card.left.slice(0, SHOWN)
  const facts = [...card.beside].sort((a, b) => +b.chosen - +a.chosen)
  const main = facts.filter((b) => b.chosen)
  const table = (rows: typeof facts) => (
    <div className="sample-facts">
      <table>
        <thead>
          <tr>
            <th scope="col">Also recorded</th>
            {names.map((n, i) => (
              <th scope="col" key={i}>
                {n}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((b) => (
            <tr key={b.fact}>
              <th scope="row">{b.fact}</th>
              {b.groups.map((g, i) => (
                <td key={i}>{g}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  return (
    <div className="sample-body" ref={body}>
      <p className="sample-said" role="status">
        {said}
      </p>
      <div className="sample-columns">
        {card.groups.map((g, i) => (
          <section key={i} aria-label={g.name}>
            <h4>{g.name}</h4>
            <p>{sizeOf(g)}</p>
            <small>Rule: {g.rule}</small>
            <ul>{g.kinds.map((k) => place(k, i))}</ul>
          </section>
        ))}
      </div>
      {numbered && <small>“#” stands for any number.</small>}
      {card.every && <p>Only samples where {card.every}.</p>}
      {several && (
        <label className="sample-compare">
          <ArrowLeftRight size={16} aria-hidden="true" /> Compared with{' '}
          <select
            data-menu="compare"
            value={card.rules.compare}
            disabled={still}
            onChange={(e) =>
              change('compare', 'Compared with ' + names[+e.target.value] + '.', { ...card.rules, compare: +e.target.value })
            }
          >
            {names.map((n, i) => (
              <option key={i} value={i}>
                {n}
              </option>
            ))}
          </select>
        </label>
      )}
      {!!card.left.length && (
        <section aria-label="Left out" className="sample-left">
          <h4>Left out · {card.left.reduce((n, k) => n + k.samples, 0).toLocaleString('en-US')}</h4>
          <ul>{left.map((k) => place(k, -1))}</ul>
          {card.left.length > SHOWN && (
            <button className="link" type="button" onClick={() => setEvery(!every)}>
              {every ? 'Show fewer' : 'Show all ' + card.left.length + ' kinds'}
            </button>
          )}
        </section>
      )}
      {groupWarnings(card).map((w) => (
        <p key={w} className="sample-warning">
          <TriangleAlert size={16} aria-hidden="true" /> <span>{w}</span>
        </p>
      ))}
      <p className="sample-note">
        <Users size={16} aria-hidden="true" />{' '}
        <span>
          {peopleText(card.person, card.groups)}
          {card.scale && ' ' + geneValues(card.scale)} {alsoApart(card)}
        </span>
      </p>
      {!!main.length && table(main)}
      {facts.length > main.length && (
        <details>
          <summary>{main.length ? 'Other facts' : 'What else was recorded'} for these samples</summary>
          {table(facts.slice(main.length))}
        </details>
      )}
    </div>
  )
}
