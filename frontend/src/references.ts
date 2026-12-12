import type { Source } from './api'
import { download } from './api'

function clean(value: string) {
  return value.replace(/[\r\n]+/g, ' ').trim()
}
function bib(value: string) {
  return clean(value)
    .replace(/[\\{}]/g, '')
    .replace(/[%$&#_]/g, '\\$&')
}

export type Reference = Pick<
  Source,
  'key' | 'title' | 'authors' | 'url' | 'detail' | 'kind' | 'doi'
>

export function references(sources: Reference[], format: 'bib' | 'ris') {
  const records = sources.map((s, index) => {
    const year = s.detail.match(/\b(?:19|20)\d{2}\b/)?.[0]
    const key = s.key.replace(/[^a-zA-Z0-9]/g, '')
    const authors = s.authors.split(', ').filter((name) => name && !name.includes('…'))
    if (format === 'ris')
      return [
        'TY  - GEN',
        'ID  - ' + key,
        'TI  - ' + clean(s.title),
        ...authors.map((a) => 'AU  - ' + clean(a)),
        year && 'PY  - ' + year,
        s.doi && 'DO  - ' + clean(s.doi),
        s.url && 'UR  - ' + s.url,
        'DB  - ' + s.kind,
        'N1  - ' + clean(s.key + ' · ' + s.detail),
        'ER  - ',
      ]
        .filter(Boolean)
        .join('\r\n')
    const fields = [
      ['title', s.title],
      ['author', authors.join(' and ')],
      ['year', year],
      ['doi', s.doi],
      ['url', s.url],
      ['note', s.key + ' · ' + s.detail],
    ]
    return (
      '@misc{solvio' +
      (index + 1) +
      key +
      ',\n' +
      fields
        .filter(([, val]) => val)
        .map(([name, val]) => '  ' + name + ' = {' + bib(val!) + '}')
        .join(',\n') +
      '\n}'
    )
  })
  download('solvio-sources.' + format, records.join('\r\n\r\n') + '\r\n')
}
