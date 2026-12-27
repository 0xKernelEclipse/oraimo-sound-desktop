"""Test whether EQ preset slots hold device-side curves or just store what is sent."""
import time
from jl_rcsp import OP_GET_SYS_INFO, OP_SET_SYS_INFO, SpaceBuds, parse_ltv

def read_eq(buds):
    frames = buds.transact(OP_GET_SYS_INFO, bytes([0xFF, 0, 0, 0x10, 0]), timeout=1.2)
    for f in frames:
        if f.opcode == OP_GET_SYS_INFO and not f.is_notification:
            body = f.data[2:]
            if body[:1] == b"\xff":
                raw = dict(parse_ltv(body[1:])).get(4, b"")
                if raw:
                    mode = raw[0] & 0x7F
                    vals = list(raw[1:11])
                    signed = [v - 256 if v > 127 else v for v in vals]
                    return mode, signed
    return None

buds = SpaceBuds(None)
buds.open(); buds.auth()
print("start:", read_eq(buds))
original = read_eq(buds)
for mode in range(0, 7):
    buds.transact(OP_SET_SYS_INFO, bytes([0xFF, 0x0C, 0x04, mode]) + bytes(10), timeout=1.4)
    time.sleep(0.4)
    print(f"set mode {mode} zeros -> read {read_eq(buds)}")
# restore
if original:
    mode, vals = original
    payload = bytes([mode]) + bytes([v & 0xFF for v in vals])
    buds.transact(OP_SET_SYS_INFO, bytes([0xFF, 0x0C, 0x04]) + payload, timeout=1.4)
    time.sleep(0.4)
    print("restored ->", read_eq(buds))
buds.close()
