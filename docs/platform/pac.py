"""H03 offline register consistency checks, AFE window and VP screening."""

import argparse
import csv
import hashlib
import math
import re
from itertools import product
from pathlib import Path
from zipfile import ZipFile

D = Path(__file__).parent
ADDRESSES = {
    "AFECTL1": 0,
    "AFECTL2": 1,
    "DRVCTL": 2,
    "RSTSTAT": 7,
    "PROT_KEY": 16,
    "SIGMGRCTL1": 17,
    "SIGMGRCTL2": 18,
    "PROTEN": 19,
    "SIGFAULTEN": 25,
    "SIGFAULT": 26,
    "BATRTS": 27,
    "OCCCFG": 43,
    "OCDCFG": 45,
    "WWDTCTL": 66,
    "WWDTCTR": 67,
    "WWDTCDV": 68,
    "WWDTWIN": 69,
    "WWDTRST": 70,
}
ROUTES = ["BATOVD", "BATOVC", "OCD", "OCC", "SCPD", "SCPC"]


def sdk(path):
    with (D.parent / "h02/sources.csv").open(encoding="utf-8-sig") as src:
        sha = next(row["sha256"] for row in csv.DictReader(src) if row["id"] == "EX")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    with ZipFile(path) as z:

        def read(name):
            [item] = [f for f in z.namelist() if f.endswith("/" + name)]
            return z.read(item).decode(errors="replace")

        assert "pac_cafe_arch1.h" in read("pac25140.h")
        h = read("pac_cafe_arch1.h")
        for name, value in ADDRESSES.items():
            found = re.search(r"\bADDR_" + name + r"\s*=\s*(0x[0-9A-Fa-f]+)", h)
            assert found and int(found[1], 16) == value, name
        for bit, key in enumerate(ROUTES):
            assert re.search(
                r"\bPROTEN_" + key + r"PROTEN_Pos\s+" + str(bit) + r"\b", h
            )
        for key, v in [
            ("WWDT_ALLOW_WRITE_REGS_KEY", "0x14"),
            ("WWDT_RESET_KEY", "0xAC"),
            ("RSTSTAT_WDTRST_Pos", "2"),
            ("SIGMGRCTL1_DAEN_Pos", "4"),
        ]:
            assert re.search(r"\b" + key + r"\s+" + v + r"\b", h)
        assert not re.search(r"\bADDR_SYSCONF\b", h)
        assert re.search(r"DIV1024\s*,\s*255\s*,\s*250", read("pac_afe_wwdt.c"))
        assert re.search(r"address\s*<<\s*9", read("pac_driver_tile_socbridge.c"))
        assert re.search(r"\bDSS\s*=\s*0xF\b", read("pac_driver_socbridge.c"))
        can = read("can_func.c")
        for pin in (0, 5):
            assert re.search(r"PDMUXSEL\.P" + str(pin) + r"\s*=\s*6\b", can)
        assert re.search(r"PEMUXSEL\.w\s*\|=\s*0x00000066\b", read("i2c_func.c"))
        adc = read("pac_driver_adc.c")
        for mask in ("40", "80"):
            assert re.search(r"channel_mask\s*&\s*0x" + mask + r"\b", adc)
    print("PASS bridge data size, independent pin selectors and analog masks")
    print("PASS exact EX archive, 18 offsets, 6 route positions, keys and A15 profile")


def table(name, header, rows, write):
    path = D / (name + ".csv")
    values = [header.split()]
    for row in rows:
        values.append([f"{x:.5f}" if isinstance(x, float) else str(x) for x in row])
    if write:
        with path.open("w", encoding="utf-8", newline="") as s:
            csv.writer(s, lineterminator="\n").writerows(values)
    with path.open(encoding="utf-8") as s:
        assert list(csv.reader(s)) == values, name
    print("PASS", name, len(values) - 1)


def window():
    # Allow one tick uncertainty at either edge plus a bounded completion jitter.
    for name, div, c, w, target in [
        ("A15_reference", 1024, 255, 250, 1000),
        ("short", 16, 120, 80, 35),
        ("tight", 2, 200, 40, 11),
    ]:

        def result(ctr, w=w):
            if ctr <= 0:
                return "expired"
            return "early" if ctr >= w else "service"

        assert [result(k) for k in (w, w - 1, 1, 0)] == [
            "early",
            "service",
            "service",
            "expired",
        ]
        for err, jitter in product([0.0, 0.1, 0.2], [0.0, 2.0, 8.0]):
            tick = div / 32.0
            lo = (c - w + 2) * tick / (1 - err)
            hi = (c - 1) * tick / (1 + err)
            safe = lo < target - jitter and target + jitter < hi
            if safe:
                for drift, jit, phase in product(
                    [-err, err], [-jitter, jitter], [0.0, 0.999999]
                ):
                    count = c - math.floor((target + jit) * (1 + drift) / tick + phase)
                    assert result(count) == "service"
            yield (
                name,
                div,
                c,
                w,
                err,
                jitter,
                (c - w + 1) * tick,
                c * tick,
                lo,
                hi,
                target,
                safe,
            )


def routes():
    # Diagnostic image, not a configuration for a powered controller.
    for b in range(64):
        for fault in range(64):
            active = b & fault
            dsg = bool(active & 0x15)
            chg = bool(active & 0x2A)
            assert dsg == any(b & fault & (1 << i) for i in [0, 2, 4])
            assert chg == any(b & fault & (1 << i) for i in [1, 3, 5])
    print("PASS 4096 route combinations, logical prediction only")
    for address in range(128):
        for rw in [0, 1]:
            header = 2 * address + rw
            assert (header >> 1, header & 1) == (address, rw)
    for k, i in ADDRESSES.items():
        yield (
            k,
            hex(i),
            hex(i * 2),
            "CPM_overlap" if i < 6 or i == 43 else "verify_revision",
        )


def capacity(vin, v, l, f, r):
    # Limit surface of an ideal fixed-period buck. No inner-loop or delay model.
    peak = 0.176 / (1.01 * r)
    ripple = v * (1 - v / vin) * 1000 / (l * f)
    if peak >= ripple:
        avg = peak - ripple / 2
        ton = v / vin * 1000 / f
    else:
        avg = peak**2 / (2 * ripple)
        ton = peak * l / (vin - v)
    return 1000 * avg, ton, 1000 / f - ton


def loads():
    with (D.parent / "review/results/vp.csv").open(encoding="utf-8-sig") as f:
        return [
            r
            for r in csv.DictReader(f)
            if float(r["W_domain"]) == 0.30 and r["VP_base_mA"] == "100"
        ]


def cold(dt):
    idle = next(
        float(r["external_W"])
        for r in loads()
        if r["mode"] == "idle" and r["AUX"] == r["CAN"] == "1"
    )
    for vin, r, c, base, policy in product(
        [20, 25, 51.1, 73], [0.33, 0.27], [47, 220], [60, 100], ["early", "stage"]
    ):
        v = 0.0
        events = []
        enabled = False
        for j in range(int(100 / dt)):
            if v >= 10:
                enabled = True
            a = capacity(vin, v, 80, 95, r)[0]
            w = (idle if policy == "early" else 0.0448 * 3.3 / 0.8) + 0.008 * 3.3 / 0.8
            demand = base + (1000 * w / max(v, 8.0) if enabled else 0)
            if enabled and v < 8:
                break
            v = min(12.0, v + dt * (a - demand) / c)
            if len(events) < 3 and v >= [10.0, 10.92, 12.0][len(events)]:
                events.append((j + 1) * dt)
            if len(events) == 3:
                break
        state = (
            "UVLO"
            if v < 8 and enabled
            else ["no10", "noPOK", "below12", "12V"][len(events)]
        )
        yield vin, r, c, base, policy, *events, *(["NA"] * (3 - len(events))), v, state


def power():
    for row in loads():
        aux = int(row["AUX"])
        mode = row["mode"]
        bal = mode in ("balance", "overlap_fault")
        for vin, profile, en in product(
            [20, 25, 51.1, 73],
            ["stock", "same_R", "reclock", "split", "high"],
            [1, 2] if bal else [1],
        ):
            f, r = {
                "stock": (95, 0.33),
                "same_R": (190, 0.33),
                "reclock": (190, 0.27),
                "split": (190, 0.27),
                "high": (380, 0.27),
            }[profile]
            v = 11.4
            avail, _ton, _toff = capacity(vin, v, 80, f, r)
            # H01 upper VP baseline. Include 8 mA logic reserve and optional second LED bank.
            extra = (
                (
                    8
                    + (
                        (
                            float(row["logic_mA"])
                            - (25 + 2.4 * (4 + aux) + 2.5 * (2 + aux) + 0.3)
                        )
                        if en == 2
                        else 0
                    )
                )
                * 0.0033
                / 0.8
            )
            total = float(row["external_W"]) + extra
            service = (
                total - (float(row["logic_mA"]) * 0.0033 / 0.8 + extra)
                if profile == "split"
                else 0.0
            )
            demand = 100 + 1000 * (total - service) / v
            # Nominal operation at the current limit, plus high-frequency tolerance.
            _, on_hi, off_hi = capacity(vin, v, 80, f * 105 / 95, r)
            room = avail - demand
            yield (
                aux,
                row["CAN"],
                mode,
                en,
                vin,
                profile,
                avail,
                demand,
                room,
                service,
                on_hi,
                off_hi,
                room >= 0.1 * demand and on_hi >= 0.3 and off_hi >= 1.15,
            )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    if args.archive:
        sdk(args.archive)
    table("registers", "field offset read_header caveat", routes(), args.write)
    table(
        "wwdt",
        "case divider reload window clock_error jitter_ms first_nominal_ms timeout_ms lower_ms upper_ms test_ms fits",
        window(),
        args.write,
    )
    cold_rows = list(cold(0.002))
    for a, b in zip(cold_rows, cold(0.001), strict=True):
        assert a[-1] == b[-1]
        for x, y in zip(a[5:8], b[5:8], strict=True):
            if x != "NA":
                assert abs(x - y) < 0.04
    table(
        "cold",
        "vin_V rcs_ohm C_uF base_mA strategy reach10_ms reachPOK_ms reach12_ms last_V state",
        cold_rows,
        args.write,
    )
    table(
        "rail",
        "AUX CAN mode clamps vin_V profile available_mA load_mA spare_mA separate_W ton_us toff_us screen",
        power(),
        args.write,
    )
