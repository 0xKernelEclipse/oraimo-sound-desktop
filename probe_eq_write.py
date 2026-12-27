"""Verify EQ write semantics on the real buds: preset mode vs custom curve."""

import time

from jl_rcsp import OP_GET_SYS_INFO, OP_SET_SYS_INFO, SpaceBuds, parse_ltv


def read_eq(buds):
    frames = buds.transact(OP_GET_SYS_INFO, bytes([0xFF, 0x00, 0x00, 0x00, 0x10]), timeout=1.6)
    for f in frames:
        if f.opcode == OP_GET_SYS_INFO and not f.is_notification:
            body = f.data[2:]
            if body[:1] != b"\xff":
                continue
            raw = dict(parse_ltv(body[1:])).get(4)
            if raw:
                mode = raw[0] & 0x7F
                dynamic = bool(raw[0] & 0x80)
                if dynamic and len(raw) > 1:
                    vals = list(raw[2:2 + raw[1]])
                else:
                    vals = list(raw[1:11])
                signed = [v - 256 if v > 127 else v for v in vals]
                return mode, signed
    return None


def write_eq(buds, mode, values):
    payload = bytes([0xFF, 0x0C, 0x04, mode]) + bytes([v & 0xFF for v in values])
    buds.transact(OP_SET_SYS_INFO, payload, timeout=1.6)
    time.sleep(0.5)


buds = SpaceBuds(None)
buds.open()
buds.auth()
time.sleep(0.2)
buds._read_for(0.2)

start = read_eq(buds)
print("start:", start)
if start is None:
    raise SystemExit("could not read EQ")

tests = [
    ("preset mode 1, flat", 1, [0] * 10),
    ("preset mode 3, +3 bass", 3, [3, 3, 3, 0, 0, 0, 0, 0, 0, 0]),
]
for label, mode, vals in tests:
    write_eq(buds, mode, vals)
    got = read_eq(buds)
    print(f"{label}: wrote mode={mode} {vals} -> read {got}")

print("custom mode 6 +5..-5")
write_eq(buds, 6, [5, 4, 3, 2, 1, 0, -1, -2, -3, -4])
print("  read:", read_eq(buds))

# restore
mode, vals = start
write_eq(buds, mode, vals)
print("restored:", read_eq(buds))
buds.close()
