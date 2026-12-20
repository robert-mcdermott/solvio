"""Bind a browser comparison to saved calculations without collecting gene rows."""

from uuid import UUID

from pydantic import Field, StrictBool

from .analysis_records import AnalysisRecord, Digest
from .chat_figures import BinCount, Data, Volcano
from .genomic_evidence import reference


class Input(Data):
    turn: UUID
    output: Digest


class Topic(Data):
    id: str = Field(pattern=r"^R-HSA-[0-9]{1,12}$")
    passing: list[StrictBool] = Field(min_length=2, max_length=4)
    shared: BinCount
    mixed: BinCount


class Comparison(Data):
    inputs: list[Input] = Field(min_length=2, max_length=4)
    tested: BinCount
    shared: BinCount
    mixed: BinCount
    background: BinCount
    topics: list[Topic] = Field(min_length=1, max_length=3)


def validate_topics(data, figures, sets):
    labels = {name.split(" · ")[0]: (name, members) for name, _, members in sets}
    if len({t.id for t in data.topics}) != len(data.topics):
        raise ValueError
    rows = []
    for i, topic in enumerate(data.topics):
        name, members = labels.get(topic.id, (None, ()))
        if (
            not name
            or len(topic.passing) != len(figures)
            or not (any(topic.passing) or topic.mixed)
            or topic.mixed > min(topic.shared, data.mixed)
            or topic.shared - topic.mixed > data.shared - data.mixed
            or topic.shared > min(len(members), data.background)
        ):
            raise ValueError
        estimates = []
        for j, (figure, passed) in enumerate(zip(figures, topic.passing, strict=True), 1):
            summary = figure.pathways
            if topic.shared > summary.hits:
                raise ValueError
            saved = next((r for r in summary.rows if r.name == name), None)
            if saved:
                if passed != (saved.q <= 0.05) or topic.shared > saved.overlap:
                    raise ValueError
                q = f"{saved.q:.4g}"
                if float(q) == 0.05 and saved.q != 0.05:
                    q = str(saved.q)
                estimates.append(f"C{j} · {saved.overlap}/{saved.size} hits, BH adjusted p = {q}")
            elif (passed and summary.rows[-1].q > 0.05) or (
                len(summary.rows) < 8 and (passed or topic.shared)
            ):
                # Missing from an exhaustive list of nonzero overlaps, or below
                # the retained BH threshold by monotonicity.
                raise ValueError
        passed = [f"C{j}" for j, flag in enumerate(topic.passing, 1) if flag]
        rows.append(
            dict(
                index=i,
                label=name,
                detail=(
                    "Pathway BH ≤ 0.05 in "
                    + (", ".join(passed) or "no cohort")
                    + f". Shared gene hits in this set · {topic.shared}. Mixed signs · {topic.mixed}."
                    + (" " + ". ".join(estimates) + "." if estimates else "")
                    + (
                        " Exact estimates are shown only for retained rows."
                        if len(estimates) < len(figures)
                        else ""
                    )
                ),
            )
        )
    return rows


def resolve(thread, project, data, *, reconcile=True):
    ids = [item.turn for item in data.inputs]
    turns = thread.turns.filter(
        pk__in=ids, project_origin=project, mode="chat", status="complete", plan__savedAnalysis=True
    ).in_bulk()
    if len(turns) != len(ids):
        raise ValueError
    library, sets = reference("pathways")
    figures, fingerprints, designs = [], [], set()
    for item in data.inputs:
        turn = turns[item.turn]
        saved = turn.attachment or {}
        if (
            saved.get("chart", {}).get("synthetic") is not False
            or "pipelineResult" in saved
            or {"recoveredRef", "analysisRef", "pipelineReview"} & turn.plan.keys()
        ):
            raise ValueError
        run = AnalysisRecord.model_validate(saved.get("run"))
        f = Volcano.model_validate(saved.get("figure"))
        s = run.settings
        if (
            run.output != item.output
            or s.kind != "expression"
            or not f.pathways
            or f.pathways.library.model_dump() != library
            or (
                s.plan.contrast,
                s.plan.baseline,
                s.plan.correction,
                s.filters.alpha,
                s.filters.minimum,
            )
            != (f.contrast, f.baseline, f.correction, f.alpha, f.minimum)
        ):
            raise ValueError
        designs.add((s.plan.method, f.contrast, f.baseline, f.correction, f.alpha, f.minimum))
        fingerprints.append(run.input)
        figures.append(f)
    if (
        len(designs) != 1
        or len(set(fingerprints)) != len(ids)
        or not data.mixed <= data.shared <= data.tested
        or data.background > data.tested
        or any(
            data.tested > f.pathways.tested
            or data.shared > f.pathways.totalHits
            or data.background > f.pathways.background
            for f in figures
        )
    ):
        raise ValueError
    topics = validate_topics(data, figures, sets)
    method, contrast, baseline, correction, alpha, minimum = designs.pop()
    results = (
        f"For {contrast} vs {baseline}, {data.tested:,} genes were tested in {len(ids)} cohorts. "
        f"{data.shared} passed {correction} adjusted p ≤ {alpha:g} and nonzero |log₂ fold change| ≥ {minimum:g} in every cohort. "
        f"Of those, {data.shared - data.mixed} had consistent signs and {data.mixed} had opposite signs across cohorts. "
        f"The {library['source']} analyses shared {data.background:,} mapped genes."
    )
    discussion = []
    if not data.shared:
        discussion.append(
            "No gene passed both cutoffs in every cohort, so direction agreement among shared hits cannot be assessed."
        )
    elif not data.mixed:
        discussion.append(
            "All shared hits had consistent signs. This comparison excludes genes below either cutoff in any cohort."
        )
    if data.mixed:
        discussion.append(
            "Opposite signs among shared hits warrant checking contrast coding, sample composition and measurement platforms before proposing biological explanations."
        )
    split = [t for t in data.topics if 0 < sum(t.passing) < len(ids)]
    if split:
        if all(t.shared and not t.mixed for t in split):
            discussion.append(
                "Even where enrichment crossed the threshold in only some cohorts, the shared gene hits had consistent signs."
            )
        else:
            discussion.append("Some pathways passed the cutoff in only a subset of cohorts.")
        discussion.append(
            "Differences in precision or gene coverage can change threshold calls. A between-cohort effect difference requires a separate test."
        )
    if any(all(t.passing) for t in data.topics):
        discussion.append(
            "Shared enrichment is descriptive. Check which genes overlap and whether cohorts share samples before inferring replication."
        )
    if any(f.pathways.background != data.background for f in figures):
        discussion.append(
            "The mapped gene backgrounds differ. Recheck enrichment on a common background."
        )
    if method == "import":
        discussion.append(
            "Confirm that the original models used comparable preprocessing and covariates."
        )
    discussion.append(
        "Enrichment pools both directions and cannot establish pathway activity or causality."
    )
    return {
        "turn": str(ids[0]),
        "index": 0,
        "kind": "pathway",
        "cohort": data.model_dump(mode="json"),
        "cohortReport": dict(
            results=results,
            discussion=" ".join(discussion),
            inputs=[x[:8] for x in fingerprints],
            topics=topics,
            **(
                {
                    "comparisons": [
                        dict(shared=t.shared, mixed=t.mixed, passing=t.passing) for t in data.topics
                    ]
                }
                if reconcile
                else {}
            ),
        ),
        "observation": dict(
            analysis="Expression cohorts",
            label=topics[0]["label"],
            detail=results + " " + topics[0]["detail"],
        ),
        **({"pathwaySet": topics} if len(topics) > 1 else {}),
    }
