import type { Paper } from './api'

// Preserve gene symbols and numbers. Normalise punctuation so PD-1 and PD 1 match.
function normalize(text: string) {
  return text
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
}

export function indexPapers(papers: Paper[]) {
  const index = papers.map((paper) => {
    const { title, authors, detail, excerpt, doi, kind, key } = paper.source
    return {
      paper,
      title: normalize(title),
      metadata: normalize([authors, detail, doi, kind, key].join(' ')),
      text: normalize(excerpt),
    }
  })
  return (query: string) => {
    const phrase = normalize(query)
    if (!phrase) return papers
    const terms = [...new Set(phrase.split(' '))]
    const matches = []
    for (const item of index) {
      let score = 0
      for (const term of terms) {
        const token = ' ' + term + ' '
        const points = (' ' + item.title + ' ').includes(token)
          ? 10
          : (' ' + item.metadata + ' ').includes(token)
            ? 6
            : (' ' + item.text + ' ').includes(token)
              ? 3
              : term.length >= 3 && item.title.includes(term)
                ? 2
                : term.length >= 3 && (item.metadata.includes(term) || item.text.includes(term))
                  ? 1
                  : 0
        if (!points) {
          score = 0
          break
        }
        score += points
      }
      if (score)
        matches.push({
          paper: item.paper,
          score: score + (item.title === phrase ? 40 : item.title.includes(phrase) ? 12 : 0),
        })
    }
    return matches.sort((a, b) => b.score - a.score).map((r) => r.paper)
  }
}

// Keep modifiers such as "not", and limit the list to common question words.
const stopWords = new Set(
  'a an the this that is are was were be has have had of for as in at on with or and to from by how why what when where which do did does can'.split(
    ' ',
  ),
)

export function searchTerms(text: string) {
  const normalized = normalize(text)
  if (!normalized) return []
  // Preserve numbered markers as tokens, avoiding a match between IL-1 and IL-10.
  return normalized
    .replace(/\b(il|pd|cd|brca|her|tp|stat|jak|cxcl|ccr|egfr|tlr) (\d+[a-z]?)\b/g, '$1$2')
    .split(' ')
    .filter((t) => !stopWords.has(t))
}

type Posting = { doc: number; weight: number }

// An inverted index limits per-query work to the documents containing each term.
// Title and metadata matches contribute extra term frequency to the BM25 score.
export function rankPapers(papers: Paper[]) {
  const postings = new Map<string, Posting[]>()
  const lengths: number[] = []
  const titles: string[] = []
  for (const [doc, { source }] of papers.entries()) {
    const title = searchTerms(source.title)
    const extra = searchTerms(
      [source.authors, source.detail, source.doi, source.kind, source.key].join(' '),
    )
    const text = searchTerms(source.excerpt)
    const frequencies = new Map<string, number>()
    function add(terms: string[], weight: number) {
      for (const token of terms) frequencies.set(token, (frequencies.get(token) || 0) + weight)
    }
    add(title, 3)
    add(extra, 2)
    add(text, 1)
    titles.push(title.join(' '))
    lengths.push(title.length + extra.length + text.length)
    for (const [key, weight] of frequencies) {
      const list = postings.get(key)
      if (list) list.push({ doc, weight })
      else postings.set(key, [{ doc, weight }])
    }
  }
  const mean = lengths.reduce((a, b) => a + b, 0) / papers.length || 1
  // A query made entirely of stop words can be a valid gene symbol (for example WAS).
  let literal: ReturnType<typeof indexPapers> | undefined
  return (query: string) => {
    if (!query.trim()) return papers
    const words = searchTerms(query)
    if (!words.length && /^[A-Z]{2,8}$/.test(query.trim())) {
      literal ??= indexPapers(papers)
      return literal(query)
    }
    const scores = new Map<number, number>()
    for (const term of new Set(words)) {
      const list = postings.get(term)
      if (!list) continue
      const idf = Math.log(1 + (papers.length - list.length + 0.5) / (list.length + 0.5))
      for (const { doc, weight } of list) {
        const norm = 1.2 * (0.25 + (0.75 * lengths[doc]) / mean)
        const score = (idf * (weight * 2.2)) / (weight + norm)
        scores.set(doc, (scores.get(doc) || 0) + score)
      }
    }
    const phrase = words.join(' ')
    return Array.from(scores, ([doc, score]) => ({
      doc,
      score:
        score *
        (titles[doc] === phrase
          ? 2
          : (' ' + titles[doc] + ' ').includes(' ' + phrase + ' ')
            ? 1.25
            : 1),
    }))
      .sort((a, b) => b.score - a.score || a.doc - b.doc)
      .map(({ doc }) => papers[doc])
  }
}
