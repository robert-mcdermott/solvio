import {
  scheduledRequest,
  scheduleText,
  type ScheduleBinding,
  type VisitSchedule,
} from './visitSchedule.ts'
import type { Attachment } from './api'
import type { Entry, Inventory } from './libraryInput'
import type { Source } from './storageSummary'
import { pinOf, preparationInputs } from './dataPreparation.ts'
import { reference } from './fileReferences.ts'

export type StudyCheck = {
  sources: Source[]
  protocol: Source | null
  schedule?: VisitSchedule
  binding?: ScheduleBinding
  digest: string
  passed: boolean
  shared: number
  tables: {
    name: string
    rows: number
    participants: number
    key: string
    visit: string | null
    roster: boolean
    expected: number
    coverage?: {
      eligible_from?: string
      eligible_through?: string
      window?: string
      calendar: boolean
      unknown: number
    }
    schedule: {
      outside?: number
      shifted?: number
      ambiguous?: number
      time: string
      expected: number
      missing: number
      reference: string
      records: number[]
    }[]
    issues: { message: string; count: number; records: number[] }[]
  }[]
  comparisons: {
    table: string
    rule: string
    declared: boolean
    tested: number
    unavailable: number
    failures: number
  }[]
}

type StudyCheckCommand = {
  kind: 'studyCheck'
  names: string[]
  protocol?: string
  schedule?: VisitSchedule
  issue?: string
}

export function studyCheckRequest(q: string): StudyCheckCommand | undefined {
  const { task, schedule, issue } = scheduledRequest(q)
  const request = task.replace(
    /^(?:were (?:any |there any )?(?:scheduled )?visits (?:missed|missing)|(?:which|what|how many) (?:scheduled )?visits (?:were missed|are missing|were missing)|did (?:we|anyone|any participants) miss (?:any )?(?:scheduled )?visits) (?:in|across|for) (?=@)/i,
    'Check missing visits in ',
  )
  const start = request.match(
    /^(?:validate|check|audit|review) (?:(?:my |this |the )?(?:study(?: data| files)?|linked (?:data|files)|study-level (?:data|quality)|visit (?:schedules?|windows?|coverage)|(?:missing|missed) visits|for (?:conflicts|missing visits|temporal inconsistencies))(?: (?:across|in|for))? )?(@.+)$/i,
  )
  if (!start) return
  const [list, protocol, ...extra] = start[1].split(
    /\s+(?:using|against|with)(?: the)?(?: study)?(?: protocol| schedule)?\s+/i,
  )
  const names = list.split(/(?:,\s*(?:and )?|\s+(?:and )?)/i)
  if (
    extra.length ||
    names.length < 2 ||
    ![...names, ...(protocol ? [protocol] : [])].every((n) => /^@[^@\s/]+\/[^@\s/]+$/.test(n))
  )
    return
  return {
    kind: 'studyCheck' as const,
    names,
    protocol,
    ...(schedule ? { schedule } : {}),
    ...(issue ? { issue } : {}),
  }
}

export function studyUpdateRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|would|can) you )?(?:please )?/i, '')
  const rule = q.match(
    /[, ]+alert(?: me)? (?:on|for|if|when) (?:an? )?(?:absolute )?(?:changes?|shift)(?: of| is)? (?:at least |>= )?(\d+(?:\.\d+)?|\.\d+)$/i,
  )
  const threshold = rule ? Number(rule[1]) : undefined
  if (threshold !== undefined && (!(threshold > 0) || threshold > 1e100)) return
  const inline = scheduledRequest(q.slice(0, rule?.index ?? q.length))
  const [task, protocol, ...extra] = inline.task.split(
    /\s+(?:using|with|against)(?: the)?(?: study)?(?: protocol)?\s+(?=@)/i,
  )
  if (extra.length || (protocol && !/^@[^@\s/]+\/[^@\s/]+$/.test(protocol))) return
  const background =
    /^(?:(?:watch|monitor|(?:automatically )?analy[sz]e|check and analy[sz]e) (?:for )?(?:new |complete |future )?(?:study )?releases?(?: in the background)?|(?:re-?run|repeat|update) (?:this |the )?(?:analysis|model|investigation) (?:in the background|(?:on|for|with|after) (?:each |every |new |complete )*(?:study )?release(?:s)?(?: in the background)?)|(?:start|enable) (?:a )?background (?:study|investigation|monitoring))$/i.test(
      task,
    )
  const { schedule, issue } = inline
  const warning =
    issue || (schedule && protocol ? 'Use either a chat schedule or a study protocol.' : undefined)
  if (background && warning) return { kind: 'error' as const, label: warning }
  if (background)
    return {
      kind: 'studyUpdate' as const,
      automatic: true,
      background: true,
      schedule,
      protocol,
      threshold,
      label: 'Monitor complete study releases even when this chat is closed',
    }
  if (rule) return
  const automatic =
    /^(?:automatically (?:analy[sz]e|check and analy[sz]e|re-?run (?:the |this )?analysis (?:on|for)) (?:new|updated) (?:data|versions|uploads)|(?:re-?run|update|repeat) (?:this|the) (?:analysis|model) (?:automatically )?when (?:i upload new (?:data|versions)|(?:the )?(?:files|data) change)|watch (?:these |the )?(?:study )?files (?:and |to )(?:rerun|update) (?:the )?analysis)$/i.test(
      task,
    )
  if (
    !automatic &&
    !/^(?:(?:check|validate) (?:the )?(?:latest|new|updated) (?:data|versions|files) and )?(?:re-?run|repeat|refresh|update)(?: (?:this|the|my))? (?:analysis|model|investigation|results)(?: (?:with|using|on|for) (?:the )?(?:latest|new|updated) (?:files|versions|data))?(?: and compare (?:the )?(?:results|estimates))?$/i.test(
      task,
    ) &&
    !/^(?:analy[sz]e|check and analy[sz]e) (?:the )?(?:new|latest|updated) (?:data|versions|files)$/i.test(
      task,
    )
  )
    return
  if (!automatic && !/\b(latest|new|updated)\b/i.test(task)) return
  if (warning) return { kind: 'error' as const, label: warning }
  return {
    kind: 'studyUpdate' as const,
    automatic,
    schedule,
    protocol,
    label: automatic
      ? 'Watch these study inputs while this chat is open'
      : 'Check the latest linked data and repeat this analysis',
  }
}

export function checkedPin(files: Entry[], name: string) {
  const found = reference(files, name)
  if (!found) throw Error('Check the file names, versions and workspace.')
  return pinOf(found)
}

export function studyInputs(data: Inventory, source: Attachment, project?: string) {
  const original = preparationInputs(data, source, project)
  if (
    original.length < 2 ||
    original.some((f) => !/\.(csv|tsv)$/i.test(f.name)) ||
    source.storedPlan?.unit === 'updated'
  )
    throw Error(
      'Choose a saved investigation linking two to four CSV or TSV files. Time-updated Cox models cannot be refreshed here.',
    )
  const latest = original.map((f) => data.files.find((entry) => entry.id === f.id)!)
  return {
    original,
    latest,
    changed: latest.some((f, i) => f.versions[0].sha256 !== original[i].versions[0].sha256),
    content: latest.map((f) => f.versions[0].sha256).join(','),
    key: latest.map((f) => f.versions[0].id).join(','),
  }
}

export function studySummary(report: StudyCheck, original: Entry[]) {
  const prior = original.map((f) => f.name + ' v' + f.versions[0].number).join(', ')
  return (
    'Refit against ' +
    prior +
    '. Study checks passed across ' +
    report.shared +
    ' shared IDs. ' +
    (report.protocol
      ? 'Study protocol ' +
        report.protocol.name +
        ' v' +
        report.protocol.number +
        ' SHA-256 ' +
        report.protocol.sha256 +
        '. '
      : '') +
    (report.schedule ? scheduleText(report.schedule) + '. ' : '') +
    (report.tables.some((t) => t.expected)
      ? 'Declared visit schedules checked. '
      : 'No scheduled visits specified. ') +
    'Validation SHA-256 ' +
    report.digest +
    '.'
  )
}
