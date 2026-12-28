"""Hardware-free regression tests for Studio stores, OTA parsing, tray config, and API hardening."""

from __future__ import annotations

import ast
import base64
import contextlib
import email.message
import hashlib
import http.client
import io
import json
import os
import pathlib
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import bluetrum_abmate
import catalog
import cli
import jl_rcsp
import ota
import runtime_paths
import server
import studio
import tray


class _TempStores(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class ThemeHardeningTests(_TempStores):
    def test_sanitize_theme_blocks_injection_and_bad_ids(self):
        theme = studio.sanitize_theme({
            "id": "../../evil",
            "name": "<img src=x onerror=alert(1)>",
            "author": "me",
            "description": "d",
            "vars": {
                "accent": "red; position:fixed",
                "card": "#abc",
                "bg_top": "url(javascript:alert(1))",
                "glow_rgb": "256, 0, 0",
            },
        })
        self.assertRegex(theme["id"], r"^custom-[a-z0-9-]+$")
        self.assertNotIn("..", theme["id"])
        self.assertEqual(theme["vars"]["accent"], "#82e600")
        self.assertEqual(theme["vars"]["card"], "#abc")
        self.assertEqual(theme["vars"]["bg_top"], "#2a2e34")
        self.assertEqual(theme["vars"]["glow_rgb"], "130, 230, 0")
        self.assertNotIn("javascript", json.dumps(theme["vars"]))

    def test_sanitize_theme_rejects_non_object(self):
        with self.assertRaises(ValueError):
            studio.sanitize_theme([])  # type: ignore[arg-type]

    def test_save_custom_replaces_duplicate_id(self):
        store = studio.ThemeStore(self.tmp / "themes.json")
        first = store.save_custom({"id": "custom-mine", "name": "One", "vars": {"accent": "#112233"}})
        second = store.save_custom({"id": "custom-mine", "name": "Two", "vars": {"accent": "#445566"}})
        self.assertEqual(first["id"], "custom-mine")
        self.assertEqual(second["id"], "custom-mine")
        custom = [t for t in store.list() if not t["builtin"]]
        self.assertEqual(len(custom), 1)
        self.assertEqual(custom[0]["name"], "Two")
        self.assertEqual(custom[0]["vars"]["accent"], "#445566")

    def test_import_share_code_sanitizes_and_replaces(self):
        store = studio.ThemeStore(self.tmp / "themes.json")
        raw = {
            "name": "Evil",
            "author": "x",
            "description": "y",
            "vars": {"accent": "expression(alert(1))", "glow_rgb": "1,2"},
        }
        code = "ORAIMO-THEME:" + __import__("base64").urlsafe_b64encode(json.dumps(raw).encode()).decode().rstrip("=")
        imported = store.import_payload(code)
        self.assertEqual(imported["vars"]["accent"], "#82e600")
        self.assertEqual(imported["vars"]["glow_rgb"], "130, 230, 0")
        count = len([t for t in store.list() if not t["builtin"]])
        store.import_payload(code)
        self.assertEqual(len([t for t in store.list() if not t["builtin"]]), count)


class SettingsStoreTests(_TempStores):
    def test_update_validates_and_is_atomic_on_partial_failure(self):
        path = self.tmp / "settings.json"
        store = studio.SettingsStore(path)
        before = store.get()
        with self.assertRaises(ValueError):
            store.update({"hooks_enabled": False, "poll_interval_ms": "not-a-number"})
        self.assertEqual(store.get(), before)
        self.assertFalse(path.exists())

    def test_update_rejects_bad_types(self):
        store = studio.SettingsStore(self.tmp / "settings.json")
        for patch in (
            {"hooks_enabled": "false"},
            {"dev_mode": 1},
            {"notifications": None},
            {"theme_id": ""},
            {"theme_id": 5},
            {"poll_interval_ms": True},
            {"poll_interval_ms": float("nan")},
            {"poll_interval_ms": float("inf")},
            {"shortcuts": []},
            {"shortcuts": {"anc_cycle": 5}},
            {"shortcuts": {"": "Ctrl+Alt+A"}},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                store.update(patch)

    def test_update_clamps_number_and_merges_shortcuts(self):
        store = studio.SettingsStore(self.tmp / "settings.json")
        res = store.update({
            "poll_interval_ms": 999999,
            "shortcuts": {"anc_cycle": "Ctrl+Shift+A"},
            "hooks_enabled": False,
        })
        self.assertEqual(res["poll_interval_ms"], 15000)
        self.assertFalse(res["hooks_enabled"])
        self.assertEqual(res["shortcuts"]["anc_cycle"], "Ctrl+Shift+A")
        self.assertIn("game_toggle", res["shortcuts"])
        res2 = store.update({"poll_interval_ms": 1})
        self.assertEqual(res2["poll_interval_ms"], 1000)


class ProfileAndHookTests(_TempStores):
    def test_profile_sanitizes_fields_and_clamps_eq(self):
        store = studio.ProfileStore(self.tmp / "profiles.json")
        saved = store.save({
            "id": "gaming",
            "name": "My Profile",
            "icon": "fa fa-trash",
            "anc": True,
            "eq_mode": True,
            "eq_values": [15, -20, "x", 0, 1, 2, 3, 4, 5, 10],
            "game": "yes",
            "space": True,
        })
        self.assertNotEqual(saved["id"], "gaming")
        self.assertRegex(saved["id"], r"^prof-[a-f0-9]+$")
        self.assertEqual(saved["icon"], "star")
        self.assertIsNone(saved["anc"])
        self.assertIsNone(saved["eq_mode"])
        self.assertIsNone(saved["eq_values"])
        self.assertIsNone(saved["game"])
        self.assertTrue(saved["space"])

        clamp = store.save({
            "name": "Clamp",
            "eq_values": [15, -20, 0, 0, 0, 0, 0, 0, 0, 10],
        })
        self.assertEqual(clamp["eq_values"], [10, -10, 0, 0, 0, 0, 0, 0, 0, 10])

        speaker_game = store.save({"name": "Speaker game", "eq_mode": 8})
        self.assertEqual(speaker_game["eq_mode"], 8)
        self.assertIsNone(store.save({"name": "Too high", "eq_mode": 9})["eq_mode"])
        self.assertIsNone(store.save({"name": "Too low", "eq_mode": 0})["eq_mode"])

    def test_hook_save_rejects_unknown_values(self):
        hooks = studio.HookEngine(self.tmp / "hooks.json")
        for bad in (
            {"trigger": "drop_tables"},
            {"condition": "never"},
            {"action": "rm_rf"},
            {"enabled": "yes"},
            [],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                hooks.save(bad)  # type: ignore[arg-type]

    def test_hook_save_normalizes_and_replaces(self):
        hooks = studio.HookEngine(self.tmp / "hooks.json")
        first = hooks.save({"id": "hook-mine", "name": "A", "trigger": "connect", "action": "notify", "action_value": "hi"})
        second = hooks.save({"id": "hook-mine", "name": "B", "trigger": "manual", "action": "notify", "action_value": "yo"})
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len([h for h in hooks.list() if h.get("id") == "hook-mine"]), 1)
        self.assertEqual(second["action_value"], "yo")

    def test_hook_bad_condition_values_do_not_raise(self):
        hook = {"condition": "battery_below", "condition_value": "not-a-number"}
        self.assertFalse(studio.HookEngine._check_condition(hook, {"battery": {"left": 10, "right": 20}}))
        hook = {"condition": "anc_is", "condition_value": "abc"}
        self.assertFalse(studio.HookEngine._check_condition(hook, {"anc": 1}))
        self.assertFalse(studio.HookEngine._check_condition({"condition": "battery_below"}, {"battery": "oops"}))

    def test_observe_state_malformed_battery_and_condition_is_safe(self):
        hooks = studio.HookEngine(self.tmp / "hooks.json")
        calls = []
        hooks.save({
            "id": "hook-bad-cond",
            "name": "Bad cond",
            "enabled": True,
            "trigger": "battery_below",
            "trigger_value": 30,
            "condition": "anc_is",
            "condition_value": "not-an-int",
            "action": "notify",
            "action_value": "x",
        })
        runner = lambda action, value: calls.append((action, value)) or "ok"
        hooks.observe_state({"connected": True, "battery": {"left": 10, "right": 20}}, True, runner)
        hooks.observe_state({"connected": True, "battery": {"left": 5, "right": 20}}, True, runner)
        self.assertEqual(calls, [])


class OtaParsingTests(unittest.TestCase):
    def test_check_firmware_rejects_non_dict_payload(self):
        result = {"ok": False}
        with mock.patch.object(ota, "_http_post_json", return_value=["not", "a", "dict"]):
            res = ota.check_firmware("323P", "1.0.0")
        self.assertFalse(res["ok"])
        self.assertIn("unexpected response format", res["error"])
        self.assertFalse(res["has_update"])
        self.assertEqual(result["ok"], False)

    def test_check_firmware_filters_non_dict_ota_items(self):
        payload = {
            "data": {
                "id": 7,
                "ota_param": [
                    None,
                    "garbage",
                    {"version": "1.2.0", "file_link": "https://example.invalid/a.bin", "en_content": "a"},
                    {"version": "1.10.0", "file_link": "https://example.invalid/b.bin", "en_content": "b"},
                ],
            }
        }
        with mock.patch.object(ota, "_http_post_json", return_value=payload):
            res = ota.check_firmware("323P", "1.0.0")
        self.assertTrue(res["ok"])
        self.assertEqual(res["ota_count"], 2)
        self.assertEqual(res["latest_version"], "v1.10.0")
        self.assertTrue(res["has_update"])
        self.assertEqual(res["release_notes"], "b")

    def test_check_firmware_with_no_valid_items(self):
        payload = {"data": {"ota_param": [None, "x", {}]}}
        with mock.patch.object(ota, "_http_post_json", return_value=payload):
            res = ota.check_firmware("323P", "1.0.0")
        self.assertTrue(res["ok"])
        self.assertFalse(res["has_update"])
        self.assertEqual(res["latest_version"], "")

    def test_check_firmware_handles_network_errors(self):
        with mock.patch.object(ota, "_http_post_json", side_effect=urllib.error.URLError("offline")):
            res = ota.check_firmware("323P", "1.0.0")
        self.assertFalse(res["ok"])
        self.assertIn("Cloud check failed", res["error"])


class TrayConfigTests(_TempStores):
    def test_api_base_env_and_fallback(self):
        with mock.patch.dict(os.environ, {"SPACEBUDS_WEB_PORT": "8799"}):
            self.assertEqual(tray.api_base(), "http://127.0.0.1:8799")
        with mock.patch.dict(os.environ, {"SPACEBUDS_WEB_PORT": "not-a-port"}):
            self.assertEqual(tray.api_base(), "http://127.0.0.1:8737")
        with mock.patch.dict(os.environ, {"SPACEBUDS_WEB_PORT": "0"}):
            self.assertEqual(tray.api_base(), "http://127.0.0.1:8737")

    def test_load_shortcuts_merges_and_ignores_invalid(self):
        path = self.tmp / "settings.json"
        path.write_text(json.dumps({"shortcuts": {"anc_cycle": "Ctrl+Shift+A", "game_toggle": 5, "open_app": "  "}}), encoding="utf-8")
        sc = tray.load_shortcuts(path)
        self.assertEqual(sc["anc_cycle"], "Ctrl+Shift+A")
        self.assertEqual(sc["game_toggle"], tray.DEFAULT_SHORTCUTS["game_toggle"])
        self.assertEqual(sc["open_app"], tray.DEFAULT_SHORTCUTS["open_app"])
        missing = tray.load_shortcuts(self.tmp / "nope.json")
        self.assertEqual(missing, tray.DEFAULT_SHORTCUTS)

    def test_hotkey_combo_normalizes(self):
        self.assertEqual(tray.hotkey_combo("Ctrl + Alt + A"), "ctrl+alt+a")
        self.assertEqual(tray.hotkey_combo("Control+Win+O"), "ctrl+windows+o")
        self.assertIsNone(tray.hotkey_combo("  "))
        self.assertIsNone(tray.hotkey_combo(""))

    def test_requests_follow_current_port_environment(self):
        payload = json.dumps({"ok": True}).encode()
        ctx = mock.MagicMock()
        ctx.__enter__.return_value.read.return_value = payload
        with mock.patch.dict(os.environ, {"SPACEBUDS_WEB_PORT": "8799"}), \
                mock.patch.object(tray.urllib.request, "urlopen", return_value=ctx) as urlopen:
            self.assertEqual(tray._get("/api/state"), {"ok": True})
            arg = urlopen.call_args[0][0]
            url = arg.full_url if hasattr(arg, "full_url") else arg
            self.assertEqual(url, "http://127.0.0.1:8799/api/state")
            self.assertEqual(tray._post("/api/anc", {"mode": 1}), {"ok": True})
            arg = urlopen.call_args[0][0]
            url = arg.full_url if hasattr(arg, "full_url") else arg
            self.assertEqual(url, "http://127.0.0.1:8799/api/anc")


class HandlerBodyTests(unittest.TestCase):
    def _handler(self, body: bytes | None, header: str | None) -> server.Handler:
        h = object.__new__(server.Handler)
        h.headers = email.message.Message()
        if header is not None:
            h.headers["Content-Length"] = header
        h.rfile = io.BytesIO(body or b"")
        return h

    def test_body_rejects_malformed_and_non_object(self):
        self.assertEqual(self._handler(b'["a"]', "5")._body(), {})
        self.assertEqual(self._handler(b"null", "4")._body(), {})
        self.assertEqual(self._handler(b"{bad", "4")._body(), {})
        self.assertEqual(self._handler(b"{}", "-1")._body(), {})
        self.assertEqual(self._handler(b"{}", "abc")._body(), {})
        self.assertEqual(self._handler(b"{}", str(server.Handler.MAX_BODY_BYTES + 1))._body(), {})
        self.assertEqual(self._handler(b'{"x": 1}', "8")._body(), {"x": 1})


class _FakeController:
    def __init__(self, tmp: pathlib.Path):
        self.themes = studio.ThemeStore(tmp / "themes.json")
        self.settings = studio.SettingsStore(tmp / "settings.json")
        self.profiles = studio.ProfileStore(tmp / "profiles.json")
        self.hooks = studio.HookEngine(tmp / "hooks.json")
        self.calls: list[tuple[str, str]] = []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def unexpected(*args, **kwargs):
            raise AssertionError(f"unexpected controller call: {name}{args}")

        return unexpected

    def dev_diagnostics(self):
        raise RuntimeError("diagnostics boom")

    def run_hook(self, hook, reason="manual"):
        def runner(action, value):
            self.calls.append((str(action), str(value)))
            return f"ran {action}"

        return self.hooks.execute_hook(hook, {}, runner, reason=reason)

    def dev_send_command(self, opcode, hex_payload=""):
        return server.Controller.dev_send_command(self, opcode, hex_payload)

    def _run(self, action):
        raise AssertionError("hardware _run must not be reached for rejected requests")


class ApiHardeningTests(_TempStores):
    def setUp(self) -> None:
        super().setUp()
        self.fake = _FakeController(self.tmp)

        class QuietHandler(server.Handler):
            def log_message(self, fmt, *args):
                pass

        QuietHandler.controller = self.fake  # type: ignore[attr-defined]
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        self.thread = None  # type: ignore[assignment]
        super().tearDown()

    def req(self, path: str, method: str = "GET", payload=None, raw: bytes | None = None):
        data = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                body = res.read()
                return res.status, json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            body = exc.read()
            try:
                parsed = json.loads(body)
            except ValueError:
                parsed = body.decode("utf-8", "replace")
            return exc.code, parsed

    def post(self, path: str, payload=None, raw: bytes | None = None):
        return self.req(path, "POST", payload=payload, raw=raw)

    def test_settings_validation_errors_and_valid_patch(self):
        for payload in (
            {"hooks_enabled": "false"},
            {"dev_mode": 1},
            {"notifications": None},
            {"poll_interval_ms": True},
            {"poll_interval_ms": "fast"},
            {"theme_id": "missing-theme"},
            {"shortcuts": {"anc_cycle": 12}},
        ):
            with self.subTest(payload=payload):
                status, body = self.post("/api/settings", payload)
                self.assertEqual(status, 400, body)
                self.assertFalse(body.get("ok", True))

        status, body = self.post("/api/settings", {"poll_interval_ms": 999999, "hooks_enabled": False})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["settings"]["poll_interval_ms"], 15000)
        self.assertFalse(body["settings"]["hooks_enabled"])

        status, body = self.post("/api/settings", raw=b"{not json")
        self.assertEqual(status, 200, body)  # empty patch is a no-op, not a crash
        self.assertEqual(body["settings"]["poll_interval_ms"], 15000)

    def test_boolean_and_enum_routes_reject_bad_types(self):
        for path, payload in (
            ("/api/find", {}),
            ("/api/find", {"on": "false"}),
            ("/api/find", {"on": 1}),
            ("/api/dual", {}),
            ("/api/dual", {"on": "true"}),
            ("/api/keys", {"ear": True, "gesture": 1, "action": 1}),
            ("/api/keys", {"ear": 1, "gesture": 9, "action": 1}),
            ("/api/keys", {"ear": 1, "gesture": 1, "action": 999}),
            ("/api/keys/mode", {"ear": 3, "mode": 1}),
            ("/api/keys/mode", {"ear": 1, "mode": True}),
            ("/api/anc", {"mode": True}),
            ("/api/anc", {"mode": 5}),
            ("/api/eq", {"mode": 6, "values": [1, 2]}),
            ("/api/eq", {"mode": 6, "values": [True] * 10}),
            ("/api/eq", {"mode": 0}),
            ("/api/eq", {"mode": 9}),
            ("/api/eq", {"mode": True}),
            ("/api/variant", {"color_index": True}),
            ("/api/model", {"device_type": True}),
            ("/api/model", {"device_type": 999999}),
            ("/api/model", {"device_type": -1}),
            ("/api/reconnect", {"port": 3}),
            ("/api/hooks", {"trigger": "nope"}),
            ("/api/hooks", {"action": "nope"}),
            ("/api/hooks", {"enabled": "yes"}),
        ):
            with self.subTest(path=path, payload=payload):
                status, body = self.post(path, payload)
                self.assertEqual(status, 400, (path, payload, body))

    def test_name_validation(self):
        for payload in (
            {"name": ""},
            {"name": "   "},
            {"name": "x" * 33},
            {"name": "bad\x07name"},
            {"name": "é" * 17},
            {"name": 123},
        ):
            with self.subTest(payload=payload):
                status, body = self.post("/api/name", payload)
                self.assertEqual(status, 400, body)
        status, body = self.post("/api/name", raw=b'{"name":"\\ud800"}')
        self.assertEqual(status, 400, body)

    def test_dev_endpoints_validation(self):
        for payload in (
            {"opcode": 256},
            {"opcode": -1},
            {"opcode": True},
            {"opcode": "zz"},
            {"opcode": "0x03", "payload": 123},
            {"opcode": "0x03", "payload": "zz"},
            {"opcode": "0x03", "payload": "0"},
            {"opcode": "0xE1", "payload": "00"},
        ):
            with self.subTest(payload=payload):
                status, body = self.post("/api/dev/command", payload)
                self.assertEqual(status, 400, body)
                self.assertFalse(body.get("ok", True))

        status, body = self.req("/api/dev/packets?since=abc")
        self.assertEqual(status, 400, body)
        status, body = self.req("/api/dev/packets?since=-1")
        self.assertEqual(status, 400, body)
        self.assertFalse(body.get("ok", True))

    def test_theme_and_hook_routes(self):
        status, body = self.post("/api/themes", {
            "name": "<b>x</b>",
            "vars": {"accent": "red; background:url(x)", "glow_rgb": "999,0,0"},
        })
        self.assertEqual(status, 200, body)
        theme = body["theme"]
        self.assertEqual(theme["vars"]["accent"], "#82e600")
        self.assertEqual(theme["vars"]["glow_rgb"], "130, 230, 0")
        self.assertNotIn("<", theme["vars"]["glow_rgb"])

        status, body = self.post("/api/themes", {"id": theme["id"], "name": "Renamed", "vars": {"accent": "#123456"}})
        self.assertEqual(status, 200, body)
        custom = [t for t in body["themes"] if not t["builtin"] and t["id"] == theme["id"]]
        self.assertEqual(len(custom), 1)
        self.assertEqual(custom[0]["name"], "Renamed")
        self.assertEqual(custom[0]["vars"]["accent"], "#123456")

        status, body = self.post("/api/hooks", {
            "name": "Manual rule",
            "enabled": True,
            "trigger": "manual",
            "condition": "none",
            "action": "notify",
            "action_value": "hello",
        })
        self.assertEqual(status, 200, body)
        hook_id = body["hook"]["id"]
        status, body = self.post("/api/hooks/run", {"id": hook_id})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"], body)
        self.assertEqual(self.fake.calls, [("notify", "hello")])
        logs = self.fake.hooks.logs()
        self.assertTrue(logs and logs[0]["hook"] == "Manual rule")

    def test_get_unexpected_error_returns_json_500(self):
        status, body = self.req("/api/dev/diagnostics")
        self.assertEqual(status, 500)
        self.assertIn("RuntimeError", body["error"])
        self.assertIn("boom", body["error"])

    def test_get_dev_packets_valid_since(self):
        studio.PACKET_LOG.record("JL", "tx", 0x03, b"\x01\x02")
        items = studio.PACKET_LOG.list()
        since = items[-1]["id"] - 1
        status, body = self.req(f"/api/dev/packets?since={since}")
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"])
        self.assertIsInstance(body["packets"], list)

    def _raw_http(self, method: str, path: str, headers: dict[str, str], body: bytes | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers)
            res = conn.getresponse()
            data = res.read()
            return res.status, json.loads(data) if data else None
        finally:
            conn.close()

    def test_http_host_origin_and_content_type_guards(self):
        port = self.httpd.server_address[1]

        # Forged Host (DNS rebinding) is rejected for reads and writes.
        for method, path, body in (
            ("GET", "/api/settings", None),
            ("POST", "/api/settings", b'{"hooks_enabled": false}'),
        ):
            with self.subTest(method=method):
                status, data = self._raw_http(
                    method,
                    path,
                    {"Host": f"evil.example:{port}", "Content-Type": "application/json"},
                    body,
                )
                self.assertEqual(status, 403, data)
                self.assertFalse(data.get("ok", True))
        self.assertTrue(self.fake.settings.get()["hooks_enabled"])

        # Foreign or malformed Origin is rejected on both GET and POST.
        for origin in (
            "https://evil.example",
            "null",
            "",
            f"http://127.0.0.1:{port + 1}",
            f"https://127.0.0.1:{port}",
        ):
            with self.subTest(origin=origin):
                status, data = self._raw_http(
                    "POST",
                    "/api/settings",
                    {"Origin": origin, "Content-Type": "application/json"},
                    b'{"hooks_enabled": false}',
                )
                self.assertEqual(status, 403, data)
                status, data = self._raw_http("GET", "/api/settings", {"Origin": origin})
                self.assertEqual(status, 403, data)
        self.assertTrue(self.fake.settings.get()["hooks_enabled"])

        # A simple cross-origin text/plain POST never reaches the handler.
        status, data = self._raw_http(
            "POST",
            "/api/settings",
            {"Origin": "https://evil.example", "Content-Type": "text/plain"},
            b'{"hooks_enabled": false}',
        )
        self.assertEqual(status, 403, data)

        # POST requires an application/json Content-Type.
        for ctype in (None, "text/plain", "application/x-www-form-urlencoded", "application/jsonp"):
            with self.subTest(ctype=ctype):
                headers = {"Origin": f"http://127.0.0.1:{port}"}
                if ctype is not None:
                    headers["Content-Type"] = ctype
                status, data = self._raw_http(
                    "POST", "/api/settings", headers, b'{"hooks_enabled": false}'
                )
                self.assertEqual(status, 415, data)
        self.assertTrue(self.fake.settings.get()["hooks_enabled"])

        # localhost + charset-bearing JSON is accepted.
        status, data = self._raw_http(
            "POST",
            "/api/settings",
            {
                "Host": f"localhost:{port}",
                "Origin": f"http://localhost:{port}",
                "Content-Type": "application/json; charset=utf-8",
            },
            b'{"hooks_enabled": false}',
        )
        self.assertEqual(status, 200, data)
        self.assertFalse(data["settings"]["hooks_enabled"])

        # Missing Host is rejected as well.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.putrequest("GET", "/api/settings", skip_host=True)
            conn.endheaders()
            res = conn.getresponse()
            data = json.loads(res.read())
            self.assertEqual(res.status, 403, data)
        finally:
            conn.close()

    def _raw_response(self, method: str, path: str, headers: dict[str, str]):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        try:
            conn.request(method, path, headers=headers)
            res = conn.getresponse()
            body = res.read()
            return res.status, {k.lower(): v for k, v in res.getheaders()}, body
        finally:
            conn.close()

    def test_security_headers_and_server_banner(self):
        port = self.httpd.server_address[1]
        for path, ctype in (("/api/settings", "application/json"), ("/index.html", "text/html")):
            with self.subTest(path=path):
                status, headers, body = self._raw_response("GET", path, {"Host": f"127.0.0.1:{port}"})
                self.assertEqual(status, 200)
                self.assertTrue(headers.get("content-type", "").startswith(ctype), headers)
                self.assertEqual(headers.get("server"), "oraimo-sound")
                self.assertNotIn("Python", headers.get("server", ""))
                self.assertEqual(headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(headers.get("x-frame-options"), "DENY")
                self.assertEqual(headers.get("referrer-policy"), "no-referrer")
                csp = headers.get("content-security-policy", "")
                self.assertIn("default-src 'self'", csp)
                self.assertIn("script-src 'self'", csp)
                self.assertIn("'wasm-unsafe-eval'", csp)
                self.assertIn("'unsafe-eval'", csp)
                self.assertIn("style-src 'self' 'unsafe-inline'", csp)
                self.assertIn("connect-src 'self'", csp)
                self.assertIn("object-src 'none'", csp)
                self.assertIn("base-uri 'none'", csp)
                self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn(b"icons-fallback.js", body)

        # Rejected requests still carry the headers and do not leak a traceback.
        status, headers, body = self._raw_response("GET", "/api/settings", {"Host": "evil.example"})
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body)["error"], "forbidden host")
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("server"), "oraimo-sound")
        self.assertIn("default-src 'self'", headers.get("content-security-policy", ""))

    def test_ports_route_attaches_product_artwork(self):
        product = catalog.by_product_id(37)
        self.assertIsNotNone(product)
        raw_ports = [
            {"port": "COM4", "is_bt": True, "direction": "outgoing", "device_type": 3231, "mac": "AA:BB:CC:DD:EE:01"},
            {"port": "COM5", "is_bt": False, "mac": "AA:BB:CC:DD:EE:02"},
        ]
        beacons = [{"ble_address": "AA:BB:CC:DD:EE:03", "product_id": 37, "color_index": 1}]
        with (
            mock.patch.object(server.transport, "list_serial_ports", return_value=raw_ports),
            mock.patch.object(server.transport, "scan_ble_beacons", return_value=beacons),
        ):
            status, body = self.req("/api/ports?scan=1")
        self.assertEqual(status, 200, body)
        ports = {p["device"]: p for p in body["ports"]}
        com4 = ports["COM4"]
        self.assertEqual(com4["model_name"], product["name"])
        self.assertEqual(com4["thumb"], product["variants"][0]["case_img"])
        self.assertEqual(com4["product_id"], product["product_id"])
        self.assertTrue(com4["recommended"])
        self.assertNotIn("thumb", ports["COM5"])
        beacon = body["beacons"][0]
        self.assertEqual(beacon["thumb"], product["variants"][1]["case_img"])
        self.assertEqual(beacon["name"], product["name"])
        self.assertEqual(beacon["model_name"], product["name"])


class CustomEqAndVariantStoreTests(_TempStores):
    def test_custom_eq_load_tolerates_malformed_files(self):
        path = self.tmp / "custom_eq.json"
        for content in ("[]", "null", '"str"', '{"presets": null}', '{"presets": "abc"}', "{bad"):
            with self.subTest(content=content):
                path.write_text(content, encoding="utf-8")
                self.assertEqual(server.CustomEqStore(str(path)).list(), [])

        path.write_text(json.dumps({"presets": [
            {"index": True, "values": [0] * 10},
            {"index": 1, "values": ["0"] * 10},
            {"index": 2, "values": [0] * 9},
            {"index": 3.5, "values": [0] * 10},
            {"index": 4, "values": [15, -20, 0, 0, 0, 0, 0, 0, 0, 10]},
            "garbage",
        ]}), encoding="utf-8")
        presets = server.CustomEqStore(str(path)).list()
        self.assertEqual(len(presets), 1)
        self.assertEqual(presets[0]["index"], 4)
        self.assertEqual(presets[0]["values"], [10, -10, 0, 0, 0, 0, 0, 0, 0, 10])

    def test_custom_eq_add_and_remove_roll_back_on_save_failure(self):
        store = server.CustomEqStore(str(self.tmp / "custom_eq.json"))
        with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.add([1] * 10)
        self.assertEqual(store.list(), [])

        added = store.add([1] * 10)
        self.assertEqual(added["index"], 1)
        with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.remove(1)
        self.assertEqual(len(store.list()), 1)
        store.remove(1)
        self.assertEqual(store.list(), [])

    def test_custom_eq_is_scoped_per_device_and_migrates_legacy_files(self):
        path = self.tmp / "nested" / "custom_eq.json"
        legacy = {"device": "08E4DF1179DA", "presets": [{"index": 1, "values": [1] * 10}]}
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(legacy), encoding="utf-8")

        store = server.CustomEqStore(str(path))
        self.assertEqual([p["index"] for p in store.list()], [1])
        self.assertEqual(store.list("AA:BB:CC:DD:EE:01_3231"), [])

        added = store.add([2] * 10, "AA:BB:CC:DD:EE:01_3231")
        self.assertEqual(added["index"], 1)
        self.assertEqual([p["values"][0] for p in store.list("AA:BB:CC:DD:EE:01_3231")], [2])
        self.assertEqual([p["values"][0] for p in store.list()], [1])
        self.assertEqual([p["values"][0] for p in store.list("11:22:33:44:55:66_104")], [])

        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["version"], 2)
        self.assertEqual(set(saved["devices"]), {"", "AA:BB:CC:DD:EE:01_3231"})

        store.remove(1, "AA:BB:CC:DD:EE:01_3231")
        self.assertEqual(store.list("AA:BB:CC:DD:EE:01_3231"), [])
        self.assertEqual(len(store.list()), 1)

        # Keys are trimmed and safe to use as JSON object keys.
        store.add([3] * 10, "  dev  ")
        self.assertEqual(len(store.list("dev")), 1)

        # Removing an index owned by another device does not touch this one.
        with self.assertRaises(server.DeviceError):
            store.remove(2, "dev")

    def test_custom_eq_failure_rolls_back_only_the_target_device(self):
        store = server.CustomEqStore(str(self.tmp / "custom_eq.json"))
        store.add([1] * 10, "dev-a")
        with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.add([2] * 10, "dev-b")
        self.assertEqual(store.list("dev-b"), [])
        self.assertEqual(len(store.list("dev-a")), 1)

    def test_runtime_paths_env_overrides_and_cache_location(self):
        self.assertEqual(
            runtime_paths.resolve_data_dir({"SPACEBUDS_DATA_DIR": str(self.tmp / "data")}),
            self.tmp / "data",
        )
        self.assertEqual(
            runtime_paths.resolve_cache_dir(
                self.tmp / "d", {"SPACEBUDS_CACHE_DIR": str(self.tmp / "cache")}
            ),
            self.tmp / "cache",
        )
        isolated = self.tmp / "user-data"
        self.assertEqual(runtime_paths.resolve_cache_dir(isolated, {}), isolated / "cache")
        self.assertEqual(
            runtime_paths.resolve_cache_dir(runtime_paths.PACKAGE_DIR, {}),
            runtime_paths.PACKAGE_DIR / ".cache",
        )
        self.assertTrue(runtime_paths.UI_ROOT.is_dir())
        self.assertTrue(runtime_paths.is_source_checkout())

    def test_variant_store_skips_corrupt_entries(self):
        path = self.tmp / "variants.json"
        path.write_text(json.dumps({"a": 1, "b": "bad", "c": True, "d": "2"}), encoding="utf-8")
        store = server.VariantStore(str(path))
        self.assertEqual(store.items, {"a": 1, "d": 2})

    def test_variant_store_rolls_back_on_save_failure(self):
        store = server.VariantStore(str(self.tmp / "variants.json"))
        with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.set("k", 2)
        self.assertEqual(store.items, {})
        store.set("k", 1)
        with mock.patch.object(store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.set("k", 2)
        self.assertEqual(store.items, {"k": 1})


class StoreRollbackTests(_TempStores):
    def test_theme_profile_hook_mutations_roll_back_on_save_failure(self):
        themes = studio.ThemeStore(self.tmp / "themes.json")
        with mock.patch.object(themes, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                themes.save_custom({"name": "Unsaved"})
        self.assertEqual([t for t in themes.list() if not t.get("builtin")], [])

        saved_theme = themes.save_custom({"name": "Saved"})
        text = "ORAIMO-THEME:" + base64.urlsafe_b64encode(
            json.dumps({"name": "Imported", "vars": {"accent": "#112233"}}).encode()
        ).decode().rstrip("=")
        with mock.patch.object(themes, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                themes.import_payload(text)
        self.assertNotIn("Imported", [t["name"] for t in themes.list()])
        with mock.patch.object(themes, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                themes.delete(saved_theme["id"])
        self.assertIsNotNone(themes.get(saved_theme["id"]))

        profiles = studio.ProfileStore(self.tmp / "profiles.json")
        with mock.patch.object(studio, "_save_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                profiles.save({"name": "Unsaved"})
        self.assertEqual([p for p in profiles.list() if not p.get("builtin")], [])
        saved_profile = profiles.save({"name": "Saved"})
        with mock.patch.object(studio, "_save_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                profiles.delete(saved_profile["id"])
        self.assertIsNotNone(profiles.get(saved_profile["id"]))

        hooks = studio.HookEngine(self.tmp / "hooks.json")
        before = [h["id"] for h in hooks.list()]
        with mock.patch.object(studio, "_save_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                hooks.save({"id": "h-unsaved", "name": "Unsaved", "trigger": "manual", "action": "notify"})
        self.assertEqual([h["id"] for h in hooks.list()], before)
        hooks.save({"id": "h-saved", "name": "Saved", "trigger": "manual", "action": "notify"})
        with mock.patch.object(studio, "_save_json", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                hooks.delete("h-saved")
        self.assertIn("h-saved", [h["id"] for h in hooks.list()])


class SettingsStoreInitTests(_TempStores):
    def test_init_merges_partial_shortcuts_and_sanitizes_bad_values(self):
        path = self.tmp / "settings.json"
        path.write_text(json.dumps({"shortcuts": {"anc_cycle": "Ctrl+X"}}), encoding="utf-8")
        data = studio.SettingsStore(path).get()
        self.assertEqual(data["shortcuts"]["anc_cycle"], "Ctrl+X")
        self.assertEqual(data["shortcuts"]["game_toggle"], studio.DEFAULT_SETTINGS["shortcuts"]["game_toggle"])
        self.assertEqual(data["shortcuts"]["open_app"], studio.DEFAULT_SETTINGS["shortcuts"]["open_app"])

        path.write_text(json.dumps({
            "shortcuts": None,
            "poll_interval_ms": "bad",
            "hooks_enabled": "yes",
            "dev_mode": False,
            "theme_id": 5,
        }), encoding="utf-8")
        store = studio.SettingsStore(path)
        data = store.get()
        self.assertEqual(data["shortcuts"], studio.DEFAULT_SETTINGS["shortcuts"])
        self.assertEqual(data["poll_interval_ms"], 2500)
        self.assertTrue(data["hooks_enabled"])
        self.assertFalse(data["dev_mode"])
        self.assertEqual(data["theme_id"], "oraimo-legacy")

        res = store.update({"shortcuts": {"anc_cycle": "Ctrl+Y"}})
        self.assertEqual(res["shortcuts"]["anc_cycle"], "Ctrl+Y")
        self.assertIn("game_toggle", res["shortcuts"])


class FirmwareCheckCacheTests(unittest.TestCase):
    def _controller(self, wav: str = "1.0.0"):
        ctrl = object.__new__(server.Controller)
        ctrl.port = None
        ctrl.selected_device_type = 340
        ctrl._info = {"firmware": wav}
        ctrl._last_state = None
        ctrl.buds = None
        ctrl.connected = False
        ctrl._fw_check_cache = {}
        ctrl.lock = threading.Lock()
        ctrl._current_product = lambda: catalog.resolve_device(device_type=340)
        ctrl._live = lambda: False
        return ctrl

    def test_cache_hit_recomputes_has_update_for_current_firmware(self):
        ctrl = self._controller("1.0.0")
        calls = []

        def fake_check(tn, current_version=""):
            calls.append(current_version)
            return {
                "ok": True,
                "current_version": current_version,
                "latest_version": "v2.0.0",
                "has_update": ota.compare_versions(current_version, "v2.0.0"),
                "file_link": "https://audio.oraimo.com/a.ufw",
                "error": None,
            }

        with mock.patch.object(ota, "check_firmware", side_effect=fake_check):
            first = ctrl.firmware_check(force=False)
            self.assertTrue(first["has_update"])
            self.assertEqual(calls, ["1.0.0"])

            ctrl._info["firmware"] = "3.0.0"
            second = ctrl.firmware_check(force=False)
            self.assertFalse(second["has_update"])
            self.assertEqual(second["current_version"], "3.0.0")
            self.assertEqual(calls, ["1.0.0"])

            ctrl._info = {"firmware": None}
            third = ctrl.firmware_check(force=False)
            self.assertFalse(third["has_update"])
            self.assertEqual(third["current_version"], "")

        self.assertFalse(server.Controller._has_cached_update("3.0.0", {"ok": True, "file_link": "x", "latest_version": "v2.0.0"}))
        self.assertTrue(server.Controller._has_cached_update("1.0.0", {"ok": True, "file_link": "x", "latest_version": "v2.0.0"}))


class OtaJobRaceTests(unittest.TestCase):
    def _kwargs(self):
        return dict(
            dev_getter=lambda: None,
            pause_poll_cb=lambda p: None,
            ota_tn="X",
            current_version="1.0.0",
            battery={"left": 90, "right": 90},
            form_factor="in_ear",
            chip="BT",
            device_type=330,
            confirmed=True,
        )

    def test_concurrent_start_update_has_single_winner(self):
        mgr = ota.OtaJobManager()
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def fake_check(tn, current_version=""):
            calls.append(current_version)
            entered.set()
            release.wait(2)
            return {
                "ok": True,
                "has_update": True,
                "latest_version": "v9.9.9",
                "file_link": "https://audio.oraimo.com/fw.bin",
            }

        def fake_dl(*args, **kwargs):
            raise RuntimeError("stop worker")

        results = []

        def go():
            results.append(mgr.start_update(**self._kwargs()))

        with mock.patch.object(ota, "check_firmware", side_effect=fake_check), \
                mock.patch.object(ota, "_download_verified_firmware", side_effect=fake_dl):
            t1 = threading.Thread(target=go)
            t1.start()
            self.assertTrue(entered.wait(2))
            t2 = threading.Thread(target=go)
            t2.start()
            t2.join(timeout=2)
            self.assertFalse(t2.is_alive())
            self.assertEqual(len(results), 1)
            self.assertFalse(results[0].get("ok"))
            self.assertIn("already running", results[0].get("error", ""))

            release.set()
            t1.join(timeout=2)
            self.assertFalse(t1.is_alive())
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(results), 2)
            self.assertTrue(results[1].get("ok"), results[1])
            if mgr._thread is not None:
                mgr._thread.join(timeout=2)
        self.assertFalse(mgr.status()["active"])

    def test_failed_preflight_releases_start_flag(self):
        mgr = ota.OtaJobManager()
        with mock.patch.object(ota, "check_firmware", return_value={"ok": True, "has_update": False}):
            res = mgr.start_update(**self._kwargs())
        self.assertFalse(res["ok"])
        self.assertFalse(mgr._starting)

        with mock.patch.object(ota, "check_firmware", return_value={
                "ok": True, "has_update": True, "latest_version": "v9.9.9",
                "file_link": "https://audio.oraimo.com/fw.bin"}), \
                mock.patch.object(ota, "_download_verified_firmware", side_effect=RuntimeError("stop worker")):
            res2 = mgr.start_update(**self._kwargs())
        self.assertTrue(res2["ok"], res2)
        if mgr._thread is not None:
            mgr._thread.join(timeout=2)
        self.assertFalse(mgr.status()["active"])


class EqModeValidationTests(unittest.TestCase):
    def _controller(self, device_type: int):
        ctrl = object.__new__(server.Controller)
        product = catalog.resolve_device(device_type=device_type)
        ctrl._current_product = lambda: product
        sent = []

        class _Dev:
            def set_eq(self, mode, values):
                sent.append((mode, list(values)))

            def read_eq(self):
                return {"mode": sent[-1][0], "values": sent[-1][1], "label": "x"}

        dev = _Dev()
        ctrl._run = lambda action: action(dev)
        ctrl.custom = mock.Mock()
        ctrl.custom.list.return_value = []
        return ctrl, sent

    def test_set_eq_rejects_modes_not_on_device(self):
        ctrl, sent = self._controller(340)
        for mode in (0, 7, 8, 9):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                server.Controller.set_eq(ctrl, mode, None)
        with self.assertRaises(ValueError):
            server.Controller.set_eq(ctrl, 6, None)
        with self.assertRaises(ValueError):
            server.Controller.set_eq(ctrl, 6, [1, 2])
        self.assertEqual(sent, [])

        server.Controller.set_eq(ctrl, 5, None)
        self.assertEqual(sent[-1][0], 5)
        self.assertEqual(len(sent[-1][1]), 10)

        ctrl6, sent6 = self._controller(340)
        server.Controller.set_eq(ctrl6, 6, [1, 2, 3, 4, 5, 6, 7, 8, 9, 99])
        self.assertEqual(sent6[-1], (6, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]))

    def test_balance_and_premium_modes_allowed_on_supported_devices(self):
        speaker, sent_s = self._controller(300)
        server.Controller.set_eq(speaker, 8, None)
        self.assertEqual(sent_s[-1][0], 8)

        premium, sent_p = self._controller(3231)
        server.Controller.set_eq(premium, 7, None)
        self.assertEqual(sent_p[-1][0], 7)
        self.assertEqual(len(sent_p[-1][1]), 10)

    def test_exclusive_block_is_advertised_on_every_device(self):
        modes = [1, 2, 3, 4, 5, 8]
        names = ["Movie", "Music", "News", "Sport", "Night", "Game"]
        curves = [p["values"] for p in catalog.PRESETS_SPEAKER]
        for dt, available in ((300, True), (3231, False)):
            product = catalog.resolve_device(device_type=dt)
            with self.subTest(device=product["name"]):
                ex = server.Controller._eq_exclusive(product)
                self.assertEqual(ex["section"], "Exclusive")
                self.assertEqual(ex["device"], "oraimo SpaceBox (300)")
                self.assertEqual(ex["tag"], "Exclusive to oraimo SpaceBox (300)")
                self.assertEqual(ex["subtitle"], "Only available on oraimo SpaceBox (300)")
                self.assertIs(ex["available"], available)
                self.assertEqual([p["mode"] for p in ex["presets"]], modes)
                self.assertEqual([p["name"] for p in ex["presets"]], names)
                self.assertEqual([p["values"] for p in ex["presets"]], curves)
                for preset in ex["presets"]:
                    self.assertEqual(preset["key"], preset["name"].lower())
                    self.assertEqual(len(preset["values"]), 10)
                    self.assertTrue(all(-10 <= v <= 10 for v in preset["values"]))

        for dt in (300, 3001, 3002, 3003, 680, 682, 687, 982):
            with self.subTest(speaker=dt):
                product = catalog.resolve_device(device_type=dt)
                self.assertTrue(server.Controller._eq_exclusive(product)["available"])
        for dt in (3231, 104, 340, 6311):
            with self.subTest(earbud=dt):
                product = catalog.resolve_device(device_type=dt)
                self.assertFalse(server.Controller._eq_exclusive(product)["available"])

    def test_eq_snapshot_carries_exclusive_block_on_speaker_and_earbud(self):
        for dt, available in ((300, True), (3231, False)):
            product = catalog.resolve_device(device_type=dt)
            ctrl = object.__new__(server.Controller)
            ctrl._current_product = lambda p=product: p
            dev = mock.Mock()
            dev.read_eq.return_value = {
                "mode": 1,
                "values": [0] * 10,
                "label": product["presets"][0]["name"],
            }
            with mock.patch.object(server.Controller, "_is_bt", staticmethod(lambda d: False)):
                snap = server.Controller._eq_snapshot(ctrl, dev)
            ex = snap["exclusive"]
            self.assertEqual(ex["section"], "Exclusive")
            self.assertIs(ex["available"], available)
            self.assertEqual([p["name"] for p in ex["presets"]], ["Movie", "Music", "News", "Sport", "Night", "Game"])
            # The main preset list is unchanged so clients decide de-duplication.
            self.assertEqual(snap["presets"][0]["name"], product["presets"][0]["name"])

    def test_exclusive_presets_use_native_modes_or_mode_6_curve(self):
        speaker, sent_s = self._controller(300)
        for preset in catalog.PRESETS_SPEAKER:
            server.Controller.set_eq(speaker, preset["id"], None)
            self.assertEqual(sent_s[-1], (preset["id"], preset["values"]))
        for dt in (3231, 340, 104):
            bud, sent_b = self._controller(dt)
            for preset in catalog.PRESETS_SPEAKER:
                server.Controller.set_eq(bud, 6, preset["values"])
                self.assertEqual(sent_b[-1], (6, preset["values"]))

    def test_jl_driver_accepts_eq_mode_8_and_rejects_unknown_modes(self):
        class _Tx:
            def __init__(self):
                self.rx = bytearray()
                self.tx = []

            @property
            def is_open(self):
                return True

            def write(self, data):
                self.tx.append(data)
                opcode = data[4]
                seq = data[7] if len(data) > 7 else 0
                self.rx.extend(
                    jl_rcsp.HEAD + bytes([0x00, opcode, 0, 2, 0, seq]) + bytes([jl_rcsp.TAIL])
                )
                return len(data)

            def read(self, size=4096, timeout=None):
                chunk = bytes(self.rx[:size])
                del self.rx[:size]
                return chunk

        buds = jl_rcsp.SpaceBuds.__new__(jl_rcsp.SpaceBuds)
        buds._tx = _Tx()
        buds._buf = bytearray()
        buds._seq = 0
        buds.notifications = []
        curve = catalog.PRESETS_SPEAKER[-1]["values"]
        with mock.patch.object(jl_rcsp.SpaceBuds, "_read_for", lambda self, s: []):
            buds.set_eq(8, curve)
        frame = buds._tx.tx[-1]
        self.assertEqual(frame[4], jl_rcsp.OP_SET_SYS_INFO)
        body = frame[7:-1]
        self.assertEqual(body[1:5], b"\xff\x0c\x04\x08")
        self.assertEqual(list(body[5:]), [v & 0xFF for v in curve])
        with self.assertRaises(jl_rcsp.DeviceError):
            buds.set_eq(9, curve)
        self.assertEqual(len(buds._tx.tx), 1)

    def test_set_anc_rejects_invalid_mode_without_device_io(self):
        ctrl = object.__new__(server.Controller)

        def _unexpected(action):
            raise AssertionError("set_anc should validate before touching the device")

        ctrl._run = _unexpected
        for bad in (-1, 3, True, 1.0, "1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                server.Controller.set_anc(ctrl, bad)  # type: ignore[arg-type]

    def test_bt_custom_eq_label_is_custom(self):
        ctrl = object.__new__(server.Controller)
        ctrl._info = None
        ctrl.selected_device_type = 321
        ctrl._current_product = lambda: {
            "device_type": 321,
            "presets": [{"id": 1, "name": "Standard", "values": [0] * 10}],
        }
        fake_bt = mock.Mock()
        fake_bt.read_state.return_value = {
            "battery": {"left": 50, "right": 50, "case": 50},
            "charging": {"left": False, "right": False, "case": False},
            "anc": 0,
            "eq": {"mode": 32, "bands": 10, "values": [0] * 10},
            "game_mode": False,
            "space_audio": False,
            "dual_device": False,
        }
        with mock.patch.object(server.Controller, "_is_bt", staticmethod(lambda dev: True)):
            state = server.Controller._read_unified_state(ctrl, fake_bt)
        self.assertEqual(state["eq"]["mode"], 6)
        self.assertEqual(state["eq"]["label"], "Custom")


class HookRemainingBugTests(_TempStores):
    def test_reconnect_does_not_fire_anc_or_game_change(self):
        hooks = studio.HookEngine(self.tmp / "hooks.json")
        for hid, trig in (("h-conn", "connect"), ("h-anc", "anc_change"), ("h-game", "game_change")):
            hooks.save({
                "id": hid, "name": hid, "enabled": True, "trigger": trig,
                "trigger_value": "", "condition": "none", "action": "notify",
                "action_value": trig,
            })
        calls = []
        runner = lambda action, value: calls.append((action, value)) or "ok"

        hooks.observe_state({"connected": False}, True, runner)
        hooks.observe_state({"connected": True, "anc": 1, "game": True, "battery": {"left": 80, "right": 80}}, True, runner)
        self.assertEqual(calls, [("notify", "connect")])

        hooks.observe_state({"connected": True, "anc": 2, "game": False, "battery": {"left": 80, "right": 80}}, True, runner)
        self.assertEqual({v for _, v in calls}, {"connect", "anc_change", "game_change"})
        self.assertEqual(len(calls), 3)

    def test_load_filters_invalid_hooks_and_normalizes_valid(self):
        path = self.tmp / "hooks.json"
        path.write_text(json.dumps([
            "not-a-dict",
            {"name": "bad trigger", "trigger": "drop_tables", "action": "notify"},
            {"id": "bad-cond", "trigger": "connect", "condition": "never", "action": "notify"},
            {"id": "bad-enabled", "trigger": "connect", "enabled": "yes", "action": "notify"},
            {"id": "ok-hook", "name": "OK", "trigger": "connect", "condition": "none",
             "enabled": True, "action": "notify", "trigger_value": 20, "action_value": 5},
        ]), encoding="utf-8")
        hooks = studio.HookEngine(path)
        listed = hooks.list()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], "ok-hook")
        self.assertEqual(listed[0]["trigger_value"], "20")
        self.assertEqual(listed[0]["action_value"], "5")

    def test_battery_tracker_ignores_non_dict_and_bool_values(self):
        tracker = studio.BatteryTracker()
        for bad in ("oops", None, 123, ["left"]):
            tracker.record(bad)  # type: ignore[arg-type]
        tracker.record({"left": True, "right": False})
        self.assertEqual(tracker.summary()["samples"], [])
        tracker.record({"left": 80, "right": 70})
        summary = tracker.summary()
        self.assertEqual(len(summary["samples"]), 1)
        self.assertEqual(summary["imbalance"], 10)

    def test_packet_log_non_positive_limit(self):
        log = studio.PacketLog()
        for i in range(4):
            log.record("JL", "tx", i, b"\x01")
        self.assertEqual(log.list(limit=0), [])
        self.assertEqual(log.list(limit=-2), [])
        self.assertEqual(len(log.list(limit=2)), 2)
        self.assertEqual([p["opcode"] for p in log.list(since_id=2)], ["0x02", "0x03"])


class RunHookThreadLocalTests(_TempStores):
    def test_run_hook_restores_in_hook_flag(self):
        controller = object.__new__(server.Controller)
        controller._hook_local = threading.local()
        controller.hooks = studio.HookEngine(self.tmp / "hooks.json")
        controller._last_state = {}
        seen = []

        def runner(action, value):
            seen.append(controller._in_hook)
            if value == "boom":
                raise RuntimeError("fail")
            return "done"

        controller._run_hook_action = runner  # type: ignore[method-assign]
        res = server.Controller.run_hook(controller, {"id": "h1", "name": "H", "action": "notify", "action_value": "ok"})
        self.assertTrue(res["ok"])
        self.assertEqual(seen, [True])
        self.assertFalse(controller._in_hook)
        res = server.Controller.run_hook(controller, {"id": "h1", "name": "H", "action": "notify", "action_value": "boom"})
        self.assertFalse(res["ok"])
        self.assertFalse(controller._in_hook)


class _FakeFirmwareResponse:
    def __init__(self, data, url, headers=None):
        self._data = data
        self._url = url
        self.headers = email.message.Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value
        self.read_sizes: list[int] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self) -> str:
        return self._url

    def read(self, n: int = -1) -> bytes:
        self.read_sizes.append(n)
        if callable(self._data):
            return self._data(n)
        if n is None or n < 0:
            return self._data
        return self._data[:n]


class _FakeOpener:
    def __init__(self, resp):
        self.resp = resp
        self.requests: list[tuple[str, float | None]] = []

    def open(self, req, timeout=None):
        self.requests.append((req.full_url, timeout))
        return self.resp


class FirmwareHostAndDownloadTests(unittest.TestCase):
    GOOD_JL = "https://audio.oraimo.com/fw/test.ufw"
    GOOD_BT = "https://audio.oraimo.com/fw/test.fot"

    def test_validate_ota_url_rejects_tricky_inputs(self):
        bad_urls = [
            "",
            " https://audio.oraimo.com/a.ufw",
            "https://audio.oraimo.com/a.ufw ",
            "https://audio.oraimo.com/a.ufw\nX: y",
            "https://audio.oraimo.com/a.ufw\t",
            "https://audio.oraimo.com/a\\b.ufw",
            "http://audio.oraimo.com/a.ufw",
            "https://user:pass@audio.oraimo.com/a.ufw",
            "https://user@audio.oraimo.com/a.ufw",
            "https://audio.oraimo.com:8443/a.ufw",
            "https://audio.oraimo.com:abc/a.ufw",
            "https://audio.oraimo.com.evil.example/a.ufw",
            "https://audio.oraimo.com@evil.example/a.ufw",
            "https://evil.example/https://audio.oraimo.com/a.ufw",
            "https://audio.oraimo.com./a.ufw",
            "https://[::1]/a.ufw",
            "ftp://audio.oraimo.com/a.ufw",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                ok, err = ota.validate_ota_url(url)
                self.assertFalse(ok)
                self.assertTrue(err)
        ok, _ = ota.validate_ota_url(123)  # type: ignore[arg-type]
        self.assertFalse(ok)

    def test_validate_ota_url_accepts_only_canonical_https_host(self):
        for url in (
            "https://audio.oraimo.com/fw/a.ufw",
            "https://AUDIO.ORAIMO.COM/fw/a.ufw",
            "https://audio.oraimo.com:443/fw/a.ufw?token=abc#frag",
        ):
            with self.subTest(url=url):
                self.assertEqual(ota.validate_ota_url(url), (True, ""))

    def test_validate_firmware_extension_and_chip(self):
        cases = [
            (self.GOOD_JL, "JL", True),
            ("https://audio.oraimo.com/fw/A.UFW?x=.bin", "jl", True),
            ("https://audio.oraimo.com/fw/a.bin", "JL", False),
            ("https://audio.oraimo.com/fw/a.ufw/", "JL", False),
            (self.GOOD_BT, "BT", True),
            ("https://audio.oraimo.com/fw/a.BIN", "BT", True),
            ("https://audio.oraimo.com/fw/a.ufw", "BT", False),
            ("https://audio.oraimo.com/fw/a.fot", "JL", False),
            ("https://audio.oraimo.com/fw/a.fot", "XX", False),
            ("", "JL", False),
        ]
        for link, chip, expected in cases:
            with self.subTest(link=link, chip=chip):
                ok, err = ota.validate_firmware_extension(link, chip)
                self.assertEqual(ok, expected)
                self.assertEqual(bool(err), not expected)

    def test_redirect_handler_blocks_untrusted_targets_before_connecting(self):
        handler = ota._FirmwareRedirectHandler("JL")
        req = urllib.request.Request(self.GOOD_JL)
        with self.assertRaises(urllib.error.URLError) as ctx:
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x.ufw")
        self.assertIn("Blocked firmware redirect", str(ctx.exception))
        self.assertIn("untrusted firmware host", str(ctx.exception))
        allowed = handler.redirect_request(
            req, None, 302, "Found", {}, "https://audio.oraimo.com/fw/new.ufw"
        )
        self.assertEqual(allowed.full_url, "https://audio.oraimo.com/fw/new.ufw")

    def test_download_rejects_bad_url_before_opening_connection(self):
        with mock.patch.object(
            ota.urllib.request, "build_opener", side_effect=AssertionError("network touched")
        ):
            with self.assertRaisesRegex(RuntimeError, "untrusted firmware host"):
                ota._download_verified_firmware("https://evil.example/a.ufw", "JL")
            with self.assertRaisesRegex(RuntimeError, "does not match JL"):
                ota._download_verified_firmware("https://audio.oraimo.com/a.bin", "JL")

    def test_download_rejects_invalid_or_lying_content_length(self):
        fw = b"F" * ota.MIN_FIRMWARE_BYTES
        cases = [
            ("", "Invalid firmware Content-Length"),
            ("abc", "Invalid firmware Content-Length"),
            ("-1", "Invalid firmware Content-Length"),
            ("1_0", "Invalid firmware Content-Length"),
            ("\u0661\u0662", "Invalid firmware Content-Length"),
            ("12.0", "Invalid firmware Content-Length"),
            (str(ota.MAX_FIRMWARE_BYTES + 1), "exceeds safety cap"),
            (str(len(fw) + 1), "length mismatch"),
            (str(len(fw) - 1), "length mismatch"),
        ]
        for header, expected in cases:
            with self.subTest(content_length=header):
                resp = _FakeFirmwareResponse(fw, self.GOOD_JL, {"Content-Length": header})
                opener = _FakeOpener(resp)
                with mock.patch.object(ota.urllib.request, "build_opener", return_value=opener):
                    with self.assertRaisesRegex(RuntimeError, expected):
                        ota._download_verified_firmware(self.GOOD_JL, "JL")
                self.assertEqual(opener.requests, [(self.GOOD_JL, 30.0)])

    def test_download_rejects_too_small_oversized_body_and_final_url(self):
        small = b"S" * (ota.MIN_FIRMWARE_BYTES - 1)
        resp = _FakeFirmwareResponse(small, self.GOOD_JL, {"Content-Length": str(len(small))})
        with mock.patch.object(ota.urllib.request, "build_opener", return_value=_FakeOpener(resp)):
            with self.assertRaisesRegex(RuntimeError, "too small or empty"):
                ota._download_verified_firmware(self.GOOD_JL, "JL")

        body = _FakeFirmwareResponse(
            lambda n: b"X" * (ota.MAX_FIRMWARE_BYTES + 1 if n < 0 else n),
            self.GOOD_JL,
        )
        with mock.patch.object(ota.urllib.request, "build_opener", return_value=_FakeOpener(body)):
            with self.assertRaisesRegex(RuntimeError, "exceeds safety cap"):
                ota._download_verified_firmware(self.GOOD_JL, "JL")
        self.assertEqual(body.read_sizes, [ota.MAX_FIRMWARE_BYTES + 1])

        fw = b"F" * ota.MIN_FIRMWARE_BYTES
        redirected = _FakeFirmwareResponse(fw, "https://evil.example/test.ufw", {"Content-Length": str(len(fw))})
        with mock.patch.object(ota.urllib.request, "build_opener", return_value=_FakeOpener(redirected)):
            with self.assertRaisesRegex(RuntimeError, "Redirect blocked"):
                ota._download_verified_firmware(self.GOOD_JL, "JL")

    def test_download_success_returns_bytes_and_sha256(self):
        fw = b"\x01\x02\x03\x04" * 200
        resp = _FakeFirmwareResponse(fw, self.GOOD_JL, {"Content-Length": f" {len(fw)} "})
        opener = _FakeOpener(resp)
        with mock.patch.object(ota.urllib.request, "build_opener", return_value=opener):
            data, sha = ota._download_verified_firmware(self.GOOD_JL, "JL", timeout=12.5)
        self.assertEqual(data, fw)
        self.assertEqual(sha, hashlib.sha256(fw).hexdigest())
        self.assertEqual(opener.requests, [(self.GOOD_JL, 12.5)])


class FirmwareCloudParsingHardeningTests(unittest.TestCase):
    def test_malformed_latest_version_or_link_fails_closed(self):
        payloads = [
            {
                "data": {
                    "ota_param": [
                        {"version": "1.0.0", "file_link": "https://audio.oraimo.com/old.ufw"},
                        {"version": "not-a-version", "file_link": "https://audio.oraimo.com/bad.ufw"},
                    ]
                }
            },
            {
                "data": {
                    "ota_param": [
                        {"version": "1.0.0", "file_link": "https://audio.oraimo.com/old.ufw"},
                        {"version": "2.0.0", "file_link": ""},
                    ]
                }
            },
            {
                "data": {
                    "ota_param": [
                        {"version": "1.0.0", "file_link": "https://audio.oraimo.com/old.ufw"},
                        {"version": "2.0.0", "file_link": 123},
                    ]
                }
            },
            {
                "data": {
                    "ota_param": [
                        {"version": "2.0.0", "file_link": "   "},
                        {"version": "1.0.0", "file_link": "https://audio.oraimo.com/old.ufw"},
                    ]
                }
            },
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                with mock.patch.object(ota, "_http_post_json", return_value=payload):
                    res = ota.check_firmware("323P", "0.1.0.0")
                self.assertFalse(res["ok"])
                self.assertFalse(res["has_update"])
                self.assertTrue(res["error"])
                self.assertIn("Cloud check failed", res["error"])

    def test_newest_valid_entry_is_selected_not_older_fallback(self):
        payload = {
            "data": {
                "ota_param": [
                    {"version": "1.9.0", "file_link": "https://audio.oraimo.com/old.ufw", "en_content": "old"},
                    {"version": "2.0.0", "file_link": "https://audio.oraimo.com/new.ufw", "en_content": "new"},
                    {"version": "1.10.0", "file_link": "https://audio.oraimo.com/mid.ufw"},
                ]
            }
        }
        with mock.patch.object(ota, "_http_post_json", return_value=payload):
            res = ota.check_firmware("323P", "1.9.0")
        self.assertTrue(res["ok"])
        self.assertEqual(res["latest_version"], "v2.0.0")
        self.assertEqual(res["file_link"], "https://audio.oraimo.com/new.ufw")
        self.assertEqual(res["release_notes"], "new")
        self.assertTrue(res["has_update"])


class _FakeOtaDevice:
    def __init__(self, result=(True, "Firmware updated successfully"), exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    def run_ota(self, fw, **kwargs):
        self.calls.append((fw, kwargs))
        if self.exc is not None:
            raise self.exc
        return self.result


class OtaJobManagerHardeningTests(_TempStores):
    FW = b"\xA5" * 2048
    SHA = hashlib.sha256(FW).hexdigest()
    LINK = "https://audio.oraimo.com/fw/test.ufw"
    TARGET = {"ota_settings": [1, 0, 0], "ota_state": [0, 0]}

    def _env(self, *, link=None, cache_subdir="ota", download=None, check=None):
        cache = self.tmp / cache_subdir
        self.enterContext(mock.patch.object(ota, "OTA_CACHE_DIR", cache))
        if check is None:
            check = {
                "ok": True,
                "has_update": True,
                "file_link": link or self.LINK,
                "latest_version": "v2.0.0",
            }
        check_mock = mock.Mock(return_value=check)
        self.enterContext(mock.patch.object(ota, "check_firmware", check_mock))
        if download is None:
            dl = mock.Mock(return_value=(self.FW, self.SHA))
        elif isinstance(download, mock.Mock):
            dl = download
        else:
            dl = mock.Mock(side_effect=download)
        self.enterContext(mock.patch.object(ota, "_download_verified_firmware", dl))
        return dl, check_mock, cache

    def _args(self, mgr, dev, *, events=None, pause_cb=None, **overrides):
        if pause_cb is None:
            def pause_cb(p):
                if events is not None:
                    events.append(("pause", p, mgr.status()["active"], mgr.busy()))
        args = dict(
            dev_getter=lambda: dev,
            pause_poll_cb=pause_cb,
            ota_tn="323P",
            current_version="1.0.0",
            battery={"left": 80, "right": 80},
            form_factor="in_ear",
            chip="JL",
            device_type=3231,
            target_info=dict(self.TARGET),
            confirmed=True,
        )
        args.update(overrides)
        return args

    @staticmethod
    def _wait_idle(mgr, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not mgr.busy():
                return
            time.sleep(0.01)
        raise AssertionError(f"OTA manager did not become idle: {mgr.status()}")

    def test_start_requires_literal_true_confirmation(self):
        mgr = ota.OtaJobManager()
        dev = _FakeOtaDevice()
        for value in (False, None, 0, 1, "true", [True]):
            with self.subTest(confirmed=value):
                res = mgr.start_update(**self._args(mgr, dev, confirmed=value))
                self.assertFalse(res["ok"])
                self.assertIn("confirmation", res["error"].lower())
        self.assertFalse(mgr.busy())
        self.assertIsNone(mgr._thread)
        self.assertEqual(dev.calls, [])

    def test_successful_update_download_cache_unpause_ordering(self):
        events = []
        dev = _FakeOtaDevice()
        mgr = ota.OtaJobManager()
        dl, _, cache = self._env()
        res = mgr.start_update(**self._args(mgr, dev, events=events))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["target_version"], "v2.0.0")
        self.assertEqual(res["file_link"], self.LINK)
        self.assertTrue(res["cancel_allowed"])
        # Pause callback completes BEFORE status advertises active=True.
        self.assertEqual(events[0][:2], ("pause", True))
        self.assertFalse(events[0][2])
        self.assertTrue(events[0][3])
        self._wait_idle(mgr)
        st = mgr.status()
        self.assertFalse(st["active"])
        self.assertEqual(st["phase"], "done")
        self.assertEqual(st["progress"], 100)
        self.assertEqual(st["sha256"], self.SHA)
        self.assertFalse(st["cancel_allowed"])
        self.assertIsNone(st["error"])
        self.assertEqual(st["message"], "Firmware updated successfully")
        self.assertEqual(events[-1][:2], ("pause", False))
        self.assertTrue(events[-1][2], "Job must still be active while unpausing")
        self.assertEqual(len(dev.calls), 1)
        fw_arg, kw = dev.calls[0]
        self.assertEqual(fw_arg, self.FW)
        self.assertIs(kw["cancel_flag"], mgr._cancel)
        self.assertTrue(kw["require_double_backup"])
        self.assertEqual(kw["target_info"], self.TARGET)
        self.assertEqual(kw["device_type"], 3231)
        dl.assert_called_once_with(self.LINK, chip="JL", timeout=30.0)
        cache_file = cache / "test.ufw"
        self.assertEqual(sorted(p.name for p in cache.iterdir()), ["test.ufw"])
        self.assertEqual(cache_file.read_bytes(), self.FW)

    def test_cancel_during_download_prevents_flashing(self):
        started = threading.Event()
        release = threading.Event()

        def slow_download(*args, **kwargs):
            started.set()
            release.wait(5)
            return self.FW, self.SHA

        events = []
        dev = _FakeOtaDevice()
        mgr = ota.OtaJobManager()
        self._env(download=slow_download)
        res = mgr.start_update(**self._args(mgr, dev, events=events))
        self.assertTrue(res["ok"], res)
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(mgr.status()["active"])
            cancel_res = mgr.cancel()
            self.assertEqual(cancel_res, {"ok": True, "cancelled": True})
            self.assertTrue(mgr._cancel.is_set())
        finally:
            release.set()
        self._wait_idle(mgr)
        st = mgr.status()
        self.assertFalse(st["active"])
        self.assertEqual(st["phase"], "error")
        self.assertEqual(st["progress"], 0)
        self.assertIn("cancelled before flashing", st["error"])
        self.assertEqual(dev.calls, [], "Cancelled download must never reach device flashing")
        self.assertEqual(events[-1][:2], ("pause", False))

    def test_cancel_inactive_and_disabled(self):
        mgr = ota.OtaJobManager()
        self.assertEqual(mgr.cancel(), {"ok": True, "cancelled": False})
        mgr._status.update(active=True, cancel_allowed=False)
        res = mgr.cancel()
        self.assertFalse(res["ok"])
        self.assertIn("disabled", res["error"])
        self.assertFalse(mgr._cancel.is_set())
        mgr._status.update(active=True, cancel_allowed=True)
        self.assertEqual(mgr.cancel(), {"ok": True, "cancelled": True})
        self.assertTrue(mgr._cancel.is_set())

    def test_pause_callback_failure_aborts_before_job_is_advertised(self):
        dl, _, _ = self._env()
        dev = _FakeOtaDevice()
        calls = []

        def bad_pause(p):
            calls.append(p)
            if p:
                raise RuntimeError("device lock stuck")

        mgr = ota.OtaJobManager()
        res = mgr.start_update(**self._args(mgr, dev, pause_cb=bad_pause))
        self.assertFalse(res["ok"])
        self.assertIn("Could not pause device access", res["error"])
        self.assertIn("device lock stuck", res["error"])
        self.assertFalse(mgr.busy())
        self.assertFalse(mgr.status()["active"])
        self.assertIsNone(mgr._thread)
        self.assertEqual(calls, [True])
        self.assertEqual(dev.calls, [])
        dl.assert_not_called()

    def test_worker_thread_start_failure_cleans_up_pause_and_busy(self):
        dl, _, _ = self._env()
        dev = _FakeOtaDevice()
        events = []

        class _BadThread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                raise RuntimeError("cannot start worker")

        self.enterContext(mock.patch.object(ota.threading, "Thread", _BadThread))
        mgr = ota.OtaJobManager()
        res = mgr.start_update(**self._args(mgr, dev, events=events))
        self.assertFalse(res["ok"])
        self.assertIn("Could not start firmware update worker", res["error"])
        self.assertIn("cannot start worker", res["error"])
        st = mgr.status()
        self.assertFalse(st["active"])
        self.assertEqual(st["phase"], "error")
        self.assertIn("cannot start worker", st["error"])
        self.assertIsNone(mgr._thread)
        self.assertFalse(mgr.busy())
        self.assertEqual([e[:2] for e in events], [("pause", True), ("pause", False)])
        self.assertEqual(dev.calls, [])
        dl.assert_not_called()

    def test_unsafe_or_reserved_cache_filenames_fall_back_safely(self):
        self.assertFalse(ota._safe_firmware_cache_name("evil."))
        self.assertFalse(ota._safe_firmware_cache_name(""))
        self.assertFalse(ota._safe_firmware_cache_name("../evil.ufw"))
        cases = [
            ("valid.ufw", "valid.ufw"),
            ("a.b.ufw", "a.b.ufw"),
            ("NUL.ufw", "323P_v2.0.0.bin"),
            ("aux.ufw", "323P_v2.0.0.bin"),
            ("COM1.ufw", "323P_v2.0.0.bin"),
            ("LPT1.ufw", "323P_v2.0.0.bin"),
            ("PRN.ufw", "323P_v2.0.0.bin"),
            ("..%2Fevil.ufw", "323P_v2.0.0.bin"),
            ("-dash.ufw", "323P_v2.0.0.bin"),
            ("a" * 129 + ".ufw", "323P_v2.0.0.bin"),
        ]
        for idx, (raw_name, expected) in enumerate(cases):
            with self.subTest(raw_name=raw_name):
                cache = self.tmp / f"unsafe_{idx}"
                link = f"https://audio.oraimo.com/fw/{raw_name}"
                mgr = ota.OtaJobManager()
                dev = _FakeOtaDevice()
                events = []
                dl = mock.Mock(return_value=(self.FW, self.SHA))
                with mock.patch.object(ota, "OTA_CACHE_DIR", cache), \
                        mock.patch.object(
                            ota, "check_firmware",
                            return_value={"ok": True, "has_update": True, "file_link": link, "latest_version": "v2.0.0"},
                        ), \
                        mock.patch.object(ota, "_download_verified_firmware", dl):
                    res = mgr.start_update(**self._args(mgr, dev, events=events))
                    self.assertTrue(res["ok"], (raw_name, res))
                    self._wait_idle(mgr)
                    self.assertEqual(mgr.status()["phase"], "done", mgr.status())
                self.assertEqual(sorted(p.name for p in cache.iterdir()), [expected])
                self.assertEqual((cache / expected).read_bytes(), self.FW)

    def test_worker_device_failure_and_exception_are_reported(self):
        cases = [
            ("failure_result", _FakeOtaDevice(result=(False, "verification failed")), "verification failed"),
            ("exception", _FakeOtaDevice(exc=RuntimeError("flash exploded")), "flash exploded"),
        ]
        for name, dev, expected in cases:
            with self.subTest(case=name):
                events = []
                mgr = ota.OtaJobManager()
                self._env(cache_subdir=f"worker_{name}")
                res = mgr.start_update(**self._args(mgr, dev, events=events))
                self.assertTrue(res["ok"], res)
                self._wait_idle(mgr)
                st = mgr.status()
                self.assertFalse(st["active"])
                self.assertEqual(st["phase"], "error")
                self.assertEqual(st["error"], expected)
                self.assertEqual(st["message"], expected)
                self.assertFalse(st["cancel_allowed"])
                self.assertEqual(events[-1][:2], ("pause", False))
                self.assertEqual(len(dev.calls), 1)

    def test_concurrent_start_is_rejected_while_preflight_in_progress(self):
        entered = threading.Event()
        release = threading.Event()

        def slow_check(*args, **kwargs):
            entered.set()
            release.wait(5)
            return {"ok": False, "error": "no update available"}

        dev = _FakeOtaDevice()
        mgr = ota.OtaJobManager()
        events = []
        out = {}
        self._env(check={})  # ensures OTA_CACHE_DIR patch; check replaced below
        with mock.patch.object(ota, "check_firmware", side_effect=slow_check):
            t = threading.Thread(
                target=lambda: out.setdefault("res", mgr.start_update(**self._args(mgr, dev, events=events)))
            )
            t.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertTrue(mgr.busy())
                self.assertFalse(mgr.status()["active"])
                second = mgr.start_update(**self._args(mgr, dev, events=events))
                self.assertEqual(second, {"ok": False, "error": "Firmware update is already running"})
            finally:
                release.set()
                t.join(3)
        self.assertFalse(t.is_alive())
        self.assertFalse(out["res"]["ok"])
        self.assertIn("no update available", out["res"]["error"])
        self.assertFalse(mgr.busy())
        self.assertFalse(mgr.status()["active"])
        self.assertEqual(events, [])
        self.assertEqual(dev.calls, [])

    def test_unpause_completion_keeps_job_busy_until_released(self):
        unpause_entered = threading.Event()
        unpause_release = threading.Event()
        events = []
        dev = _FakeOtaDevice()
        mgr = ota.OtaJobManager()

        def pause_cb(p):
            events.append(("pause", p, mgr.busy(), mgr.status()["active"]))
            if not p:
                unpause_entered.set()
                unpause_release.wait(5)

        dl, _, _ = self._env()
        res = mgr.start_update(**self._args(mgr, dev, pause_cb=pause_cb))
        self.assertTrue(res["ok"], res)
        try:
            self.assertTrue(unpause_entered.wait(2))
            # Flash has returned, but the worker is still unpausing: busy() must
            # stay true and a second update must be rejected, not interleaved.
            self.assertTrue(mgr.busy())
            self.assertTrue(mgr.status()["active"])
            second = mgr.start_update(**self._args(mgr, dev, pause_cb=pause_cb))
            self.assertFalse(second["ok"])
            self.assertIn("already running", second["error"])
        finally:
            unpause_release.set()
        self._wait_idle(mgr)
        st = mgr.status()
        self.assertEqual(st["phase"], "done")
        self.assertEqual(st["progress"], 100)
        self.assertFalse(st["active"])
        self.assertEqual(len(dev.calls), 1)
        dl.assert_called_once()


class ControllerOtaGuardTests(unittest.TestCase):
    PRODUCT = {
        "chip": "JL",
        "device_type": 3231,
        "product_id": 3231,
        "ota_tn": "323P",
        "form_factor": "in_ear",
        "name": "Test Buds",
        "variants": [],
    }
    TARGET = {"ota_settings": [1, 0, 0], "ota_state": [0, 0], "firmware": "1.0.0"}

    def _blank_controller(self):
        c = object.__new__(server.Controller)
        c.lock = threading.RLock()
        c.ota = ota.OtaJobManager()
        c.ota_paused = False
        c.suspended = False
        c._hook_local = threading.local()
        c._last_state = None
        c._info = None
        c._fw_check_cache = {}
        c.port = "mock://dev"
        c.selected_device_type = 3231
        c.buds = None
        c.connected = False
        c.last_error = None
        c._retry_at = 0.0
        c._connect_error = None
        return c

    def _state_controller(self):
        c = self._blank_controller()
        c._current_product = lambda: dict(self.PRODUCT)
        c._color_index = lambda product: 0
        c._mac = lambda: "AA:BB:CC:DD:EE:FF"
        c._evaluate_hooks = lambda st: None
        c._connect = lambda: (_ for _ in ()).throw(AssertionError("device connect attempted"))
        return c

    def test_manual_console_blocks_every_ota_opcode(self):
        c = object.__new__(server.Controller)
        c._run = lambda action: (_ for _ in ()).throw(AssertionError("device I/O attempted"))
        for opcode in list(range(0xE1, 0xE9)) + list(range(0xA0, 0xA5)):
            with self.subTest(opcode=hex(opcode)):
                res = server.Controller.dev_send_command(c, opcode, "00")
                self.assertFalse(res["ok"])
                self.assertIn(f"0x{opcode:02X}", res["error"])
                self.assertIn("OTA", res["error"])
        for bad in (True, -1, 256, "0xE1"):
            res = server.Controller.dev_send_command(c, bad)
            self.assertFalse(res["ok"])
            self.assertIn("opcode must be", res["error"])
        res = server.Controller.dev_send_command(c, 0x01, "zz")
        self.assertFalse(res["ok"])
        self.assertIn("Invalid hex payload", res["error"])
        c._run = lambda action: {"ok": True, "passed": True}
        self.assertEqual(server.Controller.dev_send_command(c, 0x01, "0x01 0x02"), {"ok": True, "passed": True})

    def test_blocked_controller_refuses_device_io_and_lifecycle(self):
        for setup in ("paused", "active", "starting"):
            with self.subTest(setup=setup):
                c = self._blank_controller()
                if setup == "paused":
                    c.ota_paused = True
                elif setup == "active":
                    c.ota._status["active"] = True
                else:
                    c.ota._starting = True
                self.assertTrue(c._ota_blocked())
                called = []
                with self.assertRaisesRegex(server.DeviceError, "OTA firmware update in progress"):
                    c._run(lambda dev: called.append(dev))
                self.assertEqual(called, [])
                with self.assertRaisesRegex(server.DeviceError, "Firmware update in progress"):
                    c.set_model(None)
                with self.assertRaisesRegex(server.DeviceError, "Firmware update in progress"):
                    c.reconnect(None)
                with self.assertRaisesRegex(server.DeviceError, "Firmware update in progress"):
                    c.unbind()
                self.assertFalse(c.suspended)

    def test_blocked_state_returns_cached_snapshot_with_fresh_ota_status(self):
        for mode in ("paused", "active", "starting"):
            with self.subTest(mode=mode):
                c = self._state_controller()
                cached = {
                    "connected": True,
                    "firmware": "1.0.0",
                    "port": "mock://dev",
                    "ota": {"active": False, "phase": "stale-cache"},
                }
                c._last_state = cached
                c._run = mock.Mock(side_effect=AssertionError("device I/O attempted"))
                if mode == "paused":
                    c.ota_paused = True
                elif mode == "active":
                    c.ota._status.update(active=True, phase="flashing", progress=42)
                else:
                    c.ota._starting = True
                res = c.state()
                self.assertTrue(res["connected"])
                self.assertEqual(res["firmware"], "1.0.0")
                self.assertEqual(res["ota"], c.ota.status())
                self.assertNotEqual(res["ota"]["phase"], "stale-cache")
                self.assertEqual(cached["ota"]["phase"], "stale-cache")
                self.assertIsNot(res, cached)
                c._run.assert_not_called()

    def test_blocked_state_without_cache_fails_closed_without_io(self):
        c = self._state_controller()
        c.ota_paused = True
        c._last_state = None
        c._evaluate_hooks = lambda st: (_ for _ in ()).throw(AssertionError("hooks ran while OTA paused"))
        res = c.state()
        self.assertFalse(res["connected"])
        self.assertIn("OTA firmware update in progress", res["error"])
        self.assertEqual(res["ota"], c.ota.status())
        self.assertIsNone(c._last_state)

    def test_state_device_error_rechecks_ota_block_and_returns_snapshot(self):
        c = self._state_controller()
        cached = {"connected": True, "ota": {"phase": "fresh"}, "firmware": "1.0.0"}
        c._blocked_state_snapshot = mock.Mock(side_effect=[None, cached])
        c._run = mock.Mock(side_effect=server.DeviceError("link dropped mid-poll"))
        res = c.state()
        self.assertEqual(res, cached)
        self.assertEqual(c._blocked_state_snapshot.call_count, 2)
        c._run.assert_called_once()

    def test_firmware_update_confirmation_and_blocked_and_disconnected(self):
        c = object.__new__(server.Controller)
        c.lock = threading.RLock()
        c.ota = mock.Mock()
        for value in (False, None, 0, 1, "true", [True]):
            with self.subTest(confirmed=value):
                res = server.Controller.firmware_update(c, value)
                self.assertFalse(res["ok"])
                self.assertIn("confirmation", res["error"].lower())
        c.ota.start_update.assert_not_called()

        c = self._blank_controller()
        c.ota_paused = True
        self.assertEqual(c.firmware_update(True), {"ok": False, "error": "Firmware update is already running"})

        c = self._blank_controller()
        c.ota = mock.Mock()
        c.ota.busy.return_value = False
        c._current_product = lambda: dict(self.PRODUCT)
        c.state = lambda: {"connected": False, "error": "no link"}
        res = c.firmware_update(True)
        self.assertFalse(res["ok"])
        self.assertIn("Connect your oraimo device", res["error"])
        c.ota.start_update.assert_not_called()

    def test_firmware_update_jl_targetinfo_failure_does_not_start(self):
        c = self._blank_controller()
        c.ota = mock.Mock()
        c.ota.busy.return_value = False
        c._current_product = lambda: dict(self.PRODUCT)
        c.state = lambda: {"connected": True, "firmware": "1.0.0", "battery": {"left": 80, "right": 80}}
        c._info = None
        c._run = mock.Mock(side_effect=server.DeviceError("TargetInfo timeout"))
        res = c.firmware_update(True)
        self.assertFalse(res["ok"])
        self.assertIn("Could not verify device flash layout", res["error"])
        self.assertIn("TargetInfo timeout", res["error"])
        c.ota.start_update.assert_not_called()

    def test_firmware_update_passes_verified_args_and_holds_lock(self):
        c = self._blank_controller()
        c.buds = object()
        c._current_product = lambda: dict(self.PRODUCT)
        c.state = lambda: {"connected": True, "firmware": "1.0.0", "battery": {"left": 80, "right": 80}}
        c._info = {"firmware": "1.0.0"}
        c._run = mock.Mock(return_value=dict(self.TARGET))
        calls = {}

        class _FakeMgr:
            def __init__(self):
                self.busy_flag = False

            def busy(self):
                return self.busy_flag

            def status(self):
                return {"active": self.busy_flag, "phase": "flashing" if self.busy_flag else "idle"}

            def start_update(self, **kwargs):
                calls.update(kwargs)
                # Must still be free of deadlocks (RLock) and own the lock.
                self.assert_held = c.lock.acquire(blocking=False)
                if self.assert_held:
                    c.lock.release()
                kwargs["pause_poll_cb"](True)
                self.busy_flag = True
                return {"ok": True, "target_version": "v2.0.0"}

        mgr = _FakeMgr()
        c.ota = mgr
        res = c.firmware_update(True)
        self.assertTrue(res["ok"])
        self.assertTrue(getattr(mgr, "assert_held", False), "firmware_update must hold controller lock during start")
        self.assertTrue(c.ota_paused)
        self.assertEqual(calls["ota_tn"], "323P")
        self.assertEqual(calls["current_version"], "1.0.0")
        self.assertEqual(calls["chip"], "JL")
        self.assertEqual(calls["device_type"], 3231)
        self.assertEqual(calls["form_factor"], "in_ear")
        self.assertEqual(calls["battery"], {"left": 80, "right": 80})
        self.assertIs(calls["target_info"], c._info)
        self.assertIs(calls["confirmed"], True)
        self.assertIs(calls["dev_getter"](), c.buds)
        self.assertIs(c._info, c._run.return_value)
        c._run.assert_called_once()
        # Pause callback released polling; while paused, lifecycle stays blocked.
        calls["pause_poll_cb"](False)
        self.assertFalse(c.ota_paused)

    def test_firmware_update_bt_skips_jieli_targetinfo_read(self):
        c = self._blank_controller()
        product = dict(self.PRODUCT, chip="BT", device_type=330, ota_tn="330", form_factor="in_ear")
        c._current_product = lambda: product
        c.state = lambda: {"connected": True, "firmware": "1.0.0", "battery": {"left": 80, "right": 80}}
        c._info = None
        c._run = mock.Mock(side_effect=AssertionError("TargetInfo read must not happen for BT"))
        seen = {}

        class _Mgr:
            def busy(self):
                return False

            def status(self):
                return {"active": False, "phase": "idle"}

            def start_update(self, **kwargs):
                seen.update(kwargs)
                return {"ok": True}

        c.ota = _Mgr()
        res = c.firmware_update(True)
        self.assertTrue(res["ok"])
        self.assertEqual(seen["chip"], "BT")
        self.assertEqual(seen["ota_tn"], "330")
        self.assertIsNone(seen["target_info"])
        c._run.assert_not_called()


def _jl_frame(flags: int, opcode: int, data: bytes) -> bytes:
    return jl_rcsp.HEAD + bytes([flags, opcode, len(data) >> 8, len(data) & 0xFF]) + data + bytes([jl_rcsp.TAIL])


def _jl_ops(tx) -> list[tuple[int, int, bytes]]:
    out = []
    for raw in tx.tx:
        length = (raw[5] << 8) | raw[6]
        out.append((raw[3], raw[4], raw[7 : 7 + length]))
    return out


class _FakeJlTransport:
    def __init__(self):
        self.port_label = "mock://jl"
        self.rx = bytearray()
        self.tx = []
        self._open = True
        self.open_calls = 0
        self.close_calls = 0
        self.e4_count = 0

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self.open_calls += 1
        self._open = True

    def close(self) -> None:
        self.close_calls += 1
        self._open = False

    def write(self, data: bytes) -> int:
        self.tx.append(data)
        opcode = data[4]
        req_seq = data[7] if len(data) > 7 else 0
        if opcode == 0xE4:
            self.e4_count += 1
            self.reply(0xE4, req_seq)
        self._handle(opcode, req_seq, data)
        return len(data)

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        chunk = bytes(self.rx[:size])
        del self.rx[:size]
        return chunk

    def reply(self, opcode: int, req_seq: int, payload: bytes = b"", status: int = 0) -> None:
        self.rx.extend(_jl_frame(0x00, opcode, bytes([status, req_seq]) + payload))

    def notify(self, opcode: int, payload: bytes, flags: int = 0xC0, first_byte: int = 1) -> None:
        self.rx.extend(_jl_frame(flags, opcode, bytes([first_byte]) + payload))

    def _handle(self, opcode: int, req_seq: int, data: bytes) -> None:
        pass


class JieLiOtaSafetyTests(unittest.TestCase):
    FW = b"0123456789ABCDEFGHIJ"  # 20 bytes
    TARGET = {"ota_settings": [1, 0, 0], "ota_state": [0, 0]}

    @staticmethod
    def _mk_buds(tx):
        buds = jl_rcsp.SpaceBuds.__new__(jl_rcsp.SpaceBuds)
        buds.port = "mock://jl"
        buds.baud = 115200
        buds._tx = tx
        buds.ser = None
        buds._buf = bytearray()
        buds._seq = 0
        buds.voice_modes = {}
        buds.support_mask = None
        buds.notifications = []
        buds.battery = {"left": 80, "right": 80, "case": 80}
        return buds

    def test_jieli_prechecks_and_e1_validation(self):
        ev = threading.Event()
        ev.set()
        tx = _FakeJlTransport()
        ok, msg = self._mk_buds(tx).run_ota(self.FW, cancel_flag=ev, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("cancelled", msg.lower())
        self.assertEqual(tx.tx, [])

        tx = _FakeJlTransport()
        ok, msg = self._mk_buds(tx).run_ota(b"X" * 8, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("too small", msg.lower())
        self.assertEqual(tx.tx, [])

        tx = _FakeJlTransport()
        tx._open = False
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("not open", msg.lower())
        self.assertEqual(tx.tx, [])

        for offset, length in ((4, len(self.FW)), (4, 0), (0, len(self.FW) + 1)):
            with self.subTest(offset=offset, length=length):

                class _BadE1(_FakeJlTransport):
                    def _handle(self, opcode, req_seq, data):
                        if opcode == 0xE1:
                            self.reply(0xE1, req_seq, struct.pack(">IH", offset, length))

                tx = _BadE1()
                ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
                self.assertFalse(ok)
                self.assertIn("invalid header slice", msg)
                self.assertEqual([op[1] for op in _jl_ops(tx)], [0xE1])

        class _ShortE1(_FakeJlTransport):
            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, b"\x00" * 4)

        tx = _ShortE1()
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("did not respond to OTA offset query", msg)
        self.assertEqual([op[1] for op in _jl_ops(tx)], [0xE1])

    def test_jieli_zero_priority_byte_and_e2_rejection(self):
        class _ZeroPriority(_FakeJlTransport):
            def __init__(self):
                super().__init__()
                self.e2_param = None

            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                elif opcode == 0xE2:
                    self.e2_param = data[8:-1]
                    self.reply(0xE2, req_seq, b"\x02")

        tx = _ZeroPriority()
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("16387", msg)
        self.assertEqual(tx.e2_param, b"\x00")
        self.assertEqual([op[1] for op in _jl_ops(tx)], [0xE1, 0xE2])
        self.assertEqual(tx.e4_count, 0)

    def test_jieli_e3_rejection_attempts_e4_cleanup(self):
        for mode in ("empty", "rejected_status"):
            with self.subTest(mode=mode):

                class _E3Fail(_FakeJlTransport):
                    def _handle(self, opcode, req_seq, data):
                        if opcode == 0xE1:
                            self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                        elif opcode == 0xE2:
                            self.reply(0xE2, req_seq, b"\x00")
                        elif opcode == 0xE3:
                            if mode == "empty":
                                self.reply(0xE3, req_seq, b"")
                            else:
                                self.reply(0xE3, req_seq, b"\x00", status=1)

                tx = _E3Fail()
                ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
                self.assertFalse(ok)
                self.assertEqual(tx.e4_count, 1, msg)
                self.assertEqual([op[1] for op in _jl_ops(tx)][-1], 0xE4)
                if mode == "empty":
                    self.assertIn("Could not enter OTA update mode", msg)
                else:
                    self.assertIn("rejected", msg)

    def test_jieli_malformed_and_out_of_bounds_e5_pull_cleanup(self):
        cases = [
            ("malformed", bytes([2, 0, 0]), "malformed 0xE5 block request", b"\x01\x02"),
            ("zero_nonterminal", bytes([3]) + struct.pack(">IH", 4, 0), "zero-length non-terminal", b"\x01\x03"),
            ("out_of_bounds", bytes([4]) + struct.pack(">IH", 16, 8), "out-of-bounds block", b"\x01\x04"),
        ]
        for name, inbound, expected_msg, expected_ack in cases:
            with self.subTest(case=name):

                class _BadPull(_FakeJlTransport):
                    def _handle(self, opcode, req_seq, data):
                        if opcode == 0xE1:
                            self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                        elif opcode == 0xE2:
                            self.reply(0xE2, req_seq, b"\x00")
                        elif opcode == 0xE3:
                            self.reply(0xE3, req_seq, b"\x00")
                            self.rx.extend(_jl_frame(0xC0, 0xE5, inbound))

                tx = _BadPull()
                ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
                self.assertFalse(ok)
                self.assertIn(expected_msg, msg)
                self.assertEqual(tx.e4_count, 1, msg)
                e5_replies = [op[2] for op in _jl_ops(tx) if op[1] == 0xE5]
                self.assertEqual(e5_replies, [expected_ack])
                self.assertEqual([op[1] for op in _jl_ops(tx)][-1], 0xE4)

    def test_jieli_repeated_block_and_pull_byte_limits_cleanup(self):
        class _Pulls(_FakeJlTransport):
            def __init__(self, requests):
                super().__init__()
                self.requests = requests

            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                elif opcode == 0xE2:
                    self.reply(0xE2, req_seq, b"\x00")
                elif opcode == 0xE3:
                    self.reply(0xE3, req_seq, b"\x00")
                    for seq, payload in self.requests:
                        self.rx.extend(_jl_frame(0xC0, 0xE5, bytes([seq]) + payload))

        repeated = [(i + 1, struct.pack(">IH", 0, 8)) for i in range(4)]
        tx = _Pulls(repeated)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("repeatedly requested the same firmware block", msg)
        self.assertEqual(tx.e4_count, 1)
        e5_replies = [op[2] for op in _jl_ops(tx) if op[1] == 0xE5]
        self.assertEqual(len(e5_replies), 4)
        self.assertTrue(e5_replies[0].startswith(b"\x00\x01" + self.FW[:8]))
        self.assertTrue(e5_replies[-1].startswith(b"\x01\x04"))
        self.assertEqual([op[1] for op in _jl_ops(tx)][-1], 0xE4)

        # 13 distinct 8-byte pulls = 104 bytes (== max_requested_bytes); the
        # 14th pushes requested bytes to 112 > 20*2+64 and must be refused.
        pulls = [(i + 1, struct.pack(">IH", i, 8)) for i in range(13)]
        pulls.append((14, struct.pack(">IH", 0, 8)))
        tx = _Pulls(pulls)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("exceeded firmware block pull limit", msg)
        self.assertEqual(tx.e4_count, 1)
        e5_replies = [op[2] for op in _jl_ops(tx) if op[1] == 0xE5]
        self.assertEqual(len(e5_replies), 14)
        self.assertTrue(e5_replies[-1].startswith(b"\x01\x0e"))
        self.assertEqual([op[1] for op in _jl_ops(tx)][-1], 0xE4)

    def test_jieli_e6_completion_rules(self):
        class _E6(_FakeJlTransport):
            def __init__(self, code, *, cancel_on_e3=False):
                super().__init__()
                self.code = code
                self.cancel_on_e3 = cancel_on_e3
                self.cancel_event = None
                self.e3_seen = 0

            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                elif opcode == 0xE2:
                    self.reply(0xE2, req_seq, b"\x00")
                elif opcode == 0xE3:
                    self.e3_seen += 1
                    self.reply(0xE3, req_seq, b"\x00")
                    if self.cancel_on_e3 and self.cancel_event is not None:
                        self.cancel_event.set()
                    # Device finishes pulling immediately.
                    self.rx.extend(_jl_frame(0xC0, 0xE5, bytes([9]) + struct.pack(">IH", 0, 0)))
                elif opcode == 0xE6:
                    self.reply(0xE6, req_seq, bytes([self.code]))
                elif opcode == 0xE7:
                    self.reply(0xE7, req_seq)

        # 0xE6 == 128 with single backup is a failure (requires unsupported reconnect)
        tx = _E6(128)
        ok, msg = self._mk_buds(tx).run_ota(
            self.FW,
            target_info={"ota_settings": [0, 1, 1], "ota_state": [0, 0]},
            require_double_backup=False,
        )
        self.assertFalse(ok)
        self.assertIn("second-stage bootloader reconnect", msg)
        self.assertEqual(tx.e4_count, 1)

        # 0xE6 == 128 with double backup is success and does not reboot/E4.
        tx = _E6(128)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertTrue(ok, msg)
        self.assertIn("resource update completed", msg)
        self.assertEqual(tx.e4_count, 0)
        ops = [op[1] for op in _jl_ops(tx)]
        self.assertNotIn(0xE4, ops)
        self.assertNotIn(0xE7, ops)

        # 0xE6 == 0 succeeds and triggers 0xE7 reboot; no E4.
        tx = _E6(0)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertTrue(ok, msg)
        self.assertIn("updated successfully", msg)
        self.assertEqual(tx.e4_count, 0)
        self.assertIn(0xE7, [op[1] for op in _jl_ops(tx)])

        # 0xE6 error code fails and attempts E4 cleanup.
        tx = _E6(1)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("16389", msg)
        self.assertEqual(tx.e4_count, 1)

    def test_jieli_cancel_before_and_after_enter_and_no_cancel_models(self):
        class _CancelOnE1(_FakeJlTransport):
            def __init__(self, ev):
                super().__init__()
                self.ev = ev

            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                    self.ev.set()

        # Cancel after E1 but before entering OTA: honoured, no E4 needed.
        ev = threading.Event()
        tx = _CancelOnE1(ev)
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET, cancel_flag=ev)
        self.assertFalse(ok)
        self.assertIn("cancelled", msg.lower())
        self.assertEqual(tx.e4_count, 0)
        self.assertEqual([op[1] for op in _jl_ops(tx)], [0xE1])

        for device_type, cancel_allowed in ((3231, True), (300, False)):
            with self.subTest(device_type=device_type):
                ev = threading.Event()

                class _CancelOnE3(_FakeJlTransport):
                    def __init__(self, ev):
                        super().__init__()
                        self.ev = ev

                    def _handle(self, opcode, req_seq, data):
                        if opcode == 0xE1:
                            self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                        elif opcode == 0xE2:
                            self.reply(0xE2, req_seq, b"\x00")
                        elif opcode == 0xE3:
                            self.reply(0xE3, req_seq, b"\x00")
                            self.ev.set()
                            self.rx.extend(_jl_frame(0xC0, 0xE5, bytes([9]) + struct.pack(">IH", 0, 0)))
                        elif opcode == 0xE6:
                            self.reply(0xE6, req_seq, b"\x80")

                tx = _CancelOnE3(ev)
                ok, msg = self._mk_buds(tx).run_ota(
                    self.FW,
                    target_info=self.TARGET,
                    cancel_flag=ev,
                    device_type=device_type,
                )
                if cancel_allowed:
                    self.assertFalse(ok)
                    self.assertIn("cancelled", msg.lower())
                    self.assertEqual(tx.e4_count, 1)
                    self.assertEqual([op[1] for op in _jl_ops(tx)][-1], 0xE4)
                else:
                    self.assertTrue(ok, msg)
                    self.assertIn("resource update completed", msg)
                    self.assertEqual(tx.e4_count, 0)

    def test_jieli_closed_link_during_ota_never_reopens_or_sends_exit(self):
        class _DeadAfterE2Read(_FakeJlTransport):
            def __init__(self):
                super().__init__()
                self.arm_close = False

            def _handle(self, opcode, req_seq, data):
                if opcode == 0xE1:
                    self.reply(0xE1, req_seq, struct.pack(">IH", 0, 0))
                elif opcode == 0xE2:
                    self.arm_close = True
                    self.reply(0xE2, req_seq, b"\x00")

            def read(self, size=4096, timeout=None):
                chunk = super().read(size, timeout)
                if self.arm_close and chunk:
                    self._open = False
                return chunk

        tx = _DeadAfterE2Read()
        ok, msg = self._mk_buds(tx).run_ota(self.FW, target_info=self.TARGET)
        self.assertFalse(ok)
        self.assertIn("port not open", msg)
        self.assertEqual(tx.open_calls, 0)
        self.assertEqual(tx.e4_count, 0)
        self.assertEqual([op[1] for op in _jl_ops(tx)], [0xE1, 0xE2])


class _FakeBtTransport:
    def __init__(self, info_resp=None, on_start=None, stale_states=None):
        self.port_label = "mock://bt"
        self.rx = bytearray()
        self.tx = []
        self._open = True
        self.open_calls = 0
        self.close_calls = 0
        self.info_resp = (
            struct.pack("<IIB", 0, 200, 1) if info_resp is None else info_resp
        )
        self.on_start = on_start
        self.stale_states = list(stale_states or [])
        self.info_calls = 0
        self.start_calls = 0
        self.data_calls = 0
        self.cancel_calls = 0
        self.start_payloads = []
        self.data_payloads = []
        self.cmds = []

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self.open_calls += 1
        self._open = True

    def close(self) -> None:
        self.close_calls += 1
        self._open = False

    def _queue_state(self, state: int) -> None:
        frames, _ = bluetrum_abmate.encode_frames(
            0,
            bluetrum_abmate.CMD_OTA_STATE,
            bluetrum_abmate.CMD_TYPE_NOTIFY,
            bytes([state & 0xFF]),
        )
        self.rx.extend(b"".join(frames))

    def _queue_response(self, cmd: int, payload: bytes) -> None:
        frames, _ = bluetrum_abmate.encode_frames(0, cmd, bluetrum_abmate.CMD_TYPE_RESPONSE, payload)
        self.rx.extend(b"".join(frames))

    def write(self, data: bytes) -> int:
        self.tx.append(data)
        cmd = data[1]
        payload = data[5:]
        self.cmds.append(cmd)
        if cmd == bluetrum_abmate.CMD_OTA_INFO:
            self.info_calls += 1
            for state in self.stale_states:
                self._queue_state(state)
            resp = self.info_resp() if callable(self.info_resp) else self.info_resp
            self._queue_response(cmd, resp)
        elif cmd == bluetrum_abmate.CMD_OTA_START:
            self.start_calls += 1
            self.start_payloads.append(payload)
            if self.on_start is not None:
                for state in self.on_start(self, payload) or []:
                    self._queue_state(state)
        elif cmd == bluetrum_abmate.CMD_OTA_DATA:
            self.data_calls += 1
            self.data_payloads.append(payload)
        elif cmd == bluetrum_abmate.CMD_OTA_CANCEL:
            self.cancel_calls += 1
        return len(data)

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        chunk = bytes(self.rx[:size])
        del self.rx[:size]
        return chunk


class BluetrumOtaSafetyTests(unittest.TestCase):
    FW = bytes(i % 251 for i in range(300))

    @staticmethod
    def _mk_dev(tx):
        dev = bluetrum_abmate.BluetrumDevice(target="mock", device_type=105)
        dev._tx = tx
        return dev

    @staticmethod
    def _info(start=0, block=200, allow=1) -> bytes:
        return struct.pack("<IIB", start, block, allow)

    def test_bluetrum_prechecks_and_info_validation(self):
        fw = self.FW[:100]
        tx = _FakeBtTransport()
        tx._open = False
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.2)
        self.assertFalse(ok)
        self.assertIn("not connected", msg)
        self.assertEqual(tx.tx, [])
        self.assertEqual(tx.open_calls, 0)

        ev = threading.Event()
        ev.set()
        tx = _FakeBtTransport()
        ok, msg = self._mk_dev(tx).run_ota(fw, cancel_flag=ev, block_timeout_s=0.2)
        self.assertFalse(ok)
        self.assertIn("cancelled", msg.lower())
        self.assertEqual(tx.tx, [])

        tx = _FakeBtTransport()
        ok, msg = self._mk_dev(tx).run_ota(b"", block_timeout_s=0.2)
        self.assertFalse(ok)
        self.assertIn("Empty firmware image", msg)
        self.assertEqual(tx.tx, [])

        cases = [
            ("short", b"\x00" * 8, "valid 9-byte FOTA info response"),
            ("allow_flag", self._info(0, 100, 0), "rejected firmware update"),
            ("start_addr", self._info(len(fw), 100, 1), "invalid start address"),
        ]
        for name, info_resp, expected in cases:
            with self.subTest(case=name):
                tx = _FakeBtTransport(info_resp=info_resp, on_start=lambda *a: [-1])
                ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.3)
                self.assertFalse(ok)
                self.assertIn(expected, msg)
                self.assertEqual(tx.info_calls, 1)
                self.assertEqual(tx.start_calls, 0)
                self.assertEqual(tx.cancel_calls, 1, "failed OTA must attempt safe cancel")
                self.assertEqual(tx.open_calls, 0)

    def test_bluetrum_success_chunking_progress_and_premature_finish(self):
        fw = self.FW
        progress = []

        def starts(tx, payload):
            offset, blk = struct.unpack("<II", payload[:8])
            self.assertEqual(blk, 100)
            self.assertEqual(payload[8:], fw[offset : offset + 100])
            tx._starts = getattr(tx, "_starts", 0) + 1
            return [0] if getattr(tx, "_starts", 0) < 3 else [-1]

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=starts)
        dev = self._mk_dev(tx)
        ok, msg = dev.run_ota(fw, progress_cb=lambda p, t: progress.append((p, t)), block_timeout_s=0.4)
        self.assertTrue(ok, msg)
        self.assertIn("completed successfully", msg)
        self.assertEqual(tx.start_calls, 3)
        self.assertEqual(tx.data_calls, 0)
        self.assertEqual(tx.info_calls, 1)
        self.assertEqual(tx.cancel_calls, 0)
        self.assertEqual(progress[-1][0], 100)
        self.assertGreaterEqual(len(progress), 4)
        # First request: default fw_ver_int = -1, md5[:4], total size.
        first_req = tx.tx[0]
        self.assertEqual(first_req[1], bluetrum_abmate.CMD_OTA_INFO)
        self.assertEqual(
            first_req[5:],
            struct.pack("<I4sI", 0xFFFFFFFF, hashlib.md5(fw).digest()[:4], len(fw)),
        )

        # 0xFFFFFFFF block size -> total firmware length, split after packet_size-8.
        progress.clear()
        tx = _FakeBtTransport(info_resp=self._info(0, 0xFFFFFFFF, 1), on_start=lambda *a: [-1])
        ok, msg = self._mk_dev(tx).run_ota(fw, progress_cb=lambda p, t: progress.append((p, t)), block_timeout_s=0.4)
        self.assertTrue(ok, msg)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.data_calls, 1)
        self.assertEqual(tx.start_payloads[0][:8], struct.pack("<II", 0, len(fw)))
        self.assertEqual(tx.start_payloads[0][8:], fw[:232])
        self.assertEqual(tx.data_payloads, [fw[232:]])
        self.assertEqual(progress[-1][0], 100)

        # Premature -1 before all bytes are sent must fail and cancel cleanup.
        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [-1])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
        self.assertFalse(ok)
        self.assertIn("before all firmware was sent", msg)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.cancel_calls, 1)

    def test_bluetrum_trailing_zero_cap(self):
        fw = self.FW[:100]
        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [0, 0, 0, -1])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
        self.assertFalse(ok)
        self.assertIn("repeatedly reported state 0", msg)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.cancel_calls, 1)

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [0, 0, -1])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
        self.assertTrue(ok, msg)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.cancel_calls, 0)

    def test_bluetrum_retry_and_renegotiation_limits(self):
        fw = self.FW[:100]
        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [64])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4, max_retries=2)
        self.assertFalse(ok)
        self.assertIn("failed after 2 retries", msg)
        self.assertIn("64", msg)
        self.assertEqual((tx.info_calls, tx.start_calls, tx.cancel_calls), (3, 3, 1))

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [-2])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4, max_retries=2)
        self.assertFalse(ok)
        self.assertIn("too many session renegotiations (2)", msg)
        self.assertEqual((tx.info_calls, tx.start_calls, tx.cancel_calls), (3, 3, 1))

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [65])
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4, max_retries=0)
        self.assertFalse(ok)
        self.assertIn("failed after 0 retries", msg)
        self.assertIn("65", msg)
        self.assertEqual((tx.info_calls, tx.start_calls, tx.cancel_calls), (1, 1, 1))

    def test_bluetrum_pause_resume_timeout_cancel_and_disconnect_cleanup(self):
        fw = self.FW[:100]
        # -3 pause then queued -2 resume -> renegotiate and finish.
        def pause_resume(tx, payload):
            n = tx.start_calls
            return [-3, -2] if n == 1 else [-1]

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=pause_resume)
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
        self.assertTrue(ok, msg)
        self.assertEqual((tx.info_calls, tx.start_calls, tx.cancel_calls), (2, 2, 0))
        self.assertEqual(tx.open_calls, 0)

        # Timeout waiting for ACK -> fail and attempt cancel.
        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a: [])
        t0 = time.monotonic()
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.05)
        elapsed = time.monotonic() - t0
        self.assertFalse(ok)
        self.assertIn("Timed out waiting for Bluetrum FOTA block ACK", msg)
        self.assertLess(elapsed, 2.0)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.cancel_calls, 1)
        self.assertEqual(tx.open_calls, 0)

        # Cancel during block ACK wait -> cancel wins immediately and cleanup runs.
        ev = threading.Event()
        tx = _FakeBtTransport(
            info_resp=self._info(0, 100, 1),
            on_start=lambda *a: (ev.set(), [])[1],
        )
        t0 = time.monotonic()
        ok, msg = self._mk_dev(tx).run_ota(fw, cancel_flag=ev, block_timeout_s=5.0)
        self.assertFalse(ok)
        self.assertIn("cancelled", msg.lower())
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(tx.start_calls, 1)
        self.assertEqual(tx.cancel_calls, 1, "cancel during OTA must send CMD_OTA_CANCEL")
        self.assertEqual(tx.open_calls, 0)

        # Transport disconnects mid-block: fail without reopening or writing cleanup.
        def drop(tx, payload):
            tx._open = False
            return []

        tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=drop)
        ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
        self.assertFalse(ok)
        self.assertIn("Device disconnected during Bluetrum FOTA", msg)
        self.assertEqual(tx.cancel_calls, 0, "closed transport must not receive cancel")
        self.assertEqual(tx.open_calls, 0, "closed transport must never be reopened")
        self.assertFalse(tx.is_open)

    def test_bluetrum_stale_ack_at_negotiation_is_discarded(self):
        fw = self.FW
        tx = _FakeBtTransport(
            info_resp=self._info(0, 100, 1),
            on_start=lambda *a: [0, 0, -1],
            stale_states=[-1],
        )
        progress = []
        ok, msg = self._mk_dev(tx).run_ota(
            fw, progress_cb=lambda p, t: progress.append((p, t)), block_timeout_s=0.4
        )
        self.assertTrue(ok, msg)
        self.assertEqual(tx.start_calls, 3)
        self.assertEqual(tx.info_calls, 1)
        self.assertEqual(tx.cancel_calls, 0)
        self.assertEqual(progress[-1][0], 100)

    def test_bluetrum_error_states_fail_and_cleanup(self):
        fw = self.FW[:100]
        for state, expected in ((1, "Same firmware version"), (11, "CRC checksum"), (-128, "TWS earbuds disconnected")):
            with self.subTest(state=state):
                tx = _FakeBtTransport(info_resp=self._info(0, 100, 1), on_start=lambda *a, s=state: [s])
                ok, msg = self._mk_dev(tx).run_ota(fw, block_timeout_s=0.4)
                self.assertFalse(ok)
                self.assertIn(expected, msg)
                self.assertIn(str(state), msg)
                self.assertEqual(tx.cancel_calls, 1)
                self.assertEqual(tx.open_calls, 0)


class _LiveFakeController:
    def __init__(self, *, connected=True, port="COM3", product=None, color=0, boom=False):
        self.connected = connected
        self.port = port
        self._product = product
        self._color = color
        self._boom = boom

    def _current_product(self):
        if self._boom:
            raise RuntimeError("live product read failed")
        return self._product

    def _color_index(self, product):
        if self._boom:
            raise RuntimeError("live colour read failed")
        return self._color


class PortProductAttachTests(unittest.TestCase):
    def setUp(self) -> None:
        self.product = catalog.by_product_id(37)
        self.assertIsNotNone(self.product)
        self.name_entry = catalog.by_name(self.product["name"])
        self.assertIsNotNone(self.name_entry)

    def _live(self, **kw):
        return _LiveFakeController(product=self.product, **kw)

    def test_live_port_prefers_connected_product_and_color(self):
        ports = [
            {"device": "COM3", "is_bt": True, "color_index": 1, "name": "stale name"},
            {"device": "COM9", "is_bt": True, "product_id": 37, "color_index": 1},
            {"device": "COM7", "is_bt": True},
        ]
        out = server.attach_port_products(self._live(color=1), ports)
        self.assertIs(out, ports)
        live, sibling, unknown = ports
        self.assertEqual(live["name"], self.product["name"])
        self.assertEqual(live["model_name"], self.product["name"])
        self.assertEqual(live["color_index"], 1)
        self.assertEqual(live["thumb"], self.product["variants"][1]["case_img"])
        self.assertEqual(live["product_id"], self.product["product_id"])
        self.assertEqual(live["device_type"], self.product["device_type"])
        self.assertEqual(live["chip"], self.product["chip"])
        self.assertEqual(sibling["thumb"], self.product["variants"][1]["case_img"])
        self.assertEqual(sibling["model_name"], self.product["name"])
        self.assertNotIn("name", sibling)
        self.assertNotIn("thumb", unknown)
        self.assertNotIn("product_id", unknown)

    def test_fallbacks_by_device_type_name_and_bad_ids(self):
        ports = [
            {"device": "COM4", "device_type": self.product["device_type"]},
            {"device": "COM5", "model_name": self.product["name"]},
            {"device": "COM6", "product_id": "not-a-number", "device_type": "nope"},
            {"device": "COM8", "product_id": 99999999, "device_type": self.product["device_type"]},
        ]
        server.attach_port_products(_LiveFakeController(connected=False), ports)
        self.assertEqual(ports[0]["model_name"], self.product["name"])
        self.assertEqual(ports[0]["thumb"], self.product["variants"][0]["case_img"])
        self.assertEqual(ports[1]["model_name"], self.name_entry["name"])
        self.assertEqual(ports[1]["thumb"], self.name_entry["variants"][0]["case_img"])
        self.assertNotIn("thumb", ports[2])
        self.assertEqual(ports[3]["thumb"], self.product["variants"][0]["case_img"])

    def test_beacons_variants_and_live_failure_are_safe(self):
        beacons = [
            {"ble_address": "AA:01", "product_id": 37, "color_index": 1},
            {"ble_address": "AA:02", "product_id": 37, "color_index": 99},
            {"ble_address": "AA:03", "product_id": 37, "color_index": True},
            {"ble_address": "AA:04", "product_id": 99999999},
            "not a dict",
        ]
        ports = [{"device": "COM3", "is_bt": True}]
        out = server.attach_port_products(self._live(boom=True, port="COM3"), ports, beacons)
        self.assertIs(out, ports)
        self.assertEqual(beacons[0]["thumb"], self.product["variants"][1]["case_img"])
        self.assertEqual(beacons[0]["model_name"], self.product["name"])
        self.assertEqual(beacons[0]["name"], self.product["name"])
        self.assertEqual(beacons[1]["thumb"], self.product["variants"][0]["case_img"])
        self.assertEqual(beacons[2]["thumb"], self.product["variants"][0]["case_img"])
        self.assertNotIn("thumb", beacons[3])
        self.assertNotIn("thumb", ports[0])

    def test_live_port_out_of_range_color_clamps_to_first_variant(self):
        ports = [{"device": "COM3", "is_bt": True}]
        server.attach_port_products(self._live(color=99), ports)
        self.assertEqual(ports[0]["color_index"], 0)
        self.assertEqual(ports[0]["thumb"], self.product["variants"][0]["case_img"])


class _MilestoneParser(HTMLParser):
    """Extract the milestone cards from ui/index.html without a browser."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards: list[dict] = []
        self.cur: dict | None = None
        self.elem_depth = 0
        self.card_depth = 0
        self.captures: list[list] = []
        self.in_needs = False
        self.li_depth = None
        self.li_parts: list[str] = []
        self.anchor: dict | None = None
        self.anchor_depth = None
        self.arrow_depth = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        self.elem_depth += 1
        if tag == "div" and self.cur is None and "milestone-card" in classes:
            self.cur = {
                "label": "",
                "name": "",
                "sub": "",
                "needs": [],
                "anchor": None,
                "arrow_svg": False,
                "arrow_aria": None,
            }
            self.card_depth = self.elem_depth
            return
        if self.cur is None:
            return
        if "milestone-label" in classes:
            self.captures.append([tag, self.elem_depth, "label", []])
        elif "milestone-name" in classes:
            self.captures.append([tag, self.elem_depth, "name", []])
        elif tag == "p" and "studio-sub" in classes:
            self.captures.append([tag, self.elem_depth, "sub", []])
        elif "milestone-needs" in classes:
            self.in_needs = True
        elif tag == "li" and self.in_needs:
            self.li_depth = self.elem_depth
            self.li_parts = []
        elif tag == "a" and "milestone-contribute" in classes:
            self.anchor = {
                "href": attrs.get("href"),
                "target": attrs.get("target"),
                "rel": attrs.get("rel"),
                "text": "",
            }
            self.anchor_depth = self.elem_depth
        elif "milestone-arrow" in classes:
            self.arrow_depth = self.elem_depth
            self.cur["arrow_aria"] = attrs.get("aria-hidden")
        elif tag == "svg" and self.arrow_depth is not None:
            self.cur["arrow_svg"] = True

    def handle_data(self, data):
        if self.cur is None:
            return
        for cap in self.captures:
            cap[3].append(data)
        if self.li_depth is not None:
            self.li_parts.append(data)
        if self.anchor is not None:
            self.anchor["text"] += data

    def handle_endtag(self, tag):
        if self.cur is not None:
            if self.captures and self.captures[-1][0] == tag and self.captures[-1][1] == self.elem_depth:
                _, _, key, parts = self.captures.pop()
                self.cur[key] = " ".join("".join(parts).split())
            if self.li_depth == self.elem_depth and tag == "li":
                self.cur["needs"].append(" ".join("".join(self.li_parts).split()))
                self.li_depth = None
                self.li_parts = []
            if self.anchor is not None and self.anchor_depth == self.elem_depth and tag == "a":
                self.anchor["text"] = " ".join(self.anchor["text"].split())
                self.cur["anchor"] = self.anchor
                self.anchor = None
                self.anchor_depth = None
            if self.arrow_depth == self.elem_depth and tag == "span":
                self.arrow_depth = None
            if self.in_needs and tag == "ul":
                self.in_needs = False
            if tag == "div" and self.card_depth and self.elem_depth == self.card_depth:
                self.cards.append(self.cur)
                self.cur = None
                self.card_depth = 0
        self.elem_depth -= 1


class UiStaticInvariantTests(unittest.TestCase):
    """Hardware-free guards for the bug fixes and milestone cards shipped in ui/."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ui = pathlib.Path(server.__file__).resolve().parent / "ui"
        cls.html = (cls.ui / "index.html").read_text(encoding="utf-8")
        cls.app_js = (cls.ui / "app.js").read_text(encoding="utf-8")
        cls.studio_js = (cls.ui / "studio.js").read_text(encoding="utf-8")
        cls.fallback_js = (cls.ui / "icons-fallback.js").read_text(encoding="utf-8")
        cls.css = (cls.ui / "app.css").read_text(encoding="utf-8")

    def test_script_load_order_and_cache_bust(self):
        srcs = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', self.html)
        self.assertEqual(len(srcs), 5, srcs)
        self.assertEqual(srcs[0], "vendor/libpag.min.js")
        self.assertTrue(srcs[1].startswith("icons-fallback.js?v="))
        self.assertTrue(srcs[2].startswith("icons.js?v="))
        self.assertTrue(srcs[3].startswith("app.js?v="))
        self.assertTrue(srcs[4].startswith("studio.js?v="))
        versions = {src.rsplit("?v=", 1)[1] for src in srcs[1:]}
        self.assertEqual(len(versions), 1, versions)
        self.assertNotIn("", versions)
        # No inline script may run between the fallback and the main bundle.
        self.assertLess(self.html.index("icons-fallback.js"), self.html.index("icons.js"))
        self.assertLess(self.html.index("icons.js"), self.html.index("app.js"))

    def test_icon_usage_is_guarded_and_fallback_covers_used_icons(self):
        self.assertEqual(self.app_js.count("function icon(name, ...args)"), 1)
        self.assertRegex(
            self.app_js,
            r"function icon\(name, \.\.\.args\) \{\s*try \{\s*const lib = window\.Icons;",
        )
        self.assertIn("return ICON_FALLBACK_SVG;", self.app_js)
        # Only the guarded helper may read window.Icons; no bare `Icons.foo()` calls.
        self.assertEqual(len(re.findall(r"\bIcons\s*\.", self.app_js)), 0)
        self.assertEqual(len(re.findall(r"\bIcons\b", self.studio_js)), 0)
        self.assertEqual(len(re.findall(r"\bIcons\b", self.app_js)), 1)

        self.assertIn("if (window.Icons) return;", self.fallback_js)
        self.assertIn("new Proxy(fallback", self.fallback_js)
        self.assertIn("window.__oraimoIconsFallbackLoaded = true;", self.fallback_js)
        defined = set(re.findall(r"^    ([a-z][A-Za-z0-9_]*)\(", self.fallback_js, re.M))
        used = set(re.findall(r"\bicon\(\s*[\"']([A-Za-z0-9_]+)[\"']", self.app_js))
        self.assertTrue(used, "app.js icon() calls were not found")
        self.assertTrue(
            used <= defined,
            f"icons used by app.js missing from fallback: {sorted(used - defined)}",
        )

    def test_init_steps_are_guarded(self):
        self.assertIn('initStep("image resilience", installImageResilience)', self.app_js)
        self.assertIn('initStep("icons", hydrateIcons)', self.app_js)
        self.assertIn('initStep("variant assets", applyVariantAssets)', self.app_js)
        self.assertIn('initStep("route", () => activate(routeFromHash()))', self.app_js)
        self.assertIn('pollTimer = setInterval(() => initStep("poll", refreshState), pollIntervalMs);', self.app_js)
        self.assertGreaterEqual(self.app_js.count("initStep("), 8)

    def test_blur_up_images_fallbacks_and_css(self):
        imgs = re.findall(r"<img\b[^>]*>", self.html)
        fallback_imgs = [tag for tag in imgs if "data-fallback=" in tag]
        product_imgs = [tag for tag in imgs if 'src="assets/products/' in tag]
        self.assertGreaterEqual(len(fallback_imgs), 6)
        self.assertEqual(len(product_imgs), len(fallback_imgs))
        for tag in product_imgs:
            self.assertIn("blur-up", tag)
            self.assertIn('data-blur="loading"', tag)
            self.assertIn("data-fallback=", tag)

        self.assertIn("function wireImages(root = document)", self.app_js)
        self.assertIn("function markImageBroken(img)", self.app_js)
        self.assertIn("function installImageResilience()", self.app_js)
        self.assertIn("data:image/svg+xml", self.app_js)
        self.assertIn("new MutationObserver", self.app_js)
        self.assertRegex(
            self.app_js,
            r'document\.addEventListener\(\s*"error",[\s\S]{0,220}true\s*\)',
        )
        self.assertRegex(
            self.app_js,
            r"function resolvePortCard\(port, catalogList, connectedState\)[\s\S]{0,500}port\.thumb \|\| port\.image",
        )
        self.assertRegex(
            self.app_js,
            r"function resolveBeaconCard\(beacon, catalogList\)[\s\S]{0,400}beacon\.thumb",
        )
        self.assertGreaterEqual(
            self.app_js.count('data-blur="loading" data-fallback="${esc(DEFAULT_IMAGE)}"'), 4
        )
        self.assertRegex(
            self.css,
            r'img\.blur-up \{[^}]*transition:\s*filter \.42s ease, opacity \.42s ease',
        )
        self.assertRegex(
            self.css,
            r'img\.blur-up\[data-blur="loading"\] \{[^}]*filter:\s*blur\(14px\)',
        )
        self.assertRegex(
            self.css,
            r'img\.blur-up\[data-blur="loaded"\] \{[^}]*filter:\s*blur\(0\)',
        )

    def test_milestone_cards_are_complete_on_five_screens(self):
        parser = _MilestoneParser()
        parser.feed(self.html)
        cards = parser.cards
        self.assertEqual(len(cards), 5, cards)
        self.assertEqual(
            [card["name"] for card in cards],
            [
                "Milestone 2 · Desktop Integration",
                "Milestone 2 · Community Theme Gallery",
                "Milestone 2 · Context-Aware Profiles",
                "Milestone 2 · Deeper Automation",
                "Milestone 2 · Protocol Workbench",
            ],
        )
        for card in cards:
            with self.subTest(card=card["name"]):
                self.assertEqual(card["label"], "Next milestone")
                self.assertEqual(card["sub"], "Features needed to be added")
                self.assertEqual(len(card["needs"]), 5, card["needs"])
                self.assertTrue(all(len(need) >= 18 for need in card["needs"]), card["needs"])
                anchor = card["anchor"]
                self.assertIsNotNone(anchor)
                self.assertEqual(anchor["href"], "https://github.com/0xKernelEclipse/oraimo-sound-desktop")
                self.assertEqual(anchor["target"], "_blank")
                rel = (anchor["rel"] or "").split()
                self.assertIn("noopener", rel)
                self.assertIn("noreferrer", rel)
                self.assertEqual(anchor["text"], "Contribute")
                self.assertTrue(card["arrow_svg"])
                self.assertEqual(card["arrow_aria"], "true")

        sections = re.findall(
            r'<section\b[^>]*\bid="(screen-[a-z-]+)"[^>]*>(.*?)</section>',
            self.html,
            re.S,
        )
        with_cards = {sid for sid, body in sections if "milestone-card" in body}
        self.assertEqual(
            with_cards,
            {"screen-settings", "screen-themes", "screen-profiles", "screen-hooks", "screen-dev"},
        )
        self.assertRegex(
            self.css,
            r"\.milestone-contribute \{[^}]*text-decoration:\s*underline dotted",
        )
        self.assertRegex(
            self.css,
            r"\.milestone-contribute:hover \.milestone-arrow svg \{[^}]*transform:\s*translateX\(2px\)",
        )
        self.assertRegex(
            self.css,
            r"\.milestone-arrow svg \{[^}]*transition:\s*transform \.18s ease",
        )
        self.assertRegex(
            self.css,
            r"\.milestone-contribute:focus-visible \{[^}]*outline: 2px solid var\(--accent\)",
        )

    def test_exclusive_spacebox_section_is_shown_on_every_device(self):
        self.assertRegex(
            self.html,
            r'<section class="eq-exclusive-section" id="eqExclusiveSection" hidden>\s*'
            r'<h3 class="eq-section-title">Exclusive</h3>',
        )
        banner = re.search(
            r'<div class="banner eq-exclusive-banner"[\s\S]*?</div>\s*</div>', self.html
        )
        self.assertIsNotNone(banner)
        block = banner.group(0)
        self.assertIn('src="assets/products/ic_device_300_gray.png"', block)
        self.assertIn('data-fallback="assets/products/ic_device_300_mjl_gray.png"', block)
        self.assertIn("Exclusive to oraimo SpaceBox (300)", block)
        self.assertIn("Only available on oraimo SpaceBox (300)", block)
        self.assertIn('class="eq-grid eq-exclusive-grid" id="eqExclusiveGrid"', self.html)
        # Normal grid, then Exclusive, then the Hidden (Tahsan) section.
        self.assertLess(self.html.index('id="eqGrid"'), self.html.index('id="eqExclusiveSection"'))
        self.assertLess(self.html.index('id="eqExclusiveSection"'), self.html.index('id="eqHiddenSection"'))

        for piece in (
            "function renderExclusive(exclusive, selected)",
            "function applyExclusive(key)",
            "state.exclusive = data.exclusive || null",
            'if (eq.mode === 8) return "mode:8";',
            "if (exclusiveModes.has(Number(preset.mode))) continue;",
            "body: JSON.stringify({ mode: 6, values: preset.values }),",
            "els.exclusiveSection.hidden = presets.length === 0;",
            'els.exclusiveGrid.innerHTML = tiles.join("");',
            'els.exclusiveGrid.addEventListener("click"',
            'if (els.exclusiveGrid) {\n    for (const btn of els.exclusiveGrid.querySelectorAll("button")) btn.disabled = on;',
        ):
            self.assertIn(piece, self.app_js)
        self.assertRegex(self.css, r"\.eq-hidden-section,\s*\.eq-exclusive-section\s*\{")
        self.assertRegex(self.css, r'\.eq-exclusive-banner\[data-active="true"\]\s*\{')
        self.assertRegex(
            self.css,
            r"\.eq-exclusive-section \.eq-grid\s*\{[^}]*max-width:\s*none",
        )
        # Every exclusive preset uses a slider glyph, never the Create (+) one.
        icons_block = re.search(r"const PRESET_ICONS = \{([\s\S]*?)\};", self.app_js)
        self.assertIsNotNone(icons_block)
        for name in ("movie", "music", "news", "sport", "night", "game"):
            self.assertRegex(
                icons_block.group(1),
                rf'\b{name}:\s*"(standard|bass|rock|jazz|vocal)"',
            )


class _RecordingHttpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _record(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        body = self.rfile.read(length) if length > 0 else b""
        record = {
            "method": self.command,
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        }
        self.server.records.append(record)  # type: ignore[attr-defined]
        status, headers, payload = self.server.responder(record)  # type: ignore[attr-defined]
        if isinstance(payload, (dict, list)):
            data = json.dumps(payload).encode("utf-8")
            if not any(k.lower() == "content-type" for k in headers):
                headers = {**headers, "Content-Type": "application/json"}
        elif isinstance(payload, bytes):
            data = payload
        elif payload is None:
            data = b""
        else:
            data = str(payload).encode("utf-8")
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        if data:
            try:
                self.wfile.write(data)
            except OSError:
                pass

    do_GET = _record
    do_POST = _record


class _RecordingCliServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, responder):
        super().__init__(("127.0.0.1", 0), _RecordingHttpHandler)
        self.records: list[dict] = []
        self.responder = responder

    def handle_error(self, request, client_address):
        pass


class _TtyInput(io.StringIO):
    def isatty(self) -> bool:
        return True


class CliApiBoundaryTests(unittest.TestCase):
    def test_api_rejects_non_loopback_credentials_paths_and_bad_ports(self):
        bad_urls = [
            "https://127.0.0.1:8737",
            "ftp://127.0.0.1:8737",
            "file:///C:/spacebuds/server.py",
            "",
            "not a url",
            "http://user:pass@127.0.0.1:8737",
            "http://user@127.0.0.1:8737",
            "http://192.168.1.5:8737",
            "http://evil.example:8737",
            "http://127.0.0.1.evil.example:8737",
            "http://0.0.0.0:8737",
            "http://[::1]:8737",
            "http://127.0.0.1:8737/api/state",
            "http://127.0.0.1:8737/?x=1",
            "http://127.0.0.1:8737/#frag",
            "http://127.0.0.1:8737//",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:abc",
            "http://127.0.0.1:0",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(cli.CliError):
                    cli.Api(url)

    def test_api_accepts_loopback_and_normalizes_base_url(self):
        cases = [
            ("http://127.0.0.1:8737", "127.0.0.1", 8737),
            ("http://127.0.0.1:8737/", "127.0.0.1", 8737),
            ("http://localhost:8737", "localhost", 8737),
            ("http://LOCALHOST:8737", "localhost", 8737),
            ("http://127.0.0.1", "127.0.0.1", 80),
        ]
        for url, host, port in cases:
            with self.subTest(url=url):
                api = cli.Api(url)
                self.assertEqual((api.host, api.port), (host, port))
                self.assertEqual(api.base_url, f"http://{host}:{port}")
                self.assertEqual(api.timeout, cli.DEFAULT_TIMEOUT)
                self.assertEqual(api.last_headers, {})

    def test_api_timeout_bounds(self):
        for timeout in (0, 0.5, -1, 120.1, float("nan"), float("inf"), float("-inf")):
            with self.subTest(timeout=timeout):
                with self.assertRaises(cli.CliError):
                    cli.Api("http://127.0.0.1:8737", timeout=timeout)
        for timeout in (1, 20.5, 120):
            self.assertEqual(cli.Api("http://127.0.0.1:8737", timeout=timeout).timeout, timeout)

    def test_request_refuses_non_api_paths_before_connecting(self):
        api = cli.Api("http://127.0.0.1:9", timeout=1)
        for path in ("", "/", "/index.html", "api/state", "//api/state", "http://127.0.0.1:9/api/state"):
            with self.subTest(path=path):
                with self.assertRaises(cli.CliError) as cm:
                    api.request("GET", path)
                self.assertIn("refusing non-API path", str(cm.exception))

    def test_configure_stdio_reconfigures_or_ignores_streams(self):
        class Stream:
            def __init__(self):
                self.calls = []

            def reconfigure(self, **kw):
                self.calls.append(kw)

        class BadStream:
            def reconfigure(self, **kw):
                raise ValueError("detached")

        good = Stream()
        with mock.patch.object(sys, "stdout", good), mock.patch.object(sys, "stderr", BadStream()):
            cli._configure_stdio()
        self.assertEqual(good.calls, [{"encoding": "utf-8", "errors": "replace"}])


class _CliServerCase(_TempStores):
    def setUp(self) -> None:
        super().setUp()
        self.routes: dict[tuple[str, str], tuple[int, dict[str, str], object]] = {}
        self.default_response: tuple[int, dict[str, str], object] = (
            200,
            {"Content-Type": "application/json"},
            {"ok": True},
        )
        self.httpd = _RecordingCliServer(self._respond)
        self.requests = self.httpd.records
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        super().tearDown()

    def _respond(self, record: dict):
        return self.routes.get((record["method"], record["path"]), self.default_response)

    def route(self, method: str, path: str, payload=None, status: int = 200, headers=None, raw=None):
        body = raw if raw is not None else payload
        self.routes[(method, path)] = (status, dict(headers or {}), body)
        return self

    def invoke(
        self,
        *argv: str,
        stdin: io.StringIO | None = None,
        answer: str | None = None,
        env: dict[str, str] | None = None,
    ) -> tuple[int, str, str]:
        environ = {"ORAIMO_URL": "", "SPACEBUDS_WEB_PORT": ""}
        if env:
            environ.update(env)
        out, err = io.StringIO(), io.StringIO()
        fake_stdin = stdin if stdin is not None else io.StringIO("")
        try:
            with (
                mock.patch.dict(os.environ, environ),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
                mock.patch.object(sys, "stdin", fake_stdin),
            ):
                if answer is not None:
                    with mock.patch("builtins.input", return_value=answer):
                        code = cli.main(list(argv))
                else:
                    code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
        return int(code), out.getvalue(), err.getvalue()


class CliTransportTests(_CliServerCase):
    def test_get_request_headers_and_response_headers_tracked(self):
        payload = {"ok": True, "connected": False}
        self.route(
            "GET",
            "/api/state",
            payload,
            headers={"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"},
        )
        api = cli.Api(self.url)
        self.assertEqual(api.request("GET", "/api/state"), payload)
        self.assertEqual(len(self.requests), 1)
        rec = self.requests[0]
        port = self.httpd.server_address[1]
        headers = rec["headers"]
        self.assertEqual(rec["method"], "GET")
        self.assertEqual(rec["path"], "/api/state")
        self.assertEqual(rec["body"], b"")
        self.assertEqual(headers["host"], f"127.0.0.1:{port}")
        self.assertEqual(headers["accept"], "application/json")
        self.assertEqual(headers["user-agent"], f"oraimo-cli/{cli.VERSION}")
        self.assertEqual(headers["connection"], "close")
        self.assertNotIn("content-type", headers)
        self.assertNotIn("origin", headers)
        self.assertNotIn("content-length", headers)
        self.assertEqual(api.last_headers["x-content-type-options"], "nosniff")
        self.assertEqual(api.last_headers["referrer-policy"], "no-referrer")

    def test_post_request_sends_json_origin_and_content_type(self):
        self.route("POST", "/api/settings", {"ok": True, "settings": {"hooks_enabled": False}})
        api = cli.Api(self.url)
        data = api.request("POST", "/api/settings", {"hooks_enabled": False, "poll_interval_ms": 2500})
        self.assertEqual(data, {"ok": True, "settings": {"hooks_enabled": False}})
        rec = self.requests[0]
        headers = rec["headers"]
        self.assertEqual(rec["method"], "POST")
        self.assertEqual(rec["path"], "/api/settings")
        self.assertEqual(rec["body"], b'{"hooks_enabled":false,"poll_interval_ms":2500}')
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["origin"], self.url)
        self.assertEqual(headers["host"], f"127.0.0.1:{self.httpd.server_address[1]}")
        self.assertEqual(headers["content-length"], str(len(rec["body"])))
        self.assertEqual(headers["accept"], "application/json")

        self.route("POST", "/api/unbind", {"ok": True})
        self.assertEqual(api.request("POST", "/api/unbind", {}), {"ok": True})
        self.assertEqual(self.requests[1]["body"], b"{}")

    def test_http_error_and_non_json_mapping(self):
        self.route("GET", "/api/e400", {"ok": False, "error": "bad setting"}, status=400)
        self.route("GET", "/api/e400msg", {"message": "legacy failure"}, status=400)
        self.route("GET", "/api/e404empty", raw=b"", status=404)
        self.route(
            "GET",
            "/api/e500html",
            raw=b"<html>Traceback secret</html>",
            status=500,
            headers={"Content-Type": "text/html", "X-Content-Type-Options": "nosniff"},
        )
        self.route("GET", "/api/e400list", [1, 2], status=400)
        self.route("GET", "/api/ok200html", raw=b"<html>hi</html>", status=200, headers={"Content-Type": "text/html"})
        self.route("GET", "/api/ok200list", [1, 2, 3], status=200)
        self.route("GET", "/api/ok200empty", raw=b"", status=200)
        self.route("GET", "/api/okfalse", {"ok": False, "message": "refused softly"}, status=200)
        self.route("GET", "/api/okfalseplain", {"ok": False}, status=200)

        api = cli.Api(self.url)
        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/e400")
        self.assertEqual((cm.exception.status, str(cm.exception)), (400, "bad setting"))
        self.assertEqual(cm.exception.payload, {"ok": False, "error": "bad setting"})

        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/e400msg")
        self.assertEqual((cm.exception.status, str(cm.exception)), (400, "legacy failure"))

        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/e404empty")
        self.assertEqual((cm.exception.status, str(cm.exception)), (404, "HTTP 404"))

        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/e500html")
        self.assertEqual((cm.exception.status, str(cm.exception)), (500, "HTTP 500: non-JSON response from server"))
        self.assertNotIn("secret", str(cm.exception))
        self.assertEqual(api.last_headers["x-content-type-options"], "nosniff")
        self.assertEqual(api.last_headers["content-type"], "text/html")

        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/e400list")
        self.assertEqual((cm.exception.status, str(cm.exception)), (400, "HTTP 400: request failed"))

        for path, expected in (
            ("/api/ok200html", "server returned a non-JSON response"),
            ("/api/ok200list", "server returned unexpected JSON (expected an object)"),
        ):
            with self.subTest(path=path):
                with self.assertRaises(cli.CliError) as cm:
                    api.request("GET", path)
                self.assertNotIsInstance(cm.exception, cli.ApiError)
                self.assertEqual(str(cm.exception), expected)

        self.assertEqual(api.request("GET", "/api/ok200empty"), {})
        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/okfalse")
        self.assertEqual((cm.exception.status, str(cm.exception)), (200, "refused softly"))
        self.assertEqual(cm.exception.payload, {"ok": False, "message": "refused softly"})
        with self.assertRaises(cli.ApiError) as cm:
            api.request("GET", "/api/okfalseplain")
        self.assertEqual((cm.exception.status, str(cm.exception)), (200, "request failed"))

    def test_response_size_limit_is_enforced_at_exact_boundary(self):
        with mock.patch.object(cli, "MAX_RESPONSE_BYTES", 64):
            exact = json.dumps({"pad": "x" * 54}, separators=(",", ":"))
            over = json.dumps({"pad": "x" * 55}, separators=(",", ":"))
            self.assertEqual((len(exact), len(over)), (64, 65))
            self.route("GET", "/api/exact", raw=exact.encode("utf-8"), headers={"Content-Type": "application/json"})
            self.route("GET", "/api/over", raw=over.encode("utf-8"), headers={"Content-Type": "application/json"})
            api = cli.Api(self.url)
            self.assertEqual(api.request("GET", "/api/exact"), {"pad": "x" * 54})
            with self.assertRaises(cli.CliError) as cm:
                api.request("GET", "/api/over")
            self.assertIn("safety limit", str(cm.exception))

    def test_unreachable_server_is_wrapped_as_cli_error(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        api = cli.Api(f"http://127.0.0.1:{port}", timeout=2)
        with self.assertRaises(cli.CliError) as cm:
            api.request("GET", "/api/state")
        self.assertIn("cannot reach the local control server", str(cm.exception))
        self.assertIn("run.bat", str(cm.exception))


class CliCommandTests(_CliServerCase):
    STATE = {
        "ok": True,
        "connected": True,
        "product": {"name": "oraimo SpaceBuds Neo+", "product_id": 37, "device_type": 3231},
        "device_type": 3231,
        "product_id": 37,
        "color_index": 0,
        "port": "COM3",
        "firmware": "1.2.3",
        "chip": "JL",
        "battery": {"left": 80, "right": 72, "case": None},
        "anc": 1,
        "anc_label": "Noise Cancellation",
        "game": False,
        "space": True,
        "dual_device": False,
        "ota": {"active": False, "phase": "idle", "progress": 0},
    }

    def test_status_human_json_and_global_flag_positions(self):
        self.route("GET", "/api/state", self.STATE)
        rc, out, err = self.invoke("--url", self.url, "status")
        self.assertEqual((rc, err), (0, ""))
        for line in (
            "Connected: yes",
            "Product:   oraimo SpaceBuds Neo+ (type 3231, id 37, colour 0)",
            "Port:      COM3",
            "Firmware:  1.2.3 [JL]",
            "Battery:   left 80% | right 72% | case -",
            "ANC:       Noise Cancellation",
            "Game mode: off",
            "Sound360:  on",
            "Dual dev.: off",
        ):
            self.assertIn(line, out)
        self.assertNotIn("OTA:", out)

        rc, out, err = self.invoke("--url", self.url, "--json", "status")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(out), self.STATE)

        # Global flags may follow the subcommand as well.
        rc, out, err = self.invoke("status", "--json", "--url", self.url)
        self.assertEqual((rc, json.loads(out)), (0, self.STATE))

        rc, out, err = self.invoke("--url=" + self.url, "state")
        self.assertEqual((rc, out, err), (0, json.dumps(self.STATE, indent=2) + "\n", ""))

        rc, out, err = self.invoke("--url", self.url, "status", "--raw")
        self.assertEqual((rc, json.loads(out)), (0, self.STATE))

        self.assertEqual(len(self.requests), 5)
        self.assertTrue(all(r["path"] == "/api/state" and r["method"] == "GET" for r in self.requests))

    def test_doctor_detects_security_headers_present_or_missing(self):
        secure = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": server.CONTENT_SECURITY_POLICY,
        }
        state = {"connected": False}
        self.route("GET", "/api/state", state, headers=secure)
        rc, out, err = self.invoke("--url", self.url, "doctor")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn(f"Server:     {self.url} (reachable)", out)
        self.assertIn(
            "Headers:    X-Content-Type-Options, X-Frame-Options, "
            "Referrer-Policy, Content-Security-Policy present",
            out,
        )
        self.assertIn("Connected: no", out)

        rc, out, err = self.invoke("--url", self.url, "doctor", "--json")
        self.assertEqual((rc, err), (0, ""))
        data = json.loads(out)
        self.assertEqual(data["url"], self.url)
        self.assertTrue(data["reachable"])
        self.assertEqual(
            data["headers"],
            {
                "x-content-type-options": "nosniff",
                "x-frame-options": "DENY",
                "referrer-policy": "no-referrer",
                "content-security-policy": server.CONTENT_SECURITY_POLICY,
            },
        )
        self.assertEqual(data["state"], state)

        self.route("GET", "/api/state", state)  # header-less response
        rc, out, err = self.invoke("--url", self.url, "doctor")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn(
            "Headers:    missing x-content-type-options, x-frame-options, "
            "referrer-policy, content-security-policy (older server build?)",
            out,
        )

    def test_destructive_commands_require_confirmation_before_any_http(self):
        destructive = [
            ("unbind",),
            ("eq", "delete", "0"),
            ("profiles", "delete", "custom-1"),
            ("themes", "delete", "custom-1"),
            ("hooks", "run", "h1"),
            ("hooks", "delete", "h1"),
            ("hooks", "clear-logs"),
            ("dev", "command", "0x10", "02"),
            ("dev", "clear"),
        ]
        for argv in destructive:
            with self.subTest(argv=argv):
                self.requests.clear()
                rc, out, err = self.invoke("--url", self.url, *argv)
                self.assertEqual(rc, 1, (out, err))
                self.assertIn("Pass --yes to confirm in non-interactive use.", err)
                self.assertEqual(self.requests, [], "must not touch the server before confirmation")

        # Interactive terminal: "n" cancels, "y" proceeds.
        self.route("POST", "/api/unbind", {"ok": True})
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "unbind", stdin=_TtyInput(), answer="n")
        self.assertEqual(rc, 1)
        self.assertIn("cancelled", err)
        self.assertEqual(self.requests, [])

        rc, out, err = self.invoke("--url", self.url, "unbind", stdin=_TtyInput(), answer="y")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([r["method"] for r in self.requests], ["POST"])

    def test_destructive_commands_with_yes_hit_expected_endpoint_and_payload(self):
        self.route("POST", "/api/unbind", {"ok": True})
        self.route("POST", "/api/eq/custom/delete", {"ok": True, "custom": [{"name": "one"}, {"name": "two"}]})
        self.route("POST", "/api/profiles/delete", {"ok": True})
        self.route("POST", "/api/themes/delete", {"ok": True, "active": "oraimo-legacy"})
        self.route("POST", "/api/hooks/run", {"ok": True, "message": "ran"})
        self.route("POST", "/api/hooks/delete", {"ok": True})
        self.route("POST", "/api/hooks/logs/clear", {"ok": True, "logs": []})
        self.route("POST", "/api/dev/command", {"ok": True, "opcode": 16})
        self.route("POST", "/api/dev/packets/clear", {"ok": True, "packets": []})

        cases = [
            (("unbind",), "/api/unbind", {}),
            (("eq", "delete", "0"), "/api/eq/custom/delete", {"index": 0}),
            (("profiles", "delete", "custom-1"), "/api/profiles/delete", {"id": "custom-1"}),
            (("themes", "delete", "custom-1"), "/api/themes/delete", {"id": "custom-1"}),
            (("hooks", "run", "h1"), "/api/hooks/run", {"id": "h1"}),
            (("hooks", "delete", "h1"), "/api/hooks/delete", {"id": "h1"}),
            (("hooks", "clear-logs"), "/api/hooks/logs/clear", {}),
            (("dev", "command", "0x10", "02"), "/api/dev/command", {"opcode": "0x10", "payload": "02"}),
            (("dev", "command", "0x03", "-1", "--yes"), "/api/dev/command", {"opcode": "0x03", "payload": "-1"}),
            (("dev", "clear"), "/api/dev/packets/clear", {}),
        ]
        for argv, expected_path, expected_body in cases:
            with self.subTest(argv=argv):
                self.requests.clear()
                args = argv if "--yes" in argv else (*argv, "--yes")
                rc, out, err = self.invoke("--url", self.url, *args)
                self.assertEqual((rc, err), (0, ""), out)
                self.assertEqual(len(self.requests), 1, self.requests)
                rec = self.requests[0]
                self.assertEqual(rec["method"], "POST")
                self.assertEqual(rec["path"], expected_path)
                self.assertEqual(rec["headers"]["content-type"], "application/json")
                self.assertEqual(rec["headers"]["origin"], self.url)
                self.assertEqual(json.loads(rec["body"]), expected_body)

    def _firmware_case(self, check, *, confirm="1.2.3", post=None, post_status=200):
        self.routes.clear()
        self.requests.clear()
        self.route("GET", "/api/firmware/check?refresh=1", check)
        self.route(
            "POST",
            "/api/firmware/update",
            post if post is not None else {"ok": True, "message": "OTA queued"},
            status=post_status,
        )
        rc, out, err = self.invoke(
            "--url", self.url, "firmware", "update", "--confirm-version", confirm, "--yes"
        )
        return rc, out, err

    def test_firmware_update_requires_yes_before_any_http(self):
        rc, out, err = self.invoke("--url", self.url, "firmware", "update", "--confirm-version", "1.2.3")
        self.assertEqual(rc, 1)
        self.assertIn("requires --yes", err)
        self.assertEqual(self.requests, [])

    def test_firmware_update_refusals_never_post(self):
        base = {
            "ok": True,
            "has_update": True,
            "latest_version": "1.2.3",
            "ota_safe": True,
            "battery_ok": True,
        }
        cases = [
            ("cloud failed", {"ok": False, "error": "cloud down"}, "1.2.3", "cloud down"),
            ("cloud falsy ok", {"ok": 0, "error": "cloud down"}, "1.2.3", "firmware check failed: cloud down"),
            ("no update", {**base, "has_update": False}, "1.2.3", "no firmware update is available"),
            ("empty latest", {**base, "latest_version": ""}, "", "no firmware update is available"),
            (
                "version mismatch",
                {**base, "latest_version": "1.2.4"},
                "1.2.3",
                "confirmation mismatch: server reports latest version '1.2.4', not '1.2.3'",
            ),
            (
                "unsafe ota with reason",
                {**base, "ota_safe": False, "block_reason": "single-backup layout"},
                "1.2.3",
                "OTA preflight blocks this update: single-backup layout",
            ),
            (
                "unsafe ota default",
                {**base, "ota_safe": False},
                "1.2.3",
                "OTA preflight blocks this update: unsafe OTA layout",
            ),
            (
                "low battery with reason",
                {**base, "battery_ok": False, "battery_reason": "battery 15% <= 20%"},
                "1.2.3",
                "battery preflight blocks this update: battery 15% <= 20%",
            ),
            (
                "low battery default",
                {**base, "battery_ok": False},
                "1.2.3",
                "battery preflight blocks this update: battery too low",
            ),
        ]
        for label, check, confirm, expected in cases:
            with self.subTest(label=label):
                rc, out, err = self._firmware_case(check, confirm=confirm)
                self.assertEqual(rc, 1, (out, err))
                self.assertIn(expected, err)
                self.assertEqual([r["method"] for r in self.requests], ["GET"])
                self.assertEqual(self.requests[0]["path"], "/api/firmware/check?refresh=1")

    def test_firmware_update_success_posts_confirmed_true(self):
        check = {
            "ok": True,
            "has_update": True,
            "latest_version": "1.2.4",
            "current_version": "1.2.3",
            "ota_safe": True,
            "battery_ok": True,
        }
        rc, out, err = self._firmware_case(check, confirm="1.2.4", post={"ok": True, "message": "OTA download starting"})
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("OTA started: target 1.2.4", out)
        self.assertIn("OTA download starting", out)
        self.assertEqual(
            [(r["method"], r["path"]) for r in self.requests],
            [("GET", "/api/firmware/check?refresh=1"), ("POST", "/api/firmware/update")],
        )
        post = self.requests[1]
        self.assertEqual(json.loads(post["body"]), {"confirmed": True})
        self.assertEqual(post["headers"]["content-type"], "application/json")
        self.assertEqual(post["headers"]["origin"], self.url)

    def test_firmware_update_propagates_server_rejection(self):
        check = {"ok": True, "has_update": True, "latest_version": "1.2.4", "ota_safe": True, "battery_ok": True}
        rc, out, err = self._firmware_case(
            check, confirm="1.2.4", post={"ok": False, "error": "Device not connected"}, post_status=400
        )
        self.assertEqual(rc, 1)
        self.assertIn("Device not connected", err)
        self.assertEqual([r["method"] for r in self.requests], ["GET", "POST"])
        self.assertEqual(self.requests[1]["path"], "/api/firmware/update")

    def test_firmware_check_and_status_commands(self):
        check = {
            "ok": True,
            "ota_tn": "JL_TN_1",
            "current_version": "1.2.3",
            "latest_version": "1.2.4",
            "has_update": True,
            "ota_safe": True,
            "battery_ok": True,
            "warnings": ["keep buds charged"],
        }
        self.route("GET", "/api/firmware/check", check)
        self.route("GET", "/api/firmware/check?refresh=1", check)
        rc, out, err = self.invoke("--url", self.url, "firmware", "check")
        self.assertEqual((rc, err), (0, ""))
        for line in (
            "Product OTA type: JL_TN_1",
            "Installed:        1.2.3",
            "Latest:           1.2.4",
            "Update found:     yes",
            "OTA safe:         yes",
            "Battery ok:       yes",
            "Warning:          keep buds charged",
        ):
            self.assertIn(line, out)
        self.assertEqual(self.requests[-1]["path"], "/api/firmware/check")

        rc, out, err = self.invoke("--url", self.url, "firmware", "check", "--refresh")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/firmware/check?refresh=1")

        progress = {
            "active": True,
            "phase": "downloading",
            "progress": 42.7,
            "target_version": "1.2.4",
            "message": "Fetching",
            "error": "",
        }
        self.route("GET", "/api/firmware/progress", progress)
        for args in (("firmware",), ("firmware", "status"), ("firmware", "progress")):
            with self.subTest(args=args):
                rc, out, err = self.invoke("--url", self.url, *args)
                self.assertEqual((rc, err), (0, ""))
                self.assertEqual(self.requests[-1]["path"], "/api/firmware/progress")
                for line in (
                    "OTA active: True",
                    "Phase:      downloading",
                    "Progress:   42%",
                    "Target:     1.2.4",
                    "Message:    Fetching",
                ):
                    self.assertIn(line, out)


class CliControlCommandTests(_CliServerCase):
    def test_toggle_anc_name_variant_and_connect_commands(self):
        self.route("POST", "/api/game", {"ok": True, "game": True})
        rc, out, err = self.invoke("--url", self.url, "game", "on")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "Game mode: on")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"on": True})
        self.assertEqual(self.requests[-1]["path"], "/api/game")

        self.route("GET", "/api/state", {"connected": True, "game": True})
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "game")
        self.assertEqual((rc, out.strip(), err), (0, "Game mode: on", ""))
        self.assertEqual([r["method"] for r in self.requests], ["GET"])

        # toggle flips the current state
        self.route("GET", "/api/state", {"connected": True, "game": False})
        self.route("POST", "/api/game", {"ok": True, "game": True})
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "game", "toggle")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "Game mode: on")
        self.assertEqual(
            [(r["method"], r["path"]) for r in self.requests],
            [("GET", "/api/state"), ("POST", "/api/game")],
        )
        self.assertEqual(json.loads(self.requests[1]["body"]), {"on": True})

        # toggle while disconnected is refused without a POST
        self.route("GET", "/api/state", {"connected": False, "game": False})
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "game", "toggle")
        self.assertEqual(rc, 1)
        self.assertIn("device is not connected", err)
        self.assertEqual([r["method"] for r in self.requests], ["GET"])

        # invalid booleans are refused before any request
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "game", "maybe")
        self.assertEqual(rc, 1)
        self.assertIn("expected on/off, got 'maybe'", err)
        self.assertEqual(self.requests, [])

        # ANC presets and validation
        self.route("POST", "/api/anc", {"ok": True, "anc": 2, "anc_label": "Transparency"})
        rc, out, err = self.invoke("--url", self.url, "anc", "transparency")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(out.strip(), "ANC: Transparency")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"mode": 2})
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "anc", "loud")
        self.assertEqual(rc, 1)
        self.assertIn("ANC mode must be off, noise, transparency, 0, 1 or 2", err)
        self.assertEqual(self.requests, [])
        self.route("GET", "/api/state", {"connected": True, "anc": 0, "anc_label": "Off"})
        rc, out, err = self.invoke("--url", self.url, "anc")
        self.assertEqual((rc, out.strip(), err), (0, "ANC: Off", ""))

        # space / find / dual / name / variant / connect
        self.route("POST", "/api/space", {"ok": True, "space": True})
        self.route("POST", "/api/find", {"ok": True, "finding": True})
        self.route("POST", "/api/dual", {"ok": True, "dual_device": False})
        self.route("POST", "/api/name", {"ok": True, "bt_name": "Mekky Buds"})
        self.route("GET", "/api/device", {"ok": True, "name": "Old Buds"})
        self.route("POST", "/api/variant", {"ok": True, "color_index": 1})
        self.route("GET", "/api/state", {"connected": True, "color_index": 1, "product": {"variants": [{"name": "Black"}, {"name": "White"}]}})
        self.route("POST", "/api/reconnect", {"ok": True, "connected": True})
        self.route("POST", "/api/model", {"ok": True, "connected": True})

        rc, out, err = self.invoke("--url", self.url, "space", "on")
        self.assertEqual((rc, out.strip()), (0, "Sound360: on"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"on": True})

        rc, out, err = self.invoke("--url", self.url, "find", "on")
        self.assertEqual((rc, out.strip()), (0, "Find device: on"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"on": True})

        rc, out, err = self.invoke("--url", self.url, "dual", "off")
        self.assertEqual((rc, out.strip()), (0, "Dual device: off"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"on": False})

        rc, out, err = self.invoke("--url", self.url, "name", "Mekky Buds")
        self.assertEqual((rc, out.strip()), (0, "Bluetooth name set to: Mekky Buds"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"name": "Mekky Buds"})

        rc, out, err = self.invoke("--url", self.url, "name")
        self.assertEqual((rc, out.strip()), (0, "Bluetooth name: Old Buds"))

        rc, out, err = self.invoke("--url", self.url, "variant", "1")
        self.assertEqual((rc, out.strip()), (0, "Active colour index: 1"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"color_index": 1})

        rc, out, err = self.invoke("--url", self.url, "variant")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("  0: Black", out)
        self.assertIn("* 1: White", out)

        rc, out, err = self.invoke("--url", self.url, "connect", "COM4")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("Connected: yes", out)
        self.assertEqual(self.requests[-1]["path"], "/api/reconnect")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"port": "COM4"})

        rc, out, err = self.invoke("--url", self.url, "connect", "COM4", "--device-type", "3231")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/model")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"port": "COM4", "device_type": 3231})

    def test_eq_commands_parse_curves_and_validate(self):
        eq_payload = {
            "ok": True,
            "eq": {"mode": 6, "dynamic": False, "values": [3, 2, 1, 0, 0, -1, -2, 0, 0, 0]},
            "mode_names": {"1": "Standard", "6": "Custom"},
            "presets": [{"mode": 1, "name": "Standard", "values": [0] * 10}],
            "premium": {"mode": 7, "name": "Tahsan", "values": [0] * 10},
            "exclusive": {
                "section": "Exclusive",
                "device": "oraimo SpaceBox (300)",
                "tag": "Exclusive to oraimo SpaceBox (300)",
                "subtitle": "Only available on oraimo SpaceBox (300)",
                "available": False,
                "presets": [
                    {"mode": 1, "name": "Movie", "key": "movie", "values": [4, 3, 0, -2, -3, -2, 0, 2, 3, 2]},
                    {"mode": 8, "name": "Game", "key": "game", "values": [-2, 0, 1, 3, 3, 1, 0, 2, 3, 0]},
                ],
            },
            "custom": [{"name": "My curve", "values": [3, 2, 1, 0, 0, -1, -2, 0, 0, 0]}],
        }
        self.route("GET", "/api/eq", eq_payload)
        rc, out, err = self.invoke("--url", self.url, "eq", "show")
        self.assertEqual((rc, err), (0, ""))
        for piece in (
            "EQ mode: 6 (Custom)  dynamic=False",
            "Values:  3 2 1 0 0 -1 -2 0 0 0",
            "Standard",
            "Tahsan",
            "c0",
            "My curve",
            "Exclusive to oraimo SpaceBox (300) (applied as Custom EQ on this device):",
            "Movie",
            "4 3 0 -2 -3 -2 0 2 3 2",
        ):
            self.assertIn(piece, out)

        # Speaker models: exclusive presets appear once, under Exclusive with
        # their native mode numbers, not duplicated in the main table.
        speaker_payload = {
            "ok": True,
            "eq": {"mode": 8, "dynamic": False, "values": [-2, 0, 1, 3, 3, 1, 0, 2, 3, 0]},
            "mode_names": {"1": "Movie", "8": "Game", "6": "Custom"},
            "presets": [
                {"mode": 1, "name": "Movie", "values": [4, 3, 0, -2, -3, -2, 0, 2, 3, 2]},
                {"mode": 8, "name": "Game", "values": [-2, 0, 1, 3, 3, 1, 0, 2, 3, 0]},
            ],
            "exclusive": {**eq_payload["exclusive"], "available": True},
            "premium": None,
            "custom": [],
        }
        self.route("GET", "/api/eq", speaker_payload)
        rc, out, err = self.invoke("--url", self.url, "eq", "show")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("Exclusive to oraimo SpaceBox (300):", out)
        self.assertNotIn("applied as Custom EQ", out)
        self.assertEqual(len(re.findall(r"^\d+\s+Movie\b", out, re.MULTILINE)), 1, out)
        self.assertEqual(len(re.findall(r"^\d+\s+Game\b", out, re.MULTILINE)), 1, out)
        self.assertEqual(out.count("MODE  PRESET  CURVE"), 1, out)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "eq")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/eq")

        # mode 6 with 10 values; negatives must survive argparse and _extract_globals
        curve = [3, 2, 1, 0, 0, -1, -2, 0, 0, 0]
        self.route("POST", "/api/eq", {"ok": True, "eq": {"mode": 6, "values": curve}})
        self.requests.clear()
        rc, out, err = self.invoke(
            "--url", self.url, "eq", "set", "6", "3", "2", "1", "0", "0", "-1", "-2", "0", "0", "0"
        )
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/eq")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"mode": 6, "values": curve})
        self.assertEqual(out.strip(), "EQ applied: mode 6  values 3 2 1 0 0 -1 -2 0 0 0")

        # client-side clamping and truncation
        self.route(
            "POST",
            "/api/eq",
            {"ok": True, "eq": {"mode": 6, "values": [10, -10, 2, -2, 0, 0, 0, 0, 0, 0]}},
        )
        self.requests.clear()
        rc, out, err = self.invoke(
            "--url", self.url, "eq", "set", "6", "15", "-15", "2.9", "-2.9", "0", "0", "0", "0", "0", "0"
        )
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(
            json.loads(self.requests[-1]["body"]),
            {"mode": 6, "values": [10, -10, 2, -2, 0, 0, 0, 0, 0, 0]},
        )

        for argv, message in [
            (("eq", "set", "6"), "needs 10 values"),
            (("eq", "set", "6", "1", "2"), "needs exactly 10 values"),
            (("eq", "set", "6", "1", "2", "3", "4", "5", "6", "7", "8", "9", "nan"), "EQ value must be finite"),
            (("eq", "set", "3", "1", "2"), "values are only accepted with EQ mode 6"),
            (("eq", "save"), "eq save needs 10 values"),
        ]:
            with self.subTest(argv=argv):
                self.requests.clear()
                rc, out, err = self.invoke("--url", self.url, *argv)
                self.assertEqual(rc, 1, (out, err))
                self.assertIn(message, err)
                self.assertEqual(self.requests, [])

        self.route(
            "POST",
            "/api/eq/custom",
            {"ok": True, "custom": [{"name": "Custom 1"}], "eq": {"mode": 6, "values": curve}},
        )
        self.requests.clear()
        rc, out, err = self.invoke(
            "--url", self.url, "eq", "save", "3", "2", "1", "0", "0", "-1", "-2", "0", "0", "0"
        )
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/eq/custom")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"values": curve})
        self.assertEqual(out.strip(), "Saved custom EQ preset (1 saved) and applied it: mode 6")

    def test_keys_commands_and_validation(self):
        keys_payload = {
            "ok": True,
            "keys": [{"ear_name": "Left", "gesture_name": "Double", "action_name": "Play/pause"}],
            "ear_modes": {"left": "Music control", "right": "Volume control"},
            "actions": {"5": "Play/pause", "3": "Previous"},
        }
        self.route("GET", "/api/keys", keys_payload)
        self.route("POST", "/api/keys", keys_payload)
        self.route("POST", "/api/keys/mode", keys_payload)

        rc, out, err = self.invoke("--url", self.url, "keys", "show")
        self.assertEqual((rc, err), (0, ""))
        for piece in ("EAR", "GESTURE", "ACTION", "Double", "Play/pause", "Ear modes: left=Music control, right=Volume control"):
            self.assertIn(piece, out)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "keys", "set", "left", "double", "Play/pause")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(
            [(r["method"], r["path"]) for r in self.requests],
            [("GET", "/api/keys"), ("POST", "/api/keys")],
        )
        self.assertEqual(json.loads(self.requests[1]["body"]), {"ear": 1, "gesture": 2, "action": 5})
        self.assertIn("Double", out)

        # numeric action skips the lookup GET
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "keys", "set", "right", "triple", "0x9")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([(r["method"], r["path"]) for r in self.requests], [("POST", "/api/keys")])
        self.assertEqual(json.loads(self.requests[0]["body"]), {"ear": 2, "gesture": 3, "action": 9})

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "keys", "set", "left", "single", "NoSuchAction")
        self.assertEqual(rc, 1)
        self.assertIn("unknown action 'NoSuchAction'", err)
        self.assertIn("Play/pause", err)
        self.assertEqual([r["method"] for r in self.requests], ["GET"])

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "keys", "mode", "left", "music")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/keys/mode")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"ear": 1, "mode": 1})

        for argv, message in [
            (("keys", "mode", "middle", "music"), "ear must be left/right"),
            (("keys", "mode", "left", "loud"), "mode must be none/music/volume"),
            (("keys", "set", "up", "double", "5"), "ear must be left/right"),
            (("keys", "set", "left", "quad", "5"), "gesture must be single/double/triple/long"),
        ]:
            with self.subTest(argv=argv):
                self.requests.clear()
                rc, out, err = self.invoke("--url", self.url, *argv)
                self.assertEqual(rc, 1, (out, err))
                self.assertIn(message, err)
                self.assertEqual(self.requests, [])


class CliStudioCommandTests(_CliServerCase):
    def test_profiles_commands(self):
        self.route(
            "GET",
            "/api/profiles",
            {
                "ok": True,
                "profiles": [
                    {"id": "builtin-study", "name": "Study", "builtin": True, "anc": 0, "eq_mode": 1, "game": False, "space": False},
                    {"id": "custom-1", "name": "Gym", "builtin": False, "anc": 2, "eq_mode": 6, "game": True, "space": None},
                ],
            },
        )
        self.route("POST", "/api/profiles/apply", {"ok": True, "applied": ["anc", "eq"]})
        self.route("POST", "/api/profiles", {"ok": True, "profile": {"id": "custom-2", "name": "Night"}})
        rc, out, err = self.invoke("--url", self.url, "profiles", "list")
        self.assertEqual((rc, err), (0, ""))
        for piece in ("ID", "NAME", "BUILTIN", "builtin-study", "Study", "Gym", "custom-1"):
            self.assertIn(piece, out)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "profiles", "apply", "builtin-study")
        self.assertEqual((rc, out.strip()), (0, "Applied profile builtin-study: anc, eq"))
        self.assertEqual(self.requests[-1]["path"], "/api/profiles/apply")
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"id": "builtin-study"})

        self.requests.clear()
        rc, out, err = self.invoke(
            "--url", self.url, "profiles", "save", "--name", "Night",
            "--anc", "1", "--eq-values", "3", "2", "1", "0", "0", "-1", "-2", "0", "0", "0",
            "--game", "on", "--space", "off",
        )
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(out.strip(), "Saved profile custom-2 (Night).")
        self.assertEqual(self.requests[-1]["path"], "/api/profiles")
        self.assertEqual(
            json.loads(self.requests[-1]["body"]),
            {
                "name": "Night",
                "anc": 1,
                "eq_values": [3, 2, 1, 0, 0, -1, -2, 0, 0, 0],
                "eq_mode": 6,
                "game": True,
                "space": False,
            },
        )

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "profiles", "save", "--name", "Plain", "--eq-mode", "3")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"name": "Plain", "eq_mode": 3})

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "profiles", "save", "--name", "Bad", "--game", "sometimes")
        self.assertEqual(rc, 1)
        self.assertIn("expected on/off", err)
        self.assertEqual(self.requests, [])

    def test_themes_commands(self):
        themes = {
            "ok": True,
            "active": "t-mine",
            "themes": [
                {"id": "oraimo-legacy", "name": "Legacy", "author": "oraimo", "builtin": True},
                {"id": "t-mine", "name": "Mine", "author": "me", "builtin": False},
            ],
        }
        self.route("GET", "/api/themes", themes)
        self.route("POST", "/api/themes", {"ok": True, "active": "t-mine", "themes": themes["themes"]})
        self.route("POST", "/api/themes/export", {"ok": True, "code": "ORAIMO-THEME:abc"})
        self.route("POST", "/api/themes/import", {"ok": True, "theme": {"id": "custom-x", "name": "Imported"}})

        rc, out, err = self.invoke("--url", self.url, "themes", "list")
        self.assertEqual((rc, err), (0, ""))
        lines = out.splitlines()
        self.assertTrue(any(line.lstrip().startswith("*") and "t-mine" in line and "Mine" in line for line in lines), out)
        self.assertTrue(any("oraimo-legacy" in line and "Legacy" in line for line in lines), out)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "themes", "set", "t-mine")
        self.assertEqual((rc, out.strip()), (0, "Active theme: t-mine"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"theme_id": "t-mine"})

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "themes", "export", "t-mine")
        self.assertEqual((rc, out.strip()), (0, "ORAIMO-THEME:abc"))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"id": "t-mine"})

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "themes", "import", "ORAIMO-THEME:abc")
        self.assertEqual((rc, out.strip()), (0, "Imported theme custom-x (Imported) and made it active."))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"code": "ORAIMO-THEME:abc"})

        self.requests.clear()
        theme_file = self.tmp / "theme.txt"
        theme_file.write_text("  ORAIMO-THEME:xyz \n", encoding="utf-8")
        rc, out, err = self.invoke("--url", self.url, "themes", "import", "--file", str(theme_file))
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"code": "ORAIMO-THEME:xyz"})

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "themes", "import", "-", stdin=io.StringIO("  ORAIMO-THEME:stdin \n"))
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(self.requests[-1]["body"]), {"code": "ORAIMO-THEME:stdin"})

        self.requests.clear()
        for argv, message in [
            (("themes", "import"), "provide either a theme share code argument or --file PATH"),
            (("themes", "import", "ORAIMO-THEME:abc", "--file", str(theme_file)), "provide either"),
        ]:
            with self.subTest(argv=argv):
                rc, out, err = self.invoke("--url", self.url, *argv)
                self.assertEqual(rc, 1)
                self.assertIn(message, err)
        big = self.tmp / "big.txt"
        big.write_text("x" * (256 * 1024 + 1), encoding="utf-8")
        rc, out, err = self.invoke("--url", self.url, "themes", "import", "--file", str(big))
        self.assertEqual(rc, 1)
        self.assertIn("larger than 256 KiB", err)
        rc, out, err = self.invoke("--url", self.url, "themes", "import", "--file", str(self.tmp / "missing.txt"))
        self.assertEqual(rc, 1)
        self.assertIn("cannot read theme file", err)
        self.assertEqual(self.requests, [])

    def test_settings_commands_and_validation(self):
        settings = {
            "theme_id": "t-mine",
            "hooks_enabled": False,
            "dev_mode": True,
            "poll_interval_ms": 5000,
            "notifications": True,
            "shortcuts": {"anc_cycle": "Ctrl+Alt+A", "game_toggle": "Ctrl+Alt+G", "open_app": "Ctrl+Alt+O"},
        }
        self.route("GET", "/api/settings", {"ok": True, "settings": settings})
        self.route("POST", "/api/settings", {"ok": True, "settings": settings})
        rc, out, err = self.invoke("--url", self.url, "settings", "show")
        self.assertEqual((rc, err), (0, ""))
        for line in (
            "theme_id: t-mine",
            "hooks_enabled: False",
            "dev_mode: True",
            "poll_interval_ms: 5000",
            "notifications: True",
            "shortcut.anc_cycle: Ctrl+Alt+A",
            "shortcut.game_toggle: Ctrl+Alt+G",
            "shortcut.open_app: Ctrl+Alt+O",
        ):
            self.assertIn(line, out)

        self.requests.clear()
        rc, out, err = self.invoke(
            "--url", self.url, "settings", "set",
            "--theme", "t-mine", "--poll-ms", "5000", "--hooks", "off", "--dev", "on", "--notifications", "yes",
            "--shortcuts", "anc_cycle=Ctrl+Alt+A", "game_toggle=Ctrl+Alt+G",
        )
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(self.requests[-1]["path"], "/api/settings")
        self.assertEqual(
            json.loads(self.requests[-1]["body"]),
            {
                "theme_id": "t-mine",
                "poll_interval_ms": 5000,
                "hooks_enabled": False,
                "dev_mode": True,
                "notifications": True,
                "shortcuts": {"anc_cycle": "Ctrl+Alt+A", "game_toggle": "Ctrl+Alt+G"},
            },
        )
        self.assertIn("poll_interval_ms: 5000", out)

        for argv, message in [
            (("settings", "set"), "needs at least one option"),
            (("settings", "set", "--poll-ms", "500"), "--poll-ms must be between 1000 and 15000"),
            (("settings", "set", "--hooks", "maybe"), "expected on/off"),
            (("settings", "set", "--shortcuts", "anc_cycle"), "shortcut must be KEY=COMBO"),
            (("settings", "set", "--shortcuts", "bogus=Ctrl+B"), "unknown shortcut 'bogus'"),
            (("settings", "set", "--shortcuts", "anc_cycle="), "shortcut 'anc_cycle' needs a key combination"),
        ]:
            with self.subTest(argv=argv):
                self.requests.clear()
                rc, out, err = self.invoke("--url", self.url, *argv)
                self.assertEqual(rc, 1, (out, err))
                self.assertIn(message, err)
                self.assertEqual(self.requests, [])

    def test_hooks_commands(self):
        hooks_payload = {
            "ok": True,
            "enabled": True,
            "hooks": [
                {"id": "h1", "name": "Night ANC", "enabled": True, "trigger": "time=22:00", "condition": "always", "action": "anc=0", "last_run": "2026-12-25 22:00"},
                {"id": "h2", "name": "Low batt", "enabled": False, "trigger": "battery<20", "condition": "always", "action": "game=off", "last_run": None},
            ],
            "logs": [{"ts": "2026-12-25 22:00", "ok": True, "hook": "h1", "trigger": "time=22:00", "result": "applied"}],
        }
        self.route("GET", "/api/hooks", hooks_payload)
        self.route("POST", "/api/hooks", {"ok": True, "hook": {"id": "h2", "enabled": True}, "hooks": hooks_payload["hooks"]})
        rc, out, err = self.invoke("--url", self.url, "hooks", "list")
        self.assertEqual((rc, err), (0, ""))
        for piece in ("Automation engine: enabled", "h1", "Night ANC", "h2", "Low batt"):
            self.assertIn(piece, out)

        rc, out, err = self.invoke("--url", self.url, "hooks", "logs")
        self.assertEqual((rc, err), (0, ""))
        for piece in ("TIME", "STATUS", "HOOK", "RESULT", "h1", "time=22:00", "applied"):
            self.assertIn(piece, out)

        # enable fetches the hook first, then posts the full hook with enabled flipped
        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "hooks", "enable", "h2")
        self.assertEqual((rc, out.strip()), (0, "Hook h2 enabled."))
        self.assertEqual(
            [(r["method"], r["path"]) for r in self.requests],
            [("GET", "/api/hooks"), ("POST", "/api/hooks")],
        )
        posted = json.loads(self.requests[-1]["body"])
        self.assertEqual(posted["id"], "h2")
        self.assertIs(posted["enabled"], True)
        self.assertEqual(posted["name"], "Low batt")

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "hooks", "disable", "h1")
        self.assertEqual((rc, out.strip()), (0, "Hook h1 disabled."))
        self.assertIs(json.loads(self.requests[-1]["body"])["enabled"], False)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "hooks", "enable", "nope")
        self.assertEqual(rc, 1)
        self.assertIn("hook not found: nope", err)
        self.assertEqual([r["method"] for r in self.requests], ["GET"])

    def test_ports_catalog_and_dev_commands(self):
        self.route(
            "GET",
            "/api/ports",
            {
                "ok": True,
                "ports": [
                    {"device": "COM3", "is_bt": True, "model_name": "oraimo SpaceBuds Neo+", "mac": "AA:BB:CC:DD:EE:FF", "recommended": True},
                    {"device": "COM5", "is_bt": False, "name": "USB Serial", "mac": None, "recommended": False},
                ],
                "beacons": [{"ble_address": "AA:BB:CC:DD:EE:01", "model_name": "oraimo FreePods 4", "mac": "AA:BB:CC:DD:EE:01"}],
            },
        )
        self.route("GET", "/api/ports?scan=1", {"ok": True, "ports": [], "beacons": []})
        rc, out, err = self.invoke("--url", self.url, "ports")
        self.assertEqual((rc, err), (0, ""))
        lines = out.splitlines()
        for header in ("DEVICE", "KIND", "PRODUCT", "MAC", "RECOMMENDED"):
            self.assertIn(header, lines[0])
        self.assertTrue(
            any("COM3" in line and "BT SPP" in line and "oraimo SpaceBuds Neo+" in line and line.rstrip().endswith("yes") for line in lines[1:]),
            out,
        )
        self.assertTrue(
            any("COM5" in line and "serial" in line and "USB Serial" in line and line.rstrip().endswith("no") for line in lines[1:]),
            out,
        )
        self.assertTrue(any("BLE" in line and "oraimo FreePods 4" in line for line in lines[1:]), out)

        self.requests.clear()
        rc, out, err = self.invoke("--url", self.url, "ports", "--scan")
        self.assertEqual((rc, out.strip(), err), (0, "No serial, Bluetooth or BLE devices found.", ""))
        self.assertEqual(self.requests[-1]["path"], "/api/ports?scan=1")

        catalog_payload = {
            "ok": True,
            "products": [
                {"product_id": 37, "device_type": 3231, "chip": "JL", "name": "oraimo SpaceBuds Neo+", "variants_count": 2, "ota_tn": "TN37"},
                {"product_id": 41, "device_type": 3232, "chip": "BT", "name": "oraimo SpaceBuds Neo", "variants_count": 1, "ota_tn": "TN41"},
            ],
        }
        self.route("GET", "/api/catalog", catalog_payload)
        rc, out, err = self.invoke("--url", self.url, "catalog", "--chip", "BT")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("TN41", out)
        self.assertIn("oraimo SpaceBuds Neo", out)
        self.assertNotIn("SpaceBuds Neo+", out)

        rc, out, err = self.invoke("--url", self.url, "catalog", "--json", "--chip", "JL")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(out), [catalog_payload["products"][0]])

        rc, out, err = self.invoke("--url", self.url, "catalog", "zzz")
        self.assertEqual((rc, out.strip(), err), (0, "No matching catalog products.", ""))

        self.route(
            "GET",
            "/api/dev/packets?since=7",
            {"ok": True, "packets": [{"id": 8, "ts": "12:00:01", "dir": "tx", "op": "0x10", "name": "custom", "hex": "10 02"}]},
        )
        self.route("GET", "/api/dev/packets?since=0", {"ok": True, "packets": []})
        rc, out, err = self.invoke("--url", self.url, "dev", "packets", "--since", "7")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(self.requests[-1]["path"], "/api/dev/packets?since=7")
        for piece in ("12:00:01", "tx", "0x10", "custom", "10 02"):
            self.assertIn(piece, out)

        rc, out, err = self.invoke("--url", self.url, "dev", "packets")
        self.assertEqual((rc, out.strip(), err), (0, "No packets captured yet.", ""))
        self.assertEqual(self.requests[-1]["path"], "/api/dev/packets?since=0")

        diag = {"ok": True, "firmware": "1.2.3", "battery": {"left": 80}}
        self.route("GET", "/api/dev/diagnostics", diag)
        rc, out, err = self.invoke("--url", self.url, "dev", "diagnostics")
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(json.loads(out), diag)

        self.route(
            "GET",
            "/api/battery/intelligence",
            {
                "samples": [{"label": "2026-12-25 12:00", "left": 80, "right": 78, "case": None}],
                "imbalance": 2,
                "drain_per_hour": 3.5,
                "est_hours_left": 21.4,
            },
        )
        rc, out, err = self.invoke("--url", self.url, "dev", "battery")
        self.assertEqual((rc, err), (0, ""))
        for line in (
            "Samples:      1",
            "Imbalance:    2",
            "Drain/hour:   3.5",
            "Est. left:    21.4",
            "Latest:       2026-12-25 12:00 L 80% R 78% case -",
        ):
            self.assertIn(line, out)


class CliEntryPointTests(_CliServerCase):
    def test_url_env_resolution_and_env_driven_main(self):
        with mock.patch.dict(os.environ, {"ORAIMO_URL": "", "SPACEBUDS_WEB_PORT": ""}, clear=False):
            self.assertEqual(cli._resolve_url({}), "http://127.0.0.1:8737")
            self.assertEqual(cli._resolve_url({"url": "http://127.0.0.1:7000"}), "http://127.0.0.1:7000")
            os.environ["SPACEBUDS_WEB_PORT"] = "8799"
            self.assertEqual(cli._resolve_url({}), "http://127.0.0.1:8799")
            os.environ["ORAIMO_URL"] = "http://localhost:9000"
            self.assertEqual(cli._resolve_url({}), "http://localhost:9000")
            self.assertEqual(cli._resolve_url({"url": "http://127.0.0.1:7000"}), "http://127.0.0.1:7000")
            for bad in ("abc", "0", "70000", "-1"):
                with self.subTest(bad=bad):
                    os.environ["ORAIMO_URL"] = ""
                    os.environ["SPACEBUDS_WEB_PORT"] = bad
                    with self.assertRaises(cli.CliError):
                        cli._resolve_url({})

        self.route("GET", "/api/state", {"connected": False, "ok": True})
        rc, out, err = self.invoke("status", env={"ORAIMO_URL": self.url})
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("Connected: no", out)

        self.requests.clear()
        rc, out, err = self.invoke("status", env={"SPACEBUDS_WEB_PORT": str(self.httpd.server_address[1])})
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(len(self.requests), 1)

        rc, out, err = self.invoke("status", env={"ORAIMO_URL": "https://127.0.0.1:8737"})
        self.assertEqual(rc, 1)
        self.assertIn("--url must use http://", err)

    def test_usage_errors_exit_codes_and_no_requests(self):
        checks = [
            ((), 0, None, "usage: oraimo-cli"),
            (("--version",), 0, None, f"oraimo-cli {cli.VERSION}"),
            (("--url",), 2, "--url needs a value", None),
            (("--timeout",), 2, "--timeout needs a value", None),
            (("--url", self.url, "--timeout", "abc", "status"), 1, "--timeout must be a number", None),
            (("--url", self.url, "--timeout", "0", "status"), 1, "--timeout must be between 1 and 120 seconds", None),
            (("--url", self.url, "--timeout", "121", "status"), 1, "--timeout must be between 1 and 120 seconds", None),
            (("--url", self.url, "--timeout", "-5", "status"), 1, "--timeout must be between 1 and 120 seconds", None),
            (("--url", self.url, "not-a-command"), 2, "invalid choice", None),
            (("--url", self.url, "eq", "set", "six"), 2, "invalid int value", None),
            (("--url", self.url, "firmware", "update"), 2, "--confirm-version", None),
            (("--url", "https://127.0.0.1:8737", "status"), 1, "--url must use http://", None),
            (("--url", self.url, "eq", "set", "3", "1", "2"), 1, "values are only accepted with EQ mode 6", None),
        ]
        for argv, expected_rc, expected_err, expected_out in checks:
            with self.subTest(argv=argv):
                self.requests.clear()
                rc, out, err = self.invoke(*argv)
                self.assertEqual(rc, expected_rc, (out, err))
                if expected_err is not None:
                    self.assertIn(expected_err, err)
                if expected_out is not None:
                    self.assertIn(expected_out, out)
                self.assertEqual(self.requests, [])

    def test_serve_validation_and_dispatch(self):
        rc, out, err = self.invoke("serve", "--web-port", "0")
        self.assertEqual(rc, 1)
        self.assertIn("--web-port must be between 1 and 65535", err)
        rc, out, err = self.invoke("serve", "--web-port", "70000")
        self.assertEqual(rc, 1)
        self.assertIn("--web-port must be between 1 and 65535", err)

        seen = {}

        def fake_server_main():
            seen["argv"] = list(sys.argv)
            seen["web_port"] = os.environ.get("SPACEBUDS_WEB_PORT")
            return 0

        before_argv = list(sys.argv)
        with mock.patch.object(server, "main", new=fake_server_main):
            rc, out, err = self.invoke("serve", "COM4", "--web-port", "8899", "--no-open")
            self.assertEqual((rc, err), (0, ""))
            self.assertEqual(seen["argv"], ["server.py", "COM4", "--no-open"])
            self.assertEqual(seen["web_port"], "8899")
            self.assertEqual(sys.argv, before_argv)

            rc, out, err = self.invoke("serve")
            self.assertEqual((rc, err), (0, ""))
            self.assertEqual(seen["argv"], ["server.py"])
            self.assertEqual(seen["web_port"], "8737")
            self.assertEqual(sys.argv, before_argv)

            # Serve dispatches from an installed wheel too: no source-tree check.
            missing = self.tmp / "not-the-tree"
            missing.mkdir()
            with mock.patch.object(cli, "__file__", str(missing / "cli.py")):
                rc, out, err = self.invoke("serve", "--web-port", "8899")
            self.assertEqual((rc, err), (0, ""))
            self.assertEqual(seen["web_port"], "8899")


class _CliRealController(_FakeController):
    def state(self):
        return {"ok": True, "connected": False, "product": {}, "game": False}


class CliRealServerBoundaryTests(_TempStores):
    def setUp(self) -> None:
        super().setUp()
        self.fake = _CliRealController(self.tmp)

        class QuietHandler(server.Handler):
            def log_message(self, fmt, *args):
                pass

        QuietHandler.controller = self.fake  # type: ignore[attr-defined]
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        super().tearDown()

    def _invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict(os.environ, {"ORAIMO_URL": "", "SPACEBUDS_WEB_PORT": ""}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            rc = cli.main(["--url", self.base, *argv])
        return rc, out.getvalue(), err.getvalue()

    def test_cli_requests_pass_the_real_http_boundary_and_security_headers(self):
        api = cli.Api(self.base)
        data = api.request("GET", "/api/settings")
        self.assertTrue(data["ok"])
        self.assertTrue(data["settings"]["hooks_enabled"])

        posted = api.request("POST", "/api/settings", {"hooks_enabled": False})
        self.assertTrue(posted["ok"])
        self.assertFalse(posted["settings"]["hooks_enabled"])

        rc, out, err = self._invoke("doctor")
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn(
            "Headers:    X-Content-Type-Options, X-Frame-Options, "
            "Referrer-Policy, Content-Security-Policy present",
            out,
        )

        rc, out, err = self._invoke("--json", "settings", "show")
        self.assertEqual((rc, err), (0, ""))
        shown = json.loads(out)
        self.assertFalse(shown["settings"]["hooks_enabled"])

        rc, out, err = self._invoke("--json", "settings", "set", "--hooks", "on", "--poll-ms", "6000")
        self.assertEqual((rc, err), (0, ""), out)
        changed = json.loads(out)
        self.assertTrue(changed["settings"]["hooks_enabled"])
        self.assertEqual(changed["settings"]["poll_interval_ms"], 6000)
        self.assertEqual(self.fake.settings.get()["poll_interval_ms"], 6000)


class SemVerAndBetaClassifierTests(unittest.TestCase):
    def test_semver_preserves_trailing_zeros_and_rejects_invalid(self):
        import version

        self.assertEqual(version.parse_semver("1.2.340"), (1, 2, 340))
        self.assertEqual(version.parse_semver("1.2.34"), (1, 2, 34))
        self.assertNotEqual(version.parse_semver("1.2.340"), version.parse_semver("1.2.34"))
        self.assertEqual(version.compare_semver("1.2.34", "1.2.340"), -1)
        self.assertEqual(version.validate_semver("1.2.340"), "1.2.340")
        self.assertEqual(version.release_tag("1.2.340"), "v1.2.340")
        self.assertEqual(version.minor_line("1.2.340"), "1.2.x")
        for bad in ("v1.0.0", "1.0", "1.0.0.0", "01.0.0", "1.0.0-beta", "", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    version.parse_semver(bad)  # type: ignore[arg-type]

    def test_version_consistency_check_passes_and_beta_classifier_set(self):
        import importlib.util
        import version

        script_path = pathlib.Path(server.__file__).resolve().parent / "scripts" / "check_version.py"
        spec = importlib.util.spec_from_file_location("check_version", script_path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.check_repo(), [])
        self.assertEqual(mod.check_repo(tag=version.release_tag()), [])
        self.assertNotEqual(mod.check_repo(tag="v9.9.9"), [])
        pyproject = (pathlib.Path(server.__file__).resolve().parent / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("Development Status :: 4 - Beta", pyproject)
        self.assertNotIn("Development Status :: 5 - Production/Stable", pyproject)


class OtaAuditAndExperimentalModalTests(unittest.TestCase):
    def test_audit_logger_records_redacts_and_captures_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_dir = pathlib.Path(tmp) / "audit"
            logger = ota.OtaAuditLogger(
                ota_tn="323P",
                chip="JL",
                device_type=3231,
                form_factor="in_ear",
                current_version="1.0.0",
                verbose=True,
                audit_dir=audit_dir,
            )
            try:
                logger.attach_packet_log()
                logger.record("preflight_test", {"bt_mac": "08:E4:DF:11:79:DA", "path": str(pathlib.Path.home() / "x")})
                studio.PACKET_LOG.record("JL", "TX", 0x03, b"\xFF\xFF\xFF\xFF\x00", flags=0xC0, note="test")
                studio.PACKET_LOG.record("JL", "TX", 0xE5, bytes(range(128)), flags=0xC0, note="bulk_block")
            finally:
                logger.finish({"phase": "done", "error": None})

            data = json.loads(logger.path.read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "high_verbosity")
            self.assertEqual(data["app"]["version"], ota.APP_VERSION)
            self.assertGreaterEqual(data["event_count"], 3)
            raw = logger.path.read_text(encoding="utf-8")
            self.assertNotIn("08:E4:DF:11:79:DA", raw)
            self.assertIn("08:E4:DF:XX:XX:XX", raw)
            frame_ops = [ev["data"]["opcode"] for ev in data["events"] if ev["kind"] == "frame"]
            self.assertIn("0x03", frame_ops)
            self.assertIn("0xE5", frame_ops)
            bulk = next(ev["data"] for ev in data["events"] if ev["kind"] == "frame" and ev["data"]["opcode"] == "0xE5")
            self.assertIn("bytes omitted", bulk["hex"])

    def test_audit_path_traversal_rejected_and_http_download_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_dir = pathlib.Path(tmp) / "audit"
            with mock.patch.object(ota, "OTA_AUDIT_DIR", audit_dir):
                mgr = ota.OtaJobManager()
                for bad in ("../server.py", "ota_audit_../../x.json", "foo/bar.json", "bad.json"):
                    self.assertIsNone(ota._safe_audit_path(bad))
                    self.assertIsNone(mgr.get_audit_log_bytes(bad))

                logger = ota.OtaAuditLogger(
                    ota_tn="323P",
                    chip="JL",
                    device_type=3231,
                    form_factor="in_ear",
                    current_version="1.0.0",
                    verbose=True,
                    audit_dir=audit_dir,
                )
                logger.record("check", {"ok": True})
                logger.finish({"phase": "error", "error": "simulated"})
                with mgr._lock:
                    mgr._status["audit_log_id"] = logger.log_id

                fake = _CliRealController(pathlib.Path(tmp))
                fake.ota = mgr

                class QuietHandler(server.Handler):
                    def log_message(self, fmt, *args):
                        pass

                QuietHandler.controller = fake  # type: ignore[attr-defined]
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
                thread = threading.Thread(target=httpd.serve_forever, daemon=True)
                thread.start()
                try:
                    import urllib.request
                    port = httpd.server_address[1]
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/version") as r:
                        ver = json.loads(r.read().decode("utf-8"))
                        self.assertEqual(ver["version"], ota.APP_VERSION)
                        self.assertEqual(ver["channel"], "beta")
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/api/firmware/audit-log?id={logger.log_id}"
                    ) as r:
                        self.assertEqual(r.status, 200)
                        self.assertIn("attachment; filename=", r.headers.get("Content-Disposition", ""))
                        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
                        downloaded = json.loads(r.read().decode("utf-8"))
                        self.assertEqual(downloaded["log_id"], logger.log_id)
                finally:
                    httpd.shutdown()
                    httpd.server_close()
                    thread.join(timeout=5)

    def test_experimental_fw_modal_requires_ack_and_offers_audit_button(self):
        html = (pathlib.Path(server.__file__).resolve().parent / "ui" / "index.html").read_text(encoding="utf-8")
        app_js = (pathlib.Path(server.__file__).resolve().parent / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn("experimental", html.lower())
        self.assertIn('id="fwAckCheck"', html)
        self.assertIn('id="confirmFwUpgradeAudit" type="button" disabled', html)
        self.assertIn('id="confirmFwUpgrade" type="button" disabled', html)
        self.assertIn('id="fwAuditDownloadBtn"', html)
        self.assertIn("debug_audit: Boolean(debugAudit)", app_js)


class AuditRegressionBugFixTests(unittest.TestCase):
    def test_bt_keys_list_includes_names_and_correct_gesture_order(self):
        ctrl = server.Controller.__new__(server.Controller)

        class _FakeBtDev:
            def read_state(self):
                return {
                    "keys": {
                        "L": {"1x": 0, "2x": 7, "3x": 4, "long": 9},
                        "R": {"1x": 1, "2x": 8, "3x": 3, "long": 5},
                    }
                }

        rows = ctrl._bt_keys_list(_FakeBtDev())
        self.assertEqual(len(rows), 8)
        left = {r["gesture"]: r for r in rows if r["ear"] == 1}
        self.assertEqual([left[g]["action"] for g in (1, 2, 3, 4)], [0, 7, 4, 9])
        for row in rows:
            self.assertIsInstance(row.get("gesture_name"), str)
            self.assertIsInstance(row.get("action_name"), str)
            self.assertTrue(row["action_name"])
        # key_mode_of inspects gesture 2 (2x): L has 2x=7 (None=0), NOT long=9 (Volume=2)
        self.assertEqual(server.key_mode_of(rows, 1), 0)
        # R has 2x=8; verify Music control when 2x=5
        rows_music = [{**r, "action": 5} if (r["ear"] == 1 and r["gesture"] == 2) else r for r in rows]
        self.assertEqual(server.key_mode_of(rows_music, 1), 1)

    def test_battery_tracker_tiny_drain_no_zero_division(self):
        tracker = studio.BatteryTracker()
        tracker._samples.clear()
        tracker._samples.append({"ts": 1000.0, "left": 100, "right": 100, "case": None})
        tracker._samples.append({"ts": 1000.0 + 12 * 3600.0, "left": 100, "right": 99, "case": None})
        s = tracker.summary()
        self.assertEqual(s["drain_per_hour"], 0.0)
        self.assertIsNone(s["est_hours_left"])

    def test_dev_mode_enforced_and_unknown_profile_returns_404(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = _CliRealController(pathlib.Path(tmp))
            fake.settings.update({"dev_mode": False})

            def _missing_profile(pid):
                raise server.DeviceError(f"Profile '{pid}' not found")

            fake.apply_profile = _missing_profile  # type: ignore[method-assign]

            class QuietHandler(server.Handler):
                def log_message(self, fmt, *args):
                    pass

            QuietHandler.controller = fake  # type: ignore[attr-defined]
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                import urllib.error
                import urllib.request

                port = httpd.server_address[1]
                for path in ("/api/dev/packets", "/api/dev/diagnostics"):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(f"http://127.0.0.1:{port}{path}")
                    self.assertEqual(ctx.exception.code, 403)
                    ctx.exception.close()

                for path, body in (
                    ("/api/dev/packets/clear", b"{}"),
                    ("/api/dev/command", b'{"opcode":"0x03","payload":""}'),
                ):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}{path}",
                        data=body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req)
                    self.assertEqual(ctx.exception.code, 403)
                    ctx.exception.close()

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/profiles/apply",
                    data=b'{"id":"does-not-exist"}',
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 404)
                ctx.exception.close()
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
