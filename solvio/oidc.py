"""Server-side authorization code flow for approved OIDC issuers and Entra ID."""

import secrets
import time
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID

import requests
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.django_client import DjangoOAuth2App, OAuth
from django.conf import settings
from django.contrib.auth import login, logout
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from joserfc.errors import JoseError
from requests.exceptions import RequestException

from .access import discard_guest, error, is_guest, limited
from .entra_config import EntraConfig
from .models import EntraIdentity, OIDCIdentity
from .oidc_config import origin, valid_subject

FLOW_SECONDS = 300
PROVIDER_ERRORS = (
    AuthlibBaseError,
    JoseError,
    RequestException,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    OverflowError,
    IndexError,
)


def configured(provider):
    if provider == "entra":
        return settings.ENTRA
    return settings.OIDC_PROVIDERS.get(provider)


def providers():
    buttons = [{"id": "entra", "label": "Microsoft"}] if settings.ENTRA else []
    return buttons + [
        {"id": key, "label": cfg.label} for key, cfg in settings.OIDC_PROVIDERS.items()
    ]


def session_valid(request):
    """Check the link on normal requests and each FastAPI stream snapshot."""
    binding = request.session.get("oidc_binding")
    if binding is not None:
        cfg = settings.OIDC_PROVIDERS.get(binding["provider"])
        return bool(
            cfg
            and request.user.is_authenticated
            and binding["client"] == cfg.client_id
            and binding["issuer"] == cfg.issuer
            and OIDCIdentity.objects.filter(
                id=binding["id"], issuer=cfg.issuer, user=request.user, subject=binding["subject"]
            ).exists()
        )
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


class FederatedSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not session_valid(request):
            logout(request)
            if request.method not in ("GET", "HEAD"):
                return error("Your sign-in expired. Refresh and sign in again.", 403)
        return self.get_response(request)


def read_document(url):
    response = requests.get(url, timeout=10, allow_redirects=False)
    if response.status_code != 200 or len(response.content) > 1024 * 1024:
        raise ValueError
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError
    return data


class SignInClient(DjangoOAuth2App):
    OAUTH_APP_CONFIG = None

    def fetch_jwk_set(self, force=False):
        # Use only the pinned URI, including Authlib's refresh on a new key ID.
        data = read_document(self.server_metadata["jwks_uri"])
        if not isinstance(data.get("keys"), list) or not data["keys"]:
            raise ValueError
        return data


def endpoints(cfg):
    if isinstance(cfg, EntraConfig):
        return {
            "authorize_url": cfg.authority + "/oauth2/v2.0/authorize",
            "access_token_url": cfg.authority + "/oauth2/v2.0/token",
            "jwks_uri": cfg.authority + "/discovery/v2.0/keys",
            "auth": "client_secret_post",
            "algorithms": ["RS256"],
            "require_iss": False,
        }
    metadata = read_document(cfg.issuer.rstrip("/") + "/.well-known/openid-configuration")
    if metadata.get("issuer") != cfg.issuer:
        raise ValueError

    def supported(field, default=None):
        values = metadata.get(field, default)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError
        return values

    methods = supported("token_endpoint_auth_methods_supported", ["client_secret_basic"])
    auth = next((m for m in ("client_secret_basic", "client_secret_post") if m in methods), None)
    signing = supported("id_token_signing_alg_values_supported")
    algorithms = [a for a in ("RS256", "ES256") if a in signing]
    if (
        not auth
        or not algorithms
        or "code" not in supported("response_types_supported")
        or "S256" not in supported("code_challenge_methods_supported", ["S256"])
    ):
        raise ValueError
    targets = {
        "authorize_url": metadata["authorization_endpoint"],
        "access_token_url": metadata["token_endpoint"],
        "jwks_uri": metadata["jwks_uri"],
    }
    if any(origin(url) not in cfg.origins for url in targets.values()):
        raise ValueError
    return {
        **targets,
        "auth": auth,
        "algorithms": algorithms,
        "require_iss": metadata.get("authorization_response_iss_parameter_supported") is True,
    }


def client(cfg, target):
    return OAuth().register(
        name="solvio",
        client_cls=SignInClient,
        client_id=cfg.client_id,
        client_secret=cfg.client_secret,
        authorize_url=target["authorize_url"],
        access_token_url=target["access_token_url"],
        jwks_uri=target["jwks_uri"],
        issuer=cfg.issuer,
        id_token_signing_alg_values_supported=target["algorithms"],
        client_kwargs={
            "scope": "openid profile" if isinstance(cfg, EntraConfig) else "openid",
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": target["auth"],
            "default_timeout": 10,
        },
    )


@never_cache
@require_POST
def start(request, provider):
    cfg = configured(provider)
    if not cfg:
        raise Http404
    if request.user.is_authenticated and not is_guest(request.user):
        return error("Sign out before switching accounts.", 409)
    if request.get_host().lower() != urlsplit(cfg.redirect_uri).netloc.lower():
        return error("Open Solvio at the public address configured for sign-in.", 400)
    if limited(request, "sso", 12):
        return error("Please wait a minute before trying again.", 429)
    try:
        target = endpoints(cfg)
        options = {"prompt": "select_account"} if isinstance(cfg, EntraConfig) else {}
        flow = client(cfg, target).create_authorization_url(
            cfg.redirect_uri, response_mode="query", **options
        )
    except PROVIDER_ERRORS:
        return error("This sign-in provider is unavailable. Try again later.", 503)
    url = flow.pop("url")
    request.session["entra_flow" if provider == "entra" else "oidc_flow"] = {
        **flow,
        "provider": provider,
        "target": target,
        "created": time.time(),
        "client": cfg.client_id,
        "issuer": cfg.issuer,
        "redirect": cfg.redirect_uri,
        "user": request.user.pk,
    }
    return JsonResponse({"url": url})


def exchange(cfg, flow, code):
    target = flow["target"]
    # Recheck the administrator's approved origins if the config changed mid-flow.
    if not isinstance(cfg, EntraConfig) and any(
        origin(target[key]) not in cfg.origins
        for key in ("authorize_url", "access_token_url", "jwks_uri")
    ):
        raise ValueError
    app = client(cfg, target)
    token = app.fetch_access_token(
        redirect_uri=cfg.redirect_uri,
        code=code,
        code_verifier=flow["code_verifier"],
        grant_type="authorization_code",
        allow_redirects=False,
        timeout=10,
    )
    claims = app.parse_id_token(token, nonce=flow["nonce"], leeway=30)
    if (
        not claims
        or claims.get("aud") not in (cfg.client_id, [cfg.client_id])
        or claims.get("azp", cfg.client_id) != cfg.client_id
        or claims.get("iss") != cfg.issuer
        or not valid_subject(claims.get("sub"))
        or type(claims.get("exp")) is not int
        or type(claims.get("iat")) is not int
    ):
        raise ValueError
    if isinstance(cfg, EntraConfig):
        if claims.get("tid") != cfg.tenant_id or claims.get("ver") != "2.0":
            raise ValueError
        return (
            EntraIdentity.objects.select_related("user")
            .filter(tenant_id=cfg.tenant_id, object_id=UUID(claims["oid"]), user__is_active=True)
            .first()
        )
    return (
        OIDCIdentity.objects.select_related("user")
        .filter(issuer=cfg.issuer, subject=claims["sub"], user__is_active=True)
        .first()
    )


@never_cache
@require_GET
def callback(request, provider):
    cfg = configured(provider)
    if not cfg:
        raise Http404
    failed = redirect("/?signin=failed")
    flow = request.session.pop("entra_flow" if provider == "entra" else "oidc_flow", None)
    state = request.GET.get("state", "")
    code = request.GET.get("code", "")
    if (
        not flow
        or flow.get("provider") != provider
        or request.get_host().lower() != urlsplit(cfg.redirect_uri).netloc.lower()
        or "error" in request.GET
        or not code
        or len(code) > 16384
        or len(request.GET.getlist("state")) != 1
        or len(request.GET.getlist("code")) != 1
        or (
            ("iss" in request.GET or flow["target"]["require_iss"])
            and request.GET.getlist("iss") != [cfg.issuer]
        )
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
        link = exchange(cfg, flow, code)
    except PROVIDER_ERRORS:
        return failed
    if not link or is_guest(link.user):
        return failed
    guest = request.user.pk if is_guest(request.user) else None
    request.session.flush()
    login(request, link.user)
    binding = {"id": str(link.pk), "client": cfg.client_id}
    if isinstance(cfg, EntraConfig):
        request.session["entra_binding"] = {**binding, "oid": str(link.object_id)}
    else:
        request.session["oidc_binding"] = {
            **binding,
            "issuer": cfg.issuer,
            "subject": link.subject,
            "provider": provider,
        }
    request.session.set_expiry(timezone.now() + timedelta(hours=8))
    if guest:
        discard_guest(guest)
    return redirect("/")
