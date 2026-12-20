// Shared by the chat planner and the local file-first workflow.
export function requestsPathways(text: string) {
  return (
    /\b(?:pathways?|reactome|over[- ]representation)\b/i.test(text) &&
    !/\b(?:skip|without|exclude|no|not|never|don['’]t|avoid|gsea|kegg)\b/i.test(text)
  )
}

export function wantsExpression(text: string) {
  return (
    /^\/expression\b/i.test(text.trim()) ||
    /\b(?:volcano[ -]?plots?|differential (?:gene )?expression|differentially expressed(?: genes)?)\b/i.test(
      text,
    ) ||
    (requestsPathways(text) &&
      /\b(?:gene[ -]expression|expression (?:matrix|results|table|data)|limma results)\b/i.test(text))
  )
}

// Remove only a complete, supported follow-up. Unrecognized qualifiers
// (for example a sample exclusion) must prevent automatic group assignment.
export function contrastRequest(text: string) {
  if (!requestsPathways(text)) return text
  return text.replace(
    /(?: (?:in|from|using) (?:my |the )?(?:csv|tsv|table))?(?:,? (?:and |then )?|[.;] )(?:(?:then )?(?:run|check|test|include|perform|find|add) )?(?:reactome(?: pathway)? enrichment|pathway enrichment|enriched pathways|pathways|reactome)$/i,
    '',
  )
}
