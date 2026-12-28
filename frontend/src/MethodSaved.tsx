import type { Turn } from './api'
import { Attempts, CodeProgress } from './CodeResult'
import type { GeneratedPlan } from './generatedCode'

// The chat entry for turning an analysis into a method.
export function MethodSaved({
  turn,
  plan,
  progress,
  open,
}: {
  turn: Turn
  plan: GeneratedPlan
  progress: string
  open?: (id: string) => void
}) {
  const running = turn.status === 'running'
  return (
    <>
      <div className="question">{turn.question}</div>
      {running && (
        <CodeProgress plan={plan} stage={progress || 'Waiting to start'} since={turn.created} />
      )}
      {!running && turn.status !== 'complete' && (
        <p className="notice">{turn.notice || 'Stopped. Nothing was saved.'}</p>
      )}
      {plan.saved && (
        <section className="generated" aria-label="Saved method">
          <p className="code-label" data-passed>
            <strong>{plan.label}</strong>{' '}
            {plan.writer && plan.writer + ' wrote this program. '}It found the known answer in
            made-up data and now runs on new files without a model.
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Estimate</th>
                  <th>Planted</th>
                  <th>Found</th>
                </tr>
              </thead>
              <tbody>
                {plan.found?.map((r) => (
                  <tr key={r.name}>
                    <td>{r.name}</td>
                    <td>{r.planted}</td>
                    <td>{r.found}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {!running && !!plan.steps?.length && (
        <Attempts turn={turn.id} count={plan.steps.length} />
      )}
      {plan.saved && open && (
        <div className="tools">
          <button className="subtle" onClick={() => open(plan.saved!)}>
            Open method
          </button>
        </div>
      )}
    </>
  )
}
