import { download, type MeasurementSpec, type MeasurementReview } from './api'
import { methodsRecord, methodsText, type BrowserCalculation } from './methodsRecord'

export function MeasurementMethods({
  spec,
  execution,
}: {
  spec: MeasurementSpec
  execution: MeasurementReview | BrowserCalculation
}) {
  const record = methodsRecord(spec, execution)
  const text = methodsText(record)
  const engine = record.runtime?.engine ?? 'plan'
  const name = 'methods-' + engine + '-v' + spec.version
  const identifiers = [
    'Input SHA-256 ' + record.input,
    'Project method SHA-256 ' + record.method,
    ...(record.paired ? ['Paired record SHA-256 ' + record.paired.digest] : []),
    ...(record.runtime
      ? Object.entries(record.runtime).map(([key, value]) => key + ' ' + value)
      : []),
  ].join('\n')
  return (
    <details className="measurement-methods">
      <summary>
        {engine === 'plan'
          ? 'Planned methods'
          : engine === 'pyodide'
            ? 'Browser methods'
            : 'Verified methods'}{' '}
        &amp; reproducibility
      </summary>
      <p>{text}</p>
      <div className="pipeline-input">
        <button
          className="subtle"
          onClick={() => download(name + '.txt', text + '\n\n' + identifiers + '\n', 'text/plain')}
        >
          Save methods
        </button>
        <button
          className="subtle"
          onClick={() =>
            download(name + '.json', JSON.stringify(record, null, 2), 'application/json')
          }
        >
          Methods JSON
        </button>
      </div>
      <small>
        Includes labels, aggregate counts and checksums. For replay, download the matching v
        {record.version} input separately from project Artifacts. Keep individual observations
        private.
      </small>
    </details>
  )
}
