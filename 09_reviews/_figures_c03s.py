"""Figures for the 20 Nov 2026 status review (C03_status.py).

Two animated GIFs of the L2 fundamentals (they play in PowerPoint and Google Slides;
the PDF shows the first frame), and the VCU drawings rendered from their SVG sources.

    ./.venv/Scripts/python.exe 09_reviews/_figures_c03s.py
"""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Circle, Wedge

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets", "crops")

BLUE, DARK, RED, GREEN, GREY = "#1D4E9C", "#0F2E63", "#C0392B", "#2E7D32", "#8A94A3"
PH = {"U": "#C0392B", "V": "#2E7D32", "W": "#1D4E9C"}
plt.rcParams.update({"font.family": "Arial", "font.size": 11,
                     "axes.spines.top": False, "axes.spines.right": False})


def rotating_field(path, frames=48):
    """Three phase currents (left) and the field they make in the stator (right)."""
    fig = plt.figure(figsize=(8.0, 3.6), dpi=110)
    a1 = fig.add_axes([0.10, 0.17, 0.40, 0.68])
    a2 = fig.add_axes([0.55, 0.02, 0.43, 0.96])
    t = np.linspace(0, 360, 361)
    for k, (n, c) in enumerate(PH.items()):
        a1.plot(t, np.cos(np.radians(t - 120 * k)), color=c, lw=2)
        a1.text(120 * k, 1.12, "i" + n, color=c, fontweight="bold", ha="center")
    a1.axhline(0, color=GREY, lw=0.8)
    a1.set_xlim(-10, 370)
    a1.set_ylim(-1.15, 1.3)
    a1.set_title("field = sum of the three: same length, turning", fontsize=10, color=DARK, loc="left")
    a1.set_xticks([0, 90, 180, 270, 360])
    a1.set_xlabel("electrical angle [°]")
    a1.set_ylabel("current [per unit]")
    cursor = a1.axvline(0, color=DARK, lw=1.5)

    a2.set_aspect("equal")
    a2.axis("off")
    a2.set_xlim(-1.9, 1.9)
    a2.set_ylim(-1.9, 1.9)
    a2.add_patch(Circle((0, 0), 1.75, fill=False, lw=6, color="#D5DBE5"))
    units = {}
    for k, (n, c) in enumerate(PH.items()):
        ang = np.radians(120 * k)
        u = np.array([np.cos(ang), np.sin(ang)])
        units[n] = u
        a2.plot([-1.6 * u[0], 1.6 * u[0]], [-1.6 * u[1], 1.6 * u[1]], color=c,
                lw=0.8, ls=":")
        a2.text(1.83 * u[0], 1.83 * u[1], n, color=c, fontweight="bold",
                ha="center", va="center")
    arrows = {}

    def draw(i):
        th = 360 * i / frames
        cursor.set_xdata([th, th])
        for a in arrows.values():
            a.remove()
        arrows.clear()
        total = np.zeros(2)
        for k, (n, c) in enumerate(PH.items()):
            v = np.cos(np.radians(th - 120 * k)) * units[n]
            total += v
            arrows[n] = a2.annotate("", xy=v, xytext=(0, 0),
                                    arrowprops=dict(arrowstyle="-|>", color=c, lw=2))
        arrows["B"] = a2.annotate("", xy=total, xytext=(0, 0),
                                  arrowprops=dict(arrowstyle="-|>", color=DARK, lw=4.5))
        return []

    anim = FuncAnimation(fig, draw, frames=frames, blit=False)
    anim.save(path, writer=PillowWriter(fps=12))
    plt.close(fig)


def electrical_vs_mechanical(path, frames=72):
    """p = 3: the stator field pattern and the rotor turn 120° per electrical turn."""
    fig = plt.figure(figsize=(8.0, 3.6), dpi=110)
    ax = fig.add_axes([0.0, 0.0, 0.5, 1.0])
    tx = fig.add_axes([0.5, 0.0, 0.5, 1.0])
    tx.axis("off")
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_xlim(-1.9, 1.9)
    ax.set_ylim(-1.9, 1.9)
    ax.add_patch(Circle((0, 0), 1.75, fill=False, lw=10, color="#D5DBE5"))
    dyn = []
    t_e = tx.text(0.05, 0.62, "", fontsize=20, color=BLUE, fontweight="bold")
    t_m = tx.text(0.05, 0.40, "", fontsize=20, color=RED, fontweight="bold")
    tx.text(0.05, 0.80, "p = 3 pole pairs", fontsize=13, color=DARK, fontweight="bold")
    tx.text(0.05, 0.53, "electrical angle (the field)", fontsize=10, color=GREY)
    tx.text(0.05, 0.31, "mechanical angle (the rotor)", fontsize=10, color=GREY)
    tx.text(0.05, 0.12, "3 electrical turns = 1 rotor turn", fontsize=12, color=DARK)

    def draw(i):
        th_e = 1080 * i / frames
        th_m = th_e / 3
        for d in dyn:
            d.remove()
        dyn.clear()
        # rotor: 6 magnets, alternating N (red) / S (blue), iron gap between them
        for k in range(6):
            a0 = th_m + 60 * k + 6
            col = RED if k % 2 == 0 else BLUE
            dyn.append(ax.add_patch(Wedge((0, 0), 1.35, a0, a0 + 48, width=0.22,
                                          color=col)))
        dyn.append(ax.add_patch(Circle((0, 0), 1.13, color="#B7BEC9")))
        mk = np.radians(th_m + 30)
        dyn.append(ax.plot([0, 1.1 * np.cos(mk)], [0, 1.1 * np.sin(mk)], color=DARK,
                           lw=3)[0])
        # stator field: 3 N–S pairs on the ring, turning at the same mechanical speed
        for k in range(6):
            a = np.radians(th_m + 30 + 60 * k)
            lab = "S" if k % 2 == 0 else "N"
            dyn.append(ax.text(1.75 * np.cos(a), 1.75 * np.sin(a), lab, ha="center",
                               va="center", fontsize=11, fontweight="bold",
                               color=BLUE if lab == "S" else RED))
        t_e.set_text(f"{th_e:5.0f}°")
        t_m.set_text(f"{th_m:5.0f}°")
        return []

    anim = FuncAnimation(fig, draw, frames=frames, blit=False)
    anim.save(path, writer=PillowWriter(fps=12))
    plt.close(fig)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    rotating_field(os.path.join(OUT, "c03s_field.gif"))
    electrical_vs_mechanical(os.path.join(OUT, "c03s_elec_mech.gif"))
    print("ok")
