import { GlobalWorkerOptions, getDocument } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

GlobalWorkerOptions.workerSrc = worker

export async function extractPDF(file: File) {
  const task = getDocument({
    data: new Uint8Array(await file.arrayBuffer()),
    disableFontFace: true,
    useSystemFonts: true,
  })
  try {
    const document = await task.promise
    let text = ''
    let pageNumber = 0
    for (let i = 1; i <= Math.min(document.numPages, 80); i++) {
      const page = await document.getPage(i)
      const content = await page.getTextContent()
      const pageText = content.items
        .flatMap((item) => ('str' in item ? [item.str] : []))
        .join(' ')
        .replaceAll('\0', '')
        .trim()
      page.cleanup()
      if (pageText) text += '\n[Page ' + i + ']\n' + pageText + '\n'
      pageNumber = i
      if (text.length >= 39800) break
    }
    if (!text.trim()) throw Error('No readable PDF text. Scans require OCR before upload.')
    if (pageNumber < document.numPages || text.length >= 39800)
      return (
        text.slice(0, 39800) +
        '\n[Excerpt ends on page ' +
        pageNumber +
        ' of ' +
        document.numPages +
        '. Remaining text omitted.]'
      )
    return text
  } finally {
    await task.destroy()
  }
}
