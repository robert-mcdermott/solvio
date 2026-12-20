import { survivalReport } from './survival'

self.onmessage = ({ data }) => {
  try {
    self.postMessage({ report: survivalReport(data.table, data.plan) })
  } catch (error) {
    self.postMessage({ error: (error as Error).message })
  }
}
