import json

import httpx
import pytest

from benchmarks import conclusion_readers as checks
from solvio import corrections, evidence, named_studies, study_findings
from solvio.ncbi import NCBI
from solvio.outbound import AccessChanged
from solvio.search_http import EUROPE, PublicSearch
from solvio.sources import PMC, PUBMED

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


def test_prevention_comparison_distinguishes_transcription_from_evidence():
    cases = json.loads(checks.PREVENTION.read_text())
    assert set(checks.PREVENTION_KEY) == {uid for case in cases for uid in case["references"]}
    first, second = cases[1]["references"]
    estimate = checks.PREVENTION_EXPECTED[second]
    source = dict(PAPER, key="PMID " + second, excerpt=estimate)
    r = {"question": "Compare", "answer": estimate + " [1].", "sources": [source, PAPER]}
    assert checks.printed_intervals(r, [second]) == [second]
    assert checks.inspect_round(r, second, [second])[1]
    source["publicationAlerts"] = [{"kind": "correction"}]
    assert checks.printed_intervals(r, [second]) == [second]
    assert not checks.inspect_round(r, second, [second])[1]
    for answer in (
        estimate.replace("99%", "95%") + " [1].",
        estimate + " [1, 2].",
        estimate + " [1][2].",
        estimate + " [2].",
        estimate + ".",
        checks.PREVENTION_EXPECTED[first] + " [1].",
    ):
        assert not checks.printed_intervals(dict(r, answer=answer), [first, second])
    good = dict.fromkeys(checks.AXES, "pass")
    values = {first: True, second: True}
    assert checks.score(values, [good, good], final=values)["passed"]
    assert not checks.score(values, [good, good], final={first: True, second: False})["passed"]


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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "archive,back,identifier,status,requests",
    [
        (False, 32, 45, "metadata", 1),
        (True, 32, 45, "excerpt", 2),
        (True, 33, 45, "unverified", 1),
        (True, 32, 46, "metadata", 2),
    ],
)
async def test_correction_archive_only_follows_authorized_verified_notice(
    monkeypatch, settings, archive, back, identifier, status, requests
):
    settings.SEARCH_SERVICES = {PUBMED: NCBI, PMC: EUROPE}
    plan = dict(
        orchestrated=True,
        sources=[PUBMED],
        terms=["sleep"],
        discovery={"databases": [PUBMED, PMC] if archive else [PUBMED]},
    )
    scope = evidence.preview_search(plan, settings.SEARCH_SERVICES)[0]
    assert scope.get("correctionArchive", 0) == (3 if archive else 0)
    calls = []

    async def send(self, request, **kwargs):
        calls.append(request)
        if len(calls) == 1:
            assert request.url.params["id"] == "99"
            data = f"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>99</PMID>
<Article><ArticleTitle>Correction</ArticleTitle></Article>
<CommentsCorrectionsList><CommentsCorrections RefType="ErratumFor"><PMID>{back}</PMID></CommentsCorrections></CommentsCorrectionsList>
</MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC45</ArticleId>
<ArticleId IdType="doi">10.1234/notice</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""
        else:
            assert request.url.params["db"] == "pmc" and request.url.params["id"] == "45"
            assert request.url.host == "eutils.ncbi.nlm.nih.gov"
            data = f"""<pmc-articleset><article article-type="correction"><front><article-meta>
<article-id pub-id-type="pmid">99</article-id><article-id pub-id-type="pmc">{identifier}</article-id>
</article-meta></front><body><p>Updated <italic>units</italic>.</p></body><back><p>Ignore this.</p></back></article></pmc-articleset>"""
        return httpx.Response(200, content=data.encode(), request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    (found,) = await corrections.check(corrections.targets([FLAGGED]), archive=archive)
    assert len(calls) == requests and found["status"] == status
    assert found.get("excerpt", "") == ("Updated units." if status == "excerpt" else "")
    if status != "unverified":
        assert found["doi"] == "10.1234/notice"
    with pytest.raises(AccessChanged):
        await PublicSearch(None, PUBMED, NCBI, "PMC45?other", linked=True).correction_xml()
    settings.SEARCH_SERVICES = {PUBMED: NCBI}
    with pytest.raises(AccessChanged):
        await PublicSearch(None, PUBMED, NCBI, "PMC45", linked=True).correction_xml()


@pytest.mark.asyncio
async def test_named_interval_recovery_preserves_abstentions_elsewhere(monkeypatch):
    sentence = "Relapse decreased (hazard ratio 0.74, 95% CI 0.60 to 0.91)."
    prior = "Sleep improved by two hours."
    sources = [
        dict(PAPER, excerpt=prior + " " + sentence),
        dict(PAPER, key="PMID 42", excerpt=sentence),
        FLAGGED,
    ]
    findings = {
        "papers": [dict(source=1, results=[prior]), dict(source=2, results=[])],
        "skipped": [],
    }

    async def retry(prompt, data, route, stage, *args, **kwargs):
        assert stage == "primary" and list(data["papers"]) == [1]
        return {"1": [2]}

    monkeypatch.setattr(study_findings.orchestrator, "ask", retry)
    await study_findings.recover("Compare outcomes", sources, None, findings, named=[1])
    assert "recovery" not in findings
    await study_findings.recover("Compare confidence intervals", sources, None, findings, named=[1])
    assert findings["recovery"] == {"attempted": [1], "recovered": [1]}
    assert findings["papers"][0]["results"] == [prior, sentence]
    assert not findings["papers"][1]["results"]


@pytest.mark.asyncio
async def test_retry_an_unreported_endpoint_without_substituting_another_ratio(monkeypatch):
    first = "Cardiovascular mortality fell (hazard ratio 0.74, 95% CI 0.60 to 0.91)."
    target = "Death from any cause was similar (hazard ratio 0.99, 95% CI 0.89 to 1.11)."
    papers = [dict(PAPER, excerpt=first + " " + target)]
    findings = {"papers": [dict(source=1, results=[first])], "skipped": []}

    async def model(*args, **kwargs):
        return {"1": [1, 2]}

    monkeypatch.setattr(study_findings.orchestrator, "ask", model)
    await study_findings.recover(
        "Give the hazard ratio for all-cause mortality", papers, None, findings, comparators=[PAPER]
    )
    assert findings["papers"][0]["results"] == [first, target]
    assert findings["recovery"]["recovered"] == [1]


def test_archive_rebinds_unordered_notices_and_ignores_unrelated_text():
    def article(n, kind="correction"):
        return f"""<article article-type="{kind}"><front><article-meta>
            <article-id pub-id-type="pmid">{n}</article-id>
            <article-id pub-id-type="pmcid">PMC{n}0</article-id>
            </article-meta></front><body><p>Updated result {n}.</p></body></article>"""

    data = (
        f"<pmc-articleset>{article(2)}{article(1)}{article(3, 'research-article')}</pmc-articleset>"
    )
    expected = {"1": "PMC10", "2": "PMC20", "3": "PMC30"}
    assert corrections.notice_texts(data, expected) == {
        "1": "Updated result 1.",
        "2": "Updated result 2.",
    }
    with pytest.raises(ValueError):
        corrections.notice_texts(data.replace(article(2), article(1)), expected)
    with pytest.raises(ValueError):
        corrections.notice_texts(data.replace("PMC10", "PMC20"), expected)


@pytest.mark.asyncio
async def test_saved_comparator_recovers_primary_end_point_with_secondary_in_same_sentence(
    monkeypatch,
):
    target = "The primary end point (HR 0.88, 95% CI 0.79 to 0.95) and the key secondary end point (HR 0.74, 95% CI 0.66 to 0.92) were lower."
    other = "The secondary end point was lower (HR 0.74, 95% CI 0.66 to 0.92)."
    sources = [dict(PAPER, excerpt=target + " " + other)]
    findings = {"papers": [dict(source=1, results=[])], "skipped": []}

    async def model(*args, **kwargs):
        return {"1": [1, 2]}

    monkeypatch.setattr(study_findings.orchestrator, "ask", model)
    await study_findings.recover(
        "Compare the primary endpoint hazard ratios and confidence intervals.",
        sources,
        None,
        findings,
        comparators=sources,
    )
    assert findings["papers"][0]["results"] == [target]


@pytest.mark.asyncio
async def test_design_retry_keeps_null_results_and_only_exact_passages(monkeypatch):
    question = "What do systematic reviews report about sleep? Do effects differ by age?"
    overall = "The pooled OR was 0.92 (95% CI 0.71 to 1.13)."
    extra = "The interaction by age was not significant (P=0.44)."
    record = dict(
        PAPER, type="Meta-Analysis", title="Sleep and health", excerpt=overall + " " + extra
    )
    sources = [
        record,
        dict(record, publicationAlerts=[{"kind": "correction"}]),
        dict(record, title="Protocol for a systematic review"),
        dict(record, key="PMID 92"),
    ]
    findings = {
        "papers": [
            dict(source=1, results=[overall]),
            dict(source=2, results=[]),
            dict(source=3, results=[]),
        ],
        "skipped": [4],
    }

    async def model(prompt, data, route, stage, *args, **kwargs):
        assert stage == "primary" and list(data["papers"]) == [1, 4]
        return {"1": [1, 2], "4": [2]}

    monkeypatch.setattr(study_findings.orchestrator, "ask", model)
    await study_findings.recover(question, sources, None, findings)
    assert "recovery" not in findings
    await study_findings.recover(question, sources, None, findings, comparisons=True)
    assert findings["recovery"] == dict(comparison=True, attempted=[1, 4], recovered=[1])
    assert findings["papers"][0]["results"] == [overall, extra]
    assert findings["papers"][0]["recoveredFrom"] == 1
    assert findings["skipped"] == [4]


def test_recover_requested_measure_even_when_another_interval_is_already_selected():
    risk = "The pooled RR was 0.92 (95% CI 0.71 to 1.13)."
    odds = "The pooled OR was 0.89 (95% CI 0.69 to 1.09)."
    mixed = "The odds ratio was missing, but RR was 0.92 (95% CI 0.71 to 1.13)."
    source = dict(PAPER, type="Meta-Analysis", title="Sleep and health")
    papers = {1: {1: risk, 2: odds, 3: mixed}, 2: {1: risk}}
    question = "Compare the odds ratios from the meta-analyses."
    assert study_findings.comparison_gaps(
        question, [source, source], papers, {1: {"results": [risk]}}
    ) == {1: {odds}}
    assert not study_findings.comparison_gaps(
        question, [source, source], papers, {1: {"results": [odds]}}
    )
