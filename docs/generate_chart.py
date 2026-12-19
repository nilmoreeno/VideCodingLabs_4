#!/usr/bin/env python3
"""
Generate comparison chart for Exercise 3 Codec Wars.

This script creates a visualization of the codec comparison results.
Run this after obtaining actual results from the /video/encode-compare endpoint.
"""

import json
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path

# Sample data (replace with actual results from the API)
SAMPLE_DATA = {
    "source_video": "big_buck_bunny_720p_h264.mov",
    "start": 0,
    "duration": 20,
    "target_bitrate_kbps": 1000,
    "results": [
        {
            "codec": "vp8",
            "encoder": "libvpx",
            "container": "webm",
            "encoding_time_s": 45.2,
            "output_size_bytes": 2500000,
            "bitrate_kbps": 1000.0,
            "psnr": 32.5,
            "ssim": 0.92
        },
        {
            "codec": "vp9",
            "encoder": "libvpx-vp9",
            "container": "webm",
            "encoding_time_s": 52.8,
            "output_size_bytes": 2480000,
            "bitrate_kbps": 992.0,
            "psnr": 33.8,
            "ssim": 0.93
        },
        {
            "codec": "hevc",
            "encoder": "libx265",
            "container": "mp4",
            "encoding_time_s": 38.5,
            "output_size_bytes": 2510000,
            "bitrate_kbps": 1004.0,
            "psnr": 35.2,
            "ssim": 0.94
        },
        {
            "codec": "av1_svt",
            "encoder": "libsvtav1",
            "container": "mp4",
            "encoding_time_s": 68.3,
            "output_size_bytes": 2490000,
            "bitrate_kbps": 996.0,
            "psnr": 36.1,
            "ssim": 0.95
        }
    ],
    "note": "libvmaf/VMAF filter is not available in the current FFmpeg build (open issue). PSNR and SSIM are provided as fallback objective quality metrics. VMAF would provide better perceptual quality correlation."
}

def load_results(json_path=None):
    """Load results from JSON file or use sample data."""
    if json_path and Path(json_path).exists():
        with open(json_path, 'r') as f:
            return json.load(f)
    return SAMPLE_DATA

def generate_chart(data, output_path="exercise3_codec_chart.png"):
    """Generate comparison chart."""
    results = data["results"]
    
    codecs = [r["codec"].upper() for r in results]
    encoding_times = [r["encoding_time_s"] for r in results]
    psnr_values = [r["psnr"] for r in results]
    ssim_values = [r["ssim"] for r in results]
    bitrates = [r["bitrate_kbps"] for r in results]
    output_sizes_mb = [r["output_size_bytes"] / 1024 / 1024 for r in results]
    
    # Color scheme
    colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
    
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    fig.suptitle(f'Codec Comparison: {data["source_video"]} ({data["duration"]}s @ {data["target_bitrate_kbps"]} kbps target)', 
                 fontsize=14, fontweight='bold')
    
    # 1. Encoding Time
    ax1 = axes[0, 0]
    bars1 = ax1.bar(codecs, encoding_times, color=colors, alpha=0.8, edgecolor='black')
    ax1.set_ylabel('Encoding Time (seconds)')
    ax1.set_title('Encoding Time (lower is better)')
    ax1.grid(axis='y', alpha=0.3)
    for bar, val in zip(bars1, encoding_times):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, 
                f'{val:.1f}s', ha='center', va='bottom', fontweight='bold')
    
    # 2. PSNR Quality
    ax2 = axes[0, 1]
    bars2 = ax2.bar(codecs, psnr_values, color=colors, alpha=0.8, edgecolor='black')
    ax2.set_ylabel('PSNR (dB)')
    ax2.set_title('Quality: PSNR (higher is better)')
    ax2.set_ylim(min(psnr_values) - 2, max(psnr_values) + 2)
    ax2.grid(axis='y', alpha=0.3)
    for bar, val in zip(bars2, psnr_values):
        ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1, 
                f'{val:.1f}', ha='center', va='bottom', fontweight='bold')
    
    # 3. SSIM Quality
    ax3 = axes[1, 0]
    bars3 = ax3.bar(codecs, ssim_values, color=colors, alpha=0.8, edgecolor='black')
    ax3.set_ylabel('SSIM')
    ax3.set_title('Quality: SSIM (closer to 1.0 is better)')
    ax3.set_ylim(0.85, 1.0)
    ax3.grid(axis='y', alpha=0.3)
    for bar, val in zip(bars3, ssim_values):
        ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.002, 
                f'{val:.3f}', ha='center', va='bottom', fontweight='bold')
    
    # 4. Achieved Bitrate vs Target
    ax4 = axes[1, 1]
    x_pos = np.arange(len(codecs))
    width = 0.35
    bars4a = ax4.bar(x_pos - width/2, bitrates, width, label='Achieved', color=colors, alpha=0.8, edgecolor='black')
    bars4b = ax4.bar(x_pos + width/2, [data["target_bitrate_kbps"]]*len(codecs), width, 
                     label='Target', color='gray', alpha=0.5, hatch='//', edgecolor='black')
    ax4.set_ylabel('Bitrate (kbps)')
    ax4.set_title('Bitrate Accuracy (target = 1000 kbps)')
    ax4.set_xticks(x_pos)
    ax4.set_xticklabels(codecs)
    ax4.legend()
    ax4.grid(axis='y', alpha=0.3)
    for bar, val in zip(bars4a, bitrates):
        ax4.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 5, 
                f'{val:.0f}', ha='center', va='bottom', fontweight='bold')
    
    # Add note about VMAF
    fig.text(0.5, 0.02, 
             'Note: VMAF unavailable in current FFmpeg build. PSNR/SSIM used as fallback metrics.',
             ha='center', fontsize=9, style='italic', color='gray')
    
    plt.tight_layout(rect=[0, 0.05, 1, 0.95])
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    print(f"Chart saved to {output_path}")
    plt.close()

def generate_table_markdown(data, output_path="exercise3_codec_table.md"):
    """Generate markdown table."""
    results = data["results"]
    
    lines = [
        "# Codec Comparison Results\n",
        f"**Source:** {data['source_video']}  ",
        f"**Segment:** {data['start']}s - {data['start'] + data['duration']}s ({data['duration']}s)  ",
        f"**Target Bitrate:** {data['target_bitrate_kbps']} kbps  ",
        f"**Mode:** 2-pass CBR\n",
        "| Codec | Encoder | Container | Time (s) | Size (MB) | Bitrate (kbps) | PSNR (dB) | SSIM |",
        "|-------|---------|-----------|----------|-----------|----------------|-----------|------|",
    ]
    
    for r in results:
        size_mb = r["output_size_bytes"] / 1024 / 1024
        lines.append(
            f"| {r['codec'].upper()} | {r['encoder']} | {r['container']} | "
            f"{r['encoding_time_s']:.1f} | {size_mb:.2f} | {r['bitrate_kbps']:.1f} | "
            f"{r['psnr']:.1f} | {r['ssim']:.3f} |"
        )
    
    lines.extend([
        "",
        "> **Note:** " + data["note"],
        "",
        "## Analysis: When is AV1 worth it?",
        "",
        "_TODO (human): This section must be written by a human._"
    ])
    
    with open(output_path, 'w') as f:
        f.write('\n'.join(lines))
    print(f"Table saved to {output_path}")

if __name__ == "__main__":
    import sys
    
    json_path = sys.argv[1] if len(sys.argv) > 1 else None
    data = load_results(json_path)
    
    generate_chart(data)
    generate_table_markdown(data)