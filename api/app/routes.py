"""The API's routers. Every domain router is included in `v1`, which requires a principal.

Every operation also declares the role it needs, deny by default (GR-AUTH-004):
`@router.get("", dependencies=[require_role("Item.Reader")])` with
`from app.core.auth import require_role`; per-object rules go to `app/authz.py`.
Add a domain: `from app.<domain>.router import router as <domain>` and
`v1.include_router(<domain>)`. Paths, schemas and statuses follow `contracts/openapi.yaml`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.bills_of_materials.router import router as bills_of_materials
from app.core.auth import current_principal
from app.core.rate_limit import rate_limit
from app.recipe_cards.router import router as recipe_cards
from app.reports.router import router as reports

# Every /v1 call needs a principal and counts against its request limit (NFR-02).
v1 = APIRouter(prefix="/v1", dependencies=[Depends(current_principal), Depends(rate_limit)])
v1.include_router(recipe_cards)
v1.include_router(bills_of_materials)
v1.include_router(reports)
