"""Clients of upstreams: one package per entry of `contracts/upstreams.yaml` (ADR-0049).

Each client gets its `httpx2.Client` from `app.core.upstream.client(<name>)`; nothing else in
the application imports httpx2 (GR-AUTH-001).
"""
