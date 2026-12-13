"""Cross-check H04 reproducibility, hierarchy, pin contracts and ideal logic in the actual netlist."""

import argparse
import csv
import inspect
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT / "research/H04"


def rows(p):
    with p.open(encoding="utf-8-sig", newline="") as s:
        return list(csv.DictReader(s))


def export(cli, work, design, parts, project="H04", sheets=24, open_power=None):
    env = dict(os.environ, KICAD_CONFIG_HOME=str(work / "profile"))
    erc = work / "erc.json"
    xml = work / "net.xml"
    sch = design / (project + ".kicad_sch")

    def call(*args):
        subprocess.run([cli, "sch", *args, sch], env=env, cwd=work, check=True)

    call(
        "erc",
        "--format",
        "json",
        *([] if open_power else ["--exit-code-violations"]),
        "-o",
        erc,
    )
    report = json.loads(erc.read_text(encoding="utf-8"))
    assert len(report["sheets"]) == sheets
    issues = [v for page in report["sheets"] for v in page["violations"]]
    assert len(issues) == len(open_power or ()), issues[:1]
    if open_power:
        found = set()
        for issue in issues:
            assert issue["type"] == "power_pin_not_driven", issue
            (item,) = issue["items"]
            ref, pin = re.search(
                r"\b(U\d+)\s+\S+\s+(\d+)\b", item["description"]
            ).groups()
            found.add((ref, int(pin)))
        assert found == open_power, found
        print("OPEN ERC: supply paths require review", sorted(found))
    call("export", "netlist", "--format", "kicadxml", "-o", xml)
    root = ET.parse(xml)
    actual = {
        e.get("ref"): e.findtext("value") for e in root.findall("components/comp")
    }
    assert actual == {r["reference"]: r["value"] for r in parts}
    names = {}
    nodes = {}
    for net in root.findall("nets/net"):
        name = net.get("name")
        if name.startswith("unconnected-"):
            continue
        short = name.split("/")[-1]
        assert short not in names and len(net.findall("node")) >= 2, name
        names[short] = name
        for pin in net.findall("node"):
            key = (pin.get("ref"), int(pin.get("pin")))
            assert key not in nodes
            nodes[key] = short
    expected = {
        (r["reference"], i): n for r in parts for i, n in r["pins"].items() if n != "-"
    }
    assert nodes == expected, list(nodes.items() ^ expected.items())[:10]
    print(
        f"PASS {project} XML {sheets} pages, {len(names)} nets, {len(nodes)} connected pins, ERC issues {len(issues)}"
    )


def contracts(parts, *, stat=False):
    def group(symbol):
        return [r["pins"] for r in parts if r["symbol"] == symbol]

    def match(symbol, *terms):
        return dict(enumerate(terms, 1)) in group(symbol)

    (pac,) = group("PAC25140")
    assert [pac[i] for i in [10, 11, 48, 50, 57, 63, 64, 69]] == [
        "NA",
        "PA",
        "FAULT_N",
        "VSS",
        "ARM",
        "CH_CTX",
        "SYS_READY",
        "VSS",
    ]
    assert [pac[i] for i in range(12, 33)] == [f"VB{i}" for i in range(21)]
    assert match("Shunt4", "RET_PACK", "KP", "KN", "VSS") and match(
        "Shunt4", "FUSED", "HP", "HN", "TOP"
    )
    assert match("INA296", "HN", "VSS", "VSS", "-", "HI_I", "L3", "L3", "HP")
    for out, pos, neg in [
        ("FAST_OK", "PF", "NF"),
        ("REF_OK", "LIMIT", "PF"),
        ("HI_D_OK", "HI_D", "HI_I"),
        ("HI_C_OK", "HI_I", "HI_C"),
        ("RATIO_M", "MV", "BUS90"),
        ("ZERO_M", "OFF_REF", "MV"),
    ]:
        assert match("TLV3201", out, "VSS", pos, neg, "L3")
    gates = {}
    for p in group("IAUTN"):
        assert (
            len(p) == 16
            and len({p[i] for i in range(1, 8)})
            == len({p[i] for i in range(9, 17)})
            == 1
        )
        assert p[8] not in gates
        gates[p[8]] = (p[1], p[9])
        assert match("R", p[8], p[1])
    assert len(gates) == 38
    for k, n, src, drain in [
        ("BC", 8, "TOP", "COMMON"),
        ("BD", 8, "PROTECTED", "COMMON"),
        ("M", 6, "M_MID", "M_F"),
        ("P", 1, "P_MID", "PRE_IN"),
        ("C", 2, "C_MID", "C_F"),
        ("A", 2, "A_MID", "A_F"),
    ]:
        assert match(
            "UCC5350",
            "L3",
            "GO_" + k,
            "VSS",
            "VSS",
            "ISO_" + k,
            k + "_ON",
            k + "_OFFD",
            src,
        )
        assert any(p[4] == "ISO_" + k and p[6] == src for p in group("TMR1"))
        used = [gates[p[2]] for p in group("R") if p[1] == "G_" + k and p[2] in gates]
        want = [(src, drain)] * n
        if k not in ("BC", "BD"):
            want += [(src, ("M" if k == "P" else k) + "_OUT")] * n
        assert Counter(used) == Counter(want)
    for i in range(1, 20):
        e = f"E{i}_"
        assert match(
            "ETA3000",
            e + "C",
            e + "P",
            e + "SW",
            e + "N",
            e + "BIAS",
            e + "STAT" if stat else "-",
            e + "ISET",
            e + "EN",
            e + "N",
        )
        for led, sink in [
            ("A", "SINK_A" if i % 2 else "SINK_B"),
            ("B", "SAFE_A" if i % 2 else "SAFE_B"),
        ]:
            assert match("PhotoMOS", e + led, sink, e + "EN", e + "N") and match(
                "R", "L3", e + led
            )
    loom = rows(ROOT / "docs/platform/loom.csv")
    plugs = {r["value"]: r["pins"] for r in parts if r["value"].startswith("J_")}
    conversion = {
        "NC": "-",
        "ID_RETURN": "VSS",
        "LOOP_SEND": "LOOP_TX",
        "LOOP_SENSE": "LOOP_RX",
    }
    assert len(loom) == 11 * 92
    for r in loom:
        n = r["net"]
        if r["connector"].startswith("J_BAL") and n != "NC":
            n = "E" + n[1:]
        assert plugs[r["connector"]][int(r["position"])] == conversion.get(n, n)
    for code in rows(ROOT / "docs/platform/codes.csv"):
        n = int(code["hex"], 16)
        lines = [
            r
            for r in loom
            if r["groups"] == code["groups"]
            and r["net"].startswith("ID")
            and r["net"] != "ID_RETURN"
        ]
        assert n.bit_count() == 4 and n == sum(
            (r["wire"] == "OPEN") << int(r["net"][2:]) for r in lines
        )
    print("PASS 38 FET gate paths, 19 ETA triples, 11 ID8 looms")


def coupled(guard, s, step, pulse, aux, can):
    """Guard commands -> gate netlist -> ideal sampled feedback one tick later."""
    initial = s.copy()
    samples = 0
    for failure in ("ready", "power", "stale", "trip", "reset", "plug"):
        s.clear()
        s.update(initial)
        g = guard()

        def sample(
            *,
            g=g,
            failure=failure,
            req=False,
            clear=False,
            plug=False,
            ready=False,
            power=True,
            fresh=True,
            trip=False,
            reset=False,
            complete=False,
        ):
            nonlocal samples
            samples += 1
            old_main = s["GO_M"]
            old_pre = s["GO_P"]
            good = bool(aux and s.get("GO_A", False))
            # Independent pilot and status inputs arrive before the next commands.
            step(
                PILOT_FREE=not plug,
                PILOT_PLUG=plug,
                CPU_OK=power,
                SYS_READY=ready,
                FAST_OK=not trip,
                MCU_ALIVE=not reset,
                AUX_PG=good,
                ZERO_M=not (old_main or old_pre),
                M_OFF=not old_main,
                P_OFF=not old_pre,
                C_OFF=not s["GO_C"],
                RATIO_M=complete,
                CLEAR=clear,
            )
            prev_arm = g.arm
            m, p, a, c, running = g.tick(
                req=req,
                plug=plug,
                ap=aux,
                pg=good,
                aux_voltage_ok=good,
                sys_ready=ready,
                compute_power=power,
                ready_fresh=fresh,
                main=old_main,
                pre_open=not old_pre,
                off=s["ZERO_M"],
                done=s["DONE"],
                done_id=g.cycle if s["DONE"] else None,
                clear=clear,
                trip=trip,
                reset=reset,
            )
            if g.arm and not prev_arm:
                pulse("ARM")
            step(M_REQ=m, PRE_REQ=p, A_REQ=a, C_REQ=c)
            # M_REQ arrives while PRE_REQ is still set. Hardware vetoes overlap.
            assert (s["GO_M"], s["GO_P"], s["GO_C"]) == (m, p and not m, c), (
                failure,
                m,
                p,
                c,
            )
            if aux:
                assert s["GO_A"] == a
            return running

        sample()
        sample(clear=True)
        sample()
        sample(req=True, ready=True)
        assert s["GO_P"] and not s["GO_M"]
        sample(req=True, ready=True, complete=True)
        assert s["GO_M"] and not s["GO_P"]
        assert sample(req=True, ready=True, complete=True)
        sample(
            req=True,
            ready=failure != "ready",
            power=failure != "power",
            fresh=failure != "stale",
            trip=failure == "trip",
            reset=failure == "reset",
            plug=failure == "plug",
            complete=True,
        )
        assert not s["GO_M"] and not s["GO_P"]
        sample(req=True, ready=True)
        assert not s["GO_M"] and not s["GO_P"]
        if failure == "plug":
            sample(plug=True)
            assert s["GO_C"]
            sample(plug=True, reset=True)
            assert not s["GO_C"]
            sample(plug=True)
            sample(plug=True, clear=True)
            sample(plug=True)
            assert s["GO_C"]
            sample(plug=True, trip=True, clear=True)
            sample(clear=True)
            sample(plug=True, clear=True)
            assert not s["NO_TRIP"] and not s["GO_C"]
    s.clear()
    s.update(initial)
    print(
        f"PASS Guard / KiCad AUX={int(aux)} CAN={int(can)}, {samples} coupled samples"
    )


def circuit(parts, aux, can, inputs=None):
    # Rebuild equations from terminal assignments. No timing, analog behaviour or metastability.
    ops = []
    ff = []
    for r in parts:
        if (not aux and r["assembly"] == "AUX") or (not can and r["assembly"] == "CAN"):
            continue
        p = r["pins"]
        k = r["symbol"]
        if k == "Latch":
            q = p[5] if p[5] != "-" else (r["reference"], "Q")
            ff.append((p[1], p[2], q, p[6]))
            if p[3] != "-":
                ops.append(("NOT", None, q, p[3]))
        if k == "AND3":
            assert p[2] == "VSS" and p[5] == "L3"
            mid = (r["reference"], "AND3")
            ops.extend([("AND", p[1], p[3], mid), ("AND", mid, p[6], p[4])])
        if k in ("AND", "OR", "NOT"):
            assert p[3] == "VSS" and p[5] == "L3"
            ops.append((k, p[1], p[2], p[4]))
    s = dict.fromkeys(
        [
            "POR_OK",
            "LV_PG",
            "VP_OK",
            "SV_OK",
            "VM_OK",
            "LOOP_OK",
            "IO_OK",
            "MCU_ALIVE",
            "FAST_OK",
            "REF_OK",
            "HI_D_OK",
            "HI_C_OK",
            "CH_LIVE",
            "DS_LIVE",
            "CH_ALLOW",
            "DS_ALLOW",
            "COOL_OK",
            "ZERO_M",
            "P_OFF",
            "M_OFF",
            "C_OFF",
            "C_OK",
            "M_OK",
            "PILOT_FREE",
            "BUS_UP",
        ],
        True,
    )
    s.update(
        dict.fromkeys(
            [
                "SYS_READY",
                "CPU_OK",
                "M_REQ",
                "PRE_REQ",
                "C_REQ",
                "A_REQ",
                "ARM",
                "CLEAR",
                "PILOT_PLUG",
                "RATIO_M",
                "AUX_PG",
                "BAL_A",
                "BAL_B",
                "AUX_VALID",
            ],
            False,
        )
    )
    s.update(A_FITTED=aux, NO_AUX=not aux, A_OK=aux, CAN_FIT=can)
    if inputs:
        s.update(inputs)
    s.update({q: False for clk, d, q, rst in ff})

    def settle():
        pending = list(ops)
        # Re-evaluate only from primary inputs and registered outputs.
        for _, _, _, y in ops:
            s.pop(y, None)
        for _ in range(len(ops) + 1):
            if not pending:
                break
            wait = []
            for k, a, b, y in pending:
                if b not in s or (k != "NOT" and a not in s):
                    wait.append((k, a, b, y))
                elif k == "NOT":
                    s[y] = not s[b]
                elif k == "AND":
                    s[y] = s[a] and s[b]
                else:
                    s[y] = s[a] or s[b]
            pending = wait
        assert not pending, pending

    def step(**changes):
        old = s.copy()
        s.update(changes)
        settle()
        s.update(
            {q: s[d] for clk, d, q, rst in ff if s[clk] and not old[clk] and s[rst]}
        )
        for _ in range(len(ff) + 1):
            settle()
            clear = [q for _, _, q, rst in ff if not s[rst] and s[q]]
            if not clear:
                break
            for q in clear:
                s[q] = False
        else:
            raise AssertionError("reset cycle")
        assert not (s["GO_C"] and (s["GO_P"] or s["GO_M"]))
        assert not (s["GO_P"] and s["GO_M"])

    def pulse(k):
        for v in [False, True, False]:
            step(**{k: v})

    step()
    assert not s["SYS_EN"]
    return s, step, pulse


def logic(parts, aux, can, guard=None):
    s, step, pulse = circuit(parts, aux, can)
    if guard:
        coupled(guard, s, step, pulse, aux, can)
    pulse("CLEAR")
    for odd, even in product((False, True), repeat=2):
        step(BAL_A=odd, BAL_B=even)
        assert s["CHK_A"] == (odd and not even)
        assert s["CHK_B"] == (even and not odd)
    step(A_REQ=aux, AUX_PG=aux, BAL_A=False, BAL_B=False)
    if aux:
        assert s["GO_A"]
    for power, ready in product((False, True), repeat=2):
        step(CPU_OK=power, SYS_READY=ready)
        pulse("ARM")
        assert s["ARMED"] == (power and ready)
    step(M_REQ=True)
    step(RATIO_M=True)
    assert not s["GO_M"]
    step(M_REQ=False, RATIO_M=False)
    step(PRE_REQ=True)
    assert s["GO_P"]
    step(ZERO_M=False, P_OFF=False, RATIO_M=True)
    step(M_REQ=True)
    step(PRE_REQ=False, M_OFF=False, P_OFF=True)
    assert s["GO_M"]
    on = s.copy()
    for veto in [
        "M_OK",
        "SYS_READY",
        "CPU_OK",
        "COOL_OK",
        "FAST_OK",
        "REF_OK",
        "HI_D_OK",
        "HI_C_OK",
        "DS_ALLOW",
        "CH_ALLOW",
        "IO_OK",
        "MCU_ALIVE",
        "LV_PG",
        "LOOP_OK",
        "VP_OK",
        "SV_OK",
        "VM_OK",
        "POR_OK",
    ]:
        s.update(on)
        step(**{veto: False})
        assert not s["GO_M"] and not s["GO_P"], veto
        if veto in ("M_OK", "SYS_READY", "CPU_OK", "COOL_OK") and aux:
            assert s["GO_A"]
        step(**{veto: True})
        assert not s["GO_M"]
    s.update(on)
    step(PILOT_FREE=False)
    assert not s["GO_M"] and not s["GO_C"]
    if aux:
        assert s["GO_A"]
    step(PILOT_FREE=False, PILOT_PLUG=True, C_REQ=True)
    assert not s["GO_C"] and not s["GO_M"]
    step(M_REQ=False, M_OFF=True, ZERO_M=True, RATIO_M=False)
    assert s["GO_C"]
    step(MCU_ALIVE=False)
    step(MCU_ALIVE=True)
    assert not s["GO_C"] and s["NO_TRIP"]
    step(C_REQ=False)
    pulse("CLEAR")
    step(C_REQ=True)
    assert s["GO_C"]
    # QA-04. Carry the high level through unplug and re-plug.
    step(FAST_OK=False, CLEAR=True)
    step(FAST_OK=True, C_REQ=False, PILOT_FREE=True, PILOT_PLUG=False)
    step(PILOT_FREE=False, PILOT_PLUG=True, C_REQ=True)
    assert not s["NO_TRIP"] and not s["GO_C"]
    step(C_REQ=False)
    pulse("CLEAR")
    assert not s["NO_TRIP"]
    step(PILOT_FREE=True, PILOT_PLUG=False)
    pulse("CLEAR")
    assert s["SYS_EN"]
    step(A_FITTED=not aux)
    assert not s["AUX_PROOF"]
    print(
        f"PASS logic AUX={int(aux)} CAN={int(can)}, 18 individual vetoes, controlled recovery"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli")
    parser.add_argument(
        "--with-guard",
        action="store_true",
        help="Require the QA-05 Guard interface from PR 6",
    )
    args = parser.parse_args()
    guard = (
        runpy.run_path(str(ROOT / "docs/review/scripts/policy.py"))["Guard"]
        if args.with_guard
        else None
    )
    if guard and "sys_ready" not in inspect.signature(guard.tick).parameters:
        parser.error(
            "--with-guard requires the QA-05 changes from PR 6 in this checkout"
        )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        design = work / "H04"
        subprocess.run(
            [sys.executable, "-B", ROOT / "tools/h04_design.py", design],
            check=True,
            capture_output=True,
        )
        for p in design.iterdir():
            assert p.read_bytes() == (CAD / p.name).read_bytes(), p.name
        assert {p.name for p in design.iterdir()} == {
            p.name
            for p in CAD.iterdir()
            if p.suffix == ".kicad_sch" or p.name in {f.name for f in design.iterdir()}
        }
        parts = rows(CAD / "parts.csv")
        assert len(parts) == len({r["reference"] for r in parts})
        for r in parts:
            r["pins"] = {
                int(i): n for i, n in (s.split("=") for s in r["pins_in_order"].split())
            }
        qty = rows(CAD / "bom.csv")
        for field, excluded in [
            ("full", set()),
            ("no_aux", {"AUX"}),
            ("no_can", {"CAN"}),
            ("no_aux_no_can", {"AUX", "CAN"}),
            ("minimum", {"AUX", "CAN", "DUAL"}),
        ]:
            key = lambda r: (r["value"], r["assembly"], r["status"], r["symbol"])
            assert Counter(
                key(r) for r in parts if r["assembly"] not in excluded
            ) == Counter({key(r): int(r["qty_" + field]) for r in qty})
        print("PASS deterministic H04 and BOM", len(parts))
        contracts(parts)
        for aux, can in product((False, True), repeat=2):
            logic(parts, aux, can, guard)
        if args.cli:
            export(args.cli, work, design, parts)


if __name__ == "__main__":
    main()
