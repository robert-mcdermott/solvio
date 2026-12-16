import { useState, useEffect } from 'react'
import { AssociationPanel } from './AssociationPanel'
import type { Preview } from './associationFile'
import type { Study } from './association.worker'
import type { Dataset } from './dataset'

export function AssociationFilePanel({
  file,
  exit,
  back,
}: {
  file: File | Dataset
  exit: () => void
  back?: () => void
}) {
  const [data, ready] = useState<Preview & { study: Study }>()
  const [status, update] = useState('')
  const [error, fail] = useState('')
  useEffect(() => {
    ready(undefined)
    fail('')
    const worker = new Worker(new URL('./association.worker.ts', import.meta.url), {
      type: 'module',
    })
    let sequence = 0
    const pending = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>()
    const study: Study = (method, ...args) =>
      new Promise((resolve, reject) => {
        const id = ++sequence
        pending.set(id, { resolve: resolve as (v: unknown) => void, reject })
        worker.postMessage({ id, method, args })
      })
    worker.onmessage = ({ data }) => {
      if ('count' in data) {
        update(data.count.toLocaleString('en-US') + ' rows read')
        return
      }
      const task = pending.get(data.id)
      pending.delete(data.id)
      if (!pending.size) update('')
      if (data.error) task?.reject(Error(data.error))
      else task?.resolve(data.value)
    }
    worker.onerror = () =>
      fail(
        'Could not complete the browser analysis. Close other large analyses and reopen the file.',
      )
    study('open', file).then(
      (preview) => ready({ ...preview, study }),
      (e) => fail(e.message),
    )
    return () => {
      worker.terminate()
      pending.clear()
    }
  }, [file])
  if (error || !data)
    return (
      <div className="line-length dataset-loading">
        <p role={error ? 'alert' : 'status'}>
          {error || status || 'Reading GWAS summary statistics…'}
        </p>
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
      study={data.study}
      status={status}
      exit={exit}
      back={back}
    />
  )
}
