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
