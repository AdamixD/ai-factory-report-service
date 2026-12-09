from app.core import upstream
from app.core.auth import Principal


def report(principal: Principal, number: int) -> object:
    with upstream.client("reports", on_behalf_of=principal) as client:
        return client.get(f"/reports/{number}").json()


__all__ = ["report"]
