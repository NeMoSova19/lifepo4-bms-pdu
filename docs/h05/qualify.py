"""H05 dimensional and interface screens, anchored to the candidate BOM. No layout or manufacturing output."""

import argparse
import csv
import hashlib
import math
import re
from collections import Counter
from itertools import product
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]


def rows(p):
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


parts = rows(ROOT / "research/H05/parts.csv")


def table(name, head, records, write):
    data = [head.split()]
    for row in records:
        assert len(row) == len(data[0]), row
        data.append([f"{v:.6f}" if isinstance(v, float) else str(v) for v in row])
    p = HERE / (name + ".csv")
    if write:
        with p.open("w", encoding="utf-8", newline="") as s:
            csv.writer(s, lineterminator="\n").writerows(data)
    with p.open() as s:
        assert list(csv.reader(s)) == data, name
    print("PASS", name, len(data) - 1)


def polarity():
    # Physical shunt drops. P/N names follow U101. ADC code polarity stays an open part of T07.
    for motor, aux, charger in [
        (0, 0, 0),
        (120, 0, 0),
        (150, 30, 0),
        (0, 0, 10),
        (0, 5, 10),
        (0, 15, 10),
        (0, 20, 20),
        (200, 0, 0),
    ]:
        total = motor + aux - charger
        n = total * 0.250
        p = 0.0
        raw = p - n
        normal = (n - p) / 0.250
        high = 1.65 + total * 0.000125 * 20
        local_m = 1.65 + motor * 0.00025 * 20
        local_a = 1.65 + aux * 0.0005 * 20
        local_c = 1.65 - charger * 0.0005 * 20
        assert normal == total and math.isclose(
            (high - 1.65) / 0.0025, total, abs_tol=1e-8
        )
        assert math.isclose(
            (local_m - 1.65) / 0.005 + (local_a + local_c - 3.30) / 0.01,
            total,
            abs_tol=1e-8,
        )
        yield (
            motor,
            aux,
            charger,
            total,
            p,
            n,
            raw,
            normal,
            high,
            local_m,
            local_a,
            local_c,
            abs(raw) * 4 <= 300,
            abs(raw) * 8 <= 300,
        )


def interfaces():
    # Volts. Source and receiver endpoints, not typical values.
    for label, hi, lo, need, allow in [
        ("PAC_to_LVC", 2.4, 0.4, 2.0, 0.8),
        ("ISO7730_to_PAC", 3.152 - 0.3, 0.3, 2.1, 0.825),
        ("ISO7730_to_TCA", 3.152 - 0.3, 0.3, 0.7 * 3.398, 0.3 * 3.152),
        ("PAC_to_TCA_direct_high_check", 2.4, 0.4, 0.7 * 3.398, 0.3 * 3.152),
        ("I2C_pullup_to_TCA", 3.152, 0.4, 0.7 * 3.398, 0.3 * 3.152),
        ("I2C_pullup_to_PAC", 3.152, 0.4, 2.1, 0.825),
        ("LVC_to_PAC", 2.4, 0.55, 2.1, 0.825),
        ("LVC_to_TCA", 2.4, 0.55, 0.7 * 3.398, 0.3 * 3.152),
    ]:
        yield label, hi, lo, need, allow, hi - need, allow - lo


def analog():
    for v, ratio, io in product(
        [20, 51.1, 73, 90, 110], [0.99, 1.0, 1.01], [0.0, 3.152]
    ):
        # Ratio corner. 1M pin bleed on closed switch. No clamp conduction assumed.
        top = 240 * (2 - ratio)
        bottom = 10 * ratio
        r = 1 / (1 / bottom + (1 / 1000 if io else 0))
        sense = v * r / (top + r)
        yield (
            v,
            ratio,
            io,
            sense,
            3.6 - sense if not io else io - sense,
            v * 10 / 250,
            v * 10 / 250 - 0.3,
        )


def discharge():
    for v, cap, active in product(
        [20.0, 51.1, 73.0], [1, 5, 10, 20], [0, 100, 150, 220]
    ):
        c = cap * 0.001
        bleed = 1 / 4700 + 1 / 250000
        g = 1 / active if active else 0
        tau = c / (bleed + g)
        t = tau * math.log(v / 2.5)
        yield (
            v,
            cap,
            active,
            v * g,
            v * v * g,
            t,
            0.5 * c * (v * v - 2.5**2) * g / (g + bleed),
            v * v * g * 15,
        )


def mechanical():
    # Rectangular envelopes including an assembly allowance. Not a packing proof.
    boxes = {
        "PAC25140": (15, 15),
        "UCC5350": (9, 8),
        "IAUTN": (14, 15),
        "Shunt4": (94, 30),
        "TVS": (45, 16),
        "THN": (31, 31),
        "TMR1": (21, 12),
        "PhotoMOS": (10, 7),
        "ISO1042": (14, 15),
        "ISO7730": (14, 15),
        "ISO7710": (10, 8),
        "INA296": (9, 8),
        "ETA3000": (4, 4),
        "L": (6, 6),
        "TCA9539": (11, 10),
        "ADS1115": (7, 6),
        "F": (40, 18),
        "Latch": (6, 6),
        "AnalogSW": (8, 9),
        "Nmos": (5, 5),
        "BuckFET": (12, 13),
        "NTC": (6, 6),
        "R": (3, 2),
        "C": (3, 2),
        "D": (6, 4),
    }
    for p in parts:
        name = p["symbol"]
        w, h = boxes.get(name, (5, 5))
        if name.startswith("Header"):
            pins = len(p["pins_in_order"].split())
            w, h = (28, 22) if pins == 2 else (max(12, math.ceil(pins / 2) * 3), 10)
            if p["assembly"] == "LAB":
                w, h = pins * 2.54, 4
        if name == "L" and p["sheet"] == "supply":
            w, h = 18, 18
        if name == "Shunt4" and p["sheet"] != "trip":
            w, h = 45, 22
        if name == "C" and any(
            k in p["value"] for k in ["160V", "200V", "100u", "22u"]
        ):
            w, h = 14, 14
        if name == "R" and p["value"] == "22R pulse":
            w, h = 70, 30
        if name == "R" and p["value"] in ("150m pulse", "2k35 2W"):
            w, h = 14, 10
        zone = {
            "common": "barrier",
            "path_M": "motor",
            "path_A": "aux",
            "path_P": "pre",
            "path_C": "charge",
            "trip": "sense",
            "branch_sense": "sense",
            "supply": "supply",
            "can": "CAN",
            "banks": "balance",
        }.get(p["sheet"], "balance" if p["sheet"].startswith("eta") else "control")
        yield (
            p["reference"],
            p["sheet"],
            zone,
            p["assembly"],
            name,
            w,
            h,
            w * h,
            len(p["pins_in_order"].split()),
        )


def bars():
    for amps, mm2, hot in product(
        [120, 150, 180, 200], [7.0, 15.0, 20.0, 30.0, 40.0], [20, 90]
    ):
        resistance = 1.724e-8 * (1 + 0.00393 * (hot - 20)) * 0.20 / (mm2 * 1e-6)
        for contact in (10, 50, 100):
            yield (
                amps,
                mm2,
                hot,
                contact,
                amps / mm2,
                resistance * 1e6,
                amps * (resistance + 2 * contact * 1e-6) * 1000,
                amps**2 * resistance,
                2 * amps**2 * contact * 1e-6,
            )


def assembly():
    data = list(mechanical())
    for zone in sorted({r[2] for r in data}):
        selected = [r for r in data if r[2] == zone]
        area = sum(r[7] for r in selected)
        yield (
            zone,
            len(selected),
            sum(r[8] for r in selected),
            area,
            area / 0.55,
            area / 0.40,
        )


def pack():
    # Only successive gates of the same term and installation option may share a package here.
    block = Counter()
    for r in parts:
        if r["symbol"] not in ("AND", "AND3", "OR", "NOT"):
            continue
        output = dict(v.split("=") for v in r["pins_in_order"].split())["4"]
        block[
            (r["sheet"], r["assembly"], r["symbol"], re.sub(r"_\d+$", "", output))
        ] += 1
    for (sheet, variant, kind, term), n in sorted(block.items()):
        group = {"AND3": 3, "AND": 4, "OR": 4, "NOT": 6}[kind]
        if n > 1:
            yield (
                sheet,
                variant,
                term,
                kind,
                n,
                math.ceil(n / group),
                n - math.ceil(n / group),
            )


def eligibility():
    for p in parts:
        k, v = p["symbol"], p["value"]
        status = "unspecified_mpn"
        if k.startswith("Header"):
            status = "floating_fixture" if p["assembly"] == "LAB" else "connector_open"
        elif k in ("F", "D", "TVS", "Shunt4", "IAUTN", "BuckFET", "L"):
            status = "power_review"
        elif k in ("C", "R", "NTC"):
            status = "rating_and_package"
        elif k in (
            "TMR1",
            "THN",
            "PAC25140",
            "ETA3000",
            "PhotoMOS",
            "OneShot",
            "AnalogSW",
        ):
            status = "variant_and_pin_review"
        else:
            status = "logic_or_analog_review"
        yield p["reference"], v, p["assembly"], p["status"], status, "HOLD"


def footprints(base):
    for row in rows(HERE / "land_candidates.csv"):
        library, name = row["library"], row["footprint"]
        directory = (
            ROOT / "BMS/BMS_Parts.pretty"
            if library == "BMS_Parts"
            else base / (library + ".pretty")
        )
        f = directory / (name + ".kicad_mod")
        data = f.read_bytes()
        pads = {}
        for i, x, y, w, h in re.findall(
            r'\(pad "(\d+)" [a-z_]+ [a-z_]+\s+\(at ([\d.\-]+) ([\d.\-]+)[^)]*\)\s+\(size ([\d.]+) ([\d.]+)\)',
            data.decode("utf-8"),
        ):
            pads[int(i)] = (float(x), float(y), float(w), float(h))
        p = next(x for x in parts if x["symbol"] == row["symbol"])
        pins = {int(v.split("=")[0]) for v in p["pins_in_order"].split()}
        assert pins == set(pads), (name, pins, set(pads))
        d = math.dist(pads[1][:2], pads[2][:2])
        assert abs(float(row["pitch12_mm"]) - d) < 0.005, (name, d)
        if row["symbol"] in ("ETA3000", "PAC25140"):
            assert pads[max(pads)][2:] == (
                (0.6, 1.2) if row["symbol"] == "ETA3000" else (5.6, 5.6)
            )
        if row["symbol"] == "TMR1":
            assert [pads[i][0] for i in [1, 2, 4, 6]] == [0, 2.54, 7.62, 12.7]
        if row["symbol"] == "THN":
            assert pads[7][:2] == (20.32, 20.32)
        yield (
            row["symbol"],
            name,
            len(pads),
            d,
            pads[1][0],
            pads[1][1],
            max(x + w / 2 for x, y, w, h in pads.values())
            - min(x - w / 2 for x, y, w, h in pads.values()),
            max(y + h / 2 for x, y, w, h in pads.values())
            - min(y - h / 2 for x, y, w, h in pads.values()),
            hashlib.sha256(data).hexdigest(),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--footprints", type=Path)
    args = parser.parse_args()
    for result, head, fn in [
        (
            "signs",
            "motor_A aux_A charge_in_A net_discharge_A ISNSP_mV ISNSN_mV PAC_diff_mV normalized_A HI_V M_V A_V C_V DA4_range DA8_range",
            polarity,
        ),
        ("levels", "link VOH VOL VIH VIL margin_high margin_low", interfaces),
        (
            "partial",
            "line_V bottom_factor VCCIO_V mux_in_V headroom_V H04_open_V H04_excess_off_V",
            analog,
        ),
        (
            "discharge",
            "start_V load_mF switched_ohm current_A initial_W to_2V5_s resistor_J stuck_source_15s_J",
            discharge,
        ),
        (
            "bars",
            "current_A section_mm2 temperature_C each_joint_uohm A_per_mm2 bar_uohm total_drop_mV bar_W joints_W",
            bars,
        ),
        (
            "envelopes",
            "ref sheet zone variant symbol width_mm height_mm box_mm2 term_count",
            mechanical,
        ),
        ("zones", "zone components terminals reserved_mm2 at55_mm2 at40_mm2", assembly),
        ("grouping", "sheet assembly output gate singles groups saved_cases", pack),
        (
            "qualification",
            "ref value variant inherited_status check release",
            eligibility,
        ),
    ]:
        table(result, head, fn(), args.write)
    if args.footprints:
        table(
            "land_check",
            "symbol candidate pads pitch12 x1 y1 copper_x copper_y sha256",
            footprints(args.footprints),
            args.write,
        )
