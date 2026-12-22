export function externalTrajectory(q: string) {
  return (
    /\b(?:external(?:ly)? (?:cohorts?|validat\w*|data ?sets?|data|study|sites?)|validat\w* (?:it |this )?externally|(?:independent|second|another|separate|different|other|new|two) (?:cohorts?|data ?sets?|study|population|hospital|sites?|file)|across cohorts)\b/i.test(
      q,
    ) &&
    !/\b(?:no|without|avoid|skip|don't|do not) (?:an? )?(?:external|independent|second|another|validation)\b/i.test(
      q,
    )
  )
}

// Keep requests for a new validation distinct from questions about saved scores.
export function validateSavedTrajectory(text: string) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/, '')
  return (
    externalTrajectory(q) &&
    /^(?:validate|check|test|score|run|perform|do|add|evaluate|assess|(?:does|will|would|can) (?:it|this|the model|this model) (?:replicate|generali[zs]e|hold up|work))\b/.test(
      q,
    ) &&
    !/\b(?:refit|retrain|recalibrate|update|tune|change|train|predictors?|literature|pubmed|papers?|do not|don't|skip|avoid)\b/.test(
      q,
    )
  )
}
