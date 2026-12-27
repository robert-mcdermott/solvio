import test from 'node:test'
import assert from 'node:assert/strict'
import { strToU8, zipSync } from 'fflate'
import { columnLetters, excelTime, formatKind, readWorkbook, reading, tableNotes } from '../src/workbook.ts'
import { addTables, isTable, openTables, originalTable, removeTable, withoutMentions } from '../src/tableFiles.ts'
import { parseTable } from '../src/dataset.ts'

const escape = (text) => String(text).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;')
const D = (v) => ({ v, s: 1 })

// Writes a cell the way Excel does. Text goes to the shared strings.
function cell(value, ref, strings) {
  if (value === null || value === undefined) return ''
  if (typeof value === 'object') {
    const { v, s = 0, t, f } = value
    return `<c r="${ref}" s="${s}"${t ? ` t="${t}"` : ''}>${f ? `<f>${escape(f)}</f>` : ''}${v === undefined ? '' : `<v>${escape(v)}</v>`}</c>`
  }
  if (typeof value === 'number') return `<c r="${ref}"><v>${value}</v></c>`
  if (typeof value === 'boolean') return `<c r="${ref}" t="b"><v>${value ? 1 : 0}</v></c>`
  let at = strings.indexOf(value)
  if (at < 0) at = strings.push(value) - 1
  return `<c r="${ref}" t="s"><v>${at}</v></c>`
}

function book(sheets, { name = 'study.xlsx', mac = false, prefix = '' } = {}) {
  const strings = []
  const files = {}
  sheets.forEach(({ rows, merges = [], hiddenRows = [], cols = '' }, i) => {
    const body = rows.map((cells, r) => cells.length
      ? `<row r="${r + 1}"${hiddenRows.includes(r) ? ' hidden="1"' : ''}>${cells.map((c, n) => cell(c, columnLetters(n) + (r + 1), strings)).join('')}</row>` : '').join('')
    const xml = `<?xml version="1.0"?><worksheet xmlns="x"><!-- a <row> in a comment -->${cols}<sheetData>${body}</sheetData>${merges.length ? `<mergeCells>${merges.map((m) => `<mergeCell ref="${m}"/>`).join('')}</mergeCells>` : ''}</worksheet>`
    files[`xl/worksheets/sheet${i + 1}.xml`] = strToU8(prefix ? xml.replace(/<(\/?)([a-zA-Z])/g, `<$1${prefix}:$2`) : xml)
  })
  files['_rels/.rels'] = strToU8('<Relationships><Relationship Id="r1" Type="http://x/officeDocument" Target="xl/workbook.xml"/></Relationships>')
  files['xl/workbook.xml'] = strToU8(`<workbook><workbookPr${mac ? ' date1904="1"' : ''}/><sheets>${sheets.map((s, i) => `<sheet name="${escape(s.name)}" sheetId="${i + 1}"${s.state ? ` state="${s.state}"` : ''} r:id="rId${i + 1}"/>`).join('')}</sheets></workbook>`)
  files['xl/_rels/workbook.xml.rels'] = strToU8(`<Relationships>${sheets.map((_, i) => `<Relationship Id="rId${i + 1}" Type="http://x/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="s" Type="http://x/sharedStrings" Target="/xl/sharedStrings.xml"/><Relationship Id="y" Type="http://x/styles" Target="styles.xml"/></Relationships>`)
  files['xl/sharedStrings.xml'] = strToU8(`<sst>${strings.map((s) => `<si><t xml:space="preserve">${escape(s)}</t></si>`).join('')}</sst>`)
  files['xl/styles.xml'] = strToU8('<styleSheet><numFmts><numFmt numFmtId="164" formatCode="dd\\-mmm\\-yy&quot; at &quot;hh:mm"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="9"/><xf numFmtId="46"/></cellXfs></styleSheet>')
  return new File([zipSync(files)], name)
}

const table = async (rows, extra = {}, options) => {
  const read = await readWorkbook(book([{ name: 'Data', rows, ...extra }], options))
  return { ...parseTable(await read.sheets[0].file.text(), ','), file: read.sheets[0].file }
}

test('reads values of every kind', async () => {
  const t = await table([
    ['id', 'dose, mg', 'seen', 'at', 'share', 'spent', 'ok', 'bad', 'note'],
    ['a "1"', 0.1 + 0.2, D(44931), { v: 44931.5, s: 2 }, { v: 0.25, s: 3 }, { v: 1.25, s: 4 }, true, { v: '#DIV/0!', t: 'e' }, 'x & <y>'],
    ['b', 1e-5, D(59), { v: 1.5, s: 2 }, { v: 1, s: 3 }, { v: 0.5, s: 4 }, false, 3, { v: 'made', t: 'str', f: 'A1&"x"' }],
  ])
  assert.deepEqual(t.columns, ['id', 'dose, mg', 'seen', 'at', 'share', 'spent', 'ok', 'bad', 'note'])
  assert.deepEqual(t.rows, [
    ['a "1"', '0.30000000000000004', '2023-01-05', '2023-01-05 12:00:00', '0.25', '30:00:00', 'TRUE', '', 'x & <y>'],
    ['b', '0.00001', '1900-02-28', '1900-01-01 12:00:00', '1', '12:00:00', 'FALSE', '3', 'made'],
  ])
  assert.deepEqual(reading(t.file).warnings, ['1 cell with an Excel error, such as #DIV/0!, is blank here.'])
  assert.deepEqual(reading(t.file).notes, ['Percentages are fractions here, so 25% is 0.25, in “share”.'])
})

test('reads dates in both of Excel’s calendars', async () => {
  assert.equal(excelTime(1, 'date'), '1900-01-01')
  assert.equal(excelTime(61, 'date'), '1900-03-01')
  assert.equal(excelTime(43890, 'date'), '2020-02-29')
  assert.equal(excelTime(42428, 'date', true), '2020-02-29')
  assert.equal(excelTime(43890.75, 'date'), '2020-02-29 18:00:00')
  assert.equal(excelTime(0.999999, 'time'), '24:00:00')
  assert.equal(excelTime(-3, 'date'), '-3')
  const t = await table([['id', 'day'], ['a', D(42428)]], {}, { mac: true })
  assert.deepEqual(t.rows, [['a', '2020-02-29']])
})

test('knows what a number format shows', () => {
  for (const [code, kind] of [
    ['yyyy-mm-dd', 'date'], ['mmm', 'date'], ['[$-409]d/m/yy h:mm AM/PM;@', 'moment'], ['[h]:mm:ss', 'time'], ['mm:ss.0', 'time'],
    ['0.00%', 'percent'], ['General', undefined], ['0.00" days"', undefined], ['[Red]0.0', undefined], ['#,##0_);(#,##0)', undefined],
    ['0\\d', undefined],
  ]) assert.equal(formatKind(200, code), kind, code)
  assert.equal(formatKind(14), 'date')
  assert.equal(formatKind(2), undefined)
})

test('finds the table below titles and above remarks, and says so', async () => {
  const t = await table([
    ['Trial 12'],
    ['Exported in March'],
    [],
    ['', 'arm', 'score', 'score'],
    ['p1', 'A', 1, 2],
    ['p2', 'B', null, 4],
    [],
    ['* Scores are out of 20'],
  ], { hiddenRows: [5], cols: '<cols><col min="1" max="2"/><col min="3" max="3" hidden="1"/></cols>' })
  assert.deepEqual(t.columns, ['column A', 'arm', 'score', 'score (2)'])
  assert.deepEqual(t.rows, [['p1', 'A', '1', '2'], ['p2', 'B', '', '4']])
  assert.deepEqual(tableNotes(t.file), [
    'Sheet “Data” of study.xlsx · 2 rows and 4 columns.',
    '1 hidden row is included.',
    'Hidden in Excel and included here: “score”.',
    '2 rows above the column names were left out.',
    '1 line below the table was left out.',
    '1 column without a name was named by letter.',
    'Repeated column names were numbered.',
  ])
})

test('joins headings over several columns and fills merged labels down', async () => {
  const t = await table([
    ['Patient', 'Baseline', null, 'Week 12', null],
    [null, 'Score', 'Day', 'Score', 'Day'],
    ['p1', 1, D(44931), 2, D(45000)],
    [null, 3, D(44932), 4, D(45001)],
  ], { merges: ['A1:A2', 'B1:C1', 'D1:E1', 'A3:A4'] })
  assert.deepEqual(t.columns, ['Patient', 'Baseline Score', 'Baseline Day', 'Week 12 Score', 'Week 12 Day'])
  assert.deepEqual(t.rows.map((r) => r.slice(0, 3)), [['p1', '1', '2023-01-05'], ['p1', '3', '2023-01-06']])
})

test('a title over the whole table is not part of the column names', async () => {
  const t = await table([['Trial 12', null, null], ['id', 'arm', 'score'], ['p1', 'A', 1]], { merges: ['A1:C1'] })
  assert.deepEqual(t.columns, ['id', 'arm', 'score'])
})

test('warns where Excel may have changed gene names', async () => {
  const t = await table([['gene', 'n'], ['TP53', 5], [D(45537), 6], ['BRCA1', 7]])
  assert.match(reading(t.file).warnings.join(), /1 entry in “gene” is a date among text/)
})

test('keeps a sparse last row and a single column', async () => {
  // With two columns, a row with one entry is data and not a remark.
  assert.deepEqual((await table([['id', 'x'], ['a', 1], [], ['b']])).rows, [['a', '1'], ['b', '']])
  assert.deepEqual((await table([['x'], [1], [2]])).rows, [['1'], ['2']])
})

test('reads each visible sheet and names what it left out', async () => {
  const file = book([
    { name: 'Visits', rows: [['id', 'x'], ['a', 1]] },
    { name: 'Old', state: 'hidden', rows: [['id', 'x'], ['a', 1]] },
    { name: 'A/B: "arms"', rows: [['id', 'arm'], ['a', 'T']] },
    { name: 'Read me', rows: [['This workbook holds the visits of trial 12, as exported.'], ['Ask the data office before sharing it with anyone.']] },
    { name: 'Empty', rows: [] },
  ])
  const read = await readWorkbook(file)
  assert.deepEqual(read.sheets.map((s) => [s.file.name, s.rows, s.columns]), [['study_Visits.csv', 1, 2], ['study_A B arms.csv', 1, 2]])
  assert.deepEqual(read.left, [{ sheet: 'Old', why: 'hidden' }, { sheet: 'Read me', why: 'text and no table' }, { sheet: 'Empty', why: 'no table' }])
})

test('reads workbooks that prefix their tags', async () => {
  assert.deepEqual((await table([['id', 'x'], ['a', 1]], {}, { prefix: 'x' })).rows, [['a', '1']])
})

test('says what to do with a file it cannot read', async () => {
  const old = new File([new Uint8Array([0xd0, 0xcf, 0x11, 0xe0])], 'old.xls')
  await assert.rejects(readWorkbook(old), /Save it as \.xlsx without a password/)
  await assert.rejects(readWorkbook(new File(['id,x\na,1\n'], 'table.xlsx')), /could not be read/)
  await assert.rejects(readWorkbook(book([{ name: 'S', rows: [['id', 'x']] }])), /No table was found/)
  await assert.rejects(openTables([new File(['x'], 'notes.docx')]), /CSV, TSV or Excel/)
  assert.ok(isTable('a.CSV') && isTable('a.xlsx') && isTable('a.xls') && !isTable('a.csv.gz'))
})

test('attaches what one question can use and keeps the rest beside it', async () => {
  const found = await openTables([book(['A', 'B', 'C'].map((name) => ({ name, rows: [['id', 'x'], ['a', name]] })))])
  const names = (d) => [d.tables, d.spare].map((l) => l.map((f) => f.name.slice(6, 7)).join(''))
  assert.deepEqual(names(addTables({}, found, 5)), ['ABC', ''])
  const one = addTables({ submitted: 'q', steps: true }, found, 1)
  assert.deepEqual(names(one), ['A', 'BC'])
  assert.equal(one.submitted, 'q')
  const less = removeTable(addTables({}, found, 5), found.tables[1], true)
  assert.deepEqual(names(less), ['AC', 'B'])
  assert.deepEqual(names(removeTable(less, found.tables[0], false)), ['C', 'B'])
  const large = { tables: [{ name: 'study_D', size: 9_999_995 }], left: [] }
  assert.deepEqual(names(addTables(addTables({}, large, 5), found, 5)), ['D', 'ABC'])
})

test('finds the sheet that an earlier result came from', async () => {
  const file = book(['A', 'B'].map((name) => ({ name, rows: [['id', 'x'], ['a', name]] })))
  const { tables } = await openTables([file])
  const hash = Buffer.from(await crypto.subtle.digest('SHA-256', await tables[1].arrayBuffer())).toString('hex')
  assert.equal((await originalTable(file, hash)).name, 'study_B.csv')
  await assert.rejects(originalTable(file, 'f'.repeat(64)), /several tables/)
  const csv = new File(['id,x\n'], 'a.csv')
  assert.equal(await originalTable(csv, hash), csv)
})

test('mentions of tables shown beside a question become their names', () => {
  const files = [
    { name: 'trial.xlsx', mention: '@me/trial.xlsx' },
    { name: 'site list.csv', mention: '@Lung/site-list.csv#v2' },
  ]
  const said = (question) => withoutMentions(question, files)
  assert.equal(said('@me/trial.xlsx @Lung/site-list.csv#v2 Which site enrolled most?'), 'Which site enrolled most?')
  assert.equal(said('Join @me/trial.xlsx with @Lung/site-list.csv#v2'), 'Join trial.xlsx with site list.csv')
  assert.equal(said('@me/trial.xlsx and @Lung/site-list.csv#v2 differ in what?'), 'trial.xlsx and site list.csv differ in what?')
  assert.equal(said('@me/trial.xlsx'), 'trial.xlsx')
})
