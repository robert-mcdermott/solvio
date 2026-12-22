export function trajectorySites(q: string) {
  return (
    /\b(?:multi[ -]?(?:site|cent(?:er|re))|(?:across|by|between|at|other|new|several|different|multiple|per|each|independent|external|unseen|validation) (?:(?:different|new|external|validation|several|multiple|independent|other|two|three|four|five|\d+) )*(?:sites|hospitals|institutions|centers|centres|clinics|schools)|site[ -]specific|leave[ -]one[ -]site[ -]out)\b/i.test(
      q,
    ) &&
    !/\b(?:avoid|without|no|skip|don't|do not)\b.{0,20}\b(?:sites?|institutions?|hospitals?)\b/i.test(
      q,
    )
  )
}
export function externalTrajectory(q: string) {
  if (trajectorySites(q)) return true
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
    /^(?:validate|check|test|score|run|perform|do|add|evaluate|assess|investigate|compare|(?:does|will|would|can) (?:it|this|the model|this model) (?:replicate|generali[zs]e|hold up|work))\b/.test(
      q,
    ) &&
    !/\b(?:refit|retrain|recalibrate|update|tune|change|train|predictors?|literature|pubmed|papers?|do not|don't|skip|avoid)\b/.test(
      q,
    )
  )
}
