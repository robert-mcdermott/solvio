import { strToU8, zipSync } from 'fflate'
import type { Run, Verified } from './bootstrap'
import { exportBootstrap } from './bootstrapReplay.ts'
import { draftSource, tools } from './pythonDraft.ts'
import { hash } from './visits.ts'

function markdown(id: string, source: string) {
  return { id, cell_type: 'markdown', metadata: {}, source }
}

function code(id: string, source: string) {
  return { id, cell_type: 'code', metadata: {}, source, execution_count: null, outputs: [] }
}

// Shared with check_result in bootstrapNotebook.py. A collapsed interval adds no bytes.
async function resultDigest(output: Run['output']) {
  const numbers = [output.included, output.excluded, output.estimate, ...(output.interval95 ?? [])]
  const view = new DataView(new ArrayBuffer(8 * numbers.length))
  numbers.forEach((value, i) => view.setFloat64(i * 8, value || 0))
  return hash(
    Array.from(new Uint8Array(view.buffer), (b) => b.toString(16).padStart(2, '0')).join(''),
  )
}

export async function notebookBundle(
  entry: Verified,
  template: string,
  helpers: string,
  figureSource: string,
) {
  const { run } = entry
  const { selection: s, profile } = run
  const engine = profile.engine ?? 'podman'
  const python = profile.python
  // Only the shipped program and validated settings contribute executable text.
  const approved = draftSource(template, s.operation, s.seed)
  const footer = approved.indexOf('\nif __name__ == "__main__":')
  if (
    footer < 0 ||
    typeof s.operation !== 'string' ||
    !Number.isInteger(s.x) ||
    !(s.y === null || Number.isInteger(s.y)) ||
    typeof run.key !== 'string' ||
    typeof python !== 'string' ||
    !/^[a-f0-9]{32}$/.test(run.key) ||
    !/^3\.\d{1,3}\.\d{1,3}$/.test(python) ||
    !['pyodide', 'podman', 'docker'].includes(engine) ||
    ![run.sha256, run.table, profile.profile].every((value) => /^[a-f0-9]{64}$/.test(value)) ||
    approved !== entry.source ||
    (await hash(approved)) !== s.script ||
    (await hash(entry.data)) !== run.sha256
  )
    throw Error('Cannot export this notebook. Reopen the verified run and try again.')

  const input = 'bootstrap-' + run.key.slice(0, 8) + '-input.json'
  const method = tools[s.operation]
  const columns =
    s.y === null ? `column ${s.x + 1}` : `columns ${s.x + 1} and ${s.y + 1}, in that order`
  const missing = s.missing === 'common' ? 'blanks, NA, N/A and NULL' : 'blanks'
  const record = await hash(exportBootstrap(entry, figureSource))
  const digest = await resultDigest(run.output)
  const environment = `[project]
name = "solvio-bootstrap"
version = "0.7.0a4"
requires-python = "==${python}"
dependencies = ["jupyterlab==4.5.3", "ipykernel==7.2.0"]
`
  const setup = `Extract the ZIP into its own directory. Obtain the separate **Numeric input** download from an authorized source and place it here as \`${input}\`. Keep the measurements private.

From that directory, run \`uv run jupyter lab analysis.ipynb\`. Setup may download Python and Jupyter. Review the cells and select **Restart Kernel and Run All Cells** using Python ${python}. The calculation runs offline. Saving after execution can retain measurements and results.`
  const notebook = {
    nbformat: 4,
    nbformat_minor: 5,
    metadata: {
      kernelspec: { name: 'python3', display_name: 'Python 3', language: 'python' },
      language_info: { name: 'python', version: python },
    },
    cells: [
      markdown(
        'overview',
        `# ${method} · Reproduce a bootstrap result

${setup}

## Method

The numeric file uses original ${columns} (counting from 1). Solvio treated ${missing} as missing and masked incomplete rows with nulls.

Resample complete ${s.y === null ? 'observations' : 'paired differences (second column minus first)'} with replacement 2,000 times using seed ${s.seed}. Exclude rows marked with nulls. Use inclusive 2.5th and 97.5th percentiles. Coincident endpoints give a collapsed interval.

Rows must be independent. Small samples can give unreliable intervals. Confirm the units with the source before interpretation. Original labels and units are omitted.`,
      ),
      markdown(
        'program',
        '## Reviewed Python\n\nThe function below comes from the included `bootstrap.py`. The final cell replaces its command-line input with a checked file.',
      ),
      code('analysis', approved.slice(0, footer).trimEnd()),
      markdown(
        'verification',
        '## Checks and figure\n\nVerify the input bytes before parsing. Compare counts, estimate and interval endpoints at full precision before displaying any result.',
      ),
      code('helpers', helpers.trimEnd()),
      markdown(
        'result',
        '## Results\n\nBlue dots show observations or paired differences. Vertical offsets separate points. Green marks the estimate and the interval when available.',
      ),
      code(
        'reproduce',
        `def reproduce():
    rows = read_input(
        "${input}",
        "${run.sha256}",
        "${python}",
    )
    result = analyze(rows, "${s.operation}", ${s.seed})
    check_result(result, "${digest}")
    show_result(rows, result, "${method}", display)


reproduce()`,
      ),
      markdown(
        'origin',
        `## Origin

Solvio run \`${run.key}\` · ${engine} · Python ${python}

Compare these SHA-256 fingerprints with the source record. The Run JSON fingerprint identifies this revision, including its replay comparison if present.

- Run JSON · \`${record}\`
- Numeric input · \`${run.sha256}\`
- Source table · \`${run.table}\`
- Approved Python · \`${s.script}\`
- Runtime profile · \`${profile.profile}\`

These checks detect differences. Confirm the source of the archive independently.`,
      ),
    ],
  }
  const bytes = zipSync(
    {
      'analysis.ipynb': strToU8(JSON.stringify(notebook, null, 2)),
      'bootstrap.py': strToU8(approved),
      'pyproject.toml': strToU8(environment),
      'README.md': strToU8('# Reproduce a Solvio bootstrap run\n\n' + setup + '\n'),
    },
    { mtime: new Date(2020, 0, 1) },
  )
  return new Blob([new Uint8Array(bytes)], { type: 'application/zip' })
}
