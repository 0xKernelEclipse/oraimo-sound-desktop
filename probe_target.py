"""Probe individual TargetInfo attributes: name, version, product info."""

from jl_rcsp import SpaceBuds, parse_ltv

b = SpaceBuds(None)
b.open()
b.auth()
for attr in (0, 2, 5, 10, 13, 16, 17, 19):
    mask = 1 << attr
    frames = b.transact(0x03, bytes([0xFF]) + mask.to_bytes(4, "big") + bytes([0]), timeout=1.4)
    got = None
    for f in frames:
        if f.opcode == 0x03 and not f.is_notification:
            got = f.data[2:]
    print(f"attr {attr:2d} mask {mask:08x}: {got.hex(' ') if got else None}")
    if got:
        for t, d in parse_ltv(got):
            print(f"    type {t}: {d.hex(' ')}")
b.close()
