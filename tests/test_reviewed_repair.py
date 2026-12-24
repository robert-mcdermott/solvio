"""Independent appraisals anchor inference, while measurements stay tied to trial text."""

import pytest

from benchmarks import paired_repair as pr
from benchmarks.review_concordance import HERE, READER, WRITER, digest, read
from solvio import (
    claim_audit,
    conclusion_check,
    inference_repair,
    single_study_audit,
    trial_context,
    trial_inference,
)


@pytest.mark.parametrize(
    "file", ["reviewed_repair_initial_scores.json", "reviewed_repair_scores.json"]
)
def test_reviewed_scores(file):
    manifest = read(HERE / "reviewed_repair.json")
    scores = read(HERE / file)
    assert scores["inputs"] == read(HERE / "reviewed_repair_initial_scores.json")["inputs"]
    assert scores["model"] == WRITER and scores["grader"] == READER
    assert scores["manifest"] == digest(manifest)
    assert scores["rubric"] == digest(pr.RUBRIC)
    ids = {r["pmid"] for r in manifest.values()}
    assert len(ids) == 4 and not ids.intersection(r["pmid"] for r in read(pr.MANIFEST).values())
    assert all(c["review"].startswith("https://") for c in manifest.values())
    assert scores["cases"].keys() == {
        f"{name}-{variant}" for name in manifest for variant in pr.VARIANTS
    }
    assert pr.summarize(scores["cases"]) == scores["summary"]


def test_intervention_number_does_not_erase_dose_or_outcomes():
    paper = dict(title="Omega-3 fatty acids in a randomized trial")
    claim = "omega-3 supplementation at 3 mg, with 3.2% responding."
    assert trial_context.identifiers(claim, paper)[0].endswith("at 3 mg, with 3.2% responding.")
    assert "omega-3" not in trial_context.identifiers(claim, paper)[0]
    assert "omega-3" in trial_context.identifiers(claim, {})[0]
    assert "omega-6" in trial_context.identifiers(claim.replace("omega-3", "omega-6"), paper)[0]


def test_bind_signed_estimates_and_intervals_across_results():
    first = "Efficacy was 41.5% (95% CI, −5.5 to 59.2)."
    second = "Efficacy was 44.5% (95% CI, 5.5 to 59.2)."
    parts = [first, second]
    mismatch = trial_inference.mismatched
    assert not mismatch(first.replace("−", "-"), parts)
    assert mismatch(first.replace("−", ""), parts)
    assert mismatch(second.replace("44.5", "41.5"), parts)
    assert mismatch("Rate ratio was 0.94.", ["Risk ratio was 0.94."])
    assert not mismatch("Rate ratio was 0.94.", ["rate ratio for medicine versus placebo, 0.94."])


def test_count_comparison_is_conservative_and_bound_to_reviewed_claim():
    text = "12 of 100 patients (12%) on treatment as compared with 20 of 100 (20%) on placebo died (relative risk, 0.58; 95% CI, 0.3 to 1.4)."
    claim = "Relative risk with treatment versus placebo was 0.58 (95% CI, 0.3 to 1.4)."
    note = trial_inference.count_note
    assert "0.60" in note(text, claim)
    assert not note(text, claim.replace("0.3", "0.1"))
    for change in [
        ("20%", "15%"),
        ("0.58", "0.60"),
        ("0.58", "1.25"),
        ("as compared with", "and"),
        ("on placebo", "on placebo. Another outcome"),
    ]:
        assert not note(text.replace(*change), claim.replace(*change))


def test_methods_are_context_not_result_ids_and_must_survive_replay():
    method = "We randomly assigned eligible adults to one of two groups."
    endpoint = "The primary outcome was the total number of admissions."
    result = "RESULTS: There were 13 admissions in the treatment group and 16 in the control group."
    papers = {
        1: {
            1: "METHODS: " + method,
            2: endpoint,
            3: result,
            4: "CONCLUSIONS: The first group had 13 admissions.",
        }
    }
    assert conclusion_check.trial_results(papers) == [3]
    assert not conclusion_check.trial_results({**papers, 2: papers[1]})
    facts = [dict(source=1, claim=result, evidence=result)]
    reading = dict(passages=[dict(source=1, text=result, result=True)])
    context = trial_inference.context(papers, facts)
    assert context == [method, endpoint]
    for changed in [False, True]:
        proposal = dict(
            version=1,
            source=1,
            scope={"3": "covered"},
            basis=[1],
            context=context[:1] if changed else context,
        )
        proposal["fingerprint"] = claim_audit.digest([facts, proposal])
        assert inference_repair.matches(proposal, facts, papers, reading) is not changed


def test_constrained_review_requires_both_sides_and_integer_passage_ids():
    data = dict(claims={"1": "Claim"}, requests={"1": "Question"})
    raw = dict(
        evidence={"1": dict(supporting=[3], opposing=[4])},
        responses={"1": dict(status="partial", claims=[1])},
        missed=[],
    )
    result = single_study_audit.unpack(raw, data)
    assert result["evidence"] == {"1": [[[1, 3]], [[1, 4]]]}
    assert result["responses"] == {"1": ["partial", [1]]}
    for wrong in [{}, {"1": dict(supporting=[])}, {"1": dict(supporting=[True], opposing=[])}]:
        with pytest.raises(ValueError):
            single_study_audit.unpack(dict(raw, evidence=wrong), data)
