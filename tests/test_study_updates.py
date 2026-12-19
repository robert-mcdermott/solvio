"""Only direct, uniquely identified publication relationships travel to the answer."""

import json
from types import SimpleNamespace

import pytest

from solvio import (
    abstract_batches,
    evidence,
    orchestrator,
    study_findings,
    study_updates,
    topic_screen,
)
from solvio.sources import PUBMED

OLD = dict(
    kind=PUBMED,
    key="PMID 21",
    title="An older review",
    excerpt="Historical evidence.",
    publicationAlerts=[dict(kind="update", pmid="22")],
)
NEW = dict(kind=PUBMED, key="PMID 22", title="A later review", excerpt="Updated evidence.")
BASE = dict(
    kind=PUBMED,
    key="PMID 23",
    title="A randomized trial",
    excerpt="Trial registration NCT12345678.",
)
FOLLOW = dict(
    kind=PUBMED, key="PMID 24", title="Five-year follow-up", excerpt="Registered with NCT12345678."
)
SUBGROUP = "In the subgroup of older adults the RR was 0.65 (95% CI 0.50 to 0.90)."
OVERALL = "The overall RR was 0.95 (95% CI 0.85 to 1.05)."


def test_publication_history_preserves_local_order_and_direction():
    assert study_updates.links([NEW, OLD, BASE, FOLLOW]) == [
        dict(kind="update", sources=[2, 1]),
        dict(kind="registration", sources=[3, 4], registration="NCT12345678"),
    ]


@pytest.mark.parametrize(
    "records",
    [
        [OLD, OLD, NEW],
        [OLD, dict(NEW, publicationAlerts=[dict(kind="correction")])],
        [dict(OLD, publicationAlerts=[*OLD["publicationAlerts"], dict(kind="concern")]), NEW],
        [dict(OLD, doi="10.1234/a"), dict(NEW, doi="10.1234/a")],
        [dict(OLD, publicationAlerts=[dict(kind="update")]), NEW],
        [dict(OLD, publicationAlerts=[dict(kind="update", pmid="21")]), NEW],
        [BASE, dict(FOLLOW, excerpt="NCT12345678 and NCT12345679.")],
        [BASE, dict(FOLLOW, title="A randomized trial")],
        [BASE, dict(FOLLOW, publicationAlerts=[dict(kind="identifier_conflict")])],
    ],
)
def test_do_not_infer_lineage_from_similarity_or_ambiguous_records(records):
    assert not study_updates.links(records)


def finish(question, rows, prior=None, ratings=None):
    pool, index = topic_screen.rank(rows, ["trial"])
    trace = dict(
        kind=PUBMED,
        count=len(rows),
        topicScreen=index,
        _pool=pool,
        _batches=[
            [dict(fit=fit, signal="difference") for fit in (ratings or ["direct"] * len(rows))]
        ],
        _predecessors=prior or [],
    )
    chosen = abstract_batches.finish(trace, pool, question)
    assert "_predecessors" not in trace
    return chosen


def test_update_and_followup_screening_preserve_both_sides_only_when_requested():
    assert finish("Compare the updated review", [NEW], [OLD]) == [NEW, OLD]
    assert finish("What did the review report?", [NEW], [OLD]) == [NEW]
    assert finish("Compare the follow-up", [BASE, FOLLOW]) == [BASE, FOLLOW]
    assert finish("Find independent studies", [BASE, FOLLOW]) == [BASE]
    assert finish("Compare the follow-up", [BASE, FOLLOW], ratings=["direct", "unrelated"]) == [
        BASE
    ]


def test_reread_for_missing_overall_result_despite_subgroup_interval():
    parts = {1: {1: SUBGROUP, 2: OVERALL}}
    question = "What was the overall risk ratio in this randomized trial?"
    assert study_findings.comparison_gaps(
        question, [BASE], parts, {1: {"results": [SUBGROUP]}}
    ) == {1: {OVERALL}}
    assert not study_findings.comparison_gaps(question, [BASE], parts, {1: {"results": [OVERALL]}})
    findings = {"papers": [dict(source=1, results=[OVERALL, SUBGROUP])]}
    study_updates.annotate(findings, [BASE])
    assert findings["papers"][0]["scopeLabels"] == [
        "Overall population mentioned",
        "Check subgroup or restricted analysis",
    ]


def test_overall_and_update_requests_cannot_close_on_a_substitute():
    sources = [NEW, OLD, BASE]
    sub = dict(source=1, text=SUBGROUP)
    other = dict(source=3, text="A different trial enrolled 900 participants.")
    assert not study_updates.covers("What was the overall effect?", [sub, other], sources)
    assert study_updates.covers("What was the subgroup effect?", [sub], sources)
    assert not study_updates.covers(
        "Compare the earlier and updated reviews", [sub, other], sources
    )


def test_long_abstract_keeps_complete_intro_and_results_with_disclosed_gap():
    text = "Background: Sleep study. Methods: " + "Design. " * 560 + "Main results: " + OVERALL
    excerpt = evidence.abstract_excerpt(text)
    assert len(excerpt) <= 3501 and " … " in excerpt
    assert excerpt.endswith("Main results: " + OVERALL)
    assert evidence.abstract_excerpt(OVERALL) == OVERALL


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "draft, valid",
    [
        ({"topic": "sleep", "focus": "exercise"}, True),
        ({"topic": "sleep", "focus": "sleep"}, False),
        ({"topic": "sleep", "focus": "heart OR exercise"}, False),
        ({"topic": "sleep", "focus": "NCT12345678"}, False),
        ({"topic": "", "focus": ""}, False),
        ({"topic": "sleep", "focus": "exercise", "extra": "x"}, False),
    ],
)
async def test_structured_seed_keeps_review_and_validation(monkeypatch, draft, valid):
    route = SimpleNamespace(
        provider="anthropic", model="claude-haiku-5-5", base_url="https://api.anthropic.com/v1"
    )

    async def model(prompt, messages, **kwargs):
        assert kwargs["response_schema"] == orchestrator.SEED_SCHEMA
        assert kwargs["stage"] == "planning"
        yield json.dumps(draft)

    monkeypatch.setattr(orchestrator, "generate", model)
    proposal = await orchestrator.propose(
        "Compare sleep outcomes", {PUBMED: "test"}, route, {"limit": 2}
    )
    assert bool(proposal) is valid
    if valid:
        assert proposal["steps"][0]["terms"] == ["sleep", "exercise"]
        assert "checkpoint" not in proposal


def test_followup_comparison_cannot_use_unrelated_trial_or_misread_endpoint():
    request = "Compare the original trial to its five-year follow-up."
    sources = [BASE, FOLLOW, NEW]
    one = dict(source=1, text=OVERALL)
    assert not study_updates.covers(request, [one, dict(source=3, text=OVERALL)], sources)
    assert study_updates.covers(request, [one, dict(source=2, text=OVERALL)], sources)
    assert not study_updates.OVERALL.search("Subgroup analysis of overall survival")


def test_screen_preserves_exact_predecessor_of_already_retained_review():
    current = dict(NEW, updatesPmid="21")
    trace = dict(
        kind=PUBMED, count=2, topicScreen=[], _pool=[BASE], _batches=[None], _predecessors=[OLD]
    )
    results = abstract_batches.finish(
        trace, [BASE], "Find the earlier Cochrane review", earlier=[current]
    )
    assert results == [BASE, OLD]
    assert study_updates.links([OLD, dict(NEW, updatesPmid="44")]) == []
    assert study_updates.links([dict(kind=PUBMED)]) == []


def test_correction_pair_is_for_manual_review_only():
    prior = dict(
        BASE,
        title="SLEEP Randomized Clinical Trial",
        publicationAlerts=[dict(kind="correction", pmid="115")],
    )
    later = dict(FOLLOW, title="Long-term follow-up of the SLEEP Randomized Clinical Trial")
    selected = finish("What was the original randomized trial result?", [later], [prior])
    assert selected == [later, prior]
    assert study_updates.links(selected) == [dict(kind="correction", sources=[2, 1])]
    from solvio import conclusion_check, corrections

    assert list(conclusion_check.packet("Result?", selected)["papers"]) == [1]
    assert corrections.targets(selected) == [dict(source=2, pmid="23", notice="115")]
    different = dict(prior, title="OTHER Randomized Clinical Trial")
    assert finish("Compare this trial follow-up", [later], [different]) == [later]


@pytest.mark.parametrize(
    "link, expected",
    [
        ({"type": "UpdateOf", "source": "MED", "id": "21"}, "21"),
        ({"type": "UpdateOf", "source": "PMC", "id": "21"}, None),
        ({"type": "UpdateOf", "source": "MED", "id": "22"}, None),
        ({"type": "UpdateOf", "source": "MED", "id": "21 OR 22"}, None),
        ({"type": "Cites", "source": "MED", "id": "21"}, None),
    ],
)
def test_only_direct_updates_are_recorded(link, expected):
    row = dict(
        pmid="22",
        title="New review",
        abstractText="Summary.",
        commentCorrectionList={"commentCorrection": [link]},
    )
    assert evidence.publication(row).get("updatesPmid") == expected


def test_distinctive_corrected_trial_is_held_even_without_followup():
    question = "In the randomized trial of walking therapy versus early surgery for ankle pain, what improved?"
    prior = dict(
        BASE,
        title="Walking therapy versus early surgery for ankle pain: REST Randomized Clinical Trial",
        publicationAlerts=[dict(kind="correction", pmid="115")],
    )
    assert finish(question, [NEW], [prior]) == [NEW, prior]
    assert finish("What happened in the randomized trial?", [NEW], [prior]) == [NEW]
    assert finish(question, [NEW], [prior, dict(prior, key="PMID 40")]) == [NEW]
    assert finish(question, [NEW], [dict(prior, publicationAlerts=[dict(kind="concern")])]) == [NEW]


def test_historical_case_excerpts_require_reciprocal_links_and_exact_result_passages():
    historical = "Available case results reflect participants with endpoint data. " + OVERALL
    current = historical.replace("Available", "Complete")
    earlier = dict(OLD, excerpt=historical)
    later = dict(NEW, excerpt=current, title=OLD["title"], updatesPmid="21")
    question = "What was the overall effect in the earlier review?"
    actual = study_updates.edition_history(question, [later, earlier])
    assert actual == [dict(sources=[2, 1], excerpts=[historical, current])]
    assert not study_updates.edition_history("What were the findings?", [later, earlier])
    for other in (
        dict(later, updatesPmid=None),
        dict(later, title="Another outcome"),
        dict(later, excerpt="Complete case results. " + SUBGROUP),
        dict(later, excerpt=current + " " + current),
        dict(later, excerpt=current.replace("RR", "HR")),
        dict(later, publicationAlerts=[dict(kind="correction")]),
    ):
        assert not study_updates.edition_history(question, [other, earlier])
    scope = dict(papers=[later], withheldTitles=[earlier["title"]])
    scope["priorEditions"] = study_updates.prior_editions([later, earlier], scope)
    assert study_updates.confirmed_editions(scope, [later]) == [
        dict(earlier="21", current="22", title=OLD["title"])
    ]
    assert not study_updates.confirmed_editions(scope, [dict(later, updatesPmid="99")])
    assert not study_updates.confirmed_editions(
        scope, [dict(later, publicationAlerts=[dict(kind="correction")])]
    )


def test_exclude_commentary_from_original_result_and_preserve_numbering():
    from solvio import agent, conclusion_check, review

    question = "What was the overall effect in the updated Cochrane review?"
    comment = dict(
        BASE, type="Journal Article, Comment", excerpt="Commentary quotes an old result."
    )
    sources = [comment, OLD, dict(NEW, excerpt=OVERALL)]
    turn = SimpleNamespace(
        question=question,
        mode="investigation",
        project_context=None,
        attachment=None,
        sources=sources,
        searches=[],
        answer="The overall result was favorable [1].",
        plan={"adaptive": True, "verifyDiscovery": True, "orchestrated": True},
    )
    raw = conclusion_check.packet(question, sources, comparisons=True)
    filtered = conclusion_check.result_packet(question, sources)
    assert filtered["papers"] == {3: raw["papers"][3]}
    assert review.review_inputs(turn)[-1] == {}
    payload = json.loads(agent.dialogue(turn, [])[0]["content"])
    assert "Commentary" in payload["records"][0]["evidenceStatus"]
    assert "withheld" in payload["records"][1]["evidenceStatus"]
    assert all("excerpt" not in r for r in payload["records"][:2])
    assert payload["records"][2]["excerpt"] == OVERALL
    assert comment["excerpt"] and OLD["excerpt"]
    requested = "What did the commentary on the Cochrane review claim?"
    assert conclusion_check.result_packet(requested, sources)["papers"] == raw["papers"]


HIGH = "For the high dose studies the RR was 0.71 (95% CI 0.51 to 0.93)."
LOW = "For the low dose studies the RR was 0.85 (95% CI 0.68 to 1.11)."
INTERACTION = "The interaction P value for high dose versus low dose was 0.02."


@pytest.mark.asyncio
async def test_missing_dose_revisits_the_original_review_and_restores_the_interval(monkeypatch):
    question = "What did the systematic review find overall and for high and low dose subgroups?"
    paper = dict(NEW, type="Systematic Review", excerpt=" ".join([OVERALL, HIGH, LOW, INTERACTION]))
    findings = {"papers": [{"source": 1, "results": [OVERALL, HIGH]}], "skipped": []}

    async def select(prompt, data, *args, **kwargs):
        candidates = data["missingResultCandidates"][1]
        assert [data["papers"][1][i] for i in candidates] == [LOW, INTERACTION]
        return {"1": [candidates[0]]}

    monkeypatch.setattr(orchestrator, "ask", select)
    await study_findings.recover(question, [paper], None, findings, comparisons=True)
    assert findings["papers"][0]["results"] == [OVERALL, HIGH, LOW]
    assert findings["recovery"]["recovered"] == [1]


def test_paired_dose_check_needs_two_results_from_one_source():
    from solvio import research_questions

    request = "How do high and low dose results differ?"
    for n, second, status in [
        (1, INTERACTION, "partial"),
        (2, LOW, "partial"),
        (1, LOW.replace("RR", "HR"), "partial"),
        (1, LOW.replace("0.68", "0.95"), "partial"),
        (1, LOW, "answered"),
    ]:
        rows = []
        checks = []
        for source, text in [(1, HIGH), (n, second)]:
            rows.append(
                dict(
                    statement=text,
                    citations=[source],
                    opposing=[],
                    supporting=[dict(source=source, text=text)],
                )
            )
            checks.append(dict(source=source, claim=text, verdict="support", quote=text))
        audit = dict(claims=rows, scopeCheck=True, pairedDoseCheck=True)
        response = research_questions.bind(
            {"1": request}, {"1": ["answered", [1, 2]]}, audit, checks, [BASE, NEW]
        )
        assert response[0]["status"] == status
