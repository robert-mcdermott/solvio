import json
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.core.exceptions import ImproperlyConfigured
from django.test import Client

from solvio import agent, providers, worker
from solvio.catalog import make_route, routes
from solvio.context_window import cost, fit_history
from solvio.models import Turn

pytestmark = pytest.mark.django_db(transaction=True)


def post(client, **fields):
    return client.post(
        "/api/chat",
        {"question": "What are the limits?", "mode": "chat", **fields},
        content_type="application/json",
    )


def done(client, **fields):
    res = post(client, **fields)
    assert res.status_code == 202, res.content
    t = Turn.objects.get(pk=res.json()["id"])
    async_to_sync(worker.execute)(t)
    t.refresh_from_db()
    assert t.status == "complete", t.notice
    return t


@pytest.fixture
def messages(monkeypatch):
    captured = []

    async def collect(system, messages, **options):
        captured.append(messages)
        yield "Result with limitations."

    monkeypatch.setattr(agent, "generate", collect)
    return captured


def test_context_limits_and_eviction():
    for window in [0, True, "8192", 4095, 10000001]:
        with pytest.raises(ImproperlyConfigured):
            make_route(provider="ollama", model="ergo:cloud", id="example", context_window=window)
    r = make_route(provider="ollama", model="ergo:cloud", id="example", context_window=8192)
    assert r.public()["contextWindow"] == 8192
    assert providers.output_limit(r, False, "default") == 4096
    rows = [dict(content=x) for x in ["old", "older", "new", "newer", "current"]]
    kept, meta = fit_history("sys", rows, cost("sys", rows[2:]) + 100, 100)
    assert kept == rows[2:] and meta["dropped"] == 1 and meta["kept"] == 1
    assert meta["estimate"] == cost("sys", kept)
    assert fit_history("sys", rows, 1, 1)[0] == rows[-1:]


async def test_oversized_request_stops_before_inference():
    r = make_route(provider="ollama", model="ergo:cloud", id="example", context_window=4096)
    with pytest.raises(providers.ProviderError, match="context window"):
        await anext(providers.generate("system", [dict(role="user", content="α" * 5000)], route=r))


def test_brief_replaces_history_and_persists_across_rolling_window(client, messages):
    start = done(client, question="Text to omit")
    t = str(start.thread_id)
    brief = dict(
        version=routes()["default"].fingerprint,
        basis=[str(start.pk)],
        text="Endpoint at 12 months. Verify denominator.",
    )
    assert post(client, thread=t, brief=brief | dict(basis=[str(uuid4())])).status_code == 409
    assert post(client, thread=t, brief=brief | dict(version="b" * 64)).status_code == 409
    first = done(client, thread=t, brief=brief)
    assert len(messages[-1]) == 1 and "Text to omit" not in str(messages[-1])
    assert json.loads(messages[-1][-1]["content"])["reviewedBrief"] == brief["text"]
    assert post(client, thread=t, brief=brief).status_code == 409
    for _ in range(7):
        done(client, thread=t, briefRef=str(first.pk))
        assert "Text to omit" not in str(messages[-1])
        assert brief["text"] in str(messages[-1])
    assert len(messages[-1]) == 11
    done(client, thread=t, fresh=True)
    assert len(messages[-1]) == 1 and brief["text"] not in str(messages[-1])
    assert post(client, thread=t, briefRef=str(first.pk)).status_code == 409
    done(client, thread=t)
    assert len(messages[-1]) == 3 and brief["text"] not in str(messages[-1])
    assert Turn.objects.count() == 11


def test_context_boundaries_and_chart_access(client, messages):
    chart = dict(title="Example", axis="Count", synthetic=True, rows=[dict(label="Group", value=8)])
    attachment = dict(name="analysis.txt", text="Eight simulated observations", chart=chart)
    assert post(client, attachment=attachment, mode="research").status_code == 400
    assert (
        post(
            client, attachment=attachment | dict(chart=chart | dict(rows=chart["rows"] * 13))
        ).status_code
        == 400
    )
    saved = done(client, attachment=attachment)
    assert not messages and not saved.usage and saved.plan["savedAnalysis"]
    t = str(saved.thread_id)
    other = done(client)
    review = dict(siteReview=True, analysisRef=str(saved.pk))
    assert post(client, thread=t, siteReview=True).status_code == 400
    assert post(client, thread=t, **review, analysisFocus=0).status_code == 400
    assert post(client, thread=t, **review).status_code == 409
    assert post(client, thread=str(other.thread_id), **review).status_code == 409
    assert post(Client(), thread=t, **review).status_code in (401, 404)
    assert post(client, thread=str(other.thread_id), analysisRef=str(saved.pk)).status_code == 409
    assert post(Client(), thread=t, analysisRef=str(saved.pk)).status_code in (401, 404)
    done(client, thread=t)
    assert "Eight simulated" not in str(messages[-1])
    reply = done(client, thread=t, analysisRef=str(saved.pk))
    assert "Eight simulated" in str(messages[-1])
    assert reply.plan["analysisRef"] == str(saved.pk)
    assert client.get("/api/conversations/" + t).json()["turns"][0]["attachment"]["chart"] == chart
    Turn.objects.filter(pk=reply.pk).update(sources=[dict(kind="Web search")])
    brief = dict(version=routes()["default"].fingerprint, basis=[str(reply.pk)], text="Reviewed")
    assert post(client, thread=t, brief=brief).status_code == 409
    Turn.objects.filter(pk=reply.pk).update(sources=[], project_context={"notes": "not reusable"})
    assert post(client, thread=t, brief=brief).status_code == 409


def test_actual_window_shortens_history(client, messages, settings):
    settings.CONTEXT_WINDOW = 4096
    first = done(client, question="older")
    Turn.objects.filter(pk=first.pk).update(answer="x" * 5000)
    next_turn = done(client, thread=str(first.thread_id))
    assert len(messages[-1]) == 1
    assert next_turn.plan["window"]["dropped"] == 1


@pytest.mark.parametrize(
    ("provider", "base"),
    [
        ("ollama", None),
        ("openai", None),
        ("openai", "https://example.openai.azure.com/openai/v1"),
        ("anthropic", None),
        ("bedrock", None),
    ],
)
def test_snapshot_and_brief_are_text_across_deployments(
    client, messages, monkeypatch, provider, base
):
    first = done(client)
    thread = str(first.thread_id)
    chart = dict(title="Example", axis="Count", synthetic=True, rows=[dict(label="Group", value=8)])
    snap = done(
        client,
        thread=thread,
        attachment=dict(name="analysis.txt", text="Eight simulated observations", chart=chart),
    )
    done(
        client,
        thread=thread,
        analysisRef=str(snap.pk),
        brief=dict(
            version=routes()["default"].fingerprint,
            basis=[str(first.pk)],
            text="Verify the denominator",
        ),
    )
    dialogue = messages[-1]
    route = make_route(
        id="example",
        provider=provider,
        model="ergo:cloud" if provider == "ollama" else "deployment",
        base_url=base,
        context_window=8192,
        api_key="server-only" if provider != "bedrock" else "",
    )
    assert "server-only" not in str(route.public())
    assert len(dialogue) == 1
    if provider == "bedrock":

        class ClientStub:
            def converse_stream(self, **kwargs):
                assert kwargs["messages"] == [
                    {"role": "user", "content": [{"text": dialogue[0]["content"]}]}
                ]
                return {"stream": []}

        monkeypatch.setattr("boto3.client", lambda *args, **kwargs: ClientStub())
        providers.open_bedrock("system", dialogue, False, route, "default")
    else:
        path, headers, body = providers.request_data("system", dialogue, False, route)
        assert body["messages"][-1] == dialogue[0]
        if base:
            assert (
                route.base_url + path
                == "https://example.openai.azure.com/openai/v1/chat/completions"
            )
            assert headers["Authorization"] == "Bearer server-only"
            assert body["model"] == "deployment"
    payload = json.loads(dialogue[0]["content"])
    assert payload["reviewedBrief"] == "Verify the denominator"
    assert payload["attachment"]["chart"] == chart
    assert payload["attachment"]["text"] == "Eight simulated observations"


def saved_chart(figure):
    return dict(
        name="analysis.txt",
        text="Example summary",
        chart=dict(
            title="Example",
            axis="Estimates",
            synthetic=True,
            rows=[dict(label="Estimate", value=2)],
        ),
        figure=figure,
    )


def test_interactive_chart_context_remains_bounded(client, messages):
    figure = dict(
        kind="volcano",
        contrast="A",
        baseline="B",
        alpha=0.05,
        minimum=1,
        correction="BH",
        initial=0,
        genes=[
            dict(name="HiddenGene", effect=3, p=0.001, adjusted=0.002),
            dict(name="Second", effect=-4, p=0.01, adjusted=0.01),
        ],
    )
    snap = done(client, attachment=saved_chart(figure))
    assert messages == []
    t = str(snap.thread_id)
    ref = str(snap.pk)
    read = client.get("/api/conversations/" + t).json()["turns"][0]
    assert read["attachment"]["figure"] == figure
    assert post(client, thread=t, analysisFocus=0).status_code == 400
    for index in [-1, True, 2, 1.5]:
        assert post(client, thread=t, analysisRef=ref, analysisFocus=index).status_code == 400
    other = done(client)
    assert (
        post(client, thread=str(other.thread_id), analysisRef=ref, analysisFocus=0).status_code
        == 409
    )
    done(client, thread=t, analysisRef=ref)
    assert "Second" not in str(messages[-1])
    reply = done(client, thread=t, analysisRef=ref, analysisFocus=1)
    assert "figure" not in reply.attachment
    selection = reply.attachment["selection"]
    assert selection["label"] == "Second" and "-4" in selection["detail"]
    assert json.loads(messages[-1][-1]["content"])["attachment"]["selection"] == selection
    done(client, thread=t)
    assert "Second" in str(messages[-1])
    assert "HiddenGene" not in str(messages)
    assert "figure" not in str(messages)
    done(client, thread=t, fresh=True)
    assert "Second" not in str(messages[-1])
    assert (
        client.get("/api/conversations/" + t).json()["turns"][0]["attachment"]["figure"] == figure
    )


def test_anndata_chart_limits_context_to_chosen_group(client, messages):
    a = dict(label="Cohort A", used=7, total=9, quartiles=[-4, 0, 5])
    b = dict(label="Cohort B", used=1, total=3, quartiles=None)
    fig = dict(
        kind="anndata",
        metric="Paired change",
        axis="Fluorescence (AU)",
        visits="Week 4 minus week 0",
        rows=[a, b],
    )
    for invalid in (
        fig | dict(visits=None),
        fig | dict(rows=[a, a]),
        fig | dict(rows=[a | dict(total=5)]),
        fig | dict(rows=[a | dict(quartiles=[2, 1, 5])]),
        fig | dict(rows=[a | dict(quartiles=None)]),
        fig | dict(rows=[a | dict(used=True)]),
        fig | dict(rows=[b | dict(quartiles=[1, 1, 1])]),
        fig | dict(rows=[a | dict(ids=["A04"])]),
        fig | dict(rows=[a | dict(label=str(i)) for i in range(9)]),
        fig | dict(metric="Donors", visits=None),
    ):
        assert post(client, attachment=saved_chart(invalid)).status_code == 400
    snap = done(client, attachment=saved_chart(fig))
    assert not messages
    assert (
        client.get(f"/api/conversations/{snap.thread_id}").json()["turns"][0]["attachment"][
            "figure"
        ]
        == fig
    )
    ref = dict(thread=str(snap.thread_id), analysisRef=str(snap.pk))
    assert post(client, **ref, analysisFocus=2).status_code == 400
    done(client, **ref, analysisFocus=0)
    detail = json.loads(messages[-1][-1]["content"])["attachment"]["selection"]["detail"]
    assert "7 of 9 paired donors" in detail and "median 0" in detail and "Q1 -4" in detail
    assert "Week 4 minus week 0" in detail and "Cohort B" not in str(messages)
    done(client, **ref, analysisFocus=1)
    assert "estimate withheld" in str(messages[-1]) and "quartiles" not in str(messages)


def test_chart_payloads_are_inert_and_validated(client):
    valid = dict(kind="scatter", x="Start", y="End", pairs=[[1, 2], [3, 4]])
    for invalid in [
        dict(kind="html", body="<div>"),
        valid | dict(script="bad"),
        valid | dict(pairs=[[1, 2], [2, True]]),
        valid | dict(pairs=[[1, 2]] * 3001),
        dict(
            kind="forest",
            outcome="Risk",
            comparison="A vs B",
            measure="HR",
            level="95",
            units="",
            total=1,
            studies=[dict(study="A", size=None, values=[1, -1, 2])],
        ),
    ]:
        assert post(client, attachment=saved_chart(invalid)).status_code == 400
    assert (
        post(client, attachment=dict(name="file.txt", text="Test", figure=valid)).status_code == 400
    )
    assert (
        post(client, attachment=saved_chart(valid) | dict(selection={"label": "spoof"})).status_code
        == 400
    )


def test_survival_chart_keeps_censoring_and_risk_sets(client, messages):
    step = dict(time=1, risk=2, events=1, censored=0, survival=0.5, lower=0.1, upper=0.9)
    curve = dict(
        name="A",
        n=2,
        events=1,
        median=1,
        steps=[step, step | dict(time=3, risk=1, events=0, censored=1)],
    )
    fig = dict(
        kind="survival",
        origin="Enrollment",
        endpoint="Survival",
        unit="days",
        initial=2,
        curves=[curve],
    )
    assert (
        post(client, attachment=saved_chart(fig | dict(curves=[curve | dict(n=3)]))).status_code
        == 400
    )
    snap = done(client, attachment=saved_chart(fig))
    for index, risk, event in [(0, 2, 0), (1, 2, 1), (2, 1, 0), (3, 1, 0)]:
        done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=index)
        detail = json.loads(messages[-1][-1]["content"])["attachment"]["selection"]["detail"]
        assert f"at risk {risk}, events {event}" in detail
    assert "steps" not in str(messages)


@pytest.mark.parametrize(
    ("figure", "value"),
    [
        (None, "Estimates = 2"),
        (dict(kind="scatter", x="Start", y="End", pairs=[[4, 7], [9, 5001]]), "End = 7"),
        (
            dict(
                kind="forest",
                outcome="Risk",
                comparison="A vs B",
                measure="HR",
                level="95",
                units="",
                total=1,
                studies=[dict(study="A", size=None, values=[1, 0.5, 2])],
            ),
            "95% CI 0.5 to 2",
        ),
    ],
)
def test_followup_selections(client, messages, figure, value):
    snap = done(client, attachment=saved_chart(figure))
    done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=0)
    assert value in str(messages[-1])
    assert "5001" not in str(messages[-1])


def test_followup_box_plot_limits_and_selection(client, messages):
    recorded = dict(count=14, observed=13, statistics=dict(min=1, q1=3, median=8, q3=10, max=5001))
    missing = dict(
        count=2, observed=2, statistics=dict(min=60, q1=62.75, median=65.5, q3=68.25, max=71)
    )
    figure = dict(
        kind="followup",
        baseline="Fatigue",
        followup="Week 8",
        missingRule="common",
        groups=[recorded, missing],
    )
    empty = dict(count=2, observed=0, statistics=None)
    for groups in [
        [recorded],
        [empty, empty],
        [recorded, missing | dict(count=0)],
        [recorded, missing | dict(count=9999)],
        [recorded, missing | dict(observed=3)],
        [recorded, empty | dict(observed=1)],
        [recorded, missing | dict(observed=0)],
        [recorded, missing | dict(statistics=missing["statistics"] | dict(q3=50))],
        [recorded, missing | dict(rows=[5, 14])],
    ]:
        assert post(client, attachment=saved_chart(figure | dict(groups=groups))).status_code == 400
    for group, expected in [(missing, "median 65.5"), (empty, "no baseline estimate")]:
        snap = done(client, attachment=saved_chart(figure | dict(groups=[recorded, group])))
        done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=1)
        selection = json.loads(messages[-1][-1]["content"])["attachment"]["selection"]
        assert selection["label"] == "Follow-up missing"
        assert expected in selection["detail"]
        assert "5001" not in str(messages[-1])


def test_cohort_review_selection_and_record_validation(client, messages):
    groups = dict(by="Week 8", split="availability", names=["Recorded", "Missing"], sizes=[3, 2])
    row = dict(label="Age", level=None, a=dict(n=3, value=40, sd=4), b=dict(n=2, value=50, sd=3))
    site = dict(
        label="Site", level="North", a=dict(n=3, value=2, sd=None), b=dict(n=2, value=0, sd=None)
    )
    south = dict(
        label="Site", level="South", a=dict(n=3, value=1, sd=None), b=dict(n=2, value=2, sd=None)
    )
    patterns = [dict(mask="11", count=2), dict(mask="01", count=1), dict(mask="10", count=2)]
    fig = dict(
        kind="cohort",
        total=5,
        missing="common",
        groups=groups,
        balance=[row, site, south],
        visits=["Week 4", "Week 8"],
        patterns=patterns,
    )
    plan = dict(
        id=0,
        by=4,
        split="availability",
        numeric=[1],
        categories=[2],
        visits=[3, 4],
        missing="common",
    )
    run = recorded_table()["run"] | dict(settings=dict(kind="cohort", plan=plan))
    for patch in [
        dict(total=4),
        dict(groups=groups | dict(sizes=[2, 3])),
        dict(patterns=[dict(mask="11", count=5)]),
        dict(patterns=patterns + [dict(mask="11", count=1)]),
        dict(visits=["Week 8", "Week 8"]),
        dict(balance=[site]),
        dict(balance=[row | dict(a=dict(n=1, value=20, sd=4))]),
        dict(balance=[row | dict(b=dict(n=3, value=50, sd=3))]),
        dict(balance=[south, south]),
        dict(patterns=[dict(mask="00", count=5, ids=["private"])]),
    ]:
        assert post(client, attachment=saved_chart(fig | patch)).status_code == 400
    for patch in [
        dict(id=1),
        dict(visits=[0]),
        dict(by=None),
        dict(visits=[3, 3]),
        dict(split="levels"),
        dict(numeric=[11] * 9),
    ]:
        bad = run | dict(settings=dict(kind="cohort", plan=plan | patch))
        assert post(client, attachment=saved_chart(fig) | dict(run=bad)).status_code == 400
    snap = done(client, attachment=saved_chart(fig) | dict(run=run))
    assert not messages
    for index, label, detail in [
        (1, "Week 8", "1 recorded after missing"),
        (2, "Age", "2.8284"),
        (3, "Site · North", "-2"),
    ]:
        done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=index)
        attachment = json.loads(messages[-1][-1]["content"])["attachment"]
        assert attachment["selection"]["label"] == label
        assert detail in attachment["selection"]["detail"]
        assert (
            "run" not in attachment
            and "figure" not in attachment
            and "patterns" not in str(messages[-1])
        )
    assert (
        post(
            client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=5
        ).status_code
        == 400
    )


def recorded_table():
    plan = dict(operation="scatter", x="c1", y="c2", missing="common", unit="", yUnit="points")
    return saved_chart(None) | {
        "run": dict(
            version="solvio.chat-run.v1",
            input="a" * 64,
            output="b" * 64,
            settings=dict(kind="table", plan=plan),
        )
    }


def test_revision_is_scoped_and_settings_never_reach_models(client, messages):
    record = recorded_table()
    original = done(client, attachment=record)
    thread = str(original.thread_id)
    previous = str(original.pk)
    assert not messages
    other = done(client)
    assert (
        post(client, thread=str(other.thread_id), replayOf=previous, attachment=record).status_code
        == 409
    )
    assert post(Client(), thread=thread, replayOf=previous, attachment=record).status_code in (
        401,
        404,
    )
    assert post(client, replayOf=previous, attachment=record).status_code == 400
    assert (
        post(client, thread=thread, replayOf=previous, attachment=saved_chart(None)).status_code
        == 400
    )
    assert (
        post(
            client,
            thread=thread,
            replayOf=previous,
            attachment=record | {"run": record["run"] | {"input": "c" * 64}},
        ).status_code
        == 409
    )
    assert (
        post(
            client,
            thread=thread,
            replayOf=previous,
            attachment=record
            | {
                "run": record["run"]
                | {
                    "settings": dict(
                        kind="survival",
                        plan=dict(
                            columns=dict(id=0, time=1, status=2, group=-1),
                            event="D",
                            censored="C",
                            unit="days",
                            origin="Enrollment",
                            endpoint="Survival",
                        ),
                        time=2,
                    )
                }
            },
        ).status_code
        == 409
    )
    record["run"]["settings"]["plan"]["missing"] = "blank"
    record["run"]["output"] = "d" * 64
    revision = done(client, thread=thread, replayOf=previous, attachment=record)
    assert revision.plan["replayOf"] == previous
    assert revision.attachment["run"] == record["run"]
    saved = client.get("/api/conversations/" + thread).json()["turns"]
    assert saved[0]["attachment"]["run"]["settings"]["plan"]["missing"] == "common"
    assert saved[1]["plan"]["replayOf"] == previous
    done(client, thread=thread, analysisRef=str(revision.pk), analysisFocus=0)
    assert "Example summary" in str(messages[-1])
    assert "run" not in json.loads(messages[-1][-1]["content"])["attachment"]
    done(client, thread=thread)
    assert "a" * 64 not in str(messages)
    assert "d" * 64 not in str(messages)
    assert "yUnit" not in str(messages)


def test_replay_contract_rejects_extra_inputs(client):
    record = recorded_table()
    run = record["run"]
    assert post(client, attachment=dict(name="sample.txt", text="test", run=run)).status_code == 400
    for invalid in [
        dict(input="unknown"),
        dict(version="v2"),
        dict(code="pass"),
        dict(settings=dict(kind="script", plan={})),
        dict(settings=dict(kind="table", plan=run["settings"]["plan"] | {"rows": [1]})),
        dict(settings=dict(kind="table", plan=run["settings"]["plan"] | {"x": "c101"})),
    ]:
        assert post(client, attachment=record | {"run": run | invalid}).status_code == 400
    assert not Turn.objects.exists()


def test_library_workflow_revision_keeps_exact_version_and_python_check(
    client, messages, settings, tmp_path
):
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile

    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    client.force_login(User.objects.create_user("researcher"))

    def upload(previous=None):
        data = {"file": SimpleUploadedFile("study.csv", b"age,score\n20,1\n30,2\n40,3\n")}
        if previous:
            data["previous"] = previous
        items = client.post("/api/files", data).json()["files"]
        return next(f for f in items if f["name"] == "study.csv")["versions"][0]

    first = upload()
    record = recorded_table()
    run = record["run"]
    run["input"] = first["sha256"]
    run["files"] = [dict(id=first["id"], number=1, format="csv")]
    step = run["settings"]["plan"]
    plan = dict(steps=[step | dict(operation="summary", y=None, yUnit=""), step], focus=1)
    run["settings"] = dict(kind="workflow", plan=plan, rowCoverage=True, sharedRows=True)
    run["pythonCheck"] = dict(
        input=run["input"],
        output=run["output"],
        fileVersion=1,
        python="3.14.0",
        runtime="c" * 64,
        scriptSha256="d" * 64,
        resultSha256="e" * 64,
    )
    original = done(client, attachment=record)
    ref = dict(thread=str(original.thread_id), replayOf=str(original.pk))
    current = client.post(
        "/api/files", {"file": SimpleUploadedFile("steps.workflow.json", b"{}")}
    ).json()["files"]
    template = next(f for f in current if f["name"] == "steps.workflow.json")["versions"][0]
    provenance = {k: template[k] for k in ("id", "sha256", "number")}
    linked = record | {"run": run | {"template": provenance}}
    assert post(client, attachment=linked, **ref).status_code == 409
    derived = done(client, attachment=linked)
    assert derived.attachment["run"]["template"] == provenance
    mapping = dict(file="A", template="years", column="c1", header="age")
    reviewed = run | {"settings": run["settings"] | dict(aliases=[mapping])}
    assert post(client, attachment=record | dict(run=reviewed)).status_code == 400
    reviewed["template"] = provenance
    assert done(client, attachment=record | dict(run=reviewed)).attachment["run"] == reviewed
    for aliases in (
        [],
        [mapping, mapping],
        [mapping | dict(column="c3")],
        [mapping | dict(template="age")],
        [mapping | dict(file="B")],
        [mapping | dict(header="age\nunsafe")],
        [mapping | dict(code="not supported")],
        [mapping, mapping | dict(column="c2", header="score")],
    ):
        bad = reviewed | {"settings": reviewed["settings"] | {"aliases": aliases}}
        assert post(client, attachment=record | dict(run=bad)).status_code == 400
    rerun = dict(thread=str(derived.thread_id), replayOf=str(derived.pk))
    assert done(client, attachment=linked, **rerun).attachment["run"]["template"] == provenance
    revised = run | {"settings": run["settings"] | {"plan": plan | {"focus": 0}}}
    assert (
        post(
            client, attachment=record | {"run": revised | {"template": provenance}}, **rerun
        ).status_code
        == 409
    )
    assert (
        done(client, attachment=record | {"run": revised}, **rerun)
        .attachment["run"]
        .get("template")
        is None
    )
    second = upload(first["id"])
    assert first["sha256"] == second["sha256"]
    other = run | dict(
        files=[dict(id=second["id"], number=2, format="csv")],
        pythonCheck=run["pythonCheck"] | dict(fileVersion=2),
    )
    assert post(client, **ref, attachment=record | dict(run=other)).status_code == 409
    unchecked = {k: v for k, v in run.items() if k != "pythonCheck"}
    assert post(client, **ref, attachment=record | dict(run=unchecked)).status_code == 409
    plan["focus"] = 0
    run["output"] = run["pythonCheck"]["output"] = "f" * 64
    assert done(client, **ref, attachment=record).plan["replayOf"] == str(original.pk)
    assert not messages


def test_adjusted_cohort_records_require_paired_models_pins_and_valid_intervals():
    from pydantic import ValidationError

    from solvio.access import Attachment

    record = recorded_table()
    plan = dict(
        first=["c1", "c2", "c3"],
        second=["c3", "c1", "c2"],
        binary=True,
        automatic=False,
        external="d" * 64,
    )
    run = record["run"]
    pins = [dict(id=str(uuid4()), number=1, format="csv") for _ in range(2)]
    run.update(files=pins, settings=dict(kind="adjustedCohorts", plan=plan))
    chart = record["chart"]
    chart.update(
        synthetic=False,
        title="Adjusted cohort comparison",
        axis="Odds ratio",
        rows=[dict(label=f"{side} · Adjusted", value=2) for side in "AB"],
        bounds=[[1, 3], [1, 3]],
    )
    Attachment.model_validate(record)
    plan["checks"] = [[[0, 60, 2, 1, 3]]] * 2
    points = [[i, 0.3, 0.4, 0.2, 0.6] for i in range(41)]
    plan["spline"] = dict(x="dose", y="event", points=points)
    Attachment.model_validate(record)
    proposal = dict(method="offset", intercept=0.1, slope=1, stable=True)
    plan["repair"] = proposal
    Attachment.model_validate(record)
    three = [*pins, dict(id=str(uuid4()), number=1, format="csv")]
    plan["transport"] = "c" * 64
    with pytest.raises(ValidationError):
        Attachment.model_validate(record)
    run["files"] = three
    Attachment.model_validate(record)
    from solvio import replication_evidence, spline_evidence

    plan["probes"] = [-1.0, 2.0, -3.0]
    with pytest.raises(ValidationError):
        Attachment.model_validate(record)
    pos = dict(mean=2.0, low=1.0, high=3.0)
    uncertain = dict(mean=1.0, low=-1.0, high=3.0)
    plan["assessment"] = dict(
        checks=[pos, pos, uncertain], paired=pos, reference=uncertain, check=None
    )
    Attachment.model_validate(record)
    ref = spline_evidence.resolve(run)
    assert "Reject" in ref["observation"]["detail"]
    assert [r["status"] for r in ref["replication"]["hypotheses"]] == [
        "Reversed in C",
        "Recurred in C",
        "Inconclusive",
    ]
    assert replication_evidence.next_kind(ref, [], set()) == "calibration"
    assert replication_evidence.next_kind(ref, [], {"calibration"}) == "shape"
    assert "dose" not in str(ref)
    for invalid in ([], [pos, pos], [pos, None, dict(pos, low=3.0)]):
        with pytest.raises(ValidationError):
            spline_evidence.resolve(
                dict(
                    run,
                    settings=dict(
                        run["settings"],
                        plan=dict(plan, assessment=dict(plan["assessment"], checks=invalid)),
                    ),
                )
            )
    del plan["assessment"]
    del plan["probes"]
    for change in (
        dict(transport=run["input"]),
        dict(transport=plan["external"]),
        dict(repair="withheld"),
        dict(repair=dict(proposal, slope=2)),
        dict(repair=dict(proposal, method="line")),
        dict(spline="unavailable"),
    ):
        with pytest.raises(ValidationError):
            Attachment.model_validate(
                dict(
                    record, run=dict(run, settings=dict(run["settings"], plan=dict(plan, **change)))
                )
            )
    del plan["transport"]
    with pytest.raises(ValidationError):
        Attachment.model_validate(record)
    run["files"] = pins
    for change in (
        dict(spline=dict(plan["spline"], points=points[:-1])),
        dict(spline=dict(plan["spline"], points=points[::-1])),
        dict(spline=dict(plan["spline"], points=points[:-1] + [[40, 2, 0.4, 0, 1]])),
        dict(spline=dict(plan["spline"], points=points[:-1] + [[40, 0, 0.4, 0.7, 1]])),
        dict(second=["c1", "c1", "c2"]),
        dict(first=["c1", "c2", "c3", "c4"]),
        dict(external=run["input"]),
        dict(binary=False),
    ):
        with pytest.raises(ValidationError):
            Attachment.model_validate(
                dict(
                    record, run=dict(run, settings=dict(run["settings"], plan=dict(plan, **change)))
                )
            )
    for bounds in (None, [[1, 2]], [[0, 3], [1, 3]], [[1, 1], [1, 3]], [[1, 2, 3], [1, 3]]):
        with pytest.raises(ValidationError):
            Attachment.model_validate(dict(record, chart=dict(chart, bounds=bounds)))
    with pytest.raises(ValidationError):
        Attachment.model_validate(dict(record, run=dict(run, files=pins[:1])))


def test_two_workflow_inputs_require_matching_plans_access_and_digests(
    client, messages, settings, tmp_path
):
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile

    from solvio.models import Project

    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    user = User.objects.create_user("owner")
    client.force_login(user)

    def upload(name, data):
        files = client.post("/api/files", {"file": SimpleUploadedFile(name, data)}).json()
        return next(f for f in files["files"] if f["name"] == name)["versions"][0]

    a = upload("first.csv", b"age,score\n20,1\n30,2\n40,3\n")
    b = upload("second.csv", b"score,age\n1,40\n2,30\n3,20\n")
    record = recorded_table()
    run = record["run"]
    step = run["settings"]["plan"] | dict(yUnit="")
    mean = step | dict(operation="summary", y=None)
    first = dict(steps=[mean, step], focus=1)
    second = dict(steps=[mean | dict(x="c2"), step | dict(x="c2", y="c1")], focus=1)
    plan = dict(first=first, second=second, external=b["sha256"])
    pins = [dict(id=v["id"], number=1, format="csv") for v in (a, b)]
    run.update(input=a["sha256"], files=pins, settings=dict(kind="workflowComparison", plan=plan))
    chart = record["chart"]
    chart.update(
        title="Workflow comparison",
        axis="Observed rows per step (%)",
        synthetic=False,
        rows=[dict(label=f"Step {i} · {side}", value=100) for i in (1, 2) for side in "AB"],
    )
    prior = done(client, attachment=record)
    assert prior.attachment["run"] == run
    for method in ("pooled", "other"):
        invalid = dict(run, settings=dict(run["settings"], plan=dict(plan, standardize=method)))
        assert post(client, attachment=dict(record, run=invalid)).status_code == 400
    ref = dict(thread=str(prior.thread_id), replayOf=str(prior.pk))
    check = dict(
        input=run["input"],
        fileVersion=1,
        secondInput=b["sha256"],
        secondFileVersion=1,
        output=run["output"],
        python="3.14.0",
        runtime="c" * 64,
        scriptSha256="d" * 64,
        resultSha256="e" * 64,
    )
    verified = record | dict(run=run | dict(pythonCheck=check))
    assert done(client, **ref, attachment=verified).attachment["run"]["pythonCheck"] == check
    for change in (
        dict(secondInput=run["input"]),
        dict(secondInput=None),
        dict(secondFileVersion=2),
        dict(fileVersion=2),
        dict(output="a" * 64),
    ):
        invalid = record | dict(run=run | dict(pythonCheck=check | change))
        assert post(client, **ref, attachment=invalid).status_code == 400
    assert post(client, **ref, attachment=record).status_code == 409
    assert post(client, **ref, attachment=verified | dict(text="Different")).status_code == 409
    other_project = Project.objects.create(owner=user, title="Separate scope")
    assert post(client, attachment=record, project=str(other_project.pk)).status_code == 409
    for invalid in [pins[:1], [pins[0], pins[0]]]:
        assert (
            post(client, attachment=record | dict(run=run | dict(files=invalid))).status_code == 400
        )
    plan["external"] = run["input"]
    assert post(client, attachment=record).status_code == 400
    plan["external"] = "d" * 64
    assert post(client, attachment=record).status_code == 409
    plan["external"] = b["sha256"]
    second["steps"][0]["x"] = "c1"
    assert post(client, attachment=record).status_code == 400
    second["steps"][0]["x"] = "c2"
    chart["rows"][0]["value"] = 101
    assert post(client, attachment=record).status_code == 400
    chart["rows"][0]["value"] = 100
    client.force_login(User.objects.create_user("other"))
    assert post(client, attachment=record).status_code == 409
    assert not messages


def test_workflow_replay_is_scoped_to_summary(client, messages):
    record = recorded_table()
    step = record["run"]["settings"]["plan"]
    summary = step | dict(operation="summary", y=None, yUnit="")
    plan = dict(steps=[summary, step], focus=1)
    record["run"]["settings"] = dict(kind="workflow", plan=plan)
    for invalid in [
        dict(focus=2),
        dict(steps=[step]),
        dict(steps=[step, step]),
        dict(steps=[summary, step | dict(missing="blank")]),
        dict(steps=[summary, step | dict(y=None)]),
        dict(steps=[summary, step | dict(rows=[1])]),
    ]:
        record["run"]["settings"]["plan"] = plan | invalid
        assert post(client, attachment=record).status_code == 400
    record["run"]["settings"]["plan"] = plan
    original = done(client, attachment=record)
    record["run"]["settings"]["plan"]["focus"] = 0
    revision = done(
        client, thread=str(original.thread_id), replayOf=str(original.pk), attachment=record
    )
    assert not messages
    done(client, thread=str(original.thread_id), analysisRef=str(revision.pk))
    payload = json.loads(messages[-1][-1]["content"])["attachment"]
    assert "Example summary" in payload["text"]
    assert "run" not in payload and "steps" not in payload


def test_adaptive_check_extends_only_the_saved_calculation(client, messages):
    record = recorded_table()
    prior = done(client, attachment=record)
    ref = dict(thread=str(prior.thread_id), replayOf=str(prior.pk))
    original = record["run"]["settings"]["plan"]
    summary = original | dict(operation="summary", y=None, yUnit="")
    check = dict(basis=1, source="model", signal="incomplete_pairs")
    config = dict(kind="workflow", plan=dict(steps=[original, summary], focus=1), checks=[check])
    record["run"]["settings"] = config
    for invalid in [
        dict(basis=2),
        dict(signal="group_totals"),
        dict(source="custom"),
        dict(code="run"),
    ]:
        config["checks"] = [check | invalid]
        assert post(client, attachment=record, **ref).status_code == 400
    config["checks"] = []
    assert post(client, attachment=record, **ref).status_code == 409
    config["checks"] = [check]
    config["plan"]["steps"][0] = original | dict(y="c3")
    assert post(client, attachment=record, **ref).status_code == 409
    config["plan"]["steps"][0] = original
    revision = done(client, attachment=record, **ref)
    assert revision.plan["replayOf"] == str(prior.pk)
    assert revision.attachment["run"]["settings"] == config
    assert not messages


def test_followup_replay_requires_the_original_measurement_roles(client, messages):
    record = recorded_table()
    scatter = record["run"]["settings"]["plan"]
    step = scatter | dict(operation="followup", yUnit="")
    check = dict(basis=1, source="model", signal="baseline_coverage")
    config = dict(kind="workflow", plan=dict(steps=[scatter, step], focus=1), checks=[check])
    record["run"]["settings"] = config
    for invalid in [dict(x="c3"), dict(y=None), dict(y="c1"), dict(yUnit="score")]:
        config["plan"]["steps"][1] = step | invalid
        assert post(client, attachment=record).status_code == 400
    config["plan"]["steps"][1] = step
    result = done(client, attachment=record)
    assert result.attachment["run"]["settings"] == config and not messages


def test_grouped_box_plot_validation_and_selection(client, messages):
    a = dict(
        value="A", count=4, observed=4, statistics=dict(min=1, q1=3, median=8, q3=10, max=5001)
    )
    b = dict(value="B", count=2, observed=0, statistics=None)
    unknown = dict(a, value=None)
    figure = dict(kind="grouped", measure="Score", groupBy="Arm", missingRule="common")
    for groups in [
        [a, a],
        [a, unknown],
        [a, b, unknown, unknown],
        [a, b | dict(rows=[2])],
        [a, b | dict(observed=1)],
        [a | dict(value=str(i)) for i in range(13)],
        [a | dict(statistics=a["statistics"] | dict(q1=9)), b],
    ]:
        assert post(client, attachment=saved_chart(figure | dict(groups=groups))).status_code == 400
    snap = done(client, attachment=saved_chart(figure | dict(groups=[a, b, unknown])))
    done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=1)
    focus = json.loads(messages[-1][-1]["content"])["attachment"]["selection"]
    assert focus["label"] == "“B”"
    assert "0 of 2 values available · no estimate" in focus["detail"]
    assert "5001" not in str(messages[-1])


def test_aggregate_bootstrap_figure_checks_summary_and_limits_context(client, messages):
    figure = dict(
        kind="bootstrap",
        statistic="Median",
        measure="Distance",
        unit="m",
        engine="pyodide",
        seed=317,
        missing="common",
        included=25,
        excluded=2,
        estimate=2,
        interval95=[1.5, 3.1],
    )
    item = saved_chart(figure)
    item["chart"].update(title="Median", axis="m")
    for patch in [
        dict(interval95=[4, 3]),
        dict(interval95=[2, 2]),
        dict(estimate=3),
        dict(statistic="Mean"),
        dict(unit="mm"),
        dict(included=2001),
        dict(included=1),
        dict(excluded=10000),
        dict(seed=-1),
        dict(values=[1, 2]),
        dict(engine="other"),
    ]:
        assert post(client, attachment=item | dict(figure=figure | patch)).status_code == 400
    for bounds, expected in [(None, "collapsed"), ([1.5, 3.1], "1.5 to 3.1")]:
        snap = done(client, attachment=item | dict(figure=figure | dict(interval95=bounds)))
        for i, snippet in enumerate([expected, "25 complete · 2 excluded"]):
            done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=i)
            context = json.loads(messages[-1][-1]["content"])["attachment"]
            assert "figure" not in context and snippet in context["selection"]["detail"]


def test_coverage_comparison_validates_denominators_and_projects_focus(client, messages):
    from solvio.access import Attachment
    from solvio.report_analysis import calculations

    a = dict(
        version="v1",
        total=5,
        synthetic=True,
        steps=[dict(measure="Score", observed=4), dict(measure="Pairs", observed=3)],
    )
    b = dict(a, version="This run", total=6)
    figure = dict(kind="coverage", missing="common", series=[a, b])
    item = saved_chart(figure)
    item["chart"].update(
        title="Workflow coverage",
        axis="Observed rows (%)",
        rows=[
            dict(
                label=f"Step {i + 1} · {s['version']}",
                value=100 * s["steps"][i]["observed"] / s["total"],
            )
            for i in range(2)
            for s in (a, b)
        ],
    )
    for patch in [
        dict(total=0),
        dict(total=2),
        dict(steps=a["steps"][:1]),
        dict(version="v1"),
        dict(steps=a["steps"] * 2),
        dict(total=7),
        dict(raw=[1, 2]),
    ]:
        wrong = item | dict(figure=figure | dict(series=[a, b | patch]))
        assert post(client, attachment=wrong).status_code == 400
    for patch in [dict(synthetic=False), dict(rows=item["chart"]["rows"][::-1])]:
        wrong = item | dict(chart=item["chart"] | patch)
        assert post(client, attachment=wrong).status_code == 400
    assert "3/6 observed · 3 missing" in calculations(Attachment.model_validate(item))[-1]
    snap = done(client, attachment=item)
    done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=3)
    context = json.loads(messages[-1][-1]["content"])["attachment"]
    assert "figure" not in context
    assert context["selection"]["label"] == "Step 2 · This run"
    assert "3/6 observed · 3 missing" in context["selection"]["detail"]


def test_paired_missing_breakdown_is_optional_and_checked(client, messages):
    figure = dict(
        kind="bootstrap",
        statistic="Mean paired change",
        measure="Week 4 − baseline",
        unit="m",
        engine="pyodide",
        seed=42,
        missing="common",
        included=30,
        excluded=6,
        estimate=2,
        interval95=[1.5, 3.1],
    )
    item = saved_chart(figure)
    item["chart"].update(title=figure["statistic"], axis="m")
    legacy = done(client, attachment=item)
    assert (
        post(
            client, thread=str(legacy.thread_id), analysisRef=str(legacy.pk), analysisFocus=2
        ).status_code
        == 400
    )
    counts = dict(missingBaseline=1, missingFollowup=3, missingBoth=2)
    for wrong in [
        counts | dict(missingBaseline=2),
        counts | dict(missingFollowup=-1, missingBoth=6),
        counts | dict(missingBoth=2.0),
        counts | dict(ids=[1]),
        dict(missingBoth=6),
    ]:
        bad = item | dict(figure=figure | dict(pairMissing=wrong))
        assert post(client, attachment=bad).status_code == 400
    single = item | dict(
        figure=figure | dict(statistic="Mean", pairMissing=counts),
        chart=item["chart"] | dict(title="Mean"),
    )
    assert post(client, attachment=single).status_code == 400
    snap = done(client, attachment=item | dict(figure=figure | dict(pairMissing=counts)))
    done(client, thread=str(snap.thread_id), analysisRef=str(snap.pk), analysisFocus=2)
    attachment = json.loads(messages[-1][-1]["content"])["attachment"]
    assert "figure" not in attachment
    assert attachment["selection"]["label"] == "Missing pairs"
    assert "30 of 36 complete pairs" in attachment["selection"]["detail"]
    assert "3 missing follow-up only" in attachment["selection"]["detail"]


def test_compact_volcano_limits_and_report():
    from types import SimpleNamespace

    from pydantic import ValidationError

    from solvio.chat_figures import Volcano
    from solvio.report_analysis import calculations

    data = dict(
        kind="volcano",
        contrast="A",
        baseline="B",
        alpha=0.05,
        minimum=1,
        correction="BH",
        initial=0,
        genes=[dict(name=f"G{i}", effect=2, p=0.001, adjusted=0.002) for i in range(128)],
        overview=dict(tested=138, extent=3, bins=[[1400, 0, 0, 4], [1360, 0, 3, 0], [50, 3, 0, 0]]),
    )
    view = Volcano.model_validate(data)
    assert "132 higher and 3 lower" in calculations(SimpleNamespace(figure=view))[0]
    for bins in (
        [[0, 1, 1, 8]],
        [[48, 0, 10, 0]],
        [[0, 4, 0, 0], [0, 6, 0, 0]],
        [[4608, 10, 0, 0]],
        [[0, 9, 0, 0]],
        [[0, -1, 11, 0]],
        [[0, 0, 0, 0], [5, 10, 0, 0]],
    ):
        with pytest.raises(ValidationError):
            Volcano.model_validate({**data, "overview": dict(tested=138, extent=3, bins=bins)})


def test_volcano_pathways_check_counts_tail_and_adjustment():
    from pydantic import ValidationError

    from solvio.chat_figures import Volcano

    genes = [
        dict(name=name, effect=effect, p=0.01, adjusted=0.02)
        for name, effect in zip("ABCD", [-2, 1, 0, 0.2], strict=True)
    ]
    row = dict(name="R-HSA-1 · Test", size=2, overlap=2, p=1 / 6, q=0.5)
    data = dict(
        kind="volcano",
        contrast="A",
        baseline="B",
        alpha=0.05,
        minimum=1,
        correction="BH",
        initial=0,
        genes=genes,
        pathways=dict(
            library=dict(source="Reactome v98", sha256="a" * 64, count=3),
            tested=4,
            totalHits=2,
            hits=2,
            background=4,
            rows=[row],
        ),
    )
    figure = Volcano.model_validate(data)
    assert "2 hits among 2" in figure.pathway(0)["detail"]
    for bad in [
        dict(hits=3),
        dict(tested=5),
        dict(totalHits=3),
        dict(background=1),
        dict(rows=[row, row]),
        dict(rows=[row | {"p": 0.1}]),
        dict(rows=[row | {"overlap": 3}]),
        dict(rows=[row | {"q": 0.15}]),
        dict(rows=[row | {"q": 0.51}]),
    ]:
        with pytest.raises(ValidationError):
            Volcano.model_validate(data | {"pathways": data["pathways"] | bad})


def test_published_point_requires_original_investigation_without_client_evidence(client, messages):
    parent = done(client)
    args = dict(thread=str(parent.thread_id), analysisRef=str(parent.pk), publishedPoint="a" * 64)
    assert post(client, **args).status_code == 409
    assert (
        post(client, **args, attachment={"name": "score.txt", "text": "forged"}).status_code == 400
    )
    assert post(client, **args, analysisFocus=1).status_code == 400
    assert post(client, **args, mode="research").status_code == 400
    assert post(Client(), **args).status_code in (401, 404)
    assert post(client, publishedPoint="a" * 64).status_code == 400
    assert len(messages) == 1


def test_study_run_settings_require_compatible_columns_and_methods(client, messages):
    record = recorded_table()
    settings = record["run"]["settings"]
    settings["method"] = "correlation"
    settings["plan"]["yUnit"] = ""
    original = done(client, attachment=record)
    assert original.attachment["run"]["settings"] == settings
    for method in ("welch", "distributions", "script"):
        settings["method"] = method
        assert post(client, attachment=record).status_code == 400
    settings["method"] = "correlation"
    settings["plan"]["y"] = "c1"
    assert post(client, attachment=record).status_code == 400
    assert not messages


def test_regression_attachment_validates_aggregate_estimates_and_settings():
    from solvio.access import Attachment

    labels = ["Adjusted", "Unadjusted", "Adjusted · HC3", "Omit age"]
    rows = [dict(label=k, value=1) for k in labels]
    chart = dict(title="Adjusted linear regression", axis="Coefficient", synthetic=False, rows=rows)
    terms = [dict(label=k, estimate=1, lower=-1, upper=2) for k in labels]
    figure = dict(kind="regression", exposure="X", outcome="Y", n=12, intervals=terms)
    plan = dict(outcome="c1", exposure="c2", adjust=["c3"])
    run = dict(
        version="solvio.chat-run.v1",
        input="a" * 64,
        output="b" * 64,
        settings=dict(kind="regression", plan=plan),
    )
    item = dict(name="analysis.txt", text="Summary", chart=chart, figure=figure, run=run)
    saved = Attachment.model_validate(item)
    assert saved.figure.select(3) == ("Omit age", "X for Y · coefficient 1 (95% CI -1 to 2)")
    for patch in [
        dict(figure=figure | dict(pairs=[[1, 2]])),
        dict(figure=figure | dict(intervals=[terms[0] | dict(lower=2), *terms[1:]])),
        dict(figure=figure | dict(intervals=[*terms[:2], terms[2] | dict(estimate=0), terms[-1]])),
        dict(chart=chart | dict(rows=[rows[0] | dict(value=0), *rows[1:]])),
        *[
            dict(run=run | dict(settings=dict(kind="regression", plan=plan | dict(adjust=adjust))))
            for adjust in ([], ["c2"], ["c3", "c4"])
        ],
    ]:
        with pytest.raises(ValueError):
            Attachment.model_validate(item | patch)


def test_logistic_regression_attachment_checks_event_counts_coding_and_scale():
    from solvio.access import Attachment

    row = dict(label="arm", value=2)
    chart = dict(title="Binary logistic regression", axis="Odds ratio", synthetic=False, rows=[row])
    term = dict(label="arm", estimate=2, lower=0.7, upper=5)
    odds = dict(events=4, eventIndex=0)
    figure = dict(
        kind="regression",
        exposure="arm",
        outcome="response (yes vs no)",
        n=12,
        intervals=[term],
        odds=odds,
    )
    plan = dict(outcome="c1", exposure="c2", event=0, adjust=[])
    run = dict(
        version="solvio.chat-run.v1",
        input="a" * 64,
        output="b" * 64,
        settings=dict(kind="regression", plan=plan),
    )
    item = dict(name="analysis.txt", text="Summary", chart=chart, figure=figure, run=run)
    assert "odds ratio 2" in Attachment.model_validate(item).figure.select(0)[1]
    for update in [
        dict(odds=None),
        dict(odds=odds | dict(events=11)),
        dict(odds=odds | dict(eventIndex=1)),
        dict(odds=odds | dict(eventIndex=True)),
        dict(intervals=[term | dict(lower=0)]),
        dict(exposure="other"),
    ]:
        with pytest.raises(ValueError):
            Attachment.model_validate(item | dict(figure=figure | update))


def test_competing_risk_counts_and_summary_are_checked():
    from solvio.access import Attachment

    step = dict(
        time=2,
        risk=4,
        events=2,
        censored=1,
        survival=0.25,
        incidence=dict(target=0.5, other=0.25, competing=1),
        lower=0.5 - 1.959963984540054 * 0.25,
        upper=0.5 + 1.959963984540054 * 0.25,
    )
    curve = dict(name="A", n=4, events=2, median=None, steps=[step])
    fig = dict(
        kind="survival",
        endpoint="Relapse",
        competing="Death",
        origin="Entry",
        unit="months",
        initial=2,
        curves=[curve],
    )
    chart = dict(
        title="Cumulative incidence",
        axis="Probability (%)",
        rows=[dict(label="A", value=50)],
        synthetic=False,
    )
    item = dict(name="analysis.txt", text="Results", chart=chart, figure=fig)
    saved = Attachment.model_validate(item)
    assert "competing incidence 0.25" in saved.figure.select(1)[1]
    adjusted = dict(times=[2], values=[[0.42]])
    model = Attachment.model_validate(item | dict(figure=fig | dict(adjusted=adjusted)))
    assert "standardized target incidence 0.42" in model.figure.select(1)[1]
    for change in [
        dict(
            checks=dict(
                predictors=[],
                seed=1729,
                attempted=500,
                valid=500,
                through=2,
                radius=0.03,
                sensitivityError="The cohort-only sensitivity check requires multiple cohorts and a baseline predictor.",
            )
        ),
        dict(times=[1]),
        dict(values=[[1.1]]),
        dict(values=[[0.5, 0.2]]),
        dict(values=[[]]),
    ]:
        with pytest.raises(ValueError):
            Attachment.model_validate(item | dict(figure=fig | dict(adjusted=adjusted | change)))
    for patch in [
        dict(incidence=None),
        dict(incidence=dict(target=0.75, other=0, competing=1)),
        dict(lower=0.1),
        dict(survival=0.5),
        dict(censored=2),
    ]:
        with pytest.raises(ValueError):
            Attachment.model_validate(
                item | dict(figure=fig | dict(curves=[curve | dict(steps=[step | patch])]))
            )
    with pytest.raises(ValueError, match="saved summary"):
        Attachment.model_validate(item | dict(chart=chart | dict(rows=[dict(label="A", value=75)])))


def test_adjusted_revision_preserves_group_outcome_and_exposure(client, messages):
    record = recorded_table()
    settings = record["run"]["settings"]
    settings["method"] = "welch"
    settings["plan"].update(operation="groups", yUnit="")
    prior = done(client, attachment=record)
    ref = dict(thread=str(prior.thread_id), replayOf=str(prior.pk))
    plan = dict(outcome="c1", exposure="c2", adjust=["c3"])
    for patch in (dict(exposure="c4"), dict(outcome="c4"), dict(event=1)):
        record["run"]["settings"] = dict(kind="regression", plan=plan | patch)
        assert post(client, attachment=record, **ref).status_code == 409
    record["run"]["settings"] = dict(kind="regression", plan=plan)
    assert done(client, attachment=record, **ref).plan["replayOf"] == str(prior.pk)
    assert not messages
