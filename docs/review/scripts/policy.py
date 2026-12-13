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
    *,
    aux_held=False,
):
    if not all(type(v) is bool for v in locals().values()):
        raise ValueError("unknown input")
    # common permission includes fast trip, power, harness, no latched fault
    ctx = global_ok and fresh and valid
    charge_intent = ctx and plug and chg and cok and off
    aux = (
        global_ok
        and ap
        and aok
        and ((areq and (ctx or (aux_held and pgood))) or charge_intent)
    )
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
            assert not any((y, q, x, l))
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
        self.aux_confirmed = False
        self.charge_clear_ready = False
        self.tripped = False
        self.motor_requested = False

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
        fresh=True,
        aok=True,
        cok=True,
    ):
        if not all(type(v) is bool for k, v in locals().items() if k != "self"):
            self.arm = self.running = self.motor_requested = False
            self.aux_confirmed = self.charge_clear_ready = False
            self.prev_plug = None
            self.block = self.tripped = True
            raise ValueError("unknown input, outputs must be inhibited")
        context = valid and fresh
        isolated = off and not main and pre_open
        self.tripped |= trip
        # A reset with the charger still attached needs two distinct samples:
        # isolated, CLEAR low, then isolated, CLEAR high. A trip needs unplugging.
        charge_clear = (
            self.block
            and not self.tripped
            and not self.fault
            and plug
            and context
            and isolated
            and mok
            and cok
            and (not ap or aok)
            and not (req or reset or trip)
        )
        recovering = charge_clear and self.charge_clear_ready and clear
        self.charge_clear_ready = charge_clear and not clear
        # New edge only after a stable, known, inactive request. Illustrative transition test.
        if (
            self.running
            and context
            and not plug
            and req
            and (not main or not pre_open or not done)
        ):
            self.fault = True
            self.arm = False
        if (
            reset
            or trip
            or not context
            or not mok
            or self.prev_plug != plug
            or (ap and not (aok and pg))
        ):
            self.arm = False
            self.elapsed = 0
        if trip or reset:
            self.block = True
        if trip or not mok:
            self.fault = True
        if (
            clear
            and context
            and not (plug or reset or trip or req or main)
            and mok
            and off
            and pre_open
        ):
            self.fault = False
            self.block = False
            self.tripped = False
        if recovering:
            self.block = False
        if (
            not (trip or reset or self.fault)
            and context
            and not plug
            and not self.last
            and req
            and self.prev_plug == plug
            and isolated
            and not done
            and (not ap or (pg and aok))
        ):
            self.arm = True
        if not req:
            self.arm = False
            self.elapsed = 0
        self.last = req
        self.prev_plug = plug if context else None
        # A HIGH on entry cannot complete this cycle. An unsolicited MAIN
        # closure or loss of DONE during transfer invalidates the cycle.
        if self.arm and (
            (main and not self.motor_requested) or (self.motor_requested and not done)
        ):
            self.arm = False
            self.fault = True
        if self.arm and not (main and pre_open and done):
            self.elapsed += 1
            if self.elapsed > 3:
                self.arm = False
                self.fault = True
        if self.block:
            self.arm = False
        y, q, x, l = grants(
            not self.block,
            fresh,
            plug,
            valid,
            ap,
            aok,
            pg,
            True,
            mok and not self.fault,
            cok,
            True,
            self.arm,
            self.arm and not main,
            not recovering,
            isolated,
            done,
            self.elapsed <= 3,
            True,
            aux_held=self.aux_confirmed,
        )
        self.aux_confirmed = x and pg
        self.motor_requested = y
        self.running = y and main and pre_open
        return y, q, x, l, self.running


def recovery_tests():
    # Each prerequisite must be present in both samples, even if CLEAR is stuck.
    flags = ("fresh", "valid", "off", "pre_open", "mok", "aok", "cok", "main", "req")
    for bits in product((False, True), repeat=len(flags)):
        sample = dict(zip(flags, bits))
        safe = all(bits[:7]) and not any(bits[7:])
        for interrupted in (0, 1):
            guard = Guard()
            guard.tick(plug=True, reset=True)
            for step in (0, 1):
                result = guard.tick(
                    plug=True,
                    clear=bool(step),
                    **(sample if step == interrupted else {}),
                )
                assert not any((result[0], result[1], result[3], result[4]))
            assert guard.block != safe, (sample, interrupted)
            assert guard.tick(plug=True, clear=True)[3] == safe
    print("PASS 1024 reset recovery sequences")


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
    case(
        "qa01_cold",
        [
            {"valid": False},
            {"fresh": False},
            {},
            {"fresh": False},
            {"valid": False, "pg": False},
            {"valid": False},
        ],
        ["-", "-", "A", "A", "-", "-"],
    )
    case(
        "qa02_relaunch",
        base
        + [
            {},
            dict(req, done=True),
            req,
            dict(req, done=True),
            {},
            req,
            dict(req, done=True),
            run,
        ],
        ["A", "PA", "MPA", "MAD", "A", "A", "A", "A", "A", "PA", "MPA", "MAD"],
    )
    plugged = dict(plug=True)
    case(
        "qa03_recover",
        [
            plugged,
            dict(plugged, reset=True),
            dict(plugged, clear=True),
            plugged,
            dict(plugged, clear=True, pg=False),
            dict(plugged, pg=False),
            plugged,
        ],
        ["AC", "-", "-", "-", "A", "A", "AC"],
    )
    case(
        "qa01_no_restart",
        [
            {},
            {"aok": False},
            {"fresh": False},
            {},
            {"valid": False, "trip": True},
            {"valid": False},
        ],
        ["A", "-", "-", "A", "-", "-"],
    )
    case("qa02_early_main", [{}, req, run, run], ["A", "PA", "A", "A"])
    case(
        "qa02_lost_done",
        base[:3] + [req, dict(req, done=True)],
        ["A", "PA", "MPA", "A", "A"],
    )
    case(
        "qa03_trip",
        [
            dict(plugged, trip=True),
            dict(plugged, reset=True),
            plugged,
            dict(plugged, clear=True),
            plugged,
        ],
        ["-"] * 5,
    )
    case(
        "qa03_absent",
        [
            dict(plugged, ap=False, reset=True),
            dict(plugged, ap=False),
            dict(plugged, ap=False, clear=True),
            dict(plugged, ap=False),
        ],
        ["-", "-", "-", "C"],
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
    recovery_tests()
    tests()
