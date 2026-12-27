"""Probe which key actions the firmware accepts, and whether long-press rows exist."""

import time

from jl_rcsp import OP_GET_ADV_INFO, OP_SET_ADV_INFO, SpaceBuds, parse_ltv

ACTION_NAMES = {
    0: "None", 1: "Call back", 2: "Assistant", 3: "Last track", 4: "Next track",
    5: "Volume +", 6: "Volume -", 7: "Play/Pause", 8: "Game mode", 9: "ANC switch",
    10: "Hand up call", 11: "Reject call", 12: "Voice control",
}


def read_attrs(buds):
    frames = buds.transact(OP_GET_ADV_INFO, b"\xff\xff\xff\xff", timeout=1.6)
    for f in frames:
        if f.opcode == OP_GET_ADV_INFO and not f.is_notification:
            return dict(parse_ltv(f.data[2:]))
    return {}


def read_keys(buds):
    return read_attrs(buds).get(2, b"")


def write_keys(buds, raw):
    payload = bytes([len(raw) + 1, 0x02]) + raw
    buds.transact(OP_SET_ADV_INFO, payload, timeout=1.6)
    time.sleep(0.35)


def triples(raw):
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]


buds = SpaceBuds(None)
buds.open()
buds.auth()
time.sleep(0.2)
buds._read_for(0.2)

original = read_keys(buds)
print("original:", original.hex(" "), triples(original))

print("\n=== action acceptance on left single click ===")
for action in range(13):
    changed = bytearray(original)
    changed[2] = action
    try:
        write_keys(buds, bytes(changed))
        now = read_keys(buds)
        got = triples(now)
        accepted = any(t == (1, 1, action) for t in got)
        print(f"  action {action:2d} {ACTION_NAMES.get(action, '?'):14s}: {'STUCK' if accepted else 'REJECTED'} -> {got[:1]}")
    except Exception as exc:
        print(f"  action {action:2d} {ACTION_NAMES.get(action, '?'):14s}: ERROR {exc}")

write_keys(buds, original)
print("\nrestored:", triples(read_keys(buds)))

print("\n=== long-press entries ===")
extended = original + bytes([1, 4, 7, 2, 4, 7, 1, 5, 0, 2, 5, 0])
try:
    write_keys(buds, extended)
    now = read_keys(buds)
    print("after append:", now.hex(" "), triples(now))
except Exception as exc:
    print("append failed:", exc)

write_keys(buds, original)
print("restored:", triples(read_keys(buds)))
buds.close()
