"""H05 adversarial and positive traces on the schematic gate equations."""

import argparse
import runpy
import subprocess
import sys
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

from check_h04 import CAD, ROOT, circuit, contracts, export, rows

PROJECT = ROOT / "research/H05"
Guard = runpy.run_path(str(ROOT / "docs/review/scripts/policy.py"))["Guard"]


def load(where):
    result = rows(where / "parts.csv")
    for r in result:
        r["pins"] = {
            int(i): n for i, n in (s.split("=") for s in r["pins_in_order"].split())
        }
    return result


def historical():
    parts = load(CAD)
    for aux in (False, True):
        s, step, pulse = circuit(parts, aux, False)
        pulse("CLEAR")
        step(A_REQ=aux, AUX_PG=aux, CPU_OK=True, SYS_READY=True)
        pulse("ARM")
        step(PRE_REQ=True)
        for _ in range(4096):
            step()
        assert s["GO_P"] and not s["DONE"]
        step(ZERO_M=False, RATIO_M=True)
        step(M_REQ=True)
        assert s["P_OFF"] and s["GO_M"]
    print(
        "REPRO H04 QA-06 held 4096 samples and QA-07 absent feedback in both AUX variants"
    )


def tests(parts, aux, can):
    s, step, pulse = circuit(
        parts,
        aux,
        can,
        {
            "PE2_LIVE": True,
            "PT_OFF_FB": True,
            "PB_OFF_FB": True,
            "MT_OFF_FB": True,
            "PT_ON_FB": False,
            "PB_ON_FB": False,
            "MT_ON_FB": False,
            "WINDOW": False,
        },
    )
    pulse("CLEAR")
    step(A_REQ=aux, AUX_PG=aux, CPU_OK=True)
    step(SYS_READY=True)
    pulse("ARM")
    assert s["TICKET"] and s["ARMED"]
    step(PRE_REQ=True)
    assert s["PRE_SEEN"] and not s["GO_P"]
    # Model the checked monostable separately. WINDOW can only start after a new TRIG.
    step(WINDOW=True)
    assert s["GO_P"] and not s["TICKET"]
    pre = s.copy()
    # The timer holds independently of the CPU and cannot be extended by a high TRIG.
    for tolerance in (-1, 1):
        s.update(pre)
        deadline = 0.262144 * 249 / 50 * (1 + tolerance * 0.01) * (1 + tolerance * 0.03)
        assert 1.25 < deadline < 1.36
        for elapsed in (0.0, 0.1, 0.5, 1.0, deadline - 1e-6, deadline, 3.0, 3600.0):
            step(WINDOW=elapsed < deadline)
            assert s["GO_P"] == (elapsed < deadline)
    assert not s["GO_P"]
    for _ in range(3):
        step(PRE_REQ=False)
        step(PRE_REQ=True)
        assert not s["PRE_SEEN"] and not s["GO_P"]
    step(CLEAR=True)
    step(PRE_REQ=False)
    step(CLEAR=False)
    pulse("ARM")
    step(PRE_REQ=True)
    assert not s["GO_P"] and not s["PRE_SEEN"]
    step(PRE_REQ=False)
    pulse("CLEAR")
    step(SYS_READY=False)
    step(SYS_READY=True)
    pulse("ARM")
    step(PRE_REQ=True)
    assert s["PRE_SEEN"]
    step(WINDOW=True)
    assert s["GO_P"]
    for off, t, b, early, expired in product((False, True), repeat=5):
        s.update(pre)
        step(P_OFF=off, PT_OFF_FB=False, PB_OFF_FB=False)
        step(ZERO_M=False, RATIO_M=early, PT_ON_FB=t, PB_ON_FB=b)
        step(RATIO_M=True, WINDOW=not expired)
        step(M_REQ=True)
        valid = t and b and not off and not early and not expired
        assert s["MAIN_GRANTED"] == valid, (off, t, b, early, expired)
        assert not s["GO_M"] and not s["GO_P"]
        step(P_OFF=True, PT_ON_FB=False, PB_ON_FB=False, PT_OFF_FB=True, PB_OFF_FB=True)
        assert s["GO_M"] == valid
    # Loss before transfer, stalled gate turn-off and sensor contradictions.
    for broken in (
        "P_OFF",
        "PT_ON_FB",
        "PB_ON_FB",
        "PE2_LIVE",
        "MCU_ALIVE",
        "WINDOW",
        "CPU_OK",
        "SYS_READY",
    ):
        s.update(pre)
        step(P_OFF=False, PT_OFF_FB=False, PB_OFF_FB=False)
        step(PT_ON_FB=True, PB_ON_FB=True, ZERO_M=False)
        step(RATIO_M=True)
        step(**{broken: broken == "P_OFF"})
        step(M_REQ=True)
        step(P_OFF=True, PT_ON_FB=False, PB_ON_FB=False, PT_OFF_FB=True, PB_OFF_FB=True)
        assert not s["GO_M"], broken
    s.update(pre)
    step(P_OFF=False, PT_OFF_FB=False, PB_OFF_FB=False)
    step(PT_ON_FB=True, PB_ON_FB=True, ZERO_M=False)
    step(RATIO_M=True)
    step(M_REQ=True)
    assert s["MAIN_GRANTED"] and not s["GO_M"]
    waiting = s.copy()
    step(WINDOW=False)
    step(P_OFF=True, PT_ON_FB=False, PB_ON_FB=False, PT_OFF_FB=True, PB_OFF_FB=True)
    assert not s["GO_M"]
    # QA-08: lose PRE isolation after the first GO_M but before the motor witness.
    for feedback in ("PT_OFF_FB", "PB_OFF_FB", "P_OFF"):
        s.update(waiting)
        step(P_OFF=True, PT_ON_FB=False, PB_ON_FB=False, PT_OFF_FB=True, PB_OFF_FB=True)
        assert s["MAIN_GRANTED"] and s["GO_M"] and not s["RUN_PROVED"]
        for level in (False, True):
            step(**{feedback: level})
            assert s["M_REQ"] and s["WINDOW"] and not s["RUN_PROVED"]
            assert not (s["MAIN_GRANTED"] or s["GO_M"] or s["GO_P"]), feedback
        step(M_REQ=False)
        assert s["PRE_REQ"] and not s["GO_P"]
        step(M_REQ=True)
        assert not (s["MAIN_GRANTED"] or s["GO_M"] or s["GO_P"])
    step(M_REQ=False, PRE_REQ=False, WINDOW=False, RATIO_M=False, ZERO_M=True)
    pulse("ARM")
    step(PRE_REQ=True)
    assert not s["PRE_SEEN"]
    step(PRE_REQ=False)
    pulse("CLEAR")
    pulse("ARM")
    step(PRE_REQ=True)
    assert s["PRE_SEEN"]
    step(WINDOW=True)
    assert s["GO_P"]
    step(P_OFF=False, PT_OFF_FB=False, PB_OFF_FB=False)
    step(PT_ON_FB=True, PB_ON_FB=True, ZERO_M=False)
    step(RATIO_M=True)
    step(M_REQ=True)
    step(P_OFF=True, PT_ON_FB=False, PB_ON_FB=False, PT_OFF_FB=True, PB_OFF_FB=True)
    assert s["GO_M"] and not s["GO_P"]
    # Command generation uses Guard. Gate ON and gate OFF are separate events within its time steps.
    for loss in ("freshness", "power", "ready", "trip", "reset", "plug"):
        s.update(pre)
        step(
            PRE_REQ=False,
            ARM=False,
            CLEAR=False,
            MCU_ALIVE=False,
            WINDOW=False,
            SYS_READY=False,
            CPU_OK=False,
            A_REQ=False,
            AUX_PG=False,
        )
        step(MCU_ALIVE=True)
        g = Guard()

        def tick(
            g=g,
            req=False,
            clear=False,
            ready=False,
            plug=False,
            trip=False,
            reset=False,
            fresh=True,
            power=True,
        ):
            step(
                CLEAR=clear,
                CPU_OK=power,
                SYS_READY=ready,
                PILOT_PLUG=plug,
                PILOT_FREE=not plug,
                FAST_OK=not trip,
                MCU_ALIVE=not reset,
            )
            was = g.arm
            m, p, a, c, running = g.tick(
                req=req,
                plug=plug,
                trip=trip,
                reset=reset,
                clear=clear,
                ap=aux,
                pg=s["AUX_PG"],
                aux_voltage_ok=s["AUX_PG"],
                sys_ready=ready,
                compute_power=power,
                ready_fresh=fresh,
                main=s["M_ON_FB"],
                pre_open=s["P_OFF"],
                off=s["ZERO_M"],
                done=s["DONE"],
                done_id=g.cycle if s["DONE"] else None,
            )
            if g.arm and not was:
                pulse("ARM")
            step(M_REQ=m, PRE_REQ=p, C_REQ=c, A_REQ=a)
            step(AUX_PG=a)
            return m, p, a, c, running

        tick()
        tick(clear=True)
        tick()
        assert tick(req=True, ready=True)[1] and s["PRE_SEEN"]
        step(WINDOW=True)
        assert s["GO_P"]
        step(P_OFF=False, PT_OFF_FB=False, PB_OFF_FB=False)
        step(PT_ON_FB=True, PB_ON_FB=True, ZERO_M=False)
        assert s["PRE_PROVED"]
        step(RATIO_M=True)
        assert tick(req=True, ready=True)[0] and not s["GO_P"] and not s["GO_M"]
        step(PT_ON_FB=False, PB_ON_FB=False)
        assert not s["GO_M"]
        step(P_OFF=True)
        assert not s["GO_M"]
        step(PT_OFF_FB=True)
        assert not s["GO_M"]
        step(PB_OFF_FB=True)
        assert s["GO_M"]
        step(M_OFF=False, MT_OFF_FB=False, MT_ON_FB=True)
        assert s["RUN_PROVED"]
        step(WINDOW=False)
        assert tick(req=True, ready=True)[4] and s["GO_M"]
        active = s.copy()
        for feedback in (
            "PT_OFF_FB",
            "PB_OFF_FB",
            "P_OFF",
            "MT_ON_FB",
            "PE2_LIVE",
            "MCU_ALIVE",
        ):
            step(**{feedback: False})
            assert not s["GO_M"] and not s["GO_P"]
            step(**{feedback: True})
            assert not s["GO_M"] and not s["GO_P"]
            s.update(active)
        tick(
            req=True,
            ready=loss != "ready",
            fresh=loss != "freshness",
            power=loss != "power",
            trip=loss == "trip",
            reset=loss == "reset",
            plug=loss == "plug",
        )
        assert not s["GO_M"] and not s["GO_P"]
    print(
        "PASS H05",
        aux,
        can,
        "32 transfer combinations, 8 vetoes, 3 QA-08 dropouts, 6 Guard runs, timed recovery",
    )


def inventory(parts, where):
    ref = {p["reference"]: p for p in parts}
    assert len(parts) == len(ref)
    assert ref["U287"]["pins"] == dict(
        enumerate(["PRE_SEEN", "VSS", "PW_SET", "PW_DIV", "L3", "WINDOW"], 1)
    )
    assert ref["U287"]["value"] == "LTC6993HS6-1"
    for a, b, v in [
        ("PW_SET", "VSS", "249k 1%"),
        ("L3", "PW_DIV", "1M 1%"),
        ("PW_DIV", "VSS", "681k 1%"),
        ("V20", "BAT_S", "100R"),
        ("CSM", "VP", "270m"),
        ("REGO", "VSYS", "20R"),
        ("COMMON", "VIN", "DC TBD"),
        ("FUSED", "B_SERV", "DC TBD"),
        ("LV_SW", "L3", "2u2H"),
    ]:
        assert any(p["value"] == v and p["pins"] == {1: a, 2: b} for p in parts)
    for k in ("PT", "PB", "MT"):
        assert any(
            p["pins"] == {1: k + "_G1", 2: k + "_DIV"} and p["value"] == "39k"
            for p in parts
        )
    assert sum(r["value"].startswith("FLOAT ") for r in parts) == 19
    qty = rows(where / "bom.csv")
    for field, excluded in [
        ("full", set()),
        ("no_aux", {"AUX"}),
        ("no_can", {"CAN"}),
        ("no_aux_no_can", {"AUX", "CAN"}),
        ("minimum", {"AUX", "CAN", "DUAL"}),
    ]:

        def key(r):
            return r["value"], r["assembly"], r["status"], r["symbol"]

        assert Counter(
            key(r) for r in parts if r["assembly"] not in excluded
        ) == Counter({key(r): int(r["qty_" + field]) for r in qty})
    contracts(parts, stat=True)
    print("PASS H05 inventory", len(parts))


def main():
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli")
    args = parser.parse_args()
    historical()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        design = work / "H05"
        subprocess.run(
            [sys.executable, "-B", ROOT / "tools/h05_design.py", design],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        for p in design.iterdir():
            assert p.read_bytes() == (PROJECT / p.name).read_bytes(), p.name
        assert {p.name for p in design.glob("*.kicad_sch")} == {
            p.name for p in PROJECT.glob("*.kicad_sch")
        }
        parts = load(PROJECT)
        inventory(parts, PROJECT)
        for aux, can in product([False, True], repeat=2):
            tests(parts, aux, can)
        if args.cli:
            export(
                args.cli,
                work,
                design,
                parts,
                "H05",
                27,
                {
                    ("U101", 33),
                    ("U101", 36),
                    ("U101", 43),
                    ("U101", 45),
                    ("U102", 2),
                    ("U104", 1),
                },
            )


if __name__ == "__main__":
    main()
