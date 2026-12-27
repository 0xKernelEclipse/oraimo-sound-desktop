"""Dump TargetInfo + EQ attributes so the client can mirror the app exactly."""

import sys

from jl_rcsp import OP_GET_SYS_INFO, SpaceBuds, parse_ltv

INFO_NAMES = {
    0: "protocol version",
    1: "system info",
    2: "classic bt info",
    3: "ai platform",
    4: "function configuration",
    5: "version",
    6: "sdk type",
    7: "uboot version",
    8: "ota settings",
    9: "ota state",
    10: "product info (vid/pid/uid)",
    11: "auth key",
    12: "project code",
    13: "protocol mtu",
    14: "allow connect",
    16: "name",
    17: "ble info",
    18: "transmitter info",
    19: "sys expand func",
}

EQ_PRESET_NAMES = ["Standard", "Rock", "Popular", "Classical", "Jazz", "Country", "Custom"]


def show(label, body, leading_ff):
    print(f"\n=== {label} ===")
    print("  raw:", body.hex(" "))
    payload = body[1:] if leading_ff and body[:1] == b"\xff" else body
    for typ, data in parse_ltv(payload):
        print(f"  attr {typ:2d} {INFO_NAMES.get(typ, ''):30s} {data.hex(' ')}")


def parse_eq_preset(data):
    bands = data[0]
    freqs = [int.from_bytes(data[1 + i * 2: 3 + i * 2], "big") for i in range(bands)]
    print(f"  bands={bands} freqs={freqs}")
    off = 1 + bands * 2
    for _ in range(7):
        mode = data[off] & 0x7F
        dynamic = bool(data[off] & 0x80)
        vals = list(data[off + 1: off + 1 + bands])
        print(f"  preset mode={mode} dynamic={dynamic} values={vals}")
        off += bands + 1


def parse_eq_value(data):
    mode = data[0] & 0x7F
    dynamic = bool(data[0] & 0x80)
    if dynamic:
        vals = list(data[2: 2 + data[1]])
    else:
        vals = list(data[1:11])
    signed = [v - 256 if v > 127 else v for v in vals]
    print(f"  mode={mode} ({EQ_PRESET_NAMES[mode] if mode < 7 else '?'}) dynamic={dynamic} raw={vals} signed={signed}")


def main():
    buds = SpaceBuds(sys.argv[1] if len(sys.argv) > 1 else None)
    buds.open()
    buds.auth()
    print(f"port {buds.port}")

    frames = buds.transact(0x03, b"\xff\xff\xff\xff\x00", timeout=2.0)
    for f in frames:
        if f.opcode == 0x03 and not f.is_notification:
            show("TARGET INFO (all)", f.data[2:], False)
            break

    for label, mask, parser in (
        ("EQ PRESET 0x1000", 0x1000, parse_eq_preset),
        ("EQ VALUE 0x0010", 0x0010, parse_eq_value),
    ):
        frames = buds.transact(OP_GET_SYS_INFO, b"\xff" + mask.to_bytes(4, "big"), timeout=1.6)
        for f in frames:
            if f.opcode == OP_GET_SYS_INFO and not f.is_notification and len(f.data) >= 2:
                body = f.data[2:]
                print(f"\n=== {label} ===")
                print("  raw:", body.hex(" "))
                payload = body[1:] if body[:1] == b"\xff" else body
                for typ, data in parse_ltv(payload):
                    print(f"  attr {typ} len={len(data)}")
                    parser(data)
    buds.close()


if __name__ == "__main__":
    main()
