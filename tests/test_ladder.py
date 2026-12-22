"""Tests for the encoding ladder (P2 Ex 4).

- Worker /video/encode ladder options (width/height, gop, container,
  output_dir) with FakeFFmpeg, like tests/test_video_worker.py.
- services/ladder.py run_ladder() with a fake client (no HTTP, no ffmpeg).
- POST /video/ladder with the FFmpeg client mocked, like tests/test_endpoints.py.
- One real-ffmpeg effect test (skipped in the API image): the rungs really
  have the requested sizes, falling bitrates and keyframes at the same times.
- P2 Ex 5: HLS packaging tests.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient

import ffmpeg_worker
from app.main import app
from services import ladder
from test_video_worker import FakeFFmpeg, _start_worker

api = TestClient(app)
VIDEO_CLIENT_PATCH = "app.routers.video.get_ffmpeg_client"
JOB = "ladder_" + "a" * 32

ALL_CODECS = {"codecs": {"h264": True, "vp8": True, "vp9": True, "hevc": True,
                         "av1_aom": True, "av1_svt": True},
              "filters": {"vmaf": False, "libvmaf": False}}


# ============================================================
# Worker: /video/encode ladder options
# ============================================================

class FakePassFFmpeg(FakeFFmpeg):
    """FakeFFmpeg that also writes the pass-log files x264/libvpx would leave."""

    def __call__(self, cmd, **kwargs):
        if "-passlogfile" in cmd:
            log = cmd[cmd.index("-passlogfile") + 1]
            Path(log + "-0.log").write_text("stats")
            Path(log + "-0.log.mbtree").write_text("mbtree")
        return super().__call__(cmd, **kwargs)


@pytest.fixture
def ladder_worker(tmp_path, monkeypatch):
    """Worker with faked ffmpeg, every codec available and OUTPUTS_DIR in tmp."""
    fake = FakePassFFmpeg()
    monkeypatch.setattr(ffmpeg_worker.subprocess, "run", fake)
    monkeypatch.setattr(ffmpeg_worker, "get_codecs", lambda: ALL_CODECS)
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setattr(ffmpeg_worker, "OUTPUTS_DIR", str(outputs))
    server, base, videos_dir, data_dir = _start_worker(tmp_path, monkeypatch)
    (videos_dir / "clip.mov").write_bytes(b"fake video")
    yield base, fake, data_dir, outputs
    server.shutdown()
    server.server_close()


def _encode(base, **overrides):
    payload = {"input_video": "clip.mov", "output_file": "out.mp4", "codec": "h264",
               "start": 0, "duration": 4, **overrides}
    return requests.post(f"{base}/video/encode", json=payload, timeout=5)


def _after(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def test_worker_h264_scale_gop_crf(ladder_worker):
    """h264 + width/height + gop: scale filter, fixed GOP, no scene-cut keyframes, AAC."""
    base, fake, data_dir, _ = ladder_worker
    r = _encode(base, width=1280, height=720, gop=48)
    assert r.status_code == 200 and r.json() == {"success": True}
    cmd = fake.commands[0]
    assert _after(cmd, "-c:v") == "libx264"
    assert _after(cmd, "-vf") == "scale=1280:720,setsar=1"
    assert (_after(cmd, "-g"), _after(cmd, "-keyint_min"), _after(cmd, "-sc_threshold")) \
        == ("48", "48", "0")
    assert (_after(cmd, "-c:a"), _after(cmd, "-b:a")) == ("aac", "128k")
    assert cmd[-1] == str((data_dir / "out.mp4").resolve())


def test_worker_two_pass_into_output_dir_cleans_pass_logs(ladder_worker):
    """2-pass: both passes scaled with the same GOP; output kept in outputs/<job>; logs removed."""
    base, fake, data_dir, outputs = ladder_worker
    r = _encode(base, bitrate=2500, width=1280, height=720, gop=48, container="mp4",
                output_dir=JOB, output_file="720p_h264.mp4")
    assert r.status_code == 200
    pass1, pass2 = fake.commands
    for cmd in (pass1, pass2):
        assert _after(cmd, "-vf") == "scale=1280:720,setsar=1"
        assert _after(cmd, "-g") == "48" and _after(cmd, "-sc_threshold") == "0"
        assert _after(cmd, "-b:v") == "2500k" and _after(cmd, "-maxrate") == "2500k"
        assert _after(cmd, "-bufsize") == "5000k"
    assert _after(pass1, "-pass") == "1" and _after(pass1, "-f") == "null"
    assert _after(pass2, "-pass") == "2"
    assert pass2[-1] == str((outputs / JOB / "720p_h264.mp4").resolve())
    assert [p.name for p in data_dir.iterdir() if p.name.startswith("passlog_")] == []
    # ladder rung (output_dir): AAC 128k downmixed to stereo for HLS
    assert (_after(pass2, "-c:a"), _after(pass2, "-b:a"), _after(pass2, "-ac")) \
        == ("aac", "128k", "2")
    assert "-an" in pass1 and "-ac" not in pass1      # pass 1 is video only


def test_worker_stereo_only_for_ladder_rungs(ladder_worker):
    """Without output_dir (Ex 2 /video/encode, Ex 3 encode-compare) the channel layout is kept."""
    base, fake, _, _ = ladder_worker
    assert _encode(base, codec="h264", bitrate=1000).status_code == 200
    assert _encode(base, codec="vp8", output_file="out.webm").status_code == 200
    for cmd in fake.commands:
        assert "-ac" not in cmd, cmd


def test_worker_hevc_gop_goes_into_x265_params(ladder_worker):
    """x265 ignores -sc_threshold: the GOP is added to the existing -x265-params."""
    base, fake, _, _ = ladder_worker
    r = _encode(base, codec="hevc", bitrate=1000, gop=50)
    assert r.status_code == 200
    params = _after(fake.commands[1], "-x265-params")
    assert params.startswith("pass=2:bitrate=1000")
    # P2 Ex 3b: the thread pool size (pools=N) is appended after the GOP
    assert params.endswith(":keyint=50:min-keyint=50:scenecut=0:pools=2")
    assert "-g" not in fake.commands[1]


def test_worker_vp9_in_mp4_gets_aac(ladder_worker):
    """container=mp4 puts VP9 in MP4 with AAC (every ladder rung is MP4 + AAC)."""
    base, fake, _, _ = ladder_worker
    r = _encode(base, codec="vp9", container="mp4", gop=48)
    assert r.status_code == 200
    cmd = fake.commands[0]
    assert _after(cmd, "-c:v") == "libvpx-vp9" and _after(cmd, "-c:a") == "aac"
    assert cmd[-1].endswith("out.mp4") and _after(cmd, "-keyint_min") == "48"


@pytest.mark.parametrize("codec,expected", [
    ("h264", ["-g", "60", "-keyint_min", "60", "-sc_threshold", "0"]),
    ("vp9", ["-g", "60", "-keyint_min", "60"]),
    ("av1_aom", ["-g", "60", "-keyint_min", "60"]),
    ("av1_svt", ["-g", "60", "-keyint_min", "60"]),
    ("hevc", ["-x265-params", "keyint=60:min-keyint=60:scenecut=0"]),
])
def test_gop_args_per_codec(codec, expected):
    """Fixed-GOP options per encoder; no GOP means the args are unchanged."""
    assert ffmpeg_worker._gop_args(codec, [], 60) == expected
    assert ffmpeg_worker._gop_args(codec, ["-crf", "23"], None) == ["-crf", "23"]


@pytest.mark.parametrize("overrides", [
    {"width": 1281, "height": 720},          # odd width
    {"width": 1280},                         # height missing
    {"width": 32, "height": 32},             # below the /video/resize bounds
    {"gop": 0},
    {"gop": 601},
    {"gop": "48"},
    {"gop": True},
    {"container": "mkv"},
    {"codec": "vp8", "container": "mp4", "output_file": "out.mp4"},
    {"output_dir": "../outputs"},
    {"output_dir": "ladder_xyz"},
    {"output_dir": JOB + "/x"},
    {"output_dir": JOB, "output_file": "../out.mp4"},
])
def test_worker_rejects_bad_ladder_options(ladder_worker, overrides):
    """Invalid ladder options: 400 before any ffmpeg run and no folder created."""
    base, fake, _, outputs = ladder_worker
    r = _encode(base, **overrides)
    assert r.status_code == 400
    assert fake.commands == []
    assert list(outputs.iterdir()) == []


# ============================================================
# services/ladder.py
# ============================================================

class FakeClient:
    """encode_video() stand-in: writes a file of `kbps * 125 * duration` bytes."""

    def __init__(self, outputs, fail=()):
        self.outputs = outputs
        self.fail = fail
        self.calls = []

    def encode_video(self, video, codec, start, duration, bitrate=None, width=None,
                     height=None, gop=None, container=None, output_dir=None,
                     output_name=None):
        self.calls.append(dict(codec=codec, bitrate=bitrate, width=width, height=height,
                               gop=gop, container=container, output_dir=output_dir,
                               output_name=output_name))
        if height in self.fail:
            raise RuntimeError("worker failed with /internal/path")
        path = self.outputs / output_dir / output_name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * (bitrate * 125 * duration))
        return path


def test_ladder_definition():
    """Four 16:9 even rungs, highest first, each about 1.8-2x the next one."""
    assert [r.name for r in ladder.LADDER] == ["1080p", "720p", "480p", "360p"]
    for rung in ladder.LADDER:
        assert rung.width % 2 == 0 and rung.height % 2 == 0
        assert abs(rung.width / rung.height - 16 / 9) < 0.01
    kbps = [r.h264_kbps for r in ladder.LADDER]
    assert all(1.6 <= hi / lo <= 2.2 for hi, lo in zip(kbps, kbps[1:]))
    assert "vp8" not in ladder.LADDER_CODECS


def test_run_ladder_all_rungs_progress_and_manifest(tmp_path):
    """1080p source: 4 rungs done, same GOP/MP4 everywhere, progress per rung, manifest saved."""
    client = FakeClient(tmp_path)
    progress = []
    result = ladder.run_ladder(client, "bbb.mov", "h264", 0, 2, source_height=1080,
                               fps=24.0, outputs_dir=tmp_path, job_id=JOB,
                               on_progress=lambda *a: progress.append(a))
    assert [c["bitrate"] for c in client.calls] == [4500, 2500, 1200, 700]
    assert {(c["gop"], c["container"], c["output_dir"]) for c in client.calls} \
        == {(48, "mp4", JOB)}
    assert [(done, total) for done, total, _ in progress] == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert [r["status"] for r in result["rungs"]] == ["done"] * 4
    assert result["rungs"][1]["path"] == f"{JOB}/720p_h264.mp4"
    # file written at exactly the target rate -> total_kbps equals the target
    assert [r["total_kbps"] for r in result["rungs"]] == [4500.0, 2500.0, 1200.0, 700.0]
    manifest = json.loads((tmp_path / JOB / "manifest.json").read_text())
    assert manifest == result


def test_run_ladder_never_upscales(tmp_path):
    """720p source: the 1080p rung is skipped, not encoded."""
    client = FakeClient(tmp_path)
    result = ladder.run_ladder(client, "bbb.mov", "h264", 0, 2, source_height=720,
                               fps=25.0, outputs_dir=tmp_path, job_id=JOB)
    assert [r["status"] for r in result["rungs"]] == ["skipped", "done", "done", "done"]
    assert [c["height"] for c in client.calls] == [720, 480, 360]


def test_run_ladder_codec_factor_and_failed_rung(tmp_path):
    """HEVC bitrates = H.264 x 0.75; a failing rung is reported, the others still run."""
    client = FakeClient(tmp_path, fail=(480,))
    result = ladder.run_ladder(client, "bbb.mov", "hevc", 0, 1, source_height=1080,
                               fps=30.0, outputs_dir=tmp_path, job_id=JOB)
    assert [r["target_video_kbps"] for r in result["rungs"]] == [3375, 1875, 900, 525]
    assert [r["status"] for r in result["rungs"]] == ["done", "done", "failed", "done"]
    assert result["gop_frames"] == 60
    assert "internal" not in json.dumps(result)


def test_run_ladder_rejects_vp8_and_unknown_fps(tmp_path):
    with pytest.raises(ValueError):
        ladder.run_ladder(FakeClient(tmp_path), "a.mov", "vp8", 0, 1, 1080, 24.0, tmp_path)
    with pytest.raises(ValueError):
        ladder.run_ladder(FakeClient(tmp_path), "a.mov", "h264", 0, 1, 1080, None, tmp_path)


@pytest.mark.parametrize("fps,frames", [(24, 48), (23.976, 48), (25, 50), (29.97, 60),
                                        (60, 120), (1000, 600)])
def test_gop_frames(fps, frames):
    assert ladder.gop_frames(fps) == frames


# ============================================================
# API: POST /video/ladder
# ============================================================

def _probe(width=1920, height=1080, rate="24/1"):
    return {"format": {"format_name": "mov"},
            "streams": [{"index": 0, "codec_type": "video", "codec_name": "h264",
                         "width": width, "height": height, "avg_frame_rate": rate}]}


@pytest.fixture
def ladder_api(tmp_path, monkeypatch):
    """Mocked FFmpeg client whose encode_video writes into a tmp outputs dir."""
    videos_dir = tmp_path / "videos"
    videos_dir.mkdir()
    (videos_dir / "bbb.mov").write_bytes(b"not really a video")
    monkeypatch.setenv("VIDEOS_DIR", str(videos_dir))
    outputs = tmp_path / "outputs"
    fake = FakeClient(outputs)
    with patch(VIDEO_CLIENT_PATCH) as get_client:
        client = MagicMock()
        client.outputs_dir = outputs
        client.get_codecs.return_value = ALL_CODECS
        client.probe_video.return_value = _probe()
        client.encode_video.side_effect = fake.encode_video
        get_client.return_value = client
        yield client, outputs


def test_api_ladder_happy_path(ladder_api):
    client, outputs = ladder_api
    r = api.post("/video/ladder", params={"video": "bbb.mov", "duration": 2})
    assert r.status_code == 200
    body = r.json()
    assert body["codec"] == "h264" and body["gop_frames"] == 48 and body["audio"] == "aac 128k stereo"
    assert [(x["name"], x["status"]) for x in body["rungs"]] == \
        [("1080p", "done"), ("720p", "done"), ("480p", "done"), ("360p", "done")]
    job = body["job_id"]
    assert job.startswith("ladder_")
    for rung in body["rungs"]:
        assert rung["path"].startswith(job + "/") and (outputs / rung["path"]).is_file()
    assert (outputs / job / "manifest.json").is_file()


def test_api_ladder_720p_source_skips_1080p(ladder_api):
    client, _ = ladder_api
    client.probe_video.return_value = _probe(1280, 720, "25/1")
    r = api.post("/video/ladder", params={"video": "bbb.mov", "codec": "vp9"})
    assert r.status_code == 200
    assert [x["status"] for x in r.json()["rungs"]] == ["skipped", "done", "done", "done"]


def test_api_ladder_rejects_vp8_with_clear_message(ladder_api):
    client, _ = ladder_api
    r = api.post("/video/ladder", params={"video": "bbb.mov", "codec": "vp8"})
    assert r.status_code == 422
    assert "vp8 is not supported for the ladder" in r.json()["detail"]
    client.encode_video.assert_not_called()


@pytest.mark.parametrize("params", [
    {"video": "bbb.mov", "duration": 0},
    {"video": "bbb.mov", "duration": 31},
    {"video": "bbb.mov", "codec": "mpeg2"},
    {"video": "bbb.mov", "start": -1},
])
def test_api_ladder_validation(ladder_api, params):
    r = api.post("/video/ladder", params=params)
    assert r.status_code == 422


def test_api_ladder_missing_and_bad_video(ladder_api):
    assert api.post("/video/ladder", params={"video": "nope.mov"}).status_code == 404
    assert api.post("/video/ladder", params={"video": "../bbb.mov"}).status_code == 400


def test_api_ladder_codec_unavailable(ladder_api):
    client, _ = ladder_api
    client.get_codecs.return_value = {"codecs": {"h264": False}, "filters": {}}
    r = api.post("/video/ladder", params={"video": "bbb.mov"})
    assert r.status_code == 400


def test_api_ladder_source_too_small(ladder_api):
    client, _ = ladder_api
    client.probe_video.return_value = _probe(320, 180)
    r = api.post("/video/ladder", params={"video": "bbb.mov"})
    assert r.status_code == 400


def test_api_ladder_probe_failure_is_generic(ladder_api):
    client, _ = ladder_api
    client.probe_video.side_effect = RuntimeError("ffprobe /videos/secret stderr")
    r = api.post("/video/ladder", params={"video": "bbb.mov"})
    assert r.status_code == 502 and r.json() == {"detail": "Video probe failed"}


def test_api_ladder_all_rungs_fail_is_generic(ladder_api):
    client, _ = ladder_api
    client.encode_video.side_effect = RuntimeError("FFmpeg /video/encode failed: /data/x")
    r = api.post("/video/ladder", params={"video": "bbb.mov"})
    assert r.status_code == 502 and r.json() == {"detail": "Encoding ladder failed"}


# ============================================================
# API: GET /video/ladder/{ladder_id} (P2 Ex 7)
# ============================================================

BAD_ID_DETAIL = {"detail": "ladder_id must be a valid ladder_<32 hex> name"}
READ_ERROR_DETAIL = {"detail": "Ladder manifest could not be read"}


def _write_manifest(outputs, ladder_id, text):
    folder = outputs / ladder_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(text, encoding="utf-8")


def test_new_job_id_is_a_valid_ladder_id():
    assert ladder.valid_ladder_id(ladder.new_job_id())
    assert not ladder.valid_ladder_id(None)


def test_api_get_ladder_returns_the_manifest_written_by_post(ladder_api):
    """Effect: the manifest that POST /video/ladder wrote is returned as is."""
    _, outputs = ladder_api
    posted = api.post("/video/ladder", params={"video": "bbb.mov", "duration": 2}).json()
    job = posted["job_id"]
    on_disk = json.loads((outputs / job / "manifest.json").read_text(encoding="utf-8"))

    r = api.get(f"/video/ladder/{job}")
    assert r.status_code == 200
    body = r.json()
    assert body == on_disk == posted
    assert [x["status"] for x in body["rungs"]] == ["done"] * 4
    for rung in body["rungs"]:   # paths stay relative to ./outputs, no absolute path
        assert rung["path"] == f"{job}/{rung['name']}_h264.mp4"
    assert str(outputs) not in r.text


def _valid_manifest(job_id=JOB):
    """A manifest as run_ladder() writes it: 1080p skipped, 720p done."""
    return {"job_id": job_id, "source_video": "bbb.mov", "codec": "vp9", "start": 0,
            "duration": 2, "source_height": 720, "gop_frames": 48, "gop_seconds": 2,
            "audio": "aac 128k stereo",
            "rungs": [{"name": "1080p", "width": 1920, "height": 1080,
                       "target_video_kbps": 2925, "status": "skipped", "path": None,
                       "size_bytes": None, "total_kbps": None, "encode_time_s": None},
                      {"name": "720p", "width": 1280, "height": 720,
                       "target_video_kbps": 1625, "status": "done",
                       "path": f"{job_id}/720p_vp9.mp4", "size_bytes": 4000,
                       "total_kbps": 16.0, "encode_time_s": 1.5}]}


def test_api_get_ladder_keeps_skipped_rungs(ladder_api):
    _, outputs = ladder_api
    manifest = _valid_manifest()
    _write_manifest(outputs, JOB, json.dumps(manifest))
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 200 and r.json() == manifest


@pytest.mark.parametrize("bad_id", [
    "ladder_" + "A" * 32,            # uppercase hex
    "ladder_" + "a" * 31,            # too short
    "ladder_" + "a" * 33,            # too long
    "ladder_" + "g" * 32,            # not hex
    "job_" + "a" * 32,               # wrong prefix
    "ladder_" + "a" * 32 + ".json",
    "ladder_..",
    "%2e%2e",                        # "..", URL-encoded
    "ladder_" + "a" * 32 + "%00",    # NUL byte
])
def test_api_get_ladder_rejects_bad_ids(ladder_api, bad_id):
    r = api.get(f"/video/ladder/{bad_id}")
    assert r.status_code == 400 and r.json() == BAD_ID_DETAIL   # fixed text, id not echoed


# Literal ".." segments ("/video/ladder/..", "ladder_x/../ladder_y") are not here:
# HTTP clients remove dot segments (RFC 3986, 5.2.4) before sending, so they never
# reach the server as such; the encoded forms are covered here and above ("%2e%2e").
@pytest.mark.parametrize("path", [
    "/video/ladder/..%2F..%2Fetc%2Fpasswd",
    "/video/ladder/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
    "/video/ladder/ladder_" + "a" * 32 + "%2Fmanifest.json",
    "/video/ladder/ladder_" + "a" * 32 + "/manifest.json",
])
def test_api_get_ladder_traversal_ids_are_400(ladder_api, path):
    """Ids containing "/" (plain or encoded) reach the check and get 400, like any bad id."""
    _, outputs = ladder_api
    _write_manifest(outputs, JOB, json.dumps(_valid_manifest()))   # a real file nearby
    r = api.get(path)
    assert r.status_code == 400 and r.json() == BAD_ID_DETAIL


def test_api_get_ladder_unknown_id_is_404(ladder_api):
    r = api.get(f"/video/ladder/{JOB}")   # outputs folder does not even exist
    assert r.status_code == 404 and r.json() == {"detail": "Ladder not found"}


def test_api_get_ladder_folder_without_manifest_is_404(ladder_api):
    _, outputs = ladder_api
    (outputs / JOB).mkdir(parents=True)   # e.g. a ladder whose rungs all failed
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 404 and r.json() == {"detail": "Ladder not found"}


@pytest.mark.parametrize("text", [
    "{not json",                          # broken file
    json.dumps({"job_id": JOB}),          # valid JSON, missing fields
    json.dumps([1, 2, 3]),                # not an object
])
def test_api_get_ladder_bad_manifest_is_generic_500(ladder_api, text):
    _, outputs = ladder_api
    _write_manifest(outputs, JOB, text)
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 500 and r.json() == READ_ERROR_DETAIL
    assert str(outputs) not in r.text


def test_api_get_ladder_manifest_of_another_ladder_is_refused(ladder_api):
    """A manifest whose job_id is another ladder's is never returned.

    Only job_id differs (rung paths are under JOB), so only the job_id check
    can refuse it.
    """
    _, outputs = ladder_api
    other = "ladder_" + "b" * 32
    manifest = _valid_manifest()
    manifest["job_id"] = other
    _write_manifest(outputs, JOB, json.dumps(manifest))
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 500 and r.json() == READ_ERROR_DETAIL
    assert other not in r.text


@pytest.mark.parametrize("rung_path", [
    "/outputs/" + JOB + "/720p_vp9.mp4",     # absolute
    "/etc/passwd",
    "C:\\outputs\\720p_vp9.mp4",              # Windows absolute
    "720p_vp9.mp4",                           # no ladder folder
    "ladder_" + "b" * 32 + "/720p_vp9.mp4",   # another ladder's folder
    JOB + "/../secret.mp4",                   # leaves the folder
    JOB + "/sub/720p_vp9.mp4",                # not a plain file name
    JOB + "/..",
    JOB + "/",
])
def test_api_get_ladder_rung_path_outside_the_ladder_is_refused(ladder_api, rung_path):
    _, outputs = ladder_api
    manifest = _valid_manifest()
    manifest["rungs"][1]["path"] = rung_path
    _write_manifest(outputs, JOB, json.dumps(manifest))
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 500 and r.json() == READ_ERROR_DETAIL
    assert rung_path not in r.text


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt",
                    reason="symlinks need a POSIX file system")
def test_api_get_ladder_symlink_out_of_outputs_is_refused(ladder_api, tmp_path):
    """A ladder folder that is a symlink to somewhere else is never read.

    The outside manifest is fully valid for this ladder id (job_id and rung
    paths match), so only the containment check can refuse it: without that
    check this test gets 200 and fails.
    """
    _, outputs = ladder_api
    outside = tmp_path / "elsewhere"
    manifest = _valid_manifest()
    manifest["source_video"] = "outside_secret.mov"
    _write_manifest(outside, "x", json.dumps(manifest))
    outputs.mkdir(parents=True, exist_ok=True)
    os.symlink(outside / "x", outputs / JOB)
    r = api.get(f"/video/ladder/{JOB}")
    assert r.status_code == 500 and r.json() == READ_ERROR_DETAIL
    assert "outside_secret" not in r.text


# ============================================================
# Real ffmpeg (ffmpeg image only): the effect, not just the command
# ============================================================

def _ffprobe_json(path, *args):
    out = subprocess.run(["ffprobe", "-v", "error", *args, "-of", "json", str(path)],
                         capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg is only installed in the ffmpeg image")
@pytest.mark.parametrize("codec", ["h264", "hevc", "vp9", "av1_svt"])
def test_ladder_rungs_real_ffmpeg(tmp_path, monkeypatch, codec):
    """4 s 640x360 testsrc at 25 fps, 5.1 audio -> two rungs: sizes, falling bitrate,
    aligned keyframes, stereo AAC (like BBB 1080p, whose audio is 5.1)."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setattr(ffmpeg_worker, "OUTPUTS_DIR", str(outputs))
    # other tests leave a fake codec cache behind: detect the real encoders
    monkeypatch.setattr(ffmpeg_worker, "_codecs_cache", None)
    server, base, videos_dir, _ = _start_worker(tmp_path, monkeypatch)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error",
             "-f", "lavfi", "-i", "testsrc2=duration=4:size=640x360:rate=25",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ac", "6", "-shortest", str(videos_dir / "src.mp4")],
            check=True, timeout=60)
        src_audio = _ffprobe_json(videos_dir / "src.mp4", "-select_streams", "a:0",
                                  "-show_entries", "stream=channels")["streams"][0]
        assert src_audio["channels"] == 6          # the downmix below is really tested
        sizes = {}
        for name, (w, h, kbps) in {"hi": (640, 360, 800), "lo": (320, 180, 200)}.items():
            r = _encode(base, input_video="src.mp4", codec=codec, bitrate=kbps,
                        width=w, height=h, gop=50, container="mp4", output_dir=JOB,
                        output_file=f"{name}.mp4", duration=4)
            assert r.status_code == 200, r.text
            path = outputs / JOB / f"{name}.mp4"
            streams = {s["codec_type"]: s for s in _ffprobe_json(
                path, "-show_entries",
                "stream=codec_type,width,height,codec_name,channels")["streams"]}
            assert (streams["video"]["width"], streams["video"]["height"]) == (w, h)
            assert streams["audio"]["codec_name"] == "aac"
            assert streams["audio"]["channels"] == 2   # downmixed for HLS
            # key packets (MP4 sync samples), what a segmenter cuts at;
            # -skip_frame nokey is ignored by the VP9/AV1 decoders
            keyframes = [round(float(p["pts_time"]), 2) for p in _ffprobe_json(
                path, "-select_streams", "v:0",
                "-show_entries", "packet=pts_time,flags")["packets"]
                if "K" in p["flags"]]
            assert keyframes == [0.0, 2.0], keyframes   # every 2 s, same in both rungs
            sizes[name] = path.stat().st_size
        assert sizes["hi"] > sizes["lo"]
    finally:
        server.shutdown()
        server.server_close()


# ============================================================
# P2 Ex 5: HLS packaging tests
# ============================================================

class FakeHLSFFmpeg(FakePassFFmpeg):
    """FakeFFmpeg that simulates HLS segmentation output."""

    def __call__(self, cmd, **kwargs):
        if "-f" in cmd and cmd[cmd.index("-f") + 1] == "hls":
            # Simulate HLS segmentation: create segment files and playlist
            seg_pattern_idx = cmd.index("-hls_segment_filename") + 1
            seg_pattern = cmd[seg_pattern_idx]
            playlist_idx = cmd.index("-hls_segment_filename") + 3  # after pattern
            # Find the playlist output (last argument)
            playlist = cmd[-1]
            seg_dir = os.path.dirname(playlist)
            Path(seg_dir).mkdir(parents=True, exist_ok=True)
            # Create a fake playlist
            Path(playlist).write_text("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:6\n#EXT-X-PLAYLIST-TYPE:VOD\nseg_00000.ts\nseg_00001.ts\n#EXT-X-ENDLIST\n")
            # Create fake segment files
            for i in range(2):
                seg_file = seg_pattern.replace("%05d", f"{i:05d}")
                Path(seg_file).write_bytes(b"fake ts segment")
        return super().__call__(cmd, **kwargs)


@pytest.fixture
def hls_worker(tmp_path, monkeypatch):
    """Worker with faked ffmpeg for HLS packaging, OUTPUTS_DIR in tmp."""
    fake = FakeHLSFFmpeg()
    monkeypatch.setattr(ffmpeg_worker.subprocess, "run", fake)
    monkeypatch.setattr(ffmpeg_worker, "get_codecs", lambda: ALL_CODECS)
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setattr(ffmpeg_worker, "OUTPUTS_DIR", str(outputs))
    server, base, videos_dir, data_dir = _start_worker(tmp_path, monkeypatch)
    # Create a fake ladder job with manifest.json
    job_path = outputs / JOB
    job_path.mkdir()
    manifest = {
        "job_id": JOB,
        "source_video": "test.mov",
        "codec": "h264",
        "start": 0,
        "duration": 4,
        "source_height": 360,
        "gop_frames": 50,
        "gop_seconds": 2,
        "audio": "aac 128k",
        "rungs": [
            {"name": "360p", "width": 640, "height": 360, "target_video_kbps": 700,
             "status": "done", "path": f"{JOB}/360p_h264.mp4", "size_bytes": 100000,
             "total_kbps": 828.0, "encode_time_s": 2.5},
        ],
    }
    (job_path / "manifest.json").write_text(json.dumps(manifest))
    # Create a fake MP4 file for the rung
    (job_path / "360p_h264.mp4").write_bytes(b"fake mp4")
    yield base, fake, outputs
    server.shutdown()
    server.server_close()


def _hls_package(base, job_id):
    return requests.post(f"{base}/video/hls-package", json={"job_id": job_id}, timeout=5)


def test_worker_hls_package_creates_master_and_rendition(hls_worker):
    """HLS package: creates master.m3u8 and rendition playlist with segments."""
    base, fake, outputs = hls_worker
    r = _hls_package(base, JOB)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["success"] is True
    assert data["job_id"] == JOB
    assert "master.m3u8" in data["master_playlist"]
    assert len(data["renditions"]) == 1
    rend = data["renditions"][0]
    assert rend["name"] == "360p"
    assert rend["width"] == 640
    assert rend["height"] == 360
    assert rend["bandwidth_bps"] == 700_000
    assert rend["playlist"] == "360p/playlist.m3u8"
    # Check files were created
    hls_dir = outputs / JOB / "hls"
    assert (hls_dir / "master.m3u8").is_file()
    assert (hls_dir / "360p" / "playlist.m3u8").is_file()
    assert (hls_dir / "360p" / "seg_00000.ts").is_file()


def test_worker_hls_package_rejects_invalid_job_id(hls_worker):
    """Invalid job_id format returns 400."""
    base, _, _ = hls_worker
    for bad_id in ["ladder_short", "ladder_" + "x" * 32, "../ladder_" + "a" * 32, ""]:
        r = _hls_package(base, bad_id)
        assert r.status_code == 400, f"Expected 400 for {bad_id!r}, got {r.status_code}"


def test_worker_hls_package_missing_job_returns_404(hls_worker):
    """Non-existent job_id returns 404."""
    base, _, _ = hls_worker
    r = _hls_package(base, "ladder_" + "b" * 32)
    assert r.status_code == 404


def test_worker_hls_package_skips_failed_rungs(hls_worker):
    """Rungs with status != done are skipped."""
    base, fake, outputs = hls_worker
    # Update manifest with a failed rung
    job_path = outputs / JOB
    manifest = {
        "job_id": JOB,
        "source_video": "test.mov",
        "codec": "h264",
        "start": 0,
        "duration": 4,
        "source_height": 360,
        "gop_frames": 50,
        "gop_seconds": 2,
        "audio": "aac 128k",
        "rungs": [
            {"name": "360p", "width": 640, "height": 360, "target_video_kbps": 700,
             "status": "done", "path": f"{JOB}/360p_h264.mp4", "size_bytes": 100000,
             "total_kbps": 828.0, "encode_time_s": 2.5},
            {"name": "480p", "width": 854, "height": 480, "target_video_kbps": 1200,
             "status": "failed", "path": None, "size_bytes": None,
             "total_kbps": None, "encode_time_s": None},
        ],
    }
    (job_path / "manifest.json").write_text(json.dumps(manifest))
    r = _hls_package(base, JOB)
    assert r.status_code == 200
    data = r.json()
    assert len(data["renditions"]) == 1
    assert data["renditions"][0]["name"] == "360p"


# API tests for POST /video/hls-package
@pytest.fixture
def hls_api(tmp_path, monkeypatch):
    """Mocked FFmpeg client for HLS packaging API tests."""
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setenv("OUTPUTS_DIR", str(outputs))
    # Create a fake ladder job
    job_path = outputs / JOB
    job_path.mkdir()
    (job_path / "manifest.json").write_text(json.dumps({
        "job_id": JOB, "source_video": "test.mov", "codec": "h264",
        "start": 0, "duration": 4, "source_height": 360,
        "gop_frames": 50, "gop_seconds": 2, "audio": "aac 128k",
        "rungs": [{"name": "360p", "width": 640, "height": 360,
                   "target_video_kbps": 700, "status": "done",
                   "path": f"{JOB}/360p_h264.mp4", "size_bytes": 100000,
                   "total_kbps": 828.0, "encode_time_s": 2.5}],
    }))
    (job_path / "360p_h264.mp4").write_bytes(b"fake mp4")

    class FakeHLSClient:
        def package_hls(self, job_id):
            return {
                "success": True,
                "job_id": job_id,
                "master_playlist": f"{job_id}/hls/master.m3u8",
                "renditions": [{
                    "name": "360p", "width": 640, "height": 360,
                    "bandwidth_bps": 700_000, "playlist": "360p/playlist.m3u8",
                }],
            }
        def get_codecs(self):
            return ALL_CODECS

    with patch(VIDEO_CLIENT_PATCH) as get_client:
        client = MagicMock()
        client.package_hls.side_effect = FakeHLSClient().package_hls
        client.get_codecs.side_effect = FakeHLSClient().get_codecs
        get_client.return_value = client
        yield client, outputs


def test_api_hls_package_happy_path(hls_api):
    client, _ = hls_api
    r = api.post("/video/hls-package", params={"job_id": JOB})
    assert r.status_code == 200
    body = r.json()
    assert body["job_id"] == JOB
    assert "master.m3u8" in body["master_playlist"]
    assert len(body["renditions"]) == 1
    assert body["renditions"][0]["name"] == "360p"


def test_api_hls_package_validation(hls_api):
    # Invalid job_id format - worker validates and returns 400
    r = api.post("/video/hls-package", params={"job_id": "invalid"})
    assert r.status_code == 400


def test_api_hls_package_worker_failure(hls_api):
    client, _ = hls_api
    client.package_hls.side_effect = RuntimeError("FFmpeg /video/hls-package failed: HTTP 500")
    r = api.post("/video/hls-package", params={"job_id": JOB})
    assert r.status_code == 502
    assert r.json() == {"detail": "HLS packaging failed"}
