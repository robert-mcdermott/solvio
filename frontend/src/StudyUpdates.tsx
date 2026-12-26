import { useEffect, useRef, useState } from 'react'
import { api, type Attachment } from './api'
import type { Inventory } from './libraryInput'
import type { Snapshot } from './resultSummary'
import type { Source } from './storageSummary'
import { compareCopies, pinOf } from './dataPreparation'
import { submitStorage } from './LibraryTask'
import { checkedPin, studyInputs, studySummary, type StudyCheck } from './studyCheck'
import type { VisitSchedule } from './visitSchedule'
import { StudyCheckReport } from './StudyCheckReport'

type Job = {
  context: string
  source: Attachment
  automatic: boolean
  question: string
  guide?: string
  schedule?: VisitSchedule
  protocol?: Source
  ids: string[]
  attempted?: string
  saved?: string
}
type Status = { job: Job; message: string; report?: StudyCheck; running?: boolean }

export function useStudyUpdates(
  context: string,
  project: string | undefined,
  idle: boolean,
  lock: (value: boolean) => void,
  save: (result: Snapshot, question: string) => Promise<void>,
) {
  const [status, setStatus] = useState<Status>()
  const current = useRef<Job | undefined>(undefined)
  const working = useRef(false)
  const pending = useRef(false)
  const session = useRef(context)
  session.current = context
  const view = status?.job.context === context ? status : undefined
  const valid = (job: Job) => job === current.current && session.current === job.context
  function stop() {
    current.current = undefined
    pending.current = false
    setStatus(undefined)
  }
  useEffect(() => {
    stop()
    return () => {
      current.current = undefined
    }
  }, [context])

  async function check(job: Job, manual = false) {
    if (working.current || !valid(job)) return
    working.current = true
    pending.current = false
    let locked = false
    function show(message: string, report?: StudyCheck, running = false) {
      if (valid(job)) setStatus({ job, message, report, running })
    }
    try {
      if (manual) show('Checking study versions…', undefined, true)
      const inventory = await api<Inventory>('files')
      if (!valid(job)) return
      if (job.guide && !job.protocol) job.protocol = checkedPin(inventory.files, job.guide)
      const { original, latest, key, content, changed } = studyInputs(
        inventory,
        job.source,
        project,
      )
      job.ids = original.map((f) => f.id)
      if (!manual && (key === job.attempted || !available.current)) return
      job.attempted = key
      if (job.saved === content) return show('These versions have already been analyzed.')
      locked = true
      lock(true)
      show('Checking observations, dates and study rules…', undefined, true)
      const report = await api<StudyCheck>('files/validate-study', 'POST', {
        sources: latest.map(pinOf),
        protocol: job.protocol,
        schedule: job.schedule,
      })
      if (!valid(job)) return
      if (!report.passed)
        return show('Analysis paused. Resolve the flagged study records first.', report)
      const plan = job.source.storedPlan!
      if (
        report.tables.some((table, i) => {
          const field = (column: string) =>
            plan.bindings?.find((b) => b.source === i && b.column === column)?.field ?? column
          return (
            (plan.key && field(table.key) !== plan.key) ||
            (plan.visit && table.visit && field(table.visit) !== plan.visit)
          )
        })
      )
        return show(
          'The validation keys differ from the saved model. Specify matching key and visit columns in the protocol.',
          report,
        )
      if (!changed) return show('No new data since the selected analysis.', report)
      if (job.automatic && report.tables.some((t) => t.participants !== report.shared))
        return show(
          'Automatic analysis paused because participant coverage differs. Review the files and explicitly request a rerun on the latest data if this is expected.',
          report,
        )
      show('Refitting the earlier and latest versions with the same model…', report, true)
      const snapshot = await compareCopies(
        original,
        latest,
        job.source,
        studySummary(report, original),
        submitStorage,
        () => valid(job),
        true,
      )
      if (!snapshot || !valid(job)) return
      const fresh = await api<Inventory>('files')
      if (!valid(job)) return
      if (studyInputs(fresh, job.source, project).key !== key) {
        pending.current = job.automatic
        return show('The files changed during computation. The outdated result was discarded.')
      }
      await save(
        snapshot,
        job.automatic
          ? 'Automatic analysis of ' +
              latest.map((f) => f.name + ' v' + f.versions[0].number).join(', ')
          : job.question,
      )
      job.saved = content
      show('Saved the updated analysis in this chat.', report)
    } catch (e) {
      if (!job.ids.length) job.automatic = false
      show((e as Error).message)
    } finally {
      working.current = false
      if (locked && session.current === job.context) lock(false)
    }
  }

  const available = useRef(idle)
  available.current = idle
  const tick = useRef(() => {})
  tick.current = () => {
    const job = current.current
    if (job?.automatic && valid(job) && available.current && !document.hidden) void check(job)
  }
  useEffect(() => {
    if (!view?.job.automatic) return
    const id = window.setInterval(() => tick.current(), 60000)
    return () => window.clearInterval(id)
  }, [view?.job])
  useEffect(() => {
    if (idle && pending.current) tick.current()
  }, [idle])

  function start(
    source: Attachment,
    question: string,
    automatic: boolean,
    guide?: string,
    schedule?: VisitSchedule,
  ) {
    if (working.current) throw Error('Wait for the current study check to finish.')
    const job = { context, source, question, automatic, guide, schedule, ids: [] }
    current.current = job
    void check(job, true)
  }
  function versionSaved(id: string) {
    const job = current.current
    if (!job?.automatic || !valid(job) || !job.ids.includes(id)) return false
    pending.current = true
    tick.current()
    return true
  }

  return {
    start,
    stop,
    versionSaved,
    watching: view?.job.automatic,
    panel: view && (
      <section className="research-files library-reply" aria-label="Study updates">
        <header>
          <strong>{view.job.automatic ? 'Automatic study updates' : 'Study update'}</strong>
          <button type="button" className="link" onClick={stop}>
            {view.job.automatic ? 'Stop automatic analysis' : 'Dismiss'}
          </button>
        </header>
        {view.job.automatic && (
          <small>
            While this chat is open and idle, check new versions of the selected inputs after upload
            and every minute. Compare each update with the selected analysis.
          </small>
        )}
        <p role="status">{view.message}</p>
        {view.report && (
          <details open={!view.report.passed}>
            <summary>Study checks · {view.report.shared} shared IDs</summary>
            <StudyCheckReport report={view.report} />
          </details>
        )}
        {!view.running && (
          <button
            type="button"
            className="link"
            disabled={!idle}
            onClick={() => void check(view.job, true)}
          >
            Check now
          </button>
        )}
      </section>
    ),
  }
}
