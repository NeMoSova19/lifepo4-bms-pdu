import csv
import math
from itertools import product as cross
from pathlib import Path

import numpy as np

H = Path(__file__).resolve().parents[1]
R = H.parent / "research"
D = H / "results"


def rows(f, sep=","):
    return list(csv.DictReader(f.open(encoding="utf-8-sig"), delimiter=sep))


def save(name, cols, a):
    with (D / (name + ".csv")).open("w", newline="", encoding="utf-8-sig") as file:
        w = csv.writer(file)
        w.writerow(cols.split())
        w.writerows(a)
    print(name, len(a))


# Source SEMITEC AT Thermistor, p.13. Selected points. Difference solely due to the Beta approximation.
a = []
for t, r in [
    (-50, 329.5),
    (-40, 188.5),
    (-20, 67.77),
    (0, 27.28),
    (25, 10),
    (50, 4.160),
    (70, 2.228),
    (85, 1.451),
    (100, 0.9731),
    (110, 0.7576),
]:
    t_est = 1 / (1 / 298.15 + math.log(r / 10) / 3435) - 273.15
    v = 2 * r / (10 + r)
    a.append([t, r, t_est, t_est - t, v, round(4096 * v / 2.5), 4 * r / (10 + r) ** 2])
save("ntc", "real_C R_kohm inferred_beta_C error_C V_2V_10k counts_2p5V mW", a)
# Cross-check charging arithmetic independently. Charge and load may cancel.
for r in rows(next(R.glob("R44*csv")), ";"):
    i = float(r["I_AUX_A"]) - float(r["I_charger_A"])
    assert (
        i
        == float(r["I_bat_discharge_positive_A"])
        == -float(r["I_charge_battery_positive_A"])
    )
# One additional architecture comparison. Conduction only, no qualification of relay/solid-state paths
a = []
for v, cf, r, load in cross([25, 44.8, 73], [5, 10, 20], [10, 22, 47], [0, 0.1, 0.25]):
    C = cf * 0.001
    vf = v - load * r
    for target in [0.95, 1 - 0.5 / v]:
        t = -r * C * math.log(1 - target * v / vf) if vf > target * v else None
        # exact P_R integral under constant post-contact load
        b = v / r - load
        tau = r * C
        e = (
            r
            * (
                load**2 * t
                + 2 * load * b * tau * (1 - math.exp(-t / tau))
                + b * b * tau / 2 * (1 - math.exp(-2 * t / tau))
            )
            if t
            else ""
        )
        a.append(
            [
                v,
                cf,
                r,
                load,
                target,
                t or "never",
                e,
                bool(t and t < 2),
                v * (1 - target) / 0.01,
            ]
        )
save(
    "pre_limit",
    "V C_mF R_ohm load_A target time_s energy_R_J t_lt_2s_before_margin surge_10mohm_A",
    a,
)
a = []
for v, r in cross([11.4, 12, 12.6], [0.9, 1, 1.1]):
    coil = v / (41.6 * r)
    p = 1.5348
    required = coil + 0.06 + p / v
    a.append([v, r, coil, coil * v, required, required + 0.68586878 / 2])
save("te_coil", "VP R_factor coil_A coil_W all_A peak_with_assumed_ripple_A", a)
# Analytic impulse thresholds vs Kelvin differential series inductance. Time is microseconds.
a = []
for R, Ls, tau, I in cross([125, 250], [0, 1, 4], [0.2, 2, 10], [150, 200]):
    for tr in (1, 5, 20):
        slope = I / tr
        base = R * 1e-3 * I
        dv = Ls * slope
        last = base * (1 - tau / tr * (1 - math.exp(-tr / tau))) + dv * (
            1 - math.exp(-tr / tau)
        )
        a.append([R, Ls, tau, I, tr, base, base + dv, last, max(last, base)])
save(
    "sense_ramp",
    "uohm L_nH RC_us step_A rise_us dc_mV raw_end_mV rc_end_mV rc_peak_mV",
    a,
)
# Guard band thought experiment. Includes adverse shunt tolerance/TCR but no calibration.
a = []
for r, g in [(250, 4), (125, 8), (250, 2)]:
    for comp, scale, offs in [("SCP", 1, 0), ("OCx", g, 0), ("OCx_8mV_stress", g, 8)]:
        for target in [50, 200, 250, 300, 400]:
            lsb = 500 / 256
            nom = target * scale * r * 0.001
            h = (110 if r == 250 else 175) * 80e-6
            ge = 0.02 if scale != 1 else 0
            low = ((nom * 0.995 - lsb / 2 - 10) / scale / (1 + ge) - offs) / (
                r * 0.001 * 1.05 * (1 + h)
            )
            high = ((nom * 1.005 + lsb / 2 + 10) / scale / (1 - ge) + offs) / (
                r * 0.001 * 0.95 * (1 - h)
            )
            a.append(
                [
                    r,
                    g,
                    comp,
                    target,
                    nom,
                    low,
                    high,
                    high * g * r * 0.001,
                    nom <= 500 and high * g * r * 0.001 <= 300,
                ]
            )
save(
    "trip_uncertainty",
    "uohm gain path test_A nominal_mV low_A high_A ideal_DA_at_high_mV inside_nominal_DA_only",
    a,
)
# A single short to return corrupts all five straps. Alternative extended Hamming with a nonzero offset.
code = {}
for n in range(10, 21):
    d = [(n - 10) >> i & 1 for i in range(4)]
    b = [
        d[0] ^ d[1] ^ d[3],
        d[0] ^ d[2] ^ d[3],
        d[0],
        d[1] ^ d[2] ^ d[3],
        d[1],
        d[2],
        d[3],
    ]
    b.append(sum(b) % 2)
    code[n] = sum(x << i for i, x in enumerate(b)) ^ 3
a = []
for n, s in code.items():
    dist = min((s ^ t).bit_count() for m, t in code.items() if m != n)
    assert dist >= 4 and s not in (0, 255)
    a.append([n, format(s, "08b")[::-1], dist])
save("id_alternative", "N LSB_first d_min", a)
# Independent physical consistency checks on saved ngspice output
S = H / "spice"
for r in rows(S / "transfer.csv"):
    assert 0 < float(r["eff"]) < 1 and float(r["IL_RMS"]) > abs(float(r["IL_mean"]))
    assert (
        abs(float(r["upper_out_A"]) + float(r["lower_in_A"]) - float(r["IL_mean"]))
        < 0.0002
    )
for r in rows(S / "filter.csv"):
    if r["diode"] == "0":
        R0 = float(r["Rpack_mohm"]) / 1000
        V0 = 44.8 - R0 * 120
        v = (V0 + math.sqrt(V0**2 - 4 * 900 * (R0 + 0.015))) / 2
        assert abs(v - float(r["Vaux0"])) < 0.0001
    else:
        assert float(r["IAUX_min"]) > -0.0001
for r in rows(S / "driver.csv"):
    assert float(r["v_end_V"]) < 0.01 and float(r["peak_gate_V"]) < float(r["Vcc2_V"])
assert (
    len(rows(S / "driver.csv")) == 6
    and len(rows(S / "filter.csv")) == 16
    and len(rows(S / "transfer.csv")) == 4
)
print(
    "PASS R44 all 462 rows, SPICE transfer KCL, efficiency, AUX DC roots/reverse blocking, gate end points"
)
print("numpy", np.__version__)
