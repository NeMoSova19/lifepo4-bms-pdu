"""Cross-check both time steps, evaluate storage and timing margins, verify harness including ID."""

import csv
import itertools
import math
from pathlib import Path

import matplotlib
import numpy as np

H = Path(__file__).resolve().parents[1]
D = H / "results"
R = H.parent / "research"
S = H / "spice"


def rows(f, sep=","):
    return list(csv.DictReader(f.open(encoding="utf-8-sig"), delimiter=sep))


def save(name, cols, a):
    with (D / (name + ".csv")).open("w", newline="", encoding="utf-8-sig") as file:
        w = csv.writer(file)
        w.writerow(cols.split())
        w.writerows(a)
    print(name, len(a))


assert __debug__
print("numpy", np.__version__, "matplotlib", matplotlib.__version__)
a = []
for key, inputs in [("filter", 5), ("transfer", 3), ("driver", 3)]:
    p = rows(S / (key + ".csv"))
    q = rows(S / "fine" / (key + ".csv"))
    for x, y in zip(p, q, strict=True):
        assert list(x.items())[:inputs] == list(y.items())[:inputs]
    for field in list(p[0])[inputs:]:
        delta = []
        for x, y in zip(p, q, strict=True):
            if x[field] == "unreached" or y[field] == "unreached":
                assert x[field] == y[field]
            else:
                delta.append(abs(float(x[field]) - float(y[field])))
        a.append([key, field, len(delta), max(delta)])
        print(key, field, round(max(delta), 7))
save("convergence", "test metric valid_pairs max_abs_difference", a)
# Original ngspice log is local. Check the summaries and row counts.
# Time to an arbitrary total current bound for a single upstream source and a given RL fault.
a = []
for v, r, L, i0, limit in itertools.product(
    (25, 44.8, 73), (0.01, 0.03, 0.06), (1, 5, 20), (150, 200), (250, 300, 500, 1000)
):
    iss = v / r
    t = -L / r * math.log((iss - limit) / (iss - i0)) if iss > limit else ""
    a.append([v, r * 1e3, L, i0, limit, t])
save("time_to_current", "V mOhm uH I_start I_bound time_us_blank_asymptote_or_below", a)
# Hold-up with ideal isolation and constant load
a = []
for v0, vm, p, t in itertools.product(
    [25, 35, 44.8, 51.1, 73], [20, 30, 36], [300, 900, 1500], [0.3, 1, 10, 100]
):
    if vm >= v0:
        continue
    a.append([v0, vm, p, t, 2 * p * t / (v0 * v0 - vm * vm), p / vm])
save("hold", "Vstart Vmin watts ms mF min_end_A", a)
# Match 88 physical positions to their intended wiring and independently count all half bridges
h = rows(next(R.glob("R49-harness*csv")), ";")
for entry in rows(D / "config.csv"):
    n = int(entry["N"])
    d = {
        (x["connector"], int(x["logical_position"])): (
            x["net"],
            x["harness_connection"],
        )
        for x in h
        if int(x["N"]) == n
    }
    assert len(d) == 88
    for j in range(21):
        assert d["J_S", j + 1] == ("V" + str(j), "B" + str(min(j, n)))
    assert d["J_S", 22] == ("NC", "NC")
    for j, b in enumerate(entry["ID_LSB"]):
        assert d["J_ID", j + 1] == ("ID" + str(j) if j < 4 else "PARITY", b)
    assert [d["J_ID", j] for j in [6, 7, 8]] == [
        ("PRESENCE", "present"),
        ("ID_RETURN", "GND_IC"),
        ("NC", "NC"),
    ]
    for k in range(1, 20):
        bank, base = (1, 1) if k <= 8 else (2, 9) if k <= 14 else (3, 15)
        for j, term in enumerate("NCP"):
            assert d["J_BAL" + str(bank), 3 * (k - base) + j + 1] == (
                f"A{k}_{term}",
                f"B{k - 1 + j}" if k < n else "NC",
            )
    assert d["J_BAL3", 16] == ("NC", "NC")
print("PASS all 968 logical positions, including code, return, NC and bank positions")
for x in rows(next(R.glob("R51-balancer*csv")), ";"):
    k = x["channel"]
    c = x["component_local"]
    t = x["terminal"]
    extra = {
        ("RLED", "1"): "LOGIC_3V3",
        ("RLED", "2"): f"LED{k}_A",
        ("NC_RELAY", "LED_A"): f"LED{k}_A",
        ("NC_RELAY", "CONTACT_A"): f"A{k}_EN",
        ("NC_RELAY", "CONTACT_B"): f"A{k}_N",
        ("CPAIREXTRA", "TBD"): "TBD",
    }
    if (c, t) in extra:
        assert x["net"] == extra[c, t]
print("PASS extended checks R51 relay, RLED, CPAIREXTRA")
