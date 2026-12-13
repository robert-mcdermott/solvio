from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from solvio.models import Branding

pytestmark = pytest.mark.django_db
EDITOR = "/admin/solvio/branding/1/change/"


def profile(client):
    return client.get("/api/workspace").json()


def test_same_origin_referrer_policy_is_limited_to_admin_pages(client):
    assert client.get("/admin/login/")["Referrer-Policy"] == "same-origin"
    assert client.get("/api/workspace")["Referrer-Policy"] == "no-referrer"


def test_public_brand_and_admin_permissions(client):
    Branding.objects.get_or_create(pk=1)
    assert not profile(client)["staff"]
    user = User.objects.create_user("staff", is_staff=True)
    client.force_login(user)
    assert profile(client)["staff"] and not profile(client)["canBrand"]
    assert client.get(EDITOR).status_code == 403
    assert client.post(EDITOR, {"organization": "Unexpected", "palette": "blue"}).status_code == 403
    user.is_superuser = True
    user.save()
    assert profile(client)["canBrand"]
    assert b"Workspace preview" in client.get(EDITOR).content
    image = BytesIO()
    Image.new("RGB", (1200, 200), "navy").save(image, "JPEG")
    form = {
        "organization": "Example Center",
        "palette": "blue",
        "light_accent": "#104591",
        "dark_accent": "#83c8ff",
    }
    assert (
        client.post(
            EDITOR, form | {"upload_light": SimpleUploadedFile("test.jpg", image.getvalue())}
        ).status_code
        == 302
    )
    client.logout()
    public = profile(client)["branding"]
    assert (
        public["palette"] == "blue" and public["lightLogo"] and public["name"] == "Example Center"
    )
    png = client.get("/api/branding/light.png")
    assert png["Content-Type"] == "image/png" and Image.open(BytesIO(png.content)).width == 640
    assert client.get("/api/branding/dark.png").status_code == 404
    assert client.get("/api/branding/other.png").status_code == 404
    client.force_login(user)
    assert client.post(EDITOR, form | {"remove_light": "on"}).status_code == 302
    assert client.get("/api/branding/light.png").status_code == 404


def test_editor_rejects_invalid_colors_and_non_images(client):
    Branding.objects.get_or_create(pk=1)
    client.force_login(User.objects.create_superuser("operator"))
    response = client.post(
        EDITOR,
        {
            "palette": "teal",
            "light_accent": "#eeeeee",
            "dark_accent": "#012345",
            "upload_dark": SimpleUploadedFile("fake.png", b"<svg/>"),
        },
    )
    assert response.status_code == 200
    assert set(response.context["adminform"].form.errors) == {
        "light_accent",
        "dark_accent",
        "upload_dark",
    }
    assert not profile(client)["branding"]["darkLogo"]
