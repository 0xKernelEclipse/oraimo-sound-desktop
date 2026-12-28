<div align="center">

<img src="ui/icons-app/osd-stencil.svg" alt="OSD" width="72" height="72">

# Oraimo Sound Desktop

**Your Oraimo devices. Beyond the official app.**

A cross-platform desktop control panel, CLI, and automation studio for oraimo earbuds and speakers.<br>
Windows · Linux · macOS · Local-only · Zero telemetry

[![CI](https://github.com/0xKernelEclipse/oraimo-sound-desktop/actions/workflows/ci.yml/badge.svg)](https://github.com/0xKernelEclipse/oraimo-sound-desktop/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-v1.1.0-82e600?style=flat-square)
![Status](https://img.shields.io/badge/status-Beta-f5a623?style=flat-square)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)

[Quick Start](#quick-start) · [Screenshots](#screenshots) · [Compatibility](#compatibility) · [CLI](#cli) · [Security](#security--firmware-safety) · [Docs](#documentation)

</div>

---

![Oraimo Sound Desktop showing SpaceBuds Neo+, live battery levels, and Noise Control](docs/screenshots/home-anc.png)

## Why OSD?

The official oraimo Sound app only lives on your phone. The moment you connect your earbuds to a laptop or desktop, you lose ANC modes, custom EQ curves, Game Mode, Sound360, touch-control remapping, and firmware checks.

**Oraimo Sound Desktop** (`OSD`, package `oraimo-sound`) talks directly to your hardware over classic Bluetooth SPP/RFCOMM using the same protocols as the official Android app (`V1.3.3`) — locally, with no account and no background tracking.

- **Real hardware state, never guessed.** Every toggle and slider reads back from the earbuds before updating the UI.
- **Built for desktops.** Themes, 7 selectable app icons, Smart Profiles, `WHEN → IF → THEN` automation hooks, a live packet inspector, `oraimo-cli`, and an optional system tray companion.
- **Safe by default.** Strictly loopback-only (`127.0.0.1`), CSP-locked, double-gated firmware updates, and redacted high-verbosity debug logs for safe community troubleshooting.

> **Unofficial community project.** Not affiliated with, sponsored by, or endorsed by oraimo or Transsion. See [Licensing & Provenance](#licensing--provenance) for artwork status.

---

## Features

| Area | Included |
| --- | --- |
| **Device Controls** | ANC (Off / Noise Cancellation / Transparency), Game Mode, Sound360 spatial audio, Dual-Device toggle, Find Device, Bluetooth rename *(shown per device capabilities)* |
| **Battery & Setup** | Auto SPP/RFCOMM port detection, BLE beacon decoding (model, MAC, color variant), live L/R/Case battery, reconnect & unbind |
| **Equalizer** | Native device presets, up to **5 custom curves per physical device**, Hidden/Tahsan preset (mode 7), and **Exclusive SpaceBox** presets on every device |
| **Touch Controls** | Per-ear gesture modes (None / Music / Volume) and gesture remapping with readback verification |
| **Themes & App Icons** | **Oraimo Legacy** (default) + 5 built-in themes, custom theme editor, `.json` / share-code sharing, and **7 selectable app icons** (Official oraimo + 6 OSD monoline variants) |
| **Smart Profiles** | One-click bundles combining ANC, EQ, Game Mode, and Sound360 |
| **Hooks & Events** | Local `WHEN → IF → THEN` automation engine (connect events, battery thresholds, ANC/Game changes, time windows) |
| **Developer Tools** | Live JieLi RCSP & Bluetrum AB Mate packet inspector, diagnostics JSON, battery drain/imbalance tracker, and raw command console *(OTA opcodes blocked)* |
| **Firmware & Audit Logs** | Live cloud update check, release notes, minimal experimental confirmation dialog, and optional high-verbosity redacted debug log export |
| **CLI & Tray** | Loopback-only `oraimo-cli` plus optional `oraimo-tray` with global hotkeys (`Ctrl+Alt+A`, `Ctrl+Alt+G`, `Ctrl+Alt+O`) |

---

## Screenshots

<table>
  <tr>
    <td width="50%">
      <strong>Equalizer &amp; Presets</strong><br>
      <img src="docs/screenshots/equalizer.png" alt="Equalizer view with HavyBass curve">
    </td>
    <td width="50%">
      <strong>Themes &amp; App Icons</strong><br>
      <img src="docs/screenshots/studio-themes.png" alt="Themes panel with 6 built-in themes and selectable app icons">
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>Developer Tools (Packet Inspector)</strong><br>
      <img src="docs/screenshots/developer-tools.png" alt="Live RCSP and AB Mate packet inspector">
    </td>
    <td width="50%">
      <strong>Experimental Firmware Confirmation</strong><br>
      <img src="docs/screenshots/firmware-warning.png" alt="Minimal experimental firmware update dialog">
    </td>
  </tr>
</table>

---

## Quick Start

### Requirements

- **Python 3.11+** (tested on 3.12.10)
- Pair your oraimo earbuds/speaker with your OS first, and **close the phone app** (Bluetooth SPP is exclusive)
- On Windows, always pass `-c constraints.txt` when installing so `winrt-*` stays on the verified `3.2.1` line

### From source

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

### As a Python package

```bash
python -m pip install -c constraints.txt .
oraimo-sound          # opens panel at http://127.0.0.1:8737/
oraimo-cli --version  # oraimo-cli 1.1.0
```

Build and install a wheel directly:

```bash
python -m pip wheel . --no-deps -w dist
python -m pip install -c constraints.txt dist/oraimo_sound-1.1.0-py3-none-any.whl
```

Optional system tray companion:

```bash
python -m pip install -c constraints.txt ".[tray]"
oraimo-tray
```

> **Port override:** `oraimo-sound COM4` (Windows) · `oraimo-sound /dev/rfcomm0 --no-open` (Linux) · `oraimo-sound /dev/cu.*` (macOS)
>
> **macOS note:** Standalone macOS builds are Apple Silicon (`arm64`) and ad-hoc signed (no paid Apple Developer ID). On first launch, right-click `OraimoSoundDesktop.app` → **Open** (or **System Settings → Privacy & Security → Open Anyway**). For `oraimo-cli`, run `xattr -d com.apple.quarantine oraimo-cli-*`.

---

## Compatibility

> **Honest status:** 66 catalog entries does **not** mean 66 hardware-tested devices. Tested another model? Open an issue with your `oraimo-cli device` output.

| Tier | What it covers | Verification |
| --- | --- | --- |
| **Hardware verified** | **oraimo SpaceBuds Neo+** (`device_type: 3231`, `JL` RCSP, Windows `COM` SPP) | Core controls verified live: ANC, Game Mode, Sound360, EQ 1–7, Custom EQ, battery, touch controls, reconnect/unbind |
| **Protocol implemented** | JieLi RCSP (`jl_rcsp.py`) & Bluetrum AB Mate (`bluetrum_abmate.py`) | Scripted protocol & transport tests pass; awaiting community reports on additional hardware |
| **Catalog entries** | 66 models total (34 JieLi, 32 Bluetrum, including 8 SpaceBox/HomeBox speakers) | Metadata, presets, and feature flags imported from APK; **community testing needed** |
| **Firmware flashing** | Cloud check + safety-gated writer (`JL` `.ufw`, `BT` `.fot`/`.bin`) | **Experimental — not live-tested on physical hardware.** Use the official phone app if guaranteed recovery matters |

**Operating systems:** Windows (primary tested), Linux (`/dev/rfcomm*` / `AF_BLUETOOTH`), and macOS (`/dev/cu.*`).

---

## CLI

`oraimo-cli` talks only to the running loopback server (`http://127.0.0.1:8737/`). It never opens a serial port directly, so all validation and OTA safety gates stay in one place.

```bash
oraimo-cli status                         # connection, battery, ANC, Game, Sound360
oraimo-cli doctor                         # server health, security headers, device state
oraimo-cli ports --scan                   # serial/SPP ports and BLE beacons
oraimo-cli catalog --chip JL              # search the 66-product catalog
oraimo-cli anc noise                      # off | noise | transparency | 0 | 1 | 2
oraimo-cli game toggle                    # on | off | toggle
oraimo-cli eq set 6 3 2 1 0 0 -1 -2 0 0 0 # apply a custom 10-band EQ curve
oraimo-cli firmware check                 # check official oraimo OTA cloud
oraimo-cli dev packets --since 100        # tail live RCSP / AB Mate frames
oraimo-cli --json state                   # machine-readable JSON for any command
```

Run `oraimo-cli <command> --help` for full options (`profiles`, `themes`, `settings`, `hooks`, `keys`, `dual`, `find`, `name`, `variant`, `firmware update --confirm-version X --yes`, `serve`).

---

## Security & Firmware Safety

- **Loopback-only API:** binds strictly to `127.0.0.1` with Host allowlist, Origin allowlist, JSON-only `POST`, 1 MiB body cap, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and CSP (`script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval'` for vendored `libpag`). **Never expose the port through a tunnel or reverse proxy.**
- **Experimental firmware gate:** flashing opens a confirmation dialog requiring an explicit acknowledgment checkbox before enabling **Flash with debug log** or **Flash without log**.
- **High-verbosity OTA debug log:** records app/OS/Python info, device metadata, cloud response, preflight checks, download headers/CRC32/SHA-256, and every `TX`/`RX`/`NOTIFY` frame (MAC addresses and home paths redacted). Download it from the progress card (`GET /api/firmware/audit-log`) and attach it to a [GitHub issue](https://github.com/0xKernelEclipse/oraimo-sound-desktop/issues/new) if anything goes wrong.
- **Protocol checks:** HTTPS-only `audio.oraimo.com` allowlist (including redirects), chip/extension match (`JL` `.ufw`, `BT` `.fot`/`.bin`), exact `Content-Length` + SHA-256, battery strictly `> 20%`, both TWS buds connected, single-backup JieLi hard-block, non-cancellable phase locks, and OTA opcode blocking in the raw command console.

---

## Testing

Every push and pull request runs automated checks in `.github/workflows/ci.yml`:

```bash
python -X utf8 scripts/check_version.py   # SemVer validity & repo consistency
python -X utf8 test_hardening.py          # 146 hardening, API, CLI, OTA audit & UI tests
python -X utf8 test_protocols.py          # 14 catalog, BLE, Bluetrum, JieLi & OTA tests
node --check ui/app.js                    # (plus studio.js, icons.js, icons-fallback.js)
python -X utf8 tests/ui_check.py          # headless Chromium check under real CSP
```

Manual hardware checks (not run in CI): `python test_device.py`, `python test_api.py`, and `python test_ui.py`.

Tagged releases (`v*.*.*`) are validated, tested, built (wheel + sdist + `SHA256SUMS.txt`), and published automatically by `.github/workflows/release.yml`.

---

## Documentation

| Doc | Contents |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Exclusive SpaceBox presets, Custom EQ v2 storage, data/cache paths, OTA audit log schema, full project layout |
| [`docs/AUDIT.md`](docs/AUDIT.md) | Open engineering caveats, CSP residual-risk notes, and known limitations |
| [`docs/VERSIONING.md`](docs/VERSIONING.md) | Centralized SemVer strategy (`MAJOR` proud · `MINOR` sub-proud · `PATCH` small/shame) |
| [`SECURITY.md`](SECURITY.md) | Supported versions, threat model, and private vulnerability reporting |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to report hardware compatibility, open PRs, and submit themes |
| [`PROVENANCE.md`](PROVENANCE.md) | Third-party licenses and oraimo asset attribution status |

---

## Known Limitations

- **Beta hardware coverage:** only SpaceBuds Neo+ (`3231`) is live-verified so far.
- **Experimental firmware flashing:** covered by automated tests only, not live hardware flashing.
- **Custom EQ editor:** exposes 7 of 10 bands (bands 7–9 remain at 0 dB, matching the official app).
- **Exclusive Bluetooth link:** close OSD before using the official mobile app.
- **Unresolved artwork rights:** see below.

## Licensing & Provenance

Original source code and documentation are licensed under the **MIT License** ([`LICENSE`](LICENSE)).

- Product artwork, icons, and catalog data derived from the oraimo Sound APK are **outside the MIT License**, and their redistribution rights remain unresolved. See [`PROVENANCE.md`](PROVENANCE.md).
- Vendored `libpag` is licensed under **Apache-2.0** (`licenses/Apache-2.0.txt`, `ui/vendor/libpag.LICENSE.txt`).
