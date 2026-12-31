import { FileText, FileWarning, X } from 'lucide-react'
import { fileNames, pagesText, type PaperFile } from './paperFiles'
import './pictures.css'

// The PDFs of a question, above its text.
export function QuestionPapers({ papers }: { papers: PaperFile[] }) {
  return (
    <ul className="question-papers" aria-label="PDFs of this question">
      {papers.map((p) => (
        <li key={p.version}>
          <FileText size={15} aria-hidden="true" />
          {p.file} <span>· {['v' + p.number, pagesText(p.pages)].filter(Boolean).join(' · ')}</span>
        </li>
      ))}
    </ul>
  )
}

// Says before sending which model gets the text of which PDF, or why one can't be read.
export function PaperNote({ papers, model, leave }: {
  papers: PaperFile[]
  model: string
  // Leaves out the PDFs of the last question.
  leave?: () => void
}) {
  const bad = papers.find((p) => p.problem)
  return (
    <div className="picture-note paper-note" role="status" data-warning={!!bad}>
      {bad ? <FileWarning /> : <FileText />}
      <span>
        {bad
          ? bad.file + ': ' + bad.problem
          : model + ' gets the text of ' + fileNames(papers) + '. No search runs.'}
      </span>
      {leave && (
        <button
          type="button"
          className="icon"
          aria-label={papers.length > 1 ? 'Leave the PDFs out' : 'Leave the PDF out'}
          title={papers.length > 1 ? 'Leave the PDFs out' : 'Leave the PDF out'}
          onClick={leave}
        >
          <X />
        </button>
      )}
    </div>
  )
}
