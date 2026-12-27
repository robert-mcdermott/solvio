import { strFromU8, unzipSync } from 'fflate'

// Turns each worksheet of an Excel workbook into a CSV file in this browser, so that every
// analysis can read it like any other table. The workbook itself is never sent anywhere.

export type Sheet = { file: File; sheet: string; rows: number; columns: number }
export type Workbook = { sheets: Sheet[]; left: { sheet: string; why: string }[] }

// Older formats are recognized too, to say what to do with them.
export const isWorkbook = (name: string) => /\.xls[xmb]?$/i.test(name)

const MAX_FILE = 25_000_000
const MAX_CONTENTS = 300_000_000
const MAX_CELLS = 5_000_000

// How a sheet became a CSV file. The researcher and the model both see it.
export type Reading = {
  sheet: string
  workbook: string
  // “80 rows and 6 columns”
  size: string
  // What was changed or left out as a matter of course.
  notes: string[]
  // What the researcher should look at.
  warnings: string[]
}
const readings = new WeakMap<File, Reading>()
export const reading = (file?: File) => file && readings.get(file)
export function tableNotes(file?: File) {
  const found = reading(file)
  return found
    ? ['Sheet “' + found.sheet + '” of ' + found.workbook + ' · ' + found.size + '.', ...found.warnings, ...found.notes]
    : []
}

type Attribute = (name: string) => string | undefined

const attribute = new Map<string, RegExp>()
function attributes(text: string): Attribute {
  return (name) => {
    let find = attribute.get(name)
    if (!find)
      attribute.set(name, (find = new RegExp('(?:^|\\s)(?:[\\w.-]+:)?' + name + '\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\')')))
    const found = find.exec(text)
    return found ? unescaped(found[1] ?? found[2]) : undefined
  }
}

const named: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }

function unescaped(text: string) {
  if (text.includes('&'))
    text = text.replace(/&(?:#x([\da-f]+)|#(\d+)|(amp|lt|gt|quot|apos));/gi, (all, hex, code, name) => {
      if (name) return named[name.toLowerCase()]
      const point = hex ? parseInt(hex, 16) : Number(code)
      return point <= 0x10ffff ? String.fromCodePoint(point) : all
    })
  // Excel writes control characters this way.
  return text.includes('_x')
    ? text.replace(/_x([\da-fA-F]{4})_/g, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
    : text
}

// Calls back for each tag, with the text that follows it. The files are written by software and
// use a small part of XML, without entities of their own.
function scan(
  xml: string,
  open: (name: string, attr: Attribute, text: string, empty: boolean) => void,
  close: (name: string, text: string) => void = () => {},
) {
  if (xml.includes('<![CDATA['))
    xml = xml.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, (_, text: string) =>
      text.replaceAll('&', '&amp;').replaceAll('<', '&lt;'))
  if (xml.includes('<!--')) xml = xml.replace(/<!--[\s\S]*?-->/g, '')
  const tags = /<(\/?)([^\s/>]+)((?:"[^"]*"|'[^']*'|[^"'>])*)>([^<]*)/g
  for (let tag = tags.exec(xml); tag; tag = tags.exec(xml)) {
    const name = tag[2].slice(tag[2].indexOf(':') + 1)
    if (tag[1]) close(name, tag[4])
    else open(name, attributes(tag[3]), tag[4], tag[3].endsWith('/'))
  }
}

function sharedStrings(xml: string) {
  const strings: string[] = []
  let text = ''
  let spoken = false
  scan(
    xml,
    (name, _, after, empty) => {
      if (name === 'si') {
        text = ''
        if (empty) strings.push('')
      } else if (name === 'rPh') spoken = !empty
      else if (name === 't' && !spoken && !empty) text += unescaped(after)
    },
    (name) => {
      if (name === 'si') strings.push(text)
      else if (name === 'rPh') spoken = false
    },
  )
  return strings
}

type Format = 'date' | 'moment' | 'time' | 'elapsed' | 'percent' | undefined

// What kind of number a cell format shows. Excel stores dates and times as plain numbers.
export function formatKind(id: number, code?: string): Format {
  if (code === undefined) {
    if ((id >= 14 && id <= 17) || (id >= 27 && id <= 31) || id === 36 || (id >= 50 && id <= 58)) return 'date'
    if (id === 22) return 'moment'
    if (id === 46) return 'elapsed'
    if ((id >= 18 && id <= 21) || (id >= 32 && id <= 35) || id === 45 || id === 47) return 'time'
    return id === 9 || id === 10 ? 'percent' : undefined
  }
  const shown = code
    .split(';')[0]
    .replace(/"[^"]*"|\\.|_.|\*./g, '')
    .replace(/\[(?!h+\]|m+\]|s+\])[^\]]*\]/gi, '')
  if (/general/i.test(shown)) return undefined
  // Brackets mean a length of time, such as [h]:mm or [mm].
  if (shown.includes('[')) return 'elapsed'
  // A lone m is a month, unless hours or seconds stand beside it.
  const time = /[hs]/i.test(shown)
  const date = /[yd]/i.test(shown) || (/m/i.test(shown) && !time)
  if (date) return time ? 'moment' : 'date'
  if (time) return 'time'
  return shown.includes('%') ? 'percent' : undefined
}

// A format that shows a number as an identifier, such as 00000 or "PT-"000, as literal text and
// single zeros. A unit after the number doesn't count.
export function idPattern(code = '') {
  const parts = code.split(';')[0].replace(/\[[^\]]*\]/g, '').match(/"[^"]*"|\\.|[\s\S]/g) ?? []
  if (parts.at(-1) !== '0' || parts.filter((p) => p === '0').length < 2) return undefined
  if (parts.some((p) => p.length === 1 && !/[0 /-]/.test(p))) return undefined
  return parts.map((p) => (p[0] === '"' ? { text: p.slice(1, -1) } : p[0] === '\\' ? { text: p[1] } : p === '0' ? {} : { text: p }))
}

function asId(n: number, pattern: { text?: string }[]) {
  const digits = [...String(n)]
  let shown = ''
  for (let i = pattern.length - 1; i >= 0; i--)
    shown = (pattern[i].text ??
      // The first zero takes every digit that is left.
      (pattern.slice(0, i).some((p) => p.text === undefined) ? (digits.pop() ?? '0') : digits.splice(0).join('') || '0')) + shown
  return shown
}

type Formats = { kinds: Format[]; ids: ReturnType<typeof idPattern>[] }

function cellFormats(xml: string): Formats {
  const codes = new Map<number, string>()
  const formats: Formats = { kinds: [], ids: [] }
  let inside = false
  scan(
    xml,
    (name, attr) => {
      if (name === 'numFmt') codes.set(Number(attr('numFmtId')), attr('formatCode') ?? '')
      else if (name === 'cellXfs') inside = true
      else if (name === 'xf' && inside) {
        const id = Number(attr('numFmtId') ?? 0)
        formats.kinds.push(formatKind(id, codes.get(id)))
        formats.ids.push(idPattern(codes.get(id)))
      }
    },
    (name) => {
      if (name === 'cellXfs') inside = false
    },
  )
  return formats
}

const two = (n: number) => String(n).padStart(2, '0')

// Fractions of a second matter for reaction times, so they stay when there are any.
const thousandths = (ms: number) => (ms % 1000 ? '.' + String(ms % 1000).padStart(3, '0') : '')

export function excelTime(value: number, kind: 'date' | 'moment' | 'time' | 'elapsed', from1904 = false) {
  const ms = Math.round(value * 86_400_000)
  const seconds = Math.floor(ms / 1000)
  // A length of time can pass 24 hours. A clock time can't, so a larger number also holds a day.
  if (value >= 0 && (kind === 'elapsed' || (kind === 'time' && value < 1)))
    return two(Math.floor(seconds / 3600)) + ':' + two(Math.floor(seconds / 60) % 60) + ':' + two(seconds % 60) + thousandths(ms)
  // Excel counts 29 February 1900, which never happened.
  const days = from1904 ? value + 1462 : value < 60 ? value + 1 : value
  const at = new Date(Math.round((days - 25569) * 86_400_000))
  if (value < 0 || Number.isNaN(at.getTime()) || at.getUTCFullYear() > 9999) return String(value)
  const day = at.toISOString().slice(0, 10)
  return kind !== 'date' || ms % 86_400_000 ? day + ' ' + at.toISOString().slice(11, 19) + thousandths(at.getTime()) : day
}

const columnNumber = (letters: string) =>
  [...letters.toUpperCase()].reduce((sum, c) => sum * 26 + c.charCodeAt(0) - 64, 0) - 1

export function columnLetters(index: number) {
  let text = ''
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26))
    text = String.fromCharCode(65 + ((n - 1) % 26)) + text
  return text
}

function place(ref: string | undefined) {
  const found = /^\$?([A-Z]{1,3})\$?(\d+)$/i.exec(ref ?? '')
  return found ? { row: Number(found[2]) - 1, column: columnNumber(found[1]) } : undefined
}

type Merge = { top: number; bottom: number; left: number; right: number }
type Grid = {
  rows: Map<number, string[]>
  // Cells that Excel stores as dates, by row.
  dates: Map<number, Set<number>>
  percents: Set<number>
  merges: Merge[]
  errors: number
  // Formulas, those without a saved result, and those whose saved result is 0.
  formulas: number
  uncalculated: number
  zeros: { row: number; column: number }[]
  // Columns with numbers that a format shows as identifiers, and with more digits than Excel keeps.
  ids: Map<number, string>
  long: Set<number>
  hidden: number
  hiddenColumns: Set<number>
}

function readSheet(xml: string, strings: string[], formats: Formats, from1904: boolean): Grid {
  const grid: Grid = {
    rows: new Map(), dates: new Map(), percents: new Set(), merges: [], errors: 0, formulas: 0, uncalculated: 0,
    zeros: [], ids: new Map(), long: new Set(), hidden: 0, hiddenColumns: new Set(),
  }
  let row = -1
  let column = -1
  let cells: string[] = []
  let hidden = false
  let type = 'n'
  let style = 0
  let value: string | undefined
  let formula = false
  let spoken = false
  let total = 0
  function finish() {
    let text = value ?? ''
    if (formula) {
      grid.formulas++
      if (value === undefined || (type === 'n' && !value.trim())) grid.uncalculated++
      else if (type === 'n' && Number(value) === 0) grid.zeros.push({ row, column })
    }
    if (type === 's') text = strings[Number(text)] ?? ''
    else if (type === 'b') text = text === '' ? '' : Number(text) ? 'TRUE' : 'FALSE'
    else if (type === 'e') {
      grid.errors++
      text = ''
    } else if (type === 'd') text = text.replace('T', ' ').replace(/( 00:00:00)?(\.0+)?Z?$/, '')
    else if (type === 'n' && text.trim()) {
      const n = Number(text)
      const kind = formats.kinds[style]
      const pattern = formats.ids[style]
      if (Number.isFinite(n)) {
        if (kind && kind !== 'percent') {
          text = excelTime(n, kind, from1904)
          if (kind !== 'elapsed' && (kind !== 'time' || n >= 1)) {
            const known = grid.dates.get(row) ?? new Set()
            grid.dates.set(row, known.add(column))
          }
        } else {
          if (kind) grid.percents.add(column)
          if (Number.isInteger(n) && Math.abs(n) >= 1e15) grid.long.add(column)
          if (pattern && Number.isSafeInteger(n) && n >= 0) {
            text = asId(n, pattern)
            if (!grid.ids.has(column)) grid.ids.set(column, text)
          } else if (!/^\s*-?\d{16,}\s*$/.test(text)) text = String(n)
        }
      }
    }
    if (!text.trim()) return
    if (++total > MAX_CELLS) throw Error('This workbook has more than 5 million filled cells. Save the sheet you need as CSV.')
    cells[column] = text
  }
  scan(
    xml,
    (name, attr, text, empty) => {
      if (name === 'row') {
        row = Number(attr('r') ?? row + 2) - 1
        column = -1
        cells = []
        hidden = /^(1|true)$/.test(attr('hidden') ?? '')
        if (!empty) grid.rows.set(row, cells)
      } else if (name === 'c') {
        column = place(attr('r'))?.column ?? column + 1
        type = attr('t') ?? 'n'
        style = Number(attr('s') ?? 0)
        value = undefined
        formula = false
      } else if (name === 'col') {
        if (/^(1|true)$/.test(attr('hidden') ?? ''))
          for (let c = Number(attr('min')) - 1; c < Math.min(Number(attr('max')), 16_384); c++) grid.hiddenColumns.add(c)
      } else if (name === 'f') formula = true
      else if (name === 'v') value = empty ? '' : unescaped(text)
      else if (name === 'rPh') spoken = !empty
      else if (name === 't' && !spoken && !empty) value = (value ?? '') + unescaped(text)
      else if (name === 'mergeCell') {
        const [from, to] = (attr('ref') ?? '').split(':').map(place)
        if (from && to) grid.merges.push({ top: from.row, bottom: to.row, left: from.column, right: to.column })
      }
    },
    (name) => {
      if (name === 'c') finish()
      else if (name === 'rPh') spoken = false
      else if (name === 'row') {
        if (!cells.length) grid.rows.delete(row)
        else if (hidden) grid.hidden++
      }
    },
  )
  return grid
}

const filled = (cells?: string[]) => (cells ? cells.reduce((n, c) => n + (c ? 1 : 0), 0) : 0)
const count = (n: number, one: string, many = one + 's') => n.toLocaleString('en-US') + ' ' + (n === 1 ? one : many)
const plain = (text = '') => text.replace(/\s+/g, ' ').trim()
const cut = (text: string, most: number) => {
  const letters = [...text]
  return letters.length > most ? letters.slice(0, most - 1).join('') + '…' : text
}
const least = (numbers: number[]) => numbers.reduce((a, b) => Math.min(a, b), Infinity)

export type Table = { header: string[]; rows: string[][]; notes: string[]; warnings: string[] }

// Finds the one table on a sheet: its column names, and the rows below them. area is the range of
// an Excel table, which says exactly where both are.
export function findTable(grid: Grid, area?: Merge & { totals: number }): Table | string {
  const { rows } = grid
  const said: string[] = []
  const warnings: string[] = []
  // Formulas that were never calculated have no value here.
  const uncalculated = grid.uncalculated
  let outside = 0
  if (area)
    for (const [r, cells] of rows) {
      const inside = r >= area.top && r <= area.bottom - area.totals
      cells.forEach((c, i) => {
        if (!c || (inside && i >= area.left && i <= area.right)) return
        if (r < area.top || r > area.bottom || i < area.left || i > area.right) outside++
        delete cells[i]
      })
    }
  // A label that spans several rows belongs to each of them.
  let spanned = 0
  for (const m of grid.merges) {
    const text = rows.get(m.top)?.[m.left]
    if (!text) continue
    for (let r = m.top + 1; r <= m.bottom && r - m.top < 100_000; r++) {
      const cells = rows.get(r)
      if (!cells || cells[m.left]) continue
      cells[m.left] = text
      if (grid.dates.get(m.top)?.has(m.left)) grid.dates.set(r, (grid.dates.get(r) ?? new Set()).add(m.left))
      spanned++
    }
  }
  const order = [...rows.keys()].filter((r) => filled(rows.get(r))).sort((a, b) => a - b)
  if (order.length < 2) return 'no table'
  const cell = (i: number, c: number) => rows.get(order[i])?.[c] ?? ''
  const columns = (i: number) => (rows.get(order[i]) ?? []).flatMap((c, at) => (c ? [at] : []))
  const isDate = (i: number, c: number) => !!grid.dates.get(order[i])?.has(c)
  // Numbers, dates, times and yes or no are values. Everything else is words.
  const isValue = (i: number, c: number) => {
    const text = cell(i, c)
    return !!text && (isDate(i, c) || Number.isFinite(Number(text)) || /^(\d+:\d\d(:\d\d(\.\d+)?)?|TRUE|FALSE)$/.test(text))
  }
  const words = (i: number) => columns(i).every((c) => !isValue(i, c))
  const adjacent = (i: number) => i > 0 && order[i] === order[i - 1] + 1

  if (order.slice(0, 200).every((r) => filled(rows.get(r)) === 1)) {
    const texts = order.map((r) => rows.get(r)!.find(Boolean)!)
    if (texts.reduce((sum, t) => sum + t.length, 0) / texts.length > 40) return 'text and no table'
  }
  const left = least(order.map((r) => rows.get(r)!.findIndex(Boolean)))

  // The columns that the rows after a row fill, and those that mostly hold values.
  const known = new Map<number, { dense: number[]; any: Set<number>; values: Set<number>; dates: Set<number> }>()
  function under(at: number) {
    const found = known.get(at)
    if (found) return found
    const seen: { n: number; values: number; dates: number }[] = []
    for (let i = at + 1; i < Math.min(order.length, at + 201); i++)
      for (const c of columns(i)) {
        const s = (seen[c] ??= { n: 0, values: 0, dates: 0 })
        s.n++
        if (isValue(i, c)) s.values++
        if (isDate(i, c)) s.dates++
      }
    const most = seen.reduce((n, s) => Math.max(n, s?.n ?? 0), 0)
    const made = { dense: [] as number[], any: new Set<number>(), values: new Set<number>(), dates: new Set<number>() }
    seen.forEach((s, c) => {
      made.any.add(c)
      if (s.n >= most / 2) made.dense.push(c)
      if (s.values >= 0.8 * s.n) made.values.add(c)
      if (s.dates >= 0.8 * s.n) made.dates.add(c)
    })
    known.set(at, made)
    return made
  }
  // Headings over several columns. One alone in its row that starts at the first column is a title.
  const across = (i: number) =>
    grid.merges.filter((m) =>
      m.top === order[i] && m.bottom === m.top && m.right > m.left && cell(i, m.left) &&
      (m.left > left || columns(i).length > 1))
  const spans = grid.merges.length ? across : () => []
  // The text that names a column in one row.
  const label = (i: number, c: number) => {
    const m = spans(i).find((g) => c >= g.left && c <= g.right)
    return plain(m ? cell(i, m.left) : cell(i, c))
  }
  const covers = (i: number) => {
    const all = new Set(columns(i))
    for (const m of spans(i)) for (let c = m.left; c <= m.right; c++) all.add(c)
    return all
  }
  // Titles and remarks above a table name few of its columns. Row names often have no heading.
  function fits(i: number) {
    const { dense } = under(i)
    const names = covers(i)
    const hits = dense.filter((c) => names.has(c)).length
    if (hits) return hits >= 0.6 * dense.length || (hits === dense.length - 1 && !names.has(dense[0]))
    // Only the row names are complete, and they have no heading.
    return dense.length === 1 && names.size > 1 && names.has(dense[0] + 1) && words(i)
  }
  // Whether a row holds values where the rows below it do. Years can be names.
  const dataLike = (i: number) =>
    columns(i).filter((c) => under(i).values.has(c) && isValue(i, c) && isDate(i, c) === under(i).dates.has(c) && !/^(19|20)\d\d$/.test(cell(i, c)))

  const reach = Math.min(order.length - 1, 100)
  let start = 0
  if (!area) {
    while (start < reach && !fits(start)) start++
    if (start === reach && !fits(start)) start = 0
    // Details about a study can look like a small table above the real one.
    for (let i = start + 1, filledBefore = covers(start); i < reach; i++) {
      const fresh = columns(i).filter((c) => !filledBefore.has(c))
      const { dense, any, values } = under(i)
      const added = fresh.filter((c) => any.has(c))
      // One cell above several names is a title, even if few rows fill the other columns.
      const next = columns(start)[0] + 1
      const title = columns(start).length === 1 && fresh.includes(next) && (any.has(next) || i === start + 1 || !adjacent(i))
      const between = Array.from({ length: i - start }, (_, n) => start + n)
      if (
        words(i) && fits(i) && !spans(start).length &&
        (added.length || title
          ? title || (added.length >= columns(start).length / 2 && (!adjacent(i) || added.some((c) => values.has(c) && dense.includes(c))))
          : !adjacent(i) && between.every(words) && dense.some((c) => values.has(c) && cell(i, c)))
      ) {
        start = i
        filledBefore = covers(i)
      } else for (const c of columns(i)) filledBefore.add(c)
    }
    // Names that stand over only some of the columns are still names, if the next row holds data.
    if (adjacent(start) && dataLike(start).length && words(start - 1) && covers(start - 1).size > 1) start--
  }

  // The next row can hold a second line of names, under headings over several columns.
  function named(i: number) {
    const inside = [...covers(i - 1)].filter((c) => spans(i - 1).some((m) => c >= m.left && c <= m.right) && cell(i, c))
    if (!inside.length) return false
    const { values, dates } = under(i)
    if (inside.some((c) => (values.has(c) && !isValue(i, c)) || (isDate(i, c) && !dates.has(c)))) return true
    const beside = columns(i).filter((c) => !inside.includes(c))
    if (beside.some((c) => cell(i - 1, c) && plain(cell(i - 1, c)) !== plain(cell(i, c)))) return false
    if (inside.every((c) => !isValue(i, c)) || beside.some((c) => cell(i - 1, c))) return true
    // Numbered replicates, such as 1, 2 and 3 under each heading.
    return spans(i - 1).every((m) => {
      const numbers = inside.filter((c) => c >= m.left && c <= m.right).map((c) => Number(cell(i, c)))
      return numbers.every((n, k) => n === numbers[0] + k && numbers[0] <= 1)
    })
  }
  const heads = [start]
  if (!area) {
    while (spans(start).length && start + 2 < order.length && adjacent(start + 1) && named(start + 1)) heads.push(++start)
    while (heads[0] > 0 && adjacent(heads[0]) && spans(heads[0] - 1).length && words(heads[0] - 1)) heads.unshift(heads[0] - 1)
  }
  // Units often stand in a row of their own under the names.
  const below = under(start + 1)
  const units = columns(start + 1).filter((c) => below.values.has(c))
  if (!area && start + 3 < order.length && adjacent(start + 1) && units.length && units.every((c) => !isValue(start + 1, c)) && words(start + 1)) {
    const first = below.dense[0]
    const same = !cell(start + 1, first) || plain(cell(start + 1, first)) === plain(cell(start, first))
    if (same) {
      heads.push(++start)
      said.push('The row under the column names was joined to them, such as ' + listed([plain(cell(start, units[0]))]) + '.')
    } else if (units.length > 1)
      warnings.push('The first row holds words where the others hold numbers: ' + listed(columns(start + 1).map((c) => cell(start + 1, c))) + '. Check that it isn’t part of the column names.')
  }
  if (start + 1 >= order.length) return 'column names but no rows'

  // The table ends where an empty column sets apart something without names or without rows.
  const last = order.reduce((most, r) => Math.max(most, rows.get(r)!.length), 0)
  const holds = new Uint32Array(last)
  for (let i = start + 1; i < order.length; i++) for (const c of columns(i)) holds[c]++
  const name = (c: number) => heads.reduce<string[]>((all, i) => {
    const text = label(i, c)
    return text && text !== all.at(-1) ? [...all, text] : all
  }, []).join(' ')
  const blocks: number[][] = []
  for (let c = 0, open = false; c < last; c++) {
    const used = holds[c] || name(c)
    if (used && open) blocks.at(-1)!.push(c)
    else if (used) blocks.push([c])
    open = !!used
  }
  const { dense } = under(start)
  const kept = blocks.filter((b) => b.some((c) => holds[c]) && b.some((c) => name(c) || dense.includes(c)))
  const used = kept.flat()
  const apart = blocks.filter((b) => !kept.includes(b))
  if (!used.length) return 'column names but no rows'
  const size = (i: number) => used.reduce((n, c) => n + (cell(i, c) ? 1 : 0), 0)
  let body = Array.from({ length: order.length - start - 1 }, (_, n) => start + 1 + n).filter(size)

  // Remarks below a table come after an empty row and fill one cell each.
  const remarks: string[] = []
  if (used.length > 2 && !area) {
    let end = body.length
    while (end > 1 && size(body[end - 1]) === 1) end--
    const gap = body.findIndex((i, n) => n >= end && order[i] > order[n ? body[n - 1] : start] + 1)
    let ends = end < body.length && gap >= 0 ? gap : body.length
    // Some follow the last row directly. They start in the first column and read like a sentence.
    const longest = body.slice(0, end).reduce((most, i) => Math.max(most, cell(i, used[0]).length), 0)
    while (ends > end && ends > 1) {
      const text = plain(cell(body[ends - 1], used[0]))
      if (!text.includes(' ') || !(/^(notes?|source|abbreviations?|legend|key|remarks?|comments?)\b|^[*†‡§]/i.test(text) || (text.length > 40 && text.length > 2 * longest))) break
      ends--
      remarks.unshift(text)
    }
    if (ends < body.length) {
      warnings.push(...(remarks.length ? ['Left out below the table: ' + listed(remarks) + '.'] : []))
      const others = body.length - ends - remarks.length
      if (others > 0) said.push(count(others, 'line') + ' below the table ' + (others === 1 ? 'was' : 'were') + ' left out.')
      body = body.slice(0, ends)
    }
  }
  if (!body.length) return 'column names but no rows'
  const gaps = body.filter((i, n) => order[i] > order[n ? body[n - 1] : start] + 1).length

  // Labels that were typed over the first of several columns, where the names alone repeat.
  const own = used.map(name)
  let typed: string[] = []
  const over = heads[0] - 1
  if (!area && over >= 0 && adjacent(heads[0]) && !spans(over).length && words(over) && columns(over).length > 1 && !fits(over) && new Set(own.filter(Boolean)).size < own.filter(Boolean).length) {
    typed = columns(over).map((c) => plain(cell(over, c)))
    let current = ''
    used.forEach((c, n) => {
      current = plain(cell(over, c)) || current
      own[n] = [current, own[n]].filter(Boolean).join(' ')
    })
  }
  const taken = new Set<string>()
  const given = new Set(own)
  let unnamed: string[] = []
  let repeated = 0
  let shortened = 0
  const header = used.map((c, n) => {
    let text = own[n]
    if (!text) unnamed.push((text = 'column ' + columnLetters(c)))
    if (text.length > 100) {
      text = cut(text, 60)
      shortened++
    }
    let unique = text
    for (let k = 2; taken.has(unique) || (k > 2 && given.has(unique)); k++) unique = text + ' (' + k + ')'
    if (unique !== text) repeated++
    taken.add(unique)
    return unique
  })
  const table = body.map((i) => used.map((c) => cell(i, c)))

  const skipped = heads[0] - (typed.length ? 1 : 0)
  if (skipped > 0) {
    const text = count(skipped, 'row') + ' above the column names ' + (skipped === 1 ? 'was' : 'were') + ' left out'
    const wide = Array.from({ length: skipped }, (_, i) => i).filter((i) => columns(i).length > 1).pop()
    if (wide === undefined) said.push(text + '.')
    else warnings.push(text + ', such as ' + listed(columns(wide).map((c) => cell(wide, c))) + '. Check that they aren’t data.')
  }
  if (outside) warnings.push(count(outside, 'cell') + ' outside the Excel table ' + (outside === 1 ? 'was' : 'were') + ' left out.')
  if (area?.totals) said.push('The total row of the Excel table was left out.')
  if (apart.length)
    warnings.push('Left out beside the table: ' + (apart.length === 1 && apart[0].length === 1 ? 'column ' : 'columns ') + listedPlain(apart.map((b) => columnLetters(b[0]) + (b.length > 1 ? ' to ' + columnLetters(b.at(-1)!) : ''))) + '.')
  if (kept.length > 1) warnings.push('An empty column divides the table before ' + listed(kept.slice(1).map((b) => header[used.indexOf(b[0])])) + '. Check that the sheet holds one table.')
  if (gaps) warnings.push('The table has empty rows inside it. Check that the sheet holds one table.')
  if (!area && heads.length === 1 && dataLike(start).length >= columns(start).length / 2) warnings.push('The column names look like a row of data: ' + listed(header) + '. Check that the sheet names its columns.')
  const ending = body.slice(-5).filter((i) => /^(mean|average|avg|sum|(grand |sub)?totals?|sd|std\.? ?dev\.?|sem?|median|count|n)$/i.test(plain(cell(i, used[0]))))
  if (ending.length && ending.length < body.length) warnings.push('The table ends with what looks like a summary, ' + listed(ending.map((i) => plain(cell(i, used[0])))) + '. It is included as data.')
  if (typed.length) warnings.push('The labels ' + listed(typed) + ' were added to the names of the columns from there to the next label.')
  const groups = heads.flatMap(spans)
  if (heads.length > 1 && groups.length) said.push('Headings over several columns were added to the column names.')
  else if (groups.length) warnings.push('A heading over several columns names each of them, as in ' + listed(groups.slice(0, 1).flatMap((m) => used.flatMap((c, n) => (c >= m.left && c <= m.right ? [header[n]] : [])))) + '.')
  if (unnamed.length) {
    const inner = unnamed.filter((n) => n !== 'column ' + columnLetters(used[0]))
    const text = count(unnamed.length, 'column') + ' without a name ' + (unnamed.length === 1 ? 'was' : 'were') + ' named by letter'
    if (inner.length) warnings.push(text + ': ' + listed(unnamed) + '.')
    else said.push(text + '.')
  }
  if (repeated) said.push('Repeated column names were numbered.')
  if (shortened) said.push('Long column names were shortened.')
  if (spanned) said.push('Merged cells were filled down, so each row has its value.')
  if (grid.hidden) warnings.push(count(grid.hidden, 'hidden row') + (grid.hidden === 1 ? ' is' : ' are') + ' included.')
  const where = (has: (c: number) => boolean) => used.flatMap((c, n) => (has(c) ? [header[n]] : []))
  const unseen = where((c) => grid.hiddenColumns.has(c))
  if (unseen.length) warnings.push('Hidden in Excel and included here: ' + listed(unseen) + '.')
  if (grid.errors) warnings.push(count(grid.errors, 'cell') + ' with an Excel error, such as #DIV/0!, ' + (grid.errors === 1 ? 'is' : 'are') + ' blank here.')
  if (uncalculated)
    warnings.push(count(uncalculated, 'formula') + ' had no saved result and ' + (uncalculated === 1 ? 'is' : 'are') + ' blank here. Open the workbook in Excel and save it to fill them in.')
  else if (grid.zeros.length > 1 && grid.zeros.length === grid.formulas)
    warnings.push('Every formula on this sheet has the saved result 0. If that isn’t right, open the workbook in Excel and save it.')
  const long = where((c) => grid.long.has(c))
  if (long.length) warnings.push('Excel keeps 15 digits of a number. Longer ones in ' + listed(long) + ' may have changed before you saved the workbook.')
  for (const [c, shown] of grid.ids) {
    const at = used.indexOf(c)
    if (at >= 0) (/\p{L}/u.test(shown) ? warnings : said).push('Numbers in ' + listed([header[at]]) + ' are written as Excel shows them, such as ' + shown + '.')
  }
  const parts = where((c) => grid.percents.has(c))
  if (parts.length) said.push('Percentages are fractions here, so 25% is 0.25, in ' + listed(parts) + '.')
  // Excel turns gene names such as SEPT2 and MARCH1 into dates.
  const changed = used.flatMap((c, n) => {
    let dates = 0
    let texts = 0
    for (const i of body)
      if (isDate(i, c)) dates++
      else if (cell(i, c) && Number.isNaN(Number(cell(i, c)))) texts++
    return dates && (texts > dates || /\b(genes?|symbols?)\b/i.test(header[n])) ? [{ name: header[n], dates }] : []
  })
  for (const { name, dates } of changed.slice(0, 3))
    warnings.push(count(dates, 'entry', 'entries') + ' in ' + listed([name]) + (dates === 1 ? ' is a date' : ' are dates') + '. Excel may have changed names such as SEPT2 or MARCH1.')
  return { header, rows: table, notes: said, warnings }
}

const listedPlain = (names: string[]) => names.slice(0, 3).join(', ') + (names.length > 3 ? ' and ' + (names.length - 3) + ' more' : '')
const listed = (names: string[]) => listedPlain(names.map((n) => '“' + cut(n, 40) + '”'))

const quoted = (text: string) => (/[",\r\n]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text)

function target(from: string, to: string) {
  if (to.startsWith('/')) return to.slice(1)
  const parts = from.split('/').slice(0, -1)
  for (const step of to.split('/'))
    if (step === '..') parts.pop()
    else if (step !== '.') parts.push(step)
  return parts.join('/')
}

export async function readWorkbook(file: File): Promise<Workbook> {
  if (file.size > MAX_FILE) throw Error('Use a workbook of up to 25 MB, or save the sheet you need as CSV.')
  const data = new Uint8Array(await file.arrayBuffer())
  // Old and password-protected workbooks share a different container.
  if (/\.xlsb$/i.test(file.name) || (data[0] === 0xd0 && data[1] === 0xcf))
    throw Error('This workbook is in another Excel format or has a password. Save it as .xlsx without a password.')
  let size = 0
  let parts: Record<string, Uint8Array>
  try {
    parts = unzipSync(data, {
      filter: (f) => {
        if (!/\.(xml|rels)$/i.test(f.name) || /(^|\/)(drawings|charts|media|theme|comments|pivot\w*)\//i.test(f.name)) return false
        size += f.originalSize
        if (size > MAX_CONTENTS) throw Error('too large')
        return true
      },
    })
  } catch {
    throw Error(size > MAX_CONTENTS
      ? 'This workbook is too large to read here. Save the sheet you need as CSV.'
      : 'This workbook could not be read. Open it in Excel and save it again as .xlsx.')
  }
  const text = (name: string) => (parts[name] ? strFromU8(parts[name]) : '')
  let main = 'xl/workbook.xml'
  scan(text('_rels/.rels'), (name, attr) => {
    if (name === 'Relationship' && attr('Type')?.endsWith('/officeDocument')) main = target('', attr('Target') ?? main)
  })
  const links = new Map<string, string>()
  let strings: string[] = []
  let formats: Formats = { kinds: [], ids: [] }
  scan(text(main.replace(/([^/]+)$/, '_rels/$1.rels')), (name, attr) => {
    if (name !== 'Relationship') return
    const path = target(main, attr('Target') ?? '')
    links.set(attr('Id') ?? '', path)
    if (attr('Type')?.endsWith('/sharedStrings')) strings = sharedStrings(text(path))
    if (attr('Type')?.endsWith('/styles')) formats = cellFormats(text(path))
  })
  const sheets: { name: string; path?: string; hidden: boolean }[] = []
  let from1904 = false
  // Set by programs that write formulas without calculating them. Some save 0 as every result.
  let pending = false
  scan(text(main), (name, attr) => {
    if (name === 'calcPr') pending = /^(1|true)$/.test(attr('fullCalcOnLoad') ?? '')
    if (name === 'workbookPr') from1904 = /^(1|true)$/.test(attr('date1904') ?? '')
    if (name === 'sheet')
      sheets.push({ name: attr('name') ?? 'Sheet', path: links.get(attr('id') ?? ''), hidden: (attr('state') ?? 'visible') !== 'visible' })
  })
  if (!sheets.length) throw Error('This workbook has no sheets that Solvio can read.')
  const left: Workbook['left'] = []
  const found: { name: string; table: Table }[] = []
  let failed: Error | undefined
  function read(path: string) {
    const xml = text(path)
    if (!xml) return 'no table'
    const grid = readSheet(xml, strings, formats, from1904)
    if (pending && grid.zeros.length === grid.formulas) {
      for (const { row, column } of grid.zeros) delete grid.rows.get(row)?.[column]
      grid.uncalculated += grid.zeros.length
    }
    return findTable(grid, tableArea(path, grid))
  }
  // The range of an Excel table, if a sheet has one and it holds most of the sheet.
  function tableArea(path: string, grid: Grid) {
    const areas: (Merge & { totals: number })[] = []
    scan(text(path.replace(/([^/]+)$/, '_rels/$1.rels')), (name, attr) => {
      if (name !== 'Relationship' || !attr('Type')?.endsWith('/table')) return
      scan(text(target(path, attr('Target') ?? '')), (tag, of) => {
        const [from, to] = tag === 'table' ? (of('ref') ?? '').split(':').map(place) : []
        if (from && to && of('headerRowCount') !== '0')
          areas.push({ top: from.row, bottom: to.row, left: from.column, right: to.column, totals: Number(of('totalsRowCount') ?? 0) || 0 })
      })
    })
    if (areas.length !== 1) return undefined
    const [area] = areas
    let inside = 0
    let all = 0
    for (const [r, cells] of grid.rows)
      cells.forEach((c, i) => {
        if (!c) return
        all++
        if (r >= area.top && r <= area.bottom && i >= area.left && i <= area.right) inside++
      })
    return inside > all / 2 ? area : undefined
  }
  for (const sheet of sheets) {
    if (sheet.hidden) {
      left.push({ sheet: sheet.name, why: 'hidden' })
      continue
    }
    // One sheet that can't be read doesn't hold back the others.
    let table: Table | string
    try {
      table = sheet.path ? read(sheet.path) : 'no table'
    } catch (err) {
      failed = err as Error
      table = 'could not be read'
    }
    if (typeof table === 'string') left.push({ sheet: sheet.name, why: table })
    else found.push({ name: sheet.name, table })
  }
  if (!found.length && failed) throw failed
  if (!found.length)
    throw Error('No table was found in this workbook. Put column names in one row, with the data in the rows below.')
  const stem = file.name.replace(/\.[^.]+$/, '')
  return {
    left,
    sheets: found.map(({ name, table }) => {
      const csv = [table.header, ...table.rows].map((row) => {
        const line = row.map(quoted).join(',')
        // A blank line would be skipped, although it is a row here.
        return line || '""'
      })
      const made = new File([csv.join('\n') + '\n'], (found.length > 1 ? stem + '_' + name.replace(/[\\/:*?"<>|\s]+/g, ' ').trim() : stem) + '.csv', { type: 'text/csv' })
      readings.set(made, {
        sheet: name,
        workbook: file.name,
        size: count(table.rows.length, 'row') + ' and ' + count(table.header.length, 'column'),
        notes: table.notes,
        warnings: table.warnings,
      })
      return { file: made, sheet: name, rows: table.rows.length, columns: table.header.length }
    }),
  }
}
