# Provenance and third-party notices

This document records where the files in this repository came from and which
license applies to each part. The root `LICENSE` (MIT) covers the original
source code and documentation written for this project. It does not override
the terms of third-party components or the rights of the oraimo brand and its
artwork, described below.

## Original project code and documentation

Unless a file says otherwise, the Python modules, tests, scripts, and
documentation in this repository are original work licensed under the MIT
License in `LICENSE`.

## oraimo app-derived artwork, icons, and data

The `spacebuds` project is an unofficial, community-built desktop companion. It
is not affiliated with, sponsored by, or endorsed by oraimo or Transsion.

The following materials were extracted from, or derived from, the official
oraimo Sound Android application (version 1.3.3) and are not original to this
project:

- Product images and UI graphics under `ui/assets/` (including
  `ui/assets/products/`).
- The vector icon set in `ui/icons.js` and the product/UI metadata in
  `catalog.py`, including product names, device IDs, colour variants, preset
  definitions, and derived artwork.
- `preview.png`, which is a screenshot of the panel showing that artwork.

oraimo product names, trademarks, logos, product renders, and app artwork
remain the property of oraimo or their respective owners. **No license from
oraimo is claimed for these materials, and their redistribution rights have
not been established.** They are included because this repository is a
community interoperability project; if you are a rights holder and want a file
removed or replaced, open an issue and it will be addressed.

The MIT License applies only to the original code and documentation, not to
these brand assets.

## Vendored libpag (PAG Web SDK)

`ui/vendor/libpag.min.js` and `ui/vendor/libpag.wasm` are the browser build of
Tencent's libpag library, used to render `.pag` product animations. Their
headers identify:

- Copyright (C) 2025 Tencent. All rights reserved.
- Apache License, Version 2.0.

The full license text is in `licenses/Apache-2.0.txt` and is also included
beside the vendored files as `ui/vendor/libpag.LICENSE.txt`. The vendored
libpag files are not covered by the project's MIT License.

## Python dependencies

Runtime Python dependencies are not vendored in this repository. They are
installed separately by pip and remain under their own licenses:

- `pyserial` 3.5 — BSD 3-Clause.
- `bleak` 3.0.2 — MIT.
- Optional tray extras (`pystray`, `pillow`, `keyboard`) and development extras
  (`playwright`, `ruff`) — under their respective package licenses.

On Windows, `constraints.txt` pins the `winrt-*` packages used by bleak to the
verified 3.2.1 line. Those packages also remain under their own licenses.

## Runtime-downloaded content

Firmware images, `.pag` animations, and product manifests fetched from
`audio.oraimo.com` are not part of this repository. They are downloaded at
runtime into the local cache directory and remain subject to oraimo's terms.
No fetched cache files are distributed in the source tree or in the built
wheel.
