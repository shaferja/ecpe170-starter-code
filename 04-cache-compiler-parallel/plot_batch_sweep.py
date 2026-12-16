#!/usr/bin/env python3
"""Graph batch_benchmark.py CSV files: compute time against batch size.

Each line is one block size from one CSV file. A dot is the median of that
row's trials; the whiskers reach the fastest and slowest trial. Where two
lines' whiskers overlap, the difference between them is within the
run-to-run noise of this machine.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

REQUIRED = {
    "architecture", "vectors", "dim", "queries", "seed", "trials", "block_size",
    "batch_size", "median_compute_ms", "min_ms", "max_ms", "correct", "timed_scope",
}
WORKLOAD = ("architecture", "vectors", "dim", "queries", "seed")
COLORS = ("#257de0", "#f47230", "#00b894")  # fixed order: first series is always blue
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def read_series(path: Path) -> tuple[dict[str, str], list[dict]]:
    """Return the file's workload and one series per block size."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: not a batch_benchmark.py CSV (missing {', '.join(sorted(missing))})")
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path}: no rows")

    workload = {key: rows[0][key] for key in WORKLOAD}
    series: dict[int, dict] = {}
    for row in rows:
        if any(row[key] != workload[key] for key in WORKLOAD):
            raise ValueError(f"{path}: rows describe different workloads")
        if row["correct"] != "PASS":
            raise ValueError(f"{path}: batch {row['batch_size']}, block {row['block_size']} says "
                             f"{row['correct']}; never graph a row that is not PASS")
        median, low, high = (float(row[key]) for key in ("median_compute_ms", "min_ms", "max_ms"))
        if not all(math.isfinite(value) and value > 0 for value in (median, low, high)) or not low <= median <= high:
            raise ValueError(f"{path}: batch {row['batch_size']} needs 0 < min_ms <= median <= max_ms")
        block = int(row["block_size"])
        entry = series.setdefault(block, {
            "label": f"{path.stem}, block {block}", "trials": row["trials"], "points": [],
        })
        entry["points"].append((int(row["batch_size"]), median, low, high))
    for entry in series.values():
        entry["points"].sort()
    workload["timed_scope"] = rows[0]["timed_scope"]
    return workload, list(series.values())


def make_figure(workload: dict[str, str], series: list[dict]):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 6.2))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.84, bottom=0.2)
    fig.suptitle("Compute time vs batch size (lower is faster)", fontsize=16, fontweight="bold",
                 color=TEXT, x=0.1, ha="left", y=0.96)
    trials = sorted({entry["trials"] for entry in series})
    fig.text(0.1, 0.885,
             f"{workload['architecture']} · {workload['vectors']} vectors × {workload['dim']} numbers · "
             f"{workload['queries']} queries · {'/'.join(trials)} trials per point · {workload['timed_scope']}",
             fontsize=9, color=MUTED, ha="left")

    count = len(series)
    for index, (entry, color) in enumerate(zip(series, COLORS)):
        # Nudge each line sideways a little so overlapping whiskers stay visible.
        nudge = 2 ** ((index - (count - 1) / 2) * 0.07)
        xs = [batch * nudge for batch, _, _, _ in entry["points"]]
        medians = [median for _, median, _, _ in entry["points"]]
        below = [median - low for _, median, low, _ in entry["points"]]
        above = [high - median for _, median, _, high in entry["points"]]
        ax.errorbar(xs, medians, yerr=[below, above], color=color, linewidth=2, marker="o",
                    markersize=8, markeredgecolor="white", markeredgewidth=2, capsize=4,
                    elinewidth=1.5, label=entry["label"], zorder=3 + index)

    batches = sorted({batch for entry in series for batch, *_ in entry["points"]})
    ax.set_xscale("log", base=2)
    ax.set_xticks(batches, [str(batch) for batch in batches])
    ax.minorticks_off()
    ax.set_xlabel("Batch size (queries answered together)", color=TEXT)
    ax.set_ylabel(f"Milliseconds to answer all {workload['queries']} queries", color=TEXT)
    ax.tick_params(colors=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.legend(frameon=False, loc="upper right", fontsize=10)
    fig.text(0.1, 0.07,
             "Dot: median of the trials. Whiskers: fastest and slowest trial. Where two whiskers overlap, this "
             "run can't tell the two apart from noise.\nThe y-axis does not start at zero, so small differences "
             "look large. Compute percent changes from the CSV numbers.",
             fontsize=9, color=MUTED, ha="left")
    return fig


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv_files", nargs="+", type=Path, metavar="CSV", help="CSV files saved with --csv")
    parser.add_argument("--save", type=Path, required=True, metavar="PNG", help="where to save the graph")
    args = parser.parse_args()

    try:
        workload, series = None, []
        for path in args.csv_files:
            file_workload, file_series = read_series(path)
            if workload is None:
                workload = file_workload
            elif any(file_workload[key] != workload[key] for key in WORKLOAD):
                parser.error(f"{path} measured a different workload or machine; graph only matching runs")
            series.extend(file_series)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if len(series) > len(COLORS):
        parser.error(f"{len(series)} lines is too many to read; graph at most {len(COLORS)} at a time")

    try:
        fig = make_figure(workload, series)
    except ModuleNotFoundError:
        parser.error("Matplotlib is not installed for this Python. Run: source .venv/bin/activate")
    fig.savefig(args.save, dpi=150)
    print(f"Saved graph: {args.save}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
