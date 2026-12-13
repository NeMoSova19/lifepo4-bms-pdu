"""H03 discharge screening. Units V, A, ohm, us, uH, nH, mV, mJ."""

import csv
import sys
from itertools import product
from math import exp, isclose, log
from pathlib import Path

HERE = Path(__file__).parent
R = 0.030
SHUNT = 0.25
TAU = 100 * 330000 / (330100) * 1e-3
TRIP = 3.3e3 / 50.9 * (1 + 100 / 330000) - 3.3e3 * 100 / 330000
# Scenario assumptions. Last two times describe a generic external clamp.
# comparator / logic including latch / driver through capacitive load / V rise / transfer
with (HERE.parent / "review/spice/driver.csv").open(encoding="utf-8-sig") as f:
    gate = (
        max(float(x["fall_to_3V_ns"]) for x in csv.DictReader(f) if x["Vcc2_V"] == "12")
        / 1e3
    )
profiles = {
    "early": (0.05, 0.03, gate, 0.1, 0.15),
    "mid": (0.2, 0.15, gate, 0.4, 0.5),
    "late": (1.0, 1.0, 1.2, 1.5, 2.0),
}


def table(name, header, rows):
    p = HERE / (name + ".csv")
    data = [header.split()]
    for row in rows:
        data.append([f"{x:.5f}" if isinstance(x, float) else str(x) for x in row])
    if "--write" in sys.argv:
        with p.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(data)
    with p.open(encoding="utf-8") as f:
        assert data == list(csv.reader(f)), name
    print("PASS", name, len(data) - 1)


def detect(v, l, i0, threshold):
    # H02 nominal fast branch. No pickup here, independent slew study below.
    inf = v / R
    tau = l / R

    def at(t):
        return SHUNT * (
            inf + (i0 - inf) * (tau * exp(-t / tau) - TAU * exp(-t / TAU)) / (tau - TAU)
        )

    lo, hi = 0.0, 500.0
    assert at(lo) < threshold < at(hi)
    for _ in range(55):
        mid = (lo + hi) / 2
        if at(mid) < threshold:
            lo = mid
        else:
            hi = mid
    return hi


def scenario(v, l, i0, vc, profile, threshold, n):
    cmp, logic, driver, rise, transfer = profiles[profile]
    tau = l / R
    sense = detect(v, l, i0, threshold)
    delay = sense + cmp + logic + driver
    initial = v / R + (i0 - v / R) * exp(-delay / tau)

    # Exact current during linear Vds rise, followed by a constant clamp voltage.
    def ir(t):
        return (
            v / R
            + (initial - v / R) * exp(-t / tau)
            - vc / (R * rise) * (t - tau * (1 - exp(-t / tau)))
        )

    top = tau * log(1 + (v - initial * R) * rise / (vc * tau))
    peak = ir(top)
    ic = ir(rise)
    assert 0 < top < rise and peak >= max(ic, initial) > 0
    z = tau * log(1 + ic * R / (vc - v))
    end = min(transfer, z)

    def it(t):
        return (v - vc) / R + (ic - (v - vc) / R) * exp(-t / tau)

    assert abs(it(z)) < 1e-8

    # Midpoint quadrature. Power split to an external parallel suppressor.
    def area(fn, duration):
        dt = duration / n
        return sum(fn((j + 0.5) * dt) for j in range(n)) * dt / 1000

    fet = area(lambda t: ir(t) * vc * t / rise, rise) + area(
        lambda t: it(t) * vc * (1 - t / transfer), end
    )
    absorp = area(lambda t: it(t) * vc * t / transfer, end)
    if z > end:
        absorp += area(lambda t: it(t + end) * vc, z - end)
    source = area(lambda t: v * ir(t), rise) + area(lambda t: v * it(t), z)
    copper = area(lambda t: R * ir(t) ** 2, rise) + area(lambda t: R * it(t) ** 2, z)
    stored = l * initial**2 / 2000
    residual = abs(stored + source - fet - absorp - copper)
    assert residual < 0.0001 * (stored + source)
    # Hypothetical 5 nH of commutation loop, separate from the bulk L.
    stress = vc + 0.005 * (ic / transfer + (vc - v + R * ic) / l)
    worst = peak * 1.5 / 8
    assert rise + end <= 10
    return (
        v,
        l,
        i0,
        vc,
        profile,
        threshold,
        sense,
        cmp,
        logic,
        driver,
        delay,
        rise,
        transfer,
        delay + rise + end,
        delay + rise + z,
        peak,
        stress,
        stored,
        source,
        copper,
        fet,
        absorp,
        worst,
        fet * 1.5 / 8,
        residual,
        "outside_screen" if stress >= 150 or worst > 120 else "review_25C",
        "outside_screen" if stress >= 150 or worst > 60 else "review_100C",
    )


def sweep():
    for args in product(
        [51.1, 73], [1, 5, 20], [0, 200], [100, 125], profiles, [57.0, TRIP, 71.0]
    ):
        a = scenario(*args, 128)
        b = scenario(*args, 256)
        for k in (18, 19, 20, 21):
            assert isclose(a[k], b[k], rel_tol=0.0005, abs_tol=0.0001)
        yield b


def ramps():
    # Linear increase of combined current. Sense inductance adds an input step.
    for final, ramp, esl, threshold in product(
        [120, 150, 180, 200], [1, 5, 20, 100], [0, 0.25, 1, 5], [57.0, TRIP, 71.0]
    ):
        m = final / ramp

        def value(t, m=m, esl=esl):
            return SHUNT * m * t + (esl - SHUNT * TAU) * m * (1 - exp(-t / TAU))

        peak = max(value(ramp), SHUNT * final)
        width = 0.0
        if peak > threshold:
            lo, hi = 0.0, ramp
            for _ in range(50):
                mid = (lo + hi) / 2
                if value(mid) < threshold:
                    lo = mid
                else:
                    hi = mid
            width = (
                ramp
                - hi
                + TAU * log((peak - SHUNT * final) / (threshold - SHUNT * final))
            )
        yield (
            final,
            ramp,
            esl,
            threshold,
            peak,
            width,
            width > 0,
            width >= 0.5,
            esl * m + SHUNT * final > 500,
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    assert abs(detect(73, 5, 200, TRIP) - 4.288) < 0.002
    table(
        "interruption",
        "bus_V loop_uH start_A clamp_V profile threshold_mV sense_us comparator_us logic_us drive_us rise_start_us rise_us transfer_assumed_us FET_zero_us loop_zero_us peak_A overshoot_included_V L_start_mJ bus_mJ R_mJ FET_bank_mJ clamp_mJ split_peak_A split_mJ balance_error_mJ cold_box hot_proxy",
        sweep(),
    )
    table(
        "fronts",
        "end_A rise_us pickup_nH threshold_mV peak_mV above_us cross longer_500ns raw_gt_500mV",
        ramps(),
    )
