"""Ask the buds which SysInfo attributes they actually support.

The request is GetSysInfo(function=0xFF, mask=u32). The device answers with LTV
items whose type equals the bit position of the requested mask, so asking for
0xFFFFFFFF enumerates the whole supported set in one go.
"""

import sys
import time

from jl_rcsp import OP_GET_SYS_INFO, SpaceBuds, parse_ltv

ATTR_NAMES = {
    0: "battery",
    1: "volume",
    2: "device info",
    4: "eq value",
    5: "browse file type",
    7: "light control",
    11: "high and bass",
    12: "eq preset",
    13: "current voice mode",
    14: "all voice modes",
    16: "fixed len data",
    19: "sound card status",
    20: "hearing assist",
    22: "smart no pick",
    23: "scene denoising",
    24: "wind noise detection",
    25: "vocal booster",
}


def dump(label, frames):
    print(f"\n=== {label} ===")
    found = False
    for frame in frames:
        if frame.opcode != OP_GET_SYS_INFO or frame.is_notification:
            continue
        status, seq, body = frame.data[0], frame.data[1], frame.data[2:]
        print(f"  status={status:02x} seq={seq} body={body.hex(' ')}")
        if status:
            continue
        payload = body[1:] if body[:1] == b"\xff" else body
        for typ, data in parse_ltv(payload):
            found = True
            print(f"    attr {typ:2d} ({ATTR_NAMES.get(typ, '?'):18s}) len={len(data):2d} {data.hex(' ')}")
    if not found:
        print("  (no attributes)")


def main():
    buds = SpaceBuds(sys.argv[1] if len(sys.argv) > 1 else None)
    buds.open()
    buds.auth()
    print(f"port {buds.port}")

    for label, mask in (
        ("ALL 0xFFFFFFFF", 0xFFFFFFFF),
        ("band 0x0000FFFF", 0x0000FFFF),
        ("band 0xFFFF0000", 0xFFFF0000),
        ("battery 0x1", 0x1),
        ("volume 0x2", 0x2),
        ("eq preset+value 0x1010", 0x1010),
        ("high and bass 0x800", 0x800),
        ("light 0x80", 0x80),
        ("fixed len 0x10000", 0x10000),
    ):
        frames = buds.transact(OP_GET_SYS_INFO, bytes([0xFF]) + mask.to_bytes(4, "big"), timeout=1.6)
        dump(label, frames)
        time.sleep(0.2)

    buds.close()


if __name__ == "__main__":
    main()
