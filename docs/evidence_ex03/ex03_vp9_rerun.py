"""One-off (P2 Ex 3b): re-run VP9 only and build codec_wars_final.json.

Why: in the full 20 s run (codec_wars_results.json) VP9 overshot the
1000 kbps target by +49 %, so its VMAF was not "at the same bitrate". The
VP9 2-pass options were fixed in ffmpeg_worker.py (see
docs/exercise3_codec_comparison.md) and only VP9 is measured again, with the
same settings otherwise: same source/segment/target, 8 CPUs / 8 threads /
2048 PIDs (docker-compose.ex03-final.yml), same client calls and timing as
POST /video/encode-compare.

Run inside the API container, with the worker on the 8-CPU override:
  docker compose run --rm -v "<repo>/docs/evidence_ex03:/evidence" api \
      python /evidence/ex03_vp9_rerun.py
"""
import json
import time
from pathlib import Path

from app.routers.video import (_ENCODER_INFO, BITRATE_TOLERANCE, EncodeCodec)
from services.ffmpeg_client import get_ffmpeg_client

EVIDENCE = Path("/evidence")
FULL_RUN = EVIDENCE / "codec_wars_results.json"      # raw response of the full run
RERUN = EVIDENCE / "codec_wars_vp9_rerun.json"         # raw VP9 row of this run
FINAL = EVIDENCE / "codec_wars_final.json"             # what generate_chart.py reads

# Library versions from encoder_versions.txt (dpkg-query in the worker image)
ENCODER_VERSIONS = {
    "h264": "x264 0.164.3095", "vp8": "libvpx 1.12.0", "vp9": "libvpx 1.12.0",
    "hevc": "x265 3.5", "av1_svt": "SVT-AV1 1.4.1",
}


def measure_vp9(full):
    """Encode + VMAF VP9 exactly like encode_compare() does for one codec."""
    client = get_ffmpeg_client()
    info_w = client.get_codecs()
    threads, cpus = info_w.get("encode_threads"), info_w.get("cpu_limit")
    if (threads, cpus) != (full["encode_threads"], full["cpu_limit"]):
        raise SystemExit(f"worker budget {threads} threads / {cpus} CPUs differs from "
                         f"the full run ({full['encode_threads']} / {full['cpu_limit']})")
    video, start, duration = full["source_video"], full["start"], full["duration"]
    bitrate = full["target_bitrate_kbps"]
    info = _ENCODER_INFO[EncodeCodec.vp9]
    started = time.monotonic()
    output_path = client.encode_video(video, "vp9", start, duration, bitrate)
    encoding_time = time.monotonic() - started
    try:
        output_size = output_path.stat().st_size
        scores = client.vmaf(output_path, video, start, duration)
    finally:
        output_path.unlink(missing_ok=True)
    video_kbps = scores["video_bytes"] * 8 / duration / 1000
    return {
        "codec": "vp9", "encoder": info.encoder, "preset": info.preset,
        "rate_control": info.rate_control, "threads": info.threads_option.format(n=threads),
        "container": info.container, "encoding_time_s": round(encoding_time, 1),
        "output_size_bytes": output_size, "video_bytes": scores["video_bytes"],
        "video_bitrate_kbps": round(video_kbps, 1),
        "bitrate_deviation_pct": round((video_kbps - bitrate) / bitrate * 100, 1),
        "bitrate_off_target": abs(video_kbps - bitrate) > BITRATE_TOLERANCE * bitrate,
        "vmaf_mean": round(scores["vmaf_mean"], 2), "vmaf_min": round(scores["vmaf_min"], 2),
        "vmaf_harmonic_mean": round(scores["vmaf_harmonic_mean"], 2),
        "frames": scores["frames"],
    }


def main():
    full = json.loads(FULL_RUN.read_text(encoding="utf-8"))
    measured_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    vp9 = measure_vp9(full)
    RERUN.write_text(json.dumps({"measured_at": measured_at, "result": vp9}, indent=2),
                     encoding="utf-8")
    print(json.dumps(vp9, indent=2))

    final = dict(full)
    old = [r for r in full["results"] if r["codec"] == "vp9"]
    final["results"] = [vp9 if r["codec"] == "vp9" else r for r in full["results"]]
    for row in final["results"]:
        row["encoder_version"] = ENCODER_VERSIONS[row["codec"]]
    final["pids_limit"] = 2048
    final["measured_at"] = (f"full run 2026-12-20T23:23:19Z-23:27:15Z; "
                            f"VP9 re-run {measured_at}")
    final["replaced_rows"] = [{
        "row": old[0],
        "reason": ("VP9 2-pass CBR (-b:v = -minrate = -maxrate) overshot the target by "
                   "+49 %; adding -bufsize 2000k gave a byte-identical file; VP9 changed to "
                   "2-pass VBR (-b:v only, 972 kbps in the plain-ffmpeg test) and measured "
                   "again, same settings otherwise (see docs/exercise3_codec_comparison.md)"),
    }]
    final["sources"] = {"full_run": FULL_RUN.name, "vp9_rerun": RERUN.name,
                        "encoder_versions": "encoder_versions.txt"}
    FINAL.write_text(json.dumps(final, indent=2), encoding="utf-8")
    print(f"written {FINAL.name}")


if __name__ == "__main__":
    main()
