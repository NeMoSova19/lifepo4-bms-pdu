"""Host-only illustrative model. No PAC registers, timing, real safety or SOC accuracy proof."""

import math
import struct
from itertools import product


def integrate(q, current, dt, eta, valid=True, max_gap=0.1):
    if (
        not valid
        or not all(map(math.isfinite, (q, current, dt, eta, max_gap)))
        or not 0 < dt <= max_gap
        or not 0 < eta <= 1
    ):
        return q, False
    return q - current * dt / 3600 * (eta if current < 0 else 1), True


def masks(n):
    if type(n) is not int or not 10 <= n <= 20:
        raise ValueError("N")
    cells = (1 << n) - 1
    pairs = (1 << (n - 1)) - 1
    return cells, pairs, pairs & 0x55555, pairs & 0xAAAAA


def permits(
    software_n,
    hardware_n,
    profile_ok,
    samples_ok,
    unused_ok,
    openwire_ok,
    sum_ok,
    bal_hardware_ok,
    hw_ok,
):
    return (
        type(software_n) is int
        and type(hardware_n) is int
        and 10 <= software_n <= 20
        and software_n == hardware_n
        and all(
            v is True
            for v in (
                profile_ok,
                samples_ok,
                unused_ok,
                openwire_ok,
                sum_ok,
                bal_hardware_ok,
                hw_ok,
            )
        )
    )


def balance(
    global_ok,
    config_ok,
    fresh,
    temp_ok,
    current_ok,
    motor_off,
    motor_req,
    mode_ok,
    hw_ok,
    stopped,
    a_req,
    b_req,
):
    allowed = all(
        (
            global_ok,
            config_ok,
            fresh,
            temp_ok,
            current_ok,
            motor_off,
            not motor_req,
            mode_ok,
            hw_ok,
            stopped,
        )
    )
    return allowed and a_req and not b_req, allowed and b_req and not a_req


def cell_frames(values, seq):
    masks(len(values))
    if not 0 <= seq <= 255:
        raise ValueError("seq")
    if any(
        v is not None and (type(v) is not int or not 0 <= v < 65535) for v in values
    ):
        raise ValueError("cell value")
    return [
        struct.pack(
            "<BBHHH",
            i + 1,
            seq,
            *([65535 if v is None else v for v in values[i : i + 3]] + [65535] * 3)[:3],
        )
        for i in range(0, len(values), 3)
    ]


def decode_frames(frames, n, seq):
    masks(n)
    expected = set(range(1, n + 1, 3))
    got = {}
    for frame in frames:
        if len(frame) != 8:
            raise ValueError("len")
        start, s, *v = struct.unpack("<BBHHH", frame)
        if s != seq or start not in expected or start in got:
            raise ValueError("sequence or index")
        if any(x != 65535 for x in v[max(0, n - start + 1) :]):
            raise ValueError("padding")
        got[start] = v
    if set(got) != expected:
        raise ValueError("incomplete")
    return [None if v == 65535 else v for start in sorted(got) for v in got[start]][:n]


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("expected rejection")


def check():
    cfg = bal = 0
    for n, h in product(range(9, 22), repeat=2):
        for flags in product((False, True), repeat=7):
            assert permits(n, h, *flags) == (10 <= n <= 20 and n == h and all(flags))
            cfg += 1
    for flags in product((False, True), repeat=12):
        a, b = balance(*flags)
        assert not (a and b)
        ok = all(flags[:6]) and not flags[6] and all(flags[7:10])
        assert a == (ok and flags[10] and not flags[11])
        assert b == (ok and flags[11] and not flags[10])
        bal += 1
    for n in range(10, 21):
        c, p, a, b = masks(n)
        assert (
            c.bit_count() == n and p.bit_count() == n - 1 and a & b == 0 and a | b == p
        )
        assert a.bit_count() == n // 2 and b.bit_count() == (n - 1) // 2
        for seq in (0, 255):
            values = [None if j % 5 == 0 else 3200 + j for j in range(n)]
            frames = cell_frames(values, seq)
            assert decode_frames(frames[::-1], n, seq) == values
            reject(decode_frames, frames[:-1], n, seq)
            reject(decode_frames, frames + [frames[0]], n, seq)
            reject(decode_frames, frames, n, (seq + 1) % 256)
    for n in (0, 9, 21, 32, -1, 14.0):
        reject(masks, n)
    for invalid_id in (14.0, "14", True, None, float("nan"), 9, 21):
        assert not permits(14, invalid_id, *([True] * 7))
    for idx in range(7):
        for invalid_flag in (1, "valid", None, False):
            flags = [True] * 7
            flags[idx] = invalid_flag
            assert not permits(14, 14, *flags)
    print("PASS: 35 extra invalid hardware-ID/flag checks (B02)")
    q, valid = integrate(100, 50, 3600, 1, max_gap=3600)
    assert valid and q == 50
    q, valid = integrate(q, -10, 3600, 0.99, max_gap=3600)
    assert valid and math.isclose(q, 59.9)
    for dt in (0, -1, 0.2, float("nan")):
        assert integrate(50, 1, dt, 1) == (50, False)
    assert integrate(50, 1, 0.05, 1, False) == (50, False)
    assert integrate(50, float("inf"), 0.05, 1) == (50, False)
    assert struct.unpack("<i", struct.pack("<i", 150000))[0] == 150000
    print(
        f"PASS: {cfg} configuration combinations; {bal} balance combinations; 11 masks; 22 CAN round-trips + rejection checks; SOC arithmetic and invalid samples"
    )


if __name__ == "__main__":
    check()
