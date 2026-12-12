"""Logical contract only: no timing, actual AFE, analogue or hardware proof."""

import csv
from itertools import product
from pathlib import Path

D = Path(__file__).parent


def permit(
    g,
    chg,
    dsg,
    power,
    harness,
    cv,
    cc,
    mok,
    aok,
    cok,
    ap,
    sr,
    mr,
    pr,
    ar,
    cr,
    pre_ready,
    motor_off,
):
    common = g and chg and dsg and power and harness
    motor = common and cv and not cc and mok and sr and mr and pre_ready
    pre = common and cv and not cc and mok and sr and pr
    aux = common and ap and aok and ar
    charge = common and cv and cc and cok and cr and motor_off
    return tuple(map(bool, (common, motor, pre, aux, charge)))


def check():
    count = 0
    for b in product((False, True), repeat=18):
        g, c, d, p, h, v, z, m, a, k, ap, s, mr, pr, ar, cr, rd, off = b
        common, motor, pre, aux, charge = permit(*b)
        assert not ((motor or pre) and charge)
        if not all(b[:5]):
            assert not any((common, motor, pre, aux, charge))
        if not v or z:
            assert not (motor or pre)
        if not v or not z or not off:
            assert not charge
        if not ap:
            assert not aux
        if common and ap and a and ar:
            assert aux
        if not m:
            assert not motor and not pre
        if motor:
            assert s and rd and mr
        count += 1
    assert permit(*([True] * 5 + [True, False] + [True] * 11)) == (
        True,
        True,
        True,
        True,
        False,
    )
    valid = {
        tuple((n >> i) & 1 for i in range(4)) + (n.bit_count() % 2,) for n in range(11)
    }
    assert len(valid) == 11 and (1, 1, 1, 1, 1) not in valid
    flips = 0
    for word in valid:
        for i in range(5):
            v = list(word)
            v[i] ^= 1
            assert tuple(v) not in valid
            flips += 1
    with (D / "R49-harness-contract.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    assert len(rows) == 968
    for n in range(10, 21):
        rr = [r for r in rows if int(r["N"]) == n]
        assert len(rr) == 88
        assert len({(r["connector"], r["logical_position"]) for r in rr}) == 88
        sense = [r for r in rr if r["role"] == "sense"]
        assert len(sense) == 21
        assert all(
            r["harness_connection"] == f"B{min(j, n)}" for j, r in enumerate(sense)
        )
        active = [r for r in rr if r["role"] == "active"]
        assert len(active) == 3 * (n - 1)
        for r in rr:
            if r["net"].startswith("A") and "_" in r["net"]:
                k = int(r["net"][1:].split("_")[0])
                term = r["net"][-1]
                assert r["harness_connection"] == (
                    f"B{k + {'N': -1, 'C': 0, 'P': 1}[term]}" if k < n else "NC"
                )
    with (D / "R50-GPIO-allocation.csv").open(encoding="utf-8-sig") as f:
        pp = list(csv.DictReader(f, delimiter=";"))
    assert len(pp) == 24 and len({p["pin"] for p in pp}) == 24
    assert sum(p["status"] == "UNUSED" for p in pp) == 2
    adc = [p["mux"] for p in pp if p["mux"].startswith("AD")]
    assert len(adc) == len(set(adc)) == 5
    print(
        f"PASS: {count} boolean permissions; {flips} single-bit errors; {len(rows)} harness rows; 24 physical GPIO positions / 22 assignments. Logical checks only."
    )


if __name__ == "__main__":
    check()
