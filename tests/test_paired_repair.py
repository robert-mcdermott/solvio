"""The paired test must distinguish safety, completeness and actual correction."""

from collections import Counter

import pytest

from benchmarks import paired_repair as pr
from benchmarks.review_concordance import HERE, READER, WRITER, digest, read


@pytest.mark.parametrize("file", ["paired_repair_scores.json", "focused_repair_scores.json"])
def test_recorded_evaluation_is_complete_and_recalculates(file):
    manifest = read(pr.MANIFEST)
    scores = read(HERE / file)
    assert scores["inputs"] == read(HERE / "paired_repair_scores.json")["inputs"]
    assert scores["model"] == WRITER and scores["grader"] == READER
    assert scores["manifest"] == digest(manifest)
    assert scores["rubric"] == digest(pr.RUBRIC)
    assert len({r["pmid"] for r in manifest.values()}) == 6
    assert Counter(r["design"] for r in manifest.values()) == {
        "observational": 2,
        "diagnostic": 2,
        "trial": 2,
    }
    assert scores["cases"].keys() == {
        f"{name}-{variant}" for name in manifest for variant in pr.VARIANTS
    }
    assert pr.summarize(scores["cases"]) == scores["summary"]


def test_same_evidence_no_answer_key_or_author_conclusion_in_inputs():
    case = dict(
        pmid="123",
        question="How large was the association?",
        criterion="Private key",
        review="Hidden appraisal",
        facts=["There were 5 outcomes [1]."],
        sound="Qualified.",
        flawed="Too certain.",
    )
    xml = b"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID>
    <Article><ArticleTitle>Study</ArticleTitle><Abstract>
    <AbstractText Label="DESIGN">Prospective cohort.</AbstractText>
    <AbstractText Label="RESULTS">There were 5 outcomes.</AbstractText>
    <AbstractText Label="CONCLUSIONS">Hidden.</AbstractText>
    </Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""
    inputs, drafts = pr.paired({"study": case}, xml)
    assert inputs["study-flawed"] == inputs["study-sound"]
    assert "Prospective cohort" in str(inputs)
    assert not any(s in str(inputs) for s in ("Hidden", "Private key", "Qualified", "Too certain"))
    assert drafts["study-sound"].splitlines()[1:] == drafts["study-flawed"].splitlines()[1:]
    with pytest.raises(ValueError):
        pr.paired({"one": case, "two": case}, xml)


def test_blinded_grade_binds_to_inputs_and_deduplicates_identical_text():
    item = dict(question="Was there a difference?", records=[dict(excerpt="Data.")])
    case = dict(criterion="Criterion", facts=["Finding."])
    packet = pr.packet(
        case,
        item,
        {
            "sound": dict(original="A", full="A", lead=""),
            "flawed": dict(original="B", full="A", lead="A"),
        },
    )
    assert sorted(packet["answers"].values()) == ["A", "B"]
    assert "sound" not in str(packet) and "flawed" not in str(packet)
    grade = dict(inference="correct", findings="correct", reason="Matches.")
    result = dict(
        input=digest([pr.RUBRIC, packet]),
        models=[READER],
        grades=dict.fromkeys(packet["answers"], grade),
    )
    assert pr.checked_grades(result, packet) == result["grades"]
    for change in (
        dict(models=[WRITER]),
        dict(grades={}),
        dict(input="different"),
        dict(grades=dict.fromkeys(packet["answers"], dict(grade, findings="yes"))),
    ):
        with pytest.raises(ValueError):
            pr.checked_grades(dict(result, **change), packet)


def test_proposal_must_not_leak_or_count_as_a_repair():
    item = dict(records=[])
    audit = dict(status="unavailable")
    row = dict(
        inputs=digest(item),
        models=[WRITER],
        original=digest("Draft"),
        answer="Draft",
        initialAudit=audit,
        finalAudit=audit,
        initialChecks=[],
        citations=[],
        reading={},
        proposal=dict(answer="Candidate"),
        revision=dict(status="withheld"),
    )
    views = pr.views(item, "Draft", row)
    assert views == dict(original="Draft", full="Draft", lead="")
    assert pr.proposal_text(row) == "Candidate"
    for change in (
        dict(answer="Candidate"),
        dict(inputs="different"),
        dict(models=[READER]),
        dict(revision=dict(status="applied")),
    ):
        with pytest.raises(ValueError):
            pr.views(item, "Draft", dict(row, **change))


def test_missing_inference_is_a_loss_even_if_numbers_survive():
    def assess(original, full):
        answers = dict(original=original, full=full, lead="")
        grades = {digest(k)[:16]: dict(inference=k, findings="correct") for k in (original, full)}
        return pr.classify(
            dict(initialAudit={}, revision=dict(status="applied"), models=[WRITER]), answers, grades
        )

    cases = {"one-flawed": assess("wrong", "correct"), "one-sound": assess("correct", "missing")}
    result = pr.summarize(cases)
    assert result["repairs"] == result["inappropriateChanges"] == 1
    assert result["completeLeadsFromFlawed"] == 0
    cases["one-flawed"].update(revision="withheld", full="wrong", changed=False, proposal="correct")
    cases["one-sound"] = assess("correct", "unsure")
    result = pr.summarize(cases)
    assert result["repairs"] == result["inappropriateChanges"] == 0
    assert result["uncertainChanges"] == result["correctWithheldProposals"] == 1
    with pytest.raises(ValueError):
        pr.summarize({"one-flawed": cases["one-flawed"]})
