"""Independent transient check with ngspice. Run with NGSPICE_BIN on Windows."""

import csv
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
from protection import HERE

sys.path.insert(0, str(HERE.parent / "review/scripts"))
import spice


def time_us(time, voltage, threshold, origin_us=1):
    indices = np.flatnonzero(voltage >= threshold)
    if not indices.size:
        return None
    i = indices[0]
    assert i > 0
    dt = time[i] - time[i - 1]
    fraction = (threshold - voltage[i - 1]) / (voltage[i] - voltage[i - 1])
    return (time[i - 1] + fraction * dt) * 1e6 - origin_us


def simulate(cm, skew, step):
    # Voltage stimulus represents N = Vcm + I*R. No inductive shunt pickup.
    deck = f"""H02 independent Kelvin legs and fast tap, illustrative transient
Vpack pack 0 PWL(0 6 1u 6 1.001u 73)
Rloop pack series 29.75m
Lloop series raw 5u
Rsh raw 0 250u
Vcm p 0 PWL(0 0 1u 0 1.1u {cm}m)
Etap n p raw 0 1
Rp p isp {100 + 5 * skew}
Rn n isn {100 - 5 * skew}
Cp isp 0 {100 + 10 * skew}n
Cn isn 0 {100 - 10 * skew}n
Cd isp isn 10.1n
Vrail rail 0 3.3
Rbias rail fast 330k
Rfast n fast 100
Cfast fast 0 1n
Rtop rail ref 49.9k
Rbot ref 0 1k
Rpk p refk {1000 + skew}
Rtk rail refk {49900 - 49.9 * skew}
Cpk refk 0 {100 + 10 * skew}p
Rnk n fastk {100 - skew}
Rbk rail fastk 330k
Cnk fastk 0 {1000 - 100 * skew}p
.options reltol=1e-6 vntol=1n abstol=1p
.tran {step}n 35u 0 {step}n"""
    t, p, n, fast, ref, fastk, refk = spice.run(
        "filter",
        deck,
        ["v(isp)", "v(isn)", "v(fast)", "v(ref)", "v(fastk)", "v(refk)"],
        35e-6,
    )
    return [
        time_us(t, n, 0.5 * 33 / 255),
        time_us(t, n - p, 0.5 * 132 / 255 / 4),
        time_us(t, fast - ref, 0),
        time_us(t, fastk - refk, 0),
    ]


def sweep():
    rows = []
    for cm in [0, -20, 20]:
        for skew in [0, -1, 1]:
            coarse, fine = (simulate(cm, skew, step) for step in (5, 2.5))
            assert all((a is None) == (b is None) for a, b in zip(coarse, fine))
            delta = max(abs(a - b) for a, b in zip(coarse, fine) if a is not None)
            assert delta < 0.005
            if cm == skew == 0:
                with (HERE / "transient.csv").open() as f:
                    nominal = next(
                        r
                        for r in csv.DictReader(f)
                        if float(r["loop_uH"]) == 5 and float(r["sense_nH"]) == 0
                    )
                for key, actual in zip(
                    ["SCP_input_us", "OCD_input_us", "fast_input_us"], fine
                ):
                    assert abs(float(nominal[key]) - actual) < 0.002
            if not skew:
                assert abs(fine[3] - 4.2873) < 0.15
            rows.append([cm, skew, *fine, delta])
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory() as work:
        initial = Path.cwd()
        try:
            os.chdir(work)
            spice.D = Path(work)
            results = sweep()
        finally:
            os.chdir(initial)
    table = HERE / "filter_spice.csv"
    if "--write" in sys.argv:
        with table.open("w", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                [
                    "cm_mV",
                    "skew",
                    "SCP_us",
                    "OCD_us",
                    "ground_ref_us",
                    "kelvin_ref_us",
                    "max_step_difference_us",
                ]
            )
            writer.writerows(results)
    with table.open() as stream:
        actual = np.asarray(results, dtype=float)
        expected = np.asarray(list(csv.reader(stream))[1:], dtype=float)
        np.testing.assert_allclose(actual, expected, atol=0.001, rtol=0)
    print("PASS 18 ngspice transients, two step sizes, nominal analytical cross-check")
