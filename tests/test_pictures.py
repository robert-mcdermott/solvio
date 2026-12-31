"""Questions about saved pictures: what a model gets, and who may ask."""

import io
import json
from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from solvio import agent, pictures, shared_chats, worker
from solvio.catalog import routes
from solvio.models import (
    LabEvent,
    LibraryFile,
    LibraryVersion,
    Membership,
    Project,
    ProjectRestriction,
    Turn,
)
from solvio.providers import Rejected
from tests.test_file_spaces import store  # noqa: F401
from tests.test_lab_compute import shared  # noqa: F401

pytestmark = pytest.mark.django_db
ANSWER = "The picture shows a red square."


def saved(image, kind="PNG", **options):
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def square(size=(60, 40), color=(200, 20, 20)):
    return Image.new("RGB", size, color)


def asked():
    return Turn.objects.filter(plan__has_key="pictures")


def opened(data):
    return Image.open(io.BytesIO(data))


@pytest.fixture
def desk(shared, store, client, monkeypatch, settings):  # noqa: F811
    settings.LIBRARY_QUOTA = 64 * 1024**2
    d = SimpleNamespace(client=client, sent=[], sees=True, fail=None, lab=shared.lab)
    client.force_login(shared.editor)
    d.user, d.headers = shared.editor, {"HTTP_X_SOLVIO_LAB": str(shared.lab.pk)}
    d.lab.policy = {"default": dict(fingerprint=routes()["default"].fingerprint, levels=[])}
    d.lab.save(update_fields=["policy"])

    async def generate(system, messages, **options):
        d.sent.append((system, messages))
        if d.fail:
            raise d.fail
        yield ANSWER

    async def sees(route):
        return d.sees

    monkeypatch.setattr(agent, "generate", generate)
    monkeypatch.setattr(pictures, "sees", sees)
    pictures.known.clear()

    def add(name="tissue.png", data=None, headers=None, description="", **form):
        made = client.post(
            "/api/files",
            {"file": SimpleUploadedFile(name, data or saved(square())), **form},
            **(headers or {}),
        )
        assert made.status_code == 200, made.content
        version = LibraryVersion.objects.select_related("file").order_by("-created").first()
        LibraryFile.objects.filter(pk=version.file_id).update(description=description)
        return version

    def ask(*versions, question="What does this show?", headers=None, sender=None, **more):
        data = dict(
            question=question,
            route="default",
            modelVersion=routes()["default"].fingerprint,
            pictures=[str(getattr(v, "pk", v)) for v in versions],
        )
        return (sender or client).post(
            "/api/pictures/questions",
            {**data, **more},
            content_type="application/json",
            **(headers or {}),
        )

    def step():
        turn = async_to_sync(worker.claim)()
        if turn:
            async_to_sync(worker.execute)(turn)
            turn.refresh_from_db()
        return turn

    d.add, d.ask, d.step = add, ask, step
    return d


def test_a_model_sees_the_picture_and_answers(desk):
    d = desk
    version = d.add(description="Liver, 20x")
    made = d.ask(version)
    assert made.status_code == 202 and made["Cache-Control"] == "no-store"
    (item,) = made.json()["plan"]["pictures"]
    assert (item["name"], item["number"], item["sha256"]) == ("tissue.png", 1, version.sha256)
    assert (item["width"], item["height"], item["sent"]) == (60, 40, [60, 40])
    turn = d.step()
    assert (turn.status, turn.answer, turn.mode) == ("complete", ANSWER, "chat")
    ((system, messages),) = d.sent
    assert system.endswith(pictures.GUIDE)
    (copy,) = messages[-1]["images"]
    assert opened(copy).getpixel((5, 5)) == (200, 20, 20)
    payload = json.loads(messages[-1]["content"])
    assert payload["pictures"] == [
        dict(name="tissue.png", description="Liver, 20x", pixels="60 × 40")
    ]
    assert payload["records"] == [] and turn.sources == [] and turn.searches == []
    # The chat keeps which version it was, and no copy of the picture.
    assert set(item) == {"version", "name", "number", "sha256"} | {
        "width",
        "height",
        "frames",
        "sent",
    }


def test_a_later_question_knows_the_answer_and_that_the_picture_is_not_there(desk):
    d = desk
    first, second = d.add(), d.add("other.png", saved(square(color=(0, 0, 250))))
    thread = d.ask(first).json()["thread"]
    d.step()
    assert d.ask(first, second, thread=thread, question="Compare them.").status_code == 202
    d.step()
    _, (before, answer, now) = d.sent[-1]
    assert "images" not in before and "not shown again now: tissue.png" in before["content"]
    assert answer["content"] == ANSWER
    assert [opened(i).getpixel((1, 1))[0] for i in now["images"]] == [200, 0]
    assert [p["name"] for p in json.loads(now["content"])["pictures"]] == [
        "tissue.png",
        "other.png",
    ]


def test_a_model_that_cannot_see_is_not_asked(desk):
    d = desk
    version = d.add()
    assert d.client.get("/api/pictures/models").json()["models"] == ["default"]
    d.sees = False
    pictures.known.clear()
    assert d.client.get("/api/pictures/models").json()["models"] == []
    refused = d.ask(version)
    assert refused.status_code == 409 and "can’t see pictures" in refused.json()["error"]
    assert not asked() and d.step() is None
    # A route can say for itself, and then nobody has to ask.
    route = routes()["default"]
    for said in (True, False):
        chosen = SimpleNamespace(images=said, fingerprint=route.fingerprint)
        assert async_to_sync(pictures.can_see)(chosen) is said


def test_a_provider_that_refuses_the_picture_is_explained(desk):
    d = desk
    d.ask(d.add())
    d.fail = Rejected("The provider rejected this request.")
    turn = d.step()
    assert turn.status == "failed" and "Choose another model that can see pictures" in turn.notice


def test_a_picture_removed_before_the_answer_is_not_sent(desk):
    d = desk
    version = d.add()
    d.ask(version)
    file = LibraryFile.objects.get(pk=version.file_id)
    gone = d.client.delete(
        f"/api/files/{file.pk}", {"previous": str(version.pk)}, content_type="application/json"
    )
    assert gone.status_code == 200
    turn = d.step()
    assert turn.status == "failed" and "tissue.png is no longer available" in turn.notice
    assert not d.sent
    assert d.ask(version).status_code == 404
    assert d.client.get(f"/api/files/versions/{version.pk}/picture").status_code == 404


def test_a_removed_picture_leaves_the_others_in_the_chat(desk):
    d = desk
    kept, gone = d.add(), d.add("other.png")
    turn = d.ask(kept, gone).json()["id"]
    d.step()
    LibraryFile.objects.filter(pk=gone.file_id).update(deleted=timezone.now())
    shown = [d.client.get(f"/api/pictures/questions/{turn}/{i}").status_code for i in range(3)]
    assert shown == [200, 404, 404]


def test_only_pictures_of_the_workspace_and_its_project_can_be_asked_about(desk):
    d = desk
    mine, shared_one = d.add(), d.add(headers=d.headers, project="lab")
    study = Project.objects.create(owner=d.lab.owner, lab=d.lab, title="Study")
    inside = d.add("gel.png", headers=d.headers, project=str(study.pk))
    assert d.ask(shared_one).status_code == 404
    assert d.ask(mine, headers=d.headers).status_code == 404
    # A file of a project belongs to chats in that project.
    assert d.ask(inside, headers=d.headers).status_code == 404
    done = d.ask(inside, shared_one, headers=d.headers, project=str(study.pk))
    assert done.status_code == 202, done.content
    # Sharing a chat never includes an answer about a picture.
    answered = Turn(
        question="Q", answer="A", status="complete", mode="chat", project_origin=study.pk
    )
    assert shared_chats.entry(answered, study, set())["answer"] == "A"
    answered.plan = done.json()["plan"]
    assert shared_chats.entry(answered, study, set()) is None
    # Access that ends before the question runs also ends the question.
    ProjectRestriction.objects.create(project_id=study.pk, lab=d.lab)
    turn = d.step()
    assert turn.status in ("failed", "stopped") and not d.sent
    outsider = User.objects.create_user("outsider")
    from django.test import Client

    other = Client()
    other.force_login(outsider)
    assert d.ask(mine, sender=other).status_code == 404
    assert other.get(f"/api/files/versions/{mine.pk}/picture").status_code == 404
    reader = User.objects.create_user("a-reader")
    Membership.objects.create(user=reader, lab=d.lab, role="reader")
    other.force_login(reader)
    assert d.ask(shared_one, sender=other, headers=d.headers).status_code == 202
    # The lab sees that a file was used, and nothing of the question.
    event = LabEvent.objects.filter(action="library.ask").latest("pk")
    assert "What does" not in json.dumps(event.detail)


def test_a_lab_can_leave_a_model_out(desk):
    d = desk
    version = d.add(headers=d.headers, project="lab")
    d.lab.policy = {}
    d.lab.save(update_fields=["policy"])
    assert d.client.get("/api/pictures/models", **d.headers).json()["models"] == []
    assert d.ask(version, headers=d.headers).status_code == 403


def test_unusable_requests_are_refused_before_a_question_starts(desk):
    d = desk
    good, table = d.add(), d.add("trial.csv", b"a,b\n1,2\n")
    broken = d.add("broken.png", b"\x89PNG\r\n\x1a\nnothing here")
    assert "Choose a PNG" in d.ask(table).json()["error"]
    refused = d.ask(broken)
    assert refused.status_code == 409 and "can’t open broken.png" in refused.json()["error"]
    assert d.ask().status_code == 400
    assert d.ask(*[good] * 5).status_code == 400
    assert d.ask(good, question=" ").status_code == 400
    assert d.ask(good, modelVersion="0" * 64).status_code == 409
    assert not asked()


def test_the_shown_picture_is_the_copy_that_the_model_gets(desk):
    d = desk
    stack = saved(
        Image.new("L", (30, 20), 10),
        "TIFF",
        save_all=True,
        append_images=[Image.new("L", (30, 20), 99)],
    )
    version = d.add("stack.tif", stack, headers=d.headers, project="lab")
    path = f"/api/files/versions/{version.pk}/picture"
    shown = d.client.get(path + f"?lab={d.lab.pk}")
    assert shown.status_code == 200 and shown["Content-Type"] == "image/png"
    assert shown["X-Content-Type-Options"] == "nosniff"
    assert d.client.get(path).status_code == 404
    d.ask(version, headers=d.headers)
    turn = d.step()
    ((_, messages),) = d.sent
    assert messages[-1]["images"] == [shown.content]
    assert turn.plan["pictures"][0]["frames"] == 2
    # The chat shows a small copy to the person who asked, in the same workspace.
    small = f"/api/pictures/questions/{turn.pk}/0"
    assert d.client.get(small + f"?lab={d.lab.pk}").content == shown.content
    assert d.client.get(small).status_code == 404
    assert d.client.get(f"/api/pictures/questions/{turn.pk}/1?lab={d.lab.pk}").status_code == 404
    d.client.force_login(d.lab.owner)
    assert d.client.get(path + f"?lab={d.lab.pk}").status_code == 200
    assert d.client.get(small + f"?lab={d.lab.pk}").status_code == 404
    assert json.loads(messages[-1]["content"])["pictures"][0]["firstOf"] == 2


def test_a_large_photo_is_reduced_and_loses_its_hidden_details():
    about = Image.Exif()
    about[271], about[274] = "Phone of a patient", 6
    photo = Image.effect_noise((3000, 2200), 40).convert("RGB")
    data, info = pictures.prepare("photo.jpg", saved(photo, "JPEG", exif=about))
    copy = opened(data)
    # The note on how to hold it has been applied.
    assert (info["width"], info["height"]) == (2200, 3000)
    assert max(copy.size) == pictures.SIDE and list(copy.size) == info["sent"]
    assert copy.format == "JPEG" and not copy.getexif() and b"patient" not in data
    assert len(data) <= pictures.MAX_SENT
    assert pictures.described(
        SimpleNamespace(plan={"pictures": [dict(info, name="photo.jpg")]}), [""]
    ) == [dict(name="photo.jpg", pixels="2200 × 3000", sentSmaller=True)]


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "TIFF", "GIF", "WEBP"])
def test_notes_hidden_in_a_file_are_not_sent(kind):
    secret = "Name of a patient"
    about = Image.Exif()
    about[270] = secret
    notes = PngInfo()
    notes.add_text("Comment", secret)
    extra = dict(
        PNG=dict(pnginfo=notes, exif=about, icc_profile=secret.encode()),
        JPEG=dict(comment=secret.encode(), exif=about, icc_profile=secret.encode()),
        TIFF=dict(tiffinfo={270: secret}, icc_profile=secret.encode()),
        GIF=dict(comment=secret.encode()),
        WEBP=dict(exif=about, icc_profile=secret.encode(), xmp=secret.encode()),
    )[kind]
    data = saved(square(), kind, **extra)
    assert secret.encode() in data or kind == "PNG"
    copy, _ = pictures.prepare("a", data)
    assert secret.encode() not in copy
    assert not {"comment", "Comment", "exif", "icc_profile"} & set(opened(copy).info)


def test_dim_microscope_images_become_visible():
    dim = Image.new("I;16", (400, 300), 200)
    dim.paste(900, (100, 100, 200, 200))
    dim.putpixel((5, 5), 65535)
    data, info = pictures.prepare("dapi.tif", saved(dim, "TIFF"))
    copy = opened(data)
    assert info["stretched"] is True
    # One hot pixel doesn't hide the signal.
    assert copy.getpixel((150, 150)) == 255 and copy.getpixel((300, 50)) == 0
    # Neither does an area without values.
    cut = Image.new("F", (40, 30), float("nan"))
    cut.paste(2.0, (0, 0, 20, 30))
    cut.paste(9.0, (0, 0, 10, 30))
    copy = opened(pictures.prepare("cut.tif", saved(cut, "TIFF"))[0])
    assert copy.getpixel((5, 5)) == 255 and copy.getpixel((15, 5)) == 0


@pytest.mark.parametrize(
    ("image", "kind", "corner"),
    [
        (Image.new("RGBA", (20, 20), (0, 0, 0, 0)), "PNG", (255, 255, 255)),
        (Image.new("CMYK", (20, 20), (0, 255, 255, 0)), "TIFF", (255, 0, 0)),
        (Image.new("1", (20, 20), 1), "PNG", 255),
        (Image.new("F", (20, 20), 0.5), "TIFF", 0),
        (square((20, 20)), "WEBP", None),
        (square((20, 20)).convert("P"), "GIF", None),
        (square((20, 20)), "BMP", (200, 20, 20)),
    ],
)
def test_common_kinds_of_picture_can_be_read(image, kind, corner):
    data, info = pictures.prepare("a", saved(image, kind))
    copy = opened(data)
    assert copy.format == "PNG" and copy.mode in ("L", "RGB") and copy.size == (20, 20)
    if corner is not None:
        assert copy.getpixel((3, 3)) == corner
    else:
        assert copy.getpixel((3, 3))[0] > 150 > copy.getpixel((3, 3))[1]


def test_a_huge_or_damaged_picture_is_refused():
    with pytest.raises(pictures.Unusable, match="up to 64 million"):
        pictures.prepare("map.png", saved(Image.new("1", (12000, 9000))))
    whole = saved(square((900, 900)), "JPEG")
    for data in (b"", b"<svg></svg>", whole[: len(whole) // 2]):
        with pytest.raises(pictures.Unusable, match="can’t open"):
            pictures.prepare("a.jpg", data)


def test_the_restricted_profile_does_not_offer_picture_questions(desk, monkeypatch):
    d = desk
    version = d.add()
    monkeypatch.setattr(pictures, "supported", lambda: False)
    assert d.client.get("/api/pictures/models").json() == dict(models=[], supported=False)
    assert d.ask(version).status_code == 403
