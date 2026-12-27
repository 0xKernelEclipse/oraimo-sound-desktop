"""Cross-platform unit & protocol tests for catalog, transport, Bluetrum AB Mate, JieLi OTA, and cloud API."""

from __future__ import annotations

import pathlib
import struct
import unittest

import bluetrum_abmate
import catalog
import jl_rcsp
import ota
import transport


class _FakeTransport(transport.ByteTransport):
    def __init__(self):
        self.port_label = "mock://test"
        self.rx = bytearray()
        self.tx = []
        self._open = True

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> None:
        self._open = True

    def close(self) -> None:
        self._open = False

    def write(self, data: bytes) -> int:
        self.tx.append(data)
        return len(data)

    def read(self, size: int = 4096, timeout: float | None = None) -> bytes:
        chunk = bytes(self.rx[:size])
        del self.rx[:size]
        return chunk


class CatalogAndBeaconTests(unittest.TestCase):
    def test_all_catalog_assets_exist(self):
        ui_dir = pathlib.Path(__file__).resolve().parent / "ui"
        self.assertGreaterEqual(len(catalog.PRODUCTS), 50)
        for p in catalog.PRODUCTS:
            self.assertIn(p["chip"], ("JL", "BT"))
            self.assertTrue(p["ota_tn"])
            self.assertGreaterEqual(len(p["variants"]), 1)
            for v in p["variants"]:
                for k in ("case_img", "left_img", "right_img"):
                    self.assertTrue((ui_dir / v[k]).exists(), f"Missing {v[k]} for {p['device_type']}")

    def test_ble_beacon_live_spacebuds_neo_plus(self):
        # Captured live advertisement from SpaceBuds Neo+
        raw = bytes.fromhex("41 25 00 a5 49 72 bc d4 77 00")
        b = catalog.decode_ble_beacon({0x0942: raw})
        self.assertIsNotNone(b)
        self.assertEqual(b.product_id, 37)
        self.assertEqual(b.device_type, 3231)
        self.assertEqual(b.classic_mac, "08:E4:DF:11:79:DA")
        self.assertEqual(b.color_index, 0)

    def test_ble_beacon_color_minus_one_rule(self):
        # PID 12294 (0x3006 -> BoomPop Air+ 316): DATA_9_MINUS_1_MIN_0
        raw = bytes([0x41]) + (12294).to_bytes(2, "little") + bytes(b ^ 0xAD for b in b"\x11\x22\x33\x44\x55\x66") + bytes([3])
        b = catalog.decode_ble_beacon({0x0942: raw})
        self.assertIsNotNone(b)
        self.assertEqual(b.device_type, 316)
        self.assertEqual(b.color_index, 2)


class BluetrumProtocolTests(unittest.TestCase):
    def test_fragment_encode_and_parse_roundtrip(self):
        payload = bytes(range(60))
        frames, next_seq = bluetrum_abmate.encode_frames(0, 0x27, bluetrum_abmate.CMD_TYPE_RESPONSE, payload, max_payload=20)
        self.assertEqual(len(frames), 3)
        self.assertEqual(next_seq, 3)

        parser = bluetrum_abmate.AbMateParser()
        # Feed byte-wise across fragments
        out = []
        out.extend(parser.feed(frames[0][:3]))
        self.assertEqual(out, [])
        out.extend(parser.feed(frames[0][3:] + frames[1] + frames[2]))
        self.assertEqual(len(out), 1)
        seq, cmd, ctype, decoded = out[0]
        self.assertEqual(cmd, 0x27)
        self.assertEqual(ctype, bluetrum_abmate.CMD_TYPE_RESPONSE)
        self.assertEqual(decoded, payload)

    def test_read_state_and_321_eq_offset(self):
        dev = bluetrum_abmate.BluetrumDevice(target="mock", device_type=105)
        tx = _FakeTransport()
        dev._tx = tx

        # Build simulated DeviceInfo response TLVs: power(85/90/50), fw 1.0.4, eq mode 2, anc 1
        eq_bytes = bytes([10, 2]) + bytes([4, 3, 2, 0, 254, 253, 254, 0, 2, 3])
        tlv = (
            bytes([1, 3, 85, 0x80 | 90, 50])
            + bytes([2, 3, 1, 0, 4])
            + bytes([4, len(eq_bytes)]) + eq_bytes
            + bytes([12, 1, 1])
            + bytes([8, 1, 1])
        )
        frames, _ = bluetrum_abmate.encode_frames(0, 0x27, bluetrum_abmate.CMD_TYPE_RESPONSE, tlv)
        tx.rx.extend(b"".join(frames))
        st = dev.read_state()
        self.assertEqual(st["battery"], {"left": 85, "right": 90, "case": 50})
        self.assertTrue(st["charging"]["right"])
        self.assertEqual(st["version"], "v1.0.4")
        self.assertEqual(st["anc"], 1)
        self.assertTrue(st["game_mode"])
        self.assertEqual(st["eq"]["mode"], 2)
        self.assertEqual(st["eq"]["values"][4], -2)

        # Verify OTW_321 +8 offset on custom EQ write
        dev321 = bluetrum_abmate.BluetrumDevice(target="mock", device_type=321)
        tx321 = _FakeTransport()
        dev321._tx = tx321
        ack, _ = bluetrum_abmate.encode_frames(0, bluetrum_abmate.CMD_EQ, bluetrum_abmate.CMD_TYPE_RESPONSE, b"\x00")
        tx321.rx.extend(b"".join(ack))
        self.assertTrue(dev321.set_eq_custom([-2, 0, 3, 0, 0, 0, 0, 0, 0, 0], custom_index=1))
        sent = tx321.tx[0]
        # 5 byte header + [10, 33, 6, 8, 11, ...]
        self.assertEqual(sent[5], 10)
        self.assertEqual(sent[6], 33)
        self.assertEqual(list(sent[7:10]), [6, 8, 11])

        # Verify Bluetrum Dual Device command (0x33, [1, 2, 1/0])
        tx_dual = _FakeTransport()
        dev._tx = tx_dual
        ack_d, _ = bluetrum_abmate.encode_frames(0, bluetrum_abmate.CMD_DUAL_DEVICE, bluetrum_abmate.CMD_TYPE_RESPONSE, b"\x01\x01\x00")
        tx_dual.rx.extend(b"".join(ack_d))
        self.assertTrue(dev.set_dual_device(True))
        self.assertEqual(tx_dual.tx[0][1], 0x33)
        self.assertEqual(list(tx_dual.tx[0][5:8]), [1, 2, 1])


class JieLiOtaTests(unittest.TestCase):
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

    @staticmethod
    def _mk_frame(flags: int, opcode: int, data: bytes) -> bytes:
        return jl_rcsp.HEAD + bytes([flags, opcode, len(data) >> 8, len(data) & 0xFF]) + data + bytes([jl_rcsp.TAIL])

    def test_jieli_rcsp_ota_pull_transfer_double_backup(self):
        # 20-byte firmware image; matches APK: INBOUND 0xE8, INBOUND 0xE5, 0xE6=0 -> 0xE7
        fw = b"0123456789ABCDEFGHIJ"
        progress_updates = []
        mk = self._mk_frame

        class _ScriptedJieLiTransport(_FakeTransport):
            def __init__(self):
                super().__init__()
                self.block_stage = 0
                self.saw_e8_reply = False
                self.saw_reboot = False

            def write(self, data: bytes) -> int:
                super().write(data)
                op = data[4]
                seq = data[7] if len(data) > 7 else 0
                if op == 0xE1:
                    self.rx.extend(mk(0x00, 0xE1, bytes([0x00, seq]) + struct.pack(">IH", 4, 4)))
                elif op == 0xE2:
                    assert data[8:-1] == fw[4:8]
                    self.rx.extend(mk(0x00, 0xE2, bytes([0x00, seq, 0x00])))
                elif op == 0xE3:
                    self.rx.extend(mk(0x00, 0xE3, bytes([0x00, seq, 0x00])))
                    # Device sends INBOUND 0xE8 NotifyUpdateContentSize (flags=0xC0)
                    self.rx.extend(mk(0xC0, 0xE8, bytes([1]) + struct.pack(">II", len(fw), 0)))
                elif op == 0xE8:
                    # Must be host RESPONSE (flags=0x00, status=0, seq=1)
                    assert data[3] == 0x00 and data[7:-1] == b"\x00\x01", data.hex(" ")
                    self.saw_e8_reply = True
                    # Device now pulls block 0..8
                    self.rx.extend(mk(0xC0, 0xE5, bytes([2]) + struct.pack(">IH", 0, 8)))
                elif op == 0xE5 and self.block_stage == 0:
                    self.block_stage = 1
                    assert data[3] == 0x00 and data[7:-1] == b"\x00\x02" + fw[0:8]
                    self.rx.extend(mk(0xC0, 0xE5, bytes([3]) + struct.pack(">IH", 8, 12)))
                elif op == 0xE5 and self.block_stage == 1:
                    self.block_stage = 2
                    assert data[3] == 0x00 and data[7:-1] == b"\x00\x03" + fw[8:20]
                    self.rx.extend(mk(0xC0, 0xE5, bytes([4]) + struct.pack(">IH", 0, 0)))
                elif op == 0xE5 and self.block_stage == 2:
                    self.block_stage = 3
                    assert data[3] == 0x00 and data[7:-1] == b"\x00\x04"
                elif op == 0xE6:
                    self.rx.extend(mk(0x00, 0xE6, bytes([0x00, seq, 0x00])))
                elif op == 0xE7:
                    self.saw_reboot = True
                    self.rx.extend(mk(0x00, 0xE7, bytes([0x00, seq])))
                return len(data)

        tx = _ScriptedJieLiTransport()
        buds = self._mk_buds(tx)
        ok, msg = buds.run_ota(
            fw,
            target_info={"ota_settings": [1, 0, 0], "ota_state": [0, 0]},
            progress_cb=lambda pct, txt: progress_updates.append((pct, txt)),
        )
        self.assertTrue(ok, msg)
        self.assertTrue(tx.saw_e8_reply)
        self.assertTrue(tx.saw_reboot)
        self.assertTrue(any(pct == 100 for pct, _ in progress_updates), progress_updates)

    def test_jieli_single_backup_hard_blocked(self):
        # Exact TargetInfo attr 8 from live SpaceBuds Neo+: [0, 1, 1] (single-backup + bootloader)
        tx = _FakeTransport()
        buds = self._mk_buds(tx)
        ok, msg = buds.run_ota(
            b"X" * 64,
            target_info={"ota_settings": [0, 1, 1], "ota_state": [0, 0]},
            device_type=3231,
        )
        self.assertFalse(ok)
        self.assertIn("single-backup", msg.lower())
        self.assertEqual(tx.tx, [], "Must NOT send a single byte to single-backup device!")

    def test_jieli_e6_code_6_is_failure_not_success(self):
        fw = b"0123456789ABCDEF"
        mk = self._mk_frame

        class _Err6Transport(_FakeTransport):
            def write(self, data: bytes) -> int:
                super().write(data)
                op = data[4]
                seq = data[7] if len(data) > 7 else 0
                if op == 0xE1:
                    self.rx.extend(mk(0x00, 0xE1, bytes([0x00, seq]) + struct.pack(">IH", 0, 4)))
                elif op == 0xE2:
                    self.rx.extend(mk(0x00, 0xE2, bytes([0x00, seq, 0x00])))
                elif op == 0xE3:
                    self.rx.extend(mk(0x00, 0xE3, bytes([0x00, seq, 0x00])))
                    self.rx.extend(mk(0xC0, 0xE5, bytes([1]) + struct.pack(">IH", 0, 0)))
                elif op == 0xE6:
                    # Code 6 is "Data length error (16393)" — MUST FAIL!
                    self.rx.extend(mk(0x00, 0xE6, bytes([0x00, seq, 6])))
                return len(data)

        buds = self._mk_buds(_Err6Transport())
        ok, msg = buds.run_ota(fw, target_info={"ota_settings": [1, 0, 0]})
        self.assertFalse(ok)
        self.assertIn("16393", msg)

    def test_jieli_e2_error_codes_mapped(self):
        fw = b"0123456789ABCDEF"
        mk = self._mk_frame

        class _RejectTransport(_FakeTransport):
            def write(self, data: bytes) -> int:
                super().write(data)
                op = data[4]
                seq = data[7] if len(data) > 7 else 0
                if op == 0xE1:
                    self.rx.extend(mk(0x00, 0xE1, bytes([0x00, seq]) + struct.pack(">IH", 0, 4)))
                elif op == 0xE2:
                    self.rx.extend(mk(0x00, 0xE2, bytes([0x00, seq, 7])))
                return len(data)

        buds = self._mk_buds(_RejectTransport())
        ok, msg = buds.run_ota(fw, target_info={"ota_settings": [1, 0, 0]})
        self.assertFalse(ok)
        self.assertIn("16404", msg)

    def test_bluetrum_ota_ack_and_timeout_and_tws_disconnect(self):
        fw = b"B" * 300

        # 1. Happy path: 0xA0 -> 0xA1 -> 0xA2 -> 0xA3(0) -> next block -> 0xA3(-1)
        class _BtOkTransport(_FakeTransport):
            def __init__(self):
                super().__init__()
                self.block = 0

            def write(self, data: bytes) -> int:
                super().write(data)
                cmd = data[1]
                if cmd == bluetrum_abmate.CMD_OTA_INFO:
                    # Verify default fw_ver_int is -1 (0xFFFFFFFF)
                    assert data[5:9] == b"\xff\xff\xff\xff", data[5:9].hex()
                    resp = struct.pack("<IIB", 0, 200, 1)
                    fr, _ = bluetrum_abmate.encode_frames(0, cmd, bluetrum_abmate.CMD_TYPE_RESPONSE, resp)
                    self.rx.extend(b"".join(fr))
                elif cmd == bluetrum_abmate.CMD_OTA_START:
                    self.block += 1
                    state = 0 if self.block == 1 else 0xFF  # -1 finish on 2nd block
                    fr, _ = bluetrum_abmate.encode_frames(0, bluetrum_abmate.CMD_OTA_STATE, bluetrum_abmate.CMD_TYPE_NOTIFY, bytes([state]))
                    self.rx.extend(b"".join(fr))
                return len(data)

        dev = bluetrum_abmate.BluetrumDevice(target="mock", device_type=105)
        dev._tx = _BtOkTransport()
        ok, msg = dev.run_ota(fw, block_timeout_s=0.5)
        self.assertTrue(ok, msg)

        # 2. Missing ACK MUST abort safely instead of blasting next block!
        class _BtSilentTransport(_FakeTransport):
            def __init__(self):
                super().__init__()
                self.starts = 0

            def write(self, data: bytes) -> int:
                super().write(data)
                cmd = data[1]
                if cmd == bluetrum_abmate.CMD_OTA_INFO:
                    resp = struct.pack("<IIB", 0, 100, 1)
                    fr, _ = bluetrum_abmate.encode_frames(0, cmd, bluetrum_abmate.CMD_TYPE_RESPONSE, resp)
                    self.rx.extend(b"".join(fr))
                elif cmd == bluetrum_abmate.CMD_OTA_START:
                    self.starts += 1
                return len(data)

        silent = _BtSilentTransport()
        dev._tx = silent
        ok, msg = dev.run_ota(fw, block_timeout_s=0.2)
        self.assertFalse(ok)
        self.assertIn("ACK", msg)
        self.assertEqual(silent.starts, 1, "Must stop after 1st block when no 0xA3 ACK arrives!")

        # 3. TWS disconnect (0x80 == signed -128) MUST fail loudly!
        class _BtTwsDropTransport(_FakeTransport):
            def write(self, data: bytes) -> int:
                super().write(data)
                cmd = data[1]
                if cmd == bluetrum_abmate.CMD_OTA_INFO:
                    resp = struct.pack("<IIB", 0, 150, 1)
                    fr, _ = bluetrum_abmate.encode_frames(0, cmd, bluetrum_abmate.CMD_TYPE_RESPONSE, resp)
                    self.rx.extend(b"".join(fr))
                elif cmd == bluetrum_abmate.CMD_OTA_START:
                    fr, _ = bluetrum_abmate.encode_frames(0, bluetrum_abmate.CMD_OTA_STATE, bluetrum_abmate.CMD_TYPE_NOTIFY, bytes([0x80]))
                    self.rx.extend(b"".join(fr))
                return len(data)

        dev._tx = _BtTwsDropTransport()
        ok, msg = dev.run_ota(fw, block_timeout_s=0.5)
        self.assertFalse(ok)
        self.assertIn("TWS", msg)

    def test_ota_safety_gates(self):
        # Empty current version MUST NEVER trigger update
        self.assertFalse(ota.compare_versions("", "v9.9.9"))
        self.assertTrue(ota.compare_versions("0.1.0.8", "0.1.0.9"))
        self.assertFalse(ota.compare_versions("0.1.0.8", "0.1.0.8"))
        self.assertFalse(ota.compare_versions("0.1.0.9", "0.1.0.8"))

        # URL allowlist
        self.assertTrue(ota.validate_ota_url("https://audio.oraimo.com/u/fw.ufw")[0])
        self.assertFalse(ota.validate_ota_url("http://audio.oraimo.com/u/fw.ufw")[0])
        self.assertFalse(ota.validate_ota_url("https://evil.example.com/fw.ufw")[0])

        # Chip <-> extension check
        self.assertTrue(ota.validate_firmware_extension("https://audio.oraimo.com/fw.ufw", "JL")[0])
        self.assertFalse(ota.validate_firmware_extension("https://audio.oraimo.com/fw.fot", "JL")[0])
        self.assertTrue(ota.validate_firmware_extension("https://audio.oraimo.com/fw.fot", "BT")[0])
        self.assertFalse(ota.validate_firmware_extension("https://audio.oraimo.com/fw.ufw", "BT")[0])

        # Battery MUST be strictly > 20 (20% rejected, 21% accepted)
        self.assertFalse(ota.validate_battery_preflight({"left": 20, "right": 80}, 3231, "in_ear")[0])
        self.assertFalse(ota.validate_battery_preflight({"left": 80, "right": 0}, 3231, "in_ear")[0])
        self.assertTrue(ota.validate_battery_preflight({"left": 21, "right": 21}, 3231, "in_ear")[0])

        # Confirmed=False rejected
        mgr = ota.OtaJobManager()
        res = mgr.start_update(
            dev_getter=lambda: None,
            pause_poll_cb=lambda p: None,
            ota_tn="323",
            current_version="v0.0.1",
            battery={"left": 90, "right": 90},
            form_factor="in_ear",
            confirmed=False,
        )
        self.assertFalse(res["ok"])
        self.assertIn("confirmation", res["error"].lower())

    def test_jieli_dual_device_opcode_0x0a(self):
        class _DualTransport(_FakeTransport):
            def __init__(self):
                super().__init__()
                self.val = 1

            @staticmethod
            def _mk(flags: int, opcode: int, data: bytes) -> bytes:
                return jl_rcsp.HEAD + bytes([flags, opcode, len(data) >> 8, len(data) & 0xFF]) + data + bytes([jl_rcsp.TAIL])

            def write(self, data: bytes) -> int:
                super().write(data)
                if data[4] == 0xFF:
                    seq, cmd, arg = data[7], data[8], data[9]
                    if cmd == 0x0A:
                        if arg in (1, 2):
                            self.val = arg
                        self.rx.extend(self._mk(0x80, 0xFF, bytes([0x03, 0x0A, self.val])))
                        self.rx.extend(self._mk(0x00, 0xFF, bytes([0x00, seq])))
                return len(data)

        buds = self._mk_buds(_DualTransport())
        self.assertIs(buds.read_dual_device(), False)
        buds.set_dual_device(True)
        self.assertIs(buds.read_dual_device(), True)
        buds.set_dual_device(False)
        self.assertIs(buds.read_dual_device(), False)


class CloudAndPagTests(unittest.TestCase):
    def test_live_ota_cloud_check_and_pag_download(self):
        # 323 has live v0.0.8 update vs v0.0.1
        res_323 = ota.check_firmware("323", current_version="v0.0.1")
        self.assertTrue(res_323["ok"], res_323)
        self.assertTrue(res_323["has_update"], res_323)
        self.assertTrue(res_323["file_link"].startswith("https://"))

        # 323P (SpaceBuds Neo+) cloud query succeeds and accurately reports no update
        res_323p = ota.check_firmware("323P", current_version="v1.1.0.2")
        self.assertTrue(res_323p["ok"], res_323p)
        self.assertEqual(res_323p["cloud_id"], 37)
        self.assertFalse(res_323p["has_update"])

        # Live PAG fetch & cache
        pag_bytes = ota.get_pag_file("0x0025_1.pag")
        self.assertIsNotNone(pag_bytes)
        self.assertGreater(len(pag_bytes), 500_000)

    def test_transport_enumeration(self):
        ports = transport.list_serial_ports()
        self.assertIsInstance(ports, list)


if __name__ == "__main__":
    unittest.main(verbosity=2)
