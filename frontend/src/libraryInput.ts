import { cohortGoal } from './cohortPlanning'
import { asksPlanner, planningGoal } from './computationalPlan'
import { previewFollowup, previewGoal, templateRequest, templateLimit, templateName } from './workflowTemplate'
import { comparisonGoal, librarySteps, projectWorkflow } from './libraryWorkflow'
import { reference, unscoped, versionEntry } from './fileReferences'
import { lockIntent } from './mappingTest'
import { reviewRequest } from './dictionaryReview'
import { validationFollowup, correctionFollowup } from './factorValidation'
import { factorRequest } from './factorStudy'
import { checkCohortOrder, survivalValidationGoal } from './survivalValidation'
import { linkedObjective, objectiveRequest } from './researchObjective'
import { siteRequest, wantsInvestigation } from './investigationQuestion'
import { clinicalStream, projectRegression, streamingRoles } from './projectRegression'
import { pipelineRequest } from './storedPipeline'
import { formatOf, modelPlan } from './storedQuestions'
import { generatedGoal, requestsR } from './generatedAnalysis'
import { summaryField } from './fileScan'
import { download, labQuery, request } from './api'
import type { FilePin } from './chatReplay'
import {
  correctionFactors,
  chatCalculationGoal,
  externalFactors,
  needsValidationFile,
} from './chatCalculation'

export type Version = Omit<FilePin, 'format'> & {
  prepared?: boolean
  release?: string
  size: number
  sha256: string
  created: string
  // A result saved from a chat: the question that has it, and its name there.
  made?: { turn: string; file: string }
  // The GEO number of the public study that this table came from.
  study?: string
}
export type Entry = {
  id: string
  project: string | null
  name: string
  mention: string
  columns?: string[] | null
  description?: string
  // What Solvio read in a PDF.
  paper?: import('./paperFiles').ReadPdf
  // A path such as "Baseline/Surveys". Empty at the top of the space.
  folder?: string
  // Whether this person can delete the file.
  remove?: boolean
  // Who added the current version.
  by?: string | null
  versions: Version[]
}
export type Inventory = {
  files: Entry[]
  // The limits for the person's own or the lab's files, and for each project.
  quota: number
  projectQuota?: number
  // Bytes in each space, with deleted files and unfinished uploads.
  used?: { project: string | null; size: number }[]
  uploads?: import('./backgroundUploads').Stored[]
  maxSize: number
  write: boolean
  delete: boolean
  folders?: { project: string | null; path: string }[]
  // Days in which a deleted file can be restored.
  keepDeleted?: number
}

export const hasMention = (text: string) => unscoped.test(text) || /(?:^|[\s(])@[^\s@]*\//.test(text)
export const tableFile = (file: Entry) =>
  /\.(csv|tsv)$/i.test(file.name) && file.versions[0].size <= 1024 ** 2

// While choosing inputs after a preview, keep unrelated shortcuts and files
// out of the way. Submission still resolves all versions and permissions anew.
export function workflowChoices(text: string, files: Entry[], project?: string) {
  const scope = project ?? null
  const table = (f: Entry) => f.project === scope && tableFile(f)
  const prior: string[] = []
  const goal = text.trim().replace(/(?:^|(?<=\s))@[^\s,]*/g, token => {
    prior.push(token)
    return 'this table'
  }).replace(/\s+/g, ' ')
  const followup = previewFollowup(goal)
  const spec = followup && templateRequest(followup)
  if (!spec || spec.tables !== prior.length) return
  const chosen = prior.map(path => reference(files, path))
  const last = prior.at(-1)!
  const first = chosen[0]
  if (prior.length === 1 && first && table(first) && !spec.python && text.trimEnd().endsWith(last))
    return { add: true as const }
  if (chosen.at(-1) || !text.trimEnd().endsWith(last)) return
  return {
    add: false as const,
    accept: (f: Entry) => table(f) && (!first || f.id !== first.id),
  }
}

// The most that the browser reads into memory.
export const MAX_READ = 256 * 1024 ** 2
const TOO_LARGE = 'This file is larger than 256 MiB, so it can\u2019t be used here. You can still download it.'

export async function libraryFile(
  pin: FilePin | Version,
  name = 'input.' + ('format' in pin ? pin.format : 'csv'),
  signal?: AbortSignal,
) {
  if ('size' in pin && pin.size > MAX_READ) throw Error(TOO_LARGE)
  try {
    const r = await request('files/versions/' + pin.id, 'GET', undefined, signal)
    if (Number(r.headers.get('Content-Length')) > MAX_READ) {
      void r.body?.cancel()
      throw Error(TOO_LARGE)
    }
    return new File([await r.blob()], name)
  } catch (e) {
    if (e instanceof Error && 'status' in e && (e.status === 404 || e.status === 403))
      throw Error('This file version was removed or access ended. No newer file was substituted.')
    throw e
  }
}

// Save a file to the person's computer. The browser writes a large one straight to the disk.
export async function saveFile(version: Version, name: string) {
  if (version.size <= 16 * 1024 ** 2) return download(name, await libraryFile(version, name))
  const link = document.createElement('a')
  link.href = '/api/files/versions/' + version.id + labQuery
  link.download = name
  link.click()
}

export function trajectoryFollowup(goal: string) {
  return /^(?:please )?(?:test|validate|check|evaluate|try) (?:the |this |that |our |your )?(?:proposed |locked |trajectory )?(?:correction|recalibration|corrected model) (?:in|on|using|against|with) this table[.?!]?$/i.test(goal.trim())
}
export function validationRequest(goal: string) {
  return /^(?:please )?(?:(?:test|check|validate|replicate) (?:the |our |these |those |my )?(?:locked |registered )?(?:hypotheses|predictions|findings)|do (?:these|the|those|our) (?:findings|predictions|results) (?:replicate|hold up|recur)) (?:in|on|using|against|with) this table[?!.]?$/i.test(goal.trim())
}

export const verifySurvival = (q: string) =>
  /\b(?:compufab|(?:remote|solvio|project|shared) (?:workers?|agents?|runner|nodes?)|verify (?:with|in) r|r and python|python and r|(?:with|in|using) r)\b/i.test(
    q,
  ) &&
  /\b(?:survival|kaplan[ –-]?meier)\b/i.test(q) &&
  !/\b(?:without|avoid|skip|don['’]t|do not|no|never|only locally|from storage|on the server|slurm|nextflow|docker|podman)\b/i.test(
    q,
  )

// Preserve supported personal R checks on the private container route.
export function executionRequest(goal: string, inputs: Entry[]) {
  if (inputs.length !== 1 || hasMention(goal)) return
  if (
    !inputs[0].project &&
    tableFile(inputs[0]) &&
    requestsR(goal) &&
    generatedGoal(goal, true)?.verifyR
  )
    return
  return projectWorkflow(goal)
}

// The files were found, but no built-in analysis accepts the request.
export class UnmatchedRequest extends Error {
  goal: string
  inputs: Entry[]
  constructor(message: string, goal: string, inputs: Entry[]) {
    super(message)
    this.goal = goal
    this.inputs = inputs
  }
}

type FileRequest = [
  text: string,
  inventory: Inventory,
  project?: string,
  fresh?: boolean,
  storageRunner?: boolean,
  preview?: import('./api').Attachment['inspection'],
]

export function resolveFiles(...request: FileRequest) {
  const found: { goal?: string; inputs?: Entry[] } = {}
  try {
    return routeFiles(found, ...request)
  } catch (e) {
    if (found.goal === undefined || !found.inputs?.length) throw e
    throw new UnmatchedRequest((e as Error).message, found.goal, found.inputs)
  }
}

function routeFiles(
  found: { goal?: string; inputs?: Entry[] },
  ...[text, inventory, project, fresh = false, storageRunner = false, preview]: FileRequest
) {
  if (
    /\b(?:do not|don['’]t|never|without|no) (?:send|share|sav(?:e|ing)|stor(?:e|ing)|upload|run)|\blocal(?:ly)? only\b/i.test(
      text,
    )
  )
    throw Error('Library results are saved in chat. No file was opened or result saved.')
  if (unscoped.test(text))
    throw Error('Choose the full @folder/filename reference from the suggestions or Files. No file was opened or question sent to a model.')
  const inputs: Entry[] = []
  const goal = text
    .replace(/(?:^|(?<=[\s(]))@[^\s@/]*\/[^\s,;?!)]*/g, (token) => {
      const key = token.replace(/[.:]+$/, '')
      const file = reference(inventory.files, key)
      if (!file && key.includes('#'))
        throw Error(
          'This file version is unavailable here. Choose a version in Files. No other version was used.',
        )
      if (!file)
        throw Error(
          'File not found here. Type @ to choose an available file, or check the workspace and spelling.',
        )
      if (file.project && file.project !== project && !fresh)
        throw Error('Open a chat in the file’s project to analyze it.')
      inputs.push(file)
      return 'this table'
    })
    .replace(/\(\s*\)/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  Object.assign(found, { goal, inputs })
  const followup = preview && previewFollowup(goal)
  if (preview && followup) {
    const prior = inventory.files.find(
      f => f.name === preview.name && templateName(f.name) && f.project === (project ?? null) &&
        f.versions.some((v) => v.id === preview.id),
    )
    const version = prior?.versions.find(
      v => v.id === preview.id && v.number === preview.number && v.sha256 === preview.sha256,
    )
    if (!prior || !version)
      throw Error('The previewed template version is unavailable. Check access or preview another version. No files were opened.')
    inputs.unshift(versionEntry(prior, version))
  }
  if (inputs.some((f) => templateName(f.name))) {
    const spec = templateRequest(followup ?? goal)
    const [template, ...tables] = inputs
    if (!tables.length && !followup && previewGoal(goal)) {
      if (template.versions[0].size > templateLimit || (!fresh && template.project !== (project ?? null)))
        throw Error('Preview a workflow template up to 16 KiB in its own workspace.')
      return { goal, inputs, inspect: true }
    }
    if (
      !spec ||
      !templateName(template.name) ||
      spec.tables !== tables.length ||
      template.versions[0].size > templateLimit ||
      !tables.every((t) => tableFile(t) && t.project === template.project) ||
      new Set(tables.map((t) => t.id)).size !== tables.length ||
      (!fresh && template.project !== (project ?? null))
    )
      throw Error(
        'Run a workflow template on one or two different CSV or TSV files up to 1 MiB each in the same folder. Mention the template first.',
      )
    return { goal, inputs }
  }
  if (inputs.length===1 && trajectoryFollowup(goal)) return {goal,inputs}
  if (inputs[0]?.project && inputs.every(f => /\.(csv|tsv)$/i.test(f.name)) && !hasMention(goal) && (clinicalStream(goal, inputs.map((v) => v.versions[0].size)) || streamingRoles(goal, inputs.map((v) => v.versions[0].size)))) {
    if (inputs.some((f) => f.versions[0].size > 256 * 1024 ** 2))
      throw Error('Streaming supports up to 256 MiB per file.')
    if (!inputs.every((f) => f.project === inputs[0].project) ||
        new Set(inputs.map((f) => f.id)).size !== inputs.length)
      throw Error('Use distinct CSV or TSV files in one shared project.')
    return { goal, inputs }
  }
  if (inputs.length === 1 && !hasMention(goal)) {
    const file = inputs[0]
    if (file.project && projectRegression(goal, file.versions[0].size)) {
      if (!/\.(csv|tsv)$/i.test(file.name) || file.versions[0].size > 64 * 1024 ** 2)
        throw Error('Use a project CSV or TSV up to 64 MiB for this investigation.')
      return { goal, inputs }
    }
    const model = pipelineRequest(file.name, file.versions[0].size, goal)
    if (model) {
      if (!storageRunner)
        throw Error('This analysis needs an R-enabled storage runner. No file was downloaded.')
      return { goal, inputs, inspect: true, model }
    }
  }
  if (verifySurvival(goal)) {
    if (
      inputs.length !== 1 ||
      hasMention(goal) ||
      !/\.(csv|tsv)$/i.test(inputs[0].name) ||
      inputs[0].versions[0].size > 16 * 1024 ** 2 ||
      !inputs[0].project
    )
      throw Error('Verify survival with one shared project CSV or TSV up to 16 MiB.')
    return { goal, inputs }
  }
  if (executionRequest(goal, inputs)) {
    if (!/\.(csv|tsv)$/i.test(inputs[0].name) || inputs[0].versions[0].size > 16 * 1024 ** 2)
      throw Error('Choose one CSV or TSV up to 16 MiB for a descriptive workflow.')
    return { goal, inputs }
  }
  if (inputs.length === 1 && tableFile(inputs[0]) && validationRequest(goal))
    return { goal, inputs }
  if (inputs.length === 1 && tableFile(inputs[0]) && !hasMention(goal) && asksPlanner(goal))
    return { goal, inputs }
  if (inputs.length === 2 && !hasMention(goal) && !comparisonGoal(goal) && cohortGoal(goal)) {
    // "Across two files" can describe complementary worksheets. The browser
    // comparison accepts only small tables with independent observations.
    if (
      inputs[0].id !== inputs[1].id &&
      inputs[0].project === inputs[1].project &&
      !inputs.every(tableFile) &&
      !/\b(?:cohorts?|independent|separately|replicat\w*|validation|external|each|populations?|institutions?|sites?)\b/i.test(goal) &&
      cohortGoal(goal) === 'auto'
    ) {
      const model = modelPlan(inputs.map((f) => f.name), goal)
      if (model) return { goal, inputs, inspect: true, model }
    }
    if (
      inputs[0].id === inputs[1].id ||
      inputs[0].project !== inputs[1].project ||
      !inputs.every(tableFile)
    )
      throw Error('Choose two different CSV or TSV files up to 1 MiB each in the same workspace.')
    return { goal, inputs }
  }
  const workflow = inputs.length === 1 && !hasMention(goal) ? librarySteps(goal) : undefined
  if (workflow && 'alternatives' in workflow && workflow.alternatives) {
    if (!tableFile(inputs[0])) throw Error('Choose a project CSV or TSV up to 1 MiB for this check.')
    return { goal, inputs }
  }
  if (requestsR(goal)) {
    if (
      inputs.length === 1 &&
      !hasMention(goal) &&
      tableFile(inputs[0]) &&
      !/\b(?:from storage|on the server|without downloading|no download)\b/i.test(goal) &&
      generatedGoal(goal, true)?.verifyR
    )
      return { goal, inputs }
    throw Error(
      'For an R check, ask for a group comparison, linear regression or quadratic fit on one CSV or TSV up to 1 MiB. No file was opened.',
    )
  }
  if (comparisonGoal(goal)) {
    if (inputs.length !== 2 || inputs[0].id === inputs[1].id ||
        inputs[0].project !== inputs[1].project || !inputs.every(tableFile) || hasMention(goal) ||
        (!fresh && inputs[0].project !== (project ?? null)))
      throw Error('Compare two distinct CSV or TSV files up to 1 MiB each in one workspace.')
    return { goal, inputs }
  }
  if (workflow) {
    if (!tableFile(inputs[0]))
      throw Error('For a multi-step browser workflow, use one CSV or TSV up to 1 MiB.')
    return { goal, inputs }
  }
  if (lockIntent(goal)) {
    if (
      inputs.length !== 1 ||
      inputs[0].project !== (project ?? null) ||
      !tableFile(inputs[0]) ||
      hasMention(goal)
    )
      throw Error('Name one untouched CSV or TSV up to 1 MiB in the same workspace.')
    return { goal, inputs }
  }
  if (reviewRequest(goal, inputs)) {
    if (!fresh && inputs[0]?.project !== (project ?? null))
      throw Error('Compare dictionaries in the same workspace as the files.')
    if (
      ![2, 4].includes(inputs.length) ||
      new Set(inputs.map((f) => f.id)).size !== inputs.length ||
      new Set(inputs.map((f) => f.project)).size !== 1 ||
      !inputs.every(tableFile) ||
      hasMention(goal)
    )
      throw Error(
        'Mention two dictionaries and optionally both cohort tables in matching order. Use distinct CSV or TSV files up to 1 MiB each in one workspace.',
      )
    if (
      /\b(?:from storage|on the server|without downloading|no download|podman|container|docker|python|slurm|nextflow|do not|don['’]t|never|only locally)\b/i.test(
        goal,
      )
    )
      throw Error(
        'A dictionary review reads files in this browser and saves proposals in chat. No files were opened.',
      )
    return { goal, inputs }
  }
  if (correctionFactors(goal)) {
    if (
      inputs.length !== 3 ||
      new Set(inputs.map((f) => f.id)).size !== 3 ||
      new Set(inputs.map((f) => f.project)).size !== 1 ||
      !inputs.every(tableFile) ||
      !chatCalculationGoal(goal) ||
      hasMention(goal)
    )
      throw Error(
        'Use three distinct CSV or TSV files up to 1 MiB each in the same workspace, training first, then calibration and untouched test.',
      )
    return { goal, inputs }
  }
  if (inputs.length === 1 && (validationFollowup(goal) || correctionFollowup(goal))) {
    if (!tableFile(inputs[0])) throw Error('Use a validation CSV or TSV up to 1 MiB.')
    return { goal, inputs }
  }
  if (externalFactors(goal)) {
    if (
      inputs.length !== 2 ||
      inputs[0].id === inputs[1].id ||
      inputs[0].project !== inputs[1].project ||
      !inputs.every(tableFile) ||
      !chatCalculationGoal(goal) ||
      hasMention(goal)
    )
      throw Error(
        'Use two distinct CSV or TSV files up to 1 MiB each in one workspace. Name the outcome, training file first and validation file second.',
      )
    checkCohortOrder(goal)
    return { goal, inputs }
  }
  if (
    inputs.length === 1 &&
    tableFile(inputs[0]) &&
    !hasMention(goal) &&
    factorRequest(goal) &&
    chatCalculationGoal(goal)
  )
    return { goal, inputs }
  if (survivalValidationGoal(goal)) {
    if (
      inputs.length !== 2 ||
      inputs[0].id === inputs[1].id ||
      inputs[0].project !== inputs[1].project ||
      hasMention(goal)
    )
      throw Error(
        'Use two different tables in the same workspace. Mention training first, validation second.',
      )
    if (
      !inputs.every(tableFile) ||
      !chatCalculationGoal(goal) ||
      /\b(?:from storage|on the server|no download)\b/i.test(goal)
    )
      throw Error(
        'Browser survival validation supports two CSV or TSV files up to 1 MiB each. Check the requested method and filters.',
      )
    checkCohortOrder(goal)
    return { goal, inputs }
  }
  if (
    storageRunner &&
    inputs.length === 1 &&
    !hasMention(goal) &&
    !siteRequest(goal.replace(/[.!?]+$/, ''))
  ) {
    const model = objectiveRequest(goal, formatOf(inputs[0].name))
    if (model) return { goal, inputs, inspect: true, model }
  }
  if (
    storageRunner &&
    inputs.length >= 2 &&
    inputs.length <= 4 &&
    !hasMention(goal) &&
    !needsValidationFile(goal) &&
    !siteRequest(goal.replace(/[.!?]+$/, ''))
  ) {
    const model = linkedObjective(
      goal,
      inputs.map((f) => formatOf(f.name)),
    )
    if (model) {
      if (
        new Set(inputs.map((f) => f.id)).size !== inputs.length ||
        inputs.some((f) => f.project !== inputs[0].project)
      )
        throw Error('Choose different files in the same workspace for a linked investigation.')
      return { goal, inputs, inspect: true, model }
    }
  }
  if (inputs.length > 2)
    throw Error(
      storageRunner
        ? 'For a longitudinal investigation, group two to four @files together and name an exposure and outcome. Use one shared participant ID and one visit column.'
        : 'Investigating multiple visit files requires the personal Podman file inspection runner.',
    )
  const storageRequired =
    /\b(?:from storage|on the server|without downloading|no download)\b/i.test(goal)
  if (
    inputs.length &&
    !hasMention(goal) &&
    (storageRequired ||
      inputs.length > 1 ||
      !tableFile(inputs[0]) ||
      (storageRunner && wantsInvestigation(goal)) ||
      !!siteRequest(goal.replace(/[.!?]+$/, '')))
  ) {
    const model = modelPlan(
      inputs.map((f) => f.name),
      goal,
    )
    if (
      model &&
      (model.method === 'investigation' ||
        storageRequired ||
        inputs.length > 1 ||
        !tableFile(inputs[0]))
    ) {
      if (
        new Set(inputs.map((f) => f.id)).size !== inputs.length ||
        new Set(inputs.map((f) => f.project).filter(Boolean)).size > 1
      )
        throw Error('Select different files from a single project.')
      return { goal, inputs, inspect: true, model }
    }
    if (inputs.length > 1 && inputs.every((f) => f.versions[0].study))
      throw Error(
        'The values of a public study need a generated program, and none can run here. Ask about the samples table alone.',
      )
    if (inputs.length > 1 && !needsValidationFile(goal))
      throw Error(
        'Reference two tables and ask to explore them together, compare groups, correlate columns or fit a regression. Solvio can check for a shared ID.',
      )
  }
  if (
    inputs.length > 1 &&
    /\b(?:from storage|on the server|without downloading|no download)\b/i.test(goal)
  )
    throw Error('Use a single file for a storage analysis. No files were downloaded.')
  if (inputs.length === 1 && !hasMention(goal)) {
    const entry = inputs[0]
    const fromStorage = /\b(?:from storage|on the server|without downloading|no download)\b/i.test(
      goal,
    )
    if (
      !fromStorage &&
      /\b(?:python|podman|docker|container)\b/i.test(goal) &&
      tableFile(entry) &&
      generatedGoal(goal, true)
    )
      return { goal, inputs }
    if (fromStorage || /\b(?:podman|runner)\b/i.test(goal)) {
      if (
        /\.(?:h5|hdf|hdf5|xlsx|parquet|(?:csv|tsv)(?:\.gz)?)$/i.test(entry.name) &&
        !/\b(?:docker|nextflow|slurm|python)\b/i.test(goal)
      )
        return { goal, inputs, inspect: true }
      if (fromStorage && !/\.h5ad$/i.test(entry.name))
        throw Error(
          'The storage runner supports Excel, HDF5, Parquet, CSV and TSV. No file was downloaded.',
        )
    }
    if (/\.h5ad$/i.test(entry.name) && !/\b(?:header|signature)\b/i.test(goal))
      return { goal, inputs, inspect: true }
    if (/\b(?:python|docker|podman|container|slurm|nextflow)\b/i.test(goal))
      throw Error(
        'This runner request is unsupported. For built-in Python, use a CSV or TSV up to 1 MiB with a supported regression or exploration request.',
      )
    if (
      tableFile(entry) &&
      summaryField(goal) &&
      /\b(histogram|distribution|mean|average|minimum|maximum|standard deviation|summary statistics)\b/i.test(
        goal,
      ) &&
      !/\b(by|versus|vs|grouped|adjusted|across|against)\b/i.test(goal)
    )
      return { goal, inputs, inspect: true }
  }
  if (
    inputs.length === 1 &&
    !hasMention(goal) &&
    (!tableFile(inputs[0]) ||
      /\b(?:inspect|inventory|dimensions|how many (?:rows|columns|records))\b/i.test(goal) ||
      goal === 'this table')
  )
    return { goal, inputs, inspect: true }
  if (inputs.length === 1 && tableFile(inputs[0]) && !hasMention(goal) && planningGoal(goal))
    return { goal, inputs }
  if (!inputs.length || hasMention(goal) || !inputs.every(tableFile) || !chatCalculationGoal(goal))
    throw Error(
      'Ask for a supported calculation and name the columns, such as “Plot CRP by arm”. No file was sent to a model.',
    )
  if (inputs.length !== (needsValidationFile(goal) ? 2 : 1))
    throw Error(
      needsValidationFile(goal)
        ? 'Mention the training table first and the independent validation table second.'
        : 'Use one file per calculation. A second table is supported for external trajectory validation.',
    )
  if (new Set(inputs.map((f) => f.project).filter(Boolean)).size > 1)
    throw Error('Choose files from one project for this analysis.')
  return { goal, inputs }
}
