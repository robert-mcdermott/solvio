import { analyzeAssociations, regionalExtract } from './association'
import { readAssociations, type ImportEvent, type Settings } from './associationFile'
import type { Dataset } from './dataset'

let table: Dataset | undefined
const emit = (event: ImportEvent) => self.postMessage(event)
self.onmessage = async (event: MessageEvent<File | Settings>) => {
  try {
    if (event.data instanceof File) {
      table = await readAssociations(event.data, (progress) => emit({ progress }))
      // Preview only needs the header and enough rows to recognize the demo.
      emit({
        preview: { ...table, rows: table.rows.length === 600 ? table.rows : [] },
        total: table.rows.length,
        regional: regionalExtract(table),
      })
    } else if (table) {
      const result = analyzeAssociations(table, ...event.data)
      emit({ result })
    }
  } catch (e) {
    emit({ error: (e as Error).message })
  }
}
