"""The rules behind the groups of a public study: what they choose, and what a reader is told."""

import asyncio
import csv
import io
import json

import pytest

from solvio import dataset_groups as groups
from solvio import research_report
from solvio.providers import ProviderError

ORIGIN = {"accession": "GSE900001", "title": "Airways of smokers", "low": 2.1, "high": 14.2}


def study(rows, facts=("status", "sex", "age"), **origin):
    """rows: title, then the facts in order. A blank fact stays blank."""
    text = io.StringIO()
    lines = csv.writer(text, lineterminator="\n")
    lines.writerow(["sample", "title", "source", "organism", "platform", *facts])
    for i, (title, *values) in enumerate(rows, 1):
        lines.writerow([f"GSM{i}", title, "Airway", "Homo sapiens", "GPL570", *values])
    return groups.read(text.getvalue().encode(), {**ORIGIN, **origin})


AIRWAYS = study(
    [
        ("Patient 1, first", "current", "female", "45 years"),
        ("Patient 1, second", "current", "female", "45 years"),
        ("Patient 2, first", "Current", "male", "61 years"),
        ("Patient 3, first", "never", "male", "38 years"),
        ("Patient 4, first", "never", "female", "70 years"),
        ("Patient 5, first", "former", "male", "55 years"),
        ("Patient 6, first", "", "male", "n/a"),
    ]
)


def rules(*named, every=(), **more):
    def test(fact, how, *values):
        return {"fact": fact, "test": how, "values": list(values)}

    return groups.Rules.model_validate(
        {
            "groups": [{"name": n, "all": [test(*t) for t in tests]} for n, *tests in named],
            "every": [test(*t) for t in every],
            **more,
        }
    )


CURRENT, NEVER = ("current", ("status", "is", "current")), ("never", ("status", "is", "never"))
PATIENT = {"fact": "title", "after": "patient ", "take": "number"}


def moved(record, card, moves):
    return groups.moved(record, card, rules(CURRENT, NEVER, moves=moves))


def sizes(card):
    return [g["samples"] for g in card["groups"]]


def test_a_rule_finds_every_spelling_and_leaves_the_rest_visible():
    card = groups.card(AIRWAYS, rules(CURRENT, NEVER, compare=1, person=PATIENT))
    # “Current” is another spelling. It is listed on its own, so that a reader can object.
    assert sizes(card) == [3, 2]
    assert [k["has"][0]["value"] for k in card["groups"][0]["kinds"]] == ["current", "Current"]
    assert [(k["has"][0]["value"], k["samples"]) for k in card["left"]] == [
        ("former", 1),
        (None, 1),
    ]
    assert [g["people"] for g in card["groups"]] == [2, 2]
    assert card["person"] == {
        "known": True,
        "blank": 0,
        "count": 4,
        "several": 0,
        "how": "the number in title after “patient”",
    }
    assert card["groups"][0]["rule"] == "status is “current”"


@pytest.mark.parametrize(
    "fact, test, values, found",
    [
        ("sex", "contains", ["male"], [3, 4, 6, 7]),
        ("sex", "is", ["MALE"], [3, 4, 6, 7]),
        ("sex", "is not", ["male"], [1, 2, 5]),
        ("age", "at least", ["55"], [3, 5, 6]),
        ("age", "less than", ["45 years"], [4]),
        ("age", "at most", ["45"], [1, 2, 4]),
        ("title", "is", ["Patient #, second"], [2]),
        ("title", "contains", ["patient 1"], [1, 2]),
        ("Status", "is", ["never", "former"], [4, 5, 6]),
    ],
)
def test_each_kind_of_test(fact, test, values, found):
    kinds, _ = groups.apply(AIRWAYS, rules(("chosen", (fact, test, *values))))
    chosen = sorted(i + 1 for k in kinds if k["group"] == 0 for i in k["members"])
    assert chosen == found


def test_codes_that_differ_only_in_a_sign_stay_apart():
    receptor = study([("a", "ER+"), ("b", "ER-"), ("c", "ER+")], facts=("er",))
    card = groups.card(
        receptor, rules(("positive", ("er", "is", "ER+")), ("n", ("er", "is", "ER-")))
    )
    assert sizes(card) == [2, 1]


def chosen(name, values, *tests, fact="fact"):
    """How many samples each of these tests finds, or why the rules are refused."""
    record = study([(f"s{i}", v) for i, v in enumerate(values)], facts=(name,))
    named = [(f"group {n}", (name, *test)) for n, test in enumerate(tests)]
    try:
        return sizes(groups.card(record, rules(*named)))
    except groups.Unclear as exc:
        return str(exc)


def test_none_is_a_treatment_among_words_and_a_blank_among_numbers():
    treated = ["none", "none", "none", "drug", "drug", "unknown"]
    assert chosen("treatment", treated, ("is", "drug"), ("is", "none")) == [2, 3]
    assert chosen("treatment", treated, ("is", "drug"), ("is not", "drug")) == [2, 3]
    record = study([(f"s{i}", v) for i, v in enumerate(treated)], facts=("treatment",))
    entry = groups.outline(record)["treatment"]
    assert entry == {"samples": 5, "values": {"none": 3, "drug": 2}}
    doses = ["1", "2", "none", "4"]
    assert "No sample" in chosen("dose", doses, ("is", "1"), ("is", "none"))
    assert chosen("dose", doses, ("at most", "2"), ("is not", "1", "2")) == [2, 1]


def test_numbers_are_read_as_they_are_written():
    fractions = ["1.0E-4", "5e-05", "0.5", "0.7", ".9"]
    assert chosen("altered", fractions, ("at least", "0.5"), ("less than", "0.5")) == [3, 2]
    doses = ["1,200 mg", "800 mg", "2,500 mg", "90 mg"]
    assert chosen("dose", doses, ("at least", "500"), ("less than", "500")) == [3, 1]
    assert groups.leading("1,20") == 1 and groups.leading("-3.5 C") == -3.5


@pytest.mark.parametrize(
    ("values", "part", "found"),
    [
        (["4 weeks", "14 weeks", "24 weeks", "after 4 weeks"], "4 weeks", 2),
        (["4h", "24h", "1.4h", "x 4h"], "4h", 2),
        (["Day 1", "Day 11", "Day 1.5", "Day 1, morning"], "day 1", 2),
        (["7 days", "-7 days", "day -7 days", "post-7 days"], "7 days", 2),
        (["1,200 mg", "200 mg"], "200 mg", 1),
        (["Smoker 1", "Smoker 12", "Never 3"], "smoker #", 2),
        (["tumors", "non-tumor", "Tumor 3"], "tumor", 3),
    ],
)
def test_a_number_in_a_text_is_never_the_end_or_start_of_another(values, part, found):
    assert chosen("time", [*values, "other"], ("contains", part), ("is", "other")) == [found, 1]


def test_a_minus_is_a_part_of_a_value():
    copies = ["2", "0", "1", "2"]
    assert "No sample" in chosen("copies", copies, ("is", "-2"), ("is", "0"))
    assert "No sample" in chosen("time", ["day 7", "day 0"], ("is", "day -7"), ("is", "day 0"))
    cells = ["CD4+", "CD4-", "CD8", "CD4-"]
    assert "No sample" in chosen("cells", cells, ("is", "CD4"), ("is", "CD8"))
    assert (
        chosen("cells", cells, ("is", "cd4 -"), ("is", "CD8"))
        == "No sample has “cd4 -” as its cells."
    )
    assert chosen("stage", ["pre-treatment", "post"], ("is", "pre treatment"), ("is", "post")) == [
        1,
        1,
    ]


def test_moves_follow_their_group_when_a_model_writes_the_groups_in_another_order():
    rows = [("a", "tumor"), ("b", "tumor"), ("c", "normal"), ("d", "normal"), ("e", "metastasis")]
    record = study(rows, facts=("tissue",))
    tumor, normal = (("tumor", ("tissue", "is", "tumor")), ("normal", ("tissue", "is", "normal")))
    first = groups.card(record, rules(tumor, normal, compare=1))
    left = first["left"][0]["id"]
    before = groups.Rules.model_validate({**first["rules"], "moves": {left: 0}})
    again = groups.card(record, rules(normal, tumor, compare=0))
    kept = groups.moved(record, again, before)
    assert [(g["name"], g["samples"]) for g in kept["groups"]] == [("normal", 2), ("tumor", 3)]
    # A group with another name can hold something else.
    other = groups.card(record, rules(normal, ("cancer", ("tissue", "is", "tumor")), compare=0))
    assert groups.moved(record, other, before) is None


def test_a_sample_without_a_person_does_not_hide_the_repeated_ones():
    rows = [(f"s{g}{p}{k}", g, f"{g}{p}") for g in ("tumor", "normal") for p in "123" for k in "ab"]
    record = study([*rows, ("extra", "tumor", "")], facts=("tissue", "patient"))
    named = (("tumor", ("tissue", "is", "tumor")), ("normal", ("tissue", "is", "normal")))
    card = groups.card(record, rules(*named, compare=1, person={"fact": "patient"}))
    told = groups.repeated(groups.kept(card))
    assert "Some people gave several samples to one group" in told
    assert "1 sample has no person" in told


def test_a_number_that_the_study_is_about_stays_in_a_title():
    rats = study(
        [(f"Control, {m} months, rep {n}",) for m in (1, 3) for n in range(1, 5)], facts=()
    )
    listed = groups.outline(rats)["title"]
    assert set(listed["values"]) == {
        f"Control, {m} months, rep {n}" for m in (1, 3) for n in range(1, 5)
    }
    many = study(
        [(f"Control, {m} months, rep {n}",) for m in (1, 3) for n in range(1, 11)], facts=()
    )
    assert groups.outline(many)["title"]["patterns"] == {
        "Control, 1 months, rep #": 10,
        "Control, 3 months, rep #": 10,
    }
    card = groups.card(
        many,
        rules(
            ("late", ("title", "is", "Control, 3 months, rep #")),
            ("early", ("title", "is", "Control, 1 months, rep #")),
        ),
    )
    assert sizes(card) == [10, 10]
    # A # in the title itself is not a number.
    odd = study([("Tumor #1",), ("Tumor #2",), ("Normal #1",)], facts=())
    card = groups.card(
        odd, rules(("t", ("title", "is", "Tumor ##")), ("n", ("title", "contains", "normal")))
    )
    assert sizes(card) == [2, 1]


@pytest.mark.parametrize(
    "wrong, says",
    [
        (rules(("a", ("weight", "is", "1")), NEVER), "not a recorded fact"),
        (rules(("a", ("status", "is", "heavy")), NEVER), "No sample has “heavy”"),
        (rules(("a", ("status", "at least", "3")), NEVER), "as a number"),
        (rules(CURRENT, ("women", ("sex", "is", "female"))), "2 samples are in two groups"),
        (
            rules(CURRENT, NEVER, every=[("sex", "is", "female"), ("age", "is", "38 years")]),
            "No sample is in",
        ),
        (rules(CURRENT, NEVER, compare=2), "names no group"),
        (rules(CURRENT, ("rest",)), "a rule of its own"),
        (rules(CURRENT, NEVER, person={"fact": "source"}), "tell people apart"),
        (rules(CURRENT, NEVER, moves={"0" * 12: 1}), "changed"),
    ],
)
def test_rules_that_cannot_be_right_are_refused(wrong, says):
    with pytest.raises(groups.Unclear, match=says):
        groups.apply(AIRWAYS, wrong)


def test_a_person_moves_a_kind_and_the_record_keeps_it():
    first = groups.card(AIRWAYS, rules(CURRENT, NEVER, compare=1))
    former = next(k for k in first["left"] if k["has"][0]["value"] == "former")
    spelled = first["groups"][0]["kinds"][1]
    card = moved(AIRWAYS, first, {former["id"]: 1, spelled["id"]: -1})
    assert sizes(card) == [2, 3]
    made = groups.kept(card, ORIGIN)
    assert made["groups"][0]["removed"] == ["status: Current (1)"]
    assert made["groups"][1]["added"] == ["status: former (1)"]
    assert (made["left"], made["total"]) == (2, 7)
    text = "\n".join(groups.written(made | {"file": groups.NAME}))
    assert "You added status: former (1)" in text and "You left out status: Current (1)" in text
    # A move to nowhere, or one of samples that no longer belong together, isn't carried over.
    assert moved(AIRWAYS, first, {"f" * 12: 0}) is None


def test_samples_without_values_are_left_out_and_stay_out():
    some = study(
        [("a", "x", "no"), ("b", "x", "yes"), ("c", "y", "yes")], facts=("kind", "has_values")
    )
    first = groups.card(some, rules(("x", ("kind", "is", "x")), ("y", ("kind", "is", "y"))))
    assert sizes(first) == [1, 1]
    (left,) = first["left"]
    assert left["unusable"]
    assert moved(some, first, {left["id"]: 0}) is None


def test_other_facts_show_what_else_differs():
    hospitals = study(
        [
            (f"s{i}", "case" if i < 4 else "control", "Lyon" if i < 4 else "Oslo", i + 40)
            for i in range(8)
        ],
        facts=("group", "hospital", "age"),
    )
    card = groups.card(
        hospitals,
        rules(
            ("case", ("group", "is", "case")),
            ("control", ("group", "is", "control")),
            beside=["age"],
        ),
    )
    assert [(b["fact"], b["chosen"], b["apart"], b["warn"]) for b in card["beside"]] == [
        ("age", True, True, True),
        ("hospital", False, True, True),
    ]
    assert [b["groups"] for b in card["beside"]] == [
        ["median 41.5 (40 to 43)", "median 45.5 (44 to 47)"],
        ["Lyon (4)", "Oslo (4)"],
    ]


def test_a_fact_that_only_repeats_the_groups_is_no_warning():
    polyps = study(
        [
            (f"s{i}", tissue, source, size)
            for i in range(8)
            for tissue, source, size in [
                ("adenoma", "Human colorectal adenomas", f"{i % 3 + 1} cm")
                if i < 4
                else ("normal", "Human colonic normal mucosa", "0.2 cm")
            ]
        ],
        facts=("tissue", "material", "size"),
    )
    card = groups.card(
        polyps,
        rules(
            ("adenoma", ("tissue", "is", "adenoma")),
            ("normal mucosa", ("tissue", "is", "normal")),
        ),
    )
    assert {b["fact"]: (b["apart"], b["warn"]) for b in card["beside"]} == {
        # The same in other words.
        "material": (False, False),
        # A sign of the same condition, or not. It is said without an alarm.
        "size": (True, False),
    }


@pytest.mark.parametrize(
    "values, says",
    [
        (["23", "32", None], "median 27.5 (23 to 32), 1 not recorded"),
        (["2", "2", "3"], "2 (2), 3 (1)"),
        (["a", "a", "b", "c", "d", "e", "f", "a"], "a (3), b (1), c (1), d (1), other (2)"),
        ([None, None], "not recorded"),
    ],
)
def test_a_fact_is_summed_up_in_a_few_words(values, says):
    assert groups.summed_up(values) == says


@pytest.mark.parametrize(
    "low, high, whole, says",
    [
        (0, 81234, True, "read counts"),
        (2.1, 14.2, False, "look log-transformed already"),
        (-6.5, 7, False, "may be centered"),
        (0.4, 52000, False, "from 0.4 to 52,000, so they don’t look log-transformed"),
        (None, None, False, ""),
    ],
)
def test_the_scale_of_the_values_is_said(low, high, whole, says):
    said = groups.scale({"low": low, "high": high, "whole": whole})
    assert says in said and bool(says) == bool(said)


def confirmed(chosen=None, **origin):
    card = groups.card(AIRWAYS, chosen or rules(CURRENT, NEVER, compare=1, person=PATIENT))
    return groups.kept(card, {**ORIGIN, **origin}) | {"file": groups.NAME}


def test_the_program_names_genes_and_turns_the_table():
    def values(*columns, **more):
        return {"name": "v.csv", "columns": [{"name": c} for c in columns]} | more

    probes = values("probe", "gene", "GSM1", study="GSE1")
    text = groups.guide({"grouping": confirmed(), "files": [probes]})
    assert "Each row of v.csv is a probe, and several" in text and '"TP53 (201746_at)"' in text
    assert f's.read("{groups.NAME}")' in text
    large = probes | {"mounted": True, "rows": 54_000}
    assert "v.csv fits in memory" in groups.guide({"grouping": confirmed(), "files": [large]})
    for more in ({"rows": None}, {"wide": {"columns": 3000}}, {"mounted": False}):
        assert "fits in memory" not in groups.guide({"files": [large | more]})
    counts = values("gene_id", "gene", "GSM1", study="GSE1")
    text = groups.guide({"grouping": confirmed(), "files": [counts]})
    assert "Each row of v.csv is a gene. In every label" in text and 'v["gene_id"]' in text
    # Without confirmed samples there is no table of groups to join.
    text = groups.guide({"files": [probes]})
    assert "highest average" in text and "s.turn" not in text
    for other in (values("gene", "GSM1", study="GSE1"), values("probe", "gene")):
        assert groups.guide({"files": [other]}) == ""


def test_the_program_gets_a_table_and_the_rules_for_it():
    chosen = rules(CURRENT, NEVER, compare=1, person=PATIENT)
    data = groups.table(AIRWAYS, *groups.apply(AIRWAYS, chosen), chosen).decode()
    assert data.splitlines() == [
        "sample,group,person",
        "GSM1,current,P1",
        "GSM2,current,P1",
        "GSM3,current,P2",
        "GSM4,never,P3",
        "GSM5,never,P4",
    ]
    text = groups.guide({"grouping": confirmed()})
    assert "Subtract “never” from “current”" in text
    assert "Never count these as separate people" in text and "paired analysis" not in text
    assert "look log-transformed already" in text
    assert groups.guide({}) == ""
    # Without people, the answer has to say what was assumed.
    text = groups.guide({"grouping": confirmed(rules(CURRENT, NEVER))})
    assert "doesn't record whether one person" in text and "person where" not in text


def test_a_question_can_divide_the_only_confirmed_group():
    files = [{"name": "GSE1_samples.csv", "version": "v1", "columns": []}]
    text = groups.guide({"grouping": confirmed(rules(CURRENT)) | {"samples": "v1"}, "files": files})
    assert "There is one confirmed group." in text and "Subtract" not in text
    assert '"file": "GSE1_samples.csv" and "where":\n{"TP53 mutated": "yes"}' in text
    two = confirmed(rules(CURRENT, NEVER)) | {"samples": "v1"}
    assert "one confirmed group" not in groups.guide({"grouping": two, "files": files})


class Used:
    def __init__(self, label, file=groups.NAME, **where):
        self.label, self.file, self.where = label, "in/" + file, where


class Result:
    def __init__(self, *found):
        self.groups = found


def test_a_result_has_to_rest_on_the_confirmed_groups():
    plan = {"grouping": confirmed()}
    both = Result(Used("Current", group="current"), Used("Never", group="never"))
    program = "pd.read_csv('in/groups.csv')"
    assert groups.check(plan, both, program) == [{"name": groups.USED, "problems": []}]
    (found,) = groups.check(plan, both, "pd.read_csv('in/samples.csv')")
    assert "doesn’t read in/groups.csv" in found["problems"][0]
    (found,) = groups.check(plan, Result(both.groups[0]), program)
    assert "doesn’t list “never”" in found["problems"][0]
    # A step can be about fewer samples, and a question without groups has no such check.
    assert not groups.check(plan | {"background": {}}, Result(), program)[0]["problems"]
    assert groups.check({}, both, program) == []
    assert groups.check({"unconfirmed": True}, both, program)[0]["warning"] == groups.CHOSEN


# What the model says


def replies(monkeypatch, *said):
    sent, waiting = [], list(said)

    async def generate(system, messages, **options):
        assert system == groups.FIND
        sent.append([m["content"] for m in messages])
        item = waiting.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item if isinstance(item, str) else json.dumps(item)

    monkeypatch.setattr(groups, "generate", generate)
    monkeypatch.setattr(groups, "space", lambda route: 50_000)
    monkeypatch.setattr(groups, "reply_room", lambda route: 4000)
    return sent


def propose(question="Compare current with never smokers.", **more):
    return asyncio.run(groups.propose(None, AIRWAYS, question, **more))


def said(chosen, kind="groups"):
    return {"kind": kind, "why": "", **chosen.model_dump(exclude={"moves"})}


def test_the_model_sees_what_its_rules_did_and_corrects_them(monkeypatch):
    first, better = rules(CURRENT, NEVER), rules(CURRENT, NEVER, every=[("sex", "is", "female")])
    sent = replies(monkeypatch, said(first), said(better), said(better))
    kind, why, card = propose()
    assert (kind, why, sizes(card)) == ("groups", "", [2, 1])
    assert '"left_out"' in sent[1][-1] and "former" in sent[1][-1]
    assert len(sent) == 3


def test_the_same_rules_twice_end_the_look(monkeypatch):
    sent = replies(monkeypatch, said(rules(CURRENT, NEVER)), said(rules(CURRENT, NEVER)))
    assert sizes(propose()[2]) == [3, 2]
    assert len(sent) == 2


def test_rules_that_fail_go_back_with_the_reason(monkeypatch):
    wrong = rules(("current", ("status", "is", "smoking")), NEVER)
    good = said(rules(CURRENT, NEVER))
    sent = replies(monkeypatch, said(wrong), good, good)
    assert sizes(propose()[2]) == [3, 2]
    assert "No sample has “smoking”" in sent[1][-1]
    replies(monkeypatch, "no JSON", said(wrong), said(wrong))
    kind, why, card = propose()
    assert (kind, card) == ("unclear", None) and "smoking" in why


def test_what_is_not_recorded_is_said_and_never_replaced(monkeypatch):
    missing = {"kind": "missing", "why": "The study doesn’t record weight."}
    sent = replies(monkeypatch, missing, missing)
    assert propose("Compare heavy with light people.") == ("missing", missing["why"], None)
    assert sent[1][-1] == groups.SURE
    replies(monkeypatch, {"kind": "none"})
    assert propose("How many genes were measured?") == ("none", "", None)


def test_a_wrong_person_rule_does_not_cost_the_groups(monkeypatch):
    chosen = said(rules(CURRENT, NEVER, person={"fact": "source"}))
    replies(monkeypatch, chosen, chosen)
    _, _, card = propose()
    assert sizes(card) == [3, 2] and not card["person"]["known"]


@pytest.mark.parametrize(
    ("names", "after", "known"),
    [
        # Numbered throughout: 102T, 103N and so on. Two numbers occur twice by chance.
        (["1T", "2N", "3T", "4N", "5T", "6N", "7T", "8N", "9T", "10N", "5N", "10T"], "", False),
        # A tumor and the normal tissue of the same people.
        (["1T", "1N", "2T", "2N", "3T", "3N", "4T", "5T"], "", True),
        # Everyone is in one group, or the name says that it is a patient.
        (["1T", "2N", "3T", "4N", "5T", "6N"], "", True),
        ([f"patient {n}" for n in ("1T", "2N", "3T", "4N", "5T", "6N", "1N")], "patient", True),
    ],
)
def test_samples_that_are_numbered_throughout_are_not_people(monkeypatch, names, after, known):
    record = study(
        [(n, "tumor" if n.endswith("T") else "normal") for n in names], facts=("tissue",)
    )
    chosen = rules(
        ("tumor", ("tissue", "is", "tumor")),
        ("normal", ("tissue", "is", "normal")),
        person={"fact": "title", "after": after, "take": "number"},
    )
    replies(monkeypatch, said(chosen), said(chosen))
    _, _, card = asyncio.run(groups.propose(None, record, "Compare tumors with normal tissue."))
    assert card["person"]["known"] == known and sum(sizes(card)) == len(names)


@pytest.mark.parametrize(
    ("several", "said", "text"),
    [(1, "1 of 20 people", "One person has"), (9, 'adjust=["person"]', "9 people have")],
)
def test_a_few_people_in_both_groups_are_no_pairs(several, said, text):
    made = confirmed()
    made["person"] |= dict(known=True, blank=0, count=20, several=several)
    assert said in groups.repeated(made)
    assert f"- {text} samples in more than one group." in groups.written(made)


def test_the_range_of_the_values_says_what_was_measured():
    assert groups.in_words("from 3.7 to 15, so they look log-transformed already") == (
        "The study’s gene values go from 3.7 to 15, so they look log-transformed already."
    )
    assert groups.in_words("whole numbers from 0 to 9").startswith("The study’s gene values are ")


def test_a_wish_goes_along_with_the_earlier_groups(monkeypatch):
    good = said(rules(CURRENT, NEVER))
    first = groups.card(AIRWAYS, rules(CURRENT, NEVER))
    former = next(k for k in first["left"] if k["has"][0]["value"] == "former")
    earlier = moved(AIRWAYS, first, {former["id"]: 1})
    sent = replies(monkeypatch, good, good)
    propose(earlier=earlier, comment="Women only")
    asked = json.loads(sent[0][0])
    assert asked["the_researcher_wants_this_changed"] == "Women only"
    assert "moves" not in asked["your_earlier_rules"]
    assert "The researcher moved these here." in sent[0][0]


def test_a_model_that_fails_is_reported(monkeypatch):
    replies(monkeypatch, ProviderError("away"))
    with pytest.raises(ProviderError):
        propose()


def test_a_count_in_a_name_is_dropped(monkeypatch):
    chosen = said(rules(("current (n = 12)", ("status", "is", "current")), NEVER))
    replies(monkeypatch, chosen, chosen)
    assert propose()[2]["groups"][0]["name"] == "current"


def test_a_table_without_samples_is_refused():
    for data in (b"probe,gene\n1,2\n", b"sample,title\n", b""):
        with pytest.raises(groups.Unclear):
            groups.read(data, ORIGIN)


def test_a_report_says_who_chose_the_samples():
    said = groups.recorded({"grouping": confirmed()})
    assert said["title"].startswith("Groups the researcher confirmed · GSE")
    assert said["lines"][0].startswith("current: 3 samples of 2 people. Rule: status is")
    assert not any("ou confirmed" in line or line.startswith("-") for line in said["lines"])
    assert "didn’t confirm them" in groups.recorded({"unconfirmed": True})["lines"][0]
    assert groups.recorded({}) is None
    parts = dict(answer="a", findings=[], unsettled=[], next=[], tests=0, removed=0)
    shown = list(
        research_report.blocks(
            parts | {"samples": said}, dict(steps=[], notes=[], approach=""), "m", "m"
        )
    )
    assert ("h", said["title"]) in shown and ("list", said["lines"]) in shown


def test_the_table_behind_the_samples_is_known_by_its_version():
    files = [
        {"name": "GSE1_values.csv", "version": "v"},
        {"name": "GSE1_samples.csv", "version": "s"},
        {"name": groups.NAME},
    ]
    plan = {"grouping": {"file": groups.NAME, "samples": "s"}, "files": files}
    assert groups.sources(plan) == (groups.NAME, "GSE1_samples.csv")
    assert groups.sources({"grouping": {"file": groups.NAME}, "files": files[:1]})[1] == ""
    assert groups.sources({"files": files}) is None
