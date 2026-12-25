import json
from math import sqrt

import pytest

from solvio import discovery, domain_evidence, replication_evidence
from solvio.sources import PUBMED


def expression():
    return dict(
        kind="volcano",
        contrast="Private cohort",
        baseline="Private controls",
        correction="BH",
        alpha=0.05,
        minimum=1,
        initial=0,
        genes=[dict(name=f"Private{i}", effect=-1.5, p=0.001, adjusted=0.02) for i in range(128)],
        overview=dict(tested=150, extent=2.0, bins=[(3, 12, 8, 0), (74, 0, 0, 2)]),
    )


def test_compact_expression_only_bounds_tighter_filters():
    raw = expression()
    ref = domain_evidence.resolve(raw)
    assert "138 of 150" in ref["observation"]["detail"]
    first, second = ref["replication"]["hypotheses"]
    assert "128 to 138" in first["note"] and "0 to 10" in second["note"]
    assert "Private" not in json.dumps(ref)
    assert ref == domain_evidence.resolve(dict(reversed(list(raw.items()))))
    raw["overview"]["tested"] += 1
    with pytest.raises(ValueError):
        domain_evidence.resolve(raw)


def test_survival_target_and_competing_are_separate():
    half = 1.959963984540054 * sqrt(0.25 / 12)
    step = dict(
        time=4,
        risk=12,
        events=6,
        censored=0,
        survival=0,
        lower=0.5 - half,
        upper=0.5 + half,
        incidence=dict(target=0.5, other=0.5, competing=6),
    )
    raw = dict(
        kind="survival",
        unit="days",
        origin="Entry",
        endpoint="Death",
        competing="Other",
        initial=4,
        curves=[dict(name="A", n=12, events=6, median=None, steps=[step])],
    )
    ref = domain_evidence.resolve(raw)
    rows = {h["kind"]: h["note"] for h in ref["replication"]["hypotheses"]}
    assert "50.0% / 50.0%" in rows["competing"] and "horizon" not in rows
    step["incidence"]["other"] = 0.1
    with pytest.raises(ValueError):
        domain_evidence.resolve(raw)


def test_protein_checks_use_full_coverage_and_retained_hits_only():
    raw = dict(
        kind="proteomics",
        total=4,
        tested=2,
        initial=0,
        qc=[dict(group=k, observed=4 if k == "A" else 2, quartiles=[1, 2, 3]) for k in "AAABBB"],
        proteins=[
            dict(name=str(i), a=3, b=i + 2, mean=4, effect=1, p=p, adjusted=2 * p)
            for i, p in enumerate((0.01, 0.02))
        ],
    )
    ref = domain_evidence.resolve(raw)
    a, b, _ = ref["replication"]["hypotheses"]
    assert "0.0% and 50.0%" in a["note"]
    assert "1 of 2" in a["note"] and "1 of 2" in b["note"]


def test_search_follows_gaps_and_excludes_flagged_or_unrelated_results():
    ref = domain_evidence.resolve(expression())
    info = ref["replication"]
    terms = replication_evidence.seed_terms(info)
    assert terms == ["differential gene expression", "reproducibility"]
    assert discovery.replication_step(2, "effect", info)["terms"] == [terms[0], "fold change"]
    record = dict(
        kind=PUBMED,
        key="PMID 1",
        title="Transcriptomics",
        excerpt="Fold changes remained stable after adjustment in both samples.",
    )
    choose = replication_evidence.next_kind
    assert choose(ref, [], []) == "effect"
    assert choose(ref, [record], []) == "multiplicity"
    assert choose(ref, [record], ["multiplicity"]) == "effect"
    assert choose(ref, [record], [], [dict(excludedPmids=["1"])]) == "effect"
    assert choose(ref, [dict(record, title="Other field")], []) == "effect"
    assert choose(ref, [dict(record, publicationAlerts=["withdrawn"])], []) == "effect"
    assert (
        choose(
            ref,
            [dict(record, excerpt="Fold changes may have remained stable after adjustment.")],
            [],
        )
        == "effect"
    )
    methods = dict(
        record, excerpt="The fold changes for observed measurements were estimated using the model."
    )
    assert choose(ref, [methods], []) == "effect"
    technique = dict(
        record,
        title="Quantitative proteomics",
        excerpt="Stable isotope labeling is a common approach for reducing batch effects.",
    )
    assert not replication_evidence.passages([technique], {}, domain="proteomics")["batch"]
    with pytest.raises(ValueError):
        discovery.seed({"terms": ["prediction model", "external validation"]}, {}, finding=ref)


def test_restricted_means_detect_reversal_without_extending_followup():
    from math import exp, log

    def group(name, time, events, end):
        s = (20 - events) / 20
        width = 1.959963984540054 * sqrt(events / (20 * (20 - events))) / (-log(s))
        jump = dict(
            time=time,
            risk=20,
            events=events,
            censored=0,
            survival=s,
            lower=s ** exp(width),
            upper=s ** exp(-width),
        )
        last = dict(jump, time=end, risk=20 - events, events=0, censored=20 - events)
        return dict(
            name=name, n=20, events=events, median=time if s <= 0.5 else None, steps=[jump, last]
        )

    raw = dict(
        kind="survival",
        unit="days",
        origin="Entry",
        endpoint="Death",
        initial=2,
        curves=[group("A", 1, 2, 12), group("B", 6, 10, 10)],
    )
    ref = domain_evidence.resolve(raw)
    rows = {h["kind"]: h for h in ref["replication"]["hypotheses"]}
    # By day 5 A has lost 0.4 days. By day 10 A has lost 0.9 and B has lost 2.
    assert rows["horizon"]["status"] == "Ordering reversed"
    assert "0.4 → -1.1 days" in rows["horizon"]["note"]
    assert "0.0%, 50.0%" in rows["censor"]["note"]
    raw["curves"][0]["steps"][0]["survival"] = 0.95
    with pytest.raises(ValueError):
        domain_evidence.resolve(raw)
