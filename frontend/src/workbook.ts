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

type Format = 'date' | 'moment' | 'time' | 'percent' | undefined

// What kind of number a cell format shows. Excel stores dates and times as plain numbers.
export function formatKind(id: number, code?: string): Format {
  if (code === undefined) {
    if ((id >= 14 && id <= 17) || (id >= 27 && id <= 31) || id === 36 || (id >= 50 && id <= 58)) return 'date'
    if (id === 22) return 'moment'
    if ((id >= 18 && id <= 21) || (id >= 32 && id <= 35) || (id >= 45 && id <= 47)) return 'time'
    return id === 9 || id === 10 ? 'percent' : undefined
  }
  const shown = code
    .split(';')[0]
    .replace(/"[^"]*"|\\.|_.|\*./g, '')
    .replace(/\[(?!h+\]|m+\]|s+\])[^\]]*\]/gi, '')
  if (/general/i.test(shown)) return undefined
  // A lone m is a month, unless hours or seconds stand beside it.
  const time = /[hs]/i.test(shown)
  const date = /[yd]/i.test(shown) || (/m/i.test(shown) && !time)
  if (date) return time ? 'moment' : 'date'
  if (time) return 'time'
  return shown.includes('%') ? 'percent' : undefined
}

function cellFormats(xml: string) {
  const codes = new Map<number, string>()
  const formats: Format[] = []
  let inside = false
  scan(
    xml,
    (name, attr) => {
      if (name === 'numFmt') codes.set(Number(attr('numFmtId')), attr('formatCode') ?? '')
      else if (name === 'cellXfs') inside = true
      else if (name === 'xf' && inside) {
        const id = Number(attr('numFmtId') ?? 0)
        formats.push(formatKind(id, codes.get(id)))
      }
    },
    (name) => {
      if (name === 'cellXfs') inside = false
    },
  )
  return formats
}

const two = (n: number) => String(n).padStart(2, '0')

export function excelTime(value: number, kind: 'date' | 'moment' | 'time', from1904 = false) {
  const seconds = Math.round(value * 86400)
  if (kind === 'time' && value >= 0) {
    // A clock time, or a length of time that can pass 24 hours.
    return two(Math.floor(seconds / 3600)) + ':' + two(Math.floor(seconds / 60) % 60) + ':' + two(seconds % 60)
  }
  // Excel counts 29 February 1900, which never happened.
  const days = from1904 ? value + 1462 : value < 60 ? value + 1 : value
  const at = new Date(Math.round((days - 25569) * 86400) * 1000)
  if (value < 0 || Number.isNaN(at.getTime()) || at.getUTCFullYear() > 9999) return String(value)
  const day = at.toISOString().slice(0, 10)
  return kind === 'moment' || seconds % 86400 ? day + ' ' + at.toISOString().slice(11, 19) : day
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
  uncalculated: number
  hidden: number
  hiddenColumns: Set<number>
}

function readSheet(xml: string, strings: string[], formats: Format[], from1904: boolean): Grid {
  const grid: Grid = {
    rows: new Map(), dates: new Map(), percents: new Set(), merges: [], errors: 0, uncalculated: 0, hidden: 0,
    hiddenColumns: new Set(),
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
    if (formula && (value === undefined || (type === 'n' && !value.trim()))) grid.uncalculated++
    if (type === 's') text = strings[Number(text)] ?? ''
    else if (type === 'b') text = text === '' ? '' : Number(text) ? 'TRUE' : 'FALSE'
    else if (type === 'e') {
      grid.errors++
      text = ''
    } else if (type === 'd') text = text.replace('T', ' ').replace(/( 00:00:00)?(\.0+)?Z?$/, '')
    else if (type === 'n' && text.trim()) {
      const n = Number(text)
      const kind = formats[style]
      if (Number.isFinite(n)) {
        if (kind && kind !== 'percent') {
          text = excelTime(n, kind, from1904)
          if (kind !== 'time') {
            const known = grid.dates.get(row) ?? new Set()
            grid.dates.set(row, known.add(column))
          }
        } else {
          if (kind) grid.percents.add(column)
          text = String(n)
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

export type Table = { header: string[]; rows: string[][]; notes: string[]; warnings: string[] }

// Finds the one table on a sheet: its column names, and the rows below them.
export function findTable(grid: Grid): Table | string {
  const { rows, merges } = grid
  const said: string[] = []
  const warnings: string[] = []
  // A label that spans several rows belongs to each of them.
  let spanned = 0
  for (const m of merges) {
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
  const width = order.slice(0, 200).reduce((most, r) => Math.max(most, filled(rows.get(r))), 0)
  if (width === 1) {
    const texts = order.map((r) => rows.get(r)!.find(Boolean)!)
    if (texts.reduce((sum, t) => sum + t.length, 0) / texts.length > 40) return 'text and no table'
  }
  const left = Math.min(...order.map((r) => rows.get(r)!.findIndex(Boolean)))
  // Titles and remarks above a table fill few of its columns. Row names often have no heading.
  let start = order.findIndex((r) => {
    const cells = rows.get(r)!
    const n = filled(cells)
    return n >= Math.ceil(0.6 * width) || (n === width - 1 && !cells[left])
  })
  if (start < 0) start = 0
  // A heading over several columns names a group of them, unless it is a title over all of them.
  const across = (r: number) => merges.filter((m) => m.top === r && m.bottom === r && m.right > m.left && rows.get(r)?.[m.left])
  const right = order.slice(0, 200).reduce((most, r) => Math.max(most, rows.get(r)!.length - 1), 0)
  const groups = (at: number) =>
    at >= 0 && at + 1 < order.length && order[at + 1] === order[at] + 1
      ? across(order[at]).filter((m) => m.left > left || m.right < right)
      : []
  let above = groups(start)
  if (above.length) start++
  else above = groups(start - 1)
  if (start + 1 >= order.length) return 'column names but no rows'
  const top = order[start]
  let body = order.slice(start + 1)
  const skipped = start - (above.length ? 1 : 0)
  // Remarks below a table come after an empty row and fill one cell each.
  let end = body.length
  while (width > 2 && end > 1 && filled(rows.get(body[end - 1])) === 1) end--
  if (end < body.length) {
    const gap = body.findIndex((r, i) => i >= end && r > (i ? body[i - 1] : top) + 1)
    if (gap >= 0) end = gap
    else end = body.length
  }
  const below = body.length - end
  body = body.slice(0, end)
  if (!body.length) return 'column names but no rows'
  const gaps = body.filter((r, i) => r > (i ? body[i - 1] : top) + 1).length
  const used: number[] = []
  const last = Math.max(rows.get(top)!.length, body.reduce((most, r) => Math.max(most, rows.get(r)!.length), 0))
  const holds = new Uint8Array(last)
  for (const r of body) rows.get(r)!.forEach((c, i) => c && (holds[i] = 1))
  for (let c = 0; c < last; c++) if (holds[c] || rows.get(top)![c]) used.push(c)

  const names = new Map<string, number>()
  let unnamed = 0
  let repeated = 0
  const header = used.map((c) => {
    const group = above.find((m) => c >= m.left && c <= m.right)
    const own = rows.get(top)![c]?.replace(/\s+/g, ' ').trim()
    const parent = group && rows.get(group.top)![group.left].replace(/\s+/g, ' ').trim()
    let name = [parent, own !== parent && own].filter(Boolean).join(' ')
    if (!name) {
      name = 'column ' + columnLetters(c)
      unnamed++
    }
    const seen = (names.get(name) ?? 0) + 1
    names.set(name, seen)
    if (seen > 1) {
      repeated++
      name += ' (' + seen + ')'
    }
    return name
  })
  const table = body.map((r) => used.map((c) => rows.get(r)![c] ?? ''))

  if (skipped) said.push(count(skipped, 'row') + ' above the column names ' + (skipped === 1 ? 'was' : 'were') + ' left out.')
  if (below) said.push(count(below, 'line') + ' below the table ' + (below === 1 ? 'was' : 'were') + ' left out.')
  if (gaps) warnings.push('The table has empty rows inside it. Check that the sheet holds one table.')
  if (above.length) said.push('Headings over several columns were added to the column names.')
  if (unnamed) said.push(count(unnamed, 'column') + ' without a name ' + (unnamed === 1 ? 'was' : 'were') + ' named by letter.')
  if (repeated) said.push('Repeated column names were numbered.')
  if (spanned) said.push('Merged cells were filled down, so each row has its value.')
  if (grid.hidden) warnings.push(count(grid.hidden, 'hidden row') + (grid.hidden === 1 ? ' is' : ' are') + ' included.')
  const unseen = used.flatMap((c, i) => (grid.hiddenColumns.has(c) ? [header[i]] : []))
  if (unseen.length) warnings.push('Hidden in Excel and included here: ' + listed(unseen) + '.')
  if (grid.errors) warnings.push(count(grid.errors, 'cell') + ' with an Excel error, such as #DIV/0!, ' + (grid.errors === 1 ? 'is' : 'are') + ' blank here.')
  if (grid.uncalculated)
    warnings.push(count(grid.uncalculated, 'formula') + ' had no saved result and ' + (grid.uncalculated === 1 ? 'is' : 'are') + ' blank here. Open the workbook in Excel and save it to fill them in.')
  const parts = used.flatMap((c, i) => (grid.percents.has(c) ? [header[i]] : []))
  if (parts.length) said.push('Percentages are fractions here, so 25% is 0.25, in ' + listed(parts) + '.')
  // Excel turns gene names such as SEPT2 and MARCH1 into dates.
  const changed = used.flatMap((c, i) => {
    let dates = 0
    let words = 0
    for (const r of body)
      if (grid.dates.get(r)?.has(c)) dates++
      else if (rows.get(r)![c] && Number.isNaN(Number(rows.get(r)![c]))) words++
    return dates && words > dates ? [{ name: header[i], dates }] : []
  })
  for (const { name, dates } of changed.slice(0, 3))
    warnings.push(count(dates, 'entry', 'entries') + ' in ' + listed([name]) + (dates === 1 ? ' is a date' : ' are dates') + ' among text. Excel may have changed names such as SEPT2 or MARCH1.')
  return { header, rows: table, notes: said, warnings }
}

const listed = (names: string[]) =>
  names.slice(0, 3).map((n) => '“' + n.slice(0, 40) + '”').join(', ') + (names.length > 3 ? ' and ' + (names.length - 3) + ' more' : '')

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
  let formats: Format[] = []
  scan(text(main.replace(/([^/]+)$/, '_rels/$1.rels')), (name, attr) => {
    if (name !== 'Relationship') return
    const path = target(main, attr('Target') ?? '')
    links.set(attr('Id') ?? '', path)
    if (attr('Type')?.endsWith('/sharedStrings')) strings = sharedStrings(text(path))
    if (attr('Type')?.endsWith('/styles')) formats = cellFormats(text(path))
  })
  const sheets: { name: string; path?: string; hidden: boolean }[] = []
  let from1904 = false
  scan(text(main), (name, attr) => {
    if (name === 'workbookPr') from1904 = /^(1|true)$/.test(attr('date1904') ?? '')
    if (name === 'sheet')
      sheets.push({ name: attr('name') ?? 'Sheet', path: links.get(attr('id') ?? ''), hidden: (attr('state') ?? 'visible') !== 'visible' })
  })
  if (!sheets.length) throw Error('This workbook has no sheets that Solvio can read.')
  const left: Workbook['left'] = []
  const found: { name: string; table: Table }[] = []
  for (const sheet of sheets) {
    if (sheet.hidden) {
      left.push({ sheet: sheet.name, why: 'hidden' })
      continue
    }
    const xml = sheet.path ? text(sheet.path) : ''
    const table = xml ? findTable(readSheet(xml, strings, formats, from1904)) : 'no table'
    if (typeof table === 'string') left.push({ sheet: sheet.name, why: table })
    else found.push({ name: sheet.name, table })
  }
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
