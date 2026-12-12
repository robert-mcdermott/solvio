export function summarize(runs) {
  if (!runs.length) throw Error('Expected a non-empty evaluation set.')
  const dcg = (gains) => gains.reduce((sum, gain, i) => sum + gain / Math.log2(2 + i), 0)
  let recall = 0,
    reciprocal = 0,
    ndcg = 0,
    empty = 0
  for (const { relevant, result } of runs) {
    if (!relevant.size || new Set(result).size !== result.length)
      throw Error('Invalid judged query.')
    const hits = result.slice(0, 5).map((id) => Number(relevant.has(id)))
    const first = hits.indexOf(1)
    recall += hits.reduce((a, b) => a + b, 0) / relevant.size
    reciprocal += first === -1 ? 0 : 1 / (1 + first)
    ndcg += dcg(hits) / dcg(Array(Math.min(5, relevant.size)).fill(1))
    if (!result.length) empty++
  }
  const avg = (n) => +(n / runs.length).toFixed(4)
  const times = runs.map((r) => r.ms).sort((a, b) => a - b)
  return {
    recall5: avg(recall),
    mrr5: avg(reciprocal),
    ndcg5: avg(ndcg),
    empty,
    p95ms: +times[Math.ceil(times.length * 0.95) - 1].toFixed(2),
  }
}
