# Optional Microsoft Entra ID sign-in

Local accounts work on SQLite and PostgreSQL without an identity provider. Leave `SOLVIO_ENTRA_ENABLED` and `SOLVIO_OIDC_PROVIDERS_FILE` unset to keep local sign-in only. Production mode closes registration and guest access by default. A Solvio administrator can still create local accounts under **Administration → Users**. Use lowercase usernames.

**Not verified in a live tenant.** Offline tests use simulated provider responses and signed test tokens. Validate sign-in on a staging deployment with synthetic data before inviting researchers.

This connector uses [OpenID Connect](https://learn.microsoft.com/en-us/entra/identity-platform/v2-protocols-oidc) with Microsoft-specific endpoints and directory claims. The Microsoft button identifies this connector. [Other OIDC providers](oidc.md) can appear alongside it. Keep the Entra connector for existing directory links.

## Enable SSO for one directory

1. Prepare an [HTTPS staging deployment](architecture.md) with an explicit public hostname. Run `uv run manage.py migrate`. Create a local administrator with `uv run manage.py createsuperuser` and verify password access to `/admin/` before enabling SSO. Keep a separate local recovery administrator.
2. Register a single-tenant application in the Microsoft public cloud. Choose the **Web** platform and register the exact callback URL below, replacing the example hostname. Solvio uses the [authorization code flow with PKCE](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) and requests only `openid profile`. It does not request Graph access, offline access or implicit grants.
3. Supply the directory ID, application ID and client secret **value** through the deployment configuration. Keep secrets out of source control, the frontend, shell history and logs. Rotate the secret before expiry. Exclude callback query strings from proxy, access and error logs because they may include authorization codes.

```dotenv
SOLVIO_ENTRA_ENABLED=1
SOLVIO_ENTRA_TENANT_ID=<directory UUID>
SOLVIO_ENTRA_CLIENT_ID=<application UUID>
SOLVIO_ENTRA_CLIENT_SECRET=<inject from secret storage>
SOLVIO_ENTRA_REDIRECT_URI=https://research.example.org/api/auth/entra/callback
```

4. Run `uv run manage.py check` and restart the web service and workers. Incomplete or invalid enabled settings prevent startup. The check validates configuration offline. It cannot confirm tenant permissions, credentials or redirect registration. Preserve the configured Host header through the proxy.
5. Link one pilot account before trying **Sign in with Microsoft**. Local sign-in stays available. A successful login to another account discards any guest workspace, just like local login.

## Provision and remove accounts

Verify the user's **Object ID** in the configured tenant and confirm ownership of the target Solvio account. Solvio uses the [tenant and object claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference) from a verified ID token. An email address, username or group membership cannot create a link. Each user can have one link.

- **Existing researcher** — A Solvio superuser can select **Administration → Entra identities → Add** and choose an active account and object ID. This preserves the password, research history and lab roles. Alternatively, use the second command below.
- **New researcher** — The first command creates a non-staff account with no usable password or lab memberships. A lab owner can grant access separately.

```sh
# Use only the command appropriate for this user.
uv run manage.py provision_entra new_researcher "$OBJECT_ID"
uv run manage.py provision_entra existing_researcher "$OBJECT_ID" --link-existing
```

To revoke Microsoft access, delete the link in Administration. Solvio rechecks it on each authenticated request and stream update. To block both login methods, deactivate the Solvio user. Removing a link leaves local passwords and membership records in place. Review lab access and pending jobs separately.

To disable the Microsoft button, set `SOLVIO_ENTRA_ENABLED=0` and restart all services. Existing links stay in the database. Arrange local passwords for any SSO-only accounts that need continued access. Disabling SSO prevents use of federated sessions while disabled. Delete links before disabling if they need to remain revoked after re-enabling.

## Sessions and staging verification

Sign-in must finish within five minutes in the same browser. The session cookie changes from Strict to Lax when SSO is enabled so the top-level callback can return to the session. CSRF cookies remain Strict. Solvio checks the state, nonce, signature, issuer, audience, tenant and token lifetime. Tokens are not saved in the Solvio session. A successful login starts an eight-hour Solvio session. Signing out ends the Solvio session only. There is no ongoing directory synchronization, so disabling a directory account alone may leave an existing Solvio session active.

Run `uv run pytest -q tests/test_entra.py` for offline verification. Before rolling out SSO, complete these checks with a live staging tenant.

- Confirm local access before enabling SSO, with the provider unavailable, and after disabling it.
- Check redirect registration, account selection, organizational consent and applicable MFA policies from the public staging URL.
- Verify the linked researcher sees only authorized labs and an unlinked account cannot sign in. Check a canceled login preserves guest work.
- Remove a link with a stream open. Confirm the stream stops and the next request requires sign-in. Verify local logout and Microsoft account selection on a shared browser.
