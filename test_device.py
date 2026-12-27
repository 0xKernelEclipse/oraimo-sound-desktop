"""Exercise every write path and prove each one from a fresh readback.

Every section restores what it touched, so the buds end the run on the same
settings they started on. Run with the buds connected and nothing else holding
the port.
"""

import time

from jl_rcsp import EQ_PREMIUM_CURVE, SpaceBuds, key_mode_of

FAILS = []


def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}, want {want!r}")
    if not ok:
        FAILS.append(name)


def triples(entries):
    return sorted((e["ear"], e["gesture"], e["action"]) for e in entries)


def restore_eq(buds, eq):
    mode = eq["mode"]
    if mode == 6:
        buds.set_eq(6, eq["values"])
    elif mode == 7:
        buds.set_eq(7, EQ_PREMIUM_CURVE)
    else:
        buds.set_eq(mode)
    time.sleep(0.5)


def main():
    buds = SpaceBuds()
    print(f"port {buds.port}")
    buds.open()
    buds.auth()
    print("authenticated\n")

    start = buds.read_state()
    start_space = start["space"]
    start_eq = buds.read_eq()
    start_keys = buds.read_keys()
    print(
        f"start: anc={start['anc']} ({start['anc_label']}) game={start['game']} "
        f"space={start_space} battery={start['battery']}"
    )
    print(
        f"       eq mode={start_eq['mode']} values={start_eq['values']} "
        f"ear_modes={{{', '.join(f'{e}: {key_mode_of(start_keys, e)}' for e in (1, 2))}}}\n"
    )

    print("== ANC -> on ==")
    buds.set_anc(1)
    time.sleep(0.6)
    check("ANC on readback", buds.read_anc(), 1)

    print("== ANC -> off ==")
    buds.set_anc(0)
    time.sleep(0.6)
    check("ANC off readback", buds.read_anc(), 0)

    print("== ANC -> transparency ==")
    buds.set_anc(2)
    time.sleep(0.6)
    check("ANC transparency readback", buds.read_anc(), 2)

    print("== game -> on ==")
    buds.set_game(True)
    time.sleep(0.6)
    check("game on readback", buds.read_game(), True)

    print("== game -> off ==")
    buds.set_game(False)
    time.sleep(0.6)
    check("game off readback", buds.read_game(), False)

    print("== Sound360 spatial audio ==")
    buds.set_space_audio(True)
    time.sleep(0.4)
    check("space on readback", buds.read_space_audio(), True)
    buds.set_space_audio(False)
    time.sleep(0.4)
    check("space off readback", buds.read_space_audio(), False)

    print("== equalizer -> Rock ==")
    buds.set_eq(3)
    time.sleep(0.6)
    eq = buds.read_eq()
    check("EQ Rock readback", (eq["mode"], eq["values"]), (3, [3, 2, -3, 3, -1, 3, 2, 5, 0, 0]))

    print("== key mode -> None (left) ==")
    keys = buds.set_key_mode(1, 0)
    check("left None readback", triples(keys)[:3], [(1, 1, 0), (1, 2, 0), (1, 3, 0)])
    check("left None label", key_mode_of(keys, 1), 0)

    print("== key mode -> Volume (left) ==")
    keys = buds.set_key_mode(1, 2)
    check("left Volume readback", triples(keys)[:3], [(1, 1, 0), (1, 2, 10), (1, 3, 9)])
    check("left Volume label", key_mode_of(keys, 1), 2)

    print("== key mode -> None (right) ==")
    keys = buds.set_key_mode(2, 0)
    check("right None readback", triples(keys)[3:], [(2, 1, 0), (2, 2, 0), (2, 3, 0)])

    print("== key mode -> Volume (right) ==")
    keys = buds.set_key_mode(2, 2)
    check("right Volume readback", triples(keys)[3:], [(2, 1, 0), (2, 2, 10), (2, 3, 9)])

    print("== restore ==")
    restore_eq(buds, start_eq)
    buds.write_keys(start_keys)
    time.sleep(0.5)
    buds.set_anc(start["anc"])
    buds.set_game(bool(start["game"]))
    buds.set_space_audio(bool(start_space))
    time.sleep(0.6)

    final = buds.read_state()
    final_eq = buds.read_eq()
    final_keys = buds.read_keys()
    check("restored ANC", final["anc"], start["anc"])
    check("restored game", final["game"], start["game"])
    check("restored space", final["space"], start_space)
    check("restored EQ mode", final_eq["mode"], start_eq["mode"])
    if start_eq["mode"] == 6:
        check("restored EQ curve", final_eq["values"], start_eq["values"])
    check("restored keys", triples(final_keys), triples(start_keys))
    print(
        f"  final: anc={final['anc']} game={final['game']} space={final['space']} "
        f"eq mode={final_eq['mode']} battery={final['battery']}"
    )
    buds.close()

    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
        raise SystemExit(1)
    print("all writes verified by readback")


if __name__ == "__main__":
    main()
