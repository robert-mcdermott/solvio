import { wantsExpression } from './expressionIntent.ts'
import type { Paper, Turn } from './api'
import type { Dataset } from './dataset'
import { isMissing } from './descriptive.ts'
import type { PythonPlan } from './pythonDraft'
import { index } from './dataPlans.ts'

export const skills = {
  compare_studies: {
    version: 1,
    title: 'Compare studies',
    description:
      'Trace study designs, denominators and findings to quoted passages in a project library.',
    output: 'Reviewed evidence table and CSV',
    reason: 'This question calls for a side-by-side review of published evidence.',
  },
  forest_plot: {
    version: 1,
    title: 'Forest plot',
    description:
      'Compare reported estimates and confidence intervals across studies from CSV or TSV.',
    output: 'Interactive figure, SVG, row review and replay JSON',
    reason: 'This question calls for plotting reported study estimates and their intervals.',
  },
  association: {
    version: 1,
    title: 'Variant associations',
    description:
      'Explore public GWAS results with linked Manhattan and Q–Q plots, gene overlaps and pathways.',
    output: 'Interactive plots, editable SVGs, selected variant details and CSV export',
    reason: 'This question asks to visualize existing variant association tests.',
  },
  proteomics: {
    version: 1,
    title: 'Protein abundance',
    description:
      'Review sample coverage and compare normalized log₂ protein intensities between two independent groups.',
    output: 'Sample QC, interactive MA plot, editable SVG, adjusted p-values and CSV exports',
    reason: 'This question asks for protein abundance comparisons or sample quality checks.',
  },
  differential_expression: {
    version: 1,
    title: 'Differential expression',
    description:
      'Compare two groups of normalized log₂ expression samples or explore a complete gene results table.',
    output: 'Volcano plot, adjusted p-values, gene profiles and exports',
    reason:
      'This question calls for comparing expression between groups or reviewing gene-level results.',
  },
  kaplan_meier: {
    version: 2,
    title: 'Kaplan–Meier survival',
    description:
      'Estimate survival and cumulative incidence or fit Cox and Fine–Gray models.',
    output: 'Curves, risk tables, hazard ratios and proportional hazards checks',
    reason: 'This question calls for a time-to-event analysis with right censoring.',
  },
  paired_outcomes: {
    version: 1,
    title: 'Check paired outcomes',
    description:
      'Check participant IDs and estimate mean change between two visits in a CSV or TSV.',
    output: 'Paired plot, 95% bootstrap interval and run record',
    reason: 'This question calls for comparing two measurements on the same participants.',
  },
} as const
export type Skill = keyof typeof skills
export type TableSkill = Exclude<Skill, 'compare_studies'>
export const commands = {
  '/gwas': 'association',
  '/proteomics': 'proteomics',
  '/expression': 'differential_expression',
  '/survival': 'kaplan_meier',
  '/forest': 'forest_plot',
  '/paired': 'paired_outcomes',
  '/compare': 'compare_studies',
} as const satisfies Record<string, Skill>
// Only a leading slash or a separate trailing @ token opens a picker.
export function chatMenu(
  text: string,
  project: boolean,
  attached: boolean | 'result',
  skillsEnabled: boolean,
  results = false,
  pipeline = false,
  inventory = false,
  workflow = false,
  auto = false,
  plan = false,
) {
  const token = text.match(/(?:^|\s)(@[a-z]*)$/i)?.[1]
  if (token) {
    const items = [
      ...(!attached ? [['@file', 'Attach a document']] : []),
      ...(attached !== true ? [['@data', 'Analyze a table in this chat']] : []),
      ...(results ? [['@result', 'Choose a saved result from this chat']] : []),
      ...(project ? [['@project', 'Choose project records, notes or instructions']] : []),
    ]
    return items.filter(([cmd]) => cmd.startsWith(token.toLowerCase()))
  }
  if (!/^\/[a-z]*$/i.test(text.trim())) return []
  return [
    ...(skillsEnabled ? Object.entries(commands).map(([cmd, id]) => [cmd, skills[id].title]) : []),
    ...(plan ? [['/plan', 'Choose a tool and plan a research task']] : []),
    ...(auto ? [['/investigate', 'Plan and adapt a research investigation']] : []),
    ...(workflow ? [['/workflow', 'Project workflow · Cohort mean, paired or longitudinal']] : []),
    ...(inventory ? [['/nfcore', 'Compare releases in the nf-core reference catalog']] : []),
    ...(pipeline ? [['/pipeline', 'Nextflow runners and project workflows']] : []),
    ['/context', 'What the model can see'],
    ['/compact', 'Review a shorter history'],
  ].filter(([cmd]) => cmd.startsWith(text.trim().toLowerCase()))
}

// “Which public datasets could show the time to recurrence?” looks for data. These tools need a table.
const findsData =
  /\b(?:geo|gse\d+|cbio ?portal|cell ?x ?gene|public(?:ly available)? (?:[\w-]+ ){0,4}(?:data ?sets?|data|stud(?:y|ies)|cohorts?)|(?:which|find|are there|is there|any) (?:(?!differences?\b)[\w-]+ ){0,6}(?:data ?sets?(?! (?:columns?|rows?)\b)|cohorts?))\b/
// They are not about a table that is here.
const ownTable = /\b(?:this|these|my|our|the attached|the uploaded) (?:[\w-]+ )?(?:tables?|files?|csv|sheets?)\b/

// A saved public study. Its samples are confirmed first and a program does the rest.
const savedStudy = /(?:^|\s)@\S+_(?:samples\.csv|values\.csv\.gz|cells\.h5ad)(?:\s|$)/

export function chatSkill(text: string, explicitOnly = false): Skill | undefined {
  const q = text.trim().toLowerCase()
  const command = q.split(/\s+/)[0]
  if (Object.hasOwn(commands, command)) return commands[command as keyof typeof commands]
  if (
    explicitOnly ||
    !q ||
    (findsData.test(q) && !ownTable.test(q)) ||
    savedStudy.test(q) ||
    /\b(explain|define|teach|how (do|can|should) i|what (is|are|does|do|can)|when (is|should)|how (does|is)|describe|interpret|why|find papers|literature|search|pubmed|papers about|review articles|do not|don't|without)\b/.test(
      q,
    )
  )
    return
  if (
    !/\b(run|draw|make|create|compare|check|plot|graph|generate|analy[sz]e|fit|estimate|calculate|perform|show|test|build|visuali[sz]e|which genes are differentially expressed|my (data|table|csv))\b/.test(
      q,
    )
  )
    return
  return matchSkill(q)
}

// Shared by direct commands and the local combined-plan preview.
export function matchSkill(q: string): Skill | undefined {
  const matches: Skill[] = []
  if (
    /\b(manhattan plots?|gwas (?:results|summary|plots?|data)|variant associations?|association (?:summary statistics|plots?))\b/.test(
      q,
    ) &&
    !/\b(raw genotypes?|individual genotypes?|vcf|fine.mapping)\b/.test(q)
  )
    matches.push('association')
  if (
    /\b(proteomics|protein (?:group )?(?:intensit(?:y|ies)|abundances?|qc)|differential protein abundance)\b/.test(
      q,
    ) &&
    !/\b(paired|raw spectra|peptides?|mass spectra|counts|longitudinal)\b/.test(q)
  )
    matches.push('proteomics')
  if (wantsExpression(q)) matches.push('differential_expression')
  if (
    /\b(fine[ –-]?(?:and[ –-])?gray|subdistribution|cause[ -]specific|competing[ -](?:risks?|events?)|cumulative incidence|aalen[ –-]johansen|time[ -]to[ -](?:event|relapse|death|progression|recurrence)|hazard ratios?|proportional hazards?|kaplan[\s–—-]*meier|km curves?|survival (?:analysis|curves?|by|across|plots?|probabilities)|(?:plot|estimate|graph) (?:overall |progression[- ]free )?survival|log[ -]?rank|cox (?:regression|model|proportional hazards))\b/.test(
      q,
    ) &&
    !/\b(?:recurrent events?|interval[- ]censored|delayed entry)\b/.test(q)
  )
    matches.push('kaplan_meier')
  if (/\bforest[ -]?plots?\b/.test(q)) matches.push('forest_plot')
  if (/\b(paired (outcomes?|changes?|measurements?)|within[- ]person change)\b/.test(q))
    matches.push('paired_outcomes')
  if (/\bcompare\b.*\b(?:my|saved|project|library)\b.*\b(papers|publications|studies)\b/.test(q))
    matches.push('compare_studies')
  return matches.length === 1 ? matches[0] : undefined
}
export function suggestion(response: {
  toolId: string
  toolVersion: number
  plan: { skill: unknown }
}): Skill | null {
  const choice = response.plan?.skill
  if (
    response.toolId !== 'suggest_skill' ||
    response.toolVersion !== 1 ||
    (choice !== null && (typeof choice !== 'string' || !Object.hasOwn(skills, choice)))
  )
    throw Error('Unrecognized skill suggestion. Choose a skill directly.')
  return choice as Skill | null
}
export function publication(paper: Paper) {
  return ['PubMed', 'PubMed Central', 'OpenAlex', 'Semantic Scholar', 'Zotero'].includes(
    paper.source.kind,
  )
}

// The ID stays in this tab. Neither its label nor its values are exported.
export function checkParticipants(table: Dataset, key: string, plan: PythonPlan) {
  if (!key) return 'Select a participant ID column to check pairing.'
  if (key === plan.x || key === plan.y)
    return 'Use a participant ID distinct from both measurements.'
  const ids = new Map<string, number>()
  for (const [i, row] of table.rows.entries()) {
    const id = row[index(key)]?.trim()
    if (!id || isMissing(id, 'common'))
      return 'Missing participant ID in data row ' + (i + 1) + '. Check the input before pairing.'
    if (ids.has(id))
      return (
        'Repeated participant ID in data rows ' +
        ids.get(id) +
        ' and ' +
        (i + 1) +
        '. Use one row per participant.'
      )
    ids.set(id, i + 1)
  }
  return ''
}

function asksAboutUpdate(text: string) {
  return (
    /^(?:please )?(?:what|which|how|did|was|were|report|give|show)\b/i.test(text) &&
    /\b(?:that updated (?:(?:cochrane|systematic) review|review|meta[- ]analysis)|the update (?:of|to) that review|that trial['’]s (?:[\w-]+ )?follow[- ]?up)\b/i.test(text) &&
    /\b(?:estimate|result|effect|outcome|find|report|conclude|change|difference|margin|ratio)s?\b/i.test(text) &&
    !/\b(?:my|our|protocol|draft|rewrite|edit|teach)\b/i.test(text)
  )
}

// A request for comparison across papers deserves an investigation. Keep
// simple lookups, editing, private data and teaching questions on their own paths.
export function evidenceSynthesis(text: string) {
  const q = text.trim().replace(/\s+/g, ' ')
  if (
    /^(?:please )?(?:rewrite|edit|translate|draft|explain how|what is a|how (?:do|can|should) I)\b/i.test(
      q,
    ) ||
    /\b(?:do not|don't|don’t|no search|offline|without searching|private (?:data|datasets?|records?|results?|files?)|my data|our data|uploaded|attached|this paper|my results|csv|tsv|pipeline|how many|count all|these (?:papers|studies|results|articles)|above|past (?:\d+ )?(?:year|month)s?|last (?:\d+ )?(?:year|month)s?|since \d{4})\b/i.test(
      q,
    )
  )
    return false
  return (
    asksAboutUpdate(q) ||
    (/\b(?:(?:cochrane|systematic) reviews?|meta[- ]analys[ie]s|pooled analys[ie]s)\b/i.test(q) &&
      /\b(?:find|found|report|reported|show|showed|compare|contrast|differ|sensitivity|specificity|relative risk|odds ratio|confidence intervals?|how consistent)\b/i.test(
        q,
      ) &&
      !/\b(?:my|our|private (?:data|datasets?|records?|results?|files?)|without searching|how to|teach|define|design|protocol|conduct a|perform a|run a|this review|this meta-analysis)\b/i.test(
        q,
      )) ||
    (/\b(?:randomi[sz]ed (?:controlled |clinical )?trial|RCT)\b/i.test(q) &&
      /\b(?:overall difference|non[- ]?inferiority margin|primary outcome|effect estimate)\b/i.test(q) &&
      /\b(?:what (?:was|did|were)|was the|did the)\b/i.test(q) &&
      !/\b(?:my|our|private (?:data|datasets?|records?|results?|files?)|without searching|teach|design|protocol|this trial)\b/i.test(q)) ||
    (/^(?:please )?(?:(?:compare|contrast|reconcile) (?:that trial|the (?:previous|earlier) review)|how does that trial compare) (?:with|to|against)\b/i.test(q) &&
      /\b(?:follow[- ]?up|updated?|replication)\b/i.test(q) &&
      !/\b(?:my|our|private (?:data|datasets?|records?|results?|files?)|without searching|protocol)\b/i.test(q)) ||
    (/\b(?:compare|contrast|reconcile|differ|disagree)\b/i.test(q) &&
      /\b(?:hazard ratios?|risk ratios?|relative risks?|odds ratios?|confidence intervals?|effect estimates?)\b/i.test(
        q,
      ) &&
      /\b(?:trials|studies|cohorts|replication|(?:trial|study|cohort) (?:and|with|versus|vs\.?))\b/i.test(
        q,
      ) &&
      !/\b(?:our|my|these|this study|private (?:data|datasets?|records?|results?|files?)|without searching)\b/i.test(q)) ||
    /\b(?:synthesi[sz]e|weigh|review|reconcile|compare|contrast|assess|evaluate)\b.{0,64}\b(?:published (?:research|findings)|studies|evidence|literature|papers|publications|trial results)\b/i.test(
      q,
    ) ||
    /\b(?:conflicting|contradictory|opposing|mixed|inconsistent|contrary|competing|null|negative)\s+(?:results|evidence|findings|studies|trials|papers)\b/i.test(
      q,
    ) ||
    /\b(?:how (?:strong|consistent|convincing|certain|robust) (?:is|are) (?:the )?(?:overall |published )?(?:evidence|findings|results|studies)|do (?:the )?(?:studies|trials|papers) (?:agree|disagree)|counterevidence|evidence (?:for and against|against and for))\b/i.test(
      q,
    )
  )
}

export function automaticFollowup(q: string) {
  return (
    (evidenceSynthesis(q) || /\bliterature review\b/i.test(q)) &&
    !/\b(?:clinicaltrials\.gov|registered|recruiting|registry|funding|grants?|datasets?|geo|pubmed central|full[- ]text|web search|single search|one search|past year|last year|since \d{4})\b/i.test(
      q,
    )
  )
}

// A link carries public queries and eligible cited papers into the next plan.
// Require an explicit comparison or a reference to the prior study's update.
export function comparisonParent(
  question: string,
  previous: Turn | undefined,
  policy: string | undefined,
  project?: string,
) {
  const q = question.trim().replace(/\s+/g, ' ')
  if (
    !previous ||
    !policy ||
    previous.status !== 'complete' ||
    previous.mode !== 'investigation' ||
    (previous.project_origin ?? undefined) !== project ||
    !previous.plan.orchestrated ||
    previous.plan.checkpoint !== 'approved' ||
    previous.plan.policy !== policy ||
    !previous.plan.finished?.length ||
    !previous.plan.discovery ||
    previous.plan.discovery.databases?.length ||
    previous.plan.evidencePlan ||
    previous.plan.findingRef ||
    !previous.searches.length ||
    !previous.sources.length ||
    previous.searches.some((s) => s.kind !== 'PubMed') ||
    (!asksAboutUpdate(q) &&
      !/^(?:please )?(?:(?:(?:can|could|would) you )?(?:compare|contrast|reconcile) (?:that(?: trial)?|this|these findings|those findings|the (?:previous|earlier) (?:findings|results|review))|how (?:does (?:that(?: trial)?|this)|do (?:these|those) findings) compare) (?:with|to|against)\b/i.test(q)) ||
    !automaticFollowup(question)
  )
    return
  return previous
}

// Natural investigation requests use Auto. Explicit commands also work in the investigation editor.
export function investigationRequest(text: string, research: boolean) {
  const question = text.trim()
  if (/^\/investigate\s+/i.test(question)) return question.replace(/^\/investigate\s+/i, '')
  if (research && evidenceSynthesis(question)) return question
  if (
    research &&
    /^(?:please )?(?:(?:can|could|would) you )?(?:investigate|(?:do|conduct|perform) (?:a )?(?:deep research|literature review) (?:into|of|on)|(?:run|start|conduct) (?:an? |a multi-step )?investigation (?:into|of|on))\s+\S/i.test(
      question,
    )
  )
    return question
}
