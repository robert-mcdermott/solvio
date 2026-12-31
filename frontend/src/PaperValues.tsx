import { createContext, useContext } from 'react'
import { ArrowUpRight, BookOpenText } from 'lucide-react'
import './paper-table.css'

/** A place in a paper that an earlier step of a research task found. */
export type PaperPlace = {
  turn: string
  source: number
  // The passage. Without it, the abstract was used.
  note?: number
  paper: string
  by: string
  url: string
  where: string
  quote: string
}
/** A value that a step took from a paper. */
export type PaperValue = PaperPlace & {
  what: string
  value: string
  // In a report: the step that used it and the one that found it.
  step?: number
  found?: number | null
}

/** Opens a place in a paper beside the chat. */
export const OpenPlace = createContext<((place: Pick<PaperPlace, 'turn' | 'source' | 'note'>) => void) | undefined>(undefined)

export function PlaceLink({ place }: { place: PaperPlace }) {
  const open = useContext(OpenPlace)
  const text = [place.by || place.paper, place.where].filter(Boolean).join(' · ')
  if (open)
    return (
      <button type="button" className="link place" title={'“' + place.quote + '”\n' + place.paper} onClick={() => open(place)}>
        <BookOpenText size={14} aria-hidden="true" /> {text}
      </button>
    )
  return place.url ? (
    <a className="link place" target="_blank" rel="noreferrer" href={place.url} title={'“' + place.quote + '”'}>
      {text} <ArrowUpRight size={14} aria-hidden="true" />
    </a>
  ) : (
    <span>{text}</span>
  )
}

/** The values that an analysis took from papers, each with the passage it comes from. */
export function PaperValues({ values, title = 'Taken from papers' }: { values?: PaperValue[]; title?: string }) {
  if (!values?.length) return null
  return (
    <div className="paper-values" role="note" aria-label={title}>
      <strong>{title}</strong>
      <ul>
        {values.map((v, i) => (
          <li key={i}>
            <span>
              {v.what}: <b>{v.value}</b>
              {v.step && <small> · used in step {v.step}</small>}
            </span>
            <q>{v.quote.length > 260 ? v.quote.slice(0, 259).trimEnd() + '…' : v.quote}</q>
            <PlaceLink place={v} />
          </li>
        ))}
      </ul>
    </div>
  )
}
