import { reviseFactors, type FactorEdit } from './factorStudy.ts'
import {
  addPathways,
  changes,
  makeRecord,
  recalculate,
  reproduce,
  type Settings,
} from './chatReplay.ts'
import { validateSavedTrajectory, trajectorySites } from './trajectoryIntent.ts'
import { id } from './dataPlans.ts'
import { modelChange, reviseModel, type ModelChange } from './modelRevision.ts'
import { siteGoal, transportGoal, validationGoal, multivariableGoal, patternGoal, regressionRequest } from './regressionPlan.ts'
import { studyIntent } from './studyAnalysis.ts'
import type { Snapshot } from './resultSummary.ts'
import { measurement } from './descriptive.ts'
import type { Turn } from './api'
import type { Dataset } from './dataset.ts'
import { validFilters } from './expression.ts'
import { endTime } from './survival.ts'
import { fitsChat } from './chatFigures.ts'

export type Proposal = {
  settings: Settings
  note: string
  pathways?: boolean
  factor?: FactorEdit
  inquiry?: { role: 'outcome' | 'predictor'; name: string }
  model?: ModelChange
  sites?: boolean
  transport?: boolean
  external?: boolean
  patterns?: boolean
  modifier?: string
  newStudy?: boolean
}
type Request = Proposal | { error: string }

// An explicit attachment wins. Never search older turns for a plausible match.
export function revisionSource(
  turns: Turn[],
  project: string | undefined,
  selected?: string,
  includeViewOnly = false,
) {
  const last = turns.at(-1)
  const id =
    selected ??
    (last?.status === 'complete' && (last.project_origin ?? undefined) === project
      ? (last.plan.analysisRef ?? last.id)
      : undefined)
  if (!id) return
  return turns.find(
    (t) =>
      t.id === id &&
      t.plan.savedAnalysis &&
      (t.attachment?.run || t.attachment?.storageRoles || (includeViewOnly && t.attachment?.figure?.kind === 'volcano')) &&
      t.attachment?.chart &&
      t.status === 'complete' &&
      (t.project_origin ?? undefined) === project,
  )
}

export function missingExpressionSettings(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?(?:set|use|change|adjust|switch|tighten|raise|lower)\b.*\b(?:fdr|adjusted p|fold[ -]change|cutoff|threshold|bonferroni|correction)\b/i.test(
    text.trim(),
  )
}

export function exampleRevision(s: Settings) {
  switch (s.kind) {
    case 'factors': return s.plan.transport ? 'Did the correction help on the third cohort?' : s.plan.external ? 'Test corrections on @me/test.csv' : 'Remove [column name] and compare'
    case 'adjustedCohorts': return 'How sensitive is the comparison to missing adjustments?'
    case 'workflowComparison': return 'How might missing observations affect these differences?'
    case 'survivalValidation': return 'Which findings held up in validation?'
    case 'mixed': return s.plan.compare ? 'Which model fit best?' : 'Set the dropout shift to 2'
    case 'exploratory':
      return 'Change the predictor to [column name]'
    case 'regression':
      return s.plan.event !== undefined ? 'Reverse the event' : s.plan.adjust.length > 1 ? 'Refit without the last covariate' : 'Also adjust for [column name]'
    case 'expression':
      return 'Set the log2 fold-change cutoff to ' + (s.filters.minimum === 2 ? 1 : 2)
    case 'survival':
      return (s.plan.competing?'Show cumulative incidence at ':'Show survival at ') + (s.time === 12 ? 6 : 12) + ' ' + s.plan.unit
    case 'forest':
      return s.omitted.length ? 'Restore study row ' + s.omitted[0] : 'Exclude study row 2'
    case 'workflow':
      return 'Show step ' + (s.plan.focus === 0 ? 2 : 1)
    case 'cohort':
      return s.plan.missing === 'common'
        ? 'Use blank-only missing values'
        : 'Use common missing values'
    case 'table':
      return s.plan.operation === 'scatter'
        ? 'Swap the axes'
        : s.plan.missing === 'common'
          ? 'Use blank-only missing values'
          : 'Use common missing values'
  }
}

// Accept a whole request or none of it. Never silently drop a second instruction.
function refinementFollowUp(goal: string) {
  const request = goal
    .replace(/^(?:now |also )/, '')
    .replace(/(?:,? (?:and |then )?|[.?!] )(?:update|revise|refine) (?:the |this |my )?report$/, '')
  return request.split(/,? (?:and|then) |, /).every((part) => {
    const action = part.replace(/ (?:on|with|using) held[ -]?out (?:data|observations|rows)$/, '')
    return (
      /^(?:refine (?:this |the |my )?(?:adjusted )?model|cross[ -]?validate (?:it|this|that|(?:the |this |my )?model)|compare (?:the )?predictive performance)$/.test(
        action,
      ) ||
      /^(?:fit|test|check|investigate) (?:all |these |the )?(?:patterns|terms|effects|findings|interactions) (?:together|jointly)$/.test(
        action,
      ) ||
      /^(?:do|did) (?:these|the) (?:patterns|findings|results) (?:hold up|replicate)$/.test(action)
    )
  })
}

function patternFollowUp(goal: string) {
  const request = goal
    .replace(/^(?:now |also )/, '')
    .replace(/(?:,? (?:and |then )?|[.?!] )(?:update|revise|refine) (?:the |this |my )?report$/, '')
  const subject = '(?:it|this|that|(?:the|that|this) (?:effect|association|relationship|slope))'
  const modifier = request.match(
    new RegExp('^does ' + subject + ' (?:vary|differ|change) (?:by|across|between) (.{1,60})$'),
  )?.[1] ?? request.match(/^(?:check|test|look)(?: for)? (?:an? )?interactions? with (.{1,60})$/)?.[1]
  if (modifier) return { mode: 'interactions' as const, modifier }
  if (new RegExp('^(?:is|could) ' + subject + ' (?:be )?(?:non[ -]?linear|curved)$').test(request))
    return { mode: 'curvature' as const }
  const action = request.match(/^(?:check|test|investigate|explore|look|add)(?: for)? (.+)$/)
  if (!action) return
  const checks = action[1].split(/,? and |, /)
  if (checks.every((c) =>
    /^(?:interactions?|effect modification|non[ -]?linear(?:ity| effects?)?|curvature|sub[ -]?group differences)$/.test(c),
  )) {
    const mode = patternGoal(action[1])
    if (mode) return { mode }
  }
}

export function proposeRevision(text: string, s: Settings): Request | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/[.?!]$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/, '')
    .replace(
      /,? (?:and |then )(?:regenerate|redraw|update|replot) (?:the |this )?(?:(volcano|scatter|forest) )?(?:plot|chart|figure)$/,
      (suffix, kind) =>
        !kind ||
        kind ===
          (s.kind === 'expression' ? 'volcano' : s.kind === 'table' ? s.plan.operation : s.kind)
          ? ''
          : suffix,
    )
  if (
    s.kind === 'expression' &&
    /^(?:run|add|perform|check|test|show)(?: me)? (?:for )?(?:reactome (?:pathway )?enrichment|pathway enrichment|enriched pathways)(?: (?:on|for|in|to) (?:my |the |these |this )?(?:results?|analysis|genes|comparison|volcano plot))?$/.test(
      q,
    )
  )
    return {
      settings: s,
      pathways: true,
      note: 'Use the complete expression result and current cutoffs. Check that the IDs are unique human gene symbols. Higher and lower expression are pooled.',
    }
  if (s.kind === 'factors') {
    if (s.plan.external) return
    const edit = q.match(/^(?:what (?:if|happens if) (?:we |i )?|try )?(add|adding|include|including|remove|removing|drop|dropping|omit|omitting|exclude|excluding|leave out|leaving out) (.+?)(?: and (?:compare|rerun|update the report|revise the conclusion|see what changes))?$/)
    if (edit && !/[@/;?!]|\b(?:private|local|never|without|only|don['’]t|do not|no saving)\b/.test(edit[2]))
      return {settings:s, factor:{action:/^(add|includ)/.test(edit[1])?'add':'remove',name:edit[2]},note:'Reproduce the saved estimates and compare the revised model on identical complete rows.'}
    return
  }
  const change = (settings: Settings, note: string): Request =>
    changes(s, settings).length
      ? { settings, note }
      : { error: 'This result already uses that setting.' }
  const command = q.replace(
    /^(?:change|set|use|adjust|switch|tighten|lower|raise)(?: the| an?)? /,
    '',
  )
  if (s.kind === 'mixed' && s.plan.investigate && validateSavedTrajectory(q)) {
    if (s.plan.external)
      return { error: 'This result already includes a validation cohort. Start from the training result to test another file.' }
    return {
      settings: s,
      external: true,
      sites:trajectorySites(q),
      note: 'Verify the saved trajectory, then score observed outcomes within the training time range. Check that the cohorts use the same time origin and units, with independent participants and distinct IDs.',
    }
  }
  if(s.kind==='mixed' && !s.plan.investigate && /^(?:compare (?:the )?(?:trajectory |longitudinal |mixed[ -]effects? )?models|(?:try|fit|add) (?:(?:participant-specific )?random slopes?|(?:natural cubic )?splines?))(?: and (?:nonlinear|quadratic) (?:time|trends?|trajectories))?$/.test(q))
    return change({...s,plan:{...s.plan,compare:true,investigate:true,pool:true,delta:null}},'Compare models at recorded visit times. Check predictions and explicit missing visits.')
  if (s.kind === 'mixed' && command !== q) {
    if(s.plan.compare) return
    const m=command.match(/^(?:dropout |final outcome )?(?:shift|delta)(?: to| of)? (\d+(?:\.\d+)?|\.\d+)(?: units?)?$/)
    if(m) return +m[1]>0 && +m[1]<=1e12 ? change({...s,plan:{...s.plan,delta:+m[1]}},'Repeat the sensitivity analysis with a final outcome shift of ±'+m[1]+'.') : {error:'Use a positive shift in outcome units.'}
    return
  }
  if (s.kind === 'expression' && command !== q) {
    const m = command.match(
      /^((?:absolute )?(?:log[₂2] )?(?:fold[- ]change|fc)|adjusted p(?:[- ]value)?|fdr)(?: cutoff| threshold)?(?: to| at| of| =)? (-?(?:\d+(?:\.\d+)?|\.\d+))( ?%)?$/,
    )
    if (m) {
      const effect = /change|fc/.test(m[1])
      if (m[1] === 'fdr' && s.plan.correction !== 'BH')
        return {
          error: 'This run uses Bonferroni. Choose an adjusted p cutoff or switch to BH first.',
        }
      if (effect && m[3])
        return { error: 'Use an absolute log₂ fold change, without a percent sign.' }
      const parsed = measurement(m[2])
      if (parsed === null) return { error: 'Choose a cutoff with at most 15 significant digits.' }
      const value = m[3] ? parsed / 100 : parsed
      const before = effect ? s.filters.minimum : s.filters.alpha
      if (
        (q.startsWith('tighten ') && (effect ? value < before : value > before)) ||
        (q.startsWith('lower ') && value > before) ||
        (q.startsWith('raise ') && value < before)
      )
        return {
          error: 'The requested direction conflicts with the current cutoff. Check the new value.',
        }
      const filters = { ...s.filters, [effect ? 'minimum' : 'alpha']: value }
      if (!validFilters(filters))
        return {
          error:
            'Use an absolute log₂ fold change of at least 0 and an adjusted p cutoff above 0 and at most 1.',
        }
      return change(
        { ...s, filters },
        'Display filter only. The volcano plot uses absolute log₂ fold change and adjusted p-values. Tests and correction stay the same.',
      )
    }
    const method = command.match(
      /^(?:(?:multiple[- ]testing )?correction )?(?:to )?(bh|benjamini-hochberg|bonferroni)(?: correction)?$/,
    )
    if (method && !/^(?:tighten|lower|raise) /.test(q))
      return change(
        { ...s, plan: { ...s.plan, correction: method[1] === 'bonferroni' ? 'Bonferroni' : 'BH' } },
        'Recalculate adjusted p-values for the same family of tests. Keep the original contrast and display cutoffs.',
      )
  }
  if (s.kind === 'survival' && /survival|incidence|follow[- ]up|hours?|days?|weeks?|months?|years?/.test(q)) {
    const m = q.match(
      /^(?:show|report|estimate|change|set|use|inspect)(?: the)?(?: survival| cumulative incidence| follow[- ]up(?: time)?| estimate)?(?: at| to)? (\d+(?:\.\d+)?)(?: (hours?|days?|weeks?|months?|years?))?$/,
    )
    if (m) {
      if ((s.plan.competing && q.includes('survival')) || (!s.plan.competing && q.includes('incidence'))) return {error:'Check the saved endpoint and estimation method before changing the follow-up time.'}
      if (m[2] && m[2].replace(/s?$/, 's') !== s.plan.unit)
        return { error: 'Use the saved time unit of ' + s.plan.unit + '.' }
      const time = measurement(m[1])
      if (time === null)
        return { error: 'Choose a valid follow-up time with at most 15 significant digits.' }
      return change(
        { ...s, time },
        (s.plan.competing?'Inspect cumulative incidence at ':'Inspect Kaplan–Meier estimates at ') +
          m[1] +
          ' ' +
          s.plan.unit +
          ' from ' +
          s.plan.origin +
          '. Keep cohort and censoring definitions unchanged.',
      )
    }
  }
  if (s.kind === 'forest') {
    const m = q.match(/^(exclude|omit|restore|include) (?:study )?(?:data )?row ([1-9]\d?|100)$/)
    if (m) {
      const row = Number(m[2])
      const add = ['exclude', 'omit'].includes(m[1])
      const omitted = new Set(s.omitted)
      if (add) omitted.add(row)
      else omitted.delete(row)
      return change(
        { ...s, omitted: [...omitted].sort((a, b) => a - b) },
        'Use original table row ' +
          row +
          ' (first data row is 1). Check the study label before saving. No pooling.',
      )
    }
  }
  if (s.kind === 'workflow') {
    const m = q.match(/^(?:show|display|select) (?:the chart (?:from|for) )?step (\d+)$/)
    if (m) {
      const focus = Number(m[1]) - 1
      if (focus < 0 || focus >= s.plan.steps.length)
        return { error: 'Choose a step from 1 to ' + s.plan.steps.length + '.' }
      return change(
        { ...s, plan: { ...s.plan, focus } },
        'Show the chart from step ' + (focus + 1) + ' and keep all step summaries.',
      )
    }
  }
  if (s.kind === 'exploratory') {
    const m = q.match(/^(?:change|switch) (?:the )?(outcome|predictor|group) to (.{1,120})$/)
    if (m) return {
      settings: s,
      inquiry: { role: m[1] === 'outcome' ? 'outcome' : 'predictor', name: m[2] },
      note: 'Use the same table. Select a method for the updated columns and repeat the sensitivity check.',
    }
  }
  const studySource = s.kind === 'regression' || s.kind === 'exploratory' || (s.kind === 'table' && !!s.method)
  const goal = studySource
    ? q.replace(/\b(?:using|with|in|from|on) (?:the same|this|that|my|our) (?:data ?set|data|table|file|csv|tsv)\b,?/, '').trim()
    : q
  if (s.kind === 'regression') {
    if (/^(?:use|apply|try|refit(?: it| the model)? (?:with|using)) multiple imputations?(?: and pool (?:the )?(?:estimates|results))?$/.test(goal)) {
      if (s.plan.external || s.plan.patterns || s.plan.investigation)
        return { error: 'Start with a single additive regression. Pooled inference needs one table and a fixed adjustment set.' }
      return {
        settings: { kind: 'regression', plan: { ...s.plan, pool: true } },
        note: 'Keep the outcome and predictors. Refit 20 times with multiple imputation and compare the pooled intervals with complete cases.',
      }
    }
    if (s.plan.pool && (siteGoal(q) || transportGoal(q) || validationGoal(q) || refinementFollowUp(q) || patternFollowUp(q)))
      return {error:'Use a separate original model for prediction checks. Outcome-informed imputations cannot be used to predict held-out outcomes.'}
    if (s.plan.transport && s.plan.site && /^(?:how|did|does|why|what|which|was|were|is|can you explain)\b/.test(q)) return
    if (siteGoal(q) && !/\b(?:adjust\w* for|regress\w* .+ on|train|refit|tune|add|remove)\b/.test(q)) {
      if (transportGoal(q)) {
        if (s.plan.transport) return {error:'Use the original fit and untouched test sites to evaluate another correction.'}
        return {settings:s,external:true,sites:true,transport:true,note:s.plan.external
          ? 'Verify the earlier result. Use the previous validation data to select an alternative model and a correction. Supply fresh test sites.'
          : 'Keep the original fit. Select an alternative and a correction in a separate calibration cohort and evaluate both on untouched sites.'}
      }
      if (s.plan.site && !/\b(?:new|fresh|another|different|repeat|rerun)\b/.test(q)) return
      if(s.plan.transport || s.plan.site) return {error:'Return to the original training fit to compare a new set of sites.'}
      return { settings:s,external:true,sites:true,note:'Verify the saved model and compare its errors across sites in a separate validation table.' }
    }
    if (transportGoal(q) && !/\b(?:adjust\w* for|regress\w* .+ on|train|refit|add|remove)\b/.test(q)) {
      if (s.plan.transport || s.plan.site)
        return { error: 'Return to the original fit and supply a fresh test cohort before evaluating any further changes.' }
      return {
        settings: s, external: true, transport: true,
        note: s.plan.external
          ? 'Verify the earlier validation and use its second cohort for calibration. Reserve an untouched third cohort for testing.'
          : 'Keep the original fit. Learn a correction in a second cohort and test it once in a third.',
      }
    }
    if (validationGoal(q) && !/\b(?:adjust\w* for|regress\w* .+ on|train|refit|tune|recalibrate|bootstrap|repeated|clustered|paired|change|add|remove)\b/.test(q)) {
      if (s.plan.external)
        return { error: 'Select the original training result to evaluate a fresh cohort with the same model.' }
      return {
        settings: s, external: true,
        note: 'Verify the original fit, then score a separate cohort without changing the model.',
      }
    }
    if (s.plan.external) {
      if (refinementFollowUp(goal) || patternFollowUp(goal) || /^(?:add|remove|reverse|adjust|drop)\b/.test(goal))
        return {error: 'Select the original training result to revise it. Use a fresh cohort after changing the model.'}
      return
    }
    const followUp = refinementFollowUp(goal)
      ? { mode: s.plan.patterns ?? 'both', modifier: undefined }
      : patternFollowUp(goal)
    if (followUp) {
      if (!s.plan.adjust.length)
        return { error: 'Add an adjustment variable before testing effect differences.' }
      const requested = followUp.mode
      const patterns = s.plan.patterns && s.plan.patterns !== requested ? 'both' : requested
      return {
        settings: { kind: 'regression', plan: { ...s.plan, investigation: true, patterns, refine: true } },
        patterns: true,
        modifier: followUp.modifier,
        note:
          'Repeat the adjusted analysis on the same rows. ' +
          (patterns !== 'curvature' ? 'Check interactions with each adjustment. ' : '') +
          (patterns !== 'interactions' ? 'Check curvature of the primary predictor. ' : '') +
          'Include previous checks in the correction. Test the terms together and compare held-out predictions.',
      }
    }
  }
  if (goal !== q) {
    // A revision inherits roles. A new question must select its own columns.
    const sameTableGoal = multivariableGoal(goal, true) ||
      (s.kind !== 'exploratory' && (studyIntent(goal) || regressionRequest(goal)))
    if (!modelChange(goal) && sameTableGoal)
      return { settings: s, newStudy: true, note: 'Check the original file and select a method for this question.' }
  }
  if (s.kind === 'regression' && s.plan.event !== undefined && /^reverse (?:the )?event$/.test(q))
    return {
      settings: { ...s, plan: { ...s.plan, event: s.plan.event === 0 ? 1 : 0 } },
      note: 'Recalculate with the other outcome level as the event. The odds ratios will be reciprocal.',
    }
  if (s.kind === 'regression' || (s.kind === 'table' && s.method === 'welch')) {
    const model = modelChange(goal)
    if (model && (s.kind === 'regression' || model.action === 'add')) {
      if (s.kind === 'table' && s.plan.missing !== 'common')
        return { error: 'Use common missing values for the comparison before fitting a regression.' }
      return {
        settings: s,
        model,
        note: model.action === 'outcome'
          ? 'Keep the primary predictor and adjustments. Check the new outcome, event coding and number of complete rows.'
          : 'Keep the original outcome and primary predictor. Numeric adjustments enter as linear terms. Check the coding and complete rows.',
      }
    }
  }
  if (s.kind === 'table') {
    const p = s.plan
    if (
      p.operation === 'scatter' &&
      p.y &&
      /^(?:swap|switch|reverse|flip) (?:the )?(?:x and y )?axes$/.test(q)
    )
      return change(
        { ...s, plan: { ...p, x: p.y, y: p.x, unit: p.yUnit, yUnit: p.unit } },
        'Exchange the x and y columns with their units. The same complete pairs contribute to both correlations.',
      )
  }
  if (s.kind === 'cohort' || s.kind === 'table') {
    const m = command.match(
      /^(?:missing (?:rule|values) to )?(blank[- ]only|common)(?: missing values)?$/,
    )
    if (m && command !== q)
      return change(
        { ...s, plan: { ...s.plan, missing: m[1] === 'common' ? 'common' : 'blank' } } as Settings,
        m[1] === 'common'
          ? 'Treat blanks, NA, N/A and null as missing.'
          : 'Treat only blank cells as missing. Check remaining text in numeric columns.',
      )
  }
  if (
    /^(?:tighten|lower|raise|change|set|use|adjust|switch|swap|reverse|flip|exclude|omit|restore|include|show|report|estimate|inspect)\b.*\b(?:cutoff|threshold|fold.change|correction|fdr|axes|row|missing values|survival at|follow.up time)\b/.test(
      q,
    )
  )
    return {
      error: 'Try one supported change at a time, for example “' + exampleRevision(s) + '”.',
    }
}

// Always reproduce before changing settings. The preview stays in the tab until explicit save.
export async function previewRevision(table: Dataset, saved: Snapshot, proposal: Proposal, validation?: Dataset, test?: Dataset, site?:string) {
  const savedSettings = saved.run?.settings
  const original = await reproduce(table, saved,
    savedSettings?.kind === 'regression' && savedSettings.plan.external ? validation : undefined)
  let s = proposal.settings
  if (original.kind !== s.kind) throw Error('Choose the original analysis type.')
  let detail = ''
  if (original.kind === 'survival' && s.kind === 'survival') {
    const last = endTime(original.report.curves)
    if (s.time === null || s.time < 0 || s.time > last)
      throw Error('Choose a follow-up between 0 and ' + last + ' ' + s.plan.unit + '.')
  }
  if (original.kind === 'forest' && s.kind === 'forest') {
    const omitted = s.omitted
    const study = original.report.studies.find(
      (r) => omitted.includes(r.row) !== original.report.omitted.includes(r.row),
    )
    if (!study?.values) throw Error('Choose a valid study row in the original table.')
    detail = (s.omitted.includes(study.row) ? 'Excluded' : 'Restored') + ' · ' + study.study
  }
  if (proposal.factor && s.kind === 'factors') {
    s={kind:'factors',plan:reviseFactors(table,s.plan,proposal.factor)}
  }
  if (proposal.inquiry && s.kind === 'exploratory') {
    const { role, name } = proposal.inquiry
    const matches = table.columns.flatMap((c, i) =>
      c.toLowerCase().replace(/\s+/g, ' ') === name ? [id(i)] : [],
    )
    if (matches.length !== 1 || matches[0] === s.plan[role])
      throw Error('Choose a different column by its unique header.')
    s = { ...s, plan: { ...s.plan, [role]: matches[0], method: 'auto' } }
  }
  if (proposal.modifier && s.kind === 'regression') {
    const key = (name: string) => name.toLowerCase().replace(/[ _]+/g, ' ').trim()
    const requested = key(proposal.modifier)
    const matches = table.columns.flatMap((c, i) => key(c) === requested ? [id(i)] : [])
    if (matches.length !== 1 || !s.plan.adjust.includes(matches[0]))
      throw Error('Choose an adjustment from the saved model by its exact name or add the variable to the model first.')
  }
  if (proposal.model) {
    if (s.kind === 'table' && s.method === 'welch' && s.plan.y && s.plan.missing === 'common')
      s = { kind: 'regression', plan: { outcome: s.plan.x, exposure: s.plan.y, adjust: [] } }
    if (s.kind !== 'regression') throw Error('Choose a saved group comparison or regression.')
    s = { ...s, plan: reviseModel(table, s.plan, proposal.model) }
  }
  // A different inspection time leaves the verified fit and every bootstrap draw intact.
  const fit = s.kind === 'survival' && original.kind === 'survival' &&
    JSON.stringify(s.plan) === JSON.stringify(original.report.plan) ? original.report : undefined
  if (proposal.external && s.kind==='mixed') {
    if (!validation?.sha256 || !s.plan.investigate || s.plan.external) throw Error('Choose an independent validation cohort for the original trajectory.')
    if(proposal.sites&&!site) throw Error('Choose a site column.')
    s={...s,plan:{...s.plan,external:validation.sha256,...(proposal.sites?{site}:{})}}
  } else if (proposal.external) {
    if (s.kind !== 'regression'  || !validation?.sha256) throw Error('Choose a validation table.')
    const transport = proposal.transport ? test?.sha256 : undefined
    if(proposal.sites && !site) throw Error('Choose a site column.')
    if (proposal.transport && !transport) throw Error('Choose the third cohort.')
    s = {
      ...s,
      plan: { ...s.plan, external: validation.sha256, ...(proposal.sites ? {site}:{}), ...(transport ? { transport, strategies:true,predictive:true,selectFill:true } : {}) },
    }
  }
  const updated = recalculate(table, s, true, fit, validation, test)
  let modelSummary = ''
  if (original.kind === 'exploratory' && updated.kind === 'exploratory') {
    modelSummary = updated.report.labels.join(' by ')
    detail = 'Complete rows · ' + original.report.n + ' → ' + updated.report.n
  }
  if (updated.kind === 'regression') {
    const { selected, figure } = updated.report
    const adjust = selected.slice(2).map((field) => field.name)
    const before = original.kind === 'regression' ? original.report.figure.outcome : undefined
    const outcome = before && before !== figure.outcome ? before + ' → ' + figure.outcome : figure.outcome
    modelSummary = 'Outcome · ' + outcome + ' · Predictor · ' + figure.exposure +
      (adjust.length ? ' · Adjusted for ' + adjust.join(', ') : ' · Unadjusted')
  }
  if (original.kind === 'regression' && updated.kind === 'regression')
    detail = 'Complete rows · ' + original.report.figure.n + ' → ' + updated.report.figure.n
  if (original.kind === 'table' && updated.kind === 'regression')
    detail = 'Complete rows · ' + updated.report.figure.n + ' of ' + table.rows.length
  if (proposal.external) detail = 'Original training model verified · no refitting on validation rows'
  if (proposal.transport) detail = 'Original result verified · correction frozen before testing'
  if (proposal.pathways) await addPathways(updated)
  else if (original.kind === 'expression' && original.figure?.pathways) {
    try {
      await addPathways(updated, original.figure.pathways.library.sha256)
    } catch (error) {
      detail = 'Revised chart only. Pathway results omitted. ' + (error as Error).message
    }
  }
  const run = await makeRecord({ input: table.sha256, settings: s, report: updated.report })
  const figure = updated.figure && fitsChat(updated.figure) ? updated.figure : undefined
  return {
    detail,
    modelSummary,
    snapshot: { ...updated.snapshot, run, figure },
    oversize: !!updated.figure && !figure,
  }
}
