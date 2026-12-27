"""Generate a KiCad schematic from a parts-and-nets list.

The design is the single source: a list of parts, each with its library symbol,
footprint and a pin -> net map. This module writes a .kicad_sch where every pin
carries a net label (no drawn wires), plus a JSON the board script reads, so the
schematic and the board cannot disagree.

Run with any Python 3. The board side (kboard.py) needs KiCad's own python.exe.
"""
import copy
import json
import os
import uuid

KICAD_SHARE = r"C:\Program Files\KiCad\10.0\share\kicad"


class Q(str):
    """A quoted string atom."""


def parse(text):
    pos = 0
    n = len(text)
    stack = [[]]
    while pos < n:
        c = text[pos]
        if c in " \t\r\n":
            pos += 1
        elif c == "(":
            new = []
            stack[-1].append(new)
            stack.append(new)
            pos += 1
        elif c == ")":
            stack.pop()
            pos += 1
        elif c == '"':
            j = pos + 1
            buf = []
            while text[j] != '"':
                if text[j] == "\\":
                    buf.append(text[j:j + 2])
                    j += 2
                else:
                    buf.append(text[j])
                    j += 1
            stack[-1].append(Q("".join(buf)))
            pos = j + 1
        else:
            j = pos
            while j < n and text[j] not in " \t\r\n()":
                j += 1
            stack[-1].append(text[pos:j])
            pos = j
    return stack[0][0]


def dump(node, depth=0):
    if isinstance(node, Q):
        return '"' + str(node) + '"'
    if isinstance(node, str):
        return node
    if isinstance(node, (int, float)):
        return ("%.4f" % node).rstrip("0").rstrip(".")
    inner = [dump(x, depth + 1) for x in node]
    line = "(" + " ".join(inner) + ")"
    if len(line) < 100 or depth > 6:
        return line
    pad = "\n" + "\t" * (depth + 1)
    return "(" + inner[0] + pad + pad.join(inner[1:]) + "\n" + "\t" * depth + ")"


_lib_cache = {}


def _lib(lib):
    if lib not in _lib_cache:
        path = os.path.join(KICAD_SHARE, "symbols", lib + ".kicad_sym")
        with open(path, encoding="utf-8") as f:
            tree = parse(f.read())
        _lib_cache[lib] = {n[1]: n for n in tree if isinstance(n, list) and n[0] == "symbol"}
    return _lib_cache[lib]


def load_symbol(lib_id):
    """Return the symbol as a self-contained node named 'Lib:Name' (extends flattened)."""
    lib, name = lib_id.split(":")
    node = copy.deepcopy(_lib(lib)[name])
    ext = [x for x in node if isinstance(x, list) and x[0] == "extends"]
    if ext:
        parent_name = str(ext[0][1])
        parent = load_symbol(lib + ":" + parent_name)
        child_props = {x[1]: x for x in node if isinstance(x, list) and x[0] == "property"}
        out = []
        for x in parent:
            if isinstance(x, list) and x[0] == "property" and x[1] in child_props:
                out.append(child_props.pop(x[1]))
            elif isinstance(x, list) and x[0] == "symbol":
                x[1] = Q(str(x[1]).replace(parent_name, name, 1))
                out.append(x)
            else:
                out.append(x)
        # extra child properties go before the first unit
        idx = next((i for i, x in enumerate(out) if isinstance(x, list) and x[0] == "symbol"), len(out))
        out[idx:idx] = list(child_props.values())
        node = out
    node[1] = Q(lib_id)
    return node


def symbol_pins(node):
    """[(number, name, x, y, angle, type)] of unit 1 / common pins."""
    pins = []
    for unit in node:
        if isinstance(unit, list) and unit[0] == "symbol":
            for p in unit:
                if isinstance(p, list) and p[0] == "pin":
                    at = next(x for x in p if isinstance(x, list) and x[0] == "at")
                    num = next(x for x in p if isinstance(x, list) and x[0] == "number")[1]
                    nam = next(x for x in p if isinstance(x, list) and x[0] == "name")[1]
                    pins.append((str(num), str(nam), float(at[1]), float(at[2]), int(float(at[3])), p[1]))
    return pins


def _prop(node, key):
    for x in node:
        if isinstance(x, list) and x[0] == "property" and x[1] == key:
            return str(x[2])
    return ""


def uid(seed):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "epwt-vcu/" + seed))


class Part:
    def __init__(self, ref, lib_id, value, footprint, nets, lcsc="", sch=(0, 0)):
        self.ref, self.lib_id, self.value = ref, lib_id, value
        self.footprint, self.nets, self.lcsc, self.sch = footprint, nets, lcsc, sch


def resolve(part, pins):
    """pin number -> net. `nets` may be keyed by pin number or pin name."""
    out = {}
    for num, name, *_ in pins:
        if num in part.nets:
            out[num] = part.nets[num]
        elif name in part.nets:
            out[num] = part.nets[name]
    missing = set(part.nets) - {p[0] for p in pins} - {p[1] for p in pins}
    if missing:
        raise ValueError("%s: no such pin(s) %s. Has: %s" % (
            part.ref, sorted(missing), [(p[0], p[1]) for p in pins]))
    return out


def write_schematic(name, title, parts, out_dir, texts=(), paper="A3"):
    os.makedirs(out_dir, exist_ok=True)
    root = uid(name + "/root")
    lib_symbols = [("lib_symbols")]
    lib_symbols = ["lib_symbols"]
    seen = {}
    body = []
    board = {"name": name, "parts": []}
    for part in parts:
        if part.lib_id not in seen:
            seen[part.lib_id] = load_symbol(part.lib_id)
            lib_symbols.append(seen[part.lib_id])
        node = seen[part.lib_id]
        pins = symbol_pins(node)
        nets = resolve(part, pins)
        x, y = part.sch
        suid = uid(name + "/" + part.ref)
        fp = part.footprint or _prop(node, "Footprint")
        is_power = part.ref.startswith("#")

        def prop(key, val, dy, hide=False):
            p = ["property", Q(key), Q(val), ["at", x, y + dy, 0]]
            if hide:
                p.append(["hide", "yes"])
            p.append(["effects", ["font", ["size", 1.27, 1.27]]])
            return p

        top = min([-p[3] for p in pins] + [0]) - 3.81
        sym = ["symbol", ["lib_id", Q(part.lib_id)], ["at", x, y, 0], ["unit", 1],
               ["exclude_from_sim", "no"], ["in_bom", "no" if is_power else "yes"],
               ["on_board", "no" if is_power else "yes"], ["dnp", "no"], ["uuid", Q(suid)],
               prop("Reference", part.ref, top - 2.54, hide=is_power),
               prop("Value", part.value, top, hide=is_power and "FLAG" in part.lib_id),
               prop("Footprint", fp, 0, hide=True),
               prop("Datasheet", _prop(node, "Datasheet"), 0, hide=True),
               prop("Description", _prop(node, "Description"), 0, hide=True)]
        if part.lcsc:
            sym.append(prop("LCSC", part.lcsc, 0, hide=True))
        for num, *_ in pins:
            sym.append(["pin", Q(num), ["uuid", Q(uid(name + "/" + part.ref + "/pin" + num))]])
        sym.append(["instances", ["project", Q(name),
                    ["path", Q("/" + root), ["reference", Q(part.ref)], ["unit", 1]]]])
        body.append(sym)

        for num, pname, px, py, ang, ptype in pins:
            ex, ey = x + px, y - py
            if num in nets:
                rot, just = {0: (180, "right"), 180: (0, "left"), 90: (270, "right"), 270: (90, "left")}[ang]
                body.append(["label", Q(nets[num]), ["at", ex, ey, rot],
                             ["effects", ["font", ["size", 1.0, 1.0]], ["justify", just, "bottom"]],
                             ["uuid", Q(uid(name + "/" + part.ref + "/lbl" + num))]])
            else:
                body.append(["no_connect", ["at", ex, ey],
                             ["uuid", Q(uid(name + "/" + part.ref + "/nc" + num))]])
        if not is_power:
            # KiCad 10 stacked pins: "[1,15,38,39]" is one symbol pin on several pads
            flat = {}
            for k, v in nets.items():
                for n in (k.strip("[]").split(",") if k.startswith("[") else [k]):
                    flat[n.strip()] = v
            nets = flat
            nc = {num: pname for num, pname, *_ in pins if num not in nets and not num.startswith("[")}
            board["parts"].append({"ref": part.ref, "value": part.value, "footprint": fp,
                                   "uuid": suid, "lcsc": part.lcsc, "nets": nets, "nc": nc,
                                   "fields": {"Datasheet": _prop(node, "Datasheet"),
                                              "Description": _prop(node, "Description")}})

    for i, (tx, ty, txt) in enumerate(texts):
        body.append(["text", Q(txt), ["exclude_from_sim", "no"], ["at", tx, ty, 0],
                     ["effects", ["font", ["size", 2.54, 2.54], ["bold", "yes"]], ["justify", "left", "bottom"]],
                     ["uuid", Q(uid(name + "/text%d" % i))]])
    sch = ["kicad_sch", ["version", 20250114], ["generator", Q("epwt_kgen")],
           ["generator_version", Q("9.0")], ["uuid", Q(root)], ["paper", Q(paper)],
           ["title_block", ["title", Q(title)]], lib_symbols] + body + [
           ["sheet_instances", ["path", Q("/"), ["page", Q("1")]]],
           ["embedded_fonts", "no"]]
    with open(os.path.join(out_dir, name + ".kicad_sch"), "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(sch) + "\n")
    board["root"] = root
    # project library tables, so the checks find the stock libraries
    syms = sorted({p.lib_id.split(":")[0] for p in parts})
    fps = sorted({x["footprint"].split(":")[0] for x in board["parts"]})
    with open(os.path.join(out_dir, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write("(sym_lib_table\n" + "".join(
            '  (lib (name "%s")(type "KiCad")(uri "${KICAD10_SYMBOL_DIR}/%s.kicad_sym")(options "")(descr ""))\n' % (l, l)
            for l in syms) + ")\n")
    with open(os.path.join(out_dir, "fp-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write("(fp_lib_table\n" + "".join(
            '  (lib (name "%s")(type "KiCad")(uri "${KICAD10_FOOTPRINT_DIR}/%s.pretty")(options "")(descr ""))\n' % (l, l)
            for l in fps) + ")\n")
    pro = os.path.join(out_dir, name + ".kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8") as f:
            f.write("{}\n")
    with open(os.path.join(out_dir, name + ".board.json"), "w", encoding="utf-8") as f:
        json.dump(board, f, indent=1)
    return board
