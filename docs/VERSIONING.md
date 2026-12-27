# Versioning Strategy (SemVer)

Oraimo Sound Desktop (`OSD`, package `oraimo-sound`) uses strict numeric Semantic Versioning in the format:

```text
MAJOR.MINOR.PATCH
```

## Release levels

| Component | Name | When to increment | Reset rule |
| --- | --- | --- | --- |
| `MAJOR` | **Proud release** | Major milestone, substantial architectural overhaul, major new capability set, or breaking change | Resets `MINOR` and `PATCH` to `0` |
| `MINOR` | **Sub-proud release** | Meaningful new features or substantial improvements that remain backward compatible | Resets `PATCH` to `0` |
| `PATCH` | **Small / shame release** | Bug fixes, UI polish, small performance adjustments, documentation fixes, or other non-breaking maintenance | Reset only when `MINOR` or `MAJOR` increments |

Examples:
- `1.0.0` → Initial baseline release
- `1.0.1` → Small bug fix
- `1.0.2` → Another small fix or polish
- `1.1.0` → Meaningful backward-compatible feature release (for example, high-verbosity OTA debug auditing, experimental warning modal, release workflow)
- `1.1.1` → Small fix on the `1.1.x` line
- `1.2.0` → Next feature milestone
- `2.0.0` → Major project milestone or breaking change

## Rules

1. **Numeric components only.** Valid versions match `^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$`.
2. **Never strip trailing zeros.** `1.2.340` and `1.2.34` are distinct versions (`(1, 2, 340)` vs `(1, 2, 34)`).
3. **Single source of truth.** Edit `__version__` only in [`version.py`](../version.py).
   - `pyproject.toml` reads `version.__version__` dynamically via `[tool.setuptools.dynamic]`.
   - `cli.py` (`oraimo-cli --version`, HTTP `User-Agent`) imports `version.__version__`.
   - `ota.py` (cloud `User-Agent`, OTA audit log metadata) imports `version.__version__`.
   - `server.py` exposes `GET /api/version`; the About screen updates from it.
   - `APK_COMPAT_VERSION` (`1.3.3`) tracks the decompiled oraimo Sound APK protocol version separately from the SpaceBuds app version.
4. **Never bump arbitrarily.** Pick `MAJOR`, `MINOR`, or `PATCH` based on the actual scope of changes.
5. **Automated consistency check.** Run before tagging or merging:

```bash
python -X utf8 scripts/check_version.py
python -X utf8 scripts/check_version.py --tag v1.1.0
```

## Cutting a GitHub Release

1. Update `__version__` in `version.py`.
2. Update the supported minor line in `SECURITY.md` (if `MAJOR` or `MINOR` changed), `docs/AUDIT.md`, and the version badge/wheel example in `README.md`.
3. Run `python -X utf8 scripts/check_version.py` and the test suites.
4. Commit the changes and create a matching annotated tag (`git tag -a vX.Y.Z -m "vX.Y.Z"`).
5. Push the branch and tag; `.github/workflows/release.yml` validates the tag, runs all checks, builds the wheel and sdist, generates `SHA256SUMS.txt`, and publishes a GitHub Release (marked pre-release while in Beta).
