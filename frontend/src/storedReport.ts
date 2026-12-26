import {gapSummary} from './releaseHistory'
import type { Sensitivity } from './ReleaseComparison'
import { bindingText } from './clinicalMapping'
import { siteProfiles } from './siteProfiles'
import { investigationSections, effectScale, limitations } from './storedInvestigation'
import type { Fit, Source, StorageReport } from './storageSummary'

// Build a portable report with DOM text nodes. Headers, labels and names are user data.
export function storedReport(
  title: string,
  summary: string,
  sources: Source[],
  fit: Fit,
  chart: SVGSVGElement,
  plan?: StorageReport['result']['plan'],
  sites: SVGSVGElement[] = [],
  findings?: import('./api').Turn['plan']['siteFindings'],
  sensitivity?: Sensitivity,
  releasePlot?: SVGSVGElement | null,
) {
  const { doc, add } = reportDocument(title)
  const [note, ...lines] = summary.split('\n')
  add('small', 'SOLVIO   /   RESEARCH ANALYSIS')
  add('h1', title)
  add('p', note.split(' · ').slice(0, 2).join(' · '))
  if (plan?.other && (fit.linkage || fit.panel)) {
    add('h2', 'Research question')
    add(
      'p',
      'How is ' +
        plan.predictors![0] +
        ' associated with ' +
        (plan.event ? 'time to ' + plan.event : plan.field) +
        (plan.predictors!.length > 1
          ? ' after adjustment for ' + plan.predictors!.slice(1).join(', ')
          : '') +
        '?',
    )
    add(
      'p',
      fit.panel
        ? plan.unit === 'visit'
          ? 'The outcome is measured at each visit. Uncertainty accounts for repeated measurements within participants.'
          : plan.unit === 'updated'
            ? 'Follow-up is split at exposure updates. The table shows the baseline comparison.'
            : 'Each participant contributes one outcome. Only measurements at ' +
              plan.visit +
              ' 0 enter the model.'
        : 'Exact one-to-one matches on ' +
            plan.key +
            ' defined the analysis population. Unmatched records were retained only for coverage checks.',
    )
  }
  add('h2', 'Data and methods')
  sources.forEach((s, i) => add('p', 'File ' + (i + 1) + ' · ' + s.name + ' · version ' + s.number))
  add('p', note.split(' · ').slice(2).join(' · '))
  if (plan?.bindings?.length) {
    add('h3', 'Column mappings and units')
    for (const b of plan.bindings) add('p', bindingText(b))
  }
  if (sensitivity && releasePlot) {
    add('h2', sensitivity.timing ? 'Sensitivity to visit timing' : 'Comparison on shared complete cases')
    const figure=doc.importNode(releasePlot,true)
    figure.setAttribute('color','#1b3247')
    doc.body.append(figure)
    if (sensitivity.timing) add('p', sensitivity.explanation)
    else add('p','Shared rows use exact participant IDs with complete model fields in both releases. Intervals describe individual estimates. They do not test the shift.')
    if(sensitivity.gaps?.length) add('p',gapSummary(sensitivity))
    if(sensitivity.changed) add('p','Changed fields among shared complete cases · '+Object.entries(sensitivity.changed).map(([name,n])=>name+' ('+n+')').join(', '))
    const audit=add('details','')
    add('summary','Release comparison and input digests',audit)
    add('pre',JSON.stringify(sensitivity,null,2),audit)
  }
  add('h2', 'Results')
  if (fit.investigation?.longitudinal)
    add(
      'p',
      'The table gives marginal estimates. The figure compares them with the available mixed-model estimates.',
    )
  const table = add('table', '')
  const headings = add('tr', '', table)
  for (const text of ['Term', effectScale(fit), 'Lower 95% CI', 'Upper 95% CI'])
    add('th', text, headings)
  for (const term of fit.terms) {
    const row = add('tr', '', table)
    add('th', term.label, row)
    for (const v of [term.value, term.low, term.high]) add('td', String(+v.toPrecision(7)), row)
  }
  doc.body.append(doc.importNode(chart, true))
  const sections = investigationSections(fit)
  for (const section of sections) {
    add('h2', section.title)
    if (section.title === 'Across institutions') {
      for (const plot of sites) doc.body.append(doc.importNode(plot, true))
      add(
        'p',
        fit
          .investigation!.sites!.rows.map(
            (r, i) => 'Site ' + (i + 1) + ' · ' + r.used + '/' + r.total + ' rows complete',
          )
          .join(' | '),
      )
    }
    const summary = section.title === 'Across institutions' && findings
    if (summary) {
      for (const line of [summary.influence, summary.missing, summary.model, summary.population])
        add('p', line)
    }
    for (const line of section.lines.slice(summary ? 1 : 0)) add('p', line)
    if (section.title === 'Across institutions') {
      for (const profile of siteProfiles(fit, plan?.field)) {
        add('h3', profile.title)
        add('p', profile.note)
        const table = add('table', '')
        const header = add('tr', '', table)
        for (const cell of profile.headers) add('th', cell, header)
        for (const cells of profile.rows) {
          const tr = add('tr', '', table)
          cells.forEach((cell, i) => add(i === 0 ? 'th' : 'td', cell, tr))
        }
      }
    }
  }
  add('h2', sections.length ? 'Limitations' : 'Interpretation and limitations')
  if (!sections.length)
    for (const t of fit.terms)
      add(
        'p',
        t.label +
          ' — ' +
          (t.low > 0
            ? 'The estimated interval lies above zero.'
            : t.high < 0
              ? 'The estimated interval lies below zero.'
              : 'The interval includes zero. The data remain compatible with no difference or association.'),
      )
  add('p', limitations(fit))
  if (sources.length > 1)
    add(
      'p',
      'Check that matching IDs represent the same unit at comparable time points. Matching identifiers cannot establish this.',
    )
  if (fit.missing + fit.left_only + fit.right_only)
    add(
      'p',
      'Results describe only complete, eligible rows. Systematic exclusions could change the estimates.',
    )
  add('h2', 'Reproduction details')
  if (plan) {
    add('h3', 'Model settings and inputs')
    add('pre', JSON.stringify(plan, null, 2))
  }
  for (const s of sources) add('pre', s.name + ' · SHA-256\n' + s.sha256)
  add('pre', lines.slice(lines.findIndex((line) => line.startsWith('Local Podman ·'))).join('\n'))
  return '<!doctype html>\n' + doc.documentElement.outerHTML
}

export function reportDocument(title: string) {
  const doc = document.implementation.createHTMLDocument(title)
  doc.documentElement.lang = 'en'
  const charset = doc.createElement('meta')
  charset.setAttribute('charset', 'utf-8')
  doc.head.prepend(charset)
  const style = doc.createElement('style')
  style.textContent =
    'body{max-width:48rem;margin:3rem auto;padding:0 1.5rem;font:16px/1.55 system-ui;color:#1b3247;overflow-wrap:anywhere}h1{line-height:1.2}h2{font-size:1.2rem;color:#07625c;margin-top:2rem;break-after:avoid}td,th{padding:.5rem;border-bottom:1px solid #ccd6dc;text-align:right}td:first-child,th:first-child{text-align:left}table,svg{width:100%;break-inside:avoid}pre,code{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.85rem}svg{margin:1rem auto;max-width:40rem;display:block}small{letter-spacing:.08em}@media print{body{margin:0;padding:0}}'
  doc.head.append(style)
  function add(tag: string, text: string, parent: HTMLElement = doc.body) {
    const node = doc.createElement(tag)
    node.textContent = text
    parent.append(node)
    return node
  }
  return { doc, add }
}
