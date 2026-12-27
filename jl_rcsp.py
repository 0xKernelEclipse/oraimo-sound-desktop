"""Jieli RCSP control client for the oraimo SpaceBuds Neo+.

The buds expose classic Bluetooth SPP (UUID 00001101-...) which Windows binds to a
COM port. The same port carries the Jieli RCSP protocol the oraimo Sound app uses.

Frame layout (verified against the device, not guessed):

    FE DC BA | flags | opcode | len_hi len_lo | data... | EF

    flags : 0xC0 outbound (command + response requested), 0x80 device notification
    len   : length of `data`
    data  : outbound  -> seq + params
            response  -> status + seq + params
            notify    -> status + params (no seq echo)

Voice mode descriptor (9 bytes, values big-endian):

    mode | left_max(2) | right_max(2) | left_cur(2) | right_cur(2)

Modes: 0 = ANC off, 1 = ANC on, 2 = transparency.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from serial.tools import list_ports

HEAD = b"\xfe\xdc\xba"
TAIL = 0xEF

FLAG_CMD = 0xC0
FLAG_NOTIFY = 0x80

OP_AUTH = 0x06
OP_GET_SYS_INFO = 0x07
OP_SET_SYS_INFO = 0x08
OP_NOTIFY_SYS_INFO = 0x09
OP_GET_ADV_INFO = 0xC1
OP_SET_ADV_INFO = 0xC0

ANC_OFF = 0
ANC_ON = 1
ANC_TRANSPARENCY = 2

ANC_LABEL = {
    ANC_OFF: "Noise Cancellation Off",
    ANC_ON: "Noise Cancellation",
    ANC_TRANSPARENCY: "Transparency",
}

# -- equalizer ---------------------------------------------------------------

EQ_VALUE_MASK = 0x0010
EQ_PRESET_MASK = 0x1000
EQ_CUSTOM_MODE = 6

# Names the oraimo Sound app shows for the five firmware presets, and the mode
# number each one is written as (app position + 1).
EQ_MODE_NAMES = {
    1: "Standard",
    2: "HavyBass\u2122",
    3: "Rock",
    4: "Jazz",
    5: "Vocal",
    6: "Custom",
    7: "Premium",
}

EQ_PREMIUM_MODE = 7
# The curve the oraimo Sound app sends when the "Tuned by Tahsan" banner is
# tapped on this device family (EqualizerActivity, banner click, else branch).
EQ_PREMIUM_CURVE = [-3, 3, -6, 0, 5, 6, -5, 0, 0, 0]

EQ_FREQ_LABELS = ["50", "100", "400", "1k", "2.5k", "6.3k", "16k"]

# -- key settings ------------------------------------------------------------

# (key number, action, function) triples from ADV type 2.
KEY_GESTURE_NAMES = {
    1: "Single Press",
    2: "Double Press",
    3: "Triple Press",
    4: "Long Press for 1 Second",
    5: "Long Press for 3 Seconds",
}

# Exact strings the app shows for Jieli function codes. This is the mapping in
# com.transsion.oraimosound.other.r.K(), which EarControlActivity uses to label
# every gesture on this device. Codes not listed there fall through to "None".
KEY_ACTION_NAMES = {
    0: "None",
    1: "None",
    2: "Assistant ",
    3: "Last Track",
    4: "Next Track",
    5: "Play/pause",
    6: "None",
    7: "None",
    8: "Call Back",
    9: "Increase volume",
    10: "Decrease volume",
    11: "Game Mode",
    12: "ANC switch",
    13: "Take Photo",
}

KEY_EAR_NAMES = {1: "Left", 2: "Right"}

# EarControlActivity's control-mode picker for Jieli devices. The three
# gestures of the selected ear are rewritten together.
KEY_CONTROL_MODES = {
    0: "None",
    1: "Music control",
    2: "Volume control",
}


def key_mode_functions(ear: int, mode: int) -> list[int]:
    """The single/double/triple function codes EarControlActivity writes.

    This is its P() path, the one used when ya.w.x() reports a Jieli device.
    3232 has none of the special capability flags, so the plain branches apply:
    Music writes 0/5/3 (left) or 0/5/4 (right), Volume writes 0/10/9.
    """
    if ear not in (1, 2):
        raise DeviceError(f"unsupported ear {ear}")
    if mode == 0:
        return [0, 0, 0]
    if mode == 1:
        return [0, 5, 3 if ear == 1 else 4]
    if mode == 2:
        return [0, 10, 9]
    raise DeviceError(f"unsupported control mode {mode}")


def key_mode_of(entries: list[dict], ear: int) -> int:
    """Derive the picker label the way EarControlActivity's O() does."""
    double = next(
        (e["action"] for e in entries if e["ear"] == ear and e["gesture"] == 2), None
    )
    if double in (3, 4, 5):
        return 1
    if double in (9, 10):
        return 2
    return 0


SPACE_AUDIO_CMD = 16
OP_CUSTOM = 0xFF


def format_version(raw: bytes) -> str | None:
    """Jieli Version: 16-bit number printed as four nibbles, e.g. 01 08 -> 0.1.0.8."""
    if len(raw) < 2:
        return None
    code = int.from_bytes(raw[:2], "big")
    return f"{(code >> 12) & 15}.{(code >> 8) & 15}.{(code >> 4) & 15}.{code & 15}"


def format_mac(raw: bytes) -> str | None:
    if len(raw) < 6:
        return None
    return ":".join(f"{b:02X}" for b in raw[:6])

# The device reports its own max/current levels; these are the factory values and
# are only used if the mode list could not be read first.
DEFAULT_DESCRIPTOR = bytes.fromhex("4000400040004000")


class DeviceError(Exception):
    """Any failure talking to the buds: port gone, timeout, or device status."""


@dataclass
class Frame:
    flags: int
    opcode: int
    data: bytes

    @property
    def is_notification(self) -> bool:
        return bool(self.flags & FLAG_NOTIFY)

    def __repr__(self) -> str:
        return f"Frame(op=0x{self.opcode:02x}, flags=0x{self.flags:02x}, {self.data.hex(' ')})"


@dataclass
class VoiceMode:
    mode: int
    left_max: int = 0x4000
    right_max: int = 0x4000
    left_cur: int = 0x4000
    right_cur: int = 0x4000

    @classmethod
    def parse(cls, raw: bytes) -> "VoiceMode":
        if len(raw) < 9:
            raise DeviceError(f"voice mode descriptor too short: {raw.hex(' ')}")
        return cls(
            mode=raw[0],
            left_max=int.from_bytes(raw[1:3], "big"),
            right_max=int.from_bytes(raw[3:5], "big"),
            left_cur=int.from_bytes(raw[5:7], "big"),
            right_cur=int.from_bytes(raw[7:9], "big"),
        )

    def encode(self) -> bytes:
        return (
            bytes([self.mode])
            + self.left_max.to_bytes(2, "big")
            + self.right_max.to_bytes(2, "big")
            + self.left_cur.to_bytes(2, "big")
            + self.right_cur.to_bytes(2, "big")
        )


def parse_ltv(data: bytes) -> list[tuple[int, bytes]]:
    """Split an RCSP attribute blob into (type, payload) pairs.

    Each item is [len][type][payload...] where len counts the type byte, so an
    item occupies len + 1 bytes in total.
    """
    items: list[tuple[int, bytes]] = []
    i = 0
    while i < len(data):
        length = data[i]
        if length < 2 or i + length + 1 > len(data):
            break
        items.append((data[i + 1], data[i + 2 : i + length + 1]))
        i += length + 1
    return items


DEVICE_MAC = "08E4DF1179DA"


def find_port() -> str | None:
    """Pick the buds' SPP port.

    A Bluetooth SPP pair creates two ports: the real one carries the remote MAC in
    its hardware id, the phantom outgoing one is all zeroes. Match the MAC first.
    """
    candidates = list(list_ports.comports())
    for p in candidates:
        if DEVICE_MAC in p.hwid.upper():
            return p.device
    for p in candidates:
        upper = p.hwid.upper()
        if "BTHENUM" in upper and "000000000000" not in upper:
            return p.device
    for p in candidates:
        text = f"{p.description} {p.hwid} {p.manufacturer or ''}".lower()
        if "bluetooth" in text or "oraimo" in text or "spacebuds" in text:
            return p.device
    return None


class SpaceBuds:
    def __init__(self, port: str | None = None, baud: int = 115200):
        import transport as _transport

        self.port = port or _transport.find_default_target() or find_port()
        if not self.port:
            raise DeviceError("no Bluetooth serial port found")
        self.baud = baud
        self._tx = None
        self.ser = None
        self._buf = bytearray()
        self._seq = 0
        self.voice_modes: dict[int, VoiceMode] = {}
        self.support_mask: int | None = None
        self.notifications: list[Frame] = []
        self.battery: dict[str, int | None] = {"left": None, "right": None, "case": None}

    @property
    def is_open(self) -> bool:
        return bool(self._tx and self._tx.is_open)

    def set_bt_name(self, name: str) -> None:
        raw = name.strip().encode("utf-8")[:32]
        if not raw:
            raise ValueError("empty name")
        self.transact(OP_SET_ADV_INFO, bytes([len(raw) + 1, 0x01]) + raw)

    def read_dual_device(self) -> bool | None:
        try:
            payload = self._custom_command(0x0A, 0)
            return payload[1] == 2
        except DeviceError:
            return None

    def set_dual_device(self, on: bool) -> None:
        # APK `k0.java` case 14 / `DeviceNewActivity`: custom cmd 10 (0x0A), 2=on, 1=off
        self._custom_command(0x0A, 2 if on else 1)
        self._read_for(0.2)

    def find_device(self, on: bool) -> None:
        # RCSP `SearchDev` command (`0x19`, `[type=1 (phone->dev), op=(1 ring / 0 stop), timeout_2BE=60]`)
        op = 1 if on else 0
        try:
            self.transact(0x19, bytes([0x01, op, 0x00, 0x3C]), timeout=1.0)
        except Exception:
            self._custom_command(0x06, op)

    # TargetInfo OTA capability codes from `BluetoothOTAManager.java` / `OtaJieLiActivity.java`
    NO_CANCEL_DEVICE_TYPES = frozenset({300, 3001, 3002, 3003, 680})

    E2_ERRORS = {
        1: "Device battery is too low (16386)",
        2: "Firmware file is corrupted or invalid (16387)",
        3: "Firmware version matches the installed version (16396)",
        4: "Both earbuds (TWS) must be connected (16397)",
        5: "Earbuds are not in the required charging case state (16398)",
        6: "Device is already being upgraded (16403)",
        7: "Device is in dual-device mode — disconnect the second device first (16404)",
    }

    E6_ERRORS = {
        1: "Data verification failed (16389)",
        2: "Device reported update failed (16385)",
        3: "Firmware key does not match this device (16390)",
        4: "Corrupted upgrade file (16387)",
        5: "Incorrect upgrade file type for this device (16391)",
        6: "Data length error (16393)",
        7: "Flash I/O exception on device (16394)",
        8: "Command processing timeout on device (16395)",
        9: "Same upgrade file already installed (16399)",
    }

    @classmethod
    def get_ota_capabilities(
        cls,
        target_info: dict | None,
        device_type: int | None = None,
    ) -> dict:
        """Evaluate JieLi OTA safety flags from `TargetInfo` attr 8/9 (`ParseHelper.java:636-664`)."""
        info = target_info or {}
        ota_settings = info.get("ota_settings")
        ota_state = info.get("ota_state")
        if isinstance(ota_settings, (list, tuple)) and len(ota_settings) >= 1:
            double_backup = bool(ota_settings[0] == 1)
            need_bootloader = bool(len(ota_settings) >= 2 and ota_settings[1] == 1)
            single_way = int(ota_settings[2]) if len(ota_settings) >= 3 else 0
        else:
            double_backup = None
            need_bootloader = None
            single_way = None
        mandatory = bool(
            isinstance(ota_state, (list, tuple)) and len(ota_state) >= 1 and ota_state[0] == 1
        )
        no_cancel_model = device_type in cls.NO_CANCEL_DEVICE_TYPES
        cancel_allowed = bool(double_backup is True and not no_cancel_model)

        if double_backup is False:
            ota_safe = False
            block_reason = (
                "This device uses single-backup (single-flash) JieLi OTA "
                f"(ota_settings={list(ota_settings)}). Flashing it requires disconnecting "
                "SPP, switching into bootloader mode (0x0B), reconnecting to a different "
                "Bluetooth address, and running a second uninterruptible pass. "
                "This desktop app blocks single-backup flashing to prevent bricking your earbuds — "
                "please use the official oraimo sound phone app for this firmware update."
            )
        elif double_backup is None:
            ota_safe = False
            block_reason = (
                "Could not verify whether this device uses dual-backup or single-backup flash "
                "(TargetInfo attribute 8 missing). Blocking firmware flash for safety."
            )
        else:
            ota_safe = True
            block_reason = None

        return {
            "double_backup": double_backup,
            "need_bootloader": need_bootloader,
            "single_backup_ota_way": single_way,
            "mandatory_upgrade": mandatory,
            "ota_safe": ota_safe,
            "cancel_allowed": cancel_allowed,
            "block_reason": block_reason,
        }

    def run_ota(
        self,
        firmware_bytes: bytes,
        progress_cb=None,
        cancel_flag=None,
        *,
        target_info: dict | None = None,
        device_type: int | None = None,
        require_double_backup: bool = True,
    ) -> tuple[bool, str]:
        """
        Execute JieLi RCSP dual-backup OTA pull-based transfer (`0xE1`..`0xE8`).

        Strictly matches `com.jieli.jl_bt_ota.impl.BluetoothOTAManager`,
        `OtaCmdHandler`, `BluetoothOTAManager$8`, `$11`, and `$12`:
        1. Verify `TargetInfo` attr 8 (`ota_settings`): hard-block single-backup
           devices by default (bootloader reconnect across changing BT MACs is
           not safely supported over desktop SPP).
        2. `0xE1` GetUpdateFileOffset -> `(offset, flag_len)` (bounds-checked!)
        3. `0xE2` InquireUpdate(flag_slice) -> `0` (maps ALL error codes `1..7`)
        4. `0xE3` EnterUpdateMode -> `0`
        5. Answer **inbound** `0xE8` NotifyUpdateContentSize (`status=0`, no param),
           inbound `0xC2` stopADVInfo, and inbound `0xE5` FirmwareUpdateBlock pull
           requests (bounds-checked!) until `(offset=0, len=0)`.
        6. `0xE6` FirmwareUpdateStatus: ONLY `0` (reboot via `0xE7`) or `128`
           (`0x80` on double-backup = finished) succeed; `1..9` ALL fail!

        Safety hardening:
        - Cancellation and link state are checked before every OTA stage; once
          `0xE3` may have been sent, every failure/cancel attempts `0xE4`
          (OTA_EXIT) on the existing open transport (never reopens a dead link).
        - Header slice and block pulls are length/bounds checked; zero-length
          non-terminal blocks, repeated pull floods, and stalled transfers fail
          closed and attempt `0xE4`.
        """
        import struct

        OP_OFFSET = 0xE1
        OP_INQUIRE = 0xE2
        OP_ENTER = 0xE3
        OP_EXIT = 0xE4
        OP_BLOCK = 0xE5
        OP_STATUS = 0xE6
        OP_REBOOT = 0xE7
        OP_CONTENT_SIZE = 0xE8
        OP_NOTIFY_ADV = 0xC2
        OP_SET_NOTIFY_ADV = 0xC3  # SetDeviceNotifyAdvInfoCmd (195)

        if not firmware_bytes or len(firmware_bytes) < 16:
            return False, "Firmware binary is empty or too small"
        if cancel_flag is not None and cancel_flag.is_set():
            return False, "OTA update cancelled safely"
        if not self.is_open:
            return False, "Device port is not open for firmware update"

        # 0. Inspect TargetInfo OTA capabilities before sending ANY OTA opcode.
        info = target_info
        if info is None:
            try:
                info = self.read_target_info()
            except Exception as exc:
                if require_double_backup:
                    return False, f"Could not read TargetInfo before OTA: {exc}"
                info = {}

        caps = self.get_ota_capabilities(info, device_type=device_type)
        if require_double_backup and not caps["ota_safe"]:
            return False, caps["block_reason"] or "Device OTA mode is not safe to flash"

        cancel_allowed = bool(caps["cancel_allowed"])
        total_len = len(firmware_bytes)
        entered_ota = False
        completed = False

        def _cancelled() -> bool:
            if cancel_flag is None or not cancel_flag.is_set():
                return False
            return bool(cancel_allowed or not entered_ota)

        def _safe_exit() -> None:
            # Only use the existing open transport; never reopen a dead link.
            if not self.is_open:
                return
            try:
                self.transact(OP_EXIT, timeout=1.5)
            except Exception:
                pass

        try:
            if _cancelled():
                return False, "OTA update cancelled safely"
            if not self.is_open:
                return False, "Device port is not open for firmware update"

            if progress_cb:
                progress_cb(4, "Reading device OTA offset...")

            # 1. Step01: 0xE1 GetUpdateFileOffset
            frames = self.transact(OP_OFFSET, timeout=3.0)
            off_rsp = self._response(frames, OP_OFFSET)
            if not off_rsp or len(off_rsp) < 6:
                return False, "Device did not respond to OTA offset query (0xE1)"
            flag_off, flag_len = struct.unpack(">IH", off_rsp[:6])

            if flag_off == 0 and flag_len == 0:
                # BluetoothOTAManager.java:648-650: sends single byte priority (0 = BLE/default)
                flag_slice = b"\x00"
            else:
                if flag_len == 0 or flag_off + flag_len > total_len:
                    return False, (
                        f"Device requested invalid header slice (0xE1 offset={flag_off}, "
                        f"len={flag_len}, file_size={total_len})"
                    )
                flag_slice = firmware_bytes[flag_off : flag_off + flag_len]
                if len(flag_slice) != flag_len:
                    return False, (
                        f"Short firmware header slice at offset={flag_off} len={flag_len}"
                    )

            if _cancelled():
                return False, "OTA update cancelled safely"

            # 2. Step02: 0xE2 InquireUpdate
            if progress_cb:
                progress_cb(6, "Verifying firmware header with earbuds...")
            frames = self.transact(OP_INQUIRE, flag_slice, timeout=5.0)
            inq_rsp = self._response(frames, OP_INQUIRE)
            if not inq_rsp:
                return False, "Device did not respond to firmware check (0xE2)"
            if inq_rsp[0] != 0:
                code = inq_rsp[0]
                desc = self.E2_ERRORS.get(code, f"Unknown rejection code ({code})")
                return False, f"Earbuds rejected firmware image (0xE2 code={code}): {desc}"

            if _cancelled():
                return False, "OTA update cancelled safely"

            # 3. Step03: 0xE3 EnterUpdateMode. Once this command may reach the
            # device, every failure path must attempt 0xE4 exit.
            entered_ota = True
            frames = self.transact(OP_ENTER, timeout=5.0)
            ent_rsp = self._response(frames, OP_ENTER)
            if not ent_rsp or ent_rsp[0] != 0:
                code = ent_rsp[0] if ent_rsp else -1
                return False, f"Could not enter OTA update mode (0xE3 status={code})"

            if _cancelled():
                return False, "OTA update cancelled safely"

            if progress_cb:
                progress_cb(8, "Waiting for device to pull firmware blocks...")

            # 4. Step04: Handle INBOUND 0xE8 (NotifyUpdateContentSize), 0xC2, and 0xE5 (Block pulls).
            # NOTE: In the APK (`BluetoothOTAManager.java:292-371`), BOTH 0xE8 and 0xE5 are
            # commands sent BY THE DEVICE TO THE HOST (flags & 0x80). The host NEVER initiates 0xE8.
            content_size = total_len
            sent_progress = 0
            last_activity = time.monotonic()
            last_stop_adv = 0.0
            done_pulling = False
            requested_bytes = 0
            pull_requests = 0
            block_counts: dict[tuple[int, int], int] = {}
            max_requested_bytes = total_len * 2 + 64
            max_pull_requests = max(64, ((total_len + 15) // 16) * 2 + 16)
            max_identical_blocks = 3

            # Carry over any inbound OTA frames that arrived alongside the 0xE3 response
            pending = [
                f
                for f in (frames + self.notifications)
                if f.opcode in (OP_BLOCK, OP_CONTENT_SIZE, OP_NOTIFY_ADV) and (f.flags & 0x80)
            ]
            if pending:
                pending_set = {id(f) for f in pending}
                self.notifications = [f for f in self.notifications if id(f) not in pending_set]

            while not done_pulling:
                if _cancelled():
                    return False, "OTA update cancelled safely"
                if not self.is_open:
                    return False, "Device port closed during firmware update"
                if time.monotonic() - last_activity > 20.0:
                    return False, "Timed out waiting for next RCSP OTA block request (20s)"

                polled = pending + self._poll()
                pending = []
                if not polled:
                    time.sleep(0.01)
                    continue

                for fr in polled:
                    is_cmd = bool(fr.flags & 0x80)
                    if fr.opcode == OP_NOTIFY_ADV and is_cmd:
                        # BluetoothOTAManager.java:253-265: stop ADV notifications while flashing
                        now = time.monotonic()
                        if now - last_stop_adv >= 3.0:
                            last_stop_adv = now
                            try:
                                self._write_frame(FLAG_CMD, OP_SET_NOTIFY_ADV, bytes([self._next_seq(), 0x00]))
                            except Exception:
                                pass
                        continue

                    if fr.opcode == OP_CONTENT_SIZE and is_cmd:
                        if len(fr.data) < 5:
                            self._write_frame(0x00, OP_CONTENT_SIZE, bytes([0x01, fr.data[0] if fr.data else 0]))
                            return False, "Device sent malformed 0xE8 NotifyUpdateContentSize command"
                        req_seq = fr.data[0]
                        size_val = struct.unpack(">I", fr.data[1:5])[0]
                        cur_prog = struct.unpack(">I", fr.data[5:9])[0] if len(fr.data) >= 9 else 0
                        if size_val > 0:
                            content_size = size_val
                        sent_progress = cur_prog
                        last_activity = time.monotonic()
                        # Reply status=0, seq, no payload (`BluetoothOTAManager.java:316-318`)
                        self._write_frame(0x00, OP_CONTENT_SIZE, bytes([0x00, req_seq]))
                        if progress_cb and content_size > 0:
                            pct = max(8, min(96, int((sent_progress * 88) / content_size) + 8))
                            progress_cb(pct, f"Device preparing flash ({sent_progress // 1024} / {content_size // 1024} KB)")
                        continue

                    if fr.opcode == OP_BLOCK and is_cmd:
                        if len(fr.data) < 7:
                            req_seq = fr.data[0] if fr.data else 0
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, "Device sent malformed 0xE5 block request"
                        req_seq = fr.data[0]
                        blk_off, blk_len = struct.unpack(">IH", fr.data[1:7])
                        if blk_off == 0 and blk_len == 0:
                            # BluetoothOTAManager.java:519-523: read data over -> ack status=0, no data
                            last_activity = time.monotonic()
                            self._write_frame(0x00, OP_BLOCK, bytes([0x00, req_seq]))
                            done_pulling = True
                            break
                        if blk_len == 0:
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, (
                                f"Device requested zero-length non-terminal block "
                                f"(0xE5 offset={blk_off})"
                            )
                        if blk_off + blk_len > total_len:
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, (
                                f"Device requested out-of-bounds block (0xE5 offset={blk_off}, "
                                f"len={blk_len}, file_size={total_len})"
                            )
                        key = (blk_off, blk_len)
                        block_counts[key] = block_counts.get(key, 0) + 1
                        pull_requests += 1
                        requested_bytes += blk_len
                        if block_counts[key] > max_identical_blocks:
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, (
                                f"Device repeatedly requested the same firmware block "
                                f"(0xE5 offset={blk_off}, len={blk_len})"
                            )
                        if pull_requests > max_pull_requests or requested_bytes > max_requested_bytes:
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, "Device exceeded firmware block pull limit (no progress)"
                        chunk = firmware_bytes[blk_off : blk_off + blk_len]
                        if len(chunk) != blk_len:
                            self._write_frame(0x00, OP_BLOCK, bytes([0x01, req_seq]))
                            return False, f"Short firmware read at offset={blk_off} len={blk_len}"
                        last_activity = time.monotonic()
                        # BluetoothOTAManager$11.java:48-50: status=0, seq, blockData
                        self._write_frame(0x00, OP_BLOCK, bytes([0x00, req_seq]) + chunk)
                        sent_progress += blk_len
                        if progress_cb:
                            denom = max(content_size, total_len, 1)
                            pct = max(10, min(97, int((sent_progress * 87) / denom) + 8))
                            progress_cb(pct, f"Flashing firmware ({min(sent_progress, denom) // 1024} / {denom // 1024} KB)")
                        continue

                    self._note(fr)

            if _cancelled():
                return False, "OTA update cancelled safely"

            # 5. Step05: 0xE6 FirmwareUpdateStatus (`BluetoothOTAManager$12.java`)
            if progress_cb:
                progress_cb(98, "Verifying firmware checksum...")
            st_frames = self.transact(OP_STATUS, timeout=10.0)
            st_rsp = self._response(st_frames, OP_STATUS)
            if not st_rsp:
                return False, "Device did not respond to firmware status query (0xE6)"
            res_code = st_rsp[0]
            if res_code == 0:
                try:
                    self.transact(OP_REBOOT, b"\x00", timeout=2.0)
                except Exception:
                    pass
                completed = True
                if progress_cb:
                    progress_cb(100, "Firmware updated! Earbuds are rebooting.")
                return True, "Firmware updated successfully"
            if res_code == 128:  # 0x80: download resource finish
                if caps["double_backup"]:
                    completed = True
                    if progress_cb:
                        progress_cb(100, "Firmware updated! Earbuds are rebooting.")
                    return True, "Firmware resource update completed"
                return False, (
                    "Device requested second-stage bootloader reconnect (0xE6 code=128). "
                    "Single-backup reconnect is not supported on desktop — finish update in the phone app."
                )
            desc = self.E6_ERRORS.get(res_code, f"Unknown firmware status code ({res_code})")
            return False, f"Firmware verification failed (0xE6 code={res_code}): {desc}"
        except Exception as exc:
            desc = str(exc) or type(exc).__name__
            return False, f"Firmware update failed: {desc}"
        finally:
            if entered_ota and not completed:
                _safe_exit()

    # -- lifecycle -------------------------------------------------------

    def open(self) -> None:
        if self._tx and self._tx.is_open:
            return
        import transport as _transport

        try:
            self._tx = _transport.make_transport(self.port)
            self._tx.open()
            self.ser = getattr(self._tx, "_ser", self._tx)
        except Exception as exc:
            raise DeviceError(f"cannot open {self.port}: {exc}") from exc
        self._buf.clear()
        self._seq = 0

    def close(self) -> None:
        if self._tx:
            try:
                self._tx.close()
            except Exception:
                pass
            self._tx = None
        self.ser = None

    def __enter__(self) -> "SpaceBuds":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- wire ------------------------------------------------------------

    def _write_frame(self, flags: int, opcode: int, data: bytes) -> None:
        if not self._tx or not self._tx.is_open:
            raise DeviceError("port not open")
        frame = HEAD + bytes([flags, opcode, len(data) >> 8, len(data) & 0xFF]) + data + bytes([TAIL])
        try:
            self._tx.write(frame)
            try:
                import studio
                studio.PACKET_LOG.record("JL", "TX", opcode, data, flags=flags)
            except Exception:
                pass
        except Exception as exc:
            raise DeviceError(f"write failed: {exc}") from exc

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq = (self._seq + 1) & 0xFF
        return seq

    def _poll(self) -> list[Frame]:
        """Drain whatever complete frames are buffered right now."""
        if not self._tx or not self._tx.is_open:
            return []
        try:
            chunk = self._tx.read(4096, timeout=0.015)
            if chunk:
                self._buf.extend(chunk)
        except Exception as exc:
            raise DeviceError(f"read failed: {exc}") from exc

        frames = []
        while True:
            i = self._buf.find(HEAD)
            if i < 0:
                if len(self._buf) > 2:
                    del self._buf[: len(self._buf) - 2]
                return frames
            if i:
                del self._buf[:i]
            if len(self._buf) < 7:
                return frames
            flags = self._buf[3]
            opcode = self._buf[4]
            length = (self._buf[5] << 8) | self._buf[6]
            total = 7 + length + 1
            if len(self._buf) < total:
                return frames
            body = bytes(self._buf[7 : 7 + length])
            if self._buf[7 + length] != TAIL:
                del self._buf[:1]  # false header, resync
                continue
            del self._buf[:total]
            fr = Frame(flags, opcode, body)
            try:
                import studio
                direction = "NOTIFY" if (flags & FLAG_NOTIFY) else "RX"
                studio.PACKET_LOG.record("JL", direction, opcode, body, flags=flags)
            except Exception:
                pass
            frames.append(fr)

    def _read_for(self, seconds: float) -> list[Frame]:
        end = time.monotonic() + seconds
        out: list[Frame] = []
        while time.monotonic() < end:
            batch = self._poll()
            if batch:
                out.extend(batch)
                for f in batch:
                    self._note(f)
            else:
                time.sleep(0.008)
        return out

    def _note(self, frame: Frame) -> None:
        """Keep unsolicited traffic visible for debugging and state change detection."""
        if frame.opcode == OP_NOTIFY_SYS_INFO:
            self.notifications.append(frame)
        del self.notifications[:-16]

    # -- protocol --------------------------------------------------------

    def auth(self, timeout: float = 2.0) -> None:
        """Reset the session then hand over the seed the device expects."""
        self._write_frame(FLAG_CMD, OP_AUTH, bytes([0x01]))
        time.sleep(0.06)
        if not self._tx or not self._tx.is_open:
            raise DeviceError("port not open")
        try:
            self._tx.write(bytes([0x01]) + bytes(16))
        except Exception as exc:
            raise DeviceError(f"auth write failed: {exc}") from exc

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for frame in self._poll():
                self._note(frame)
                if frame.opcode == 0xC2:
                    return
            time.sleep(0.01)
        raise DeviceError("device did not accept the session (no auth reply)")

    def transact(self, opcode: int, param: bytes = b"", timeout: float = 1.2) -> list[Frame]:
        seq = self._next_seq()
        self._write_frame(FLAG_CMD, opcode, bytes([seq]) + param)

        deadline = time.monotonic() + timeout
        seen: list[Frame] = []
        matched: Frame | None = None
        while time.monotonic() < deadline:
            batch = self._poll()
            for frame in batch:
                self._note(frame)
                seen.append(frame)
                if matched is not None:
                    continue
                if frame.opcode != opcode or frame.is_notification:
                    continue
                if len(frame.data) < 2 or frame.data[1] != seq:
                    continue
                matched = frame
            if matched is not None:
                status = matched.data[0]
                if status:
                    raise DeviceError(f"opcode 0x{opcode:02x} rejected, status 0x{status:02x}")
                return seen
            time.sleep(0.008)
        raise DeviceError(f"timeout waiting for opcode 0x{opcode:02x} (seq {seq})")

    # -- device operations ----------------------------------------------

    @staticmethod
    def _response(frames: list[Frame], opcode: int) -> bytes | None:
        """Return the parameter block of the first successful reply to `opcode`."""
        for frame in frames:
            if frame.opcode == opcode and not frame.is_notification and len(frame.data) >= 2:
                return frame.data[2:]
        return None

    def read_voice_modes(self) -> dict[int, VoiceMode]:
        frames = self.transact(OP_GET_SYS_INFO, bytes([0xFF, 0x00, 0x00, 0x40, 0x00]))
        body = self._response(frames, OP_GET_SYS_INFO)
        if not body or body[:1] != b"\xff":
            return self.voice_modes
        blob = dict(parse_ltv(body[1:])).get(0x0E, b"")
        if not blob:
            return self.voice_modes
        count = blob[0]
        modes: dict[int, VoiceMode] = {}
        for i in range(count):
            raw = blob[1 + i * 9 : 1 + (i + 1) * 9]
            if len(raw) == 9:
                vm = VoiceMode.parse(raw)
                modes[vm.mode] = vm
        if modes:
            self.voice_modes = modes
        return self.voice_modes

    def read_anc(self) -> int | None:
        frames = self.transact(OP_GET_SYS_INFO, bytes([0xFF, 0x00, 0x00, 0x20, 0x00]))
        body = self._response(frames, OP_GET_SYS_INFO)
        if not body or body[:1] != b"\xff":
            return None
        raw = dict(parse_ltv(body[1:])).get(0x0D, b"")
        if len(raw) >= 9:
            return VoiceMode.parse(raw).mode
        return None

    def read_adv(self) -> dict[int, bytes]:
        frames = self.transact(OP_GET_ADV_INFO, b"\xff\xff\xff\xff", timeout=1.4)
        body = self._response(frames, OP_GET_ADV_INFO)
        attrs = dict(parse_ltv(body)) if body else {}
        if 10 in attrs and len(attrs[10]) >= 4:
            self.support_mask = int.from_bytes(attrs[10][:4], "big")
        if 0 in attrs and len(attrs[0]) >= 2:
            left, right = attrs[0][0], attrs[0][1]
            if 0 < left <= 100:
                self.battery["left"] = left
            if 0 < right <= 100:
                self.battery["right"] = right
            if len(attrs[0]) >= 3 and 0 < attrs[0][2] <= 100:
                self.battery["case"] = attrs[0][2]
        return attrs

    def read_game(self) -> bool | None:
        attrs = self.read_adv()
        raw = attrs.get(5, b"")
        if raw:
            return raw[0] == 2
        return None

    def set_anc(self, mode: int) -> None:
        if mode not in (ANC_OFF, ANC_ON, ANC_TRANSPARENCY):
            raise DeviceError(f"unsupported ANC mode {mode}")
        if not self.voice_modes:
            try:
                self.read_voice_modes()
            except DeviceError:
                pass
        descriptor = self.voice_modes.get(mode)
        if descriptor is None:
            descriptor = VoiceMode(mode, left_max=0x4000, right_max=0x4000,
                                   left_cur=0x4000, right_cur=0x4000)
        self.transact(OP_SET_SYS_INFO, b"\xff\x0a\x0d" + descriptor.encode(), timeout=1.4)
        # The device answers with a 0x09 notification and needs a moment to settle.
        self._read_for(0.25)

    def set_game(self, on: bool) -> None:
        self.transact(OP_SET_ADV_INFO, bytes([0x02, 0x05, 0x02 if on else 0x01]), timeout=1.4)
        self._read_for(0.25)

    # -- custom commands -------------------------------------------------

    def _custom_command(self, command: int, argument: int, timeout: float = 1.4) -> bytes:
        """Send a Jieli custom command and return its reported payload.

        The device answers 0xFF with a notification shaped
        ``<counter> <command> <value...>`` and then a normal response. The
        notification can arrive after the response, so keep listening until
        both have been seen.
        """
        seq = self._next_seq()
        self._write_frame(FLAG_CMD, OP_CUSTOM, bytes([seq, command, argument]))
        deadline = time.monotonic() + timeout
        payload: bytes | None = None
        acknowledged = False
        while time.monotonic() < deadline:
            for frame in self._poll():
                self._note(frame)
                if frame.opcode != OP_CUSTOM:
                    continue
                if frame.is_notification:
                    if len(frame.data) >= 2 and frame.data[-2] == command:
                        payload = bytes(frame.data[-2:])
                elif len(frame.data) >= 2 and frame.data[1] == seq:
                    if frame.data[0]:
                        raise DeviceError(
                            f"custom command 0x{command:02x} rejected, "
                            f"status 0x{frame.data[0]:02x}"
                        )
                    acknowledged = True
            if payload is not None and acknowledged:
                return payload
            time.sleep(0.008)
        if payload is not None:
            return payload
        raise DeviceError(f"device did not answer custom command 0x{command:02x}")

    def read_space_audio(self) -> bool:
        payload = self._custom_command(SPACE_AUDIO_CMD, 0)
        return payload[1] == 2

    def set_space_audio(self, on: bool) -> None:
        self._custom_command(SPACE_AUDIO_CMD, 2 if on else 1)
        self._read_for(0.2)

    # -- equalizer -------------------------------------------------------

    @staticmethod
    def _parse_eq_attr(raw: bytes) -> dict | None:
        if not raw:
            return None
        mode = raw[0] & 0x7F
        dynamic = bool(raw[0] & 0x80)
        if dynamic and len(raw) > 2:
            vals = list(raw[2 : 2 + raw[1]])
        else:
            vals = list(raw[1:11])
        signed = [v - 256 if v > 127 else v for v in vals]
        return {"mode": mode, "dynamic": dynamic, "values": signed}

    def read_eq(self) -> dict | None:
        frames = self.transact(
            OP_GET_SYS_INFO, bytes([0xFF, 0x00, 0x00, 0x00, 0x10]), timeout=1.6
        )
        body = self._response(frames, OP_GET_SYS_INFO)
        if not body or body[:1] != b"\xff":
            return None
        return self._parse_eq_attr(dict(parse_ltv(body[1:])).get(4, b""))

    def read_eq_presets(self) -> list[dict]:
        """Return the firmware preset table as [{mode, dynamic, values}, ...].

        Blob layout: band count, 2-byte frequency per band, then seven
        (mode + one signed value per band) slots, modes 0..6.
        """
        frames = self.transact(
            OP_GET_SYS_INFO, bytes([0xFF, 0x00, 0x00, 0x10, 0x00]), timeout=1.6
        )
        body = self._response(frames, OP_GET_SYS_INFO)
        if not body or body[:1] != b"\xff":
            return []
        blob = dict(parse_ltv(body[1:])).get(12, b"")
        if len(blob) < 1:
            return []
        bands = blob[0]
        offset = 1 + bands * 2
        presets = []
        for _ in range(7):
            if offset >= len(blob):
                break
            mode = blob[offset] & 0x7F
            dynamic = bool(blob[offset] & 0x80)
            vals = list(blob[offset + 1 : offset + 1 + bands])
            presets.append(
                {
                    "mode": mode,
                    "dynamic": dynamic,
                    "values": [v - 256 if v > 127 else v for v in vals],
                }
            )
            offset += bands + 1
        return presets

    def set_eq(self, mode: int, values: list[int] | None = None) -> None:
        # Modes 1-5 are the model's presets, 6 is custom, 7 is the hidden
        # artist preset, and 8 is Balance / speaker Game (catalog presets).
        if not 0 <= mode <= 8:
            raise DeviceError(f"unsupported EQ mode {mode}")
        curve = list(values or [0] * 10)
        if len(curve) != 10:
            raise DeviceError("EQ curve must have 10 values")
        curve = [max(-10, min(10, int(v))) & 0xFF for v in curve]
        self.transact(
            OP_SET_SYS_INFO,
            bytes([0xFF, 0x0C, 0x04, mode]) + bytes(curve),
            timeout=1.6,
        )
        self._read_for(0.45)

    # -- key settings ----------------------------------------------------

    def read_keys(self) -> list[dict]:
        attrs = self.read_adv()
        raw = attrs.get(2, b"")
        out = []
        for i in range(0, len(raw) - 2, 3):
            ear, gesture, action = raw[i], raw[i + 1], raw[i + 2]
            out.append(
                {
                    "ear": ear,
                    "ear_name": KEY_EAR_NAMES.get(ear, f"Key {ear}"),
                    "gesture": gesture,
                    "gesture_name": KEY_GESTURE_NAMES.get(gesture, f"Action {gesture}"),
                    "action": action,
                    "action_name": KEY_ACTION_NAMES.get(action, f"Function {action}"),
                }
            )
        return out

    @staticmethod
    def _pack_keys(entries: list[dict]) -> bytes:
        return b"".join(
            bytes([e["ear"] & 0xFF, e["gesture"] & 0xFF, e["action"] & 0xFF])
            for e in entries
        )

    def write_keys(self, entries: list[dict]) -> None:
        if not entries:
            raise DeviceError("key settings cannot be empty")
        raw = self._pack_keys(entries)
        self.transact(
            OP_SET_ADV_INFO, bytes([len(raw) + 1, 0x02]) + raw, timeout=1.6
        )
        self._read_for(0.35)

    def set_key(self, ear: int, gesture: int, action: int) -> list[dict]:
        if action not in KEY_ACTION_NAMES:
            raise DeviceError(f"unsupported key action {action}")
        entries = self.read_keys()
        target = next(
            (e for e in entries if e["ear"] == ear and e["gesture"] == gesture), None
        )
        if target is None:
            raise DeviceError(
                f"the device does not expose key {ear} gesture {gesture} for remapping"
            )
        target["action"] = action
        self.write_keys(entries)
        return self.read_keys()

    def set_key_mode(self, ear: int, mode: int) -> list[dict]:
        """Rewrite all three gestures of one ear to a control mode."""
        functions = key_mode_functions(ear, mode)
        entries = self.read_keys()
        for gesture, function in enumerate(functions, start=1):
            target = next(
                (e for e in entries if e["ear"] == ear and e["gesture"] == gesture),
                None,
            )
            if target is None:
                raise DeviceError(
                    f"the device does not expose key {ear} gesture {gesture} for remapping"
                )
            target["action"] = function
        self.write_keys(entries)
        return self.read_keys()

    # -- device info -----------------------------------------------------

    def read_target_info(self) -> dict:
        frames = self.transact(0x03, b"\xff\xff\xff\xff\x00", timeout=2.0)
        body = self._response(frames, 0x03)
        attrs = dict(parse_ltv(body)) if body else {}
        info: dict = {"raw": {str(k): v.hex(" ") for k, v in attrs.items()}}

        if 0 in attrs:
            info["protocol_version"] = attrs[0][0] if attrs[0] else None
        if 2 in attrs and len(attrs[2]) >= 8:
            info["bt_mac"] = format_mac(attrs[2])
            info["bt_profile"] = attrs[2][6]
            info["bt_status"] = attrs[2][7]
        if 5 in attrs:
            info["firmware"] = format_version(attrs[5])
        if 6 in attrs and attrs[6]:
            info["sdk_type"] = attrs[6][0]
        if 7 in attrs:
            info["uboot"] = format_version(attrs[7])
        if 8 in attrs and len(attrs[8]) >= 3:
            info["ota_settings"] = list(attrs[8][:3])
        if 9 in attrs and len(attrs[9]) >= 2:
            info["ota_state"] = list(attrs[9][:2])
        if 13 in attrs and len(attrs[13]) >= 4:
            info["mtu"] = list(attrs[13][:4])
        if 17 in attrs and len(attrs[17]) >= 7:
            info["ble_addr_type"] = attrs[17][0]
            info["ble_mac"] = format_mac(attrs[17][1:])
        if 19 in attrs and len(attrs[19]) >= 2:
            info["sys_expand"] = int.from_bytes(attrs[19][:2], "big")
        return info

    def read_state(self, retries: int = 2) -> dict:
        last: DeviceError | None = None
        for _ in range(retries):
            try:
                mode = self.read_anc()
                attrs = self.read_adv()
                game_raw = attrs.get(5, b"")
                game = (game_raw[0] == 2) if game_raw else None
                try:
                    space = self.read_space_audio()
                except DeviceError:
                    space = None
                dual_device = self.read_dual_device()
                if mode is not None and not self.voice_modes:
                    try:
                        self.read_voice_modes()
                    except DeviceError:
                        pass
                return {
                    "anc": mode,
                    "anc_label": ANC_LABEL.get(mode) if mode is not None else None,
                    "game": game,
                    "space": space,
                    "dual_device": dual_device,
                    "supported": self.support_mask,
                    "modes": sorted(self.voice_modes) or [ANC_OFF, ANC_ON, ANC_TRANSPARENCY],
                    "battery": dict(self.battery),
                }
            except DeviceError as exc:
                last = exc
                time.sleep(0.15)
        raise last or DeviceError("could not read device state")

    def connect(self) -> dict:
        self.open()
        self.auth()
        return self.read_state()


if __name__ == "__main__":
    import json
    import sys

    port = sys.argv[1] if len(sys.argv) > 1 else None
    with SpaceBuds(port) as buds:
        print(json.dumps(buds.connect(), indent=2))
