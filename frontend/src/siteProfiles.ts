import { effectScale, siteReasons, type SiteFit } from './storedInvestigation.ts'
import type { Fit } from './storageSummary'

const fmt = (n: number) => String(+n.toPrecision(4))
const estimate = (t: SiteFit) =>
  typeof t === 'string'
    ? siteReasons[t]
    : fmt(t.value) + ' [' + fmt(t.low) + ', ' + fmt(t.high) + ']'

// Use the same headers, precision and suppressed cells in chat and the portable report.
export function siteProfiles(fit: Fit, outcome?: string | null) {
  const d = fit.investigation
  const sites = d?.sites
  const profiles = sites?.profiles
  if (!d || !sites || !profiles) return []
  const scale = effectScale(fit)
  const adjusted = fit.terms.length > 1
  const diag = d.diagnostics
  const fields = [outcome || 'Outcome', ...fit.terms.map((t) => t.label)]
  if (diag && diag.family !== 'logistic') fields.push(diag.field)
  const tables = fields.map((name, k) => {
    const coding = d.coding.find((c) => c.field === name)
    const extra = k > fit.terms.length
    const binary = coding || (k === 0 && diag?.family === 'logistic')
    return {
      title: name,
      note:
        (extra
          ? 'Only missing counts are shown for this field.'
          : 'Complete rows only. ' +
            (binary
              ? 'Share coded as ' + (coding?.comparison ?? 'an event') + '.'
              : 'Median and middle 50% of values.') +
            ' Summaries require 12 complete rows.' +
            (diag?.family === 'repeated' ? ' Each visit counts once.' : '') +
            (diag?.family === 'cox' && k === 0 ? ' Includes censored follow-up.' : '')) +
        ' Missing counts use all rows at each site.',
      headers: [
        'Site',
        'Complete',
        'Missing ' + name,
        ...(extra ? [] : [binary ? 'Share' : 'Median [Q1, Q3]']),
      ],
      rows: sites.rows.map((r, i) => {
        const p = profiles[i]
        const v = p.summaries[k]
        const missing = p.missing[k]
        return [
          String(i + 1),
          r.used + '/' + r.total,
          missing + ' (' + ((100 * missing) / r.total).toFixed(1) + '%)',
          ...(extra
            ? []
            : [
                v === undefined
                  ? 'Withheld'
                  : typeof v === 'number'
                    ? (100 * v).toFixed(1) + '%'
                    : fmt(v[1]) + ' [' + fmt(v[0]) + ', ' + fmt(v[2]) + ']',
              ]),
        ]
      }),
    }
  })
  if (adjusted)
    tables.unshift({
      title: 'Effect of exclusions and adjustment',
      note:
        scale +
        ' with 95% CI. Compare the first two estimates to check exclusions, then the last two to check adjustment on identical rows. Changes alone cannot establish confounding.',
      headers: [
        'Site',
        'Available → complete',
        'Crude, available',
        'Crude, complete',
        'Adjusted, complete',
      ],
      rows: sites.rows.map((r, i) => {
        const p = profiles[i]
        return [
          String(i + 1),
          p.available + ' → ' + r.used,
          estimate(p.inclusive),
          estimate(p.crude),
          estimate(r.local),
        ]
      }),
    })
  return tables
}
