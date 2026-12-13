"""H04 auditable scenario tables. Inputs are operating hypotheses, not engineering limits."""

import csv
import sys
from collections import Counter
from itertools import product
from math import exp, log
from pathlib import Path

HERE = Path(__file__).parent


def read(p):
    with p.open(encoding="utf-8-sig", newline="") as s:
        return list(csv.DictReader(s))


parts = read(HERE.parents[1] / "research/H04/parts.csv")


def table(name, heading, rows):
    data = [heading.split()]
    for row in rows:
        assert len(row) == len(data[0])
        data.append([f"{x:.6f}" if isinstance(x, float) else str(x) for x in row])
    p = HERE / (name + ".csv")
    if "--write" in sys.argv:
        with p.open("w", encoding="utf-8", newline="") as s:
            csv.writer(s, lineterminator="\n").writerows(data)
    with p.open() as s:
        assert list(csv.reader(s)) == data, name
    print("PASS", name, len(data) - 1)


def service():
    for aux, can, dual, each, mode, ma in product(
        [0, 1],
        [0, 1],
        [0, 1],
        [0.15, 0.30, 0.60],
        ["quiet", "odd", "both_fault"],
        [5, 10],
    ):
        fitted = Counter(
            p["value"]
            for p in parts
            if (aux or p["assembly"] != "AUX")
            and (can or p["assembly"] != "CAN")
            and (dual or p["assembly"] != "DUAL")
        )
        n = fitted["TMR 1-1212"]
        assert n == 5 + aux and fitted["TMR 1-1211"] == can
        led = {"quiet": 0, "odd": 10 + dual * 10, "both_fault": fitted["AQY412S"]}[mode]
        # SVC12. Each isolated output includes its LDO and driver. Two estimates, no load efficiency curve.
        logic3 = 120 + ma * led
        local = logic3 * 0.0033 / 0.8
        load = n * each + 0.6 * can
        estimated = local + load / 0.77
        penalty = 0.24 * (n + can)
        conservative = estimated + penalty
        yield (
            aux,
            can,
            dual,
            mode,
            n,
            each,
            ma,
            led,
            logic3,
            estimated,
            conservative,
            9.96 - conservative,
            conservative / (0.88 * 51.1) * 3000,
        )


def rails():
    # VP source capability adapted from H03, at a new C and revised VP load.
    for vin, r, base, extra in product(
        [20, 25, 51.1, 73], [0.27, 0.33], [60, 100], [15, 45]
    ):

        def available(v, r=r, vin=vin):
            peak = 0.176 / (1.01 * r)
            ripple = v * (1 - v / vin) * 1000 / (80 * 95)
            return 1000 * (
                peak - ripple / 2 if peak >= ripple else peak**2 / (2 * ripple)
            )

        v = 0.0
        elapsed = None
        for us in range(100000):
            v += (available(v) - base - (extra if v >= 10 else 0)) * 0.001 / 110
            if v >= 12:
                elapsed = us + 1
                break
        yield (
            vin,
            r,
            base,
            extra,
            available(12),
            available(12) - base - extra,
            elapsed if elapsed else "NA",
        )


def banks():
    for n, m, ia, im, scale in product(
        [6, 8, 10], [4, 6, 8], [0, 30, 50], [120, 150], [1.0, 1.8]
    ):
        # A is fitted even for the zero-load point. Excludes harness, fuse, bus and service losses.
        i = im + ia
        rd = 0.0025 * scale
        shared = 2 * i * i * rd / n
        local = 2 * im * im * rd / m
        aux = ia * ia * rd
        sh = i * i * 0.000375 + im * im * 0.00025 + ia * ia * 0.0005
        hottest = rd * max(i / n, im / m, ia / 2) ** 2
        yield (
            n,
            m,
            2 * (n + m) + 10,
            im,
            ia,
            i,
            scale,
            shared,
            local,
            aux,
            sh,
            hottest,
            shared + local + aux + sh,
        )


def delays():
    # Discharge. Two distinct detection models. Nominal upper trip from 10k/24k plus level at REF1/2.
    data = read(HERE.parent / "h03/interruption.csv")
    v = 73.0
    limit = (3.3 * 24 / 34 - 1.65) / (0.000125 * 20)
    for ind, offset in product([1, 5, 20], [0.0, 0.25, 1.0]):

        def current(t, ind=ind):
            return v / 0.03 + (200 - v / 0.03) * exp(-t * 0.03 / ind)

        fast = next(
            float(r["sense_us"])
            for r in data
            if float(r["bus_V"]) == 73
            and float(r["start_A"]) == 200
            and float(r["loop_uH"]) == ind
            and r["profile"] == "mid"
            and 63 < float(r["threshold_mV"]) < 64
        )
        # One-pole response, sensitivity to unmodelled overdrive delay. dt=1ns.
        est = 200.0
        alpha = 1 - exp(-0.001 * 2 * 3.14159265359 * 1.1)
        for k in range(1, 50001):
            est += (current(0.001 * k) - est) * alpha
            if est >= limit:
                break
        assert est >= limit
        backup = k * 0.001 + offset
        yield (
            ind,
            offset,
            limit,
            fast,
            backup,
            backup - fast,
            current(fast + 0.45),
            current(backup + 0.45),
        )


def eta():
    for arrangement, cmd, fail in product(
        ["single", "shared", "split"],
        ["inhibit", "idle", "odd", "even", "both"],
        [
            "healthy",
            "open_A",
            "open_B",
            "open_return",
            "EN_trace",
            "sink_A_on",
            "sink_SAFE_on",
            "stuck_contact",
            "BAL_A_high",
            "BAL_EN_high",
            "lost_L3",
        ],
    ):
        if arrangement == "single" and fail in ("open_B", "sink_SAFE_on"):
            continue
        # Odd channel. Inhibit exercises a stale odd request in an unsafe context.
        want = cmd == "odd"
        request = cmd in ("odd", "both", "inhibit") or fail == "BAL_A_high"
        allowed = cmd != "inhibit"
        primary = (
            request and (allowed or fail == "BAL_EN_high")
        ) or fail == "sink_A_on"
        secondary = (
            (allowed or fail == "BAL_EN_high")
            if arrangement == "shared"
            else (allowed and request and cmd not in ("even", "both"))
        )
        secondary = secondary or fail == "sink_SAFE_on"
        first = fail != "open_A" and (
            not primary or fail in ("lost_L3", "stuck_contact")
        )
        second = (
            arrangement != "single"
            and fail != "open_B"
            and (not secondary or fail == "lost_L3")
        )
        clamped = (first or second) and fail not in ("open_return", "EN_trace")
        yield (
            arrangement,
            cmd,
            fail,
            int(clamped),
            int(not clamped and not want),
            int(clamped and want),
        )


def precharge():
    for v, cap in product([20, 51.1, 73], [1, 5, 10, 20]):
        # Effective bleed includes the 250k divider, assumes a passive load and equal return potentials.
        rb = 1 / (1 / 4700 + 1 / 250000)
        vf = v * rb / (22 + rb)
        tau = cap * 0.001 / (1 / rb + 1 / 22)
        goal = v * 250 / 277
        t = -tau * log(1 - goal / vf)
        release = rb * cap * 0.001 * log(v / 2.5)
        yield v, cap, goal, t, release, v * v / 22, cap * 0.0005 * v * v, v * v / 4700


if __name__ == "__main__":
    table(
        "service",
        "aux can dual mode domains P_each_W LED_mA LEDs L3_mA estimate_W stress_W margin_W stress_3h_14S_mAh",
        service(),
    )
    table(
        "startup",
        "vin_V rcs_ohm base_mA late_mA available_mA margin_mA t12_us",
        rails(),
    )
    table(
        "banks",
        "common_N motor_N fet_total MOTOR_A AUX_A sum_A rd_scale common_W motor_W aux_W shunts_W hottest_W total_W",
        banks(),
    )
    table(
        "delay",
        "L_uH extra_us trip_A low_us upper_us delta_us low_drive_A upper_drive_A",
        delays(),
    )
    table("eta", "arrangement cmd fault clamped dangerous missed", eta())
    table(
        "precharge",
        "bus_V C_mF goal_V rise_s decay_s initial_W ideal_J bleed_W",
        precharge(),
    )
