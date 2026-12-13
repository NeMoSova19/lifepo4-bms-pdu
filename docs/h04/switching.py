"""H04 turn-off sensitivity. us, uH, uF, V, A, ohm, uJ. No device approval."""

import csv
import sys
from itertools import product
from math import exp, isclose, log1p, tanh
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

HERE = Path(__file__).parent
# VRWM label -> VBR(max), VC, IPP. Secant stress line, not a vendor model.
TVS = {"75CA": (92.18, 119.4, 253.8), "78CA": (95.81, 129.0, 234.9)}
R = 0.030


def cases():
    with (HERE.parent / "h03/interruption.csv").open() as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if float(r["bus_V"]) == 73
            and float(r["start_A"]) == 200
            and float(r["clamp_V"]) == 100
            and r["profile"] == "mid"
            and 63 < float(r["threshold_mV"]) < 64
        ]
    assert len(rows) == 3
    with (HERE / "delay.csv").open() as f:
        backup = {
            float(r["L_uH"]): float(r["upper_us"]) + 0.45
            for r in csv.DictReader(f)
            if float(r["extra_us"]) == 1.0
        }
    for row, (path, lead, part, spread, snub) in product(
        rows, product(["M", "BD"], [5, 30], TVS, [False, True], [0.0, 0.47])
    ):
        yield (
            float(row["loop_uH"]),
            sum(float(row[k]) for k in ("sense_us", "comparator_us", "logic_us")) + 0.1,
            path,
            lead,
            part,
            spread,
            snub,
            0,
            "low",
        )
        if snub and part == "78CA":
            for variant in [1, 2, 3]:
                ind = float(row["loop_uH"])
                yield (
                    ind,
                    sum(
                        float(row[k]) for k in ("sense_us", "comparator_us", "logic_us")
                    )
                    + 0.1,
                    path,
                    lead,
                    part,
                    spread,
                    snub,
                    variant,
                    "low",
                )
                yield (
                    ind,
                    backup[ind],
                    path,
                    lead,
                    part,
                    spread,
                    snub,
                    variant,
                    "high_backup",
                )


def run(lbulk, delay, path, lead, part, spread, snub, pair, sense, step=0.005):
    bus = 73.0
    n = 6 if path == "M" else 8
    opposite = n if path == "M" else 0
    vbr, vc, ipp = TVS[part]
    slope = (vc - vbr) / ipp
    lower = 87.1 if pair in (1, 3) else vbr
    loop2 = (35 - lead if pair == 3 else lead) * 0.001
    loop = lead * 0.001
    r2 = 12 if spread else 10
    vt2 = 3 if spread else 3.5
    scale = 1.30 if spread else 1.0
    start = bus / R + (200 - bus / R) * exp(-R * delay / lbulk)

    def f(t, y):
        i, v, g, h, x, a, _e1, _e2, _ec, vs, a2 = y
        # n-1 regular channels, one outlier, opposite array adds gate load.
        vg = ((n - 1) * g / 10 + h / r2 + opposite * x / 10) / (
            1 / 1.5 + (n - 1) / 10 + 1 / r2 + opposite / 10
        )
        j = (vg - g) / 10 - g / 47000
        k = (vg - h) / r2 - h / 47000
        jx = (vg - x) / 10 - x / 47000
        c = 0.00004 + 0.0024 * exp(-max(v, 0.0) / 10)
        total = 0.00757 + c

        def channel(over):
            lim = max(0.0, over) * 80
            return lim * tanh(v / (0.0025 * lim)) if lim else 0.0

        p = channel(g - 3.5)
        q = channel(h - vt2)
        tv = max(0.0, a)
        da = max(-a / 0.0005, (v - vbr - slope * tv) / loop)
        tv2 = max(0.0, a2)
        da2 = max(-a2 / 0.0005, (v - lower - slope * tv2) / loop2) if pair else 0.0
        isn = (v - vs) / 0.15 if snub else 0.0
        dv = (i - isn - (n - 1) * p - q - tv - tv2 + c * ((n - 1) * j + k) / total) / (
            n * 0.00233 + (n - 1 + scale) * c * 0.00757 / total
        )
        return [
            (bus - i * R - v) / lbulk,
            dv,
            (j + c * dv) / total,
            (k / scale + c * dv) / total,
            jx / 0.010,
            da,
            p * v,
            q * v,
            tv * (vbr + slope * tv) + tv2 * (lower + slope * tv2),
            isn / snub if snub else 0.0,
            da2,
        ]

    end = 4.0
    z = solve_ivp(
        f,
        (0, end),
        [
            start,
            start * 0.0025 / n,
            12.0,
            12.0,
            12.0,
            0.0,
            0.0,
            0.0,
            0.0,
            start * 0.0025 / n,
            0.0,
        ],
        rtol=1e-6,
        atol=1e-8,
        method="Radau",
        dense_output=True,
        max_step=step,
    )
    assert z.success
    i, v, g, h, _x, a, u, w, ec, _vs, a2 = z.y
    assert min(i) > 0 and max(g[-1], h[-1]) < 3 and abs(a[-1] + a2[-1] - i[-1]) < 10, (
        lbulk,
        path,
        lead,
        snub,
        i[-1],
        a[-1],
    )

    # Analytic extension for the clamped tail only. Ignore fast-loop L and C after end.
    def interval(first, last, intercept, rd):
        b = R + rd
        d = intercept - bus
        dt = lbulk / b * log1p((first - last) * b / (d + last * b))
        charge = (lbulk * (first - last) - d * dt) / b
        squared = (lbulk * (first**2 - last**2) / 2 - d * charge) / b
        return dt, intercept * charge + rd * squared

    split = min(i[-1], (vbr - lower) / slope) if pair else i[-1]
    duration, tail = interval(split, 0.0, lower, slope)
    if pair:
        dt, de = interval(i[-1], split, (vbr + lower) / 2, slope / 2)
        duration += dt
        tail += de
    ix = np.flatnonzero(h >= vt2)[-1]
    fine = z.sol(np.arange(0.0, 1.5, 0.0001))
    peak = max(max(a), max(a2), fine[5].max(), fine[-1].max())
    out = max(max(v), fine[1].max())
    return {
        "path": path,
        "sense": sense,
        "L_uH": lbulk,
        "Lcl_nH": lead,
        "tvs": part,
        "skew": int(spread),
        "snub_uF": snub,
        "count": 1 + int(bool(pair)),
        "pair": pair,
        "delay_us": delay,
        "drive_start_A": start,
        "peak_A": max(i),
        "Vds_V": out,
        "t_last_us": delay + z.t[ix],
        "zero_est_us": delay + end + duration,
        "outlier_mJ": w[-1] / 1000,
        "other_each_mJ": u[-1] / 1000,
        "bank_mJ": ((n - 1) * u[-1] + w[-1]) / 1000,
        "clamp_peak_A": peak,
        "upper_A": max(max(a), fine[5].max()),
        "clamp_est_mJ": (ec[-1] + tail) / 1000,
        "above_ipp": int(peak > ipp),
        "above_150": int(out >= 150),
    }


def table():
    results = [run(*s) for s in cases()]
    # Repeat the largest voltage excursion for each path with a tighter time step.
    for path in ["M", "BD"]:
        for count in (1, 2):
            row = max(
                (r for r in results if r["count"] == count and r["path"] == path),
                key=lambda r: r["Vds_V"],
            )
            test = run(*list(cases())[results.index(row)], step=0.001)
            for k in ("peak_A", "Vds_V", "outlier_mJ", "clamp_peak_A"):
                assert isclose(row[k], test[k], rel_tol=0.005), k
            print(path, count, "worst", row["Vds_V"], "1ns", test["Vds_V"])
    p = HERE / "switching.csv"
    if "--write" in sys.argv:
        with p.open("w", newline="") as s:
            writer = csv.DictWriter(s, results[0].keys(), lineterminator="\n")
            writer.writeheader()
            for row in results:
                writer.writerow(
                    {
                        k: f"{v:.6f}" if isinstance(v, float) else v
                        for k, v in row.items()
                    }
                )
    with p.open() as s:
        for old, row in zip(csv.DictReader(s), results, strict=True):
            for k, val in row.items():
                if isinstance(val, float):
                    assert isclose(
                        float(old[k]), val, abs_tol=0.00001, rel_tol=0.002
                    ), (k, val)
                else:
                    assert old[k] == str(val)
    print(
        "PASS H04 dynamics",
        len(results),
        "cases",
        sum(r["above_150"] for r in results),
        "VDS alerts",
        sum(r["above_ipp"] for r in results),
        "IPP alerts",
    )


if __name__ == "__main__":
    table()
