"""Timing of the two cutting modes, from data/all_measurements.csv.

Fits the models quoted in README.md, writes results.txt and the three figures.
Needs numpy and matplotlib only:

    uv run python speed_analysis/analysis.py
"""

import csv
import itertools
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, NullFormatter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "all_measurements.csv")
FIGURES = os.path.join(HERE, "figures")
RESULTS = os.path.join(HERE, "results.txt")

# The app's own colours for the two modes, and a one-hue ramp for the three
# commanded stage speeds. Both sets were checked for colour-vision deficiency.
FAST = "#B04A4A"
SCAN = "#2F6FB0"
SPEED_COLOUR = {5.0: "#D98585", 50.0: "#B04A4A", 200.0: "#6B2020"}
INK, INK_2, MUTED, GRID = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"

TEXT_COLUMNS = ("kind", "source", "axis")

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 8, "axes.labelsize": 8,
    "axes.edgecolor": INK_2, "axes.linewidth": 0.6, "axes.labelcolor": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.5,
    "xtick.color": INK_2, "ytick.color": INK_2,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "xtick.minor.width": 0.4, "ytick.minor.width": 0.4,
    "legend.frameon": False, "legend.fontsize": 7, "legend.handlelength": 1.8,
    "mathtext.default": "regular",
    "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.facecolor": "white",
})


# ----------------------------------------------------------------------
# Data and fitting
# ----------------------------------------------------------------------

def load(**match):
    """Rows matching every key=value given, as one numpy array per column."""
    with open(DATA, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)
                if all(r[k] == v for k, v in match.items())]
    return {k: np.array([r[k] for r in rows]) if k in TEXT_COLUMNS
            else np.array([float(r[k]) if r[k] else np.nan for r in rows])
            for k in rows[0]}


def fit(columns, y):
    """Ordinary least squares: (coefficients, standard errors, residual SD)."""
    X = np.column_stack(columns)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    s2 = resid @ resid / (len(y) - X.shape[1])
    return beta, np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X))), np.sqrt(s2)


def mean_se(x):
    return x.mean(), x.std(ddof=1) / np.sqrt(len(x))


def analyse():
    r = {}

    # Stage moves. excess = measured - requested, the per-move overhead t0.
    fast = load(kind="fast")
    L, v, t = fast["length_um"], fast["set_speed_um_s"], fast["duration_s"]
    excess = t - L / v
    r["t0_pooled"] = mean_se(excess)
    for vc in (5.0, 50.0, 200.0):
        m = v == vc
        r[f"t0_{vc:g}"] = mean_se(excess[m])
        (c, slope), (se_c, se_slope), sd = fit([np.ones(m.sum()), L[m]], t[m])
        r[f"free_{vc:g}"] = dict(c=c, se_c=se_c, v=1 / slope, se_v=se_slope / slope ** 2,
                                 v_lower=1 / (slope + 2 * se_slope), sd=sd, n=m.sum())

    # Repeats of one setting: how far apart they land.
    groups = {}
    for key, d in zip(zip(v, L), t):
        groups.setdefault(key, []).append(d)
    diffs = np.array([abs(a - b) for g in groups.values()
                      for a, b in itertools.combinations(g, 2)])
    r["repeat_pairs"] = len(diffs)
    r["repeat_within_30ms"] = (diffs < 0.03).mean()
    r["repeat_70_130ms"] = ((diffs >= 0.07) & (diffs <= 0.13)).mean()

    # Shutter, timed only in the 50 um/s run.
    m = ~np.isnan(fast["shutter_open_s"])
    for key, col in (("open", "shutter_open_s"), ("close", "shutter_close_s")):
        x = fast[col][m]
        r[f"shutter_{key}"] = (x.mean(), x.std(ddof=1), x.std(ddof=1) / np.sqrt(len(x)), len(x))

    # Line scans, main run: every angle and integration time.
    scan = load(kind="scan", source="speed_test_log")
    Nt = scan["points"] * scan["integration_s"]
    ts, Ls, ang = scan["duration_s"], scan["length_um"], scan["angle_deg"]
    one = np.ones(len(ts))
    (A, B), (se_A, se_B), sd = fit([one, Nt], ts)
    r["scan_AB"] = dict(A=A, se_A=se_A, B=B, se_B=se_B, sd=sd, n=len(ts))
    beta, se, _ = fit([one, Nt, Ls], ts)
    r["scan_C_main"] = (beta[2], se[2])
    keep = Ls != 20
    beta, se, _ = fit([one[keep], Nt[keep], Ls[keep]], ts[keep])
    r["scan_C_main_no20"] = (beta[2], se[2])
    resid = ts - (A + B * Nt)
    r["angle_resid"] = {a: mean_se(resid[(ang == a) & (Ls == 10)]) for a in (0.0, 30.0, 33.0, 90.0)}

    # Line scans, length test. Every run covers every length, so removing each
    # run's mean leaves the slope unchanged and takes the run offsets out of
    # its error.
    lt = load(source="length_test")
    Ll, tl, run, tau = lt["length_um"], lt["duration_s"], lt["run"], lt["integration_s"]
    Lc, tc = Ll.copy(), tl.copy()
    for k in set(run):
        Lc[run == k] -= Ll[run == k].mean()
        tc[run == k] -= tl[run == k].mean()
    (C,), (se_C,), _ = fit([Lc], tc)
    r["length_C"] = (C, se_C)
    r["length_A"] = tl.mean() - C * Ll.mean()
    r["length_n"] = len(tl)
    r["length_runs"] = len(set(run))
    a, b = tl[tau == 1e-05], tl[tau == 0.01]
    r["tau_diff"] = (a.mean() - b.mean(),
                     np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)), len(a), len(b))
    run_means = [tl[run == k].mean() for k in sorted(set(run))]
    r["run_means_range"] = (min(run_means), max(run_means))

    # Wall clock: time between consecutive cuts that no timed call accounts for.
    # Travel between test slots is modelled with the 50 um/s stage-move fit.
    log = load(source="speed_test_log")
    order = np.argsort(log["n"])
    t0_50 = r["t0_50"][0]
    untimed = {}
    for i, j in zip(order, order[1:]):
        gap = log["t_start_s"][j] - log["t_start_s"][i]
        d = np.hypot(log["x0_um"][j] - log["x1_um"][i], log["y0_um"][j] - log["y1_um"][i])
        timed = (log["duration_s"][i] + np.nan_to_num(log["shutter_close_s"][i])
                 + np.nan_to_num(log["shutter_open_s"][j]))
        untimed.setdefault(f"{log['kind'][i]}->{log['kind'][j]}", []).append(
            gap - timed - (t0_50 + d / 50.0))
    r["untimed"] = {k: (np.mean(x), len(x)) for k, x in untimed.items()}

    return r, fast, scan, lt


def write_results(r):
    f = r["free_5"], r["free_50"], r["free_200"]
    lines = [
        "Stage moves (fast mode), t = t0 + L/v with v the commanded speed",
        f"  t0 pooled, 72 moves        {r['t0_pooled'][0]:.3f} +- {r['t0_pooled'][1]:.3f} s",
    ]
    for vc, free in zip((5, 50, 200), f):
        t0, se = r[f"t0_{vc}"]
        lines.append(f"  t0 at {vc:>3} um/s, n={free['n']}      {t0:.3f} +- {se:.3f} s")
    lines += ["", "Stage moves, t = t0 + L/v with v free"]
    for vc, free in zip((5, 50, 200), f):
        lines.append(f"  commanded {vc:>3} um/s: v = {free['v']:.2f} +- {free['se_v']:.2f} um/s, "
                     f"2-sigma lower bound {free['v_lower']:.0f} um/s, t0 = {free['c']:.3f} "
                     f"+- {free['se_c']:.3f} s, residual SD {free['sd']:.3f} s")
    lines += [
        f"  repeat pairs within 30 ms: {100 * r['repeat_within_30ms']:.0f}%, "
        f"70-130 ms apart: {100 * r['repeat_70_130ms']:.0f}%  ({r['repeat_pairs']} pairs)",
        "",
        "Shutter (50 um/s run)",
    ]
    for key, name in (("open", "SetRaman"), ("close", "SetVideo")):
        mean, sd, sem, n = r[f"shutter_{key}"]
        lines.append(f"  {name}: {mean:.3f} s, SD {sd:.3f} s, SEM {sem:.3f} s, n={n}")
    s = r["scan_AB"]
    C, se_C = r["length_C"]
    lines += [
        "",
        "Line scans, main run, t = A + B*N*tau",
        f"  A = {s['A']:.2f} +- {s['se_A']:.2f} s, B = {s['B']:.2f} +- {s['se_B']:.2f}, "
        f"residual SD {s['sd']:.2f} s, n={s['n']}",
        f"  adding a length term: C = {r['scan_C_main'][0]:.4f} +- {r['scan_C_main'][1]:.4f} s/um; "
        f"without the 20 um scans C = {r['scan_C_main_no20'][0]:.4f} +- {r['scan_C_main_no20'][1]:.4f} s/um",
        "  residual by angle at L = 10 um (mean +- SEM): " + ", ".join(
            f"{a:g} deg {m:+.2f} +- {se:.2f} s" for a, (m, se) in r["angle_resid"].items()),
        "",
        f"Line scans, length test ({r['length_n']} scans in {r['length_runs']} runs), t = A + C*L",
        f"  A = {r['length_A']:.2f} s, C = {C:.4f} +- {se_C:.4f} s/um (1/C = {1 / C:.0f} um/s)",
        f"  tau 10 us minus tau 10 ms: {r['tau_diff'][0]:+.2f} +- {r['tau_diff'][1]:.2f} s "
        f"(n={r['tau_diff'][2]}, {r['tau_diff'][3]})",
        f"  run means span {r['run_means_range'][0]:.2f} to {r['run_means_range'][1]:.2f} s",
        "",
        "Untimed time between consecutive cuts (mean)",
    ]
    for k, (m, n) in r["untimed"].items():
        lines.append(f"  {k:12s} {m:+.3f} s  (n={n})")
    c50 = r["t0_50"][0]
    shut = r["shutter_open"][0] + r["shutter_close"][0]
    A_len = r["length_A"]
    lines += [
        "",
        "Crossover lengths at 50 um/s (extrapolated)",
        f"  isolated fast cut = line scan at L = {(A_len - shut - c50) / (1 / 50 - C):.0f} um",
        f"  chained fast cut  = line scan at L = {(A_len - c50) / (1 / 50 - C):.0f} um",
        f"  re-cut length that costs one shutter cycle at 50 um/s: {shut * 50:.0f} um",
    ]
    text = "\n".join(lines) + "\n"
    with open(RESULTS, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


# ----------------------------------------------------------------------
# Figures
# ----------------------------------------------------------------------

def _plain_log(ax, x=True, y=True):
    fmt = FuncFormatter(lambda val, _: f"{val:g}")
    for on, axis in ((x, ax.xaxis), (y, ax.yaxis)):
        if on:
            axis.set_major_formatter(fmt)
            axis.set_minor_formatter(NullFormatter())


def _panel(ax, letter):
    ax.text(-0.13, 1.03, letter, transform=ax.transAxes, fontsize=9,
            fontweight="bold", color=INK, va="bottom")


def _curve(ax, x, y, lo, hi, **kw):
    """Full strength over the measured range, faded where it is extrapolated."""
    inside = (x >= lo) & (x <= hi)
    ax.plot(x[inside], y[inside], **kw)
    kw.pop("label", None)
    faded = dict(kw, alpha=0.4, linewidth=kw.get("linewidth", 1.0) * 0.8)
    ax.plot(x[x <= lo], y[x <= lo], **faded)
    ax.plot(x[x >= hi], y[x >= hi], **faded)


def figure_stage_moves(r, fast):
    L, v, t, axis = fast["length_um"], fast["set_speed_um_s"], fast["duration_s"], fast["axis"]
    offset = np.where(axis == "X", 0.955, 1.045)   # X and Y moves side by side
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.0, 2.9))

    for vc, colour in SPEED_COLOUR.items():
        m = v == vc
        a.scatter(L[m] / vc * offset[m], t[m], s=13, color=colour, edgecolor="white",
                  linewidth=0.4, zorder=3, label=f"{vc:g} µm/s")
        b.scatter(L[m] * offset[m], L[m] / t[m], s=13, color=colour, edgecolor="white",
                  linewidth=0.4, zorder=3)

    tr = np.logspace(-2.4, 0.9, 200)
    t0 = r["t0_pooled"][0]
    a.plot(tr, tr, color=MUTED, linestyle="--", linewidth=0.9, label="$L/v$, no overhead")
    a.plot(tr, t0 + tr, color=INK, linewidth=1.1, label=f"$t_0 + L/v$, $t_0$ = {t0:.2f} s")
    a.set(xscale="log", yscale="log", xlim=(0.006, 6), ylim=(0.1, 6),
          yticks=[0.1, 0.2, 0.5, 1, 2, 5],
          xlabel="Requested duration $L/v$ (s)", ylabel="Measured duration $t$ (s)")
    a.legend(loc="upper left")

    Lg = np.logspace(0, np.log10(300), 200)
    for vc, colour in SPEED_COLOUR.items():
        t0v = r[f"t0_{vc:g}"][0]
        b.axhline(vc, color=colour, linestyle=":", linewidth=0.7, alpha=0.7, zorder=1)
        _curve(b, Lg, Lg / (t0v + Lg / vc), 2, 20, color=colour, linewidth=1.1, zorder=2)
        b.text(330, vc, f"{vc:g} µm/s", color=INK_2, fontsize=7, va="center")
    b.set(xscale="log", yscale="log", xlim=(1, 300), ylim=(1, 300),
          xlabel="Line length $L$ (µm)", ylabel="Effective speed $L/t$ (µm/s)")

    for ax, letter in ((a, "a"), (b, "b")):
        _plain_log(ax)
        _panel(ax, letter)
    fig.tight_layout(w_pad=3)
    fig.savefig(os.path.join(FIGURES, "fig1_stage_moves.png"))
    plt.close(fig)


def figure_line_scans(r, scan, lt):
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.0, 2.9))

    Nt, ts, Ls, ang = (scan["points"] * scan["integration_s"], scan["duration_s"],
                       scan["length_um"], scan["angle_deg"])
    for (angle, marker), dx in zip((("0", "o"), ("30", "s"), ("33", "^"), ("90", "D")),
                                   (-0.06, -0.02, 0.02, 0.06)):
        m = (ang == float(angle)) & (Ls == 10)
        a.scatter(Nt[m] + dx, ts[m], s=14, marker=marker, color=SCAN, edgecolor="white",
                  linewidth=0.4, zorder=3, label=f"{angle}°")
    x = np.linspace(0, 4.3, 50)
    s = r["scan_AB"]
    a.plot(x, x, color=MUTED, linestyle="--", linewidth=0.9, label=r"requested, $N\tau$")
    a.plot(x, s["A"] + s["B"] * x, color=INK, linewidth=1.1, label=r"$A + B\,N\tau$")
    a.set(xlim=(-0.15, 4.3), ylim=(0, 20), yticks=range(0, 21, 5),
          xlabel=r"Requested integration $N\tau$ (s)", ylabel="Line-scan duration $t$ (s)")
    a.legend(loc="upper left", ncol=3, columnspacing=1.0)

    Ll, tl, tau = lt["length_um"], lt["duration_s"], lt["integration_s"]
    for tv, face, dx, label in ((0.01, SCAN, 0.955, "τ = 10 ms"),
                                (1e-05, "white", 1.045, "τ = 10 µs")):
        m = tau == tv
        b.scatter(Ll[m] * dx, tl[m], s=14, facecolor=face, edgecolor=SCAN,
                  linewidth=0.8, zorder=3, label=label)
    Lg = np.logspace(np.log10(1.5), np.log10(150), 100)
    C = r["length_C"][0]
    _curve(b, Lg, r["length_A"] + C * Lg, 2, 100, color=INK, linewidth=1.1,
           label=r"$A + C\,L$")
    b.set(xscale="log", xlim=(1.5, 150), ylim=(0, 12), xticks=[2, 5, 10, 20, 50, 100],
          xlabel="Line length $L$ (µm)", ylabel="Line-scan duration $t$ (s)")
    b.legend(loc="lower right")
    _plain_log(b, y=False)

    for ax, letter in ((a, "a"), (b, "b")):
        _panel(ax, letter)
    fig.tight_layout(w_pad=3)
    fig.savefig(os.path.join(FIGURES, "fig2_line_scans.png"))
    plt.close(fig)


def figure_segment_cost(r):
    fig, ax = plt.subplots(figsize=(3.6, 2.9))
    Lg = np.logspace(0, 2, 200)
    c50 = r["t0_50"][0]
    shut = r["shutter_open"][0] + r["shutter_close"][0]
    curves = (
        (r["length_A"] + r["length_C"][0] * Lg, 100, SCAN, "-",
         "line scan, $N\\tau$ ≤ 0.02 s", "line scan"),
        (shut + c50 + Lg / 50, 20, FAST, "--",
         "fast move, shutter opened and closed", "isolated"),
        (c50 + Lg / 50, 20, FAST, "-",
         "fast move, laser already on", "chained"),
    )
    for y, hi, colour, style, label, tag in curves:
        _curve(ax, Lg, y, 2, hi, color=colour, linestyle=style, linewidth=1.3, label=label)
        ax.text(108, y[-1], tag, color=INK_2, fontsize=7, va="center")
    ax.set(xscale="log", yscale="log", xlim=(1, 100), ylim=(0.1, 20),
           yticks=[0.1, 0.3, 1, 3, 10],
           xlabel="Segment length $L$ (µm), fast moves at 50 µm/s",
           ylabel="Time per segment (s)")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02))
    _plain_log(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(FIGURES, "fig3_segment_cost.png"))
    plt.close(fig)


def main():
    os.makedirs(FIGURES, exist_ok=True)
    r, fast, scan, lt = analyse()
    write_results(r)
    figure_stage_moves(r, fast)
    figure_line_scans(r, scan, lt)
    figure_segment_cost(r)


if __name__ == "__main__":
    main()
