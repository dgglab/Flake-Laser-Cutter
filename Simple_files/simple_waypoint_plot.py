"""The simplest possible standalone tool for looking at a waypoint path.

Reads either a saved waypoint file or a run log from the "run_data" folder.

Waypoints are (x_um, y_um, laser_on, cut_type), where cut_type is 'fast'
(plain stage move, axis-aligned only) or 'safe' (line scan, any angle).
Three cases get three colours: grey travel, red fast cut, blue line scan.
"""

import ast
import glob
import os
import re

import matplotlib.pyplot as plt

# ======================================================================
# USER SETTINGS -- use ONE of the two options below.
# ======================================================================

# Option 1: a file. The default is the newest .txt in the app's "run_data"
# folder; replace it with a path of your own to look at a particular run.
RUN_DATA = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "run_data"))
_newest = sorted(glob.glob(os.path.join(RUN_DATA, "*.txt")), key=os.path.getmtime)
SOURCE_FILE = _newest[-1] if _newest else ""

# Option 2: paste a path in here and blank SOURCE_FILE above.
# WAYPOINTS = [
#     (0.0, 0.0, False, 'fast'),
#     (5.0, 0.0, True, 'fast'),
#     (5.0, 5.0, True, 'safe'),
#     (0.0, 0.0, True, 'safe'),
# ]

# ======================================================================
FAST_COLOR = "#B04A4A"
SAFE_COLOR = "#2F6FB0"
TRAVEL_COLOR = "#9AA0A6"


def load_waypoints_from_file(path):
    """Find a `WAYPOINTS = [ ... ]` block anywhere in the file"""
    with open(path, "r") as f:
        text = f.read()

    match = re.search(r"WAYPOINTS\s*=\s*\[(.*?)\n\]", text, re.DOTALL)
    if not match:
        raise ValueError(
            f"Could not find a 'WAYPOINTS = [ ... ]' block in {path!r}. "
            "Is this a waypoints export or run-data file from the Flake Cutter app?"
        )
    return ast.literal_eval("[" + match.group(1) + "]")


def plot_waypoints(waypoints):
    if not waypoints:
        raise ValueError("No waypoints to plot.")

    fig, ax = plt.subplots(figsize=(8, 6))
    counts = {"fast": 0, "safe": 0, "travel": 0}

    for i in range(1, len(waypoints)):
        x0, y0 = waypoints[i - 1][0], waypoints[i - 1][1]
        x1, y1, laser_on, cut_type = waypoints[i]

        if cut_type == "safe":
            counts["safe"] += 1
            ax.plot([x0, x1], [y0, y1], color=SAFE_COLOR, linewidth=1.4, linestyle="-", zorder=3)
        elif laser_on:
            counts["fast"] += 1
            ax.plot([x0, x1], [y0, y1], color=FAST_COLOR, linewidth=0.7, linestyle="-", zorder=2)
        else:
            counts["travel"] += 1
            ax.plot([x0, x1], [y0, y1], color=TRAVEL_COLOR, linewidth=0.5, linestyle="--", zorder=1)

    ax.plot([], [], color=FAST_COLOR, linewidth=1.8, linestyle="-",
            label=f"Fast cut ({counts['fast']})")
    ax.plot([], [], color=SAFE_COLOR, linewidth=1.8, linestyle="-",
            label=f"Line scan ({counts['safe']})")
    ax.plot([], [], color=TRAVEL_COLOR, linewidth=1.0, linestyle="--",
            label=f"Travel ({counts['travel']})")

    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X (µm)")
    ax.set_ylabel("Y (µm)")
    ax.set_title(f"Waypoint path -- {len(waypoints)} points")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="best")
    plt.show()


def main():
    if SOURCE_FILE:
        waypoints = load_waypoints_from_file(SOURCE_FILE)
        print(f"Loaded {len(waypoints)} waypoints from {SOURCE_FILE!r}.")
    elif "WAYPOINTS" in globals():
        waypoints = WAYPOINTS
        print(f"Using {len(waypoints)} waypoints pasted directly in this file.")
    else:
        raise SystemExit(f"No .txt file in {RUN_DATA!r}. Save a run first, set "
                         f"SOURCE_FILE to a file, or paste a path into WAYPOINTS.")
    plot_waypoints(waypoints)


if __name__ == "__main__":
    main()
