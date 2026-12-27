"""Trial: the VCU v1 power block (12 V in -> 5 V -> 3.3 V) as a KiCad project.

Values are first-pass and NOT yet checked against the datasheets; this file
exists to prove the toolchain (schematic -> checks -> board -> checks).
"""
import os
import sys
from kgen import Part, write_schematic

C0603 = "Capacitor_SMD:C_0603_1608Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
TP = "TestPoint:TestPoint_Pad_D1.5mm"

PARTS = [
    Part("J1", "Connector_Generic:Conn_01x02", "12V_IN", "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical", {"1": "VBAT", "2": "GND"}),
    Part("F1", "Device:Polyfuse", "1.1A hold", "Fuse:Fuse_1812_4532Metric", {"1": "VBAT", "2": "VFUSE"}),
    Part("D1", "Diode:SS34", "SS34", "Diode_SMD:D_SMA", {"A": "VFUSE", "K": "VIN"}),
    Part("D2", "Device:D_TVS", "SMBJ16A", "Diode_SMD:D_SMB", {"1": "VIN", "2": "GND"}),
    Part("C1", "Device:C", "10u 50V", C1206, {"1": "VIN", "2": "GND"}),
    Part("C2", "Device:C", "100n 50V", C0603, {"1": "VIN", "2": "GND"}),
    Part("U1", "Regulator_Switching:AP63205WU", "AP63205WU", "", {"IN": "VIN", "EN": "VIN", "GND": "GND", "SW": "SW", "BST": "BST", "FB": "+5V"}),
    Part("C3", "Device:C", "100n", C0603, {"1": "BST", "2": "SW"}),
    Part("L1", "Device:L", "6.8u 3A", "Inductor_SMD:L_APV_ANR4030", {"1": "SW", "2": "+5V"}),
    Part("C4", "Device:C", "22u 16V", C1206, {"1": "+5V", "2": "GND"}),
    Part("C5", "Device:C", "22u 16V", C1206, {"1": "+5V", "2": "GND"}),
    Part("U2", "Regulator_Linear:AP2112K-3.3", "AP2112K-3.3", "", {"VIN": "+5V", "EN": "+5V", "GND": "GND", "VOUT": "+3V3"}),
    Part("C6", "Device:C", "1u", C0603, {"1": "+5V", "2": "GND"}),
    Part("C7", "Device:C", "1u", C0603, {"1": "+3V3", "2": "GND"}),
    Part("R1", "Device:R", "1k", "Resistor_SMD:R_0603_1608Metric", {"1": "+3V3", "2": "LED_A"}),
    Part("D3", "Device:LED", "green", "LED_SMD:LED_0603_1608Metric", {"A": "LED_A", "K": "GND"}),
    Part("TP1", "Connector:TestPoint", "VIN", TP, {"1": "VIN"}),
    Part("TP2", "Connector:TestPoint", "5V", TP, {"1": "+5V"}),
    Part("TP3", "Connector:TestPoint", "3V3", TP, {"1": "+3V3"}),
    Part("TP4", "Connector:TestPoint", "GND", TP, {"1": "GND"}),
    Part("J2", "Connector_Generic:Conn_01x03", "OUT", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", {"1": "+5V", "2": "+3V3", "3": "GND"}),
    Part("#FLG01", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VBAT"}),
    Part("#FLG02", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "GND"}),
    Part("#FLG03", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VIN"}),
    Part("#FLG04", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "+5V"}),
]

# board placement, mm: ref -> (x, y, rotation)
PLACE = {
    "J1": (6, 12, 270), "F1": (14, 8, 0), "D1": (22, 8, 0), "D2": (22, 14, 270),
    "C1": (28, 13, 270), "C2": (31.5, 13, 270), "U1": (36, 12, 0), "C3": (36, 7.5, 0),
    "L1": (43, 11, 0), "C4": (49, 12, 270), "C5": (52.5, 12, 270),
    "C6": (36, 22, 0), "U2": (41, 22, 0), "C7": (46, 22, 0),
    "R1": (51, 26, 0), "D3": (55, 26, 0),
    "TP1": (28, 5, 0), "TP2": (49, 5, 0), "TP3": (46, 27, 0), "TP4": (22, 26, 0),
    "J2": (57, 9, 0),
}
BOARD = (62, 31)  # width, height in mm
WIDTH = {"VBAT": 0.8, "VFUSE": 0.8, "VIN": 0.8, "SW": 0.8, "+5V": 0.8, "+3V3": 0.5, "GND": 0.5}

if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trial_power")
    for i, p in enumerate(PARTS):
        p.sch = (38.1 + (i % 6) * 45.72, 38.1 + (i // 6) * 40.64)
    b = write_schematic("trial_power", "VCU v1 trial: power block", PARTS, out)
    print("schematic written,", len(b["parts"]), "parts on the board")
