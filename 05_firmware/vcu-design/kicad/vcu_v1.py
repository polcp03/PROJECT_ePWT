"""VCU v1, the manufactured board: the single source for schematic and board.

Spec: ../vcu-v1-pcb.md. Requirements it serves: REQ-VCU-04 (10 complete runs in a row),
REQ-VCU-05 (IMU), REQ-VCU-06 (optional GPS).
Same job and GPIOs as the perfboard (rev J), except the IMU interrupt (GPIO 13, not 39), with these changes:
  - 12 V straight in; both regulators on the board (5 V buck, then 3.3 V linear)
  - ESP32-WROOM-32UE module (antenna socket, no PCB antenna) instead of a dev kit;
    USB-C with a CH340C for flashing
  - GPS off the board: a PH-4 port (5 V, TX, RX, GND) for a plug-in module (GPIO 16/4)
  - wheel input through RC + Schmitt trigger
  - 22 Dec: MODE rotary switch on the board (GPIO 33) and an AUX port with the spare pins
  - CAN through the ESP32's own controller + SN65HVD230 (the MCP2515 is gone)
  - IMU soldered on the board, on SPI (LSM6DSO in the LSM6DS3 footprint, same pinout)
  - microSD in a push-pull socket (a push-push socket can eject on bumps)
  - every off-board signal on a JST PH 2.0 mm connector, 4 pins (Pol already has them),
    through-hole: stronger than surface mount against cable pull. 12 V on solder pads

Values come from the datasheets' typical application circuits. Assembler part numbers (LCSC)
checked in stock on 21 Dec 2026; recheck on the day of the order. PH connectors, 12 V pads and
test points carry no part number: not assembled by the factory.

  python vcu_v1.py                                          -> schematic + board.json
  "C:/Program Files/KiCad/10.0/bin/python.exe" kboard.py vcu_v1   -> board, routed (~25 min)
      ROUTE_CACHE=1 in front reuses vcu_v1/vcu_v1.routes.json: seconds, for silkscreen changes
  python kfab.py vcu_v1                                     -> fab/: Gerbers, BOM, placement
"""
import os
from kgen import Part, write_schematic

R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
LED0603 = "LED_SMD:LED_0603_1608Metric"
TP = "TestPoint:TestPoint_Pad_D1.5mm"
SW = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"


def PH(n):
    return "Connector_JST:JST_PH_B%dB-PH-K_1x%02d_P2.00mm_Vertical" % (n, n)


def R(ref, val, a, b):
    return Part(ref, "Device:R", val, R0603, {"1": a, "2": b})


def C(ref, val, a, b="GND", fp=C0603):
    return Part(ref, "Device:C", val, fp, {"1": a, "2": b})


BLOCKS = []  # (title, [parts]) in schematic order


def block(title, *parts):
    BLOCKS.append((title, list(parts)))


block("POWER: 12 V in -> fuse -> reverse diode -> TVS -> 5 V buck -> 3.3 V linear",
      # solder pads, not a connector: Pol's 12 V cable is thick, and no other plug can mate here
      Part("J1", "Connector_Generic:Conn_01x02", "12V IN (solder)",
           "Connector_Wire:SolderWire-2.5sqmm_1x02_P8.8mm_D2.4mm_OD4.4mm", {"1": "VBAT", "2": "GND"}),
      Part("F1", "Device:Polyfuse", "1.1A hold 33V", "Fuse:Fuse_1812_4532Metric", {"1": "VBAT", "2": "VFUSE"}),
      Part("D1", "Diode:SS34", "SS34", "", {"A": "VFUSE", "K": "VIN"}),
      Part("D2", "Device:D_TVS", "SMBJ16CA", "Diode_SMD:D_SMB", {"1": "VIN", "2": "GND"}),
      C("C1", "10u 50V", "VIN", fp=C1206),
      C("C2", "100n 50V", "VIN"),
      Part("U1", "Regulator_Switching:AP63205WU", "AP63205WU 5V 2A", "",
           {"IN": "VIN", "EN": "VIN", "GND": "GND", "SW": "SW5", "BST": "BST5", "FB": "+5V"}),
      C("C3", "100n", "BST5", "SW5"),
      Part("L1", "Device:L", "6.8u 1.7A", "Inductor_SMD:L_Changjiang_FNR4030S", {"1": "SW5", "2": "+5V"}),
      C("C4", "22u 25V", "+5V", fp=C1206),
      C("C5", "22u 25V", "+5V", fp=C1206),
      # 3.3 V: linear regulator, TLV1117LV33 (22 Dec, was AMS1117; same package and pins). Its
      # datasheet guarantees stability with ceramic capacitors of any ESR, which is what this board
      # has, and it needs 0.455 V at 1 A instead of about 1.1 V, so USB alone keeps a full 3.3 V.
      # Input 5.5 V maximum: only ever fed from the 5 V rail
      Part("U2", "Regulator_Linear:AMS1117-3.3", "TLV1117LV33", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
           {"1": "GND", "2": "+3V3", "3": "+5V"}),
      C("C6", "10u 25V", "+5V", fp=C0805),
      C("C8", "22u 25V", "+3V3", fp=C1206),
      C("C9", "22u 25V", "+3V3", fp=C1206),
      R("R1", "1k", "+3V3", "LED_PWR"),
      Part("D3", "Device:LED", "red PWR", LED0603, {"A": "LED_PWR", "K": "GND"}),
      Part("TP1", "Connector:TestPoint", "VIN", TP, {"1": "VIN"}),
      Part("TP2", "Connector:TestPoint", "5V", TP, {"1": "+5V"}),
      Part("TP3", "Connector:TestPoint", "3V3", TP, {"1": "+3V3"}),
      Part("#FLG01", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VBAT"}),
      Part("#FLG02", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "GND"}),
      Part("#FLG03", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VIN"}),
      Part("#FLG04", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "+5V"}),
      # no flag on +3V3: the CH340C V3 pin (tied to VCC at 3.3 V, datasheet) already counts as a source
      )

block("ESP32: module, reset, boot, status LED",
      # 32UE: same chip and firmware as the 32E, but an antenna socket instead of the PCB antenna,
      # so no 24 mm keep-out on the board edge and no radio next to the GPS. Radio not used today
      Part("U3", "RF_Module:ESP32-WROOM-32UE", "ESP32-WROOM-32UE-N4", "", {
          "VDD": "+3V3", "GND": "GND", "EN": "EN",
          "IO34": "WHEEL", "IO35": "THROTTLE", "IO32": "BRAKE",
          "IO25": "IMU_SCK", "IO27": "IMU_MISO", "IO26": "IMU_MOSI", "IO14": "IMU_CS",
          "IO18": "SD_SCK", "IO19": "SD_MISO", "IO5": "SD_MOSI", "IO17": "SD_CS",
          "IO22": "CAN_TX", "IO21": "CAN_RX",
          "IO16": "RX_FROM_GPS", "IO4": "TX_TO_GPS",
          "IO2": "LED_STAT", "IO0": "BOOT",
          "RXD0/IO3": "U0_RX", "TXD0/IO1": "U0_TX",
          "IO13": "IMU_INT",
          "IO33": "MODE", "IO23": "AUX_IO23", "IO15": "AUX_IO15",
          "SENSOR_VP": "AUX_A36", "SENSOR_VN": "AUX_A39"}),
      C("C10", "10u 10V", "+3V3", fp=C0805),
      C("C11", "100n", "+3V3"),
      R("R2", "10k", "+3V3", "EN"),
      C("C12", "1u", "EN"),
      Part("SW1", "Switch:SW_Push", "RESET", SW, {"1": "EN", "2": "GND"}),
      R("R3", "10k", "+3V3", "BOOT"),
      Part("SW2", "Switch:SW_Push", "BOOT / REC", SW, {"1": "BOOT", "2": "GND"}),
      R("R4", "1k", "LED_STAT", "LED_STAT_A"),
      Part("D4", "Device:LED", "red STATUS", LED0603, {"A": "LED_STAT_A", "K": "GND"}),
      )

block("USB: flashing and serial monitor (CH340C), auto-reset",
      Part("J8", "Connector:USB_C_Receptacle_USB2.0_14P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
           {"VBUS": "VBUS", "GND": "GND", "CC1": "CC1", "CC2": "CC2", "D+": "USB_DP", "D-": "USB_DM", "SHIELD": "GND"}),
      R("R5", "5.1k", "CC1", "GND"),
      R("R6", "5.1k", "CC2", "GND"),
      Part("U4", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "",
           {"1": "USB_DP", "6": "USB_DP", "3": "USB_DM", "4": "USB_DM", "GND": "GND", "VBUS": "VBUS"}),
      Part("D5", "Device:D_Schottky", "B5819W", "Diode_SMD:D_SOD-123", {"A": "VBUS", "K": "+5V"}),
      Part("U5", "Interface_USB:CH340C", "CH340C", "", {
          "VCC": "+3V3", "V3": "+3V3", "GND": "GND", "UD+": "USB_DP", "UD-": "USB_DM",
          "TXD": "U0_RX", "RXD": "U0_TX", "~{DTR}": "DTR", "~{RTS}": "RTS", "R232": "GND"}),
      C("C13", "100n", "+3V3"),
      Part("Q1", "Transistor_BJT:MMBT3904", "MMBT3904", "", {"B": "Q1_B", "E": "RTS", "C": "EN"}),
      R("R7", "10k", "DTR", "Q1_B"),
      Part("Q2", "Transistor_BJT:MMBT3904", "MMBT3904", "", {"B": "Q2_B", "E": "DTR", "C": "BOOT"}),
      R("R8", "10k", "RTS", "Q2_B"),
      Part("#FLG06", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VBUS"}),
      )

block("CAN to the VESC: transceiver, ESD clamp, 120 R by solder jumper",
      Part("U6", "Interface_CAN_LIN:SN65HVD230", "SN65HVD230", "",
           {"D": "CAN_TX", "R": "CAN_RX", "VCC": "+3V3", "GND": "GND", "Rs": "GND", "CANH": "CANH", "CANL": "CANL"}),
      C("C14", "100n", "+3V3"),
      Part("D6", "Power_Protection:NUP2105L", "NUP2105L", "", {"1": "CANL", "2": "CANH", "3": "GND"}),
      R("R9", "120", "CANH", "CAN_TERM"),
      Part("JP1", "Jumper:SolderJumper_2_Open", "TERM", "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm",
           {"A": "CAN_TERM", "B": "CANL"}),
      Part("J2", "Connector_Generic:Conn_01x04", "CAN (PH-4)", PH(4),
           {"1": "CANH", "2": "CANL", "3": "GND", "4": "GND"}),
      Part("TP5", "Connector:TestPoint", "CANH", TP, {"1": "CANH"}),
      Part("TP6", "Connector:TestPoint", "CANL", TP, {"1": "CANL"}),
      )

block("microSD (SPI)",
      Part("J9", "Connector:Micro_SD_Card", "microSD push-pull", "Connector_Card:microSD_HC_Molex_104031-0811", {
          "DAT3/CD": "SD_CS", "CMD": "SD_MOSI", "CLK": "SD_SCK", "DAT0": "SD_MISO",
          "DAT1": "SD_D1", "DAT2": "SD_D2", "VDD": "+3V3", "VSS": "GND", "SHIELD": "GND"}),
      R("R10", "10k", "+3V3", "SD_CS"),
      R("R11", "10k", "+3V3", "SD_MOSI"),
      R("R12", "10k", "+3V3", "SD_MISO"),
      R("R13", "10k", "+3V3", "SD_D1"),
      R("R14", "10k", "+3V3", "SD_D2"),
      C("C15", "10u 10V", "+3V3", fp=C0805),
      C("C16", "100n", "+3V3"),
      )

block("IMU (SPI), board centre, X forward Z up",
      Part("U7", "Sensor_Motion:LSM6DS3", "LSM6DSO", "", {
          "SDO/SA0": "IMU_MISO", "SDA": "IMU_MOSI", "SCL": "IMU_SCK", "CS": "IMU_CS",
          "INT1": "IMU_INT", "VDD": "+3V3", "VDDIO": "+3V3", "GND": "GND",
          "SDX": "GND", "SCX": "GND"}),
      C("C17", "100n", "+3V3"),
      C("C18", "100n", "+3V3"),
      R("R15", "10k", "+3V3", "IMU_CS"),
      )

block("INPUTS: throttle, wheel speed, front brake",
      Part("J4", "Connector_Generic:Conn_01x04", "THROTTLE (PH-4)", PH(4), {"1": "+3V3", "2": "THR_IN", "3": "GND"}),
      # on the pin's side of R17 (23 Dec), as on the perfboard: with R17 open the pin still falls to 0 V.
      # On the connector's side, C19 would hold the last throttle reading for seconds
      R("R16", "10k", "THROTTLE", "GND"),
      R("R17", "1k", "THR_IN", "THROTTLE"),
      C("C19", "100n", "THROTTLE"),
      Part("J5", "Connector_Generic:Conn_01x04", "WHEEL (PH-4)", PH(4), {"1": "+5V", "2": "WHL_IN", "3": "GND", "4": "GND"}),
      R("R18", "10k", "+3V3", "WHL_IN"),
      R("R19", "1k", "WHL_IN", "WHL_RC"),
      C("C20", "100n", "WHL_RC"),  # 23 Dec, was 10n: 30 kHz inverter noise / 19 instead of / 2 with a magnet in front
      # the RC edge is slow; a Schmitt trigger turns it into one clean edge, so noise riding on
      # the slope cannot count twice (11 Dec: the input read inverter noise)
      Part("U9", "74xGxx:74LVC1G17", "74LVC1G17", "Package_TO_SOT_SMD:SOT-23-5",
           {"2": "WHL_RC", "4": "WHEEL", "5": "+3V3", "3": "GND"}),
      C("C22", "100n", "+3V3"),
      # pins 3-4, not 1-2: all five plugs are the same, and a brake switch across pins 1-2 of the
      # throttle socket would put 3.3 V on the throttle input when the brake is pulled
      Part("J6", "Connector_Generic:Conn_01x04", "BRAKE (PH-4)", PH(4), {"3": "BRK_IN", "4": "GND"}),
      R("R20", "10k", "+3V3", "BRK_IN"),
      R("R21", "1k", "BRK_IN", "BRAKE"),
      C("C21", "100n", "BRAKE"),
      )

block("GPS port (plug-in module, UART), mounting",
      # 21 Dec: the GPS left the board. Any u-blox M8/M10 module with its own antenna plugs in here;
      # it goes where it sees the sky. 5 V because most modules carry their own 3.3 V regulator;
      # their UART is 3.3 V. The 1 k resistors limit the current if a module back-powers or shorts
      Part("J3", "Connector_Generic:Conn_01x04", "GPS (PH-4)", PH(4),
           {"1": "+5V", "2": "GPS_TXD", "3": "GPS_RXD", "4": "GND"}),
      R("R22", "1k", "GPS_TXD", "RX_FROM_GPS"),
      R("R23", "1k", "TX_TO_GPS", "GPS_RXD"),
      C("C23", "10u 16V", "+5V", fp=C0805),
      )

block("MODE switch: 10 positions on one analog pin",
      # Real BCD code: contacts 1, 2, 4, 8 close to C. Each one adds a conductance in proportion to
      # its weight, so the pin reads about 3.3 V * n / (n + 7.7) for position n. Nothing connected
      # reads 0 V = position 0 = no assistance
      Part("SW3", "Switch:SW_Coded_SH-7010", "MODE MHR-10", "Button_Switch_THT:Nidec_Copal_SH-7010C",
           {"C": "+3V3", "1": "MODE_1", "2": "MODE_2", "4": "MODE_4", "8": "MODE_8"}),
      R("R24", "39k", "MODE_1", "MODE"),
      R("R25", "20k", "MODE_2", "MODE"),
      R("R26", "10k", "MODE_4", "MODE"),
      R("R27", "5.1k", "MODE_8", "MODE"),
      R("R28", "5.1k", "MODE", "GND"),
      C("C24", "100n", "MODE"),
      )

block("AUX port: spare pins for later (3.3 V signals only)",
      # 1 k in series with every signal: a short or a wrong plug stays below 4 mA. GPIO 36 and 39 are
      # used as analog inputs only: they glitch low for 80 ns when the ADC starts, C25/C26 hide it
      Part("J7", "Connector_Generic:Conn_01x08", "AUX (PH-8)", PH(8),
           {"1": "+5V", "2": "+3V3", "3": "GND", "4": "AX_IO23", "5": "AX_IO15", "6": "AX_A36",
            "7": "AX_A39", "8": "GND"}),
      R("R29", "1k", "AX_IO23", "AUX_IO23"),
      R("R30", "1k", "AX_IO15", "AUX_IO15"),
      R("R31", "1k", "AX_A36", "AUX_A36"),
      R("R32", "1k", "AX_A39", "AUX_A39"),
      C("C25", "100n", "AUX_A36"),
      C("C26", "100n", "AUX_A39"),
      )

PARTS = [p for _, ps in BLOCKS for p in ps]

# JLCPCB / LCSC part numbers, checked in their parts library on 21 Dec 2026 (all in stock that
# day). "B" = basic part (no setup fee), "E" = extended ($3 per part type). Parts not listed are
# not assembled by the factory: the JST PH connectors (Pol solders them), the 12 V solder pads,
# test points and holes.
R10K, R1K, C100N = "C25804", "C21190", "C14663"
LCSC = {
    # power
    "F1": "C21000",    # E  SMD1812P110TF/33, 1.1 A hold, 33 V (the 8 V ones would be wrong on 12 V)
    "D1": "C8678",     # B  SS34
    "D2": "C113990",   # E  SMBJ16CA
    "C1": "C13585",    # B  10u 50V X5R 1206
    "C2": C100N, "C3": C100N,
    "U1": "C2071056",  # E  AP63205WU-7
    "L1": "C167876",   # E  FNR4030S6R8MT, 6.8 uH, 1.7 A
    "C4": "C12891", "C5": "C12891", "C8": "C12891", "C9": "C12891",  # B 22u 25V X5R 1206
    "U2": "C15578",    # E  TLV1117LV33DCYR
    "C6": "C15850",    # B  10u 25V X5R 0805
    "R1": R1K, "D3": "C2286",  # B  KT-0603R red LED
    # ESP32
    "U3": "C701344",   # E  ESP32-WROOM-32UE-N4
    "C10": "C15850", "C11": C100N, "R2": R10K,
    "C12": "C15849",   # B  1u 50V 0603
    "SW1": "C318884", "SW2": "C318884",  # B TS-1187A-B-A-B
    "R3": R10K, "R4": R1K, "D4": "C2286",
    # USB
    "J8": "C165948",   # E  HRO TYPE-C-31-M-12
    "R5": "C23186", "R6": "C23186",  # B 5.1k
    "U4": "C7519",     # E  USBLC6-2SC6
    "D5": "C8598",     # B  B5819W
    "U5": "C84681",    # E  CH340C
    "C13": C100N, "Q1": "C20526", "Q2": "C20526",  # B MMBT3904
    "R7": R10K, "R8": R10K,
    # CAN
    "U6": "C12084",    # E  SN65HVD230DR
    "C14": C100N,
    "D6": "C14486",    # E  NUP2105LT1G
    "R9": "C22787",    # B  120R
    # microSD
    "J9": "C585350",   # E  Molex 104031-0811
    "R10": R10K, "R11": R10K, "R12": R10K, "R13": R10K, "R14": R10K,
    "C15": "C15850", "C16": C100N,
    # IMU
    "U7": "C2655100",  # E  LSM6DSOTR
    "C17": C100N, "C18": C100N, "R15": R10K,
    # inputs
    "R16": R10K, "R17": R1K, "C19": C100N,
    "R18": R10K, "R19": R1K, "C20": C100N,
    "U9": "C7394021",  # E  SN74LVC1G17DBVR (UMW)
    "C22": C100N,
    "R20": R10K, "R21": R1K, "C21": C100N,
    # GPS port
    "R22": R1K, "R23": R1K, "C23": "C15850",
    # mode switch
    "SW3": "C2835318",  # E  SM Switch MHR-10, through-hole, BCD, finger shaft
    "R24": "C23153", "R25": "C4184", "R26": R10K, "R27": "C23186", "R28": "C23186",  # B
    "C24": C100N,
    # AUX port (the PH-8 itself is not assembled)
    "R29": R1K, "R30": R1K, "R31": R1K, "R32": R1K, "C25": C100N, "C26": C100N,
}
for _p in PARTS:
    _p.lcsc = LCSC.get(_p.ref, "")

# ---- board: 54 x 81.5 mm (56 drawn below, less TRIM_LEFT) portrait (smaller than the 70 x 90 perfboard; the GPS wants about
# 50 x 50 mm of ground plane under it, so not much smaller). 2 layers, ground plane on the bottom.
# Pol, 21 Dec: throttle and brake top-left, CAN further right, wheel bottom-left, 12 V pads low and
# apart. ref -> (x, y, rotation) ----
# 81.5, not 82: the USB-C drawing (HRO TYPE-C-31-M-12) puts the board edge 5.79 mm from its pegs
BOARD = (56, 81.5)   # as drawn; TRIM_LEFT comes off it at the end of the layout data
PLACE = {
    # top edge: throttle, brake, CAN, 4.6 mm between plug bodies (pin 1 at x, body x-1.95..x+7.95)
    "J4": (10, 4.5, 0), "R16": (10.5, 10.4, 0), "R17": (13.7, 10.4, 0), "C19": (16.9, 10.4, 0),
    "J6": (24.5, 4.5, 0), "R20": (23.5, 10.4, 0), "R21": (26.7, 10.4, 0), "C21": (29.9, 10.4, 0),
    "J2": (39, 4.5, 0), "D6": (45.5, 9.6, 0), "R9": (49.6, 9.6, 0), "JP1": (53.2, 9.6, 0),
    "U6": (44, 14.3, 0), "C14": (40.6, 18.0, 0), "TP5": (50, 14.2, 0), "TP6": (53, 14.2, 0),
    # ESP32 in the middle; its supply caps and the EN delay at its top-left corner (pins 2 and 3)
    "U3": (28, 26, 0),
    "C11": (20.6, 14.2, 90), "C10": (22.9, 14.2, 90), "R2": (17.4, 16.4, 90), "C12": (17.4, 21.8, 90),
    # under the module: record button, its LED and the BOOT pull-up, next to GPIO 0 and GPIO 2
    "SW2": (26, 41.0, 0), "D4": (32.5, 39.2, 0), "R4": (32.5, 41.0, 0), "R3": (35.5, 39.2, 90),
    # left: the IMU, the wheel input
    "U7": (10.5, 31, 0), "C17": (7.2, 31, 90), "C18": (13.8, 31, 90), "R15": (10.5, 27.6, 0),
    "J5": (4.5, 46, 90), "R18": (11, 38.6, 0), "R19": (11, 40.6, 0), "C20": (11, 42.6, 0),
    "U9": (15.5, 40.6, 0), "C22": (15.5, 43.8, 0),
    # right: reset, CAN test points, microSD (card in from the right edge) and its pull-ups
    "SW1": (49.5, 21, 0), "J9": (49.4, 35, 270),
    "R10": (40.5, 27.5, 0), "R11": (40.5, 29.3, 0), "R12": (40.5, 31.1, 0), "R13": (40.5, 32.9, 0),
    "R14": (40.5, 34.7, 0), "C16": (40.5, 36.5, 0), "C15": (40.5, 38.7, 0),
    # GPS port on the right edge, under the card
    "J3": (52, 52, 90), "R22": (47.4, 44.4, 0), "R23": (47.4, 46.2, 0), "C23": (47.4, 48.4, 0),
    # mode switch, right edge under the GPS port: body x 45.4 to 55.4, y 58.4 to 68.4. Pin 1 at x, y
    "SW3": (46.6, 60.9, 0), "R24": (42.4, 58.9, 0), "R25": (42.4, 60.5, 0), "R26": (42.4, 62.1, 0),
    "R27": (42.4, 63.7, 0), "R28": (42.4, 65.3, 0), "C24": (16.6, 25.4, 90),
    # AUX port on the left edge, above the IMU
    "J7": (4.5, 26, 90), "R29": (10.2, 14.4, 0), "R30": (10.2, 16.2, 0), "R31": (10.2, 18.0, 0),
    "C25": (10.2, 19.8, 0), "R32": (10.2, 21.6, 0), "C26": (10.2, 23.4, 0),
    # USB serial and auto-reset, bottom middle; USB-C on the bottom edge
    "U5": (35, 55, 0), "C13": (35, 48.2, 0),
    "Q1": (41, 51, 0), "R7": (44.6, 51, 0), "Q2": (41, 56, 0), "R8": (44.6, 56, 0),
    "J8": (43.4, 78.35, 0), "U4": (43.4, 69.8, 0), "R5": (39.9, 70.3, 90), "R6": (47.7, 70.3, 90),
    "D5": (38, 66.5, 0),
    # power, bottom-left: 12 V pads -> fuse -> reverse diode -> 5 V buck (each input cap across its
    # VIN and GND pins) -> 3.3 V buck above it
    "J1": (12, 74.5, 0),
    "F1": (12, 67.5, 90), "D1": (12, 60.5, 270), "D2": (19, 67, 0),
    "U1": (16.5, 57.5, 0), "C2": (16.5, 60.1, 0), "C1": (16.5, 62.4, 0), "C3": (17.0, 54.9, 0),
    "L1": (21, 57.5, 0), "C4": (25.5, 57.5, 90), "C5": (28, 57.5, 90),
    "U2": (19, 48.5, 0), "C6": (12.2, 50.8, 0), "C8": (26.5, 47.0, 90), "C9": (29.0, 47.0, 90),
    "R1": (26.5, 64, 0), "D3": (29.7, 64, 0),
    "TP1": (27, 70.5, 0), "TP2": (30, 70.5, 0), "TP3": (33, 70.5, 0),
}
# Routing: kroute.py (negotiated congestion), KiCad's design rule check judges the result.
ROUTE = "negotiated"
ITERATIONS = 80
SIGNAL_W = 0.2
STITCH = 5.0         # mm between ground stitching vias
TOP_POUR = True
KEEPOUT = []
KEEPOUT_TOP = [
    # microSD socket. The card goes in on the side of its 8 pins (22 Dec: it was the wrong way round,
    # slot facing the ESP32), so those face the board edge. Their vias go under the flat plastic lip
    # (x 50.7 to 54.2); nothing under the spring contacts, the back wall or the metal sides
    (43.5, 29.0, 50.7, 41.2), (50.7, 28.9, 55.6, 30.6), (50.7, 40.6, 55.6, 41.2),
    (39.5, 75.6, 47.3, 81.9),     # under the USB-C receptacle
    (20.0, 55.6, 22.0, 59.4),     # between L1's pads, under its winding
]
# under the ESP32 module: top-layer tracks are fine (solder mask between them and the module's
# underside, which carries only its pads), but no vias there
KEEPOUT_VIA = [(19.0, 16.0, 37.0, 35.0)]
KEEPOUT_BOTTOM = [
    (8.5, 44.0, 30.5, 72.0),      # the converters: keep the ground plane whole under them
    (8.4, 29.0, 12.6, 33.0),      # under the IMU
]
WIDTH = {"VBAT": 0.8, "VFUSE": 0.8, "VIN": 0.8, "SW5": 0.8, "+5V": 0.5,
         "+3V3": 0.25, "VBUS": 0.5, "GND": 0.3}
# hand corrections on top of the routed tracks, see kboard.py. None since the MODE switch was added
# (22 Dec, evening): the router was run again
REROUTE = []
GND_VIAS = []  # pad, via
# Hand edits, 23 Dec (final board coordinates, TRIM_LEFT already applied):
#  1. the router left C4/C5 38 mm of track away from L1, because the 3.3 V branch to R1 and TP3 ran between
#     them. The branch now crosses below, right of the converters; L1, C4 and C5 share one 1.2 mm track
#  2. R16 to the pin's side of R17
F, B = 0, 1
EDITS_OUT = [("+3V3", F, 22.2, 49.2, 22.2, 58.2), ("+3V3", F, 22.2, 58.2, 21.9, 58.5), ("+3V3", F, 21.9, 58.5, 21.9, 62.1),
             ("+3V3", F, 21.9, 62.1, 23.7, 63.9),
             ("+3V3", F, 27.2, 51.7, 27.2, 48.7), ("+3V3", F, 29.0, 53.5, 27.2, 51.7),
             ("MODE", F, 18.1, 37.7, 25.0, 44.6), ("MODE", F, 25.0, 44.6, 25.7, 44.6),
             ("MODE", F, 25.7, 44.6, 25.7, 51.5), ("MODE", F, 25.7, 51.5, 29.2, 55.0),
             ("THR_IN", F, 9.6, 9.1, 9.0, 9.1), ("THR_IN", F, 9.0, 9.1, 7.8, 10.3)]
EDITS_IN = [("+3V3", F, 0.25, [(22.2, 49.2), (22.2, 55.1)]),
            ("+3V3", B, 0.25, [(29.0, 55.7), (29.0, 61.1), (27.6, 62.5)]),
            ("+3V3", F, 0.25, [(27.6, 62.5), (24.7, 62.5), (23.7, 63.5), (23.7, 63.9)]),
            ("+3V3", F, 1.0, [(20.5, 48.5), (27.0, 48.5)]),   # C9 was 28 mm of track away from U2, and more copper on U2's tab
            ("MODE", F, 0.2, [(18.1, 37.7), (24.3, 43.9), (27.9, 43.9), (28.3, 44.3), (28.3, 54.1), (29.2, 55.0)]),
            ("+5V", F, 1.2, [(20.6, 58.7), (23.5, 58.9), (26.0, 58.9)]),
            ("THROTTLE", F, 0.2, [(7.7, 10.4), (8.3, 11.0), (8.3, 13.6)])]
EDITS_VIA = [("+3V3", 27.6, 62.5)]
GND_FIRST = ["C12", "C25", "C26", "C24", "R28", "C11", "D4", "R5", "R6", "U4", "U6", "D3"]
ORDER = ["USB_DP", "USB_DM", "VIN", "SW5", "+5V", "+3V3"]
# silkscreen labels (x, y, text, size mm). Parts named here hide their own reference.
HIDE_REF = ["R2", "C12", "SW3", "J7", "R24", "R25", "R26", "R27", "R28", "C24", "R29", "R30", "R31", "R32", "C25", "C26",
            "J1", "J2", "J3", "J4", "J5", "J6", "J8", "J9", "SW1", "SW2",
            "U1", "U2", "U3", "U4", "U5", "U6", "U7", "U9", "TP1", "TP2", "TP3",
            # too tight to print: named in KiCad and in the board notes instead
            "R10", "R11", "R12", "R13", "R14", "C15", "C16", "R3", "R4", "D4", "R18", "R19", "C20",
            "C22", "R22", "R23", "C23", "C17", "C18", "D6", "C14", "C10", "C11", "C2", "C9"]
# 1.0 mm letters with a 0.15 mm stroke: what the factory prints sharply (22 Dec; 0.8 mm before)
TEXTS = [(x, y, t, 1.0) for x, y, t in [
    (13, 1.3, "J4 THROTTLE"), (27.5, 1.3, "J6 BRAKE"), (42, 1.3, "J2 CAN"),
    (6.4, 36.4, "J5 WHEEL"), (51, 42.8, "J3 GPS"),
    # pin functions next to every plug: the cables are wired by hand
    (13, 8.6, "1:3V3 2:SIG 3:GND"), (27, 8.6, "3:SIG 4:GND"), (37.0, 8.6, "1:H 2:L"), (37.0, 10.2, "3,4:GND"),
    (6.8, 49.3, "1:5V 2:SIG"), (6.8, 50.9, "3,4:GND"),
    (51, 55.6, "1:5V 2:TX"), (51, 57.2, "3:RX 4:GND"),
    (12, 77.6, "+12V"), (20.8, 77.6, "GND"),
    (28, 37.3, "U3 ESP32"), (35, 61.3, "U5 CH340C"), (44.9, 17.8, "U6 CAN"), (10.5, 34.5, "U7 IMU"),
    (15.6, 37.4, "U9 SCHMITT"), (43.0, 67.3, "U4"), (19.8, 44.3, "U2 3V3"), (7.1, 57.8, "U1 5V"),
    (49.4, 27.6, "J9 microSD"), (49.5, 25.2, "SW1 RESET"), (20, 40.2, "SW2"), (20, 41.7, "REC"),
    (32.5, 42.8, "STAT"), (41.3, 25.7, "R10-R14"), (33.2, 64, "PWR"),
    (27, 72.7, "VIN"), (30, 72.7, "5V"), (33, 72.7, "3V3"),
    (51.9, 69.5, "MODE"), (51.9, 71.1, "0=OFF"),
    (4.2, 6.6, "AUX"), (14.2, 25.6, "1:5V"), (14.2, 23.9, "2:3V3"), (14.2, 22.1, "3:GND"), (14.2, 20.4, "4:23"), (14.2, 18.6, "5:15"),
    (14.2, 16.9, "6:36"), (14.2, 15.2, "7:39"), (14.2, 13.4, "8:GND"), 
    (31, 76.6, "ePWT VCU v1"), (31, 78.3, "2026-12"),
]]
# reference designators moved off pads and off other parts: ref -> (x, y)
REFS = {"R16": (10.5, 12.0), "R17": (13.7, 12.0), "C19": (16.9, 12.0), "R20": (23.5, 11.9),
        "R21": (26.7, 12.0), "C21": (29.9, 12.0), "D2": (19, 70.1), "D1": (8.9, 62.6),
        "C1": (20.2, 62.4), "C4": (25.5, 60.8), "C5": (28, 60.8)}


# 22 Dec, Pol: hot glue, so no screw or cable-tie holes. Without them the left 2 mm are empty and come
# off. The numbers above keep the drawn coordinates; everything moves left here, tracks included
# (vcu_v1.routes.json is already in the moved coordinates)
TRIM_LEFT = 2.0


def _left(rows, xs):
    return [tuple(round(v - TRIM_LEFT, 3) if k in xs else v for k, v in enumerate(r)) for r in rows]


BOARD = (BOARD[0] - TRIM_LEFT, BOARD[1])
PLACE = {ref: (round(x - TRIM_LEFT, 3), y, rot) for ref, (x, y, rot) in PLACE.items()}
KEEPOUT_TOP, KEEPOUT_BOTTOM, KEEPOUT_VIA = (_left(k, (0, 2)) for k in (KEEPOUT_TOP, KEEPOUT_BOTTOM, KEEPOUT_VIA))
REROUTE = [(n, _left(a, (0, 2)), _left(b, (0,))) for n, a, b in REROUTE]
GND_VIAS = _left(GND_VIAS, (0, 2))
TEXTS = _left(TEXTS, (0,))
REFS = {ref: (round(x - TRIM_LEFT, 3), y) for ref, (x, y) in REFS.items()}


def schematic_layout():
    """Each block gets its own area of the A2 sheet, with its title above it."""
    areas = [(25, 30, 12, 38, 34), (25, 150, 4, 45, 40), (230, 150, 4, 45, 40),
             (430, 150, 3, 45, 40), (25, 300, 4, 40, 34), (200, 300, 2, 40, 34),
             (300, 300, 3, 40, 34), (450, 300, 3, 40, 34),
             (620, 30, 4, 45, 40), (620, 150, 4, 45, 40)]
    texts = []
    for (title, parts), (x0, y0, cols, cw, ch) in zip(BLOCKS, areas):
        texts.append((x0, y0 - 12, title))
        for i, p in enumerate(parts):
            x, y = x0 + (i % cols) * cw + 10, y0 + (i // cols) * ch + 10
            p.sch = (round(x / 2.54) * 2.54, round(y / 2.54) * 2.54)
    # the ESP32 symbol is tall: give it a column of its own
    esp = BLOCKS[1][1]
    esp[0].sch = (50.8, 200.66)
    for i, p in enumerate(esp[1:]):
        p.sch = (round((120 + (i % 3) * 30) / 2.54) * 2.54, round((165 + (i // 3) * 30) / 2.54) * 2.54)
    return texts


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vcu_v1")
    texts = schematic_layout()
    b = write_schematic("vcu_v1", "ePWT VCU v1", PARTS, out, texts=texts, paper="A1")
    print("schematic written,", len(b["parts"]), "parts on the board")
