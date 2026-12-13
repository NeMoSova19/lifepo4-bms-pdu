"""BL03, BL04 and BL11. Logical fixtures, candidate assignment only."""

import argparse
import csv
from collections import Counter
from itertools import combinations, product
from pathlib import Path

from pac import table

OLD = Path(__file__).resolve().parents[1] / "research"
CODES = dict(enumerate((27, 46, 53, 77, 86, 120, 135, 169, 202, 209, 228), 10))
VALID = set(CODES.values())


def read(name):
    with (OLD / name).open(encoding="utf-8-sig") as src:
        return list(csv.DictReader(src, delimiter=";"))


def decode(a, b, groups, present, link, order, sum_ok):
    # No nearest-neighbour correction. Other inputs require separate sensors.
    if not all(v is True for v in (present, link, order, sum_ok)):
        return None
    if not all(type(v) is int for v in (a, b, groups)):
        return None
    if a == b and a in VALID and CODES.get(groups) == a:
        return groups
    return None


def check_id():
    with (OLD.parent / "review/results/id_alternative.csv").open(
        encoding="utf-8-sig"
    ) as src:
        baseline = [int(r["LSB_first"][::-1], 2) for r in csv.DictReader(src)]
    assert sum(x != y and x & y == x for x in baseline for y in baseline) == 6
    assert len(VALID) == 11 and all(x.bit_count() == 4 for x in VALID)
    assert min((a ^ b).bit_count() for a, b in combinations(VALID, 2)) == 4
    for n, x in CODES.items():
        by_weight = Counter()
        for mask in range(1, 256):
            y = x ^ mask
            if y in VALID:
                by_weight[mask.bit_count()] += 1
            if mask.bit_count() <= 3:
                assert y not in VALID
            if (mask & x) == 0 or (mask & x) == mask:
                assert y not in VALID
            assert decode(y, y, n, True, True, True, True) is None
            assert decode(x, y, n, True, True, True, True) is None
        for flags in product([True, False, None], repeat=4):
            assert (decode(x, x, n, *flags) == n) == all(flags)
        assert all(
            y not in VALID
            for y in [(x << 1) & 255, (x << 1 | 1) & 255, x >> 1, (x >> 1) | 128]
        )
        rev = int(f"{x:08b}"[::-1], 2)
        assert rev not in VALID
        yield (
            n,
            f"{x:08b}"[::-1],
            f"0x{x:02X}",
            by_weight[4],
            by_weight[8],
            rev == x,
            sum((x ^ (15 << i)) in VALID for i in range(5)),
        )


def harness():
    base = read("R49-harness-contract.csv")
    for n, x in CODES.items():
        rows = [r for r in base if int(r["N"]) == n and r["connector"] != "J_ID"]
        assert (
            len(rows)
            == len({(r["connector"], r["logical_position"]) for r in rows})
            == 80
        )
        pins = {r["net"]: r["harness_connection"] for r in rows if r["net"] != "NC"}
        for k in range(21):
            assert pins[f"V{k}"] == f"B{min(k, n)}"
        for k in range(1, 20):
            for d, tag in enumerate("NCP"):
                assert pins[f"A{k}_{tag}"] == (f"B{k - 1 + d}" if k < n else "NC")
        for r in rows:
            yield (
                n,
                r["connector"],
                int(r["logical_position"]),
                r["net"],
                r["harness_connection"],
            )
        for i in range(8):
            yield n, "J_ID8", i + 1, f"ID{i}", "OPEN" if x & (1 << i) else "ID_RETURN"
        for i, (net, wire) in enumerate(
            [
                ("LOOP_SEND", "LOOP"),
                ("LOOP_SENSE", "LOOP"),
                ("ID_RETURN", "ID_RETURN"),
                ("NC", "NC"),
            ],
            9,
        ):
            yield n, "J_ID8", i, net, wire


def maps():
    primary = read("R50-GPIO-allocation.csv")
    old = read("R50-peripheral-channel-map.csv")
    diag = [
        "PRESENCE_STATUS",
        "AUX_PRESENT",
        "CAN_PRESENT",
        "NO_TRIP",
        "ARMED",
        "FAST_OK",
        "REF_OK",
        "RESET_OK",
        "PAC_OK",
        "PWR_OK",
        "SAFE_CLR",
        "SAFE_ARM",
        "CLEAR_FB",
        "CMD_FB",
        "VM_OK",
        "ID_SUPPLY_OK",
    ]
    for aux, can in product([0, 1], repeat=2):
        physical = set()
        used = set()

        def variant(role, aux=aux, can=can):
            if (
                not aux
                and role
                in {
                    "AUX_REQ",
                    "AUX_V_SENSE",
                    "AUX_PGOOD",
                    "I_AUX_TELEM",
                    "LOCAL_AUX_FAULT",
                }
            ) or (not can and role in {"CAN_RX", "CAN_TX"}):
                return "INHIBIT_UNUSED"
            return role

        for r in primary:
            pin = int(r["pin"])
            assert pin not in physical
            physical.add(pin)
            role = variant("ARM" if pin == 57 else r["role"])
            mux = r["mux"]
            if role == "INHIBIT_UNUSED":
                mux = "safe_input"
            if role != "UNUSED_UNVERIFIED" and role != "INHIBIT_UNUSED":
                if mux.startswith("AD"):
                    assert mux not in used
                    used.add(mux)
                assert role not in used
                used.add(role)
            yield aux, can, "PAC", pin, r["symbol"], role, mux
        assert (
            len(physical) == 24
            and {
                "ARM",
                "CHARGE_REQ",
                "PRE_REQ",
                "MOTOR_REQ",
                "HW_FAULT_STATUS",
                "I2C_SCL",
                "I2C_SDA",
            }
            <= used
        )
        assert ("CAN_TX" in used) == ("CAN_RX" in used) == bool(can)
        assert ("AUX_REQ" in used) == bool(aux)
        by_bus = {}
        for r in old:
            device = r["device"]
            index = int(r["logical_channel"])
            address = {"ADS1115_A": 0x48, "ADS1115_B": 0x49, "TCA9539": 0x74}[device]
            assert (address, index) not in by_bus
            by_bus[address, index] = (
                f"ID{index}" if address == 0x74 and index < 8 else variant(r["signal"])
            )
        by_bus.update({(0x75, i): v for i, v in enumerate(diag)})
        assert len(by_bus) == 40
        roles = [v for v in by_bus.values() if v != "INHIBIT_UNUSED"]
        assert len(set(roles)) == len(roles)
        for (addr, i), role in sorted(by_bus.items()):
            yield (
                aux,
                can,
                f"0x{addr:02X}",
                i,
                "ADC" if addr < 0x70 else f"P{i // 8}_{i % 8}",
                role,
                "input",
            )


def clamps():
    # Optical excitation opens a normally closed shunt. No PCB path can repair a broken EN pin.
    for count, fault, allow in product(
        [1, 2],
        [
            "none",
            "LED_open",
            "stuck_drive",
            "contact_open",
            "contact_closed",
            "return_open",
            "pad_open",
            "shared_drive",
            "both_returns",
        ],
        [False, True],
    ):
        closed = []
        for i in range(count):
            led = (
                allow or (fault == "stuck_drive" and i == 0) or fault == "shared_drive"
            )
            if fault == "LED_open" and i == 0:
                led = False
            holds = not led or (fault == "contact_closed" and i == 0)
            if (fault in ("return_open", "contact_open") and i == 0) or fault in (
                "both_returns",
                "pad_open",
            ):
                holds = False
            closed.append(holds)
        risk = not allow and not any(closed)
        if count == 2 and risk:
            assert fault in ("pad_open", "shared_drive", "both_returns")
        yield count, fault, allow, any(closed), risk, allow and any(closed)


def bias():
    # Scenario leakage and pull current, not guaranteed ETA or relay parameters.
    for count, pull, shift, extra in product(
        [1, 2], [1, 3, 10, 100], [0, 100, 390], [0, 1, 5]
    ):
        low = shift + pull * 2.5 / 1000
        high_margin = pull - count * 1 - extra
        yield count, pull, shift, extra, low, high_margin, low < 400 and high_margin > 0


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--write", action="store_true")
    w = p.parse_args().write
    table(
        "codes",
        "groups ID0_first hex aliases4 aliases8 reverse_unchanged contiguous4_alias",
        check_id(),
        w,
    )
    table("loom", "groups connector position net wire", harness(), w)
    table("io", "aux can device pin_index symbol function mode", maps(), w)
    table(
        "clamps", "contacts fault command_EN clamped risk_on missed_enable", clamps(), w
    )
    table(
        "bias",
        "contacts pull_uA deltaN_mV leakage_extra_uA off_mV release_margin_uA scenario_fit",
        bias(),
        w,
    )
