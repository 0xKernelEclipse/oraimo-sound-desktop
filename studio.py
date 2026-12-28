"""
Desktop Studio Backend: Themes, Smart Profiles, Hooks & Events, Battery Intelligence,
and Developer Mode Packet Inspector.

All state persists locally in JSON files next to `server.py`:
- `themes.json` (custom & imported community themes)
- `profiles.json` (custom smart profiles)
- `hooks.json` (user automation rules)
- `settings.json` (active theme ID, auto-hooks toggle, poll interval, shortcuts)
"""

from __future__ import annotations

import base64
import collections
import datetime
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import runtime_paths


ROOT = runtime_paths.PACKAGE_DIR
DATA_DIR = runtime_paths.DATA_DIR
THEMES_PATH = DATA_DIR / "themes.json"
PROFILES_PATH = DATA_DIR / "profiles.json"
HOOKS_PATH = DATA_DIR / "hooks.json"
SETTINGS_PATH = DATA_DIR / "settings.json"


# ---------------------------------------------------------------------------
# 1. Packet Inspector (ring buffer wired into jl_rcsp & bluetrum_abmate)
# ---------------------------------------------------------------------------

JL_OPCODE_NAMES = {
    0x03: "GET_TARGET_INFO",
    0x06: "AUTH",
    0x07: "GET_SYS_INFO",
    0x08: "SET_SYS_INFO",
    0x09: "NOTIFY_SYS_INFO",
    0x19: "SEARCH_DEV",
    0xC0: "SET_ADV_INFO",
    0xC1: "GET_ADV_INFO",
    0xC2: "NOTIFY_ADV_INFO",
    0xC3: "SET_NOTIFY_ADV",
    0xE1: "OTA_GET_OFFSET",
    0xE2: "OTA_INQUIRE",
    0xE3: "OTA_ENTER",
    0xE4: "OTA_EXIT",
    0xE5: "OTA_BLOCK",
    0xE6: "OTA_STATUS",
    0xE7: "OTA_REBOOT",
    0xE8: "OTA_CONTENT_SIZE",
    0xFF: "CUSTOM_CMD",
}

BT_OPCODE_NAMES = {
    0x20: "EQ",
    0x22: "KEY",
    0x25: "WORK_MODE",
    0x27: "DEVICE_INFO",
    0x28: "NOTIFY",
    0x2A: "FIND_DEVICE",
    0x2C: "ANC_MODE",
    0x2D: "BT_NAME",
    0x33: "DUAL_DEVICE",
    0x36: "SPACE_AUDIO",
    0xA0: "OTA_INFO",
    0xA1: "OTA_START",
    0xA2: "OTA_DATA",
    0xA3: "OTA_STATE",
    0xA4: "OTA_CANCEL",
}


class PacketLog:
    """Thread-safe ring buffer of recent TX/RX/Notify protocol frames."""

    def __init__(self, maxlen: int = 300) -> None:
        self._lock = threading.Lock()
        self._items: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)
        self._listeners: list[Callable[[dict[str, Any], bytes], None]] = []
        self._seq = 0

    def add_listener(self, cb: Callable[[dict[str, Any], bytes], None]) -> None:
        """Register a listener invoked with ``(entry, raw_data)`` on every frame."""
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[dict[str, Any], bytes], None]) -> None:
        """Unregister a previously added frame listener."""
        with self._lock:
            try:
                self._listeners.remove(cb)
            except ValueError:
                pass

    def record(
        self,
        chip: str,
        direction: str,
        opcode: int,
        data: bytes,
        *,
        flags: int = 0,
        note: str = "",
    ) -> None:
        names = BT_OPCODE_NAMES if chip.upper() == "BT" else JL_OPCODE_NAMES
        name = names.get(opcode, f"OP_0x{opcode:02X}")
        with self._lock:
            self._seq += 1
            entry = {
                "id": self._seq,
                "ts": time.strftime("%H:%M:%S"),
                "chip": chip.upper(),
                "dir": direction,
                "opcode": f"0x{opcode:02X}",
                "name": name,
                "flags": f"0x{flags:02X}",
                "len": len(data),
                "hex": data[:128].hex(" ").upper() + (" …" if len(data) > 128 else ""),
                "note": note,
            }
            self._items.append(entry)
            listeners = list(self._listeners)
        # Notify outside the lock so slow audit writers never block I/O threads.
        for cb in listeners:
            try:
                cb(entry, data)
            except Exception:  # noqa: BLE001 - listeners must never disrupt transport
                pass

    def list(self, since_id: int = 0, limit: int = 120) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        with self._lock:
            rows = [item for item in self._items if item["id"] > since_id]
        return rows[-limit:]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


PACKET_LOG = PacketLog()


# ---------------------------------------------------------------------------
# 2. JSON Store helper
# ---------------------------------------------------------------------------

def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
_SAFE_CUSTOM_THEME_ID_RE = re.compile(r"^custom-[a-z0-9][a-z0-9-]{0,47}$")
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_RE = re.compile(r"^\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}$")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _safe_hex_color(value: Any, fallback: str) -> str:
    if isinstance(value, str):
        s = value.strip()
        if _HEX_COLOR_RE.match(s):
            return s
    return fallback


def _safe_rgb_str(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    s = value.strip()
    if not _RGB_RE.match(s):
        return fallback
    parts = [int(p.strip()) for p in s.split(",")]
    if any(p < 0 or p > 255 for p in parts):
        return fallback
    return f"{parts[0]}, {parts[1]}, {parts[2]}"


# ---------------------------------------------------------------------------
# 3. Themes (Oraimo Legacy default + built-in + community share codes)
# ---------------------------------------------------------------------------

THEME_VAR_KEYS = (
    "bg_top",
    "bg_mid",
    "bg_bottom",
    "card",
    "surface",
    "accent",
    "accent_text",
    "text",
    "muted",
    "divider",
    "danger",
    "glow_rgb",
)

BUILTIN_THEMES: list[dict[str, Any]] = [
    {
        "id": "oraimo-legacy",
        "name": "Oraimo Legacy",
        "author": "oraimo sound (Default)",
        "description": "Original oraimo sound 1.3.3 look with signature lime accent.",
        "builtin": True,
        "vars": {
            "bg_top": "#2a2e34",
            "bg_mid": "#191d20",
            "bg_bottom": "#070708",
            "card": "#292f33",
            "surface": "#1d2123",
            "accent": "#82e600",
            "accent_text": "#101010",
            "text": "#ffffff",
            "muted": "#7d8184",
            "divider": "#535353",
            "danger": "#ed3e52",
            "glow_rgb": "130, 230, 0",
        },
    },
    {
        "id": "oled-stealth",
        "name": "OLED Pure Black",
        "author": "Community",
        "description": "True black surfaces for OLED laptops with crisp lime highlights.",
        "builtin": True,
        "vars": {
            "bg_top": "#0a0c0a",
            "bg_mid": "#030403",
            "bg_bottom": "#000000",
            "card": "#121512",
            "surface": "#0a0c0a",
            "accent": "#82e600",
            "accent_text": "#080b06",
            "text": "#f4f6f4",
            "muted": "#7e857e",
            "divider": "#262c26",
            "danger": "#ff4f5e",
            "glow_rgb": "130, 230, 0",
        },
    },
    {
        "id": "arctic-blue",
        "name": "Arctic Slate",
        "author": "Community",
        "description": "Cool midnight slate paired with electric ice-cyan accent.",
        "builtin": True,
        "vars": {
            "bg_top": "#1c2836",
            "bg_mid": "#101720",
            "bg_bottom": "#06090e",
            "card": "#1a2430",
            "surface": "#111821",
            "accent": "#38bdf8",
            "accent_text": "#06121a",
            "text": "#f1f6fb",
            "muted": "#8293a6",
            "divider": "#2f3f52",
            "danger": "#fb7185",
            "glow_rgb": "56, 189, 248",
        },
    },
    {
        "id": "cyber-amber",
        "name": "Studio Amber",
        "author": "Community",
        "description": "Warm hardware-console dark grey with analog amber meters.",
        "builtin": True,
        "vars": {
            "bg_top": "#2c241d",
            "bg_mid": "#181410",
            "bg_bottom": "#090705",
            "card": "#26201a",
            "surface": "#17130f",
            "accent": "#f5a623",
            "accent_text": "#171004",
            "text": "#faf6f0",
            "muted": "#9c8f80",
            "divider": "#473b30",
            "danger": "#ef5350",
            "glow_rgb": "245, 166, 35",
        },
    },
    {
        "id": "crimson-studio",
        "name": "Crimson Studio",
        "author": "Community",
        "description": "Mastering-room charcoal with vivid studio crimson accents.",
        "builtin": True,
        "vars": {
            "bg_top": "#2b1e23",
            "bg_mid": "#171014",
            "bg_bottom": "#070406",
            "card": "#261d21",
            "surface": "#181114",
            "accent": "#ff4d6d",
            "accent_text": "#17060a",
            "text": "#fdf5f7",
            "muted": "#9c888f",
            "divider": "#4a383f",
            "danger": "#ff3355",
            "glow_rgb": "255, 77, 109",
        },
    },
    {
        "id": "emerald-minimal",
        "name": "Emerald Minimal",
        "author": "Community",
        "description": "Balanced forest-slate backdrop with calm mint-emerald highlights.",
        "builtin": True,
        "vars": {
            "bg_top": "#1c2b27",
            "bg_mid": "#101816",
            "bg_bottom": "#060a09",
            "card": "#1b2723",
            "surface": "#111917",
            "accent": "#10d9a0",
            "accent_text": "#041a13",
            "text": "#f1faf7",
            "muted": "#7d968e",
            "divider": "#2e423b",
            "danger": "#f45b69",
            "glow_rgb": "16, 217, 160",
        },
    },
]


def _hex_to_rgb_str(hex_color: str, fallback: str = "130, 230, 0") -> str:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return f"{int(s[0:2], 16)}, {int(s[2:4], 16)}, {int(s[4:6], 16)}"
    except ValueError:
        return fallback


def sanitize_theme(raw: dict[str, Any], force_custom: bool = True) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("theme must be an object")
    base = dict(BUILTIN_THEMES[0]["vars"])
    raw_vars = raw.get("vars") if isinstance(raw.get("vars"), dict) else {}
    for k in THEME_VAR_KEYS:
        if k == "glow_rgb":
            continue
        val = raw_vars.get(k)
        if isinstance(val, str) and val.strip():
            base[k] = _safe_hex_color(val, base[k])
    glow_fallback = _hex_to_rgb_str(base["accent"])
    base["glow_rgb"] = _safe_rgb_str(raw_vars.get("glow_rgb"), glow_fallback)

    name = (str(raw.get("name") or "").strip()[:40] or "Custom Theme")
    author = (str(raw.get("author") or "").strip()[:40] or "Community")
    desc = str(raw.get("description") or "").strip()[:140]
    raw_id = str(raw.get("id") or "").strip()
    if force_custom:
        if _SAFE_CUSTOM_THEME_ID_RE.match(raw_id):
            tid = raw_id
        else:
            slug = "".join(
                c.lower() if c.isascii() and c.isalnum() else "-" for c in name
            ).strip("-")[:28] or "theme"
            tid = f"custom-{slug}-{uuid.uuid4().hex[:5]}"
    else:
        tid = raw_id if _SAFE_ID_RE.match(raw_id) else f"theme-{uuid.uuid4().hex[:6]}"
    return {
        "id": tid,
        "name": name,
        "author": author,
        "description": desc,
        "builtin": False,
        "vars": base,
    }


def encode_theme_share_code(theme: dict[str, Any]) -> str:
    payload = {
        "v": 1,
        "name": theme.get("name", "Theme"),
        "author": theme.get("author", "Community"),
        "description": theme.get("description", ""),
        "vars": theme.get("vars", {}),
    }
    blob = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return "ORAIMO-THEME:" + base64.urlsafe_b64encode(blob).decode("ascii").rstrip("=")


def decode_theme_share_code(text: str) -> dict[str, Any]:
    s = (text or "").strip()
    if not s:
        raise ValueError("Empty theme code or JSON")
    if s.startswith("ORAIMO-THEME:"):
        b64 = s[len("ORAIMO-THEME:") :].strip()
        pad = "=" * ((4 - len(b64) % 4) % 4)
        decoded = base64.urlsafe_b64decode(b64 + pad).decode("utf-8")
        obj = json.loads(decoded)
    else:
        obj = json.loads(s)
    if not isinstance(obj, dict) or not isinstance(obj.get("vars"), dict):
        raise ValueError("Theme JSON must contain a 'vars' object")
    raw_id = obj.get("id")
    if not isinstance(raw_id, str) or not _SAFE_CUSTOM_THEME_ID_RE.match(raw_id.strip()):
        # Stable ID so re-importing the same share code replaces the previous copy.
        canonical = json.dumps(
            {k: v for k, v in obj.items() if k != "id"},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        obj = {**obj, "id": f"custom-import-{hashlib.sha256(canonical).hexdigest()[:10]}"}
    return sanitize_theme(obj, force_custom=True)


class ThemeStore:
    def __init__(self, path: Path = THEMES_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.custom: list[dict[str, Any]] = []
        raw = _load_json(path, [])
        if isinstance(raw, list):
            loaded: dict[str, dict[str, Any]] = {}
            for item in raw:
                if isinstance(item, dict):
                    try:
                        theme = sanitize_theme(item, force_custom=True)
                    except Exception:
                        continue
                    loaded[theme["id"]] = theme
            self.custom = list(loaded.values())

    def _save(self) -> None:
        _save_json(self.path, self.custom)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(t) for t in BUILTIN_THEMES] + [dict(t) for t in self.custom]

    def get(self, theme_id: str) -> dict[str, Any] | None:
        for t in self.list():
            if t["id"] == theme_id:
                return t
        return None

    def save_custom(self, raw: dict[str, Any]) -> dict[str, Any]:
        theme = sanitize_theme(raw, force_custom=True)
        with self._lock:
            old = self.custom
            self.custom = [t for t in self.custom if t["id"] != theme["id"]]
            self.custom.append(theme)
            try:
                self._save()
            except Exception:
                self.custom = old
                raise
        return theme

    def import_payload(self, payload: str) -> dict[str, Any]:
        theme = decode_theme_share_code(payload)
        with self._lock:
            old = self.custom
            self.custom = [t for t in self.custom if t["id"] != theme["id"]]
            self.custom.append(theme)
            try:
                self._save()
            except Exception:
                self.custom = old
                raise
        return theme

    def delete(self, theme_id: str) -> bool:
        with self._lock:
            before = len(self.custom)
            old = self.custom
            self.custom = [t for t in self.custom if t["id"] != theme_id]
            if len(self.custom) == before:
                return False
            try:
                self._save()
            except Exception:
                self.custom = old
                raise
            return True


# ---------------------------------------------------------------------------
# 4. Settings Store
# ---------------------------------------------------------------------------

APP_ICON_IDS = (
    "oraimo-official",
    "osd-pill",
    "osd-earbud",
    "osd-wave",
    "osd-stencil",
    "osd-ring",
    "osd-lime",
)

DEFAULT_SETTINGS = {
    "theme_id": "oraimo-legacy",
    "app_icon": "oraimo-official",
    "hooks_enabled": True,
    "dev_mode": True,
    "poll_interval_ms": 2500,
    "notifications": True,
    "shortcuts": {
        "anc_cycle": "Ctrl+Alt+A",
        "game_toggle": "Ctrl+Alt+G",
        "open_app": "Ctrl+Alt+O",
    },
}


class SettingsStore:
    def __init__(self, path: Path = SETTINGS_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        raw = _load_json(path, {})
        self.data = self._sanitize(raw if isinstance(raw, dict) else {}, base=DEFAULT_SETTINGS)

    @staticmethod
    def _sanitize(raw: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
        out = json.loads(json.dumps(base))
        for k in ("hooks_enabled", "dev_mode", "notifications"):
            if isinstance(raw.get(k), bool):
                out[k] = raw[k]
        tid = raw.get("theme_id")
        if isinstance(tid, str) and tid.strip() and len(tid) <= 64:
            out["theme_id"] = tid.strip()
        aid = raw.get("app_icon")
        if isinstance(aid, str) and aid.strip() in APP_ICON_IDS:
            out["app_icon"] = aid.strip()
        val = raw.get("poll_interval_ms")
        if (
            isinstance(val, (int, float))
            and not isinstance(val, bool)
            and math.isfinite(val)
        ):
            out["poll_interval_ms"] = max(1000, min(15000, int(val)))
        sc_raw = raw.get("shortcuts")
        sc = dict(out.get("shortcuts") or {})
        if isinstance(sc_raw, dict):
            for k, v in sc_raw.items():
                if not isinstance(k, str) or not isinstance(v, str):
                    continue
                key = k.strip()
                value = v.strip()
                if key and len(key) <= 32 and value and len(value) <= 40:
                    sc[key] = value
        out["shortcuts"] = sc
        return out

    def get(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self.data))

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError("settings patch must be an object")
        with self._lock:
            new = json.loads(json.dumps(self.data))
            for k in ("hooks_enabled", "dev_mode", "notifications"):
                if k in patch:
                    if not isinstance(patch[k], bool):
                        raise ValueError(f"{k} must be a boolean")
                    new[k] = patch[k]
            if "theme_id" in patch:
                tid = patch["theme_id"]
                if not isinstance(tid, str) or not tid.strip() or len(tid) > 64:
                    raise ValueError("theme_id must be a non-empty string")
                new["theme_id"] = tid.strip()
            if "app_icon" in patch:
                aid = patch["app_icon"]
                if not isinstance(aid, str) or aid.strip() not in APP_ICON_IDS:
                    raise ValueError(f"app_icon must be one of {APP_ICON_IDS}")
                new["app_icon"] = aid.strip()
            if "poll_interval_ms" in patch:
                val = patch["poll_interval_ms"]
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise ValueError("poll_interval_ms must be a number")
                if not math.isfinite(val):
                    raise ValueError("poll_interval_ms must be finite")
                new["poll_interval_ms"] = max(1000, min(15000, int(val)))
            if "shortcuts" in patch:
                sc = patch["shortcuts"]
                if not isinstance(sc, dict):
                    raise ValueError("shortcuts must be an object")
                clean: dict[str, str] = {}
                for k, v in sc.items():
                    if not isinstance(k, str) or not isinstance(v, str):
                        raise ValueError("shortcut keys and values must be strings")
                    key = k.strip()
                    if not key or len(key) > 32 or len(v.strip()) > 40:
                        raise ValueError("shortcut entry is invalid")
                    clean[key] = v.strip()
                base_sc = new.get("shortcuts")
                if not isinstance(base_sc, dict):
                    base_sc = dict(DEFAULT_SETTINGS["shortcuts"])
                new["shortcuts"] = {**base_sc, **clean}
            _save_json(self.path, new)
            self.data = new
            return json.loads(json.dumps(new))


# ---------------------------------------------------------------------------
# 5. Smart Profiles Store
# ---------------------------------------------------------------------------

BUILTIN_PROFILES: list[dict[str, Any]] = [
    {
        "id": "gaming",
        "name": "Gaming",
        "icon": "gamepad",
        "builtin": True,
        "anc": 1,
        "eq_mode": 3,
        "eq_values": None,
        "game": True,
        "space": True,
    },
    {
        "id": "music",
        "name": "Music",
        "icon": "music",
        "builtin": True,
        "anc": 1,
        "eq_mode": 2,
        "eq_values": None,
        "game": False,
        "space": False,
    },
    {
        "id": "study",
        "name": "Study / Focus",
        "icon": "book",
        "builtin": True,
        "anc": 1,
        "eq_mode": 5,
        "eq_values": None,
        "game": False,
        "space": False,
    },
    {
        "id": "work",
        "name": "Work / Calls",
        "icon": "briefcase",
        "builtin": True,
        "anc": 2,
        "eq_mode": 1,
        "eq_values": None,
        "game": False,
        "space": False,
    },
]


def _sanitize_profile(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("profile must be an object")
    name = str(raw.get("name") or "").strip()[:36] or "Custom Profile"
    pid = str(raw.get("id") or "").strip()
    if not _SAFE_ID_RE.match(pid) or pid in {p["id"] for p in BUILTIN_PROFILES}:
        pid = f"prof-{uuid.uuid4().hex[:6]}"
    icon = str(raw.get("icon") or "star").strip()
    if not re.match(r"^[A-Za-z0-9_-]{1,16}$", icon):
        icon = "star"
    anc_raw = raw.get("anc")
    eq_mode_raw = raw.get("eq_mode")
    eq_raw = raw.get("eq_values")
    eq_values: list[int] | None = None
    if (
        isinstance(eq_raw, list)
        and len(eq_raw) == 10
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in eq_raw
        )
    ):
        eq_values = [max(-10, min(10, int(v))) for v in eq_raw]
    return {
        "id": pid,
        "name": name,
        "icon": icon,
        "builtin": False,
        "anc": anc_raw if _is_int(anc_raw) and 0 <= anc_raw <= 2 else None,
        "eq_mode": eq_mode_raw if _is_int(eq_mode_raw) and 1 <= eq_mode_raw <= 8 else None,
        "eq_values": eq_values,
        "game": raw["game"] if isinstance(raw.get("game"), bool) else None,
        "space": raw["space"] if isinstance(raw.get("space"), bool) else None,
    }


class ProfileStore:
    def __init__(self, path: Path = PROFILES_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        raw = _load_json(path, [])
        loaded: dict[str, dict[str, Any]] = {}
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    prof = _sanitize_profile(item)
                    loaded[prof["id"]] = prof
        self.custom: list[dict[str, Any]] = list(loaded.values())

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(p) for p in BUILTIN_PROFILES] + [dict(p) for p in self.custom]

    def get(self, profile_id: str) -> dict[str, Any] | None:
        for p in self.list():
            if p.get("id") == profile_id:
                return p
        return None

    def save(self, raw: dict[str, Any]) -> dict[str, Any]:
        item = _sanitize_profile(raw)
        with self._lock:
            old = self.custom
            self.custom = [p for p in self.custom if p.get("id") != item["id"]]
            self.custom.append(item)
            try:
                _save_json(self.path, self.custom)
            except Exception:
                self.custom = old
                raise
        return item

    def delete(self, profile_id: str) -> bool:
        with self._lock:
            before = len(self.custom)
            old = self.custom
            self.custom = [p for p in self.custom if p.get("id") != profile_id]
            if len(self.custom) == before:
                return False
            try:
                _save_json(self.path, self.custom)
            except Exception:
                self.custom = old
                raise
            return True


# ---------------------------------------------------------------------------
# 6. Hooks & Events Automation Engine
# ---------------------------------------------------------------------------

DEFAULT_HOOKS: list[dict[str, Any]] = [
    {
        "id": "hook-low-batt-eco",
        "name": "Low Battery Saver (<20%)",
        "enabled": False,
        "trigger": "battery_below",
        "trigger_value": 20,
        "condition": "none",
        "condition_value": "",
        "action": "set_anc",
        "action_value": 0,
        "last_run": None,
    },
    {
        "id": "hook-connect-music",
        "name": "On Connect → Music Profile",
        "enabled": False,
        "trigger": "connect",
        "trigger_value": "",
        "condition": "none",
        "condition_value": "",
        "action": "apply_profile",
        "action_value": "music",
        "last_run": None,
    },
]


HOOK_TRIGGERS = {
    "connect",
    "disconnect",
    "battery_below",
    "battery_above",
    "anc_change",
    "game_change",
    "time_of_day",
    "manual",
}
HOOK_CONDITIONS = {"none", "battery_below", "anc_is", "game_is", "device_type"}
HOOK_ACTIONS = {"notify", "set_anc", "set_eq", "set_game", "set_space", "apply_profile"}


class HookEngine:
    def __init__(self, path: Path = HOOKS_PATH) -> None:
        self.path = path
        self._lock = threading.Lock()
        raw = _load_json(path, None)
        if isinstance(raw, list):
            loaded: list[dict[str, Any]] = []
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                try:
                    item = self._normalize_hook(entry)
                except ValueError:
                    continue
                loaded = [h for h in loaded if h.get("id") != item["id"]]
                loaded.append(item)
            self.hooks = loaded
        else:
            self.hooks = [dict(h) for h in DEFAULT_HOOKS]
        self._logs: collections.deque[dict[str, Any]] = collections.deque(maxlen=120)
        self._prev_state: dict[str, Any] = {}
        self._fired_low_batt: set[str] = set()
        self._last_time_minute: str = ""

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(h) for h in self.hooks]

    def logs(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._logs)

    def _log(self, hook_name: str, trigger: str, result: str, ok: bool = True) -> None:
        with self._lock:
            self._logs.appendleft({
                "ts": time.strftime("%H:%M:%S"),
                "hook": hook_name,
                "trigger": trigger,
                "result": result,
                "ok": ok,
            })

    @staticmethod
    def _normalize_hook(raw: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValueError("hook must be an object")
        hid = str(raw.get("id") or "").strip()
        if not _SAFE_ID_RE.match(hid):
            hid = f"hook-{uuid.uuid4().hex[:6]}"
        trigger = str(raw.get("trigger") or "manual").strip()
        if trigger not in HOOK_TRIGGERS:
            raise ValueError(f"unknown hook trigger: {trigger!r}")
        condition = str(raw.get("condition") or "none").strip()
        if condition not in HOOK_CONDITIONS:
            raise ValueError(f"unknown hook condition: {condition!r}")
        action = str(raw.get("action") or "notify").strip()
        if action not in HOOK_ACTIONS:
            raise ValueError(f"unknown hook action: {action!r}")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        trig_val = raw.get("trigger_value")
        cond_val = raw.get("condition_value")
        act_val = raw.get("action_value")
        last_run = raw.get("last_run")
        return {
            "id": hid,
            "name": str(raw.get("name") or "").strip()[:48] or "New Hook",
            "enabled": enabled,
            "trigger": trigger,
            "trigger_value": str(trig_val if trig_val is not None else "")[:64],
            "condition": condition,
            "condition_value": str(cond_val if cond_val is not None else "")[:64],
            "action": action,
            "action_value": str(act_val if act_val is not None else "")[:64],
            "last_run": last_run if isinstance(last_run, str) else None,
        }

    def save(self, raw: dict[str, Any]) -> dict[str, Any]:
        item = self._normalize_hook(raw)
        hid = item["id"]
        with self._lock:
            old = self.hooks
            self.hooks = [h for h in self.hooks if h.get("id") != hid]
            self.hooks.append(item)
            try:
                _save_json(self.path, self.hooks)
            except Exception:
                self.hooks = old
                raise
        return item

    def delete(self, hook_id: str) -> bool:
        with self._lock:
            before = len(self.hooks)
            old = self.hooks
            self.hooks = [h for h in self.hooks if h.get("id") != hook_id]
            if len(self.hooks) == before:
                return False
            try:
                _save_json(self.path, self.hooks)
            except Exception:
                self.hooks = old
                raise
            return True

    def clear_logs(self) -> None:
        with self._lock:
            self._logs.clear()

    @staticmethod
    def _check_condition(hook: dict[str, Any], state: dict[str, Any]) -> bool:
        cond = hook.get("condition", "none")
        val = hook.get("condition_value", "")
        try:
            if cond == "none" or not cond:
                return True
            if cond == "battery_below":
                batt = state.get("battery") or {}
                if not isinstance(batt, dict):
                    return False
                nums = [
                    v
                    for v in (batt.get("left"), batt.get("right"))
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                ]
                return bool(nums) and min(nums) < float(val or 20)
            if cond == "anc_is":
                return state.get("anc") == int(val)
            if cond == "game_is":
                want = str(val).lower() in ("1", "true", "on", "yes")
                return bool(state.get("game")) == want
            if cond == "device_type":
                return str(state.get("device_type")) == str(val).strip()
        except (TypeError, ValueError, OverflowError):
            return False
        return True

    def execute_hook(self, hook: dict[str, Any], state: dict[str, Any], runner: Callable[[str, Any], str], reason: str = "manual") -> dict[str, Any]:
        hook_name = str(hook.get("name") or "Hook")
        try:
            if reason != "manual" and not self._check_condition(hook, state):
                self._log(hook_name, reason, f"Skipped (condition {hook.get('condition')} not met)", ok=True)
                return {"ok": True, "skipped": True}
            msg = runner(hook.get("action", "notify"), hook.get("action_value", ""))
            now = time.strftime("%H:%M:%S")
            with self._lock:
                for h in self.hooks:
                    if h.get("id") == hook.get("id"):
                        h["last_run"] = now
                _save_json(self.path, self.hooks)
            self._log(hook_name, reason, str(msg), ok=True)
            return {"ok": True, "message": str(msg)}
        except Exception as exc:
            err = str(exc)
            self._log(hook_name, reason, f"Error: {err}", ok=False)
            return {"ok": False, "error": err}

    def observe_state(self, state: dict[str, Any], enabled: bool, runner: Callable[[str, Any], str]) -> None:
        prev = self._prev_state
        batt_state = state.get("battery")
        self._prev_state = {
            "connected": state.get("connected"),
            "anc": state.get("anc"),
            "game": state.get("game"),
            "battery": dict(batt_state) if isinstance(batt_state, dict) else {},
        }
        if not enabled or not prev:
            return

        events: list[tuple[str, Any]] = []
        if not prev.get("connected") and state.get("connected"):
            events.append(("connect", ""))
        if prev.get("connected") and not state.get("connected"):
            events.append(("disconnect", ""))
        if state.get("connected"):
            was_connected = bool(prev.get("connected"))
            if was_connected and prev.get("anc") != state.get("anc") and state.get("anc") is not None:
                events.append(("anc_change", state.get("anc")))
            if was_connected and prev.get("game") != state.get("game") and state.get("game") is not None:
                events.append(("game_change", state.get("game")))
            batt = state.get("battery")
            if not isinstance(batt, dict):
                batt = {}
            nums = [
                v
                for v in (batt.get("left"), batt.get("right"))
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            ]
            if nums:
                cur_min = min(nums)
                cur_max = max(nums)
                events.append(("battery_below", cur_min))
                events.append(("battery_above", cur_max))

        hhmm = datetime.datetime.now().strftime("%H:%M")
        if hhmm != self._last_time_minute:
            self._last_time_minute = hhmm
            events.append(("time_of_day", hhmm))

        if not events:
            return

        for hook in self.list():
            if not hook.get("enabled"):
                continue
            trig = hook.get("trigger")
            tval = hook.get("trigger_value")
            for ev_name, ev_val in events:
                if trig != ev_name:
                    continue
                if ev_name == "battery_below":
                    try:
                        thresh = float(tval or 20)
                    except (TypeError, ValueError):
                        continue
                    key = f"{hook.get('id')}:below:{thresh}"
                    if ev_val < thresh and key not in self._fired_low_batt:
                        self._fired_low_batt.add(key)
                        self.execute_hook(hook, state, runner, reason=f"battery_below ({ev_val}%)")
                    elif ev_val >= thresh + 3:
                        self._fired_low_batt.discard(key)
                elif ev_name == "battery_above":
                    try:
                        thresh = float(tval or 90)
                    except (TypeError, ValueError):
                        continue
                    key = f"{hook.get('id')}:above:{thresh}"
                    if ev_val >= thresh and key not in self._fired_low_batt:
                        self._fired_low_batt.add(key)
                        self.execute_hook(hook, state, runner, reason=f"battery_above ({ev_val}%)")
                    elif ev_val <= thresh - 3:
                        self._fired_low_batt.discard(key)
                elif ev_name == "time_of_day":
                    if str(tval).strip() == ev_val:
                        self.execute_hook(hook, state, runner, reason=f"time_of_day ({ev_val})")
                elif ev_name in ("anc_change", "game_change"):
                    if str(tval).strip() == "" or str(tval).strip().lower() == str(ev_val).lower():
                        self.execute_hook(hook, state, runner, reason=f"{ev_name} ({ev_val})")
                else:
                    self.execute_hook(hook, state, runner, reason=ev_name)


# ---------------------------------------------------------------------------
# 7. Battery Intelligence
# ---------------------------------------------------------------------------

class BatteryTracker:
    def __init__(self, maxlen: int = 240) -> None:
        self._lock = threading.Lock()
        self._samples: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)

    def record(self, battery: dict[str, Any]) -> None:
        if not isinstance(battery, dict):
            return
        left = battery.get("left")
        right = battery.get("right")
        if isinstance(left, bool):
            left = None
        if isinstance(right, bool):
            right = None
        if left is None and right is None:
            return
        now = time.time()
        with self._lock:
            if self._samples:
                last = self._samples[-1]
                # Skip duplicate readings within 15s unless value changed
                if now - last["ts"] < 15 and last["left"] == left and last["right"] == right:
                    return
            self._samples.append({
                "ts": now,
                "label": time.strftime("%H:%M"),
                "left": left,
                "right": right,
                "case": battery.get("case"),
            })

    def summary(self) -> dict[str, Any]:
        with self._lock:
            samples = list(self._samples)
        if not samples:
            return {"samples": [], "imbalance": None, "drain_per_hour": None, "est_hours_left": None}
        last = samples[-1]
        imbalance = None
        if isinstance(last["left"], int) and isinstance(last["right"], int):
            imbalance = abs(last["left"] - last["right"])
        drain_per_hour = None
        est_hours = None
        if len(samples) >= 2:
            first = samples[0]
            dt_hours = (last["ts"] - first["ts"]) / 3600.0
            vals_0 = [v for v in (first["left"], first["right"]) if isinstance(v, int)]
            vals_1 = [v for v in (last["left"], last["right"]) if isinstance(v, int)]
            if dt_hours >= 0.05 and vals_0 and vals_1:
                drop = (sum(vals_0) / len(vals_0)) - (sum(vals_1) / len(vals_1))
                if drop > 0:
                    drain_per_hour = round(drop / dt_hours, 1)
                    if drain_per_hour > 0:
                        est_hours = round((min(vals_1) / drain_per_hour), 1)
        return {
            "samples": samples[-40:],
            "imbalance": imbalance,
            "drain_per_hour": drain_per_hour,
            "est_hours_left": est_hours,
        }
