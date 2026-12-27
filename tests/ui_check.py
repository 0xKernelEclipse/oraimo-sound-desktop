"""Headless browser regression check for the control panel.

Serves the real ``ui/`` directory through ``server.Handler`` (so the security
headers and Content-Security-Policy are exercised too) with a small fake
controller, then drives Chromium through:

* the Exclusive SpaceBox preset section on four device profiles
  (earbuds write mode-6 custom curves, speakers write native modes 1/8);
* icon loading from ``icons.js`` and the ``icons-fallback.js`` path when
  ``icons.js`` is blocked;
* ``libpag`` WebAssembly initialisation under the CSP.

Usage:
    python tests/ui_check.py [--screenshots DIR]

Requires the optional ``playwright`` package and its Chromium browser:
    pip install playwright
    python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import copy
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import catalog  # noqa: E402
import ota  # noqa: E402
import server  # noqa: E402

DEVICES = [
    # label, device_type, speaker?
    ("SpaceBuds Neo+ (3231)", 3231, False),
    ("FreePods 3C (104)", 104, False),
    ("SpaceBox (300)", 300, True),
    ("SpaceBox (3001)", 3001, True),
]
EXCLUSIVE_NAMES = ["Movie", "Music", "News", "Sport", "Night", "Game"]
MOVIE_CURVE = [4, 3, 0, -2, -3, -2, 0, 2, 3, 2]
GAME_CURVE = [-2, 0, 1, 3, 3, 1, 0, 2, 3, 0]


class _FakeSettings:
    def __init__(self) -> None:
        self.data = {
            "theme_id": "oraimo-legacy",
            "poll_interval_ms": 2500,
            "hooks_enabled": True,
            "shortcuts": {},
        }

    def get(self) -> dict:
        return dict(self.data)


class FakeController:
    """Subset of server.Controller used by the pages this check visits."""

    def __init__(self, device_type: int) -> None:
        self.product = copy.deepcopy(catalog.resolve_device(device_type=device_type))
        # Keep the check offline and deterministic: the hero animation is
        # exercised separately through an explicit PAGInit call below.
        for variant in self.product.get("variants", []):
            variant.pop("pag", None)
        self.requests: list[dict] = []
        self.settings = _FakeSettings()
        self.themes = SimpleNamespace(list=lambda: [])
        self.profiles = SimpleNamespace(list=lambda: [])
        self.hooks = SimpleNamespace(list=lambda: [], logs=lambda: [])
        self.battery_tracker = SimpleNamespace(summary=lambda: {})
        self.ota = SimpleNamespace(status=lambda: {"active": False})
        first = self.product["presets"][0]
        self.eq_mode = first["id"]
        self.eq_values = list(first["values"])

    # -- helpers ---------------------------------------------------------

    def _mode_names(self) -> dict[str, str]:
        names = {str(p["id"]): p["name"] for p in self.product["presets"]}
        names["6"] = "Custom"
        names["7"] = "Tuned by Tahsan"
        return names

    def _premium(self) -> dict | None:
        if not server.Controller._eq_premium_allowed(self.product):
            return None
        hidden = self.product.get("hidden_preset") or {}
        return {
            "mode": 7,
            "name": hidden.get("name", "Tuned by Tahsan"),
            "hint": hidden.get("subtitle", "Tuned by Tahsan"),
            "section": hidden.get("section", "Hidden"),
            "values": hidden.get("values", [-3, 3, -6, 0, 5, 6, -5, 0, 0, 0]),
        }

    def _eq_payload(self) -> dict:
        names = self._mode_names()
        return {
            "connected": True,
            "eq": {
                "mode": self.eq_mode,
                "values": list(self.eq_values),
                "label": names.get(str(self.eq_mode), "Custom"),
            },
            "presets": [
                {"mode": p["id"], "name": p["name"], "values": list(p["values"])}
                for p in self.product["presets"]
            ],
            "premium": self._premium(),
            "exclusive": server.Controller._eq_exclusive(self.product),
            "mode_names": names,
            "custom": [],
            "product": self.product,
        }

    def _battery(self) -> dict:
        case = None if self.product["form_factor"] == "speaker" else 70
        return {"left": 80, "right": 80, "case": case}

    # -- controller API --------------------------------------------------

    def state(self) -> dict:
        return {
            "connected": True,
            "port": "COM3",
            "bt_mac": "08:E4:DF:11:79:DA",
            "firmware": "1.0.0",
            "chip": self.product["chip"],
            "device_type": self.product["device_type"],
            "product_id": self.product["product_id"],
            "color_index": 0,
            "product": self.product,
            "firmware_update": False,
            "ota": {"active": False},
            "battery": self._battery(),
            "anc": 1 if self.product["features"].get("anc") else None,
            "anc_label": "Noise Cancellation" if self.product["features"].get("anc") else None,
            "game": False if self.product["features"].get("game_mode") else None,
            "space": False if self.product["features"].get("space_audio") else None,
            "dual_device": False if self.product["features"].get("dual_device") else None,
            "eq": self._eq_payload()["eq"],
            "keys": [],
        }

    def eq(self) -> dict:
        return self._eq_payload()

    def set_eq(self, mode: int, values: list[int] | None) -> dict:
        body: dict = {"mode": mode}
        if mode == 6:
            body["values"] = list(values or [])
        self.requests.append({"path": "/api/eq", "body": body})
        if mode == 6:
            curve = [max(-10, min(10, int(v))) for v in (values or [])]
        elif mode == 7:
            if not server.Controller._eq_premium_allowed(self.product):
                raise ValueError("EQ preset 7 is not available for this device")
            curve = list(self._premium()["values"])
        else:
            preset = next((p for p in self.product["presets"] if p["id"] == mode), None)
            if preset is None:
                raise ValueError(f"EQ preset {mode} is not available for this device")
            curve = list(preset["values"])
        self.eq_mode = mode
        self.eq_values = curve
        return self._eq_payload()

    def keys(self) -> dict:
        rows = []
        ear_modes: dict[str, int] = {}
        if self.product["features"].get("ear_control") is not False:
            rows = [
                {"ear": 1, "gesture": 1, "action": 7, "action_name": "Play / Pause "},
                {"ear": 1, "gesture": 2, "action": 3, "action_name": "Previous Track "},
            ]
            ear_modes = {"1": 1, "2": 1}
        return {
            "connected": True,
            "keys": rows,
            "actions": {
                "1": "Call Back",
                "3": "Previous Track",
                "4": "Next Track",
                "7": "Play / Pause",
            },
            "modes": [
                {"id": 0, "name": "None"},
                {"id": 1, "name": "Mode 1"},
                {"id": 2, "name": "Mode 2"},
            ],
            "ear_modes": ear_modes,
        }

    def device(self) -> dict:
        feats = self.product["features"]
        return {
            "connected": True,
            "port": "COM3",
            "model": self.product["name"],
            "info": {"firmware": "1.0.0", "bt_mac": "08:E4:DF:11:79:DA"},
            "battery": self._battery(),
            "serial_port": "COM3",
            "firmware": "1.0.0",
            "chip": self.product["chip"],
            "device_type": self.product["device_type"],
            "product_id": self.product["product_id"],
            "color_index": 0,
            "product": self.product,
            "capabilities": {
                "anc_modes": [0, 1, 2] if feats.get("anc") else [],
                "eq_presets": len(self.product["presets"]),
                "eq_custom_slots": 5,
                "eq_premium": bool(feats.get("hidden_eq")),
                "game_mode": bool(feats.get("game_mode")),
                "space_audio": bool(feats.get("space_audio")),
                "dual_device": bool(feats.get("dual_device")),
                "find_ear": bool(feats.get("find_ear")),
                "edit_name": bool(feats.get("edit_name")),
                "key_remap": 6 if feats.get("ear_control") is not False else 0,
            },
        }

    def dev_diagnostics(self) -> dict:
        return {}

    def firmware_check(self, force: bool = False) -> dict:
        return {"has_update": False}


def start_server(controller: FakeController):
    class QuietHandler(server.Handler):
        def log_message(self, fmt, *args):
            pass

    QuietHandler.controller = controller  # type: ignore[attr-defined]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread


READ_JS = """(() => {
  const vis = (el) => !!el && !el.hidden && getComputedStyle(el).display !== 'none' && el.offsetHeight > 0;
  const sec = document.getElementById('eqExclusiveSection');
  const banner = document.getElementById('exclusiveBanner');
  const art = banner ? banner.querySelector('img') : null;
  const tiles = [...document.querySelectorAll('#eqExclusiveGrid .preset')];
  return {
    sectionVisible: vis(sec),
    title: sec ? sec.querySelector('.eq-section-title')?.textContent?.trim() : null,
    banner: {
      tag: banner?.querySelector('.banner-tag')?.textContent?.trim() || null,
      strong: banner?.querySelector('.banner-text strong')?.textContent?.trim() || null,
      em: banner?.querySelector('.banner-text em')?.textContent?.trim() || null,
      badge: document.getElementById('exclusiveBadge')?.textContent?.trim() || null,
      active: banner?.dataset.active ?? null,
      art: art?.getAttribute('src') || null,
      artLoaded: !!art && art.complete && art.naturalWidth > 0,
    },
    tiles: tiles.map((t) => ({
      name: t.innerText.replace(/\\s+/g, ' ').trim(),
      mode: t.dataset.mode || null,
      exclusive: t.dataset.exclusive || null,
      pressed: t.getAttribute('aria-pressed'),
      disabled: t.disabled,
      iconSvg: !!t.querySelector('svg'),
    })),
    grid: [...document.querySelectorAll('#eqGrid .preset')].map((b) => b.innerText.replace(/\\s+/g, ' ').trim()),
    gridPressed: [...document.querySelectorAll('#eqGrid .preset[aria-pressed="true"]')].map((b) => b.innerText.replace(/\\s+/g, ' ').trim()),
    hiddenSectionHidden: document.getElementById('eqHiddenSection')?.hidden ?? null,
    status: document.getElementById('eqStatus')?.textContent || '',
    available: state.exclusive?.available ?? null,
    eq: state.eq ? { mode: state.eq.mode, values: state.eq.values } : null,
  };
})()"""


def wait_until(page, expression: str, timeout: float = 15.0, label: str = "") -> None:
    """Poll a page expression from Python.

    Playwright's own wait_for_function(string) uses eval() inside the page,
    which the strict Content-Security-Policy rejects; page.evaluate is not
    subject to that restriction.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if page.evaluate(expression):
                return
        except Exception:  # noqa: BLE001 - page may still be navigating
            pass
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {label or expression}")


def check_device(browser, label, device_type, speaker, controller, base_url, shots_dir):
    problems: list[str] = []
    page = browser.new_context(viewport={"width": 430, "height": 900}).new_page()
    page_errors: list[str] = []
    console_errors: list[str] = []
    bad_responses: list[str] = []
    csp_headers: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )
    page.on(
        "response",
        lambda res: bad_responses.append(f"{res.status} {res.url}") if res.status >= 400 else None,
    )
    page.on(
        "response",
        lambda res: csp_headers.append(res.headers.get("content-security-policy", ""))
        if res.url.endswith("/index.html")
        else None,
    )
    try:
        page.goto(f"{base_url}/index.html#home", wait_until="domcontentloaded", timeout=30000)
        wait_until(
            page, "typeof state !== 'undefined' && state.connected === true", label="state.connected"
        )

        # Content-Security-Policy must actually be delivered with the page.
        if not csp_headers or "default-src 'self'" not in csp_headers[0]:
            problems.append(f"missing/invalid CSP header: {csp_headers!r}")

        # Icon set: full icons.js must replace the fallback set.
        icons = page.evaluate(
            "({full: window.__oraimoIconsFullLoaded === true,"
            " hasLib: typeof window.Icons?.aboutLogo === 'function',"
            " svg: String(window.Icons?.aboutLogo?.() || '')})"
        )
        if not icons["full"] or not icons["hasLib"]:
            problems.append(f"icons.js not active: {icons}")
        if "<svg" not in icons["svg"] or "viewBox=\"0 0 640 640\"" not in icons["svg"]:
            problems.append("Icons.aboutLogo is not the full vector icon")

        # libpag embind initialisation under the CSP.
        pag = page.evaluate(
            "async () => {"
            "  if (!window.libpag?.PAGInit) return {ok: false, error: 'libpag missing'};"
            "  try {"
            "    const mod = await window.libpag.PAGInit({locateFile: (f) => `vendor/${f}`});"
            "    return {ok: typeof mod?.PAGFile?.load === 'function'"
            "      && typeof mod?.PAGView?.init === 'function'};"
            "  } catch (err) { return {ok: false, error: String(err && err.stack || err)}; }"
            "}"
        )
        if not pag.get("ok"):
            problems.append(f"libpag init failed under CSP: {pag}")

        # Navigate to the EQ screen and wait for the exclusive section.
        page.evaluate("window.navigate('eq')")
        wait_until(
            page,
            "document.querySelectorAll('#eqExclusiveGrid .preset').length === 6",
            timeout=10.0,
            label="exclusive presets",
        )
        page.wait_for_timeout(200)

        initial = page.evaluate(READ_JS)
        if not initial["sectionVisible"]:
            problems.append("exclusive section not visible")
        if initial["title"] != "Exclusive":
            problems.append(f"title={initial['title']!r}")
        if [t["name"] for t in initial["tiles"]] != EXCLUSIVE_NAMES:
            problems.append(f"tiles={[t['name'] for t in initial['tiles']]}")
        banner = initial["banner"]
        if banner["tag"] != "Exclusive to oraimo SpaceBox (300)":
            problems.append(f"banner tag={banner['tag']!r}")
        if "Only available on oraimo SpaceBox (300)" not in (banner["em"] or ""):
            problems.append(f"banner subtitle={banner['em']!r}")
        if not banner["artLoaded"]:
            problems.append("banner art not loaded")
        if not all(t["iconSvg"] for t in initial["tiles"]):
            problems.append("tile icon missing")
        if speaker != initial["available"]:
            problems.append(f"exclusive.available={initial['available']} expected {speaker}")

        if speaker:
            if any(t["exclusive"] for t in initial["tiles"]):
                problems.append("speaker tiles should carry data-mode")
            if [t["mode"] for t in initial["tiles"]] != ["1", "2", "3", "4", "5", "8"]:
                problems.append(f"speaker tile modes={[t['mode'] for t in initial['tiles']]}")
            duplicates = set(initial["grid"]) & set(EXCLUSIVE_NAMES)
            if duplicates:
                problems.append(f"duplicate presets in grid: {sorted(duplicates)}")
            if [t["pressed"] for t in initial["tiles"]] != [
                "true",
                "false",
                "false",
                "false",
                "false",
                "false",
            ]:
                problems.append(f"initial speaker highlight={[t['pressed'] for t in initial['tiles']]}")
        else:
            if any(t["mode"] for t in initial["tiles"]):
                problems.append("non-speaker tiles should carry data-exclusive")
            if not set(EXCLUSIVE_NAMES).isdisjoint(set(initial["grid"])):
                problems.append("non-speaker grid should keep its own presets")
            if any(t["pressed"] == "true" for t in initial["tiles"]):
                problems.append("non-speaker initial exclusive highlight should be empty")
            if initial["hiddenSectionHidden"] is None:
                problems.append("hidden section missing")

        if speaker:
            clicks = [
                ('#eqExclusiveGrid .preset[data-mode="8"]', {"mode": 8}, "Game"),
                ('#eqExclusiveGrid .preset[data-mode="1"]', {"mode": 1}, "Movie"),
            ]
        else:
            clicks = [
                ('#eqExclusiveGrid .preset[data-exclusive="movie"]', {"mode": 6, "values": MOVIE_CURVE}, "Movie"),
                ('#eqExclusiveGrid .preset[data-exclusive="game"]', {"mode": 6, "values": GAME_CURVE}, "Game"),
            ]

        for selector, expected_body, expected_name in clicks:
            before = len(controller.requests)
            page.wait_for_timeout(420)  # clear the 300ms write throttle
            page.click(selector)
            wait_until(
                page, "document.body.dataset.busy !== '1'", timeout=6.0, label="write complete"
            )
            page.wait_for_timeout(120)
            if len(controller.requests) != before + 1:
                problems.append(f"click {expected_name}: requests={controller.requests[before:]}")
                continue
            request = controller.requests[-1]
            if request["path"] != "/api/eq" or request["body"] != expected_body:
                problems.append(f"click {expected_name}: body={request['body']} expected={expected_body}")
            after = page.evaluate(READ_JS)
            pressed = [t["name"] for t in after["tiles"] if t["pressed"] == "true"]
            if pressed != [expected_name]:
                problems.append(f"click {expected_name}: pressed={pressed}")
            if after["banner"]["badge"] != "Active" or after["banner"]["active"] != "true":
                problems.append(f"click {expected_name}: banner not marked active")
            if after["gridPressed"]:
                problems.append(f"click {expected_name}: main grid also highlighted {after['gridPressed']}")

        if shots_dir and device_type in (300, 3231):
            page.screenshot(path=str(Path(shots_dir) / f"eq_exclusive_{device_type}.png"), full_page=True)

        if page_errors:
            problems.append(f"page errors: {page_errors}")
        if console_errors:
            problems.append(f"console errors: {console_errors}")
        if bad_responses:
            problems.append(f"failed requests: {bad_responses}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"exception: {type(exc).__name__}: {exc}")
    finally:
        page.close()
    return problems


def check_icon_fallback(browser, base_url):
    """Block icons.js and prove the page still boots with icons-fallback.js."""
    page = browser.new_context(viewport={"width": 430, "height": 900}).new_page()
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.route("**/icons.js*", lambda route: route.abort())
    problems: list[str] = []
    try:
        page.goto(f"{base_url}/index.html#home", wait_until="domcontentloaded", timeout=30000)
        wait_until(
            page, "typeof state !== 'undefined' && state.connected === true", label="state.connected"
        )
        page.evaluate("window.navigate('eq')")
        wait_until(
            page,
            "document.querySelectorAll('#eqExclusiveGrid .preset').length === 6",
            timeout=10.0,
            label="exclusive presets (fallback)",
        )
        result = page.evaluate(
            "({fallback: window.__oraimoIconsFallbackLoaded === true,"
            " full: window.__oraimoIconsFullLoaded === true,"
            " hasLib: typeof window.Icons?.aboutLogo === 'function',"
            " svg: String(window.Icons?.aboutLogo?.() || ''),"
            " icons: document.querySelectorAll('.svg-ico').length})"
        )
        if not result["fallback"] or result["full"] or not result["hasLib"]:
            problems.append(f"fallback state wrong: {result}")
        if "<svg" not in result["svg"] or "viewBox=\"0 0 24 24\"" not in result["svg"]:
            problems.append("fallback icon did not return the minimal SVG")
        if result["icons"] < 1:
            problems.append("no icons rendered in fallback mode")
        if page_errors:
            problems.append(f"page errors with icons.js blocked: {page_errors}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"exception: {type(exc).__name__}: {exc}")
    finally:
        page.close()
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", help="optional directory for EQ screenshots")
    args = parser.parse_args(argv)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright is not installed (pip install playwright)", file=sys.stderr)
        return 2

    servers: list[tuple[ThreadingHTTPServer, threading.Thread]] = []
    failures = 0
    try:
        # The default product's hero requests an animation before real state
        # arrives. Serve placeholder bytes (200, but not a valid PAG) instead
        # of 404ing or touching the network; the page catches the parse error.
        with mock.patch.object(ota, "get_pag_manifest", return_value={}), mock.patch.object(
            ota, "get_pag_file", return_value=b"\x00" * 256
        ):
            controllers: list[FakeController] = []
            bases: list[str] = []
            for _label, device_type, _speaker in DEVICES:
                controller = FakeController(device_type)
                httpd, thread = start_server(controller)
                servers.append((httpd, thread))
                controllers.append(controller)
                bases.append(f"http://127.0.0.1:{httpd.server_address[1]}")

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
                try:
                    for (label, device_type, speaker), controller, base in zip(
                        DEVICES, controllers, bases
                    ):
                        problems = check_device(
                            browser, label, device_type, speaker, controller, base, args.screenshots
                        )
                        if problems:
                            failures += 1
                            print(f"[FAIL] {label}: " + "; ".join(problems))
                        else:
                            modes = [r["body"] for r in controller.requests]
                            print(f"[PASS] {label}: exclusive section, requests={modes}")

                    problems = check_icon_fallback(browser, bases[0])
                    if problems:
                        failures += 1
                        print("[FAIL] icons fallback: " + "; ".join(problems))
                    else:
                        print("[PASS] icons fallback when icons.js is blocked")
                finally:
                    browser.close()
    finally:
        for httpd, thread in servers:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

    if failures:
        print(f"UI check failed: {failures} failing case(s)")
        return 1
    print("UI check passed: 4 device profiles, icons fallback, libpag under CSP")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
