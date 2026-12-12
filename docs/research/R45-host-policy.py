"""Abstract permission model, not firmware, hardware or timed state machine."""

from itertools import product


def allow(
    global_ok,
    aux_present,
    can_present,
    charger_valid,
    charger_connected,
    motor_off_confirmed,
    motor_ok,
    aux_ok,
    charge_ok,
    sys_ready,
    aux_pgood,
    fresh_motor_req,
    precharge_done,
    charge_req,
    aux_req,
):
    aux = global_ok and aux_present and aux_ok and aux_req
    charge = (
        global_ok
        and charger_valid
        and charger_connected
        and motor_off_confirmed
        and charge_ok
        and charge_req
    )
    run = (
        global_ok
        and charger_valid
        and not charger_connected
        and motor_ok
        and sys_ready
        and fresh_motor_req
        and precharge_done
        and (not aux_present or (aux and aux_pgood))
    )
    return bool(run), bool(charge), bool(aux)


def check():
    count = 0
    for a in product((False, True), repeat=15):
        g, p, c, v, z, off, m, ax, ch, s, pg, req, pre, cr, ar = a
        run, charge, aux = allow(*a)
        assert not (run and charge)
        if not g:
            assert not (run or charge or aux)
        if not v:
            assert not (run or charge)
        if z:
            assert not run
        if charge:
            assert v and z and off and ch and cr
        if run:
            assert m and s and req and pre and not z and v and (not p or (aux and pg))
        if not p:
            assert not aux
        if p and g and ax and ar:
            assert aux
        b = list(a)
        b[2] = not c
        assert allow(*b) == (run, charge, aux)  # CAN option alone has no effect
        if not p:
            b = list(a)
            b[10] = not pg
            assert allow(*b) == (run, charge, aux)
        if not m and p and g and ax and ar:
            assert aux and not run
        count += 1
    # Non-vacuous positive cases: AUX fitted/unfitted, charge with/without AUX
    assert allow(
        True,
        True,
        False,
        True,
        False,
        False,
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        False,
        True,
    ) == (True, False, True)
    assert allow(
        True,
        False,
        False,
        True,
        False,
        False,
        True,
        False,
        True,
        True,
        False,
        True,
        True,
        False,
        False,
    ) == (True, False, False)
    assert allow(
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        False,
        False,
        False,
        False,
        True,
        True,
    ) == (False, True, True)
    print(
        f"PASS: {count} boolean combinations + 3 positive examples; no timing, physical feedback or hardware validation"
    )


if __name__ == "__main__":
    check()
