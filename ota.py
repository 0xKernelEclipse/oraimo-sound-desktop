"""
Real oraimo Cloud OTA & PAG Asset Manager (Hardened).

Implements:
1. Live cloud OTA version checks (`POST https://audio.oraimo.com/api.php?mod=server::ota2_detail_by_tn&tn=<tn>`)
   matching `OtaInfoNewApi`. No legacy `server::ota_info` fallback (that endpoint
   returns generic firmware even for nonexistent `tn`!).
2. Strict semver comparison (`compare_versions`) matching `other.r.k()` (never
   treats an empty/unknown local version as upgradable!).
3. Strict preflight validation (`OtaJieLiActivity.O()`, `OtaABMateActivity.P()`,
   `BluetoothOTAManager.java`):
   - HTTPS-only `audio.oraimo.com` allowlist (including redirect destination check)
   - Firmware file extension <-> chip validation (`JL` -> `.ufw`, `BT` -> `.fot`/`.bin`)
   - HTTP `Content-Length` match, size bounds, atomic write, SHA-256 checksum
   - Strictly `> 20%` battery (matching APK `> 20`, NOT `>= 20`) and both TWS buds connected
     (bypassing TWS check only for `other.r.X()` headsets/speakers)
   - Single-backup JieLi devices are hard-blocked to prevent bricks
   - Explicit `confirmed=True` gate before flashing
   - `cancel_allowed` strictly enforced during non-cancellable OTA phases
4. Live `.pag` animation manifest (`pag_flies_status.json`) and binary `.pag` file cache.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from pathlib import Path
from typing import Any, Callable

import runtime_paths
import version


ROOT_DIR = runtime_paths.PACKAGE_DIR
CACHE_DIR = runtime_paths.CACHE_DIR
PAG_CACHE_DIR = CACHE_DIR / "pag"
OTA_CACHE_DIR = CACHE_DIR / "ota"
OTA_AUDIT_DIR = runtime_paths.DATA_DIR / "ota_audit_logs"

APP_VERSION = version.__version__
APK_COMPAT_VERSION = version.APK_COMPAT_VERSION
GITHUB_ISSUES_NEW_URL = "https://github.com/0xKernelEclipse/oraimo-sound-desktop/issues/new"

API_BASE = "https://audio.oraimo.com"
ALLOWED_OTA_HOSTS = frozenset({"audio.oraimo.com"})
PAG_MANIFEST_URL = f"{API_BASE}/images/pag_flies_status.json"
PAG_FILES_URL = f"{API_BASE}/images/pag_files"
USER_AGENT = f"oraimo-sound-desktop/{APP_VERSION} (compat/{APK_COMPAT_VERSION})"

MIN_FIRMWARE_BYTES = 512
MAX_FIRMWARE_BYTES = 32 * 1024 * 1024  # 32 MB sanity cap

# `com.transsion.oraimosound.other.r.X(int)` single-device (non-TWS) bypass list
HEADSET_SPEAKER_TYPES = frozenset({
    300, 3001, 3002, 3003,
    310, 311, 316, 317,
    610, 6100, 611, 6111,
    662, 670, 680, 682,
    915, 917, 982,
})

# `OtaJieLiActivity.java:126` no-cancel models
NO_CANCEL_DEVICE_TYPES = frozenset({300, 3001, 3002, 3003, 680})

# Allowed firmware extensions per chip family (`c4.java:31` for JL `.ufw`)
ALLOWED_EXTS_BY_CHIP = {
    "JL": frozenset({".ufw"}),
    "BT": frozenset({".fot", ".bin"}),
}

# Local fallback path if already extracted from APK workspace
_FALLBACK_MANIFEST_CANDIDATES = [
    PAG_CACHE_DIR / "pag_flies_status.json",
    Path.home() / "AppData" / "Local" / "spacebuds_apk" / "pag_flies_status.json",
]

_SAFE_PAG_RE = re.compile(r"^0x[0-9A-Fa-f]{4}(?:_\d+)?\.pag$")

_WINDOWS_RESERVED_FILENAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def _safe_firmware_cache_name(raw_fname: str) -> bool:
    """Accept only plain, portable firmware cache basenames (no device names)."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", raw_fname):
        return False
    if raw_fname.endswith("."):
        return False
    return raw_fname.split(".", 1)[0].upper() not in _WINDOWS_RESERVED_FILENAMES


def is_single_device(device_type: int | None, form_factor: str = "in_ear") -> bool:
    """Return True when device bypasses TWS dual-bud requirement (`other.r.X()`)."""
    if device_type in HEADSET_SPEAKER_TYPES:
        return True
    return form_factor in ("headset", "speaker")


def validate_ota_url(url: str) -> tuple[bool, str]:
    """Ensure firmware downloads ONLY come from HTTPS `audio.oraimo.com`.

    The URL must use the canonical host (optionally on the default HTTPS port)
    with no credentials, backslashes, whitespace or control characters.
    """
    if not isinstance(url, str) or not url:
        return False, "Missing firmware download URL"
    if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url) or "\\" in url:
        return False, "Refusing firmware URL with whitespace, control characters, or backslashes"
    raw = url
    try:
        parsed = urllib.parse.urlparse(raw)
        port = parsed.port
    except ValueError as exc:
        return False, f"Invalid firmware URL: {exc}"
    if parsed.scheme.lower() != "https":
        return False, f"Refusing insecure firmware URL scheme: {parsed.scheme or 'none'} (HTTPS required)"
    if parsed.username is not None or parsed.password is not None:
        return False, "Refusing firmware URL with embedded credentials"
    if port not in (None, 443):
        return False, f"Refusing non-standard firmware URL port: {port}"
    netloc = parsed.netloc.lower()
    if netloc not in ALLOWED_OTA_HOSTS and netloc not in {f"{h}:443" for h in ALLOWED_OTA_HOSTS}:
        return False, f"Refusing untrusted firmware host: {netloc or 'none'}"
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_OTA_HOSTS:
        return False, f"Refusing untrusted firmware host: {host or 'none'}"
    return True, ""


def validate_firmware_extension(file_link: str, chip: str) -> tuple[bool, str]:
    """Verify firmware file extension matches the target chip (`JL` -> `.ufw`, `BT` -> `.fot`/`.bin`)."""
    allowed = ALLOWED_EXTS_BY_CHIP.get((chip or "").upper())
    if not allowed:
        return False, f"Unsupported chip family for OTA: {chip!r}"
    if not isinstance(file_link, str) or not file_link:
        return False, "Missing firmware download URL"
    path = urllib.parse.urlparse(file_link).path
    # Reject directory-style URLs (`.../a.ufw/`): pathlib would otherwise
    # normalize away the trailing slash and report `.ufw` as the suffix.
    ext = "" if not path or path.endswith("/") else Path(path).suffix.lower()
    if ext not in allowed:
        return False, (
            f"Firmware extension {ext or '(none)'} does not match {chip} chip "
            f"(expected {', '.join(sorted(allowed))})"
        )
    return True, ""


def validate_battery_preflight(
    battery: dict[str, Any] | None,
    device_type: int | None = None,
    form_factor: str = "in_ear",
) -> tuple[bool, str]:
    """Enforce APK battery & TWS connection rules (`OtaJieLiActivity.O()`, `OtaABMateActivity.P()`).

    Strictly requires `> 20`% (NOT `>= 20`%).
    """
    b = battery or {}
    left_b = b.get("left")
    right_b = b.get("right")
    case_b = b.get("case")

    if is_single_device(device_type, form_factor):
        # Headset / speaker: check whichever battery value is reported
        val = case_b if case_b is not None else (left_b if left_b is not None else right_b)
        if val is not None and val <= 20:
            return False, f"Device battery must be strictly above 20% to update firmware (currently {val}%)"
        return True, ""

    if left_b is None or right_b is None or left_b <= 0 or right_b <= 0:
        return False, "Both earbuds (L and R) must be out of the case and connected before upgrading"
    if left_b <= 20 or right_b <= 20:
        return False, (
            f"Both earbuds must be strictly above 20% battery to update firmware "
            f"(currently L:{left_b}%, R:{right_b}%)"
        )
    return True, ""


def evaluate_ota_safety(
    product: dict[str, Any] | None,
    target_info: dict[str, Any] | None = None,
    battery: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute honest pre-flash safety assessment for the UI & API."""
    prod = product or {}
    chip = str(prod.get("chip") or "").upper()
    dt = prod.get("device_type")
    ff = str(prod.get("form_factor") or "in_ear")
    warnings: list[str] = [
        "Desktop live firmware flashing has not yet been tested on real hardware with a live cloud update.",
        "Stop all music playback and phone calls before upgrading.",
    ]

    bat_ok, bat_reason = validate_battery_preflight(battery, device_type=dt, form_factor=ff) if battery is not None else (True, "")

    if chip == "JL":
        from jl_rcsp import SpaceBuds

        caps = SpaceBuds.get_ota_capabilities(target_info, device_type=dt)
        if caps["double_backup"] is False:
            warnings.append("Single-backup flash detected: use the official oraimo sound phone app.")
        return {
            "ota_safe": bool(caps["ota_safe"]),
            "cancel_allowed": bool(caps["cancel_allowed"]),
            "double_backup": caps["double_backup"],
            "need_bootloader": caps["need_bootloader"],
            "mandatory_upgrade": caps["mandatory_upgrade"],
            "block_reason": caps["block_reason"],
            "battery_ok": bat_ok,
            "battery_reason": bat_reason,
            "live_verified": False,
            "warnings": warnings,
        }

    if chip == "BT":
        return {
            "ota_safe": True,
            "cancel_allowed": True,
            "double_backup": None,
            "need_bootloader": None,
            "mandatory_upgrade": False,
            "block_reason": None,
            "battery_ok": bat_ok,
            "battery_reason": bat_reason,
            "live_verified": False,
            "warnings": warnings,
        }

    return {
        "ota_safe": False,
        "cancel_allowed": False,
        "double_backup": None,
        "need_bootloader": None,
        "mandatory_upgrade": False,
        "block_reason": f"Unsupported chip family for OTA: {chip or 'unknown'}",
        "battery_ok": bat_ok,
        "battery_reason": bat_reason,
        "live_verified": False,
        "warnings": warnings,
    }


def parse_version_tuple(ver: str) -> tuple[int, ...]:
    """Parse version like `v1.2.3`, `V0.0.8`, `1.2.3.4` into comparable integer tuple."""
    if not ver:
        return ()
    cleaned = re.sub(r"[^0-9.]", "", ver.strip())
    if not cleaned:
        return ()
    parts = [p for p in cleaned.split(".") if p != ""]
    out: list[int] = []
    for p in parts[:4]:
        try:
            out.append(int(p))
        except ValueError:
            return ()
    return tuple(out)


def compare_versions(local_ver: str, remote_ver: str) -> bool:
    """Return True strictly when both versions are valid and `remote_ver > local_ver`.

    Unlike an earlier bug that returned True when `local_ver` was empty, unknown
    local versions are NEVER treated as upgradable (`other.r.k` returns False!).
    """
    lv = parse_version_tuple(local_ver)
    rv = parse_version_tuple(remote_ver)
    if not lv or not rv:
        return False
    n = max(len(lv), len(rv))
    lv_pad = lv + (0,) * (n - len(lv))
    rv_pad = rv + (0,) * (n - len(rv))
    return rv_pad > lv_pad


def _http_post_json(url: str, data: dict[str, Any] | None = None, timeout: float = 8.0) -> dict[str, Any]:
    body = urllib.parse.urlencode(data or {}).encode("utf-8") if data else b""
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def _http_get_bytes(url: str, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _validate_firmware_download_url(url: str, chip: str) -> tuple[bool, str]:
    ok, err = validate_ota_url(url)
    if not ok:
        return False, err
    return validate_firmware_extension(url, chip)


class _FirmwareRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every redirect target BEFORE urllib connects to it."""

    def __init__(self, chip: str) -> None:
        super().__init__()
        self.chip = chip

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        ok, err = _validate_firmware_download_url(target, self.chip)
        if not ok:
            raise urllib.error.URLError(f"Blocked firmware redirect: {err}")
        return super().redirect_request(req, fp, code, msg, headers, target)


def _download_verified_firmware(
    url: str,
    chip: str,
    timeout: float = 30.0,
    audit_cb: Callable[[str, dict[str, Any]], None] | None = None,
) -> tuple[bytes, str]:
    """Download firmware with HTTPS host allowlist, extension check, Content-Length check, and SHA-256."""
    ok, err = _validate_firmware_download_url(url, chip)
    if not ok:
        raise RuntimeError(err)

    t0 = time.monotonic()
    if audit_cb:
        audit_cb("download_start", {"url": url, "chip": chip, "timeout_s": timeout})

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_FirmwareRedirectHandler(chip))
    try:
        with opener.open(req, timeout=timeout) as resp:
            # Re-check the final URL after any redirects as defense in depth.
            final_url = resp.geturl()
            ok, err = _validate_firmware_download_url(final_url, chip)
            if not ok:
                raise RuntimeError(f"Redirect blocked: {err}")

            cl_hdr = resp.headers.get("Content-Length")
            expected_len: int | None = None
            if cl_hdr is not None:
                cl_text = str(cl_hdr).strip()
                if not cl_text or not cl_text.isascii() or not cl_text.isdigit():
                    raise RuntimeError(f"Invalid firmware Content-Length header: {cl_hdr!r}")
                expected_len = int(cl_text)
                if expected_len > MAX_FIRMWARE_BYTES:
                    raise RuntimeError(f"Firmware image exceeds safety cap ({MAX_FIRMWARE_BYTES // (1024 * 1024)} MB)")

            if audit_cb:
                audit_cb("download_response", {
                    "http_status": getattr(resp, "status", None) or (resp.getcode() if hasattr(resp, "getcode") else None),
                    "final_url": final_url,
                    "content_length": expected_len,
                    "content_type": resp.headers.get("Content-Type"),
                    "etag": resp.headers.get("ETag"),
                    "last_modified": resp.headers.get("Last-Modified"),
                })

            data = resp.read(MAX_FIRMWARE_BYTES + 1)
    except Exception as exc:
        if audit_cb:
            audit_cb("download_error", {
                "error_type": type(exc).__name__,
                "error": str(exc),
                "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
            })
        raise

    if len(data) > MAX_FIRMWARE_BYTES:
        raise RuntimeError(f"Firmware image exceeds safety cap ({MAX_FIRMWARE_BYTES // (1024 * 1024)} MB)")
    if len(data) < MIN_FIRMWARE_BYTES:
        raise RuntimeError(f"Downloaded firmware image is too small or empty ({len(data)} bytes)")
    if expected_len is not None and len(data) != expected_len:
        raise RuntimeError(
            f"Firmware download length mismatch: received {len(data)} bytes, server promised {expected_len} bytes"
        )

    sha256 = hashlib.sha256(data).hexdigest()
    if audit_cb:
        audit_cb("download_complete", {
            "bytes": len(data),
            "sha256": sha256,
            "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08X}",
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 1),
        })
    return data, sha256


def check_firmware(ota_tn: str, current_version: str = "", lang: str = "en") -> dict[str, Any]:
    """
    Query the official oraimo OTA cloud for `ota_tn` and compare against `current_version`.

    Never fabricates updates: returns actual server response (`has_update=False` when
    `ota_param` is null/empty, current version is unknown, or remote <= local version).
    """
    tn = (ota_tn or "").strip()
    now = time.time()
    result: dict[str, Any] = {
        "ok": False,
        "ota_tn": tn,
        "current_version": current_version or "",
        "latest_version": "",
        "has_update": False,
        "file_link": "",
        "release_notes": "",
        "ota_count": 0,
        "cloud_id": None,
        "checked_at": now,
        "error": None,
    }
    if not tn:
        result["error"] = "Missing product OTA type number"
        return result

    url = f"{API_BASE}/api.php?mod=server::ota2_detail_by_tn&tn={urllib.parse.quote(tn)}"
    try:
        payload = _http_post_json(url, timeout=8.0)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError) as exc:
        result["error"] = f"Cloud check failed: {exc}"
        return result

    if not isinstance(payload, dict):
        result["error"] = "Cloud check failed: unexpected response format"
        return result

    result["ok"] = True
    data = payload.get("data")
    if isinstance(data, dict):
        result["cloud_id"] = data.get("id")
        ota_list = data.get("ota_param") or []
        if isinstance(ota_list, list) and ota_list:
            items = [item for item in ota_list if isinstance(item, dict)]
            result["ota_count"] = len(items)
            versioned: list[tuple[tuple[int, ...], str, dict]] = []
            for item in items:
                raw_ver = item.get("version")
                raw_link = item.get("file_link")
                if isinstance(raw_ver, str):
                    ver_text = raw_ver.strip()
                elif isinstance(raw_ver, (int, float)) and not isinstance(raw_ver, bool):
                    ver_text = str(raw_ver).strip()
                else:
                    ver_text = ""
                link_text = raw_link.strip() if isinstance(raw_link, str) else ""
                parsed_ver = parse_version_tuple(ver_text)
                if not parsed_ver:
                    # A dict entry that carries a version or link but cannot be
                    # parsed means the cloud response is malformed. Fail closed
                    # instead of silently falling back to an older release.
                    if (
                        ver_text
                        or link_text
                        or raw_ver not in (None, "")
                        or raw_link not in (None, "")
                    ):
                        result["ok"] = False
                        result["error"] = "Cloud check failed: malformed firmware entry in cloud response"
                        return result
                    continue
                versioned.append((parsed_ver, ver_text, item))

            if versioned:
                # Never fall back to an older valid entry when the cloud's newest
                # entry is malformed: that could flash stale firmware and report
                # the wrong "latest" version.
                max_ver = max(cand[0] for cand in versioned)
                chosen: tuple[str, str, dict] | None = None
                for _, ver_text, item in versioned:
                    raw_link = item.get("file_link")
                    link = raw_link.strip() if isinstance(raw_link, str) else ""
                    if not link:
                        continue
                    if parse_version_tuple(ver_text) == max_ver:
                        chosen = (ver_text, link, item)
                        break
                if chosen is None:
                    result["ok"] = False
                    result["error"] = (
                        "Cloud check failed: latest firmware entry is missing a valid download link"
                    )
                    return result
                ver_text, link, best = chosen
                ver = ver_text
                if ver and not ver.lower().startswith("v"):
                    ver = f"v{ver}"
                result["latest_version"] = ver
                result["file_link"] = link
                notes_key = {"fr": "fr_content", "ar": "ara_content", "zh": "cn_content"}.get(lang, "en_content")
                result["release_notes"] = (
                    str(best.get(notes_key) or best.get("en_content") or "").strip()
                )
                if result["file_link"] and current_version and compare_versions(current_version, ver):
                    result["has_update"] = True
    return result


def get_pag_manifest(force_refresh: bool = False) -> dict[str, Any]:
    """Load live `pag_flies_status.json`, caching in `.cache/pag/` for 24h."""
    PAG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = PAG_CACHE_DIR / "pag_flies_status.json"
    if not force_refresh and cached.exists():
        age = time.time() - cached.stat().st_mtime
        if age < 86400:
            try:
                return json.loads(cached.read_text(encoding="utf-8"))
            except Exception:
                pass
    try:
        raw = _http_get_bytes(PAG_MANIFEST_URL, timeout=8.0)
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict) and data:
            cached.write_bytes(raw)
            return data
    except Exception:
        pass
    for fallback in _FALLBACK_MANIFEST_CANDIDATES:
        if fallback.exists():
            try:
                return json.loads(fallback.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {}


def get_pag_file(filename: str) -> bytes | None:
    """Return raw `.pag` animation bytes from local cache or `audio.oraimo.com`."""
    name = Path(filename).name
    if not _SAFE_PAG_RE.match(name):
        return None
    PAG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = PAG_CACHE_DIR / name
    if cached.exists() and cached.stat().st_size > 128:
        return cached.read_bytes()
    url = f"{PAG_FILES_URL}/{urllib.parse.quote(name)}"
    try:
        data = _http_get_bytes(url, timeout=15.0)
        if data and len(data) > 128:
            cached.write_bytes(data)
            return data
    except Exception:
        return None
    return None


_SAFE_AUDIT_ID_RE = re.compile(r"^ota_audit_[A-Za-z0-9_.-]{1,120}\.json$")
_MAC_ADDR_RE = re.compile(r"\b([0-9A-Fa-f]{2}:[0-9A-Fa-f]{2}:[0-9A-Fa-f]{2}):[0-9A-Fa-f]{2}:[0-9A-Fa-f]{2}:[0-9A-Fa-f]{2}\b")
_BULK_OTA_OPCODES = frozenset({"0xE5", "0xA2"})
MAX_AUDIT_EVENTS = 10000
MAX_AUDIT_FILES = 30


def _redact_text(text: str) -> str:
    """Redact personal host paths and lower half of MAC addresses before saving audit logs."""
    out = _MAC_ADDR_RE.sub(r"\1:XX:XX:XX", text)
    try:
        home = str(Path.home())
        if home and len(home) > 2:
            out = out.replace(home, "<USER_HOME>")
            out = out.replace(home.replace("\\", "/"), "<USER_HOME>")
    except Exception:  # noqa: BLE001
        pass
    return out


def _redact_value(val: Any) -> Any:
    """Recursively sanitize dicts/lists/strings for shareable GitHub issue audit logs."""
    if isinstance(val, bytes):
        return {
            "__bytes_len__": len(val),
            "hex": val[:256].hex(" ").upper() + (" …" if len(val) > 256 else ""),
            "crc32": f"{zlib.crc32(val) & 0xFFFFFFFF:08X}",
        }
    if isinstance(val, str):
        return _redact_text(val)
    if isinstance(val, dict):
        return {str(k): _redact_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_redact_value(v) for v in val]
    return val


def _safe_audit_path(log_id: str) -> Path | None:
    """Return resolved path inside `OTA_AUDIT_DIR` for a valid audit log id, else None."""
    name = str(log_id or "").strip()
    if not _SAFE_AUDIT_ID_RE.match(name) or "/" in name or "\\" in name or ".." in name:
        return None
    try:
        base = OTA_AUDIT_DIR.resolve()
        candidate = (base / name).resolve()
        if candidate.parent != base:
            return None
        return candidate
    except OSError:
        return None


class OtaAuditLogger:
    """Structured high-verbosity audit log for firmware update diagnostics.

    Captures environment metadata, sanitized TargetInfo, preflight checks, cloud
    metadata, download integrity, progress events, errors/tracebacks, and (when
    ``verbose=True``) every live RCSP / AB Mate protocol frame during the update
    so users can attach the exported JSON directly to a GitHub issue.
    """

    def __init__(
        self,
        *,
        ota_tn: str,
        chip: str,
        device_type: int | None,
        form_factor: str,
        current_version: str,
        verbose: bool,
        audit_dir: Path | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._dir = Path(audit_dir) if audit_dir is not None else OTA_AUDIT_DIR
        self._t0 = time.monotonic()
        self.verbose = bool(verbose)
        self.closed = False
        self._attached = False
        self._truncated_frames = 0
        self._events_since_flush = 0
        now = datetime.datetime.now(datetime.timezone.utc)
        stamp = now.strftime("%Y%m%d_%H%M%S")
        safe_tn = re.sub(r"[^A-Za-z0-9_-]", "_", str(ota_tn or "dev"))[:24] or "dev"
        short_id = uuid.uuid4().hex[:8]
        self.log_id = f"ota_audit_{stamp}_{safe_tn}_{short_id}.json"
        self.path = self._dir / self.log_id
        self.doc: dict[str, Any] = {
            "schema_version": 1,
            "log_id": self.log_id,
            "mode": "high_verbosity" if self.verbose else "standard",
            "experimental_notice": (
                "Live desktop firmware flashing is EXPERIMENTAL and has not been "
                "verified on real hardware with a published cloud update."
            ),
            "created_utc": now.isoformat(timespec="milliseconds"),
            "finished_utc": None,
            "duration_ms": None,
            "app": {
                "name": "Oraimo Sound Desktop (OSD)",
                "version": APP_VERSION,
                "apk_compat_version": APK_COMPAT_VERSION,
                "issues_url": GITHUB_ISSUES_NEW_URL,
            },
            "environment": {
                "os": platform.system(),
                "os_release": platform.release(),
                "os_version": platform.version(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "device": {
                "ota_tn": str(ota_tn or ""),
                "chip": str(chip or ""),
                "device_type": device_type,
                "form_factor": str(form_factor or ""),
                "current_version": str(current_version or ""),
            },
            "preflight": {},
            "cloud": {},
            "download": {},
            "outcome": None,
            "event_count": 0,
            "truncated_frame_events": 0,
            "events": [],
        }
        self._flush_locked()

    def _rel_ms(self) -> float:
        return round((time.monotonic() - self._t0) * 1000.0, 2)

    def _utc_now(self) -> str:
        return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")

    def event_count(self) -> int:
        with self._lock:
            return int(self.doc["event_count"])

    def record(self, kind: str, data: dict[str, Any] | None = None, *, flush: bool = False) -> None:
        with self._lock:
            if self.closed:
                return
            ev = {
                "seq": self.doc["event_count"] + 1,
                "utc": self._utc_now(),
                "t_ms": self._rel_ms(),
                "kind": str(kind),
                "data": _redact_value(data or {}),
            }
            if len(self.doc["events"]) < MAX_AUDIT_EVENTS:
                self.doc["events"].append(ev)
            else:
                # Preserve non-frame lifecycle/error events even after the cap.
                if kind != "frame":
                    self.doc["events"].append(ev)
                else:
                    self._truncated_frames += 1
                    self.doc["truncated_frame_events"] = self._truncated_frames
            self.doc["event_count"] += 1
            self._events_since_flush += 1
            if flush or self._events_since_flush >= 25:
                self._flush_locked()

    def set_section(self, name: str, payload: dict[str, Any]) -> None:
        with self._lock:
            if self.closed:
                return
            self.doc[name] = _redact_value(payload)
            self._flush_locked()

    def on_packet(self, entry: dict[str, Any], raw_data: bytes) -> None:
        """Listener wired to `studio.PACKET_LOG` during high-verbosity OTA runs."""
        if not self.verbose:
            return
        opcode = str(entry.get("opcode", ""))
        length = len(raw_data)
        if opcode in _BULK_OTA_OPCODES and length > 80:
            hex_repr = (
                raw_data[:48].hex(" ").upper()
                + f" … ({length - 64} bytes omitted) … "
                + raw_data[-16:].hex(" ").upper()
            )
        else:
            max_bytes = 512 if self.verbose else 64
            hex_repr = raw_data[:max_bytes].hex(" ").upper() + (" …" if length > max_bytes else "")
        frame = {
            "pkt_id": entry.get("id"),
            "chip": entry.get("chip"),
            "dir": entry.get("dir"),
            "opcode": opcode,
            "name": entry.get("name"),
            "flags": entry.get("flags"),
            "len": length,
            "crc32": f"{zlib.crc32(raw_data) & 0xFFFFFFFF:08X}",
            "sha256_prefix": hashlib.sha256(raw_data).hexdigest()[:16],
            "hex": hex_repr,
            "note": entry.get("note", ""),
        }
        self.record("frame", frame, flush=False)

    def attach_packet_log(self) -> None:
        if not self.verbose or self._attached:
            return
        try:
            import studio

            studio.PACKET_LOG.add_listener(self.on_packet)
            self._attached = True
            self.record("packet_log_attached", {"verbose": True}, flush=True)
        except Exception as exc:  # noqa: BLE001
            self.record("packet_log_attach_error", {"error": str(exc)}, flush=True)

    def detach_packet_log(self) -> None:
        if not self._attached:
            return
        self._attached = False
        try:
            import studio

            studio.PACKET_LOG.remove_listener(self.on_packet)
        except Exception:  # noqa: BLE001
            pass

    def finish(self, outcome: dict[str, Any]) -> None:
        self.detach_packet_log()
        with self._lock:
            if self.closed:
                return
            self.doc["finished_utc"] = self._utc_now()
            self.doc["duration_ms"] = self._rel_ms()
            self.doc["outcome"] = _redact_value(outcome)
            self._flush_locked()
            self.closed = True
        self._prune_old_logs()

    def _flush_locked(self) -> None:
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            payload = json.dumps(self.doc, indent=2, ensure_ascii=False).encode("utf-8")
            tmp.write_bytes(payload)
            os.replace(tmp, self.path)
            self._events_since_flush = 0
        except OSError as exc:
            sys.stderr.write(f"  OTA audit log write warning: {type(exc).__name__}: {exc}\n")

    def _prune_old_logs(self) -> None:
        try:
            files = sorted(
                (p for p in self._dir.glob("ota_audit_*.json") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for stale in files[MAX_AUDIT_FILES:]:
                try:
                    stale.unlink()
                except OSError:
                    pass
        except OSError:
            pass


class OtaJobManager:
    """Coordinates firmware preflight checks, verified download, and background flashing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._starting = False
        self._audit: OtaAuditLogger | None = None
        self._status: dict[str, Any] = {
            "active": False,
            "phase": "idle",
            "progress": 0,
            "message": "",
            "target_version": "",
            "cancel_allowed": False,
            "sha256": "",
            "error": None,
            "audit_enabled": False,
            "audit_log_id": "",
            "audit_event_count": 0,
            "audit_download_url": "",
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            snap = dict(self._status)
            audit = self._audit
        if audit is not None:
            snap["audit_event_count"] = audit.event_count()
        return snap

    def list_audit_logs(self, limit: int = 20) -> list[dict[str, Any]]:
        if limit <= 0 or not OTA_AUDIT_DIR.exists():
            return []
        try:
            files = sorted(
                (p for p in OTA_AUDIT_DIR.glob("ota_audit_*.json") if _SAFE_AUDIT_ID_RE.match(p.name)),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:limit]
        except OSError:
            return []
        out: list[dict[str, Any]] = []
        for path in files:
            try:
                st = path.stat()
                out.append({
                    "id": path.name,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                    "download_url": f"/api/firmware/audit-log?id={urllib.parse.quote(path.name)}",
                })
            except OSError:
                continue
        return out

    def get_audit_log_bytes(self, log_id: str | None = None) -> tuple[str, bytes] | None:
        if log_id:
            target = _safe_audit_path(log_id)
            if target is None or not target.is_file():
                return None
        else:
            with self._lock:
                cur_id = self._status.get("audit_log_id") or ""
            target = _safe_audit_path(cur_id) if cur_id else None
            if target is None or not target.is_file():
                logs = self.list_audit_logs(limit=1)
                if not logs:
                    return None
                target = _safe_audit_path(logs[0]["id"])
                if target is None or not target.is_file():
                    return None
        try:
            return target.name, target.read_bytes()
        except OSError:
            return None

    def busy(self) -> bool:
        """True while a start is in preflight or an OTA job is active."""
        with self._lock:
            return bool(self._starting or self._status["active"])

    def _set(self, **kw: Any) -> None:
        with self._lock:
            self._status.update(kw)

    def start_update(
        self,
        *,
        dev_getter: Callable[[], Any],
        pause_poll_cb: Callable[[bool], None],
        ota_tn: str,
        current_version: str,
        battery: dict[str, Any],
        form_factor: str,
        chip: str = "JL",
        device_type: int | None = None,
        target_info: dict[str, Any] | None = None,
        confirmed: bool = False,
        debug_audit: bool = False,
    ) -> dict[str, Any]:
        if confirmed is not True:
            return {
                "ok": False,
                "error": "Explicit user confirmation is required before flashing firmware",
            }

        chip = str(chip or "").strip().upper()
        debug_audit = bool(debug_audit)

        with self._lock:
            if self._status["active"] or self._starting:
                return {"ok": False, "error": "Firmware update is already running"}
            self._starting = True

        started = False
        paused = False
        audit: OtaAuditLogger | None = None
        if debug_audit:
            audit = OtaAuditLogger(
                ota_tn=ota_tn,
                chip=chip,
                device_type=device_type,
                form_factor=form_factor,
                current_version=current_version,
                verbose=True,
            )
            audit.record("job_requested", {
                "confirmed": True,
                "debug_audit": True,
                "battery": battery,
                "target_info": target_info,
            }, flush=True)
            audit_url = f"/api/firmware/audit-log?id={urllib.parse.quote(audit.log_id)}"
            with self._lock:
                self._audit = audit
                self._status.update(
                    audit_enabled=True,
                    audit_log_id=audit.log_id,
                    audit_event_count=audit.event_count(),
                    audit_download_url=audit_url,
                )
        else:
            audit_url = ""
            with self._lock:
                self._audit = None
                self._status.update(
                    audit_enabled=False,
                    audit_log_id="",
                    audit_event_count=0,
                    audit_download_url="",
                )

        def _audit_fail(msg: str, stage: str) -> dict[str, Any]:
            if audit is not None:
                audit.record("preflight_failed", {"stage": stage, "error": msg}, flush=True)
                audit.finish({"phase": "preflight_error", "stage": stage, "error": msg})
                return {
                    "ok": False,
                    "error": msg,
                    "audit_enabled": True,
                    "audit_log_id": audit.log_id,
                    "audit_event_count": audit.event_count(),
                    "audit_download_url": audit_url,
                }
            return {"ok": False, "error": msg}

        def _resume_pause() -> None:
            nonlocal paused
            if paused:
                paused = False
                try:
                    pause_poll_cb(False)
                except Exception as exc:  # noqa: BLE001 - unpause must not mask the result
                    sys.stderr.write(f"  OTA resume callback error: {type(exc).__name__}: {exc}\n")

        try:
            # 1. Check live cloud link & version validity
            info = check_firmware(ota_tn, current_version=current_version)
            if audit is not None:
                audit.set_section("cloud", info)
                audit.record("cloud_checked", {
                    "ok": info.get("ok"),
                    "has_update": info.get("has_update"),
                    "latest_version": info.get("latest_version"),
                    "error": info.get("error"),
                })
            if not info.get("ok"):
                return _audit_fail(info.get("error") or "Cloud check failed", "cloud_check")
            if not info.get("has_update") or not info.get("file_link"):
                return _audit_fail("No available update for this device", "cloud_check")

            file_link = info["file_link"]
            target_ver = info["latest_version"]

            # 2. Strict URL host & chip extension verification
            ok, err = validate_ota_url(file_link)
            if not ok:
                return _audit_fail(err, "url_validation")
            ok, err = validate_firmware_extension(file_link, chip)
            if not ok:
                return _audit_fail(err, "extension_validation")

            # 3. Strict battery & TWS preflight check (> 20%, matching APK)
            ok, err = validate_battery_preflight(battery, device_type=device_type, form_factor=form_factor)
            if not ok:
                return _audit_fail(err, "battery_preflight")

            # 4. Chip/device safety check (hard-blocks single-backup JieLi devices!)
            safety = evaluate_ota_safety(
                {"chip": chip, "device_type": device_type, "form_factor": form_factor},
                target_info=target_info,
                battery=battery,
            )
            if audit is not None:
                audit.set_section("preflight", {
                    "battery": battery,
                    "safety": safety,
                    "url_validated": True,
                    "extension_validated": True,
                })
                audit.record("preflight_safety", safety, flush=True)
            if not safety["ota_safe"]:
                return _audit_fail(
                    safety["block_reason"] or "Firmware flashing blocked for device safety",
                    "safety_gate",
                )

            cancel_allowed = bool(safety["cancel_allowed"])
            self._cancel.clear()

            # Pause device polling BEFORE advertising the job / starting the worker.
            # If this fails, no OTA opcode has been sent yet.
            try:
                pause_poll_cb(True)
                paused = True
                if audit is not None:
                    audit.record("polling_paused", {"paused": True}, flush=True)
            except Exception as exc:  # noqa: BLE001 - fail closed
                return _audit_fail(
                    f"Could not pause device access for firmware update: {exc}",
                    "pause_poll",
                )

            with self._lock:
                self._status.update(
                    active=True,
                    phase="downloading",
                    progress=2,
                    message=f"Downloading and verifying firmware {target_ver}...",
                    target_version=target_ver,
                    cancel_allowed=cancel_allowed,
                    sha256="",
                    error=None,
                )

            def _worker() -> None:
                outcome: dict[str, Any] = {
                    "phase": "error",
                    "message": "Firmware update worker aborted unexpectedly",
                    "error": "Firmware update worker aborted unexpectedly",
                }
                try:
                    if self._cancel.is_set():
                        msg = "OTA cancelled before flashing"
                        outcome = {"phase": "error", "progress": 0, "message": msg, "error": msg}
                        if audit is not None:
                            audit.record("cancelled_before_download", {"message": msg}, flush=True)
                    else:
                        OTA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                        raw_fname = Path(urllib.parse.urlparse(file_link).path).name
                        if _safe_firmware_cache_name(raw_fname):
                            fname = raw_fname
                        else:
                            safe_tn = re.sub(r"[^A-Za-z0-9_-]", "_", ota_tn)[:48] or "firmware"
                            safe_ver = re.sub(r"[^A-Za-z0-9._-]", "_", target_ver)[:48].strip(".") or "update"
                            fname = f"{safe_tn}_{safe_ver}.bin"
                        cache_path = OTA_CACHE_DIR / fname

                        def _dl_audit(kind: str, payload: dict[str, Any]) -> None:
                            if audit is None:
                                return
                            if kind == "download_complete":
                                audit.set_section("download", payload)
                            audit.record(kind, payload, flush=True)

                        if audit is not None:
                            fw_bytes, sha256 = _download_verified_firmware(
                                file_link, chip=chip, timeout=30.0, audit_cb=_dl_audit
                            )
                        else:
                            fw_bytes, sha256 = _download_verified_firmware(
                                file_link, chip=chip, timeout=30.0
                            )
                        tmp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
                        try:
                            tmp_path.write_bytes(fw_bytes)
                            os.replace(tmp_path, cache_path)
                        finally:
                            try:
                                if tmp_path.exists():
                                    tmp_path.unlink()
                            except OSError:
                                pass

                        if self._cancel.is_set():
                            msg = "OTA cancelled before flashing"
                            outcome = {"phase": "error", "progress": 0, "message": msg, "error": msg}
                            if audit is not None:
                                audit.record("cancelled_before_flash", {"message": msg}, flush=True)
                        else:
                            self._set(
                                phase="flashing",
                                progress=6,
                                sha256=sha256,
                                message=f"Verified {len(fw_bytes) // 1024} KB (SHA-256 {sha256[:12]}…). Starting transfer...",
                            )
                            dev = dev_getter()
                            if dev is None:
                                raise RuntimeError("Device disconnected before flashing started")

                            if audit is not None:
                                audit.attach_packet_log()
                                audit.record("flash_start", {
                                    "chip": chip,
                                    "target_version": target_ver,
                                    "firmware_bytes": len(fw_bytes),
                                    "sha256": sha256,
                                    "cancel_allowed": cancel_allowed,
                                }, flush=True)

                            def _on_prog(pct: int, msg: str) -> None:
                                self._set(progress=int(pct), message=msg)
                                if audit is not None:
                                    audit.record("progress", {"pct": int(pct), "msg": msg})

                            if chip == "JL":
                                ok_run, msg = dev.run_ota(
                                    fw_bytes,
                                    progress_cb=_on_prog,
                                    cancel_flag=self._cancel,
                                    target_info=target_info,
                                    device_type=device_type,
                                    require_double_backup=True,
                                )
                            else:
                                ok_run, msg = dev.run_ota(
                                    fw_bytes,
                                    progress_cb=_on_prog,
                                    cancel_flag=self._cancel,
                                )

                            if ok_run:
                                outcome = {
                                    "phase": "done",
                                    "progress": 100,
                                    "message": msg,
                                    "error": None,
                                }
                            else:
                                outcome = {"phase": "error", "message": msg, "error": msg}
                            if audit is not None:
                                audit.record("flash_finished", {
                                    "ok": bool(ok_run),
                                    "message": msg,
                                }, flush=True)
                except Exception as exc:  # noqa: BLE001 - report every worker failure via status
                    outcome = {"phase": "error", "message": str(exc), "error": str(exc)}
                    if audit is not None:
                        audit.record("worker_exception", {
                            "error_type": type(exc).__name__,
                            "error": str(exc),
                            "traceback": traceback.format_exc(),
                        }, flush=True)
                finally:
                    if audit is not None:
                        audit.detach_packet_log()
                # Unpause (and wait for the callback to finish) BEFORE marking the
                # job inactive. That keeps `busy()` true until device polling is
                # actually released, so a stale unpause can never race a new job.
                try:
                    pause_poll_cb(False)
                    if audit is not None:
                        audit.record("polling_resumed", {"paused": False}, flush=True)
                except Exception as exc:  # noqa: BLE001
                    sys.stderr.write(f"  OTA resume callback error: {type(exc).__name__}: {exc}\n")
                    if audit is not None:
                        audit.record("polling_resume_error", {"error": str(exc)}, flush=True)
                if audit is not None:
                    audit.finish(outcome)
                with self._lock:
                    final = {
                        "active": False,
                        "cancel_allowed": False,
                        "phase": outcome.get("phase", "error"),
                        "message": outcome.get("message", ""),
                        "error": outcome.get("error"),
                    }
                    if "progress" in outcome:
                        final["progress"] = outcome["progress"]
                    if audit is not None:
                        final["audit_event_count"] = audit.event_count()
                    self._status.update(final)

            try:
                t = threading.Thread(target=_worker, name="ota-worker", daemon=True)
                self._thread = t
                t.start()
            except Exception as exc:
                with self._lock:
                    self._status.update(
                        active=False,
                        phase="error",
                        message=str(exc),
                        cancel_allowed=False,
                        error=str(exc),
                    )
                    self._thread = None
                _resume_pause()
                return _audit_fail(f"Could not start firmware update worker: {exc}", "thread_start")
            started = True
            resp: dict[str, Any] = {
                "ok": True,
                "target_version": target_ver,
                "file_link": file_link,
                "cancel_allowed": cancel_allowed,
                "audit_enabled": bool(audit is not None),
            }
            if audit is not None:
                resp["audit_log_id"] = audit.log_id
                resp["audit_event_count"] = audit.event_count()
                resp["audit_download_url"] = audit_url
            return resp
        finally:
            if not started:
                # Resume polling while still busy (`_starting` true), so a new
                # update can never start before the old pause is released.
                _resume_pause()
            with self._lock:
                self._starting = False

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            if not self._status["active"]:
                return {"ok": True, "cancelled": False}
            audit = self._audit
            if not self._status.get("cancel_allowed"):
                if audit is not None:
                    audit.record("cancel_blocked", {"reason": "no_cancel_phase"}, flush=True)
                return {
                    "ok": False,
                    "error": (
                        "Cancelling this firmware update is disabled to prevent bricking the device. "
                        "Keep your earbuds close until the update finishes."
                    ),
                }
            self._cancel.set()
        if audit is not None:
            audit.record("cancel_requested", {}, flush=True)
        return {"ok": True, "cancelled": True}
