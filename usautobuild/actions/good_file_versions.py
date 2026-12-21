from typing import Optional

FIRST_VERSION = "0.1.0"


def get_latest_version(versions: list[str]) -> Optional[str]:
    latest = None
    latest_key = None
    for version in versions:
        key = parse_version(version)
        if key is None:
            continue
        if latest_key is None or key > latest_key:
            latest = version
            latest_key = key
    return latest


def get_next_version(latest: Optional[str]) -> str:
    if latest is None:
        return FIRST_VERSION

    key = parse_version(latest)
    assert key is not None
    major, minor, _ = key
    return f"{major}.{minor + 1}.0"


def parse_version(version: str) -> Optional[tuple[int, int, int]]:
    parts = version.split(".")
    if len(parts) != 3:
        return None
    for part in parts:
        if not part.isdigit():
            return None
    return int(parts[0]), int(parts[1]), int(parts[2])
