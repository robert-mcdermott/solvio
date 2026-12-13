export type Recipe = {
  operation: 'ols' | 'theil_sen'
  xScale: 'linear' | 'log10'
  yScale: 'linear' | 'log10'
}
export function fitProgram(recipe: Recipe): string
export function fitPayload(operation: Recipe['operation'], rows: number[][]): string
