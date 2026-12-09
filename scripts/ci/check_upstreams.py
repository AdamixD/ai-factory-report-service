#!/usr/bin/env python3
"""Check the list of upstreams `contracts/upstreams.yaml` (CI `Contract`; ADR-0049, GR-AUTH-002, GR-AUTH-007, GR-AUTH-008).

The list names every system the backend calls, its authentication mode and the NAMES of its
variables. It is validated against the managed schema `.factory/schemas/upstreams.schema.json`
by the pinned `check-jsonschema` (through `uvx`; `AF_JSONSCHEMA_VALIDATOR` overrides the
command for tests). The schema refuses:
- `basic` or `api-key` on an upstream with `in-idp: true` (GR-AUTH-002);
- `basic` without the username and password variables, `api-key` without its header and key
  variable;
- an API key in a query parameter without a reason (it reaches proxy logs);
- an OIDC upstream (`oidc-delegated`, `oidc-client-credentials`) outside the identity provider or
  without its `audience` (GR-AUTH-007), or with `secrets`: the service's one client authenticates
  with `private_key_jwt`, never a client secret (GR-AUTH-008);
- a secret given as a value instead of an upper-case variable name.

A product without the file passes (it calls no other system). Shared by every backend stack.

Usage: check_upstreams.py [root] [--schema PATH]
Exit code 0 = ok, 1 = errors. Standard library only; the validator runs through uvx.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

LIST = "contracts/upstreams.yaml"
SCHEMA = ".factory/schemas/upstreams.schema.json"
VALIDATOR = "uvx --from check-jsonschema==0.39.0 check-jsonschema"


def check(root: Path, schema: str) -> list[str]:
    path = root / LIST
    if not path.is_file():
        return []
    if not (root / schema).is_file():
        return [f"{schema} is missing – it is managed by ai-factory-core (factory init / sync)"]
    command = shlex.split(os.environ.get("AF_JSONSCHEMA_VALIDATOR", VALIDATOR))
    if shutil.which(command[0]) is None:
        return [f"{command[0]} not found – install uv (https://docs.astral.sh/uv/) to check {LIST}"]
    result = subprocess.run(
        [*command, "--schemafile", schema, LIST], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode == 0:
        return []
    output = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
    details = [line for line in output if not line.startswith("Schema validation errors")]
    hint = (
        "basic and api-key only with in-idp: false (GR-AUTH-002); secrets are variable NAMES; "
        "an api-key in a query needs a reason (ADR-0049)"
    )
    found = "\n".join(details)
    oidc = []
    if "'audience' is a required property" in found or "True was expected" in found:
        oidc.append("an OIDC upstream needs in-idp: true and its audience (GR-AUTH-007)")
    if "client-" in found or "['secrets']" in found:  # a client secret, or secrets on an OIDC entry
        oidc.append("an OIDC upstream holds no secrets: no client-id or client-secret (GR-AUTH-008)")
    hints = [hint, *oidc]
    return [f"{LIST}: {line}" for line in details[:20]] + [f"{LIST}: {line}" for line in hints]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--schema", default=SCHEMA, help=f"the schema, relative to root (default: {SCHEMA})")
    args = parser.parse_args(argv)
    errors = check(args.root.resolve(), args.schema)
    print(f"[{'FAIL' if errors else 'ok'}] Upstreams")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
