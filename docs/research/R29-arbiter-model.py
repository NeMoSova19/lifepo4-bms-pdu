"""B03 host-only Boolean contract; not physical safety evidence or firmware.
All inputs represent fresh validated facts. Unknown charge context handled by caller
as global/motor inhibit; no automatic recovery logic. Outputs are commands, not feedback.
"""

from itertools import product

STATES = (
    "OFF",
    "PRECHARGE",
    "MAIN_CLOSE",
    "PRE_OPEN_VERIFY",
    "RUN",
    "FAULT",
    "STOPPING",
)


def arbitrate(
    ready,
    config_ok,
    global_ok,
    motor_ok,
    aux_ok,
    drive_context_ok,
    motor_state,
    motor_req,
    aux_req,
    bal_ok,
    bank_a,
    bank_b,
    aux_pgood,
    main_confirmed,
    pre_off_confirmed,
    stop_hold_ok,
    precharge_qualified,
    motor_off_confirmed,
    charge_active,
    aux_present,
):
    g = ready and config_ok and global_ok
    a = g and aux_present and aux_ok and (aux_req or charge_active)
    aux_permit = (not aux_present) or (a and aux_pgood)
    m = g and motor_ok and aux_permit and drive_context_ok and not charge_active
    start = m and motor_req
    pre = start and (
        motor_state == "PRECHARGE"
        or (motor_state == "MAIN_CLOSE" and precharge_qualified)
    )
    main = (
        start
        and precharge_qualified
        and motor_state in ("MAIN_CLOSE", "PRE_OPEN_VERIFY", "RUN")
    ) or (
        m
        and motor_state == "STOPPING"
        and stop_hold_ok
        and main_confirmed
        and pre_off_confirmed
    )
    drive = (
        start
        and precharge_qualified
        and motor_state == "RUN"
        and main_confirmed
        and pre_off_confirmed
    )
    bal = (
        g
        and bal_ok
        and motor_state == "OFF"
        and motor_off_confirmed
        and not motor_req
        and not main_confirmed
    )
    return (
        pre,
        main,
        a,
        drive,
        bal and bank_a and not bank_b,
        bal and bank_b and not bank_a,
    )


def check():
    count = 0
    for flags in product((False, True), repeat=19):
        (
            ready,
            cfg,
            glob,
            mok,
            aok,
            ctx,
            mreq,
            areq,
            bok,
            ba,
            bb,
            pg,
            mc,
            po,
            hold,
            qual,
            off,
            charging,
            present,
        ) = flags
        for state in STATES:
            pre, main, aux, drive, b1, b2 = arbitrate(
                ready,
                cfg,
                glob,
                mok,
                aok,
                ctx,
                state,
                mreq,
                areq,
                bok,
                ba,
                bb,
                pg,
                mc,
                po,
                hold,
                qual,
                off,
                charging,
                present,
            )
            g = ready and cfg and glob
            assert not (b1 and b2)
            if not g:
                assert not any((pre, main, aux, drive, b1, b2))
            assert aux == (g and present and aok and (areq or charging))
            if not (mok and ctx) or (present and not (aux and pg)) or charging:
                assert not any((pre, main, drive))
            if drive:
                assert (
                    main
                    and state == "RUN"
                    and not pre
                    and mc
                    and po
                    and mreq
                    and qual
                    and not charging
                    and (not present or (aux and pg))
                )
            if pre:
                assert state in ("PRECHARGE", "MAIN_CLOSE") and not drive and mreq
            if state in ("FAULT", "OFF"):
                assert not (pre or main or drive)
            if state == "STOPPING":
                assert not (pre or drive) and (not main or (hold and mc and po))
            if state == "PRE_OPEN_VERIFY":
                assert not (pre or drive)
            if state != "OFF" or mreq or not bok or not off or mc:
                assert not (b1 or b2)
            if not qual and state in ("MAIN_CLOSE", "PRE_OPEN_VERIFY", "RUN"):
                assert not (pre or main or drive)
            # With no local AUX, its fault/request/PGOOD cannot block a valid RUN.
            if (
                not present
                and g
                and mok
                and ctx
                and not charging
                and state == "RUN"
                and mreq
                and qual
                and mc
                and po
            ):
                assert drive
            count += 1
    print(f"PASS: {count} B03 combinations; Boolean invariants only")


if __name__ == "__main__":
    check()
