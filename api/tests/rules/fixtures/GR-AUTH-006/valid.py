from app.core.auth import Principal


def owner(principal: Principal) -> str:
    return principal.subject
