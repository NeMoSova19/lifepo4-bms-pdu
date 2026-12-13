"""H02 screening calculations. Units: us, uH, nH, mV, mohm, A."""

import csv
import sys
from itertools import product
from math import exp, isclose, log
from pathlib import Path

HERE = Path(__file__).resolve().parent
I0 = 200
VOLTAGE = 73
RESISTANCE = 0.030
FINAL = VOLTAGE / RESISTANCE
# Matched EVK-style passive legs. The fast tap sees a separate Kelvin trace.
CM = 100 * 100 / 1000
DIFF = 100 * (100 + 2 * 10.1) / 1000
FAST = 100 * 330000 / (100 + 330000) / 1000


def output(name, header, rows):
    path = HERE / (name + ".csv")
    values = [header.split()]
    for row in rows:
        values.append([f"{v:.6f}" if isinstance(v, float) else str(v) for v in row])
    if "--write" in sys.argv:
        with path.open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream, lineterminator="\n").writerows(values)
    with path.open(encoding="utf-8", newline="") as stream:
        assert list(csv.reader(stream)) == values, name
    print(name, len(values) - 1)


def buck():
    # Maximum ideal triangular current under the low peak-limit scenario.
    # Test the 100 kHz startup hypothesis as well as a 200 kHz alternative.
    for vin, inductance, freq, rcs in product(
        [32, 51.1, 73], [80, 100], [95, 190], [0.33, 0.27]
    ):
        vout = 12
        peak = 0.176 / (1.01 * rcs)
        ripple = vout * (1 - vout / vin) * 1000 / (inductance * freq)
        if peak >= ripple:
            mode = "CCM"
            average = peak - ripple / 2
        else:
            mode = "DCM"
            average = peak**2 / (2 * ripple)
        yield vin, inductance, freq, rcs, peak, ripple, mode, average * 1000


def transfer():
    # A7-A9 example convention. Test points in voltage, independent of shunt power.
    for channel, gain, code, reference in product(
        ["SCP", "OCD", "OCC"], [2, 4, 8], [8, 12, 14, 16, 32, 64], [0, 5]
    ):
        if (channel == "SCP") != (code < 16):
            continue
        threshold = 500 * code / 255
        if channel == "SCP":
            delta = threshold - reference
        else:
            delta = threshold / gain * (1 if channel == "OCD" else -1)
        assert abs(delta * gain) <= 300
        yield (
            channel,
            gain,
            code,
            reference,
            threshold,
            delta,
            delta / 0.25,
            delta / 0.125,
        )


def fast_threshold(rail, upper, lower, error):
    # At trip: (Vsense - Vth)/100 + (Vrail - Vth)/330000 = 0.
    trip = rail * lower / (upper + lower) + error
    return trip + (trip - rail) * 100 / 330000


def margins():
    for shunt, ppm in [(0.25, 110), (0.125, 175)]:
        for supply, top, band in [(3300, 49.9, 0.05), (2500, 38.3, 0.005)]:
            # Pull-up shares the divider supply. Offset and return error are scenarios.
            for error in (0, 3, 7):
                currents = []
                for a, b, c, e, r, temp in product([-1, 1], repeat=6):
                    mv = fast_threshold(
                        supply * (1 + band * a),
                        top * (1 + b * 0.001),
                        1 + c * 0.001,
                        e * error,
                    )
                    currents.append(
                        mv / (shunt * (1 + r * 0.05) * (1 + temp * ppm * 80e-6))
                    )
                yield (
                    shunt,
                    supply,
                    top,
                    error,
                    min(currents),
                    max(currents),
                    min(currents) > 200 and max(currents) < 300,
                )


def filtered(t, loop_tau, rc, shunt, esl):
    # Exact first-order response to Rsh*I + Lsh*dI/dt, initialized at Rsh*I0.
    # Lsh is the effective sense inductance within the given loop inductance.
    delta = FINAL - I0
    coefficient = delta * (esl / loop_tau - shunt)
    return (
        shunt * FINAL
        - shunt * delta * exp(-t / rc)
        + coefficient * loop_tau / (loop_tau - rc) * (exp(-t / loop_tau) - exp(-t / rc))
    )


def crossing(signal, threshold):
    lo, hi = 0.0, 100.0
    assert signal(lo) < threshold < signal(hi)
    for _ in range(55):
        mid = (lo + hi) / 2
        if signal(mid) < threshold:
            lo = mid
        else:
            hi = mid
    return hi


def transient():
    with (HERE.parent / "review/spice/driver.csv").open(encoding="utf-8-sig") as f:
        driver = (
            max(
                float(r["fall_to_3V_ns"])
                for r in csv.DictReader(f)
                if r["Vcc2_V"] == "12"
            )
            / 1000
        )
    for loop, esl in product([1, 5, 20], [0, 0.25, 1, 5]):
        tau = loop / RESISTANCE
        t300 = -tau * log((FINAL - 300) / (FINAL - I0))

        def signal(t, rc, tau=tau, esl=esl):
            return filtered(t, tau, rc, 0.25, esl)

        # Discharge: P is Kelvin reference, N rises. Direct N is a sum of two modes.
        scp = crossing(lambda t: (signal(t, CM) + signal(t, DIFF)) / 2, 500 * 33 / 255)
        ocd = crossing(lambda t: signal(t, DIFF) * 4, 500 * 132 / 255)
        fast = crossing(lambda t: signal(t, FAST), fast_threshold(3300, 49.9, 1, 0))
        for logic in [0.1, 0.5, 2.0]:
            end = fast + logic + driver
            current = FINAL - (FINAL - I0) * exp(-end / tau)
            yield (
                loop,
                esl,
                t300,
                scp,
                ocd,
                fast,
                logic,
                driver,
                end,
                current,
                t300 - end,
            )


def nuisance():
    for esl, duration in product([0, 0.25, 1, 5], [1, 5, 20, 100]):
        slope = I0 / duration
        # Ramp from zero to 200 A. Following the edge, the RC settles to 50 mV.
        peak = max(50, 50 + slope * (esl - 0.25 * FAST) * (1 - exp(-duration / FAST)))
        yield esl, duration, peak, peak >= fast_threshold(3300, 49.9, 1, 0)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    assert isclose(DIFF, 12.02)
    assert isclose(filtered(0, 100, DIFF, 0.25, 5), 50)
    assert isclose(filtered(10000, 100, DIFF, 0.25, 5), 0.25 * FINAL)
    output(
        "buck_start",
        "Vin_V L_uH freq_kHz Rcs_ohm peak_A ripple_CCM_A mode ideal_mA",
        buck(),
    )
    output(
        "transfer",
        "channel gain code P_mV DAC_mV N_minus_P_mV equiv_250u_A equiv_125u_A",
        transfer(),
    )
    output(
        "margins",
        "shunt_mohm rail_mV upper_kohm error_mV I_min_A I_max_A inside_200_300",
        margins(),
    )
    output(
        "transient",
        "loop_uH sense_nH t300_us SCP_input_us OCD_input_us fast_input_us logic_us gate_us t3V_us prospective_A margin_us",
        transient(),
    )
    output("nuisance", "sense_nH ramp_us peak_mV crosses_nominal", nuisance())
