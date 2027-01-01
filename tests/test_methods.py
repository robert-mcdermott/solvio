"""How Solvio's tested methods reach a program, and how wide tables are described."""

import ast
import base64
import hashlib
import io
import json
import re
import sys
import time
import zipfile

import pytest

from solvio import code_chat, code_checks, code_contract, code_stress, methods
from solvio.code_contract import Estimate, Result
from solvio.models import CodeInput, CodeRun, Turn
from tests.test_code_chat import desk, final, png, program, result  # noqa: F401
from tests.test_code_checks import WORK, checked, repeats, trial
from tests.test_lab_compute import native_pool, shared  # noqa: F401
from tests.test_lab_methods import PROGRAM, bench  # noqa: F401
from tests.test_research_tasks import MAIN, lead, planned  # noqa: F401

pytestmark = pytest.mark.django_db

USES = 'import sys; sys.path.insert(0, "in")\nfrom solvio_v1 import Study\ns = Study()\ns.pca(d, x)\ns.save()'


def wide(genes=500, rows=6):
    head = ["sample", "arm", "age", *(f"GENE{i}" for i in range(genes)), "site_code"]
    body = [
        [f"S{r}", "AB"[r % 2], 40 + r, *(round(r + i / 7, 2) for i in range(genes)), "north"]
        for r in range(rows)
    ]
    body[2][10] = ""
    return "\n".join(",".join(map(str, line)) for line in [head, *body]).encode()


def test_only_a_program_that_asks_gets_the_methods():
    assert methods.attached("import pandas") == {} and methods.used(".pca(") == []
    # A version that doesn't exist fails in the container, where the model can correct it.
    assert methods.attached("from solvio_v99 import Study") == {}
    assert list(methods.attached(USES)) == ["solvio_v1.py"]
    # Each version builds on the ones before it, so they travel together.
    needed = methods.attached(f"from solvio_v{methods.CURRENT} import Study")
    assert sorted(needed) == [f"solvio_v{v}.py" for v in range(1, methods.CURRENT + 1)]
    assert methods.used(USES + "\ns.embed(d, x)\ns.pca(d, y)") == [
        "principal components",
        "UMAP or t-SNE map",
    ]


def test_a_released_version_never_changes():
    """Saved methods and old answers depend on it. Put changes in a new file, with a new number."""
    sums = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in methods.FOLDER.glob("v*.py")
    }
    assert sums == {
        "v1.py": "ba11c05df5fd9c64508aa1f1a45752330e4fe748fcd4032e758c3fa026eb7677",
        "v2.py": "7f83ea5ba71de659b2e785419e844ca21dac275a3150f757cf07b40029b665fe",
        "v3.py": "26e7c3ee64aaba5fa9a10257a862df657dec769e5ad261d61dccdc71114a23dd",
        "v4.py": "b9fc29458966bb73ec57f20aa9b17da1a250b34003b9cd17a60a75dca7896ca0",
        "v5.py": "c27495fa40a50daec625ddb9c98bf1c596e9ece68a205844c713215818816a6f",
    }


def test_the_guide_matches_the_methods():
    """Every call and argument that a model is shown must exist."""
    known = {}
    for v in range(1, methods.CURRENT + 1):
        tree = ast.parse((methods.FOLDER / f"v{v}.py").read_text())
        study = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Study")
        for f in study.body:
            if isinstance(f, ast.FunctionDef):
                # One that passes on **more still takes the arguments of the earlier version.
                before = known.get(f.name, set()) if f.args.kwarg else set()
                known[f.name] = before | {a.arg for a in f.args.args + f.args.kwonlyargs}
    calls = re.findall(r"\bs\.(\w+)\(((?:[^()]|\([^()]*\))*)\)", methods.GUIDE + methods.CELLS)
    assert {name for name, _ in calls} >= {
        *methods.NAMES,
        "read",
        "save",
        "covers",
        "estimate",
        "cells",
        "expression",
    }
    for name, given in calls:
        assert name in known, name
        for word in re.findall(r"(\w+)=", re.sub(r'"[^"]*"', "", given)):
            assert word in known[name], (name, word)
    assert f"solvio_v{methods.CURRENT}" in methods.GUIDE


def test_the_methods_travel_with_the_program(desk):  # noqa: F811
    d = desk
    turn = Turn.objects.get(pk=d.ask().json()["id"])
    d.script = [program(USES), final("B exceeded A by 3.0 (95% interval −1.2 to 7.2, p = 0.087).")]
    d.step()
    # The question reaches the model with the guide, and the job with the file.
    assert (
        f"from solvio_v{methods.CURRENT} import Study" in d.sent[0][0]
        and "umap-learn" in d.sent[0][0]
    )
    job = d.run(result(), files={"plot.png": png()})
    sent = {f["name"]: base64.b64decode(f["data"]) for f in job["files"]}
    assert list(sent) == ["trial.csv", "solvio_v1.py"]
    assert sent["solvio_v1.py"] == (methods.FOLDER / "v1.py").read_bytes()
    d.step()
    turn.refresh_from_db()
    plan = turn.plan["generated"]
    assert plan["tested"] == ["principal components"]
    assert plan["passed"], plan["checks"]
    assert [f["name"] for f in plan["files"]] == ["trial.csv"]
    assert "**Solvio’s tested methods** · principal components." in turn.answer
    packed = d.client.get(f"/api/code/analyses/{turn.pk}/bundle.zip")
    names = zipfile.ZipFile(io.BytesIO(packed.content)).namelist()
    assert "in/solvio_v1.py" in names and "analysis.py" in names


def test_a_version_brings_the_ones_it_builds_on():
    newest = USES.replace("solvio_v1", "solvio_v2") + "\ns.counts(d, x)\nt.value_counts()"
    assert list(methods.attached(newest)) == ["solvio_v1.py", "solvio_v2.py"]
    assert methods.used(newest) == ["principal components", "comparison of sequencing counts"]
    assert methods.used(newest.replace("s.counts(d, x)", "")) == ["principal components"]
    # A branch for other data was not used. The output can't add a method that the text lacks.
    ran = "a table\nTested methods that ran: counts, heatmap\n"
    assert methods.used(newest, ran) == ["comparison of sequencing counts"]


def test_the_model_is_told_which_r_packages_the_image_has():
    """The Containerfile installs what the model is told, and the check loads it."""
    folder = code_chat.LOCK.parent
    installed = (folder / "Containerfile").read_text()
    loaded = (folder / "check_containment.py").read_text()
    for (
        name
    ) in "lmerTest ggrepel pheatmap limma statmod edgeR DESeq2 sva org.Hs.eg.db GO.db".split():
        assert re.search(rf"{re.escape(name)} \d", code_chat.R_PACKAGES), name
        assert re.search(rf"\br-(cran|bioc)-{re.escape(name.lower())}\b", installed), name
        assert f'"{name}"' in loaded, name


def test_an_r_question_gets_no_python_methods(desk):  # noqa: F811
    d = desk
    d.ask(language="r")
    d.script = [program("print('hello')", tag="r")]
    d.step()
    assert "import Study" not in d.sent[0][0]
    assert "DESeq2 1.38.3" in d.sent[0][0] and "not installed in R: apeglm" in d.sent[0][0]
    assert [f["name"] for f in d.run(result())["files"]] == ["trial.csv"]


def test_a_saved_method_keeps_its_version(bench, monkeypatch):  # noqa: F811
    d = bench
    code = 'import sys; sys.path.insert(0, "in")\nfrom solvio_v1 import Study\n' + PROGRAM
    monkeypatch.setattr("tests.test_lab_methods.PROGRAM", code)
    # A newer version changes nothing for a method that was saved with this one.
    assert methods.CURRENT > 1
    method, _ = d.save()
    assert "solvio_v1" in method.program
    assert d.use(method).status_code == 202
    d.step()
    assert "solvio_v1.py" in {f["name"] for f in d.run(result(files=[]))["files"]}


def test_the_second_program_is_written_without_them(desk):  # noqa: F811
    d = desk
    turn = Turn.objects.get(pk=d.ask(check=True).json()["id"])
    named = checked()
    named["estimates"][0]["how"] = "Hodges-Lehmann estimate of the shift."
    d.script = [program(USES), final("B exceeded A by 3.0."), program("print('second')")]
    d.step()
    d.run(named, files={"plot.png": png()})
    d.step()
    d.step()
    second = d.sent[-1][0]
    assert "Another analyst has already answered" in second and "import Study" not in second
    # Many features need a method that borrows strength between them, whatever the first one used.
    assert "never separate t-tests" in second
    assert '"definition": "Hodges-Lehmann estimate of the shift."' in second
    turn.refresh_from_db()
    words = code_chat.write_up(turn.plan["generated"], turn.model)
    assert "**What the estimates mean** · Mean change, B minus A: Hodges-Lehmann" in words
    # Repeat runs need the file as well.
    repeat = CodeRun.objects.get(turn=turn, plan__purpose="repeat")
    assert {f["name"] for f in repeat.plan["files"]} >= {"solvio_v1.py", "solvio_checks.json"}


def test_repeat_runs_find_the_methods(tmp_path, monkeypatch):
    code = 'import sys; sys.path.insert(0, "in")\nimport solvio_v1\n' + WORK
    code = code.replace("COPIES", "solvio_v1.ONE").replace("CHANGE", "")
    monkeypatch.setattr(methods, "attached", lambda program: {"solvio_v1.py": b"ONE = 1\n"})
    (tmp_path / "in").mkdir()
    (tmp_path / "in/solvio_v1.py").write_bytes(b"ONE = 1\n")
    real = type(tmp_path).mkdir
    monkeypatch.setattr(
        type(tmp_path), "mkdir", lambda p, *a, **k: real(p, *a, **{**k, "exist_ok": True})
    )
    checks = repeats(tmp_path, monkeypatch, code, data=trial())
    assert not any(c["problems"] or c.get("skipped") for c in checks.values()), checks


def test_a_wide_table_is_described_by_its_pattern():
    p = code_contract.profile("e.csv", wide())
    assert p["rows"] == 6 and len(p["columns"]) == 31
    assert [c["name"] for c in p["columns"][:4]] == ["sample", "arm", "age", "GENE0"]
    # A text column is listed wherever it stands.
    assert p["columns"][-1]["name"] == "site_code"
    assert p["wide"] == dict(
        columns=504, unlisted=473, numeric=473, blank=0,
        first=[f"GENE{i}" for i in range(27, 33)], last=["GENE497", "GENE498", "GENE499"],
    )  # fmt: skip
    told = code_contract.columns_of(p)
    assert told["more_columns"].startswith("473 more, all numeric, 0 blank entries: GENE27, ")
    assert len(json.dumps(told)) < 4000
    every = code_contract.profile("e.csv", wide(), every=True)
    assert len(every["columns"]) == 504 and "wide" not in every
    with pytest.raises(code_contract.Unreadable, match="60,000 columns"):
        code_contract.profile("e.csv", wide(60_000, 3))


def test_a_wide_table_can_be_asked_about(desk, monkeypatch):  # noqa: F811
    d = desk
    seen = d.upload("e.csv", wide()).json()
    assert seen["wide"]["columns"] == 504
    turn = Turn.objects.get(pk=d.ask("Run a PCA", files=[seen["id"]], requirements=[]).json()["id"])
    d.script = [program(USES), final("B exceeded A by 3.0.")]
    d.step()
    assert "473 more, all numeric" in d.sent[0][0] and "GENE200" not in d.sent[0][0]
    made = result(
        rows=[dict(file="e.csv", read=6, used=6, excluded=[])],
        groups=[dict(label="A", file="e.csv", where={"arm": "A"}, n=3)],
        requirements=[dict(asked="PCA", done=True, how="done")],
        files=[],
    )
    # A gene that isn't listed is still a column.
    made["estimates"][0]["shuffle"] = ["GENE200"]
    d.run(made)
    d.step()
    turn.refresh_from_db()
    assert turn.plan["generated"]["passed"], turn.plan["generated"]["checks"]
    plan = turn.plan["generated"]
    contents = {f["name"]: bytes(CodeInput.objects.get(pk=f["input"]).data) for f in plan["files"]}
    run = CodeRun.objects.get(pk=plan["run"])
    _, extra = code_checks.repeat_job(run, 1.0, plan, Result.model_validate(made), contents)
    assert json.loads(extra["solvio_checks.json"])["files"][0]["shuffle"] == [["GENE200"]]
    refused = d.client.post(
        "/api/code/methods/prepare",
        dict(
            turn=str(turn.pk), thread=str(turn.thread_id), route="default",
            modelVersion=code_chat.routes()["default"].fingerprint,
        ),
        content_type="application/json",
    )  # fmt: skip
    assert refused.status_code == 409 and "over 400 columns" in refused.json()["error"]


def test_unlisted_columns_stay_out_of_a_search(lead):  # noqa: F811
    d = lead
    file = d.upload("e.csv", wide().replace(b"GENE300,", b"panel_x7,")).json()["id"]
    d.start(files=[file])
    papers = "literature"
    d.script = [
        planned(("Main comparison", MAIN), ("Papers", "Is panel_x7 raised in asthma?", papers)),
        planned(("Main comparison", MAIN), ("Papers", "Is IL-6 raised in asthma?", papers)),
    ]
    d.step()
    assert "names “panel_x7” from the files" in d.sent[-1][2]


def test_a_shuffle_of_every_gene_is_explained():
    genes = [f"GENE{i}" for i in range(3000)]
    raw = json.dumps(result(estimates=[dict(name="Genes that differ", value=30, shuffle=genes)]))
    read, problems = code_contract.read_result(raw.encode())
    assert read is None and "names 3,000 columns. If many features were tested" in problems[0]


def made(value, name, p=None, low=None, high=None, null=None, unit=None):
    return Estimate(name=name, value=value, p=p, low=low, high=high, null=null, unit=unit)


@pytest.mark.parametrize(
    "name, mine, theirs, unit, differ",
    [
        # Sound programs disagreed by this much on real questions.
        ("PC3 score: share of variance explained by batch (eta squared)", 0.0028, 0.013, None, ""),
        ("Silhouette score at chosen number of populations", 0.463, 0.4375, None, ""),
        ("Silhouette with markers permuted (mean of 20)", -0.0155, -0.0173, None, ""),
        ("Variance explained by PC1", 10.4, 11.9, "%", ""),
        # These would change what a reader concludes.
        ("Share of variance explained by batch", 0.45, 0.11, None, "different values"),
        ("Variance explained by PC1", 10.4, 21.0, "%", "different values"),
        ("Silhouette score", 0.46, 0.12, None, "different values"),
        # A plain proportion is a count of rows, and stays exact.
        ("Proportion responding", 0.10, 0.12, None, "different values"),
        ("Mean score", 0.003, 0.013, None, "different values"),
    ],
)
def test_indexes_and_shares_get_a_little_room(name, mine, theirs, unit, differ):
    assert code_checks.clash(made(mine, name, unit=unit), made(theirs, name, unit=unit)) == differ


def test_a_perfect_score_is_not_taken_for_a_typed_number():
    def seen(*estimates):
        r = Result(status="answered", estimates=list(estimates))
        return code_checks.depends([list(estimates)] * 3, r)["problems"]

    assert not seen(made(1.0, "Subsample adjusted Rand index, median", low=1.0, high=1.0))
    assert not seen(made(100, "Nearest neighbours with the same type", p=0.001))
    # A real estimate that never moves is still caught.
    assert seen(made(2.5, "Mean difference", low=1.0, high=4.0))
    assert seen(made(1.0, "Mean difference", p=0.01))
    assert seen(made(0.4, "Silhouette score", p=0.01))


@pytest.mark.parametrize(
    "how, sent",
    [
        ("Hodges-Lehmann estimate of the shift.", "Hodges-Lehmann estimate of the shift."),
        # Each of these gives away a result.
        (
            "Adjusted p = 3e-10. The p-value shown is not adjusted.",
            "The p-value shown is not adjusted.",
        ),
        ("For 4 clusters. Measured on 3 components.", "Measured on 3 components."),
        ("Chance alone gives 4.3%.", None),
        ("", None),
        # Settings are part of the definition.
        (
            "Median over 20 repeats at a 0.05 level. 1 is perfect.",
            "Median over 20 repeats at a 0.05 level. 1 is perfect.",
        ),
    ],
)
def test_a_definition_never_carries_a_result(how, sent):
    found = Result(
        status="answered",
        estimates=[
            Estimate(name="Silhouette", value=0.7, how=how),
            Estimate(name="Clusters", value=4),
        ],
    )
    assert code_checks.quantities(found)[0].get("definition") == sent


def test_a_first_look_is_followed_by_a_reminder(desk):  # noqa: F811
    d = desk
    d.ask()
    d.script = [program("print(1)"), program(USES), final("B exceeded A by 3.0.")]
    d.step()
    d.run(stdout="n=4")
    d.step()
    assert "tested methods in your instructions are still available" in d.sent[1][2]
    d.run(result(), files={"plot.png": png()})
    d.step()
    assert "still available" not in d.sent[2][2]


def test_the_runner_copies_only_what_it_is_told(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "in").mkdir()
    (tmp_path / "in/a.csv").write_text("x\n1\n")
    (tmp_path / "in/extra.py").write_text("")
    look = "import os, json\njson.dump(dict(status='answered', estimates=[dict(name=' '.join(sorted(os.listdir('in'))), value=1)]), open('out/result.json', 'w'))"
    monkeypatch.setitem(code_stress.COMMANDS, "python", ("program.py", [sys.executable]))
    spec = dict(
        language="python", program=look, each=20, files=[dict(name="a.csv", mark=",", shuffle=[])]
    )
    for beside, names in ((None, "a.csv"), (["extra.py"], "a.csv extra.py")):
        given = {**spec, **({"beside": beside} if beside else {})}
        ran = code_stress.attempt(given, "same", 0, time.monotonic() + 20)
        assert ran["estimates"][0]["name"] == names
