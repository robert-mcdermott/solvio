// Keep untrusted text literal in spreadsheet applications, including embedded delimiters.
export function csvCell(value: string | number | null) {
  let text = String(value ?? '')
  if (typeof value === 'string' && (/^\s*[=+\-@]/u.test(text) || /^[\t\r\n]/.test(text)))
    text = "'" + text
  return '"' + text.replaceAll('"', '""') + '"'
}

// Encode bounded batches so a full export does not allocate an array of all
// formatted cells and a second, file-sized UTF-16 string at the same time.
export function csvDownload(total: number, batch: (start: number, end: number) => string) {
  const parts: BlobPart[] = []
  for (let i = 0; i < total; i += 4096) {
    if (i) parts.push('\r\n')
    parts.push(new Blob([batch(i, Math.min(i + 4096, total))]))
  }
  return new Blob(parts, { type: 'text/csv;charset=utf-8' })
}
