"""Video endpoints (S2 MPEG-4 lab).

GET  /video/list            names of the source videos in /videos and /uploads
POST /video/resolution      re-encode a segment of a video at another resolution (Ex 2)
POST /video/chroma          re-encode a segment with 4:4:4 / 4:2:2 / 4:2:0 chroma (Ex 3)
POST /video/chroma/compare  sizes of the same segment in the three modes (Ex 3)
GET  /video/info            codec, profile/level, bitrate, fps, pix_fmt... via ffprobe (Ex 4)
POST /video/bbb-container   20 s cut + AAC mono / MP3 stereo / AC3 tracks in one MP4 (Ex 5)
POST /video/encode          transcode to VP8, VP9, HEVC, AV1 (P2 Ex 2)
POST /video/encode-compare  codec comparison at same bitrate (P2 Ex 3)
POST /video/ladder          encoding ladder 1080p/720p/480p/360p, kept in ./outputs (P2 Ex 4)
GET  /video/ladder/{id}     manifest.json of an existing ladder (P2 Ex 7)
POST /video/hls-package     package ladder renditions as HLS (P2 Ex 5)
POST /video/upload          upload a video to /uploads, max 200 MB, ffprobe-checked (P2 Ex 6)
POST /video/job/encode      start single encode job (P2 Ex 6)
POST /video/job/ladder      start encoding ladder job (P2 Ex 6)
GET  /video/jobs            list all encoding jobs (P2 Ex 6)
GET  /video/job/{job_id}    get job status (P2 Ex 6)

Source videos are referenced by plain file name only and resolved inside
/videos (mounted read-only), then /uploads (GUI uploads). FFmpeg runs only in the worker.
"""
import json
import os
import re
import shutil
import time
import uuid
from enum import Enum
from pathlib import Path
from typing import NamedTuple, Optional

from fastapi import APIRouter, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.errors import logger, public_error
from app.limits import image_job, MAX_VIDEO_UPLOAD_BYTES
from app.schemas import (ChromaCompareResponse, ChromaModeResult, VideoInfoResponse,
                         VideoListResponse, VideoTracksResponse, MotionVectorsResponse,
                         YUVHistogramResponse, GOPInfoResponse, GOPCompareParams,
                         GOPCompareResult, GOPCompareResponse, AudioTracksResponse,
                         CodecsResponse, CodecAvailability, FilterAvailability,
                         VideoEncodeResponse, EncodeComparisonResponse,
                         EncodeComparisonResult, LadderResponse,
                         HLSPackageResponse, HLSRendition)
from services.ffmpeg_client import (get_ffmpeg_client, list_videos, resolve_video, uploads_dir,
                                    valid_video_name, WorkerUnavailableError)
from services.ladder import LADDER_CODECS, RUNG_SIZES, read_manifest, run_ladder, valid_ladder_id
from services.video_info import summarize_probe
from services.job_manager import get_job_manager, Job

router = APIRouter(prefix="/video", tags=["video"])

# Same limits as the worker's /video/resize operation (ffmpeg_worker.py)
WIDTH_MIN, WIDTH_MAX = 64, 3840
HEIGHT_MIN, HEIGHT_MAX = 64, 2160
START_MAX_S = 86_400
DURATION_MAX_S = 30


class ResolutionPreset(str, Enum):
    """Common 16:9 resolutions (854 instead of 853.3 so the width is even)."""
    p360 = "360p"
    p480 = "480p"
    p720 = "720p"
    p1080 = "1080p"


# Same sizes as the encoding ladder rungs (P2 Ex 4), defined once in services/ladder.py
PRESET_SIZES = {preset: RUNG_SIZES[preset.value] for preset in ResolutionPreset}


def _remove_file(path: Path) -> None:
    """Background task: delete the temporary output once it has been sent."""
    path.unlink(missing_ok=True)


@router.get("/list", response_model=VideoListResponse)
def video_list() -> VideoListResponse:
    """List the source videos that can be passed as `video` to other endpoints."""
    return VideoListResponse(videos=list_videos())


@router.get("/codecs", response_model=CodecsResponse)
def video_codecs() -> CodecsResponse:
    """Report which target codecs (VP8, VP9, H.265, AV1) and VMAF the worker supports.

    The worker caches the result of `ffmpeg -encoders` and `ffmpeg -filters`
    at startup, so this endpoint is fast and does not run ffmpeg per request.
    """
    try:
        result = get_ffmpeg_client().get_codecs()
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)
    return CodecsResponse(
        codecs=CodecAvailability(**result["codecs"]),
        filters=FilterAvailability(**result["filters"]),
    )


# ============================================================
# P2 Ex 2: POST /video/encode - transcode to VP8, VP9, HEVC, AV1
# ============================================================

class EncodeCodec(str, Enum):
    """Target video codecs for encoding (whitelist; checked against worker availability)."""
    h264 = "h264"   # P2 Ex 4 (ladder default)
    vp8 = "vp8"
    vp9 = "vp9"
    hevc = "hevc"
    av1_aom = "av1_aom"
    av1_svt = "av1_svt"


# Codec to output extension mapping (must match worker's _ENCODE_CODEC_OPTS)
_ENCODE_CODEC_EXT = {
    EncodeCodec.h264: ".mp4",
    EncodeCodec.vp8: ".webm",
    EncodeCodec.vp9: ".webm",
    EncodeCodec.hevc: ".mp4",
    EncodeCodec.av1_aom: ".mp4",
    EncodeCodec.av1_svt: ".mp4",
}

# Encoder descriptions for the response
_ENCODE_CODEC_DESC = {
    EncodeCodec.h264: "libx264 (H.264), preset veryfast, CRF 23, yuv420p",
    EncodeCodec.vp8: "libvpx (VP8), CRF 30, 1M bitrate, deadline good, cpu-used 2",
    EncodeCodec.vp9: "libvpx-vp9 (VP9), CRF 30, 1M bitrate, deadline good, cpu-used 2",
    EncodeCodec.hevc: "libx265 (HEVC), preset veryfast, CRF 28, yuv420p",
    EncodeCodec.av1_aom: "libaom-av1 (AV1), cpu-used 4, CRF 35, yuv420p",
    EncodeCodec.av1_svt: "libsvtav1 (AV1), preset 10, CRF 40, yuv420p",
}


@router.post(
    "/encode",
    response_class=FileResponse,
    responses={200: {"content": {"video/webm": {}, "video/mp4": {}},
                     "description": "The re-encoded segment as a WebM/MP4 download"}},
)
@image_job
def encode_video(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    codec: EncodeCodec = Query(..., description="Target codec: vp8, vp9, hevc, av1_aom, av1_svt"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(10, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (max 30)"),
    bitrate: Optional[int] = Query(None, ge=50, le=50000,
                                   description="Target bitrate in kbps for 2-pass CBR (optional)"),
):
    """Encode a segment of a source video into VP8, VP9, HEVC, or AV1.

    The segment [start, start + duration) is encoded with the selected codec
    using fixed encoder settings (see GET /video/codecs for availability).
    VP8/VP9 output is WebM; HEVC/AV1 output is MP4 with AAC audio.
    Optional bitrate enables 2-pass CBR encoding for consistent bitrate.
    The temporary file is deleted after it has been sent.
    """
    source = _source_video(video)
    client = get_ffmpeg_client()

    # Check codec availability before starting the job
    try:
        codecs_info = client.get_codecs()
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)

    if not codecs_info["codecs"].get(codec.value, False):
        raise HTTPException(400, f"Codec '{codec.value}' is not available in the worker")

    try:
        output_path = client.encode_video(source.name, codec.value, start, duration, bitrate)
    except Exception as e:
        raise public_error(502, "Video encoding failed", e)

    ext = _ENCODE_CODEC_EXT[codec]
    media_type = "video/webm" if ext == ".webm" else "video/mp4"
    return FileResponse(
        output_path,
        media_type=media_type,
        filename=f"{source.stem}_{codec.value}{ext}",
        background=BackgroundTask(_remove_file, output_path),
    )


# ============================================================
# P2 Ex 3: POST /video/encode-compare - Codec Wars comparison
# ============================================================

# Codecs compared in Exercise 3 (VP8, VP9, HEVC, AV1-SVT) plus H.264 as a
# reference (P2 Ex 3b), with the worker's bitrate options (bitrate set).
COMPARE_CODECS = [EncodeCodec.h264, EncodeCodec.vp8, EncodeCodec.vp9,
                  EncodeCodec.hevc, EncodeCodec.av1_svt]


class _EncoderInfo(NamedTuple):
    """How the worker encodes one codec at a target bitrate (P2 Ex 3b).

    Describes _ENCODE_CODEC_OPTS_CBR / _thread_args in ffmpeg_worker.py (a
    test checks they still match). Presets and rate control differ per
    codec; both strongly affect encoding time and quality.
    """
    encoder: str
    preset: str
    rate_control: str
    threads_option: str      # "{n}" = the worker's ENCODE_THREADS
    container: str


_ENCODER_INFO = {
    EncodeCodec.h264: _EncoderInfo(
        "libx264", "-preset veryfast",
        "2-pass ABR, VBV capped: -b:v = -maxrate = target, -bufsize 2x target",
        "-threads {n}", "mp4"),
    EncodeCodec.vp8: _EncoderInfo(
        "libvpx", "-deadline good -cpu-used 2",
        "2-pass CBR: -b:v = -minrate:v = -maxrate:v = target",
        "-threads {n}", "webm"),
    EncodeCodec.vp9: _EncoderInfo(
        "libvpx-vp9", "-deadline good -cpu-used 2",
        "2-pass VBR: -b:v = target (CBR overshot by +49 % on BBB 20 s)",
        "-threads {n}", "webm"),
    EncodeCodec.hevc: _EncoderInfo(
        "libx265", "no -preset given: x265 default (medium)",
        "2-pass ABR, VBV capped: bitrate = vbv-maxrate = target, vbv-bufsize 2x target",
        "-x265-params pools={n}", "mp4"),
    EncodeCodec.av1_svt: _EncoderInfo(
        "libsvtav1", "-preset 10",
        "1-pass VBR: -b:v = target (ffmpeg 5.1 libsvtav1 has no 2-pass; "
        "SVT-AV1 1.4.1 refuses CBR in random-access mode)",
        "-svtav1-params lp={n}", "mp4"),
}

# Achieved video bitrate further than this from the target: flagged, the
# VMAF comparison is then not at "the same bitrate"
BITRATE_TOLERANCE = 0.10

# libvmaf's default model in the worker's VMAF build (ffmpeg-vmaf -h filter=libvmaf)
VMAF_MODEL = "vmaf_v0.6.1 (libvmaf default)"


@router.post("/encode-compare", response_model=EncodeComparisonResponse)
@image_job
def encode_compare(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(20, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (default 20 for BBB)"),
    bitrate: int = Query(1000, ge=50, le=50000,
                         description="Target bitrate in kbps for all codecs"),
) -> EncodeComparisonResponse:
    """Codec Wars: H.264, VP8, VP9, HEVC and AV1 (SVT) at the same target bitrate.

    For each codec: encode of the segment at the target bitrate (2-pass,
    1-pass VBR for AV1, see _ENCODER_INFO; wall-clock time measured
    here), then VMAF of the encode against the same segment of the source
    at the source resolution (worker /video/vmaf, libvmaf default model).
    The encode is deleted once measured.

    Every step must succeed (P2 Ex 3b): a failed encode or VMAF measurement
    answers 502 with a generic message; no score is ever left empty or
    made up. Long: run it once for the final measurement, not per request.
    """
    source = _source_video(video)
    client = get_ffmpeg_client()

    # Check codec and libvmaf availability before starting
    try:
        codecs_info = client.get_codecs()
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)
    for codec in COMPARE_CODECS:
        if not codecs_info["codecs"].get(codec.value, False):
            raise HTTPException(400, f"Codec '{codec.value}' is not available in the worker")
    threads = codecs_info.get("encode_threads")
    if not codecs_info["filters"].get("libvmaf", False):
        raise HTTPException(503, "VMAF (libvmaf) is not available in the worker")

    results = []
    width = height = 0
    for codec in COMPARE_CODECS:
        info = _ENCODER_INFO[codec]
        started = time.monotonic()
        try:
            output_path = client.encode_video(source.name, codec.value, start, duration, bitrate)
        except Exception as e:
            raise public_error(502, f"Video encoding failed for {codec.value}", e)
        encoding_time = time.monotonic() - started

        try:
            output_size = output_path.stat().st_size
            scores = client.vmaf(output_path, source.name, start, duration)
        except Exception as e:
            raise public_error(502, f"VMAF measurement failed for {codec.value}", e)
        finally:
            output_path.unlink(missing_ok=True)

        width, height = scores["width"], scores["height"]
        video_kbps = scores["video_bytes"] * 8 / duration / 1000
        results.append(EncodeComparisonResult(
            codec=codec.value,
            encoder=info.encoder,
            preset=info.preset,
            rate_control=info.rate_control,
            threads=info.threads_option.format(n=threads) if threads else "encoder default",
            container=info.container,
            encoding_time_s=round(encoding_time, 1),
            output_size_bytes=output_size,
            video_bytes=scores["video_bytes"],
            video_bitrate_kbps=round(video_kbps, 1),
            bitrate_deviation_pct=round((video_kbps - bitrate) / bitrate * 100, 1),
            bitrate_off_target=abs(video_kbps - bitrate) > BITRATE_TOLERANCE * bitrate,
            vmaf_mean=round(scores["vmaf_mean"], 2),
            vmaf_min=round(scores["vmaf_min"], 2),
            vmaf_harmonic_mean=round(scores["vmaf_harmonic_mean"], 2),
            frames=scores["frames"],
        ))

    return EncodeComparisonResponse(
        source_video=source.name,
        start=start,
        duration=duration,
        target_bitrate_kbps=bitrate,
        width=width,
        height=height,
        vmaf_model=VMAF_MODEL,
        encode_threads=threads,
        cpu_limit=codecs_info.get("cpu_limit"),
        bitrate_tolerance_pct=round(BITRATE_TOLERANCE * 100),
        results=results,
    )


# ============================================================
# P2 Ex 4: POST /video/ladder - encoding ladder
# ============================================================

LADDER_DURATION_DEFAULT_S = 10
VP8_LADDER_MESSAGE = ("vp8 is not supported for the ladder: every rung is MP4 + AAC "
                      "and VP8 cannot be stored in MP4. Use h264, vp9, hevc, av1_aom or av1_svt.")


@router.post("/ladder", response_model=LadderResponse)
@image_job
def encoding_ladder(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    codec: EncodeCodec = Query(EncodeCodec.h264,
                               description="h264 (default), vp9, hevc, av1_aom or av1_svt"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(LADDER_DURATION_DEFAULT_S, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (max 30)"),
) -> LadderResponse:
    """Encode one segment as an encoding ladder: 1080p, 720p, 480p and 360p.

    Every rung is MP4 (video 2-pass at the rung's bitrate + AAC 128k) with a
    keyframe every 2 s, so the rungs can be packaged together as HLS/DASH.
    Rungs taller than the source are skipped (no upscaling). The renditions
    are kept in ./outputs/<job_id>/ with a manifest.json; the response lists
    each rung's path relative to ./outputs. Ladder and justification:
    docs/exercise4_ladder.md.
    """
    if codec.value not in LADDER_CODECS:
        raise HTTPException(422, VP8_LADDER_MESSAGE)
    source = _source_video(video)
    client = get_ffmpeg_client()

    try:
        available = client.get_codecs()["codecs"].get(codec.value, False)
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)
    if not available:
        raise HTTPException(400, f"Codec '{codec.value}' is not available in the worker")

    # Source height (no upscaling) and frame rate (fixed 2 s GOP)
    try:
        summary = summarize_probe(client.probe_video(source.name))
    except Exception as e:
        raise public_error(502, "Video probe failed", e)
    stream = summary["video"] or {}
    if not stream.get("fps"):
        raise HTTPException(400, "The source video has no usable frame rate")

    result = run_ladder(client, source.name, codec.value, start, duration,
                        source_height=stream.get("height"), fps=stream["fps"],
                        outputs_dir=client.outputs_dir)
    statuses = {rung["status"] for rung in result["rungs"]}
    if statuses == {"skipped"}:
        raise HTTPException(400, "The source is smaller than the lowest rung (no upscaling)")
    if "done" not in statuses:
        raise public_error(502, "Encoding ladder failed",
                           RuntimeError(f"no rung encoded for {result['job_id']}"))
    return LadderResponse(**result)


# ============================================================
# P2 Ex 7: GET /video/ladder/{ladder_id} - manifest of an existing ladder
# ============================================================

# ":path" so that ids containing "/" (e.g. "..%2F..%2Fetc") reach the check
# below and get 400, instead of matching no route (404)
@router.get("/ladder/{ladder_id:path}", response_model=LadderResponse)
def get_ladder_manifest(ladder_id: str) -> LadderResponse:
    """Return the manifest.json of a ladder made by POST /video/ladder or POST /video/job/ladder.

    Read-only, no worker call: the API mounts ./outputs itself. Rung paths
    stay relative to ./outputs, as written by services/ladder.py: run_ladder().

    Errors: 400 if ladder_id is not "ladder_<32 lowercase hex>", 404 if that
    ladder has no manifest, 500 (generic message) if the manifest is unreadable.
    """
    # fixed messages: the id is never echoed back
    if not valid_ladder_id(ladder_id):
        raise HTTPException(400, "ladder_id must be a valid ladder_<32 hex> name")
    outputs_dir = get_ffmpeg_client().outputs_dir
    try:
        manifest = read_manifest(outputs_dir, ladder_id)
        if manifest is None:
            raise HTTPException(404, "Ladder not found")
        return LadderResponse(**manifest)
    except HTTPException:
        raise
    except Exception as e:   # unreadable, bad JSON, wrong shape, symlink escape, foreign content
        raise public_error(500, "Ladder manifest could not be read", e)


def _target_size(preset: Optional[ResolutionPreset], width: Optional[int],
                 height: Optional[int]) -> tuple:
    """Width and height from either a preset or explicit values (400 otherwise)."""
    if preset is not None:
        if width is not None or height is not None:
            raise HTTPException(400, "Give either preset or width and height, not both")
        return PRESET_SIZES[preset]
    if width is None or height is None:
        raise HTTPException(400, "Give a preset or both width and height")
    if width % 2 or height % 2:
        # H.264 in yuv420p needs even dimensions
        raise HTTPException(400, "width and height must be even numbers")
    return width, height


# Plain `def`: the worker call blocks for seconds, so FastAPI runs it in the
# threadpool; @image_job caps concurrent heavy jobs like the image routes
@router.post(
    "/resolution",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}},
                     "description": "The re-encoded segment as an MP4 download"}},
)
@image_job
def change_resolution(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    preset: Optional[ResolutionPreset] = Query(
        None, description="360p, 480p, 720p or 1080p (instead of width/height)"),
    width: Optional[int] = Query(None, ge=WIDTH_MIN, le=WIDTH_MAX,
                                 description="Output width in pixels (even)"),
    height: Optional[int] = Query(None, ge=HEIGHT_MIN, le=HEIGHT_MAX,
                                  description="Output height in pixels (even)"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(10, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (max 30)"),
):
    """Change the resolution of a segment of a source video.

    The segment [start, start + duration) is scaled to exactly width x height,
    encoded as H.264 (x264 veryfast, CRF 23) + AAC audio and returned as an
    MP4 download. The temporary file is deleted after it has been sent.
    """
    out_width, out_height = _target_size(preset, width, height)

    try:
        source = resolve_video(video)
    except FileNotFoundError:
        raise HTTPException(404, "Video not found")
    if source is None:
        raise HTTPException(400, "Invalid video name")

    try:
        output_path = get_ffmpeg_client().resize_video(
            source.name, out_width, out_height, start, duration)
    except Exception as e:
        raise public_error(502, "Video processing failed", e)

    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{source.stem}_{out_width}x{out_height}.mp4",
        background=BackgroundTask(_remove_file, output_path),
    )


# ============================================================
# S2 Ex 3: chroma subsampling
# ============================================================

class Subsampling(str, Enum):
    """Chroma subsampling modes (whitelist; the worker maps them to pix_fmts)."""
    s444 = "4:4:4"
    s422 = "4:2:2"
    s420 = "4:2:0"


# Raw (uncompressed, 8-bit) bytes per pixel as halves: Y + Cb + Cr samples.
# 4:4:4 = 1 + 1 + 1 = 3, 4:2:2 = 1 + 0.5 + 0.5 = 2, 4:2:0 = 1 + 0.25 + 0.25 = 1.5
RAW_HALF_BYTES_PER_PIXEL = {Subsampling.s444: 6, Subsampling.s422: 4, Subsampling.s420: 3}

# Encoder settings used by the worker's /video/chroma for every mode
CHROMA_ENCODER = "libx264 preset veryfast, CRF 23, no audio"


def _source_video(video: str) -> Path:
    """Resolve a source video name: 404 if missing, 400 if not a plain video name."""
    try:
        source = resolve_video(video)
    except FileNotFoundError:
        raise HTTPException(404, "Video not found")
    if source is None:
        raise HTTPException(400, "Invalid video name")
    return source


@router.post(
    "/chroma",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}},
                     "description": "The re-encoded segment as an MP4 download"}},
)
@image_job
def change_chroma(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    subsampling: Subsampling = Query(..., description="4:4:4, 4:2:2 or 4:2:0"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(10, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (max 30)"),
):
    """Change the chroma subsampling of a segment of a source video.

    The segment is encoded as H.264 (x264 veryfast, CRF 23, the same for
    every mode) in yuv444p / yuv422p / yuv420p, without audio, and returned
    as an MP4 download. The temporary file is deleted after it has been sent.
    """
    source = _source_video(video)
    try:
        output_path, _ = get_ffmpeg_client().chroma_video(
            source.name, subsampling.value, start, duration)
    except Exception as e:
        raise public_error(502, "Video processing failed", e)

    tag = subsampling.value.replace(":", "")
    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{source.stem}_{tag}.mp4",
        background=BackgroundTask(_remove_file, output_path),
    )


@router.post("/chroma/compare", response_model=ChromaCompareResponse)
@image_job
def compare_chroma(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(10, ge=1, le=DURATION_MAX_S,
                          description="Segment length in seconds (max 30)"),
) -> ChromaCompareResponse:
    """Encode the same segment in 4:4:4, 4:2:2 and 4:2:0 and compare the sizes.

    For each mode: the output pix_fmt, encoded size and bitrate, and the
    theoretical raw size (width x height x 3 / 2 / 1.5 bytes x frames), plus
    both sizes as a ratio of the 4:4:4 one. The three encodes run one after
    the other; the temporary files are deleted once measured.
    """
    source = _source_video(video)
    client = get_ffmpeg_client()
    measured = []
    for mode in Subsampling:
        output_path = None
        try:
            output_path, info = client.chroma_video(source.name, mode.value, start, duration)
        except Exception as e:
            raise public_error(502, "Video processing failed", e)
        finally:
            if output_path is not None:
                _remove_file(output_path)
        measured.append((mode, info))

    first = measured[0][1]          # 4:4:4: the reference for the ratios
    width, height, frames = first["width"], first["height"], first["frames"]
    raw_444 = width * height * frames * RAW_HALF_BYTES_PER_PIXEL[Subsampling.s444] // 2
    modes = []
    for mode, info in measured:
        raw = info["width"] * info["height"] * info["frames"] \
            * RAW_HALF_BYTES_PER_PIXEL[mode] // 2
        seconds = info["duration"] or duration
        modes.append(ChromaModeResult(
            subsampling=mode.value,
            pix_fmt=info["pix_fmt"],
            encoded_size_bytes=info["size_bytes"],
            bitrate_kbps=round(info["size_bytes"] * 8 / seconds / 1000, 1),
            raw_size_bytes=raw,
            encoded_ratio_vs_444=round(info["size_bytes"] / first["size_bytes"], 3),
            raw_ratio_vs_444=round(raw / raw_444, 3),
        ))
    return ChromaCompareResponse(
        video=source.name, start=start, duration=duration,
        width=width, height=height, frames=frames,
        encoder=CHROMA_ENCODER, modes=modes,
    )


# ============================================================
# S2 Ex 4: video info (ffprobe)
# ============================================================

# Plain `def` (the worker call blocks); no @image_job: ffprobe only reads
# headers and the worker already caps concurrent ffmpeg/ffprobe processes
@router.get("/info", response_model=VideoInfoResponse)
def video_info(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
) -> VideoInfoResponse:
    """Container and stream information of a source video, read with ffprobe.

    Container: format, duration, size, overall bitrate, number of streams.
    Video (first stream): codec, profile, level, resolution, fps, pix_fmt,
    bitrate, frame count and colour info. Audio (every stream): codec,
    profile, channels, layout, sample rate, bitrate. Values ffprobe does not
    report are null.
    """
    source = _source_video(video)
    try:
        probe = get_ffmpeg_client().probe_video(source.name)
    except Exception as e:
        raise public_error(502, "Video probe failed", e)
    return VideoInfoResponse(file=source.name, **summarize_probe(probe))


# ============================================================
# S2 Ex 6: track counter
# ============================================================

@router.get("/tracks", response_model=VideoTracksResponse)
def video_tracks(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
) -> VideoTracksResponse:
    """Track information of a source video.

    Returns the total number of streams and a list of tracks with their
    index, type (video, audio, subtitle, data, etc.), and codec name.
    """
    source = _source_video(video)
    try:
        tracks_data = get_ffmpeg_client().get_video_tracks(source.name)
    except Exception as e:
        raise public_error(502, "Video tracks failed", e)
    return VideoTracksResponse(filename=source.name, **tracks_data)


# ============================================================
# S2 Ex 7: macroblocks and motion vectors
# ============================================================

# Max duration for motion vectors (keep it fast)
MV_DURATION_MAX_S = 10


@router.post(
    "/motion-vectors",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}},
                     "description": "MP4 with macroblocks and motion vectors visualization"}},
)
@image_job
def video_motion_vectors(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(5, ge=1, le=MV_DURATION_MAX_S,
                          description="Segment length in seconds (max 10)"),
) -> FileResponse:
    """Generate a video visualizing macroblocks and motion vectors.

    The segment [start, start + duration) is processed with the codecview filter
    to show macroblock boundaries and motion vectors (forward/backward for P/B frames).
    The output is scaled 2x for better visibility and returned as an MP4 download.
    The temporary file is deleted after it has been sent.
    """
    source = _source_video(video)
    try:
        output_path = get_ffmpeg_client().motion_vectors_video(source.name, start, duration)
    except Exception as e:
        raise public_error(502, "Video motion vectors failed", e)

    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{source.stem}_mv_{start}s_{duration}s.mp4",
        background=BackgroundTask(_remove_file, output_path),
    )


# ============================================================
# S2 Ex 8: YUV histogram
# ============================================================

# Max duration for YUV histogram (keep it fast)
YUV_HIST_DURATION_MAX_S = 10


@router.post(
    "/yuv-histogram",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}},
                     "description": "MP4 with YUV histogram visualization (waveform mode, stacked)"}},
)
@image_job
def video_yuv_histogram(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(5, ge=1, le=YUV_HIST_DURATION_MAX_S,
                          description="Segment length in seconds (max 10)"),
) -> FileResponse:
    """Generate a video visualizing YUV histogram.

    The segment [start, start + duration) is processed with the histogram filter
    in waveform mode with stacked display to show Y, U, and V component waveforms.
    The output is scaled 2x for better visibility and returned as an MP4 download.
    The temporary file is deleted after it has been sent.
    """
    source = _source_video(video)
    try:
        output_path = get_ffmpeg_client().yuv_histogram_video(source.name, start, duration)
    except Exception as e:
        raise public_error(502, "Video YUV histogram failed", e)

    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{source.stem}_yuv_hist_{start}s_{duration}s.mp4",
        background=BackgroundTask(_remove_file, output_path),
    )


# ============================================================
# S2 Ex 9: GOP explorer
# ============================================================

# Max duration for GOP analysis (keep it fast)
GOP_DURATION_MAX_S = 10


@router.get("/gop", response_model=GOPInfoResponse)
def video_gop(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(3, ge=1, le=GOP_DURATION_MAX_S,
                          description="Segment length in seconds (max 10)"),
) -> GOPInfoResponse:
    """Inspect GOP structure of a source video using ffprobe.

    Returns frame type breakdown (I/P/B counts), a pattern preview, and
    per-frame details (index, pict_type, size_bytes) for the segment.
    """
    source = _source_video(video)
    try:
        gop_data = get_ffmpeg_client().get_video_gop(source.name, start, duration)
    except Exception as e:
        raise public_error(502, "Video GOP analysis failed", e)
    return GOPInfoResponse(filename=source.name, **gop_data)


@router.post("/gop-compare", response_model=GOPCompareResponse)
@image_job
def video_gop_compare(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Query(3, ge=1, le=GOP_DURATION_MAX_S,
                          description="Segment length in seconds (max 10)"),
    combinations: str = Query(..., description="JSON list of [{\"g\": int, \"bf\": int, \"label\": str?}]"),
) -> GOPCompareResponse:
    """Encode the same segment with multiple GOP parameter combinations and compare.

    Input: `combinations` is a JSON array of objects with `g` (GOP size, 1-300),
    `bf` (max B-frames, 0-16), and optional `label`. For each combination,
    the segment is encoded with libx264 using those parameters, then analyzed
    for frame type counts, pattern, average frame sizes, and total size.
    """
    source = _source_video(video)
    try:
        combos = json.loads(combinations)
    except json.JSONDecodeError:
        raise HTTPException(400, "combinations must be valid JSON array")

    if not isinstance(combos, list) or len(combos) == 0:
        raise HTTPException(400, "combinations must be a non-empty array")

    # Validate each combination
    for combo in combos:
        if not isinstance(combo, dict) or "g" not in combo or "bf" not in combo:
            raise HTTPException(400, "each combination must have 'g' and 'bf'")
        g = combo.get("g")
        bf = combo.get("bf")
        if not isinstance(g, int) or not (1 <= g <= 300):
            raise HTTPException(400, "g must be integer 1-300")
        if not isinstance(bf, int) or not (0 <= bf <= 16):
            raise HTTPException(400, "bf must be integer 0-16")

    client = get_ffmpeg_client()
    results = []

    for combo in combos:
        g = combo["g"]
        bf = combo["bf"]
        label = combo.get("label")
        try:
            output_path, gop_result = client.gop_encode_video(source.name, g, bf, start, duration)
        except Exception as e:
            raise public_error(502, f"Video GOP encode failed for g={g}, bf={bf}", e)
        finally:
            # The client returns the path but we don't need to keep the file for comparison
            # It will be cleaned up by the client's _cleanup on error, but on success
            # we should remove it since we only need the analysis data
            if 'output_path' in locals() and output_path.exists():
                try:
                    output_path.unlink()
                except Exception:
                    pass

        result = GOPCompareResult(
            g=g,
            bf=bf,
            label=label,
            total_frames=gop_result["total_frames"],
            counts=gop_result["counts"],
            gop_pattern_sample=gop_result["gop_pattern_sample"],
            avg_size_I=gop_result.get("avg_size_I"),
            avg_size_P=gop_result.get("avg_size_P"),
            avg_size_B=gop_result.get("avg_size_B"),
            total_size_bytes=gop_result["total_size_bytes"],
            encoded_file=f"{source.stem}_gop_g{g}_bf{bf}.mp4",
        )
        results.append(result)

    return GOPCompareResponse(
        filename=source.name,
        start=start,
        duration=duration,
        results=results,
    )


# ============================================================
# S2 Ex 10: audio tracks
# ============================================================

@router.get("/audio-tracks", response_model=AudioTracksResponse)
def video_audio_tracks(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
) -> AudioTracksResponse:
    """Audio track information of a source video.

    Returns the number of audio tracks and a list of audio tracks with their
    index, codec, sample rate, channels, channel layout, and bitrate.
    """
    source = _source_video(video)
    try:
        audio_data = get_ffmpeg_client().get_video_audio_tracks(source.name)
    except Exception as e:
        raise public_error(502, "Video audio tracks failed", e)
    return AudioTracksResponse(filename=source.name, **audio_data)


# ============================================================
# S2 Ex 5: the BBB container (video + 3 audio tracks)
# ============================================================

# Must match BBB_CUT_S in ffmpeg_worker.py
BBB_CUT_S = 20


@router.post(
    "/bbb-container",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}},
                     "description": "MP4 with 1 video + 3 audio tracks (AAC mono, "
                                    "MP3 stereo 96k, AC3)"}},
)
@image_job
def bbb_container(
    video: str = Query(..., max_length=255,
                       description="Source video file name, see GET /video/list"),
    start: int = Query(0, ge=0, le=START_MAX_S,
                       description="Start of the 20 s cut in seconds "
                                   "(start + 20 must not exceed the video duration)"),
):
    """Cut 20 s of a video and package it with three audio tracks in one MP4.

    The worker (fixed commands, see /video/bbb-container in ffmpeg_worker.py):
    a) cuts [start, start + 20 s) and re-encodes the video with x264 veryfast
    (exact cut, no audio); b) exports the audio of the same 20 s as AAC mono
    96k, MP3 stereo 96k and AC3; c) muxes the video and the three audio files
    into one MP4 with stream copy, a name per audio track and only the first
    audio track as default. Returned as a download; every temporary file is
    deleted.
    """
    source = _source_video(video)
    client = get_ffmpeg_client()

    # Check the range and the audio before the long job (the worker checks
    # both again); the duration comes from the existing probe operation
    try:
        summary = summarize_probe(client.probe_video(source.name))
    except Exception as e:
        raise public_error(502, "Video probe failed", e)
    duration = summary["container"]["duration_s"]
    if duration is None:
        raise public_error(502, "Video probe failed", RuntimeError("no duration"))
    if start + BBB_CUT_S > duration:
        raise HTTPException(400, f"start + {BBB_CUT_S} s must not exceed the video "
                                 f"duration ({duration:.1f} s)")
    if not summary["audio"]:
        raise HTTPException(400, "The video has no audio track")

    try:
        output_path = client.bbb_container(source.name, start)
    except Exception as e:
        raise public_error(502, "Video processing failed", e)

    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{source.stem}_{start}s_20s_4tracks.mp4",
        background=BackgroundTask(_remove_file, output_path),
    )


# ============================================================
# P2 Ex 5: POST /video/hls-package - package ladder as HLS
# ============================================================

@router.post("/hls-package", response_model=HLSPackageResponse)
@image_job
def hls_package(
    job_id: str = Query(..., max_length=64,
                        description="Ladder job ID (ladder_<32 hex>), from POST /video/ladder"),
) -> HLSPackageResponse:
    """Package a ladder job's renditions as HLS.

    Takes a job_id from a previous POST /video/ladder call. The worker reads
    the manifest.json in ./outputs/<job_id>/, segments each MP4 rung into
    6 s HLS segments (stream copy, no re-encode), and writes a master playlist
    (master.m3u8) referencing all renditions with their bandwidth and resolution.
    The HLS files are kept in ./outputs/<job_id>/hls/.

    The response includes the master playlist path (relative to ./outputs) and
    the list of available renditions for the web player.
    """
    if not isinstance(job_id, str) or not job_id.startswith("ladder_") or len(job_id) != 39:
        raise HTTPException(400, "job_id must be a valid ladder_<32 hex> name")

    client = get_ffmpeg_client()
    try:
        result = client.package_hls(job_id)
    except Exception as e:
        raise public_error(502, "HLS packaging failed", e)

    return HLSPackageResponse(**result)


# ============================================================
# P2 Ex 6: Video upload and job management (GUI)
# ============================================================

# Uploads are written in chunks of this size and counted (never read whole)
UPLOAD_CHUNK_BYTES = 1024 * 1024

# Upload names (stricter than source names in /videos): letters, digits, "-"
# and "_", then exactly one extension from the video list. No spaces, quotes,
# "<", ">" or extra dots, so a name is safe in URLs, logs and the GUI.
UPLOAD_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,200}\.(?:mp4|mov|mkv|avi|webm|m4v)", re.IGNORECASE)


def _video_name_taken(name: str) -> bool:
    """True if a video with this name exists in /videos or /uploads.

    resolve_video() looks in /videos first, so an upload with the name of an
    existing video would be silently shadowed; such uploads are refused.
    """
    try:
        resolve_video(name)
    except FileNotFoundError:
        return False
    return True


def _save_upload(file: UploadFile, dest: Path) -> int:
    """Stream the upload into `dest` in chunks; 413 over MAX_VIDEO_UPLOAD_BYTES."""
    size = 0
    with open(dest, "xb") as out:
        while True:
            chunk = file.file.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                return size
            size += len(chunk)
            if size > MAX_VIDEO_UPLOAD_BYTES:
                raise HTTPException(413, "File too large (max "
                                    f"{MAX_VIDEO_UPLOAD_BYTES // (1024 * 1024)} MB)")
            out.write(chunk)


def _check_is_video(name: str) -> None:
    """Refuse a file that is not a real video, using the worker's /video/probe.

    Same ffprobe operation and summary as GET /video/info (S2 Ex 4): the file
    must have a video stream and a positive duration.
    """
    try:
        summary = summarize_probe(get_ffmpeg_client().probe_video(name))
    except WorkerUnavailableError as e:
        raise public_error(503, "Cannot check the video now (FFmpeg worker unreachable)", e)
    except RuntimeError as e:
        raise public_error(400, "Not a valid video file (ffprobe could not read it)", e)
    duration = summary["container"]["duration_s"]
    if summary["video"] is None or not duration or duration <= 0:
        raise HTTPException(400, "Not a valid video file (no video stream or no duration)")


@router.post("/upload")
def upload_video(file: UploadFile = File(...)) -> dict:
    """Upload a video for the GUI (P2 Ex 6), stored in /uploads (not /videos).

    /videos is mounted read-only; uploads go to the writable UPLOADS_DIR,
    which the worker reads after /videos. Plain def: the file is written with
    blocking I/O in FastAPI's threadpool.

    - 400: name not matching UPLOAD_NAME_RE, or not a real video (ffprobe check;
      the file is deleted)
    - 409: a video with that name already exists in /videos or /uploads
    - 413: larger than MAX_VIDEO_UPLOAD_BYTES (200 MB)
    - 503: the worker is unreachable, so the file cannot be checked

    The file is written under a hidden temporary name (skipped by
    GET /video/list) and renamed only after the checks, so a failed upload
    never leaves a file behind.
    """
    name = file.filename
    if not isinstance(name, str) or not UPLOAD_NAME_RE.fullmatch(name) \
            or not valid_video_name(name) or resolve_video(name, must_exist=False) is None:
        raise HTTPException(400, "Invalid video file name: use only letters, digits, - and _, "
                                 "plus one extension (.mp4, .mov, .mkv, .avi, .webm, .m4v)")
    if _video_name_taken(name):
        raise HTTPException(409, f"A video named '{name}' already exists. "
                                 "Rename the file and upload it again.")

    base = uploads_dir()
    tmp = base / f".upload_{uuid.uuid4().hex}{Path(name).suffix.lower()}"
    try:
        base.mkdir(parents=True, exist_ok=True)
        size = _save_upload(file, tmp)
        _check_is_video(tmp.name)
        if _video_name_taken(name):   # the same name finished uploading meanwhile
            raise HTTPException(409, f"A video named '{name}' already exists. "
                                     "Rename the file and upload it again.")
        os.replace(tmp, base / name)
    except OSError as e:
        raise public_error(500, "Video upload failed", e)
    finally:
        tmp.unlink(missing_ok=True)
    return {"filename": name, "size_bytes": size}


# Job request/response schemas for the GUI
class EncodeJobRequest(dict):
    """Request body for starting a single encode job."""
    pass


class LadderJobRequest(dict):
    """Request body for starting a ladder job."""
    pass


class JobResponse(dict):
    """Job status response."""
    pass


@router.post("/job/encode")
def start_encode_job(
    video: str = Form(..., max_length=255, description="Source video file name"),
    codec: EncodeCodec = Form(..., description="Target codec"),
    start: int = Form(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Form(10, ge=1, le=DURATION_MAX_S, description="Segment length in seconds"),
    bitrate: Optional[int] = Form(None, ge=50, le=50000, description="Target bitrate in kbps"),
) -> dict:
    """Start a single codec encoding job (non-blocking).

    Returns a job_id that can be polled via GET /video/job/{job_id}.
    The job runs in the background using the existing /video/encode logic.
    """
    # Validate video exists
    try:
        source = resolve_video(video)
    except FileNotFoundError:
        raise HTTPException(404, "Video not found")
    if source is None:
        raise HTTPException(400, "Invalid video name")

    # Check codec availability
    client = get_ffmpeg_client()
    try:
        codecs_info = client.get_codecs()
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)

    if not codecs_info["codecs"].get(codec.value, False):
        raise HTTPException(400, f"Codec '{codec.value}' is not available in the worker")

    # Create job
    job_manager = get_job_manager()
    job = job_manager.create_job(
        job_type="encode",
        video=video,
        codec=codec.value,
        bitrate=bitrate,
        start=start,
        duration=duration,
    )

    # Run the encode in background
    def run_encode():
        job_manager.set_running(job.job_id)
        try:
            output_path = client.encode_video(
                video, codec.value, start, duration, bitrate
            )
            # Move to outputs for persistence (same as ladder)
            outputs_dir = Path(os.environ.get("OUTPUTS_DIR", "/outputs"))
            job_dir = outputs_dir / f"job_{job.job_id}"
            job_dir.mkdir(parents=True, exist_ok=True)
            final_path = job_dir / output_path.name
            shutil.move(str(output_path), str(final_path))
            job_manager.set_done(job.job_id, output_file=str(final_path.relative_to(outputs_dir)))
        except Exception as e:
            # Full exception (stderr, paths) only in the server log; the job
            # keeps a fixed public message (services/job_manager.py JOB_ERRORS)
            logger.error("Encode job %s failed", job.job_id, exc_info=e)
            job_manager.set_failed(job.job_id, "encode_failed")

    import threading
    thread = threading.Thread(target=run_encode, daemon=True)
    thread.start()

    return {"job_id": job.job_id, "status": "pending", "message": "Job started"}


@router.post("/job/ladder")
def start_ladder_job(
    video: str = Form(..., max_length=255, description="Source video file name"),
    codec: EncodeCodec = Form(EncodeCodec.h264, description="Codec for all rungs"),
    start: int = Form(0, ge=0, le=START_MAX_S, description="Start time in seconds"),
    duration: int = Form(10, ge=1, le=DURATION_MAX_S, description="Segment length in seconds"),
) -> dict:
    """Start an encoding ladder job (non-blocking).

    Returns a job_id that can be polled via GET /video/job/{job_id}.
    The job runs in the background using the existing /video/ladder logic.
    """
    if codec.value not in LADDER_CODECS:
        raise HTTPException(422, "vp8 is not supported for the ladder: every rung is MP4 + AAC "
                            "and VP8 cannot be stored in MP4. Use h264, vp9, hevc, av1_aom or av1_svt.")

    # Validate video exists
    try:
        source = resolve_video(video)
    except FileNotFoundError:
        raise HTTPException(404, "Video not found")
    if source is None:
        raise HTTPException(400, "Invalid video name")

    # Check codec availability
    client = get_ffmpeg_client()
    try:
        codecs_info = client.get_codecs()
    except Exception as e:
        raise public_error(502, "Video codecs check failed", e)

    if not codecs_info["codecs"].get(codec.value, False):
        raise HTTPException(400, f"Codec '{codec.value}' is not available in the worker")

    # Get source info for ladder
    try:
        summary = summarize_probe(client.probe_video(source.name))
    except Exception as e:
        raise public_error(502, "Video probe failed", e)
    stream = summary["video"] or {}
    if not stream.get("fps"):
        raise HTTPException(400, "The source video has no usable frame rate")

    # Create job
    job_manager = get_job_manager()
    job = job_manager.create_job(
        job_type="ladder",
        video=video,
        codec=codec.value,
        start=start,
        duration=duration,
    )

    # Run the ladder in background
    def run_ladder_job():
        job_manager.set_running(job.job_id)
        try:
            def on_progress(done: int, total: int, rung_result: dict):
                progress = int((done / total) * 100)
                job_manager.set_progress(job.job_id, progress, rungs_done=done, rungs_total=total)

            result = run_ladder(
                client, source.name, codec.value, start, duration,
                source_height=stream.get("height"), fps=stream["fps"],
                outputs_dir=Path(os.environ.get("OUTPUTS_DIR", "/outputs")),
                on_progress=on_progress
            )
            job_manager.set_done(job.job_id, ladder_job_id=result["job_id"])
        except Exception as e:
            logger.error("Ladder job %s failed", job.job_id, exc_info=e)   # details: server log only
            job_manager.set_failed(job.job_id, "ladder_failed")

    import threading
    thread = threading.Thread(target=run_ladder_job, daemon=True)
    thread.start()

    return {"job_id": job.job_id, "status": "pending", "message": "Job started"}


@router.get("/jobs")
def list_jobs() -> dict:
    """List all encoding jobs."""
    job_manager = get_job_manager()
    jobs = job_manager.list_jobs()
    return {"jobs": [job.to_dict() for job in jobs]}


@router.get("/job/{job_id}")
def get_job(job_id: str) -> dict:
    """Get job status by ID."""
    job_manager = get_job_manager()
    job = job_manager.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job.to_dict()
