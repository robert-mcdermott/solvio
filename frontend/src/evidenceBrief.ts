import type { Paper } from './api'
import { cell, decisions, studyFields, customField, type Study } from './studyEvidence.ts'
import { alertText } from './publications.ts'

function text(value: string) {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

// A portable, script-free snapshot. Render every source and reviewer string as text.
export function evidenceBrief(papers: Paper[], rows: Study[]) {
  const reviewed = rows.reduce((n, row) => n + Object.keys(row.reviews).length, 0)
  const total = rows.reduce((n, row) => n + studyFields(row).length, 0)
  const sections = rows
    .map((row, i) => {
      const source = papers.find((p) => p.id === row.id)!.source
      const origin = row.origin
      const alert = alertText(source)
      const details = studyFields(row)
        .map(([key, label]) => {
          const entry = cell(row, key)
          const field = customField(row, key)
          const definition = field
            ? '<div class="meta">' +
              text(field.question) +
              (field.template
                ? '</div><div class="meta">Template · ' +
                  text(field.template.name) +
                  ' · ' +
                  text(field.template.id)
                : '') +
              '</div><div class="meta">' +
              (field.origin
                ? text([field.origin.provider, field.origin.model, field.origin.at].join(' · '))
                : 'Manual review') +
              '</div>'
            : ''
          const review = row.reviews[key]
          const original =
            review && entry.passage !== row.original[key] && entry.originalText
              ? '<div class="meta">Original §' +
                row.original[key] +
                ' · ' +
                text(entry.originalText) +
                '</div>'
              : ''
          const pair = row.pairs?.[key]
          const trail = decisions(pair)
            .map(
              (item, i) =>
                '<div class="meta">' +
                text(
                  [
                    'Review ' + (i + 1),
                    item.by,
                    item.at,
                    item.status,
                    item.passage ? '§' + item.passage + ' ' + row.passages[item.passage - 1] : '',
                    item.note,
                  ]
                    .filter(Boolean)
                    .join(' · '),
                ) +
                '</div>',
            )
            .join('')
          const note =
            review && pair?.state !== 'agreed'
              ? '<div class="meta">' +
                text([review.by, review.at, review.note].filter(Boolean).join(' · ')) +
                '</div>'
              : ''
          return (
            '<tr><th>' +
            text(label) +
            definition +
            '</th><td><strong class="' +
            (review?.status === 'conflict' || pair?.state === 'disputed' ? 'flag' : '') +
            '">' +
            entry.label +
            '</strong>' +
            (entry.passage ? ' · §' + entry.passage + ' ' + text(entry.text) : '') +
            trail +
            note +
            original +
            '</td></tr>'
          )
        })
        .join('')
      return (
        '<section><header><h2>[' +
        (i + 1) +
        '] ' +
        text(source.title) +
        '</h2><div class="meta">' +
        text(
          [source.authors, source.detail, source.key, source.doi, source.url]
            .filter(Boolean)
            .join(' · '),
        ) +
        '</div><div class="meta">' +
        text(
          [
            row.template === 'outcomes' ? 'Outcomes & follow-up' : 'General study review',
            'Revision ' + row.version,
            origin && origin.provider + ' / ' + origin.model,
            origin?.record && 'Chat record [' + origin.record + ']',
            origin?.at,
          ]
            .filter(Boolean)
            .join(' · '),
        ) +
        '</div>' +
        (alert ? '<strong class="flag">' + text(alert) + '</strong>' : '') +
        '</header><table><tbody>' +
        details +
        '</tbody></table></section>'
      )
    })
    .join('')
  return `<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Solvio · Evidence brief</title><style>
@page{margin:15mm}body{font:10pt/1.4 system-ui,sans-serif;color:#193440;max-width:760px;margin:24px auto;padding:0 16px;overflow-wrap:anywhere}
h1{font:700 24pt Georgia,serif;margin:5px 0}h2{font-size:13pt;margin:0 0 5px}header{border-top:2px solid #126863;padding:10px 0;break-after:avoid}section{margin:20px 0}
table{width:100%;border-collapse:collapse}tr{border-top:1px solid #cfdbdc;break-inside:avoid}th,td{padding:6px;text-align:left;vertical-align:top}th{width:21%}
strong{color:#11645a}.flag{color:#97370f}.meta{color:#4d6069;font-size:9pt} @media print{body{margin:0;padding:0;font-size:9pt}.meta{font-size:8pt}}
</style><body><strong>SOLVIO · PROJECT EVIDENCE</strong><h1>Evidence brief</h1>
<p>${rows.length} publications · ${reviewed} of ${total} fields reviewed · ${new Date().toISOString().slice(0, 10)} UTC</p>
<p>Check proposed passages against the original papers. Missing selections describe the saved excerpts only. § identifies a passage within one record.</p>${sections}</body></html>`
}
