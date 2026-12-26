import { useState } from 'react'
import type { Dataset } from './dataset'
import type { Step } from './LabCompute'
import type { ExploreOutput } from './exploration'
import { SurvivalFigure } from './SurvivalFigure'
import { atTime, initialSurvival, requestedFollowUp, survivalReport, units } from './survival'
import { survivalData } from './chatFigures'
import { survivalSummary } from './resultSummary'
import { makeRecord, type FilePin } from './chatReplay'

export async function prepareSurvival(table: Dataset, pin: FilePin, goal: string) {
  const plan = initialSurvival(table, goal)
  const c = plan.columns
  const unit = table.columns[c.time]?.toLowerCase()
  if (
    !units.includes(unit) ||
    c.id < 0 ||
    c.status < 0 ||
    !/^(event|death|eventobserved)$/i.test(table.columns[c.status].replace(/[ _-]/g, '')) ||
    plan.competing ||
    plan.risks ||
    plan.comparison ||
    /\b(?:cox|hazards?|competing|adjust\w*|log[ -]?rank|delayed entry|left truncat\w*|interval.censor\w*|recurrent)\b/i.test(
      goal,
    )
  )
    throw Error(
      'Project verification needs ID, elapsed time named hours, days, weeks, months or years, and Event or Death coded 1 for event and 0 for censoring. Use one observation per participant and a common baseline. Only simple Kaplan–Meier curves are supported.',
    )
  const grouping = goal.match(/\b(?:by|across|between|per|stratified on)\s+(?:the\s+)?([a-z]+)\b/i)
  if (grouping) {
    const key = grouping[1].toLowerCase().replace(/s$/, '')
    if (c.group < 0 || (key !== 'group' && key !== table.columns[c.group].toLowerCase()))
      throw Error(
        'For separate curves, use one column named Group, Arm, Treatment, Cohort or Stratum and ask for survival by group.',
      )
  } else {
    if (
      /\b(?:group|arm|cohort|treatment|stratum|strata|compare|versus|vs|stratif\w*)s?\b/i.test(goal)
    )
      throw Error('Specify survival by group for separate curves.')
    c.group = -1
  }
  const follow = requestedFollowUp(goal, unit)
  if (follow.warning) throw Error(follow.warning)
  Object.assign(plan, {
    unit,
    origin: 'baseline',
    endpoint: table.columns[c.status],
    event: '1',
    censored: '0',
  })
  const report = survivalReport(table, plan)
  const time = follow.time ?? Math.min(...report.curves.map((curve) => curve.steps.at(-1)!.time))
  if (report.curves.every((curve) => curve.steps.at(-1)!.time < time))
    throw Error('The requested time is beyond observed follow-up. Choose a shorter horizon.')
  const run = await makeRecord({
    input: table.sha256,
    settings: { kind: 'survival', plan, time },
    report,
  })
  run.files = [pin]
  const count = report.curves.reduce((n, curve) => n + curve.steps.length, 0)
  return {
    ...survivalSummary(report, time),
    ...(count <= 1200 ? { figure: survivalData(report, time) } : {}),
    run,
  }
}

export function ProjectSurvival({
  step,
  output,
  interactive = false,
}: {
  step: Step
  output?: ExploreOutput
  interactive?: boolean
}) {
  const [time, inspect] = useState<number | undefined>(step.horizon ?? undefined)
  const plan = step.survival!
  if (!output)
    return (
      <p>
        Kaplan–Meier · {step.selection.included} participants · {step.labels[0]} in {plan.unit} from{' '}
        {plan.origin}. {step.labels[1]} {plan.event} means event and {plan.censored} means censored.{' '}
        {step.labels[2] ?? 'Overall'} ·{' '}
        {step.levels.map((level, i) => i + ' = ' + level).join(', ')}. Check these definitions
        before approval.
      </p>
    )
  const curves = output.metrics.map(([group, n, events, median]) => ({
    name: step.levels[group],
    n,
    events,
    median: median < 0 ? null : median,
    steps: output.series
      .filter((row) => row[0] === group)
      .map(([, time, risk, events, censored, survival]) => ({
        time,
        risk,
        events,
        censored,
        survival,
        lower: null,
        upper: null,
      })),
  }))
  return (
    <>
      <SurvivalFigure
        report={{ curves, plan, synthetic: false }}
        bands={false}
        time={time}
        inspect={interactive ? inspect : undefined}
      />
      {time !== undefined &&
        curves.map((curve) => {
          const point = atTime(curve, time)
          return (
            <p key={curve.name}>
              {curve.name} at {time} {plan.unit} · {point.risk} at risk ·{' '}
              {point.survival === null
                ? 'Outside follow-up'
                : (100 * point.survival).toFixed(1) + '% survival'}
            </p>
          )
        })}
    </>
  )
}
