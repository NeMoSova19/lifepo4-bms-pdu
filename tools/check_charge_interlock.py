"""Reproduce the R51 charge interlock counterexample against the H01 model."""

from itertools import product
from runpy import run_path

from kicad_check import ROOT


def check_charge_interlock():
    r51 = run_path(str(ROOT / "docs/research/R51-host-interlock-check.py"))["permit"]
    h01 = run_path(str(ROOT / "docs/review/scripts/policy.py"))["grants"]

    # Hold the charge prerequisites true. Vary the six traction and precharge flags.
    counterexamples = 0
    for drive_ok, ready, drive_request, pre_done, pre_window, transfer in product(
        (False, True), repeat=6
    ):
        _, motor, precharge, aux, charge = r51(
            g=True,
            driver=True,
            harness=True,
            comm_ok=True,
            charger_valid=True,
            charger_connected=True,
            local_m=drive_ok,
            local_a=True,
            local_c=True,
            aux_present=True,
            ready=ready,
            new_req=drive_request,
            pre_done=pre_done,
            pre_window=pre_window,
            transfer=transfer,
            off_proven=True,
            aux_req=False,
            charge_req=True,
        )
        assert not motor and not precharge
        counterexamples += charge and not aux

        for aux_present, aux_ok, pgood, expected in (
            (True, True, False, (False, False, True, False)),
            (True, True, True, (False, False, True, True)),
            (True, False, True, (False, False, False, False)),
            (False, False, False, (False, False, False, True)),
        ):
            assert (
                h01(
                    global_ok=True,
                    fresh=True,
                    plug=True,
                    valid=True,
                    ap=aux_present,
                    aok=aux_ok,
                    pgood=pgood,
                    areq=False,
                    mok=drive_ok,
                    cok=True,
                    ready=ready,
                    run=drive_request,
                    pre=pre_window,
                    chg=True,
                    off=True,
                    done=pre_done,
                    window=pre_window,
                    overlap=transfer,
                )
                == expected
            )

    assert counterexamples == 64
    print("PASS 64 R51 charge counterexamples and 256 corresponding H01 vectors")
