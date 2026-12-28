"""Local control panel & cross-platform companion for oraimo Audio products.

Serves the web UI and translates actions into JieLi RCSP (`jl_rcsp`) or
Bluetrum AB Mate (`bluetrum_abmate`) protocol frames across Windows, Linux,
and macOS. State shown in the UI is always read back from the device,
never assumed from the click that triggered it.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import bluetrum_abmate
import catalog
import ota
import runtime_paths
import studio
import transport
import version
from jl_rcsp import (
    ANC_LABEL,
    DEVICE_MAC,
    DeviceError,
    EQ_PREMIUM_CURVE,
    EQ_PREMIUM_MODE,
    KEY_ACTION_NAMES,
    KEY_CONTROL_MODES,
    KEY_GESTURE_NAMES,
    SpaceBuds,
    key_mode_functions,
    key_mode_of,
)

HOST = "127.0.0.1"
WEB_PORT = int(os.environ.get("SPACEBUDS_WEB_PORT", "8737"))
ROOT = str(runtime_paths.PACKAGE_DIR)
UI_ROOT = str(runtime_paths.UI_ROOT)
DATA_DIR = str(runtime_paths.DATA_DIR)
CUSTOM_EQ_PATH = str(runtime_paths.DATA_DIR / "custom_eq.json")
VARIANT_PATH = str(runtime_paths.DATA_DIR / "variants.json")

# libpag's Emscripten/embind runtime compiles WebAssembly and uses new Function
# for its method dispatchers, so the page needs 'wasm-unsafe-eval' plus
# 'unsafe-eval'. Everything else is locked to same-origin resources; inline
# styles are allowed because the UI sets style attributes dynamically.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "worker-src 'self' blob:"
)

# Opening a Bluetooth SPP port to earbuds that are off or asleep can block for
# several seconds before the OS gives up. Do not stack attempts: after a failed
# connect, answer /api/state from the cached error until the cooldown expires.
CONNECT_COOLDOWN = 8.0

# The six speaker EQ presets are surfaced on every device as "Exclusive" to the
# SpaceBox (300). Speaker models run them as their native modes; other models
# receive the 10-band curve as a mode-6 Custom EQ write.
EQ_EXCLUSIVE_DEVICE = "oraimo SpaceBox (300)"
EQ_EXCLUSIVE_PRESETS = tuple(catalog.PRESETS_SPEAKER)

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


class CustomEqStore:
    """Custom equalizer curves scoped per physical device.

    The buds only have one custom slot (mode 6), so the named curves live here
    and are pushed to that slot when selected. A file holds a v2 mapping from
    device key to that device's preset list; legacy single-device files are
    read into the default bucket and rewritten as v2 on the next save.
    """

    MAX = 5
    VERSION = 2

    def __init__(self, path: str):
        self.path = os.fspath(path)
        self.lock = threading.Lock()
        self.devices: dict[str, list[dict]] = {}
        self._load()

    @staticmethod
    def _key(device: str | None) -> str:
        return str(device or "").strip()[:128]

    def _clean_presets(self, raw: object) -> list[dict]:
        if not isinstance(raw, list):
            return []
        clean: list[dict] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            values = item.get("values")
            if (
                isinstance(index, bool)
                or not isinstance(index, (int, float))
                or not math.isfinite(index)
                or int(index) != index
            ):
                continue
            index = int(index)
            if not isinstance(values, list) or len(values) != 10:
                continue
            clean_values: list[int] = []
            for v in values:
                if (
                    isinstance(v, bool)
                    or not isinstance(v, (int, float))
                    or not math.isfinite(v)
                ):
                    clean_values = []
                    break
                clean_values.append(max(-10, min(10, int(v))))
            if 1 <= index <= self.MAX and len(clean_values) == 10:
                clean.append({"index": index, "name": f"Create{index}", "values": clean_values})
        return sorted(clean, key=lambda p: p["index"])

    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = None
        devices: dict[str, list[dict]] = {}
        if isinstance(data, dict):
            raw_devices = data.get("devices")
            if isinstance(raw_devices, dict):
                for raw_key, raw_presets in raw_devices.items():
                    if not isinstance(raw_key, str):
                        continue
                    cleaned = self._clean_presets(raw_presets)
                    if cleaned:
                        devices[self._key(raw_key)] = cleaned
            else:
                legacy = self._clean_presets(data.get("presets"))
                if legacy:
                    devices[""] = legacy
        self.devices = devices

    def _save(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        payload = {
            "version": self.VERSION,
            "devices": {
                key: [dict(p, values=list(p["values"])) for p in presets]
                for key, presets in self.devices.items()
                if presets
            },
        }
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, self.path)

    def list(self, device: str | None = None) -> list[dict]:
        key = self._key(device)
        with self.lock:
            return [dict(p, values=list(p["values"])) for p in self.devices.get(key, [])]

    def add(self, values: list[int], device: str | None = None) -> dict:
        key = self._key(device)
        with self.lock:
            presets = self.devices.get(key, [])
            used = {p["index"] for p in presets}
            free = next((i for i in range(1, self.MAX + 1) if i not in used), None)
            if free is None:
                raise DeviceError("all five custom equalizer slots are in use")
            item = {"index": free, "name": f"Create{free}", "values": list(values)}
            old = self.devices.get(key)
            self.devices[key] = sorted([*presets, item], key=lambda p: p["index"])
            try:
                self._save()
            except Exception:
                if old is None:
                    self.devices.pop(key, None)
                else:
                    self.devices[key] = old
                raise
            return dict(item, values=list(item["values"]))

    def remove(self, index: int, device: str | None = None) -> None:
        key = self._key(device)
        with self.lock:
            presets = self.devices.get(key, [])
            old = list(presets)
            remaining = [p for p in presets if p["index"] != index]
            if len(remaining) == len(presets):
                raise DeviceError(f"custom equalizer {index} does not exist")
            self.devices[key] = remaining
            try:
                self._save()
            except Exception:
                self.devices[key] = old
                raise


class VariantStore:
    """Persists the selected color variant index per BT MAC / device_type."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self.items: dict[str, int] = {}
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                items: dict[str, int] = {}
                for k, v in data.items():
                    if isinstance(v, bool):
                        continue
                    try:
                        items[str(k)] = int(v)
                    except (TypeError, ValueError, OverflowError):
                        continue
                self.items = items
        except (OSError, ValueError, TypeError):
            self.items = {}

    def get(self, key: str, default: int = 0) -> int:
        with self._lock:
            return self.items.get(key, default)

    def _save(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = os.fspath(self.path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.items, fh, indent=2)
        os.replace(tmp, self.path)

    def set(self, key: str, idx: int) -> None:
        with self._lock:
            had_key = key in self.items
            old = self.items.get(key)
            self.items[key] = int(idx)
            try:
                self._save()
            except Exception:
                if had_key:
                    self.items[key] = old
                else:
                    self.items.pop(key, None)
                raise


class Controller:
    """Serialises access to JieLi RCSP or Bluetrum AB Mate audio devices."""

    def __init__(self, port: str | None = None, device_type: int | None = None):
        self.port = port
        self.selected_device_type = device_type
        self.buds: SpaceBuds | bluetrum_abmate.BluetrumDevice | None = None
        self.lock = threading.RLock()
        self.last_error: str | None = None
        self.connected = False
        self.custom = CustomEqStore(CUSTOM_EQ_PATH)
        self.variants = VariantStore(VARIANT_PATH)
        self.themes = studio.ThemeStore()
        self.settings = studio.SettingsStore()
        self.profiles = studio.ProfileStore()
        self.hooks = studio.HookEngine()
        self.battery_tracker = studio.BatteryTracker()
        self._hook_local = threading.local()
        self.ota = ota.OtaJobManager()
        self.ota_paused = False
        self._info: dict | None = None
        self._last_state: dict | None = None
        self._fw_check_cache: dict[str, tuple[float, dict]] = {}
        self._retry_at = 0.0
        self._connect_error: str | None = None
        self.suspended = False

    @property
    def _in_hook(self) -> bool:
        return bool(getattr(self._hook_local, "active", False))

    @_in_hook.setter
    def _in_hook(self, value: bool) -> None:
        self._hook_local.active = bool(value)

    def _resolve_port_meta(self, port_str: str | None) -> dict | None:
        try:
            ports = transport.list_serial_ports()
        except Exception:
            return None
        for p in ports:
            if port_str and p.get("target") == port_str:
                return p
        return ports[0] if not port_str and ports else None

    def _current_product(self) -> dict:
        meta = self._resolve_port_meta(self.port)
        mac = meta.get("mac", "") if meta else ""
        beacon = transport.lookup_cached_beacon(mac) if mac else None
        pid = None
        dt = self.selected_device_type
        name = ""
        if dt is None:
            if beacon and beacon.get("product_id"):
                pid = beacon["product_id"]
            elif meta and meta.get("product_id"):
                pid = meta["product_id"]
            elif self._info and self._info.get("name"):
                name = self._info["name"]
            elif meta and meta.get("model_name"):
                name = meta["model_name"]
        return catalog.resolve_device(
            product_id=pid,
            device_type=dt,
            name=name,
            default_device_type=3231,
        )

    def _color_key(self, product: dict) -> str:
        mac = self._mac()
        if mac:
            return f"{mac}_{product['device_type']}"
        return f"dt_{product['device_type']}"

    def _custom_eq_key(self) -> str:
        """Stable per-device namespace for saved custom EQ presets."""
        return self._color_key(self._current_product())

    def _color_index(self, product: dict) -> int:
        variants = product.get("variants") or []
        if not variants:
            return 0
        key = self._color_key(product)
        stored = self.variants.get(key, -1)
        if 0 <= stored < len(variants):
            return stored
        meta = self._resolve_port_meta(self.port)
        mac = meta.get("mac", "") if meta else self._mac()
        beacon = transport.lookup_cached_beacon(mac) if mac else None
        idx = int(beacon.get("color_index", 0)) if beacon else 0
        return idx if 0 <= idx < len(variants) else 0

    def _live(self) -> bool:
        if not (self.buds and self.connected):
            return False
        return bool(getattr(self.buds, "is_open", None) and self.buds.is_open)

    def _ota_blocked(self) -> bool:
        """True whenever an OTA preflight/job owns the device link."""
        if getattr(self, "ota_paused", False):
            return True
        mgr = getattr(self, "ota", None)
        return bool(mgr.busy()) if mgr is not None else False

    def _connect(self):
        self._drop()
        product = self._current_product()
        chip = product.get("chip", "JL")
        if chip == "BT":
            dev = bluetrum_abmate.BluetrumDevice(self.port, device_type=product["device_type"])
            dev.open()
            self.port = dev.port
            try:
                ident = dev.identify()
                self._info = {
                    "firmware": ident.get("version") or None,
                    "name": ident.get("bt_name") or product["name"],
                    "bt_mac": self._mac_from_port(),
                    "uboot": None,
                }
                if self.selected_device_type is None and ident.get("bt_name"):
                    matched = catalog.by_name(ident["bt_name"])
                    if matched:
                        dev.device_type = matched["device_type"]
            except Exception:
                pass
            self.buds = dev
        else:
            buds = SpaceBuds(self.port)
            self.port = buds.port
            buds.open()
            buds.auth()
            self.buds = buds
        self.connected = True
        self.last_error = None
        self._connect_error = None
        self._retry_at = 0.0
        return self.buds

    def _drop(self) -> None:
        self.connected = False
        if self.buds:
            self.buds.close()
            self.buds = None

    def _run(self, action):
        """Run `action(dev)` once, reconnecting only when the cooldown allows."""
        with self.lock:
            if self.suspended:
                raise DeviceError("device unbound")
            if self._ota_blocked():
                raise DeviceError("OTA firmware update in progress")
            if not self._live():
                if time.monotonic() < self._retry_at:
                    raise DeviceError(
                        self._connect_error or self.last_error or "device unavailable"
                    )
                try:
                    self._connect()
                except Exception as exc:  # noqa: BLE001 - report the real cause
                    self._connect_error = (
                        str(exc)
                        if isinstance(exc, DeviceError)
                        else f"{type(exc).__name__}: {exc}"
                    )
                    self.last_error = self._connect_error
                    self._retry_at = time.monotonic() + CONNECT_COOLDOWN
                    raise DeviceError(self._connect_error) from exc
            try:
                return action(self.buds)
            except DeviceError as exc:
                self.last_error = str(exc)
                self._drop()
                self._retry_at = time.monotonic() + CONNECT_COOLDOWN
                raise
            except Exception as exc:  # noqa: BLE001 - surface anything to the UI
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._drop()
                self._retry_at = time.monotonic() + CONNECT_COOLDOWN
                raise DeviceError(self.last_error) from exc

    # -- helpers ---------------------------------------------------------

    def _mac_from_port(self) -> str:
        meta = self._resolve_port_meta(getattr(self, "port", None))
        if meta and meta.get("mac"):
            return meta["mac"]
        return ":".join(DEVICE_MAC[i : i + 2] for i in range(0, len(DEVICE_MAC), 2))

    def _mac(self) -> str:
        info = getattr(self, "_info", None)
        if info and info.get("bt_mac"):
            return info["bt_mac"]
        return self._mac_from_port()

    @staticmethod
    def _is_bt(dev) -> bool:
        return isinstance(dev, bluetrum_abmate.BluetrumDevice)

    def _read_unified_state(self, dev) -> dict:
        if self._is_bt(dev):
            raw = dev.read_state()
            anc = raw["anc"]
            eq = raw["eq"]
            product = self._current_product()
            mode_names = {p["id"]: p["name"] for p in product["presets"]}
            mode_names[6] = "Custom"
            mode_names[7] = "Tuned by Tahsan"
            if raw.get("version"):
                self._info = {**(self._info or {}), "firmware": raw["version"]}
            cur_eq_mode = 6 if eq["mode"] >= 32 else eq["mode"]
            return {
                "battery": raw["battery"],
                "charging": raw["charging"],
                "anc": anc,
                "anc_label": ANC_LABEL.get(anc, str(anc)),
                "game": raw["game_mode"],
                "space": raw["space_audio"],
                "dual_device": raw["dual_device"],
                "eq": {
                    "mode": cur_eq_mode,
                    "values": eq["values"],
                    "label": mode_names.get(cur_eq_mode, f"Mode {cur_eq_mode}"),
                },
            }
        return dev.read_state()

    # -- state -----------------------------------------------------------

    def _blocked_state_snapshot(self) -> dict | None:
        """Return the last state while OTA owns the link, without device I/O."""
        with self.lock:
            if not self._ota_blocked() or not self._last_state:
                return None
            cached = dict(self._last_state)
            cached["ota"] = self.ota.status()
            return cached

    def state(self) -> dict:
        product = self._current_product()
        color_idx = self._color_index(product)
        blocked = self._blocked_state_snapshot()
        if blocked is not None:
            return blocked
        try:
            data = self._run(self._read_unified_state)
            if self._info is None and not self._is_bt(self.buds):
                try:
                    self._info = self._run(lambda d: d.read_target_info())
                except Exception:
                    pass
            fw = self._info.get("firmware") if self._info else None
            fw_cache = self._fw_check_cache.get(product["ota_tn"])
            fw_update = self._has_cached_update(fw, fw_cache[1] if fw_cache else None)
            payload = {
                "connected": True,
                "port": self.port or (self.buds.port if self.buds else None),
                "bt_mac": self._mac(),
                "firmware": fw,
                "chip": product["chip"],
                "device_type": product["device_type"],
                "product_id": product["product_id"],
                "color_index": color_idx,
                "product": product,
                "firmware_update": fw_update,
                "ota": self.ota.status(),
                **data,
            }
            self._last_state = payload
            if payload.get("battery"):
                self.battery_tracker.record(payload["battery"])
            if not self._in_hook and not self.ota_paused:
                self._evaluate_hooks(payload)
            return payload
        except DeviceError as exc:
            blocked = self._blocked_state_snapshot()
            if blocked is not None:
                return blocked
            err_payload = {
                "connected": False,
                "error": str(exc),
                "port": self.port,
                "bt_mac": self._mac(),
                "chip": product["chip"],
                "device_type": product["device_type"],
                "product_id": product["product_id"],
                "color_index": color_idx,
                "product": product,
                "ota": self.ota.status(),
            }
            if not self._in_hook and not self.ota_paused:
                self._evaluate_hooks(err_payload)
            return err_payload

    def _run_hook_action(self, action: str, value) -> str:
        if action == "set_anc":
            mode = int(value)
            self.set_anc(mode)
            return f"ANC set to {ANC_LABEL.get(mode, mode)}"
        if action == "set_eq":
            mode = int(value)
            self.set_eq(mode, None)
            return f"EQ set to mode {mode}"
        if action == "set_game":
            on = str(value).lower() in ("1", "true", "on", "yes")
            self.set_game(on)
            return f"Game Mode {'ON' if on else 'OFF'}"
        if action == "set_space":
            on = str(value).lower() in ("1", "true", "on", "yes")
            self.set_space(on)
            return f"Sound360 {'ON' if on else 'OFF'}"
        if action == "apply_profile":
            res = self.apply_profile(str(value))
            return f"Applied profile '{res.get('profile', {}).get('name', value)}'"
        if not self.settings.get().get("notifications", True):
            return "Notifications disabled in Settings"
        return f"Notification logged: {value or 'Hook triggered'} (native OS toast not yet supported)"

    def run_hook(self, hook: dict, reason: str = "manual") -> dict:
        previous = self._in_hook
        self._in_hook = True
        try:
            return self.hooks.execute_hook(hook, self._last_state or {}, self._run_hook_action, reason=reason)
        finally:
            self._in_hook = previous

    def _evaluate_hooks(self, st: dict) -> None:
        if not self.settings.get().get("hooks_enabled", True):
            return
        previous = self._in_hook
        self._in_hook = True
        try:
            self.hooks.observe_state(st, True, self._run_hook_action)
        except Exception as exc:  # noqa: BLE001 - hooks must never break device polling
            sys.stderr.write(f"  hook evaluation error: {type(exc).__name__}: {exc}\n")
        finally:
            self._in_hook = previous

    def apply_profile(self, profile_id: str) -> dict:
        prof = self.profiles.get(profile_id)
        if not prof:
            raise DeviceError(f"Profile '{profile_id}' not found")
        applied: list[str] = []
        if prof.get("anc") in (0, 1, 2):
            self.set_anc(int(prof["anc"]))
            applied.append(f"ANC={ANC_LABEL.get(int(prof['anc']))}")
        if isinstance(prof.get("eq_mode"), int):
            self.set_eq(int(prof["eq_mode"]), prof.get("eq_values"))
            applied.append(f"EQ={prof['eq_mode']}")
        if isinstance(prof.get("game"), bool):
            self.set_game(prof["game"])
            applied.append(f"Game={'ON' if prof['game'] else 'OFF'}")
        if isinstance(prof.get("space"), bool):
            self.set_space(prof["space"])
            applied.append(f"Sound360={'ON' if prof['space'] else 'OFF'}")
        return {"ok": True, "profile": prof, "applied": applied, "state": self.state()}

    def dev_send_command(self, opcode: int, hex_payload: str = "") -> dict:
        if isinstance(opcode, bool) or not isinstance(opcode, int) or not 0 <= opcode <= 255:
            return {"ok": False, "error": "opcode must be an integer between 0x00 and 0xFF"}
        if not isinstance(hex_payload, str):
            return {"ok": False, "error": "Invalid hex payload: must be a string"}
        raw = hex_payload.strip()
        tokens = raw.split()
        if len(tokens) > 1 and all(t.lower().startswith("0x") for t in tokens):
            raw = "".join(t[2:] for t in tokens)
        elif raw.lower().startswith("0x"):
            raw = raw[2:]
        cleaned = "".join(raw.split())
        if len(cleaned) % 2:
            return {"ok": False, "error": "Invalid hex payload: odd number of hex digits"}
        try:
            param = bytes.fromhex(cleaned) if cleaned else b""
        except ValueError as exc:
            return {"ok": False, "error": f"Invalid hex payload: {exc}"}
        if len(param) > 256:
            return {"ok": False, "error": "Invalid hex payload: maximum 256 bytes"}

        # Safety guard: block raw OTA opcodes in the manual console!
        if opcode in (
            0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8,
            0xA0, 0xA1, 0xA2, 0xA3, 0xA4,
        ):
            return {
                "ok": False,
                "error": f"Opcode 0x{opcode:02X} is an OTA flashing command and is blocked in the manual console for safety.",
            }

        def action(dev):
            if self._is_bt(dev):
                resp = dev._send(opcode, param, timeout=2.0)
                return {
                    "ok": resp is not None,
                    "chip": "BT",
                    "opcode": f"0x{opcode:02X}",
                    "frames": [{"hex": resp.hex(" ").upper()}] if resp is not None else [],
                }
            frames = dev.transact(opcode, param, timeout=2.0)
            return {
                "ok": True,
                "chip": "JL",
                "opcode": f"0x{opcode:02X}",
                "frames": [
                    {
                        "opcode": f"0x{f.opcode:02X}",
                        "flags": f"0x{f.flags:02X}",
                        "notify": f.is_notification,
                        "hex": f.data.hex(" ").upper(),
                    }
                    for f in frames
                ],
            }

        return self._run(action)

    def dev_diagnostics(self) -> dict:
        product = self._current_product()
        caps = {}
        if str(product.get("chip", "JL") or "").strip().upper() == "JL":
            caps = SpaceBuds.get_ota_capabilities(self._info, device_type=product.get("device_type"))
        return {
            "ok": True,
            "connected": self._live(),
            "port": self.port,
            "chip": product.get("chip"),
            "device_type": product.get("device_type"),
            "product_id": product.get("product_id"),
            "ota_tn": product.get("ota_tn"),
            "last_error": self.last_error,
            "suspended": self.suspended,
            "ota_paused": self.ota_paused,
            "target_info": self._info,
            "ota_capabilities": caps,
            "battery_intelligence": self.battery_tracker.summary(),
            "settings": self.settings.get(),
            "packet_count": len(studio.PACKET_LOG.list(limit=300)),
            "hook_count": len(self.hooks.list()),
            "profile_count": len(self.profiles.list()),
            "theme_count": len(self.themes.list()),
        }

    def set_anc(self, mode: int) -> dict:
        if isinstance(mode, bool) or not isinstance(mode, int) or mode not in (0, 1, 2):
            raise ValueError("ANC mode must be 0, 1 or 2")
        def action(dev):
            dev.set_anc(mode)
            time.sleep(0.35)
            return self._read_unified_state(dev)

        data = self._run(action)
        return {"connected": True, **data}

    def set_game(self, on: bool) -> dict:
        def action(dev):
            if self._is_bt(dev):
                dev.set_game_mode(on)
            else:
                dev.set_game(on)
            time.sleep(0.35)
            return self._read_unified_state(dev)

        data = self._run(action)
        return {"connected": True, **data}

    def set_space(self, on: bool) -> dict:
        def action(dev):
            if self._is_bt(dev):
                dev.set_space_audio(1 if on else 0)
            else:
                dev.set_space_audio(on)
            return self._read_unified_state(dev)

        data = self._run(action)
        return {"connected": True, **data}

    # -- equalizer -------------------------------------------------------

    @staticmethod
    def _eq_premium_allowed(product: dict) -> bool:
        return bool(product["features"].get("hidden_eq") or product["device_type"] == 3231)

    @staticmethod
    def _eq_exclusive(product: dict) -> dict:
        """SpaceBox preset section, advertised on every device.

        `available` is true on speaker models, where the six presets are native
        firmware modes. On other devices they are still shown, and clients apply
        them as a custom curve (mode 6).
        """
        return {
            "section": "Exclusive",
            "device": EQ_EXCLUSIVE_DEVICE,
            "tag": f"Exclusive to {EQ_EXCLUSIVE_DEVICE}",
            "subtitle": f"Only available on {EQ_EXCLUSIVE_DEVICE}",
            "available": product.get("eq_style") == "speaker",
            "presets": [
                {
                    "mode": p["id"],
                    "name": p["name"],
                    "key": p["key"],
                    "values": list(p["values"]),
                }
                for p in EQ_EXCLUSIVE_PRESETS
            ],
        }

    def _eq_snapshot(self, dev) -> dict:
        product = self._current_product()
        presets = [
            {"mode": p["id"], "name": p["name"], "values": p["values"]}
            for p in product["presets"]
        ]
        mode_names = {p["id"]: p["name"] for p in product["presets"]}
        mode_names[6] = "Custom"
        mode_names[7] = "Tuned by Tahsan"
        if self._is_bt(dev):
            raw = dev.read_state()["eq"]
            cur_mode = 6 if raw["mode"] >= 32 else raw["mode"]
            eq_obj = {
                "mode": cur_mode,
                "values": raw["values"],
                "label": mode_names.get(cur_mode, "Custom"),
            }
        else:
            eq_obj = dev.read_eq()
        hidden = product.get("hidden_preset")
        return {
            "eq": eq_obj,
            "presets": presets,
            "premium": {
                "mode": EQ_PREMIUM_MODE,
                "name": hidden["name"] if hidden else "Tuned by Tahsan",
                "hint": hidden["subtitle"] if hidden else "Tuned by Tahsan",
                "section": hidden["section"] if hidden else "Hidden",
                "values": hidden["values"] if hidden else EQ_PREMIUM_CURVE,
            } if self._eq_premium_allowed(product) else None,
            "exclusive": self._eq_exclusive(product),
            "mode_names": mode_names,
            "product": product,
        }

    def eq(self) -> dict:
        key = self._custom_eq_key()
        data = self._run(self._eq_snapshot)
        return {"connected": True, "custom": self.custom.list(key), **data}

    def set_eq(
        self,
        mode: int,
        values: list[int] | None,
        *,
        _custom_key: str | None = None,
    ) -> dict:
        product = self._current_product()
        key = _custom_key if _custom_key is not None else self._custom_eq_key()
        if mode == EQ_PREMIUM_MODE:
            if not self._eq_premium_allowed(product):
                raise ValueError(f"EQ preset {mode} is not available for this device")
            curve = list(EQ_PREMIUM_CURVE)
        elif mode == 6:
            if (
                not isinstance(values, list)
                or len(values) != 10
                or any(
                    isinstance(v, bool)
                    or not isinstance(v, (int, float))
                    or not math.isfinite(v)
                    for v in values
                )
            ):
                raise ValueError("custom EQ preset requires 10 numeric values")
            curve = [max(-10, min(10, int(v))) for v in values]
        else:
            matched = next((p["values"] for p in product["presets"] if p["id"] == mode), None)
            if matched is None:
                raise ValueError(f"EQ preset {mode} is not available for this device")
            curve = list(matched)

        def action(dev):
            if self._is_bt(dev):
                if mode == 6:
                    dev.set_eq_custom(curve or [0] * 10, 0)
                else:
                    dev.set_eq_preset(mode, curve or [0] * 10)
            else:
                dev.set_eq(mode, curve or [0] * 10)
            time.sleep(0.2)
            return self._eq_snapshot(dev)

        data = self._run(action)
        return {"connected": True, "custom": self.custom.list(key), **data}

    def create_custom(self, values: list[int]) -> dict:
        key = self._custom_eq_key()
        item = self.custom.add(values, key)
        try:
            payload = self.set_eq(6, item["values"], _custom_key=key)
            eq = payload.get("eq") or {}
            if eq.get("mode") != 6 or list(eq.get("values") or []) != item["values"]:
                raise DeviceError("the device did not store the custom curve")
        except DeviceError:
            self.custom.remove(item["index"], key)
            raise
        return payload

    def delete_custom(self, index: int) -> dict:
        key = self._custom_eq_key()
        self.custom.remove(index, key)
        return {"connected": True, "custom": self.custom.list(key)}

    # -- key settings ----------------------------------------------------

    def _bt_keys_list(self, dev) -> list[dict]:
        raw = dev.read_state()["keys"]
        entries: list[dict] = []
        # Match UI GESTURE_TITLES order: 1=Single, 2=Double, 3=Triple, 4=Long.
        gesture_map = (("1x", 1), ("2x", 2), ("3x", 3), ("long", 4))
        for ear_idx, side in ((1, "L"), (2, "R")):
            side_map = raw.get(side, {}) if isinstance(raw, dict) else {}
            for gname, gcode in gesture_map:
                action_code = side_map.get(gname, 0)
                entries.append({
                    "ear": ear_idx,
                    "gesture": gcode,
                    "gesture_name": KEY_GESTURE_NAMES.get(gcode, f"Gesture {gcode}"),
                    "action": action_code,
                    "action_name": KEY_ACTION_NAMES.get(action_code, "None"),
                })
        return entries

    def keys(self) -> dict:
        def action(dev):
            keys = self._bt_keys_list(dev) if self._is_bt(dev) else dev.read_keys()
            return {
                "keys": keys,
                "actions": KEY_ACTION_NAMES,
                "modes": [{"id": i, "name": name} for i, name in KEY_CONTROL_MODES.items()],
                "ear_modes": {str(ear): key_mode_of(keys, ear) for ear in (1, 2)},
            }

        return {"connected": True, **self._run(action)}

    def set_key(self, ear: int, gesture: int, action_code: int) -> dict:
        def action(dev):
            if self._is_bt(dev):
                side = "L" if ear == 1 else "R"
                tap = {1: "1x", 2: "2x", 3: "3x", 4: "long"}.get(gesture, "1x")
                dev.set_key(side, tap, action_code)
                return {"keys": self._bt_keys_list(dev), "actions": KEY_ACTION_NAMES}
            return {"keys": dev.set_key(ear, gesture, action_code), "actions": KEY_ACTION_NAMES}

        return {"connected": True, **self._run(action)}

    def set_key_mode(self, ear: int, mode: int) -> dict:
        def action(dev):
            if self._is_bt(dev):
                side = "L" if ear == 1 else "R"
                single, double, long_fn = key_mode_functions(ear, mode)
                dev.set_key(side, "1x", single)
                dev.set_key(side, "2x", double)
                dev.set_key(side, "long", long_fn)
                keys = self._bt_keys_list(dev)
            else:
                keys = dev.set_key_mode(ear, mode)
            return {
                "keys": keys,
                "actions": KEY_ACTION_NAMES,
                "modes": [{"id": i, "name": name} for i, name in KEY_CONTROL_MODES.items()],
                "ear_modes": {str(e): key_mode_of(keys, e) for e in (1, 2)},
            }

        return {"connected": True, **self._run(action)}

    # -- device info & extra controls ------------------------------------

    def device(self) -> dict:
        product = self._current_product()

        def action(dev):
            if self._is_bt(dev):
                st = dev.read_state()
                if self._info is None:
                    self._info = {
                        "firmware": st.get("version"),
                        "name": st.get("bt_name") or product["name"],
                        "bt_mac": self._mac(),
                        "uboot": None,
                    }
                elif st.get("version"):
                    self._info["firmware"] = st["version"]
                info = dict(self._info)
                battery = dict(st["battery"])
                key_len = len(self._bt_keys_list(dev))
            else:
                if self._info is None:
                    self._info = dev.read_target_info()
                info = dict(self._info)
                keys = dev.read_keys()  # also refreshes the cached battery
                battery = dict(dev.battery)
                key_len = len(keys)
            return {
                "model": product["name"],
                "info": info,
                "battery": battery,
                "serial_port": dev.port,
                "firmware": info.get("firmware"),
                "uboot": info.get("uboot"),
                "chip": product["chip"],
                "device_type": product["device_type"],
                "product_id": product["product_id"],
                "color_index": self._color_index(product),
                "product": product,
                "capabilities": {
                    "anc_modes": [0, 1, 2] if product["features"].get("anc") else [],
                    "eq_presets": len(product["presets"]),
                    "eq_custom_slots": CustomEqStore.MAX,
                    "eq_premium": bool(product["features"].get("hidden_eq")),
                    "game_mode": bool(product["features"].get("game_mode")),
                    "space_audio": bool(product["features"].get("space_audio")),
                    "dual_device": bool(product["features"].get("dual_device")),
                    "find_ear": bool(product["features"].get("find_ear")),
                    "edit_name": bool(product["features"].get("edit_name")),
                    "key_remap": key_len,
                },
            }

        return {
            "connected": True,
            "port": self.port or (self.buds.port if self.buds else None),
            **self._run(action),
        }

    def set_variant(self, color_index: int) -> dict:
        product = self._current_product()
        variants = product.get("variants") or []
        idx = max(0, min(int(color_index), max(0, len(variants) - 1)))
        self.variants.set(self._color_key(product), idx)
        return {"ok": True, "color_index": idx, "device_type": product["device_type"], "product": product}

    def set_model(self, device_type: int | None = None, port: str | None = None) -> dict:
        dt_val = None
        if device_type is not None:
            if isinstance(device_type, bool):
                raise ValueError("device_type must be an integer")
            dt_val = int(device_type)
            if catalog.by_device_type(dt_val) is None:
                raise ValueError(f"unknown device_type {dt_val}")
        with self.lock:
            if self._ota_blocked():
                raise DeviceError("Firmware update in progress")
            self._drop()
            self._info = None
            if dt_val is not None:
                self.selected_device_type = dt_val
            if port:
                self.port = str(port)
            self.suspended = False
            self._retry_at = 0.0
            self._connect_error = None
        return self.state()

    def firmware_check(self, force: bool = False) -> dict:
        product = self._current_product()
        tn = product["ota_tn"]
        fw = self._info.get("firmware") if self._info else None
        battery = (self._last_state or {}).get("battery")
        if self._live():
            try:
                if self._is_bt(self.buds):
                    st = self._run(lambda d: d.read_state())
                    fw = st.get("version") or fw
                    battery = st.get("battery") or battery
                else:
                    if not self._info or "ota_settings" not in self._info:
                        self._info = self._run(lambda d: d.read_target_info())
                    fw = (self._info or {}).get("firmware") or fw
                    self._run(lambda d: d.read_adv())
                    battery = dict(self.buds.battery)
            except Exception:
                pass
        cached = self._fw_check_cache.get(tn)
        if not force and cached and (time.time() - cached[0]) < 120:
            res = dict(cached[1])
            res["current_version"] = fw or ""
            res["has_update"] = self._has_cached_update(fw, res)
        else:
            res = ota.check_firmware(tn, current_version=fw or "")
            self._fw_check_cache[tn] = (time.time(), dict(res))
        safety = ota.evaluate_ota_safety(
            product,
            target_info=self._info,
            battery=battery,
        )
        res.update(safety)
        return res

    @staticmethod
    def _has_cached_update(fw: str | None, cached: object) -> bool:
        if not fw or not isinstance(cached, dict):
            return False
        return bool(
            cached.get("ok")
            and cached.get("file_link")
            and ota.compare_versions(str(fw), str(cached.get("latest_version") or ""))
        )

    def firmware_update(self, confirmed: bool = False, debug_audit: bool = False) -> dict:
        if confirmed is not True:
            return {
                "ok": False,
                "error": "Explicit user confirmation is required before flashing firmware",
            }
        # RLock serialises the whole snapshot/preflight/worker-start sequence:
        # no model switch, lifecycle drop, or device poll can interleave once
        # the OTA reservation is visible.
        with self.lock:
            if self._ota_blocked():
                return {"ok": False, "error": "Firmware update is already running"}
            product = self._current_product()
            st = self.state()
            if not st.get("connected"):
                return {"ok": False, "error": "Connect your oraimo device before updating firmware"}

            chip = str(product.get("chip", "JL") or "").strip().upper()
            target_info = self._info
            if chip == "JL" and (not target_info or "ota_settings" not in target_info):
                try:
                    target_info = self._run(lambda d: d.read_target_info())
                    self._info = target_info
                except Exception as exc:
                    return {"ok": False, "error": f"Could not verify device flash layout (TargetInfo): {exc}"}

            def _pause(p: bool) -> None:
                with self.lock:
                    self.ota_paused = bool(p)

            return self.ota.start_update(
                dev_getter=lambda: self.buds,
                pause_poll_cb=_pause,
                ota_tn=product["ota_tn"],
                current_version=st.get("firmware") or "",
                battery=st.get("battery") or {},
                form_factor=product.get("form_factor", "in_ear"),
                chip=chip,
                device_type=product.get("device_type"),
                target_info=target_info,
                confirmed=confirmed,
                debug_audit=bool(debug_audit),
            )

    def find_device(self, on: bool) -> dict:
        self._run(lambda dev: dev.find_device(on))
        return {"ok": True, "finding": bool(on)}

    def set_dual_device(self, on: bool) -> dict:
        def action(dev):
            dev.set_dual_device(on)
            time.sleep(0.25)
            return self._read_unified_state(dev)

        data = self._run(action)
        return {"ok": True, "connected": True, **data}

    def set_bt_name(self, name: str) -> dict:
        self._run(lambda dev: dev.set_bt_name(name))
        return {"ok": True, "bt_name": name.strip()}

    def reconnect(self, port: str | None = None) -> dict:
        """Drop whatever link exists and build a new session from scratch."""
        with self.lock:
            if self._ota_blocked():
                raise DeviceError("Firmware update in progress")
            if port:
                self.port = port
            self.suspended = False
            self._drop()
            self._retry_at = 0.0
            self._connect_error = None
        return self.state()

    def unbind(self) -> dict:
        """Close the link and hold it closed until Reconnect, like Unbind."""
        with self.lock:
            if self._ota_blocked():
                raise DeviceError("Firmware update in progress")
            self._drop()
            self.suspended = True
            self._info = None
            self._retry_at = 0.0
            self._connect_error = None
            self.last_error = None
        return {"connected": False, "port": self.port}


def attach_port_products(controller, ports: list[dict], beacons: list[dict] | None = None) -> list[dict]:
    """Attach the matching catalog name and real product artwork to ports/beacons.

    The live connection wins for its own port, then BLE beacon metadata, then
    catalog lookup by product_id / device_type / model name. Optional fields are
    best-effort only and never fail the /api/ports listing.
    """
    live_port = getattr(controller, "port", None)
    live_product = None
    live_color = None
    try:
        if getattr(controller, "connected", False):
            live_product = controller._current_product()
            live_color = controller._color_index(live_product)
    except Exception:  # noqa: BLE001 - port listing must stay available
        live_product = None
        live_color = None

    def _catalog_entry(info: dict) -> dict | None:
        entry = None
        pid = info.get("product_id")
        dt = info.get("device_type")
        if pid is not None:
            try:
                entry = catalog.by_product_id(int(pid))
            except (TypeError, ValueError):
                entry = None
        if entry is None and dt is not None:
            try:
                entry = catalog.by_device_type(int(dt))
            except (TypeError, ValueError):
                entry = None
        if entry is None and info.get("model_name"):
            entry = catalog.by_name(str(info.get("model_name")))
        return entry

    for item in ports:
        if not isinstance(item, dict):
            continue
        is_live = bool(live_product and live_port and item.get("device") == live_port)
        entry = live_product if is_live else _catalog_entry(item)
        if entry is None:
            continue
        variants = entry.get("variants") or []
        ci = live_color if is_live else item.get("color_index", 0)
        if isinstance(ci, bool) or not isinstance(ci, int) or ci < 0 or ci >= len(variants):
            ci = 0
        image = variants[ci].get("case_img", "") if variants else ""
        if is_live:
            item["color_index"] = ci
            item["name"] = entry.get("name", "")
        item["model_name"] = item.get("model_name") or entry.get("name", "")
        if item.get("product_id") is None:
            item["product_id"] = entry.get("product_id")
        if item.get("device_type") is None:
            item["device_type"] = entry.get("device_type")
        if not item.get("chip"):
            item["chip"] = entry.get("chip", "")
        if image:
            item["thumb"] = image

    for item in beacons or []:
        if not isinstance(item, dict):
            continue
        entry = _catalog_entry(item)
        if entry is None:
            continue
        variants = entry.get("variants") or []
        ci = item.get("color_index", 0)
        if isinstance(ci, bool) or not isinstance(ci, int) or ci < 0 or ci >= len(variants):
            ci = 0
        image = variants[ci].get("case_img", "") if variants else ""
        if image:
            item["thumb"] = image
        if not item.get("model_name"):
            item["model_name"] = entry.get("name", "")
        if not item.get("name"):
            item["name"] = entry.get("name", "")
    return ports


class Handler(SimpleHTTPRequestHandler):
    controller: Controller
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".pag": "application/octet-stream",
        ".svg": "image/svg+xml",
    }

    server_version = "oraimo-sound"
    sys_version = ""
    timeout = 30

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=UI_ROOT, **kwargs)

    def version_string(self) -> str:
        return self.server_version

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:  # keep the console readable
        try:
            message = fmt % args
        except Exception:  # noqa: BLE001 - logging must never break a request
            message = str(fmt)
        if "/api/" in message:
            try:
                sys.stderr.write(f"  {time.strftime('%H:%M:%S')} {message}\n")
            except OSError:
                pass

    # -- helpers ---------------------------------------------------------

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    MAX_BODY_BYTES = 1_048_576

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        origin = origin.strip().lower()
        port = self.server.server_address[1]
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def _json_content_type(self) -> bool:
        raw = self.headers.get("Content-Type")
        if not raw:
            return False
        return raw.split(";", 1)[0].strip().lower() == "application/json"

    def _drain_body(self, limit: int = 65536) -> None:
        """Drain a small request body before an early 4xx so clients can read it.

        Closing a socket with unread bytes sends a TCP reset on Windows, which
        makes the caller see a connection abort instead of the 403/415 JSON.
        """
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return
        remaining = min(max(length, 0), limit)
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 8192))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return {}
        if length <= 0 or length > self.MAX_BODY_BYTES:
            return {}
        try:
            raw = self.rfile.read(length)
            data = json.loads(raw or b"{}")
        except (ValueError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _curve(values) -> list[int] | None:
        if (
            not isinstance(values, list)
            or len(values) != 10
            or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                for v in values
            )
        ):
            return None
        return [max(-10, min(10, int(v))) for v in values]

    # -- routes ----------------------------------------------------------

    def do_GET(self) -> None:
        try:
            if not self._host_ok():
                self._json({"ok": False, "error": "forbidden host"}, 403)
                return
            if not self._origin_ok():
                self._json({"ok": False, "error": "forbidden origin"}, 403)
                return
            self._do_GET()
        except DeviceError as exc:
            try:
                self._json({"connected": False, "error": str(exc)}, 503)
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001 - API failures must answer with JSON
            if urllib.parse.urlsplit(self.path).path.startswith("/api/"):
                try:
                    self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, 500)
                except Exception:
                    pass
            else:
                raise

    def _do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if route == "/api/state":
                self._json(self.controller.state())
                return
            if route == "/api/eq":
                self._json(self.controller.eq())
                return
            if route == "/api/keys":
                self._json(self.controller.keys())
                return
            if route == "/api/device":
                self._json(self.controller.device())
                return
        except DeviceError as exc:
            self._json({"connected": False, "error": str(exc)}, 503)
            return
        if route == "/api/catalog":
            self._json({"ok": True, "products": catalog.list_products()})
            return
        if route == "/api/ports":
            beacons = []
            if qs.get("scan", ["0"])[0] == "1":
                beacons = transport.scan_ble_beacons(timeout=1.6)
            raw_ports = transport.list_serial_ports()
            ports = [
                {
                    **p,
                    "device": p["port"],
                    "recommended": bool(p.get("is_bt") and p.get("direction") != "incoming"),
                }
                for p in raw_ports
                if (p.get("is_bt") and p.get("direction") != "incoming") or (not p.get("is_bt") and len(raw_ports) <= 3)
            ]
            if not ports:
                ports = [
                    {**p, "device": p["port"], "recommended": False}
                    for p in raw_ports
                ]
            attach_port_products(self.controller, ports, beacons)
            self._json({"ports": ports, "beacons": beacons})
            return
        if route == "/api/pag/manifest":
            self._json({"ok": True, "manifest": ota.get_pag_manifest()})
            return
        if route.startswith("/api/pag/"):
            fname = route[len("/api/pag/") :]
            data = ota.get_pag_file(fname)
            if not data:
                self._json({"error": "PAG animation unavailable"}, 404)
                return
            self._bytes(data, "application/octet-stream")
            return
        if route == "/api/firmware/check":
            force = qs.get("refresh", ["0"])[0] == "1"
            self._json(self.controller.firmware_check(force=force))
            return
        if route == "/api/version":
            self._json({
                "ok": True,
                "version": version.__version__,
                "tag": version.release_tag(),
                "apk_compat_version": version.APK_COMPAT_VERSION,
                "channel": "beta",
            })
            return
        if route == "/api/firmware/progress":
            self._json(self.controller.ota.status())
            return
        if route == "/api/firmware/audit-logs":
            self._json({"ok": True, "logs": self.controller.ota.list_audit_logs()})
            return
        if route == "/api/firmware/audit-log":
            req_id = qs.get("id", [None])[0]
            result = self.controller.ota.get_audit_log_bytes(req_id)
            if result is None:
                self._json({"ok": False, "error": "OTA audit log not found"}, 404)
                return
            fname, data = result
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if route == "/api/settings":
            self._json({"ok": True, "settings": self.controller.settings.get()})
            return
        if route == "/api/themes":
            self._json({
                "ok": True,
                "active": self.controller.settings.get().get("theme_id", "oraimo-legacy"),
                "themes": self.controller.themes.list(),
            })
            return
        if route == "/api/profiles":
            self._json({"ok": True, "profiles": self.controller.profiles.list()})
            return
        if route == "/api/hooks":
            self._json({
                "ok": True,
                "enabled": self.controller.settings.get().get("hooks_enabled", True),
                "hooks": self.controller.hooks.list(),
                "logs": self.controller.hooks.logs(),
            })
            return
        if route == "/api/dev/packets":
            if not self.controller.settings.get().get("dev_mode", True):
                self._json({"ok": False, "error": "Developer Mode is disabled in Settings"}, 403)
                return
            raw_since = qs.get("since", ["0"])[0] or "0"
            try:
                since = int(raw_since)
            except ValueError:
                self._json({"ok": False, "error": "since must be an integer"}, 400)
                return
            if since < 0:
                self._json({"ok": False, "error": "since must be a non-negative integer"}, 400)
                return
            self._json({"ok": True, "packets": studio.PACKET_LOG.list(since_id=since)})
            return
        if route == "/api/dev/diagnostics":
            if not self.controller.settings.get().get("dev_mode", True):
                self._json({"ok": False, "error": "Developer Mode is disabled in Settings"}, 403)
                return
            self._json(self.controller.dev_diagnostics())
            return
        if route == "/api/battery/intelligence":
            self._json({"ok": True, **self.controller.battery_tracker.summary()})
            return
        super().do_GET()

    def do_POST(self) -> None:
        try:
            if not self._host_ok():
                self._drain_body()
                self._json({"ok": False, "error": "forbidden host"}, 403)
                return
            if not self._origin_ok():
                self._drain_body()
                self._json({"ok": False, "error": "forbidden origin"}, 403)
                return
            if not self._json_content_type():
                self._drain_body()
                self._json({"ok": False, "error": "Content-Type must be application/json"}, 415)
                return
            self._do_POST()
        except DeviceError as exc:
            try:
                self._json({"connected": False, "error": str(exc)}, 503)
            except Exception:
                pass
        except ValueError as exc:
            try:
                self._json({"ok": False, "error": f"Invalid request: {exc}"}, 400)
            except Exception:
                pass
        except Exception as exc:  # noqa: BLE001 - API failures must answer with JSON
            try:
                self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, 500)
            except Exception:
                pass

    def _do_POST(self) -> None:
        route = urllib.parse.urlsplit(self.path).path
        payload = self._body()
        try:
            if route == "/api/anc":
                mode = payload.get("mode")
                if isinstance(mode, bool) or not isinstance(mode, int) or mode not in (0, 1, 2):
                    self._json({"error": "mode must be 0, 1 or 2"}, 400)
                    return
                self._json(self.controller.set_anc(int(mode)))
                return
            if route == "/api/game":
                on = payload.get("on")
                if not isinstance(on, bool):
                    self._json({"error": "on must be a boolean"}, 400)
                    return
                self._json(self.controller.set_game(on))
                return
            if route == "/api/space":
                on = payload.get("on")
                if not isinstance(on, bool):
                    self._json({"error": "on must be a boolean"}, 400)
                    return
                self._json(self.controller.set_space(on))
                return
            if route == "/api/eq":
                mode = payload.get("mode")
                values = payload.get("values")
                if isinstance(mode, bool) or not isinstance(mode, int) or not 1 <= mode <= 8:
                    self._json({"error": "mode must be an integer 1-8"}, 400)
                    return
                if mode == 6:
                    curve = self._curve(values)
                    if curve is None:
                        self._json({"error": "custom EQ needs 10 numeric values"}, 400)
                        return
                else:
                    curve = None
                self._json(self.controller.set_eq(mode, curve))
                return
            if route == "/api/eq/custom":
                curve = self._curve(payload.get("values"))
                if curve is None:
                    self._json({"error": "custom EQ needs 10 numeric values"}, 400)
                    return
                self._json(self.controller.create_custom(curve))
                return
            if route == "/api/eq/custom/delete":
                index = payload.get("index")
                if isinstance(index, bool) or not isinstance(index, int):
                    self._json({"error": "index must be an integer"}, 400)
                    return
                self._json(self.controller.delete_custom(index))
                return
            if route == "/api/keys/mode":
                ear = payload.get("ear")
                mode = payload.get("mode")
                if isinstance(ear, bool) or not isinstance(ear, int) or ear not in (1, 2):
                    self._json({"error": "ear must be 1 or 2"}, 400)
                    return
                if isinstance(mode, bool) or not isinstance(mode, int) or mode not in KEY_CONTROL_MODES:
                    self._json({"error": "mode must be 0, 1 or 2"}, 400)
                    return
                self._json(self.controller.set_key_mode(ear, mode))
                return
            if route == "/api/keys":
                ear = payload.get("ear")
                gesture = payload.get("gesture")
                action = payload.get("action")
                if (
                    isinstance(ear, bool)
                    or not isinstance(ear, int)
                    or ear not in (1, 2)
                    or isinstance(gesture, bool)
                    or not isinstance(gesture, int)
                    or gesture not in (1, 2, 3, 4, 5)
                ):
                    self._json({"error": "ear must be 1 or 2 and gesture must be 1-5"}, 400)
                    return
                if isinstance(action, bool) or not isinstance(action, int) or action not in KEY_ACTION_NAMES:
                    self._json({"error": "unknown key action"}, 400)
                    return
                self._json(self.controller.set_key(ear, gesture, action))
                return
            if route == "/api/variant":
                idx = payload.get("color_index")
                if isinstance(idx, bool) or not isinstance(idx, int):
                    self._json({"error": "color_index must be an integer"}, 400)
                    return
                self._json(self.controller.set_variant(idx))
                return
            if route == "/api/model":
                dt = payload.get("device_type")
                port = payload.get("port")
                dt_val = None
                if dt is not None:
                    try:
                        if isinstance(dt, bool):
                            raise ValueError
                        if isinstance(dt, float) and not dt.is_integer():
                            raise ValueError
                        dt_val = int(dt)
                    except (TypeError, ValueError, OverflowError):
                        self._json({"ok": False, "error": "device_type must be an integer"}, 400)
                        return
                if port is not None and not isinstance(port, str):
                    self._json({"ok": False, "error": "port must be a string"}, 400)
                    return
                if dt_val is not None and catalog.by_device_type(dt_val) is None:
                    self._json({"ok": False, "error": f"unknown device_type {dt_val}"}, 400)
                    return
                self._json(self.controller.set_model(dt_val, port.strip() if port and port.strip() else None))
                return
            if route == "/api/firmware/update":
                res = self.controller.firmware_update(
                    confirmed=payload.get("confirmed") is True,
                    debug_audit=payload.get("debug_audit") is True,
                )
                self._json(res, 200 if res.get("ok") else 400)
                return
            if route == "/api/firmware/cancel":
                res = self.controller.ota.cancel()
                self._json(res, 200 if res.get("ok") else 400)
                return
            if route == "/api/find":
                on = payload.get("on")
                if not isinstance(on, bool):
                    self._json({"error": "on must be a boolean"}, 400)
                    return
                self._json(self.controller.find_device(on))
                return
            if route == "/api/dual":
                on = payload.get("on")
                if not isinstance(on, bool):
                    self._json({"error": "on must be a boolean"}, 400)
                    return
                self._json(self.controller.set_dual_device(on))
                return
            if route == "/api/name":
                raw_name = payload.get("name")
                if not isinstance(raw_name, str):
                    self._json({"error": "name must be a string"}, 400)
                    return
                name = raw_name.strip()
                if not name:
                    self._json({"error": "name cannot be empty"}, 400)
                    return
                if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name):
                    self._json({"error": "name cannot contain control characters"}, 400)
                    return
                try:
                    encoded_name = name.encode("utf-8")
                except UnicodeEncodeError:
                    self._json({"error": "name contains invalid characters"}, 400)
                    return
                if len(encoded_name) > 32:
                    self._json({"error": "name must be at most 32 bytes (UTF-8)"}, 400)
                    return
                self._json(self.controller.set_bt_name(name))
                return
            if route == "/api/reconnect":
                port = payload.get("port")
                if port is not None and not isinstance(port, str):
                    self._json({"error": "port must be a string"}, 400)
                    return
                self._json(self.controller.reconnect(port.strip() if port and port.strip() else None))
                return
            if route == "/api/unbind":
                self._json(self.controller.unbind())
                return
            if route == "/api/settings":
                if "theme_id" in payload:
                    tid = payload.get("theme_id")
                    if not isinstance(tid, str) or not self.controller.themes.get(tid):
                        self._json({"ok": False, "error": "Theme not found"}, 400)
                        return
                self._json({"ok": True, "settings": self.controller.settings.update(payload)})
                return
            if route == "/api/themes":
                if "theme_id" in payload and "vars" not in payload:
                    tid = str(payload["theme_id"])
                    if not self.controller.themes.get(tid):
                        self._json({"ok": False, "error": "Theme not found"}, 404)
                        return
                    self.controller.settings.update({"theme_id": tid})
                    self._json({"ok": True, "active": tid, "themes": self.controller.themes.list()})
                    return
                saved = self.controller.themes.save_custom(payload)
                self._json({"ok": True, "theme": saved, "themes": self.controller.themes.list()})
                return
            if route == "/api/themes/import":
                try:
                    imported = self.controller.themes.import_payload(str(payload.get("code") or payload.get("json") or ""))
                    self.controller.settings.update({"theme_id": imported["id"]})
                    self._json({"ok": True, "theme": imported, "active": imported["id"], "themes": self.controller.themes.list()})
                except Exception as exc:
                    self._json({"ok": False, "error": f"Invalid theme: {exc}"}, 400)
                return
            if route == "/api/themes/export":
                tid = str(payload.get("id") or self.controller.settings.get().get("theme_id", "oraimo-legacy"))
                t = self.controller.themes.get(tid)
                if not t:
                    self._json({"ok": False, "error": "Theme not found"}, 404)
                    return
                self._json({
                    "ok": True,
                    "theme": t,
                    "code": studio.encode_theme_share_code(t),
                    "json": json.dumps(t, indent=2),
                })
                return
            if route == "/api/themes/delete":
                tid = str(payload.get("id") or "")
                ok = self.controller.themes.delete(tid)
                if ok and self.controller.settings.get().get("theme_id") == tid:
                    self.controller.settings.update({"theme_id": "oraimo-legacy"})
                self._json({"ok": ok, "active": self.controller.settings.get().get("theme_id"), "themes": self.controller.themes.list()})
                return
            if route == "/api/profiles":
                saved = self.controller.profiles.save(payload)
                self._json({"ok": True, "profile": saved, "profiles": self.controller.profiles.list()})
                return
            if route == "/api/profiles/apply":
                try:
                    self._json(self.controller.apply_profile(str(payload.get("id") or "")))
                except DeviceError as exc:
                    if "not found" in str(exc).lower():
                        self._json({"ok": False, "error": str(exc)}, 404)
                    else:
                        raise
                return
            if route == "/api/profiles/delete":
                ok = self.controller.profiles.delete(str(payload.get("id") or ""))
                self._json({"ok": ok, "profiles": self.controller.profiles.list()})
                return
            if route == "/api/hooks":
                saved = self.controller.hooks.save(payload)
                self._json({"ok": True, "hook": saved, "hooks": self.controller.hooks.list()})
                return
            if route == "/api/hooks/run":
                hid = str(payload.get("id") or "")
                hook = next((h for h in self.controller.hooks.list() if h.get("id") == hid), None)
                if not hook:
                    self._json({"ok": False, "error": "Hook not found"}, 404)
                    return
                res = self.controller.run_hook(hook, reason="manual")
                self._json({**res, "hooks": self.controller.hooks.list(), "logs": self.controller.hooks.logs()})
                return
            if route == "/api/hooks/delete":
                ok = self.controller.hooks.delete(str(payload.get("id") or ""))
                self._json({"ok": ok, "hooks": self.controller.hooks.list()})
                return
            if route == "/api/hooks/logs/clear":
                self.controller.hooks.clear_logs()
                self._json({"ok": True, "logs": []})
                return
            if route == "/api/dev/packets/clear":
                if not self.controller.settings.get().get("dev_mode", True):
                    self._json({"ok": False, "error": "Developer Mode is disabled in Settings"}, 403)
                    return
                studio.PACKET_LOG.clear()
                self._json({"ok": True, "packets": []})
                return
            if route == "/api/dev/command":
                if not self.controller.settings.get().get("dev_mode", True):
                    self._json({"ok": False, "error": "Developer Mode is disabled in Settings"}, 403)
                    return
                raw_op = payload.get("opcode")
                try:
                    if isinstance(raw_op, bool):
                        raise ValueError
                    op = int(str(raw_op), 0)
                except (TypeError, ValueError):
                    self._json({"ok": False, "error": "opcode must be hex (e.g. 0x03) or int"}, 400)
                    return
                if not 0 <= op <= 255:
                    self._json({"ok": False, "error": "opcode must be between 0x00 and 0xFF"}, 400)
                    return
                raw_hex = payload.get("payload", "")
                if not isinstance(raw_hex, str):
                    self._json({"ok": False, "error": "payload must be a hex string"}, 400)
                    return
                res = self.controller.dev_send_command(op, raw_hex)
                self._json(res, 200 if res.get("ok") else 400)
                return
        except DeviceError as exc:
            self._json({"connected": False, "error": str(exc)}, 503)
            return
        self._json({"error": "not found"}, 404)


def open_window(url: str) -> None:
    if sys.platform.startswith("win"):
        for exe in EDGE_PATHS:
            if os.path.exists(exe):
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=430,820", "--window-position=120,40"],
                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                )
                return
    elif sys.platform == "darwin":
        try:
            subprocess.Popen(["open", url])
            return
        except Exception:
            pass
    else:
        for cmd in ("google-chrome", "chromium", "chromium-browser"):
            exe = shutil.which(cmd)
            if exe:
                subprocess.Popen([exe, f"--app={url}", "--window-size=430,820"])
                return
    webbrowser.open(url)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oraimo-sound",
        description="Local control panel and API server for oraimo audio devices.",
    )
    parser.add_argument(
        "port",
        nargs="?",
        help="serial port such as COM4 (default: auto-detect)",
    )
    parser.add_argument(
        "--web-port",
        type=int,
        default=None,
        help="loopback HTTP port (default: 8737 or $SPACEBUDS_WEB_PORT)",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="do not open a browser window on startup",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    port_arg = args.port
    web_port = WEB_PORT if args.web_port is None else args.web_port
    if not 1 <= web_port <= 65535:
        parser.error("--web-port must be between 1 and 65535")
    controller = Controller(port_arg)
    Handler.controller = controller

    # Warm the link before the window opens so the first paint has real state.
    try:
        controller.state()
    except Exception as exc:  # noqa: BLE001
        print(f"warning: initial connect failed: {exc}")

    server = ThreadingHTTPServer((HOST, web_port), Handler)
    url = f"http://{HOST}:{web_port}/"
    print(f"SpaceBuds control panel on {url}")
    print(f"serial port: {port_arg or 'auto-detected'}")
    print(f"data directory: {runtime_paths.DATA_DIR}")
    print("close this window (or press Ctrl+C) to stop and release the buds")

    if not args.no_open:
        threading.Timer(0.6, open_window, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        with controller.lock:
            if not controller._ota_blocked():
                controller._drop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
