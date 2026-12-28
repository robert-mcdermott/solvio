import { useEffect, useRef, useState } from 'react'
import { workerState, type CodeWorker } from './generatedCode'

/** The workers that can run generated code. Checks again while someone is looking. */
export function WorkerStatus({ workers, refresh }: {
  workers: CodeWorker[]
  refresh: () => Promise<unknown>
}) {
  const [failed, setFailed] = useState(false)
  const latest = useRef(refresh)
  latest.current = refresh
  useEffect(() => {
    let current = true
    const check = () => latest.current().then(
      () => { if (current) setFailed(false) },
      () => { if (current) setFailed(true) },
    )
    void check()
    const timer = window.setInterval(() => void check(), 10_000)
    return () => {
      current = false
      window.clearInterval(timer)
    }
  }, [])
  if (failed) return <p className="workers">Couldn’t check the workers. Trying again.</p>
  return (
    <ul className="workers" aria-label="Workers">
      {workers.map(w => (
        <li key={w.name} data-state={w.state}>
          <strong>{w.name}</strong> {workerState(w.state)}
        </li>
      ))}
    </ul>
  )
}
