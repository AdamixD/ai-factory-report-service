import msal

from app.core.auth import Principal


def owner(claims: dict[str, str]) -> str:
    return claims["oid"]


app = msal.ConfidentialClientApplication("client")
__all__ = ["Principal", "app", "owner"]
