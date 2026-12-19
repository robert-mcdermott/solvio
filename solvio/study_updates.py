"""Relate numbered publications without treating a second report as replication."""

import re
from collections import Counter, defaultdict

from . import statistical_support, trial_context
from .publications import PMID, conflicting_ids, doi, pmid
from .sources import PUBMED
from .study_comparison import TRIAL_MENTION
from .study_passages import split_passages

UPDATE = re.compile(
    r"\b(?:updat(?:ed?|es|ing)|(?:earlier|previous|prior) (?:(?:cochrane|systematic) )?(?:review|edition|version|meta-analysis))\b",
    re.I,
)
ACRONYM = re.compile(r"\b([A-Z]{4,15}) (?i:randomi[sz]ed (?:clinical |controlled )?trial)\b")
FOLLOW = re.compile(r"\b(?:follow[- ]?up|extended|long[- ]term)\b", re.I)
OVERALL = re.compile(
    r"\b(?:overall(?! survival)|full (?:sample|population|cohort)|whole (?:population|cohort)|all (?:participants|patients))\b",
    re.I,
)
SUBSET = re.compile(
    r"\b(?:sub[- ]?groups?|stratified by|stratum|subset|post[- ]hoc|"
    r"(?:high(?:er)?|low(?:er)?)[ -]dose (?:studies|trials|subgroup)|"
    r"per[- ]protocol|sensitivity analys[ei]s)\b",
    re.I,
)
INTERACTION = re.compile(
    r"\b(?:interaction|effect modification|test for subgroup differences)\b", re.I
)
DOSE_PAIR = re.compile(
    r"\b(?:high(?:[ -]dose|-)?\s*(?:and|vs\.?|versus|/)\s*low|"
    r"low(?:[ -]dose|-)?\s*(?:and|vs\.?|versus|/)\s*high)[ -]doses?\b",
    re.I,
)


def dose_groups(question):
    return {"high", "low"} if DOSE_PAIR.search(question) else set()


def dose_group(text):
    """A threshold definition or an interaction alone supplies neither arm's estimate."""
    labels = trial_context.STRATUM.findall(text.lower())
    if len(labels) != 1 or DOSE_PAIR.search(text) or INTERACTION.search(text):
        return None
    effects = statistical_support.trial_effects(statistical_support.normalize(text))
    if len(effects) == 1:
        (measure, point), bounds = next(iter(effects))
        if bounds and 0 < bounds[0] < 100 and bounds[1] <= point <= bounds[2]:
            return labels[0], measure


def paired_doses(evidence):
    by_source = defaultdict(set)
    for part in evidence:
        if result := dose_group(part["text"]):
            label, measure = result
            by_source[part["source"], measure].add(label)
    return any(labels == {"high", "low"} for labels in by_source.values())


GUIDE = """
reportLinks uses local record numbers. priorEditions identifies reciprocal
PubMed links from the last round. When current matches a numbered record's
PMID, identify the earlier and updated editions as one review series. The
earlier estimate remains withheld. editionStatus maps the withheld earlier
PMID to the exact numbered update in this round. The earlier record was
retrieved in the previous round. The update is available for review even
when the titles are identical. Never transfer a hold by title. A reused
update is still the update. Give the update's own results and explain
that a different review series cannot replace the earlier edition.
For a PubMed update, identify the two
editions explicitly. An updatesPmid field identifies the earlier edition of
that specific report. If the corresponding PMID is missing, report the gap
and give the current edition's own findings. Never treat a more recent review
of a different outcome, population or condition as the requested update.
A correction pair shares a trial label in the titles. The earlier record is
present but withheld. Cite its correction status and never substitute the
later follow-up margin or results for the earlier ones. When correctionChecks
contains only metadata, a missing notice, or an unverified link, explain that
the impact on the original result is unresolved. Do not call the original
absent if it is held. Never infer what the notice changed from its title.
A shared trial identifier only suggests overlap. Confirm
the trial, population, endpoint and follow-up in the text. Do not count either
pair as independent replication. If a requested edition is absent or under
review, name that limitation instead of swapping in another review. Do not
use estimates from held records. If available, give the overall result first
and label subgroup, sensitivity and interaction results separately. Give each
estimate its own sentence and citation, including each subgroup. Cite the
margin separately from the estimate if the paper reports it separately.
Use the exact reported units. Do not introduce an uncited numerical summary
before the cited results. A change
of margin, time point or analysis set may change the interpretation."""


def previous_pmid(row):
    """Use only a single explicit PubMed UpdateOf reference, never a cited paper."""
    updates = [
        link
        for link in row.get("commentCorrectionList", {}).get("commentCorrection", [])
        if "".join(link["type"].lower().split()) == "updateof"
    ]
    if len(updates) == 1 and updates[0].get("source") == "MED":
        previous = updates[0].get("id")
        if isinstance(previous, str) and PMID.fullmatch(previous) and previous != row.get("pmid"):
            return previous


def update_target(record):
    """A correction, conflict, second link or missing identifier disallows pairing."""
    alerts = record.get("publicationAlerts", [])
    if len(alerts) == 1 and alerts[0].get("kind") == "update":
        return alerts[0].get("pmid")


def corrected_original(record):
    alerts = record.get("publicationAlerts", [])
    title = record.get("title", "")
    if alerts and all(a.get("kind") == "correction" for a in alerts) and not FOLLOW.search(title):
        if match := ACRONYM.search(title):
            return match[1]


def links(sources):
    """Accept unique PubMed identities only. Never infer an update from a similar title."""
    records = {
        i: r
        for i, r in enumerate(sources, 1)
        if r.get("kind") == PUBMED and (r.get("key") or r.get("pmid"))
    }
    counts = Counter(pmid(r) for r in records.values())
    bad_dois, bad_ids = conflicting_ids(list(records.values()))
    ids = {
        pmid(r): i
        for i, r in records.items()
        if pmid(r) and counts[pmid(r)] == 1 and pmid(r) not in bad_ids and doi(r) not in bad_dois
    }
    pairs = []
    trials = defaultdict(list)
    corrected = defaultdict(list)
    followups = defaultdict(list)
    for uid, n in ids.items():
        record = records[n]
        if target := update_target(record):
            if (
                target != uid
                and target in ids
                and not records[ids[target]].get("publicationAlerts")
                and records[ids[target]].get("updatesPmid", uid) == uid
            ):
                pairs.append(dict(kind="update", sources=[n, ids[target]]))
        if acronym := corrected_original(record):
            corrected[acronym].append(n)
        if record.get("publicationAlerts"):
            continue
        title = record.get("title", "")
        if FOLLOW.search(title) and (match := ACRONYM.search(title)):
            followups[match[1]].append(n)
        mentions = {x.upper() for x in TRIAL_MENTION.findall(record.get("excerpt", ""))}
        if len(mentions) == 1:
            trials[mentions.pop()].append(n)
    for registration, numbers in trials.items():
        if len(numbers) > 1 and any(FOLLOW.search(records[i].get("title", "")) for i in numbers):
            pairs.append(dict(kind="registration", sources=numbers, registration=registration))
    for acronym, earlier in corrected.items():
        if len(earlier) == len(followups[acronym]) == 1:
            pairs.append(dict(kind="correction", sources=[*earlier, *followups[acronym]]))
    return pairs


def scope(text):
    if INTERACTION.search(text):
        return "Interaction mentioned"
    if SUBSET.search(text):
        return "Check subgroup or restricted analysis"
    if OVERALL.search(text):
        return "Overall population mentioned"
    return ""


def editions(sources):
    """Only reciprocal PubMed links identify editions for reuse across rounds."""
    for pair in links(sources):
        if pair["kind"] != "update":
            continue
        old, new = (sources[n - 1] for n in pair["sources"])
        if new.get("updatesPmid") == pmid(old):
            yield pair["sources"], dict(earlier=pmid(old), current=pmid(new), title=old["title"])


def prior_editions(sources, scope):
    """Never carry a flagged excerpt or an ambiguous publication identity."""
    return [
        edition
        for _, edition in editions(sources)
        if edition["title"] in scope["withheldTitles"]
        and any(pmid(p) == edition["current"] for p in scope["papers"])
    ]


def confirmed_editions(scope, sources):
    result = []
    for edition in scope.get("priorEditions", []):
        matches = [s for s in sources if s.get("kind") == PUBMED and pmid(s) == edition["current"]]
        if (
            len(matches) == 1
            and not matches[0].get("publicationAlerts")
            and (matches[0].get("updatesPmid") == edition["earlier"])
        ):
            result.append(edition)
    return result


def edition_status(scope, sources):
    """Bind a prior hold and its update by ID, without sharing historical findings."""
    return [
        dict(heldEarlierPmid=pair["earlier"], updatePmid=pair["current"], updateSource=n)
        for pair in confirmed_editions(scope, sources)
        for n, record in enumerate(sources, 1)
        if record.get("kind") == PUBMED
        and pmid(record) == pair["current"]
        and record.get("excerpt")
    ]


def case_passage(text):
    """One verbatim case-analysis passage, with an explicit measure and both bounds."""
    sentences = split_passages(text, comparisons=True)
    candidates = []
    for i, sentence in enumerate(sentences):
        if not re.match(r"(?:available|complete)[ -]case\b", sentence, re.I):
            continue
        passage = sentence
        if not statistical_support.trial_effects(statistical_support.normalize(sentence)):
            if i + 1 == len(sentences):
                continue
            passage += " " + sentences[i + 1]
        if (
            len(passage) > 900
            or passage not in text
            or re.search(
                r"…|sensitivity|subgroup|sub-group|interaction|post hoc|imput(?:ed|ation)|restricted|high[- ]dose|low[- ]dose",
                passage,
                re.I,
            )
        ):
            continue
        effects = list(
            statistical_support.comparison_effects(statistical_support.normalize(passage))
        )
        if len(effects) == 1 and effects[0][1]:
            candidates.append((effects[0][0][0], passage))
    return candidates[0] if len(candidates) == 1 else None


def edition_history(question, sources):
    """For inspection only. Keep historical text outside all model inputs and claims."""
    if not UPDATE.search(question) or not re.search(
        r"\b(?:available[ -]case|complete[ -]case|overall)\b", question, re.I
    ):
        return []
    result = []
    for numbers, _ in editions(sources):
        old, new = (sources[n - 1] for n in numbers)
        if not old.get("title") or old["title"] != new.get("title"):
            continue
        earlier = case_passage(old.get("excerpt", ""))
        current = case_passage(new.get("excerpt", ""))
        if earlier and current and earlier[0] == current[0]:
            result.append(dict(sources=numbers, excerpts=[earlier[1], current[1]]))
    return result


def annotate(findings, sources):
    if pairs := links(sources):
        findings["reportLinks"] = pairs
    for paper in findings["papers"]:
        labels = [scope(t) for t in paper["results"]]
        if any(labels):
            paper["scopeLabels"] = labels


def restricted(text):
    """A subgroup-only result cannot establish a population-wide effect."""
    return bool((SUBSET.search(text) or INTERACTION.search(text)) and not OVERALL.search(text))


def covers(request, evidence, sources):
    """Only downgrade an audit. A link or population keyword never establishes support."""
    refs = {p["source"] for p in evidence}
    if OVERALL.search(request):
        measured = [p for p in evidence if re.search(r"\d", p["text"])]
        if any(restricted(p["text"]) for p in measured):
            # A methods sentence with a sample size cannot rescue a subgroup result.
            if not any(
                not restricted(p["text"])
                and (
                    OVERALL.search(p["text"])
                    or re.search(r"\b(?:CI|confidence interval|HR|RR|OR)\b", p["text"])
                )
                for p in measured
            ):
                return False
    if FOLLOW.search(request) and re.search(
        r"\b(?:compare|same trial|replication)\b", request, re.I
    ):
        connected = [set(p["sources"]) for p in links(sources) if p["kind"] == "registration"]
        if any(group & refs for group in connected):
            return any(len(group & refs) >= 2 for group in connected)
    if UPDATE.search(request) and re.search(
        r"\b(?:compare|both|earlier|previous|changed?)\b", request, re.I
    ):
        pairs = [p for p in links(sources) if p["kind"] == "update"]
        if pairs and any(set(p["sources"]) & refs for p in pairs):
            return any(set(p["sources"]) <= refs for p in pairs)
    return True
