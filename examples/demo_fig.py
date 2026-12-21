"""Synthetic demo figure (NOT a benchmark case). Defines make_figure()."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def make_figure():
    x = np.linspace(0, 8, 100)
    fig, ax = plt.subplots(figsize=(4.2, 3.0))
    ax.plot(x, np.sin(x), lw=0.3, label="signal A")
    ax.plot(x, 0.6 * np.cos(0.8 * x + 0.5), lw=1.0, ls="--", label="signal B")
    ax.fill_between(x, np.sin(x) - 0.25, np.sin(x) + 0.25, alpha=0.3, color="tab:blue")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Amplitude (a.u.)")
    ax.set_title("Synthetic demo figure")
    ax.legend(fontsize=8)
    ax.grid(True, lw=0.2, alpha=0.6)
    fig.tight_layout()
    return fig
