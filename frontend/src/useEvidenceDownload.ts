import { useEffect, useRef, useState } from 'react'
import { download, request, type Turn } from './api'

type Evidence = Pick<Turn, 'sources' | 'searches' | 'review' | 'claimAudit'>

// A tab may outlive a project grant, a session, or the chat itself.
export function useEvidenceDownload(turn: Turn, includeReview = false) {
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [turn.id])

  async function save(name: string, content: string, mime: string, additional: Turn[] = []) {
    if (pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setError('')
    setExporting(true)
    try {
      for (const item of [turn, ...additional]) {
        const response = await request(
          'runs/' + item.id + '/evidence' + (includeReview ? '?review=1' : ''),
          'GET',
          undefined,
          controller.signal,
        )
        const current: Evidence = await response.json()
        if (controller.signal.aborted) return
        if (
          JSON.stringify(current.sources) !== JSON.stringify(item.sources) ||
          JSON.stringify(current.searches) !== JSON.stringify(item.searches) ||
          (includeReview &&
            (JSON.stringify(current.review) !== JSON.stringify(item.review) ||
              JSON.stringify(current.claimAudit) !== JSON.stringify(item.claimAudit)))
        ) {
          setError('The saved records changed. Reopen this chat before exporting.')
          return
        }
      }
      download(name, content, mime)
    } catch {
      if (!controller.signal.aborted)
        setError('Could not verify access to this search. Reopen the chat and try again.')
    } finally {
      pending.current = null
      setExporting(false)
    }
  }
  return { save, error, exporting }
}
