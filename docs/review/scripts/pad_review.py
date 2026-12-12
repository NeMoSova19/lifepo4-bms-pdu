"""Read the audit export only. Copper envelopes ignore corner rounding, mask and finished tolerances."""

import csv
import itertools
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

H = Path(__file__).resolve().parents[1]
A = H / "audit"
project = H.parents[1] / "BMS/BMS.kicad_pro"
if project.exists():
    j = json.loads(project.read_text(encoding="utf-8-sig"))
    print(
        "netclasses and minimum",
        [(x["name"], x["clearance"]) for x in j["net_settings"]["classes"]],
        j["board"]["design_settings"]["rules"]["min_clearance"],
    )
rows = list(csv.DictReader((A / "pins-pads.csv").open(encoding="utf-8-sig")))
fig, axes = plt.subplots(1, 2, figsize=(14, 7), dpi=120)
fig.subplots_adjust(left=0.04, right=0.96, top=0.82, bottom=0.12, wspace=0.16)
fig.text(
    0.04,
    0.93,
    "H01    /    Площадки со стороны компонентов",
    color="#162f46",
    fontsize=21,
    weight="bold",
)
fig.text(
    0.04,
    0.88,
    "Габариты меди по файлам библиотек KiCad. Масштаб для каждого корпуса свой. Вывод 1 выделен цветом.",
    fontsize=12,
    color="#40637a",
)
output = [["symbol", "pin_A", "name_A", "pin_B", "name_B", "envelope_gap_mm"]]
for ix, (dev, ax) in enumerate(zip(["PAC25140", "ETA3000D2I"], axes)):
    s = [x for x in rows if x["device"] == dev]
    a = []
    d = (5, 1)[ix]
    ext = (6.1, 1.64)[ix]
    ax.set_xlim(-ext, ext)
    ax.set_ylim(ext, -ext)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(
        dev + "     /     " + ("10 × 10 мм", "2 × 2 мм")[ix],
        fontsize=14,
        color="#162f46",
        weight="bold",
    )
    ax.add_patch(
        Rectangle((-d, -d), 2 * d, 2 * d, edgecolor="#597386", fill=False, ls="--")
    )
    for row in s:
        n = int(row["no"])
        v = [float(row[k]) for k in ("X", "Y", "W", "H")]
        x, y, w, h = v
        assert n == int(row["pad"]) and row["label"] == row["expected"]
        a.append((n, row["label"], *v))
        color = "#b74518" if n == 1 else "#00756e" if n != len(s) else "#dcf1ef"
        ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, facecolor=color))
        if n == len(s):
            ax.text(
                0,
                0,
                str(n) + "  EP\n" + ("VSS", "BATN")[ix],
                ha="center",
                va="center",
                weight="bold",
                color="#10665e",
                fontsize=13,
            )
        elif ix:
            ax.text(
                x,
                y,
                f"{n}  " + row["label"],
                ha="center",
                va="center",
                color="white",
                weight="bold",
                fontsize=11,
            )
        else:
            ax.text(
                x * 1.14 if abs(x) > abs(y) else x,
                y * 1.14 if abs(x) < abs(y) else y,
                str(n),
                ha="center",
                va="center",
                color="#162f46",
                fontsize=9,
            )
            if n in range(36, 51):
                ax.text(
                    4.32,
                    y,
                    row["label"],
                    ha="right",
                    va="center",
                    color="#162f46",
                    fontsize=8,
                )
    for (n, t, x, y, w, h), (m, q, X, Y, W, Hh) in itertools.combinations(a, 2):
        gap = math.hypot(
            max(abs(x - X) - (w + W) / 2, 0), max(abs(y - Y) - (h + Hh) / 2, 0)
        )
        assert gap > 0
        output.append([dev, n, t, m, q, round(gap, 6)])
    print(dev, len(a), min(r[-1] for r in output[1:] if r[0] == dev))
fig.text(
    0.04,
    0.05,
    "Рамка соответствует номинальному корпусу. Проверка нумерации и зазоров без маски и пасты. Для экспертной сверки.",
    fontsize=11,
    color="#40637a",
)
fig.savefig(A / "pads.png")
with (A / "gaps.csv").open("w", encoding="utf-8-sig", newline="") as f:
    csv.writer(f).writerows(output)
