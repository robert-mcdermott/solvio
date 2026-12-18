import json

import httpx
import pytest

from benchmarks import conclusion_readers as checks
from solvio import corrections, evidence, named_studies, study_findings
from solvio.ncbi import NCBI
from solvio.outbound import AccessChanged
from solvio.search_http import PublicSearch
from solvio.sources import PUBMED

PAPER = dict(
    kind=PUBMED,
    key="PMID 32",
    title="Impact on sleep",
    type="Randomized Controlled Trial",
    excerpt="Results: Sleep improved by 10%.",
)
FLAGGED = dict(PAPER, publicationAlerts=[{"kind": "correction", "pmid": "99"}])


@pytest.mark.asyncio
async def test_targeted_recovery_keeps_original_ids_and_skips_abstentions(monkeypatch):
    sources = [
        dict(PAPER, type="Meta-Analysis"),
        PAPER,
        FLAGGED,
        dict(PAPER, excerpt="Sleep improved by one hour."),
        PAPER,
        PAPER,
        PAPER,
    ]

    async def model(prompt, messages, *, stage, **kw):
        data = json.loads(messages[0]["content"])
        if stage == "findings":
            assert "3" not in data["publications"]
            assert data["publications"]["2"] == {"type": PAPER["type"], "title": PAPER["title"]}
            yield '{"2":[null,[],null]}'
            return
        assert stage == "primary"
        assert list(data["papers"]) == ["4", "5"]
        valid = int(next(iter(data["papers"]["4"])))
        yield json.dumps({"4": [valid], "5": [valid]})

    monkeypatch.setattr(study_findings, "generate", model)
    result = await study_findings.extract("Does sleep improve?", sources, None)
    await study_findings.recover("Does sleep improve?", sources, None, result)
    assert result["recovery"] == {"attempted": [4, 5], "recovered": [4]}
    assert result["skipped"] == [1, 5, 6, 7]
    assert result["papers"] == [
        dict(source=2, results=[]),
        dict(source=4, results=[sources[3]["excerpt"]]),
    ]
    assert result["sectionCandidates"] == study_findings.section_candidates(
        sources, result["skipped"]
    )


@pytest.mark.asyncio
async def test_retry_rejects_bad_ids_and_does_not_hide_budget_failure(monkeypatch):
    async def malformed(*args, **kwargs):
        return {"2": [1]}

    result = {"skipped": [1], "papers": []}
    monkeypatch.setattr(study_findings.orchestrator, "ask", malformed)
    await study_findings.recover("Q", [PAPER], None, result)
    assert result["skipped"] == [1] and not result["recovery"]["recovered"]

    async def stop(*args, **kwargs):
        raise AccessChanged

    monkeypatch.setattr(study_findings.orchestrator, "ask", stop)
    with pytest.raises(AccessChanged):
        await study_findings.recover("Q", [PAPER], None, result)


def test_approval_and_id_scope():
    plan = {"sources": [PUBMED], "terms": ["sleep"], "orchestrated": True}
    assert evidence.preview_search(plan, {PUBMED: NCBI})[0]["correctionLimit"] == 3
    for other in (
        dict(plan, orchestrated=False),
        dict(plan, discovery={"review": True}),
        dict(plan, findingRef={}),
    ):
        assert "correctionLimit" not in evidence.preview_search(other, {PUBMED: NCBI})[0]
    assert not corrections.targets(
        [
            dict(FLAGGED, kind="other"),
            dict(
                FLAGGED,
                publicationAlerts=[*FLAGGED["publicationAlerts"], {"kind": "identifier_conflict"}],
            ),
        ]
    )
    assert (
        corrections.targets(
            [
                dict(PAPER, publicationAlerts=[{"kind": "correction", "pmid": v}])
                for v in ("32", "0", "foo", "27")
            ]
        )[0]["notice"]
        == "27"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply,back,status",
    [("99", "32", "excerpt"), ("99", "44", "unverified"), ("999", "32", "unavailable")],
)
async def test_corrections_require_reciprocal_link(monkeypatch, settings, reply, back, status):
    settings.SEARCH_SERVICES = {PUBMED: NCBI}
    calls = []

    async def send(self, request, **kwargs):
        calls.append(request)
        assert request.url.path.endswith("efetch.fcgi") and request.url.params["id"] == "99"
        data = f"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>{reply}</PMID>
<Article><ArticleTitle>Correction</ArticleTitle><Abstract><AbstractText>Updated labels.</AbstractText></Abstract></Article>
<CommentsCorrectionsList><CommentsCorrections RefType="ErratumFor"><PMID>{back}</PMID></CommentsCorrections></CommentsCorrectionsList>
</MedlineCitation></PubmedArticle></PubmedArticleSet>"""
        return httpx.Response(200, content=data.encode(), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    items = corrections.targets([FLAGGED, dict(PAPER, publicationAlerts=[{"kind": "correction"}])])
    found, missing = await corrections.check(items)
    assert len(calls) == 1 and missing["status"] == "unlinked" and found["status"] == status
    assert ("excerpt" in found) == (status == "excerpt")
    assert FLAGGED["publicationAlerts"]
    settings.SEARCH_SERVICES = {}
    with pytest.raises(AccessChanged):
        await corrections.check(items)
    for ids in ("1,2,3,4", "1,1", "2&term=1"):
        with pytest.raises(AccessChanged):
            await PublicSearch(None, PUBMED, NCBI, ids, linked=True).correction_records()


def test_named_trial_and_whole_answer_grading():
    case = json.loads(checks.QUESTIONS.read_text())[1]
    for question in case["questions"]:
        study = named_studies.identify(question)
        query = named_studies.query(PUBMED, NCBI, [study["topic"], study["name"]], study)
        assert "AND vitamin d AND fracture AND" in query
    uid = case["references"][1]
    r = {
        "question": "Effect?",
        "answer": "HR 0.94 (95% CI 0.84 to 1.06) [1].",
        "sources": [dict(PAPER, key="PMID " + uid, excerpt="HR 0·94 [95% CI 0·84-1·06]"), PAPER],
    }
    assert checks.inspect_round(r, uid, [uid])[1]
    for answer in (
        "HR 0.94 [1].",
        r["answer"].replace("[1]", "[2]"),
        r["answer"].replace("1.06", "1.08"),
    ):
        assert not checks.inspect_round(dict(r, answer=answer), uid, [uid])[1]
    good = dict.fromkeys(checks.AXES, "pass")
    values = dict.fromkeys(case["references"], True)
    assert checks.score(values, [good, good])["passed"]
    assert not checks.score(values, [good, dict(good, comparison="fail")])["passed"]
    assert not checks.score(values, [])["passed"]
    assert not checks.score({uid: True}, [good, good])["passed"]


@pytest.mark.asyncio
async def test_incomplete_readers_and_wrong_source_do_not_pass(monkeypatch):
    async def incomplete(*args, **kw):
        return {"numbers": "pass"}

    monkeypatch.setattr(checks.orchestrator, "ask", incomplete)
    assert set((await checks.judge([], None)).values()) == {"unavailable"}
    uid = "36214590"
    text = checks.EXPECTED[uid]
    row = {"source": 1, "results": [text]}
    paper = dict(PAPER, key="PMID " + uid, excerpt=text)
    result = {"plan": {"studyFindings": {"papers": [row]}}, "sources": [paper]}
    assert checks.selected_interval(result, uid)
    row["results"] = [text.replace("0.90", "0.89")]
    assert not checks.selected_interval(result, uid)


def test_interval_must_survive_report_review_in_its_own_statement():
    from solvio import investigation_report

    uid = "36214590"
    text = checks.EXPECTED[uid]
    source = dict(PAPER, key="PMID " + uid, excerpt=text)
    statement = text + " [1]."
    check = dict(claim=statement, source=1, verdict="support", quote=text)
    r = dict(
        question="Effect?",
        plan={"claimVersion": 3},
        searches=[],
        answer=statement,
        sources=[source],
        assessments=[{"checks": [check]}],
    )
    entries, (local,) = investigation_report.index_sources([r])
    assert checks.accepted_interval(r, uid, entries, local)
    r["plan"]["secondReading"] = {"holdLead": True}
    assert checks.inspect_round(r, uid, [uid])[1]
    assert not checks.accepted_interval(r, uid, entries, local)
    r["plan"].pop("secondReading")
    entries[0]["flags"].add("identifier conflict")
    assert not checks.accepted_interval(r, uid, entries, local)
