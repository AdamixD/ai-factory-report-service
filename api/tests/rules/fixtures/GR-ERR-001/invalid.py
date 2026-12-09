def load() -> None:
    try:
        open("x")  # noqa: S110
    except Exception:  # noqa
        pass
