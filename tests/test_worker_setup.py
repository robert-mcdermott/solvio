"""Adding workers on the Workers page and setting them up with one command."""

import gzip
import hashlib
import importlib.util
import io
import json
import tarfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from solvio import code_runs, worker_pool, worker_setup
from solvio.compute_backend import PolicyError, backend_for
from solvio.models import CodeRun, ComputeAgent, Lab
from tests.test_code_runs import answer
from tests.test_lab_compute import native_pool, shared  # noqa: F401

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[1]
CODE, BUILTIN, OTHER = ("sha256:" + c * 64 for c in "cbd")
FACTS = dict(engine="docker", arch="x86_64", cpus=16, memoryMB=64000)
LIMITS = dict(cpus=4, memoryMB=8192, seconds=600, filesGB=50)


@pytest.fixture
def desk(settings):
    settings.WORKER_CONFIG = settings.COMPUFAB_CONFIG = ""
    settings.COMPUTE_LABS = frozenset()
    admin = User.objects.create_superuser("boss", password="a long password 1")
    page = Client()
    page.force_login(admin)
    node = Client()

    def post(path, data, client=page, **headers):
        return client.post(path, data, content_type="application/json", **headers)

    def add(name="lab-server", **choice):
        choice = dict(connection="network", server="https://solvio.example.org") | choice
        return post("/api/workers", dict(name=name) | choice)

    def act(name, action, **more):
        agent = ComputeAgent.objects.get(alias=name, enabled=True)
        return post(f"/api/workers/{agent.pk}", dict(action=action) | more)

    def enroll(added):
        command = added.json()["setupCommand"]
        code = command.partition("SOLVIO_CODE=")[2].split()[0]
        return post("/api/worker/enroll", dict(code=code), node)

    def report(token, path, data):
        return post(f"/api/worker/{path}", data, node, HTTP_AUTHORIZATION="Bearer " + token)

    def built(code=CODE, image="", version="", release=None, limits=LIMITS):
        release = release or worker_setup.bundle()[1]
        done = dict(code_image=code, image=image, r_version=version)
        return done | dict(release=release, limits=limits, facts=FACTS)

    def poll(token, code=CODE, image="", key=None, state=None, data=b"", install="a" * 64):
        extra = dict(HTTP_X_SOLVIO_KEY=key, HTTP_X_SOLVIO_STATE=state) if key else {}
        return node.post(
            "/api/worker",
            data,
            content_type="application/octet-stream",
            HTTP_AUTHORIZATION="Bearer " + token,
            HTTP_X_SOLVIO_INSTALLATION=install,
            HTTP_X_SOLVIO_IMAGE=image,
            HTTP_X_SOLVIO_CODE=code,
            HTTP_X_SOLVIO_PARTS="1",
            **extra,
        )

    def connect(name="lab-server", code=CODE, image="", version="", **choice):
        token = enroll(add(name, builtin=bool(image), code=bool(code), **choice)).json()["token"]
        assert report(token, "ready", built(code, image, version)).status_code == 200
        assert poll(token, code, image).status_code == 200
        return token

    def row(name="lab-server"):
        found = page.get("/api/workers").json()["workers"]
        return next(w for w in found if w["name"] == name)

    return SimpleNamespace(**locals())


def test_one_command_takes_a_new_worker_to_ready(desk):
    added = desk.add()
    assert added.status_code == 200
    command = added.json()["setupCommand"]
    code = command.partition("SOLVIO_CODE=")[2].split()[0]
    assert command == (
        "curl -fsS https://solvio.example.org/api/worker/setup | "
        f"SOLVIO_CODE={code} python3 - https://solvio.example.org"
    )
    # The code is shown once and only its hash is kept.
    assert desk.row()["state"] == "waiting" and code not in desk.page.get("/api/workers").text
    assert not ComputeAgent.objects.filter(code_hash=code).exists()
    # No lab had to be chosen or named in a settings file.
    assert Lab.objects.get().owner == desk.admin
    assert list(Lab.objects.get().policy) == ["default"]
    answer = desk.enroll(added)
    assert answer.status_code == 201 and answer.json()["name"] == "lab-server"
    token = answer.json()["token"]
    # The code works once, and the worker gets no job before it is ready.
    assert desk.enroll(added).status_code == 403
    assert desk.poll(token).status_code == 403
    told = desk.report(token, "progress", dict(step="Building solvio-code"))
    assert told.json() == dict(
        name="lab-server", code=True, builtin=False, limits=LIMITS, connected=False
    )
    assert (desk.row()["state"], desk.row()["step"]) == ("setup", "Building solvio-code")
    assert code_runs.available(desk.admin, None) is None
    assert desk.report(token, "ready", desk.built()).status_code == 200
    assert desk.row()["state"] == "offline"
    assert desk.poll(token)["X-Solvio-Action"] == "idle"
    assert desk.report(token, "progress", dict(step="")).json()["connected"]
    row = desk.row()
    assert (row["state"], row["update"], row["step"]) == ("ready", "", "")
    assert row["machine"]["cpus"] == 16 and "SOLVIO_CODE" not in row["command"]
    offer = code_runs.available(desk.admin, None)
    assert offer["online"] and offer["workers"] == [dict(name="lab-server", state="ready")]


def test_a_program_runs_on_a_worker_without_any_policy_file(desk):
    token = desk.connect()
    lab = Lab.objects.get()
    run = code_runs.submit(desk.admin, lab, "python", "print(1)", {"dose.csv": b"a\n1\n"})
    offer = desk.poll(token)
    assert (offer["X-Solvio-Action"], offer["X-Solvio-Kind"]) == ("part", "code")
    assert json.loads(gzip.decompress(offer.content))["program"] == "print(1)"
    run.refresh_from_db()
    done = desk.poll(token, key=offer["X-Solvio-Key"], state="complete", data=answer(run))
    assert done["X-Solvio-Action"] == "ack"
    run.refresh_from_db()
    assert run.state == "complete"
    # Built-in analyses need the other set of programs.
    assert worker_pool.labs() == set() and backend_for(str(lab.pk)).name == "local"


def test_built_in_analyses_use_the_chosen_lab(desk):
    first = Lab.objects.create(owner=desk.admin, name="First")
    second = Lab.objects.create(owner=desk.admin, name="Second")
    desk.connect("plain")
    assert ComputeAgent.objects.get().lab == first and worker_pool.labs() == set()
    desk.connect("full", OTHER, BUILTIN, "4.4.1", lab=str(second.pk))
    # Every worker moves with it, because they share one queue.
    assert {a.lab for a in ComputeAgent.objects.all()} == {second}
    assert worker_pool.labs() == {str(second.pk)}
    pool = backend_for(str(second.pk))
    assert pool.environment()["r_version"] == "4.4.1"
    assert [a.alias for a in pool.available()] == ["full"]
    assert pool.config.permits("0" * 64)
    # A worker with another version of R doesn't mix its results with the others.
    before = pool.environment()
    desk.connect("newer", "", "sha256:" + "e" * 64, "4.5.0")
    pool = backend_for(str(second.pk))
    assert [a.alias for a in pool.available()] == ["newer"] and pool.environment() != before


def test_adding_a_worker_leaves_a_run_under_way_alone(desk):
    Lab.objects.create(owner=desk.admin, name="Lab")
    desk.connect("one", CODE, BUILTIN, "4.4.1")
    lab = str(Lab.objects.get().pk)
    before = backend_for(lab).environment()
    desk.connect("two", CODE, "sha256:" + "e" * 64, "4.4.1")
    assert backend_for(lab).environment() == before
    assert len(backend_for(lab).available()) == 2


def test_workers_join_the_lab_of_an_existing_policy_file(desk, native_pool, settings):  # noqa: F811
    p = native_pool
    settings.WORKER_CONFIG = str(p.cfg)
    settings.COMPUTE_LABS = frozenset([str(p.shared.lab.pk)])
    before = worker_pool.Pool(worker_pool.load(p.cfg)).environment()
    desk.connect("second", CODE, BUILTIN, "4.2.2")
    assert {a.lab for a in ComputeAgent.objects.all()} == {p.shared.lab}
    pool = backend_for(str(p.shared.lab.pk))
    assert pool.environment() == before
    # The file still decides which stored files may be used.
    assert not pool.config.permits("0" * 64)
    shown = desk.page.get("/api/workers").json()
    assert shown["fixed"] and [w["managed"] for w in shown["workers"]] == [False, True]
    other = Lab.objects.create(owner=desk.admin, name="Other")
    refused = desk.add("third", builtin=True, lab=str(other.pk))
    assert refused.status_code == 409 and "policy file" in refused.json()["error"]
    # It can be paused and removed here, and is changed where it was registered.
    assert desk.act("first", "settings", builtin=False).status_code == 409
    assert desk.act("first", "remove").status_code == 200
    assert p.poll().status_code == 403


def test_an_update_waits_for_the_current_job(desk):
    token = desk.connect()
    run = code_runs.submit(desk.admin, Lab.objects.get(), "python", "print(1)", {})
    waiting = code_runs.submit(desk.admin, Lab.objects.get(), "python", "print(2)", {})
    key = desk.poll(token)["X-Solvio-Key"]
    fresh = desk.built(OTHER)
    assert desk.report(token, "ready", fresh).status_code == 409
    assert desk.row()["step"] == "Waiting for the current job to finish"
    run.refresh_from_db()
    desk.poll(token, key=key, state="complete", data=answer(run))
    assert desk.poll(token)["X-Solvio-Action"] == "idle"
    assert desk.report(token, "ready", fresh).status_code == 200
    # The program that was replaced gets nothing more.
    assert desk.poll(token)["X-Solvio-Action"] == "idle"
    assert desk.poll(token, OTHER)["X-Solvio-Action"] == "part"
    waiting.refresh_from_db()
    assert waiting.state == "running" and waiting.plan["worker"]["image"] == OTHER


def test_a_failed_update_leaves_the_worker_in_use(desk):
    token = desk.connect()
    ComputeAgent.objects.update(draining=True)
    desk.report(token, "progress", dict(step="The containment check failed.\x1b[0m", failed=True))
    row = desk.row()
    assert row["state"] == "ready" and row["failed"]
    assert row["step"] == "The containment check failed. [0m"
    code_runs.submit(desk.admin, Lab.objects.get(), "python", "print(1)", {})
    assert desk.poll(token)["X-Solvio-Action"] == "part"


def test_the_page_says_when_an_update_is_due(desk, monkeypatch):
    token = desk.connect()
    changed = desk.act("lab-server", "settings", limits=dict(LIMITS, cpus=8))
    assert "new settings" in changed.json()["workers"][0]["update"]
    limits = desk.report(token, "progress", dict(step="x")).json()["limits"]
    assert limits["cpus"] == 8
    desk.report(token, "ready", desk.built(limits=limits))
    assert not desk.row()["update"]
    monkeypatch.setattr(worker_setup, "bundle", lambda: (b"", "f" * 64))
    assert "newer version" in desk.row()["update"]


def test_a_paused_worker_takes_no_jobs(desk):
    token = desk.connect("one", CODE, BUILTIN, "4.4.1")
    assert desk.act("one", "pause").json()["workers"][0]["state"] == "paused"
    code_runs.submit(desk.admin, Lab.objects.get(), "python", "print(1)", {})
    assert desk.poll(token, image=BUILTIN)["X-Solvio-Action"] == "idle"
    offer = code_runs.available(desk.admin, None)
    assert not offer["online"] and offer["workers"][0]["state"] == "paused"
    assert not backend_for(str(Lab.objects.get().pk)).available()
    desk.act("one", "resume")
    assert desk.poll(token, image=BUILTIN)["X-Solvio-Action"] == "part"


def test_a_removed_worker_is_refused_and_its_name_is_free(desk):
    token = desk.connect()
    run = code_runs.submit(desk.admin, Lab.objects.get(), "python", "print(1)", {})
    desk.poll(token)
    assert desk.act("lab-server", "remove").json()["workers"] == []
    assert desk.poll(token).status_code == 403
    assert desk.report(token, "progress", dict(step="x")).status_code == 403
    with pytest.raises(PolicyError):
        worker_pool.current()
    code_runs.sweep()
    run.refresh_from_db()
    assert run.state == "failed"
    desk.connect()
    assert ComputeAgent.objects.count() == 2


def test_a_new_code_moves_a_worker_to_another_machine(desk):
    old = desk.connect()
    assert desk.poll(old, install="b" * 64).status_code == 403
    again = desk.act("lab-server", "code")
    assert desk.poll(old).status_code == 200
    token = desk.enroll(again).json()["token"]
    assert desk.poll(old).status_code == 403
    desk.report(token, "ready", desk.built())
    assert desk.poll(token, install="b" * 64).status_code == 200


def test_a_code_expires(desk):
    added = desk.add()
    ComputeAgent.objects.update(code_expires=timezone.now() - timedelta(seconds=1))
    assert desk.row()["state"] == "expired" and desk.enroll(added).status_code == 403


def test_a_silent_setup_is_shown_as_stopped(desk):
    token = desk.enroll(desk.add()).json()["token"]
    ComputeAgent.objects.update(step_at=timezone.now() - timedelta(minutes=5))
    assert desk.row()["state"] == "stopped"
    desk.report(token, "progress", dict(step="Install Docker or Podman first", failed=True))
    assert desk.row()["state"] == "failed"


@pytest.mark.parametrize(
    "choice",
    [
        dict(name="two words"),
        dict(name=""),
        dict(code=False),
        dict(server="http://solvio.example.org"),
        dict(server="https://solvio.example.org/$(id)"),
        dict(server="https://solvio.example.org;id"),
        dict(server=""),
        dict(connection="ssh", host="-oProxyCommand=id"),
        dict(connection="ssh", host="me@node;id"),
        dict(connection="ssh", host=""),
        dict(limits=dict(LIMITS, cpus=0)),
        dict(shell="id"),
    ],
)
def test_choices_that_cannot_work_are_refused(desk, choice):
    assert desk.add(**choice).status_code == 400
    assert not ComputeAgent.objects.exists() and not Lab.objects.exists()


def test_the_address_and_the_connection(desk, settings):
    local = desk.add("near", server="http://localhost:8430/").json()["setupCommand"]
    assert local.endswith(" python3 - http://127.0.0.1:8430")
    ssh = desk.add("far", connection="ssh", host="me@node").json()["setupCommand"]
    assert ssh.startswith("uv run manage.py connect_worker me@node --code ")
    assert desk.add("far").status_code == 409
    settings.PRODUCTION = True
    secure = dict(secure=True)
    for choice in (dict(server="http://localhost:8430"), dict(connection="ssh", host="me@node")):
        body = dict(name="x", connection="network") | choice
        assert desk.post("/api/workers", body, **secure).status_code == 400


def test_a_worker_registered_by_hand_shows_its_connection(desk):
    lab = Lab.objects.create(owner=desk.admin, name="Lab")
    agent = ComputeAgent.objects.create(
        lab=lab, alias="by-hand", image=BUILTIN, token_hash="0" * 64
    )
    for seen, state in (
        (None, "offline"),
        (timezone.now() - timedelta(hours=2), "offline"),
        (timezone.now(), "ready"),
    ):
        ComputeAgent.objects.filter(pk=agent.pk).update(seen=seen)
        row = desk.row("by-hand")
        assert row["state"] == state and not row["managed"] and "command" not in row
    assert desk.act("by-hand", "pause").status_code == 200
    assert desk.row("by-hand")["state"] == "paused"
    assert desk.act("by-hand", "settings", code=True).status_code == 409


def test_a_command_for_ssh_names_an_unusual_port(desk):
    desk.add(connection="ssh", host="me@node")
    path = f"/api/workers/{ComputeAgent.objects.get().pk}"
    for host, ending in (("127.0.0.1:8430", ""), ("127.0.0.1:8440", " --port 8440")):
        shown = desk.post(path, dict(action="code"), HTTP_HOST=host, SERVER_PORT=host[-4:])
        found = shown.json()["setupCommand"]
        assert found.startswith("uv run manage.py connect_worker me@node --code ")
        assert found.partition("--code ")[2][32:] == ending


def test_only_administrators_manage_workers(desk):
    desk.add()
    pk = ComputeAgent.objects.get().pk
    staff = User.objects.create_user("staff", is_staff=True)
    for user in (None, staff):
        client = Client()
        if user:
            client.force_login(user)
        assert client.get("/api/workers").status_code == 403
        assert desk.post("/api/workers", dict(name="x"), client).status_code == 403
        assert desk.post(f"/api/workers/{pk}", dict(action="remove"), client).status_code == 403
        assert not client.get("/api/workspace").json()["canManageWorkers"]
    assert desk.page.get("/api/workspace").json()["canManageWorkers"]
    checked = Client(enforce_csrf_checks=True)
    checked.force_login(desk.admin)
    assert desk.post("/api/workers", dict(name="x"), checked).status_code == 403


def test_the_setup_requests_need_the_right_credential(desk, settings):
    token = desk.enroll(desk.add()).json()["token"]
    for path in ("progress", "ready"):
        assert desk.report("7" * 64, path, dict(step="x")).status_code == 403
    assert desk.node.get("/api/worker/source").status_code == 403
    # A browser session is never accepted here.
    signed = dict(HTTP_AUTHORIZATION="Bearer " + token)
    assert desk.page.get("/api/worker/source", **signed).status_code == 403
    assert desk.report(token, "ready", desk.built("")).status_code == 400
    assert desk.report(token, "ready", desk.built(CODE, CODE, "4.4.1")).status_code == 400
    assert desk.report(token, "ready", desk.built(CODE, BUILTIN)).status_code == 400
    assert desk.report(token, "ready", desk.built("latest")).status_code == 400
    settings.PRODUCTION = True
    assert desk.node.get("/api/worker/source", **signed).status_code == 403
    settings.PRODUCTION = False
    limit = [desk.post("/api/worker/enroll", dict(code="0" * 32), desk.node) for _ in range(31)]
    assert limit[0].status_code == 403 and limit[-1].status_code == 429


def test_the_worker_receives_exactly_what_it_builds(desk):
    token = desk.enroll(desk.add()).json()["token"]
    sent = desk.node.get("/api/worker/source", HTTP_AUTHORIZATION="Bearer " + token)
    with tarfile.open(fileobj=io.BytesIO(sent.content)) as tar:
        names = set(tar.getnames())
        script = tar.extractfile("deploy/worker/setup.py").read()
    spec = importlib.util.spec_from_file_location("build_images", ROOT / "deploy/build_images.py")
    build_images = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_images)
    with tarfile.open(fileobj=io.BytesIO(build_images.tracked(*build_images.SOURCES))) as tar:
        tracked = set(tar.getnames())
    new = {"deploy/worker/setup.py", "deploy/worker/agent.Containerfile"}
    assert names | new == tracked | new
    assert len(sent["X-Solvio-Release"]) == 64
    assert hashlib.sha256(desk.node.get("/api/worker/setup").content).digest() == (
        hashlib.sha256(script).digest()
    )


def test_changes_are_recorded_for_the_lab(desk):
    desk.connect()
    desk.act("lab-server", "pause")
    actions = list(Lab.objects.get().events.values_list("action", "detail"))
    assert ("Worker added", dict(name="lab-server")) in actions
    assert ("Worker paused", dict(name="lab-server")) in actions


def test_a_lab_with_work_under_way_keeps_its_workers(desk):
    Lab.objects.create(owner=desk.admin, name="First")
    second = Lab.objects.create(owner=desk.admin, name="Second")
    desk.connect("plain")
    code_runs.submit(desk.admin, Lab.objects.get(name="First"), "python", "print(1)", {})
    refused = desk.add("full", builtin=True, lab=str(second.pk))
    assert refused.status_code == 409 and "running analyses" in refused.json()["error"]
    assert CodeRun.objects.get().lab.name == "First"
