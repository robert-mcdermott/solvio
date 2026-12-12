import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from joserfc import jwt
from joserfc.jwk import RSAKey
from requests import Response, Timeout
from requests.sessions import Session

from solvio.entra_config import CALLBACK_PATH, load_entra
from solvio.models import Conversation, EntraIdentity, Lab, Membership, Project, Turn
from solvio.runtime import snapshot

pytestmark = pytest.mark.django_db
START = "/api/auth/entra/start"
TENANT = "f0d8b127-00aa-4213-b4f8-63b7adc1ff89"
CLIENT = "c5374567-071f-45fa-ba34-89377610ca96"
OBJECT = "05ddcd45-bb13-45c2-b1fe-c0fb80b3a268"
ENV = {
    "SOLVIO_ENTRA_ENABLED": "1",
    "SOLVIO_ENTRA_TENANT_ID": TENANT,
    "SOLVIO_ENTRA_CLIENT_ID": CLIENT,
    "SOLVIO_ENTRA_CLIENT_SECRET": "dummy-secret",
    "SOLVIO_ENTRA_REDIRECT_URI": "https://testserver" + CALLBACK_PATH,
}


def workspace(client):
    return client.get("/api/workspace").json()


@pytest.fixture
def enabled(settings):
    settings.ENTRA = load_entra(ENV, True)
    settings.SESSION_COOKIE_SAMESITE = "Lax"
    return settings.ENTRA


@pytest.fixture(scope="module")
def key():
    return RSAKey.generate_key(parameters={"kid": "test-signing-key", "use": "sig"})


@pytest.fixture
def provider(enabled, key, monkeypatch):
    # Exercise the real authorization code client and JWT verifier. Only the HTTP
    # transport is simulated, including a real RSA public key in JWKS format.
    calls = []
    claims = {}

    def send(self, request, **kwargs):
        calls.append(request.url)
        response = Response()
        response.status_code = 200
        response.request = request
        if request.url == enabled.authority + "/oauth2/v2.0/token":
            assert request.method == "POST"
            body = parse_qs(request.body)
            assert body["client_secret"] == [enabled.client_secret]
            assert body["client_id"] == [CLIENT]
            assert body["redirect_uri"] == [enabled.redirect_uri]
            assert body["grant_type"] == ["authorization_code"]
            assert body["code"] == ["mock-authorization-code"]
            verifier = body["code_verifier"][0]
            assert base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode()).digest()
            ).decode().rstrip("=") == claims.pop("challenge")
            signing = (
                RSAKey.generate_key(parameters={"kid": "test-signing-key"})
                if claims.pop("forged", False)
                else key
            )
            token = jwt.encode({"alg": "RS256", "kid": "test-signing-key"}, claims, signing)
            data = {
                "access_token": "unused-access",
                "token_type": "Bearer",
                "id_token": token,
                "refresh_token": "unused-refresh",
            }
        elif request.url == enabled.authority + "/discovery/v2.0/keys":
            data = {"keys": [key.as_dict(private=False)]}
        else:
            pytest.fail("Unexpected outbound request")
        response._content = json.dumps(data).encode()
        return response

    monkeypatch.setattr(Session, "send", send)

    def begin(browser, **changes):
        result = browser.post(START, secure=True)
        assert result.status_code == 200
        assert "dummy-secret" not in result.content.decode()
        url = urlsplit(result.json()["url"])
        assert url.hostname == "login.microsoftonline.com"
        assert url.path == f"/{TENANT}/oauth2/v2.0/authorize"
        params = parse_qs(url.query)
        assert params["code_challenge_method"] == ["S256"]
        assert params["response_type"] == ["code"]
        assert params["scope"] == ["openid profile"]
        assert params["redirect_uri"] == [enabled.redirect_uri]
        assert "code_verifier" not in params
        now = int(time.time())
        claims.clear()
        claims.update(
            {
                "iss": enabled.issuer,
                "aud": CLIENT,
                "tid": TENANT,
                "oid": OBJECT,
                "sub": "subject",
                "nonce": params["nonce"][0],
                "ver": "2.0",
                "exp": now + 300,
                "iat": now,
                "nbf": now - 5,
                "challenge": params["code_challenge"][0],
                **changes,
            }
        )
        return {"state": params["state"][0], "code": "mock-authorization-code"}

    begin.calls = calls
    return begin


def test_local_only_defaults(client, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Local auth made a network request")

    monkeypatch.setattr(Session, "send", offline)
    assert load_entra({}, True) is None
    assert not workspace(client)["entra"]
    assert client.post(START).status_code == 404
    assert client.get(CALLBACK_PATH).status_code == 404
    with pytest.raises(CommandError):
        call_command("provision_entra", "reader", OBJECT)
    assert (
        client.post(
            "/api/account/register",
            {"username": "reader", "password": "temporary-local-example-2403"},
            content_type="application/json",
        ).status_code
        == 200
    )
    assert workspace(client)["name"] == "reader"


@pytest.mark.parametrize(
    "change",
    [
        {"SOLVIO_ENTRA_TENANT_ID": "common"},
        {"SOLVIO_ENTRA_CLIENT_SECRET": " "},
        {"SOLVIO_ENTRA_CLIENT_ID": "not-an-id"},
        {"SOLVIO_ENTRA_REDIRECT_URI": "http://localhost" + CALLBACK_PATH},
        {"SOLVIO_ENTRA_REDIRECT_URI": "https://example.org/other"},
        {"SOLVIO_ENTRA_ENABLED": "maybe"},
    ],
)
def test_configuration_errors(change):
    with pytest.raises(ImproperlyConfigured):
        load_entra(ENV | change, True)
    assert "dummy-secret" not in repr(load_entra(ENV, True))


def test_callback_session_and_revocation(client, provider):
    call_command("provision_entra", "researcher", OBJECT)
    user = User.objects.get()
    assert not user.has_usable_password()
    assert not user.is_staff
    flow = provider(client)
    previous = client.session.session_key
    response = client.get(CALLBACK_PATH, flow, secure=True)
    assert response.url == "/"
    assert "no-store" in response["Cache-Control"]
    assert workspace(client)["name"] == "researcher"
    assert workspace(client)["entraSession"]
    assert previous != client.session.session_key
    serialized = json.dumps(dict(client.session))
    for private in (
        "entra_flow",
        "unused-access",
        "unused-refresh",
        "mock-authorization-code",
        "dummy-secret",
    ):
        assert private not in serialized
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    assert len(provider.calls) == 2
    assert client.post(START).status_code == 409
    EntraIdentity.objects.all().delete()
    call_command("provision_entra", "researcher", OBJECT, link_existing=True)
    assert not workspace(client)["name"]


@pytest.mark.parametrize(
    "changes",
    [
        {"forged": True},
        {"nonce": "wrong"},
        {"nonce": None, "nonce_supported": False},
        {"iat": int(time.time()) + 86400},
        {"exp": int(time.time()) - 300},
        {"tid": str(uuid4())},
        {"aud": "wrong"},
        {"iss": "https://example.org/"},
        {"exp": 0},
        {"nbf": int(time.time()) + 86400},
        {"oid": str(uuid4())},
        {"ver": "1.0"},
        {"oid": None},
        {"sub": ""},
    ],
)
def test_invalid_claims(client, provider, changes):
    call_command("provision_entra", "reader", OBJECT)
    flow = provider(client, **changes)
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    assert not workspace(client)["name"]


def test_no_email_link_or_auto_enrollment(client, provider):
    User.objects.create_user("reader", email="reader@example.org")
    flow = provider(client, email="reader@example.org", preferred_username="reader")
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    assert not workspace(client)["name"]
    assert User.objects.count() == 1 and not EntraIdentity.objects.exists()


def test_state_expiry_csrf_and_provider_cancel(client, provider):
    assert Client(enforce_csrf_checks=True).post(START).status_code == 403
    assert client.get(START).status_code == 405
    flow = provider(client)
    assert Client().get(CALLBACK_PATH, flow).url == "/?signin=failed"
    assert client.get(CALLBACK_PATH, flow | {"state": "wrong"}).url == "/?signin=failed"
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    flow = provider(client)
    session = client.session
    session["entra_flow"]["created"] = 0
    session.save()
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    flow = provider(client)
    assert (
        client.get(
            CALLBACK_PATH, flow | {"error": "access_denied", "error_description": "private"}
        ).url
        == "/?signin=failed"
    )
    assert not provider.calls


def test_local_password_survives_link_and_outage(client, provider, monkeypatch):
    user = User.objects.create_user("reader", password="local-password")
    with pytest.raises(CommandError):
        call_command("provision_entra", "reader", OBJECT)
    call_command("provision_entra", "reader", OBJECT, link_existing=True)
    assert EntraIdentity.objects.get().user_id == user.pk
    with pytest.raises(CommandError):
        call_command("provision_entra", "duplicate", OBJECT)
    assert not User.objects.filter(username="duplicate").exists()
    flow = provider(client)

    def unavailable(*args, **kwargs):
        raise Timeout("sensitive failure details")

    monkeypatch.setattr(Session, "send", unavailable)
    assert client.get(CALLBACK_PATH, flow).url == "/?signin=failed"
    assert (
        client.post(
            "/api/account/login",
            {"username": "reader", "password": "local-password"},
            content_type="application/json",
        ).status_code
        == 200
    )
    assert not workspace(client)["entraSession"]
    EntraIdentity.objects.all().delete()
    assert workspace(client)["name"] == "reader"


def test_link_requires_admin(client, enabled):
    actor = User.objects.create_user("admin", is_staff=True)
    user = User.objects.create_user("reader")
    client.force_login(actor)
    path = "/admin/solvio/entraidentity/add/"
    assert client.get(path).status_code == 403
    actor.is_superuser = True
    actor.save()
    assert client.post(path, {"user": user.pk, "object_id": OBJECT}).status_code == 302
    link = EntraIdentity.objects.get()
    assert str(link.tenant_id) == enabled.tenant_id and link.user == user


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("revoke", ["disabled", "unlinked", "deactivated"])
def test_revocation_stops_stream_and_writes(client, provider, settings, revoke):
    call_command("provision_entra", "reader", OBJECT)
    user = User.objects.get(username="reader")
    lab = Lab.objects.create(name="Test", owner=User.objects.create_user("owner"))
    Membership.objects.create(user=user, lab=lab, role="reader")
    thread = Conversation.objects.create(title="Private", owner=user)
    run = Turn.objects.create(
        thread=thread, question="Example", mode="chat", model="mock", provider="mock"
    )
    assert client.get(CALLBACK_PATH, provider(client)).url == "/"
    assert (
        client.get("/api/workspace", HTTP_X_SOLVIO_LAB=str(lab.id)).json()["lab"]["role"]
        == "reader"
    )
    key = client.session.session_key
    read = async_to_sync(snapshot)
    assert read(key, run.id, True)
    if revoke == "disabled":
        settings.ENTRA = None
    elif revoke == "unlinked":
        EntraIdentity.objects.all().delete()
    else:
        user.is_active = False
        user.save()
    assert read(key, run.id, True) is None
    assert (
        client.post("/api/projects", {"title": "Test"}, content_type="application/json").status_code
        == 403
    )
    assert not Project.objects.exists()
    assert not workspace(client)["name"]


def test_guest_preserved_until_successful_login(client, provider):
    call_command("provision_entra", "reader", OBJECT)
    guest = User.objects.create_user("guest-example")
    client.force_login(guest)
    project = Project.objects.create(title="Guest research", owner=guest)
    assert client.get(CALLBACK_PATH, provider(client, oid=str(uuid4()))).url == "/?signin=failed"
    assert workspace(client)["guest"] and Project.objects.filter(pk=project.pk).exists()
    assert client.get(CALLBACK_PATH, provider(client)).url == "/"
    assert workspace(client)["name"] == "reader"
    assert not User.objects.filter(pk=guest.pk).exists()
    assert not Project.objects.filter(pk=project.pk).exists()


def test_closed_registration_allows_linked_account(provider, settings):
    settings.SIGNUPS = settings.GUESTS = False
    call_command("provision_entra", "reader", OBJECT)
    client = Client(enforce_csrf_checks=True)
    assert workspace(client)["entra"]
    client.defaults["HTTP_X_CSRFTOKEN"] = client.cookies["solvio_csrf"].value
    client.defaults["HTTP_ORIGIN"] = "https://testserver"
    flow = provider(client)
    assert client.cookies["solvio_session"]["samesite"] == "Lax"
    assert client.get(CALLBACK_PATH, flow, secure=True).url == "/"
    assert workspace(client)["name"] == "reader"
