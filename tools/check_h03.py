"""Fixture pin contracts, latch logic and synthetic offline captures."""

import argparse
import csv
import subprocess
import sys
from itertools import product

from check_h02 import ROOT, check_sheet

CAD = ROOT / "research/H03"
DATA = ROOT / "docs/h03"
PINS = {
    "pairs": {
        "J401": "TP TN VSS V3 VM",
        "R401": "TP PA",
        "R403": "TP PF",
        "R402": "TN NA",
        "R404": "TN NF",
        "J402": "PA NA VSS",
        "J403": "PF NF LIM PA NA VSS",
        "C401": "PA VSS",
        "C402": "NA VSS",
        "C404": "PF VSS",
        "C405": "NF VSS",
        "C406": "V3 VSS",
        "U401": "FAST_OK VSS PF NF V3",
        "J404": "FAST_OK REF_OK VSS",
        "R408": "LIM VSS",
        "U402": "REF_OK VSS LIM PF V3",
        "C407": "V3 VSS",
        "R405": "V3 PF",
        "R406": "V3 NF",
        "R407": "VM LIM",
        "C403": "PA NA",
    },
    "veto": {
        "J501": "FAST_OK REF_OK PAC_OK PWR_OK RESET_OK SAFE_CLR CLEAR SAFE_ARM ARM CMD V3 VSS",
        "U501": "FAST_OK REF_OK VSS S_OK V3",
        "R501": "FAST_OK VSS",
        "R502": "REF_OK VSS",
        "U502": "PWR_OK PAC_OK VSS H_OK V3",
        "R503": "PAC_OK VSS",
        "R504": "PWR_OK VSS",
        "U504": "SAFE_CLR RESET_OK VSS READY V3",
        "U506": "RESET_OK NO_TRIP VSS ARM_N V3",
        "R505": "RESET_OK VSS",
        "R506": "SAFE_CLR VSS",
        "U505": "CLEAR READY TRIPPED VSS NO_TRIP TRIP_N V3 V3",
        "R507": "CLEAR VSS",
        "U507": "ARM SAFE_ARM INHIBIT VSS ARMED ARM_N V3 V3",
        "R508": "SAFE_ARM VSS",
        "R509": "ARM VSS",
        "U508": "ARMED CMD VSS DRIVE V3",
        "R510": "CMD VSS",
        "U503": "S_OK H_OK VSS TRIP_N V3",
        "C501": "V3 VSS",
        "C502": "V3 VSS",
        "C503": "V3 VSS",
        "C504": "V3 VSS",
        "C505": "V3 VSS",
        "C506": "V3 VSS",
        "C507": "V3 VSS",
        "C508": "V3 VSS",
        "J502": "NO_TRIP TRIPPED ARMED INHIBIT DRIVE VSS",
        "R511": "DRIVE VSS",
    },
    "gate_load": {
        "J601": "V3 DRIVE VSS",
        "U601": "V3 DRIVE VSS VSS ISO12 SRC SINK RET",
        "C601": "V3 VSS",
        "R604": "DRIVE VSS",
        "J602": "ISO12 RET GATE",
        "C602": "ISO12 RET",
        "C603": "ISO12 RET",
        "R601": "SRC GATE",
        "R602": "SINK GATE",
        "C604": "GATE RET",
        "R603": "GATE RET",
    },
}


def gates():
    # Simultaneous edges are excluded from positive assertions of successful arming.
    def step(state, signals):
        q, arm, c0, a0 = state
        f, r, p, w, reset, clear_ok, clear, arm_ok, clock, cmd = signals
        valid = f and r and p and w
        if not valid:
            q = False
        elif clear and not c0:
            q = clear_ok and reset
        if not (reset and q):
            arm = False
        elif clock and not a0:
            arm = arm_ok
        return (q, arm, clear, clock), arm and cmd

    for v in product([False, True], repeat=14):
        old, x = v[:4], v[4:]
        new, drive = step(old, x)
        if not all(x[:4]):
            assert not new[0] and not new[1] and not drive
            # Releasing all vetoes with the clocks unchanged never creates an edge.
            held = (True,) * 6 + (x[6], True, x[8], True)
            again, on = step(new, held)
            assert not on and not again[0] and not again[1]
        if not x[4]:
            assert not drive and not new[1]
        if not old[0] and new[0]:
            assert all(x[:7]) and not old[2]
        if drive:
            assert all(x[:5]) and new[0] and new[1] and x[9]
    state = (False,) * 4
    for c, a, cmd, expected in [(1, 0, 0, 0), (0, 0, 0, 0), (0, 1, 0, 0), (0, 1, 1, 1)]:
        state, drive = step(state, (True,) * 6 + (c, True, a, cmd))
        assert drive == expected
    print("PASS 16384 ideal state/input combinations and positive sequence")


def analog():
    with (DATA / "sense_faults.csv").open() as f:
        rows = {
            (r["short_location"], r["fault"], int(r["cm_mV"])): r
            for r in csv.DictReader(f)
        }
    assert len(rows) == 126
    for cm in (-20, 0, 20):
        assert rows["after_R", "open_Ntap", cm]["local"] == "miss"
        assert rows["after_R", "open_PF", cm]["local"] == "before_ramp"
        assert rows["after_R", "open_NF", cm]["local"] == "before_ramp"
        assert rows["after_R", "bridge_pac", cm]["fast_us"] != "NA"
    print("PASS fault table invariants (SPICE runs separately)")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--cli")
    args = p.parse_args()
    for name, pins in PINS.items():
        check_sheet(name, pins, args.cli, CAD)
    gates()
    analog()
    for cmd in [["interruption.py"], ["bench.py", "selftest"]]:
        subprocess.run([sys.executable, "-B", *cmd], cwd=DATA, check=True)
