"""Two interrupting banks, nonlinear gate charge and coupled suppressor leads. V,A,us,uH,uF."""

import csv
import math
import sys
from itertools import product
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

HERE = Path(__file__).parent
RD = (129 - 95.81) / 234.9


def branch(v, a, b, la, lb, shared, knee):
    # Lii = private + common. Diode current cannot fall faster than its 0.5 ns release bound.
    x = v - 95.81 - RD * max(a, 0.0)
    y = v - knee - RD * max(b, 0.0)
    u = la + shared
    w = lb + shared
    det = u * w - shared**2
    da = (x * w - y * shared) / det
    db = (y * u - x * shared) / det
    f = -a / 0.0005
    g = -b / 0.0005
    if da < f:
        da, db = f, (y - shared * f) / w
    if db < g:
        db, da = g, max(f, (x - shared * g) / u)
    return da, db


def channel(v, g, vt):
    k = max(g - vt, 0) * 80
    return k * math.tanh(v / (0.0025 * k)) if k else 0.0


def run(mode, delay, L, lead1, lead2, shared, knee, skew, step=0.005):
    # M has the gate load of the reverse bank too. Omitted section assumed ideal short.
    paths = {
        "M": [(6, 0)],
        "BD": [(8, 0)],
        "both": [(6, 0), (8, 0)],
        "M_first": [(6, 0), (8, 0.25)],
        "BD_first": [(6, 0.25), (8, 0)],
    }[mode]
    start = 73 / 0.03 + (200 - 73 / 0.03) * math.exp(-delay * 0.03 / L)
    y0 = [start]
    for n, _ in paths:
        drop = start * 0.0025 / n
        y0.extend([drop, 12.0, 12.0, 12.0, 0.0, 0.0, drop])
    rg, vt, scale = (12, 3, 1.30) if skew else (10, 3.5, 1.0)

    def ode(t, y):
        current = y[0]
        dy = [0.0]
        voltage = 0.0
        for j, (n, fire) in enumerate(paths):
            v, g, h, reverse, a, b, sn = y[1 + j * 7 : 8 + j * 7]
            voltage += v
            opp = 6 if n == 6 else 0
            drv = 0 if t >= fire else 12
            node = (drv / 1.5 + (n - 1) * g / 10 + h / rg + opp * reverse / 10) / (
                1 / 1.5 + (n - 1) / 10 + 1 / rg + opp / 10
            )
            r = (node - g) / 10 - g / 47000
            q = (node - h) / rg - h / 47000
            cr = 0.00004 + 0.0024 * math.exp(-max(0.0, v) / 10)
            ct = 0.00757 + cr
            cap = 0.00233 * n + (n - 1 + scale) * 0.00757 * cr / ct
            snub = (v - sn) / 0.15
            net = (
                current
                - snub
                - max(a, 0)
                - max(b, 0)
                - (n - 1) * channel(v, g, 3.5)
                - channel(v, h, vt)
            )
            dv = (net + cr / ct * ((n - 1) * r + q)) / cap
            da, db = branch(v, a, b, lead1 * 0.001, lead2 * 0.001, shared * 0.001, knee)
            dy.extend(
                [
                    dv,
                    (r + cr * dv) / ct,
                    (q / scale + cr * dv) / ct,
                    ((node - reverse) / 10 - reverse / 47000) / 0.010,
                    da,
                    db,
                    snub / 0.47,
                ]
            )
        dy[0] = (73 - 0.03 * current - voltage) / L
        return dy

    stop = 1.65
    z = solve_ivp(
        ode,
        [0, stop],
        y0,
        method="LSODA",
        t_eval=np.linspace(0, stop, 8251),
        rtol=3e-7,
        atol=1e-8,
        max_step=step,
    )
    assert z.success and z.y[0].min() > 0
    peaks = []
    for j, (n, _) in enumerate(paths):
        v, _g, h, _, a, b, _ = z.y[1 + j * 7 : 8 + j * 7]
        hot = np.maximum(h - vt, 0) * 80
        current = hot * np.tanh(v / (0.0025 * np.maximum(hot, 1e-20)))
        inst = current * v
        assert h[-1] < vt
        peaks.append(
            (
                v.max(),
                max(a.max(), b.max()),
                inst.max(),
                np.trapezoid(inst, z.t) / 1000,
                current[v >= 50].max(initial=0),
                np.max(np.where(v > 50, current * v, 0)),
            )
        )
    vds, ipp, power, energy, amps, stress = np.max(peaks, axis=0)
    return {
        "mode": mode,
        "delay_us": delay,
        "L_uH": L,
        "leg1_nH": lead1,
        "leg2_nH": lead2,
        "shared_nH": shared,
        "knee_V": knee,
        "skew": skew,
        "drive_A": start,
        "peak_A": z.y[0].max(),
        "Vds_V": vds,
        "margin150_V": 150 - vds,
        "max_TVS_A": ipp,
        "margin_IPP_A": 234.9 - ipp,
        "hot_A_above50V": amps,
        "hot_peak_W": power,
        "hot_mJ": energy,
        "box100_C": 100 + power * 0.011,
        "box125_C": 125 + power * 0.011,
        "proxy100": int(stress > 9000),
        "proxy125": int(stress > 6000),
        "IPP": int(ipp > 234.9),
        "VDS": int(vds >= 150),
    }


def cases():
    with (HERE.parent / "h04/delay.csv").open() as f:
        delays = {
            float(r["L_uH"]): float(r["upper_us"]) + 0.45
            for r in csv.DictReader(f)
            if float(r["extra_us"]) == 1
        }
    for path, skew in product(["M", "BD"], [0, 1]):
        yield path, delays[1], 1, 30, 5, 0, 87.10, skew
    for path, skew, L, geom in product(
        ["M", "BD", "both", "M_first", "BD_first"],
        [0, 1],
        [1, 5, 20],
        [
            (5, 5, 0, 87.1),
            (5, 5, 5, 87.1),
            (5, 5, 5, 95.81),
            (30, 5, 5, 87.1),
            (5, 30, 5, 87.1),
            (30, 30, 0, 95.81),
            (30, 30, 5, 95.81),
        ],
    ):
        yield path, delays[L], L, *geom, skew
    for d, mode, geom in product(
        [1.684, 1.934, 2.184, 2.434, 2.684],
        ["M", "BD", "both"],
        [(30, 5, 0, 87.1), (30, 5, 5, 87.1), (5, 5, 5, 95.81)],
    ):
        yield mode, d, 1, *geom, 1


def main():
    dataset = list(cases())
    out = [run(*s) for s in dataset]
    with (HERE.parent / "h04/switching.csv").open() as f:
        old = {
            (r["path"], int(r["skew"])): r
            for r in csv.DictReader(f)
            if r["count"] == "2" and r["above_ipp"] == "1"
        }
    assert len(old) == 4
    for r in out[:4]:
        match = old[r["mode"], r["skew"]]
        assert r["IPP"] and abs(r["max_TVS_A"] - float(match["clamp_peak_A"])) < 0.1
    for col in ["max_TVS_A", "Vds_V", "hot_peak_W"]:
        i = max(range(len(out)), key=lambda i: out[i][col])
        refined = run(*dataset[i], step=0.001)
        assert math.isclose(out[i][col], refined[col], rel_tol=0.005)
        print(col, dataset[i], out[i][col], refined[col])
    p = HERE / "commutation.csv"
    if "--write" in sys.argv:
        with p.open("w", newline="") as s:
            w = csv.DictWriter(s, out[0].keys(), lineterminator="\n")
            w.writeheader()
            for row in out:
                w.writerow(
                    {
                        k: f"{v:.6f}" if isinstance(v, float) else v
                        for k, v in row.items()
                    }
                )
    with p.open() as f:
        for a, b in zip(csv.DictReader(f), out, strict=True):
            for k, v in b.items():
                if isinstance(v, float):
                    assert math.isclose(v, float(a[k]), rel_tol=0.002, abs_tol=1e-4), (
                        k,
                        v,
                        a[k],
                    )
                else:
                    assert str(v) == a[k]
    print("PASS commutation", len(out), "incl 4 H04 reproductions")


if __name__ == "__main__":
    main()
