def parse(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise RuntimeError("not a number")
