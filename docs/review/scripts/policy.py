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
        g, f, z, v, p, a, h, _r, m, c, s, rn, pr, ch, o, d, w, b = flags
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


class Latch:
    """Abstract hardware outside the reset domain. Unknown memory fails locked."""

    def __init__(self, trip=None):
        self.trip = trip is not False
        self.motor_fault = False
        self.serial = 0


class Guard:
    def __init__(self, latch=None):
        self.latch = latch if latch is not None else Latch()
        self.block = True
        self.arm = self.running = self.motor_requested = self.pre_requested = False
        self.last = True
        self.fault = self.latch.motor_fault
        self.prev_plug = self.clear_port = self.cycle = None
        self.elapsed = 0
        self.aux_confirmed = self.aux_low = False
        self.ready_low = self.ready_confirmed = False
        self.ready_variant = None

    @property
    def tripped(self):
        return self.latch.trip is not False

    def tick(
        self,
        req=False,
        plug=False,
        valid=True,
        trip=False,
        reset=False,
        done=False,
        off=True,
        pg=False,
        ap=True,
        mok=True,
        pre_open=True,
        main=False,
        clear=False,
        fresh=True,
        aok=True,
        cok=True,
        pg_valid=True,
        aux_voltage_ok=False,
        done_id=None,
        done_valid=True,
        sys_ready=False,
        ready_fresh=False,
        compute_power=False,
    ):
        if not all(
            type(v) is bool for k, v in locals().items() if k not in ("self", "done_id")
        ) or (done_id is not None and (type(done_id) is not int or done_id <= 0)):
            self.latch.trip = True
            self.__init__(self.latch)
            raise ValueError("unknown input, outputs must be inhibited")
        if trip:
            self.latch.trip = True
        if reset:
            self.__init__(self.latch)
        if self.tripped:
            self.block = self.fault = True
        context = valid and fresh
        isolated = off and not main and pre_open
        # Both samples must be safe, on the same port, after the event.
        eligible = (
            (self.fault or self.block)
            and context
            and isolated
            and mok
            and cok
            and (not ap or aok)
            and not (req or reset or trip)
            and (not plug or not (self.fault or self.tripped))
        )
        recovering = eligible and clear and self.clear_port is plug
        self.clear_port = plug if eligible and not clear else None
        if recovering:
            self.block = self.fault = self.latch.trip = False
        if not mok:
            self.fault = True

        # SYS_READY comes from the computer side in both variants. A powered,
        # fresh low precedes a new high. Losing evidence consumes the request.
        observed = (
            context
            and compute_power
            and ready_fresh
            and not (self.block or self.fault or reset or trip)
        )
        ready = (
            observed
            and sys_ready
            and self.ready_variant is ap
            and (self.ready_low or self.ready_confirmed)
        )
        self.ready_low = observed and not sys_ready and not req and isolated
        self.ready_confirmed = ready
        self.ready_variant = ap if observed else None

        # No credit for stuck-high, stale feedback or voltage from another source.
        good = (
            pg_valid and pg and aux_voltage_ok and (self.aux_low or self.aux_confirmed)
        )
        matching = (
            done_valid and done and self.cycle is not None and done_id == self.cycle
        )
        if (
            self.running
            and context
            and not plug
            and req
            and (not main or not pre_open or not matching)
        ):
            self.fault = True
        if (
            self.block
            or self.fault
            or not context
            or not ready
            or plug
            or self.prev_plug != plug
            or (ap and not (aok and good))
            or not req
        ):
            self.arm = False
            self.elapsed = 0
        if (
            not self.block
            and not self.fault
            and context
            and ready
            and not plug
            and not self.last
            and req
            and self.prev_plug == plug
            and isolated
            and done_valid
            and not done
            and done_id is None
            and (not ap or (good and aok))
        ):
            self.latch.serial += 1
            self.cycle = self.latch.serial
            self.arm = True
        self.last = req
        self.prev_plug = plug if context else None
        # First completion requires commanded and physically closed PRE.
        bad_done = (
            not done_valid
            or (done and not matching)
            or (not done and done_id is not None)
            or (self.motor_requested and not matching)
            or (
                matching
                and not self.motor_requested
                and (not self.pre_requested or pre_open)
            )
        )
        if self.arm and ((main and not self.motor_requested) or bad_done):
            self.arm = False
            self.fault = True
        if self.arm and not (main and pre_open and matching):
            self.elapsed += 1
            if self.elapsed > 3:
                self.arm = False
                self.fault = True
        if not self.arm:
            self.cycle = None
        y, q, x, l = grants(
            not self.block,
            fresh,
            plug,
            valid,
            ap,
            aok,
            good,
            True,
            mok and not self.fault,
            cok,
            ready,
            self.arm,
            self.arm and not main,
            not recovering,
            isolated,
            matching,
            self.elapsed <= 3,
            True,
            aux_held=self.aux_confirmed,
        )
        self.aux_low = x and pg_valid and not pg and not aux_voltage_ok
        self.aux_confirmed = x and good
        self.motor_requested, self.pre_requested = y, q
        self.running = y and main and pre_open
        self.latch.motor_fault = self.fault
        return y, q, x, l, self.running


def recovery_tests():
    flags = ("fresh", "valid", "off", "pre_open", "mok", "aok", "cok", "main", "req")
    for plugged in (False, True):
        for bits in product((False, True), repeat=len(flags)):
            sample = dict(zip(flags, bits))
            safe = all(bits[:7]) and not any(bits[7:])
            for interrupted in (0, 1):
                g = Guard(Latch(False))
                g.tick(plug=True, trip=not plugged, reset=True, clear=True)
                for step in (0, 1):
                    result = g.tick(
                        plug=plugged,
                        clear=bool(step),
                        **(sample if step == interrupted else {}),
                    )
                    assert not any((result[0], result[1], result[3], result[4]))
                assert g.block != safe, (sample, interrupted)
                assert (
                    g.tick(plug=True, clear=True, pg=True, aux_voltage_ok=True)[3]
                    == safe
                )
    print("PASS 2048 reset and trip recovery sequences")
    # Exhaustive three-sample suffixes following a trip with CLEAR stuck.
    for seq in product(product([False, True], repeat=4), repeat=3):
        g = Guard(Latch(False))
        g.tick(plug=True, trip=True, clear=True)
        for plug, reset, valid, restart in seq:
            if restart:
                g = Guard(g.latch)
            assert not any(g.tick(plug=plug, reset=reset, valid=valid, clear=True))
            assert g.block and g.tripped
    print("PASS 4096 held CLEAR sequences across resets and restarts")


def ready_tests():
    # Inject loss of any of the three proofs at start, PRE, transfer or RUN.
    count = 0
    for ap, stage in product((False, True), range(4)):
        for bits in product((False, True), repeat=3):
            g = Guard(Latch(False))
            low = {"ap": ap, "compute_power": True, "ready_fresh": True}
            high = dict(low, sys_ready=True, pg=ap, aux_voltage_ok=ap)
            g.tick(ap=ap)
            g.tick(**low, clear=True)
            sequence = [
                dict(high, req=True),
                dict(high, req=True),
                dict(high, req=True, done=True, done_id=1, pre_open=False),
                dict(high, req=True, done=True, done_id=1, off=False, main=True),
            ]
            for inp in sequence[:stage]:
                m, p, *_ = g.tick(**inp)
                assert m or p
            sample = {
                **sequence[stage],
                **dict(
                    zip(
                        ("sys_ready", "ready_fresh", "compute_power"), bits, strict=True
                    )
                ),
            }
            m, p, a, _, run = g.tick(**sample)
            assert (m or p) == all(bits) and a == ap
            if not all(bits):
                assert not run and g.cycle is None
                assert not any(g.tick(**sequence[0])[:2])
            count += 1
    print("PASS", count, "SYS_READY vectors across variants and traction phases")


def tests():
    rows = []
    low = {"compute_power": True, "ready_fresh": True}
    ready = dict(low, sys_ready=True)
    high = dict(ready, pg=True, aux_voltage_ok=True)
    req = dict(high, req=True)
    pre = dict(req, pre_open=False, done=True, done_id=1)
    run = dict(req, main=True, off=False, done=True, done_id=1)
    base = [high, req, pre, run]
    ok = ["A", "PA", "MPA", "MAD"]
    plugged = dict(high, plug=True)
    clear = dict(low, clear=True)
    fault = {"clear": True, "trip": True, "plug": True}
    held = {"clear": True, "plug": True}

    def case(name, seq, expected, *, start="ready"):
        u = Guard(Latch(False) if start != "unknown" else None)
        if start == "ready":
            # Safe disconnected low then rising CLEAR, outputs previously off.
            assert not any(u.tick())
            assert u.tick(**clear) == (False, False, True, False, False)
        for i, (inp, exp) in enumerate(zip(seq, expected, strict=True)):
            if inp.get("restart"):
                u = Guard(u.latch)
            result = u.tick(**{k: v for k, v in inp.items() if k != "restart"})
            val = "".join("MPACD"[j] for j, b in enumerate(result) if b) or "-"
            assert val == exp, (name, i, val, exp)
            rows.append([name, i, str(inp), val, u.fault, u.block, u.tripped, u.cycle])
        return u

    case(
        "plug",
        base
        + [dict(run, plug=True), dict(ready, plug=True), plugged, req, req, high, req],
        ok + ["A", "A", "AC", "A", "A", "A", "PA"],
    )
    case("lost_feedback", base + [req, run], ok + ["A", "A"])
    case(
        "trip",
        base + [dict(run, trip=True), req, {}, clear, req],
        ok + ["-", "-", "-", "A", "PA"],
    )
    case(
        "reset",
        base
        + [dict(run, reset=True), held, dict(clear, main=True), clear, {}, clear, req],
        ok + ["-", "-", "-", "-", "-", "A", "PA"],
    )
    case("timeout", [high] + [req] * 5, ["A", "PA", "PA", "PA", "A", "A"])
    case("motor_only", base + [dict(run, mok=False), req], ok + ["A", "A"])
    case(
        "absent",
        [
            {"plug": True, "ap": False},
            dict(low, ap=False),
            dict(ready, req=True, ap=False),
        ],
        ["C", "-", "P"],
    )
    case("context", base + [dict(run, valid=False), req, req], ok + ["A", "A", "A"])
    case(
        "qa01_cold",
        [
            {"valid": False},
            {"fresh": False},
            {},
            clear,
            high,
            dict(high, fresh=False),
            {"valid": False},
            {"valid": False},
        ],
        ["-", "-", "-", "A", "A", "A", "-", "-"],
        start="boot",
    )
    case(
        "qa01_no_restart",
        [
            high,
            {"aok": False},
            {"fresh": False},
            {},
            {"valid": False, "trip": True},
            {"valid": False},
        ],
        ["A", "-", "-", "A", "-", "-"],
    )
    case(
        "qa02_relaunch",
        base
        + [
            high,
            dict(req, done=True),
            req,
            pre,
            high,
            req,
            dict(pre, done_id=2),
            dict(run, done_id=2),
        ],
        ok + ["A", "A", "A", "A", "A", "PA", "MPA", "MAD"],
    )
    case("qa02_early_main", [high, req, run, run], ["A", "PA", "A", "A"])
    case("qa02_lost_done", base[:3] + [req, pre], ok[:3] + ["A", "A"])
    case(
        "qa03_recover",
        [
            plugged,
            dict(plugged, reset=True),
            held,
            plugged,
            held,
            {"plug": True},
            plugged,
        ],
        ["AC", "-", "-", "-", "A", "A", "AC"],
    )
    case(
        "qa03_trip",
        [dict(plugged, trip=True), dict(plugged, reset=True), plugged, held, plugged],
        ["-"] * 5,
    )
    case(
        "qa03_absent",
        [
            {"plug": True, "ap": False, "reset": True},
            {"plug": True, "ap": False},
            {"plug": True, "ap": False, "clear": True},
            {"plug": True, "ap": False},
        ],
        ["-", "-", "-", "C"],
    )
    u = case("qa04_exact", [fault, {"clear": True}, held], ["-"] * 3)
    assert u.block and u.tripped
    case("qa04_reconnect_low", [fault, clear, {"plug": True}, held, plugged], ["-"] * 5)
    case(
        "qa04_new_edge",
        [fault, clear, held, {}, clear, plugged],
        ["-", "-", "-", "-", "A", "AC"],
    )
    case("qa04_port_edge", [fault, {"plug": True}, clear, plugged], ["-"] * 4)
    case(
        "local_restart",
        [{"mok": False}, {"restart": True, "plug": True}, held, plugged, {}, clear],
        ["A", "-", "-", "-", "-", "A"],
    )
    case(
        "qa04_restart",
        [fault, {"restart": True}, {"restart": True, "plug": True}, held, plugged],
        ["-"] * 5,
    )
    case(
        "lost_memory",
        [plugged, held, plugged, {}, clear, plugged],
        ["-", "-", "-", "-", "A", "AC"],
        start="unknown",
    )
    case(
        "stuck_pg",
        [
            plugged,
            dict(plugged, clear=True),
            plugged,
            plugged,
            {"plug": True},
            plugged,
        ],
        ["-", "A", "A", "A", "A", "AC"],
        start="boot",
    )
    case(
        "invalid_pg",
        [plugged, dict(plugged, pg_valid=False), plugged, {"plug": True}, plugged],
        ["AC", "A", "A", "A", "AC"],
    )
    case(
        "false_pg",
        [{"plug": True, "pg": True}, plugged, {"plug": True}, plugged],
        ["A", "A", "A", "AC"],
    )
    case(
        "wrong_id",
        base + [high, req, pre, dict(pre, done_id=2)],
        ok + ["A", "PA", "A", "A"],
    )
    case(
        "stale_done",
        [high, req, dict(pre, done_valid=False), pre],
        ["A", "PA", "A", "A"],
    )
    case(
        "pre_not_closed",
        [high, req, dict(pre, pre_open=True), pre],
        ["A", "PA", "A", "A"],
    )
    case(
        "restart_replay",
        [high, req, {"restart": True}, clear, req, pre],
        ["A", "PA", "-", "A", "PA", "A"],
    )
    case(
        "qa05_missing_with_aux",
        [{"pg": True, "aux_voltage_ok": True, "req": True}, pre],
        ["A", "A"],
    )
    case(
        "qa05_missing_no_aux",
        [
            {"ap": False},
            {"ap": False, "req": True},
            {"ap": False, "req": True, "done": True, "pre_open": False, "done_id": 1},
        ],
        ["-"] * 3,
    )
    case(
        "qa05_stuck_high",
        [
            dict(ready, ap=False),
            dict(ready, ap=False, clear=True),
            dict(ready, ap=False, req=True),
        ],
        ["-"] * 3,
        start="boot",
    )
    case(
        "qa05_restore_no_aux",
        [
            dict(low, ap=False),
            dict(ready, ap=False, req=True),
            dict(ready, ap=False, req=True, compute_power=False),
            dict(ready, ap=False, req=True),
            dict(low, ap=False),
            dict(ready, ap=False, req=True),
        ],
        ["-", "P", "-", "-", "-", "P"],
    )
    case(
        "qa05_stale_run",
        base + [dict(run, ready_fresh=False), run, high, req],
        ok + ["A"] * 4,
    )
    case(
        "qa05_charge_independent",
        [
            {"plug": True, "pg": True, "aux_voltage_ok": True},
            {"plug": True, "ap": False},
        ],
        ["AC", "C"],
    )
    with (D / "policy.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "case",
                "tick",
                "input_override",
                "M_motor_P_pre_A_aux_C_charge_D_drive",
                "motor_latched",
                "block",
                "retained_trip",
                "pre_cycle",
            ]
        )
        w.writerows(rows)
    print("PASS", len(rows), "trace points, logical only")


if __name__ == "__main__":
    sweep()
    recovery_tests()
    ready_tests()
    tests()
