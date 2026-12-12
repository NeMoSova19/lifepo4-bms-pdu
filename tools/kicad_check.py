"""Read the public project in a temporary directory, never write back to the design."""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "BMS"
FOOTPRINT = "Qorvo_TQFN-68-1EP_10x10mm_P0.5mm"
DFN = "DFN-8-1EP_2x2mm_P0.5mm_EP0.6x1.2mm"
REQUIRED = [
    "BMS.kicad_sch",
    "BMS.kicad_pcb",
    "BMS.kicad_pro",
    "BMS_Parts.kicad_sym",
    "BMS_Parts.pretty/" + FOOTPRINT + ".kicad_mod",
    "fp-lib-table",
    "sym-lib-table",
]


def tree(f):
    stack = [[]]
    for token in re.findall(
        r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', f.read_text(encoding="utf-8-sig")
    ):
        if token == "(":
            stack.append([])
        elif token == ")":
            item = stack.pop()
            stack[-1].append(item)
        else:
            stack[-1].append(token.strip('"'))
    assert len(stack) == 1 and len(stack[0]) == 1
    return stack[0][0]


def nodes(root, k):
    return [a for a in root if isinstance(a, list) and a and a[0] == k]


def first(root, k):
    return nodes(root, k)[0]


def prop(root, k):
    return next(p[2] for p in nodes(root, "property") if p[1] == k)


def pins(symbol):
    p = {}
    for unit in nodes(symbol, "symbol"):
        for pin in nodes(unit, "pin"):
            n = int(first(pin, "number")[1])
            assert n not in p
            p[n] = (first(pin, "name")[1], pin[1])
    return p


def pads(path, n):
    nums = [int(p[1]) for p in nodes(tree(path), "pad") if p[1]]
    assert sorted(nums) == list(range(1, n + 1)), path.name


def check_static():
    if not __debug__:
        raise SystemExit("Run without -O")
    for f in REQUIRED:
        assert (B / f).is_file()
        assert not re.search(
            r"(?i)(?:\b[A-Z]:[\\/]|/home/|/Users/|file://)",
            (B / f).read_text(encoding="utf-8-sig"),
        )
    for table, ext in [("sym-lib-table", ".kicad_sym"), ("fp-lib-table", ".pretty")]:
        lib = first(tree(B / table), "lib")
        assert first(lib, "uri")[1] == "$" + "{KIPRJMOD}/BMS_Parts" + ext
    assert (
        json.loads((B / "BMS.kicad_pro").read_text(encoding="utf-8-sig"))["meta"][
            "filename"
        ]
        == "BMS.kicad_pro"
    )
    sch = tree(B / "BMS.kicad_sch")
    assert first(sch, "version")[1] == "20261106"
    assert first(tree(B / "BMS.kicad_pcb"), "version")[1] == "20261031"
    cache = {
        u[1].split(":")[-1]: pins(u) for u in nodes(first(sch, "lib_symbols"), "symbol")
    }
    symbols = {u[1]: u for u in nodes(tree(B / "BMS_Parts.kicad_sym"), "symbol")}
    with next((ROOT / "docs/research").glob("R51-PAC*.csv")).open(
        encoding="utf-8-sig"
    ) as f:
        pac = {int(r["pin"]): r["symbol"] for r in csv.DictReader(f, delimiter=";")}
    for name, expected in [
        ("PAC25140", pac),
        (
            "ETA3000D2I",
            dict(enumerate("BATC BATP SW BATN BIAS STAT ISET EN EP".split(), 1)),
        ),
    ]:
        assert pins(symbols[name]) == cache[name]
        assert {k: v[0] for k, v in cache[name].items()} == expected
    for instance in nodes(sch, "symbol"):
        key = first(instance, "lib_id")[1].split(":")[-1]
        assert prop(instance, "Footprint") == prop(symbols[key], "Footprint")
    assert prop(symbols["ETA3000D2I"], "Footprint") == "Package_DFN_QFN:" + DFN
    assert prop(symbols["PAC25140"], "Footprint") == "BMS_Parts:" + FOOTPRINT
    pads(B / REQUIRED[4], 69)
    print("PASS local tables, symbol cache, pin maps, PAC footprint and relative paths")


def portable(cli, footprints):
    cli = Path(shutil.which(cli) or cli).resolve(strict=True)
    libroot = (
        Path(footprints) if footprints else cli.parents[1] / "share/kicad/footprints"
    )
    pads(libroot / "Package_DFN_QFN.pretty" / (DFN + ".kicad_mod"), 9)
    pads(libroot / "Package_TO_SOT_SMD.pretty/SOT-23-6.kicad_mod", 6)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "BMS переносимость" / "BMS"
        for f in REQUIRED:
            (work / f).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(B / f, work / f)
        env = dict(
            os.environ,
            KICAD_CONFIG_HOME=str(Path(tmp) / "config"),
            KICAD10_FOOTPRINT_DIR=str(libroot),
        )

        def run(*args):
            return subprocess.run(
                [str(cli), *args],
                check=True,
                cwd=work,
                env=env,
                stdout=subprocess.PIPE,
                timeout=90,
            ).stdout.decode("utf-8", "replace")

        print("KiCad", run("version").strip())
        run(
            "sch",
            "export",
            "netlist",
            "--format",
            "kicadxml",
            "-o",
            "project.xml",
            "BMS.kicad_sch",
        )
        components = ET.parse(work / "project.xml").findall("./components/comp")
        assert {p.get("ref"): p.findtext("value") for p in components} == {
            "U1": "PAC25140",
            **{f"U{i}": "ETA3000D2I" for i in range(2, 6)},
        }
        for domain, mode, ext in [("sch", "erc", "sch"), ("pcb", "drc", "pcb")]:
            run(domain, mode, "-o", mode + ".rpt", "BMS.kicad_" + ext)
            rpt = (work / (mode + ".rpt")).read_text(encoding="utf-8-sig")
            groups = Counter(re.findall(r"^\[([^]]+)\]:", rpt, re.M))
            if not groups and "error" in rpt.lower():
                print("Read the CLI report for ignored checks.")
            print(mode, dict(groups))
            if mode == "erc":
                assert groups == {
                    "pin_not_connected": 105,
                    "power_pin_not_driven": 13,
                    "pin_not_driven": 33,
                }
            else:
                assert groups == {"invalid_outline": 1}
        print(
            "PASS relocation, standard footprints, XML export and known baseline. Electrical checks have open errors."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", help="Path to KiCad 10.99 kicad-cli for a full check")
    parser.add_argument(
        "--footprints", help="Directory containing standard .pretty libraries"
    )
    args = parser.parse_args()
    check_static()
    if args.cli:
        portable(args.cli, args.footprints)
