def parse(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise RuntimeError("not a number") from exc
