"""Small-signal abstractions, switched surrogate and TI model. Runs Windows x64 ngspice shipped with KiCad."""

import csv
import ctypes as c
import hashlib
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np

H = Path(__file__).resolve().parents[1]
fine = "fine" in sys.argv
D = H / "spice"
if fine:
    D = D / "fine"
D.mkdir(exist_ok=True, parents=True)
K = Path(os.environ["NGSPICE_BIN"]).resolve(strict=True)
dlls = os.add_dll_directory(str(K))
lib = c.CDLL(str(K / "ngspice.dll"))


class V(c.Structure):
    _fields_ = [
        ("name", c.c_char_p),
        ("type", c.c_int),
        ("flags", c.c_short),
        ("real", c.POINTER(c.c_double)),
        ("cx", c.c_void_p),
        ("length", c.c_int),
    ]


lib.ngGet_Vec_Info.restype = c.POINTER(V)
log = []


def recv(b, i, u):
    log.append(b.decode("utf-8", "replace"))
    return 0


cb = c.CFUNCTYPE(c.c_int, c.c_char_p, c.c_int, c.c_void_p)(recv)
assert lib.ngSpice_Init(cb, None, None, None, None, None, None) == 0


def cmd(s):
    if lib.ngSpice_Command(s.encode()):
        raise RuntimeError(s)


def vec(n):
    v = lib.ngGet_Vec_Info(n.encode())
    if not v:
        raise RuntimeError(n)
    return np.ctypeslib.as_array(v.contents.real, shape=(v.contents.length,)).copy()


def out(n, rows):
    with (D / (n + ".csv")).open("w", newline="", encoding="utf-8-sig") as o:
        csv.writer(o).writerows(rows)


def run(key, circuit, vs, end):
    if fine:
        base, step = circuit.strip().rsplit(" ", 1)
        circuit = base + " " + {"0.25u": "0.125u", "2n": "1n", "1n": "0.5n"}[step]
    fn = key + ".cir"
    (D / fn).write_text(circuit.strip() + "\n.end\n", encoding="ascii")
    Path(fn).write_bytes((D / fn).read_bytes())
    cmd("destroy all")
    cmd("source " + fn)
    cmd("run")
    arr = [vec(x) for x in ("time", *vs)]
    assert arr[0][-1] >= end * 0.99999 and all(np.all(np.isfinite(v)) for v in arr)
    return arr


def trace(k, arr, names, t):
    out(k, [["t_s", *names], *zip(t, *[np.interp(t, arr[0], x) for x in arr[1:]])])


def driver():
    model = Path(os.environ["TI_SLLM378"]).resolve(strict=True)
    assert (
        hashlib.sha256((model).read_bytes()).hexdigest()
        == "74ecd66d3efed6ff26bac7589ad127537c38fd6535ba2d6e7c0b9b8b9f2f6534"
    )
    z = zipfile.ZipFile(model)
    code = (
        z.read(next(n for n in z.namelist() if n.endswith(".LIB")))
        .decode("utf-8")
        .replace("\r", "")
    )
    Path("TI.lib").write_text(code, encoding="utf-8")
    cmd("set ngbehavior=ps")
    rows = [
        [
            "N",
            "Rg_ohm_per",
            "Vcc2_V",
            "peak_gate_V",
            "rise_to_10V_ns",
            "fall_to_3V_ns",
            "v_end_V",
            "max_Rise_A",
            "max_Fall_A",
        ]
    ]
    for n, r, v in [
        (8, 10, 12),
        (12, 10, 12),
        (12, 22, 12),
        (12, 22, 9.8),
        (4, 22, 12),
        (16, 22, 12),
    ]:
        key = f"gate{n}_{r}_{int(10 * v)}"
        arr = run(
            key,
            f"""TI UCC5350SBD 2017, equivalent load (Q/10V), no drain
.include TI.lib
V1 logic 0 3.3
V2 rail 0 {v}
Vin inp 0 PULSE(0 3.3 1u 2n 2n 4u 12u)
XD 0 inp 0 hi lo logic rail 0 UCC5350SBD_TRANS
CparH hi 0 15p
CparL lo 0 15p
Vih hi h 0
Vil lo l 0
Rh h g {r / n}
Rl l g {r / n}
Rgs g 0 {47000 / n}
Cg g 0 {n * 13.9}n
.options method=gear reltol=0.001 abstol=1n vntol=1u gmin=1e-10 itl4=200
.tran 1n 9u 0 1n""",
            ["v(g)", "i(vih)", "i(vil)", "v(inp)"],
            9e-6,
        )
        t, g, i, j, _ = arr

        def ns(mask, base):
            it = np.flatnonzero(mask)
            return round((t[it[0]] - base) * 1e9, 2) if it.size else "unreached"

        rows.append(
            [
                n,
                r,
                v,
                max(g),
                ns(g >= 10, 1.001e-6),
                ns((t >= 5.003e-6) & (g <= 3), 5.003e-6),
                g[-1],
                max(i),
                -min(j),
            ]
        )
        if n == 12 and r == 22 and v == 12:
            trace(
                "gate_trace",
                arr,
                ["Vg_V", "Ih_A", "Il_A", "in_V"],
                np.arange(0, 9e-6, 5e-9),
            )
    out("driver", rows)
    print(rows[0], len(rows) - 1)


def aux():
    cmd("unset ngbehavior")
    rows = [
        [
            "diode",
            "Rpack_mohm",
            "Cmain_uF",
            "Cdamp_uF",
            "Rdamp_mohm",
            "Vaux0",
            "Vbus_min",
            "Vaux_min",
            "Vaux_max",
            "IAUX_min",
            "IAUX_max",
            "V_end",
            "t_below_36_us",
        ]
    ]
    samples = []
    for reverse, rp in [(False, 20), (False, 60), (True, 20), (True, 60)]:
        for cap, dc, dr in [
            (470, 0, 0),
            (470, 1500, 100),
            (2200, 0, 0),
            (2200, 4700, 47),
        ]:
            damping = f"Rd out capd {dr}m\nCd capd 0 {dc}u" if dc else ""
            key = f"aux{rp}_{cap}_{dc}" + ("_diode" if reverse else "")
            link = (
                "Dblock bus sep dblk\n.model dblk D(Is=10n n=1 Rs=2m)\nRw sep in 15m"
                if reverse
                else "Rw bus in 15m"
            )
            a = run(
                key,
                f"""AUX DM filter, regularized constant power, forced current event
V1 bat 0 44.8
Rb bat p {rp}m
Lb p bus 1u
Rbus bus b 20m
Cbus b 0 220u
Im bus 0 PWL(0 120 1m 120 1.01m 350 1.31m 350 1.33m 0 4m 0)
{link}
Lf in out 4.7u
Re out c 10m
Cf c 0 {cap}u
{damping}
Baux out 0 I=900/max(V(out),20)
.options method=gear reltol=0.00002
.tran 0.25u 4m 0 0.25u""",
                ["v(bus)", "v(out)", "i(lf)", "i(lb)"],
                0.004,
            )
            t, b, v, i, ib = a
            rows.append(
                [
                    int(reverse),
                    rp,
                    cap,
                    dc,
                    dr,
                    v[0],
                    min(b),
                    min(v),
                    max(v),
                    min(i),
                    max(i),
                    v[-1],
                    np.sum(np.diff(t) * (v[1:] < 36)) * 1e6,
                ]
            )
            if rp == 60 or (rp == 20 and dc == 0):
                samples.append((key, a))
    out("filter", rows)
    st = np.arange(0.00095, 0.00251, 1e-6)
    out(
        "filter_trace",
        [
            ["t_s", "bus20_470_V", *[k for k, a in samples]],
            *zip(
                st,
                np.interp(st, samples[0][1][0], samples[0][1][1]),
                *[np.interp(st, a[0], a[2]) for k, a in samples],
            ),
        ],
    )
    print(rows[0], len(rows) - 1)


def eta():
    cmd("unset ngbehavior")
    rows = [
        [
            "L_uH",
            "Iset_A",
            "D",
            "IL_mean",
            "IL_min",
            "IL_max",
            "IL_RMS",
            "upper_out_A",
            "lower_in_A",
            "eff",
            "Vdiff_IC_min_mV",
            "Vdiff_IC_max_mV",
            "Vdiff_IC_mean_mV",
        ]
    ]
    # One quadrant, forced drive synchronous half bridge. No ETA control model.
    for L, I in [(1, 0.5), (1, 1), (1, 2), (2, 2)]:
        duty = (3.20 + I * 0.09) / 6.7
        a = run(
            f"bal{L}_{int(10 * I)}",
            f"""2S ideal forced synchronous buck transfer, no ETA IC model
Vtop high mid 3.5
Vbot mid 0 3.2
Rp high p 10m
Rn 0 n 10m
Rm mid m 10m
Ct p m 1u
Cb m n 1u
Vh h 0 PULSE(0 1 0 1n 1n {duty * 1000 - 1}n 1u)
Bl l 0 V=1-V(h)
Sh p sw h 0 ideal
Sl n sw l 0 ideal
.model ideal sw ron=0.05 roff=1G vt=0.5
L1 sw x {L}u
Rl x m 25m
.options method=gear reltol=0.00005
.tran 2n 250u 0 2n""",
            ["i(l1)", "i(vtop)", "i(vbot)", "v(p)", "v(m)", "v(n)"],
            0.00025,
        )
        st = np.linspace(0.00023, 0.00025, 20001)
        i, up, lo, p, m, n = [np.interp(st, a[0], v)[:-1] for v in a[1:]]
        diff = (p + n - 2 * m) * 1000
        rows.append(
            [
                L,
                I,
                duty,
                i.mean(),
                i.min(),
                i.max(),
                np.mean(i**2) ** 0.5,
                -up.mean(),
                lo.mean(),
                3.2 * lo.mean() / (-3.5 * up.mean()),
                min(diff),
                max(diff),
                diff.mean(),
            ]
        )
    out("transfer", rows)
    print(rows)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    root = os.getcwd()
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        try:
            cmd("version")
            for mod in ["analog", "xtradev"]:
                short = c.create_unicode_buffer(512)
                assert c.windll.kernel32.GetShortPathNameW(
                    str(K.parent / "lib" / "ngspice" / (mod + ".cm")), short, 512
                )
                cmd("codemodel " + Path(short.value).as_posix())
            for f in (aux, eta, driver):
                if not (set(sys.argv[1:]) - {"fine"}) or f.__name__ in sys.argv:
                    f()
        finally:
            os.chdir(root)
            (D / "ngspice.log").write_text("\n".join(log), encoding="utf-8")
