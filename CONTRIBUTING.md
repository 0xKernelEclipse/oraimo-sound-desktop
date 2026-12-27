# Contributing to spacebuds

Contributions are welcome, especially device reports from owners of models
other than the SpaceBuds Neo+ and fixes backed by protocol captures or the
official app's behavior.

## Ground rules

- **Readback is authoritative.** A write is not complete until the value has
  been read back from the device. Do not add a UI path that assumes a write
  succeeded.
- **Keep the local boundary intact.** The server stays bound to `127.0.0.1`;
  do not add remote-listening modes, permissive CORS, or weaken Host, Origin,
  or JSON-content-type checks. Do not expose the panel through a tunnel or
  reverse proxy.
- **Do not loosen the CSP casually.** `script-src` allows only same-origin
  scripts plus the libpag requirements (`'wasm-unsafe-eval'` and
  `'unsafe-eval'`). Any new third-party script must be vendored locally and its
  license recorded; new inline script is not acceptable.
- **Keep the safety gates.** OTA confirmation, URL/extension allowlists,
  battery and TargetInfo checks, single-backup blocks, checksum verification,
  and the developer-console OTA opcode block must remain in force.
- **Write tests.** Hardware-free behavior belongs in `test_hardening.py` or
  `test_protocols.py`; browser/UI behavior belongs in `tests/ui_check.py`.
- **Do not add hardware assumptions.** Keep paths and transport behavior
  cross-platform and avoid requiring a real device for the default test suite.

## Development setup

Use Python 3.11 or newer (CI uses 3.12) and Node.js for the UI syntax check:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: . .venv/bin/activate
python -m pip install -c constraints.txt -e ".[dev]"
python -m playwright install chromium
```

`constraints.txt` pins the verified Windows `winrt-*` 3.2.1 packages used by
bleak; keep using `-c constraints.txt` on Windows when installing or resolving
dependencies.

## Running the checks

Run the same checks as CI before opening a pull request:

```bash
python test_hardening.py
python test_protocols.py
node --check ui/app.js
node --check ui/studio.js
node --check ui/icons.js
node --check ui/icons-fallback.js
python tests/ui_check.py
```

Notes:

- `test_protocols.py` includes a live request to `audio.oraimo.com` (OTA lookup
  and PAG download). It needs network access and can fail if the vendor endpoint
  changes or is down. Note that in the pull request if it fails for an external
  reason.
- `tests/ui_check.py` starts local HTTP servers on ephemeral loopback ports with
  a fake controller and drives headless Chromium. It should never touch real
  Bluetooth hardware or the live oraimo cloud.
- `test_device.py`, `test_api.py`, and `test_ui.py` require real hardware or a
  running server on port 8737 and are not part of CI.
- The `--screenshots DIR` flag on `tests/ui_check.py` writes screenshots of the
  exclusive-presets screen for Neo+ and SpaceBox, useful for UI review.

Optional lint:

```bash
ruff check .
```

## Hardware reports

If you own a model that is not the SpaceBuds Neo+ (especially a SpaceBox or
another Bluetrum model), a report is valuable even without a code change:

1. Run `oraimo-cli doctor` and `oraimo-cli device` while connected, and include
   the output (redact the Bluetooth MAC if you prefer).
2. Describe which screen or action failed, the displayed error, and whether
   the official phone app behaves the same way.
3. For protocol issues, include the relevant Developer Mode packet log or
   `oraimo-cli dev packets` output.
4. Do not run a live firmware flash just to test a report. Firmware updates are
   at your own risk and are not required for diagnostics.

## Changing the catalog or UI assets

- `catalog.py` entries and `ui/assets/` artwork are derived from the official
  oraimo Sound APK. When adding a product, include its device type, product ID,
  chip family, OTA type number, colour variants, and the source of the artwork.
- Asset provenance must be updated in `PROVENANCE.md` if you add third-party
  files or newly derived artwork. Do not add assets whose license is unknown.
- `tests/ui_check.py` and `test_protocols.py` verify asset existence and catalog
  invariants; keep them passing.

## Adding or changing API routes

- Add validation in `server.Handler` before calling the controller. Reject
  non-JSON types, booleans-as-integers, out-of-range values, and oversized
  bodies consistently with existing routes (see `_curve`, `_int`, and the POST
  dispatch block).
- Add a regression test in `test_hardening.py` that exercises the route through
  the real `Handler` where practical, including rejected inputs.
- Keep responses JSON and errors free of tracebacks or filesystem paths.
- Update `README.md` and `docs/AUDIT.md` when behavior or a security-relevant
  decision changes.

## Adding files and licensing

- Code and documentation are contributed under the MIT License (`LICENSE`).
- Do not commit local runtime state (`custom_eq.json`, `settings.json`,
  `themes.json`, `profiles.json`, `hooks.json`, `variants.json`), `.cache/`,
  logs, exported files, or `RealApp/`. They are covered by `.gitignore`.
- Vendored libraries must include their license text and an entry in
  `PROVENANCE.md`.
- oraimo-derived artwork remains outside the MIT License; document any new
  source material accordingly.

## Pull requests

- Keep changes focused and explain the problem, the approach, and how it was
  verified.
- Include raw test output or a summary of the checks you ran, plus the hardware
  model and firmware version if the change was tested on a device.
- UI changes should include a screenshot or a note about what
  `tests/ui_check.py` verifies.
- Do not include personal data, device MAC addresses, serial numbers, or
  captured credentials in commits, screenshots, or logs.
