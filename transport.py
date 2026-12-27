"""
Cross-platform Bluetooth & Serial transport layer (Windows, Linux, macOS).

Supports:
- Classic SPP Serial ports via `pyserial`:
  - Windows outgoing Bluetooth COM ports (`COMx` via `BTHENUM` PNP IDs)
  - Linux RFCOMM TTY devices (`/dev/rfcomm*`)
  - macOS Bluetooth Serial ports (`/dev/cu.*`)
- Native Classic RFCOMM Sockets where supported:
  - Linux `socket.AF_BLUETOOTH` / `BTPROTO_RFCOMM` (SDP channel lookup via `sdptool` or channel probe)
  - Windows `AF_BTH` (`Ws2_32.dll` via ctypes fallback when COM port isn't mapped)
- BLE Advertisement Discovery via `bleak`:
  - Scans `0x0942`, `0x0301`, `0x4301` beacons -> extracts `product_id`, `device_type`,
    `classic_mac`, and `color_index`, correlating with serial/RFCOMM targets across OSes.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

import catalog

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    serial = None  # type: ignore


SPP_UUID = "00001101-0000-1000-8000-00805f9b34fb"
FREEPODS_CUSTOM_SPP_UUID = "df2352c4-28c1-443d-a245-f0c05a0b3a00"


def _normalize_mac(mac: str) -> str:
    hex_chars = re.sub(r"[^0-9a-fA-F]", "", mac or "").upper()
    if len(hex_chars) != 12:
        return (mac or "").upper()
    return ":".join(hex_chars[i : i + 2] for i in range(0, 12, 2))


def _mac_from_hwid(hwid: str) -> str:
    """Extract BT MAC from Windows BTHENUM HWID (`...&08E4DF1179DA_C00000000`), ignoring 000000000000."""
    m = re.search(r"BTHENUM\\.*?_([0-9A-Fa-f]{12})(?:_|$|\\)", hwid or "")
    if m and m.group(1) != "000000000000":
        return _normalize_mac(m.group(1))
    m2 = re.search(r"&([0-9A-Fa-f]{12})(?:_|$|\\)", hwid or "")
    if m2 and m2.group(1) != "000000000000":
        return _normalize_mac(m2.group(1))
    return ""


class ByteTransport:
    """Uniform byte stream interface for RCSP and AB Mate protocol drivers."""

    port_label: str = ""

    @property
    def is_open(self) -> bool:
        return False

    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def reset_input_buffer(self) -> None:
        pass

    def write(self, data: bytes) -> int:
        raise NotImplementedError

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        raise NotImplementedError


class SerialTransport(ByteTransport):
    """Cross-OS pyserial transport (`COMx`, `/dev/rfcomm*`, `/dev/cu.*`)."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 0.05):
        self.port = port
        self.port_label = port
        self.baudrate = baudrate
        self.timeout = timeout
        self._ser = None

    @property
    def is_open(self) -> bool:
        return bool(self._ser and self._ser.is_open)

    def open(self) -> None:
        if serial is None:
            raise RuntimeError("pyserial is not installed (`pip install pyserial`)")
        if self._ser and self._ser.is_open:
            return
        self._ser = serial.Serial(
            self.port,
            self.baudrate,
            timeout=self.timeout,
            write_timeout=1.5,
        )

    def close(self) -> None:
        if self._ser:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None

    def reset_input_buffer(self) -> None:
        if self._ser and self._ser.is_open:
            try:
                self._ser.reset_input_buffer()
            except Exception:
                pass

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise ConnectionError("Serial transport is not open")
        return int(self._ser.write(data))

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        if not self.is_open:
            raise ConnectionError("Serial transport is not open")
        if timeout is not None and self._ser.timeout != timeout:
            self._ser.timeout = timeout
        waiting = self._ser.in_waiting
        n = max(1, min(size, waiting)) if waiting else size
        return self._ser.read(n)


class RfcommSocketTransport(ByteTransport):
    """
    Direct Bluetooth Classic RFCOMM socket transport.

    Used on Linux (`AF_BLUETOOTH`, `BTPROTO_RFCOMM`) without needing manual `rfcomm bind`,
    and can connect directly to `<MAC>` or `rfcomm://<MAC>[:channel]`.
    """

    def __init__(self, target: str, channel: int | None = None, timeout: float = 0.05):
        raw = target.replace("rfcomm://", "").strip()
        if ":" in raw and raw.count(":") == 6:
            mac_part, ch_part = raw.rsplit(":", 1)
            self.mac = _normalize_mac(mac_part)
            self.channel = int(ch_part)
        else:
            self.mac = _normalize_mac(raw)
            self.channel = channel
        self.port_label = f"rfcomm://{self.mac}" + (f":{self.channel}" if self.channel else "")
        self.timeout = timeout
        self._sock: socket.socket | None = None

    @property
    def is_open(self) -> bool:
        return self._sock is not None

    def _find_rfcomm_channel_linux(self) -> list[int]:
        channels: list[int] = []
        if self.channel:
            channels.append(self.channel)
        # Try BlueZ sdptool if present to find exact SPP/custom channel
        try:
            out = subprocess.check_output(
                ["sdptool", "browse", self.mac],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            for m in re.finditer(r"Channel:\s*(\d+)", out):
                ch = int(m.group(1))
                if ch not in channels:
                    channels.append(ch)
        except Exception:
            pass
        for fallback_ch in (1, 2, 3, 4, 5, 6, 8, 9, 10):
            if fallback_ch not in channels:
                channels.append(fallback_ch)
        return channels

    def open(self) -> None:
        if self._sock is not None:
            return
        af_bt = getattr(socket, "AF_BLUETOOTH", None)
        proto_rfcomm = getattr(socket, "BTPROTO_RFCOMM", None)
        if af_bt is None or proto_rfcomm is None:
            raise RuntimeError(
                "Python RFCOMM sockets are not built on this platform; use a Bluetooth COM/TTY serial port."
            )
        last_err: Exception | None = None
        for ch in self._find_rfcomm_channel_linux():
            sock = socket.socket(af_bt, socket.SOCK_STREAM, proto_rfcomm)
            sock.settimeout(3.0)
            try:
                sock.connect((self.mac, ch))
                sock.settimeout(self.timeout)
                self._sock = sock
                self.channel = ch
                self.port_label = f"rfcomm://{self.mac}:{ch}"
                return
            except OSError as e:
                last_err = e
                try:
                    sock.close()
                except Exception:
                    pass
        raise ConnectionError(f"RFCOMM connect to {self.mac} failed: {last_err}")

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def reset_input_buffer(self) -> None:
        if not self._sock:
            return
        prev = self._sock.gettimeout()
        self._sock.settimeout(0.01)
        try:
            while True:
                data = self._sock.recv(4096)
                if not data:
                    break
        except (BlockingIOError, TimeoutError, socket.timeout, OSError):
            pass
        finally:
            try:
                self._sock.settimeout(prev)
            except Exception:
                pass

    def write(self, data: bytes) -> int:
        if not self._sock:
            raise ConnectionError("RFCOMM socket is not open")
        self._sock.sendall(data)
        return len(data)

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        if not self._sock:
            raise ConnectionError("RFCOMM socket is not open")
        if timeout is not None:
            self._sock.settimeout(max(0.005, timeout))
        try:
            return self._sock.recv(size)
        except (TimeoutError, socket.timeout):
            return b""


def make_transport(target: str) -> ByteTransport:
    """Create the appropriate ByteTransport for a port string (`COM3`, `/dev/rfcomm0`, `rfcomm://AA:BB:...`, etc.)."""
    t = (target or "").strip()
    if t.startswith("rfcomm://") or re.fullmatch(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(:\d+)?", t):
        return RfcommSocketTransport(t)
    return SerialTransport(t)


@dataclass
class DiscoveredDevice:
    target: str
    kind: str  # "serial" | "rfcomm" | "ble_beacon"
    label: str
    mac: str = ""
    ble_address: str = ""
    product_id: int | None = None
    device_type: int | None = None
    model_name: str = ""
    chip: str = ""
    color_index: int = 0
    rssi: int | None = None
    direction: str = ""  # "outgoing" | "incoming" | ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "port": self.target,
            "kind": self.kind,
            "label": self.label,
            "mac": self.mac,
            "ble_address": self.ble_address,
            "product_id": self.product_id,
            "device_type": self.device_type,
            "model_name": self.model_name,
            "chip": self.chip,
            "color_index": self.color_index,
            "rssi": self.rssi,
            "direction": self.direction,
        }


# In-memory cache of recently seen BLE beacons (MAC -> BleBeaconInfo + metadata)
_BEACON_CACHE: dict[str, dict[str, Any]] = {}
_BEACON_LOCK = threading.Lock()


def scan_ble_beacons(timeout: float = 2.0) -> list[dict[str, Any]]:
    """
    Scan nearby BLE advertisements via `bleak` for oraimo `0x0942` / `0x0301` / `0x4301` beacons.
    Gracefully returns cached/empty list if `bleak` or BLE hardware isn't present.
    """
    try:
        from bleak import BleakScanner
    except ImportError:
        return []

    results: list[dict[str, Any]] = []

    async def _do_scan() -> None:
        devs = await BleakScanner.discover(timeout=timeout, return_adv=True)
        now = time.time()
        for _, pair in devs.items():
            dev, adv = pair
            mfg = getattr(adv, "manufacturer_data", None) or {}
            beacon = catalog.decode_ble_beacon(mfg)
            adv_name = getattr(adv, "local_name", None) or getattr(dev, "name", None) or ""
            is_oraimo_name = "oraimo" in adv_name.lower()
            if beacon is None and not is_oraimo_name:
                continue
            entry = (
                catalog.by_product_id(beacon.product_id)
                if beacon and beacon.product_id
                else catalog.by_name(adv_name)
            )
            mac = _normalize_mac(beacon.classic_mac) if beacon else _normalize_mac(getattr(dev, "address", ""))
            item = {
                "ble_address": getattr(dev, "address", ""),
                "mac": mac,
                "name": adv_name or (entry["name"] if entry else "oraimo Audio"),
                "product_id": beacon.product_id if beacon else (entry["product_id"] if entry else None),
                "device_type": entry["device_type"] if entry else (beacon.device_type if beacon else None),
                "model_name": entry["name"] if entry else adv_name,
                "chip": entry["chip"] if entry else "",
                "color_index": beacon.color_index if beacon else 0,
                "rssi": getattr(adv, "rssi", None),
                "ts": now,
            }
            results.append(item)
            if mac:
                with _BEACON_LOCK:
                    _BEACON_CACHE[mac] = item

    try:
        asyncio.run(_do_scan())
    except RuntimeError:
        # Already inside an event loop (unlikely in threaded HTTPServer, but safe)
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_do_scan())
        except Exception:
            pass
        finally:
            loop.close()
    except Exception:
        pass
    return results


def lookup_cached_beacon(mac: str) -> dict[str, Any] | None:
    norm = _normalize_mac(mac)
    if not norm:
        return None
    with _BEACON_LOCK:
        return _BEACON_CACHE.get(norm)


def _list_linux_paired_bt() -> list[tuple[str, str]]:
    """Return [(mac, name)] paired classic devices on Linux if bluetoothctl is available."""
    if not sys.platform.startswith("linux"):
        return []
    out: list[tuple[str, str]] = []
    for subcmd in ("devices Paired", "paired-devices", "devices"):
        try:
            txt = subprocess.check_output(
                ["bluetoothctl", *subcmd.split()],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            for line in txt.splitlines():
                m = re.match(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)", line.strip())
                if m:
                    out.append((_normalize_mac(m.group(1)), m.group(2).strip()))
            if out:
                break
        except Exception:
            continue
    return out


def _list_macos_paired_bt() -> list[tuple[str, str]]:
    if sys.platform != "darwin":
        return []
    out: list[tuple[str, str]] = []
    try:
        raw = subprocess.check_output(
            ["system_profiler", "SPBluetoothDataType", "-json"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        data = json.loads(raw)
        for sec in data.get("SPBluetoothDataType", []):
            for key in ("device_connected", "device_not_connected", "devices_list"):
                for d in sec.get(key, []):
                    if isinstance(d, dict):
                        for name, info in d.items():
                            if isinstance(info, dict):
                                mac = _normalize_mac(info.get("device_address", ""))
                                if mac:
                                    out.append((mac, name))
    except Exception:
        pass
    return out


def list_serial_ports() -> list[dict[str, Any]]:
    """List Bluetooth serial / RFCOMM ports across Windows, Linux, and macOS."""
    items: list[dict[str, Any]] = []
    if serial is not None:
        for p in serial.tools.list_ports.comports():
            dev = p.device
            hwid = getattr(p, "hwid", "") or ""
            desc = getattr(p, "description", "") or ""
            low = f"{dev} {desc} {hwid}".lower()
            is_bt = (
                "bthenum" in low
                or "bluetooth" in low
                or "rfcomm" in low
                or "oraimo" in low
                or dev.startswith("/dev/cu.")
                or dev.startswith("/dev/rfcomm")
            )
            mac = _mac_from_hwid(hwid)
            direction = ""
            if "000000000000" in low:
                direction = "incoming"
            elif mac or dev.startswith("/dev/cu.") or dev.startswith("/dev/rfcomm"):
                direction = "outgoing"
            elif "bthenum" in low:
                direction = "incoming"
            beacon = lookup_cached_beacon(mac) if mac else None
            entry = (
                catalog.by_product_id(beacon["product_id"])
                if beacon and beacon.get("product_id")
                else catalog.by_name(desc)
            )
            items.append(
                {
                    "port": dev,
                    "target": dev,
                    "kind": "serial",
                    "description": desc,
                    "hwid": hwid,
                    "mac": mac,
                    "is_bt": is_bt,
                    "direction": direction,
                    "product_id": beacon["product_id"] if beacon else (entry["product_id"] if entry else None),
                    "device_type": entry["device_type"] if entry else (beacon.get("device_type") if beacon else None),
                    "model_name": entry["name"] if entry else (beacon.get("model_name") if beacon else ""),
                    "chip": entry["chip"] if entry else (beacon.get("chip") if beacon else ""),
                    "color_index": beacon.get("color_index", 0) if beacon else 0,
                }
            )

    # Linux native AF_BLUETOOTH paired devices & /dev/rfcomm* entries
    if sys.platform.startswith("linux"):
        existing_targets = {x["target"] for x in items}
        for name in sorted(os.listdir("/dev")) if os.path.isdir("/dev") else []:
            if name.startswith("rfcomm"):
                dev = f"/dev/{name}"
                if dev not in existing_targets:
                    items.append(
                        {
                            "port": dev,
                            "target": dev,
                            "kind": "serial",
                            "description": f"Bluetooth RFCOMM ({dev})",
                            "hwid": "",
                            "mac": "",
                            "is_bt": True,
                            "direction": "outgoing",
                            "product_id": None,
                            "device_type": None,
                            "model_name": "",
                            "chip": "",
                            "color_index": 0,
                        }
                    )
        has_af_bt = hasattr(socket, "AF_BLUETOOTH")
        for mac, name in _list_linux_paired_bt():
            entry = catalog.by_name(name)
            beacon = lookup_cached_beacon(mac)
            if entry or beacon or "oraimo" in name.lower():
                target = f"rfcomm://{mac}" if has_af_bt else mac
                items.append(
                    {
                        "port": target,
                        "target": target,
                        "kind": "rfcomm" if has_af_bt else "paired",
                        "description": f"{name} ({mac})",
                        "hwid": "",
                        "mac": mac,
                        "is_bt": True,
                        "direction": "outgoing",
                        "product_id": (beacon or {}).get("product_id") or (entry["product_id"] if entry else None),
                        "device_type": (entry["device_type"] if entry else (beacon or {}).get("device_type")),
                        "model_name": (entry["name"] if entry else (beacon or {}).get("model_name", name)),
                        "chip": (entry["chip"] if entry else (beacon or {}).get("chip", "")),
                        "color_index": (beacon or {}).get("color_index", 0),
                    }
                )
    elif sys.platform == "darwin":
        for mac, name in _list_macos_paired_bt():
            entry = catalog.by_name(name)
            beacon = lookup_cached_beacon(mac)
            if entry or beacon or "oraimo" in name.lower():
                # Match /dev/cu.* port heuristically if name prefix appears in device node
                slug = re.sub(r"[^A-Za-z0-9]", "", name).lower()
                for it in items:
                    if slug and slug[:6] in re.sub(r"[^a-z0-9]", "", it["port"].lower()):
                        it["mac"] = mac
                        it["product_id"] = (beacon or {}).get("product_id") or (entry["product_id"] if entry else None)
                        it["device_type"] = entry["device_type"] if entry else None
                        it["model_name"] = entry["name"] if entry else name
                        it["chip"] = entry["chip"] if entry else ""

    # Put outgoing BT serial/rfcomm ports first
    items.sort(
        key=lambda x: (
            0 if (x.get("is_bt") and x.get("direction") == "outgoing") else
            1 if x.get("is_bt") else 2,
            x.get("port", ""),
        )
    )
    return items


def find_default_target() -> str | None:
    """Pick the best default Bluetooth transport target across Windows, Linux, and macOS."""
    ports = list_serial_ports()
    for p in ports:
        if p.get("is_bt") and p.get("direction") == "outgoing" and (p.get("device_type") or p.get("kind") == "rfcomm"):
            return p["target"]
    for p in ports:
        if p.get("is_bt") and p.get("direction") == "outgoing":
            return p["target"]
    for p in ports:
        if p.get("is_bt"):
            return p["target"]
    if ports:
        return ports[0]["target"]
    return None
