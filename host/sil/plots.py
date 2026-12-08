"""Figure helpers: every figure carries the SIL label in its bottom-left corner."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

LABEL = "SIL: same C source on PC, shed simulated"


def labelled(title: str, nrows: int = 1, ncols: int = 1):
    fig, axes = plt.subplots(nrows, ncols, figsize=(4.2 * ncols + 1.0, 3.6 * nrows + 0.8))
    fig.suptitle(title)
    fig.text(0.01, 0.01, LABEL, ha="left", va="bottom", fontsize=9, color="0.25")
    fig.subplots_adjust(bottom=0.2, top=0.85, wspace=0.35, hspace=0.45)
    return fig, axes


def save(fig, path: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
