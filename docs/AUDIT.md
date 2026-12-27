# Audit notes and known limitations

This document records the open engineering, security, and licensing items
reviewed for the 1.1.x release line, what was changed, and what is intentionally
left as documented behavior. It is not a third-party security assessment.

## Capability flags in the product catalog

`catalog.py` attaches a `features` dictionary to each product entry. The
flags came from the official app's per-device bean and describe what the app
believes a model can do.

- The flags are **advisory metadata, not a security boundary**. The UI hides
  controls for the flags it consumes (`anc`, `space_audio`, `game_mode`,
  `dual_device`, `find_ear`, `edit_name`, `ear_control`) and the server uses
  `hidden_eq` (plus the SpaceBuds Neo+ 3231 compatibility rule) to decide
  whether the mode-7 Tahsan preset is advertised.
- Thirteen flags are not consumed by the server, CLI, or current UI:
  `adaptive_anc`, `anc_adjust`, `eq_switch`, `default_havybass`,
  `middle_east_eq`, `dual_device_info`, `ear_detection`, `key_setting`,
  `tone_volume`, `custom_tone`, `ai_tone`, `adaptive_volume`, `led`.
- They remain in the catalog because they are useful for future work and for
  identifying models, but no code should rely on an unused flag as an
  authorization check. The controller still validates writes against the
  protocol and the resolved device's presets, and device readback remains the
  source of truth.
- `speaker` is not used as the speaker test; the exclusive-preset logic uses
  `eq_style == "speaker"` from the catalog.

No change was made to the unused flags.

## Unresolved devices fall back to SpaceBuds Neo+ (3231)

`Controller._current_product()` resolves the active product from a selected
device type, BLE beacon product ID, port metadata, or device name. If none of
those resolves, it calls `catalog.resolve_device(..., default_device_type=3231)`
and receives the SpaceBuds Neo+ entry.

- This is deliberate: the panel always needs a product name, preset list, EQ
  style, and OTA type to render instead of failing closed with an empty screen.
- Consequence: on an unrecognized or not-yet-enumerated model, the UI can show
  Neo+ capability flags and presets until the model is identified. Writes are
  still sent to the connected device and verified by readback; a rejected or
  mismatched write surfaces as an error rather than a silent success.
- The fallback is not a security issue because the HTTP API is loopback-only
  and the serial link is already trusted physical hardware. It is a display
  and compatibility caveat. Adding a catalog entry or explicitly selecting a
  model in the device setup screen avoids it.

## Speaker presets, mode 8, and profiles

- The six SpaceBox presets are defined once in `catalog.PRESETS_SPEAKER`:
  Movie (1), Music (2), News (3), Sport (4), Night (5), and Game (8).
  `server.Controller._eq_exclusive()` returns them for every device in an
  `exclusive` block.
- Speaker models (`eq_style == "speaker"`, eight catalog entries: SpaceBox
  300/3001/3002/3003, SpaceBox Active, SpaceBox Pro, SpaceBox Max, HomeBox)
  receive `available: true` and write the native firmware mode. Their six
  presets are filtered out of the main preset grid so they are not shown twice.
- All other models receive `available: false`; the UI keeps its own preset
  grid and applies an exclusive preset by POSTing `{mode: 6, values: <curve>}`.
  A curve match in the readback highlights the exclusive tile again.
- Mode 8 is valid for EQ writes and profile `eq_mode` values (`1..8`), included
  in the UI profile selector and `EQ_SHORT`, and rejected by `set_eq` on models
  whose catalog presets do not include it. For non-speakers, Game is available
  only through the exclusive section's mode-6 curve, not as native mode 8.
- Speaker profiles store `eq_mode: 8` like any other mode. Applying such a
  profile to a non-speaker fails at `set_eq` with an availability error rather
  than silently substituting a different preset.

## Per-device custom EQ storage

`server.CustomEqStore` now stores custom curves separately for each device.

- File format: `{"version": 2, "devices": {"<device key>": [preset, ...]}}`.
  Each preset is `{"index": 1..5, "name": "CreateN", "values": [10 ints]}`.
- Device key: `"<MAC>_<device_type>"` when a MAC is known (from device info,
  port metadata, or the current product resolution), otherwise
  `"dt_<device_type>"`. The same key used for colour-variant selection is
  reused. A device with a known MAC therefore does not share presets with a
  different physical unit of the same model.
- `list`, `add`, and `remove` take an optional device argument. API routes and
  `Controller.create_custom`/`delete_custom` always pass the active device key;
  direct callers that omit it use the `""` default bucket, which keeps older
  tests and scripts working.
- Legacy single-device files (`{"device": ..., "presets": [...]}`) are loaded
  into the `""` default bucket and become v2 on the next save. They are not
  automatically assigned to the first device that connects.
- Failed saves roll back only the affected device's in-memory list. Writes use
  a temporary file and `os.replace`.
- This separates presets between devices on the same OS account. It is not
  filesystem access control; anything that can read the user's data directory
  can read the JSON, as with the other Studio stores.

## Icon loading and `icons.js` failure behavior

The UI loads `icons-fallback.js` before `icons.js`.

- `icons-fallback.js` installs a small `window.Icons` only if none exists and
  sets `window.__oraimoIconsFallbackLoaded = true`. The full `icons.js`
  replaces it with the complete vector set and sets
  `window.__oraimoIconsFullLoaded = true`.
- All UI icon lookups go through a guarded helper that returns a minimal inline
  SVG when a name is missing or the icon library failed to load, so a broken
  icon file cannot abort screen rendering. Startup work is wrapped per step.
- The reported Edge-only icon failure was investigated against healthy headless
  Edge and Chromium runs and could not be reproduced; the static markers,
  script order, fallback file, and guarded call sites are covered by tests. A
  browser check additionally blocks `icons.js` at the network layer and proves
  the page still boots and renders icons from the fallback file.
- The full `icons.js` is large (about 634 KB) because it contains the vector
  paths; it is served locally from the same origin.

## Content Security Policy

`server.Handler.end_headers()` sends this policy on every response, including
rejected requests:

```text
default-src 'self';
script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval';
style-src 'self' 'unsafe-inline';
img-src 'self' data: blob:;
media-src 'self' blob:;
font-src 'self' data:;
connect-src 'self';
object-src 'none';
base-uri 'none';
frame-ancestors 'none';
form-action 'self';
worker-src 'self' blob:
```

Why the two non-obvious relaxations exist:

- **`'wasm-unsafe-eval'` and `'unsafe-eval'` in `script-src`:** the vendored
  libpag browser build compiles WebAssembly and uses `new Function` in its
  Emscripten/embind dispatch code. Without `'unsafe-eval'`, browser-targeted
  PAG initialization fails under the policy. Scripts are still restricted to
  the local origin (`'self'`); no third-party script origins are allowed.
- **`'unsafe-inline'` in `style-src`:** the UI sets `style` attributes
  dynamically for the equalizer chart, theme variables, and similar controls.
  Inline `<script>` elements are still forbidden; all scripts are same-origin
  external files.

Verification: `tests/ui_check.py` serves the real `ui/` tree through the real
`server.Handler`, confirms the CSP response header, initializes libpag
(`PAGInit`) in Chromium, and fails on any console error or page error. The
policy still has a residual risk from `'unsafe-eval'` if an attacker can inject
script into the page; the mitigation is the strictly self-origin script list,
HTML escaping, and strict JSON/loopback API boundary. Classified as accepted.

## Licensing and asset provenance

The source code is MIT-licensed. Product artwork, icons, and catalog data were
derived from the official oraimo Sound APK, and permission to redistribute
those assets has **not** been established. They are not covered by the MIT
License. Vendored libpag files are Apache-2.0 with the license text shipped
beside them. See `PROVENANCE.md` for the full breakdown. This is an unresolved
release caveat, disclosed in the README and provenance note.

## Hardware and firmware verification

- Hardware-free coverage is provided by `test_hardening.py`,
  `test_protocols.py`, `node --check` on the UI scripts, and
  `tests/ui_check.py` (headless Chromium with a fake controller).
- Firmware flashing is safety-gated and covered by scripted-transport tests
  only. No live OTA flash is performed in this repository or in CI.
- Real-device smoke tests are community-driven. The maintainer's own hardware
  is a SpaceBuds Neo+ (3231), so other catalog models, especially the speaker
  family's native exclusive modes and Bluetrum OTA paths, need reports from
  users who own those devices. If a model misbehaves, attach `oraimo-cli doctor`
  output and the relevant debug log to an issue.

## Other known limitations

- The SPP/COM link is exclusive; the oraimo Sound phone app cannot hold the
  device while the panel is connected.
- The custom EQ editor exposes 7 of the 10 firmware bands (bands 7–9 stay 0),
  matching the mobile app's editor.
- Mode 7 (Tahsan) is an artwork/preset mode; some firmware reads back zeros
  instead of the curve, and the UI presents it accordingly.
- OTA downloads and PAG assets come from `audio.oraimo.com`; offline use shows
  cached assets only. Cloud availability is outside this project's control.
- `oraimo-cli serve` and the panel share one loopback HTTP server. The CLI is a
  client and does not open the serial port itself.
- The Windows app window uses an installed Edge/Chromium; the layout is
  designed for a narrow window but has a practical minimum width around
  490 px.
- Hardware-free tests do not exercise real Bluetooth timing, adapter quirks, or
  vendor firmware differences.
