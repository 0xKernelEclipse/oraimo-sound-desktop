"""Centralized Semantic Versioning (SemVer) definitions for Oraimo Sound Desktop (oraimo-sound).

Version format: MAJOR.MINOR.PATCH
  - MAJOR (proud releases): major milestones, substantial architecture changes,
    or breaking changes.
  - MINOR (sub-proud releases): meaningful new features or substantial
    backward-compatible improvements. Resets PATCH to 0.
  - PATCH (small / shame releases): bug fixes, minor polish, performance tweaks,
    or documentation fixes. Reset only when MINOR or MAJOR changes.

Trailing zeros are significant numeric components (for example, `1.2.340` and
`1.2.34` are distinct versions) and are never stripped.
"""

from __future__ import annotations

import re

__version__ = "1.1.0"
APK_COMPAT_VERSION = "1.3.3"

# Strict SemVer core: non-negative integers without leading zeros.
# Trailing zeros (e.g. 1.2.340) are valid and preserved verbatim.
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def parse_semver(value: str) -> tuple[int, int, int]:
    """Parse a strict MAJOR.MINOR.PATCH string into three integer components.

    Raises ValueError on invalid input (including missing components, prefixes
    like ``v``, pre-release suffixes, or leading zeros).
    """
    if not isinstance(value, str):
        raise ValueError(f"SemVer must be a string, got {type(value).__name__}")
    match = SEMVER_RE.match(value)
    if match is None:
        raise ValueError(f"Invalid SemVer {value!r}; expected strict MAJOR.MINOR.PATCH")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def validate_semver(value: str) -> str:
    """Validate strict MAJOR.MINOR.PATCH format and return the exact string unchanged."""
    parse_semver(value)
    return value


def format_semver(major: int, minor: int, patch: int) -> str:
    """Format three non-negative integers as a canonical MAJOR.MINOR.PATCH string."""
    for name, comp in (("major", major), ("minor", minor), ("patch", patch)):
        if isinstance(comp, bool) or not isinstance(comp, int) or comp < 0:
            raise ValueError(f"{name} must be a non-negative integer, got {comp!r}")
    return f"{major}.{minor}.{patch}"


def compare_semver(left: str, right: str) -> int:
    """Compare two strict SemVer strings numerically (-1, 0, or 1)."""
    a = parse_semver(left)
    b = parse_semver(right)
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def minor_line(value: str | None = None) -> str:
    """Return the MAJOR.MINOR.x support line string (e.g. '1.1.x')."""
    major, minor, _ = parse_semver(__version__ if value is None else value)
    return f"{major}.{minor}.x"


def release_tag(value: str | None = None) -> str:
    """Return the GitHub release tag for a version (e.g. 'v1.1.0')."""
    ver = validate_semver(__version__ if value is None else value)
    return f"v{ver}"
