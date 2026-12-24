"""Offline guardrails for the fixed evidence comparison. No published text or model calls."""

from copy import deepcopy

import pytest

from benchmarks import review_concordance as rc
from solvio.research_questions import comparing_trials


def source(n):
    return f"""<PubmedArticle><MedlineCitation><PMID>{n}</PMID><Article>
    <ArticleTitle>Answer in title</ArticleTitle><Abstract>
    <AbstractText Label="BACKGROUND">Hidden prior</AbstractText>
    <AbstractText Label="METHODS">Protocol {n}</AbstractText>
    <AbstractText Label="RESULTS">Observation {n}</AbstractText>
    <AbstractText Label="CONCLUSIONS AND RELEVANCE">Hidden judgment</AbstractText>
    </Abstract></Article></MedlineCitation></PubmedArticle>"""


QUESTION = {"one": dict(ids=["1", "2"], question="Compare the study populations.")}
XML = f"<PubmedArticleSet>{source(2)}{source(1)}</PubmedArticleSet>".encode()


def test_methods_results_only_in_manifest_order():
    rows = rc.corpus(XML, QUESTION)["one"]["records"]
    assert [r["excerpt"] for r in rows] == [
        f"METHODS: Protocol {i} RESULTS: Observation {i}" for i in [1, 2]
    ]
    assert all(r["title"] == "Randomized trial" for r in rows)
    for xml in (XML.replace(b"RESULTS", b"CONCLUSIONS"), XML.replace(b"2</PMID>", b"1</PMID>")):
        with pytest.raises(ValueError):
            rc.corpus(xml, QUESTION)
    with pytest.raises(ValueError):
        rc.corpus(XML, QUESTION | {"two": QUESTION["one"]})


def test_only_distinct_unflagged_trial_comparisons_receive_more_space():
    a, b = rc.corpus(XML, QUESTION)["one"]["records"]
    q = QUESTION["one"]["question"]
    assert comparing_trials(q, [a, b])
    assert not comparing_trials("What was the enrollment?", [a, b])
    for other in [
        a,
        dict(b, publicationAlerts=["correction"]),
        dict(b, title="Systematic review of randomized trials"),
        dict(b, kind="ClinicalTrials.gov"),
    ]:
        assert not comparing_trials(q, [a, other])


def test_paired_grades_preserve_uncertainty_and_fingerprint_inputs(tmp_path, monkeypatch):
    inputs = rc.corpus(XML, QUESTION)
    monkeypatch.setattr(rc, "ESTIMATES", {"1": ("0.12",), "2": ("0.27",)})
    for r, x in zip(inputs["one"]["records"], ["0.12", "0.27"], strict=True):
        r["excerpt"] += " " + x
    key = {"one": dict.fromkeys([*rc.AXES, "doi"], "expected")}
    rc.check_key(key, inputs)
    answer = "The trials differed [1] [2]."
    assert rc.both_cited(answer)
    assert not rc.both_cited("A [1]. B `[2]`.")
    assert not rc.both_cited(answer + " [3]")
    (tmp_path / "one.txt").write_text(answer)
    cases = {
        "one": dict(
            grade=dict.fromkeys(rc.AXES, "pass"),
            models=[rc.WRITER, rc.READER],
            answer=rc.digest(answer),
            bothCited=True,
            checkOverlap=False,
            estimates={"1": False, "2": False},
        )
    }
    first = dict(
        cases=cases,
        summary=rc.summarize(cases, inputs),
        inputs=rc.digest(inputs),
        key=rc.digest(key),
        rubric=rc.digest(rc.RUBRIC),
    )
    assert rc.replay(first, inputs, key, tmp_path)["complete"] == 1
    revised = deepcopy(first)
    revised["cases"]["one"]["grade"]["method"] = "unsure"
    with pytest.raises(ValueError, match="Summary"):
        rc.replay(revised, inputs, key)
    revised["summary"] = rc.summarize(revised["cases"], inputs)
    assert revised["summary"]["complete"] == 0
    assert rc.compare(first, revised, inputs, key)["method"] == dict(gained=[], lost=["one"])
    with pytest.raises(ValueError, match="changed"):
        rc.replay(first, inputs, {})
    with pytest.raises(ValueError, match="Incomplete"):
        rc.summarize({}, inputs)
    (tmp_path / "one.txt").write_text("Different answer [1] [2].")
    with pytest.raises(ValueError, match="Different"):
        rc.replay(first, inputs, key, tmp_path)


def test_recorded_results_match_questions_and_rubric():
    questions = rc.read(rc.HERE / "review_pairs.json")
    keys = rc.read(rc.HERE / "review_key.json")
    rc.check_key(keys, questions)
    swapped = rc.reversed_key(keys)
    assert rc.reversed_key(swapped) == keys
    assert "first trial" in swapped["ct"]["population"]
    assert "first trial" in swapped["steroids"]["measurement"]
    ids = [i for c in questions.values() for i in c["ids"]]
    assert len(set(ids)) == len(ids) == 2 * len(questions)
    fingerprints = []
    for arm in ("first", "revised", "reverse"):
        scores = rc.read(rc.HERE / f"review_{arm}_scores.json")
        assert scores["key"] == rc.digest(keys)
        assert scores["rubric"] == rc.digest(rc.RUBRIC)
        assert scores["summary"] == rc.summarize(scores["cases"], questions)
        fingerprints.append(scores["inputs"])
    assert fingerprints[0] == fingerprints[1] != fingerprints[2]


@pytest.mark.parametrize("verify", [True, False])
def test_synthesis_only_expands_verified_comparisons(monkeypatch, verify):
    import asyncio

    from solvio import agent, research_questions

    item = rc.corpus(XML, QUESTION)["one"]
    turn = rc.make_turn(item["question"], item["records"], [])
    turn.plan["verifyDiscovery"] = verify
    prompts = []

    async def capture(system, messages, **options):
        prompts.append(system)
        yield "One trial {{source 1}}. Another {{source 2}}."

    async def run():
        async for _ in agent.synthesize(turn, [], rc.routes()["default"]):
            pass

    monkeypatch.setattr(agent, "generate", capture)
    asyncio.run(run())
    assert len(prompts) == 1
    assert (research_questions.TRIAL_SYNTHESIS in prompts[0]) == verify
    assert ("EIGHT findings" if verify else "FOUR findings") in prompts[0]
    assert rc.both_cited(turn.answer)


@pytest.mark.parametrize(
    "text",
    [
        "**Point estimates differ, but their intervals overlap, so this is mainly imprecision plus design differences.**",
        "The CIs overlap, thus the two effects are equivalent.",
        "Overlapping confidence intervals prove equivalence.",
        "The intervals overlap, confirming agreement.",
    ],
)
def test_comparison_check_also_covers_uncited_inferences(text):
    from solvio.interpretation import interpretation_checks

    assert rc.overlap_concern(text)
    assert any("Check the comparison" in m for m in interpretation_checks(text, "", "PubMed"))


@pytest.mark.parametrize(
    "text",
    [
        "Intervals overlap. A direct comparison is missing.",
        "The intervals overlap, so a direct test is needed to assess the difference.",
        "CIs overlap, so we cannot conclude equivalence.",
        "Overlapping confidence intervals do not prove equivalence.",
        "Participants overlap, so the same trial contributes twice.",
        "Different significance levels prove a difference.",
        "The intervals overlap and their designs differ, so this is not yet a confirmed contradiction.",
    ],
)
def test_no_interval_notice_for_caution_or_unrelated_claims(text):
    assert not rc.overlap_concern(text)


def test_estimates_require_the_right_single_source_and_ordered_values():
    records = [
        dict(key="PMID 32678530", excerpt="RR 0.83 (0.75 to 0.93)"),
        dict(key="PMID 27181456", excerpt="48.5% vs 49.7%"),
    ]
    answer = "RR 0.83 (0.75 to 0.93) [1]. Mortality was 48.5% vs 49.7% [2]."
    assert all(rc.estimate_checks(answer, records).values())
    assert not any(rc.estimate_checks(answer, records[::-1]).values())
    for bad in ["-0.83", "0.831", "0.93"]:
        assert not rc.estimate_checks(answer.replace("0.83", bad), records)["32678530"]
    assert not rc.estimate_checks(answer.replace("[1]", "[1][2]"), records)["32678530"]
    with pytest.raises(ValueError, match="Missing anchor"):
        rc.estimate_checks(answer, [dict(records[0], excerpt="RR 0.83")])


def test_reader_assignment_separate_from_anonymous_draft(tmp_path):
    item = rc.corpus(XML, QUESTION)["one"]
    path = tmp_path / "pilot"
    answer = "The two studies differ [1][2]."
    entries = [("hidden-arm", "hidden-case", item, answer)]
    rc.reader_packet(path, entries)
    text = (path / "reader.md").read_text()
    assert answer in text and "PMID 2" in text
    assert all(
        token not in text
        for token in ("hidden-arm", "hidden-case", "Protocol 1", rc.WRITER, rc.READER)
    )
    assert rc.read(path / "assignment.json")["1"]["answer"] == rc.digest(answer)
    with pytest.raises(FileExistsError):
        rc.reader_packet(path, entries)
