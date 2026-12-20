import type { WorkflowItem } from './workflowHistory.ts'

export function compareSavedVersions(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?compare (?:the )?(?:last two )?versions of (?:my |our |the )?saved (?:table )?workflow\b/i.test(
    text.trim(),
  )
}

// Only explicit requests for saved table workflows. Leave pipeline launches,
// general method questions and requests to create new plans to their own routes.
export function savedTableRequest(text: string): string | undefined {
  const q = text
    .trim()
    .replace(/[.?!]$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
  if (
    /^(?:show|list|browse|open)(?: me)? (?:my |our |the )?saved (?:table )?workflows(?: in this project)?$/i.test(
      q,
    )
  )
    return ''
  const request = q.replace(
    /^(?:compare (?:the )?(?:last two )?versions of|show (?:the )?(?:steps|results) (?:for|of)) /i,
    'open ',
  )
  const match =
    /^(?:apply|reuse|run|open|repeat|use) (?:my |our |the )?saved (?:table )?workflow\b(.*)$/i.exec(
      request,
    )
  if (!match) return
  return match[1]
    .trim()
    .replace(/^(?:named|called)\s+/i, '')
    .replace(
      /(?:^|\s)(?:on|to|with) (?:a |an |the |my |our |this )?(?:new |second |another |next )?(?:cohort|csv|tsv|dataset|table|file)$/i,
      '',
    )
    .replace(/^["“](.*)["”]$/, '$1')
    .trim()
}

export function latestTableWorkflows(items: WorkflowItem[]) {
  const latest = new Map<string, WorkflowItem>()
  for (const item of items) {
    if (item.operation !== 'workflow') continue
    const prior = latest.get(item.series)
    if (!prior || item.version > prior.version) latest.set(item.series, item)
  }
  return [...latest.values()]
}
