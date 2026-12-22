"""Encoding ladder (P2 Ex 4): one source segment, several resolution/bitrate rungs.

No FastAPI and no ffmpeg here. run_ladder() only composes the existing
FFmpegClient.encode_video() (P2 Ex 2-3), adding scale, a target bitrate per
rung and a fixed GOP. Each rung is reported through an optional on_progress
callback, so the same loop can later run inside a background job with a
progress bar (P2 Ex 6) without being rewritten.

The renditions are kept in <outputs_dir>/<job_id>/ (./outputs on the host,
git-ignored) together with manifest.json, because P2 Ex 5 packages them as
HLS/DASH. The justification of the ladder is in docs/exercise4_ladder.md.
"""
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rung:
    """One rendition of the ladder: name, frame size and H.264 video bitrate."""
    name: str
    width: int
    height: int
    h264_kbps: int


# 16:9 sizes, even (854 instead of 853.3), also used by POST /video/resolution
RUNG_SIZES = {
    "1080p": (1920, 1080),
    "720p": (1280, 720),
    "480p": (854, 480),
    "360p": (640, 360),
}

# Video bitrates for H.264, highest rung first (see docs/exercise4_ladder.md)
H264_LADDER_KBPS = {"1080p": 4500, "720p": 2500, "480p": 1200, "360p": 700}

LADDER = tuple(Rung(name, *RUNG_SIZES[name], kbps) for name, kbps in H264_LADDER_KBPS.items())

# ASSUMPTIONS, not measured in this repo: bitrate needed for similar quality,
# relative to H.264 (see docs/exercise4_ladder.md). hevc 0.75 follows the
# ratio of the HEVC and H.264 tables of the Apple HLS Authoring Spec, item
# 1.25 (https://developer.apple.com/documentation/http-live-streaming/
# hls-authoring-specification-for-apple-devices); vp9 and av1 have NO
# verified source yet. VP8 is not in the ladder: every rung is MP4 + AAC,
# and VP8 cannot be muxed into MP4.
CODEC_BITRATE_FACTOR = {
    "h264": 1.0,
    "vp9": 0.65,
    "hevc": 0.75,
    "av1_aom": 0.55,
    "av1_svt": 0.55,
}
LADDER_CODECS = tuple(CODEC_BITRATE_FACTOR)

# Keyframe every 2 s in every rung, so the renditions can be cut into
# segments at the same timestamps and switched (HLS/DASH, P2 Ex 5)
GOP_SECONDS = 2
GOP_MIN_FRAMES, GOP_MAX_FRAMES = 1, 600   # same bounds as the worker's "gop"

# every rung, fixed by the worker for ladder outputs: AAC 128 kbit/s downmixed
# to stereo (Apple HLS Authoring Spec item 2.3, see ffmpeg_worker.py)
AUDIO = "aac 128k stereo"


def target_kbps(rung: Rung, codec: str) -> int:
    """Video bitrate of a rung for a codec (H.264 bitrate x codec factor)."""
    return int(round(rung.h264_kbps * CODEC_BITRATE_FACTOR[codec]))


def gop_frames(fps: Optional[float]) -> int:
    """GOP length in frames for a GOP_SECONDS keyframe interval at `fps`.

    Raises:
        ValueError: the frame rate is unknown or not positive.
    """
    if fps is None or fps <= 0:
        raise ValueError("unknown frame rate")
    return max(GOP_MIN_FRAMES, min(GOP_MAX_FRAMES, int(round(fps * GOP_SECONDS))))


MANIFEST_NAME = "manifest.json"

# The only accepted ladder folder name: what new_job_id() makes (uuid4().hex is
# 32 lowercase hex digits). Same rule as OUTPUT_DIR_RE in ffmpeg_worker.py.
LADDER_ID_RE = re.compile(r"ladder_[0-9a-f]{32}")


def new_job_id() -> str:
    """Server-made folder name for one ladder run (the worker only accepts this form)."""
    return f"ladder_{uuid.uuid4().hex}"


def valid_ladder_id(ladder_id: str) -> bool:
    """True if `ladder_id` has the exact form made by new_job_id()."""
    return isinstance(ladder_id, str) and LADDER_ID_RE.fullmatch(ladder_id) is not None


def read_manifest(outputs_dir: Path, ladder_id: str) -> Optional[Dict[str, Any]]:
    """Load <outputs_dir>/<ladder_id>/manifest.json, as written by run_ladder().

    Returns:
        The manifest, or None if this ladder has no manifest.

    Raises:
        ValueError: `ladder_id` is not a "ladder_<32 hex>" name, the manifest
            resolves outside `outputs_dir` (symlink), or its content does not
            belong to this ladder (see _check_manifest()).
        OSError, json.JSONDecodeError: the manifest cannot be read or parsed.
    """
    if not valid_ladder_id(ladder_id):
        raise ValueError("invalid ladder id")
    base = Path(outputs_dir).resolve()
    path = base / ladder_id / MANIFEST_NAME
    if not path.is_file():
        return None
    # the id cannot contain "/" or "..", but the folder or file could be a symlink
    if not path.resolve().is_relative_to(base):
        raise ValueError("manifest outside the outputs folder")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    _check_manifest(manifest, ladder_id)
    return manifest


def _check_manifest(manifest: Any, ladder_id: str) -> None:
    """Refuse a manifest that run_ladder() could not have written for `ladder_id`.

    run_ladder() writes job_id == folder name and each rung path as
    "<job_id>/<file name>" (or null for a skipped/failed rung). Anything else
    (a misplaced manifest, an absolute or "../" path) is never returned.

    Raises:
        ValueError: the manifest's job_id or a rung path does not match.
    """
    if not isinstance(manifest, dict) or manifest.get("job_id") != ladder_id:
        raise ValueError("manifest job_id does not match the ladder id")
    prefix = f"{ladder_id}/"
    for rung in manifest.get("rungs") or []:
        path = rung.get("path") if isinstance(rung, dict) else None
        if path is None:
            continue
        name = path[len(prefix):] if isinstance(path, str) and path.startswith(prefix) else ""
        # a plain file name right inside the ladder folder
        if name in ("", ".", "..") or "/" in name or "\\" in name:
            raise ValueError("rung path is not inside the ladder folder")


def run_ladder(client: Any, video: str, codec: str, start: int, duration: int,
               source_height: Optional[int], fps: Optional[float], outputs_dir: Path,
               job_id: Optional[str] = None,
               on_progress: Optional[Callable[[int, int, Dict[str, Any]], None]] = None
               ) -> Dict[str, Any]:
    """Encode every rung of LADDER, one after the other, and write manifest.json.

    Rungs taller than the source are skipped (no upscaling). A failing rung
    is reported as "failed" (details only in the log) and the other rungs
    still run; the files already encoded are kept.

    Args:
        client: an FFmpegClient (anything with the same encode_video()).
        video: source video file name in /videos.
        codec: one of LADDER_CODECS.
        source_height: height of the source in pixels (None: never skip).
        fps: source frame rate, for the fixed GOP.
        outputs_dir: base folder of the kept renditions.
        job_id: folder name (default: a new "ladder_<hex>").
        on_progress: called as on_progress(done, total, rung_result) after each rung.

    Returns:
        The summary that is also saved as <outputs_dir>/<job_id>/manifest.json.

    Raises:
        ValueError: codec not in LADDER_CODECS or unknown frame rate.
    """
    if codec not in CODEC_BITRATE_FACTOR:
        raise ValueError("codec not supported for the ladder")
    gop = gop_frames(fps)
    job_id = job_id or new_job_id()
    rungs = []
    for done, rung in enumerate(LADDER, start=1):
        name = f"{rung.name}_{codec}.mp4"
        result = {
            "name": rung.name, "width": rung.width, "height": rung.height,
            "target_video_kbps": target_kbps(rung, codec),
            "status": "skipped", "path": None, "size_bytes": None,
            "total_kbps": None, "encode_time_s": None,
        }
        if source_height is None or rung.height <= source_height:
            began = time.monotonic()
            try:
                path = client.encode_video(
                    video, codec, start, duration, bitrate=result["target_video_kbps"],
                    width=rung.width, height=rung.height, gop=gop, container="mp4",
                    output_dir=job_id, output_name=name)
                size = path.stat().st_size
            except Exception:
                logger.exception("ladder %s: rung %s failed", job_id, rung.name)
                result["status"] = "failed"
            else:
                result.update(
                    status="done",
                    path=f"{job_id}/{name}",   # relative to the outputs folder
                    size_bytes=size,
                    # whole file (video + AAC audio) over the segment length
                    total_kbps=round(size * 8 / duration / 1000, 1),
                    encode_time_s=round(time.monotonic() - began, 1),
                )
        rungs.append(result)
        if on_progress is not None:
            on_progress(done, len(LADDER), result)

    summary = {
        "job_id": job_id, "source_video": video, "codec": codec,
        "start": start, "duration": duration, "source_height": source_height,
        "gop_frames": gop, "gop_seconds": GOP_SECONDS, "audio": AUDIO,
        "rungs": rungs,
    }
    if any(r["status"] == "done" for r in rungs):
        folder = Path(outputs_dir) / job_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / MANIFEST_NAME).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
