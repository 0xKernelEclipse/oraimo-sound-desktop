# Security policy

## Supported versions

Security fixes are applied to the latest released minor line (`1.1.x`). Older
or modified builds are not supported.

## Reporting a vulnerability

Please report security issues privately.

- Prefer GitHub's private vulnerability reporting on the repository's
  **Security** tab (**Report a vulnerability**).
- If private reporting is not available, open a minimal public issue asking the
  maintainer to provide a private channel. Do not include exploit details,
  proof-of-concept code, or sensitive logs in that issue.

Include:

- Affected version or commit, operating system, and Python/browser versions.
- A clear description of the issue and its impact.
- Minimal reproduction steps or a proof of concept.
- Relevant logs or packet captures with MAC addresses and personal data
  removed.

This is a community project with no bug bounty. Reports are handled on a
best-effort basis; valid issues will be acknowledged and coordinated disclosure
can be agreed on before publishing details.

## In scope

The project's security boundary is the local control plane:

- The loopback HTTP server (`server.py`): Host and Origin allowlists, JSON
  content-type enforcement, body limits, static-file serving, CSP and security
  headers, and API input validation.
- `oraimo-cli`: loopback URL validation, target pinning, confirmation gating,
  and the firmware double gate.
- `studio.py` and UI handling of untrusted input: theme share codes,
  imported/exported JSON, profile/hook/settings validation, output escaping,
  and icon/markup rendering.
- OTA safety gates in `ota.py`: URL/redirect allowlist, extension and chip
  checks, checksum and size checks, battery/TargetInfo checks, single-backup
  blocks, and command-console OTA opcode blocking.
- Path handling in `runtime_paths.py`, OTA/PAG caches, and static asset serving.

## Out of scope

- Attacks that require the attacker to already control the local OS account,
  the Python process, or the browser profile.
- Physical access to the device, Bluetooth radio jamming, or pairing-level
  attacks outside the app's protocol handling.
- Compromise of, or malicious firmware/content from, `audio.oraimo.com` or the
  official oraimo app. The project treats the vendor cloud as a trusted source
  of firmware and PAG assets, subject to the transport/checksum gates.
- The lack of remote authentication. The server is intentionally loopback-only
  and single-user. Exposing it through a reverse proxy, tunnel, or port
  forward is a misconfiguration, not a supported deployment.
- Vulnerabilities in third-party browsers, Python, pyserial, bleak, libpag
  itself, or optional tray dependencies; please report those upstream.
- Denial of service from an attacker who can already run code on the same
  machine or flood the loopback interface.

## Security design notes

- No remote network access is required to operate the panel; only OTA checks
  and PAG downloads contact `https://audio.oraimo.com`.
- `script-src` permits `'unsafe-eval'` because the vendored libpag runtime uses
  `new Function` for its WebAssembly bindings. Script origins are still
  restricted to `'self'`. See `docs/AUDIT.md` for the residual-risk assessment.
- Firmware flashing requires explicit confirmation and passes multiple
  preflight gates; it has not been live-tested in CI. Use the official app if
  guaranteed recovery matters.
- Product artwork and icons derived from the oraimo Sound APK are outside the
  project's MIT License and their redistribution rights are unresolved; see
  `PROVENANCE.md`.
