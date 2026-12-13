"""ngspice single and double open tests for the H02 Kelvin sense harness."""

import csv
import os
import sys
import tempfile
from itertools import product
from pathlib import Path

import numpy as np
from filter_spice import HERE, spice, time_us

START = 11  # us from simulation start to the bus step
END = START + 40


def simulate(route, fault, lead_us, step_ns):
    event = START + lead_us
    # One common pair on the KiCad sheet or two pairs joined only at the shunt.
    fp, fn = ("bp", "bn") if route == "pac" else ("p", "n")
    ap, an = ("bp", "bn") if route == "fast" else ("p", "n")
    deck = f"""H02 open sense wires, shunt stays in the power loop
Vpack pack 0 PWL(0 6 {START}u 6 {START + 0.001}u 73)
Rloop pack series 29.75m
Lloop series raw 5u
Rsh raw 0 250u
En source_n 0 raw 0 1
Vgood good 0 1
Vbreak event 0 PWL(0 1 {event - 0.001}u 1 {event + 0.001}u 0)
.model wire sw(ron=0.01 roff=1e12 vt=0.5 vh=0)
Sp 0 p {"event" if "P" in fault else "good"} 0 wire
Sn source_n n {"event" if "N" in fault else "good"} 0 wire
Rbp 0 bp 0.01
Rbn source_n bn 0.01
Rp {ap} isp 100
Rn {an} isn 100
Cp isp 0 100n
Cn isn 0 100n
Cd isp isn 10.1n
Vrail rail 0 3.3
Rbias rail fast 330k
Rfast {fn} fast 100
Cfast fast 0 1n
Rtop rail ref 49.9k
Rbot {fp} ref 1k
Cref ref 0 100p
.options reltol=1e-6 vntol=1n abstol=1p
.tran {step_ns}n {END}u 0 {step_ns}n"""
    t, raw, fast, ref, p, n = spice.run(
        "open", deck, ["v(raw)", "v(fast)", "v(ref)", "v(isp)", "v(isn)"], END * 1e-6
    )

    def crossing(signal, level):
        return time_us(t, signal, level, origin_us=START)

    limit = crossing(raw, 0.075)
    assert 7.63 < limit < 7.64
    at_limit = (START + limit) * 1e-6
    return [
        limit,
        crossing(fast - ref, 0),
        crossing(n, 0.5 * 33 / 255),
        crossing(n - p, 0.5 * 132 / 255 / 4),
        crossing(ref, 0.120),  # prospective independent upper bound for REF_P
        *(1000 * np.interp(at_limit, t, v) for v in (fast, ref, n, p)),
    ]


def study():
    rows = []
    cases = [("intact", 0), *product(["P", "N", "PN"], [-10, 0, 2])]
    for route, (mode, delay) in product(["shared", "fast", "pac"], cases):
        coarse, fine = (simulate(route, mode, delay, step) for step in (5, 2.5))
        for a, b in zip(coarse, fine, strict=True):
            assert (a is None) == (b is None)
            if a is not None:
                assert abs(a - b) < 0.005, (mode, delay, a, b)
        if mode == "intact" or route == "pac":
            assert abs(fine[1] - 4.288) < 0.005
        if route == "fast":
            assert abs(fine[2] - 11.684) < 0.005
            assert abs(fine[3] - 12.153) < 0.005
            if "P" in mode:
                assert fine[1] is None and 0 < fine[4] - delay < 0.1
            if mode == "N":
                assert 0 < fine[1] - delay < 1.42
        if route == "shared" and "N" in mode:
            assert fine[1:4] == [None] * 3
        rows.append([route, mode, delay, *fine])
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory() as work:
        initial = Path.cwd()
        try:
            os.chdir(work)
            spice.D = Path(work)
            rows = study()
        finally:
            os.chdir(initial)
    table = HERE / "open_sense.csv"
    if "--write" in sys.argv:
        with table.open("w", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                [
                    "pair_tested",
                    "wire_open",
                    "open_us",
                    "t300_us",
                    "fast_us",
                    "SCP_us",
                    "OCD_us",
                    "ref120_us",
                    "fast300_mV",
                    "ref300_mV",
                    "ISN300_mV",
                    "ISP300_mV",
                ]
            )
            for route, mode, delay, *data in rows:
                writer.writerow(
                    [
                        route,
                        mode,
                        delay,
                        *("NA" if x is None else f"{x:.6f}" for x in data),
                    ]
                )
    with table.open() as stream:
        expected = list(csv.reader(stream))[1:]
    for (route, mode, delay, *data), (pair, label, when, *ref) in zip(
        rows, expected, strict=True
    ):
        assert (route, mode, delay) == (pair, label, int(when))
        for x, target in zip(data, ref, strict=True):
            assert (x is None) == (target == "NA")
            if x is not None:
                assert abs(x - float(target)) < 0.001
    print("PASS 60 ngspice transients, Kelvin lead interruptions and intact controls")
