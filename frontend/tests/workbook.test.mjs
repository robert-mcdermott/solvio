import test from 'node:test'
import assert from 'node:assert/strict'
import { strToU8, zipSync } from 'fflate'
import { columnLetters, excelTime, formatKind, idPattern, readWorkbook, reading, tableNotes } from '../src/workbook.ts'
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

function book(sheets, { name = 'study.xlsx', mac = false, prefix = '', pending = false } = {}) {
  const strings = []
  const files = {}
  sheets.forEach(({ rows, merges = [], hiddenRows = [], cols = '', area = '' }, i) => {
    const body = rows.map((cells, r) => cells.length
      ? `<row r="${r + 1}"${hiddenRows.includes(r) ? ' hidden="1"' : ''}>${cells.map((c, n) => cell(c, columnLetters(n) + (r + 1), strings)).join('')}</row>` : '').join('')
    const xml = `<?xml version="1.0"?><worksheet xmlns="x"><!-- a <row> in a comment -->${cols}<sheetData>${body}</sheetData>${merges.length ? `<mergeCells>${merges.map((m) => `<mergeCell ref="${m}"/>`).join('')}</mergeCells>` : ''}</worksheet>`
    if (area) {
      files[`xl/worksheets/_rels/sheet${i + 1}.xml.rels`] = strToU8('<Relationships><Relationship Id="t" Type="http://x/table" Target="../tables/table1.xml"/></Relationships>')
      files['xl/tables/table1.xml'] = strToU8(`<table id="1" name="Table1" ${area}><autoFilter ref="A1:B2"/></table>`)
    }
    files[`xl/worksheets/sheet${i + 1}.xml`] = strToU8(prefix ? xml.replace(/<(\/?)([a-zA-Z])/g, `<$1${prefix}:$2`) : xml)
  })
  files['_rels/.rels'] = strToU8('<Relationships><Relationship Id="r1" Type="http://x/officeDocument" Target="xl/workbook.xml"/></Relationships>')
  files['xl/workbook.xml'] = strToU8(`<workbook><workbookPr${mac ? ' date1904="1"' : ''}/><sheets>${sheets.map((s, i) => `<sheet name="${escape(s.name)}" sheetId="${i + 1}"${s.state ? ` state="${s.state}"` : ''} r:id="rId${i + 1}"/>`).join('')}</sheets>${pending ? '<calcPr calcId="1" fullCalcOnLoad="1"/>' : ''}</workbook>`)
  files['xl/_rels/workbook.xml.rels'] = strToU8(`<Relationships>${sheets.map((_, i) => `<Relationship Id="rId${i + 1}" Type="http://x/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="s" Type="http://x/sharedStrings" Target="/xl/sharedStrings.xml"/><Relationship Id="y" Type="http://x/styles" Target="styles.xml"/></Relationships>`)
  files['xl/sharedStrings.xml'] = strToU8(`<sst>${strings.map((s) => `<si><t xml:space="preserve">${escape(s)}</t></si>`).join('')}</sst>`)
  files['xl/styles.xml'] = strToU8(`<styleSheet><numFmts><numFmt numFmtId="164" formatCode="dd\\-mmm\\-yy&quot; at &quot;hh:mm"/><numFmt numFmtId="165" formatCode="00000"/><numFmt numFmtId="166" formatCode="&quot;PT-&quot;000"/><numFmt numFmtId="167" formatCode="h:mm AM/PM"/><numFmt numFmtId="168" formatCode="[mm]"/><numFmt numFmtId="169" formatCode="mm:ss.00"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="9"/><xf numFmtId="46"/>${[165, 166, 167, 168, 169].map((n) => `<xf numFmtId="${n}"/>`).join('')}</cellXfs></styleSheet>`)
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
  assert.equal(excelTime(0.75, 'time'), '18:00:00')
  assert.equal(excelTime(1.25, 'elapsed'), '30:00:00')
  assert.equal(excelTime(-3, 'date'), '-3')
  const t = await table([['id', 'day'], ['a', D(42428)]], {}, { mac: true })
  assert.deepEqual(t.rows, [['a', '2020-02-29']])
})

test('knows what a number format shows', () => {
  for (const [code, kind] of [
    ['yyyy-mm-dd', 'date'], ['mmm', 'date'], ['[$-409]d/m/yy h:mm AM/PM;@', 'moment'], ['[h]:mm:ss', 'elapsed'], ['[mm]', 'elapsed'], ['[ss].00', 'elapsed'], ['mm:ss.0', 'time'],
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
    '1 line below the table was left out.',
    '2 rows above the column names were left out.',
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
  assert.match(reading(t.file).warnings.join(), /1 entry in “gene” is a date\. Excel may have changed names/)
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
  const large = { tables: [{ name: 'study_D', size: 49_999_995 }], left: [] }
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

// What the researcher is told to look at.
const warned = (t) => reading(t.file).warnings.join('\n')

test('a small summary beside the table does not move the column names', async () => {
  const rows = Array.from({ length: 12 }, (_, i) => ['P' + i, i, i * 2])
  rows[6] = [...rows[6], null, null, 'Mean x', 5.5, 'SD x', 3.6]
  const t = await table([['ID', 'x', 'y'], ...rows])
  assert.deepEqual(t.columns, ['ID', 'x', 'y'])
  assert.equal(t.rows.length, 12)
  assert.match(warned(t), /Left out beside the table: columns F to I\./)
  // The same beside a table of two columns.
  const two = await table([['ID', 'x'], ['a', 1], ['b', 2, null, 'Mean', 1.5], ['c', 3]])
  assert.deepEqual([two.columns, two.rows.length], [['ID', 'x'], 3])
})

test('headings over several columns without a second line keep the first row as data', async () => {
  const genes = [['TP53', 5, 5.1, 6, 6.1], ['MYC', 7, 7.1, 8, 8.1], ['KRAS', 1, 2, 3, 4]]
  const merged = await table([['Gene', 'Control', null, 'Treated', null], ...genes], { merges: ['B1:C1', 'D1:E1'] })
  assert.deepEqual(merged.columns, ['Gene', 'Control', 'Control (2)', 'Treated', 'Treated (2)'])
  assert.deepEqual(merged.rows[0], ['TP53', '5', '5.1', '6', '6.1'])
  assert.match(warned(merged), /names each of them, as in “Control”, “Control \(2\)”/)
  // Without merged cells, or with names over only some of the columns.
  for (const names of [['ID', 'Visit 1', null, 'Visit 2'], ['ID', 'Arm']]) {
    const t = await table([names, ...genes])
    assert.deepEqual([t.columns[1], t.rows.length], [names[1], 3])
    assert.match(warned(t), /without a name were named by letter: “column C”/)
  }
  // Numbered replicates are names, and so are words over numbers.
  const numbered = await table([['Gene', 'Control', null, 'Treated', null], [null, 1, 2, 1, 2], ...genes], { merges: ['A1:A2', 'B1:C1', 'D1:E1'] })
  assert.deepEqual(numbered.columns, ['Gene', 'Control 1', 'Control 2', 'Treated 1', 'Treated 2'])
  // Labels typed over the first of their columns are needed where the names repeat.
  const typed = await table([[null, 'Left', null, 'Right'], ['ID', 'a', 'b', 'a', 'b'], ...genes])
  assert.deepEqual(typed.columns, ['ID', 'Left a', 'Left b', 'Right a', 'Right b'])
  assert.match(warned(typed), /The labels “Left”, “Right” were added/)
})

test('a title over part of the table is not part of the column names', async () => {
  const t = await table([['Trial 12, ' + 'long '.repeat(30)], ['id', 'arm', 'score'], ['p1', 'A', 1], ['p2', 'B', 2]], { merges: ['A1:B1'] })
  assert.deepEqual(t.columns, ['id', 'arm', 'score'])
  // Few rows, or none, fill the other columns.
  const few = await table([['Trial 12'], ['id', 'reason', 'day'], ['p1'], ['p2'], ['p3', 'moved'], ['p4']])
  assert.deepEqual([few.columns, few.rows.length], [['id', 'reason', 'day'], 4])
  const unnamed = await table([[null, 'reason', 'day'], ['p1'], ['p2'], ['p3', 'moved', 4], ['p4']])
  assert.deepEqual([unnamed.columns, unnamed.rows.length], [['column A', 'reason', 'day'], 4])
})

test('details about a study above the table are not its column names', async () => {
  const data = [['ID', 'Arm', 'Age'], ['P1', 'A', 40], ['P2', 'B', 41], ['P3', 'B', 45]]
  for (const gap of [[], [[]]]) {
    const t = await table([['Study', 'ABC-123'], ['Site', 'Boston'], ...gap, ...data])
    assert.deepEqual([t.columns, t.rows.length], [data[0], 3])
    assert.match(warned(t), /2 rows above the column names were left out, such as “Site”, “Boston”/)
  }
  // Years are names.
  assert.deepEqual((await table([['Gene', 2019, 2020], ['TP53', 1, 2], ['MYC', 3, 4]])).columns, ['Gene', '2019', '2020'])
})

test('joins a row of units to the names, and asks about one that could be data', async () => {
  const rows = [['p1', 1, 60], ['p2', 2, 61], ['p3', 3, 62]]
  const units = await table([['Patient', 'Dose', 'Weight'], [null, 'mg', 'kg'], ...rows], { merges: ['A1:A2'] })
  assert.deepEqual([units.columns, units.rows.length], [['Patient', 'Dose mg', 'Weight kg'], 3])
  const unsure = await table([['Patient', 'Dose', 'Weight'], ['unit', 'mg', 'kg'], ...rows])
  assert.equal(unsure.rows.length, 4)
  assert.match(warned(unsure), /holds words where the others hold numbers: “unit”, “mg”, “kg”/)
})

test('says what stands beside, below and inside a table', async () => {
  const pair = await table([['ID', 'Dose', null, 'ID', 'Weight'], ['p1', 1, null, 'q9', 70], ['p2', 2, null, 'q8', 71]])
  assert.match(warned(pair), /An empty column divides the table before “ID \(2\)”/)
  const noted = await table([['ID', 'Arm', 'Age'], ['p1', 'A', 40], ['p2', 'B', 41], ['Note: ages at consent']])
  assert.equal(noted.rows.length, 2)
  assert.match(warned(noted), /Left out below the table: “Note: ages at consent”/)
  const summed = await table([['ID', 'Arm', 'Age'], ['p1', 'A', 40], ['p2', 'B', 42], ['Mean', null, 41]])
  assert.match(warned(summed), /looks like a summary, “Mean”/)
})

test('an Excel table says exactly where it is', async () => {
  const t = await table(
    [['Exported', 'today', 'by', 'us'], ['id', 'x'], ['a', 1], ['b', 2], ['Total', 3], ['see', 'also']],
    { area: 'ref="A2:B5" totalsRowCount="1"' },
  )
  assert.deepEqual([t.columns, t.rows], [['id', 'x'], [['a', '1'], ['b', '2']]])
  assert.deepEqual(reading(t.file).warnings, ['6 cells outside the Excel table were left out.'])
})

test('formulas that were never calculated are blank and not 0', async () => {
  const sum = { v: 0, f: 'B2+1' }
  const rows = [['id', 'x', 'sum'], ['a', 1, sum], ['b', 2, sum]]
  const t = await table(rows, {}, { pending: true })
  assert.deepEqual(t.rows, [['a', '1', ''], ['b', '2', '']])
  assert.match(warned(t), /2 formulas had no saved result/)
  // Excel saved these results itself, so they stay.
  const saved = await table(rows)
  assert.deepEqual(saved.rows[0], ['a', '1', '0'])
  assert.match(warned(saved), /Every formula on this sheet has the saved result 0/)
  const mixed = await table([...rows, ['c', 3, { v: 4, f: 'B4+1' }]], {}, { pending: true })
  assert.deepEqual([mixed.rows[0][2], warned(mixed)], ['0', ''])
})

test('keeps identifiers, dates behind a time and fractions of a second', async () => {
  const t = await table([
    ['site', 'patient', 'taken', 'waited', 'reaction', 'long'],
    [{ v: 42, s: 5 }, { v: 7, s: 6 }, { v: 45352.604166666664, s: 7 }, { v: 0.0625, s: 8 }, { v: 12.34 / 86400, s: 9 }, { v: '12345678901234567890' }],
  ])
  assert.deepEqual(t.rows, [['00042', 'PT-007', '2024-03-01 14:30:00', '01:30:00', '00:00:12.340', '12345678901234567890']])
  assert.match(warned(t), /Numbers in “patient” are written as Excel shows them, such as PT-007/)
  assert.match(warned(t), /Longer ones in “long” may have changed/)
  for (const code of ['0', '0.00', '#,##0', '00" mg"', '"mg "0', undefined]) assert.equal(idPattern(code), undefined, code)
  assert.equal(idPattern('000\\-00').length, 6)
})

test('numbers repeated names without making new repeats', async () => {
  assert.deepEqual((await table([['A', 'A', 'A (2)'], [1, 2, 3]])).columns, ['A', 'A (3)', 'A (2)'])
})

test('reads a long sheet, and one bad sheet does not hold back the others', async () => {
  const long = Array.from({ length: 130_000 }, (_, i) => [i, 1])
  const read = await readWorkbook(book([{ name: 'Long', rows: [['id', 'x'], ...long] }, { name: 'Next', rows: [['id', 'x'], [1, 2]] }]))
  assert.deepEqual(read.sheets.map((s) => s.rows), [130_000, 1])
})

test('never cuts a character in half', async () => {
  const name = 'Change from baseline to week 12, group \u{1d6fd} adjusted'
  const t = await table([['id', name], ['a', { v: 0.5, s: 3 }]])
  assert.ok(reading(t.file).notes.join('').isWellFormed())
})
