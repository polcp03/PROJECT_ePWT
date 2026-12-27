"""Factory files for JLCPCB from the routed board: gerbers + drill (zip), BOM and placement (CPL).

  python kfab.py vcu_v1      ->  vcu_v1/fab/  (gerbers.zip, bom.csv, cpl.csv)

Only parts with an LCSC number go in the BOM and the CPL: the rest (JST PH connectors, 12 V solder
pads, test points, holes) are not assembled by the factory. Upload gerbers.zip as the board, then
bom.csv and cpl.csv in the assembly step, and check every part's rotation in their preview.
"""
import csv
import json
import math
import os
import subprocess
import sys
import zipfile

# KiCad and the factory draw some parts with a different zero angle or centre. Correction per
# assembler part number: (degrees to add, dx, dy in mm in KiCad's unrotated footprint, y down).
# Computed 22 Dec 2026 by laying the factory's own footprint (EasyEDA library) over KiCad's, pin by
# pin, matching pin functions; the parts not listed need none. A new part number needs its own check
FACTORY = {
    "C2071056": (270, 0, 0),     # U1 AP63205, TSOT-23-6
    "C15578": (180, 0, 0),       # U2 TLV1117LV33, SOT-223
    "C701344": (0, 0, 0.34),     # U3 ESP32: factory centre 0.34 mm lower
    "C7519": (270, 0, 0),        # U4 USBLC6
    "C84681": (270, 0, 0),       # U5 CH340C
    "C12084": (270, 0, 0),       # U6 SN65HVD230
    "C7394021": (180, 0, 0),     # U9 74LVC1G17
    "C20526": (180, 0, 0),       # Q1, Q2
    "C14486": (270, 0, 0),       # D6 NUP2105L
    "C165948": (0, 0, -1.571),   # J8 USB-C: the "shifted" connector seen in the preview on 21 Dec
    "C585350": (180, 0.04, -0.11),  # J9 microSD
    "C2835318": (0, 3.81, 2.54),    # SW3 MODE: KiCad's origin is pin 1, the factory's the centre
}

CLI = r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"


def main(name):
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, name)
    fab = os.path.join(out, "fab")
    ger = os.path.join(fab, "gerbers")
    os.makedirs(ger, exist_ok=True)
    pcb = os.path.join(out, name + ".kicad_pcb")
    layers = "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"
    subprocess.run([CLI, "pcb", "export", "gerbers", "--layers", layers, "--subtract-soldermask",
                    "--no-x2", "--use-drill-file-origin", "-o", ger + os.sep, pcb], check=True)
    subprocess.run([CLI, "pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute",
                    "--excellon-units", "mm", "--excellon-separate-th", "-o", ger + os.sep, pcb], check=True)
    with zipfile.ZipFile(os.path.join(fab, "gerbers.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(ger)):
            z.write(os.path.join(ger, f), f)

    spec = json.load(open(os.path.join(out, name + ".board.json")))
    lcsc = {p["ref"]: p.get("lcsc", "") for p in spec["parts"]}
    groups = {}
    for p in spec["parts"]:
        if not lcsc[p["ref"]]:
            continue
        # one row per assembler part: the same part under two labels would be two rows,
        # which the assembler rejects as duplicates
        code = lcsc[p["ref"]]
        if code not in groups:
            groups[code] = [p["value"], p["footprint"].split(":")[1], []]
        groups[code][2].append(p["ref"])
    with open(os.path.join(fab, "bom.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for code, (val, fp, refs) in sorted(groups.items(), key=lambda kv: kv[1][2][0]):
            w.writerow([val, ",".join(sorted(refs, key=lambda r: (r.rstrip("0123456789"), int(r[len(r.rstrip("0123456789")):] or 0)))), fp, code])

    pos = os.path.join(fab, "pos_kicad.csv")
    subprocess.run([CLI, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
                    "-o", pos, pcb], check=True)
    with open(pos, encoding="utf-8") as f, open(os.path.join(fab, "cpl.csv"), "w", newline="", encoding="utf-8") as g:
        w = csv.writer(g)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for row in csv.DictReader(f):
            if lcsc.get(row["Ref"]):
                add, dx, dy = FACTORY.get(lcsc[row["Ref"]], (0, 0, 0))
                rot = float(row["Rot"])
                a = math.radians(rot)   # counter-clockwise; the file's y axis points up
                x = float(row["PosX"]) + dx * math.cos(a) + dy * math.sin(a)
                y = float(row["PosY"]) + dx * math.sin(a) - dy * math.cos(a)
                w.writerow([row["Ref"], "%.3fmm" % x, "%.3fmm" % y,
                            "Top" if row["Side"] == "top" else "Bottom", "%g" % ((rot + add) % 360)])
    os.remove(pos)
    n = sum(len(v[2]) for v in groups.values())
    print("fab files in", fab, "-", len(groups), "part types,", n, "placed parts")


if __name__ == "__main__":
    main(sys.argv[1])
