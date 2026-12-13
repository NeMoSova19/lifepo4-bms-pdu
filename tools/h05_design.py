"""Generate H05 from the accepted H04 inventory. Keep historical references stable."""

import csv
import sys
import tempfile
from pathlib import Path

import h04_design as cad
from h04_design import (
    IO,
    NC,
    G,
    V,
    c,
    cmp,
    connector,
    divider,
    ic,
    isolate,
    latch,
    logic,
    r,
    sheet,
)

HERE = Path(__file__).resolve().parents[1] / "docs/h05"


def reroute(key, pin, old, new):
    for p in cad.inventory:
        if p["key"] == key and p["nets"][pin] == old:
            p["nets"][pin] = new
            return
    raise AssertionError((key, pin, old))


def change():
    for populate in (
        cad.platform,
        cad.measurement,
        cad.protection,
        cad.powerpath,
        cad.balancing,
        cad.io,
    ):
        populate()
    # Leave existing hardware terms in place. Add new final gates in the extension.
    for out, net in [
        ("GO_P", "PRE_BASE"),
        ("GO_M", "MAIN_BASE"),
        ("START_VALID", "START_BASE"),
        ("MAIN_VALID", "TRANSFER_BASE"),
        ("ARM_N", "ARM_BASE"),
        ("RESET_OK", "RESET_BASE"),
        ("KEEP_MAIN", "KEEP_BASE"),
        ("HOST_OK", "HOST_LEVEL"),
        ("OFF_M", "OFF_BASE"),
    ]:
        matches = [
            p
            for p in cad.inventory
            if p["key"] in ("AND", "AND3") and p["nets"][4] == out
        ]
        assert len(matches) == 1
        matches[0]["nets"][4] = net
    sheet(
        "deadline",
        "PRE / non-retriggerable window",
        "A single rising edge of PRE_SEEN opens a finite slot. CLEAR only while quiescent. No PRE retrigger during or after expiry without deliberate recovery.",
        8,
    )
    logic("KEY_IDLE", "CLEAR")
    logic("ARM_N", "ARM_BASE", "KEY_IDLE", "PRE_HOLD_OK")
    logic("WINDOW_IDLE", "WINDOW")
    logic("DRY", "DONE")
    logic("M_NOT_ON", "MT_ON_FB")
    logic("ARM_TICKET", "SAFE_CLR", "DRY", "NO_PT", "NO_PB", "M_NOT_ON")
    logic("TICKET_N", "SESSION_N", "WINDOW_IDLE")
    latch("CLEAR", "ARM_TICKET", "TICKET_N", "TICKET")
    logic("START_VALID", "START_BASE", "TICKET", "DRY", "NO_PT", "NO_PB", "M_NOT_ON")
    ic(
        "OneShot",
        "LTC6993HS6-1",
        "TRIG GND SET DIV V+ OUT",
        "PRE_SEEN VSS PW_SET PW_DIV L3 WINDOW",
        state="deadline_open",
    )
    c(V)
    r("PW_SET", G, "249k 1%")
    divider(V, G, "PW_DIV", "1M 1%", "681k 1%")
    r("WINDOW", G, "100k")
    logic("NO_GRANT", "MAIN_GRANTED")
    logic("GO_P", "PRE_BASE", "WINDOW", "NO_GRANT")
    connector("SLOT", "WINDOW TICKET PRE_SEEN GO_P CLEAR VSS", "LAB")
    sheet(
        "feedback",
        "PRE / turn-on and transfer proof",
        "Both precharge gates after Rg. Positive proof before DONE and negative proof before traction. Motor witness is one sentinel only.",
        9,
    )
    for k, node, domain in [
        ("PT", "PT_G1", "P"),
        ("PB", "PB_G1", "P"),
        ("MT", "MT_G1", "M"),
    ]:
        local = "L_" + domain
        ret = domain + "_MID"
        divider(node, ret, k + "_DIV", "39k", "10k")
        divider(local, ret, k + "_TH", "10k", "10k")
        cmp(k + "_HIGH", k + "_DIV", k + "_TH", local, ret)
        isolate(k + "_HIGH", k + "_ON_FB", local, ret)
        cmp(k + "_LOW", domain + "_OFFTH", k + "_DIV", local, ret)
        isolate(k + "_LOW", k + "_OFF_FB", local, ret)
        logic(k + "_NOT_LOW", k + "_OFF_FB")
    logic("P_ON_FB", "PT_ON_FB", "PB_ON_FB", "PT_NOT_LOW", "PB_NOT_LOW")
    logic("M_ON_FB", "MT_ON_FB", "M_ACTIVE", "MT_NOT_LOW")
    logic("M_ACTIVE", "M_OFF")
    logic("P_ACTIVE", "P_OFF")
    logic("PROOF_DATA", "GO_P", "P_ACTIVE", "DRY")
    logic("PROOF_N", "TRACTION", "PRE_SEEN", "WINDOW")
    latch("P_ON_FB", "PROOF_DATA", "PROOF_N", "PRE_PROVED")
    logic("MAIN_VALID", "TRANSFER_BASE", "PRE_PROVED", "P_ACTIVE", "P_ON_FB", "WINDOW")
    logic("NO_PT", "PT_ON_FB")
    logic("NO_PB", "PB_ON_FB")
    logic("ISOLATED_P", "P_OFF", "NO_PT", "NO_PB", "PT_OFF_FB", "PB_OFF_FB")
    logic("OFF_M", "OFF_BASE", "ISOLATED_P", "MT_OFF_FB", "M_NOT_ON")
    logic("ALLOW_RUN", "WINDOW", "RUN_PROVED", kind="OR")
    # U322: once GO_M has risen, loss of isolation must disarm even before U327.
    logic("PRE_HOLD_OK", "BEFORE_GO", "ISOLATED_P", kind="OR")
    logic("RUN_OK", "ISOLATED_P", "M_ON_FB")
    logic("HOLD_OK", "NOT_RUNNING", "RUN_OK", kind="OR")
    logic("KEEP_MAIN", "KEEP_BASE", "ALLOW_RUN", "HOLD_OK")
    logic("GO_M", "MAIN_BASE", "ISOLATED_P", "ALLOW_RUN")
    latch("M_ON_FB", "GO_M", "MAIN_GRANTED", "RUN_PROVED", "NOT_RUNNING")
    connector(
        "SCOPE",
        "PT_ON_FB PB_ON_FB M_ON_FB P_OFF PRE_PROVED GO_P GO_M WINDOW RUN_PROVED VSS",
        "LAB",
    )
    sheet(
        "domains",
        "Qualification / IO and reset",
        "PE2 remains provisional. RESET PROOF is a separate normally-low inhibit. ADC isolation covers loss of VCCIO only within switch ratings.",
    )
    reroute("PAC25140", 56, NC, "PE2_LIVE")
    r("PE2_LIVE", G, "10k")
    logic("RESET_OK", "RESET_BASE", "PE2_LIVE")
    # New host rising edge after an established, powered session.
    logic("SYNC_N", "RESET_OK", "CPU_OK", "SESSION", "NO_TRIP")
    latch("SYS_READY", "OFF_M", "SYNC_N", "HOST_EDGE")
    logic("HOST_OK", "HOST_LEVEL", "HOST_EDGE")
    for pin, n in [(49, "AV"), (51, "CV"), (52, "MV")]:
        reroute("PAC25140", pin, n, n + "_ADC")
        r(n + "_ADC", G, "1M")
    logic("SAMPLE_OK", "IO_OK", "POR_OK")
    ic(
        "AnalogSW",
        "TMUX1511 PW",
        "SEL1 S1 D1 SEL2 S2 D2 GND D3 S3 SEL3 D4 S4 SEL4 VDD",
        "SAMPLE_OK MV MV_ADC SAMPLE_OK CV CV_ADC VSS AV_ADC AV SAMPLE_OK SPARE_SW SPARE_SW VSS VCCIO",
        state="injection_open",
    )
    c(IO)
    r("SPARE_SW", G, "100k")
    connector("SYNC", "PE2_LIVE HOST_EDGE SAMPLE_OK VSS", "LAB")
    # Append U335 without renumbering existing parts. CLEAR resets the history
    # while KEY_IDLE also forces U276 low. A returning OFF cannot clock ARM.
    cad.PAGE = "feedback"
    latch("GO_M", "MAIN_GRANTED", "KEY_IDLE", NC, "BEFORE_GO")
    for j in (1, 2, 3):
        cad.PAGE = "eta_" + str(j)
        cad.pages[cad.PAGE]["note"] = (
            "Local floating test lands only. No common instrument ground. STAT loading and the exposed pad remain open."
        )
    for p in list(cad.inventory):
        if p["key"] != "ETA3000":
            continue
        cad.PAGE = p["page"]
        net = p["nets"]
        assert net[6] == NC
        net[6] = net[4][:-1] + "STAT"
        connector("FLOAT " + net[4][:-2], [net[4], net[8], net[6], net[3]], "LAB")
    # Separate external sources from ordinary passive test headers.
    for p in cad.inventory:
        if p["value"].startswith("J_BAL") or p["value"] in ("BATTERY", "HOST LINK"):
            new = "HeaderSupply" + p["ref"]
            cad.library[new] = cad.library[p["key"]]
            p["key"] = new
            for pin, n in p["nets"].items():
                if n != NC and (p["value"] != "HOST LINK" or pin <= 2):
                    cad.pin_roles[new, pin] = "power_out"
    cad.links.clear()
    for part in cad.inventory:
        for net in part["nets"].values():
            if net != NC:
                cad.links[net].add(part["page"])
    cad.pages["arbiter"]["note"] = (
        "Base terms only. Final grants require deadline, gate proof and off confirmation on sheets 25-27."
    )
    cad.pages["readiness"]["note"] = (
        "SYS_READY requires a new powered edge. Freshness still requires qualified MCU samples."
    )
    cad.pages["release"]["note"] = (
        "One CLEAR per launch. Release button before ARM. SESSION and retained trip are separate."
    )


def qualify():
    roles = {
        "p": "passive",
        "i": "input",
        "o": "output",
        "b": "bidirectional",
        "v": "power_in",
        "w": "power_out",
        "d": "open_collector",
        "n": "no_connect",
        "t": "tri_state",
    }
    with (HERE / "pin_contract.csv").open(encoding="utf-8") as s:
        for rec in csv.DictReader(s):
            k = rec["symbol"]
            pins = rec["pins"].split()
            kind = rec["roles"]
            expected = {i: n for i, n in enumerate(pins, 1) if n != "_"}
            assert expected == {i: p[0] for i, p in cad.library[k][2].items()}, k
            assert len(kind) == len(pins), (k, len(kind), len(pins))
            for i in expected:
                cad.pin_roles[k, i] = roles[kind[i - 1]]
    assert all(k.startswith("Header") or (k, 1) in cad.pin_roles for k in cad.library)


def generate(target):
    change()
    qualify()
    target.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        design = Path(tmp) / "source"
        cad.export(design)
        for f in design.iterdir():
            out = target / f.name.replace("H04", "H05")
            text = (
                f.read_text(encoding="utf-8")
                .replace("H04", "H05")
                .replace("docs/h04", "docs/h05")
            )
            out.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
