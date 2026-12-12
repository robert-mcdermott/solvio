// This input is separate from a running workspace. Report aggregate scores only.
export function readingList(data) {
  const queries = new Map()
  const qrels = new Map()
  const ids = new Set()
  const valid = (s) => typeof s === 'string' && !!s.trim()
  if (
    !Array.isArray(data?.papers) ||
    !data.papers.length ||
    !Array.isArray(data.queries) ||
    !data.queries.length
  )
    throw Error('Supply records and judged queries.')
  const papers = data.papers.map(
    ({ id, title, excerpt = '', authors = '', detail = '', doi = '', kind = '', key = '' }) => {
      if (
        !valid(id) ||
        ids.has(id) ||
        !valid(title) ||
        [excerpt, authors, detail, doi, kind, key].some((s) => typeof s !== 'string')
      )
        throw Error('Expected unique string IDs, titles and plain text metadata.')
      ids.add(id)
      return { id, source: { title, excerpt, authors, detail, doi, kind, key } }
    },
  )
  for (const { id, text, relevant } of data.queries) {
    if (
      !valid(id) ||
      queries.has(id) ||
      !valid(text) ||
      !Array.isArray(relevant) ||
      !relevant.length ||
      !relevant.every((key) => ids.has(key))
    )
      throw Error('Check query IDs, query text and judged document IDs.')
    queries.set(id, text)
    qrels.set(id, new Set(relevant))
  }
  return { papers, queries, qrels }
}
