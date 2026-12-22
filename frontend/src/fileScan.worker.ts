import { inspectLibraryFile } from './fileInspection'

self.onmessage = async ({ data: { file, version, goal } }) => {
  try {
    self.postMessage({ result: await inspectLibraryFile(file, version, goal) })
  } catch (error) {
    self.postMessage({
      error:
        error instanceof TypeError
          ? 'Check the file encoding or gzip stream. No partial result was saved.'
          : (error as Error).message,
    })
  }
}
