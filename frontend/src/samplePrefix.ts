export function samplePrefix(name: string) {
  return /^(.+[._ -]|[A-Za-z]+)\d+$/.exec(name)?.[1]
}
