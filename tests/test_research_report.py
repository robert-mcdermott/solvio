"""What a report shows and what goes into its Word and PDF files."""

import io
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from solvio import report_files, research_report
from solvio.models import Turn
from solvio.research_report import blocks, markdown
from tests.test_code_chat import (  # noqa: F401
    desk,
    final,
    native_pool,
    png,
    program,
    result,
    shared,
)
from tests.test_lab_methods import bench  # noqa: F401
from tests.test_research_tasks import MAIN, ROBUST, lead, look, one_by_one, reported  # noqa: F401

pytestmark = pytest.mark.django_db


def ratio(name, value, low, high, **more):
    return dict(name=name, value=value, low=low, high=high, null=1, level=95, **more)


def step(*estimates, passed=True, **plan):
    plan = dict(result=dict(estimates=estimates), passed=passed, outputs=[], **plan)
    return SimpleNamespace(pk="t", plan=dict(generated=plan))


def pick(name, step=1):
    return SimpleNamespace(step=step, estimate=name)


HRS = (
    ratio("Hazard ratio, CEA high vs low", 2.05, 1.43, 2.95),
    ratio("HR per 10 units of PNI", 1.11, 0.86, 1.43),
)


def test_the_chart_takes_its_numbers_from_the_steps():
    chart, problems = research_report.chosen_estimates(
        [pick(e["name"]) for e in HRS], {1: step(*HRS)}
    )
    assert not problems and [r["value"] for r in chart["rows"]] == [2.05, 1.11]
    assert chart["caption"] == (
        "Main estimates. Each line is the 95% interval, and the dashed line at 1 means no effect. "
        "The axis is logarithmic."
    )
    # One estimate alone needs no chart, and a name that no step has is reported.
    chart, problems = research_report.chosen_estimates(
        [pick(HRS[0]["name"]), pick("Hazard ratio, sex")], {1: step(*HRS)}
    )
    assert chart is None and "no single estimate named “Hazard ratio, sex”" in problems[0]
    # Two numbers under one name can't be told apart.
    twice = step(HRS[0], dict(HRS[0], value=1.5))
    assert (
        "no single estimate"
        in research_report.chosen_estimates([pick(HRS[0]["name"])], {1: twice})[1][0]
    )


@pytest.mark.parametrize(
    "other",
    [
        ratio("Odds ratio, CEA high vs low", 2.4, 1.2, 4.1),
        dict(name="Difference in AUC", value=0.1, low=0.01, high=0.2, null=0),
    ],
)
def test_estimates_on_different_scales_do_not_share_a_chart(other):
    names = [pick(e["name"]) for e in (*HRS, other)]
    chart, problems = research_report.chosen_estimates(names, {1: step(*HRS, other)})
    assert [r["name"] for r in chart["rows"]] == [e["name"] for e in HRS]
    assert problems == ["The estimates in the chart are on different scales."]


def test_a_step_that_failed_its_checks_is_not_drawn():
    third = ratio("HR, adjusted", 2.1, 1.4, 3.0)
    names = [*(pick(e["name"]) for e in HRS), pick("HR, adjusted", 2)]
    chart, _ = research_report.chosen_estimates(
        names, {1: step(*HRS), 2: step(third, passed=False)}
    )
    assert len(chart["rows"]) == 2
    assert chart["caption"].endswith("Estimates from step 2 are left out because checks failed.")


@pytest.mark.parametrize(
    "rows",
    [
        list(HRS),
        # An unstable model, whose interval would flatten all others.
        [*HRS, ratio("HR, rare group", 3.1, 0.0004, 21000.0)],
        [dict(name="B minus A", value=0.0, low=0.0, high=0.0, null=0)] * 2,
        [dict(name="A" * 190, value=-3e-7, low=-5e-7, high=-1e-7, null=0, unit="mg/dL")] * 8,
        [
            dict(name=f"Survival at β ≥ {i}", value=40 + i, low=30, high=55, unit="%")
            for i in range(3)
        ],
    ],
)
def test_the_chart_can_always_be_drawn(rows):
    data = report_files.estimates_png(dict(rows=[dict(r, step=1) for r in rows]))
    image = Image.open(io.BytesIO(data))
    assert image.width == report_files.WIDTH and image.height > 200


def test_an_interval_that_is_far_wider_does_not_set_the_axis():
    wide = ratio("HR, rare group", 3.1, 0.0004, 21000.0)
    low, high = report_files.reach([*HRS, wide], 1, True)
    assert -6 < low < 0 < high < 6
    assert report_files.ticks(-0.2, 1.2, True) == [1, 1.5, 2, 3]
    assert report_files.ticks(-1.0, 7.4, False) == [0, 2, 4, 6]


@pytest.mark.parametrize(
    "value, low, high, shown",
    [
        (2, 1.417, 2.822, "2.00 (1.42 to 2.82)"),
        (3.0, -1.2, 7.2, "3.0 (-1.2 to 7.2)"),
        (0.0312, -0.0033, 0.0662, "0.031 (-0.003 to 0.066)"),
        (1234.5, 1100.2, 1400.9, "1,234 (1,100 to 1,401)"),
        (5, 5, 5, "5.00 (5.00 to 5.00)"),
    ],
)
def test_an_estimate_is_rounded_by_its_interval(value, low, high, shown):
    assert research_report.with_interval(dict(value=value, low=low, high=high)) == shown


def test_a_limit_near_no_effect_does_not_seem_to_lie_on_it():
    near = dict(value=-4.156, low=-8.278, high=-0.03473, null=0)
    assert research_report.with_interval(near) == "-4.16 (-8.28 to -0.03)"
    near = ratio("OR", 1.4, 1.002, 2.1)
    assert research_report.with_interval(near) == "1.400 (1.002 to 2.100)"
    assert research_report.with_interval(dict(near, low=1)) == "1.40 (1.00 to 2.10)"


def sure(said="high", *, main=(), findings=(1,), absent=(), doubts=(), plans=None):
    rows = [dict(main=True, steps=[1], result=r) for r in main]
    report = dict(answer="Yes.", findings=[dict(steps=list(findings))], doubts=list(doubts))
    absent = [dict(name=n, why="") for n in absent]
    plans = plans or {1: dict(passed=True, checks=[])}
    return research_report.certainty(said, "Clear.", report, dict(rows=rows), absent, plans)


def test_certainty_is_lowered_where_solvio_knows_a_reason():
    assert sure() == dict(level="high", why="Clear.")
    assert sure(main=["holds", "none"])["level"] == "high"
    failed = sure(plans={1: dict(passed=False, checks=[])})
    assert failed["level"] == "low" and failed["lowered"] == ["Checks of step 1 failed."]
    # A failed step that the answer doesn't rest on changes nothing.
    other = {1: dict(passed=True, checks=[]), 2: dict(passed=False, checks=[])}
    assert sure(plans=other)["level"] == "high"
    assert sure(main=["lost"])["level"] == "low" == sure(main=["split"])["level"]
    assert sure(main=["holds", "lost"])["level"] == "moderate"
    assert sure(absent=["age", "sex"])["lowered"] == ["The files don’t hold age and sex."]
    assert sure(doubts=[dict(text="", why="")])["level"] == "low"
    warned = sure(plans={1: dict(passed=True, checks=[dict(warning="Look")])})
    assert warned["lowered"] == ["There is a warning on step 1."]
    # It is never raised, and a reason that lowers nothing isn't shown.
    assert sure("low", absent=["age"]) == dict(level="low", why="Clear.")
    assert sure("certain") is None and sure("") is None


def test_a_long_list_of_groups_says_how_many_are_left_out():
    row = dict(file="a.csv", read=9, used=9, excluded=[])
    groups = [dict(label=f"g{i}", n=i) for i in range(23)]
    done = dict(
        step=1, title="Is it so?", method="A test.", assumes=["no copies.", "no order."], rows=[row]
    )
    record = dict(summary="Solvio ran it.", steps=[dict(done, groups=groups)])
    report = dict(answer="Yes.", findings=[], unsettled=[], tests=0, record=record)
    text = markdown(blocks(report, dict(steps=[]), "a", "a"))
    assert "g19: 19; and 3 more |" in text and "g20" not in text
    assert "**Step 1. Is it so?** A test. Assumptions: no copies; no order." in text


@pytest.mark.parametrize(
    "language, text, found",
    [
        (
            "python",
            "import numpy as np\nfrom sklearn.decomposition import PCA\n# import pandas",
            ["Python 3.12", "numpy", "scikit-learn"],
        ),
        (
            "r",
            'library(survival)\nrequire("lme4")\ndplyr::filter(x)',
            ["R", "dplyr", "survival", "lme4"],
        ),
    ],
)
def test_methods_name_the_packages_that_a_program_loads(language, text, found):
    listed = research_report.packages_in(text, language)
    assert len(listed) == len(found)
    assert all(a.startswith(b) for a, b in zip(listed, found, strict=True))


# The whole way


@pytest.fixture
def finished(lead):  # noqa: F811
    d = lead
    root = d.begin(("Main comparison", MAIN), ("Rank test", ROBUST))
    more = dict(
        name="Mean change, B minus A, blanks as zero", value=2.0, low=-1.0, high=5.0, null=0
    )
    for estimates in ([*result()["estimates"], more], result()["estimates"]):
        d.script.append(program("import numpy"))
        d.step()
        d.run(
            result(estimates=estimates, files=[dict(path="plot.png", caption="Change by arm")]),
            files={"plot.png": png(40, 30)},
        )
        d.script.append(final("B exceeded A by 3.0."))
        d.step()
        d.script.append(json_next(d, root))
        if d.script[-1] is None:
            d.script.pop()
            continue
        d.step()

    def write(**changes):
        d.script = [one_by_one(3), *([reported(**changes)] * 3)]
        d.step()
        return Turn.objects.get(pk=look(root)["report"])

    d.root, d.write = root, write
    return d


def json_next(d, root):
    from tests.test_research_tasks import block

    waiting = [s for s in look(root)["steps"] if s["state"] == "pending"]
    if waiting:
        return block(next=dict(step=2, question=ROBUST, why="As planned."))
    return block(next="report") if look(root)["state"] == "running" else None


NAMES = ("Mean change, B minus A", "Mean change, B minus A, blanks as zero")
FULL = dict(
    title="Change by treatment arm in trial.csv",
    certainty=dict(level="High", why="Only four people were analysed."),
    figures=[dict(step=1, file="plot.png")],
    chart=[dict(step=1, estimate=n) for n in NAMES],
)


def test_a_report_with_figures_can_be_downloaded(finished):
    d = finished
    turn = d.write(**FULL)
    assert turn.status == "complete", turn.notice
    report = turn.plan["generated"]["report"]
    # The writer was told which figures there are.
    assert '"figures": [{"file": "plot.png", "shows": "Change by arm"}]' in d.sent[-1][0]
    assert report["title"] == FULL["title"] and report["certainty"]["level"] == "high"
    assert [f["name"] for f in report["figures"]] == ["plot.png"] and report["figures"][0][
        "width"
    ] == 40
    assert [r["value"] for r in report["chart"]["rows"]] == [3.0, 2.0]
    assert report["record"]["steps"][0]["rows"] == [
        dict(file="trial.csv", read=5, used=4, excluded=[dict(reason="missing change", n=1)])
    ]
    assert "Python 3.12, numpy" in report["record"]["summary"]
    # The text that is copied says the same as the files.
    assert "**Certainty: high.** Only four people were analysed." in turn.answer
    assert "| 1 | 4 of 5 | 1 missing change | arm A: 2; arm B: 2 |" in turn.answer
    assert "**Figure 2** · Change by arm. From step 1." in turn.answer

    base = f"/api/code/tasks/{d.root.pk}/"
    word = d.client.get(base + "report.docx")
    assert (
        word.status_code == 200
        and "Change-by-treatment-arm-in-trial-csv.docx" in word["Content-Disposition"]
    )
    made = Document(io.BytesIO(word.content))
    text = "\n".join(p.text for p in made.paragraphs)
    assert made.paragraphs[0].text == FULL["title"] and "Goal. Did the treatment work" in text
    assert "Findings" in [p.text for p in made.paragraphs if p.style.name == "Heading 1"]
    assert len(made.inline_shapes) == 2 and len(made.tables) == 3
    # A figure can be read aloud, and a table repeats its header on the next page.
    drawn = [p.get("descr") for p in made.element.body.iter(qn("wp:docPr"))]
    assert drawn[0].startswith("Mean change, B minus A: 3.0 (-1.2 to 7.2).")
    assert made.tables[0].rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None

    paper = d.client.get(base + "report.pdf")
    assert paper.content.startswith(b"%PDF") and paper["Content-Type"] == "application/pdf"
    chart = d.client.get(base + "estimates.png")
    assert chart["Content-Type"] == "image/png" and chart["Content-Disposition"].startswith(
        "inline"
    )
    archive = zipfile.ZipFile(io.BytesIO(d.client.get(base + "bundle.zip").content))
    names = archive.namelist()
    assert {"REPORT.md", "REPORT.docx", "REPORT.pdf", "figures/figure-2.png"} <= set(names)
    assert "step-1-main-comparison/analysis.ipynb" in names
    assert "![Figure 1](figures/figure-1.png)" in archive.read("REPORT.md").decode()


def test_a_wrong_pick_does_not_reach_the_report(finished):
    turn = finished.write(
        title="An effect of 41.5 units",
        certainty=dict(level="high", why="The effect was 41.5 units."),
        figures=[dict(step=1, file="other.png")],
        chart=[dict(step=1, estimate="Effect of age"), dict(step=1, estimate=NAMES[0])],
    )
    assert "has no figure other.png" in finished.sent[-2][-1]
    report = turn.plan["generated"]["report"]
    assert turn.status == "complete" and report["title"] == "" and report["figures"] == []
    assert "chart" not in report and report["certainty"] == dict(level="high", why="")
    assert (
        finished.client.get(f"/api/code/tasks/{finished.root.pk}/estimates.png").status_code == 404
    )
    # Without a title, a file is named after the goal.
    word = finished.client.get(f"/api/code/tasks/{finished.root.pk}/report.docx")
    assert (
        Document(io.BytesIO(word.content)).paragraphs[0].text.startswith("Did the treatment work")
    )


def test_an_older_report_can_be_downloaded(finished):
    d = finished
    turn = d.write()
    report = turn.plan["generated"]["report"]
    for new in ("title", "certainty", "figures", "chart", "record"):
        report.pop(new, None)
    turn.save(update_fields=["plan"])
    word = d.client.get(f"/api/code/tasks/{d.root.pk}/report.docx")
    made = Document(io.BytesIO(word.content))
    # Who was analysed is worked out from the saved runs.
    assert made.tables[0].rows[1].cells[1].text == "4 of 5"
    assert d.client.get(f"/api/code/tasks/{d.root.pk}/report.pdf").status_code == 200


def test_a_report_is_private_and_only_there_when_finished(finished, django_user_model):
    d = finished
    address = f"/api/code/tasks/{d.root.pk}/report.docx"
    assert d.client.get(address).status_code == 404
    d.write()
    assert d.client.get(address).status_code == 200
    d.client.force_login(django_user_model.objects.create_user("someone-else"))
    assert d.client.get(address).status_code == 404


def test_a_file_has_the_date_where_the_reader_is(finished):
    d = finished
    turn = d.write()
    turn.started = datetime(2026, 3, 2, 3, 30, tzinfo=UTC)
    turn.save(update_fields=["started"])

    def dated(zone):
        data = d.client.get(f"/api/code/tasks/{d.root.pk}/report.docx", dict(tz=zone)).content
        return next(p.text for p in Document(io.BytesIO(data)).paragraphs if "2026" in p.text)

    assert dated("America/Los_Angeles") == "March 1, 2026"
    assert dated("Asia/Tokyo") == "March 2, 2026"
    for wrong in ("", "Mars/Base", "../../etc/passwd", "America", "a\0b", "x" * 5000):
        assert dated(wrong) == "March 2, 2026"


def test_files_survive_odd_text_and_broken_images():
    odd = "p < 0.05 & <b>β</b> ≥ 2 \x07\ud800 肿瘤 " + "x" * 300
    report = dict(
        answer=odd,
        findings=[dict(text=odd, steps=[1])],
        unsettled=[odd],
        next=[],
        tests=0,
        removed=0,
        figures=[dict(step=1, turn="t", name="a.png", caption=odd)],
    )
    # A table cell that is longer than a page.
    task = dict(steps=[dict(title=odd, state="failed", outcome="word " * 3000)])
    parts = list(blocks(report, task, "model-a", "model-a"))
    assert report_files.safe_png(b"not an image") is None
    assert report_files.safe_png(png(40, 30)[:45]) is None
    images = {1: (None, odd)}
    word = report_files.word(odd, [(odd, "Goal.")], parts, images)
    text = "\n".join(p.text for p in Document(io.BytesIO(word)).paragraphs)
    assert "p < 0.05 & <b>β</b> ≥ 2" in text and "\x07" not in text
    assert report_files.pdf(odd, [(odd, "Goal.")], parts, images).startswith(b"%PDF")
    assert "**Figure 1**" in markdown(parts)
