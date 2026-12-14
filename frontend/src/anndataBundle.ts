import { strToU8, zipSync } from 'fflate'
import { hash } from './visits.ts'
import { verifyCoverage } from './anndata.ts'
import { publicSummary, unmapped, type Summary } from './anndataHistory.ts'
import { saveWorkflow } from './anndataWorkflow.ts'

export type ReviewNote = { finding: string; review: string; evidence: string }

export function reviewNotes({ report, coverage, proposal }: Summary) {
  const notes: ReviewNote[] = []
  const { fields, observations } = report.inventory
  const gaps = Object.values(fields).filter((f) => f.missing > 0)
  const add = (finding: string, review: string, evidence: string) =>
    notes.push({ finding, review, evidence })
  if (!Object.keys(fields).length)
    add(
      'No observation annotations were recorded.',
      'Confirm the source file contains the expected metadata.',
      '/report/inventory/fields',
    )
  if (gaps.length)
    add(
      'Missing values occur in ' +
        gaps.length +
        ' of ' +
        Object.keys(fields).length +
        ' annotation fields.',
      'Check which observations are affected before comparing groups. Gaps can overlap.',
      '/report/inventory/fields',
    )
  if (!coverage) return notes
  const { plan, groups, counts } = coverage
  const { mapping } = plan
  if (mapping.measurement) {
    if (!fields[mapping.measurement].units)
      add(
        'The measurement has no recorded unit.',
        'Confirm the scale before comparing groups.',
        '/coverage/plan/mapping/measurement',
      )
    const strata = groups.flatMap((g) => g.visits).filter((v) => v.counts.observations)
    const incomplete = strata.filter((v) => v.summary!.donors < v.counts.donor.distinct)
    if (incomplete.length)
      add(
        'Some donors lack usable measurements in ' +
          incomplete.length +
          (incomplete.length === 1 ? ' group.' : ' groups.'),
        'Review the donor denominators. Missing measurements can change which donors contribute to each summary.',
        '/coverage/groups',
      )
    if (strata.some((v) => !v.summary!.statistics))
      add(
        'Some populated groups have fewer than two donors with usable measurements.',
        'Summary statistics are withheld for these groups.',
        '/coverage/groups',
      )
  }
  if (plan.pair) {
    groups.forEach((g, i) => {
      const c = g.change
      if (!c) return
      const label = g.condition === null ? 'The pooled group' : 'Condition “' + g.condition + '”'
      if (c.donors < c.both_visits)
        add(
          label + ' has fewer usable pairs than donors recorded at both visits.',
          'Check measurement completeness at both visits.',
          '/coverage/groups/' + i + '/change/donors',
        )
      if (c.donors < 2)
        add(
          label + ' has fewer than two usable pairs.',
          'Paired estimates are withheld for this group.',
          '/coverage/groups/' + i + '/change',
        )
    })
  }
  if (counts.donor.missing)
    add(
      'Donor IDs are missing for ' +
        counts.donor.missing +
        ' of ' +
        observations +
        ' observations.',
      'These observations remain in the totals and cannot contribute to distinct donor counts.',
      '/coverage/counts/donor/missing',
    )
  if (mapping.visit && !fields[mapping.visit].units)
    add(
      'The visit field has no recorded unit.',
      'Confirm the schedule before interpreting visit labels as elapsed time.',
      '/coverage/plan/mapping/visit',
    )
  if (coverage.shared_donors)
    add(
      'Donor IDs occur in multiple named conditions.',
      'Verify whether the design includes repeated donors or reused identifiers. Avoid adding group counts.',
      '/coverage/shared_donors',
    )
  if (coverage.conflicting_samples)
    add(
      'Some sample IDs link to multiple donors.',
      'Resolve the sample annotations before treating samples as independent.',
      '/coverage/conflicting_samples',
    )
  groups.forEach((g, i) => {
    if (mapping.condition && g.condition === null) return
    const label = g.condition === null ? 'The full dataset' : 'Condition “' + g.condition + '”'
    const empty = g.visits.filter((v) => v.visit !== null && v.counts.observations === 0)
    if (empty.length)
      add(
        label +
          ' has no observations at ' +
          (empty.length === 1 ? 'visit ' : 'visits ') +
          empty.map((v) => v.visit).join(', ') +
          '.',
        'Check the planned schedule before interpreting gaps as dropout.',
        '/coverage/groups/' + i + '/visits',
      )
    if (g.counts.donor.distinct < 2)
      add(
        label + ' has fewer than two distinct donor IDs.',
        'Review the experimental unit. Additional observations from one donor cannot establish between-donor variation.',
        '/coverage/groups/' + i + '/counts/donor/distinct',
      )
    if (proposal.intent.steps.includes('complete_visits') && g.at_all_visits === 0)
      add(
        label + ' has no donor recorded at every visit.',
        'Check the schedule and identifier consistency before considering a complete-case paired analysis.',
        '/coverage/groups/' + i + '/at_all_visits',
      )
  })
  return notes
}

export function methods({ report, coverage, metric, proposal }: Summary) {
  const { observations, variables } = report.inventory
  const e = report.environment
  const paragraphs = [
    'We reviewed observation annotations for ' +
      observations +
      ' observations in an AnnData file with ' +
      variables +
      ' variables using Solvio (Python ' +
      e.python +
      ', h5py ' +
      e.h5py +
      ', NumPy ' +
      e.numpy +
      '). We counted blank strings, masked entries, nonfinite numeric values and missing categorical codes as missing. We retained all observations and counted missing values separately for each field. We did not analyze expression values.',
  ]
  if (coverage) {
    const { mapping: m } = coverage.plan
    const label = (name: string) =>
      '“' +
      name +
      '”' +
      (report.inventory.fields[name].units ? ' (' + report.inventory.fields[name].units + ')' : '')
    const by = [m.condition, m.visit].filter(Boolean).map(label).join(' and ')
    paragraphs.push(
      'We grouped observations by ' +
        by +
        ' and counted distinct recorded donor IDs from ' +
        label(m.donor) +
        ' within each group. We retained missing group labels as separate categories. We included observations without a donor ID in observation totals and excluded them from donor counts. We calculated the overall donor count separately from the grouped counts.',
    )
    if (m.sample)
      paragraphs.push(
        'We counted distinct recorded sample IDs from ' +
          label(m.sample) +
          ' and checked whether any sample ID was associated with multiple recorded donor IDs.',
      )
    if (proposal.intent.steps.includes('complete_visits'))
      paragraphs.push(
        'We counted donors with at least one observation at every nonmissing visit level recorded anywhere in the file' +
          (m.condition ? ', separately within each condition' : '') +
          '.',
      )
    if (m.measurement)
      paragraphs.push(
        'We calculated the median of ' +
          label(m.measurement) +
          ' for each donor within each group, pooling recorded observations across samples. We excluded observations without a donor ID or a finite measurement from these statistics. We gave each contributing donor equal weight. For groups with at least two contributing donors, we report the mean, sample standard deviation, median and quartiles of donor medians. We linearly interpolated quartiles at fractional ranks (n − 1)p on a zero-based scale. We did not restrict these summaries to donors with complete visits.',
      )
    const pair = coverage.plan.pair
    if (pair)
      paragraphs.push(
        'We matched recorded donor IDs ' +
          (m.condition
            ? 'within each named condition, excluding missing condition labels'
            : 'across the file') +
          '. We subtracted each donor’s median at baseline (“' +
          pair.baseline +
          '”) from their median at follow-up (“' +
          pair.followup +
          '”) using ' +
          label(m.visit) +
          '. Each donor with a usable measurement at both visits contributed one difference. We excluded missing visit labels and did not impute missing measurements. We summarized differences using the same descriptive statistics and withheld estimates for fewer than two pairs.',
      )
    if (metric === 'Paired change')
      paragraphs.push(
        'The figure shows the median and interquartile range of within-donor differences.',
      )
    else if (metric)
      paragraphs.push(
        'The figure shows ' +
          (metric === 'Donor medians'
            ? 'the median and interquartile range of donor medians'
            : metric === 'Donors'
              ? 'distinct recorded donor IDs'
              : 'observation counts') +
          ' by ' +
          by +
          '.',
      )
  }
  paragraphs.push(
    'These summaries are descriptive. They do not establish independence of observations, reasons for missingness or treatment effects.',
  )
  return paragraphs.join('\n\n') + '\n'
}

type Assets = {
  script: string
  lock: string
  license: string
  version: string
}
type Rendered = { html: string; svg?: string }
// Project storage sorts object keys. Normalize live results the same way for stable exports.
const pretty = (value: unknown) =>
  JSON.stringify(
    value,
    (_, item) =>
      item && typeof item === 'object' && !Array.isArray(item)
        ? Object.fromEntries(
            Object.keys(item)
              .sort()
              .map((key) => [key, item[key]]),
          )
        : item,
    2,
  ) + '\n'

export async function reviewBundle(
  review: Summary,
  assets: Assets,
  render: (data: Summary) => Promise<Rendered>,
) {
  const snapshot = publicSummary(review)
  const { report, coverage, proposal, metric } = snapshot
  const { environment, image, inventory } = report
  const mapping = coverage?.plan.mapping ?? unmapped
  const { intent } = proposal
  if (
    !!coverage !== (intent.groupBy !== 'none') ||
    !!coverage?.plan.mapping.measurement !== intent.steps.includes('donor_summary') ||
    !!coverage?.plan.pair !== intent.steps.includes('paired_change') ||
    (metric === 'Paired change' && !coverage?.plan.pair) ||
    (metric === 'Donor medians' && !coverage?.plan.mapping.measurement) ||
    !!metric !== intent.steps.some((step) => step.endsWith('_plot'))
  )
    throw Error('The selected steps do not match the displayed results.')
  if (coverage) verifyCoverage(coverage, report, mapping)
  const sourceIncluded =
    (await hash(assets.script)) === environment.script &&
    (await hash(assets.lock)) === environment.lock
  const { html, svg } = await render(snapshot)
  if (!!svg !== !!metric) throw Error('Unable to reproduce the selected figure.')
  const files: Record<string, string> = {
    'summary.json': pretty(snapshot),
    'workflow.json': saveWorkflow(
      report,
      { groupBy: intent.groupBy, steps: intent.steps },
      mapping,
    ),
    'methods.txt': methods(snapshot),
    'review.json': pretty(reviewNotes(snapshot)),
    'report.html': html,
    'README.txt': [
      'Solvio | AnnData reproducibility bundle',
      '',
      'Open report.html for the aggregate review. Check methods.txt against the study design before using the draft.',
      'summary.json contains the inventory, reviewed plan and aggregate results. Evidence paths in review.json are JSON pointers into summary.json.',
      'The original dataset is excluded. Field names, units, group labels, counts and fingerprints can identify a study. Review before sharing.',
      sourceIncluded
        ? 'runner/ contains the matching inspector and dependency lock for reference. Never execute code from an untrusted archive.'
        : 'Matching inspector or lock unavailable in this build. Use the original environment identified in manifest.json.',
      '',
      'From a trusted Solvio checkout, verify the ZIP with the following command.',
      'uv run --locked -m solvio.verify_anndata review.zip',
      'Use the actual ZIP path. Append --input original.h5ad to verify the separately supplied input.',
      'For public or synthetic files only, also append --replay to repeat the approved checks through the local AnnData runner.',
      'Alternatively, inspect the source file in Data Chat, check its SHA-256 and load workflow.json for review.',
      'Checksums detect changes. Confirm the source of this archive separately.',
      '',
    ].join('\n'),
  }
  if (svg) files['figure.svg'] = svg
  if (sourceIncluded) {
    files['runner/h5ad.py'] = assets.script
    files['runner/uv.lock'] = assets.lock
    files['runner/LICENSE'] = assets.license
  }
  const inventoryHash = inventory.sha256
  files['manifest.json'] = pretty({
    schema: 'solvio.anndata.bundle.v1',
    exportVersion: assets.version,
    operation: coverage?.plan.operation ?? report.schema,
    inputSha256: inventoryHash,
    image,
    environment,
    sourceIncluded,
    displayedFigure: metric,
    workflowSha256: await hash(files['workflow.json']),
    summarySha256: await hash(files['summary.json']),
  })
  const names = Object.keys(files).sort()
  files.SHA256SUMS = (
    await Promise.all(names.map(async (name) => (await hash(files[name])) + '  ' + name + '\n'))
  ).join('')
  const bytes = zipSync(
    Object.fromEntries(Object.entries(files).map(([name, value]) => [name, strToU8(value)])),
    { mtime: new Date(2020, 0, 1) },
  )
  return {
    blob: new Blob([new Uint8Array(bytes)], { type: 'application/zip' }),
    sourceIncluded,
  }
}
