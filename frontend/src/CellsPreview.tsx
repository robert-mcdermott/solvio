import { useState } from 'react'

// What a worker found in a single-cell file. It never includes a cell or the name of a patient.
export type CellsFile = {
  rows: number
  columns: string[]
  genes: number
  matrices: { path: string; kind: string; genes: number; filled: number }[]
  // The matrix with raw counts, if there is one.
  counts: string
  maps: string[]
  results: string[]
  // The column that names the donor or sample of each cell, and how many it names.
  patient: string
  patients: number
  of_patient: string[]
  // The values of each label, each with its number of cells and of donors.
  labels: Record<string, [string, number, number][]>
  // Gigabytes that the file takes in memory, and that a program has.
  loads: number
  memory: number
  fits: boolean
}

const count = (n: number) => n.toLocaleString('en-US')
const KIND = /cell.?type|celltype|annotat|cluster/i

// Cell types first, then labels that describe donors, then the rest.
export function labelOrder({ labels, of_patient }: Pick<CellsFile, 'labels' | 'of_patient'>) {
  const rank = (name: string) =>
    /cell.?type|celltype/i.test(name) ? 0 : KIND.test(name) ? 1 : of_patient.includes(name) ? 2 : 3
  return Object.keys(labels).sort((a, b) => rank(a) - rank(b))
}

export function CellsPreview({ file }: { file: CellsFile }) {
  const names = labelOrder(file)
  const [label, choose] = useState(names[0])
  const values = file.labels[label] ?? []
  return (
    <>
      <p className="file-sum">
        <b>{count(file.rows)}</b> cells · <b>{count(file.genes)}</b> genes
        {file.patient && (
          <>
            {' '}
            · <b>{count(file.patients)}</b> donors or samples in <code>{file.patient}</code>
          </>
        )}
      </p>
      {names.length > 0 && (
        <>
          <select aria-label="Label" value={label} onChange={(e) => choose(e.target.value)}>
            {names.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          <div className="file-table" tabIndex={0} role="region" aria-label={'Cells by ' + label}>
            <table>
              <thead>
                <tr>
                  <th>{label}</th>
                  <th className="number">Cells</th>
                  <th className="number">Share</th>
                  {file.patient && <th className="number">{file.patient}</th>}
                </tr>
              </thead>
              <tbody>
                {values.map(([value, cells, donors]) => (
                  <tr key={value}>
                    <td title={value}>{value}</td>
                    <td className="number">{count(cells)}</td>
                    <td className="number">{((100 * cells) / file.rows).toFixed(1)}%</td>
                    {file.patient && <td className="number">{count(donors)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <ul className="file-facts">
        <li>
          {file.counts ? (
            <>
              Raw counts are in <code>{file.counts}</code>.
            </>
          ) : (
            'This file has no raw counts. Genes are then compared on normalized values, which is less reliable.'
          )}
        </li>
        {!file.patient && (
          <li>
            No column seems to name the donor or sample. Without one, groups of donors can’t be compared fairly,
            because the cells of one donor are alike.
          </li>
        )}
        {file.maps.length > 0 && <li>Stored maps: {file.maps.join(', ')}.</li>}
        <li>
          {file.fits
            ? `It takes ${file.loads < 0.1 ? 'under 0.1' : file.loads} GB in memory, and a program has ${file.memory} GB.`
            : `It takes about ${file.loads} GB in memory, and a program has ${file.memory} GB. Programs read it in pieces, and new maps or clusters use a subset of the cells.`}
        </li>
      </ul>
    </>
  )
}
