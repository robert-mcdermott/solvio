import { useState } from 'react'
import { Eye, EyeOff, ImageOff, X } from 'lucide-react'
import { labQuery, type ResearchModel } from './api'
import { limits, listNames, type Picture, type ShownPicture } from './pictures'
import './pictures.css'

function Thumbnail({ picture, source }: { picture: Picture; source: string }) {
  const [gone, lose] = useState(false)
  if (gone)
    return (
      <span className="picture-gone">
        <ImageOff /> No longer available
      </span>
    )
  return (
    <a
      // The copy that the model got.
      href={'/api/files/versions/' + picture.version + '/picture' + labQuery}
      target="_blank"
      rel="noreferrer"
      aria-label={'Open ' + picture.name}
    >
      <img src={source} alt="" loading="lazy" onError={() => lose(true)} />
    </a>
  )
}

// The pictures of a question, above its text.
export function QuestionPictures({ turn, pictures }: { turn: string; pictures: ShownPicture[] }) {
  return (
    <div className="question-pictures">
      {pictures.map((p, i) => (
        <figure key={p.version}>
          <Thumbnail picture={p} source={'/api/pictures/questions/' + turn + '/' + i + labQuery} />
          <figcaption>
            {p.name} <span>· v{p.number}</span>
            {limits(p).map((note) => (
              <small key={note}>{note}</small>
            ))}
          </figcaption>
        </figure>
      ))}
    </div>
  )
}

// Says before sending which model sees which picture, or that it can't.
export function PictureNote({ pictures, model, seeing, blocked, models, choose, leave }: {
  pictures: Picture[]
  model: ResearchModel
  // The models that can see pictures. Undefined until the server has said so.
  seeing?: string[]
  // This server can't answer questions about pictures at all.
  blocked?: boolean
  models: ResearchModel[]
  choose: (route: string) => void
  // Leaves out the pictures of the last question.
  leave?: () => void
}) {
  const names = listNames(pictures)
  const able = models.filter((m) => seeing?.includes(m.id))
  const sees = !seeing || seeing.includes(model.id)
  return (
    <div className="picture-note" role="status" data-warning={!sees}>
      {sees ? <Eye /> : <EyeOff />}
      <span>
        {blocked
          ? 'Questions about pictures aren’t available on this server.'
          : !seeing
            ? 'About ' + names
            : sees
              ? model.model + ' will see ' + names + '.'
              : model.model + ' can’t see pictures. ' +
                (able.length ? 'Use one that can:' : 'No model here can. Ask your administrator to add one.')}
      </span>
      {!sees &&
        able.slice(0, 3).map((m) => (
          <button type="button" className="subtle" key={m.id} onClick={() => choose(m.id)}>
            {m.model}
          </button>
        ))}
      {leave && (
        <button type="button" className="icon" aria-label="Leave the picture out" title="Leave the picture out" onClick={leave}>
          <X />
        </button>
      )}
    </div>
  )
}
