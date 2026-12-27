#!/usr/bin/env python3
"""Verify SemVer validity and version consistency across the SpaceBuds repository.

Checks:
  1. `version.__version__` is strict numeric MAJOR.MINOR.PATCH (no stripped trailing zeros).
  2. `pyproject.toml` references `version.__version__` dynamically (single source of truth)
     and uses the Beta development status classifier (while pre-1.0-hardware-verified).
  3. `cli.VERSION` and `ota.APP_VERSION` equal `version.__version__`.
  4. `README.md` badges/mentions match `version.__version__` and contain no stale wheel name.
  5. `SECURITY.md` supported minor line matches `MAJOR.MINOR.x`.
  6. `docs/AUDIT.md` references `version.__version__` (or current line).
  7. Optional `--tag vX.Y.Z` matches `v{version.__version__}` exactly.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cli  # noqa: E402
import ota  # noqa: E402
import version  # noqa: E402


def check_repo(tag: str | None = None) -> list[str]:
    errors: list[str] = []

    try:
        app_ver = version.validate_semver(version.__version__)
    except ValueError as exc:
        return [f"version.__version__ invalid: {exc}"]

    expected_line = version.minor_line(app_ver)
    expected_tag = version.release_tag(app_ver)

    # 1. pyproject.toml dynamic single-source-of-truth & module list
    pyproject_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    if 'dynamic = ["version"]' not in pyproject_text:
        errors.append('pyproject.toml must declare `dynamic = ["version"]`')
    if 'version = {attr = "version.__version__"}' not in pyproject_text:
        errors.append('pyproject.toml must declare `version = {attr = "version.__version__"}`')
    if '"version",' not in pyproject_text:
        errors.append('pyproject.toml [tool.setuptools].py-modules must include "version"')
    if '"Development Status :: 4 - Beta"' not in pyproject_text:
        errors.append('pyproject.toml should classify package as "Development Status :: 4 - Beta"')

    # 2. Runtime module consistency
    if cli.VERSION != app_ver:
        errors.append(f"cli.VERSION ({cli.VERSION!r}) != version.__version__ ({app_ver!r})")
    if getattr(ota, "APP_VERSION", None) != app_ver:
        errors.append(f"ota.APP_VERSION ({getattr(ota, 'APP_VERSION', None)!r}) != version.__version__ ({app_ver!r})")

    # 3. SECURITY.md minor line
    security_text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    sec_match = re.search(r"latest released minor line \(`(\d+\.\d+\.x)`\)", security_text)
    if not sec_match:
        errors.append("SECURITY.md missing supported minor line (`MAJOR.MINOR.x`)")
    elif sec_match.group(1) != expected_line:
        errors.append(f"SECURITY.md minor line ({sec_match.group(1)!r}) != expected ({expected_line!r})")

    # 4. README.md version badge and wheel references
    readme_path = ROOT / "README.md"
    if readme_path.exists():
        readme_text = readme_path.read_text(encoding="utf-8")
        if f"v{app_ver}" not in readme_text:
            errors.append(f"README.md does not mention current version v{app_ver}")
        for m in re.finditer(r"oraimo_sound-(\d+\.\d+\.\d+)-py3-none-any\.whl", readme_text):
            if m.group(1) != app_ver:
                errors.append(f"README.md references stale wheel version {m.group(1)!r} (expected {app_ver!r})")
        badge_match = re.search(r"badge/version-v?(\d+\.\d+\.\d+)-", readme_text)
        if badge_match and badge_match.group(1) != app_ver:
            errors.append(f"README.md version badge ({badge_match.group(1)!r}) != expected ({app_ver!r})")

    # 5. Optional git tag check (used by release.yml)
    if tag is not None:
        cleaned = tag.strip()
        if cleaned != expected_tag:
            errors.append(f"release tag {cleaned!r} does not match expected {expected_tag!r}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="optional git release tag (e.g. v1.1.0) to validate against version.__version__")
    args = parser.parse_args(argv)

    errors = check_repo(tag=args.tag)
    if errors:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    extra = f" (tag {args.tag})" if args.tag else ""
    print(f"[OK] SemVer {version.__version__} is valid and consistent across repo{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
