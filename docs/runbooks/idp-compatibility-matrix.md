# Runbook: compatibility matrix of the OIDC module (Entra ID, PingFederate)

Managed by ai-factory-core (stack package `fastapi`): do not edit; a change comes from core with
product sync.

The OIDC module of this backend (`api/app/core/oidc.py`, `api/app/core/oidc_client.py`, both
managed by ai-factory-core) describes each identity provider as a profile (ai-factory-core
ADR-0045). Values the module cannot check without a real tenant are listed in a profile's
`unconfirmed`. This runbook runs the module's own flows against an Entra ID test tenant and
PingFederate staging, so that differences between providers go into the profile and never into
this product's code (ai-factory-core ADR-0045 "Compatibility matrix" and US-27).

- **When:** before this product's first release, before a release that takes a core release that
  changes the module or a profile, and when the organisation changes its provider setup.
- **Who:** a developer of this product with the organisation's identity team, which registers the
  clients. ai-factory-core's own CI runs the same test against Keycloak on every core pull request
  (a core-only job, not in this repository); that proves the flows, not the providers' values.
- **What it does not cover:** mTLS (RFC 8705) is not offered by the module yet (ai-factory-core
  US-33); sign-in with a browser (ai-factory-core US-28).

## 1. What the identity team registers

| | Entra ID test tenant | PingFederate staging |
|---|---|---|
| The API (this product) | an app registration; application ID URI = `OIDC_AUDIENCE`; the app roles of `contracts/idp.yaml`; an exposed scope (`access_as_user`) | an OAuth client or resource for the audience `OIDC_AUDIENCE`; roles in a `roles` claim and the user's display name in `name` (attribute contract of the access token manager) |
| The service's client | the same app registration with a certificate credential: the certificate of `OIDC_CLIENT_KEY`; the assertion names it by `x5t#S256` (profile `key_header`), so `OIDC_CLIENT_KEY_ID` is the certificate's SHA-256 thumbprint | an OAuth client, authentication `private_key_jwt`, the public JWKS of `OIDC_CLIENT_KEY` with its `kid` = `OIDC_CLIENT_KEY_ID`; grants client credentials and token exchange; allowed to introspect |
| A called service | a second app registration (`OIDC_MATRIX_UPSTREAM_AUDIENCE`) with an app role granted to the service's client (application permission, admin consent) and a delegated permission for on-behalf-of | a resource for the audience `OIDC_MATRIX_UPSTREAM_AUDIENCE`; a token exchange processor policy that accepts the API's tokens as subject tokens |
| A test user | a user assigned one app role of the API | a user mapped to one role of the API |

The key comes from the developer; the private key goes only to the product's secret store, the
identity team gets the public part:

- PingFederate: `uv run python -m scripts.dev_token --new-client-key <file>` appends
  `OIDC_CLIENT_KEY` (a private JWK) and `OIDC_CLIENT_KEY_ID` to a file only its owner can read and
  prints only the public JWK, which the identity team registers (as `{"keys": [<it>]}`); move the
  two lines to the secret store and delete the file.
- Entra ID: a certificate for the key, and its thumbprint as the key id:

  ```bash
  openssl req -x509 -newkey rsa:2048 -nodes -keyout client.key -out client.crt -days 365 -subj "/CN=<the-api>"
  openssl x509 -in client.crt -outform DER | openssl dgst -sha256 -binary | basenc --base64url | tr -d '='
  ```

  Upload `client.crt`; `OIDC_CLIENT_KEY` is the PEM of `client.key`, `OIDC_CLIENT_KEY_ID` the printed
  thumbprint. Delete both files once the secret store holds them.

## 2. Run the flows

In `api/`, with the values of the tenant (never write them to a tracked file):

```bash
export OIDC_PROFILE=entra   # or ping
export OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
export OIDC_AUDIENCE=api://<the-api>
export OIDC_CLIENT_ID=<the service's client id>
export OIDC_CLIENT_KEY="$(<read the private JWK from the secret store>)"
export OIDC_CLIENT_KEY_ID=<its key id>
export OIDC_MATRIX_UPSTREAM_AUDIENCE=api://<the-called-service>
export OIDC_MATRIX_USER_TOKEN="$(<a user's access token for OIDC_AUDIENCE, see below>)"
OIDC_MATRIX=1 uv run pytest -v -rA tests/test_oidc_matrix.py
```

A user's token: in Entra ID, sign the test user in to a public client of the tenant with the scope
`<OIDC_AUDIENCE>/access_as_user` (for example `az account get-access-token --scope
<OIDC_AUDIENCE>/access_as_user` when the Azure CLI is a pre-authorised client); in PingFederate, the
authorisation code flow of a test client for the audience. Without `OIDC_MATRIX_USER_TOKEN` the
delegated and introspection flows are skipped.

## 3. Read the results

| Test | Passing confirms in the profile |
|---|---|
| `test_a_user_token_validates_with_the_profile` | `subject`, `roles`, `scopes`, `name` (the user's display name, `Principal.name`), `algorithms`, `issuer` |
| `test_client_credentials_give_a_token_for_the_upstream` | `request`, `assertion-audience`, `key-header`, `client` |
| `test_the_provider_refuses_an_assertion_signed_with_another_key` | that the provider verifies `private_key_jwt` (GR-AUTH-008) |
| `test_a_delegated_call_gets_a_token_for_the_upstream_naming_the_user` | `delegation` (on-behalf-of for `entra`, token exchange for `ping`) |
| `test_introspection_answers_for_a_user_token` | `introspection` (skipped for `entra`, which has none) |

The profiles live in ai-factory-core, so every result goes there as an issue in the core
repository; this product never edits its managed `api/app/core/oidc.py`, and the change reaches it
with the next product sync.

- **All pass:** open a core issue (type Task) "Confirm the <entra|ping> profile from the matrix of
  <date>" with the output; its core pull request removes the confirmed names from the profile's
  `unconfirmed`.
- **A claim path or value differs:** a core issue (type Bug) with the output; the fix changes the
  profile, never this product's code (GR-AUTH-006).
- **PingFederate refuses token exchange** (`test_a_delegated_call_…` fails with
  `unsupported_grant_type` or `invalid_grant` while the processor policy exists): token exchange is
  not available for this setup. Record it in the core issue: core then proposes a new ADR that
  amends core ADR-0045's delegated call for PingFederate (the maintainer's decision at US-27's feature
  grilling, 2026-12-08); until it is accepted, this product does not use `oidc-delegated` against
  PingFederate.
- **The provider wants mTLS instead of `private_key_jwt`:** add the result to ai-factory-core US-33
  (mTLS, RFC 8705).

Results are recorded only in the core issue and the profile; tenant identifiers, client ids and
tokens never go into a repository.
