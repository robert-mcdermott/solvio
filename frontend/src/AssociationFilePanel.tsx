import { useState, useEffect, useRef } from 'react'
import { AssociationPanel } from './AssociationPanel'
import type { ImportEvent, Output, Settings } from './associationFile'

export function AssociationFilePanel({ file, exit }: { file: File; exit: () => void }) {
  const [data, ready] = useState<Extract<ImportEvent, { total: number }>>()
  const [status, update] = useState('Reading GWAS summary statistics…')
  const [error, fail] = useState('')
  const task = useRef<{ resolve: (r: Output) => void; reject: (e: Error) => void } | null>(null)
  const worker = useRef<Worker | null>(null)
  useEffect(() => {
    const w = new Worker(new URL('./association.worker.ts', import.meta.url), { type: 'module' })
    worker.current = w
    w.onmessage = ({ data }: MessageEvent<ImportEvent>) => {
      if ('progress' in data)
        update('Reading associations · ' + data.progress.toLocaleString('en-US') + ' rows')
      else if ('preview' in data) ready(data)
      else {
        if ('result' in data) task.current?.resolve(data.result)
        else if (task.current) task.current.reject(Error(data.error))
        else fail(data.error)
        task.current = null
      }
    }
    w.onerror = () => fail('Could not start or complete the browser analysis. Reopen the file.')
    w.postMessage(file)
    return () => {
      w.terminate()
      worker.current = null
    }
  }, [file])
  function analyze(...options: Settings) {
    return new Promise<Output>((resolve, reject) => {
      task.current = { resolve, reject }
      worker.current!.postMessage(options)
    })
  }
  if (error || !data)
    return (
      <div className="line-length dataset-loading">
        <p role={error ? 'alert' : 'status'}>{error || status}</p>
        <button className="link" onClick={exit}>
          Close analysis
        </button>
      </div>
    )
  return (
    <AssociationPanel
      table={data.preview}
      total={data.total}
      regionalFile={data.regional}
      execute={analyze}
      exit={exit}
    />
  )
}
