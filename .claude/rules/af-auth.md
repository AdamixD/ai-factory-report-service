---
paths:
  - "api/app/**"
  - "api/migrations/**"
  - "api/scripts/**"
  - "api/tests/**"
  - "api/Dockerfile"
  - "api/Dockerfile.dockerignore"
  - "api/system-packages.txt"
  - "contracts/**"
---
# Auth (generated from policies/auth/POLICY.md – do not edit)

- GR-AUTH-001 MUST: Application code calls another system only through a client of the upstream factory built for an entry of `contracts/upstreams.yaml`, never through its own HTTP client.

  ```python
  # Incorrect
  import requests
  rates = requests.get(f"{base}/rates", auth=("svc", password), timeout=5).json()
  # Correct
  from app.core import upstream
  rates = upstream.client("rates").get("/rates").json()
  ```

- GR-AUTH-002 MUST: An upstream uses `basic` or `api-key` authentication only when its entry says `in-idp: false`; an upstream registered in the identity provider uses an OIDC mode.

  ```yaml
  # Incorrect
  - name: billing
    mode: basic
    in-idp: true
  # Correct
  - name: billing
    mode: oidc-client-credentials
    in-idp: true
  ```

- GR-AUTH-003 MUST: No endpoint accepts Basic authentication or an API key; the API's security schemes are OIDC, OAuth2 or bearer only.

  ```python
  # Incorrect
  from fastapi.security import HTTPBasic
  # Correct
  from app.core.auth import current_principal
  ```

- GR-AUTH-004 MUST: Every `/v1` operation declares the application role it requires, named `<Object>.<Role>` with a noun for the role (`Report.Reader`, `Report.Writer`, `Item.Author`), through `require_role`; an operation without one is refused by the checks (deny by default). A role comes only from the token's roles claim, for users and applications (client credentials) alike; scopes only narrow a delegated token and never grant a role; an `oauth2` client-credentials scheme of the canon lists role names as its scopes.

  ```python
  # Incorrect
  @router.post("", dependencies=[Depends(current_principal)])
  @router.post("", dependencies=[require_role("reports:write")])
  # Correct
  @router.post("", dependencies=[require_role("Report.Writer")])
  ```

- GR-AUTH-005 MUST: Production accepts tokens only from its identity provider's issuer: a local profile (`local-entra`, `local-ping`) refuses to start when `ENVIRONMENT=production`, and the production issuer matches its profile's allowlist; no setting turns authentication off.

  ```bash
  # Incorrect
  ENVIRONMENT=production OIDC_PROFILE=local-entra OIDC_ISSUER=http://localhost:8080/local-entra
  # Correct
  ENVIRONMENT=production OIDC_PROFILE=entra OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
  ```

- GR-AUTH-006 MUST: Application code uses no identity provider's SDK and no provider-specific claim name (`oid`, `scp`, `tid`, `azp`, …); the claims are read only through the IdP profile (`app/core/oidc.py`) and the `Principal` it gives.

  ```python
  # Incorrect
  import msal
  owner = claims["oid"]
  # Correct
  owner = principal.subject
  ```

- GR-AUTH-007 MUST: A call to an upstream in the identity provider carries a token issued for that upstream's audience – client credentials without a user, a delegated exchange (on-behalf-of or RFC 8693) with one – through `upstream.client(name)` or `upstream.client(name, on_behalf_of=principal)`; a received token is never forwarded, and application code never reads it.

  ```python
  # Incorrect
  headers = {"Authorization": request.headers["Authorization"]}
  reports = upstream.client("reports").get("/reports/1", headers=headers)
  # Correct
  with upstream.client("reports", on_behalf_of=principal) as client:
      report = client.get("/reports/1").json()
  ```

- GR-AUTH-008 MUST: The service authenticates to the identity provider as one client with `private_key_jwt` (`OIDC_CLIENT_ID`, `OIDC_CLIENT_KEY`, `OIDC_CLIENT_KEY_ID`); no client secret appears in `contracts/upstreams.yaml`, the settings or `contracts/idp.yaml`.

  ```yaml
  # Incorrect (contracts/upstreams.yaml)
  - name: ledger
    mode: oidc-client-credentials
    in-idp: true
    secrets: {client-id: LEDGER_CLIENT_ID, client-secret: LEDGER_CLIENT_SECRET}
  # Correct
  - name: ledger
    mode: oidc-client-credentials
    in-idp: true
    audience: api://ledger
  ```
