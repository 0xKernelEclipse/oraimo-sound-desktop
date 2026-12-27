"""Dump every ADV info attribute the device returns, raw."""

import sys

from jl_rcsp import OP_GET_ADV_INFO, SpaceBuds, parse_ltv

NAMES = {
    0: "battery",
    1: "device name",
    2: "key settings (key,action,function)*",
    3: "led settings (scene,effect)*",
    4: "mic channel",
    5: "work model / game mode",
    6: "vid/pid/uid",
    7: "timestamp",
    10: "anc support bitmap",
}


def main():
    buds = SpaceBuds(sys.argv[1] if len(sys.argv) > 1 else None)
    buds.open()
    buds.auth()
    print(f"port {buds.port}")
    frames = buds.transact(OP_GET_ADV_INFO, b"\xff\xff\xff\xff", timeout=1.8)
    for f in frames:
        if f.opcode != OP_GET_ADV_INFO or f.is_notification:
            continue
        body = f.data[2:]
        print("raw:", body.hex(" "))
        for typ, data in parse_ltv(body):
            print(f"  type {typ:2d} {NAMES.get(typ, '?'):32s} len={len(data):2d} {data.hex(' ')}")
            if typ == 0 and len(data) >= 3:
                print(f"    left={data[0]}% right={data[1]}% case={data[2]}%")
            if typ == 2 and len(data) >= 3:
                for i in range(0, len(data) - 2, 3):
                    print(f"    key={data[i]} action={data[i+1]} function={data[i+2]}")
            if typ == 6 and len(data) >= 6:
                print(f"    vid={int.from_bytes(data[0:2], 'big')} pid={int.from_bytes(data[2:4], 'big')} uid={int.from_bytes(data[4:6], 'big')}")
    buds.close()


if __name__ == "__main__":
    main()
