from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

H = Path(__file__).resolve().parents[1]


def data(f):
    return np.genfromtxt(H / f, names=True, delimiter=",", encoding="utf-8-sig")


ink = "#172c43"
green = "#00776f"
rust = "#b14820"
blue = "#375cad"
gray = "#62758a"
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.bottom": False,
        "axes.spines.left": False,
        "text.color": ink,
        "axes.labelcolor": ink,
        "xtick.color": gray,
        "ytick.color": gray,
        "font.size": 10,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlepad": 14,
        "axes.titlesize": 13,
        "legend.frameon": False,
    }
)
fig, ax = plt.subplots(2, 2, figsize=(13.5, 8.6), dpi=132)
fig.subplots_adjust(
    top=0.84, left=0.08, right=0.96, bottom=0.115, wspace=0.27, hspace=0.56
)
fig.text(
    0.08,
    0.942,
    "LiFePO4     /     BMS × PDU                                      H01     •     12 декабря 2026",
    fontsize=11,
    color=green,
    fontweight="bold",
)
fig.text(
    0.08, 0.888, "Четыре ограничения силового тракта", fontsize=22, fontweight="bold"
)
for a in ax.flat:
    a.grid(axis="y", color="#dce2e9")
    a.set_axisbelow(True)
    a.tick_params(length=0, pad=7)
a = ax[0, 0]
d = data("spice/filter_trace.csv")
t = (d["t_s"] - 0.001) * 1000
a.axvspan(0, 0.33, color="#eceff5")
for i, c, l in [
    ("aux60_470_0", rust, "470 мкФ"),
    ("aux60_2200_4700", blue, "2,2 мФ + RC"),
    ("aux60_2200_4700_diode", green, "2,2 мФ + RC + диод"),
]:
    a.plot(t, d[i], color=c, label=l, lw=2)
a.set(
    xlim=(-0.05, 1.35),
    ylim=(12, 51),
    ylabel="Напряжение AUX, В",
    xlabel="Время от начала возмущения, мс",
)
a.set_title("01    Просадка AUX при R батареи 60 мОм")
a.legend(loc="lower right", fontsize=9)
a = ax[0, 1]
d = data("spice/gate_trace.csv")
a.plot(d["t_s"] * 1e6, d["Vg_V"], color=green, lw=2.2)
a.plot(d["t_s"] * 1e6, d["in_V"], color=gray, lw=1.5, ls="--")
a.axhline(10, color=rust, linestyle=":")
a.text(6.6, 10.4, "10 В", color=rust)
a.text(2.4, 8.3, "V затвора", color=green)
a.text(2.5, 3.8, "Вход", color=gray)
a.set(xlim=(0, 8), ylim=(-0.4, 13.3), ylabel="Напряжение, В", xlabel="Время, мкс")
a.set_title("02    Драйвер SBD, 12 × 13,9 нФ и 22 Ом на ключ")
a = ax[1, 0]
d = data("results/power.csv")
for i, c, l in [
    (6, rust, "A · 6+6"),
    (8, blue, "A · 8+8"),
    (10, green, "A · 10+10"),
    (0, gray, "B · без общей пары"),
]:
    q = d[
        (d["M_A"] == 150)
        & (d["Nmotor"] == 6)
        & (d["Rhot_mohm"] == 4)
        & (d["shunt_uohm"] == 250)
        & (d["Ncommon"] == i)
    ]
    a.plot(q["A_A"], q["Psum_W"], color=c, marker="o", label=l, lw=2)
a.set_title("03    Потери при MOTOR 150 А и R ключа 4 мОм")
a.set(xlabel="Ток AUX, А", ylabel="Оценка потерь, Вт", ylim=(35, 151))
a.legend(fontsize=9, loc="upper left", ncol=2)
a = ax[1, 1]
c = np.linspace(0, 20, 100)
for dv, color in [(3.65, blue), (0.5, rust)]:
    a.plot(
        c,
        22 * c * 0.001 * np.log(73 / dv),
        color=color,
        lw=2.2,
        label=("95 %" if dv > 1 else "Остаток 0,5 В"),
    )
a.axhline(2, color=gray, ls="--")
a.text(1, 2.06, "2 с · предел TE при условиях паспорта", fontsize=9, color=gray)
a.set_title("04    Предзаряд при 73 В и 22 Ом без нагрузки")
a.set(xlim=(0, 20.2), ylim=(0, 2.38), ylabel="Время, с", xlabel="Ёмкость инвертора, мФ")
a.legend(loc="lower right", fontsize=9)
fig.text(
    0.08,
    0.026,
    "01–02   ngspice 46     /     03–04   расчётные сценарии      •      Параметры и ограничения приведены в MODELS.md. Физических испытаний не было.",
    fontsize=10,
    color=gray,
)
fig.savefig(H / "results/overview.png", facecolor="white")
