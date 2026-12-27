# Architecture and Internals

This document holds the deeper engineering details moved out of the top-level
[`README.md`](../README.md). For known limitations and accepted residual risks,
see [`docs/AUDIT.md`](AUDIT.md).

## Exclusive SpaceBox presets

Every device gets an **Exclusive** section with the six SpaceBox presets:
Movie, Music, News, Sport, Night, and Game, with a Tahsan-style banner. The
behavior differs by device class:

- **Speaker models** (`eq_style == "speaker"`: SpaceBox 300/3001/3002/3003,
  SpaceBox Active, SpaceBox Pro, SpaceBox Max, HomeBox) have these as native
  firmware EQ modes **1, 2, 3, 4, 5, and 8**. Tapping a tile writes that native
  mode. The six presets are removed from the main preset grid so they are not
  duplicated.
- **All other models** (earbuds and headsets) still see the same section, but
  the presets are applied by writing the preset's 10-band curve as Custom EQ
  (`POST /api/eq` with `{"mode": 6, "values": [...]}`). If the device reads
  back that curve, the matching exclusive tile is highlighted.

## Equalizer and custom curves

The firmware uses a 10-band curve; the custom editor exposes 7 bands and keeps
bands 7–9 at zero, matching the official app. Mode 6 is the single custom slot
on the device, so the panel stores named curves locally and pushes the selected
curve to that slot:

- Custom curves are scoped per device using `MAC_DEVICE_TYPE` (or
  `dt_DEVICE_TYPE` before a MAC is known), so two units of the same model do not
  share presets. See [`docs/AUDIT.md`](AUDIT.md#per-device-custom-eq-storage).
- `custom_eq.json` uses a versioned v2 format (`CustomEqStore.VERSION = 2`,
  independent from the app SemVer). Legacy single-device files are read into the
  default bucket and rewritten as v2 on the next save.
- Mode 8 (Game) is accepted by the API, profiles, and CLI. It is only valid
  natively on models whose catalog presets include mode 8.
- Mode 7 is the Tahsan/Hidden preset for supported models. Some firmware reads
  back zeros for mode 7; that is expected behavior.

## UI resilience

- **Icon fallback:** `ui/icons-fallback.js` loads before the full
  `ui/icons.js` and provides a minimal inline SVG icon set if the full file
  fails. The full file replaces it when it loads, and icon lookups are guarded
  so a missing icon cannot abort rendering. `tests/ui_check.py` verifies the
  fallback by blocking `icons.js` at the network layer.
- **PAG product animation:** the hero area uses the vendored libpag Web SDK
  when a product variant has a `.pag` asset and falls back to static artwork.
  Animations are fetched from the local server and cached under the cache
  directory.
- **Image resilience:** product images use blur-up loading, retry fallback
  sources on error, and fall back to an inline placeholder if all sources fail.
- **Milestone cards:** unfinished Studio areas show their milestone card and a
  link to `https://github.com/0xKernelEclipse/oraimo-sound-desktop`.

## Data, cache, and OTA audit log locations

`runtime_paths.py` selects writable locations so upgrades never overwrite user
state:

| Layout | Data directory | Cache directory |
| --- | --- | --- |
| Source checkout (`pyproject.toml` beside modules) | project folder | `<project>/.cache` |
| Installed wheel — Windows | `%APPDATA%\oraimo-sound` | `<data dir>\cache` |
| Installed wheel — macOS | `~/Library/Application Support/oraimo-sound` | `<data dir>/cache` |
| Installed wheel — Linux | `$XDG_CONFIG_HOME/oraimo-sound` or `~/.config/oraimo-sound` | `<data dir>/cache` |

Environment overrides (read at process start):
- `SPACEBUDS_DATA_DIR` — writable state directory (`settings.json`,
  `themes.json`, `profiles.json`, `hooks.json`, `custom_eq.json`,
  `variants.json`, and `ota_audit_logs/`).
- `SPACEBUDS_CACHE_DIR` — cache directory for downloaded firmware images and PAG
  animations.
- `SPACEBUDS_WEB_PORT` — overrides the default loopback HTTP port (`8737`).

## High-verbosity OTA debug audit logs

When a user acknowledges the experimental firmware confirmation dialog and
starts an update with **Flash with debug log**, `ota.OtaAuditLogger`
writes a structured JSON log under `<data dir>/ota_audit_logs/`:

- App metadata (`version.__version__`, `APK_COMPAT_VERSION`, issue link)
- Environment metadata (OS, release, architecture, Python version)
- Device identifiers (`ota_tn`, `chip`, `device_type`, `form_factor`, current FW)
- Cloud response, preflight safety checks, and battery snapshot
- HTTP download metadata (status, final URL, `Content-Length`, CRC32, SHA-256, timing)
- Every RCSP (`JL`) and AB Mate (`BT`) `TX`/`RX`/`NOTIFY` frame captured via
  `studio.PACKET_LOG` (monotonic millisecond timestamps, opcode, flags, length,
  CRC32, SHA-256 prefix, hex payload; large bulk block frames `0xE5`/`0xA2`
  record head + tail bytes plus hashes to keep logs shareable)
- Progress callbacks, cancellation events, exceptions, and full tracebacks

Logs are automatically sanitized (lower half of MAC addresses masked as
`XX:XX:XX`, user home directory replaced with `<USER_HOME>`), capped at 10,000
frame events (preserving all non-frame lifecycle/error events), pruned to the
latest 30 files, and downloadable via `GET /api/firmware/audit-log?id=<log_id>`
with strict filename/containment checks and `X-Content-Type-Options: nosniff`.

## Security boundary & CSP

The HTTP server binds strictly to `127.0.0.1` with:
- Host allowlist (`127.0.0.1:<port>` or `localhost:<port>`)
- Origin allowlist on `POST`
- `Content-Type: application/json` enforcement on `POST`
- Request body cap (`MAX_BODY_BYTES = 1 MiB`) and 64 KiB body draining before 4xx
- Security headers on every response: `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and CSP:

```text
default-src 'self'; script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval';
style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
media-src 'self' blob:; font-src 'self' data:; connect-src 'self';
object-src 'none'; base-uri 'none'; frame-ancestors 'none';
form-action 'self'; worker-src 'self' blob:
```

`'wasm-unsafe-eval'` and `'unsafe-eval'` are required by the vendored libpag
WebAssembly runtime. See [`docs/AUDIT.md`](AUDIT.md#content-security-policy) for
the residual-risk assessment.

## CLI internals (`oraimo-cli`)

- Target selection: `--url`, `ORAIMO_URL`, or `SPACEBUDS_WEB_PORT` (plain
  `http://` loopback origin only — no credentials, paths, queries, or remote hosts).
- Every request carries explicit `Host: host:port`; `POST` sends compact JSON
  with `Content-Type: application/json` and matching `Origin`.
- Non-JSON errors never echo response bodies; responses are capped at 8 MiB.
- Destructive commands prompt `[y/N]` (or require `--yes` non-interactively).
- `firmware update` requires both `--yes` and `--confirm-version X`, re-checks
  `/api/firmware/check?refresh=1`, and refuses without POSTing unless `ok`,
  `has_update`, `latest_version == X`, `ota_safe`, and `battery_ok` all pass.

## Project layout

- `version.py` — centralized SemVer constants and validators.
- `server.py` — loopback HTTP API, static UI server, controller, security headers/CSP.
- `runtime_paths.py` — cross-platform data and cache path resolution.
- `cli.py` — `oraimo-cli` loopback HTTP client.
- `transport.py` — cross-platform SPP/RFCOMM serial and BLE discovery.
- `jl_rcsp.py` — JieLi RCSP protocol client.
- `bluetrum_abmate.py` — Bluetrum AB Mate protocol client.
- `catalog.py` — 66-product catalog, variants, presets, BLE beacon decoder.
- `studio.py` — themes, settings, profiles, hook engine, packet log with listeners, battery tracker.
- `ota.py` — cloud firmware checks, PAG manifest/download, safety gates, `OtaAuditLogger`, `OtaJobManager`.
- `tray.py` — optional system tray icon and global hotkeys.
- `ui/` — control panel HTML/CSS/JS, icons + fallback, product artwork, vendored libpag.
- `scripts/check_version.py` — automated SemVer & repo consistency validator.
- `tests/ui_check.py` — headless Chromium UI regression check.
- `test_hardening.py`, `test_protocols.py` — hardware-free automated test suites.
- `test_device.py`, `test_api.py`, `test_ui.py` — manual hardware / live-server checks.
- `probe_*.py` — historical protocol exploration scripts.
