import type { Attachment } from './api'

export const fileTypes = '.txt,.md,.csv,.tsv,.pdf'

export async function readDocument(file: File): Promise<Attachment> {
  const { name, size } = file
  if (name.length > 160) throw Error('Choose a file with a shorter name.')
  if (/\.pdf$/i.test(name)) {
    if (size > 12 * 1024 * 1024) throw Error('Attach a PDF of up to 12 MB. A larger one can be read from Files.')
    try {
      const { extractPDF } = await import('./pdf')
      return { name, text: await extractPDF(file) }
    } catch {
      throw Error(
        'Unable to read this PDF. Use a text-based PDF without a password. Scans require OCR.',
      )
    }
  }
  if (!/\.(txt|md|csv|tsv)$/i.test(name) || size > 160000)
    throw Error('Choose a small TXT, MD, CSV or TSV file.')
  const text = await file.text()
  if (!text.trim() || text.includes('\0') || text.length > 40000)
    throw Error('Use a plain text file with up to 40,000 characters.')
  return { name, text }
}
