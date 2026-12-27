# spacebuds

Local web control panel, command-line client, and desktop companion for oraimo
Bluetooth audio devices. The project speaks the same device protocols as the
oraimo Sound Android app: JieLi RCSP for SpaceBuds Neo+ and other JieLi models,
and Bluetrum AB Mate for the BT family, over classic Bluetooth SPP/RFCOMM.
BLE advertisements are decoded for product, MAC, and colour discovery.

Every control verifies its result by reading state back from the device. The
UI never displays a value that was not just reported by the hardware.

`spacebuds` is an unofficial community project. It is not affiliated with,
sponsored by, or endorsed by oraimo or Transsion. See
[Provenance](#license-and-provenance) for the status of app-derived artwork.

![Control panel preview](preview.png)

## Release status

- Version 1.0.0, Python 3.11+ (tested on 3.12.10).
- Automated verification covers 141 hardware-free hardening tests, 14 protocol
  and transport tests, `node --check` on the UI scripts, and a headless Chromium
  UI check (`tests/ui_check.py`). CI runs all of them on every push and pull
  request.
- **Hardware verification is community-driven.** The project was developed
  around the SpaceBuds Neo+ (device type 3231) and the protocol information in
  the official app. Speaker models, Bluetrum models, and wired hardware paths
  need reports from users who own those devices.
- **Firmware flashing is safety-gated but not live-tested in this repository.**
  It is covered by scripted-transport tests only. Review the safety gates and
  use the official app if you are unsure.
- Remaining engineering and licensing caveats are documented in
  [`docs/AUDIT.md`](docs/AUDIT.md).

## Features

| Area | What it provides |
| --- | --- |
| Device setup | Automatic serial/SPP port detection, BLE beacon discovery, product and colour variant selection, reconnect and unbind |
| Audio controls | Noise control (off / ANC / transparency), Game mode, Sound360 spatial audio, Find device, dual-device connection, Bluetooth name |
| Equalizer | Native device presets, up to five custom curves **per physical device**, mode 7 Hidden/Tahsan preset where supported, and Exclusive SpaceBox presets on every device |
| Touch controls | Per-ear gesture modes (None / Music / Volume) and per-gesture action mapping, verified by readback |
| Firmware | Cloud update check, release details, PAG animation preview, and confirmed OTA updates with preflight safety gates, progress, and cancellation rules |
| Studio | Themes with share codes and import/export, smart profiles, WHEN/IF/THEN hooks, settings, and developer tools |
| Developer tools | Live packet inspector, diagnostics JSON, battery drain/imbalance summary, raw command console with OTA opcodes blocked |
| CLI | `oraimo-cli`, a loopback-only client for every server feature; does not open the serial port directly |
| Tray companion | Optional system tray icon and global hotkeys for ANC cycle, Game toggle, and opening the panel |

### Exclusive SpaceBox presets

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

### Equalizer and custom curves

The firmware uses a 10-band curve; the custom editor exposes 7 bands and keeps
bands 7–9 at zero, matching the official app. Mode 6 is the single custom slot
on the device, so the panel stores named curves locally and pushes the selected
curve to that slot:

- Custom curves are scoped per device using `MAC_DEVICE_TYPE` (or
  `dt_DEVICE_TYPE` before a MAC is known), so two units of the same model do not
  share presets. See [`docs/AUDIT.md`](docs/AUDIT.md#per-device-custom-eq-storage).
- `custom_eq.json` uses a versioned v2 format. Legacy single-device files are
  read into the default bucket and rewritten as v2 on the next save.
- Mode 8 (Game) is accepted by the API, profiles, and CLI. It is only valid
  natively on models whose catalog presets include mode 8.
- Mode 7 is the Tahsan/Hidden preset for supported models. Some firmware reads
  back zeros for mode 7; that is expected behavior.

### UI resilience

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
  link to the project's GitHub issues at
  `https://github.com/0xKernelEclipse/spacebuds`.

## Installation

### Requirements

- Python 3.11 or newer.
- `pyserial==3.5` and `bleak==3.0.2`.
- On Windows, the `winrt-*` packages are pinned to the 3.2.1 line through
  `constraints.txt`. Without the constraint, pip can resolve the unverified
  winrt 4.x line for bleak.
- Optional tray dependencies: `pystray`, `pillow`, `keyboard`.

### From a source checkout

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: . .venv/bin/activate
python -m pip install -r requirements.txt -c constraints.txt
python server.py
```

On Windows you can also use `run.bat` or `run.bat COM4`. Pass a serial port to
override auto-detection:

```bash
python server.py COM4
python server.py /dev/rfcomm0 --no-open
```

### Installed package (wheel or editable)

The project packages all Python modules and the `ui/` assets. Install it to get
the `oraimo-sound`, `oraimo-cli`, and `oraimo-tray` entry points:

```bash
python -m pip install -c constraints.txt .
oraimo-sound
oraimo-cli --version
```

For development, install in editable mode with the test extras:

```bash
python -m pip install -c constraints.txt -e ".[dev]"
python -m playwright install chromium
```

To build a wheel explicitly:

```bash
python -m pip wheel . --no-deps -w dist
python -m pip install -c constraints.txt dist/oraimo_sound-1.0.0-py3-none-any.whl
```

The wheel contains the ten Python modules and the `ui/` package data (HTML, CSS,
JS, vendored libpag, icons, and product artwork). It does not contain local
state files, caches, logs, or the `RealApp/` directory.

### Optional tray companion

```bash
python -m pip install -c constraints.txt ".[tray]"
oraimo-tray
```

`oraimo-tray` reads shortcuts from `settings.json` and talks to the running
server on `http://127.0.0.1:<SPACEBUDS_WEB_PORT or 8737>`. The tray is useful
only while the server is running; it also provides Open panel, Cycle ANC mode,
Toggle Game mode, and Quit.

## Running the server

`oraimo-sound` (or `python server.py`) starts a loopback-only HTTP server and
opens the panel in an app window:

```bash
oraimo-sound [PORT] [--web-port N] [--no-open]
oraimo-cli serve [PORT] [--web-port N] [--no-open]
```

- Default address: `http://127.0.0.1:8737/`.
- `PORT` is a serial port such as `COM4`; omitted means auto-detect.
- `--web-port` overrides the HTTP port, as does `SPACEBUDS_WEB_PORT`.
- `--no-open` suppresses the automatic browser/app window.
- On Windows the window opens as an Edge app window; on macOS/Linux an installed
  Chromium-family browser is used if available, otherwise the default browser.

### Data and cache locations

`runtime_paths.py` chooses state locations so upgrades do not overwrite user
settings:

| Layout | Data directory | Cache directory |
| --- | --- | --- |
| Source checkout (`pyproject.toml` beside the modules) | project folder | `<project>/.cache` |
| Installed wheel — Windows | `%APPDATA%\oraimo-sound` | `<data dir>\cache` |
| Installed wheel — macOS | `~/Library/Application Support/oraimo-sound` | `<data dir>/cache` |
| Installed wheel — Linux | `$XDG_CONFIG_HOME/oraimo-sound` or `~/.config/oraimo-sound` | `<data dir>/cache` |

Overrides:

- `SPACEBUDS_DATA_DIR` — writable state directory (`settings.json`,
  `themes.json`, `profiles.json`, `hooks.json`, `custom_eq.json`,
  `variants.json`).
- `SPACEBUDS_CACHE_DIR` — cache directory for OTA files and PAG animations.

Environment variables are read at process start. Back up the data directory
before upgrading or moving between source and installed layouts.

## Command-line client: `oraimo-cli`

`oraimo-cli` is a thin loopback-only HTTP client. It never opens a serial port
and never touches device state directly; every command goes through the running
server, so the server's validation, OTA safety gates, and readback checks remain
the single authority.

```bash
oraimo-cli serve --no-open          # start the control server in the foreground
oraimo-cli status                   # connection, battery, ANC, Game, Sound360
oraimo-cli doctor                   # server reachability, security headers, device state
oraimo-cli ports --scan             # serial ports and BLE beacons
oraimo-cli catalog --chip JL        # search the built-in catalog
oraimo-cli anc noise                # off | noise | transparency | 0 | 1 | 2
oraimo-cli game toggle              # on | off | toggle (omit to show)
oraimo-cli eq set 6 3 2 1 0 0 -1 -2 0 0 0
oraimo-cli settings set --hooks on --poll-ms 6000
oraimo-cli firmware check
oraimo-cli firmware update --confirm-version 1.2.4 --yes
oraimo-cli dev packets --since 100
oraimo-cli --json state             # raw JSON for any command
```

Commands:

```text
status, state, doctor, ports, catalog, device, eq, anc, game, space, find,
dual, name, variant, connect, unbind, keys, profiles, themes, settings, hooks,
firmware, dev, serve
```

Run `oraimo-cli <command> --help` for exact options.

- **Target selection:** `--url http://127.0.0.1:8737` (or
  `127.0.0.1:<port>` / `localhost:<port>`), `ORAIMO_URL`, or
  `SPACEBUDS_WEB_PORT`. The URL must be plain `http://` to a bare loopback
  origin — no credentials, paths, queries, or remote hosts. Anything else is
  rejected before a socket is opened.
- **Global flags:** `--url`, `--json`, `--yes`/`-y`, and `--timeout` (1–120 s)
  may appear before or after the subcommand.
- **Request shape:** every request carries an explicit loopback `Host:
  host:port`; `POST` sends compact JSON with `Content-Type: application/json`
  and a matching `Origin`; `GET` sends neither `Content-Type` nor `Origin`.
- **Response handling:** non-JSON HTTP errors (for example an HTML 500 page)
  become `HTTP <status>: non-JSON response from server`; response bodies are
  never echoed. Responses are capped at 8 MiB.
- **Confirmation:** `unbind`, `eq delete`, `profiles delete`, `themes delete`,
  `hooks run/delete/clear-logs`, `dev command`, and `dev clear` prompt `[y/N]`
  on a terminal. Non-interactive runs need `--yes` or fail before any HTTP
  request is sent.
- **Firmware updates are double-gated:** `firmware update` requires `--yes`
  **and** `--confirm-version X`. The CLI re-runs
  `/api/firmware/check?refresh=1` and refuses without POSTing unless the check
  reports `ok`, `has_update`, `latest_version == X`, `ota_safe`, and
  `battery_ok`. Only then does it POST `/api/firmware/update
  {"confirmed": true}`.

## Security boundary

The HTTP API and UI listen only on `127.0.0.1`. On top of that:

- **Strict `Host` allowlist:** only `127.0.0.1:<port>` or `localhost:<port>`
  for the actual listening port. Other hosts, including DNS-rebinding names,
  receive `403`.
- **Strict `Origin` allowlist on `POST`:** same loopback origins only. A
  foreign `Origin` is rejected.
- **JSON only on `POST`:** `Content-Type: application/json` is required.
- **Bodies are drained before rejection** (up to 64 KiB) so Windows clients see
  a clean HTTP response instead of a connection reset.
- **Request body cap:** 1 MiB (`MAX_BODY_BYTES`); oversized bodies are treated
  as empty and rejected by route validation.
- **Security headers on every response,** including rejected requests:
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, and a `Content-Security-Policy`.
  `Server` is `oraimo-sound` with the Python version suppressed; sockets time
  out after 30 seconds.
- **Content-Security-Policy:**

  ```text
  default-src 'self'; script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval';
  style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
  media-src 'self' blob:; font-src 'self' data:; connect-src 'self';
  object-src 'none'; base-uri 'none'; frame-ancestors 'none';
  form-action 'self'; worker-src 'self' blob:
  ```

  `'wasm-unsafe-eval'` and `'unsafe-eval'` are required by the vendored libpag
  runtime (WebAssembly plus Emscripten/embind `new Function` dispatch);
  `'unsafe-inline'` is required for dynamically set style attributes. Script
  elements remain restricted to same-origin files. The policy is exercised
  end-to-end by `tests/ui_check.py`; see
  [`docs/AUDIT.md`](docs/AUDIT.md#content-security-policy) for the residual-risk
  assessment.

There is deliberately no remote authentication because the server is
single-user and bound to loopback. **Do not expose it through a reverse proxy,
tunnel, or port forward.** The device link is also exclusive: close the panel
before using the official phone app.

### Firmware and OTA safety gates

- Explicit user confirmation (`confirmed: true`) before starting.
- HTTPS-only `audio.oraimo.com` allowlist, including redirect destinations.
- Firmware extension must match chip family (`JL` `.ufw`; `BT` `.fot`/`.bin`).
- `Content-Length` check, size bounds, atomic cache write, and SHA-256
  verification.
- Battery must be strictly above 20%; TWS models require both buds connected
  (headsets/speakers use the non-TWS bypass list).
- Single-backup JieLi devices are hard-blocked to prevent bricks.
- No-cancel device phases reject cancellation; cancellation is allowed only
  where the firmware supports it.
- The developer raw command console blocks OTA opcodes and payloads over 256
  bytes.

These gates are implemented and covered by scripted tests, not by a live flash
against every model.

## How it talks

The earbuds expose **classic Bluetooth SPP** (UUID `00001101-...`), not BLE.
Windows binds it to a COM port; Linux uses `/dev/rfcomm*` or native
`AF_BLUETOOTH`/`BTPROTO_RFCOMM` sockets; macOS uses `/dev/cu.*`. JieLi RCSP
frames use:

```text
FE DC BA | flags | opcode | len_hi len_lo | data | EF
```

Session start uses a fixed handshake with no crypto: a reset frame, then a
17-byte seed (`0x01` + 16 zero bytes), then the device answers. Bluetrum
devices use AB Mate command framing with fragment reassembly. BLE
advertisements on company IDs `0x0942`, `0x0301`, `0x4301`, and `0x05D6` are
decoded for product ID, classic MAC, and colour index.

Framing, attribute layouts, and custom command shapes were implemented from the
shipped oraimo Sound APK (version 1.3.3) and device exploration; they are not
from a public specification. The catalog contains 66 products: 34 JieLi
entries and 32 Bluetrum entries, including 8 speaker models.

## Project layout

- `server.py` — HTTP API, static UI server, single serial connection behind a
  lock, Host/Origin/JSON checks, security headers, CSP, controller.
- `runtime_paths.py` — source-checkout versus installed-wheel data and cache
  paths, environment overrides.
- `cli.py` — `oraimo-cli` loopback HTTP client.
- `transport.py` — cross-platform SPP/RFCOMM serial and BLE discovery layer.
- `jl_rcsp.py` — JieLi RCSP protocol client.
- `bluetrum_abmate.py` — Bluetrum AB Mate protocol client.
- `catalog.py` — 66-product catalog, variants, presets, BLE beacon decoder.
- `studio.py` — themes, settings, profiles, hook engine, packet log, battery
  tracker.
- `ota.py` — cloud firmware checks, PAG manifest/download, OTA safety gates,
  job manager.
- `tray.py` — optional tray icon and global hotkeys.
- `ui/` — control panel (`index.html`, `app.js`, `studio.js`, `app.css`),
  `icons-fallback.js` and `icons.js`, `assets/` artwork, and `vendor/` libpag.
- `tests/ui_check.py` — headless Chromium UI regression check with a fake
  controller.
- `test_hardening.py`, `test_protocols.py` — hardware-free regression suites.
- `test_device.py`, `test_api.py`, `test_ui.py` — manual hardware / live-server
  checks, not run in CI.
- `probe_*.py` — protocol exploration scripts kept as documentation of how
  command shapes were identified.
- `docs/AUDIT.md` — audit findings, accepted behavior, and known limitations.
- `LICENSE`, `PROVENANCE.md`, `licenses/Apache-2.0.txt` — licensing and
  third-party notices.
- `CONTRIBUTING.md`, `SECURITY.md` — contribution and vulnerability reporting
  guidance.

## Verification

Hardware-free suites:

```bash
python test_protocols.py
python test_hardening.py
node --check ui/app.js
node --check ui/studio.js
node --check ui/icons.js
node --check ui/icons-fallback.js
python tests/ui_check.py
```

- `test_hardening.py`: 141 tests covering stores, API validation, security
  headers and CSP, CLI boundary and confirmation gating, runtime paths,
  per-device custom EQ, profile validation, OTA parsing, tray config, and UI
  static invariants.
- `test_protocols.py`: 14 tests covering catalog assets and BLE decoding,
  Bluetrum fragment/state parsing, JieLi OTA and dual-device paths, OTA safety
  gates, and transport enumeration. It includes a live check against
  `audio.oraimo.com` (OTA lookup and PAG download), so it needs network access
  and can fail if the vendor endpoint is unavailable.
- `tests/ui_check.py`: serves the real `ui/` tree through `server.Handler` with
  a fake controller for a SpaceBuds Neo+ (3231), FreePods 3C (104), SpaceBox
  (300), and SpaceBox (3001). It verifies the Exclusive section, banner, click
  request bodies, highlighting, full icon loading, blocked-`icons.js` fallback,
  CSP delivery, libpag initialization under the CSP, and zero page or console
  errors. Requires `pip install playwright` and
  `python -m playwright install chromium`.

Manual hardware checks (not part of CI):

```bash
python test_device.py   # requires the earbuds and an exclusive serial port
python test_api.py      # requires a running server on port 8737
python test_ui.py       # requires Playwright and a running server
```

`test_device.py` prints a PASS/FAIL line per write and restores ANC, Game mode,
spatial audio, EQ mode, and the key mapping when it finishes.

CI (`.github/workflows/ci.yml`) runs on Ubuntu with Python 3.12 and Node.js
22: installs the package and Playwright Chromium, runs both Python suites,
`node --check` on all four UI scripts, runs `tests/ui_check.py`, and verifies
the built wheel contents.

## Limitations

The full list is in [`docs/AUDIT.md`](docs/AUDIT.md). The most important ones:

- **Asset licensing is unresolved.** Product artwork, icons, and catalog data
  derived from the oraimo Sound APK are not covered by the MIT License, and
  redistribution permission has not been established. See
  [`PROVENANCE.md`](PROVENANCE.md).
- **Hardware coverage is incomplete.** Only real users can validate other
  models, speaker native modes, and firmware behavior on their hardware.
- **Firmware flashing has not been live-tested here.** Use the official app if
  you need guaranteed recovery.
- **The custom EQ editor exposes 7 of 10 bands** and keeps bands 7–9 at zero.
- **The serial port is exclusive.** The official app cannot connect while the
  panel holds the device.
- **Cloud services are external.** Update checks and PAG downloads depend on
  `audio.oraimo.com` and its terms.
- **Unrecognized devices fall back to SpaceBuds Neo+ metadata** until a product
  match is found; see [`docs/AUDIT.md`](docs/AUDIT.md).

## License and provenance

Original source code and documentation are released under the MIT License; see
[`LICENSE`](LICENSE). The MIT License does not cover oraimo app-derived artwork
or the vendored libpag files. libpag is licensed under Apache-2.0; its license
text is shipped in `licenses/Apache-2.0.txt` and
`ui/vendor/libpag.LICENSE.txt`. Full details, including the unresolved
redistribution status of oraimo artwork, are in [`PROVENANCE.md`](PROVENANCE.md).

Contributions are welcome; read [`CONTRIBUTING.md`](CONTRIBUTING.md) first.
Report security issues according to [`SECURITY.md`](SECURITY.md).
