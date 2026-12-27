# Oraimo Sound Desktop (OSD)

**Your Oraimo devices. Beyond the official app.**

[![CI](https://github.com/0xKernelEclipse/oraimo-sound-desktop/actions/workflows/ci.yml/badge.svg)](https://github.com/0xKernelEclipse/oraimo-sound-desktop/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-v1.1.0-82e600?style=flat-square)
![Status](https://img.shields.io/badge/status-Beta-f5a623?style=flat-square)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)

> **Unofficial community project.** Not affiliated with, sponsored by, or endorsed by oraimo or Transsion. See [Known limitations and licensing](#known-limitations-and-licensing) for the redistribution status of app-derived artwork.

---

![Oraimo Sound Desktop control panel showing SpaceBuds Neo+, battery levels, and Noise Control](docs/screenshots/home-anc.png)

## What is Oraimo Sound Desktop?

oraimo ships its companion controls only as a mobile app. When you switch to a laptop or desktop, you lose ANC switching, custom EQ curves, Game Mode, Sound360, touch-gesture remapping, and firmware checks.

**Oraimo Sound Desktop** (`OSD`, package `oraimo-sound`) fills that gap by speaking the same native Bluetooth SPP/RFCOMM protocols as the official **oraimo Sound** app (`V1.3.3`) — locally on your machine, with no cloud account and no telemetry.

What makes it different:
- **Never fakes hardware state:** every control reads back directly from the earbuds before updating the UI.
- **More than a phone port:** includes **Studio** (themes, Smart Profiles, WHEN/IF/THEN automation hooks), **Developer Tools** (live RCSP/AB Mate packet inspector, diagnostics, battery intelligence), **`oraimo-cli`**, and an optional system tray companion.
- **Safety-first & loopback-only:** strict `127.0.0.1` security boundary, CSP headers, double-gated firmware updates, and high-verbosity OTA debug audit logs for safe community debugging.

## Features

### Control panel
- Auto-detection of classic Bluetooth SPP/RFCOMM ports and BLE advertisement decoding (product ID, MAC, color variant)
- Live per-ear & case battery monitoring, reconnect, and unbind
- Noise Control (Off / Active Noise Cancellation / Transparency), Game Mode, Sound360 spatial audio, dual-device toggle, Find Device, and Bluetooth renaming *(shown per device capabilities)*
- Native EQ presets, up to **5 custom curves per physical device**, Hidden/Tahsan mode-7 preset where supported, and **Exclusive SpaceBox** presets on every device
- Per-ear touch gesture modes and action remapping with readback verification
- Cloud firmware check with release notes, PAG hero animations, experimental flash warning modal, and high-verbosity audit log export

### Desktop Studio
- **Themes:** `Oraimo Legacy` (default) plus built-in themes, custom theme editor, `.json` import/export, and share codes
- **Smart Profiles:** one-click bundles of ANC, EQ, Game Mode, and Sound360
- **Hooks & Events:** local `WHEN → IF → THEN` automation engine (device connect, battery thresholds, ANC/Game changes, time windows)
- **Developer Tools:** live RCSP / AB Mate packet inspector, diagnostics JSON, battery drain/imbalance tracker, and raw command console *(OTA opcodes safety-blocked)*

### CLI & tray companion
- **`oraimo-cli`:** scriptable, loopback-only client covering every server feature without opening serial ports directly
- **`oraimo-tray`:** optional system tray menu and global hotkeys (`Ctrl+Alt+A` ANC cycle, `Ctrl+Alt+G` Game toggle, `Ctrl+Alt+O` open window)

## Compatibility

> **Honest verification status:** A catalog of 66 entries does **not** mean 66 hardware-tested devices. Help expand this table by opening a GitHub issue with your device model and diagnostics output.

| Tier | Scope | Status |
| --- | --- | --- |
| **Hardware tested** | **oraimo SpaceBuds Neo+** (`device_type: 3231`, `JL` RCSP, Windows `COM` SPP) | Core controls verified (ANC, Game, Sound360, EQ 1–7, Custom EQ, battery, touch controls, reconnect/unbind) |
| **Protocol implemented** | JieLi RCSP (`jl_rcsp.py`) & Bluetrum AB Mate (`bluetrum_abmate.py`) | Covered by scripted protocol & transport tests; awaiting community hardware reports on additional models |
| **Catalog entries** | 66 total entries (34 JieLi, 32 Bluetrum, including 8 SpaceBox/HomeBox speakers) | Metadata, presets, and feature flags imported from APK; **awaiting community testing** |
| **Live firmware flashing** | Cloud check + gated OTA writer (`JL` `.ufw`, `BT` `.fot`/`.bin`) | **EXPERIMENTAL — NOT live-tested on physical hardware.** Use the official phone app if guaranteed recovery matters |

**Operating systems:** Python 3.11+ on **Windows** (primary tested, `COM` SPP), **Linux** (`/dev/rfcomm*` / `AF_BLUETOOTH`), and **macOS** (`/dev/cu.*`).

## Quick start

### Requirements
- Python **3.11+** (tested on 3.12.10)
- `pyserial==3.5` and `bleak==3.0.2` (on Windows, always pass `-c constraints.txt` to keep `winrt-*` on the verified 3.2.1 line)
- Pair your oraimo earbuds/speaker with your OS over Bluetooth first (close the phone app — SPP is exclusive)

### Install & launch (from source)

```bash
git clone https://github.com/0xKernelEclipse/oraimo-sound-desktop.git
cd oraimo-sound-desktop
python -m venv .venv

# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

python -m pip install -r requirements.txt -c constraints.txt
python server.py
```

### Install as a package (wheel or local install)

```bash
python -m pip install -c constraints.txt .
oraimo-sound          # launches panel at http://127.0.0.1:8737/
oraimo-cli --version  # prints oraimo-cli 1.1.0
```

To build a wheel directly:

```bash
python -m pip wheel . --no-deps -w dist
python -m pip install -c constraints.txt dist/oraimo_sound-1.1.0-py3-none-any.whl
```

Optional system tray companion:

```bash
python -m pip install -c constraints.txt ".[tray]"
oraimo-tray
```

> **First connection:** Oraimo Sound Desktop auto-detects your Bluetooth SPP port and opens the desktop app window. To override the port, run `oraimo-sound COM4` (Windows) or `oraimo-sound /dev/rfcomm0 --no-open` (Linux).

## Screenshots

| Control Panel (Home / ANC) | Equalizer (Custom, Exclusive & Hidden) |
| --- | --- |
| ![Home and ANC controls](docs/screenshots/home-anc.png) | ![Equalizer view](docs/screenshots/equalizer.png) |

| Studio (Themes & Share Codes) | Developer Tools (Packet Inspector) |
| --- | --- |
| ![Studio themes](docs/screenshots/studio-themes.png) | ![Developer tools](docs/screenshots/developer-tools.png) |

| Experimental Firmware Warning Modal |
| --- |
| ![Experimental firmware flash warning modal](docs/screenshots/firmware-warning.png) |

## CLI showcase

`oraimo-cli` talks exclusively to the running loopback server (`http://127.0.0.1:8737/`), keeping all validation and safety gates in one place:

```bash
oraimo-cli status                           # connection, battery, ANC, Game, Sound360
oraimo-cli doctor                           # server health, security headers, device state
oraimo-cli ports --scan                     # serial/SPP ports and BLE beacons
oraimo-cli catalog --chip JL                # search the 66-product catalog
oraimo-cli anc noise                        # off | noise | transparency | 0 | 1 | 2
oraimo-cli game toggle                      # on | off | toggle
oraimo-cli eq set 6 3 2 1 0 0 -1 -2 0 0 0   # apply a custom 10-band EQ curve
oraimo-cli firmware check                   # query official oraimo OTA cloud
oraimo-cli dev packets --since 100          # tail live RCSP / AB Mate frames
oraimo-cli --json state                     # machine-readable output
```

Run `oraimo-cli --help` or `oraimo-cli <command> --help` for all commands (`profiles`, `themes`, `settings`, `hooks`, `keys`, `dual`, `find`, `name`, `variant`, `firmware update --confirm-version X --yes`, etc.).

## Architecture

- **Transport (`transport.py`):** classic Bluetooth SPP/RFCOMM across Windows (`COM`), Linux (`/dev/rfcomm*` / native sockets), and macOS (`/dev/cu.*`), plus BLE beacon scanning (`0x0942`, `0x0301`, `0x4301`, `0x05D6`).
- **Protocols (`jl_rcsp.py`, `bluetrum_abmate.py`):** JieLi RCSP (`FE DC BA ... EF`) and Bluetrum AB Mate framing implemented from the shipped **oraimo Sound V1.3.3** APK.
- **Local API & UI (`server.py`, `ui/`):** threaded loopback HTTP server, readback-verified controller, static UI with `icons-fallback.js`, vendored `libpag`, and blur-up image resilience.
- **Studio & CLI (`studio.py`, `cli.py`, `tray.py`):** persistent JSON stores via `runtime_paths.py`, packet log with real-time listeners, and thin HTTP CLI/tray companions.

Deep-dive internals (Exclusive SpaceBox presets, Custom EQ v2 per-device storage, data/cache paths, full layout, and OTA audit log schema) live in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Security and firmware safety

- **Local security boundary:** binds strictly to `127.0.0.1` with Host allowlist, Origin allowlist, JSON-only `POST`, 1 MiB body cap, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a strict Content-Security-Policy (`script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval'` for vendored `libpag`). **Never expose the port through a tunnel or reverse proxy.** See [`SECURITY.md`](SECURITY.md).
- **Firmware warning modal:** starting a firmware update opens a concise confirmation dialog marked **Experimental** summarizing the enforced safety checks, requiring an explicit acknowledgment checkbox before enabling either action (**Flash with debug log** or **Flash without log**).
- **High-verbosity OTA debug audit log:** choosing **Flash with debug log** records environment metadata, sanitized TargetInfo, preflight checks, cloud response, HTTP download headers/CRC32/SHA-256, and every `TX`/`RX`/`NOTIFY` protocol frame (MACs and home paths redacted). Download it directly from the progress card (`GET /api/firmware/audit-log`) and attach it to a [GitHub issue](https://github.com/0xKernelEclipse/oraimo-sound-desktop/issues/new) if anything goes wrong.
- **Protocol safety gates:** HTTPS-only `audio.oraimo.com` allowlist (including redirects), chip/extension match (`JL` `.ufw`, `BT` `.fot`/`.bin`), exact `Content-Length` & SHA-256 checks, strictly `> 20%` battery & both TWS buds connected, single-backup JieLi hard-block, no-cancel phase locks, and OTA opcode blocking in the raw console.

## Testing and reliability

GitHub Actions (`.github/workflows/ci.yml`) runs every automated check on every push and pull request:

```bash
python -X utf8 scripts/check_version.py   # SemVer format & repo consistency
python -X utf8 test_hardening.py          # hardening, API, CLI, OTA audit & UI invariants
python -X utf8 test_protocols.py          # catalog, BLE, Bluetrum, JieLi & OTA gates
node --check ui/app.js                    # (also studio.js, icons.js, icons-fallback.js)
python -X utf8 tests/ui_check.py          # headless Chromium check under real CSP
```

Manual live-hardware checks (excluded from CI): `python test_device.py`, `python test_api.py`, and `python test_ui.py`.

Tagged releases (`v*.*.*`) are built and published automatically by `.github/workflows/release.yml` with wheel, sdist, and `SHA256SUMS.txt` checksums.

## Known limitations and licensing

- **Beta hardware coverage:** only SpaceBuds Neo+ (`3231`) is hardware-verified today; speaker modes, Bluetrum devices, and other models need community reports.
- **Experimental firmware flashing:** covered by scripted tests, **not** live-tested on hardware.
- **Custom EQ editor:** exposes 7 of 10 bands (bands 7–9 remain at 0 dB, matching the official app).
- **Exclusive Bluetooth link:** close Oraimo Sound Desktop before using the official mobile app.
- **Unresolved artwork rights:** original source code and docs are **MIT licensed** ([`LICENSE`](LICENSE)). Product artwork, icons, and catalog data derived from the oraimo Sound APK are **outside the MIT License** with unresolved redistribution status — see [`PROVENANCE.md`](PROVENANCE.md). Vendored `libpag` is Apache-2.0 (`licenses/Apache-2.0.txt`).
- Full audit notes: [`docs/AUDIT.md`](docs/AUDIT.md).

## Contributing

Contributions — especially hardware verification reports, bug fixes, community themes, and protocol decoders — are welcome!

- Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request.
- Follow the SemVer release rules in [`docs/VERSIONING.md`](docs/VERSIONING.md).
- Report security issues privately via [`SECURITY.md`](SECURITY.md).
- Tested another oraimo model? Open an issue with your `device_type`, firmware version, and `oraimo-cli device` output.
