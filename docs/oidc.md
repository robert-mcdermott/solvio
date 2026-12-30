# Optional OpenID Connect sign-in

Local passwords work without any external account. Leave `SOLVIO_OIDC_PROVIDERS_FILE` unset to disable generic providers. The separate [Microsoft Entra ID connector](entra.md) keeps its existing URLs, settings and directory links. Administrators can run both side by side. Existing Entra links do not transfer to generic providers.

**Not verified with a live provider.** Offline tests use two simulated issuers and real RSA and EC signatures. Validate each provider on a staging deployment with synthetic data before inviting researchers.

## Configure an issuer

1. Prepare [HTTPS staging](architecture.md), run `uv run manage.py migrate` and verify a separate local recovery administrator can reach `/admin/`. Restricted PostgreSQL profiles from before migration 0008 also need the [identity table grant](postgres.md#upgrade-an-older-profile).
2. Register a confidential web client in the provider. Choose a unique provider ID such as `university`. Register the exact redirect URI `https://research.example.org/api/auth/university/callback` with your own Solvio hostname. Each issuer needs a [distinct redirect URI](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.4.2.2).
3. Copy [oidc.example.toml](../oidc.example.toml) to `.solvio/oidc.toml`. Remove unused entries. Set the display label, exact issuer, client ID, name of the secret environment variable and redirect URI for each client. The ID must start with a lowercase letter and contain up to 32 lowercase letters, digits, hyphens or underscores. The ID `entra` is reserved. Use the same Solvio origin for all callbacks.
4. Inject the client secret values into the service environment. Set `SOLVIO_OIDC_PROVIDERS_FILE=.solvio/oidc.toml`. Run `uv run manage.py check` and restart the services. File and environment validation happens offline. An incomplete file prevents startup. Never commit secret values or log callback queries, codes, tokens or authorization headers.

Discovery runs when the user chooses a provider. Solvio obtains the [OpenID configuration](https://openid.net/specs/openid-connect-discovery-1_0.html#ProviderConfig) over HTTPS and requires an exact issuer match. The default allowed origin for authorization, token exchange and signing keys is the issuer origin. If a provider uses other hosts, verify them independently before adding exact HTTPS origins in `endpoint_origins` for that entry. Use lowercase origins without trailing slashes. Discovery and key requests reject redirects. Token exchange does not follow redirects. Issuer and endpoint URLs with credentials, queries or fragments are unsupported.

Solvio uses the authorization code flow with S256 PKCE, `openid` scope, query callbacks and client secret authentication. It prefers `client_secret_basic` and supports `client_secret_post`. ID tokens must use RS256 or ES256 with only this client as the audience. The callback checks state, issuer, nonce, signature and token time claims. Use a loopback HTTP callback only for development. Issuers and their endpoints always require HTTPS.

## Approve accounts

Obtain the exact [subject identifier](https://openid.net/specs/openid-connect-core-1_0.html#ClaimStability) for this client from the identity administrator. Some providers issue different subjects for different applications. Verify ownership of the Solvio account. Matching names, email addresses and groups never create links or lab access.

A superuser can link an existing active researcher under **Administration → OIDC identities → Add**. Choose the configured issuer, account and case-sensitive subject. Alternatively, use one of these commands with the verified subject.

```sh
# Create a new researcher with no usable password or initial lab access.
uv run manage.py provision_oidc university new_researcher "$SUBJECT"

# Preserve an existing researcher's password, projects and lab permissions.
uv run manage.py provision_oidc university existing_researcher "$SUBJECT" --link-existing
```

A Solvio account may have one link per issuer. Each issuer and subject pair belongs to one account. Removing the link revokes that login on the next request or stream update. Deactivating the Solvio user blocks all login methods. Removing a provider from configuration leaves the links stored. Delete obsolete links before retiring or replacing an issuer. Changing the client ID invalidates active sessions for that provider. Review the subject mappings before using a new registration.

## Sessions and live pilot

The latest generic sign-in attempt in a browser session replaces the previous one and expires in five minutes. A successful sign-in discards guest work, rotates the session and creates an eight-hour Solvio session. Solvio stores the identity binding without retaining ID or access tokens. Signing out ends the Solvio session only. Directory deactivation does not push revocations into Solvio.

Run `uv run pytest -q tests/test_oidc.py tests/test_entra.py` for offline verification. On staging, check discovery and callback registration, organizational MFA, approved and unlinked accounts, canceled sign-in, revocation during streaming and local password recovery during an outage. Confirm that users see only their own authorized workspaces.
