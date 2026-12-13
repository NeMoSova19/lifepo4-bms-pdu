"""Generate the connected H04 study in a new directory. No dependency on installed symbol libraries."""

import csv
import sys
import uuid
from collections import Counter, defaultdict
from pathlib import Path

G = "VSS"
V = "L3"
IO = "VCCIO"
B = "BAT_POS"
S = "SVC12"
P = "RET_PACK"
BUS = "PROTECTED"
NC = "-"
library = {}
pages = {}
links = defaultdict(set)
refs = set()
inventory = []
ids = Counter()
PAGE = ""
N = 0


def uuid_for(name):
    return str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://github.com/NeMoSova19/lifepo4-bms-pdu/H04/" + name,
        )
    )


def uid():
    global N
    N += 1
    return uuid_for(PAGE + "/" + str(N))


def sheet(key, title, description, cols=7):
    global PAGE, N
    if title[:2].isdigit():
        title = title[5:]
    PAGE = key
    N = 0
    pages[key] = {"title": title, "note": description, "parts": [], "cols": cols}


def symbol(key, pins, left=None):
    if isinstance(pins, str):
        pins = pins.split()
    left = left if left is not None else (len(pins) + 1) // 2
    pts = {}
    for side, group, offset in [(-1, pins[:left], 1), (1, pins[left:], left + 1)]:
        for i, pin in enumerate(group):
            if pin != "_":
                pts[offset + i] = (pin, side, (len(group) - 1) * 2 - 4 * i)
    width = 4 if key in ("R", "C", "L", "F", "TVS", "D", "NTC") else 10
    height = max(abs(q[2]) for q in pts.values()) + 2
    a = (width, height, pts)
    if key in library:
        assert library[key] == a, key
    library[key] = a


def item(
    prefix, key, val, pins, nets, group="BASE", state="study", left=None, ref=None
):
    symbol(key, pins, left)
    if isinstance(nets, str):
        nets = nets.split()
    nets = {i: n for i, n in enumerate(nets, 1) if n != "_"}
    assert set(nets) == set(library[key][2]), (key, val, nets)
    for n in nets.values():
        if n != NC:
            links[n].add(PAGE)
    ids[prefix] += 1
    ref = ref or prefix + str(ids[prefix] + 100)
    assert ref not in refs, ref
    refs.add(ref)
    p = {
        "ref": ref,
        "key": key,
        "value": val,
        "nets": nets,
        "page": PAGE,
        "group": group,
        "status": state,
    }
    inventory.append(p)
    pages[PAGE]["parts"].append(p)
    return ref


def r(a, b, val="10k", g="BASE", state="study"):
    item("R", "R", val, "~ ~", [a, b], g, state)


def c(a, b=G, val="100n", g="BASE"):
    item("C", "C", val, "~ ~", [a, b], g)


def sense(a, b, name, value):
    item(
        "R",
        "Shunt4",
        value,
        "I+ K+ K- I-",
        [a, name + "P", name + "N", b],
        "BASE",
        "terminal_map_open",
    )


def connector(name, nets, g="BASE", pin=None):
    if isinstance(nets, str):
        nets = nets.split()
    item(
        "J",
        "Header" + str(len(nets)),
        name,
        ["P" + str(i + 1) for i in range(len(nets))],
        nets,
        g,
        "fixture" if g == "LAB" else "connector_open",
        ref=pin,
    )


def ic(k, val, pins, nets, g="BASE", state="study", left=None):
    return item("U", k, val, pins, nets, g, state, left)


def divider(a, b, out, top, bot, g="BASE"):
    r(a, out, top, g)
    r(out, b, bot, g)


def cmp(out, plus, minus, v=V, gnd=G, group="BASE"):
    ic("TLV3201", "TLV3201 DBV", "OUT V- IN+ IN- V+", [out, gnd, plus, minus, v], group)
    c(v, gnd, "100n", group)


def logic(out, *terms, kind="AND", g="BASE"):
    assert len(terms) >= 1
    if len(terms) == 1:
        ic("NOT", "SN74LVC1G04 DBV", "NC A GND Y VCC", [NC, terms[0], G, out, V], g)
    else:
        left = list(terms)
        stage = 0
        while len(left) > 1:
            stage += 1
            count = 3 if kind == "AND" and len(left) >= 3 else 2
            y = out if len(left) == count else out + "_" + str(stage)
            if count == 3:
                ic(
                    "AND3",
                    "SN74LVC1G11 DBV",
                    "A GND B Y VCC C",
                    [left[0], G, left[1], y, V, left[2]],
                    g,
                )
            else:
                val = "SN74LVC1G08 DBV" if kind == "AND" else "SN74LVC1G32 DBV"
                ic(kind, val, "A B GND Y VCC", [left[0], left[1], G, y, V], g)
            left = [y] + left[count:]
            c(V, G, "100n", g)
        return
    c(V, G, "100n", g)


def latch(clock, d, clear, out, inv=NC, group="BASE"):
    ic(
        "Latch",
        "SN74LVC1G74 DCU",
        "CLK D /Q GND Q /CLR /PRE VCC",
        [clock, d, inv, G, out, clear, V, V],
        group,
    )
    c(V, G, "100n", group)


def switch(gate, drain, g="BASE"):
    item("Q", "Nmos", "AO3400A", "G S D", [gate, G, drain], g)
    r(gate, G, "100k", g)


def monitor(out, a, b, ra, rb, rc, v=V, gnd=G, group="BASE"):
    # Two independent thresholds: INA+ below 400mV and INB- above 400mV force low.
    top = out + "_U"
    bottom = out + "_O"
    r(a, top, ra, group)
    r(top, bottom, rb, group)
    r(bottom, b, rc, group)
    ic(
        "Window",
        "TPS3700-Q1 DDC",
        "OA GND INA+ INB- VDD OB",
        [out, gnd, top, bottom, v, out],
        group,
    )
    r(v, out, "10k", group)
    c(v, gnd, "100n", group)


def pol(out, src, ret, group):
    ic("LDO", "TPS7A2433 DBV", "IN GND EN NC OUT", [src, ret, src, NC, out], group)
    c(src, ret, "1u", group)
    c(out, ret, "2u2", group)


def isolate(x, y, src, ret, dest=V, group="BASE"):
    ic(
        "ISO7710",
        "ISO7710F D",
        "VI IN VI G1 G2 OUT NC VO",
        [src, x, src, ret, G, y, NC, dest],
        group,
    )
    r(y, G, "47k", group)
    c(src, ret, "100n", group)
    c(dest, G, "100n", group)


def bias(domain, ret, g="BASE", five=False):
    ic(
        "TMR1",
        "TMR 1-1211" if five else "TMR 1-1212",
        "-VIN +VIN _ +OUT _ -OUT",
        [G, S, "_", domain, "_", ret],
        g,
    )
    c(S, G, "2u2", g)
    c(domain, ret, "4u7", g)


# The study symbols deliberately omit footprints. Visible numbers are package pins except
# terminal contracts and explicitly named test connectors. Every terminal is exported.
def mm(n):
    return str(round(n * 1.27, 4))


def xy(x, y):
    return mm(x) + " " + mm(y)


def fx(sz=1.3, just="", hide=False):
    return (
        f"(effects (font (size {sz} {sz})) "
        + ("(justify " + just + ")" if just else "")
        + (" hide" if hide else "")
        + ")"
    )


def prop(k, v, x, y, hidden=False):
    return f'(property "{k}" "{v}" (at {xy(x, y)} 0) {fx(1.24, "", hidden)})'


def rect(x, y, a, b):
    return f"(rectangle (start {xy(x, y)}) (end {xy(a, b)}) (stroke (width 0.254) (type default)) (fill (type background)))"


def line(*pts):
    return (
        "(polyline (pts "
        + " ".join("(xy " + xy(*p) + ")" for p in pts)
        + ") (stroke (width 0.254) (type default)) (fill (type none)))"
    )


pin_roles = {}


def definition(k, domain=""):
    w, h, pts = library[k]
    graphic = rect(-w, h, w, -h)
    if w == 4:
        graphic = rect(-4, 1, 4, -1)
        if k == "C":
            graphic = (
                line((-4, 0), (-0.5, 0))
                + line((0.5, 0), (4, 0))
                + line((-0.5, -1.7), (-0.5, 1.7))
                + line((0.5, -1.7), (0.5, 1.7))
            )
        if k == "F":
            graphic += line((-4, 0), (4, 0))
        if k == "L":
            graphic = line(
                (-4, 0),
                (-3, 1),
                (-2, 0),
                (-1, 1),
                (0, 0),
                (1, 1),
                (2, 0),
                (3, 1),
                (4, 0),
            )
        if k == "D":
            graphic = (
                line((-4, 0), (4, 0))
                + line((-2, 2), (-2, -2))
                + line((-2, 0), (2, 2), (2, -2), (-2, 0))
            )
        if k == "NTC":
            graphic += line((-3, -2), (3, 2))
        if k == "TVS":
            graphic = (
                line((-4, 0), (4, 0))
                + line((0, 0), (2, 2), (2, -2), (0, 0), (-2, 2), (-2, -2), (0, 0))
                + line((0, -2), (0, 2))
            )
    names = "(pin_numbers hide)" if w == 4 else ""
    body = names + " (pin_names (offset 1.016)) (in_bom yes) (on_board no)\n"
    body += (
        prop("Reference", "U", 0, h + 4)
        + prop("Value", k, 0, h + 2)
        + prop("Footprint", "", 0, 0, True)
        + prop("Datasheet", "", 0, 0, True)
    )
    pins = []
    for num, (name, side, y) in pts.items():
        role = "passive"
        if k in (
            "AND",
            "AND3",
            "OR",
            "NOT",
            "Schmitt",
            "Latch",
            "TLV3201",
            "INA296",
            "ISO7710",
            "ISO7730",
            "UCC5350",
        ):
            if name in ("Y", "Q", "/Q", "OUT", "OUTH", "OUTL", "OA", "OB", "OC"):
                role = "output"
            if name in (
                "A",
                "B",
                "C",
                "CLK",
                "D",
                "/CLR",
                "/PRE",
                "IN",
                "IN+",
                "IN-",
                "INA",
                "INB",
                "INC",
                "EN2",
            ):
                role = "input"
        role = pin_roles.get((k, num), role)
        pins.append(
            f'(pin {role} line (at {xy(side * (w + 3), y)} {0 if side == -1 else 180}) (length 3.81) (name "{name}" {fx(1.03)}) (number "{num}" {fx(0.92)}))'
        )
    return (
        f'(symbol "{domain}{k}" {body}\n(symbol "{k}_0_1" {graphic})\n(symbol "{k}_1_1" '
        + " ".join(pins)
        + "))"
    )


def note(x, y, t, size=1.5):
    return f'(text "{t}" (exclude_from_sim no) (at {xy(x, y)} 0) {fx(size, "left bottom")} (uuid {uid()}))'


def wire(x, y, a, b):
    return f"(wire (pts (xy {xy(x, y)}) (xy {xy(a, b)})) (stroke (width 0) (type default)) (uuid {uid()}))"


def label(x, y, n, side, k="label"):
    shape = " (shape bidirectional)" if k == "hierarchical_label" else ""
    return f'({k} "{n}"{shape} (at {xy(x, y)} {180 if side < 0 else 0}) {fx(1.18, "right bottom" if side < 0 else "left bottom")} (uuid {uid()}))'


def put(p, x, y):
    k, ref = p["key"], p["ref"]
    w, h, pts = library[k]
    items = []
    pins = []
    for num, (name, side, dy) in pts.items():
        n = p["nets"][num]
        pins.append(f'(pin "{num}" (uuid "{uid()}"))')
        a, b = x + side * (w + 3), y - dy
        if n == NC:
            items.append(f"(no_connect (at {xy(a, b)}) (uuid {uid()}))")
        else:
            end = a + side * 3
            items += [wire(a, b, end, b), label(end, b, n, side)]
    props = (
        prop("Reference", ref, x, y - h - 4)
        + prop("Value", p["value"], x, y - h - 2)
        + prop("Footprint", "", x, y, True)
        + prop("Datasheet", "", x, y, True)
        + prop("Variant", p["group"], x, y, True)
    )
    items.append(
        f'(symbol (lib_id "H04:{k}") (at {xy(x, y)} 0) (unit 1) (exclude_from_sim yes) (in_bom yes) (on_board no) (dnp no) (uuid {uid()})\n{props}\n'
        + " ".join(pins)
        + f'\n(instances (project "H04" (path "/{uuid_for("root")}/{uuid_for("block" + PAGE)}" (reference "{ref}") (unit 1)))))'
    )
    return items


def output(folder, name, page, title, items, keys, paper):
    design = (
        f'(kicad_sch (version 20231120) (generator eeschema) (uuid {uuid_for("root" if name == "H04" else "leaf" + name)}) (paper "{paper}") (title_block (title "H04 / {title}") (date "2026-12-13") (rev "Concept 1") (company "NeMoSova19"))\n(lib_symbols '
        + "\n".join(definition(k, "H04:") for k in sorted(keys))
        + ")\n"
        + "\n".join(items)
        + "\n"
    )
    if name == "H04":
        design += '(sheet_instances (path "/" (page "1")))\n'
    (folder / (name + ".kicad_sch")).write_text(
        design + ")\n", encoding="utf-8", newline="\n"
    )


def export(folder):
    global PAGE, N
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "H04.kicad_pro").write_text(
        '{"meta":{"filename":"H04.kicad_pro","version":1}}\n', newline="\n"
    )
    (folder / "H04.kicad_sym").write_text(
        "(kicad_symbol_lib (version 20231120) (generator kicad_symbol_editor)\n"
        + "\n".join(definition(k) for k in library)
        + ")\n",
        encoding="utf-8",
        newline="\n",
    )
    (folder / "sym-lib-table").write_text(
        '(sym_lib_table (version 7)\n  (lib (name "H04")(type "KiCad")(uri "'
        + "$"
        + '{KIPRJMOD}/H04.kicad_sym")(options "")(descr "Original H04 study symbols"))\n)\n',
        newline="\n",
    )
    root = []
    yy = [36] * 4
    for i, (PAGE, info) in enumerate(pages.items(), 2):
        N = 0
        ports = sorted(n for n, uses in links.items() if PAGE in uses and len(uses) > 1)
        # Signal pairs at the root are connected by actual labelled wires.
        col = min(range(4), key=yy.__getitem__)
        x = 51 + 226 * col
        y = yy[col]
        rows = (len(ports) + 1) // 2
        height = max(24, rows * 4 + 10)
        yy[col] += height + (17 if len(pages) > 23 else 19)
        t = info["title"]
        block = f"(sheet (at {xy(x, y)}) (size {xy(122, height)}) (stroke (width 0.254) (type default)) (fill (color 0 0 0 0.0000)) (uuid {uuid_for('block' + PAGE)})\n"
        block += f'(property "Sheetname" "{i:02}  {t}" (at {xy(x, y - 2)} 0) {fx(1.9, "left bottom")})\n'
        block += f'(property "Sheetfile" "{PAGE}.kicad_sch" (at {xy(x, y + height + 1)} 0) {fx(1.35, "left top")})\n'
        for j, n in enumerate(ports):
            side = -1 if j < rows else 1
            a = x if side < 0 else x + 122
            b = y + 6 + 4 * (j % rows)
            block += f'(pin "{n}" bidirectional (at {xy(a, b)} {180 if side < 0 else 0}) {fx(1.24, "left" if side < 0 else "right")} (uuid {uid()}))\n'
            root.extend([wire(a, b, a + side * 5, b), label(a + side * 5, b, n, side)])
        root.append(
            block
            + f'(instances (project "H04" (path "/{uuid_for("root")}" (page "{i}")))))'
        )
        items = [
            note(14, 15, f"H04    /    {i:02}     {t}", 2.9),
            note(14, 22, info["note"], 1.6),
        ]
        cols = 9 if PAGE in ("arbiter", "release") else info["cols"]
        start = 35
        for j, n in enumerate(ports):
            a = 36 + 62 * (j % 7)
            b = start + 6 * (j // 7)
            items.extend(
                [
                    label(a, b, n, -1, "hierarchical_label"),
                    wire(a, b, a + 6, b),
                    label(a + 6, b, n, 1),
                ]
            )
        y = start + 6 * ((len(ports) + 6) // 7) + 12
        parts = (
            sorted(info["parts"], key=lambda p: -library[p["key"]][1])
            if PAGE
            in (
                "common",
                "path_M",
                "path_A",
                "path_C",
                "path_P",
                "release",
                "eta_1",
                "eta_2",
                "eta_3",
            )
            else info["parts"]
        )
        for j in range(0, len(parts), cols):
            row = parts[j : j + cols]
            mh = max(library[p["key"]][1] for p in row)
            y += mh
            for z, p in enumerate(row):
                items.extend(put(p, 42 + z * 64, y))
            y += mh + 13
        items.append(
            note(
                14,
                y + 3,
                "RESEARCH  /  electrical interfaces only  /  no board release  /  see open items in H04",
                1.35,
            )
        )
        print(PAGE, len(parts), len(ports), y)
        assert y < 430
        output(
            folder,
            PAGE,
            i,
            t,
            items,
            {p["key"] for p in parts},
            "A2" if y < 280 and cols <= 7 else "A1",
        )
    root.extend(
        [
            note(
                16,
                16,
                "BMS / PDU     H04     ·     10–20S2P     /     linked candidate",
                3.9,
            ),
            note(
                16,
                23,
                "Connections by net name.  VSS = cell negative.  RET_PACK = return beyond the shunt.  L3 and VCCIO are separate.  Open interfaces in the project notes.",
                1.8,
            ),
        ]
    )
    for index, (title, lines) in enumerate(
        [
            (
                "01    POWER AND RETURN",
                [
                    "BAT_POS  >  Fbat  >  FUSED  >  RH  >  TOP",
                    "TOP  >  BC  >  COMMON  >  BD  >  PROTECTED",
                    "PROTECTED  >  M or PRE  >  M_OUT",
                    "PROTECTED  >  A_OUT     /     C_OUT  >  PROTECTED",
                    "M_NEG   A_NEG   C_NEG   >   RET_PACK   >   RK   >   VSS",
                    "SVC12 comes from FUSED. VP comes from COMMON.",
                ],
            ),
            (
                "02    ASYNCHRONOUS VETO",
                [
                    "RK  >  PF / NF  >  FAST_OK    +    REF_OK",
                    "RH  >  HI_I  >  HI_D_OK    +    HI_C_OK",
                    "Native CHG / DSG  >  CH_ALLOW    +    DS_ALLOW",
                    "LOOP_OK  +  rail windows  >  PWR_OK",
                    "TRIP_N resets NO_TRIP and SESSION.",
                    "RESET_OK loss resets SESSION independently.",
                ],
            ),
            (
                "03    ADMISSION ORDER",
                [
                    "New CLEAR while free, quiet and OFF after trip.",
                    "Reconfirm SESSION on new CLEAR after MCU reset.",
                    "Check host supply, fresh SYS_READY and coolant.",
                    "ARM then PRE_REQ with discharged motor bus.",
                    "M_REQ edge during PRE_REQ after ratio proof.",
                    "PLUG vetoes traction. C requires OFF_M and AUX proof.",
                ],
            ),
            (
                "04    HOLD POINTS",
                [
                    "Open RESET PROOF input deliberately inhibits start.",
                    "Check every terminal against its package before layout.",
                    "No transient approval for TVS, RC or parallel arrays.",
                    "ID8 and 19 balance triples follow the external loom.",
                    "No board, no manufacturing or energized test release.",
                    "See docs/h04 for models, limits and evidence.",
                ],
            ),
        ]
    ):
        x = 24 + 226 * index
        y = max(yy) + 24
        root.append(note(x, y, title, 3.0))
        for z, txt in enumerate(lines, 1):
            root.append(note(x, y + z * 11, txt, 2.1))
    print("root", yy)
    assert max(yy) < 510
    output(folder, "H04", 1, "Candidate architecture", root, set(), "A0")
    with (folder / "parts.csv").open("w", encoding="utf-8", newline="") as s:
        w = csv.writer(s, lineterminator="\n")
        w.writerow(
            [
                "reference",
                "sheet",
                "symbol",
                "value",
                "assembly",
                "status",
                "pins_in_order",
            ]
        )
        for p in inventory:
            w.writerow(
                [
                    p["ref"],
                    p["page"],
                    p["key"],
                    p["value"],
                    p["group"],
                    p["status"],
                    " ".join(str(i) + "=" + n for i, n in p["nets"].items()),
                ]
            )
    count = Counter((p["value"], p["key"], p["group"], p["status"]) for p in inventory)
    with (folder / "bom.csv").open("w", encoding="utf-8", newline="") as s:
        w = csv.writer(s, lineterminator="\n")
        w.writerow(
            [
                "value",
                "symbol",
                "assembly",
                "status",
                "qty_full",
                "qty_no_aux",
                "qty_no_can",
                "qty_no_aux_no_can",
                "qty_minimum",
            ]
        )
        for (v, k, g, status), n in sorted(count.items()):
            w.writerow(
                [
                    v,
                    k,
                    g,
                    status,
                    n,
                    n if g != "AUX" else 0,
                    n if g != "CAN" else 0,
                    n if g not in ("AUX", "CAN") else 0,
                    n if g not in ("AUX", "CAN", "DUAL") else 0,
                ]
            )


def platform():
    sheet(
        "pac",
        "01   PAC25140   /   stack and I-O",
        "SOC bus and PB0 / PB1 are internal. IO supply is monitored separately. No power-up authorization by firmware alone.",
    )
    names = [
        "PF1",
        "PF0",
        "VCC33",
        "PG0",
        "PG1",
        "PG2",
        "PG3",
        "PB",
        "AIO0",
        "ISNSN",
        "ISNSP",
    ] + [f"VB{i}" for i in range(21)]
    names += [
        "BAT",
        "CHG",
        "VCP",
        "VIN",
        "DSG",
        "PACK+",
        "BST",
        "DRM",
        "SRC",
        "FUSE",
        "VSYS",
        "REGO",
        "VP",
        "CSM",
        "PD5",
        "PD4",
        "PD3",
        "VSS",
        "PD2",
        "PD1",
        "PD0",
        "PE0",
        "PE1",
        "PE2",
        "PE3",
        "VCC18",
        "PE4",
        "PE5",
        "VCORE",
        "VCCIO",
        "PF7",
        "PF6",
        "PF5",
        "PF4",
        "PF3",
        "PF2",
        "EP",
    ]
    pins = [
        "SWDIO",
        "SWCLK",
        "VCC33",
        "M_REQ",
        "A_REQ",
        "C_REQ",
        "PRE_REQ",
        "PB",
        "AIO0",
        "NA",
        "PA",
    ] + [f"VB{i}" for i in range(21)]
    pins += [
        "BAT_S",
        "CH_RAW",
        "VCP",
        "VIN",
        "DS_RAW",
        "PACK_S",
        "BST",
        "DRM",
        "SRC",
        "FUSE_PIN",
        "VSYS",
        "REGO",
        "VP",
        "CSM",
        "RX",
        "FAULT_N",
        "AV",
        "VSS",
        "CV",
        "MV",
        "TX",
        "SCL",
        "SDA",
        "-",
        "ARM",
        "VCC18",
        "-",
        "-",
        "VCORE",
        "VCCIO",
        "CH_CTX",
        "SYS_READY",
        "TD",
        "TC",
        "BAL_B",
        "BAL_A",
        "VSS",
    ]
    assert len(names) == len(pins) == 69
    ic("PAC25140", "PAC25140-T", names, pins, state="revision_open")
    connector("SWD", "VCCIO SWDIO SWCLK VSS", "LAB")
    connector("PAC_TEST", "PB AIO0 FUSE_PIN VSS", "LAB")
    for n, v in zip(
        ["VCC33", "VCC18", "VCCIO", "VCORE", "VSYS", "VP", "VP"],
        ("4u7", "2u2", "4u7", "4u7", "10u", "10u", "100u"),
        strict=True,
    ):
        c(n, G, v)
    for n in ["M_REQ", "A_REQ", "C_REQ", "PRE_REQ", "ARM", "BAL_A", "BAL_B"]:
        r(n, G, "47k")
    for n in ("TC", "TD"):
        r("VCC33", n, "10k")
        item("RT", "NTC", "103AT-2", "~ ~", [n, G])
        c(n, G, "10n")
    sheet(
        "stack",
        "02   VB0 to VB20",
        "One populated PCB. High unused sense taps follow the harness map. Pin 22 reserved. Check RC, open wires and assembly before use.",
    )
    connector("J_S", [f"V{i}" for i in range(21)] + [NC])
    for i in range(21):
        r(f"V{i}", f"VB{i}", "100R", state="filter_open")
        if i:
            c(f"VB{i}", f"VB{i - 1}", "100n")
    r("V20", "BAT_S", "100R", state="filter_open")
    r(BUS, "PACK_S", "100R", state="filter_open")
    c("BAT_S", G, "10n 160V")
    c("PACK_S", G, "10n 160V")
    sheet(
        "supply",
        "03   PAC supply and service power",
        "Cell-side reference VSS. Service supply starts independently. Separate branch fuses. Pin 1 of THN and VP / VIN startup require review.",
    )
    for src, load in [("COMMON", "VIN"), ("FUSED", "B_SERV")]:
        item("F", "F", "DC TBD", "~ ~", [src, load], "BASE", "interrupt_rating_open")
    item(
        "Q", "BuckFET", "IRFR210PBF", "G D S", ["DRM", "VIN", "SRC"], state="buck_open"
    )
    item("D", "D", "HV diode TBD", "K A", ["SRC", G], state="buck_open")
    item("L", "L", "100uH", "~ ~", ["SRC", "CSM"], state="saturation_open")
    r("CSM", "VP", "270m", state="startup_open")
    r("REGO", "VSYS", "20R", state="dissipation_open")
    for cap in ("1u 200V", "100n 200V", "22u 200V"):
        c("VIN", G, cap)
    c("BST", "SRC", "2u2")
    c("VCP", "VIN", "470n 200V")
    ic(
        "THN",
        "THN 10-7212UIR",
        "BUS +IN -IN REM +OUT TRIM -OUT",
        [NC, "B_SERV", G, NC, S, NC, G],
        state="service_open",
    )
    c("B_SERV", G, "1u 200V")
    c(S, G, "22u 25V")
    ic(
        "TPS62162",
        "TPS62162-Q1 DSG",
        "PGND VIN EN AGND FB VOS SW PG EP",
        [G, S, S, G, G, V, "LV_SW", "LV_PG", G],
    )
    item("L", "L", "2u2H", "~ ~", ["LV_SW", V], state="saturation_open")
    c(S, G, "10u 25V")
    c(V, G, "22u")
    r(V, "LV_PG", "10k")
    ic("REF", "REF3025 DBZ", "IN OUT GND", [V, "VM", G])
    c(V)
    c("VM", G, "1u")
    sheet(
        "health",
        "04   PWR_OK and reset evidence",
        "PG and UV / OV windows act before software. Supply validity alone cannot observe internal MCU reset. RESET evidence port is provisional.",
    )
    for rail, out, a, b, c0 in [
        ("VP", "VP_OK", "320k", "2k40", "10k"),
        (S, "SV_OK", "320k", "2k7", "10k"),
        ("VM", "VM_OK", "55k", "1k2", "10k"),
    ]:
        monitor(out, rail, G, a, b, c0)
    for rail, out in [(V, "POR_OK"), (IO, "IO_OK")]:
        ic(
            "Reset",
            "TPS3808G33 DBV",
            "/RST GND /MR CT SNS VDD",
            [out, G, V, NC, rail, V],
        )
        r(V, out, "10k")
        c(V)
    logic("PWR_OK", "POR_OK", "LV_PG", "VP_OK", "SV_OK", "VM_OK", "LOOP_OK")
    connector("RESET PROOF", "MCU_ALIVE VSS", "LAB")
    r("MCU_ALIVE", G, "47k")
    logic("RESET_OK", "IO_OK", "MCU_ALIVE")
    for raw, protected in [("FAULT_LEVEL", "FAULT_N"), ("CTX_LEVEL", "CH_CTX")]:
        ic("Schmitt", "SN74LVC1G17 DBV", "NC A GND Y VCC", [NC, raw, G, protected, IO])
        c(IO)
    r(IO, "SCL", "4k7")
    r(IO, "SDA", "4k7")
    sheet(
        "readiness",
        "05   Computer domain   /   QA-05",
        "Feed from computer side for BOTH battery options. ISO7730F defaults low. Losing computer readiness inhibits traction only.",
    )
    connector("HOST LINK", "HOST3 HOST_GND H_READY H_POWER H_BEAT")
    ic(
        "ISO7730",
        "ISO7730F DW",
        "V1 G1 INA INB INC NC NC G1 G2 EN2 NC OC OB OA G2 V2",
        "HOST3 HOST_GND H_READY H_POWER H_BEAT - - HOST_GND VSS VCCIO - BEAT CPU_OK SYS_READY VSS VCCIO",
    )
    c("HOST3", "HOST_GND")
    c(IO)
    for n in ("H_READY", "H_POWER", "H_BEAT"):
        r(n, "HOST_GND", "47k")
    for n in ("BEAT", "CPU_OK", "SYS_READY"):
        r(n, G, "47k")
    logic("HOST_OK", "SYS_READY", "CPU_OK")
    connector("HMI", "L3 VSS KEY_CLR PILOT_FREE PILOT_PLUG COOL_OK")
    for n in ["KEY_CLR", "PILOT_FREE", "PILOT_PLUG", "COOL_OK"]:
        r(n, G, "47k")
    r("KEY_CLR", "KEY_F", "10k")
    c("KEY_F", G, "1u")
    ic("Schmitt", "SN74LVC1G17 DBV", "NC A GND Y VCC", [NC, "KEY_F", G, "CLEAR", V])
    c(V)
    logic("NOT_PLUG", "PILOT_PLUG")
    logic("NOT_FREE", "PILOT_FREE")
    logic("FREE", "PILOT_FREE", "NOT_PLUG")
    logic("PLUG", "PILOT_PLUG", "NOT_FREE")


def measurement():
    sheet(
        "trip",
        "06   Independent current measurement",
        "Low-side dual Kelvin inputs and high-side backup. K pins are terminal contracts. VM must be valid before enabling any gate.",
    )
    sense(P, G, "K", "WSBS8518L2500JK20")
    # Positive discharge from pack return into cell negative.
    for a, b, v in [
        ("KN", "PA", "100R"),
        ("KP", "NA", "100R"),
        ("KN", "PF", "1k"),
        ("KP", "NF", "100R"),
        (V, "PF", "49k9"),
        (V, "NF", "330k"),
    ]:
        r(a, b, v)
    c("PA")
    c("NA")
    c("PA", "NA", "10.1n")
    c("PF", G, "100p")
    c("NF", G, "1n")
    divider("VM", G, "LIMIT", "19k8", "1k")
    cmp("FAST_OK", "PF", "NF")
    cmp("REF_OK", "LIMIT", "PF")
    sense("FUSED", "TOP", "H", "WSBS8518L1250JK20")
    ina("HI_I", "HP", "HN")
    divider(V, G, "HI_D", "10k", "24k")
    divider(V, G, "HI_C", "11k", "10k")
    cmp("HI_D_OK", "HI_D", "HI_I")
    cmp("HI_C_OK", "HI_I", "HI_C")
    logic("BACK_OK", "HI_D_OK", "HI_C_OK")
    logic("LOW_OK", "FAST_OK", "REF_OK")
    connector("DIAG", "PA NA PF NF HI_I VSS", "LAB")
    sheet(
        "branch_sense",
        "07   Branch shunts and voltage proof",
        "Local windows are provisional. Current telemetry shares branch amplifiers. MOV / ESD and negative common-mode survival remain open.",
    )
    for k, g in [("M", "BASE"), ("A", "AUX"), ("C", "BASE")]:
        neg = k + "_NEG"
        item(
            "R",
            "Shunt4",
            "250u Kelvin" if k == "M" else "500u Kelvin",
            "I+ K+ K- I-",
            [neg, k + "IP", k + "IN", P],
            g,
            "terminal_map_open",
        )
        ina(k + "_I", k + "IP", k + "IN", g)
        top = {"M": "10k", "A": "22k", "C": "12k"}[k]
        bot = {"M": "36k", "A": "39k", "C": "10k"}[k]
        divider(V, G, k + "_LIM", top, bot, g)
        if k == "C":
            cmp(k + "_OK", k + "_I", k + "_LIM", group=g)
        else:
            cmp(k + "_OK", k + "_LIM", k + "_I", group=g)
        r(k + "_OUT", k + "_DIV", "120k", g)
        divider(k + "_DIV", G, k + "V", "120k", "10k", g)
        c(k + "V", G, "1n", g)
    r(BUS, "BUS_DIV", "120k")
    divider("BUS_DIV", G, "BUS90", "147k", "10k")
    divider("VM", G, "OFF_REF", "240k", "10k")
    cmp("ZERO_M", "OFF_REF", "MV")
    cmp("RATIO_M", "MV", "BUS90")
    cmp("AUX_PG", "AV", "BUS90", group="AUX")
    divider("VM", G, "MIN_BUS", "27k", "10k")
    cmp("BUS_UP", "BUS90", "MIN_BUS")
    logic("DONE", "RATIO_M", "BUS_UP")
    logic("AUX_GOOD", "AUX_PG", "BUS_UP", "A_OK", g="AUX")


def ina(out, plus, minus, g="BASE"):
    ic(
        "INA296",
        "INA296A2-Q1 D",
        "IN- GND REF2 NC OUT VS REF1 IN+",
        [minus, G, G, NC, out, V, V, plus],
        g,
    )
    c(V, G, "100n", g)


def protection():
    sheet(
        "native",
        "08   Native CHG and DSG permission",
        "Floating comparisons referenced individually to BAT and PACK+. Validate off-state, VCP, negative swing and PAC loading before any use.",
    )
    for raw, ret, rail, k in [
        ("CH_RAW", "TOP", "ISO_BC", "CH"),
        ("DS_RAW", BUS, "ISO_BD", "DS"),
    ]:
        local = "L_" + k
        pol(local, rail, ret, "BASE")
        r(raw, k + "_SER", "22k")
        divider(k + "_SER", ret, k + "_SNS", "21k", "10k")
        for cathode, anode in [(local, k + "_SNS"), (k + "_SNS", ret)]:
            item(
                "D",
                "D",
                "Schottky TBD",
                "K A",
                [cathode, anode],
                state="injection_open",
            )
        r(local, ret, "1k2")
        divider(local, ret, k + "_TH", "39k", "10k")
        cmp(k + "_LIVE", k + "_SNS", k + "_TH", local, ret)
        isolate(k + "_LIVE", k + "_ALLOW", local, ret)
        connector("DIFF " + k, [raw, ret, k + "_SNS", local], "LAB")
    logic("PAC_OK", "CH_ALLOW", "DS_ALLOW")
    sheet(
        "gate_proof",
        "09   Isolated OFF feedback",
        "Verify gate potential against a local threshold. Gate proof cannot exclude a welded switch or backfeed. Observe all banks.",
    )
    for k in ("M", "P", "A", "C"):
        g = "AUX" if k == "A" else "BASE"
        rail = "ISO_" + k
        local = "L_" + k
        ret = k + "_MID"
        pol(local, rail, ret, g)
        divider("G_" + k, ret, k + "_VGS", "39k", "10k", g)
        divider(local, ret, k + "_OFFTH", "100k", "10k", g)
        cmp(k + "_ZERO", k + "_OFFTH", k + "_VGS", local, ret, g)
        isolate(k + "_ZERO", k + "_OFF", local, ret, group=g)
    sheet(
        "release",
        "10   Retained trip and safe re-arm",
        "CLEAR requires OFF + unplug. ARM is a second edge for traction. NO_TRIP is outside the MCU domain. No synchronous clock gating.",
    )
    logic("ANY_REQUEST", "M_REQ", "PRE_REQ", "C_REQ", kind="OR")
    logic("QUIET", "ANY_REQUEST")
    logic("OFF_M", "ZERO_M", "P_OFF", "M_OFF")
    logic("QUIESCENT", "RESET_OK", "OFF_M", "C_OFF", "QUIET", "PWR_OK")
    logic("SAFE_CLR", "QUIESCENT", "FREE")
    logic("PILOT_OK", "FREE", "PLUG", kind="OR")
    logic("SAFE_SESSION", "QUIESCENT", "PILOT_OK")
    logic("RELEASE_DATA", "NO_TRIP", "SAFE_CLR", kind="OR")
    logic("TRIP_N", "PWR_OK", "LOW_OK", "BACK_OK", "PAC_OK")
    latch("CLEAR", "RELEASE_DATA", "TRIP_N", "NO_TRIP", "TRIPPED")
    logic("SESSION_N", "RESET_OK", "TRIP_N")
    latch("CLEAR", "SAFE_SESSION", "SESSION_N", "SESSION")
    logic("C_CLEAR_N", "C_OK", "SESSION_N")
    latch("CLEAR", "SAFE_SESSION", "C_CLEAR_N", "C_RELEASE")
    logic("A_CLEAR_N", "A_OK", "SESSION_N", g="AUX")
    latch("CLEAR", "SAFE_SESSION", "A_CLEAR_N", "A_RELEASE", group="AUX")
    logic("IDLE_ARM", "OFF_M", "C_OFF", "QUIET", "FREE")
    logic("AUX_VALID", "AUX_GOOD", "A_FITTED", g="AUX")
    r("AUX_VALID", G, "47k")
    r("A_FITTED", G, "47k")
    r("NO_AUX", G, "47k")
    connector("ASSEMBLY", "L3 A_FITTED NO_AUX CAN_FIT")
    r("CAN_FIT", G, "47k")
    logic("NOT_FITTED", "A_FITTED")
    logic("A_OMIT", "NO_AUX", "NOT_FITTED")
    logic("NO_AUX_N", "NO_AUX")
    logic("A_CHECKED", "NO_AUX_N", "AUX_VALID")
    logic("AUX_PROOF", "A_OMIT", "A_CHECKED", kind="OR")
    logic("SAFE_ARM", "IDLE_ARM", "HOST_OK", "AUX_PROOF", "COOL_OK")
    logic(
        "ARM_N",
        "SESSION",
        "NO_TRIP",
        "RESET_OK",
        "FREE",
        "HOST_OK",
        "AUX_PROOF",
        "COOL_OK",
        "M_OK",
        "C_OFF",
    )
    latch("ARM", "SAFE_ARM", "ARM_N", "ARMED")
    logic("FAULT_LEVEL", "NO_TRIP", "RESET_OK", "BACK_OK", "LOW_OK")
    sheet(
        "arbiter",
        "11   Branch arbitration",
        "Direct independent vetoes at the last gates. Charging does not require the computer. M, PRE and C require physical interlocks.",
    )
    logic("SYS_EN", "SESSION", "NO_TRIP", "RESET_OK", "PWR_OK")
    logic("GO_BC", "SYS_EN", "CH_ALLOW", "HI_C_OK")
    logic("GO_BD", "SYS_EN", "DS_ALLOW", "HI_D_OK")
    logic("NO_CHARGE", "C_REQ")
    logic(
        "TRACTION",
        "ARMED",
        "SYS_EN",
        "NO_CHARGE",
        "FREE",
        "C_OFF",
        "LOW_OK",
        "M_OK",
        "HOST_OK",
    )
    logic("NOT_MAIN", "M_REQ")
    logic("START_VALID", "TRACTION", "NOT_MAIN", "OFF_M")
    latch("PRE_REQ", "START_VALID", "TRACTION", "PRE_SEEN")
    logic("MAIN_VALID", "PRE_SEEN", "DONE", "PRE_REQ")
    logic("KEEP_MAIN", "TRACTION", "DONE", "MOTOR_CMD")
    latch("M_REQ", "MAIN_VALID", "KEEP_MAIN", "MAIN_GRANTED")
    logic("GO_M", "TRACTION", "M_REQ", "MAIN_GRANTED", "HI_D_OK")
    logic("GO_P", "TRACTION", "PRE_REQ", "NOT_MAIN", "PRE_SEEN", "HI_D_OK")
    logic("A_DEMAND", "A_REQ", "PLUG", kind="OR", g="AUX")
    logic(
        "GO_A",
        "A_RELEASE",
        "SYS_EN",
        "A_FITTED",
        "A_OK",
        "NO_AUX_N",
        "A_DEMAND",
        g="AUX",
    )
    logic("MOTOR_CMD", "M_REQ", "PRE_REQ", kind="OR")
    logic("MOTOR_QUIET", "MOTOR_CMD")
    logic("CTX_LEVEL", "PLUG", "OFF_M", "MOTOR_QUIET", "C_OK", "AUX_PROOF")
    logic("GO_C", "C_RELEASE", "SYS_EN", "CTX_LEVEL", "C_REQ", "BACK_OK")
    logic("BAL_EN", "SYS_EN", "QUIET", "OFF_M", "C_OFF", "BACK_OK")
    connector(
        "DIAG",
        "SESSION PRE_SEEN MAIN_GRANTED DONE OFF_M ARMED TRIPPED CH_CTX NO_TRIP GO_P GO_M GO_C VSS",
        "LAB",
    )


def driver(k, ret, g):
    rail = "ISO_" + k
    bias(rail, ret, g)
    inp = "GO_" + k
    r(inp, G, "47k", g)
    ic(
        "UCC5350",
        "UCC5350SB-Q1 D",
        "VCC1 IN+ IN- GND1 VCC2 OUTH OUTL VEE2",
        [V, inp, G, G, rail, k + "_ON", k + "_OFFD", ret],
        g,
    )
    c(V, G, "100n", g)
    c(rail, ret, "100n", g)
    r(k + "_ON", "G_" + k, "2R2", g)
    r(k + "_OFFD", "G_" + k, "1R0", g)
    r("G_" + k, ret, "10k", g)


def bank(k, count, drain, source, tag, g):
    for i in range(count):
        gate = f"{tag}_G{i + 1}"
        item(
            "Q",
            "IAUTN",
            "IAUTN15S6N025T",
            ["S"] * 7 + ["G"] + ["D"] * 8,
            [source] * 7 + [gate] + [drain] * 8,
            g,
            "SOA_open",
        )
        r("G_" + k, gate, "10R", g)
        r(gate, source, "47k", g)


def powerpath():
    sheet(
        "common",
        "12   Common barrier   /   opposing drain banks",
        "Battery fuse and connector ratings open. Eight devices share each command through individual gate resistances. Drain pad = D.",
    )
    connector("BATTERY", [B, G])
    item("F", "F", "Fbat DC TBD", "~ ~", [B, "FUSED"], "BASE", "interrupt_rating_open")
    item("D", "TVS", "30KPA78CA", "~ ~", ["TOP", BUS], "BASE", "pulse_open")
    snubber("TOP", BUS, "BD")
    for k, ret in [("BC", "TOP"), ("BD", BUS)]:
        driver(k, ret, "BASE")
        bank(k, 8, "COMMON", ret, k, "BASE")
    for k, size, label in [
        ("M", 6, "Motor"),
        ("P", 1, "Precharge"),
        ("A", 2, "Auxiliary"),
        ("C", 2, "Charge"),
    ]:
        g = "AUX" if k == "A" else "BASE"
        sheet(
            "path_" + k,
            label + "   /   bidirectional barrier",
            "Two source-coupled banks. Isolated bias local to midpoint. No connector backfeed or hot-plug qualification.",
        )
        load = "M_OUT" if k == "P" else k + "_OUT"
        src = k + "_MID"
        top = k + "_F"
        if k != "P":
            connector(label.upper(), [load, k + "_NEG"], g)
        item(
            "F", "F", "F" + k + " DC TBD", "~ ~", [BUS, top], g, "interrupt_rating_open"
        )
        if k == "P":
            r(top, "PRE_IN", "22R pulse", state="pulse_open")
            top = "PRE_IN"
        item("D", "TVS", "30KPA78CA", "~ ~", [top, load], g, "pulse_open")
        if k == "M":
            snubber(top, load, k)
            for a, b in [(load, "BLEED"), ("BLEED", "M_NEG")]:
                r(a, b, "2k35 2W", state="discharge_open")
        driver(k, src, g)
        bank(k, size, top, src, k + "T", g)
        bank(k, size, load, src, k + "B", g)


def snubber(a, b, k):
    item("D", "TVS", "30KPA78CA", "~ ~", [a, b], "BASE", "pulse_open")
    node = k + "_RC"
    r(a, node, "150m pulse", state="pulse_open")
    c(node, b, "470n 200V")


def balancing():
    sheet(
        "banks",
        "18   Isolated clamp controls",
        "Two normally closed contact paths per EN in the dual option. Separate LED sinks. Shared requests. Bank A = odd, B = even.",
    )
    for bankname in "AB":
        logic("LED_" + bankname, "BAL_" + bankname, "BAL_EN")
        switch("LED_" + bankname, "SINK_" + bankname)
    logic(
        "SECONDARY_OK",
        "SESSION",
        "NO_TRIP",
        "QUIET",
        "TRIP_N",
        "OFF_M",
        "C_OFF",
        g="DUAL",
    )
    for bankname, other in (("A", "B"), ("B", "A")):
        logic("NOT_BAL_" + other, "BAL_" + other, g="DUAL")
        logic(
            "CHK_" + bankname,
            "BAL_" + bankname,
            "NOT_BAL_" + other,
            "SECONDARY_OK",
            g="DUAL",
        )
        switch("CHK_" + bankname, "SAFE_" + bankname, "DUAL")
    connector("LED TEST", "SINK_A SINK_B SAFE_A SAFE_B VSS", "LAB")
    for first, last, num in [(1, 8, 1), (9, 14, 2), (15, 19, 3)]:
        sheet(
            "eta_" + str(num),
            f"ETA3000   /   channels {first} to {last}",
            "N, C, P are local to the channel. Open all three wires beyond N-1. Two NC paths, independent traces to the same BATN. STAT reserved.",
            9,
        )
        connector(
            "J_BAL" + str(num),
            [f"E{n}_{tag}" for n in range(first, last + 1) for tag in "NCP"]
            + ([NC] if num == 3 else []),
        )
        for n in range(first, last + 1):
            t = f"E{n}_"
            lo, mid, hi, en, sw, bias, iset = [
                t + v for v in ("N", "C", "P", "EN", "SW", "BIAS", "ISET")
            ]
            ic(
                "ETA3000",
                "ETA3000D2I",
                "BATC BATP SW BATN BIAS STAT ISET EN EP",
                [mid, hi, sw, lo, bias, NC, iset, en, lo],
                state="channel_open",
            )
            item("L", "L", "XAL4020-102MEC", "~ ~", [sw, mid], state="saturation_open")
            c(hi, mid, "1u")
            c(mid, lo, "1u")
            c(bias, sw, "10n")
            c(iset, lo, "1n")
            r(iset, lo, "100k")
            for suffix, sink, g in [
                ("A", "SINK_A" if n % 2 else "SINK_B", "BASE"),
                ("B", "SAFE_A" if n % 2 else "SAFE_B", "DUAL"),
            ]:
                r(V, t + suffix, "270R", g)
                item(
                    "K",
                    "PhotoMOS",
                    "AQY412S",
                    "A K NC1 NC2",
                    [t + suffix, sink, en, lo],
                    g,
                    "EN_open",
                )


def io():
    sheet(
        "identity",
        "19   ID8 and monitored status",
        "TCA9539-Q1 inputs only. Interlock loop independent of I2C. ID0 is LSB. Four contacts closed for a valid harness.",
    )
    bits = [f"ID{i}" for i in range(8)]
    connector("J_ID8", bits + ["LOOP_TX", "LOOP_RX", G, NC])
    for n in bits:
        r(IO, n, "10k")
    r(V, "LOOP_TX", "1k")
    r("LOOP_RX", G, "10k")
    ic("Schmitt", "SN74LVC1G17 DBV", "NC A GND Y VCC", [NC, "LOOP_RX", G, "LOOP_OK", V])
    c(V)
    # P0.0..7, P1.0..7. High is healthy for feedback contacts with suffix OFF.
    a = bits + ["M_OFF", "P_OFF", "AUX_PG", "C_OFF", "M_OK", "A_OK", "C_OK", "COOL_OK"]
    b = [
        "LOOP_OK",
        "A_FITTED",
        "CAN_FIT",
        "NO_TRIP",
        "ARMED",
        "FAST_OK",
        "REF_OK",
        "RESET_OK",
        "PAC_OK",
        "PWR_OK",
        "SAFE_CLR",
        "SAFE_ARM",
        "CPU_OK",
        "BEAT",
        "VM_OK",
        "DONE",
    ]
    for lines, addr in [(a, G), (b, IO)]:
        ic(
            "TCA9539",
            "TCA9539-Q1 PW",
            "INT A1 /RST P00 P01 P02 P03 P04 P05 P06 P07 GND P10 P11 P12 P13 P14 P15 P16 P17 A0 SCL SDA VCC",
            [NC, G, "IO_OK"] + lines[:8] + [G] + lines[8:] + [addr, "SCL", "SDA", IO],
        )
        c(IO)
    for n in ("AUX_PG", "A_OK", "A_OFF"):
        r(n, G, "100k")
    connector("FB", "A_OFF NO_TRIP RESET_OK VSS", "LAB")
    sheet(
        "analog",
        "20   Thermistors and current telemetry",
        "Primary trip is independent of ADS1115. Taps must remain inside supply and ADC limits at all times. ADC ranges TBD.",
    )
    for n in ("T1", "T2", "T3", "TS", "TPL"):
        item("RT", "NTC", "103AT-2", "~ ~", [n, G])
        r(V, n, "10k")
        c(n, G, "10n")
    for addr, nets in [(G, "T1 T2 T3 TS"), (IO, "TPL M_I A_I C_I")]:
        ic(
            "ADS1115",
            "ADS1115-Q1 DGS",
            "ADDR ALRT GND A0 A1 A2 A3 VDD SDA SCL",
            [addr, NC, G] + nets.split() + [V, "SDA", "SCL"],
        )
        c(V)
    r("A_I", G, "100k")
    r("AV", G, "1M")
    sheet(
        "can",
        "21   Optional isolated CAN",
        "Independent 5 V bus rail. Termination only at an endpoint. Connector protection and chassis bonding are open.",
    )
    bias("CAN5", "CAN_R", "CAN", five=True)
    ic(
        "ISO1042",
        "ISO1042-Q1 DW",
        "V1 G1 TX NC RX NC NC G1 G2 G2 V2 CANL CANH NC G2 V2",
        "VCCIO VSS TX - RX - - VSS CAN_R CAN_R CAN5 CAN_L CAN_H - CAN_R CAN5",
        "CAN",
    )
    c(IO, G, "100n", "CAN")
    c("CAN5", "CAN_R", "100n", "CAN")
    r(IO, "TX", "10k", "CAN")
    r("CAN_H", "CAN_SPLIT", "60R4", "CAN", "end_only")
    r("CAN_L", "CAN_SPLIT", "60R4", "CAN", "end_only")
    c("CAN_SPLIT", "CAN_R", "4n7", "CAN")
    connector("CAN", "CAN_H CAN_L CAN_R", "CAN")


if __name__ == "__main__":
    platform()
    measurement()
    protection()
    powerpath()
    balancing()
    io()
    counts = Counter(n for p in inventory for n in p["nets"].values())
    print("SINGLE", [n for n in counts if counts[n] == 1])
    print("TOTAL", len(pages), len(inventory))
    export(Path(sys.argv[1]))
