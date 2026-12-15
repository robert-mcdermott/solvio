"""Only the pinned, complete synthetic comparison can enter chat as a verified result."""

import hashlib
import json
import shutil

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.test import Client

from solvio import agent, expression_results, nfcore, worker
from solvio.labs import policy_for
from solvio.models import Lab, Membership, Project, Turn

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def example(tmp_path, settings):
    settings.LOCAL = tmp_path
    settings.EXPRESSION_EXAMPLE = ""


def post(client, **values):
    return client.post(
        "/api/chat",
        {"question": "placeholder", "mode": "chat", **values},
        content_type="application/json",
    )


def selection(key="forward"):
    return {"digest": expression_results.DIGEST, "comparison": key}


def finish(response):
    assert response.status_code == 202, response.content
    turn = Turn.objects.get(pk=response.json()["id"])
    async_to_sync(worker.execute)(turn)
    turn.refresh_from_db()
    assert turn.status == "complete"
    return turn


def test_catalog_to_transcript_and_selection(client, monkeypatch):
    calls = []

    async def capture(system, messages, **kwargs):
        calls.append(json.loads(messages[-1]["content"]))
        yield "Simulated comparison."

    monkeypatch.setattr(agent, "generate", capture)
    catalog = client.get("/api/nfcore").json()["pipelines"]
    examples = [p["example"] for p in catalog if "example" in p]
    assert len(examples) == 1
    example = examples[0]
    assert example["digest"] == expression_results.DIGEST
    assert len(example["comparisons"]) == 2
    assert not Turn.objects.exists()
    context = {}
    for item in example["comparisons"]:
        key = item["id"]
        response = post(client, expressionResult=selection(key), **context)
        turn = finish(response)
        assert turn.plan["savedAnalysis"] and not calls and not turn.usage
        assert turn.attachment == response.json()["attachment"]
        assert turn.question == turn.attachment["chart"]["title"] == response.json()["question"]
        assert turn.attachment["chart"]["synthetic"]
        proof = turn.attachment["pipelineResult"]
        assert hashlib.sha256(proof["record"].encode()).hexdigest() == proof["digest"]
        record = json.loads(proof["record"])
        assert record["comparisons"][key]["counts"] == item["counts"]
        assert sum(record["stages"].values()) == 14
        figure = turn.attachment["figure"]
        assert figure["contrast"] == item["target"]
        assert figure["baseline"] == item["reference"]
        assert (figure["alpha"], figure["minimum"], figure["correction"]) == (0.05, 1, "BH")
        assert len(figure["genes"]) == 600
        index = next(i for i, gene in enumerate(figure["genes"]) if gene["name"] == "KRT5")
        gene = figure["genes"][index]
        assert gene["effect"] == pytest.approx(3.83933333 * (1 if key == "forward" else -1))
        assert gene["adjusted"] == pytest.approx(2.43953647e-8, abs=1e-15)
        assert item["counts"]["higher"] == (38 if key == "forward" else 39)
        context = {"thread": str(turn.thread_id)}

    url = "/api/conversations/" + context["thread"]
    assert len(client.get(url).json()["turns"]) == 2
    assert Client().get(url).status_code in (401, 404)
    ref = dict(**context, analysisRef=str(turn.pk))
    assert post(client, **ref, analysisFocus=600).status_code == 400
    finish(post(client, **ref, analysisFocus=index))
    assert len(calls) == 1
    summary = calls[0]["attachment"]
    assert set(summary) == {"name", "text", "chart", "selection"}
    assert "Synthetic example" in summary["text"] and "nf-core/" in summary["text"]
    assert summary["selection"]["label"] == "KRT5"
    assert str(gene["effect"]) in summary["selection"]["detail"]
    assert "GATA3" not in str(calls) and proof["digest"] not in str(calls)


def test_lab_result_stays_in_original_private_chat(client):
    lead = User.objects.create_user("lead")
    lab = Lab.objects.create(owner=lead, name="Study", policy=policy_for({"default": []}))
    member = User.objects.create_user("reader")
    access = Membership.objects.create(lab=lab, user=member, role="reader")
    project = Project.objects.create(owner=lead, lab=lab, title="Oncology")
    client.force_login(member)
    client.defaults["HTTP_X_SOLVIO_LAB"] = str(lab.pk)
    params = dict(project=str(project.pk), expressionResult=selection())
    turn = finish(post(client, **params))
    assert turn.project_origin == project.pk
    url = "/api/conversations/" + str(turn.thread_id)
    assert client.get(url).status_code == 200
    client.force_login(lead)
    assert client.get(url).status_code == 404
    client.force_login(member)
    access.delete()
    assert client.get(url).status_code == 404
    assert post(client, **params).status_code == 404


def test_reject_untrusted_provenance_and_context(client):
    for extra in (
        {"expressionResult": selection("../../bad")},
        {"expressionResult": selection() | {"record": "anything"}},
        {"expressionResult": selection() | {"target": "Other"}},
        {"mode": "research"},
        {"tools": []},
        {"attachment": {"name": "file.txt", "text": "untrusted"}},
        {"pipeline": {"action": "preview"}},
    ):
        assert post(client, **({"expressionResult": selection()} | extra)).status_code == 400
    snapshot = expression_results.resolve(expression_results.Selection(**selection()))
    assert post(client, attachment=snapshot).status_code == 400
    assert post(client, expressionResult=selection() | {"digest": "0" * 64}).status_code == 409
    assert not Turn.objects.exists()


def test_stale_release_and_no_guest_access(client, settings):
    settings.GUESTS = False
    assert post(client, expressionResult=selection()).status_code == 401
    settings.GUESTS = True
    snapshot = nfcore.current_snapshot()
    for item in snapshot.pipelines:
        item.revision = "0" * 40
    nfcore.install(snapshot)
    assert not any("example" in p for p in client.get("/api/nfcore").json()["pipelines"])
    assert post(client, expressionResult=selection()).status_code == 409
    assert not Turn.objects.exists()


def test_swapped_table_or_forged_record_fails_closed(client, monkeypatch, tmp_path):
    folder = tmp_path / "example"
    shutil.copytree(expression_results.ROOT, folder)
    monkeypatch.setattr(expression_results, "ROOT", folder)
    table = folder / "forward_study.limma.results.tsv"
    table.write_bytes((folder / "reverse_study.limma.results.tsv").read_bytes())
    assert post(client, expressionResult=selection()).status_code == 409
    path = folder / "verified.json"
    data = json.loads(path.read_text())
    data["outputs"][data["comparisons"]["forward"]["table"]] = hashlib.sha256(
        table.read_bytes()
    ).hexdigest()
    path.write_text(json.dumps(data))
    assert post(client, expressionResult=selection()).status_code == 409
    assert not any("example" in p for p in client.get("/api/nfcore").json()["pipelines"])
    assert not Turn.objects.exists()


def test_developer_pin_preserves_saved_records_and_rejects_changed_runs(client, tmp_path, settings):
    settings.ROOT = tmp_path
    settings.PRODUCTION = False
    root = tmp_path / "output/differentialabundance/synthetic-local"
    tables = root / "out/tables/differential/generic_matrix"
    tables.mkdir(parents=True)
    for table in expression_results.ROOT.glob("*.tsv"):
        shutil.copyfile(table, tables / table.name)
    report = json.loads((expression_results.ROOT / "verified.json").read_bytes())
    outputs = report["outputs"]
    trace = next(k for k in outputs if "execution_trace" in k)
    outputs[trace.replace("2026-12-15", "2026-12-16")] = outputs.pop(trace)

    def install():
        raw = json.dumps(report).encode()
        digest = hashlib.sha256(raw).hexdigest()
        (root / "verified.json").write_bytes(raw)
        settings.EXPRESSION_EXAMPLE = "synthetic-local@" + digest
        return selection() | {"digest": digest}

    local = install()
    assert expression_results.preview()["digest"] == local["digest"]
    assert post(client, expressionResult=selection()).status_code == 409
    saved = finish(post(client, expressionResult=local))
    assert saved.attachment["pipelineResult"]["digest"] == local["digest"]
    (tables / "forward_study.limma.results.tsv").write_bytes(b"truncated")
    assert post(client, expressionResult=local).status_code == 409
    report["thresholds"]["maxBH"] = 0.1
    assert post(client, expressionResult=install()).status_code == 409
    settings.EXPRESSION_EXAMPLE = "../untrusted@" + local["digest"]
    assert post(client, expressionResult=local).status_code == 409
    settings.PRODUCTION = True
    assert expression_results.preview()["digest"] == expression_results.DIGEST
    turns = client.get("/api/conversations/" + str(saved.thread_id)).json()["turns"]
    assert turns[0]["attachment"] == saved.attachment
