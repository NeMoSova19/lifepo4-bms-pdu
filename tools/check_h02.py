"""Check the H02 research fixtures independently of the BMS design."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from itertools import product
from pathlib import Path

from kicad_check import ROOT, first, nodes, tree

CAD = ROOT / "research/H02"
# Expected net per pin in ascending pin-number order. '-' is the unused inverted Q.
CONNECTIONS = {
    "kelvin": {
        "J101": "K_P K_N VSS V3",
        "J102": "ISP ISN VSS",
        "J103": "FAST_OK VSS",
        "U101": "FAST_OK VSS REF_P FAST_N V3",
        "R101": "K_P K_N",
        "R102": "K_P ISP",
        "R103": "K_N ISN",
        "R104": "K_P REF_P",
        "R105": "V3 REF_P",
        "R106": "K_N FAST_N",
        "R107": "V3 FAST_N",
        "C101": "ISP VSS",
        "C102": "ISN VSS",
        "C103": "ISP ISN",
        "C104": "REF_P VSS",
        "C105": "FAST_N VSS",
        "C106": "V3 VSS",
    },
    "inhibit": {
        "J201": "FAST_OK PWR_OK PAC_OK SAFE ARM CMD V3 VSS",
        "J202": "ISO12 ISO_RTN GATE",
        "U201": "FAST_OK PWR_OK VSS LOCAL_OK V3",
        "U202": "LOCAL_OK PAC_OK VSS CLR_N V3",
        "U203": "ARM SAFE - VSS ARMED CLR_N V3 V3",
        "U204": "ARMED CMD VSS DRIVE V3",
        "U205": "V3 DRIVE VSS VSS ISO12 SOURCE SINK ISO_RTN",
        "R201": "SOURCE GATE",
        "R202": "SINK GATE",
        "R203": "GATE ISO_RTN",
        **{
            f"R{i}": f"{signal} VSS"
            for i, signal in enumerate(
                ["FAST_OK", "PWR_OK", "PAC_OK", "SAFE", "ARM", "CMD", "DRIVE"], 204
            )
        },
        "C201": "GATE ISO_RTN",
        **{f"C{i}": "V3 VSS" for i in range(202, 207)},
        "C207": "ISO12 ISO_RTN",
        "C208": "ISO12 ISO_RTN",
    },
    "pac_trip": {
        "J301": "CHG BAT DSG PACK_P",
        "J302": "CHG BAT G_CH",
        "J303": "DSG PACK_P G_DS",
        "R301": "CHG G_CH",
        "R302": "G_CH BAT",
        "R303": "DSG G_DS",
        "R304": "G_DS PACK_P",
        "C301": "G_CH BAT",
        "C302": "G_DS PACK_P",
    },
}


def latch():
    # Static truth table only. Reset dominates even when CLK is held high.
    def step(q, prev, clk, safe, fast, power, pac, cmd):
        clear_n = (fast and power) and pac
        if not clear_n:
            q = False
        elif clk and not prev:
            q = safe
        return q, q and cmd

    for bits in product([False, True], repeat=8):
        old, prev, clk, safe, fast, power, pac, cmd = bits
        q, drive = step(*bits)
        if not all((fast, power, pac)):
            assert not q and not drive
            # Releasing the veto with the clock still static must not restart.
            assert step(q, clk, clk, True, True, True, True, True) == (False, False)
        else:
            assert q == (safe if clk and not prev else old)
            assert drive == (q and cmd)
    print("PASS 256 ideal latch transitions including held ARM and CMD")


def check_sheet(key, connections, cli, cad=CAD):
    schematic = key + ".kicad_sch"
    sheet = tree(cad / schematic)
    assert len(nodes(sheet, "symbol")) == len(connections)
    assert all(first(s, "on_board")[1] == "no" for s in nodes(sheet, "symbol"))
    expected = {
        (part, str(i)): signal
        for part, pins in connections.items()
        for i, signal in enumerate(pins.split(), 1)
        if signal != "-"
    }
    assert sorted(n[1] for n in nodes(sheet, "label")) == sorted(expected.values())
    if not cli:
        return
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "Исследовательская схема"
        shutil.copytree(cad, base)
        env = dict(os.environ, KICAD_CONFIG_HOME=str(Path(tmp) / "config"))
        for args in (
            ["erc", "--format", "json", "-o", "report.json"],
            ["export", "netlist", "--format", "kicadxml", "-o", "out.xml"],
        ):
            subprocess.run(
                [cli, "sch", *args, schematic],
                check=True,
                cwd=base,
                env=env,
                timeout=90,
            )
        report = json.loads((base / "report.json").read_text(encoding="utf-8-sig"))
        assert report["sheets"] and not any(s["violations"] for s in report["sheets"])
        nets = ET.parse(base / "out.xml").findall("nets/net")
        # 10.0 includes a one-pin pseudo-net for the explicit no-connect.
        # 10.99 omits it. Check its exact identity before normalizing the export.
        if key == "inhibit":
            assert len(nodes(sheet, "no_connect")) == 1
            for net in list(nets):
                if net.get("name") == "unconnected-(U203-Q_N-Pad3)":
                    assert [
                        (v.get("ref"), v.get("pin")) for v in net.findall("node")
                    ] == [("U203", "3")]
                    nets.remove(net)
        actual = {
            (n.get("ref"), n.get("pin")): net.get("name").lstrip("/")
            for net in nets
            for n in net.findall("node")
        }
        assert actual == expected, (key, actual.items() ^ expected.items())
        print(
            "PASS", key, report["kicad_version"], len(nets), "nets", len(actual), "pins"
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cli", help="KiCad CLI for clean-profile ERC and XML pin checks"
    )
    args = parser.parse_args()
    subprocess.run([sys.executable, "-B", ROOT / "docs/h02/protection.py"], check=True)
    latch()
    for key, connections in CONNECTIONS.items():
        check_sheet(key, connections, args.cli)
    print("PASS H02 fixture inventory and label counts")
