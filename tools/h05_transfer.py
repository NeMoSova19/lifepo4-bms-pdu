"""Report-only crosswalk. No modifications to BMS or its libraries."""

import csv
import sys
from collections import Counter

import kicad_check as k
from check_h04 import rows

HERE = k.ROOT / "docs/h05"
CAD = k.ROOT / "research/H05"


def library(path):
    return {s[1]: k.pins(s) for s in k.nodes(k.tree(path), "symbol")}


def review():
    base = library(k.B / "BMS_Parts.kicad_sym")
    study = library(CAD / "H05.kicad_sym")
    old = library(k.ROOT / "research/H04/H04.kicad_sym")
    for record in rows(HERE / "pin_contract.csv"):
        key = record["symbol"]
        assert {i: name for i, (name, _) in study[key].items()} == {
            i: p for i, p in enumerate(record["pins"].split(), 1) if p != "_"
        }
    for key in ["PAC25140", "ETA3000"]:
        destination = base["PAC25140" if key == "PAC25140" else "ETA3000D2I"]
        assert set(destination) == set(study[key])
        for number, (name, role) in sorted(study[key].items()):
            original, old_role = destination[number]
            assert original.split("/")[0].removeprefix("VSS_") == name, (
                key,
                number,
                original,
                name,
            )
            yield (
                key,
                number,
                original,
                old_role,
                old[key][number][1],
                role,
                "review_role" if old_role != role else "same_role",
            )


def plan():
    by_ref = {r["reference"]: r for r in rows(CAD / "parts.csv")}
    groups = {
        "existing_only": ["U101"],
        "loom_ports": ["J103", "J117", "J118", "J119"],
        "id_loop": ["J120", *(f"R{i}" for i in range(407, 417)), "U268", "C399"],
        "sense_passives": [
            *(f"RT{i}" for i in range(103, 108)),
            *(f"R{i}" for i in range(420, 425)),
            *(f"C{i}" for i in range(402, 407)),
        ],
    }
    for scope, refs in groups.items():
        for ref in refs:
            item = by_ref[ref]
            for term in item["pins_in_order"].split():
                index, net = term.split("=")
                if scope == "sense_passives":
                    assert net in ("T1", "T2", "T3", "TS", "TPL", "L3", "VSS")
                if scope == "id_loop":
                    assert net.startswith(("ID", "LOOP_")) or net in (
                        "VCCIO",
                        "L3",
                        "VSS",
                        "-",
                    )
                action = {
                    "existing_only": "compare_U1_only",
                    "loom_ports": "port_declaration_only",
                }.get(scope, "propose_only")
                yield scope, action, ref, item["value"], index, net


def table(name, head, records):
    data = [head.split()] + [list(map(str, row)) for row in records]
    target = HERE / (name + ".csv")
    if "--write" in sys.argv:
        with target.open("w", encoding="utf-8", newline="") as s:
            csv.writer(s, lineterminator="\n").writerows(data)
    with target.open(encoding="utf-8") as s:
        assert list(csv.reader(s)) == data, name
    print("PASS", name, len(data) - 1, Counter(r[0] for r in data[1:]))


if __name__ == "__main__":
    table(
        "library_delta",
        "symbol pin BMS_name BMS_role H04_role H05_role action",
        review(),
    )
    table("first_blocks", "scope action study_ref value pin net", plan())
