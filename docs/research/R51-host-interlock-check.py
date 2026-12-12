"""R51 abstract interlocks. Not hardware or time-domain model; permits are not switch feedback."""

from itertools import product


def permit(
    g,
    driver,
    harness,
    comm_ok,
    charger_valid,
    charger_connected,
    local_m,
    local_a,
    local_c,
    aux_present,
    ready,
    new_req,
    pre_done,
    pre_window,
    transfer,
    off_proven,
    aux_req,
    charge_req,
):
    common = g and driver and harness
    # comm_ok means configuration/critical measurement validity, NOT CAN presence
    start = (
        common
        and comm_ok
        and charger_valid
        and not charger_connected
        and local_m
        and ready
        and new_req
    )
    motor = start and pre_done  # pre_done is verified, not timer only
    pre = start and pre_window and (not pre_done or transfer)
    aux = common and aux_present and local_a and aux_req
    charge = (
        common
        and comm_ok
        and charger_valid
        and charger_connected
        and local_c
        and off_proven
        and charge_req
    )
    return tuple(map(bool, (common, motor, pre, aux, charge)))


def check():
    count = 0
    for b in product((False, True), repeat=18):
        g, d, h, v, cv, cc, m, a, c, ap, r, n, p, w, t, o, ar, cr = b
        common, motor, pre, aux, charge = permit(*b)
        assert not ((motor or pre) and charge)
        assert not (motor and pre) or (p and w and t)
        if not (g and d and h):
            assert not any((common, motor, pre, aux, charge))
        if not (cv and not cc and v and m and r and n):
            assert not (motor or pre)
        if not (cv and cc and v and c and o):
            assert not charge
        if common and ap and a and ar:
            assert aux
        if not ap:
            assert not aux
        if not w:
            assert not pre
        count += 1
    print(
        f"PASS {count} combinations; controlled overlap, charge exclusion, global veto, AUX independence. No timing or physical feedback proof."
    )


if __name__ == "__main__":
    check()
