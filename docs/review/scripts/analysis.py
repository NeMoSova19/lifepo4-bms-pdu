"""H01 engineering screening. Not ratings, trip settings, SOA or cell data."""

import csv
import math
from itertools import product as cross
from pathlib import Path

import numpy as np

H = Path(__file__).resolve().parents[1]
R = H.parent / "research"
D = H / "results"
D.mkdir(exist_ok=True)


def source(p):
    return list(
        csv.DictReader(next(R.glob(p)).open(encoding="utf-8-sig"), delimiter=";")
    )


def save(name, cols, a):
    with (D / (name + ".csv")).open("w", newline="", encoding="utf-8-sig") as file:
        w = csv.writer(file)
        w.writerow(cols.split())
        for r in a:
            w.writerow(
                [
                    round(float(v), 8) if isinstance(v, (float, np.floating)) else v
                    for v in r
                ]
            )
    print(name, len(a))


# Sense and harness diagnostics, including double-bit aliases
codes = {int(r["N"]): r["word_LSB_first"] for r in source("R49-id*csv")}
harness = source("R49-harness*csv")
h = []
faults = []
for n, s in codes.items():
    assert s == format(n - 10, "04b")[::-1] + str((n - 10).bit_count() % 2)
    pairs = [r for r in harness if int(r["N"]) == n and r["role"] == "active"]
    assert len(pairs) == 3 * (n - 1)
    valid = [m for m, x in codes.items() if sum(i != j for i, j in zip(x, s)) == 2]
    for m in valid:
        faults.append(
            [
                n,
                m,
                s,
                codes[m],
                ",".join(str(i) for i, (a, b) in enumerate(zip(s, codes[m])) if a != b),
            ]
        )
    # 21 equal series R and a differential C between consecutive VB pins
    lambdamax = 2 + 2 * math.cos(math.pi / 21)
    h.append(
        [
            n,
            2 * n,
            2.5 * n,
            3.2 * n,
            3.65 * n,
            n - 1,
            n // 2,
            (n - 1) // 2,
            20 - n,
            len(pairs),
            57 - len(pairs),
            s,
            len(valid),
            5 * n,
            100 * 100e-9 * lambdamax * 1e6,
        ]
    )
save(
    "config",
    "N cells V_low_example V_nom_example V_high_example pairs odd even extra_VB active_BAL_pins NC_BAL_pins ID_LSB double_alias_count scan_ms_typ maxRC_us",
    h,
)
save("aliases", "from_N to_N from_code to_code flipped_index", faults)
assert sum(x[12] for x in h) == len(faults)
# Shunt screening and DAC hypotheses. ±2% gain only specified in limited conditions.
a = []
b = []
for r, g in [(250, 4), (125, 8), (250, 2), (125, 4), (250, 8)]:
    for amps in (150, 170, 180, 200, 250, 300, 400):
        f = 1.05 * (1 + (110 if r == 250 else 175) * 1e-6 * 80)
        v = r * amps / 1000
        scaled = g * v
        worst = scaled * f * 1.02
        a.append(
            [
                r,
                g,
                amps,
                v,
                scaled,
                worst,
                (v * f + 8) * g * 1.02,
                300 - worst,
                amps**2 * r * 1e-6,
                amps**2 * r * 1e-6 * f,
                1.25 / 65536 / (r * 1e-6 * g) * 1000,
            ]
        )
    for effective in (1, g):
        s = r * effective / 1000
        b.append(
            [
                r,
                g,
                effective,
                500 / 256 / s,
                10 / s,
                50 / s,
                (500 / 256 / 2 + 10) / s,
                300 / (r * g / 1000),
            ]
        )
save(
    "shunt",
    "R_uohm G I_A raw_mV DA_mV plus_tol_mV plus_tol_and_8mV_mV margin_before_offset_mV P_W hot_W IADC_mA_LSB",
    a,
)
save(
    "comparator",
    "R_uohm DA hypothetical_gain A_LSB A_offset A_hys A_quant_half_plus_offset I_at_DA_300mV",
    b,
)
# High-impedance level detector error at nominal reference; not the AFE delay
a = []
for rt, rb, ref in cross((8.2,), (1.8,), (0.65, 1.95)):
    for cap in (2, 5, 15):
        vals = [
            (ref * (1 + e * 0.01) + o * 0.004)
            * (1 + rt * (1 + t * 0.01) / (rb * (1 + l * 0.01)))
            + i * 0.005 * rt * (1 + t * 0.01)
            for e, o, t, l, i in cross((-1, 1), repeat=5)
        ]
        tau = rt * rb / (rt + rb) * cap
        a.append(
            [
                rt,
                rb,
                ref,
                cap,
                min(vals),
                max(vals),
                tau,
                tau * math.log(7 / min(vals)) if ref < 1 else "n/a",
            ]
        )
save(
    "detector", "Rtop_M Rbottom_M Vref Cin_pF Vin_min Vin_max tau_us fall7_to_min_us", a
)
# Driver loss of bias and shared bank charge
a = []
for n, rg in cross([4, 6, 8, 10, 12, 16, 20], [10000, 47000, 100000]):
    a.append(
        [
            n,
            rg,
            n * 139,
            n * 139 / 5000,
            12 / rg * n * 1000,
            13.9e-9 * rg * math.log(12 / 3) * 1e6,
            n * 139e-9 / 0.47e-6,
        ]
    )
save(
    "gates",
    "count Rgs_ohm Q_nC t_avg5A_us leakage_mA t_passive_to3_us VCP_drop_ideal_10Vcharge_V",
    a,
)


# Analytic power and heat. Common 406.53 uohm is R42 scenario, not measured.
def loss(m, a, c, k, n, na, r, hot, paths):
    i = m + a - c
    pc = 2 * i * i * hot / k if k else 0
    pm = 2 * m * m * hot / n
    pa = 2 * a * a * hot / na if na else 0
    pch = 2 * c * c * hot / 2
    sh = i * i * r * 1e-6
    bus = i * i * 0.00040653
    # added branch copper/fuse/contact and resistive sensing, sensitivity only
    extra = paths * (m * m * 0.000425 + (a * a + c * c) * 0.0008)
    return [pc, pm, pa, pch, sh, bus, extra, sum((pc, pm, pa, pch, sh, bus, extra, 3))]


a = []
for (m, c), a0, k, n, r, hot in cross(
    [(120, 0), (150, 0), (0, 20), (0, 50)],
    (0, 20, 30, 50),
    (0, 6, 8, 10),
    (4, 6, 8),
    (125, 250),
    (0.00325, 0.004, 0.005),
):
    na = 2 if a0 else 0
    x = loss(m, a0, c, k, n, na, r, hot, 1)
    a.append(
        [
            m,
            a0,
            c,
            m + a0 - c,
            k,
            n,
            na,
            r,
            hot * 1000,
            2 * (k + n + na + 2),
            *x,
            x[-1] - x[-2],
            (m / n * 1.25) ** 2 * hot,
        ]
    )
save(
    "power",
    "M_A A_A C_A Ibat_A Ncommon Nmotor Naux shunt_uohm Rhot_mohm count_FET Pcommon Pmotor Paux Pcharge Pshunt Pbus Pextra Psum_W Pbase_W Motor_one_125pct_W",
    a,
)


# Constant heat 2 state network, closed-form state transition about fixed coolant inlet
def cycle(p1, p0, t, r1, r2, c1, c2, s, flow=True):
    b = np.array([p1 / c1, (p0 - p1) / c2])
    L = np.array(
        [
            [-1 / r1 / c1, 1 / r1 / c1],
            [1 / r1 / c2, (-1 / r1 - (1 / r2 if flow else 0)) / c2],
        ]
    )
    w, u = np.linalg.eig(L)
    B = np.linalg.solve(u, b)
    S = np.linalg.solve(u, s)
    return u @ (
        S * np.exp(w * t)
        + B * np.array([math.expm1(q * t) / q if abs(q) > 1e-10 else t for q in w])
    )


a = []
for m, a0, dt, k, n, f, r2, c2, rest in cross(
    [120, 150],
    [30, 50],
    [1],
    [6, 8, 10],
    [4, 6, 8],
    [0.25, 0.5, 1.0],
    [0.12, 0.35],
    [200, 600],
    [60, 600],
):
    dt = 180 if m == 120 else 10
    p = loss(m, a0, 0, k, n, 2, 250, 0.004, 1)[-1]
    one = 0.004 * (1.25 * max(m / n, (m + a0) / k, a0 / 2)) ** 2
    rplate = r2 + 0.5 / (f / 60 * 4180)
    s = np.zeros(2)
    first = cycle(one, p, dt, 2, rplate, 1.2, c2, s)
    for j in range(10):
        peak = cycle(one, p, dt, 2, rplate, 1.2, c2, s)
        s = cycle(0, 0, rest, 2, rplate, 1.2, c2, peak)
    stalled = cycle(one, p, dt, 2, rplate, 1.2, c2, np.zeros(2), False)
    a.append(
        [
            m,
            a0,
            dt,
            k,
            n,
            f,
            r2,
            c2,
            rest,
            p,
            one,
            p * 60 / 4180 / f,
            first[0],
            peak[0],
            peak[1],
            stalled[0],
        ]
    )
save(
    "thermal",
    "M_A AUX_A pulse_s nc nm flow_Lmin Rplate_KW Cplate_JK rest_s heat_W single_hot_W steady_water_dK first_Tj_dK cycle10_Tj_dK cycle10_plate_dK stopped_first_Tj_dK",
    a,
)
a = []
for d, L, f in cross([0.003, 0.005, 0.008], [1.0, 3.0], [0.25, 0.5, 1.0]):
    q = f / 60000
    v = q / (math.pi * d * d / 4)
    Re = 1000 * v * d / 0.001
    friction = 64 / Re if Re < 2300 else 0.3164 / Re**0.25 if Re > 4000 else None
    dp = (friction * L / d + 6) * 1000 * v * v / 2 if friction else None
    a.append(
        [d * 1000, L, f, v, Re, dp if dp else "transition", dp * q if dp else "TBD"]
    )
save("hydraulic", "diam_mm length_m Lmin m_s Re deltaP_Pa P_hyd_W", a)
# Inverter precharge, clamp envelope and inductive current growth without a clearing element
a = []
b = []
e = []
for v, cf, r, load in cross(
    [25, 44.8, 51.1, 73], [1, 5, 10, 20], [10, 22, 47], [0, 0.1, 0.25]
):
    vf = v - r * load
    t = (
        -r * cf * 0.001 * math.log(1 - 0.95 * v / vf)
        if vf > 0.95 * v
        else "unreachable"
    )
    a.append(
        [v, cf, r, load, v / r, v * v / r, 0.0005 * cf * v * v, vf, t, 0.05 * v / 0.010]
    )
save(
    "precharge",
    "V C_mF R_ohm load_A I_initial_A P_peak_W energy_noload_J Vinf t95_s residual95_10mohm_A",
    a,
)
for v, rl, L in cross([25, 44.8, 73], [10, 30, 60], [1, 5, 20]):
    for t in (1, 5, 10, 25, 50, 75, 100):
        r = rl * 0.001
        I = v / r + (150 - v / r) * math.exp(-t * 1e-6 * r / (L * 1e-6))
        b.append([v, rl, L, t, I, 0.5 * L * 1e-6 * I * I, 1e3 * L * (I - 150) / t])
    for vc in (95, 110, 126):
        for i in (200, 500):
            if rl != 10:
                continue
            e.append(
                [
                    v,
                    L,
                    i,
                    vc,
                    L * i / (vc - v),
                    0.5 * L * 1e-6 * i * i * vc / (vc - v),
                    i * vc,
                    vc + 20e-9 * i / 200e-9,
                ]
            )
save("fault", "V R_mohm L_uH elapsed_us I_A E_L_J mean_Ldi_dt_mV", b)
save("clamp", "Vbat L_uH I_A Vclamp t_us Eclamp_J Ppk_W Vplus20nH_200ns", e)
# VP: count hardware variants, avoid combining coil with balance as a nominal state
a = []
for aux, can, mode, domW, base in cross(
    [0, 1],
    [0, 1],
    ["idle", "run", "charge", "balance", "pre", "overlap_fault"],
    [0.15, 0.30],
    [60, 100],
):
    dom = 4 + aux
    online = mode in ("run", "pre", "charge", "overlap_fault")
    led = {"balance": 100, "overlap_fault": 190}.get(mode, 0)
    coil = 1.5 if mode in ("pre", "overlap_fault") else 0
    ilogic = 25 + 2.4 * dom + 2.5 * (2 + aux) + 0.3 + led
    p = ilogic * 0.0033 / 0.8 + domW * dom * online + 0.6 * can + coil
    a.append(
        [
            aux,
            can,
            mode,
            domW,
            base,
            ilogic,
            p,
            base + p * 1000 / 12,
            base + p * 1000 / 11.4,
        ]
    )
save("vp", "AUX CAN mode W_domain VP_base_mA logic_mA external_W VP12_mA VP11p4_mA", a)
a = []
for vin, vo, l, f, r in cross(
    [20, 25, 44.8, 73], [11.4, 12.6], [80, 100, 120], [190, 210, 380, 420], [0.27, 0.33]
):
    d = vo / vin
    di = vo * (1 - d) * 1000 / l / f
    lo = 0.176 / (r * 1.01)
    hi = 0.224 / (r * 0.99)
    a.append(
        [
            vin,
            vo,
            l,
            f,
            r,
            1e6 * d / f,
            1e6 * (1 - d) / f,
            di,
            di / 2,
            lo,
            hi,
            lo - di / 2,
            1e6 * d / f >= 300 and 1e6 * (1 - d) / f >= 1150,
        ]
    )
save(
    "buck",
    "Vin Vout L_uH f_kHz Rcs ton_ns toff_ns dI_A minCCM_A Ilim_min_A Ilim_max_A headroomCCM_A timing_ok",
    a,
)
a = []
for n, m, a0, util in cross([10, 14, 20], [10, 20, 40], [0, 10, 30], [0.7, 0.8, 0.9]):
    v = 3.2 * n
    P = (m + a0) * v + 40
    a.append([n, m, a0, util, P, P * 3, P * 3 / util / v, P * 3 / util / v / 2])
save(
    "energy",
    "N avg_motor_A avg_aux_A usable_fraction P_with40W_own Whtotal_3h required_pack_Ah per_cell_Ah",
    a,
)
# ADC headroom at Vref=2.5, divider low=10k high=4x120k
a = []
for v in [25, 44.8, 73, 100, 110, 126, 145]:
    a.append(
        [
            v,
            v / 49,
            v * 10.1 / (10.1 + 480 * 0.99),
            v / 490000 * 1e6,
            v * v / 490000 * 1e3,
        ]
    )
save("divider", "Vin nominal_V max_V divider_uA mW", a)
# Recheck handoff tables
for r in source("R42-full*csv"):
    m, i, n, k, na, rs, h = [
        float(r[q])
        for q in [
            "Imotor_A",
            "Iaux_A",
            "N_motor_per_bank",
            "N_common_per_bank",
            "N_aux_per_bank",
            "Rsh_uohm",
            "Rds_multiplier",
        ]
    ]
    assert (
        abs(loss(m, i, 0, k, n, na, rs, 0.0025 * h, 0)[-1] - float(r["Ppartial_W"]))
        < 1e-4
    )
for r in source("R51-internal*csv"):
    d, aux, can, led, eff, base, coil = [
        float(r[q])
        for q in [
            "driver_domains",
            "aux",
            "can",
            "bal_LED_mA",
            "eta_3V3",
            "PAC_internal_VP_reserve_mA",
            "coil_reserve_W",
        ]
    ]
    calc = (
        base
        + (
            (25 + d * 2.4 + (2 + aux) * 2.5 + 0.3 + led) * 0.0033 / eff
            + 0.15 * d
            + 0.6 * can
            + coil
        )
        * 1000
        / 12
    )
    assert abs(calc - float(r["VP_total_scenario_mA"])) < 0.00011
print("R42,R51 recalculation OK")
