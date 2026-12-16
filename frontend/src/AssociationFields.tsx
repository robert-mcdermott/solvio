import { fields, keys, type Mapping, type Build, type AssociationFigure } from './association'
import type { Dataset } from './dataset'
export function AssociationFields({
  columns,
  map,
  build,
  setBuild,
  measure,
  setMeasure,
  table,
}: {
  columns: Mapping
  map: (v: Mapping) => void
  build: Build | ''
  setBuild: (v: Build | '') => void
  measure: AssociationFigure['measure']
  setMeasure: (v: AssociationFigure['measure']) => void
  table: Dataset
}) {
  return (
    <div className="association-map">
      <label>
        Genome build
        <select value={build} onChange={(e) => setBuild(e.target.value as Build)}>
          <option value="">Choose build</option>
          <option>GRCh37</option>
          <option>GRCh38</option>
        </select>
      </label>
      {keys.map((key) => (
        <label key={key}>
          {fields[key][0]}
          <select
            value={columns[key]}
            onChange={(e) => {
              map({ ...columns, [key]: +e.target.value })
              if (key === 'effect') setMeasure('none')
            }}
          >
            <option value="-1">
              {['chr', 'bp', 'p'].includes(key) ? 'Choose column' : 'Ignore'}
            </option>
            {table.columns.map((name, i) => (
              <option key={i} value={i}>
                {name}
              </option>
            ))}
          </select>
        </label>
      ))}
      {columns.effect !== -1 && (
        <label>
          Estimate scale
          <select
            value={measure}
            onChange={(e) => setMeasure(e.target.value as AssociationFigure['measure'])}
          >
            <option value="none">Choose scale</option>
            <option value="beta">Beta</option>
            <option value="OR">Odds ratio</option>
          </select>
        </label>
      )}
    </div>
  )
}
