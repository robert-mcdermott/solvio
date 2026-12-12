// Keep untrusted text literal in spreadsheet applications, including embedded delimiters.
export function csvCell(value: string | number | null) {
  let text = String(value ?? '')
  if (typeof value === 'string' && (/^\s*[=+\-@]/u.test(text) || /^[\t\r\n]/.test(text)))
    text = "'" + text
  return '"' + text.replaceAll('"', '""') + '"'
}
