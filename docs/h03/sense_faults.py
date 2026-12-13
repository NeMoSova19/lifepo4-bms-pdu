"""H03 analog fault injection with a low voltage surrogate and ideal comparators."""

import os
import sys
import tempfile
from itertools import product
from pathlib import Path

import numpy as np
from interruption import HERE, table

sys.path.insert(0, str(HERE.parent / "review/scripts"))
import spice

FAULTS = (
    "healthy",
    "open_PF",
    "open_NF",
    "open_PA",
    "open_NA",
    "open_Ptap",
    "open_Ntap",
    "short_PF",
    "short_NF",
    "short_PA",
    "short_NA",
    "bridge_fast",
    "bridge_pac",
    "bridge_taps",
    "open_feed",
    "open_bias",
    "short_ref_cap",
    "no_monitor",
    "common_zero",
    "stuck_OK",
    "short_upper",
)
NODES = {
    "short_PF": "pf 0",
    "short_NF": "nf 0",
    "short_PA": "pa 0",
    "short_NA": "na 0",
    "bridge_fast": "pf nf",
    "bridge_pac": "pa na",
    "bridge_taps": "pt nt",
    "short_ref_cap": "ref 0",
    "short_upper": "mon limit",
}


def test(f, common, step, protected):
    # t=2us to 2.002us for contact opening. Input 50 -> 90mV in 12us from t=12us.
    def sw(name, a, b):
        ctrl = "event" if f == "open_" + name else "ok"
        return f"S{name} {a} {b} {ctrl} 0 lead"

    pulse = 0 if f == "common_zero" else 1
    pairs = [
        ("PF", "pt", "pf", 1000, "ref"),
        ("NF", "nt", "nf", 100, "fast"),
        ("PA", "pt", "pa", 100, "isp"),
        ("NA", "nt", "na", 100, "isn"),
    ]
    switches = "\n".join(
        sw(*row)
        for row in [
            ("Ptap", "p", "pt"),
            ("Ntap", "n", "nt"),
            ("PF", "pt", "pf"),
            ("NF", "nt", "nf"),
            ("PA", "pt", "pa"),
            ("NA", "nt", "na"),
            ("feed", "rail", "vtop"),
            ("bias", "rail", "vbias"),
        ]
    )
    target = NODES.get(f, "")
    if protected:
        # Same components. Fault is on the long runs beyond the takeoff resistors.
        for _, _, wire, _, node in pairs:
            target = " ".join(node if p == wire else p for p in target.split())
    short = f"Rx {target} 0.01" if target else ""
    deck = f"""H03 independent taps, surrogate stimulus
Vp p 0 {common}m
Vn n p PWL(0 {50 * pulse}m 12u {50 * pulse}m 24u {90 * pulse}m)
Vgood ok 0 1
Vfault event 0 PWL(0 1 1.999u 1 2.001u 0)
.model lead sw(ron=0.01 roff=1e12 vt=0.5 vh=0)
{switches}
{short}
Vrail rail 0 3.3
Vmon mon 0 {0 if f == "no_monitor" else 2.5}
Rlim mon limit 19.8k
Rlimb limit 0 1k
Rb vbias fast 330k
Rin nf fast 100
Cin fast 0 1n
Rtop vtop ref 49.9k
Rbottom pf ref 1k
Cref ref 0 100p
Rp pa isp 100
Rn na isn 100
Cp isp 0 100n
Cn isn 0 100n
Cd isp isn 10.1n
.options reltol=1e-6 vntol=1n abstol=1p
.tran {step}n 52u 0 {step}n"""
    t, x, r, h, p, n = spice.run(
        "sense", deck, ["v(fast)", "v(ref)", "v(limit)", "v(isp)", "v(isn)"], 52e-6
    )

    def crossing(d):
        indices = np.flatnonzero(d >= 0)
        if not len(indices):
            return None
        i = indices[0]
        if not i:
            return 0.0
        return (t[i - 1] + (t[i] - t[i - 1]) * d[i - 1] / (d[i - 1] - d[i])) * 1e6

    fast = None if f == "stuck_OK" else crossing(x - r)
    broken = crossing(r - h)
    pac = crossing(n - p - 0.5 * 132 / 255 / 4)
    first = min((z for z in [fast, broken] if z is not None), default=None)
    return [fast, broken, pac, first, 1e3 * x[-1], 1e3 * r[-1], 1e3 * (n[-1] - p[-1])]


def study():
    for protected, fault, cm in product((False, True), FAULTS, [-20, 0, 20]):
        a, b = [test(fault, cm, step, protected) for step in (5, 2.5)]
        for x, y in zip(a, b, strict=True):
            assert (x is None) == (y is None)
            if x is not None:
                assert abs(x - y) < 0.02, (fault, cm, x, y)
        fast, det, pac, first, *_ = b
        if fault == "healthy":
            assert 16 < fast < 17 and det is None
        if fault == "open_PF":
            assert 2 < det < 2.2
        if fault == "open_NF":
            assert 2 < fast < 4
        if fault == "open_Ntap":
            assert first is None and pac is None
        if protected and fault in ("short_NA", "bridge_pac"):
            assert 16 < fast < 17
        if protected and fault in ("short_NF", "bridge_fast"):
            assert pac is not None
        status = (
            "miss"
            if first is None
            else (
                "initial"
                if first < 2
                else "before_ramp"
                if first < 12
                else "during_or_after"
            )
        )
        yield (
            "after_R" if protected else "before_R",
            fault,
            cm,
            *("NA" if x is None else x for x in b),
            status,
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with tempfile.TemporaryDirectory() as work:
        initial = Path.cwd()
        try:
            os.chdir(work)
            spice.D = Path(work)
            rows = list(study())
        finally:
            os.chdir(initial)
    # Numerical regressions allow sub-ns differences between ngspice builds.
    name = "sense_faults"
    header = "short_location fault cm_mV fast_us overref_us OCD_us first_local_us end_fast_mV end_ref_mV end_diff_mV local"
    if "--write" in sys.argv:
        table(name, header, rows)
    else:
        import csv

        with (HERE / (name + ".csv")).open() as stream:
            reader = csv.reader(stream)
            assert next(reader) == header.split()
            for row, expected in zip(rows, reader, strict=True):
                for v, s in zip(row, expected, strict=True):
                    if str(v) != s:
                        assert abs(float(v) - float(s)) < 0.001
        print(
            "PASS 252 transients, 2 fault locations, 21 cases, 3 offsets, 2 time steps"
        )
