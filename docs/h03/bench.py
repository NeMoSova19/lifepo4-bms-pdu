"""Future scope export processing. Times in seconds, voltages in V. No hardware I/O."""

import argparse
import csv
import itertools
import math
from pathlib import Path


def crossings(t, y, level, rising):
    out = []
    for j in range(1, len(t)):
        a, b = y[j - 1 : j + 1]
        if a < level <= b if rising else a > level >= b:
            out.append(t[j - 1] + (t[j] - t[j - 1]) * (level - a) / (b - a))
    return out


def interpolate(t, y, when):
    for j in range(1, len(t)):
        if t[j - 1] <= when <= t[j]:
            u = (when - t[j - 1]) / (t[j] - t[j - 1])
            return y[j - 1] + u * (y[j] - y[j - 1])
    raise ValueError("outside capture")


def analyze(test, rows):
    cols = ["time_s", "event_V"] + (
        ["p_V", "n_V"] if test == "T07" else ["drive_V", "gate_V"]
    )
    t, e, a, b = ([float(r[k]) for r in rows] for k in cols)
    if (
        len(t) < 5
        or not all(math.isfinite(x) for v in (t, e, a, b) for x in v)
        or any(x >= y for x, y in itertools.pairwise(t))
    ):
        raise ValueError("insufficient or invalid samples")
    out = {"dt_max_s": max(y - x for x, y in itertools.pairwise(t))}
    if e[0] <= 1.65:
        raise ValueError("missing baseline")
    down = crossings(t, e, 1.65, False)
    if len(down) != 1:
        raise ValueError("expected one event, check missing trip or chatter")
    edge = down[0]
    out["event_s"] = edge
    if test == "T07":
        up = crossings(t, e, 1.65, True)
        if len(up) != 1 or up[0] <= edge:
            raise ValueError("missing return or chatter")
        for label, when in (("trip", edge), ("return", up[0])):
            p, n = (interpolate(t, v, when) for v in (a, b))
            out[label + "_p_V"] = p
            out[label + "_delta_V"] = n - p
        out["apparent_band_V"] = abs(out["trip_delta_V"] - out["return_delta_V"])
    else:
        for name, v, level in (("drive", a, 1.65), ("gate", b, 3.0)):
            hits = crossings(t, v, level, False)
            if (
                v[0] <= level
                or len(hits) != 1
                or hits[0] < edge
                or crossings(t, v, level, True)
                or v[-1] >= level
            ):
                raise ValueError(name + ": missing fall, early fall or restart")
            out[name + "_delay_s"] = hits[0] - edge
        if out["gate_delay_s"] < out["drive_delay_s"]:
            raise ValueError("inconsistent time order")
        out["hold_observed_s"] = t[-1] - edge - out["gate_delay_s"]
    return out


def selftest():
    rows = [
        {
            "time_s": i * 1e-6,
            "event_V": e,
            "drive_V": a,
            "gate_V": b,
            "p_V": 0.005,
            "n_V": n,
        }
        for i, (e, a, b, n) in enumerate(
            [
                (3.3, 3.3, 12, 0.01),
                (3.3, 3.3, 12, 0.02),
                (0, 3.3, 12, 0.04),
                (0, 0, 6, 0.03),
                (3.3, 0, 0, 0.01),
                (3.3, 0, 0, 0.01),
            ]
        )
    ]
    assert math.isclose(analyze("T07", rows)["trip_delta_V"], 0.025)
    for k in ["T09", "T11"]:
        assert math.isclose(analyze(k, rows)["gate_delay_s"], 2e-6)
        for change in (
            {"gate_V": 12},
            {"drive_V": 3.3},
            {"time_s": 0},
            {"event_V": float("nan")},
            {"event_V": 0},
        ):
            try:
                analyze(k, [*rows[:-1], {**rows[-1], **change}])
            except ValueError:
                continue
            raise AssertionError(change)
    print("PASS synthetic scope records and 10 negative cases")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    p = argparse.ArgumentParser()
    p.add_argument("test", choices=["T07", "T09", "T11", "selftest"])
    p.add_argument("csv", type=Path, nargs="?")
    args = p.parse_args()
    if args.test == "selftest":
        selftest()
    else:
        if not args.csv:
            p.error("provide a calibrated CSV")
        with args.csv.open(encoding="utf-8-sig") as src:
            print(analyze(args.test, list(csv.DictReader(src))))
