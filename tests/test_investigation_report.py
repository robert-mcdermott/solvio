"""Frozen evidence cases for the offline report builder."""

import pytest

from solvio.investigation_report import index_sources, package
from solvio.sources import PMC, PUBMED, TRIALS

STATEMENT = "Walking distance increased after rehabilitation."
PAPER = {
    "kind": PUBMED,
    "key": "PMID 123",
    "title": "Controlled study",
    "excerpt": STATEMENT + " Registration NCT12345678.",
    "doi": "10.1234/study",
}


def sample():
    from solvio.investigation_report import SCHEMA

    claim = STATEMENT + " [1]"
    return {
        "schema": SCHEMA,
        "rounds": [
            {
                "id": "one",
                "parent": None,
                "question": "What outcomes were reported?",
                "answer": claim,
                "model": {},
                "plan": {"steps": [], "stopReason": "finish"},
                "searches": [{"kind": PUBMED, "query": "rehabilitation"}],
                "sources": [PAPER.copy()],
                "assessments": [
                    {
                        "id": "one",
                        "created": "2026-01-02",
                        "notice": "",
                        "reviewer": {},
                        "checks": [
                            {"source": 1, "claim": claim, "quote": STATEMENT, "verdict": "support"}
                        ],
                    }
                ],
            },
            {
                "id": "two",
                "parent": "one",
                "question": "What was registered?",
                "answer": "",
                "model": {},
                "plan": {"steps": []},
                "searches": [{"kind": TRIALS, "query": "rehabilitation", "error": "Timed out"}],
                "sources": [],
                "assessments": [
                    {
                        "id": "two",
                        "created": "2026-01-03",
                        "notice": "",
                        "reviewer": {},
                        "checks": [],
                    }
                ],
            },
        ],
    }


def test_registration_requires_literal_mention_and_stays_separate():
    data = sample()
    later = data["rounds"][1]
    later["searches"] = [{"kind": TRIALS, "query": "NCT12345678", "count": 1}]
    trial = {
        "kind": TRIALS,
        "key": "NCT12345678",
        "title": "Trial",
        "excerpt": "The primary outcome is walking distance at week 8.",
    }
    later["sources"].append(trial)
    later["answer"] = "Walking distance was planned at week 8 [1]"
    later["assessments"][0]["checks"] = [
        {"source": 1, "claim": later["answer"], "quote": trial["excerpt"], "verdict": "support"}
    ]
    text = package(data)["markdown"]
    assert "Registry entry [E2](#e2)" in text
    assert "Walking distance was planned" not in text.split("### Registry, grant")[0]
    assert "Round 2 · Check 1 · [E2](#e2)" in text
    trial["key"] = "NCT12345679"
    assert "No retained publication explicitly names" in package(data)["markdown"]


@pytest.mark.parametrize("reason", ["later exclusion", "later alert", "ambiguous doi"])
def test_later_flags_withhold_earlier_support(reason):
    data = sample()
    later = data["rounds"][1]
    if reason == "later exclusion":
        later["searches"][0]["excludedPmids"] = ["123"]
    elif reason == "later alert":
        later["sources"].append(dict(PAPER, publicationAlerts=[{"kind": "concern"}]))
    else:
        later["sources"].append(dict(PAPER, key="PMID 234"))
    report = package(data)
    text = report["markdown"]
    assert STATEMENT not in text.split("## Needs review")[0]
    assert "record flagged" in text and "Timed out" in text
    assert report["counts"]["review"] == 1
    assert report["counts"]["records"] == (2 if reason == "ambiguous doi" else 1)


def test_later_article_bridges_doi_and_abstract_only_records():
    only_pmid = dict(PAPER, doi="")
    only_doi = dict(PAPER, key="PMC5", kind=PMC, doi="https://doi.org/10.1234/STUDY")
    entries, refs = index_sources(
        [
            {"sources": [only_pmid, only_doi], "searches": []},
            {"sources": [PAPER], "searches": []},
        ]
    )
    assert len(entries) == 1 and refs == [{1: 1, 2: 1}, {1: 1}]


def test_untrusted_text_cannot_add_links_or_headings_and_quotes_cannot_drift():
    data = sample()
    first = data["rounds"][0]
    attack = "![fake](https://example.org/a)\n## Forged <em>text</em>"
    first["question"] = attack
    first["sources"][0].update(title=attack, url="https://example.org/a")
    text = package(data)["markdown"]
    assert "\n## Forged" not in text and "](https://example.org" not in text and "<em>" not in text
    first["assessments"][0]["checks"][0]["quote"] = "Missing sentence"
    with pytest.raises(ValueError):
        package(data)


def test_report_preserves_study_context_and_search_limitations():
    data = sample()
    first = data["rounds"][0]
    first["answer"] += (
        "\nSearch limitation: follow-up beyond 12 months remains unclear. What about later visits?"
    )
    report = package(data)["markdown"]
    evidence, limitations = report.split("## Open questions and limitations")
    assert "Controlled study" in evidence
    assert "follow-up beyond 12 months" not in evidence
    assert "follow-up beyond 12 months" in limitations


def with_plot(figure, values):
    from solvio.report_analysis import SCHEMA

    return dict(
        sample(),
        schema=SCHEMA,
        analyses=[
            {
                "id": "7a2288bc-7cf9-4140-9a33-a2da49654100",
                "created": "2026-01-01",
                "text": "[Link](https://example.org)\n### P2",
                "chart": {
                    "title": "Summary",
                    "axis": "Estimate",
                    "synthetic": True,
                    "rows": [{"label": str(i), "value": v} for i, v in enumerate(values)],
                },
                "figure": figure,
            }
        ],
    )


def test_report_tied_ranks_and_inert_labels():
    figure = {
        "kind": "scatter",
        "x": "Walking speed",
        "y": "Distance",
        "pairs": [[1, 2], [1, 3], [2, 4]],
    }
    data = with_plot(figure, [0.8660254037844386] * 2)
    text = package(data)["markdown"]
    assert "Pearson r 0.866025 · Spearman ρ 0.866025" in text
    assert "[Link](" not in text and "### P2" not in text
    figure["pairs"][-1][0] = 1
    with pytest.raises(ValueError, match="Constant axis"):
        package(data)


def test_report_survival_recomputes_risk_sets_and_checks_median():
    step = {
        "time": 2,
        "risk": 4,
        "events": 2,
        "censored": 2,
        "survival": 0.5,
        "lower": None,
        "upper": None,
    }
    curve = {"name": "Group A", "n": 4, "events": 2, "median": 2, "steps": [step]}
    data = with_plot(
        {
            "kind": "survival",
            "endpoint": "Event",
            "origin": "Baseline",
            "unit": "weeks",
            "initial": 2,
            "curves": [curve],
        },
        [50],
    )
    assert "median 2 weeks" in package(data)["markdown"]
    curve["median"] = None
    with pytest.raises(ValueError, match="Median"):
        package(data)
    step["survival"] = 0.6
    with pytest.raises(ValueError, match="Survival"):
        package(data)
    step.update(events=1, censored=3, survival=0.75)
    curve["events"] = 1
    assert "median not reached" in package(data)["markdown"]


def test_report_volcano_recounts_display_thresholds():
    genes = [
        {"name": str(i), "effect": effect, "p": p, "adjusted": p}
        for i, (effect, p) in enumerate([(2, 0.01), (-1, 0.05), (0.6, 0.05), (-1, 0.051)])
    ]
    data = with_plot(
        {
            "kind": "volcano",
            "contrast": "B",
            "baseline": "A",
            "correction": "BH",
            "alpha": 0.05,
            "minimum": 1,
            "genes": genes,
            "initial": 0,
        },
        [2],
    )
    assert "4 displayed genes · 1 higher and 1 lower" in package(data)["markdown"]


def test_genomic_evidence_separates_literal_mentions_from_findings():
    from solvio import genomic_evidence

    f = dict(
        kind="association", build="GRCh37", variants=[dict(chr=2, bp=191964633, name="rs7574865")]
    )
    context = genomic_evidence.annotate(f, 0)
    assert context["genes"] == ["STAT4"] and context["total"] == 14
    ref = dict(
        kind="association",
        observation=dict(label="rs7574865", detail="alleles unavailable"),
        genomic=context,
    )
    paper = PAPER | dict(excerpt="STAT4 rs7574865 and R-HSA-1280215 were discussed.")
    others = [
        PAPER | dict(excerpt="STAT4B rs75748650 R-HSA-12802150"),
        paper | dict(kind=TRIALS),
        paper | dict(publicationAlerts=[{"kind": "alert"}]),
    ]
    assert list(genomic_evidence.links(ref, [*others, paper])) == [
        dict(source=4, variant=True, genes=["STAT4"], pathways=["R-HSA-1280215"])
    ]
    snapshot = sample()
    first, later = snapshot["rounds"]
    first["genomicEvidence"] = ref
    first["sources"][0]["excerpt"] += " " + paper["excerpt"]
    later["sources"] = [paper]
    text = package(snapshot)["markdown"]
    assert "naming the rsID in excerpts · 1." in text and "1 of 14 displayed pathways" in text
    assert text.count("Gene spans · SHA-256") == 1
    later["sources"][0] = others[-1]
    text = package(snapshot)["markdown"]
    assert "naming the rsID in excerpts · 0." in text
    f["variants"][0]["bp"] = 1
    assert not genomic_evidence.annotate(f, 0)["genes"]
    with pytest.raises(ValueError):
        genomic_evidence.annotate(f | {"kind": "volcano"}, 0)


def test_comparison_replays_and_later_alert_withholds_quotes():
    data = sample()
    first, second = data["rounds"]
    first["plan"]["steps"] = [{"terms": ["walking", "rehabilitation"]}]
    first["sources"][0]["excerpt"] += " RESULTS: Participants returned for reassessment."
    assert "## Study comparison" not in package(data)["markdown"]
    data["studyMapVersion"] = 1
    markdown = package(data)["markdown"]
    assert "## Study comparison" in markdown
    assert "Results · “Participants returned for reassessment.”" in markdown
    second["sources"] = [PAPER | {"publicationAlerts": [{"kind": "concern"}]}]
    assert "Participants returned for reassessment" not in package(data)["markdown"]


def test_evidence_tables_link_exact_selections_and_withhold_later_alerts():
    from types import SimpleNamespace

    from solvio.investigation_report import review_leads

    data = sample() | {"studyMapVersion": 2}
    first, second = data["rounds"]
    first["plan"]["steps"] = [{"terms": ["activity", "mobility"]}]
    first["sources"][0]["excerpt"] += " METHODS: Walking | standing was observed."
    first["screeningPassages"] = {
        PAPER["key"]: {"result": STATEMENT, "limit": "Invented sentence."}
    }
    candidates = [
        dict(pmid=uid, title="Paper " + uid, flagged=False, screen={"fit": "direct"})
        for uid in ("123", "234", "345")
    ]
    first["searches"][0].update(
        topicScreen=candidates,
        abstractsRanked=3,
        citations=[1],
        abstractScreen=dict(attempted=3, screened=3, batches=1, incomplete=0, direct=3, promoted=0),
    )
    second["searches"][0]["topicScreen"] = [dict(candidates[1], flagged=True)]
    data["reviewLeads"] = review_leads([SimpleNamespace(**r) for r in data["rounds"]])
    assert data["reviewLeads"] == [dict(pmid="345", title="Paper 345")]
    markdown = package(data)["markdown"]
    assert "https://pubmed.ncbi.nlm.nih.gov/345/" in markdown
    assert "| 1.1 | 3 | 3 | 3 | 3 | [E1](#e1) |" in markdown
    assert r"Walking \| standing was observed." in markdown
    assert "Model selection · Result" in markdown and "Invented sentence" not in markdown
    second["sources"] = [PAPER | {"publicationAlerts": [{"kind": "concern"}]}]
    markdown = package(data)["markdown"]
    assert "Model selection · Result" not in markdown
    assert "standing was observed" not in markdown


def test_disputed_conclusion_is_not_promoted_despite_supported_citation():
    data = sample()
    first = data["rounds"][0]
    first["plan"]["secondReading"] = dict(
        status="disagree", summary="The readings differed.", holdLead=True
    )
    text = package(data)["markdown"]
    assert "conclusion needs review" in text.split("## Needs review")[1]
    assert "The readings differed." in text


def test_result_recovery_requires_two_selections_and_no_later_exclusions():
    data = sample()
    first, second = data["rounds"]
    first["plan"]["studyFindings"] = {
        "papers": [{"source": 1, "results": [STATEMENT]}],
        "skipped": [],
    }
    check = first["assessments"][0]["checks"][0]
    check.update(quote="", verdict="unclear", candidateQuote=STATEMENT)
    heading = "### Results within statements awaiting review"
    assert heading not in package(data)["markdown"]
    data["comparisonVersion"] = 3
    text = package(data)["markdown"]
    assert heading in text and "No published finding met" in text
    assert "Round 1 · Statement 1 · [E1]" in text
    second["searches"][0]["excludedPmids"] = ["123"]
    assert heading not in package(data)["markdown"]
    second["searches"][0].pop("excludedPmids")
    first["sources"][0]["excerpt"] = "It is incorrect that " + STATEMENT
    assert heading not in package(data)["markdown"]
    first["sources"][0]["excerpt"] = STATEMENT
    first["assessments"].append(
        dict(first["assessments"][0], id="other", checks=[dict(check, candidateQuote="")])
    )
    assert heading not in package(data)["markdown"]


def test_saved_comparison_provenance_is_bound_to_previous_round():
    data = sample()
    later = data["rounds"][1]
    later["sources"] = [PAPER.copy()]
    data["rounds"][0]["sources"][0]["type"] = "Clinical Trial"
    later["plan"]["savedComparators"] = [1]
    assert "reused without a fresh lookup" in package(data)["markdown"]
    later["sources"][0]["excerpt"] = "Changed publication."
    with pytest.raises(ValueError):
        package(data)


def test_corrections_preserve_alerts_and_reject_substituted_notices():
    data = sample()
    first = data["rounds"][0]
    first["assessments"][0]["checks"] = []
    first["sources"][0]["publicationAlerts"] = [{"kind": "correction", "pmid": "678"}]
    notice = dict(
        source=1, pmid="123", notice="678", status="metadata", title="Correction", excerpt=""
    )
    first["plan"]["corrections"] = [notice]
    text = package(data)["markdown"]
    assert "Impact unresolved" in text and "https://pubmed.ncbi.nlm.nih.gov/678/" in text
    notice["notice"] = "912"
    with pytest.raises(ValueError):
        package(data)


def test_report_distinguishes_section_matches_from_verified_results():
    data = sample()
    first = data["rounds"][0]
    result = "RESULTS: Response was 42% with usual care."
    first["sources"][0]["excerpt"] += " " + result
    match = {"source": 1, "text": result}
    first["plan"]["studyFindings"] = {"papers": [], "skipped": [1], "sectionCandidates": [match]}
    report = package(data)["markdown"]
    assert "Automatic Results section match for review" in report
    assert result not in report.split("## Methods and search history")[0]
    match["text"] = STATEMENT
    with pytest.raises(ValueError):
        package(data)


def test_whole_answer_check_replays_and_rejects_suppressed_warnings():
    from solvio import conclusion_audit

    data = sample()
    first = data["rounds"][0]
    audit = {
        "status": "checked",
        "checks": dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        "missed": [],
        "recovered": [],
    }
    audit["issues"] = conclusion_audit.summary(
        audit, first["plan"], first["answer"], first["sources"], first["assessments"][0]["checks"]
    )
    first["plan"]["conclusionAudit"] = audit
    assert "Unresolved second reading" in package(data)["markdown"]
    audit["issues"] = []
    with pytest.raises(ValueError):
        package(data)


def test_report_holds_disputed_claim_and_rebinds_opposing_source():
    from solvio import claim_parts, conclusion_audit, conclusion_check

    data = sample()
    first = data["rounds"][0]
    other = "Walking distance declined after rehabilitation."
    first["sources"].append(
        dict(PAPER, key="PMID 456", title="Second study", doi="10.1234/other", excerpt=other)
    )
    papers = conclusion_check.packet("", first["sources"], comparisons=True)["papers"]
    rows = claim_parts.bind(
        claim_parts.split(first["answer"], 1), {"1": [[[1, 1]], [[2, 3]]]}, papers
    )
    audit = dict(
        status="checked",
        checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        missed=[],
        recovered=[],
        claims=rows,
    )
    audit["issues"] = conclusion_audit.summary(
        audit, first["plan"], first["answer"], first["sources"], first["assessments"][0]["checks"]
    )
    first["plan"]["conclusionAudit"] = audit
    markdown = package(data)["markdown"]
    assert "Potential contradiction" in markdown and other in markdown and "· partial" in markdown
    assert "Passages point both ways" in markdown
    rows[0]["opposing"][0]["text"] = "Forged result."
    with pytest.raises(ValueError, match="Changed claim evidence"):
        package(data)


def test_report_rechecks_each_question_against_original_claims_and_later_alerts():
    from solvio import claim_parts, conclusion_audit, conclusion_check, research_questions

    data = sample()
    first, second = data["rounds"]
    first["question"] = "Did mobility improve? What about sleep?"
    papers = conclusion_check.packet("", first["sources"], comparisons=True)["papers"]
    claims = claim_parts.bind(claim_parts.split(first["answer"], 1), {"1": [[[1, 1]], []]}, papers)
    checks = first["assessments"][0]["checks"]
    audit = dict(
        status="checked",
        checks=dict.fromkeys(conclusion_audit.FIELDS, "pass"),
        missed=[],
        recovered=[],
        claims=claims,
    )
    audit["requests"] = research_questions.bind(
        research_questions.parts(first["question"]),
        {"1": ["answered", [1]]},
        audit,
        checks,
        first["sources"],
    )
    audit["issues"] = conclusion_audit.summary(
        audit, first["plan"], first["answer"], first["sources"], checks
    )
    first["plan"]["conclusionAudit"] = audit
    md = package(data)["markdown"]
    assert "**Addressed** · Did mobility improve? [E1]" in md
    assert "**Open** · What about sleep?" in md
    second["sources"] = [dict(PAPER, publicationAlerts=[dict(kind="correction")])]
    assert "**Needs review** · Did mobility improve?" in package(data)["markdown"]
    audit["requests"][1]["status"] = "answered"
    with pytest.raises(ValueError):
        package(data)
    audit["requests"][1]["status"] = "open"
    first["question"] = "Did survival improve? What about sleep?"
    with pytest.raises(ValueError):
        package(data)


def test_pathway_scopes_keep_studies_with_the_query_that_found_them():
    from solvio.investigation_report import pathway_evidence, reading_guide

    papers = [
        PAPER | {"excerpt": "RESULTS: The first outcome was measured."},
        {
            "kind": PUBMED,
            "key": "PMID 999",
            "title": "Second study",
            "excerpt": "RESULTS: The second outcome was measured.",
        },
    ]
    rounds = [
        dict(
            sources=papers,
            analysisOrigin={"pathwayIndices": [0, 1]},
            plan={
                "steps": [
                    {"terms": [topic, "context"], "focus": topic} for topic in ["First", "Second"]
                ]
            },
            searches=[
                {"focus": "First", "citations": [1], "abstractScreen": {"incomplete": 1}},
                {"focus": "Second", "citations": [2]},
            ],
        )
    ]
    entries, mapping = index_sources(rounds)
    guide = "\n".join(reading_guide(rounds, entries, mapping, tables=True))
    first, second = guide.split("### Round 1 · Second")
    assert "[E1]" in first and "[E2]" not in first
    assert "[E2]" in second and "[E1]" not in second
    entries[1]["flags"].add("correction")
    section = "\n".join(pathway_evidence(rounds, entries, mapping))
    assert "screening was incomplete" in section and "No usable retained records" in section
    assert "[E2]" not in section and "Second study" not in section


def test_pathway_comparison_requires_distinct_inputs_and_matched_designs():
    from copy import deepcopy
    from math import comb
    from uuid import uuid4

    p = 1 / comb(30, 10)
    genes = [
        dict(name=f"G{i}", effect=2 if i < 10 else 0, p=0.001, adjusted=0.01) for i in range(30)
    ]
    figure = dict(
        kind="volcano",
        contrast="B",
        baseline="A",
        alpha=0.05,
        minimum=1,
        correction="BH",
        initial=0,
        genes=genes,
        pathways=dict(
            library=dict(source="Reactome v98", sha256="c" * 64, count=4),
            tested=30,
            totalHits=10,
            background=30,
            hits=10,
            rows=[dict(name="R-HSA-1 · Example", size=10, overlap=10, p=p, q=p * 4)],
        ),
    )
    data = with_plot(figure, [10])
    first = data["analyses"][0]
    first["run"] = dict(
        version="solvio.chat-run.v1",
        input="a" * 64,
        output="b" * 64,
        settings=dict(
            kind="expression",
            selected=0,
            filters=dict(alpha=0.05, minimum=1),
            plan=dict(
                method="import",
                gene=0,
                effect=1,
                p=2,
                comparison=[],
                reference=[],
                baseline="A",
                contrast="B",
                correction="BH",
            ),
        ),
    )
    second = deepcopy(first)
    second["id"] = str(uuid4())
    data["analyses"].append(second)
    assert "Comparison withheld" in package(data)["markdown"]
    second["run"]["input"] = "d" * 64
    assert "in every contrast · R-HSA-1" in package(data)["markdown"]
    second["figure"]["pathways"]["rows"][0]["name"] = "R-HSA-2 · Other"
    assert "Outside saved rows" in package(data)["markdown"]
    for patch in [dict(baseline="Changed"), dict(minimum=1.5), dict(correction="Bonferroni")]:
        second["figure"] = figure | patch
        assert "Comparison withheld" in package(data)["markdown"]


def test_legacy_statistical_reports_do_not_gain_new_draft_sections():
    from solvio.report_analysis import LEGACY_STANDALONE, STANDALONE

    row = dict(
        id="45748613-a748-471a-96ec-731bd9f90fa2",
        created="2026-01-12",
        text="Adjusted regression",
        chart=dict(
            title="Regression",
            axis="Odds ratio",
            synthetic=False,
            rows=[dict(label="Age", value=1.1)],
        ),
        figure=dict(
            kind="regression",
            outcome="Response",
            exposure="Age",
            n=120,
            odds=dict(events=50, eventIndex=1),
            intervals=[dict(label="Age", estimate=1.1, lower=0.98, upper=1.3)],
        ),
    )

    def markdown(schema):
        return package({"schema": schema, "analyses": [row]})["markdown"]

    old = markdown(LEGACY_STANDALONE)
    assert "analysis report v1" in old and "Manuscript draft" not in old
    assert "Manuscript draft" in markdown(STANDALONE)
