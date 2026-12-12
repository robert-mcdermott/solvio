// Leave attachment locations, notes, links and unrelated fields on the device.
export function parseCsl(text: string) {
  let rows: unknown
  try {
    rows = JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch {
    throw Error('Choose a valid Zotero CSL JSON file.')
  }
  if (!Array.isArray(rows) || rows.length < 1 || rows.length > 100)
    throw Error('Choose a Zotero CSL JSON export with 1–100 items.')
  return rows.map((row) => {
    if (
      typeof row?.title !== 'string' ||
      !row.title.trim() ||
      (row.author != null && !Array.isArray(row.author))
    )
      throw Error('Check the CSL JSON file. Each item needs a title and valid metadata.')
    const parts = row.issued?.['date-parts']
    const year = Array.isArray(parts?.[0]) ? parts[0][0] : null
    return {
      title: row.title,
      DOI: row.DOI ?? '',
      abstract: row.abstract ?? '',
      type: row.type ?? 'Reference',
      'container-title': row['container-title'] ?? '',
      issued:
        typeof year === 'number' || typeof year === 'string' ? { 'date-parts': [[year]] } : {},
      author: row.author?.map((a: Record<string, unknown>) => ({
        given: a?.given,
        family: a?.family,
        literal: a?.literal,
      })),
    }
  })
}
