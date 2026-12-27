"""
Bluetrum AB Mate protocol & FOTA driver (cross-platform via transport.ByteTransport).

Supports all Bluetrum-based oraimo devices (`chip == "BT"`):
- FreePods 4 (`105`, `10510`), SpacePods (`1059`), FreePods Lite (`330`),
  FreePods Neo (`3300`, `3301`), SpaceBuds Z (`625`, `6251`), SpaceBuds N (`626`),
  SpaceBuds Air (`321`), SpaceBuds Lite (`324`, `3240`), SpaceBuds Lite 2 / Air 2 (`325*`),
  SpaceBuds Pro / 2 (`930`, `931`), OpenSnap / N (`372`, `373`), OpenCirclet 2 (`662`),
  OpenArc (`666`), SpaceArc (`675`), OpenLoop (`670`), Necklace Neo (`310`),
  BoomPop N (`915`), BoomPop 3 (`617`), SpaceBox Pro / Max (`682`, `982`),
  HomeBox (`687`), Riff 2 (`57421`).

Protocol reference: `com.bluetrum.devicemanager` & `com.bluetrum.fota` (oraimo sound 1.3.3).
"""

from __future__ import annotations

import hashlib
import struct
import threading
import time
from typing import Any, Callable

import transport


CMD_TYPE_REQUEST = 1
CMD_TYPE_RESPONSE = 2
CMD_TYPE_NOTIFY = 3

CMD_EQ = 0x20            # 32
CMD_KEY = 0x22           # 34
CMD_WORK_MODE = 0x25     # 37
CMD_DEVICE_INFO = 0x27   # 39
CMD_NOTIFY = 0x28        # 40
CMD_FIND_DEVICE = 0x2A   # 42
CMD_ANC_MODE = 0x2C      # 44
CMD_BT_NAME = 0x2D       # 45
CMD_DUAL_DEVICE = 0x33   # 51
CMD_SPACE_AUDIO = 0x36   # 54

CMD_OTA_INFO = 0xA0      # -96
CMD_OTA_START = 0xA1     # -95
CMD_OTA_DATA = 0xA2      # -94
CMD_OTA_STATE = 0xA3     # -93
CMD_OTA_CANCEL = 0xA4    # -92

TLV_POWER = 1
TLV_FW_VERSION = 2
TLV_BT_NAME = 3
TLV_EQ_SETTING = 4
TLV_KEY_SETTING = 5
TLV_WORK_MODE = 8
TLV_ANC_MODE = 12
TLV_PRODUCT_COLOR = 23
TLV_SOUND_EFFECT_3D = 24
TLV_DUAL_DEVICE = 25
TLV_MULTIPOINT = 26
TLV_SPACE_AUDIO = 32
TLV_TONE_VOLUME = 44
TLV_CAPABILITIES = 0xFE

DEFAULT_INFO_TLVS = (
    TLV_POWER,
    TLV_FW_VERSION,
    TLV_BT_NAME,
    TLV_EQ_SETTING,
    TLV_KEY_SETTING,
    TLV_WORK_MODE,
    TLV_ANC_MODE,
    TLV_PRODUCT_COLOR,
    TLV_SOUND_EFFECT_3D,
    TLV_DUAL_DEVICE,
    TLV_SPACE_AUDIO,
    TLV_CAPABILITIES,
)

# Map logical key slots (matching ui & jl_rcsp KEY_FN keys) <-> AB Mate keyType codes
_SLOT_TO_KEYTYPE = {
    ("L", "1x"): 1,
    ("R", "1x"): 2,
    ("L", "2x"): 3,
    ("R", "2x"): 4,
    ("L", "3x"): 5,
    ("R", "3x"): 6,
    ("L", "long"): 7,
    ("R", "long"): 8,
}
_KEYTYPE_TO_SLOT = {v: k for k, v in _SLOT_TO_KEYTYPE.items()}


def _signed_i8(b: int) -> int:
    return b - 256 if b >= 128 else b


def encode_frames(seq: int, cmd: int, cmd_type: int, payload: bytes, max_payload: int = 240) -> tuple[list[bytes], int]:
    """Encode an AB Mate command into one or more 5-byte-header frames (`RequestHandler.handleRequest`)."""
    frames: list[bytes] = []
    plen = len(payload)
    if plen == 0:
        hdr = bytes([seq & 0x0F, cmd & 0xFF, cmd_type & 0xFF, 0x00, 0x00])
        frames.append(hdr)
        return frames, (seq + 1) & 0x0F

    chunk_max = max(15, min(max_payload, 240))
    total = (plen + chunk_max - 1) // chunk_max
    for idx in range(total):
        chunk = payload[idx * chunk_max : (idx + 1) * chunk_max]
        frag_byte = (((total - 1) << 4) & 0xF0) | (idx & 0x0F)
        hdr = bytes([seq & 0x0F, cmd & 0xFF, cmd_type & 0xFF, frag_byte, len(chunk)])
        frames.append(hdr + chunk)
        seq = (seq + 1) & 0x0F
    return frames, seq


class AbMateParser:
    """Reassembles AB Mate frames from a raw byte stream (`ResponseHandler` + `ResponseMerger`)."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._frag_total = 0
        self._frag_cmd = 0
        self._frag_type = 0
        self._frag_buf = bytearray()

    def feed(self, data: bytes) -> list[tuple[int, int, int, bytes]]:
        """Feed incoming bytes and return list of `(seq, cmd, cmd_type, full_payload)`."""
        if data:
            self._buf.extend(data)
        out: list[tuple[int, int, int, bytes]] = []
        while len(self._buf) >= 5:
            seq = self._buf[0] & 0x0F
            cmd = self._buf[1]
            cmd_type = self._buf[2]
            frag_info = self._buf[3]
            plen = self._buf[4]
            if cmd_type not in (CMD_TYPE_REQUEST, CMD_TYPE_RESPONSE, CMD_TYPE_NOTIFY):
                # Resynchronize stream byte-by-byte on garbage
                del self._buf[0]
                continue
            if len(self._buf) < 5 + plen:
                break
            chunk = bytes(self._buf[5 : 5 + plen])
            del self._buf[: 5 + plen]

            total_frags = ((frag_info >> 4) & 0x0F) + 1
            frag_idx = frag_info & 0x0F
            if total_frags <= 1:
                self._frag_total = 0
                self._frag_buf.clear()
                out.append((seq, cmd, cmd_type, chunk))
            else:
                if frag_idx == 0 or cmd != self._frag_cmd or cmd_type != self._frag_type:
                    self._frag_total = total_frags
                    self._frag_cmd = cmd
                    self._frag_type = cmd_type
                    self._frag_buf = bytearray(chunk)
                else:
                    self._frag_buf.extend(chunk)
                if frag_idx + 1 >= self._frag_total:
                    out.append((seq, cmd, cmd_type, bytes(self._frag_buf)))
                    self._frag_total = 0
                    self._frag_buf.clear()
        return out


def parse_tlv_map(data: bytes) -> dict[int, bytes]:
    """Decode AB Mate `[type, len, value...]` TLV dictionary."""
    out: dict[int, bytes] = {}
    i = 0
    n = len(data)
    while i + 2 <= n:
        t = data[i]
        ln = data[i + 1]
        if i + 2 + ln > n:
            break
        out[t] = data[i + 2 : i + 2 + ln]
        i += 2 + ln
    return out


class BluetrumDevice:
    """Thread-safe controller implementing Bluetrum AB Mate protocol over Serial/RFCOMM."""

    def __init__(self, target: str | None = None, baudrate: int = 115200, device_type: int | None = None):
        self.target = target
        self.baudrate = baudrate
        self.device_type = device_type or 105
        self._tx: transport.ByteTransport | None = None
        self._lock = threading.RLock()
        self._seq = 0
        self._parser = AbMateParser()
        self._max_payload = 240
        self._ota_notifications: list[int] = []

    @property
    def port(self) -> str | None:
        return self._tx.port_label if self._tx else self.target

    @property
    def is_open(self) -> bool:
        return bool(self._tx and self._tx.is_open)

    def open(self) -> None:
        with self._lock:
            if self.is_open:
                return
            t = self.target or transport.find_default_target()
            if not t:
                raise ConnectionError("No Bluetooth serial/RFCOMM port found. Pair your oraimo audio device first.")
            self.target = t
            self._tx = transport.make_transport(t)
            self._tx.open()
            self._seq = 0
            self._parser = AbMateParser()
            self._tx.reset_input_buffer()

    def close(self) -> None:
        with self._lock:
            if self._tx:
                self._tx.close()
                self._tx = None

    def _send(
        self,
        cmd: int,
        payload: bytes = b"",
        wait_resp: bool = True,
        timeout: float = 1.6,
        *,
        allow_open: bool = True,
        cancel_flag: threading.Event | None = None,
    ) -> bytes | None:
        with self._lock:
            if cancel_flag is not None and cancel_flag.is_set():
                return None
            if not self.is_open:
                # OTA cleanup/traffic must never reopen a closed transport: the
                # device may be mid-update or the port may belong to another link.
                if not allow_open or cmd == CMD_OTA_CANCEL:
                    return None
                self.open()
            if not self._tx or not self.is_open:
                return None
            frames, self._seq = encode_frames(self._seq, cmd, CMD_TYPE_REQUEST, payload, self._max_payload)
            for f in frames:
                if cancel_flag is not None and cancel_flag.is_set():
                    return None
                self._tx.write(f)
            try:
                import studio
                studio.PACKET_LOG.record("BT", "TX", cmd, payload, flags=CMD_TYPE_REQUEST)
            except Exception:
                pass
            if not wait_resp:
                return b""
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if cancel_flag is not None and cancel_flag.is_set():
                    return None
                if not self.is_open or not self._tx:
                    return None
                chunk = self._tx.read(4096, timeout=0.05)
                for _, r_cmd, r_type, r_pay in self._parser.feed(chunk):
                    try:
                        import studio
                        direction = "NOTIFY" if r_type == CMD_TYPE_NOTIFY else "RX"
                        studio.PACKET_LOG.record("BT", direction, r_cmd, r_pay, flags=r_type)
                    except Exception:
                        pass
                    if r_type == CMD_TYPE_NOTIFY and r_cmd == CMD_OTA_STATE and r_pay:
                        self._ota_notifications.append(_signed_i8(r_pay[0]))
                    elif r_type == CMD_TYPE_RESPONSE and r_cmd == cmd:
                        return r_pay
            return None

    def _drain_notifications(self, wait_s: float = 0.25) -> list[int]:
        with self._lock:
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                if not self.is_open or not self._tx:
                    break
                chunk = self._tx.read(4096, timeout=0.04)
                for _, r_cmd, r_type, r_pay in self._parser.feed(chunk):
                    if r_cmd == CMD_OTA_STATE and r_pay:
                        self._ota_notifications.append(_signed_i8(r_pay[0]))
            out = list(self._ota_notifications)
            self._ota_notifications.clear()
            return out

    def identify(self) -> dict[str, Any]:
        """Query firmware name/version TLVs and match with catalog."""
        raw = self._send(
            CMD_DEVICE_INFO,
            bytes([b for t in (TLV_FW_VERSION, TLV_BT_NAME, TLV_PRODUCT_COLOR) for b in (t, 0)]),
        )
        name = ""
        fw = ""
        color = 0
        if raw:
            tlvs = parse_tlv_map(raw)
            if TLV_BT_NAME in tlvs:
                name = tlvs[TLV_BT_NAME].decode("utf-8", errors="ignore").strip("\x00 ")
            if TLV_FW_VERSION in tlvs:
                fw = self._decode_fw(tlvs[TLV_FW_VERSION])
            if TLV_PRODUCT_COLOR in tlvs and tlvs[TLV_PRODUCT_COLOR]:
                color = tlvs[TLV_PRODUCT_COLOR][0]
        return {"bt_name": name, "version": fw, "color_index": color}

    @staticmethod
    def _decode_fw(raw: bytes) -> str:
        if not raw:
            return ""
        # Check printable ASCII version string first (e.g., "v1.0.2" or "1.2.3")
        txt = raw.decode("ascii", errors="ignore").strip("\x00 ")
        if txt and all(32 <= ord(c) < 127 for c in txt) and any(c.isdigit() for c in txt):
            return txt if txt.lower().startswith("v") else f"v{txt}"
        if len(raw) >= 3:
            return f"v{raw[0]}.{raw[1]}.{raw[2]}"
        if len(raw) == 2:
            return f"v{raw[0]}.{raw[1]}.0"
        return f"v0.0.{raw[0]}"

    def read_state(self) -> dict[str, Any]:
        req = bytes([b for t in DEFAULT_INFO_TLVS for b in (t, 0)])
        raw = self._send(CMD_DEVICE_INFO, req, timeout=1.8)
        tlvs = parse_tlv_map(raw) if raw else {}

        state: dict[str, Any] = {
            "chip": "BT",
            "version": None,
            "bt_name": None,
            "color_index": None,
            "battery": {"left": None, "right": None, "case": None},
            "charging": {"left": False, "right": False, "case": False},
            "anc": 0,
            "eq": {"mode": 1, "bands": 10, "values": [0] * 10},
            "game_mode": False,
            "space_audio": False,
            "dual_device": False,
            "keys": {"L": {"1x": 0, "2x": 7, "3x": 3, "long": 9}, "R": {"1x": 0, "2x": 7, "3x": 4, "long": 9}},
        }

        if TLV_POWER in tlvs:
            p = tlvs[TLV_POWER]
            for idx, k in enumerate(("left", "right", "case")):
                if idx < len(p):
                    val = p[idx] & 0x7F
                    chg = bool(p[idx] & 0x80)
                    state["battery"][k] = val if val <= 100 else None
                    state["charging"][k] = chg

        if TLV_FW_VERSION in tlvs:
            state["version"] = self._decode_fw(tlvs[TLV_FW_VERSION])
        if TLV_BT_NAME in tlvs:
            state["bt_name"] = tlvs[TLV_BT_NAME].decode("utf-8", errors="ignore").strip("\x00 ")
        if TLV_PRODUCT_COLOR in tlvs and tlvs[TLV_PRODUCT_COLOR]:
            state["color_index"] = tlvs[TLV_PRODUCT_COLOR][0]
        if TLV_ANC_MODE in tlvs and tlvs[TLV_ANC_MODE]:
            state["anc"] = tlvs[TLV_ANC_MODE][0]
        if TLV_WORK_MODE in tlvs and tlvs[TLV_WORK_MODE]:
            state["game_mode"] = tlvs[TLV_WORK_MODE][0] == 1
        if TLV_SPACE_AUDIO in tlvs and tlvs[TLV_SPACE_AUDIO]:
            state["space_audio"] = bool(tlvs[TLV_SPACE_AUDIO][0])
        elif TLV_SOUND_EFFECT_3D in tlvs and tlvs[TLV_SOUND_EFFECT_3D]:
            state["space_audio"] = bool(tlvs[TLV_SOUND_EFFECT_3D][0])
        if TLV_DUAL_DEVICE in tlvs and tlvs[TLV_DUAL_DEVICE]:
            state["dual_device"] = bool(tlvs[TLV_DUAL_DEVICE][0])
        elif TLV_MULTIPOINT in tlvs and tlvs[TLV_MULTIPOINT]:
            state["dual_device"] = bool(tlvs[TLV_MULTIPOINT][0])

        if TLV_EQ_SETTING in tlvs and len(tlvs[TLV_EQ_SETTING]) >= 2:
            eqp = tlvs[TLV_EQ_SETTING]
            bands = eqp[0]
            mode = eqp[1]
            raw_vals = list(eqp[2 : 2 + bands])
            if self.device_type == 321:
                vals = [v - 8 for v in raw_vals]
            else:
                vals = [_signed_i8(v) for v in raw_vals]
            while len(vals) < 10:
                vals.append(0)
            state["eq"] = {"mode": mode, "bands": bands, "values": vals[:10]}

        if TLV_KEY_SETTING in tlvs:
            kd = tlvs[TLV_KEY_SETTING]
            i = 0
            while i + 2 < len(kd):
                kt = kd[i]
                kl = kd[i + 1]
                if kl == 1 and kt in _KEYTYPE_TO_SLOT and i + 2 < len(kd):
                    side, tap = _KEYTYPE_TO_SLOT[kt]
                    state["keys"][side][tap] = kd[i + 2]
                i += 2 + max(1, kl)

        return state

    def set_anc(self, mode: int) -> bool:
        resp = self._send(CMD_ANC_MODE, bytes([int(mode) & 0xFF]))
        return resp is not None

    def set_eq_preset(self, mode: int, values: list[int] | None = None) -> bool:
        vals = list(values) if values else [0] * 10
        while len(vals) < 10:
            vals.append(0)
        if self.device_type == 321:
            encoded = bytes((max(-8, min(8, int(v))) + 8) & 0xFF for v in vals[:10])
        else:
            encoded = bytes(int(max(-12, min(12, v))) & 0xFF for v in vals[:10])
        payload = bytes([10, int(mode) & 0xFF]) + encoded
        resp = self._send(CMD_EQ, payload)
        return resp is not None

    def set_eq_custom(self, values: list[int], custom_index: int = 0) -> bool:
        vals = list(values[:10])
        while len(vals) < 10:
            vals.append(0)
        if self.device_type == 321:
            encoded = bytes((max(-8, min(8, int(v))) + 8) & 0xFF for v in vals)
        else:
            encoded = bytes(int(max(-12, min(12, v))) & 0xFF for v in vals)
        mode = (32 + int(custom_index)) & 0xFF
        payload = bytes([10, mode]) + encoded
        resp = self._send(CMD_EQ, payload)
        return resp is not None

    def set_game_mode(self, on: bool) -> bool:
        resp = self._send(CMD_WORK_MODE, bytes([1 if on else 0]))
        return resp is not None

    def set_space_audio(self, mode: int) -> bool:
        resp = self._send(CMD_SPACE_AUDIO, bytes([1 if mode else 0]))
        return resp is not None

    def set_dual_device(self, on: bool) -> bool:
        resp = self._send(CMD_DUAL_DEVICE, bytes([1, 2, 1 if on else 0]))
        return resp is not None

    def set_bt_name(self, name: str) -> bool:
        raw = name.strip().encode("utf-8")[:32]
        if not raw:
            return False
        resp = self._send(CMD_BT_NAME, raw)
        return resp is not None

    def find_device(self, on: bool) -> bool:
        resp = self._send(CMD_FIND_DEVICE, bytes([1 if on else 0]))
        return resp is not None

    def set_key(self, side: str, tap: str, fn: int) -> bool:
        kt = _SLOT_TO_KEYTYPE.get((side.upper(), tap))
        if kt is None:
            return False
        resp = self._send(CMD_KEY, bytes([kt, 1, int(fn) & 0xFF]))
        return resp is not None

    OTA_ERROR_NAMES = {
        1: "Same firmware version is already installed",
        2: "Firmware key mismatch — wrong file for this device",
        11: "Firmware CRC checksum verification failed",
        64: "Wrong sequence number",
        65: "Wrong data length",
        -128: "TWS earbuds disconnected during update",
    }

    def _wait_ota_state(self, timeout_s: float = 10.0, cancel_flag: threading.Event | None = None) -> int | None:
        """Wait for the next `0xA3` (`CMD_OTA_STATE`) signed int8 notification."""
        deadline = time.monotonic() + timeout_s
        while True:
            with self._lock:
                # Cancellation must win over already-queued notifications.
                if cancel_flag and cancel_flag.is_set():
                    return None
                if self._ota_notifications:
                    return self._ota_notifications.pop(0)
                if not self.is_open or not self._tx:
                    return None
                if time.monotonic() >= deadline:
                    return None
                chunk = self._tx.read(4096, timeout=0.05)
                for _, r_cmd, r_type, r_pay in self._parser.feed(chunk):
                    if r_type == CMD_TYPE_NOTIFY and r_cmd == CMD_OTA_STATE and r_pay:
                        self._ota_notifications.append(_signed_i8(r_pay[0]))
                if cancel_flag and cancel_flag.is_set():
                    return None
                if self._ota_notifications:
                    return self._ota_notifications.pop(0)

    def run_ota(
        self,
        firmware_bytes: bytes,
        fw_ver_int: int = -1,
        progress_cb: Callable[[int, str], None] | None = None,
        cancel_flag: threading.Event | None = None,
        block_timeout_s: float = 10.0,
        max_retries: int = 10,
    ) -> tuple[bool, str]:
        """
        Execute Bluetrum FOTA (`0xA0` OtaInfo -> `0xA1` OtaStart -> `0xA2` OtaSendData loop).

        Strictly mirrors `com.bluetrum.fota.OtaManager`, `OtaDataProvider`,
        `OtaInfo`, `OtaError`, and `OtaABMateActivity`:
        - Default `fw_ver_int = -1` (`0xFFFFFFFF`, `OtaManager.java:25`).
        - Mandatory 9-byte `0xA0` response with `allow_flag == 1`.
        - Exact `OtaDataProvider` chunking (`packet_size - 8` for `0xA1`, `packet_size` for `0xA2`).
        - Mandatory `0xA3` ACK wait (`block_timeout_s = 10.0`, `OtaManager.DEFAULT_TIMEOUT`)
          after EVERY block — NEVER blasts the next block without device confirmation!
        - Handles `-3` (pause), `-2` (continue), `-1` (finish), `0` (next block),
          `64`/`65` (retry up to `max_retries = 10`), `-128` (`0x80` TWS disconnected),
          and positive error codes (`1`, `2`, `11`).

        Safety hardening:
        - Never reopens a closed transport during an OTA session or cleanup.
        - Cancellation is honored before any command and while waiting for
          responses/notifications; every failure or cancellation after the
          first OTA command attempts `CMD_OTA_CANCEL` (safe, no reopen).
        - Rejects non-progress start addresses and premature `-1` completion;
          stale queued `0xA3` notifications are discarded at negotiation and
          before each new block, and repeated trailing `0` states are bounded.
        """
        if not firmware_bytes:
            return False, "Empty firmware image"
        if cancel_flag and cancel_flag.is_set():
            return False, "OTA cancelled"
        if not self.is_open:
            return False, "Device is not connected for firmware update"
        if progress_cb:
            progress_cb(2, "Negotiating Bluetrum FOTA session")

        total_len = len(firmware_bytes)
        md5_4 = hashlib.md5(firmware_bytes).digest()[:4]
        info_req = struct.pack("<I4sI", fw_ver_int & 0xFFFFFFFF, md5_4, total_len)
        packet_size = max(16, min(self._max_payload, 240))
        retries = 0
        renegotiations = 0
        touched = False
        completed = False
        with self._lock:
            self._ota_notifications.clear()

        def _negotiate() -> tuple[int, int] | str:
            if cancel_flag and cancel_flag.is_set():
                return "OTA cancelled"
            with self._lock:
                self._ota_notifications.clear()
            info_resp = self._send(
                CMD_OTA_INFO,
                info_req,
                timeout=5.0,
                allow_open=False,
                cancel_flag=cancel_flag,
            )
            if cancel_flag and cancel_flag.is_set():
                return "OTA cancelled"
            if not info_resp or len(info_resp) != 9:
                return "Device did not return a valid 9-byte FOTA info response (0xA0)"
            start_addr, blk_sz, allow_flag = struct.unpack("<IIB", info_resp)
            if allow_flag != 1:
                return "Device rejected firmware update (low battery, TWS disconnected, or version mismatch)"
            if start_addr >= total_len:
                return f"Device returned invalid start address ({start_addr} >= {total_len})"
            if blk_sz == 0xFFFFFFFF or blk_sz == 0:
                blk_sz = total_len
            if blk_sz <= 0:
                return f"Device returned invalid FOTA block size ({blk_sz})"
            with self._lock:
                # Any 0xA3 that arrived while waiting for 0xA0 is stale and
                # cannot acknowledge a block that has not been sent yet.
                self._ota_notifications.clear()
            return start_addr, blk_sz

        def _cancel_cleanup() -> None:
            if not self.is_open:
                return
            try:
                self._send(CMD_OTA_CANCEL, b"", wait_resp=False, allow_open=False)
            except Exception:
                pass

        try:
            touched = True
            neg = _negotiate()
            if isinstance(neg, str):
                return False, neg
            offset, block_size = neg
            last_activity = time.monotonic()
            trailing_zero_acks = 0

            while True:
                if cancel_flag and cancel_flag.is_set():
                    return False, "OTA cancelled"
                if not self.is_open:
                    return False, "Device disconnected during Bluetrum FOTA"
                if time.monotonic() - last_activity > 20.0:
                    return False, "Bluetrum FOTA timed out (no device response for 20s)"

                if offset < total_len:
                    # Notifications queued before this block cannot be its ACK.
                    with self._lock:
                        self._ota_notifications.clear()
                    trailing_zero_acks = 0
                    blk_len = min(block_size, total_len - offset)
                    if blk_len <= 0:
                        return False, f"Bluetrum FOTA invalid block length at offset {offset}"
                    blk_end = offset + blk_len
                    first_chunk_max = max(8, packet_size - 8)
                    first_chunk = firmware_bytes[offset : min(blk_end, offset + first_chunk_max)]
                    if not first_chunk:
                        return False, f"Bluetrum FOTA empty first chunk at offset {offset}"
                    start_pkt = struct.pack("<II", offset, blk_len) + first_chunk
                    self._send(CMD_OTA_START, start_pkt, wait_resp=False, allow_open=False)
                    offset += len(first_chunk)
                    if progress_cb:
                        pct = min(97, max(4, int((offset * 94) / total_len) + 2))
                        progress_cb(pct, f"Uploading firmware ({offset // 1024} / {total_len // 1024} KB)")

                    while offset < blk_end:
                        if cancel_flag and cancel_flag.is_set():
                            return False, "OTA cancelled"
                        if not self.is_open:
                            return False, "Device disconnected during Bluetrum FOTA"
                        chunk = firmware_bytes[offset : min(blk_end, offset + packet_size)]
                        if not chunk:
                            return False, f"Bluetrum FOTA empty data chunk at offset {offset}"
                        self._send(CMD_OTA_DATA, chunk, wait_resp=False, allow_open=False)
                        offset += len(chunk)
                        if progress_cb:
                            pct = min(97, max(4, int((offset * 94) / total_len) + 2))
                            progress_cb(pct, f"Uploading firmware ({offset // 1024} / {total_len // 1024} KB)")
                        time.sleep(0.008)

                # Wait strictly for device 0xA3 notification (`OtaManager.java:203, 281-328`)
                state_code = self._wait_ota_state(timeout_s=block_timeout_s, cancel_flag=cancel_flag)
                if state_code is None:
                    if cancel_flag and cancel_flag.is_set():
                        return False, "OTA cancelled"
                    if not self.is_open:
                        return False, "Device disconnected during Bluetrum FOTA"
                    return False, f"Timed out waiting for Bluetrum FOTA block ACK (0xA3) after {block_timeout_s:.0f}s"

                last_activity = time.monotonic()

                if state_code == -1:
                    if offset < total_len:
                        return False, (
                            f"Device reported completion before all firmware was sent "
                            f"({offset}/{total_len} bytes)"
                        )
                    completed = True
                    if progress_cb:
                        progress_cb(100, "Update uploaded — earbuds rebooting")
                    return True, "Firmware update completed successfully"

                if state_code == 0:
                    if offset >= total_len:
                        trailing_zero_acks += 1
                        if trailing_zero_acks > 2:
                            return False, (
                                "Bluetrum FOTA device repeatedly reported state 0 after all "
                                "firmware was sent (no progress)"
                            )
                    continue

                if state_code == -3:
                    # Paused by device; wait up to 20s for -2 (continue)
                    if progress_cb:
                        progress_cb(min(97, max(4, int((offset * 94) / total_len) + 2)), "Update paused by earbuds, waiting to resume...")
                    resume_code = self._wait_ota_state(timeout_s=20.0, cancel_flag=cancel_flag)
                    if cancel_flag and cancel_flag.is_set():
                        return False, "OTA cancelled"
                    if not self.is_open:
                        return False, "Device disconnected during Bluetrum FOTA"
                    if resume_code != -2:
                        return False, f"Update paused and did not resume (state={resume_code})"
                    state_code = -2

                if state_code == -2:
                    renegotiations += 1
                    if renegotiations > max_retries:
                        return False, (
                            f"Bluetrum FOTA device requested too many session "
                            f"renegotiations ({max_retries})"
                        )
                    neg = _negotiate()
                    if isinstance(neg, str):
                        return False, neg
                    offset, block_size = neg
                    trailing_zero_acks = 0
                    last_activity = time.monotonic()
                    continue

                if state_code in (64, 65):
                    retries += 1
                    if retries > max_retries:
                        return False, f"Bluetrum FOTA failed after {max_retries} retries (error {state_code}: {self.OTA_ERROR_NAMES[state_code]})"
                    if progress_cb:
                        progress_cb(min(97, max(4, int((offset * 94) / total_len) + 2)), f"Retrying block ({retries}/{max_retries})...")
                    neg = _negotiate()
                    if isinstance(neg, str):
                        return False, neg
                    offset, block_size = neg
                    trailing_zero_acks = 0
                    last_activity = time.monotonic()
                    continue

                desc = self.OTA_ERROR_NAMES.get(state_code, f"Unknown FOTA error ({state_code})")
                return False, f"Bluetrum FOTA error code {state_code}: {desc}"
        except Exception as exc:
            return False, f"Bluetrum FOTA failed: {exc}"
        finally:
            if touched and not completed:
                _cancel_cleanup()
