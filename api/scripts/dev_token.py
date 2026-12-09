"""Print an access token of a persona from the local OIDC issuer (development and CI only).

Managed by ai-factory-core (stack package `fastapi`, US-15): do not edit. The personas and
their roles are the product's, in `idp/local.json`; the issuer runs as service `idp` of
`compose.yaml`. It asks for `client_credentials` with the persona as the client, so the token
carries the persona's claims; the issuer comes from `OIDC_ISSUER` (or `--issuer`).

Usage: uv run python -m scripts.dev_token <persona> [--issuer URL] [--wait SECONDS]
  curl -H "Authorization: Bearer $(uv run python -m scripts.dev_token viewer)" localhost:8000/v1/...
       uv run python -m scripts.dev_token --new-client-key .env
  appends a fresh OIDC_CLIENT_KEY / OIDC_CLIENT_KEY_ID pair for the service's client to the file (core
  US-27; a new file is readable only by its owner) and prints only the public key: the local issuer
  accepts any key; a real provider registers the public part (contracts/idp.yaml). The private key
  is never printed (GR-SEC-004).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path

import httpx2
from joserfc.jwk import RSAKey

from app.core.oidc import OidcSettings, loopback

LOCAL_CLIENT_AUTH = "local-only"  # the local issuer accepts any client secret; not a credential


def token(issuer: str, persona: str, audience: str, *, wait: float) -> str:
    deadline = time.monotonic() + wait
    with httpx2.Client(timeout=5.0) as client:
        while True:
            try:
                discovery = client.get(f"{issuer.rstrip('/')}/.well-known/openid-configuration")
                discovery.raise_for_status()
                break
            except httpx2.HTTPError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(1.0)
        answer = client.post(
            discovery.json()["token_endpoint"],
            data={
                "grant_type": "client_credentials",
                "client_id": persona,
                "client_secret": LOCAL_CLIENT_AUTH,
                "scope": f"{audience}/.default",
            },
        )
        answer.raise_for_status()
        value = answer.json()["access_token"]
        if not isinstance(value, str):
            raise ValueError("the issuer answered without an access token")
        return value


def new_client_key() -> tuple[str, str]:
    """`.env` lines with a fresh private JWK (one line) and its key id, and the public JWK."""
    kid = f"dev-{secrets.token_hex(4)}"
    key = RSAKey.generate_key(2048, parameters={"kid": kid})
    private = json.dumps(key.as_dict(private=True), separators=(",", ":"))
    return f"OIDC_CLIENT_KEY={private}\nOIDC_CLIENT_KEY_ID={kid}\n", json.dumps(key.as_dict(private=False))


def write_client_key(path: Path) -> str:
    """Append a fresh key to `path` (a new file gets mode 0600); the public JWK to register."""
    lines, public = new_client_key()
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        handle.write(lines)
    return public


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("persona", nargs="?")
    parser.add_argument("--issuer", help="defaults to OIDC_ISSUER")
    parser.add_argument("--wait", type=float, default=60.0, help="seconds to wait for the issuer to start")
    parser.add_argument(
        "--new-client-key", metavar="FILE", type=Path, help="append a fresh client key to FILE (e.g. .env)"
    )
    args = parser.parse_args(argv)
    if args.new_client_key:
        public = write_client_key(args.new_client_key)
        print(
            f"dev_token: OIDC_CLIENT_KEY and OIDC_CLIENT_KEY_ID appended to {args.new_client_key}; public key:"
        )
        print(public)
        return 0
    if not args.persona:
        parser.error("a persona is required (or --new-client-key)")
    settings = OidcSettings()
    issuer = args.issuer or settings.issuer
    host = httpx2.URL(issuer).host
    if not loopback(host) and host != "host.docker.internal":
        print(f"dev_token: {issuer} is not a local issuer", file=sys.stderr)
        return 2
    print(token(issuer, args.persona, settings.audience, wait=args.wait))
    return 0


if __name__ == "__main__":
    sys.exit(main())
