"""Optional, server-side Microsoft Entra authorization code flow."""

import secrets
import time
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID

from authlib.common.errors import AuthlibBaseError
from authlib.integrations.django_client import OAuth
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from joserfc.errors import JoseError
from requests.exceptions import RequestException

from .access import error, is_guest, limited
from .models import EntraIdentity

FLOW_SECONDS = 300


def session_valid(request):
    """Check the link on normal requests and each FastAPI stream snapshot."""
    binding = request.session.get("entra_binding")
    if binding is None:
        return True
    cfg = settings.ENTRA
    return bool(
        cfg
        and binding["client"] == cfg.client_id
        and request.user.is_authenticated
        and EntraIdentity.objects.filter(
            id=binding["id"], tenant_id=cfg.tenant_id, user=request.user, object_id=binding["oid"]
        ).exists()
    )


class EntraSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not session_valid(request):
            logout(request)
            if request.method not in ("GET", "HEAD"):
                return error("Your sign-in expired. Refresh and sign in again.", 403)
        return self.get_response(request)


def client(cfg):
    # Fixed tenant endpoints keep destinations independent of the incoming Host,
    # callback parameters and token contents. Fetch current signing keys on login.
    return OAuth().register(
        name="entra",
        client_id=cfg.client_id,
        client_secret=cfg.client_secret,
        authorize_url=cfg.authority + "/oauth2/v2.0/authorize",
        access_token_url=cfg.authority + "/oauth2/v2.0/token",
        jwks_uri=cfg.authority + "/discovery/v2.0/keys",
        issuer=cfg.issuer,
        id_token_signing_alg_values_supported=["RS256"],
        client_kwargs={
            "scope": "openid profile",
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_post",
            "default_timeout": 10,
        },
    )


@never_cache
@require_POST
def start(request):
    cfg = settings.ENTRA
    if not cfg:
        raise Http404
    if request.user.is_authenticated and not is_guest(request.user):
        return error("Sign out before switching accounts.", 409)
    if request.get_host().lower() != urlsplit(cfg.redirect_uri).netloc.lower():
        return error("Open Solvio at the public address configured for Entra sign-in.", 400)
    if limited(request, "entra", 12):
        return error("Please wait a minute before trying again.", 429)
    flow = client(cfg).create_authorization_url(
        cfg.redirect_uri, response_mode="query", prompt="select_account"
    )
    url = flow.pop("url")
    request.session["entra_flow"] = {
        **flow,
        "created": time.time(),
        "client": cfg.client_id,
        "issuer": cfg.issuer,
        "redirect": cfg.redirect_uri,
        "user": request.user.pk,
    }
    return JsonResponse({"url": url})


def exchange(cfg, flow, code):
    app = client(cfg)
    token = app.fetch_access_token(
        redirect_uri=cfg.redirect_uri,
        code=code,
        code_verifier=flow["code_verifier"],
        grant_type="authorization_code",
        allow_redirects=False,
        timeout=10,
    )
    # Authlib validates the signature, issuer, time claims, nonce and token hashes.
    claims = app.parse_id_token(token, nonce=flow["nonce"], leeway=30)
    if (
        not claims
        or claims.get("aud") != cfg.client_id
        or claims.get("iss") != cfg.issuer
        or claims.get("tid") != cfg.tenant_id
        or not isinstance(claims.get("sub"), str)
        or not claims["sub"]
        or not isinstance(claims.get("oid"), str)
        or type(claims.get("exp")) is not int
        or type(claims.get("iat")) is not int
        or claims.get("ver") != "2.0"
    ):
        return None
    return UUID(claims["oid"])


@never_cache
@require_GET
def callback(request):
    cfg = settings.ENTRA
    if not cfg:
        raise Http404
    failed = redirect("/?signin=failed")
    flow = request.session.pop("entra_flow", None)
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if (
        not flow
        or request.get_host().lower() != urlsplit(cfg.redirect_uri).netloc.lower()
        or "error" in request.GET
        or not code
        or len(code) > 16384
        or len(request.GET.getlist("state")) != 1
        or len(request.GET.getlist("code")) != 1
        or not state.isascii()
        or not secrets.compare_digest(flow["state"], state)
        or not 0 <= time.time() - flow["created"] < FLOW_SECONDS
        or flow["client"] != cfg.client_id
        or flow["issuer"] != cfg.issuer
        or flow["redirect"] != cfg.redirect_uri
        or flow["user"] != request.user.pk
    ):
        return failed
    try:
        oid = exchange(cfg, flow, code)
    except (
        AuthlibBaseError,
        JoseError,
        RequestException,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
    ):
        # Do not forward error descriptions, authorization codes or tokens.
        return failed
    if not oid:
        return failed
    link = (
        EntraIdentity.objects.select_related("user")
        .filter(tenant_id=cfg.tenant_id, object_id=oid, user__is_active=True)
        .first()
    )
    if not link or is_guest(link.user):
        return failed
    guest = request.user.pk if is_guest(request.user) else None
    request.session.flush()
    login(request, link.user)
    request.session["entra_binding"] = {
        "id": str(link.pk),
        "client": cfg.client_id,
        "oid": str(oid),
    }
    request.session.set_expiry(timezone.now() + timedelta(hours=8))
    if guest:
        User.objects.filter(pk=guest, username__startswith="guest-").delete()
    return redirect("/")
