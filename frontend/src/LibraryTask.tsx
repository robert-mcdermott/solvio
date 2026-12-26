import { PrepareData } from './PrepareData'
import { verifyClinicalProfile, verifyClinicalFit } from './clinicalDiscovery'
import { verifyReviewedFit } from './linkedSchema'
import { objectiveReview, type Roles } from './researchObjective'
import { suggestions, verifyMatch, type Discovery, type Suggestion } from './storedDiscovery'
import {
  methodName,
  type Partner,
  verifyStorage,
  storageSnapshot,
  type StoragePlan,
  type StorageReport,
} from './storageSummary'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Attachment } from './api'
import type { Snapshot } from './resultSummary'
import { verifyInspection, type Inspection } from './anndata'
import { ResultBridge } from './ChatResult'
import { GeneratedAnalysis } from './GeneratedStudy'
import type { Pipeline } from './workflowPipeline'
import type { GeneratedGoal } from './generatedAnalysis'
import type { Dataset } from './dataset'
import { schema } from './dataPlans'
import { libraryFile, type Entry } from './libraryInput'

type Pin = NonNullable<Attachment['inspection']>
export type FileTask = {
  entry: Entry
  prepare?: Attachment
  guide?: { kind: 'dictionary' | 'recipe'; file: Entry }
  other?: Entry
  additional?: Entry[]
  question: string
  goal: string
  program?: { table: Dataset; analysis: GeneratedGoal; pipeline?: Pipeline }
  anndata?: boolean
  storage?: StoragePlan
}

export async function submitStorage(
  pin: Pin,
  partner: Partner | undefined,
  plan: StoragePlan,
  discover = false,
) {
  return api<StorageReport>('files/versions/' + pin.id + '/summary', 'POST', {
    discover,
    source: pin,
    other: partner?.source,
    additional: partner?.additional?.map((p) => p.source),
    unit: plan.unit,
    window: plan.window,
    bindings: plan.bindings,
    visit: plan.visit,
    field: plan.field,
    previous: plan.previous,
    sheet: plan.sheet,
    otherSheet: plan.otherSheet,
    method: plan.method,
    family: plan.family,
    event: plan.event,
    participant: plan.participant,
    subgroup: plan.subgroup,
    site: plan.site,
    categorical: plan.categorical,
    key: plan.key,
    predictors: plan.predictors,
  })
}

export function LibraryTask({
  task,
  back,
  save,
  enabled,
  destination,
}: {
  task: FileTask
  back: () => void
  save: (s: Snapshot, clarification?: string) => Promise<void>
  destination?: {
    provider: string
    route: string
    model: string
    modelVersion: string
    reasoning: string
  }
  enabled: boolean
}) {
  const { entry, program, question } = task
  const v = entry.versions[0]
  const pin: Pin = { id: v.id, name: entry.name, number: v.number, sha256: v.sha256 }
  const other = task.other
  const second = other?.versions[0]
  const partner =
    other && second
      ? {
          source: { id: second.id, name: other.name, number: second.number, sha256: second.sha256 },
          size: second.size,
          additional: task.additional?.map(({ name, versions: [v] }) => ({
            source: { id: v.id, name, number: v.number, sha256: v.sha256 },
            size: v.size,
          })),
        }
      : undefined
  const fields = useMemo(() => (program ? schema(program.table) : []), [program])
  const alive = useRef(true)
  const [error, fail] = useState('')
  const [pending, wait] = useState(false)
  const [status, update] = useState('Verifying the stored file…')
  useEffect(() => {
    alive.current = true
    const controller = new AbortController()
    let worker: Worker | undefined
    async function inspect() {
      if (
        task.storage?.method === 'pipeline' ||
        (task.storage?.method === 'investigation' && !partner) ||
        task.storage?.objective
      ) {
        // Keep linked tables on the storage runner, including those found from the question.
        // Defer until the effect is committed, including in React strict mode.
        await Promise.resolve()
        if (!controller.signal.aborted) await run()
        return
      }
      if (program || task.anndata || task.storage || task.prepare) return
      const file = await libraryFile(v, entry.name, controller.signal)
      if (controller.signal.aborted) return
      update('Scanning the file in this browser…')
      worker = new Worker(new URL('./fileScan.worker.ts', import.meta.url), { type: 'module' })
      worker.onerror = () => {
        if (!controller.signal.aborted) fail('The file reader stopped. No calculation was saved.')
      }
      worker.onmessage = ({ data }) => {
        worker?.terminate()
        if (controller.signal.aborted) return
        if (data.error) {
          fail(data.error)
          return
        }
        wait(true)
        update('Saving summary in chat…')
        void save(data.result).catch((e) => {
          fail(e.message)
          wait(false)
        })
      }
      worker.postMessage({ file, version: v, goal: task.goal })
    }
    void inspect().catch((e) => {
      if (!controller.signal.aborted) fail(e.message)
    })
    return () => {
      controller.abort()
      alive.current = false
      worker?.terminate()
    }
    // The task holds a single immutable question and version until it is closed.
  }, [task])
  const [profile, setProfile] = useState<Discovery>()
  const review = useMemo(
    () => (profile && task.storage ? suggestions(profile, task.storage) : undefined),
    [profile, task.storage],
  )
  // A quick two-file request can also uncover visits. Let the researcher
  // resolve the endpoint in chat before choosing the observation unit.
  const objective =
    task.storage?.objective ??
    (profile?.panel
      ? task.goal.replace(/this table(?:,? (?:and|with|to|&) |, )this table/i, 'this table')
      : undefined)
  const [clarification, setClarification] = useState('')
  const [refinedGoal, setRefinedGoal] = useState('')
  const currentRequest = refinedGoal
    ? { ...task.storage!, objective: refinedGoal, relationshipOnly: false }
    : objective
      ? { ...task.storage!, objective }
      : task.storage
  const [draft, setDraft] = useState('')
  const [proposal, setProposal] = useState<Roles>()
  const [linkIndex, selectLink] = useState<number>()
  const link = profile?.links[linkIndex ?? (profile.links.length === 1 ? 0 : -1)]
  const objectivePlan =
    objective && profile
      ? objectiveReview(profile, currentRequest!, clarification, proposal, linkIndex)
      : undefined
  async function interpret() {
    if (!destination || !objective) return
    fail('')
    wait(true)
    update('Interpreting the research question…')
    try {
      const result = await api<{ plan: Roles }>('analysis/plan', 'POST', {
        ...destination,
        target: 'objective',
        question: objective,
      })
      if (!alive.current) return
      setClarification('')
      setProposal(result.plan)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function clarify(reply: string) {
    if (!profile || !currentRequest || !reply.trim()) return
    const next = objectiveReview(profile, currentRequest, reply.trim(), undefined, linkIndex)
    if (next.choices.length && !next.choice) {
      setRefinedGoal(('continuation' in next && next.continuation) || reply.trim())
      setClarification('')
      setProposal(undefined)
      setDraft('')
      fail('')
      return
    }
    setProposal(undefined)
    setClarification(reply.trim())
    setDraft('')
    fail('')
    if (next.choice && !next.review) void run(next.choice, reply.trim())
  }
  async function run(chosen?: Suggestion, reply = clarification) {
    wait(true)
    fail('')
    try {
      if (task.storage) {
        const request = task.storage
        if (request.discover && !chosen) {
          update(
            partner
              ? 'Checking shared identifiers and matching records…'
              : 'Checking fields and identifiers…',
          )
          const query = {
            format: request.format,
            field: null,
            key: request.key,
            window: request.window,
            bindings: request.bindings,
          }
          const response = await submitStorage(pin, partner, query, true)
          if (!alive.current) return
          verifyStorage(response, pin, v.size, query, partner, true)
          const data = response.result.discovery!
          if (request.clinicalLink) verifyClinicalProfile(request.clinicalLink, data)
          setProfile(data)
          if (request.objective) {
            const result = objectiveReview(data, request)
            if (!result.choice || result.review) return
            chosen = result.choice
          } else if (data.panel) return
          else chosen = suggestions(data, request).automatic
          if (!chosen) return
        }
        if (!alive.current) return
        const plan = chosen?.plan ?? request
        if (request.clinicalLink) verifyClinicalFit(request.clinicalLink, chosen?.plan, reply)
        if (request.reviewed) verifyReviewedFit(request.reviewed, chosen?.plan)
        update(
          chosen
            ? chosen.title + ' · Checking exclusions, model fit and sensitivity…'
            : 'Calculating estimates and checking the result…',
        )
        const report = await submitStorage(pin, partner, plan)
        if (!alive.current) return
        if (chosen) verifyMatch(chosen, report.result.fit)
        const snapshot = storageSnapshot(
          report,
          pin,
          v.size,
          plan,
          partner,
          chosen?.reason,
          request.reviewed?.labels,
        )
        await save(
          request.reviewed || (proposal && chosen === objectivePlan?.choice)
            ? { ...snapshot, objectivePlanner: true }
            : snapshot,
          [refinedGoal, reply].filter(Boolean).join('\n\n'),
        )
        return
      }
      const result = await api<Inspection>('files/versions/' + pin.id + '/anndata', 'POST', pin)
      if (!alive.current) return
      const { inventory, environment, image } = verifyInspection(result, pin.sha256)
      const fields = Object.values(inventory.fields)
      const rows = [
        { label: 'Observations', value: inventory.observations },
        { label: 'Variables', value: inventory.variables },
        { label: 'Layers', value: Object.keys(inventory.layers).length },
        { label: 'Annotation columns', value: fields.length },
        { label: 'Numeric annotations', value: fields.filter((f) => f.numeric).length },
        { label: 'Columns with missing values', value: fields.filter((f) => f.missing > 0).length },
        { label: 'Missing annotation cells', value: fields.reduce((n, f) => n + f.missing, 0) },
      ]
      await save({
        name: 'anndata-summary.txt',
        inspection: pin,
        chart: { title: 'AnnData inventory', axis: 'File inventory', synthetic: false, rows },
        text:
          'Verified in local Podman · X storage: ' +
          (inventory.X?.storage ?? 'absent') +
          ' · h5py ' +
          environment.h5py +
          ' · Image ' +
          image +
          ' · Script ' +
          environment.script +
          '\n' +
          rows.map((r) => r.label + ': ' + r.value).join('. '),
      })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const pipeline = program?.pipeline
  if (task.prepare)
    return (
      <PrepareData
        inputs={[entry, ...(other ? [other] : []), ...(task.additional ?? [])]}
        cancel={back}
        guide={task.guide}
        stored={{ source: task.prepare, save, submit: submitStorage }}
      />
    )
  if (program)
    return (
      <>
        {pipeline && (
          <section aria-label="Follow-up models" className="task-plan">
            <strong>
              R and Python · {entry.name} · v{v.number}
            </strong>
            <ol>
              {pipeline.stages.map(({ label, rows }, i) => (
                <li key={label}>
                  {i < pipeline.step ? 'Saved' : i === pipeline.step ? 'Current' : 'Next'} · {label}{' '}
                  · {rows} complete rows
                </li>
              ))}
            </ol>
            <p>
              Each step uses its own complete observations and needs approval. Saving its verified
              result opens the next step. These exploratory models do not adjust for one another or
              correct across steps.
            </p>
          </section>
        )}
        <ResultBridge.Provider value={(result) => save({ ...result, librarySource: pin })}>
          <GeneratedAnalysis
            key={program.pipeline?.step}
            table={program.table}
            fields={fields}
            enabled={enabled}
            source={pin}
            goal={program.analysis}
            text={question}
            back={back}
          />
        </ResultBridge.Provider>
      </>
    )
  return (
    <section className="task-plan" aria-label="Library analysis">
      <p className="question">{question}</p>
      <strong>
        {entry.name} · v{pin.number}
      </strong>
      {objective ? (
        <div className="stored-review objective-review">
          {partner && (
            <strong>
              {[partner, ...(partner.additional ?? [])]
                .map((p) => p.source.name + ' · v' + p.source.number)
                .join(' · ')}
            </strong>
          )}
          {refinedGoal && <p className="question">{refinedGoal}</p>}
          {clarification && <p className="question">{clarification}</p>}
          {pending ? (
            <p role="status">{status}</p>
          ) : objectivePlan && profile ? (
            <>
              <small>
                Inspected in Podman ·{' '}
                {profile.tables
                  .map((t) => t.rows + ' rows, ' + t.columns.length + ' fields')
                  .join(' · ')}
              </small>
              {partner && profile.links.length > 1 && (
                <label>
                  Match records by
                  <select
                    aria-label="Match records by"
                    value={linkIndex ?? ''}
                    onChange={(e) => {
                      selectLink(e.target.value === '' ? undefined : Number(e.target.value))
                      setProposal(undefined)
                      setRefinedGoal('')
                      setClarification('')
                      setDraft('')
                      fail('')
                    }}
                  >
                    <option value="">Choose a relationship</option>
                    {profile.links.map((l, i) => (
                      <option key={i} value={i}>
                        {[
                          l.key,
                          profile.tables[l.left].sheet,
                          profile.tables[l.right].sheet,
                          l.matched + ' matches',
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {profile.panel && (
                <p>
                  {profile.panel.common} participants share {profile.panel.key} across the files.{' '}
                  {profile.panel.matched} visits match on {profile.panel.visit} for{' '}
                  {profile.panel.participants} participants.
                </p>
              )}
              {link && (
                <p>
                  {link.matched} records match on <strong>{link.key}</strong>.{' '}
                  {profile.tables[link.left].rows - link.matched} unmatched in {entry.name} and{' '}
                  {profile.tables[link.right].rows - link.matched} in {partner?.source.name}.
                </p>
              )}
              {objectivePlan.choice ? (
                <>
                  <strong>{objectivePlan.choice.title}</strong>
                  <p>
                    Outcome · {objectivePlan.choice.plan.event ?? objectivePlan.choice.plan.field}
                    <br />
                    Exposure · {objectivePlan.choice.plan.predictors?.[0]}
                    <br />
                    Adjust for ·{' '}
                    {objectivePlan.choice.plan.predictors?.slice(1).join(', ') || 'No adjustments'}
                  </p>
                  <p>{objectivePlan.choice.reason}</p>
                  <button
                    type="button"
                    className="primary"
                    onClick={() => run(objectivePlan.choice)}
                  >
                    Run this analysis
                  </button>
                </>
              ) : (
                <>
                  <strong role="status">{objectivePlan.guidance}</strong>
                  {objectivePlan.choices.length > 0 && (
                    <div className="objective-fields">
                      {objectivePlan.choices.slice(0, 8).map((c) => (
                        <button key={c} type="button" className="subtle" onClick={() => clarify(c)}>
                          {c}
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
              <details>
                <summary>Available fields and missing values</summary>
                {profile.tables.some((t) => t.columns.some((c) => c.extreme)) && (
                  <p>
                    Extreme values fall more than three interquartile ranges beyond a quartile.
                    Check units and coding before treating them as errors.
                  </p>
                )}
                {profile.tables.map((t, i) => (
                  <div key={i}>
                    <strong>
                      {[entry, other, ...(task.additional ?? [])][t.source]?.name} {t.sheet}
                    </strong>
                    {t.columns.map((c) => (
                      <div key={c.name}>
                        {c.name} · {c.kind.replace('_', ' ')}
                        {c.repeated ? ' · repeated' : ''} · {c.missing} missing
                        {c.issue && ' · ' + c.issue.replaceAll('_', ' ')}
                        {!!c.extreme && ' · ' + c.extreme + ' extreme'}
                      </div>
                    ))}
                  </div>
                ))}
              </details>
              {(!partner || link || profile.panel) && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    clarify(draft)
                  }}
                >
                  <input
                    aria-label="Refine the research question"
                    placeholder={
                      objectivePlan.choices.length
                        ? 'Choose a field or type your answer…'
                        : 'Describe the association to investigate…'
                    }
                    value={draft}
                    maxLength={600}
                    onChange={(e) => setDraft(e.target.value)}
                  />
                  <button type="submit" className="primary" disabled={!draft.trim()}>
                    Continue
                  </button>
                </form>
              )}
              {(!partner || link || profile.panel) &&
                !objectivePlan.choice &&
                destination &&
                !proposal &&
                !refinedGoal &&
                !task.storage?.relationshipOnly &&
                !clarification &&
                objective.length <= 2000 &&
                !/\b(?:no model|offline|private|no ai)\b/i.test(objective) && (
                  <details>
                    <summary>Interpret the question with {destination.model}</summary>
                    <p>
                      Only the text below goes to the model. The column names from inspection and
                      the data stay out of this request. Review the proposed analysis before it
                      runs.
                    </p>
                    <blockquote>{objective}</blockquote>
                    <button type="button" className="subtle" onClick={interpret}>
                      Suggest a plan
                    </button>
                  </details>
                )}
            </>
          ) : error ? (
            <button type="button" className="subtle" onClick={() => run()}>
              Retry inspection
            </button>
          ) : (
            <p role="status">Inspecting fields and study design…</p>
          )}
        </div>
      ) : task.storage?.method === 'pipeline' ? (
        error ? (
          <button className="subtle" type="button" onClick={() => run()} disabled={pending}>
            Retry analysis
          </button>
        ) : (
          <p role="status">Reading from storage and checking the fit in R and Python…</p>
        )
      ) : task.storage ? (
        <>
          {partner && (
            <p>
              <strong>
                {[partner, ...(partner.additional ?? [])]
                  .map((p) => p.source.name + ' · v' + p.source.number)
                  .join(' · ')}
              </strong>{' '}
              {task.storage.key ? (
                <>
                  {' '}
                  · Match one-to-one on <strong>{task.storage.key}</strong>.
                </>
              ) : (
                ' · Check for a shared unique ID.'
              )}{' '}
              Unmatched rows are counted and excluded. Duplicate or missing keys stop the match.
            </p>
          )}
          {task.storage.discover && task.storage.discover !== 'explore' && (
            <p>
              Solvio will check the tables and run the analysis if there’s one clear match. You can
              choose here if several match.
            </p>
          )}
          {task.storage.sheet && <p>Worksheet · {task.storage.sheet}</p>}
          <p>
            {task.storage.method === 'investigation' ? (
              <>
                Investigate <strong>{task.storage.field ?? 'follow-up time'}</strong> in relation to{' '}
                <strong>{task.storage.predictors?.[0]}</strong>.{' '}
                {task.storage.predictors!.length > 1
                  ? 'Adjust for ' + task.storage.predictors!.slice(1).join(', ') + '. '
                  : task.storage.compareSites
                    ? 'Use an unadjusted model. '
                    : 'Review candidate adjustments first. '}
                {task.storage.compareSites &&
                  'Compare sites, check heterogeneity and refit after each site omission. '}
                {task.storage.subgroup
                  ? 'Test for differences by ' + task.storage.subgroup + '. '
                  : ''}
                {task.storage.family === 'cox'
                  ? 'Use follow-up duration and ' +
                    (task.storage.event ?? 'a verified event indicator') +
                    ' for survival analysis. '
                  : task.storage.family === 'repeated'
                    ? 'Account for repeated observations by ' +
                      (task.storage.participant ?? 'participant ID') +
                      '. '
                    : 'Check outcome coding and participant IDs before choosing the model. '}
                Check the model and missing data. For a multi-step investigation, compare
                adjustments and investigate influential observations.
              </>
            ) : task.storage.discover === 'explore' ? (
              <>
                Inspect columns, missing values and possible analyses. Choose what to estimate after
                inspection.
              </>
            ) : task.storage.discover === 'association' ? (
              <>
                Check the association between <strong>{task.storage.field}</strong> and{' '}
                <strong>{task.storage.predictors?.[0]}</strong>. Use Pearson correlation for two
                numeric measures or a Welch comparison for a numeric measure and two groups.
              </>
            ) : task.storage.method ? (
              <>
                {methodName[task.storage.method]} · {task.storage.field}{' '}
                {task.storage.method === 'groups'
                  ? 'by'
                  : task.storage.method === 'regression'
                    ? 'on'
                    : 'with'}{' '}
                {task.storage.predictors?.join(', ')}. Use complete rows and report 95% intervals.
                Check independence before relying on the estimates.
              </>
            ) : task.storage.field ? (
              <>
                Summarize all values in <strong>{task.storage.field}</strong> and plot a histogram.
              </>
            ) : (
              <>List up to 64 worksheets, datasets or columns and their dimensions.</>
            )}
          </p>
          <p>
            Solvio will verify and stream {((v.size + (partner?.size ?? 0)) / 1024 ** 2).toFixed(2)}{' '}
            MiB from storage to local Podman. Only the result and file details return to chat. No
            browser download or model call.
          </p>
          {pending ? (
            <p role="status">{status}</p>
          ) : profile && review ? (
            <section className="stored-review" aria-label="Dataset review">
              <strong>{review.guidance}</strong>
              {profile.tables.map((t, i) => (
                <details key={i} open={!review.options.length}>
                  <summary>
                    {t.source === 0 ? entry.name : other?.name}
                    {t.sheet ? ' · ' + t.sheet : ''} ·{' '}
                    {t.skipped
                      ? t.skipped === 'formula'
                        ? 'Skipped formulas or errors'
                        : 'Skipped invalid headers'
                      : t.rows + ' rows'}
                  </summary>
                  {t.columns.map((c) => (
                    <div key={c.name}>
                      {c.name} ·{' '}
                      {c.kind === 'blocked_id'
                        ? 'invalid or repeated ID'
                        : c.kind === 'binary_numeric'
                          ? 'two numeric levels'
                          : c.kind}{' '}
                      {c.repeated ? ' · repeated' : ''} · {c.missing} missing
                    </div>
                  ))}
                </details>
              ))}
              {review.options.map((item, i) => (
                <div className="stored-option" key={i}>
                  <strong>{item.title}</strong>
                  {item.context && <div>{item.context}</div>}
                  <small>{item.reason}</small>
                  <button type="button" className="subtle" onClick={() => run(item)}>
                    Analyze {item.plan.field} with {item.plan.predictors?.join(', ')}{' '}
                    {item.context && ' · ' + item.context}
                  </button>
                </div>
              ))}
              {review.limited && (
                <small>
                  Showing up to 12 choices. Name the fields or worksheet in your question to narrow
                  the list.
                </small>
              )}
            </section>
          ) : (
            <button type="button" className="primary" onClick={() => run()}>
              Run from storage
            </button>
          )}
        </>
      ) : task.anndata ? (
        <>
          <p>
            Inspect matrix dimensions, storage, layers and annotation completeness in local Podman.
            The offline container receives this file ({(v.size / 1024 ** 2).toFixed(2)} MiB). Only a
            verified summary is saved to chat.
          </p>
          <button type="button" className="primary" disabled={pending} onClick={() => run()}>
            {pending ? 'Inspecting and verifying…' : 'Run AnnData inspection'}
          </button>
        </>
      ) : (
        !error && <p role="status">{status}</p>
      )}
      {error && <p role="alert">{error}</p>}
      <button type="button" className="link" disabled={pending} onClick={back}>
        {error || task.anndata || task.storage ? 'Return to question' : 'Cancel scan'}
      </button>
    </section>
  )
}
