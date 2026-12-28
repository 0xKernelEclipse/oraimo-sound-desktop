#!/usr/bin/env python3
"""oraimo-cli: command-line client for the local oraimo Sound control server.

The CLI only talks to the local HTTP API on 127.0.0.1/localhost and mirrors the
server's request boundary: a loopback Host header and application/json for every
POST. It never opens a serial port itself; all reads and writes go through the
running control panel, so its firmware/OTA guards stay the single authority.
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import version

VERSION = version.__version__
DEFAULT_PORT = 8737
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
DEFAULT_TIMEOUT = 20.0
ANC_MODES = {"0": 0, "off": 0, "1": 1, "noise": 1, "anc": 1, "2": 2, "transparency": 2, "trans": 2}
KEY_EARS = {"1": 1, "left": 1, "l": 1, "2": 2, "right": 2, "r": 2}
KEY_GESTURES = {
    "1": 1,
    "single": 1,
    "2": 2,
    "double": 2,
    "3": 3,
    "triple": 3,
    "4": 4,
    "long": 4,
    "5": 5,
    "long3": 5,
}
KEY_MODES = {"0": 0, "none": 0, "1": 1, "music": 1, "music control": 1, "2": 2, "volume": 2, "volume control": 2}
SHORTCUT_KEYS = ("anc_cycle", "game_toggle", "open_app")
_UNSET = object()


class CliError(Exception):
    """User-facing CLI failure (bad arguments, unreachable server, API error)."""


class ApiError(CliError):
    """The server answered with an error status or an {"ok": false} payload."""

    def __init__(self, message: str, status: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status = status
        self.payload = payload


@dataclass
class Ctx:
    api: Api
    json_mode: bool = False
    yes: bool = False

    def get(self, path: str) -> dict:
        return self.api.request("GET", path)

    def post(self, path: str, payload: dict | None = None) -> dict:
        return self.api.request("POST", path, payload if payload is not None else {})


class Api:
    """Minimal JSON client restricted to the local control panel."""

    def __init__(self, base_url: str, timeout: float = DEFAULT_TIMEOUT):
        parsed = urlsplit(base_url)
        if parsed.scheme != "http":
            raise CliError("--url must use http:// (the control server is plain local HTTP)")
        if parsed.username or parsed.password:
            raise CliError("--url must not contain credentials")
        host = (parsed.hostname or "").lower()
        if host not in ("127.0.0.1", "localhost"):
            raise CliError("--url must point at 127.0.0.1 or localhost (the control server is loopback-only)")
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise CliError("--url must be a bare origin such as http://127.0.0.1:8737")
        try:
            port = 80 if parsed.port is None else parsed.port
        except ValueError as exc:
            raise CliError(f"invalid port in --url: {exc}") from exc
        if not 1 <= port <= 65535:
            raise CliError("--url port must be between 1 and 65535")
        if not math.isfinite(timeout) or not 1 <= timeout <= 120:
            raise CliError("--timeout must be between 1 and 120 seconds")
        self.host = host
        self.port = port
        self.timeout = timeout
        self.base_url = f"http://{host}:{port}"
        self.last_headers: dict[str, str] = {}

    def request(self, method: str, path: str, payload: Any = _UNSET) -> dict:
        if not path.startswith("/api/"):
            raise CliError(f"refusing non-API path: {path}")
        body: bytes | None = None
        headers = {
            "Accept": "application/json",
            "Host": f"{self.host}:{self.port}",
            "User-Agent": f"oraimo-cli/{VERSION}",
            "Connection": "close",
        }
        if payload is not _UNSET:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
            # The server accepts an absent Origin; sending the matching local
            # origin exercises the same allow-list a browser UI uses.
            headers["Origin"] = self.base_url

        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            status = resp.status
            self.last_headers = {k.lower(): v for k, v in resp.getheaders()}
        except (OSError, http.client.HTTPException) as exc:
            raise CliError(
                f"cannot reach the local control server at {self.base_url}: {exc}. "
                "Start it with run.bat (or python server.py)."
            ) from exc
        finally:
            conn.close()

        if len(raw) > MAX_RESPONSE_BYTES:
            raise CliError("server response exceeded the 8 MiB CLI safety limit")
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, ValueError) as exc:
            if status >= 400:
                raise ApiError(f"HTTP {status}: non-JSON response from server", status=status) from exc
            raise CliError("server returned a non-JSON response") from exc
        if not isinstance(data, dict):
            if status >= 400:
                raise ApiError(f"HTTP {status}: request failed", status=status, payload=data)
            raise CliError("server returned unexpected JSON (expected an object)")
        if status >= 400:
            message = str(data.get("error") or data.get("message") or f"HTTP {status}")
            raise ApiError(message, status=status, payload=data)
        if data.get("ok") is False:
            raise ApiError(str(data.get("error") or data.get("message") or "request failed"), status=status, payload=data)
        return data


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _on_off(value: Any) -> str:
    if value is True:
        return "on"
    if value is False:
        return "off"
    return "-"


def _pct(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{int(value)}%"
    return "-"


def _emit_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _print_table(headers: list[str], rows: list[list[Any]]) -> None:
    cells = [[str(c) for c in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers).rstrip())
    for row in cells:
        print(fmt.format(*row).rstrip())


def _parse_bool(raw: str) -> bool:
    val = str(raw).strip().lower()
    if val in ("on", "true", "1", "yes"):
        return True
    if val in ("off", "false", "0", "no"):
        return False
    raise CliError(f"expected on/off, got {raw!r}")


def _parse_int(raw: Any, label: str) -> int:
    try:
        val = int(str(raw), 0)
    except (TypeError, ValueError) as exc:
        raise CliError(f"{label} must be an integer, got {raw!r}") from exc
    return val


def _confirm(ctx: Ctx, prompt: str) -> None:
    if ctx.yes:
        return
    if not sys.stdin.isatty():
        raise CliError(f"{prompt} Pass --yes to confirm in non-interactive use.")
    answer = input(f"{prompt} [y/N]: ").strip().lower()
    if answer not in ("y", "yes"):
        raise CliError("cancelled")


def _parse_curve(tokens: list[str]) -> list[int]:
    flat = " ".join(tokens).replace(",", " ").split()
    if len(flat) != 10:
        raise CliError(f"custom EQ needs exactly 10 values (-10..10), got {len(flat)}")
    values: list[int] = []
    for tok in flat:
        try:
            value = float(tok)
        except ValueError as exc:
            raise CliError(f"EQ value is not numeric: {tok!r}") from exc
        if not math.isfinite(value):
            raise CliError(f"EQ value must be finite: {tok!r}")
        values.append(max(-10, min(10, int(value))))
    return values


# ---------------------------------------------------------------------------
# Status / device commands
# ---------------------------------------------------------------------------


def print_state(data: dict) -> None:
    print(f"Connected: {'yes' if data.get('connected') else 'no'}")
    if data.get("error"):
        print(f"Error:     {data['error']}")
    product = data.get("product") or {}
    if product.get("name"):
        print(
            f"Product:   {product['name']} "
            f"(type {data.get('device_type', product.get('device_type', '-'))}, "
            f"id {data.get('product_id', product.get('product_id', '-'))}, "
            f"colour {data.get('color_index', '-')})"
        )
    if data.get("port"):
        print(f"Port:      {data['port']}")
    if data.get("firmware"):
        update = " (update available)" if data.get("firmware_update") else ""
        print(f"Firmware:  {data['firmware']} [{data.get('chip') or '-'}]{update}")
    batt = data.get("battery") or {}
    if isinstance(batt, dict) and (batt.get("left") is not None or batt.get("right") is not None or batt.get("case") is not None):
        print(f"Battery:   left {_pct(batt.get('left'))} | right {_pct(batt.get('right'))} | case {_pct(batt.get('case'))}")
    if "anc" in data:
        label = data.get("anc_label") or ANC_MODES.get(str(data.get("anc")), data.get("anc"))
        print(f"ANC:       {label}")
    if "game" in data:
        print(f"Game mode: {_on_off(data.get('game'))}")
    if "space" in data:
        print(f"Sound360:  {_on_off(data.get('space'))}")
    if data.get("dual_device") is not None:
        print(f"Dual dev.: {_on_off(data.get('dual_device'))}")
    ota = data.get("ota")
    if isinstance(ota, dict) and (ota.get("active") or ota.get("phase") not in (None, "idle")):
        print(f"OTA:       {ota.get('phase')} {int(ota.get('progress') or 0)}% {ota.get('message') or ''}".rstrip())


def cmd_status(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/state")
    if args.state_raw or ctx.json_mode:
        _emit_json(data)
    else:
        print_state(data)
    return 0


def cmd_ports(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/ports?scan=1" if args.scan else "/api/ports")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    rows: list[list[Any]] = []
    for p in data.get("ports") or []:
        rows.append([
            p.get("device") or p.get("port") or "-",
            "BT SPP" if p.get("is_bt") else "serial",
            p.get("model_name") or p.get("name") or "-",
            p.get("mac") or "-",
            "yes" if p.get("recommended") else "no",
        ])
    for b in data.get("beacons") or []:
        rows.append([
            b.get("ble_address") or "-",
            "BLE",
            b.get("model_name") or b.get("name") or "-",
            b.get("mac") or "-",
            "-",
        ])
    if not rows:
        print("No serial, Bluetooth or BLE devices found.")
        return 0
    _print_table(["DEVICE", "KIND", "PRODUCT", "MAC", "RECOMMENDED"], rows)
    return 0


def cmd_catalog(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/catalog")
    products = data.get("products") or []
    query = (args.query or "").strip().lower()
    chip = (args.chip or "").strip().upper()
    rows = []
    for p in products:
        if chip and str(p.get("chip", "")).upper() != chip:
            continue
        if query and query not in f"{p.get('name', '')} {p.get('product_id', '')} {p.get('device_type', '')} {p.get('ota_tn', '')}".lower():
            continue
        rows.append(p)
    if ctx.json_mode:
        _emit_json(rows)
        return 0
    if not rows:
        print("No matching catalog products.")
        return 0
    _print_table(
        ["PRODUCT_ID", "DEVICE_TYPE", "CHIP", "NAME", "VARIANTS", "OTA_TN"],
        [[p.get("product_id"), p.get("device_type"), p.get("chip"), p.get("name"), p.get("variants_count"), p.get("ota_tn")] for p in rows],
    )
    return 0


def cmd_device(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/device")
    _emit_json(data)
    return 0


def cmd_doctor(ctx: Ctx, args: argparse.Namespace) -> int:
    state = ctx.get("/api/state")
    headers = ctx.api.last_headers
    found = {
        name: headers.get(name)
        for name in (
            "x-content-type-options",
            "x-frame-options",
            "referrer-policy",
            "content-security-policy",
        )
    }
    if ctx.json_mode:
        _emit_json({"url": ctx.api.base_url, "reachable": True, "headers": found, "state": state})
        return 0
    print(f"Server:     {ctx.api.base_url} (reachable)")
    missing = [name for name, val in found.items() if not val]
    if missing:
        print(f"Headers:    missing {', '.join(missing)} (older server build?)")
    else:
        print(
            "Headers:    X-Content-Type-Options, X-Frame-Options, "
            "Referrer-Policy, Content-Security-Policy present"
        )
    print_state(state)
    return 0


def cmd_eq_show(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/eq")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    eq = data.get("eq") or {}
    names = data.get("mode_names") or {}
    mode = eq.get("mode")
    print(f"EQ mode: {mode} ({names.get(str(mode), 'unknown')})  dynamic={bool(eq.get('dynamic'))}")
    values = eq.get("values") or []
    print("Values:  " + " ".join(str(v) for v in values))
    exclusive = data.get("exclusive")
    exclusive_presets = exclusive.get("presets") if isinstance(exclusive, dict) else None
    exclusive_available = bool(isinstance(exclusive, dict) and exclusive.get("available"))
    # Speaker models list the six SpaceBox presets under Exclusive only.
    exclusive_modes = (
        {p.get("mode") for p in exclusive_presets}
        if exclusive_presets and exclusive_available
        else set()
    )
    rows = []
    for p in data.get("presets") or []:
        if p.get("mode") in exclusive_modes:
            continue
        rows.append([p.get("mode"), p.get("name"), " ".join(str(v) for v in (p.get("values") or []))])
    premium = data.get("premium")
    if isinstance(premium, dict):
        rows.append([premium.get("mode"), premium.get("name"), " ".join(str(v) for v in (premium.get("values") or []))])
    custom = data.get("custom") or []
    for i, item in enumerate(custom):
        rows.append([f"c{i}", item.get("name", f"Custom {i + 1}"), " ".join(str(v) for v in (item.get("values") or []))])
    if rows:
        _print_table(["MODE", "PRESET", "CURVE"], rows)
    if exclusive_presets:
        label = exclusive.get("device") or "oraimo SpaceBox (300)"
        title = f"Exclusive to {label}"
        if not exclusive_available:
            title += " (applied as Custom EQ on this device)"
        print(f"{title}:")
        if exclusive_available:
            ex_rows = [
                [p.get("mode"), p.get("name"), " ".join(str(v) for v in (p.get("values") or []))]
                for p in exclusive_presets
            ]
            _print_table(["MODE", "PRESET", "CURVE"], ex_rows)
        else:
            ex_rows = [
                [p.get("name"), " ".join(str(v) for v in (p.get("values") or []))]
                for p in exclusive_presets
            ]
            _print_table(["PRESET", "CURVE"], ex_rows)
    return 0


def cmd_eq_set(ctx: Ctx, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {"mode": args.mode}
    if args.mode == 6:
        if not args.values:
            raise CliError("EQ mode 6 (custom) needs 10 values, e.g. `eq set 6 3 2 1 0 0 -1 -2 0 0 0`")
        payload["values"] = _parse_curve(args.values)
    elif args.values:
        raise CliError("values are only accepted with EQ mode 6 (custom)")
    data = ctx.post("/api/eq", payload)
    if ctx.json_mode:
        _emit_json(data)
    else:
        eq = data.get("eq") or {}
        print(f"EQ applied: mode {eq.get('mode')}  values {' '.join(str(v) for v in (eq.get('values') or []))}")
    return 0


def cmd_eq_save(ctx: Ctx, args: argparse.Namespace) -> int:
    if not args.values:
        raise CliError("eq save needs 10 values (-10..10), e.g. `eq save 3 2 1 0 0 -1 -2 0 0 0`")
    data = ctx.post("/api/eq/custom", {"values": _parse_curve(args.values)})
    if ctx.json_mode:
        _emit_json(data)
    else:
        custom = data.get("custom") or []
        eq = data.get("eq") or {}
        print(f"Saved custom EQ preset ({len(custom)} saved) and applied it: mode {eq.get('mode')}")
    return 0


def cmd_eq_delete(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Delete saved custom EQ preset index {args.index}?")
    data = ctx.post("/api/eq/custom/delete", {"index": args.index})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Removed custom EQ preset index {args.index} ({len(data.get('custom') or [])} saved).")
    return 0


def cmd_anc(ctx: Ctx, args: argparse.Namespace) -> int:
    if args.mode is None:
        data = ctx.get("/api/state")
        if ctx.json_mode:
            _emit_json(data)
        else:
            print(f"ANC: {data.get('anc_label') or data.get('anc')}")
        return 0
    key = str(args.mode).strip().lower()
    if key not in ANC_MODES:
        raise CliError("ANC mode must be off, noise, transparency, 0, 1 or 2")
    data = ctx.post("/api/anc", {"mode": ANC_MODES[key]})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"ANC: {data.get('anc_label') or data.get('anc')}")
    return 0


def _toggle_or_set(ctx: Ctx, args: argparse.Namespace, field: str, endpoint: str, label: str) -> int:
    if args.value is None:
        data = ctx.get("/api/state")
        if ctx.json_mode:
            _emit_json(data)
        else:
            print(f"{label}: {_on_off(data.get(field))}")
        return 0
    raw = str(args.value).strip().lower()
    if raw == "toggle":
        state = ctx.get("/api/state")
        if not state.get("connected"):
            raise CliError("device is not connected")
        value = not bool(state.get(field))
    else:
        value = _parse_bool(raw)
    data = ctx.post(endpoint, {"on": value})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"{label}: {_on_off(data.get(field, value))}")
    return 0


def cmd_game(ctx: Ctx, args: argparse.Namespace) -> int:
    return _toggle_or_set(ctx, args, "game", "/api/game", "Game mode")


def cmd_space(ctx: Ctx, args: argparse.Namespace) -> int:
    return _toggle_or_set(ctx, args, "space", "/api/space", "Sound360")


def cmd_find(ctx: Ctx, args: argparse.Namespace) -> int:
    value = _parse_bool(args.value)
    data = ctx.post("/api/find", {"on": value})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Find device: {_on_off(bool(data.get('finding', value)))}")
    return 0


def cmd_dual(ctx: Ctx, args: argparse.Namespace) -> int:
    value = _parse_bool(args.value)
    data = ctx.post("/api/dual", {"on": value})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Dual device: {_on_off(data.get('dual_device', value))}")
    return 0


def cmd_name(ctx: Ctx, args: argparse.Namespace) -> int:
    if args.new_name is None:
        data = ctx.get("/api/device")
        if ctx.json_mode:
            _emit_json(data)
        else:
            info = data.get("info") or data
            print(f"Bluetooth name: {info.get('name') or info.get('bt_name') or '(unknown)'}")
        return 0
    data = ctx.post("/api/name", {"name": args.new_name})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Bluetooth name set to: {data.get('bt_name') or args.new_name}")
    return 0


def cmd_variant(ctx: Ctx, args: argparse.Namespace) -> int:
    if args.index is None:
        data = ctx.get("/api/state")
        if ctx.json_mode:
            _emit_json(data)
            return 0
        product = data.get("product") or {}
        variants = product.get("variants") or []
        current = data.get("color_index", 0)
        for i, v in enumerate(variants):
            marker = "*" if i == current else " "
            print(f"{marker} {i}: {v.get('name', 'Variant')}")
        return 0
    data = ctx.post("/api/variant", {"color_index": args.index})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Active colour index: {data.get('color_index')}")
    return 0


def cmd_connect(ctx: Ctx, args: argparse.Namespace) -> int:
    if args.device_type is not None:
        data = ctx.post("/api/model", {"port": args.port, "device_type": args.device_type})
    else:
        data = ctx.post("/api/reconnect", {"port": args.port})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print_state(data)
    return 0


def cmd_unbind(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, "Unbind the current device and hold the link closed?")
    data = ctx.post("/api/unbind", {})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print("Device unbound. Use `oraimo-cli connect PORT` or the UI to reconnect.")
    return 0


# ---------------------------------------------------------------------------
# Touch controls
# ---------------------------------------------------------------------------


def _resolve_ear(raw: str) -> int:
    val = KEY_EARS.get(str(raw).strip().lower())
    if val is None:
        raise CliError(f"ear must be left/right or 1/2, got {raw!r}")
    return val


def _resolve_gesture(raw: str) -> int:
    val = KEY_GESTURES.get(str(raw).strip().lower())
    if val is None:
        raise CliError(f"gesture must be single/double/triple/long or 1-4, got {raw!r}")
    return val


def _resolve_key_mode(raw: str) -> int:
    val = KEY_MODES.get(str(raw).strip().lower())
    if val is None:
        raise CliError(f"mode must be none/music/volume or 0-2, got {raw!r}")
    return val


def _print_keys(data: dict) -> None:
    rows = [
        [k.get("ear_name") or k.get("ear"), k.get("gesture_name") or k.get("gesture"), k.get("action_name") or k.get("action")]
        for k in (data.get("keys") or [])
    ]
    if rows:
        _print_table(["EAR", "GESTURE", "ACTION"], rows)
    ear_modes = data.get("ear_modes") or {}
    if ear_modes:
        print("Ear modes: " + ", ".join(f"{key}={val}" for key, val in ear_modes.items()))


def cmd_keys_show(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/keys")
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_keys(data)
    return 0


def cmd_keys_mode(ctx: Ctx, args: argparse.Namespace) -> int:
    ear = _resolve_ear(args.ear)
    mode = _resolve_key_mode(args.mode)
    data = ctx.post("/api/keys/mode", {"ear": ear, "mode": mode})
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_keys(data)
    return 0


def cmd_keys_set(ctx: Ctx, args: argparse.Namespace) -> int:
    ear = _resolve_ear(args.ear)
    gesture = _resolve_gesture(args.gesture)
    raw_action = str(args.action).strip()
    try:
        action = int(raw_action, 0)
    except ValueError:
        current = ctx.get("/api/keys")
        actions = current.get("actions") or {}
        matches = []
        for code, name in actions.items():
            if str(name).strip().lower() == raw_action.lower():
                matches.append(int(code))
        if not matches:
            available = sorted({str(v).strip() for v in actions.values() if str(v).strip()})
            raise CliError(f"unknown action {raw_action!r}; known actions: {', '.join(available)}")
        action = matches[0]
    data = ctx.post("/api/keys", {"ear": ear, "gesture": gesture, "action": action})
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_keys(data)
    return 0


# ---------------------------------------------------------------------------
# Studio: profiles, themes, settings, hooks
# ---------------------------------------------------------------------------


def _print_profiles(data: dict) -> None:
    rows = []
    for p in data.get("profiles") or []:
        rows.append([
            p.get("id"),
            p.get("name"),
            "yes" if p.get("builtin") else "no",
            p.get("anc") if p.get("anc") is not None else "-",
            p.get("eq_mode") if p.get("eq_mode") is not None else "-",
            _on_off(p.get("game")) if p.get("game") is not None else "-",
            _on_off(p.get("space")) if p.get("space") is not None else "-",
        ])
    _print_table(["ID", "NAME", "BUILTIN", "ANC", "EQ", "GAME", "SOUND360"], rows)


def cmd_profiles_list(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/profiles")
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_profiles(data)
    return 0


def cmd_profiles_apply(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.post("/api/profiles/apply", {"id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Applied profile {args.id}: {', '.join(data.get('applied') or []) or 'no changes'}")
    return 0


def cmd_profiles_save(ctx: Ctx, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {"name": args.name}
    if args.id:
        payload["id"] = args.id
    if args.icon:
        payload["icon"] = args.icon
    if args.anc is not None:
        payload["anc"] = args.anc
    if args.eq_values is not None:
        payload["eq_values"] = _parse_curve(args.eq_values)
        payload["eq_mode"] = 6 if args.eq_mode is None else args.eq_mode
    elif args.eq_mode is not None:
        payload["eq_mode"] = args.eq_mode
    if args.game is not None:
        payload["game"] = _parse_bool(args.game)
    if args.space is not None:
        payload["space"] = _parse_bool(args.space)
    data = ctx.post("/api/profiles", payload)
    if ctx.json_mode:
        _emit_json(data)
    else:
        prof = data.get("profile") or {}
        print(f"Saved profile {prof.get('id')} ({prof.get('name')}).")
    return 0


def cmd_profiles_delete(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Delete custom profile {args.id!r}?")
    data = ctx.post("/api/profiles/delete", {"id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Profile {args.id} {'deleted' if data.get('ok') else 'was not found'}.")
    return 0


def _print_themes(data: dict) -> None:
    active = data.get("active")
    rows = []
    for t in data.get("themes") or []:
        marker = "*" if t.get("id") == active else ""
        rows.append([marker, t.get("id"), t.get("name"), t.get("author") or "-", "yes" if t.get("builtin") else "no"])
    _print_table(["", "ID", "NAME", "AUTHOR", "BUILTIN"], rows)


def cmd_themes_list(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/themes")
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_themes(data)
    return 0


def cmd_themes_set(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.post("/api/themes", {"theme_id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Active theme: {data.get('active')}")
    return 0


def cmd_themes_export(ctx: Ctx, args: argparse.Namespace) -> int:
    payload = {"id": args.id} if args.id else {}
    data = ctx.post("/api/themes/export", payload)
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(data.get("code") or "")
    return 0


def cmd_themes_import(ctx: Ctx, args: argparse.Namespace) -> int:
    if bool(args.file) == bool(args.code):
        raise CliError("provide either a theme share code argument or --file PATH (not both)")
    if args.file:
        path = Path(args.file)
        try:
            if path.stat().st_size > 256 * 1024:
                raise CliError("theme file is larger than 256 KiB")
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CliError(f"cannot read theme file: {exc}") from exc
    elif args.code == "-":
        text = sys.stdin.read(256 * 1024 + 1)
        if len(text) > 256 * 1024:
            raise CliError("stdin theme data is larger than 256 KiB")
    else:
        text = args.code
    data = ctx.post("/api/themes/import", {"code": text.strip()})
    if ctx.json_mode:
        _emit_json(data)
    else:
        theme = data.get("theme") or {}
        print(f"Imported theme {theme.get('id')} ({theme.get('name')}) and made it active.")
    return 0


def cmd_themes_delete(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Delete custom theme {args.id!r}?")
    data = ctx.post("/api/themes/delete", {"id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(
            f"Theme {args.id} {'deleted' if data.get('ok') else 'was not found or is built in'}. "
            f"Active theme: {data.get('active')}"
        )
    return 0


def _print_settings(data: dict) -> None:
    for key in ("theme_id", "hooks_enabled", "dev_mode", "poll_interval_ms", "notifications"):
        print(f"{key}: {data.get(key)}")
    shortcuts = data.get("shortcuts") or {}
    for key in SHORTCUT_KEYS:
        print(f"shortcut.{key}: {shortcuts.get(key, '-')}")


def cmd_settings_show(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/settings")
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_settings(data.get("settings") or {})
    return 0


def cmd_settings_set(ctx: Ctx, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {}
    if args.theme is not None:
        payload["theme_id"] = args.theme
    if args.poll_ms is not None:
        if not 1000 <= args.poll_ms <= 15000:
            raise CliError("--poll-ms must be between 1000 and 15000")
        payload["poll_interval_ms"] = args.poll_ms
    for attr, key in (("hooks", "hooks_enabled"), ("dev", "dev_mode"), ("notifications", "notifications")):
        value = getattr(args, attr)
        if value is not None:
            payload[key] = _parse_bool(value)
    if args.shortcuts:
        shortcuts: dict[str, str] = {}
        for entry in args.shortcuts:
            if "=" not in entry:
                raise CliError(f"shortcut must be KEY=COMBO, got {entry!r}")
            key, combo = entry.split("=", 1)
            key = key.strip().lower()
            combo = combo.strip()
            if key not in SHORTCUT_KEYS:
                raise CliError(f"unknown shortcut {key!r}; allowed: {', '.join(SHORTCUT_KEYS)}")
            if not combo:
                raise CliError(f"shortcut {key!r} needs a key combination")
            shortcuts[key] = combo
        payload["shortcuts"] = shortcuts
    if not payload:
        raise CliError("settings set needs at least one option (try `oraimo-cli settings set --help`)")
    data = ctx.post("/api/settings", payload)
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_settings(data.get("settings") or {})
    return 0


def _print_hooks(data: dict) -> None:
    print(f"Automation engine: {'enabled' if data.get('enabled') else 'disabled'}")
    rows = []
    for h in data.get("hooks") or []:
        rows.append([
            h.get("id"),
            "on" if h.get("enabled") else "off",
            h.get("name"),
            h.get("trigger"),
            h.get("condition"),
            h.get("action"),
            h.get("last_run") or "-",
        ])
    if rows:
        _print_table(["ID", "ON", "NAME", "TRIGGER", "CONDITION", "ACTION", "LAST RUN"], rows)
    else:
        print("No hooks saved.")


def _print_hook_logs(logs: list[dict]) -> None:
    if not logs:
        print("No hook executions yet.")
        return
    rows = [[item.get("ts") or "-", "ok" if item.get("ok") else "fail", item.get("hook"), item.get("trigger"), item.get("result")] for item in logs]
    _print_table(["TIME", "STATUS", "HOOK", "TRIGGER", "RESULT"], rows)


def cmd_hooks_list(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/hooks")
    if ctx.json_mode:
        _emit_json(data)
    else:
        _print_hooks(data)
    return 0


def cmd_hooks_logs(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/hooks")
    if ctx.json_mode:
        _emit_json({"logs": data.get("logs") or []})
    else:
        _print_hook_logs(data.get("logs") or [])
    return 0


def cmd_hooks_run(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Run hook {args.id!r} now? It may change device settings.")
    data = ctx.post("/api/hooks/run", {"id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Hook {args.id}: {data.get('message') or ('ok' if data.get('ok') else 'failed')}")
    return 0


def _find_hook(ctx: Ctx, hook_id: str) -> dict:
    data = ctx.get("/api/hooks")
    hook = next((h for h in data.get("hooks") or [] if h.get("id") == hook_id), None)
    if not isinstance(hook, dict):
        raise CliError(f"hook not found: {hook_id}")
    return hook


def cmd_hooks_toggle(ctx: Ctx, args: argparse.Namespace, enabled: bool) -> int:
    hook = _find_hook(ctx, args.id)
    hook["enabled"] = enabled
    data = ctx.post("/api/hooks", hook)
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Hook {args.id} {'enabled' if enabled else 'disabled'}.")
    return 0


def cmd_hooks_delete(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Delete hook {args.id!r}?")
    data = ctx.post("/api/hooks/delete", {"id": args.id})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"Hook {args.id} {'deleted' if data.get('ok') else 'was not found'}.")
    return 0


def cmd_hooks_clear_logs(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, "Clear all hook execution logs?")
    data = ctx.post("/api/hooks/logs/clear", {})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print("Hook execution logs cleared.")
    return 0


# ---------------------------------------------------------------------------
# Firmware and developer tools
# ---------------------------------------------------------------------------


def cmd_firmware_status(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/firmware/progress")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    active = bool(data.get("active"))
    print(f"OTA active: {active}")
    print(f"Phase:      {data.get('phase') or 'idle'}")
    print(f"Progress:   {int(data.get('progress') or 0)}%")
    if data.get("target_version"):
        print(f"Target:     {data['target_version']}")
    if data.get("message"):
        print(f"Message:    {data['message']}")
    if data.get("error"):
        print(f"Error:      {data['error']}")
    return 0


def cmd_firmware_check(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/firmware/check?refresh=1" if args.refresh else "/api/firmware/check")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    if data.get("error"):
        print(f"Cloud check error: {data['error']}")
    print(f"Product OTA type: {data.get('ota_tn') or '-'}")
    print(f"Installed:        {data.get('current_version') or '-'}")
    print(f"Latest:           {data.get('latest_version') or '-'}")
    print(f"Update found:     {'yes' if data.get('has_update') else 'no'}")
    print(f"OTA safe:         {'yes' if data.get('ota_safe') else 'no'}")
    print(f"Battery ok:       {'yes' if data.get('battery_ok') else 'no'}")
    if data.get("block_reason"):
        print(f"Blocked:          {data['block_reason']}")
    for warning in data.get("warnings") or []:
        print(f"Warning:          {warning}")
    return 0


def cmd_firmware_update(ctx: Ctx, args: argparse.Namespace) -> int:
    if not args.yes:
        raise CliError("firmware flashing requires --yes in addition to --confirm-version VERSION")
    # Re-check against the cloud immediately before asking the server to flash.
    check = ctx.get("/api/firmware/check?refresh=1")
    latest = str(check.get("latest_version") or "")
    if not check.get("ok"):
        raise CliError(f"firmware check failed: {check.get('error') or 'unknown error'}")
    if not check.get("has_update") or not latest:
        raise CliError("no firmware update is available; refusing to start OTA")
    if latest != args.confirm_version:
        raise CliError(f"confirmation mismatch: server reports latest version {latest!r}, not {args.confirm_version!r}")
    if not check.get("ota_safe"):
        raise CliError(f"OTA preflight blocks this update: {check.get('block_reason') or 'unsafe OTA layout'}")
    if not check.get("battery_ok"):
        raise CliError(f"battery preflight blocks this update: {check.get('battery_reason') or 'battery too low'}")
    data = ctx.post("/api/firmware/update", {"confirmed": True})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"OTA started: target {latest}")
        if data.get("message"):
            print(data["message"])
    return 0


def cmd_firmware_cancel(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.post("/api/firmware/cancel", {})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print(f"OTA cancel: {'ok' if data.get('ok') else data.get('error') or 'failed'}")
    return 0


def cmd_dev_packets(ctx: Ctx, args: argparse.Namespace) -> int:
    since = max(0, int(args.since))
    data = ctx.get(f"/api/dev/packets?since={since}")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    packets = data.get("packets") or []
    if not packets:
        print("No packets captured yet.")
        return 0
    rows = []
    for pkt in packets[-200:]:
        rows.append([
            pkt.get("id", "-"),
            pkt.get("ts") or pkt.get("time") or "-",
            pkt.get("dir") or pkt.get("direction") or "-",
            pkt.get("op") or pkt.get("opcode") or "-",
            pkt.get("name") or "-",
            pkt.get("hex") or pkt.get("payload") or "",
        ])
    _print_table(["ID", "TIME", "DIR", "OP", "NAME", "HEX"], rows)
    return 0


def cmd_dev_diagnostics(ctx: Ctx, args: argparse.Namespace) -> int:
    _emit_json(ctx.get("/api/dev/diagnostics"))
    return 0


def cmd_dev_battery(ctx: Ctx, args: argparse.Namespace) -> int:
    data = ctx.get("/api/battery/intelligence")
    if ctx.json_mode:
        _emit_json(data)
        return 0
    samples = data.get("samples") or []
    print(f"Samples:      {len(samples)}")
    print(f"Imbalance:    {data.get('imbalance') if data.get('imbalance') is not None else '-'}")
    print(f"Drain/hour:   {data.get('drain_per_hour') if data.get('drain_per_hour') is not None else '-'}")
    print(f"Est. left:    {data.get('est_hours_left') if data.get('est_hours_left') is not None else '-'}")
    if samples:
        last = samples[-1]
        print(f"Latest:       {last.get('label', '-')} L {_pct(last.get('left'))} R {_pct(last.get('right'))} case {_pct(last.get('case'))}")
    return 0


def cmd_dev_command(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, f"Send raw opcode {args.opcode} payload {args.payload!r} to the connected device?")
    data = ctx.post("/api/dev/command", {"opcode": args.opcode, "payload": args.payload})
    _emit_json(data)
    return 0


def cmd_dev_clear(ctx: Ctx, args: argparse.Namespace) -> int:
    _confirm(ctx, "Clear the captured packet log?")
    data = ctx.post("/api/dev/packets/clear", {})
    if ctx.json_mode:
        _emit_json(data)
    else:
        print("Captured packets cleared.")
    return 0


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------


def cmd_serve(ctx: Ctx | None, args: argparse.Namespace) -> int:
    # Import lazily: client-only commands must not start the controller or scan ports.
    if not 1 <= args.web_port <= 65535:
        raise CliError("--web-port must be between 1 and 65535")
    os.environ["SPACEBUDS_WEB_PORT"] = str(args.web_port)
    import server  # type: ignore[import-not-found]

    server_argv = ["server.py"]
    if args.port:
        server_argv.append(args.port)
    if args.no_open:
        server_argv.append("--no-open")
    old_argv = sys.argv
    try:
        sys.argv = server_argv
        return int(server.main())
    finally:
        sys.argv = old_argv


# ---------------------------------------------------------------------------
# Parser and entry point
# ---------------------------------------------------------------------------


def _add_global_flags(parser: argparse.ArgumentParser) -> None:
    # Defaults are SUPPRESS so the pre-parsed global overrides (accepted before
    # or after the subcommand) are not clobbered.
    parser.add_argument("--url", default=argparse.SUPPRESS, help="control panel origin (default http://127.0.0.1:8737 or $ORAIMO_URL / $SPACEBUDS_WEB_PORT)")
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print raw JSON")
    parser.add_argument("--yes", "-y", action="store_true", default=argparse.SUPPRESS, help="confirm prompts in advance")
    parser.add_argument("--timeout", type=float, default=argparse.SUPPRESS, help="request timeout in seconds (1-120)")


def _extract_globals(argv: list[str]) -> tuple[list[str], dict[str, Any]]:
    """Accept --json/--yes/--url/--timeout before or after subcommands."""
    clean: list[str] = []
    opts: dict[str, Any] = {}
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == "--json":
            opts["json"] = True
        elif token in ("--yes", "-y"):
            opts["yes"] = True
        elif token == "--url":
            if i + 1 >= len(argv):
                raise CliError("--url needs a value")
            opts["url"] = argv[i + 1]
            i += 1
        elif token.startswith("--url="):
            opts["url"] = token.split("=", 1)[1]
        elif token == "--timeout":
            if i + 1 >= len(argv):
                raise CliError("--timeout needs a value")
            opts["timeout"] = argv[i + 1]
            i += 1
        elif token.startswith("--timeout="):
            opts["timeout"] = token.split("=", 1)[1]
        else:
            clean.append(token)
        i += 1
    return clean, opts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oraimo-cli",
        description="Control the local oraimo Sound (spacebuds) panel over its loopback HTTP API.",
        epilog="Global flags --url, --json, --yes and --timeout may appear before or after the command.",
    )
    _add_global_flags(parser)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    p = sub.add_parser("status", help="show connection, battery and audio modes")
    p.add_argument("--raw", dest="state_raw", action="store_true", help="same as `state`")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("state", help="print raw /api/state JSON")
    p.add_argument("--raw", dest="state_raw", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(func=lambda c, a: _state_cmd(c))

    p = sub.add_parser("doctor", help="check the local server, security headers and device state")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("ports", help="list serial/Bluetooth ports and BLE beacons")
    p.add_argument("--scan", action="store_true", help="scan BLE beacons (adds ~2 s)")
    p.set_defaults(func=cmd_ports)

    p = sub.add_parser("catalog", help="browse the built-in product catalog")
    p.add_argument("query", nargs="?", help="filter by name, product id, device type or OTA type")
    p.add_argument("--chip", choices=["JL", "BT", "jl", "bt"], help="filter by protocol chip family")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("device", help="show full device target info and capabilities")
    p.set_defaults(func=cmd_device)

    p = sub.add_parser("eq", help="read or change the equalizer")
    p.set_defaults(func=cmd_eq_show)
    eqsub = p.add_subparsers(dest="eq_command", metavar="ACTION")
    q = eqsub.add_parser("show", help="show current EQ, presets and custom curves")
    q.set_defaults(func=cmd_eq_show)
    q = eqsub.add_parser("set", help="select an EQ mode (mode 6 needs 10 values)")
    q.add_argument("mode", type=int, help="EQ mode 1-8 (6 = custom, 7 = premium where supported)")
    q.add_argument("values", nargs="*", help="10 values for mode 6, e.g. 3 2 1 0 0 -1 -2 0 0 0")
    q.set_defaults(func=cmd_eq_set)
    q = eqsub.add_parser("save", help="save a custom EQ preset and apply it (10 values)")
    q.add_argument("values", nargs="*", help="10 values (-10..10)")
    q.set_defaults(func=cmd_eq_save)
    q = eqsub.add_parser("delete", help="delete a saved custom EQ preset (asks first)")
    q.add_argument("index", type=int, help="0-based saved preset index from `eq show`")
    q.set_defaults(func=cmd_eq_delete)

    p = sub.add_parser("anc", help="show or set noise control")
    p.add_argument("mode", nargs="?", help="off | noise | transparency | 0 | 1 | 2")
    p.set_defaults(func=cmd_anc)

    for name, field, endpoint, label, handler in (
        ("game", "game", "/api/game", "Game mode", cmd_game),
        ("space", "space", "/api/space", "Sound360", cmd_space),
    ):
        p = sub.add_parser(name, help=f"show, set or toggle {label}")
        p.add_argument("value", nargs="?", help="on | off | toggle (omit to show)")
        p.set_defaults(func=handler)

    p = sub.add_parser("find", help="start or stop finding the earbuds")
    p.add_argument("value", help="on | off")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("dual", help="turn dual-device connection on or off")
    p.add_argument("value", help="on | off")
    p.set_defaults(func=cmd_dual)

    p = sub.add_parser("name", help="show or change the Bluetooth device name")
    p.add_argument("new_name", nargs="?", help="new name (up to 32 UTF-8 bytes)")
    p.set_defaults(func=cmd_name)

    p = sub.add_parser("variant", help="show or select the product colour variant")
    p.add_argument("index", nargs="?", type=int, help="colour variant index")
    p.set_defaults(func=cmd_variant)

    p = sub.add_parser("connect", help="reconnect on PORT, optionally selecting a device type")
    p.add_argument("port", help="serial port such as COM3")
    p.add_argument("--device-type", type=int, help="catalog device_type to select before connecting")
    p.set_defaults(func=cmd_connect)

    p = sub.add_parser("unbind", help="disconnect and hold the link closed (asks first)")
    p.set_defaults(func=cmd_unbind)

    p = sub.add_parser("keys", help="read or change touch-control mappings")
    p.set_defaults(func=cmd_keys_show)
    keysub = p.add_subparsers(dest="keys_command", metavar="ACTION")
    q = keysub.add_parser("show", help="show gesture mappings and ear modes")
    q.set_defaults(func=cmd_keys_show)
    q = keysub.add_parser("mode", help="set left/right ear control mode")
    q.add_argument("ear", help="left | right | 1 | 2")
    q.add_argument("mode", help="none | music | volume | 0 | 1 | 2")
    q.set_defaults(func=cmd_keys_mode)
    q = keysub.add_parser("set", help="map one gesture on one ear")
    q.add_argument("ear", help="left | right | 1 | 2")
    q.add_argument("gesture", help="single | double | triple | long | 1-4")
    q.add_argument("action", help="action code or name, e.g. 5 or 'Play/pause'")
    q.set_defaults(func=cmd_keys_set)

    p = sub.add_parser("profiles", help="list, apply, save or delete smart profiles")
    p.set_defaults(func=cmd_profiles_list)
    profsub = p.add_subparsers(dest="profiles_command", metavar="ACTION")
    q = profsub.add_parser("list", help="list built-in and custom profiles")
    q.set_defaults(func=cmd_profiles_list)
    q = profsub.add_parser("apply", help="apply a profile to the device")
    q.add_argument("id", help="profile id")
    q.set_defaults(func=cmd_profiles_apply)
    q = profsub.add_parser("save", help="create or update a custom profile")
    q.add_argument("--name", required=True, help="profile display name")
    q.add_argument("--id", help="existing custom profile id to update")
    q.add_argument("--icon", help="short icon name (letters, digits, _ or -)")
    q.add_argument("--anc", type=int, choices=[0, 1, 2], help="ANC mode 0/1/2")
    q.add_argument("--eq-mode", type=int, help="EQ mode 1-7; 6 uses --eq-values")
    q.add_argument("--eq-values", nargs="+", metavar="V", help="10 custom EQ values (-10..10)")
    q.add_argument("--game", help="on | off")
    q.add_argument("--space", help="on | off")
    q.set_defaults(func=cmd_profiles_save)
    q = profsub.add_parser("delete", help="delete a custom profile (asks first)")
    q.add_argument("id")
    q.set_defaults(func=cmd_profiles_delete)

    p = sub.add_parser("themes", help="list, set, import, export or delete themes")
    p.set_defaults(func=cmd_themes_list)
    themesub = p.add_subparsers(dest="themes_command", metavar="ACTION")
    q = themesub.add_parser("list", help="list built-in and custom themes")
    q.set_defaults(func=cmd_themes_list)
    q = themesub.add_parser("set", help="activate a theme")
    q.add_argument("id")
    q.set_defaults(func=cmd_themes_set)
    q = themesub.add_parser("export", help="print a theme share code")
    q.add_argument("id", nargs="?", help="theme id (default: active theme)")
    q.set_defaults(func=cmd_themes_export)
    q = themesub.add_parser("import", help="import a share code or JSON from a argument, file or stdin")
    q.add_argument("code", nargs="?", help="ORAIMO-THEME:... code, raw JSON, or - for stdin")
    q.add_argument("--file", help="read the code/JSON from a UTF-8 file")
    q.set_defaults(func=cmd_themes_import)
    q = themesub.add_parser("delete", help="delete a custom theme (asks first)")
    q.add_argument("id")
    q.set_defaults(func=cmd_themes_delete)

    p = sub.add_parser("settings", help="show or update settings.json values")
    p.set_defaults(func=cmd_settings_show)
    setsub = p.add_subparsers(dest="settings_command", metavar="ACTION")
    q = setsub.add_parser("show", help="show current settings")
    q.set_defaults(func=cmd_settings_show)
    q = setsub.add_parser("set", help="update one or more settings")
    q.add_argument("--theme", help="theme id (must exist)")
    q.add_argument("--poll-ms", type=int, help="state poll interval 1000-15000")
    q.add_argument("--hooks", help="on | off (hooks engine)")
    q.add_argument("--dev", help="on | off (developer mode)")
    q.add_argument("--notifications", help="on | off")
    q.add_argument("--shortcuts", nargs="+", metavar="KEY=COMBO", help="anc_cycle=, game_toggle=, open_app=")
    q.set_defaults(func=cmd_settings_set)

    p = sub.add_parser("hooks", help="list, enable, disable, run, delete or inspect automation hooks")
    p.set_defaults(func=cmd_hooks_list)
    hooksub = p.add_subparsers(dest="hooks_command", metavar="ACTION")
    q = hooksub.add_parser("list", help="list hooks")
    q.set_defaults(func=cmd_hooks_list)
    q = hooksub.add_parser("logs", help="show execution logs")
    q.set_defaults(func=cmd_hooks_logs)
    q = hooksub.add_parser("run", help="run a hook now (asks first)")
    q.add_argument("id")
    q.set_defaults(func=cmd_hooks_run)
    q = hooksub.add_parser("enable", help="enable a hook")
    q.add_argument("id")
    q.set_defaults(func=lambda c, a: cmd_hooks_toggle(c, a, True))
    q = hooksub.add_parser("disable", help="disable a hook")
    q.add_argument("id")
    q.set_defaults(func=lambda c, a: cmd_hooks_toggle(c, a, False))
    q = hooksub.add_parser("delete", help="delete a hook (asks first)")
    q.add_argument("id")
    q.set_defaults(func=cmd_hooks_delete)
    q = hooksub.add_parser("clear-logs", help="clear the execution log (asks first)")
    q.set_defaults(func=cmd_hooks_clear_logs)

    p = sub.add_parser("firmware", help="check firmware and inspect/cancel/start OTA (guarded)")
    p.set_defaults(func=cmd_firmware_status)
    fwsub = p.add_subparsers(dest="firmware_command", metavar="ACTION")
    q = fwsub.add_parser("status", help="show current OTA progress")
    q.set_defaults(func=cmd_firmware_status)
    q = fwsub.add_parser("progress", help="alias for status")
    q.set_defaults(func=cmd_firmware_status)
    q = fwsub.add_parser("check", help="query the cloud for updates and show safety preflight")
    q.add_argument("--refresh", action="store_true", help="ignore the 2-minute server cache")
    q.set_defaults(func=cmd_firmware_check)
    q = fwsub.add_parser("update", help="flash a verified safe update (requires --yes + --confirm-version)")
    q.add_argument("--confirm-version", required=True, help="exact latest version reported by `firmware check`")
    q.set_defaults(func=cmd_firmware_update)
    q = fwsub.add_parser("cancel", help="cancel the active OTA if the device allows it")
    q.set_defaults(func=cmd_firmware_cancel)

    p = sub.add_parser("dev", help="developer packet log, diagnostics, battery and raw commands")
    p.set_defaults(func=cmd_dev_packets)
    p.add_argument("--since", type=int, default=0, help="only show packets with id greater than this")
    devsub = p.add_subparsers(dest="dev_command", metavar="ACTION")
    q = devsub.add_parser("packets", help="show captured protocol packets")
    q.add_argument("--since", type=int, default=0, help="only show packets with id greater than this")
    q.set_defaults(func=cmd_dev_packets)
    q = devsub.add_parser("diagnostics", help="print full diagnostics JSON")
    q.set_defaults(func=cmd_dev_diagnostics)
    q = devsub.add_parser("battery", help="show battery drain intelligence")
    q.set_defaults(func=cmd_dev_battery)
    q = devsub.add_parser("command", help="send a raw opcode/payload (asks first; OTA opcodes blocked)")
    q.add_argument("opcode", help="opcode such as 0x10 or decimal 16")
    q.add_argument("payload", nargs="?", default="", help="hex payload bytes, e.g. '02 05'")
    q.set_defaults(func=cmd_dev_command)
    q = devsub.add_parser("clear", help="clear the captured packet log (asks first)")
    q.set_defaults(func=cmd_dev_clear)

    p = sub.add_parser("serve", help="start the local control server (foreground)")
    p.add_argument("port", nargs="?", help="serial port override, e.g. COM3")
    p.add_argument("--web-port", type=int, default=DEFAULT_PORT, help="HTTP port (default 8737)")
    p.add_argument("--no-open", action="store_true", help="do not open the Edge app window")
    p.set_defaults(func=cmd_serve)

    return parser


def _state_cmd(ctx: Ctx) -> int:
    data = ctx.get("/api/state")
    _emit_json(data)
    return 0


def _resolve_url(opts: dict[str, Any]) -> str:
    if opts.get("url"):
        return str(opts["url"])
    env_url = (os.environ.get("ORAIMO_URL") or "").strip()
    if env_url:
        return env_url
    raw_port = (os.environ.get("SPACEBUDS_WEB_PORT") or "").strip()
    if raw_port:
        try:
            port = int(raw_port)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError as exc:
            raise CliError("SPACEBUDS_WEB_PORT must be an integer between 1 and 65535") from exc
        return f"http://127.0.0.1:{port}"
    return f"http://127.0.0.1:{DEFAULT_PORT}"


def _configure_stdio() -> None:
    """Keep device names (Arabic, ™, arrows) printable when stdout is piped."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        clean, opts = _extract_globals(raw)
    except CliError as exc:
        print(f"oraimo-cli: error: {exc}", file=sys.stderr)
        return 2
    parser = build_parser()
    args = parser.parse_args(clean)
    args.json = bool(opts.get("json", False))
    args.yes = bool(opts.get("yes", False))
    args.url = opts.get("url")
    args.timeout = opts.get("timeout")
    if not hasattr(args, "func"):
        parser.print_help()
        return 0

    try:
        if args.func is cmd_serve:
            return cmd_serve(None, args)
        try:
            timeout = float(args.timeout) if args.timeout is not None else DEFAULT_TIMEOUT
        except (TypeError, ValueError) as exc:
            raise CliError(f"--timeout must be a number, got {args.timeout!r}") from exc
        api = Api(_resolve_url(opts), timeout=timeout)
        ctx = Ctx(api=api, json_mode=args.json, yes=args.yes)
        return int(args.func(ctx, args) or 0)
    except CliError as exc:
        print(f"oraimo-cli: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("oraimo-cli: cancelled", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
