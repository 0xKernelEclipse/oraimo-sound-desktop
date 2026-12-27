"""Probe whether the device accepts rewritten key settings."""

import time

from jl_rcsp import OP_GET_ADV_INFO, OP_SET_ADV_INFO, SpaceBuds, parse_ltv


def read_attrs(buds):
    frames = buds.transact(OP_GET_ADV_INFO, b"\xff\xff\xff\xff", timeout=1.6)
    for f in frames:
        if f.opcode == OP_GET_ADV_INFO and not f.is_notification:
            return dict(parse_ltv(f.data[2:]))
    return {}


buds = SpaceBuds(None)
buds.open()
buds.auth()

attrs = read_attrs(buds)
keys = attrs.get(2, b"")
print("keys before:", keys.hex(" "))
print("  triples:", [tuple(keys[i:i + 3]) for i in range(0, len(keys) - 2, 3)])

if len(keys) >= 18:
    payload = bytes([len(keys) + 1, 0x02]) + keys
    buds.transact(OP_SET_ADV_INFO, payload, timeout=1.6)
    time.sleep(0.4)
    print("after identical write:", read_attrs(buds).get(2, b"").hex(" "))

    changed = bytearray(keys)
    changed[2] = 7  # key 1, action 1 -> play/pause
    payload = bytes([len(changed) + 1, 0x02]) + bytes(changed)
    buds.transact(OP_SET_ADV_INFO, payload, timeout=1.6)
    time.sleep(0.4)
    now = read_attrs(buds).get(2, b"")
    print("after change:", now.hex(" "))
    print("  triples:", [tuple(now[i:i + 3]) for i in range(0, len(now) - 2, 3)])

    # restore
    payload = bytes([len(keys) + 1, 0x02]) + keys
    buds.transact(OP_SET_ADV_INFO, payload, timeout=1.6)
    time.sleep(0.4)
    print("restored:", read_attrs(buds).get(2, b"").hex(" "))

buds.close()
