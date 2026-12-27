"""Read the device's own curve for every preset mode."""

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
                vals = list(raw[2:2 + raw[1]]) if dynamic else list(raw[1:11])
                return mode, [v - 256 if v > 127 else v for v in vals]
    return None


def set_mode(buds, mode):
    buds.transact(OP_SET_SYS_INFO, bytes([0xFF, 0x0C, 0x04, mode]) + bytes(10), timeout=1.6)
    time.sleep(0.45)


buds = SpaceBuds(None)
buds.open()
buds.auth()
start = read_eq(buds)
print("start:", start)

for mode in range(7):
    set_mode(buds, mode)
    print(f"mode {mode}: {read_eq(buds)}")

if start:
    set_mode(buds, start[0])
    print("restored mode:", read_eq(buds))
buds.close()
