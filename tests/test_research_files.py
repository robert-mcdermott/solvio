import hashlib
import os
import uuid
from io import BytesIO
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from solvio import library_storage as storage
from solvio.models import (
    Lab,
    LibraryFile,
    LibraryRemoval,
    LibraryVersion,
    Membership,
    Project,
    ProjectRestriction,
)
from solvio.research_files import check_pins

pytestmark = pytest.mark.django_db(transaction=True)
DATA = b"\xef\xbb\xbfarm,CRP\r\nA,1\r\nB,5\r\n"


class Bucket:
    def __init__(self):
        self.objects = {}

    def put_object(self, *, Bucket, Key, Body):
        assert Bucket == "test-research" and Key.startswith("solvio/files/")
        assert "measurements" not in Key
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.read()

    def get_object(self, *, Bucket, Key):
        return {"Body": BytesIO(self.objects[Key])}

    def delete_object(self, *, Bucket, Key):
        self.objects.pop(Key, None)


@pytest.fixture(params=["local", "s3"])
def store(request, tmp_path, settings, monkeypatch):
    settings.LIBRARY_ROOT = tmp_path
    settings.LIBRARY_BUCKET = ""
    settings.LIBRARY_QUOTA = 1024**2
    if request.param == "s3":
        if os.getenv("SOLVIO_TEST_VERSITYGW"):
            from benchmarks.live_storage import start_gateway

            return start_gateway(request, settings, tmp_path, monkeypatch)
        if os.getenv("SOLVIO_TEST_S3_BUCKET"):
            from benchmarks.live_storage import use_bucket

            return use_bucket(request, settings, monkeypatch)
        bucket = Bucket()
        settings.LIBRARY_BUCKET = "test-research"
        monkeypatch.setattr(storage, "client", lambda: bucket)
        return bucket.objects
    return tmp_path


@pytest.fixture
def owner(client):
    user = User.objects.create_user("owner")
    client.force_login(user)
    return user


def upload(client, name="measurements.csv", data=DATA, project=None, previous=None, **headers):
    form = {"file": SimpleUploadedFile(name, data)}
    if project:
        form["project"] = str(project.pk)
    if previous:
        form["previous"] = previous
    return client.post("/api/files", form, **headers)


def path(v):
    return "/api/files/versions/" + v["id"]


def test_template_and_tables_must_still_belong_to_same_folder(store, owner, client):
    project = Project.objects.create(owner=owner, title="Study")

    def pin(name, folder=None, data=DATA):
        response = upload(client, name=name, project=folder, data=data)
        item = next(f for f in response.json()["files"] if f["name"] == name)
        v = item["versions"][0]
        return SimpleNamespace(id=v["id"], number=1, sha256=v["sha256"])

    table = pin("measurements.csv", project)
    table.format = "csv"
    recipe = pin("study.workflow.json", project, b"{}")
    private = pin("private.workflow.json", None, b"{}")
    large = pin("large.workflow.json", project, b" " * 16385)
    request = client.get("/api/files").wsgi_request
    run = SimpleNamespace(
        input=table.sha256,
        files=[table],
        settings=SimpleNamespace(kind="workflow"),
        template=recipe,
    )
    assert check_pins(request, None, project, run)
    for template in (private, large, table):
        run.template = template
        assert not check_pins(request, None, project, run)
    run.template = recipe
    recipe.number = 2
    assert not check_pins(request, None, project, run)
    recipe.number = 1
    recipe.sha256 = "0" * 64
    assert not check_pins(request, None, project, run)
    recipe.sha256 = private.sha256
    LibraryFile.objects.get(versions__pk=recipe.id).delete()
    assert not check_pins(request, None, project, run)


def test_private_versions_and_integrity(store, owner, client, settings):
    item = upload(client).json()["files"][0]
    assert item["mention"] == "@me/measurements.csv"
    v1 = item["versions"][0]
    assert v1["sha256"] == hashlib.sha256(DATA).hexdigest()
    assert upload(client).status_code == 409
    v2, prior = upload(client, data=b"new", previous=v1["id"]).json()["files"][0]["versions"]
    assert prior == v1 and v2["number"] == 2
    assert upload(client, previous=v1["id"]).status_code == 409
    url = "/api/files/" + item["id"]
    assert (
        client.delete(url, {"previous": v1["id"]}, content_type="application/json").status_code
        == 409
    )
    changed = client.patch(
        url, {"previous": v2["id"], "name": "blood sample.csv"}, content_type="application/json"
    )
    assert changed.json()["files"][0]["mention"] == "@me/blood%20sample.csv"
    first = client.get(path(v1))
    assert first.content == DATA and "no-store" in first["Cache-Control"]
    assert "attachment" in first["Content-Disposition"]
    assert client.get(path(v2)).content == b"new"
    settings.LIBRARY_QUOTA = len(DATA) + 3
    assert upload(client, name="another.tsv").status_code == 413
    client.force_login(User.objects.create_user("other"))
    assert not client.get("/api/files").json()["files"]
    assert client.get(path(v1)).status_code == 404
    assert (
        client.delete(url, {"previous": v2["id"]}, content_type="application/json").status_code
        == 404
    )
    client.force_login(owner)
    key = storage.key(LibraryVersion.objects.get(pk=v1["id"]))
    if isinstance(store, dict):
        store[key] = b"x" * len(DATA)
    else:
        (store / key).write_bytes(b"x" * len(DATA))
    assert client.get(path(v1)).status_code == 503
    assert (
        client.delete(url, {"previous": v2["id"]}, content_type="application/json").status_code
        == 200
    )
    assert client.get(path(v2)).status_code == 404
    assert client.delete("/api/files/deleted/" + item["id"]).status_code == 200
    assert not LibraryRemoval.objects.exists()
    assert not (store if isinstance(store, dict) else list(store.rglob("*.csv")))


def test_scope_and_revocation(store, owner, client):
    lab = Lab.objects.create(owner=owner, name="Shared")
    project = Project.objects.create(owner=owner, lab=lab, title="Project2")
    other = Project.objects.create(owner=owner, lab=lab, title="Other")
    headers = {"HTTP_X_SOLVIO_LAB": str(lab.pk)}
    assert upload(client, project=project).status_code == 404
    assert upload(client, **headers).status_code == 400
    personal = upload(client).json()["files"][0]["versions"][0]
    assert client.get(path(personal), **headers).status_code == 404
    member = User.objects.create_user("member")
    membership = Membership.objects.create(user=member, lab=lab, role="editor")
    client.force_login(member)
    item = upload(client, project=project, **headers).json()["files"][0]
    assert item["mention"] == "@project2/measurements.csv" and item["remove"]
    v = item["versions"][0]
    assert client.get(path(v)).status_code == 404
    assert client.get(path(v), **headers).content == DATA
    # An editor can't delete a file to which someone else added a version.
    LibraryVersion.objects.filter(pk=v["id"]).update(uploader=owner.pk)
    assert (
        client.delete(
            "/api/files/" + item["id"],
            {"previous": v["id"]},
            content_type="application/json",
            **headers,
        ).status_code
        == 403
    )
    updated = upload(client, project=project, previous=v["id"], data=b"updated", **headers)
    current, previous = updated.json()["files"][0]["versions"]
    assert previous == v and current["number"] == 2
    client.force_login(owner)
    named = upload(client, project=project, name="steps.workflow.json", data=b"{}", **headers)
    spec = next(f for f in named.json()["files"] if f["name"] == "steps.workflow.json")
    template = spec["versions"][0]
    client.force_login(member)
    membership.role = "reader"
    membership.save()
    assert upload(client, project=project, **headers).status_code == 403
    resp = client.get("/api/files", **headers)
    assert not resp.json()["write"]
    pin = SimpleNamespace(id=v["id"], number=1, format="csv")
    run = SimpleNamespace(
        input=v["sha256"], files=[pin], settings=SimpleNamespace(kind="table"), template=None
    )
    assert check_pins(resp.wsgi_request, lab, project, run)
    assert client.get(path(v), **headers).content == DATA
    shared = SimpleNamespace(
        input=v["sha256"],
        files=[pin],
        settings=SimpleNamespace(kind="workflow"),
        template=SimpleNamespace(**{k: template[k] for k in ("id", "number", "sha256")}),
    )
    assert client.get(path(template), **headers).content == b"{}"
    assert check_pins(resp.wsgi_request, lab, project, shared)
    assert not check_pins(resp.wsgi_request, lab, other, shared)
    validation = SimpleNamespace(
        input=v["sha256"],
        template=None,
        files=[pin, SimpleNamespace(id=current["id"], number=2, format="csv")],
        settings=SimpleNamespace(
            kind="factors", plan=SimpleNamespace(external=current["sha256"], transport=None)
        ),
    )
    assert not check_pins(resp.wsgi_request, lab, project, validation)
    assert not check_pins(resp.wsgi_request, lab, other, run)
    run.input = "0" * 64
    assert not check_pins(resp.wsgi_request, lab, project, run)
    ProjectRestriction.objects.create(project_id=project.pk, lab=lab)
    restricted = client.get("/api/files", **headers)
    assert not restricted.json()["files"]
    assert not check_pins(restricted.wsgi_request, lab, project, shared)
    assert client.get(path(template), **headers).status_code == 404
    assert client.get(path(v), **headers).status_code == 404
    membership.delete()
    assert client.get(path(v), **headers).status_code == 404
    assert lab.events.filter(action="library.download").exists()
    project.delete()
    assert str(LibraryVersion.objects.get().pk) == personal["id"]
    assert len(store if isinstance(store, dict) else list(store.rglob("*.csv"))) == 1
    client.force_login(owner)
    assert client.get(path(personal)).content == DATA


def test_failed_storage_and_cleanup(store, owner, client, monkeypatch):
    put = storage.put

    def broken(version, data):
        put(version, data)
        raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(storage, "put", broken)
        assert upload(client).status_code == 503
    assert not LibraryFile.objects.exists()
    assert not (store if isinstance(store, dict) else list(store.rglob("*.csv")))
    item = upload(client).json()["files"][0]
    with monkeypatch.context() as patch:
        patch.setattr(storage, "remove", lambda ticket: False)
        LibraryFile.objects.get(pk=item["id"]).delete()
    assert LibraryRemoval.objects.count() == 1
    call_command("clean_library")
    assert not LibraryRemoval.objects.exists()


def test_names_and_non_tables(store, owner, client):
    assert upload(client, name="bad@file.csv").status_code == 400
    assert upload(client, name=".env").status_code == 400
    p1, p2 = [Project.objects.create(owner=owner, title="Group") for _ in range(2)]
    for p in (p1, p2):
        result = upload(client, name="image.png", data=b"\x89PNG", project=p)
    files = result.json()["files"]
    assert len({f["mention"] for f in files}) == 2
    assert client.get(path(files[0]["versions"][0])).content == b"\x89PNG"
    client.logout()
    assert client.get("/api/files").status_code == 404
    client.force_login(User.objects.create_user("guest-" + uuid.uuid4().hex))
    assert client.get("/api/files").status_code == 404


def test_revoke_during_upload(store, owner, client, monkeypatch):
    lab = Lab.objects.create(owner=owner, name="Team")
    project = Project.objects.create(owner=owner, lab=lab, title="Site")
    member = User.objects.create_user("uploader")
    membership = Membership.objects.create(lab=lab, user=member, role="editor")
    client.force_login(member)
    put = storage.put

    def revoke(version, data):
        put(version, data)
        membership.delete()

    monkeypatch.setattr(storage, "put", revoke)
    assert upload(client, project=project, HTTP_X_SOLVIO_LAB=str(lab.pk)).status_code == 404
    assert not LibraryVersion.objects.exists()
    assert not (store if isinstance(store, dict) else list(store.rglob("*.csv")))


def test_configured_endpoint(settings, monkeypatch):
    """Exercise boto3's endpoint construction and request serialization without a network."""
    from botocore.awsrequest import AWSResponse
    from botocore.httpsession import URLLib3Session
    from urllib3.response import HTTPResponse

    for env in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "example")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "example")
    settings.LIBRARY_ENDPOINT = "https://storage.example.test"
    settings.LIBRARY_BUCKET = "lab-files"
    settings.LIBRARY_REGION = "us-east-1"
    version = LibraryVersion(
        size=len(DATA), sha256=storage.digest(DATA), store=storage.store_id(), suffix=".csv"
    )
    calls = []

    def intercept(self, request):
        calls.append(request.method)
        assert (
            request.url.split("?")[0]
            == f"https://storage.example.test/lab-files/solvio/files/{version.pk.hex}.csv"
        )
        assert request.headers["Authorization"].startswith(b"AWS4-HMAC-SHA256")
        if request.method == "PUT":
            assert DATA in request.body.read()
        content = DATA if request.method == "GET" else b""
        return AWSResponse(
            request.url,
            200,
            {"content-length": str(len(content))},
            HTTPResponse(body=BytesIO(content), preload_content=False),
        )

    monkeypatch.setattr(URLLib3Session, "send", intercept)
    storage.put(version, DATA)
    assert storage.read(version) == DATA
    storage.schedule_removal(version)
    assert calls == ["PUT", "GET", "DELETE"]


def test_large_file_is_verified_before_streaming(store, owner, client, settings):
    settings.LIBRARY_QUOTA = 24 * 1024**2
    data = b"large\n" + b"1234567\n" * (2 * 1024**2)
    version = upload(client, data=data).json()["files"][0]["versions"][0]
    assert version["size"] == len(data)
    assert version["sha256"] == hashlib.sha256(data).hexdigest()
    response = client.get(path(version))
    assert response.streaming and int(response["Content-Length"]) == len(data)
    digest = hashlib.sha256()
    for chunk in response.streaming_content:
        assert 0 < len(chunk) <= storage.CHUNK
        digest.update(chunk)
    assert digest.hexdigest() == version["sha256"]
    key = storage.key(LibraryVersion.objects.get(pk=version["id"]))
    if isinstance(store, dict):
        store[key] = data[:-1] + b"x"
    else:
        with (store / key).open("ab") as target:
            target.write(b"x")
    failure = client.get(path(version))
    assert failure.status_code == 503 and not failure.streaming


def test_dictionary_scope_pins_and_summary(store, owner, client):
    from copy import deepcopy

    from pydantic import ValidationError

    from solvio.access import MAPPING_DECISIONS, Attachment
    from solvio.research_files import check_inspection

    project = Project.objects.create(owner=owner, title="Other")
    sources = []
    for name in ["a.csv", "b.tsv", "observed.csv", "external.tsv"]:
        response = upload(client, name=name)
        entry = next(f for f in response.json()["files"] if f["name"] == name)
        v = entry["versions"][0]
        sources.append(dict(id=v["id"], number=1, name=name, sha256=v["sha256"]))
    attachment = {
        "name": "harmonization.txt",
        "text": "Proposals only",
        "dictionaryReview": {
            "version": 1,
            "sources": sources,
            "coverage": "Two cohorts",
            "rows": [
                {
                    "a": "a",
                    "b": "b",
                    "unitA": "m",
                    "unitB": "cm",
                    "basis": "Height",
                    "decision": "Convert",
                    "action": "Divide by 100",
                    "checks": "All observed",
                }
            ],
        },
        "chart": {
            "title": "Cohort harmonization",
            "axis": "Proposed field mappings",
            "synthetic": False,
            "rows": [
                {"label": decision, "value": int(decision == "Convert")}
                for decision in MAPPING_DECISIONS
            ],
        },
    }
    validated = Attachment.model_validate(attachment)
    request = response.wsgi_request
    for pin in validated.dictionaryReview.sources:
        assert check_inspection(request, None, None, pin, exact_scope=True)
        assert not check_inspection(request, None, project, pin, exact_scope=True)
    pin.sha256 = "a" * 64
    assert not check_inspection(request, None, None, pin, exact_scope=True)
    for n in range(6):
        bad = deepcopy(attachment)
        review = bad["dictionaryReview"]
        if n == 0:
            review["sources"].pop()
        if n == 1:
            review["sources"][1] = review["sources"][0]
        if n == 2:
            review["rows"][0]["decision"] = "Aligned"
        if n == 3:
            review["sources"] = review["sources"][:2]
        if n == 4:
            review["rows"][0]["raw"] = ["participant"]
        if n == 5:
            bad["chart"]["rows"].reverse()
        with pytest.raises(ValidationError):
            Attachment.model_validate(bad)


def test_project_storage_counts_verified_rows_before_transfer(store, owner, client, settings):
    settings.LIBRARY_QUOTA = 6 * 1024**2
    lab = Lab.objects.create(name="Analysis", owner=owner)
    project = Project.objects.create(owner=owner, lab=lab, title="Study")
    other = Project.objects.create(owner=owner, lab=lab, title="Separate")
    settings.COMPUTE_LABS = {str(lab.pk)}
    headers = {"HTTP_X_SOLVIO_LAB": str(lab.pk)}
    data = b"\xef\xbb\xbfage,x,note,y\r\n" + b'45,3,"a,b",6\r\n' * 200000

    def pin(name, payload):
        files = upload(client, name, payload, project, **headers).json()["files"]
        v = next(f for f in files if f["name"] == name)["versions"][0]
        return dict(id=v["id"], name=name, sha256=v["sha256"], number=1)

    def counts(version, folder=project, **extra):
        return client.post(
            f"/api/compute/{folder.pk}/coverage",
            dict(inspection=version, roles=["y", "x", "age"], **extra),
            content_type="application/json",
            **headers,
        )

    version = pin("panel.csv", data)
    assert counts(version).json() == dict(total=200000, pairs=200000, complete=200000)
    assert counts(version, other).status_code == 404
    over = pin("over.csv", b"age,x,y\n" + b"1,2,3\n" * 200001)
    assert counts(over).status_code == 409
    assert counts(over, allowStream=True).json() == dict(stream=True)
    key = storage.key(LibraryVersion.objects.get(pk=version["id"]))
    changed = data.replace(b"45,3", b"46,3", 1)
    if isinstance(store, dict):
        store[key] = changed
    else:
        (store / key).write_bytes(changed)
    assert counts(version).status_code == 409


def test_streamed_project_reads_only_selected_columns(store, owner, client, monkeypatch):
    from solvio import stream_jobs

    lab = Lab.objects.create(name="Analysis", owner=owner)
    project = Project.objects.create(owner=owner, lab=lab, title="Study")
    payload = b'age\tnote\tdose\tscore\r\n45\t"a\tb"\t3\t6\r\nNA\tunused\t2\t8\r\n'
    files = upload(client, "table.tsv", payload, project, HTTP_X_SOLVIO_LAB=str(lab.pk)).json()[
        "files"
    ]
    version = LibraryVersion.objects.get(pk=files[0]["versions"][0]["id"])
    monkeypatch.setattr(storage, "read", lambda *a: pytest.fail("Read entire library object"))
    roles = ("score", "dose", "age")
    plan = stream_jobs.plan_for([version], stream_jobs.Stream(roles))
    with storage.verified_copy(version) as data:
        width, indices = stream_jobs.header(data, version, plan["roles"])
        assert list(stream_jobs.records(data, version, width, indices)) == [
            [6, 3, 45],
            [8, 2, None],
        ]


def test_discovery_metadata_is_current_and_scoped(store, owner, client, monkeypatch):
    import gzip

    item = upload(client).json()["files"][0]
    v = item["versions"][0]
    assert item["columns"] == ["arm", "CRP"]
    url = "/api/files/" + item["id"]
    params = {
        "previous": v["id"],
        "expectedName": item["name"],
        "description": "Baseline cohort",
        "previousDescription": "",
    }
    assert client.patch(url, params, content_type="application/json").status_code == 200
    assert client.patch(url, params, content_type="application/json").status_code == 409
    params["previousDescription"] = "Baseline cohort"
    params["description"] = "x" * 401
    assert client.patch(url, params, content_type="application/json").status_code == 400
    result = upload(client, previous=v["id"], data=b"age,weight\n70,65\n").json()["files"][0]
    assert result["columns"] == ["age", "weight"] and result["description"] == "Baseline cohort"
    assert (
        client.delete(
            url,
            {"previous": result["versions"][0]["id"], "expectedName": "other.csv"},
            content_type="application/json",
        ).status_code
        == 409
    )
    version = LibraryVersion.objects.get(pk=result["versions"][0]["id"])
    LibraryVersion.objects.filter(file=version.file).update(columns=None)
    call_command("index_library")
    version.refresh_from_db()
    assert version.columns == ["age", "weight"]
    assert LibraryVersion.objects.get(pk=v["id"]).columns is None
    payload = gzip.compress(b'{"group":"protectedValue","weight":3}\n')
    upload(client, "sample.jsonl.gz", payload)
    with monkeypatch.context() as patch:
        patch.setattr(storage, "open_source", lambda *_: pytest.fail("listing read storage"))
        response = client.get("/api/files")
        assert response.json()["files"][1]["columns"] == ["group", "weight"]
        assert b"protectedValue" not in response.content
        client.force_login(User.objects.create_user("outsider"))
        assert not client.get("/api/files").json()["files"]
        assert client.patch(url, params, content_type="application/json").status_code == 404


def test_bounded_headers_preserve_input():
    import gzip

    from solvio.library_metadata import column_names

    for name, payload, expected in [
        ("x.tsv", b"arm\ttime\n1\t3", ["arm", "time"]),
        ("x.csv.gz", gzip.compress(DATA), ["arm", "CRP"]),
        ("x.tsv.gz", gzip.compress(b"X" * 200000), []),
        ("x.csv", b"invalid,\xff", []),
        ("x.csv", b'a,"b,c"\n1,2', ["a", "b,c"]),
        ("x.csv", b"x,X\n1,2", []),
        ("x.csv", b"a,\x00", []),
        ("x.jsonl", b'{"x":2,"group":"A"}\n', ["x", "group"]),
        ("x.jsonl", b'{"escape\\ud800":1}', []),
        ("x.vcf", b"#CHROM\tprivateID", []),
        ("x.csv.gz", b"corrupt", []),
    ]:
        f = BytesIO(payload)
        assert column_names(name, f) == expected
        assert f.read() == payload


def preparation(client, item, **headers):
    v = item["versions"][0]
    pin = {k: v[k] for k in ["id", "number", "sha256"]} | {"name": item["name"]}

    def request(**options):
        return client.post(
            path(v) + "/prepare",
            {"source": pin, **options},
            content_type="application/json",
            **headers,
        )

    return request


def test_reviewed_copy_is_separate_immutable_and_selective(store, owner, client):
    data = b'participant_id\tday\tvalue\tflag\tcomment\n001\t1\tNA\tYES\t"note\tprivate"\n001\t1\tNA\tYES\t"note\tprivate"\n1\t2\t3\tno\tone\n'
    item = upload(client, "study.tsv", data).json()["files"][0]
    request = preparation(client, item)
    review = request().json()
    assert [r["kind"] for r in review["rules"]] == ["duplicates", "missing", "binary"]
    assert "private" not in str(review) and LibraryVersion.objects.count() == 1
    for patch in (
        {"apply": [1]},
        {"apply": [5], "review": review["review"]},
        {"apply": [2, 2], "review": review["review"]},
        {"apply": [1], "review": "0" * 64},
    ):
        assert request(**patch).status_code == 409
    assert LibraryVersion.objects.count() == 1
    # Explicitly pinned input remains reproducible after a newer upload.
    assert (
        upload(
            client, "study.tsv", b"id\tvalue\n001\t9\n", previous=item["versions"][0]["id"]
        ).status_code
        == 200
    )
    result = request(apply=[0, 2], review=review["review"]).json()
    version = LibraryVersion.objects.get(pk=result["prepared"])
    assert (
        version.file.owner == owner and version.number == 1 and str(version.file_id) != item["id"]
    )
    assert "study.tsv v1" in version.file.description and "binary@4" in version.file.description
    assert storage.read(version).splitlines()[1:] == [
        b'001\t1\tNA\t1\t"note\tprivate"',
        b"1\t2\t3\t0\tone",
    ]
    assert client.get(path(item["versions"][0])).content == data
    assert request(apply=[0, 2], review=review["review"]).status_code == 409
    assert version.file.versions.count() == 1
    client.force_login(User.objects.create_user("someone"))
    assert request().status_code == 404


def test_preparation_rechecks_project_permissions(store, owner, client):
    lab = Lab.objects.create(owner=owner, name="Lab")
    project = Project.objects.create(owner=owner, lab=lab, title="Shared")
    headers = {"HTTP_X_SOLVIO_LAB": str(lab.pk)}
    item = upload(client, data=b"patient_id,x\n01,NA\n02,3\n", project=project, **headers).json()[
        "files"
    ][0]
    editor = User.objects.create_user("editor")
    member = Membership.objects.create(lab=lab, user=editor, role="editor")
    client.force_login(editor)
    request = preparation(client, item, **headers)
    changes = dict(apply=[0], review=request().json()["review"])
    member.role = "reader"
    member.save()
    assert request(**changes).status_code == 403
    assert LibraryFile.objects.count() == 1
    client.force_login(owner)
    result = request(**changes).json()
    copy = LibraryVersion.objects.get(pk=result["prepared"])
    assert copy.file.project == project and copy.file.owner is None
    assert storage.read(copy).splitlines()[1] == b"01,"


def test_preparation_conflicts_and_unknown_text_are_never_deleted(store, owner, client):
    data = b"participant_id,day,x,value\n01,0,0,trace\n01,0,0,trace\n01,0,yes,4\n"
    item = upload(client, data=data).json()["files"][0]
    review = preparation(client, item)().json()
    assert review["conflicts"] == 1
    assert review["rules"] == [dict(kind="binary", column=2, count=1)]
    assert LibraryVersion.objects.count() == 1


def pinned_item(file):
    return {"name": file["name"], **{k: file["versions"][0][k] for k in ("number", "id", "sha256")}}


def new_file(client, name, data, **kwargs):
    result = upload(client, name, data, **kwargs).json()
    return next(f for f in result["files"] if f["name"] == name)


def prepared_item(response):
    data = response.json()
    return next(f for f in data["files"] if f["versions"][0]["id"] == data["prepared"])


BOOK = b"""table,variable,type,min,max,missing,coding,required,unit
,age,integer,0,120,-77|NR,,no,years
,arm,binary,,,,A=control|B=exposed,yes,
other,foo,numeric,,,,,,
"""


def test_dictionary_recipe_replay_and_row_provenance(store, owner, client):
    raw = b"id,age,arm\nx1,0,A\nx2,NR,control\nx3,-77,exposed\nx4,120,B\n"
    original = new_file(client, "data.csv", raw)
    book = pinned_item(new_file(client, "book.csv", BOOK))
    check = preparation(client, original)
    guide = check(dictionary=book).json()
    assert guide["violations"] == 0 and guide["validation"]["fields"][0]["missing"] == 2
    assert guide["rules"] == [
        dict(column=1, kind="blank", count=2),
        dict(column=2, kind="encode", count=2),
    ]
    assert check(review=guide["review"], apply=[0, 1]).status_code == 409
    assert check(dictionary=book, review=guide["review"], apply=[0]).status_code == 409
    assert LibraryVersion.objects.count() == 2
    copy = prepared_item(check(dictionary=book, review=guide["review"], apply=[0, 1]))
    assert copy["versions"][0]["prepared"]
    recipe = pinned_item(copy)
    assert client.get(path(recipe)).content.splitlines()[2:4] == [b"x2,,A", b"x3,,B"]
    assert client.get(path(pinned_item(original))).content == raw
    audit_url = path(recipe) + "/audit"
    manifest = client.get(audit_url).json()
    assert manifest["before"] == guide["validation"] and manifest["after"]["fields"] == [
        {"field": "age", "missing": 2},
        {"field": "arm"},
    ]
    assert manifest["preparedBy"] == owner.pk and manifest["output"] == recipe
    assert manifest["steps"] == [
        dict(kind=kind, field=field, sourceRows=[2, 3], matched=2, changed=2)
        for kind, field in [("blank", "age"), ("encode", "arm")]
    ]
    assert "x2" not in str(manifest)
    # New versions of both the dictionary and the output must not change the recipe.
    new_file(client, "book.csv", BOOK.replace(b"-77", b"-78"), previous=book["id"])
    new_file(client, copy["name"], b"another,table\n1,2", previous=recipe["id"])
    assert client.get(audit_url).json() == manifest
    # A database may return JSON object keys in a different order.
    saved = LibraryVersion.objects.get(pk=recipe["id"])
    saved.preparation["study"] = dict(reversed(list(saved.preparation["study"].items())))
    saved.save(update_fields=["preparation"])
    verify_url = path(recipe) + "/verify-preparation"
    assert client.post(verify_url).json() == {"sha256": recipe["sha256"]}
    second = new_file(client, "new.tsv", b"arm\tid\tage\ncontrol\ty1\t-77\nA\ty2\t1")
    replay = preparation(client, second)
    review = replay(recipe=recipe).json()
    assert [r["column"] for r in review["rules"]] == [2, 0]
    assert replay(recipe=recipe, review=review["review"], apply=[0]).status_code == 409
    second_copy = prepared_item(replay(recipe=recipe, review=review["review"], apply=[0, 1]))
    audit2 = client.get(path(pinned_item(second_copy)) + "/audit").json()
    assert audit2["dictionary"] == book and audit2["recipe"] == recipe
    assert (
        client.get(path(pinned_item(second_copy))).content
        == b"arm\tid\tage\r\nA\ty1\t\r\nA\ty2\t1\r\n"
    )
    different = new_file(client, "other.csv", b"age,arm\n2,control")
    assert preparation(client, different)(recipe=recipe).status_code == 409
    client.force_login(User.objects.create_user("stranger"))
    assert client.get(audit_url).status_code == 404
    assert client.post(verify_url).status_code == 404


def test_dictionary_violations_and_scope_block_copy(store, owner, client):
    file = new_file(client, "data.csv", b"age,arm\n-77,A\n25.5,\n121,unknown\n2,control")
    check = preparation(client, file)
    book = pinned_item(new_file(client, "book.csv", BOOK))
    guide = check(dictionary=book).json()
    assert guide["violations"] == 4
    assert guide["validation"]["fields"] == [
        dict(field="age", blank=1, missing=1, invalid=1, outside=1),
        dict(field="arm", missing=1, required=1, unknown=1, encode=1),
    ]
    assert check(dictionary=book, review=guide["review"], apply=[0, 1]).status_code == 409
    shared = Project.objects.create(owner=owner, title="Elsewhere")
    alternate = pinned_item(new_file(client, "different.csv", BOOK, project=shared))
    assert check(dictionary=alternate).status_code == 409
    for n, bad in enumerate(
        [
            BOOK.replace(b"A=control", b"A=B"),
            BOOK.replace(b"0,120", b"130,120"),
            BOOK.replace(b"age", b"years"),
            BOOK.replace(b"min", b"lim"),
            BOOK.replace(b"-77|NR", b"NR|NR"),
        ]
    ):
        assert (
            check(dictionary=pinned_item(new_file(client, f"bad{n}.csv", bad))).status_code == 409
        )
    assert not LibraryVersion.objects.filter(preparation__isnull=False).exists()


def test_audit_distinguishes_dropped_rows_from_rewritten_cells(store, owner, client):
    file = new_file(client, "repeat.csv", b"id,x\n001,NA\n001,NA\n002,4")
    check = preparation(client, file)
    guide = check().json()
    result = prepared_item(check(review=guide["review"], apply=[0, 1]))
    audit = client.get(path(pinned_item(result)) + "/audit").json()
    assert audit["outputRows"] == 2
    url = path(pinned_item(result)) + "/verify-preparation"
    assert client.post(url).status_code == 200
    copy = LibraryVersion.objects.get(pk=pinned_item(result)["id"])
    copy.preparation["steps"][0]["changed"] = 0
    copy.save(update_fields=["preparation"])
    assert client.post(url).status_code == 409
    assert LibraryVersion.objects.count() == 2
    assert audit["steps"] == [
        dict(field=None, kind="duplicates", matched=1, changed=1, sourceRows=[2]),
        dict(field="x", kind="missing", matched=2, changed=1, sourceRows=[1]),
    ]


def study_check(client, items, protocol=None, *, schedule=None, **headers):
    return client.post(
        "/api/files/validate-study",
        {
            "sources": [pinned_item(f) for f in items],
            "protocol": pinned_item(protocol) if protocol else None,
            "schedule": schedule,
        },
        content_type="application/json",
        **headers,
    )


def test_study_protocol_across_visits_and_enrollment(store, owner, client):
    people = new_file(
        client,
        "participants.csv",
        b"participant_id,enrollment_date,threshold\nprivate-1,2021-04-01,8\nprivate-2,2021-04-05,6\nprivate-3,2021-04-06,12",
    )
    visits = new_file(
        client,
        "visits.csv",
        b"subject,day,visit_date,result\nprivate-1,0,2021-03-31,9\nprivate-1,7,2021-04-08,5\nprivate-1,7.0,2021-04-08,4\nprivate-2,0,2021-04-05,5\nprivate-4,7,2021-04-12,2",
    )
    book = new_file(
        client,
        "protocol.csv",
        b"table,key,visit,expected,left,operator,right_table,right\nvisits.csv,subject,day,0|7,result,<=,participants.csv,threshold",
    )
    result = study_check(client, [people, visits], book)
    assert result.status_code == 200 and b"private-" not in result.content
    report = result.json()
    assert report["digest"] == study_check(client, [people, visits], book).json()["digest"]
    assert (
        report["protocol"] == pinned_item(book) and report["shared"] == 2 and not report["passed"]
    )
    issues = {x["message"]: x for x in report["tables"][1]["issues"]}
    assert issues["Conflicting observations for the same key"]["records"] == [3]
    assert issues["Missing scheduled visits"]["count"] == 3
    assert report["tables"][1]["schedule"] == [
        dict(time="0", expected=3, missing=1, reference="participants.csv", records=[3]),
        dict(time="7", expected=3, missing=2, reference="participants.csv", records=[2, 3]),
    ]
    assert issues["Participants with no visit records"]["count"] == 1
    assert issues["Participant absent from roster"]["records"] == [5]
    assert issues["Failed visit_date >= participants.csv / enrollment_date"]["records"] == [1]
    assert issues["Failed result <= participants.csv / threshold"]["count"] == 1
    assert report["comparisons"][0]["unavailable"] == 2
    assert LibraryVersion.objects.count() == 3


def test_study_conflicts_missing_and_invalid_clocks(store, owner, client):
    a = new_file(
        client,
        "outcomes.csv",
        b"id,visit_date,score,start_date,end_date\n01,2020-02-29,2,2020-03-01,2020-02-29\n01,2021-02-29,3,,",
    )
    b = new_file(
        client,
        "labs.tsv",
        b"id\tvisit_date\tscore\n01\t2020-02-29\t4\n01\t2020-03-21\t1\n01\t2020-03-21\t1",
    )
    report = study_check(client, [a, b]).json()
    assert not report["passed"]
    assert "Failed score = labs.tsv / score" in str(report)
    assert "Failed start_date <= end_date" in str(report)
    assert "Missing, invalid or mixed visit clock" in str(report)
    assert "Duplicate observation" in str(report)
    assert "Missing scheduled visits" not in str(report)
    assert study_check(client, [a, a]).status_code == 409
    assert (
        study_check(
            client,
            [a, b],
            new_file(client, "bad.csv", b"table,visit,expected\nlabs.tsv,visit_date,0|0.0"),
        ).status_code
        == 409
    )


def test_study_check_access_and_exact_keys(store, owner, client):
    a = new_file(client, "people.csv", b"id,arm\n001,A\n1,B")
    b = new_file(client, "results.csv", b"id,day,value\n1,7,1\n001,0,3")
    report = study_check(client, [a, b]).json()
    assert report["passed"] and report["shared"] == 2
    project = Project.objects.create(owner=owner, title="Other")
    book = new_file(client, "protocol.csv", b"table,role\npeople.csv,roster", project=project)
    assert study_check(client, [a, b], book).status_code == 409
    client.force_login(User.objects.create_user("stranger"))
    assert study_check(client, [a, b]).status_code == 404


def test_study_calendar_order_is_independent_of_row_order(store, owner, client):
    people = new_file(client, "participants.csv", b"id,arm\n1,A\n2,B")
    visits = new_file(
        client,
        "visits.csv",
        b"id,day,visit_date\n1,7,2020-03-08\n1,0,2020-03-01\n2,14,2020-02-15\n2,0,2020-03-05",
    )
    report = study_check(client, [people, visits]).json()
    assert report["tables"][1]["visit"] == "day"
    assert report["tables"][1]["issues"] == [
        dict(message="Visit date precedes an earlier scheduled observation", count=1, records=[3])
    ]


def test_inline_visit_schedule_is_versioned_and_matches_protocol(store, owner, client):
    people = new_file(client, "subjects.csv", b"id,enrolled,ending\nprivate-01,0,7\nprivate-02,0,2")
    visits = new_file(
        client, "visits.csv", b"id,visit_day,score\nprivate-01,0,1\nprivate-01,6,3\nprivate-02,0,5"
    )
    rule = dict(unit="day", times=["0", "7"], window="1", start="enrolled", end="ending")
    result = study_check(client, [visits, people], schedule=rule)
    assert result.status_code == 200 and b"private-" not in result.content
    data = result.json()
    assert data["passed"] and data["schedule"] == rule and data["protocol"] is None
    assert data["binding"] == dict(
        roster="subjects.csv", visits="visits.csv", clock="visit_day", rosterKey="id", visitKey="id"
    )
    assert study_check(client, [visits, people], schedule=rule).json()["digest"] == data["digest"]
    strict = study_check(client, [visits, people], schedule={**rule, "window": "0"}).json()
    assert not strict["passed"] and strict["digest"] != data["digest"]
    protocol = new_file(
        client,
        "plan.csv",
        b"table,expected,eligible_from,eligible_through,window\nvisits.csv,0|7,enrolled,ending,1",
    )
    assert study_check(client, [visits, people], protocol).json()["tables"] == data["tables"]
    assert study_check(client, [visits, people], protocol, schedule=rule).status_code == 409
    assert LibraryVersion.objects.count() == 3


def test_calendar_schedule_in_chat_respects_exit_dates(store, owner, client):
    people = new_file(client, "records.csv", b"id,end_date\na,2024-03-02\nb,2024-02-28")
    visits = new_file(
        client, "measurements.csv", b"id,sample_date,score\na,2024-02-29,1\nb,2024-02-28,2"
    )
    rule = dict(unit="date", times=["2024-02-29"], window="1", end="end_date")
    report = study_check(client, [people, visits], schedule=rule).json()
    assert report["passed"] and report["tables"][0]["roster"]
    assert report["tables"][1]["schedule"][0]["outside"] == 1


@pytest.mark.parametrize(
    "change",
    [
        dict(unit="week"),
        dict(times=["0|7"]),
        dict(unit="date"),
        dict(times=["0", "0.0"]),
        dict(window="3.5"),
        dict(end="exit_week"),
        dict(end="absent"),
        dict(times=["0", "2024-01-03"]),
        dict(times=["0", "later"]),
        dict(window="-1"),
        dict(unit="minute"),
        dict(extra="unsupported"),
    ],
)
def test_invalid_inline_visit_rules_do_not_fall_back_to_unchecked_tables(
    store, owner, client, change
):
    roster = new_file(client, "roster.csv", b"id,exit_week\n1,2")
    visits = new_file(client, "results.csv", b"id,day\n1,0\n1,7")
    rule = {"unit": "day", "times": ["0", "7"], **change}
    assert study_check(client, [roster, visits], schedule=rule).status_code in (400, 409)


def test_inline_schedule_refuses_two_visit_series(store, owner, client):
    a = new_file(client, "visits.csv", b"id,day\n1,0")
    b = new_file(client, "samples.csv", b"id,day\n1,0")
    assert study_check(client, [a, b], schedule=dict(unit="day", times=["0"])).status_code == 409


def test_schedule_matches_exhaustive_enumeration():
    import random
    from datetime import date, timedelta

    from solvio.study_validation import investigate, table_for

    rng = random.Random(256)
    targets = [-15, -5, 5, 15, 25, 35]
    for trial in range(300):
        calendar = trial % 2

        def encode(t, calendar=calendar):
            return str(date(2024, 2, 29) + timedelta(days=t)) if calendar else str(t / 2)

        width = rng.randrange(4)
        roster = table_for("roster.csv", ["id", "entry", "exit"], {})
        visits = table_for(
            "visits.csv",
            ["id", "visit"],
            dict(
                eligible_from="entry",
                eligible_through="exit",
                expected="|".join(map(encode, targets)),
                window=str(width if calendar else width / 2),
            ),
        )
        expected = [[0] * 5 for _ in targets]
        for i in range(60):
            start = rng.randint(-30, 20)
            end = rng.randint(start, 45)
            roster.add([str(i), encode(start), encode(end)])
            observed = rng.sample(range(-30, 46), rng.randint(0, 20))
            for v in observed:
                visits.add([str(i), encode(v)])
            for target, counts in zip(targets, expected, strict=True):
                if start <= target <= end:
                    candidates = [
                        v for v in observed if start <= v <= end and abs(v - target) <= width
                    ]
                    counts[0] += 1
                    counts[1] += not candidates
                    counts[2] += len(candidates) == 1 and candidates[0] != target
                    counts[3] += len(candidates) > 1
                else:
                    counts[4] += 1
        report = investigate({"visits.csv": visits, "roster.csv": roster}, [])
        fields = ("expected", "missing", "shifted", "ambiguous", "outside")
        assert [[s[k] for k in fields] for s in report["tables"][0]["schedule"]] == expected


def test_schedule_uses_roster_eligibility_and_closed_windows(store, owner, client):
    people = new_file(
        client, "roster.csv", b"id,first,last\n01,0,14\n1,0,6\n2,7,14\n3,17,25\n4,13,14"
    )
    visits = new_file(client, "visits.csv", b"id,week\n01,14\n01,0\n01,6.75\n1,0.25\n2,7\n2,13.75")
    protocol = new_file(
        client,
        "schedule.csv",
        b"table,expected,window,eligible_from,eligible_through\nvisits.csv,14|7|0,.25,first,last",
    )
    result = study_check(client, [people, visits], protocol).json()
    assert result["engine"] == "study-check-2"
    assert not result["passed"]
    report = result["tables"][1]
    assert report["coverage"]["unknown"] == 0
    assert [(s["expected"], s["outside"], s["shifted"]) for s in report["schedule"]] == [
        (2, 3, 1),
        (2, 3, 1),
        (3, 2, 1),
    ]
    assert report["schedule"][2]["records"] == [5]
    assert report["issues"] == [
        dict(message="Missing scheduled visits", count=1, records=[]),
        dict(message="Participants with no visit records", count=1, records=[]),
    ]


def test_unknown_or_conflicting_eligibility_never_silently_censors(store, owner, client):
    people = new_file(
        client, "roster.csv", b"id,first,last\n1,0,7\n2,0,\n3,7,0\n4,0,2020-01-01\n5,0,7\n5,0,7"
    )
    visits = new_file(client, "visits.csv", b"id,day\n1,0\n1,6\n1,7\n1,8\n2,5")
    protocol = new_file(
        client,
        "schedule.csv",
        b"table,expected,window,eligible_from,eligible_through\nvisits.csv,0|7,1,first,last",
    )
    result = study_check(client, [people, visits], protocol).json()
    assert not result["passed"]
    roster, report = result["tables"]
    assert report["coverage"]["unknown"] == 4
    assert roster["issues"][-1]["records"] == [2, 3, 4, 5]
    assert report["schedule"][1]["ambiguous"] == 1
    assert report["schedule"][1]["missing"] == 0
    assert report["schedule"][1]["expected"] == 1
    assert report["issues"] == [
        dict(message="Additional observation in the same visit window", count=1, records=[3]),
        dict(message="Observation outside declared follow-up", count=1, records=[4]),
    ]


def test_calendar_schedule_uses_whole_days_and_clips_window_at_exit(store, owner, client):
    people = new_file(
        client, "participants.csv", b"id,exit\n1,2024-02-29\n2,2024-03-01\n3,2024-02-27"
    )
    visits = new_file(client, "visits.csv", b"id,visit_date\n1,2024-03-01\n2,2024-02-29")
    protocol = new_file(
        client,
        "schedule.csv",
        b"table,expected,window,eligible_through\nvisits.csv,2024-02-29|2024-03-04,1,exit",
    )
    result = study_check(client, [people, visits], protocol).json()
    assert not result["passed"]
    table = result["tables"][1]
    assert table["coverage"]["calendar"]
    assert table["schedule"][0]["records"] == [1]
    assert table["schedule"][1]["expected"] == 0
    assert table["schedule"][0]["outside"] == 1
    assert table["issues"][0]["records"] == [1]


@pytest.mark.parametrize(
    "rule",
    [
        "0|7,3.5,",
        "0|7,-1,",
        "0|7,1e999,",
        "0|7,daily,",
        "2024-03-01,.5,",
        ",,last",
        "0,,unknown",
        "0,,id",
    ],
)
def test_ambiguous_or_invalid_schedule_refused(store, owner, client, rule):
    people = new_file(client, "roster.csv", b"id,last\n1,7")
    visits = new_file(client, "visits.csv", b"id,day\n1,7")
    protocol = new_file(
        client,
        "schedule.csv",
        ("table,expected,window,eligible_through\nvisits.csv," + rule).encode(),
    )
    assert study_check(client, [people, visits], protocol).status_code == 409


def test_study_reports_wholly_absent_visits(store, owner, client):
    participants = new_file(client, "roster.csv", b"id\n1\n2")
    visits = new_file(client, "visits.csv", b"id,day,measurement\n")
    schedule = new_file(client, "calendar.csv", b"table,expected\nvisits.csv,0|7")
    result = study_check(client, [participants, visits], schedule).json()
    assert not result["passed"] and result["shared"] == 0
    assert [v["missing"] for v in result["tables"][1]["schedule"]] == [2, 2]


@pytest.fixture
def monitored(store, owner, client, settings, monkeypatch):
    from asgiref.sync import async_to_sync
    from django.utils import timezone

    from solvio import study_releases as studies
    from solvio.library_contract import Plan
    from solvio.models import Conversation, StudyWatch, Turn

    settings.ANNDATA_PILOT = True
    client.defaults["HTTP_HOST"] = "localhost"
    settings.PRODUCTION = False
    monkeypatch.setattr(studies.anndata_pilot, "listening", lambda _: True)
    names = ["outcomes.csv", "measurements.csv"]
    payloads = [b"id,y\n1,20\n2,30", b"id,x,age\n1,1,23\n2,2,34"]
    thread = Conversation.objects.create(owner=owner, title="Follow-up")
    baseline = Turn.objects.create(
        thread=thread,
        question="Study",
        status="complete",
        mode="chat",
        plan={"savedAnalysis": True},
    )
    url = f"/api/conversations/{thread.pk}/study-watch"

    def submit(index, label=None, data=None, expected=200):
        name = names[index]
        form = {"file": SimpleUploadedFile(name, data or payloads[index])}
        if label is not None:
            form["previous"] = str(LibraryFile.objects.get(name=name).versions.first().pk)
            form["release"] = label
        reply = client.post("/api/files", form)
        assert reply.status_code == expected, reply.content

    submit(0)
    submit(1)
    versions = [LibraryFile.objects.get(name=n).versions.first() for n in names]
    pins = list(map(studies.pin, versions))
    plan = Plan(
        format="csv",
        size=versions[0].size,
        sha256=pins[0].sha256,
        other=studies.library_pilot.describe(pins[1], versions[1], None),
        method="investigation",
        key="id",
        field="y",
        predictors=["x", "age"],
    )
    # Only the baseline fixture is substituted. The browser journey exercises
    # the signed-in chat result, both runner fits and the full report contract.
    monkeypatch.setattr(studies, "design", lambda turn: (plan, pins))
    params = {"baseline": str(baseline.pk), "threshold": 1}
    response = client.post(url, params, content_type="application/json")
    assert response.status_code == 200, response.content
    assert client.post(url, params, content_type="application/json").status_code == 409

    def due():
        StudyWatch.objects.update(due=timezone.now())

    def poll():
        due()
        async_to_sync(studies.poll)()

    return SimpleNamespace(
        upload=submit,
        thread=thread,
        url=url,
        studies=studies,
        due=due,
        poll=poll,
        key=response.json()["watch"]["id"],
        watch=StudyWatch.objects,
    )


def test_scheduled_release_rejects_a_different_visit_heading(store, owner, client):
    from solvio import study_releases, study_validation
    from solvio.preparation_rules import InvalidRule

    participants = new_file(client, "people.csv", b"id,final_day\n1,7")
    visits = new_file(client, "visits.csv", b"id,day,value\n1,0,3\n1,7,4")

    def version(item):
        return LibraryVersion.objects.get(pk=pinned_item(item)["id"])

    original = [version(participants), version(visits)]
    rule = study_validation.Schedule(unit="day", times=["0", "7"], end="final_day")
    locked = study_validation.bind_schedule(original, rule)
    job = SimpleNamespace(
        watch=SimpleNamespace(schedule=locked),
        latest=original,
        guide=None,
        plan=SimpleNamespace(key="id", visit="day", bindings=[]),
    )
    assert study_releases.validate(job)["passed"]
    revised = new_file(
        client,
        "visits.csv",
        b"id,visit_day,value\n1,0,3\n1,7,4",
        previous=pinned_item(visits)["id"],
    )
    job.latest = [original[0], version(revised)]
    with pytest.raises(InvalidRule, match="roster or visit columns changed"):
        study_releases.validate(job)


def test_schedule_without_repeated_clock_cannot_start_monitoring(monitored, client):
    m = monitored
    original = m.watch.get().baseline
    assert client.delete(m.url + "?id=" + m.key).status_code == 200
    response = client.post(
        m.url,
        dict(baseline=str(original.pk), schedule=dict(unit="day", times=["0", "7"])),
        content_type="application/json",
    )
    assert response.status_code == 409 and not m.watch.exists()


def test_complete_labels_and_recovery(monitored, client):
    from asgiref.sync import async_to_sync
    from django.http import Http404

    m = monitored
    m.upload(0, "bad label", expected=400)
    m.upload(0, "release-A")
    m.upload(0, "release-A", expected=409)
    m.upload(1, "release-B")
    m.poll()
    assert m.thread.turns.count() == 1
    assert client.get(m.url).json()["watch"]["pending"] == {
        "release-A": ["measurements.csv"],
        "release-B": ["outcomes.csv"],
    }
    m.upload(1, "release-A", b"id,x,age\n1,2,42\n1,3,45")
    m.due()
    token = async_to_sync(m.studies.claim)()
    job = async_to_sync(m.studies.pick)(token)
    assert [v.number for v in job.latest] == [2, 3]
    assert async_to_sync(m.studies.claim)() is None
    m.poll()  # expired lease
    with pytest.raises(Http404):
        async_to_sync(m.studies.finish)(token, job, None, problem="late reply")
    m.poll()
    assert m.thread.turns.count() == 2
    failed = m.thread.turns.last()
    assert failed.status == "failed" and not failed.attachment
    assert not failed.plan["studyRelease"]["validation"]["passed"]
    assert client.get("/api/notifications").json()["items"][0]["release"] == "release-A"
    assert client.get(m.url).json()["watch"]["pending"] == {"release-B": ["outcomes.csv"]}


def test_release_progress_during_overlapping_uploads(monitored, client):
    from asgiref.sync import async_to_sync

    m = monitored
    m.upload(1, "late")
    m.upload(0, "first")
    m.upload(0, "partial")
    m.upload(1, "first")
    m.upload(0, "late")
    m.due()
    token = async_to_sync(m.studies.claim)()
    job = async_to_sync(m.studies.pick)(token)
    data = client.get(m.url).json()["watch"]
    assert data["queue"] == ["first", "late"]
    assert data["ready"] == job.label == "first"
    assert data["pending"] == {"partial": ["measurements.csv"]}
    assert data["received"] == {
        "partial": [dict(name="outcomes.csv", number=3, size=len(b"id,y\n1,20\n2,30"))]
    }
    assert data["blocked"] == []
    assert m.thread.turns.count() == 1


def test_release_started_before_monitoring_cannot_be_resumed(monitored, client):
    from datetime import timedelta

    m = monitored
    m.upload(0, "earlier")
    LibraryVersion.objects.filter(release="earlier").update(
        created=m.watch.get().created - timedelta(minutes=1)
    )
    m.upload(1, "earlier")
    m.poll()
    data = client.get(m.url).json()["watch"]
    assert data["blocked"] == ["earlier"]
    assert not data["queue"]
    assert m.thread.turns.count() == 1


def test_reuse_locks_exact_inputs_through_restart_and_retry(monitored, client, monkeypatch):
    m = monitored
    m.upload(1, "prior")
    m.upload(0, "wave")
    status = client.get(m.url).json()["watch"]
    choice = next(o for o in status["options"] if o["label"] == "wave")
    assert choice["originals"][0]["number"] == 1
    assert choice["incoming"][0]["number"] == 2
    assert choice["newer"] == {"measurements.csv": 2}
    count = LibraryVersion.objects.count()
    request = {"reuse": {"watch": m.key, **choice}}
    response = client.patch(m.url, request, content_type="application/json")
    assert response.status_code == 200, response.content
    watch = response.json()["watch"]
    assert watch["queue"] == ["wave"]
    assert watch["pinned"] == [dict(label="wave", originals=choice["originals"])]
    assert watch["pending"] == {"prior": ["outcomes.csv"]}
    assert LibraryVersion.objects.count() == count
    assert client.patch(m.url, request, content_type="application/json").status_code == 409
    # A project editor can still complete a regular release for another chat.
    m.upload(1, "wave", b"id,x,age\n1,999,23\n2,2,34")
    calls = []

    async def unavailable(plan, versions, recheck):
        await recheck()
        calls.append([v.number for v in versions])
        if len(calls) % 2:
            return object()  # only the release execution fails
        return m.studies.error("Unavailable", 503 if len(calls) <= 8 else 422)

    monkeypatch.setattr(m.studies.library_pilot, "execute", unavailable)
    for _ in range(4):
        m.poll()
    failed = m.thread.turns.last()
    decision = failed.plan["studyRelease"]["reuse"]
    assert decision["originals"] == choice["originals"]
    assert decision["sources"] == choice["incoming"] + choice["originals"]
    assert failed.plan["studyRelease"]["sources"] == decision["sources"]
    retry = client.patch(m.url, {"retry": str(failed.pk)}, content_type="application/json")
    assert retry.status_code == 200, retry.content
    m.poll()
    assert calls == [[1, 1], [2, 1]] * 5
    last = m.thread.turns.last()
    assert last.pk != failed.pk
    assert last.plan["studyRelease"]["reuse"] == decision
    assert last.plan["studyRelease"]["validation"]["passed"]
    assert not client.get(m.url).json()["watch"]["queue"]


def test_study_reuse_rejects_stale_or_unreviewed_sets(monitored, client):
    m = monitored
    m.upload(0, "revision")
    choice = client.get(m.url).json()["watch"]["options"][0]

    def accept(**changes):
        spec = dict(watch=m.key, **choice) | changes
        return client.patch(m.url, {"reuse": spec}, content_type="application/json")

    assert accept(watch=str(uuid.uuid4())).status_code == 404
    assert accept(label="unused").status_code == 409
    assert accept(originals=[]).status_code == 400
    assert accept(originals=choice["incoming"]).status_code == 409
    assert accept(incoming=[dict(choice["incoming"][0], sha256="0" * 64)]).status_code == 409
    m.upload(1, "other")
    assert accept().status_code == 409  # the review didn't show the newer measurement version
    m.upload(1, "revision")
    assert accept(newer={"measurements.csv": 3}).status_code == 409
    assert not m.watch.get().reuse
    assert [o["label"] for o in client.get(m.url).json()["watch"]["options"]] == ["other"]


def test_reused_input_with_an_older_roster_blocks_refitting(monitored, client, monkeypatch):
    m = monitored
    m.upload(0, "larger", b"id,y\n1,20\n2,30\n3,40")
    choice = client.get(m.url).json()["watch"]["options"][0]
    request = {"reuse": {"watch": m.key, **choice}}
    assert client.patch(m.url, request, content_type="application/json").status_code == 200

    async def unexpected(*args, **kwargs):
        pytest.fail("The baseline measurements omitted a new participant.")

    monkeypatch.setattr(m.studies.library_pilot, "execute", unexpected)
    m.poll()
    last = m.thread.turns.last()
    assert last.status == "failed" and not last.attachment
    audit = last.plan["studyRelease"]
    assert audit["reuse"]["originals"] == choice["originals"]
    assert audit["validation"]["shared"] == 2
    assert audit["alert"] and not audit["retryable"]


def test_active_release_renews_lease_between_fits(monitored):
    from asgiref.sync import async_to_sync
    from django.db import transaction
    from django.http import Http404

    m = monitored
    m.upload(0, "long")
    m.upload(1, "long")
    m.due()
    token = async_to_sync(m.studies.claim)()
    job = async_to_sync(m.studies.pick)(token)
    m.due()
    with transaction.atomic():
        m.studies.checked(token, job)
    assert async_to_sync(m.studies.claim)() is None
    m.due()
    successor = async_to_sync(m.studies.claim)()
    assert successor and successor != token
    with pytest.raises(Http404), transaction.atomic():
        m.studies.checked(token, job)
    assert m.watch.get().lease == successor[1]


def test_release_retry_and_stop(monitored, client, monkeypatch):
    from asgiref.sync import async_to_sync
    from django.http import Http404

    m = monitored
    m.upload(0, "revision")
    m.upload(1, "revision")

    async def busy(plan, versions, recheck):
        await recheck()
        return m.studies.error("Runner occupied", 429)

    monkeypatch.setattr(m.studies.library_pilot, "execute", busy)
    m.poll()
    assert m.watch.get().attempts == 1 and m.thread.turns.count() == 1
    m.due()
    token = async_to_sync(m.studies.claim)()
    job = async_to_sync(m.studies.pick)(token)
    assert client.delete(m.url + "?id=" + str(uuid.uuid4())).status_code == 404
    assert client.delete(m.url + "?id=" + m.key).status_code == 200
    with pytest.raises(Http404):
        async_to_sync(m.studies.finish)(token, job, None, problem="late reply")
    assert not m.watch.exists() and m.thread.turns.count() == 1


def test_release_rechecks_authority(monitored, client, monkeypatch, owner):
    m = monitored
    m.upload(0, "wave")
    m.upload(1, "wave")
    other = User.objects.create_user("other")
    client.force_login(other)
    assert client.get(m.url).status_code == 404
    assert client.delete(m.url + "?id=" + m.key).status_code == 404

    async def revoked(plan, versions, recheck):
        await User.objects.filter(pk=owner.pk).aupdate(is_active=False)
        await recheck()
        pytest.fail("revoked user could access the runner")

    monkeypatch.setattr(m.studies.library_pilot, "execute", revoked)
    m.poll()
    assert not m.watch.exists() and m.thread.turns.count() == 1


def test_primary_estimate_alert_rules():
    from solvio.study_releases import InvalidRule, comparison

    def fit(value, lo, hi, category="same"):
        return SimpleNamespace(
            terms=[SimpleNamespace(value=value, low=lo, high=hi, label="exposure")],
            investigation=SimpleNamespace(coding=[category]),
            used=60,
        )

    original = fit(1.5, 1.2, 2)
    shifted = fit(1.75, 1.3, 2)
    assert comparison("logistic", original, shifted, None)[0]["recorded"] == []
    assert comparison("logistic", original, shifted, 0.25)[0]["recorded"] == ["threshold"]
    review, message = comparison("logistic", original, shifted, None, review_scale=True)
    assert review["recorded"] == ["scale"] and "Check the measurement scale" in message
    assert comparison("cox", original, fit(1.2, 1, 2), None)[0]["recorded"] == ["interval"]
    assert comparison("cox", original, fit(0.8, 0.6, 0.9), None)[0]["recorded"] == ["direction"]
    assert comparison(None, original, fit(0.8, 0.6, 0.9), None)[0]["recorded"] == []
    with pytest.raises(InvalidRule):
        comparison("logistic", original, fit(1.6, 1, 2, "changed"), None)


@pytest.mark.parametrize(
    "recorded,value,expected,note",
    [
        ([], 1.1, [], "Neither set"),
        (["threshold"], 1.1, [], "depends on visit timing"),
        (["threshold"], 1.2, ["threshold"], "same alert rules"),
        ([], -0.05, ["direction", "interval", "threshold"], "Only scheduled times"),
        (["threshold"], -0.5, ["direction", "threshold"], "reasons differ"),
    ],
)
def test_scheduled_alert_reasons_preserve_the_recorded_decision(recorded, value, expected, note):
    from solvio.study_releases import timing_decision

    def term(x):
        return {"term": dict(label="week", value=x, low=x - 0.1, high=x + 0.1)}

    original = recorded.copy()
    scheduled, detail = timing_decision(recorded, {"rows": [term(1.0), term(value)]}, 0.2)
    assert scheduled == expected and note in detail
    if "direction" in scheduled:
        assert "reversed direction" in detail
    assert timing_decision(recorded, {}, 0.2)[0] is None
    assert original == recorded


def test_release_retry_requires_current_failure_and_pins(monitored, client, monkeypatch):
    m = monitored
    m.upload(0, "null")
    m.upload(1, "null")
    calls = []

    async def busy(plan, versions, recheck):
        await recheck()
        calls.append([v.pk for v in versions])
        return m.studies.error("Reader not available", 503)

    monkeypatch.setattr(m.studies.library_pilot, "execute", busy)
    for _ in range(4):
        m.poll()
    assert len(calls) == 4 and m.thread.turns.count() == 2
    first = m.thread.turns.last()
    assert client.get(m.url).json()["watch"]["retries"] == [dict(label="null", id=str(first.pk))]
    assert client.get("/api/notifications").json()["items"][0]["release"] == "null"
    m.upload(0, "other")

    def retry(turn):
        return client.patch(m.url, {"retry": str(turn.pk)}, content_type="application/json")

    assert retry(first).status_code == 200
    assert retry(first).status_code == 409

    async def fail(plan, versions, recheck):
        await recheck()
        calls.append([v.pk for v in versions])
        return (
            m.studies.error("Reader not available", 503)
            if len(calls) % 2
            else m.studies.error("Unsupported contrast", 422)
        )

    monkeypatch.setattr(m.studies.library_pilot, "execute", fail)
    m.poll()
    m.poll()
    second = m.thread.turns.last()
    assert (
        second.pk != first.pk
        and first.plan["studyRelease"]["sources"] == second.plan["studyRelease"]["sources"]
    )
    assert (
        second.notice == "Unsupported contrast" and not client.get(m.url).json()["watch"]["retries"]
    )
    assert retry(second).status_code == 409 and retry(first).status_code == 409
    assert m.thread.turns.count() == 3
