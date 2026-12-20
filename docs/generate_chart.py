#!/usr/bin/env python3
"""Chart and table for Exercise 3 (Codec Wars) from MEASURED results only (P2 Ex 3b).

Reads docs/evidence_ex03/codec_wars_final.json (the measured results, see
docs/exercise3_codec_comparison.md for how they were made) and writes:
  - docs/exercise3_codec_chart.png
  - docs/exercise3_codec_table.md

There is no built-in sample data: the earlier version of this script plotted
hard-coded "estimated" numbers that were never measured (see
docs/agent_incidents.md). A missing or incomplete results file is an error.

Usage (needs matplotlib; it is not in the API image):
  python docs/generate_chart.py [results.json]

Chart design: three small multiples (one axis each, never a dual axis),
codecs in the same order on every panel, one hue (a single series per panel,
so no legend), an off-target codec marked with a hatch texture AND a text
label (never color alone).
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                      # files only, no display
import matplotlib.pyplot as plt            # noqa: E402

DOCS = Path(__file__).resolve().parent
DEFAULT_RESULTS = DOCS / "evidence_ex03" / "codec_wars_final.json"
CHART_PATH = DOCS / "exercise3_codec_chart.png"
TABLE_PATH = DOCS / "exercise3_codec_table.md"

# Fields every result row must have; checked so a partial file never plots
REQUIRED = ("codec", "encoder", "encoder_version", "preset", "rate_control", "threads",
            "encoding_time_s", "video_bytes", "video_bitrate_kbps",
            "bitrate_deviation_pct", "bitrate_off_target",
            "vmaf_mean", "vmaf_min", "vmaf_harmonic_mean", "frames")

# Codec display names (labels only)
NAMES = {"h264": "H.264", "vp8": "VP8", "vp9": "VP9", "hevc": "HEVC", "av1_svt": "AV1 (SVT)"}

# Reference palette tokens (dataviz skill, references/palette.md)
SERIES = "#257de0"          # series-1 blue
TEXT = "#191919"            # text-primary
TEXT_2 = "#666666"          # text-secondary
GRID = "#e5e5e5"
BAND = "#efefef"            # neutral band (target tolerance)


def load_results(path):
    """Measured results; raises ValueError if the file is incomplete."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    results = data.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError(f"{path}: no results")
    for row in results:
        missing = [key for key in REQUIRED if row.get(key) is None]
        if missing:
            raise ValueError(f"{path}: {row.get('codec')} is missing {missing}")
    return data


def _label(row):
    """Axis label: codec name + its rate-control passes."""
    passes = row["rate_control"].split(":")[0]          # e.g. "2-pass CBR"
    return f"{NAMES.get(row['codec'], row['codec'])}\n{passes}"


def _bars(ax, rows, values, fmt, title, flagged, inside=False):
    """One horizontal-bar panel; flagged rows are hatched and labelled.

    inside=True puts the value labels inside the bar ends (white), so they do
    not collide with a reference line drawn at the bar ends.
    """
    y = range(len(rows))
    bars = ax.barh(list(y), values, height=0.55, color=SERIES, edgecolor="white",
                   linewidth=2)
    for bar, row in zip(bars, rows):
        if row["codec"] in flagged:
            bar.set_hatch("///")
            bar.set_edgecolor("white")
    for i, value in enumerate(values):
        if inside:
            ax.text(value, i, f"{fmt(value)}  ", va="center", ha="right", color="white",
                    fontsize=9)
        else:
            ax.text(value, i, f" {fmt(value)}", va="center", ha="left", color=TEXT, fontsize=9)
    ax.set_yticks(list(y))
    ax.set_yticklabels([_label(r) for r in rows], color=TEXT, fontsize=9)
    ax.invert_yaxis()                                     # first codec on top
    ax.set_title(title, loc="left", color=TEXT, fontsize=10)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="x", colors=TEXT_2, labelsize=8)
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, max(values) * 1.22)


def generate_chart(data, output_path=CHART_PATH):
    """Three small multiples: VMAF mean, encoding time, achieved video bitrate."""
    rows = data["results"]
    target = data["target_bitrate_kbps"]
    tol = data.get("bitrate_tolerance_pct", 10) / 100
    flagged = {r["codec"] for r in rows if r["bitrate_off_target"]}

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2), sharey=True)
    _bars(axes[0], rows, [r["vmaf_mean"] for r in rows], lambda v: f"{v:.1f}",
          "VMAF mean (0-100, higher is better)", flagged)
    axes[0].set_xlim(0, 100)
    _bars(axes[1], rows, [r["encoding_time_s"] for r in rows], lambda v: f"{v:.1f} s",
          "Encoding time, all passes (s, lower is better)", flagged)
    ax = axes[2]
    _bars(ax, rows, [r["video_bitrate_kbps"] for r in rows], lambda v: f"{v:.0f}",
          f"Achieved video bitrate (kbps, target {target})", flagged, inside=True)
    ax.axvspan(target * (1 - tol), target * (1 + tol), color=BAND, zorder=0)
    ax.axvline(target, color=TEXT_2, linewidth=1, linestyle="--", zorder=1)
    ax.set_xlim(0, max(max(r["video_bitrate_kbps"] for r in rows), target * (1 + tol)) * 1.25)

    cond = (f"{data['source_video']}, {data['start']}-{data['start'] + data['duration']} s, "
            f"{data['width']}x{data['height']}, target {target} kbps (video), "
            f"{data.get('cpu_limit')} CPUs / {data.get('encode_threads')} threads per encoder, "
            f"VMAF {data['vmaf_model']}. Gray band: target ±{tol:.0%}.")
    if flagged:
        cond += f"  Hatched = more than ±{tol:.0%} off target: " + \
                ", ".join(NAMES.get(c, c) for c in sorted(flagged)) + "."
    fig.text(0.01, 0.01, cond, color=TEXT_2, fontsize=8, ha="left", va="bottom", wrap=True)
    fig.suptitle("Codec Wars: same target bitrate, measured (P2 Ex 3)", x=0.01, ha="left",
                 color=TEXT, fontsize=12)
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))
    fig.savefig(output_path, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"Chart saved to {output_path}")


def generate_table_markdown(data, output_path=TABLE_PATH, source=DEFAULT_RESULTS):
    """Markdown table of the measured results (generated, do not edit by hand)."""
    rows = data["results"]
    target = data["target_bitrate_kbps"]
    lines = [
        "# Exercise 3 - Codec Wars: measured results",
        "",
        f"<!-- Generated by docs/generate_chart.py from {Path(source).name}; do not edit by hand. -->",
        "",
        f"**Source:** {data['source_video']}, {data['start']}-{data['start'] + data['duration']} s "
        f"({data['duration']} s, {data['width']}x{data['height']})  ",
        f"**Target:** {target} kbps video for every codec  ",
        f"**Quality:** VMAF, model {data['vmaf_model']}, every frame vs the same source segment "
        f"at source resolution  ",
        f"**Machine budget:** {data.get('cpu_limit')} CPUs, {data.get('encode_threads')} threads per "
        f"encoder  ",
        f"**Measured:** {data.get('measured_at', 'see evidence_ex03/final_run_command.txt')}",
        "",
        "Sizes and bitrates are of the **video stream only**. The files also hold audio "
        "(AAC in MP4, Vorbis in WebM) and container overhead, which differ a lot per codec, "
        "so file sizes are not comparable: audio + overhead = "
        + ", ".join(f"{NAMES.get(r['codec'], r['codec'])} "
                    f"{(r['output_size_bytes'] - r['video_bytes']) * 8 / data['duration'] / 1000:.0f}"
                    for r in rows if r.get("output_size_bytes"))
        + " kbps (see the comparison doc).",
        "",
        "| Codec | Encoder (version) | Preset | Rate control | Threads | Time (s) "
        "| Video size (MB) | Video kbps | Δ target | VMAF mean | VMAF min | VMAF harm. mean |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        flag = " ⚠ off target" if r["bitrate_off_target"] else ""
        lines.append(
            f"| {NAMES.get(r['codec'], r['codec'])} | {r['encoder']} ({r['encoder_version']}) "
            f"| {r['preset']} | {r['rate_control']} | {r['threads']} "
            f"| {r['encoding_time_s']:.1f} | {r['video_bytes'] / 1e6:.2f} "
            f"| {r['video_bitrate_kbps']:.1f} | {r['bitrate_deviation_pct']:+.1f} %{flag} "
            f"| {r['vmaf_mean']:.2f} | {r['vmaf_min']:.2f} | {r['vmaf_harmonic_mean']:.2f} |")
    lines += [
        "",
        f"All {rows[0]['frames']} frames were compared for every codec. "
        "Raw data: [evidence_ex03/](evidence_ex03/). "
        "Method, caveats and the AV1 rate-control difference: "
        "[exercise3_codec_comparison.md](exercise3_codec_comparison.md).",
        "",
    ]
    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print(f"Table saved to {output_path}")


if __name__ == "__main__":
    results_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RESULTS
    measured = load_results(results_path)
    generate_chart(measured)
    generate_table_markdown(measured, source=results_path)
