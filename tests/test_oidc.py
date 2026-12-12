"""Two independent OIDC issuers. Only the outbound HTTP transport is simulated."""

import base64
import hashlib
import json
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from asgiref.sync import async_to_sync
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from joserfc import jwt
from joserfc.jwk import ECKey, RSAKey
from requests import Response, Timeout
from requests.sessions import Session

from solvio.models import Conversation, OIDCIdentity, Turn
from solvio.oidc_config import load_providers
from solvio.runtime import snapshot

pytestmark = pytest.mark.django_db
ALPHA = "https://login.example.org/realms/alpha"
BETA = "https://beta.example.org"
START = "/api/auth/alpha/start"
CALLBACK = "/api/auth/alpha/callback"
SUBJECT = "S-0001"
CONFIG = f"""
[providers.alpha]
label = "University"
issuer = "{ALPHA}"
client_id = "solvio-alpha"
client_secret_env = "ALPHA_SECRET"
redirect_uri = "https://testserver{CALLBACK}"
endpoint_origins = ["https://keys.example.org"]

[providers.beta]
label = "Research network"
issuer = "{BETA}"
client_id = "solvio-beta"
client_secret_env = "BETA_SECRET"
redirect_uri = "https://testserver/api/auth/beta/callback"
"""


def configure(tmp_path, data=CONFIG):
    path = tmp_path / "providers.toml"
    path.write_text(data)
    return load_providers(
        {
            "SOLVIO_OIDC_PROVIDERS_FILE": str(path),
            "ALPHA_SECRET": "alpha-private",
            "BETA_SECRET": "beta-private",
        },
        True,
    )


@pytest.fixture
def configured(tmp_path, settings):
    settings.OIDC_PROVIDERS = configure(tmp_path)
    settings.SESSION_COOKIE_SAMESITE = "Lax"
    settings.GUESTS = settings.SIGNUPS = False
    return settings.OIDC_PROVIDERS


@pytest.fixture(scope="module")
def keys():
    return {
        "alpha": RSAKey.generate_key(parameters={"kid": "alpha", "use": "sig"}),
        "beta": ECKey.generate_key("P-256", parameters={"kid": "beta", "use": "sig"}),
    }


@pytest.fixture
def issuers(configured, monkeypatch, keys):
    calls = []
    metadata = {}
    claims = {}
    nonce = {}
    challenge = {}

    def send(self, request, **kwargs):
        url = request.url
        calls.append(url)
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == 10
        response = Response()
        response.request = request
        response.status_code = 200
        for name, cfg in configured.items():
            kid = keys[name]
            alg = "RS256" if name == "alpha" else "ES256"
            jwks = "https://keys.example.org/alpha" if name == "alpha" else BETA + "/keys"
            if url == cfg.issuer + "/.well-known/openid-configuration":
                data = {
                    "issuer": cfg.issuer,
                    "authorization_endpoint": cfg.issuer + "/authorize",
                    "token_endpoint": cfg.issuer + "/token",
                    "jwks_uri": jwks,
                    "id_token_signing_alg_values_supported": [alg],
                    "token_endpoint_auth_methods_supported": [
                        "client_secret_basic" if name == "alpha" else "client_secret_post"
                    ],
                    "response_types_supported": ["code"],
                    "authorization_response_iss_parameter_supported": True,
                    **metadata,
                }
                break
            if url == cfg.issuer + "/token":
                assert request.method == "POST"
                params = parse_qs(request.body)
                if name == "alpha":
                    auth = base64.b64encode(
                        f"{cfg.client_id}:{cfg.client_secret}".encode()
                    ).decode()
                    assert request.headers["Authorization"] == "Basic " + auth
                    assert "client_secret" not in params
                else:
                    assert params["client_secret"] == [cfg.client_secret]
                assert params["redirect_uri"] == [cfg.redirect_uri]
                assert params["code"] == ["auth-code"]
                verifier = params["code_verifier"][0]
                assert (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                    .decode()
                    .rstrip("=")
                    == challenge[name]
                )
                now = int(time.time())
                payload = {
                    "iss": cfg.issuer,
                    "sub": SUBJECT,
                    "aud": cfg.client_id,
                    "nonce": nonce[name],
                    "iat": now,
                    "exp": now + 300,
                    **claims,
                }
                signed = jwt.encode({"alg": alg, "kid": name}, payload, kid)
                data = {"id_token": signed, "access_token": "unused-token", "token_type": "Bearer"}
                break
            if url == jwks:
                data = {"keys": [kid.as_dict(private=False)]}
                break
        else:
            pytest.fail(f"Unapproved endpoint: {url}")
        response._content = json.dumps(data).encode()
        return response

    monkeypatch.setattr(Session, "send", send)

    def start(browser, name="alpha"):
        cfg = configured[name]
        response = browser.post(f"/api/auth/{name}/start", secure=True)
        assert response.status_code == 200
        auth = urlsplit(response.json()["url"])
        assert auth._replace(query="").geturl() == cfg.issuer + "/authorize"
        args = parse_qs(auth.query)
        assert args["scope"] == ["openid"]
        assert args["code_challenge_method"] == ["S256"]
        assert "client_secret" not in args
        nonce[name] = args["nonce"][0]
        challenge[name] = args["code_challenge"][0]
        return {"code": "auth-code", "iss": cfg.issuer, "state": args["state"][0]}

    start.calls = calls
    start.metadata = metadata
    start.claims = claims
    return start


def workspace(client):
    return client.get("/api/workspace").json()


def test_default_off(client):
    assert load_providers({}, True) == {}
    assert workspace(client)["signInProviders"] == []
    assert client.post(START).status_code == 404
    assert client.get(CALLBACK).status_code == 404
    with pytest.raises(CommandError):
        call_command("provision_oidc", "alpha", "reader", SUBJECT)


@pytest.mark.parametrize(
    "old,new",
    [
        (ALPHA, "http://example.org"),
        (ALPHA, BETA),
        (ALPHA, ALPHA + "?other"),
        (ALPHA, "https://name@example.org"),
        ("testserver/api/auth/alpha", "example.org/api/auth/alpha"),
        ("alpha/callback", "wrong/callback"),
        ("ALPHA_SECRET", "MISSING"),
        ("providers.alpha", "providers.entra"),
        ("Research network", "university"),
        ("https://keys.example.org", "https://keys.example.org/path"),
    ],
)
def test_invalid_config(tmp_path, old, new):
    with pytest.raises(ImproperlyConfigured):
        configure(tmp_path, CONFIG.replace(old, new))


def test_distinct_providers_same_subject(client, issuers, configured):
    ws = workspace(client)
    assert not issuers.calls
    assert ws["signInProviders"] == [
        {"id": "alpha", "label": "University"},
        {"id": "beta", "label": "Research network"},
    ]
    for value in ["alpha-private", "beta-private", ALPHA, BETA]:
        assert value not in json.dumps(ws)
    assert "alpha-private" not in repr(configured)
    call_command("provision_oidc", "alpha", "researcher", SUBJECT)
    assert client.get("/api/auth/beta/callback", issuers(client, "beta")).url == "/?signin=failed"
    call_command("provision_oidc", "beta", "visitor", SUBJECT)
    for name, account in [("alpha", "researcher"), ("beta", "visitor")]:
        flow = issuers(client, name)
        path = f"/api/auth/{name}/callback"
        assert client.get(path, flow, secure=True).url == "/"
        assert workspace(client)["name"] == account
        assert workspace(client)["signInProvider"] == name
        assert not User.objects.get(username=account).has_usable_password()
        assert "unused-token" not in json.dumps(dict(client.session))
        assert "oidc_flow" not in client.session
        assert client.get(path, flow).url == "/?signin=failed"
        assert client.post("/api/account/logout").status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        {"issuer": BETA},
        {"authorization_endpoint": BETA + "/auth"},
        {"token_endpoint": "https://login.example.org@wrong.example.org/token"},
        {"jwks_uri": "http://keys.example.org/alpha"},
        {"id_token_signing_alg_values_supported": ["none"]},
        {"code_challenge_methods_supported": ["plain"]},
        {"token_endpoint_auth_methods_supported": ["none"]},
        {"response_types_supported": ["token"]},
    ],
)
def test_invalid_discovery(client, issuers, bad):
    issuers.metadata.update(bad)
    assert client.post(START).status_code == 503
    assert len(issuers.calls) == 1
    assert "oidc_flow" not in client.session


def test_mixup_and_csrf(client, issuers):
    assert Client(enforce_csrf_checks=True).post(START).status_code == 403
    flow = issuers(client)
    assert client.get("/api/auth/beta/callback", flow).url == "/?signin=failed"
    flow = issuers(client)
    assert client.get(CALLBACK, flow | {"iss": BETA}).url == "/?signin=failed"
    flow = issuers(client)
    del flow["iss"]
    assert client.get(CALLBACK, flow).url == "/?signin=failed"
    assert len(issuers.calls) == 3


@pytest.mark.parametrize(
    "bad",
    [
        {"iss": BETA},
        {"nonce": "wrong"},
        {"azp": "other"},
        {"aud": "other"},
        {"sub": "s-0001", "email": "reader@example.org"},
        {"sub": "x" * 256},
        {"sub": "\n"},
        {"exp": 0},
    ],
)
def test_invalid_identity(client, issuers, bad):
    call_command("provision_oidc", "alpha", "reader", SUBJECT)
    issuers.claims.update(bad)
    assert client.get(CALLBACK, issuers(client)).url == "/?signin=failed"
    assert not workspace(client)["name"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", ["unlink", "disable", "rotate", "deactivate"])
def test_revocation(client, issuers, configured, action):
    call_command("provision_oidc", "alpha", "reader", SUBJECT)
    user = User.objects.get(username="reader")
    turn = Turn.objects.create(
        thread=Conversation.objects.create(owner=user, title="Private"),
        mode="chat",
        question="Public",
        model="mock",
        provider="mock",
    )
    assert client.get(CALLBACK, issuers(client)).url == "/"
    read = async_to_sync(snapshot)
    session = client.session.session_key
    assert read(session, turn.id, True)
    if action == "unlink":
        OIDCIdentity.objects.all().delete()
        call_command("provision_oidc", "alpha", "reader", SUBJECT, link_existing=True)
    elif action == "disable":
        configured.clear()
    elif action == "rotate":
        configured["alpha"] = replace(configured["alpha"], client_id="new-app")
    else:
        user.is_active = False
        user.save()
    assert not read(session, turn.id, True)
    assert not workspace(client)["name"]


def test_local_fallback_and_link_safety(client, configured, monkeypatch):
    user = User.objects.create_user("reader", password="password")
    with pytest.raises(CommandError):
        call_command("provision_oidc", "alpha", "reader", SUBJECT)
    call_command("provision_oidc", "alpha", "reader", SUBJECT, link_existing=True)
    with pytest.raises(CommandError):
        call_command("provision_oidc", "alpha", "duplicate", SUBJECT)
    assert not User.objects.filter(username="duplicate").exists()

    def offline(*args, **kwargs):
        raise Timeout("private details")

    monkeypatch.setattr(Session, "send", offline)
    assert client.post(START).status_code == 503
    assert (
        client.post(
            "/api/account/login",
            {"username": user.username, "password": "password"},
            content_type="application/json",
        ).status_code
        == 200
    )
    assert not workspace(client)["signInProvider"]


def test_only_superusers_link(client, configured):
    staff = User.objects.create_user("staff", is_staff=True)
    user = User.objects.create_user("reader")
    client.force_login(staff)
    path = "/admin/solvio/oidcidentity/add/"
    assert client.get(path).status_code == 403
    staff.is_superuser = True
    staff.save()
    data = {"user": user.pk, "issuer": ALPHA, "subject": SUBJECT}
    assert (
        client.post(path, data | {"issuer": "https://unregistered.example.org"}).status_code == 200
    )
    assert not OIDCIdentity.objects.exists()
    assert client.post(path, data).status_code == 302
    assert OIDCIdentity.objects.get().user == user
