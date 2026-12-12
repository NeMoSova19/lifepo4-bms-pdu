"""Conservative candidate interlocks. Injected facts must come from separate validated circuits.
Does not implement stopping, automatic recovery, firmware or BMS protection itself."""

import csv
from itertools import product
from pathlib import Path

D = Path(__file__).resolve().parents[1] / "results"


def grants(
    global_ok,
    fresh,
    plug,
    valid,
    ap,
    aok,
    pgood,
    areq,
    mok,
    cok,
    ready,
    run,
    pre,
    chg,
    off,
    done,
    window,
    overlap,
):
    if not all(type(v) is bool for v in locals().values()):
        raise ValueError("unknown input")
    # common permission includes fast trip, power, harness, no latched fault
    ctx = global_ok and fresh and valid
    charge_intent = ctx and plug and chg and cok and off
    aux = global_ok and ap and aok and (areq or charge_intent)
    aux_ready = not ap or (aux and pgood)
    traction = ctx and not plug and mok and ready and aux_ready
    return (
        traction and run and done,
        traction and pre and window and (not done or (run and overlap)),
        aux,
        charge_intent and aux_ready,
    )


def sweep():
    counts = [0] * 4
    for flags in product((False, True), repeat=18):
        g, f, z, v, p, a, h, r, m, c, s, rn, pr, ch, o, d, w, b = flags
        y, q, x, l = grants(*flags)
        if not g:
            assert not any((y, q, x, l))
        if not f or not v:
            assert not any((y, q, l))
        if z:
            assert not y and not q
        if y or q:
            assert g and f and v and not z and m and s
        if y:
            assert d and rn
        if q:
            assert w and pr and (not d or (y and b))
        if l:
            assert g and f and v and z and c and ch and o and not (y or q)
        if p and (y or q or l):
            assert x and a and h
        if g and f and z and c and v and ch and o and p and a:
            assert x and (l == h)
        if not p:
            assert not x
        if x:
            assert p and a and g
        for i, val in enumerate((y, q, x, l)):
            counts[i] += val
    assert min(counts) > 0
    print(
        "PASS 262144 permission vectors, MOTOR PRE AUX CHARGE positive counts", counts
    )
    # No OFF token from stale charger disconnection. Illustrative ticks, not physical durations.
    for j in range(18):
        try:
            grants(*([True] * j + [None] + [True] * (17 - j)))
        except ValueError:
            continue
        raise AssertionError("missing validation")
    print("PASS 18 unknown inputs rejected at interface (caller must inhibit)")


class Guard:
    def __init__(self):
        self.arm = False
        self.last = True
        self.fault = False
        self.prev_plug = None
        self.elapsed = 0
        self.running = False
        self.block = False

    def tick(
        self,
        req=False,
        plug=False,
        valid=True,
        trip=False,
        reset=False,
        done=False,
        off=True,
        pg=True,
        ap=True,
        mok=True,
        pre_open=True,
        main=False,
        clear=False,
    ):
        # New edge only after a stable, known, inactive request. Illustrative transition test.
        if (
            self.running
            and valid
            and not plug
            and req
            and (not main or not pre_open or not done)
        ):
            self.fault = True
            self.arm = False
        if (
            reset
            or trip
            or not valid
            or not mok
            or self.prev_plug != plug
            or (ap and not pg)
        ):
            self.arm = False
            self.elapsed = 0
        if trip or reset:
            self.block = True
        if trip or not mok:
            self.fault = True
        if (
            clear
            and valid
            and not (plug or reset or trip or req or main)
            and mok
            and off
            and pre_open
        ):
            self.fault = False
            self.block = False
        if (
            not (trip or reset or self.fault)
            and valid
            and not plug
            and not self.last
            and req
            and self.prev_plug == plug
            and off
            and not main
            and pre_open
            and (pg or not ap)
        ):
            self.arm = True
        if not req:
            self.arm = False
            self.elapsed = 0
        self.last = req
        self.prev_plug = plug if valid else None
        if self.arm and not (main and pre_open and done):
            self.elapsed += 1
            if self.elapsed > 3:
                self.arm = False
                self.fault = True
        if self.block:
            self.arm = False
        g = not self.block
        y, q, x, l = grants(
            g,
            True,
            plug,
            valid,
            ap,
            True,
            pg,
            True,
            mok and not self.fault,
            True,
            True,
            self.arm,
            self.arm and not main,
            True,
            off and not main and pre_open,
            done,
            self.elapsed <= 3,
            True,
        )
        self.running = y and main and pre_open
        return y, q, x, l, self.running


def tests():
    rows = []

    def case(k, seq, expected):
        u = Guard()
        for i, (inp, exp) in enumerate(zip(seq, expected, strict=True)):
            result = u.tick(**inp)
            val = "".join("MPACD"[j] for j, b in enumerate(result) if b) or "-"
            assert val == exp, (k, i, val, exp)
            rows.append([k, i, str(inp), val, u.fault])

    req = {"req": True}
    run = dict(req, main=True, off=False, done=True)
    base = [{}, req, dict(req, done=True), run]
    case(
        "plug",
        base
        + [
            dict(run, plug=True),
            dict(req, plug=True, pg=False),
            dict(req, plug=True),
            req,
            req,
            {},
            req,
        ],
        ["A", "PA", "MPA", "MAD", "A", "A", "AC", "A", "A", "A", "PA"],
    )
    case("lost_feedback", base + [req, run], ["A", "PA", "MPA", "MAD", "A", "A"])
    case(
        "trip",
        base + [dict(run, trip=True), req, {}, dict(clear=True), req],
        ["A", "PA", "MPA", "MAD", "-", "-", "-", "A", "PA"],
    )
    case(
        "reset",
        base
        + [
            dict(run, reset=True),
            dict(clear=True, plug=True),
            dict(clear=True, main=True),
            dict(clear=True),
            req,
        ],
        ["A", "PA", "MPA", "MAD", "-", "-", "-", "A", "PA"],
    )
    case("timeout", [{}, req, req, req, req, req], ["A", "PA", "PA", "PA", "A", "A"])
    case(
        "motor_only",
        base + [dict(run, mok=False), req],
        ["A", "PA", "MPA", "MAD", "A", "A"],
    )
    case(
        "absent",
        [
            dict(plug=True, ap=False, pg=False),
            dict(ap=False, pg=False),
            dict(req, ap=False, pg=False),
        ],
        ["C", "-", "P"],
    )
    case(
        "context",
        base + [dict(run, valid=False), req, req],
        ["A", "PA", "MPA", "MAD", "A", "A", "A"],
    )
    with (D / "policy.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "case",
                "tick",
                "input_override",
                "M_motor_P_pre_A_aux_C_charge_D_drive",
                "motor_latched",
            ]
        )
        w.writerows(rows)
    print("PASS", len(rows), "trace points, logical only")


if __name__ == "__main__":
    sweep()
    tests()
