import { followupSchedule } from './visitSchedule'
import { StudyCheckReport } from './StudyCheckReport'
import { checkedPin, type StudyCheck } from './studyCheck'
import { AuditTrail } from './PreparationAudit'
import type { PreparationAudit } from './dataPreparation'
import { PrepareData } from './PrepareData'
import { mappedClinical, clinicalBooks, bindingText } from './clinicalMapping'
import { clinicalPlan, studyAlternatives } from './clinicalDiscovery'
import { useEffect, useState, useRef } from 'react'
import {
  currentStudy,
  studyChoice,
  discoverStudy,
  chooseStudy,
  studyLabel,
  type StudyOption,
  type StudyGoal,
} from './libraryStudy'
import {
  studyLinks,
  fieldText,
  linkedFields,
  linkedStudy,
  mappingRecord,
  pinned,
  isBook,
  type Link,
} from './linkedSchema'
import { checkSchema, schemaFields, type SchemaRoute, type SchemaField } from './schemaPlanning'
import { assessStudy, fitStudy } from './libraryAssessment'
import { readDataset } from './dataset'
import { api, download } from './api'
import { reference, versionEntry } from './fileReferences'
import { libraryFile, tableFile, type Inventory, type Entry } from './libraryInput'
import {
  exactColumns,
  libraryIntent,
  matchesMetadata,
  type LibraryIntent,
} from './libraryDiscovery'

function storageBlock(option: StudyOption, enabled: boolean) {
  if (option.files.some((f) => !/\.(csv|tsv)(\.gz)?$/i.test(f.name)))
    return 'Provide these fields as a CSV or TSV to fit this association.'
  if (!enabled && option.clinical)
    return 'Linking participant and visit records requires an enabled storage runner for this workspace.'
  if (!enabled) return 'Needs a storage runner. Alternatively supply one CSV or TSV up to 1 MiB.'
  if (option.fields.some((name) => !/^\w+$/.test(name)))
    return 'For storage analysis use column names with letters, digits and underscores.'
  if (option.files.reduce((size, f) => size + f.versions[0].size, 0) > 256 * 1024 ** 2)
    return 'Linked files must total 256 MiB or less.'
}

type Result = {
  context: string
  question: string
  files: Entry[]
  message: string
  options?: StudyOption[]
  links?: Link[]
  preview?: { link: Link; columns: SchemaField[] }
  interpret?: { goal: StudyGoal; objective: string }
  prepare?: Entry
  guide?: { kind: 'dictionary' | 'recipe'; file: Entry }
  audit?: PreparationAudit
  studyCheck?: StudyCheck
  versions?: boolean
  draft?: string
  action?: { kind: 'rename' | 'delete' | 'describe'; value?: string }
}

export function useLibraryChat(
  context: string,
  text: string,
  edit: (text: string) => void,
  focus: () => void,
  disabled: boolean,
  upload: () => void,
  update: (data: Inventory) => void,
  project?: string,
  storageRunner = false,
  route?: SchemaRoute,
) {
  context = JSON.stringify([context, route])
  const draft = useRef(text)
  draft.current = text
  const active = useRef(context)
  active.current = context
  const [reply, setReply] = useState<Result>()
  const [limit, setLimit] = useState(6)
  const [saving, setSaving] = useState(false)
  const [error, fail] = useState('')
  const current = reply?.context === context ? reply : undefined
  const matchRequest =
    current?.interpret &&
    text
      .trim()
      .match(
        /^(?:please )?(?:match (?:the )?(?:headings|columns|fields) with ai|use ai to match (?:the )?(?:headings|columns|fields))(?: (?:for|on) file (\d+))?[.!]?$/i,
      )
  const review =
    current?.links &&
    text.trim().match(/^(?:please )?(?:review|check) (?:link|set|group) (\d+)[.!]?$/i)
  const repeat = current?.studyCheck && followupSchedule(text)
  const intent: LibraryIntent | undefined = review
    ? { kind: 'reviewLink', index: Number(review[1]) - 1 }
    : matchRequest
      ? { kind: 'matchSchema', index: matchRequest[1] ? Number(matchRequest[1]) - 1 : undefined }
      : repeat
        ? { kind: 'studyCheck', names: [], schedule: repeat.schedule, issue: repeat.issue }
        : ((current?.options?.length ||
          (current?.interpret && /^run (it|plan \d+)[.!]?$/i.test(text.trim()))
            ? studyChoice(text)
            : undefined) ?? libraryIntent(text, !!current?.files.length))
  useEffect(() => {
    setReply(undefined)
    fail('')
  }, [context])
  const clear = () => setReply(undefined)
  function show(result: Result) {
    setLimit(6)
    fail('')
    setReply(result)
    edit('')
    focus()
  }
  function previous(files: Entry[], index?: number) {
    if (!current || (index == null && current.files.length !== 1))
      throw Error('Choose one of the matches by name or position, for example “the first file”.')
    const prior = current.files[index ?? 0]
    const entry =
      prior &&
      files.find(
        (f) =>
          f.id === prior.id &&
          f.mention === prior.mention &&
          f.versions[0].id === prior.versions[0].id,
      )
    if (!entry) throw Error('That result is unavailable or changed. Search your library again.')
    return entry
  }
  async function reviewLink(r: Result, index: number, submitted?: Inventory) {
    if (!r.interpret || saving || (!submitted && (disabled || draft.current.trim()))) return
    const valid = () =>
      active.current === r.context && (submitted ? draft.current === text : !draft.current.trim())
    setSaving(true)
    fail('')
    try {
      const link = r.links?.[index]
      if (!link) throw Error('Choose a listed set of files.')
      const inventory = submitted ?? (await api<Inventory>('files'))
      if (!valid()) return
      if (!currentStudy({ ...link, fields: [], proxy: true }, inventory.files))
        throw Error('A file changed or access ended. Ask the original question again.')
      if (link.key) {
        const block = storageBlock({ ...link, fields: [], proxy: true }, storageRunner)
        if (block) throw Error(block)
      }
      if (link.dictionaries.length > 2 || link.dictionaries.some((f) => !tableFile(f)))
        throw Error('Use up to two CSV or TSV dictionaries of at most 1 MiB each.')
      const tables = await Promise.all(
        link.dictionaries.map(async (f) => readDataset(await libraryFile(f.versions[0], f.name))),
      )
      const columns = linkedFields(link, tables)
      if (valid())
        show({
          ...r,
          links: undefined,
          files: [],
          preview: { link, columns },
          message:
            'Review the fields before sharing them. “Match headings with AI” sends the question and the fields below to ' +
            route?.model +
            '. File names stay here. Solvio excludes the join key and data rows.',
        })
    } catch (e) {
      if (valid()) {
        if (submitted) throw e
        fail((e as Error).message)
      }
    } finally {
      setSaving(false)
    }
  }
  async function interpret(r: Result, entry: Entry, submitted?: Inventory) {
    if (!route || !r.interpret || saving || disabled || (!submitted && draft.current.trim())) return
    const { objective, goal } = r.interpret
    const valid = () =>
      active.current === r.context && (submitted ? draft.current === text : !draft.current.trim())
    setSaving(true)
    fail('')
    try {
      const inventory = submitted ?? (await api<Inventory>('files'))
      if (!valid()) return
      const preview = r.preview
      if (
        !currentStudy(
          { ...(preview?.link ?? { files: [entry] }), fields: [], proxy: true },
          inventory.files,
        )
      )
        throw Error('This file changed or access ended. Ask the original question again.')
      const columns = preview?.columns ?? schemaFields(entry)
      if (columns.length < 2 || (!preview && !tableFile(entry)))
        throw Error('Choose a small CSV or TSV with at least two eligible measurements.')
      const { plan } = await api<{ plan: unknown }>('analysis/plan', 'POST', {
        ...route,
        target: 'schema',
        question: objective,
        columns,
      })
      if (!valid()) return
      const option = preview
        ? linkedStudy(plan, preview.link, columns, objective, goal, route.model)
        : checkSchema(plan, entry, objective, goal, route.model)
      if (option.key) {
        show({
          context: r.context,
          question: r.question,
          files: [],
          options: [option],
          message:
            'Verify these meanings, units and the shared identifier. Reply “Run it” to check the match and fit an exploratory association using the storage runner.',
        })
        return
      }
      const table = await readDataset(await libraryFile(entry.versions[0], entry.name))
      if (!valid()) return
      const assessment = assessStudy(table, option)
      show({
        context: r.context,
        question: r.question,
        files: [],
        options: [option],
        message:
          assessment.summary +
          '. Verify the proposed meanings, timing and units. Reply “Run it” if they fit your study.',
      })
    } catch (e) {
      if (valid()) fail((e as Error).message + ' No analysis was saved.')
    } finally {
      setSaving(false)
    }
  }
  async function answer(
    command: LibraryIntent,
    inventory: Inventory,
    files: Entry[],
    valid: () => boolean,
  ) {
    if (saving) throw Error('Wait for the library request to finish.')
    const result = { question: text.trim(), context }
    if (command.kind === 'studyCheck') {
      if (command.issue) throw Error(command.issue)
      const previous = command.names.length ? undefined : current?.studyCheck
      if (command.schedule && (command.protocol || previous?.protocol))
        throw Error('A chat schedule cannot replace protocol rules. Name the two files again for a separate check.')
      const sources = previous?.sources ?? command.names.map((n) => checkedPin(files, n))
      const protocol = command.protocol ? checkedPin(files, command.protocol) : undefined
      const studyCheck = await api<StudyCheck>('files/validate-study', 'POST', {
        sources,
        protocol,
        schedule: command.schedule,
      })
      if (valid()) show({ ...result, files: [], message: '', studyCheck })
      return
    }
    if (command.kind === 'reviewLink') {
      if (!current) throw Error('Ask the original question again.')
      await reviewLink(current, command.index, inventory)
      return
    }
    if (command.kind === 'matchSchema') {
      if (!current?.interpret) throw Error('Ask the study question again.')
      if (current.preview && command.index !== undefined)
        throw Error('Reply “Match headings with AI” to use the reviewed set.')
      const entry = current.preview?.link.files[0] ?? previous(files, command.index)
      await interpret(current, entry, inventory)
      return
    }
    if (
      command.kind === 'clinicalStudy' ||
      command.kind === 'study' ||
      command.kind === 'chooseStudy'
    ) {
      const selected = command.kind === 'chooseStudy'
      const discovery =
        command.kind === 'study' && command.goal.terms.length && !command.source && !command.sources
          ? discoverStudy(
              command.goal,
              files.filter((f) => !isBook(f)),
            )
          : undefined
      const goal =
        command.kind === 'clinicalStudy'
          ? command.goal
          : command.kind === 'study' && discovery
            ? command.clinical
            : undefined
      let clinical
      if (goal) {
        const scoped = files.filter((f) => f.project === (project ?? null))
        const books =
          command.kind === 'clinicalStudy' || !discovery?.choices.length
            ? clinicalBooks(scoped, project)
            : []
        if (books.length > 4 || books.some((b) => !tableFile(b)))
          throw Error(
            'For automatic linking use up to four CSV or TSV dictionaries of at most 1 MiB each in this folder.',
          )
        const loaded = await Promise.all(
          books.map(async (file) => ({
            file,
            table: await readDataset(await libraryFile(file.versions[0], file.name)),
          })),
        )
        if (!valid()) return
        clinical = mappedClinical(goal, scoped, loaded)
      }
      if (command.kind === 'clinicalStudy' && clinical && !clinical.choices.length) {
        show({ ...result, files: [], message: clinical.gap })
        return
      }
      const options = selected
        ? (current?.options ?? [])
        : studyAlternatives(clinical?.choices ?? [], discovery?.choices ?? [])
      if (!options.length) {
        if (command.kind !== 'study')
          throw Error(
            'No checked mapping is available. Match the headings or refine your question first.',
          )
        if (command.sources) {
          const refs = command.sources.map((ref) => files.find((f) => f.mention === ref))
          if (refs.some((f) => !f) || new Set(refs).size !== refs.length)
            throw Error('Choose different current files in this workspace.')
          const link = studyLinks(refs as Entry[]).find(
            (l) => l.files.length + l.dictionaries.length === refs.length,
          )
          if (!link)
            throw Error(
              'Use one small table with its dictionary or two tables sharing a single participant ID in one folder.',
            )
          const objective = command.objective!
          if (
            !route ||
            /@|\b(?:offline|no (?:model|ai|cloud)|no external)\b|\.(?:csv|tsv|xlsx|parquet)\b/i.test(
              objective,
            )
          )
            throw Error(
              'Check model availability and use a question without filenames or private information.',
            )
          await reviewLink(
            {
              ...result,
              files: [],
              message: '',
              links: [link],
              interpret: { goal: command.goal, objective },
            },
            0,
            inventory,
          )
          return
        }
        const named = command.source ? files.find((f) => f.mention === command.source) : undefined
        if (command.source && !named)
          throw Error('Use a current @folder/filename in this workspace.')
        const ranked = discovery?.nearest ?? []
        const candidates = named
          ? [named]
          : [
              ...ranked,
              ...files.filter(
                (f) => !isBook(f) && !ranked.includes(f) && tableFile(f) && f.columns?.length,
              ),
            ]
        const objective = command.objective ?? result.question
        const links = studyLinks(
          named
            ? [named, ...files.filter(isBook)]
            : [...ranked, ...files.filter((f) => !ranked.includes(f))],
        )
        const canMatch =
          route &&
          objective.length <= 500 &&
          !/@|\b(?:offline|no (?:model|ai|cloud)|don['’]t|do not|no external)\b|\.(?:tsv|csv|xlsx|parquet)\b/i.test(
            objective,
          ) &&
          (links.length > 0 || candidates.some((f) => tableFile(f) && schemaFields(f).length >= 2))
        show({
          ...result,
          files: candidates,
          links: canMatch && links.length ? links : undefined,
          interpret: canMatch ? { goal: command.goal, objective } : undefined,
          message:
            (discovery?.gap ??
              'I need to identify the predictor, outcome and any requested adjustments.') +
            (canMatch && links.length
              ? ' I found possible links from column and file names. Review a set here or type “Review set 1”. This reads only the selected dictionaries locally.'
              : canMatch
                ? ' Choose one file to interpret. Only the question and listed headings with column IDs go to ' +
                  route.model +
                  '. No rows or filenames. You can also reply “Match headings with AI”' +
                  (candidates.length > 1 ? ' followed by “for file 1”.' : '.')
                : ' Check the field names or add a CSV or TSV with indexed headings.'),
        })
        return
      }
      const option =
        command.kind === 'chooseStudy' ? chooseStudy(options, command.choice) : options[0]
      const [entry] = option.files
      const question = selected ? current!.question : result.question
      const pins = option.files.map((f) => versionEntry(f, f.versions[0]).mention).join(' and ')
      const local = option.files.length === 1 && tableFile(entry)
      if (selected && !currentStudy(option, files))
        throw Error('This study plan changed or access ended. Ask the original question again.')
      const unique =
        options.length === 1 &&
        (option.clinical
          ? (entry.project ?? null) === (project ?? null)
          : !entry.project || entry.project === project)
      if (
        !selected &&
        (!unique ||
          (!local && !option.clinical) ||
          option.proxy ||
          option.clinical?.bindings?.length ||
          clinical?.limited)
      ) {
        show({
          ...result,
          files: [],
          options,
          message: option.clinical
            ? clinical?.limited
              ? clinical.gap
              : unique && option.clinical.bindings?.length
                ? 'Check that the mapped IDs refer to the same people, the clocks start together and the units match. Reply “Run it” to analyze these versions.'
                : 'Which files belong to this study? Choose the matching analysis to check the records.'
            : options.some((o) => o.proxy)
              ? 'Which measure should I use? These headings suggest possible matches. Choose a plan to check the rows and test the association.'
              : 'Choose the files to check and analyze. These matches use headings only.',
        })
        return
      }
      if (!local) {
        const issue = storageBlock(option, storageRunner)
        if (issue) throw Error(issue)
        if (option.clinical) return clinicalPlan(option, question)
        const [x, y, ...adjust] = option.fields
        const request =
          'Determine whether ' +
          x +
          ' predicts ' +
          y +
          (adjust.length ? ', adjusting for ' + adjust.join(' and ') : '') +
          ' using ' +
          pins
        return option.mapping && option.key
          ? {
              request,
              reviewed: { key: option.key, fields: option.fields, labels: option.mapping.labels! },
              question: question + '\n' + mappingRecord(option) + request,
            }
          : request
      }
      try {
        const table = await readDataset(await libraryFile(entry.versions[0], entry.name))
        if (!valid()) return
        if (command.kind === 'study' && command.goal.assess) {
          const assessment = assessStudy(table, option)
          show({
            ...result,
            files: [],
            options,
            message:
              assessment.summary +
              '. Check units, independent observations and timing. This assesses feasibility, not statistical power.',
          })
          return
        }
        const snapshot = await fitStudy(table, option)
        return {
          snapshot,
          entry,
          question:
            question +
            '\n' +
            mappingRecord(option) +
            studyLabel(option) +
            ' · ' +
            pins +
            ' · Exploratory association, without predictive validation.',
        }
      } catch (error) {
        if (!valid()) return
        show({
          ...result,
          files: [entry],
          message: (error as Error).message + ' No analysis was saved.',
        })
        return
      }
    }
    if (command.kind === 'upload') {
      if (!inventory.write) throw Error('This workspace is read only.')
      edit('')
      clear()
      upload()
      return
    }
    if (command.kind === 'analysis') {
      const f = previous(files, command.index)
      return command.goal + versionEntry(f, f.versions[0]).mention
    }
    if (command.kind === 'plot') {
      const found = files.filter((f) => exactColumns(f, command.columns))
      const only = found.length === 1 ? found[0] : undefined
      // Never silently switch a chat into a different project or guess a file.
      if (
        only &&
        (!only.project || only.project === project) &&
        /\.(csv|tsv)$/i.test(only.name) &&
        only.versions[0].size <= 1024 ** 2
      )
        return command.goal + versionEntry(only, only.versions[0]).mention
      show({
        ...result,
        files: found,
        draft: command.goal,
        message: found.length
          ? 'Choose the file for this plot. Check its project and version.'
          : 'No indexed table has both columns. Check the headings or choose a file with @.',
      })
      return
    }
    if (command.kind === 'search') {
      const prior = new Set(current?.files.map((f) => f.id))
      const pool = command.refine ? files.filter((f) => prior.has(f.id)) : files
      const found = pool.filter((f) => matchesMetadata(f, command.query, true))
      if (command.recent)
        found.sort((a, b) => Date.parse(b.versions[0].created) - Date.parse(a.versions[0].created))
      const missing = pool.filter((f) => !f.columns?.length).length
      show({
        ...result,
        files: found,
        message: !files.length
          ? 'No saved files in this chat’s workspace.'
          : (found.length
              ? found.length + ' matching ' + (found.length === 1 ? 'file' : 'files')
              : 'No matches') +
            ' · ' +
            pool.length +
            ' searched' +
            (missing ? ' · ' + missing + ' without indexed columns' : ''),
      })
      return
    }
    const target = command.target
    const matches = files.filter((f) => f.name === target)
    if (matches.length > 1)
      throw Error('Several files have that name. Use the full @folder/filename reference.')
    const index = ['first', 'second', 'third'].findIndex((word) =>
      target.toLowerCase().includes('the ' + word + ' '),
    )
    const file = target.startsWith('@')
      ? reference(files, target)
      : (matches[0] ??
        (!target.includes('.') ? previous(files, index < 0 ? undefined : index) : undefined))
    if (!file)
      throw Error('That file or version is unavailable in this chat. Check the name and workspace.')
    const version = file.versions[0]
    if (command.kind === 'audit') {
      if (!version.prepared) throw Error('Choose a version saved with a preparation audit.')
      const audit = await api<PreparationAudit>('files/versions/' + version.id + '/audit')
      if (valid()) show({ ...result, files: [file], audit, message: '' })
      return
    }
    if (command.kind === 'prepare') {
      if (!inventory.write) throw Error('Preparing copies requires write access to this library.')
      const referenceName = command.recipe ?? command.dictionary
      let other = referenceName ? reference(files, referenceName) : undefined
      if (command.reuse) {
        const prior = current?.files.length === 1 ? current.files[0] : undefined
        other = prior && reference(files, prior.mention)
        if (!other || other.versions[0].id !== prior?.versions[0].id)
          throw Error('Choose a specific prepared file version to reuse its recipe.')
      }
      if ((referenceName || command.reuse) && (!other || other.project !== file.project))
        throw Error('Choose the input and its dictionary or recipe in the same folder.')
      if ((command.recipe || command.reuse) && !other?.versions[0].prepared)
        throw Error('Use a prepared version to supply a recipe.')
      show({
        ...result,
        files: [],
        message: '',
        prepare: file,
        guide: other
          ? { kind: command.dictionary ? 'dictionary' : 'recipe', file: other }
          : undefined,
      })
      return
    }
    if (command.kind === 'download') {
      const data = await libraryFile(version, file.name)
      if (!valid()) return
      download(file.name, data)
      show({
        ...result,
        files: [],
        message: 'Download started · ' + file.name + ' · v' + version.number,
      })
      return
    }
    if (file.mention.includes('#'))
      throw Error(
        'Use the unversioned file name for library management. Only downloads accept a specific version.',
      )
    if (command.kind === 'versions' || command.kind === 'details') {
      show({
        ...result,
        files: [file],
        versions: command.kind === 'versions',
        message: command.kind === 'versions' ? 'Saved versions' : 'Current file details',
      })
      return
    }
    if (command.kind === 'delete' ? !(file.remove ?? inventory.delete) : !inventory.write)
      throw Error('You do not have permission to change this file.')
    show({
      ...result,
      files: [file],
      action: { kind: command.kind, value: command.value },
      message:
        command.kind === 'delete'
          ? 'Delete ' + file.name + '? You can restore it for ' + (inventory.keepDeleted ?? 30) +
            ' days on the Files page. Until then, saved answers can’t be run again.'
          : command.kind === 'describe'
            ? 'Save this description for everyone with access? “' + command.value + '”'
            : 'Rename this file to “' + command.value + '”?',
    })
  }

  async function commit(r: Result) {
    const f = r.files[0],
      action = r.action
    if (!action || saving) return
    setSaving(true)
    fail('')
    try {
      const next = await api<Inventory>(
        'files/' + f.id,
        action.kind === 'delete' ? 'DELETE' : 'PATCH',
        {
          previous: f.versions[0].id,
          expectedName: f.name,
          ...(action.kind === 'describe'
            ? {
                description: action.value,
                previousDescription: f.description ?? '',
              }
            : action.kind === 'rename'
              ? { name: action.value }
              : {}),
        },
      )
      if (r.context !== active.current) return
      update(next)
      setReply({
        ...r,
        action: undefined,
        files: next.files.filter((a) => a.id === f.id),
        message:
          action.kind === 'delete'
            ? 'Deleted ' + f.name + '. You can restore it on the Files page.'
            : action.kind === 'rename'
              ? 'Renamed ' + f.name + '.'
              : 'Description saved.',
      })
    } catch (e) {
      if (r.context === active.current) fail((e as Error).message)
    } finally {
      setSaving(false)
    }
  }
  function insert(path: string) {
    edit((text.trimEnd() + ' ' + path + ' ').trimStart())
    focus()
  }
  const panel = current && (
    <section className="research-files library-reply" aria-label="Library results">
      <header>
        <strong>{current.question}</strong>
        <button type="button" className="link" disabled={saving} onClick={clear}>
          {current.action ? 'Cancel' : 'Dismiss'}
        </button>
      </header>
      <div role="status">{current.message}</div>
      {current.studyCheck && <StudyCheckReport report={current.studyCheck} conversational />}
      {current.audit && <AuditTrail key={current.audit.output.id} audit={current.audit} />}
      {current.prepare && (
        <PrepareData
          key={current.prepare.versions[0].id + (current.guide?.file.versions[0].id ?? '')}
          guide={current.guide}
          inputs={[current.prepare]}
          cancel={clear}
          onCopy={(inventory, copy) => {
            update(inventory)
            setReply({
              ...current,
              prepare: undefined,
              guide: undefined,
              files: [copy],
              message:
                'Saved a separate copy. Your original is unchanged. Review the audit or reuse this recipe on another table.',
            })
          }}
        />
      )}
      {current.links?.slice(0, limit).map((link, i) => (
        <article key={i}>
          <strong>
            {i + 1}. {link.files.map(pinned).join(' + ')}
          </strong>
          {link.key && <small>Possible match on {link.key} · Requires a storage runner</small>}
          {link.dictionaries.length > 0 && (
            <small>Dictionary · {link.dictionaries.map(pinned).join(', ')}</small>
          )}
          <div>
            <button
              type="button"
              className="subtle"
              disabled={disabled || saving || !!text.trim()}
              onClick={() => void reviewLink(current, i)}
            >
              Review set {i + 1}
            </button>
          </div>
        </article>
      ))}
      {current.links && current.links.length > limit && (
        <button type="button" className="link" onClick={() => setLimit(limit + 6)}>
          More sets
        </button>
      )}
      {current.preview && (
        <article>
          {current.interpret?.objective !== current.question && (
            <strong>Question for the model · {current.interpret?.objective}</strong>
          )}
          {current.preview.link.files.map((f, i) => (
            <section key={f.id}>
              <strong>
                {i ? 'B' : 'A'} · {pinned(f)}
              </strong>
              {current
                .preview!.columns.filter((c) => c.table === (i ? 'B' : 'A'))
                .map((c) => (
                  <div key={c.id}>
                    {c.id} · {fieldText(c)}
                  </div>
                ))}
            </section>
          ))}
          {current.preview.link.dictionaries.map((f) => (
            <small key={f.id}>{pinned(f)}</small>
          ))}
          <div>
            <button
              type="button"
              className="subtle"
              disabled={disabled || saving || !!text.trim()}
              onClick={() => void interpret(current, current.preview!.link.files[0])}
            >
              Match headings with AI
            </button>
          </div>
        </article>
      )}
      {current.options?.slice(0, limit).map((option, i) => {
        const storage = option.files.length > 1 || !tableFile(option.files[0])
        const issue = storage && storageBlock(option, storageRunner)
        return (
          <article key={i}>
            <strong>
              {i + 1}. {studyLabel(option)}
            </strong>
            <small>
              {option.files
                .map((f, i) => (option.mapping?.details ? (i ? 'B · ' : 'A · ') : '') + pinned(f))
                .join(' + ')}
            </small>
            {option.mapping || option.dictionaries?.length ? (
              <div>
                {option.mapping && <small>Proposed by {option.mapping.model}</small>}
                {option.dictionaries?.map((b) => (
                  <small key={b.id}>Dictionary · {pinned(b)}</small>
                ))}
              </div>
            ) : null}
            {option.mapping?.phrases.map((phrase, j) => (
              <span key={j}>
                {j === 0 ? 'Predictor' : j === 1 ? 'Outcome' : 'Adjustment'} · {phrase} →{' '}
                <strong>{option.mapping?.details?.[j] ?? option.fields[j]}</strong>
              </span>
            ))}
            {option.clinical?.bindings?.map((b, j) => (
              <small key={j}>{bindingText(b)}</small>
            ))}
            {option.clinical?.days && (
              <small>
                Latest measurement on or before each visit within {option.clinical.days} days
              </small>
            )}
            {option.clinical ? (
              <small>
                Match on {option.key} and {option.clinical.visit} ·{' '}
                {option.clinical.unit === 'visit'
                  ? 'Repeated measurements'
                  : option.clinical.unit === 'updated'
                    ? 'Time-updated exposure'
                    : 'Participant outcome'}
                {option.clinical.duration ? ' · Follow-up in ' + option.clinical.duration : ''}
              </small>
            ) : (
              option.key && (
                <small>
                  Confirm both tables describe the same participants. The runner must check overlap
                  and repeated IDs for {option.key} before fitting.
                </small>
              )
            )}
            {issue ? (
              <small>{issue}</small>
            ) : (
              <div>
                <button
                  type="button"
                  className="link"
                  disabled={disabled || !!text.trim()}
                  onClick={() => insert('Run plan ' + (i + 1))}
                >
                  {option.clinical
                    ? 'Check and run plan ' + (i + 1)
                    : storage
                      ? 'Prepare storage analysis'
                      : 'Use plan ' + (i + 1)}
                </button>
              </div>
            )}
          </article>
        )
      })}
      {current.options && current.options.length > limit && (
        <button type="button" className="link" onClick={() => setLimit(limit + 6)}>
          More plans
        </button>
      )}
      {current.files.slice(0, limit).map((f, i) => {
        const v = f.versions[0]
        const pin = f.mention.includes('#') ? f.mention : versionEntry(f, v).mention
        return (
          <article key={f.id}>
            <div>
              <strong>
                {current.interpret && current.files.length > 1 ? i + 1 + '. ' : ''}
                {f.mention}
              </strong>
              <small>
                v{v.number} · {new Date(v.created).toLocaleDateString()} · {v.size.toLocaleString()}{' '}
                bytes
              </small>
            </div>
            {f.description && <div>{f.description}</div>}
            {!!f.columns?.length && (
              <div>
                <small>{f.columns.slice(0, 10).join(' · ')}</small>
                {f.columns.length > 10 && (
                  <details>
                    <summary>All {f.columns.length} fields</summary>
                    <small>{f.columns.join(' · ')}</small>
                  </details>
                )}
              </div>
            )}
            {current.interpret && tableFile(f) && schemaFields(f).length >= 2 && (
              <>
                <details>
                  <summary>Review what goes to {route?.model}</summary>
                  <p>{current.interpret.objective}</p>
                  <small>
                    {schemaFields(f)
                      .map((c) => c.id + ' · ' + c.label)
                      .join(' / ')}
                  </small>
                </details>
                <div>
                  <button
                    type="button"
                    className="subtle"
                    disabled={disabled || saving || !!text.trim()}
                    onClick={() => void interpret(current, f)}
                  >
                    Match headings with AI
                  </button>
                </div>
              </>
            )}
            {!current.action && (
              <div>
                <button
                  className="link"
                  type="button"
                  disabled={disabled}
                  onClick={() => insert(!text.trim() && current.draft ? current.draft + pin : pin)}
                >
                  {!text.trim() && current.draft ? 'Use for plot' : 'Use in chat'}
                </button>
                {!text.trim() && (
                  <button
                    className="link"
                    type="button"
                    disabled={disabled}
                    onClick={() => insert('Inspect ' + pin)}
                  >
                    Inspect
                  </button>
                )}
                {v.prepared && !text.trim() && (
                  <>
                    {!current.audit && (
                      <button
                        type="button"
                        className="link"
                        disabled={disabled || saving}
                        onClick={async () => {
                          setSaving(true)
                          fail('')
                          try {
                            const audit = await api<PreparationAudit>(
                              'files/versions/' + v.id + '/audit',
                            )
                            setReply((r) => (r === current ? { ...r, files: [f], audit } : r))
                          } catch (e) {
                            if (active.current === context) fail((e as Error).message)
                          } finally {
                            setSaving(false)
                          }
                        }}
                      >
                        View preparation audit
                      </button>
                    )}
                    <button
                      type="button"
                      className="link"
                      disabled={disabled}
                      onClick={() => {
                        edit('Apply recipe from ' + pin + ' to @')
                        focus()
                      }}
                    >
                      Reuse recipe
                    </button>
                  </>
                )}
                {current.versions &&
                  f.versions.map((old) => (
                    <button
                      key={old.id}
                      className="link"
                      type="button"
                      disabled={disabled}
                      onClick={() => insert(versionEntry(f, old).mention)}
                    >
                      Use v{old.number}
                    </button>
                  ))}
              </div>
            )}
          </article>
        )
      })}
      {current.files.length > limit && (
        <button type="button" className="link" onClick={() => setLimit(limit + 6)}>
          Show more files
        </button>
      )}
      {current.action && (
        <button
          type="button"
          className="subtle"
          disabled={disabled || saving}
          onClick={() => void commit(current)}
        >
          {current.action.kind === 'delete'
            ? 'Delete file'
            : current.action.kind === 'rename'
              ? 'Confirm rename'
              : 'Save description'}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      {current.interpret && saving && (
        <small role="status">Checking the proposed mapping and file…</small>
      )}
      {!current.interpret && !current.options?.some((o) => o.mapping) && (
        <small>Library results stay out of model context.</small>
      )}
    </section>
  )
  return { intent, panel, answer, clear }
}
