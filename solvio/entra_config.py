"""Optional, single-tenant Microsoft Entra configuration for the public cloud."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit
from uuid import UUID

from django.core.exceptions import ImproperlyConfigured

CALLBACK_PATH = "/api/auth/entra/callback"


@dataclass(frozen=True)
class EntraConfig:
    tenant_id: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str

    @property
    def authority(self):
        return f"https://login.microsoftonline.com/{self.tenant_id}"

    @property
    def issuer(self):
        return self.authority + "/v2.0"


def load_entra(env, production):
    enabled = env.get("SOLVIO_ENTRA_ENABLED", "0")
    if enabled == "0":
        return None
    if enabled != "1":
        raise ImproperlyConfigured("SOLVIO_ENTRA_ENABLED must be 0 or 1.")
    try:
        tenant = UUID(env["SOLVIO_ENTRA_TENANT_ID"])
        client = UUID(env["SOLVIO_ENTRA_CLIENT_ID"])
        secret = env["SOLVIO_ENTRA_CLIENT_SECRET"]
        uri = env["SOLVIO_ENTRA_REDIRECT_URI"]
        url = urlsplit(uri)
        if (
            not tenant.int
            or not client.int
            or not secret.strip()
            or not url.hostname
            or url.username is not None
            or url.port == 0
            or url.path != CALLBACK_PATH
            or url.query
            or url.fragment
            or "\\" in uri
            or any(c.isspace() for c in uri)
            or (
                url.scheme != "https"
                and not (
                    not production
                    and url.scheme == "http"
                    and url.hostname in ("localhost", "127.0.0.1", "::1")
                )
            )
        ):
            raise ValueError
    except (KeyError, ValueError) as exc:
        raise ImproperlyConfigured(
            "Entra sign-in requires tenant and client UUIDs, a client secret and a full HTTPS callback URL ending in "
            + CALLBACK_PATH
        ) from exc
    return EntraConfig(str(tenant), str(client), secret, uri)
