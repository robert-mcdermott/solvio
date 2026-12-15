"""Private reviews of saved exact registry lookups, independent of model claims."""

import re
from typing import Literal

from django.db import IntegrityError, transaction
from django.db.models import F, Window
from django.db.models.functions import RowNumber
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .access import body, error, owned, scope
from .audit import record
from .cohort_reviews import digest
from .db_scope import bind_workspace
from .evidence import TRIAL_FOCUS, trial_link
from .models import Conversation, TrialAssessment, Turn
from .sources import TRIALS
from .study_passages import split_passages

PRIMARY = re.compile(
    r"\b(?:co[- ]?)?primary (?:efficacy |safety |study |composite )?(?:outcomes?|end[ -]?points?|measures?)\b",
    re.I,
)
TIME = re.compile(r"\b(?:hours?|days?|weeks?|months?|years?)\b", re.I)
FOLLOW_UP = re.compile(r"\b(?:follow[ -]?up|followed|median|observation period)\b", re.I)


def paper_snapshot(number, source):
    """Keep the original passage indices and defaults in the saved review fingerprint."""
    passages = split_passages(source["excerpt"])
    primary = [i for i, p in enumerate(passages, 1) if PRIMARY.search(p)]
    measure = primary[0] if len(primary) == 1 else None
    window = None
    if measure and TIME.search(passages[measure - 1]):
        window = measure
    else:
        follow = [i for i, p in enumerate(passages, 1) if FOLLOW_UP.search(p) and TIME.search(p)]
        if len(follow) == 1:
            window = follow[0]
    return {"number": number, "passages": passages, "primary": measure, "window": window}


MISSING_MEASURE = re.compile(
    r"^\s+(?:"
    r"(?:(?:was|were|is|are) )?(?:not (?:explicitly )?|never )(?:pre[- ]?)?"
    r"(?:specified|defined|reported|identified|stated|provided|described)|"
    r"(?:was|were|is|are) (?:unspecified|undefined|unavailable)"
    r")\b",
    re.I,
)
NEXT_VISIT = re.compile(
    r"^(?:It|This (?:outcome|endpoint|measure)) was (?:assessed|measured|evaluated|recorded) "
    r"at (?:day|week|month|year) [1-9]\d*\b",
    re.I,
)


EVENT_COUNT = re.compile(r"^\s+occurred in\s+\d", re.I)
OBSERVATION_TIME = re.compile(
    r"\b(?:follow[ -]?up|followed for|observation period|over a median of)\b", re.I
)


def suggested_fields(passages):
    """Separate endpoint definitions and observation time from reported event counts."""
    definitions, follow = [], []
    for i, sentence in enumerate(passages, 1):
        labels = list(PRIMARY.finditer(sentence))
        if labels and not (len(labels) == 1 and EVENT_COUNT.match(sentence[labels[0].end() :])):
            definitions.append(i)
        if TIME.search(sentence) and OBSERVATION_TIME.search(sentence):
            follow.append(i)
    primary = definitions[0] if len(definitions) == 1 else None
    window = follow[0] if len(follow) == 1 else None
    if primary and TIME.search(passages[primary - 1]):
        window = primary
    return primary, window


def suggest(paper):
    """Refine defaults without changing the version of previously reviewed evidence."""
    passages = paper["passages"]
    primary, window = suggested_fields(passages)
    paper = {**paper, "primary": primary, "window": window}
    if not primary:
        return paper
    sentence = passages[primary - 1]
    label = PRIMARY.search(sentence)
    if re.search(r"\bno (?:single )?$", sentence[: label.start()], re.I) or MISSING_MEASURE.match(
        sentence[label.end() :]
    ):
        return {**paper, "primary": None, "window": None}
    if (
        paper["window"] != primary
        and primary < len(passages)
        and not re.search(r"\b(?:secondary|other|exploratory|and|or|multiple)\b", sentence, re.I)
        and len(PRIMARY.findall(sentence)) == 1
        and NEXT_VISIT.match(passages[primary])
    ):
        return {**paper, "window": primary + 1}
    return paper


def comparison(plan, sources, searches):
    link = plan.get("registration")
    if (
        not link
        or plan.get("checkpoint") != "approved"
        or not (plan.get("traceTrial") or plan.get("multiStep"))
    ):
        return None
    registry = next(
        (n for n, r in enumerate(sources, 1) if r["kind"] == TRIALS and r["key"] == link["id"]),
        None,
    )
    if not registry or not any(
        row.get("focus") == TRIAL_FOCUS and registry in row.get("citations", []) for row in searches
    ):
        return None
    papers = []
    for n in link["citations"]:
        if not 1 <= n <= len(sources):
            return None
        source = sources[n - 1]
        candidate, _ = trial_link([source])
        if (
            not candidate
            or candidate["id"] != link["id"]
            or link.get("paperKey", source["key"]) != source["key"]
        ):
            return None
        papers.append(paper_snapshot(n, source))
    if not papers:
        return None
    version = digest(
        [link, sources[registry - 1], [sources[n - 1] for n in link["citations"]], papers]
    )
    return {
        "registry": registry,
        "papers": [suggest(paper) for paper in papers],
        "version": version,
        "reviews": [],
    }


def attach(turns):
    """Build the same evidence view on chat reload and terminal stream events."""
    active = {}
    for turn in turns:
        if turn["status"] != "complete" or not turn["plan"].get("registration"):
            continue
        data = comparison(turn["plan"], turn["sources"], turn["searches"])
        if data:
            turn["trialComparison"] = active[turn["id"]] = data
    if not active:
        return
    reviews = (
        TrialAssessment.objects.filter(turn_id__in=active)
        .annotate(
            rank=Window(
                RowNumber(),
                partition_by=["turn_id", "paper", "endpoint"],
                order_by=F("revision").desc(),
            )
        )
        .filter(rank__lte=5)
        .order_by("paper", "endpoint", "-revision")
    )
    for row in reviews:
        if row.version == active[row.turn_id]["version"]:
            active[row.turn_id]["reviews"].append(serialize(row))


def serialize(row):
    return dict(
        row.assessment,
        paper=row.paper,
        endpoint=row.endpoint,
        revision=row.revision,
        created=row.created.isoformat(),
    )


Verdict = Literal["consistent", "different", "unclear"]


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    revision: StrictInt = Field(ge=0)
    paper: StrictInt = Field(ge=1)
    endpoint: StrictInt = Field(ge=1, le=4)
    study: Literal["same", "different", "uncertain"]
    measure: Verdict
    timing: Verdict
    primary: StrictInt | None
    window: StrictInt | None
    rationale: str = Field(min_length=1, max_length=500)


def validate(data, snapshot, registry):
    paper = next((p for p in snapshot["papers"] if p["number"] == data.paper), None)
    endpoints = registry.get("primaryOutcomes") or [{}]
    if not paper or data.endpoint > len(endpoints):
        raise ValueError
    endpoint = endpoints[data.endpoint - 1]
    for number, verdict, key in (
        (data.primary, data.measure, "measure"),
        (data.window, data.timing, "timeFrame"),
    ):
        if number is not None and not 1 <= number <= len(paper["passages"]):
            raise ValueError
        if verdict != "unclear" and (
            data.study != "same" or number is None or not endpoint.get(key)
        ):
            raise ValueError


@require_POST
@transaction.atomic
def save(request, pk):
    lab = scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    # A completed turn is immutable under the restricted web role. Lock its chat.
    thread = get_object_or_404(
        owned(request).select_for_update(), pk=Turn.objects.filter(pk=pk).values("thread_id")[:1]
    )
    turn = get_object_or_404(thread.turns, pk=pk, status="complete", mode="investigation")
    snapshot = comparison(turn.plan, turn.sources, turn.searches)
    if not snapshot:
        return error("No exact trial comparison is available.", 409)
    try:
        data = Review.model_validate(body(request))
        validate(data, snapshot, turn.sources[snapshot["registry"] - 1])
    except ValueError:
        return error("Select a saved passage for each comparison and explain your assessment.")
    conflict = "The comparison changed. Reload the chat before saving another review."
    latest = (
        turn.trial_assessments.filter(paper=data.paper, endpoint=data.endpoint)
        .order_by("-revision")
        .first()
    )
    if (
        data.version != snapshot["version"]
        or data.revision != (latest.revision if latest else 0)
        or (latest and latest.version != data.version)
    ):
        return error(conflict, 409)
    try:
        with transaction.atomic():
            row = turn.trial_assessments.create(
                paper=data.paper,
                endpoint=data.endpoint,
                version=data.version,
                revision=data.revision + 1,
                assessment=data.model_dump(exclude={"paper", "endpoint", "version", "revision"}),
            )
    except IntegrityError:
        return error(conflict, 409)
    Conversation.objects.filter(pk=turn.thread_id).update(updated=timezone.now())
    record(lab, request.user, "Trial comparison reviewed", run=str(pk), revision=row.revision)
    return JsonResponse(serialize(row), headers={"Cache-Control": "no-store"})
