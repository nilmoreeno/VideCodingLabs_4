"""API endpoint tests using FastAPI TestClient.

Covers all endpoints: health, color, image/resize, image/chroma, jpeg/encode, battle.
"""
import io
import json
import sys
import numpy as np
from unittest.mock import patch, MagicMock
from PIL import Image
import pytest
from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)

# Patch target: where get_ffmpeg_client is USED (in battle router)
BATTLE_CLIENT_PATCH = "app.routers.battle.get_ffmpeg_client"


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def test_image():
    """Create a small test image as bytes."""
    img = Image.fromarray(np.random.randint(0, 256, (64, 64, 3), dtype=np.uint8))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture
def test_image_file(test_image):
    """Create a test image file tuple for multipart upload."""
    return ("test.png", io.BytesIO(test_image), "image/png")


# ============================================================
# GET /health
# ============================================================

def test_health_endpoint():
    """Test health check endpoint returns OK."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ============================================================
# GET / (root)
# ============================================================

def test_root_endpoint():
    """Test root endpoint returns API info."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "JPEG as a Service - Practice 1"
    assert "endpoints" in data
    assert "color" in data["endpoints"]
    assert "resize" in data["endpoints"]
    assert "chroma" in data["endpoints"]
    assert "jpeg_encode" in data["endpoints"]
    assert "battle" in data["endpoints"]


# ============================================================
# POST /color/rgb-to-yuv
# ============================================================

def test_color_rgb_to_yuv_single_pixel():
    """Test RGB to YUV conversion with single pixel."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 255, "g": 128, "b": 0}]}
    )
    assert response.status_code == 200
    data = response.json()
    assert "pixels" in data
    assert len(data["pixels"]) == 1
    pixel = data["pixels"][0]
    assert "y" in pixel and "u" in pixel and "v" in pixel
    assert 0 <= pixel["y"] <= 255
    assert 0 <= pixel["u"] <= 255
    assert 0 <= pixel["v"] <= 255


def test_color_rgb_to_yuv_multiple_pixels():
    """Test RGB to YUV conversion with multiple pixels."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [
            {"r": 255, "g": 0, "b": 0},
            {"r": 0, "g": 255, "b": 0},
            {"r": 0, "g": 0, "b": 255}
        ]}
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["pixels"]) == 3


def test_color_rgb_to_yuv_invalid_red():
    """Test RGB to YUV with invalid red value (>255)."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 256, "g": 128, "b": 0}]}
    )
    assert response.status_code == 422  # Validation error


def test_color_rgb_to_yuv_invalid_green():
    """Test RGB to YUV with invalid green value (<0)."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 100, "g": -1, "b": 0}]}
    )
    assert response.status_code == 422


def test_color_rgb_to_yuv_invalid_blue():
    """Test RGB to YUV with invalid blue value (>255)."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 100, "g": 100, "b": 300}]}
    )
    assert response.status_code == 422


def test_color_rgb_to_yuv_missing_field():
    """Test RGB to YUV with missing field."""
    response = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 100, "g": 100}]}  # missing 'b'
    )
    assert response.status_code == 422


# ============================================================
# POST /image/resize
# ============================================================

def test_image_resize_valid(test_image_file):
    """Test image resize with valid input."""
    response = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": 2}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    # Verify it's a valid image
    img = Image.open(io.BytesIO(response.content))
    assert img.size == (32, 32)  # 64/2 = 32


def test_image_resize_scale_1(test_image_file):
    """Test image resize with scale=1 (no change)."""
    response = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": 1}
    )
    assert response.status_code == 200
    img = Image.open(io.BytesIO(response.content))
    assert img.size == (64, 64)


def test_image_resize_invalid_scale_zero(test_image_file):
    """Test image resize with invalid scale=0."""
    response = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": 0}
    )
    assert response.status_code == 422  # Validation error (ge=1)


def test_image_resize_invalid_scale_negative(test_image_file):
    """Test image resize with negative scale."""
    response = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": -1}
    )
    assert response.status_code == 422


def test_image_resize_missing_file():
    """Test image resize without file."""
    response = client.post(
        "/image/resize",
        params={"scale": 2}
    )
    assert response.status_code == 422


def test_image_resize_invalid_file():
    """Test image resize with non-image file."""
    response = client.post(
        "/image/resize",
        files={"file": ("test.txt", io.BytesIO(b"not an image"), "text/plain")},
        params={"scale": 2}
    )
    assert response.status_code == 400


def test_image_resize_scale_too_large(test_image_file):
    """Test image resize with scale larger than image dimensions."""
    response = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": 100}  # 64/100 = 0
    )
    assert response.status_code == 400


# ============================================================
# POST /image/chroma
# ============================================================

@pytest.mark.parametrize("subsampling", ["4:4:4", "4:2:2", "4:2:0"])
def test_image_chroma_valid_modes(test_image_file, subsampling):
    """Test chroma subsampling with all valid modes."""
    response = client.post(
        "/image/chroma",
        files={"file": test_image_file},
        params={"subsampling": subsampling}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    img = Image.open(io.BytesIO(response.content))
    assert img.size == (64, 64)


def test_image_chroma_default_mode(test_image_file):
    """Test chroma subsampling with default mode (4:2:0)."""
    response = client.post(
        "/image/chroma",
        files={"file": test_image_file}
    )
    assert response.status_code == 200
    img = Image.open(io.BytesIO(response.content))
    assert img.size == (64, 64)


def test_image_chroma_invalid_mode(test_image_file):
    """Test chroma subsampling with invalid mode."""
    response = client.post(
        "/image/chroma",
        files={"file": test_image_file},
        params={"subsampling": "4:1:1"}
    )
    assert response.status_code == 422


def test_image_chroma_missing_file():
    """Test chroma subsampling without file."""
    response = client.post(
        "/image/chroma",
        params={"subsampling": "4:2:0"}
    )
    assert response.status_code == 422


def test_image_chroma_invalid_file():
    """Test chroma subsampling with non-image file."""
    response = client.post(
        "/image/chroma",
        files={"file": ("test.txt", io.BytesIO(b"not an image"), "text/plain")},
        params={"subsampling": "4:2:0"}
    )
    assert response.status_code == 400


# ============================================================
# POST /jpeg/encode
# ============================================================

def test_jpeg_encode_valid(test_image_file):
    """Test JPEG encoding with valid input."""
    response = client.post(
        "/jpeg/encode",
        files={"file": test_image_file},
        params={"quality_factor": 50}
    )
    assert response.status_code == 200
    data = response.json()
    assert "size_rle_pairs" in data
    assert "estimated_bytes" in data
    assert "psnr" in data
    assert "quality_factor" in data
    assert data["quality_factor"] == 50
    assert isinstance(data["psnr"], float)
    assert data["size_rle_pairs"] > 0
    assert data["estimated_bytes"] == data["size_rle_pairs"] * 2


def test_jpeg_encode_default_quality(test_image_file):
    """Test JPEG encoding with default quality factor."""
    response = client.post(
        "/jpeg/encode",
        files={"file": test_image_file}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["quality_factor"] == 50


@pytest.mark.parametrize("qf", [1, 10, 50, 90, 100])
def test_jpeg_encode_various_quality(test_image_file, qf):
    """Test JPEG encoding with various quality factors."""
    response = client.post(
        "/jpeg/encode",
        files={"file": test_image_file},
        params={"quality_factor": qf}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["quality_factor"] == qf


def test_jpeg_encode_invalid_quality_zero(test_image_file):
    """Test JPEG encoding with quality_factor=0."""
    response = client.post(
        "/jpeg/encode",
        files={"file": test_image_file},
        params={"quality_factor": 0}
    )
    assert response.status_code == 422


def test_jpeg_encode_invalid_quality_101(test_image_file):
    """Test JPEG encoding with quality_factor=101."""
    response = client.post(
        "/jpeg/encode",
        files={"file": test_image_file},
        params={"quality_factor": 101}
    )
    assert response.status_code == 422


def test_jpeg_encode_missing_file():
    """Test JPEG encoding without file."""
    response = client.post(
        "/jpeg/encode",
        params={"quality_factor": 50}
    )
    assert response.status_code == 422


def test_jpeg_encode_invalid_file():
    """Test JPEG encoding with non-image file."""
    response = client.post(
        "/jpeg/encode",
        files={"file": ("test.txt", io.BytesIO(b"not an image"), "text/plain")},
        params={"quality_factor": 50}
    )
    assert response.status_code == 400


# ============================================================
# POST /battle
# ============================================================

def test_battle_without_ffmpeg_service(test_image_file, monkeypatch):
    """Test battle endpoint returns 503 when FFmpeg service unavailable.

    Uses monkeypatch to unset FFMPEG_SERVICE_URL even if set by Docker Compose.
    """
    # Explicitly unset the env var to simulate FFmpeg service being unavailable
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    # Also need to clear the cached client so it picks up the new env
    import services.ffmpeg_client as ffmpeg_client_module
    ffmpeg_client_module._client = None

    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 503
    data = response.json()
    assert "detail" in data
    assert "FFmpeg service not available" in data["detail"]


def test_battle_missing_file():
    """Test battle endpoint without file."""
    response = client.post(
        "/battle",
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 422


def test_battle_invalid_target_size(test_image_file):
    """Test battle endpoint with invalid target_size_bytes."""
    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": 0}
    )
    assert response.status_code == 422

    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": -100}
    )
    assert response.status_code == 422


def test_battle_invalid_file():
    """Test battle endpoint with non-image file."""
    response = client.post(
        "/battle",
        files={"file": ("test.txt", io.BytesIO(b"not an image"), "text/plain")},
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 400


@patch(BATTLE_CLIENT_PATCH)
def test_battle_success(mock_get_client, test_image_file):
    """Test battle endpoint with mocked successful FFmpeg client."""
    # Create mock client
    mock_client = MagicMock()
    mock_client.is_available.return_value = True
    mock_client.battle.return_value = {
        "target_size_bytes": 5000,
        "jpeg": {
            "size_bytes": 4800,
            "psnr": 30.5,
            "ssim": 0.92,
            "quality_param": 15
        },
        "jpeg2000": {
            "size_bytes": 5100,
            "psnr": 32.1,
            "ssim": 0.95,
            "quality_param": 8
        },
        "winner": "jpeg2000"
    }
    mock_get_client.return_value = mock_client

    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["target_size_bytes"] == 5000
    assert "jpeg" in data
    assert "jpeg2000" in data
    assert data["winner"] in ("jpeg", "jpeg2000")
    assert data["jpeg"]["size_bytes"] == 4800
    assert data["jpeg2000"]["size_bytes"] == 5100
    assert data["winner"] == "jpeg2000"


@patch(BATTLE_CLIENT_PATCH)
def test_battle_jpeg_wins(mock_get_client, test_image_file):
    """Test battle endpoint when JPEG wins."""
    mock_client = MagicMock()
    mock_client.is_available.return_value = True
    mock_client.battle.return_value = {
        "target_size_bytes": 5000,
        "jpeg": {
            "size_bytes": 4800,
            "psnr": 35.0,
            "ssim": 0.98,
            "quality_param": 10
        },
        "jpeg2000": {
            "size_bytes": 5100,
            "psnr": 30.0,
            "ssim": 0.90,
            "quality_param": 8
        },
        "winner": "jpeg"
    }
    mock_get_client.return_value = mock_client

    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["winner"] == "jpeg"


@patch(BATTLE_CLIENT_PATCH)
def test_battle_ffmpeg_error(mock_get_client, test_image_file):
    """Test battle endpoint when FFmpeg client raises RuntimeError."""
    mock_client = MagicMock()
    mock_client.is_available.return_value = True
    mock_client.battle.side_effect = RuntimeError("FFmpeg failed")
    mock_get_client.return_value = mock_client

    response = client.post(
        "/battle",
        files={"file": test_image_file},
        params={"target_size_bytes": 5000}
    )
    assert response.status_code == 500
    data = response.json()
    assert "detail" in data
    assert "FFmpeg failed" in data["detail"]


# ============================================================
# Integration: Full pipeline test
# ============================================================

def test_full_pipeline_color_to_jpeg(test_image_file):
    """Test color conversion -> resize -> chroma -> jpeg encode pipeline."""
    # 1. Color conversion
    color_resp = client.post(
        "/color/rgb-to-yuv",
        json={"pixels": [{"r": 255, "g": 128, "b": 0}]}
    )
    assert color_resp.status_code == 200

    # 2. Resize
    resize_resp = client.post(
        "/image/resize",
        files={"file": test_image_file},
        params={"scale": 2}
    )
    assert resize_resp.status_code == 200

    # 3. Chroma
    chroma_resp = client.post(
        "/image/chroma",
        files={"file": test_image_file},
        params={"subsampling": "4:2:0"}
    )
    assert chroma_resp.status_code == 200

    # 4. JPEG encode
    jpeg_resp = client.post(
        "/jpeg/encode",
        files={"file": test_image_file},
        params={"quality_factor": 50}
    )
    assert jpeg_resp.status_code == 200


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

# ============================================================
# GET /version
# ============================================================

VERSION_CLIENT_PATCH = "app.routers.version.get_ffmpeg_client"


@patch(VERSION_CLIENT_PATCH)
def test_version_success(mock_get_client):
    """API version comes from the app, FFmpeg version from the worker."""
    mock_get_client.return_value.ffmpeg_version.return_value = "5.1.6-0+deb12u1"
    response = client.get("/version")
    assert response.status_code == 200
    assert response.json() == {"api_version": app.version,
                               "ffmpeg_version": "5.1.6-0+deb12u1"}


@patch(VERSION_CLIENT_PATCH)
def test_version_worker_failure_is_generic_503(mock_get_client):
    """Worker failure: 503 with a fixed message, no internal details."""
    mock_get_client.return_value.ffmpeg_version.side_effect = RuntimeError(
        "FFmpeg worker /version unreachable: http://ffmpeg:8080 /data")
    response = client.get("/version")
    assert response.status_code == 503
    assert response.json() == {"detail": "FFmpeg service not available"}


def test_version_post_not_allowed():
    """Only GET is offered."""
    assert client.post("/version").status_code == 405


def test_ffmpeg_client_version_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).ffmpeg_version()


# ============================================================
# S2 Ex 2: GET /video/list, POST /video/resolution
# ============================================================

VIDEO_CLIENT_PATCH = "app.routers.video.get_ffmpeg_client"


@pytest.fixture
def videos(tmp_path, monkeypatch):
    """A fake /videos dir with one (fake) clip; returns (videos_dir, data_dir)."""
    videos_dir = tmp_path / "videos"
    data_dir = tmp_path / "data"
    videos_dir.mkdir()
    data_dir.mkdir()
    (videos_dir / "clip.mp4").write_bytes(b"not really a video")
    (videos_dir / "notes.txt").write_text("not a video")
    (tmp_path / "secret.mp4").write_bytes(b"outside /videos")
    monkeypatch.setenv("VIDEOS_DIR", str(videos_dir))
    return videos_dir, data_dir


def _fake_output(data_dir, content=b"fake mp4 bytes"):
    """Stand-in for the worker's output file in the shared dir."""
    out = data_dir / "video_resize_test.mp4"
    out.write_bytes(content)
    return out


def test_video_list(videos):
    """Only video files are listed, with their size."""
    response = client.get("/video/list")
    assert response.status_code == 200
    assert response.json() == {"videos": [{"name": "clip.mp4", "size_bytes": 18}]}


def test_video_list_missing_dir(monkeypatch, tmp_path):
    """No /videos mount: an empty list, not an error."""
    monkeypatch.setenv("VIDEOS_DIR", str(tmp_path / "nope"))
    assert client.get("/video/list").json() == {"videos": []}


# ============================================================
# P2 Ex 1: GET /video/codecs
# ============================================================

CODECS_RESPONSE = {
    "codecs": {
        "h264": True,
        "vp8": True,
        "vp9": True,
        "hevc": True,
        "av1_aom": True,
        "av1_svt": True,
    },
    "filters": {
        "vmaf": False,
        "libvmaf": False,
    },
}

CODECS_RESPONSE_PARTIAL = {
    "codecs": {
        "h264": False,
        "vp8": True,
        "vp9": False,
        "hevc": True,
        "av1_aom": False,
        "av1_svt": True,
    },
    "filters": {
        "vmaf": True,
        "libvmaf": False,
    },
}


@patch(VIDEO_CLIENT_PATCH)
def test_video_codecs_success(mock_get_client, videos):
    """GET /video/codecs returns the worker's codec and filter availability."""
    mock_get_client.return_value.get_codecs.return_value = CODECS_RESPONSE
    response = client.get("/video/codecs")
    assert response.status_code == 200
    body = response.json()
    assert body == CODECS_RESPONSE
    mock_get_client.return_value.get_codecs.assert_called_once()


@patch(VIDEO_CLIENT_PATCH)
def test_video_codecs_partial_availability(mock_get_client, videos):
    """GET /video/codecs works with partial availability."""
    mock_get_client.return_value.get_codecs.return_value = CODECS_RESPONSE_PARTIAL
    response = client.get("/video/codecs")
    assert response.status_code == 200
    body = response.json()
    assert body == CODECS_RESPONSE_PARTIAL
    assert body["codecs"]["vp8"] is True
    assert body["codecs"]["vp9"] is False
    assert body["filters"]["vmaf"] is True


@patch(VIDEO_CLIENT_PATCH)
def test_video_codecs_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.get_codecs.side_effect = RuntimeError(
        "FFmpeg worker /codecs unreachable: http://ffmpeg:8080 /codecs")
    response = client.get("/video/codecs")
    assert response.status_code == 502
    assert response.json() == {"detail": "Video codecs check failed"}


def test_ffmpeg_client_get_codecs_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).get_codecs()


@pytest.mark.parametrize("status,body,ok", [
    (200, {"success": True, **CODECS_RESPONSE}, True),
    (200, {"success": True}, False),                   # missing fields
    (200, {"success": True, "codecs": "not a dict"}, False),
    (200, {"success": True, "filters": "not a dict"}, False),
    (200, {"success": False, **CODECS_RESPONSE}, False),
    (404, {"success": False, "error": "Not found"}, False),
    (200, ["not", "a", "dict"], False),
    (200, ValueError("no JSON"), False),
])
def test_ffmpeg_client_get_codecs_calls_worker(tmp_path, status, body, ok):
    """The client calls GET /codecs; anything but the expected structure raises."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_get(url, timeout):
        assert url == "http://ffmpeg:8080/codecs"
        assert timeout == 10
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.get", side_effect=fake_get):
        if ok:
            result = fc.get_codecs()
            assert result == CODECS_RESPONSE
        else:
            with pytest.raises(RuntimeError):
                fc.get_codecs()
    assert list(tmp_path.iterdir()) == []      # nothing written to the shared dir


def test_ffmpeg_client_get_codecs_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.get",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.get_codecs()


# ============================================================
# P2 Ex 2: POST /video/encode
# ============================================================

def _fake_encode_output(data_dir, codec, content=b"fake encoded bytes"):
    """Stand-in for the worker's output file in the shared dir."""
    ext = ".webm" if codec in ("vp8", "vp9") else ".mp4"
    out = data_dir / f"video_encode_{codec}_test{ext}"
    out.write_bytes(content)
    return out


@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_success(mock_get_client, videos):
    """The worker output is returned as a WebM/MP4 download and deleted afterwards."""
    _, data_dir = videos
    for codec in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt"):
        out = _fake_encode_output(data_dir, codec)
        mock_get_client.return_value.encode_video.return_value = out
        mock_get_client.return_value.get_codecs.return_value = {
            "codecs": {c: True for c in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
            "filters": {"vmaf": False, "libvmaf": False},
        }
        response = client.post("/video/encode",
                               params={"video": "clip.mp4", "codec": codec})
        assert response.status_code == 200
        ext = ".webm" if codec in ("vp8", "vp9") else ".mp4"
        media_type = "video/webm" if ext == ".webm" else "video/mp4"
        assert response.headers["content-type"] == media_type
        assert f'filename="clip_{codec}{ext}"' in response.headers["content-disposition"]
        assert response.content == b"fake encoded bytes"
        mock_get_client.return_value.encode_video.assert_called_with(
            "clip.mp4", codec, 0, 10, None)
        assert not out.exists()   # background task removed the temp file
        mock_get_client.reset_mock()


@pytest.mark.parametrize("codec,media_type", [
    ("vp8", "video/webm"),
    ("vp9", "video/webm"),
    ("hevc", "video/mp4"),
    ("av1_aom", "video/mp4"),
    ("av1_svt", "video/mp4"),
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_with_start_duration(mock_get_client, codec, media_type, videos):
    """start and duration are passed through to the worker."""
    _, data_dir = videos
    out = _fake_encode_output(data_dir, codec)
    mock_get_client.return_value.encode_video.return_value = out
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/encode", params={
        "video": "clip.mp4", "codec": codec, "start": 5, "duration": 3})
    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    mock_get_client.return_value.encode_video.assert_called_once_with(
        "clip.mp4", codec, 5, 3, None)
    assert not out.exists()


@pytest.mark.parametrize("params,status", [
    ({"codec": "vp8", "duration": 31}, 422),               # longer than 30 s
    ({"codec": "vp8", "duration": 0}, 422),
    ({"codec": "vp8", "start": -1}, 422),
    ({"codec": "vp8", "start": 86401}, 422),               # above max start
    ({"codec": "unknown"}, 422),                           # unknown codec
    ({"codec": "vp8", "start": "x"}, 422),
    ({"codec": "vp8", "duration": "x"}, 422),
    ({}, 422),                                             # missing codec
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_invalid_params(mock_get_client, params, status, videos):
    """Invalid params: 422 and the worker is never called."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/encode", params={"video": "clip.mp4", **params})
    assert response.status_code == status
    mock_get_client.return_value.encode_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_unavailable_codec(mock_get_client, videos):
    """Codec not available in worker: 400."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {"vp8": True, "vp9": False, "hevc": True, "av1_aom": False, "av1_svt": True},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/encode", params={"video": "clip.mp4", "codec": "vp9"})
    assert response.status_code == 400
    assert "not available" in response.json()["detail"]
    mock_get_client.return_value.encode_video.assert_not_called()


@pytest.mark.parametrize("path,params", [
    ("/video/encode", {}),                                   # codec missing
    ("/video/encode", {"codec": "vp8"}),                     # video missing
    ("/video/encode", {"video": "missing.mp4", "codec": "vp8"}),  # unknown video
    ("/video/encode", {"video": "../secret.mp4", "codec": "vp8"}),  # path trick
    ("/video/encode", {"video": "notes.txt", "codec": "vp8"}),     # not a video
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_unknown_and_invalid_video(mock_get_client, path, params, videos):
    """Unknown video: 404; path tricks: 400; missing param: 422; worker not called."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post(path, params=params)
    if "missing.mp4" in str(params):
        assert response.status_code == 404
        assert response.json() == {"detail": "Video not found"}
    elif "../" in str(params) or "notes.txt" in str(params):
        assert response.status_code == 400
        assert response.json() == {"detail": "Invalid video name"}
    else:
        assert response.status_code == 422
    mock_get_client.return_value.encode_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_encode_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    mock_get_client.return_value.encode_video.side_effect = RuntimeError(
        "FFmpeg /video/encode failed: HTTP 500 /data/video_encode_x.webm")
    response = client.post("/video/encode", params={"video": "clip.mp4", "codec": "vp8"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video encoding failed"}


def test_ffmpeg_client_encode_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).encode_video("clip.mp4", "vp8")


@pytest.mark.parametrize("status,body,write_output,ok", [
    (200, {"success": True}, True, True),       # success
    (200, {"success": False}, False, False),    # worker says it failed
    (404, {"success": False}, False, False),    # e.g. input not found
    (200, {"success": True}, False, False),     # success but no output file
])
def test_ffmpeg_client_encode_video_calls_worker(tmp_path, status, body, write_output, ok):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/encode"
        assert json["input_video"] == "clip.mp4"
        assert json["codec"] == "vp8"
        assert (json["start"], json["duration"]) == (2, 4)
        assert json["output_file"].endswith(".webm") and "/" not in json["output_file"]
        assert timeout == FFmpegClient.VIDEO_HTTP_TIMEOUT_S
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"webm")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            out = fc.encode_video("clip.mp4", "vp8", 2, 4)
            assert out.is_file() and out.read_bytes() == b"webm" and out.parent == tmp_path
            assert out.suffix == ".webm"
        else:
            with pytest.raises(RuntimeError):
                fc.encode_video("clip.mp4", "vp8", 2, 4)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_encode_video_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.encode_video("clip.mp4", "vp8")


@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_success(mock_get_client, videos):
    """The worker output is returned as an MP4 download and deleted afterwards."""
    _, data_dir = videos
    out = _fake_output(data_dir)
    mock_get_client.return_value.resize_video.return_value = out
    response = client.post("/video/resolution",
                           params={"video": "clip.mp4", "width": 640, "height": 360})
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert 'filename="clip_640x360.mp4"' in response.headers["content-disposition"]
    assert response.content == b"fake mp4 bytes"
    mock_get_client.return_value.resize_video.assert_called_once_with(
        "clip.mp4", 640, 360, 0, 10)
    assert not out.exists()   # background task removed the temp file


@pytest.mark.parametrize("preset,size", [("360p", (640, 360)), ("480p", (854, 480)),
                                         ("720p", (1280, 720)), ("1080p", (1920, 1080))])
@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_presets(mock_get_client, preset, size, videos):
    """Presets map to fixed 16:9 sizes; start and duration are passed through."""
    mock_get_client.return_value.resize_video.return_value = _fake_output(videos[1])
    response = client.post("/video/resolution", params={
        "video": "clip.mp4", "preset": preset, "start": 5, "duration": 3})
    assert response.status_code == 200
    mock_get_client.return_value.resize_video.assert_called_once_with(
        "clip.mp4", *size, 5, 3)


@pytest.mark.parametrize("params,status", [
    ({"width": 641, "height": 360}, 400),                    # odd width
    ({"width": 640, "height": 361}, 400),                    # odd height
    ({"width": 640}, 400),                                   # height missing
    ({}, 400),                                               # no size at all
    ({"preset": "720p", "width": 640, "height": 360}, 400),  # both ways at once
    ({"width": 32, "height": 360}, 422),                     # below 64
    ({"width": 4000, "height": 360}, 422),                   # above 3840
    ({"width": 640, "height": 2200}, 422),                   # above 2160
    ({"width": "abc", "height": 360}, 422),
    ({"preset": "4k"}, 422),                                 # unknown preset
    ({"preset": "360p", "duration": 31}, 422),               # longer than 30 s
    ({"preset": "360p", "duration": 0}, 422),
    ({"preset": "360p", "start": -1}, 422),
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_invalid_size(mock_get_client, params, status, videos):
    """Invalid sizes, presets or times never reach the worker."""
    response = client.post("/video/resolution", params={"video": "clip.mp4", **params})
    assert response.status_code == status
    mock_get_client.return_value.resize_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_unknown_video(mock_get_client, videos):
    """A valid name that does not exist in /videos: 404."""
    response = client.post("/video/resolution",
                           params={"video": "missing.mp4", "preset": "360p"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    mock_get_client.return_value.resize_video.assert_not_called()


@pytest.mark.parametrize("name", [
    "../secret.mp4", "..", ".", "/etc/passwd", "/videos/clip.mp4",
    "sub/clip.mp4", "..\\secret.mp4", "notes.txt", "clip.mp4\x00.txt", "",
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_path_tricks(mock_get_client, name, videos):
    """Only plain video names inside /videos are accepted."""
    response = client.post("/video/resolution", params={"video": name, "preset": "360p"})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid video name"}
    mock_get_client.return_value.resize_video.assert_not_called()


import sys

@pytest.mark.skipif(sys.platform == "win32", reason="symlinks require admin on Windows")
@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_symlink_escape(mock_get_client, videos):
    """A symlink in /videos pointing outside it is refused."""
    videos_dir, _ = videos
    (videos_dir / "link.mp4").symlink_to(videos_dir.parent / "secret.mp4")
    response = client.post("/video/resolution", params={"video": "link.mp4", "preset": "360p"})
    assert response.status_code == 400
    assert client.get("/video/list").json()["videos"] == [
        {"name": "clip.mp4", "size_bytes": 18}]
    mock_get_client.return_value.resize_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_resolution_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.resize_video.side_effect = RuntimeError(
        "FFmpeg /video/resize failed: HTTP 500 /data/video_resize_x.mp4")
    response = client.post("/video/resolution", params={"video": "clip.mp4", "preset": "360p"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video processing failed"}


def test_ffmpeg_client_resize_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).resize_video("clip.mp4", 640, 360)


@pytest.mark.parametrize("status,body,write_output", [
    (200, {"success": True}, True),        # success: path to the output returned
    (200, {"success": False}, False),      # worker says it failed
    (404, {"success": False}, False),      # e.g. input not found in the worker
    (200, {"success": True}, False),       # success but no output file
])
def test_ffmpeg_client_resize_video_calls_worker(tmp_path, status, body, write_output):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/resize"
        assert json["input_video"] == "clip.mp4"
        assert (json["width"], json["height"], json["start"], json["duration"]) == (640, 360, 2, 4)
        assert timeout == FFmpegClient.VIDEO_HTTP_TIMEOUT_S
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if write_output:
            out = fc.resize_video("clip.mp4", 640, 360, 2, 4)
            assert out.read_bytes() == b"mp4" and out.parent == tmp_path
        else:
            with pytest.raises(RuntimeError):
                fc.resize_video("clip.mp4", 640, 360, 2, 4)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_resize_video_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.resize_video("clip.mp4", 640, 360)


# ============================================================
# S2 Ex 3: POST /video/chroma, POST /video/chroma/compare
# ============================================================

PIX_FMTS = {"4:4:4": "yuv444p", "4:2:2": "yuv422p", "4:2:0": "yuv420p"}
FAKE_SIZES = {"4:4:4": 4000, "4:2:2": 3000, "4:2:0": 2000}


def _fake_chroma(data_dir):
    """side_effect for chroma_video: writes an output file, returns a fake probe."""
    def chroma_video(video, subsampling, start, duration):
        out = data_dir / f"video_chroma_{subsampling.replace(':', '')}.mp4"
        out.write_bytes(b"fake " + subsampling.encode())
        return out, {"pix_fmt": PIX_FMTS[subsampling], "width": 64, "height": 32,
                     "frames": 25, "duration": 1.0,
                     "size_bytes": FAKE_SIZES[subsampling]}
    return chroma_video


@pytest.mark.parametrize("mode", ["4:4:4", "4:2:2", "4:2:0"])
@patch(VIDEO_CLIENT_PATCH)
def test_video_chroma_each_mode(mock_get_client, mode, videos):
    """Each mode: the MP4 is downloaded and the temp file deleted afterwards."""
    _, data_dir = videos
    mock_get_client.return_value.chroma_video.side_effect = _fake_chroma(data_dir)
    response = client.post("/video/chroma", params={
        "video": "clip.mp4", "subsampling": mode, "start": 2, "duration": 3})
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    tag = mode.replace(":", "")
    assert f'filename="clip_{tag}.mp4"' in response.headers["content-disposition"]
    assert response.content == b"fake " + mode.encode()
    mock_get_client.return_value.chroma_video.assert_called_once_with("clip.mp4", mode, 2, 3)
    assert list(data_dir.iterdir()) == []   # background task removed the temp file


def test_video_chroma_defaults(videos):
    """start and duration default to 0 and 10 s."""
    with patch(VIDEO_CLIENT_PATCH) as mock_get_client:
        mock_get_client.return_value.chroma_video.side_effect = _fake_chroma(videos[1])
        assert client.post("/video/chroma", params={
            "video": "clip.mp4", "subsampling": "4:2:0"}).status_code == 200
        mock_get_client.return_value.chroma_video.assert_called_once_with(
            "clip.mp4", "4:2:0", 0, 10)


BAD_TIMES = [{"duration": 31}, {"duration": 0}, {"start": -1}, {"start": "x"}]


@pytest.mark.parametrize("path,params", [
    ("/video/chroma", {}),                                   # subsampling missing
    ("/video/chroma", {"subsampling": "4:1:1"}),
    ("/video/chroma", {"subsampling": "yuv420p"}),
    ("/video/chroma", {"subsampling": "444"}),
    ("/video/chroma", {"subsampling": "4:2:0,format=gray"}),  # injection attempt
    *[("/video/chroma", {"subsampling": "4:2:0", **t}) for t in BAD_TIMES],
    *[("/video/chroma/compare", t) for t in BAD_TIMES],
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_chroma_invalid_params(mock_get_client, path, params, videos):
    """Invalid mode or times: 422 and the worker is never called."""
    response = client.post(path, params={"video": "clip.mp4", **params})
    assert response.status_code == 422
    mock_get_client.return_value.chroma_video.assert_not_called()


@pytest.mark.parametrize("path,extra", [("/video/chroma", {"subsampling": "4:2:0"}),
                                        ("/video/chroma/compare", {})])
@patch(VIDEO_CLIENT_PATCH)
def test_video_chroma_unknown_and_invalid_video(mock_get_client, path, extra, videos):
    """Unknown video: 404; path tricks: 400; the worker is never called."""
    response = client.post(path, params={"video": "missing.mp4", **extra})
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    response = client.post(path, params={"video": "../secret.mp4", **extra})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid video name"}
    mock_get_client.return_value.chroma_video.assert_not_called()


@pytest.mark.parametrize("path,extra", [("/video/chroma", {"subsampling": "4:4:4"}),
                                        ("/video/chroma/compare", {})])
@patch(VIDEO_CLIENT_PATCH)
def test_video_chroma_worker_failure_is_generic(mock_get_client, path, extra, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.chroma_video.side_effect = RuntimeError(
        "FFmpeg /video/chroma failed: HTTP 500 /data/video_chroma_x.mp4")
    response = client.post(path, params={"video": "clip.mp4", **extra})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video processing failed"}


@patch(VIDEO_CLIENT_PATCH)
def test_video_chroma_compare(mock_get_client, videos):
    """Three encodes of the same segment; sizes, bitrates, raw sizes and ratios."""
    _, data_dir = videos
    mock_get_client.return_value.chroma_video.side_effect = _fake_chroma(data_dir)
    response = client.post("/video/chroma/compare",
                           params={"video": "clip.mp4", "start": 1, "duration": 1})
    assert response.status_code == 200
    body = response.json()
    assert (body["width"], body["height"], body["frames"]) == (64, 32, 25)
    assert [m["subsampling"] for m in body["modes"]] == ["4:4:4", "4:2:2", "4:2:0"]
    assert [m["pix_fmt"] for m in body["modes"]] == ["yuv444p", "yuv422p", "yuv420p"]
    assert [m["encoded_size_bytes"] for m in body["modes"]] == [4000, 3000, 2000]
    assert [m["bitrate_kbps"] for m in body["modes"]] == [32.0, 24.0, 16.0]
    # 64 x 32 x 25 frames x 3 / 2 / 1.5 bytes per pixel
    assert [m["raw_size_bytes"] for m in body["modes"]] == [153600, 102400, 76800]
    assert [m["raw_ratio_vs_444"] for m in body["modes"]] == [1.0, 0.667, 0.5]
    assert [m["encoded_ratio_vs_444"] for m in body["modes"]] == [1.0, 0.75, 0.5]
    calls = mock_get_client.return_value.chroma_video.call_args_list
    assert [c.args for c in calls] == [("clip.mp4", m, 1, 1)
                                       for m in ("4:4:4", "4:2:2", "4:2:0")]
    assert list(data_dir.iterdir()) == []   # every temp output deleted


def test_ffmpeg_client_chroma_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).chroma_video("clip.mp4", "4:2:0")


PROBE = {"pix_fmt": "yuv422p", "width": 64, "height": 32, "frames": 25,
         "duration": 1.0, "size_bytes": 1234}


@pytest.mark.parametrize("status,body,write_output,ok", [
    (200, {"success": True, **PROBE}, True, True),
    (200, {"success": True}, True, False),         # no probe data
    (200, {"success": False}, False, False),
    (400, {"success": False}, False, False),
    (200, {"success": True, **PROBE}, False, False),  # success but no output file
])
def test_ffmpeg_client_chroma_video_calls_worker(tmp_path, status, body, write_output, ok):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/chroma"
        assert json["input_video"] == "clip.mp4" and json["subsampling"] == "4:2:2"
        assert (json["start"], json["duration"]) == (3, 4)
        assert json["output_file"].endswith(".mp4") and "/" not in json["output_file"]
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            path, info = fc.chroma_video("clip.mp4", "4:2:2", 3, 4)
            assert path.is_file() and info == PROBE
        else:
            with pytest.raises(RuntimeError):
                fc.chroma_video("clip.mp4", "4:2:2", 3, 4)
            assert list(tmp_path.iterdir()) == []


# ============================================================
# S2 Ex 4: GET /video/info
# ============================================================

INFO_PROBE = {
    "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "10.000000",
               "size": "1250000", "bit_rate": "1000000", "nb_streams": 2},
    "streams": [
        {"index": 0, "codec_type": "video", "codec_name": "h264", "profile": "High",
         "level": 31, "width": 1280, "height": 720, "avg_frame_rate": "24/1",
         "pix_fmt": "yuv420p", "bit_rate": "870000", "nb_frames": "240"},
        {"index": 1, "codec_type": "audio", "codec_name": "aac", "profile": "LC",
         "channels": 2, "channel_layout": "stereo", "sample_rate": "48000",
         "bit_rate": "128000"},
    ],
}


@patch(VIDEO_CLIENT_PATCH)
def test_video_info_success(mock_get_client, videos):
    """The worker's ffprobe JSON is summarised: container, video, audio."""
    mock_get_client.return_value.probe_video.return_value = INFO_PROBE
    response = client.get("/video/info", params={"video": "clip.mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["file"] == "clip.mp4"
    assert body["container"]["bit_rate_kbps"] == 1000.0
    assert body["container"]["nb_streams"] == 2
    video = body["video"]
    assert (video["codec"], video["profile"], video["level"]) == ("h264", "High", "3.1")
    assert (video["fps"], video["pix_fmt"], video["nb_frames"]) == (24.0, "yuv420p", 240)
    assert video["color_space"] is None            # not in the probe -> null
    assert body["audio"][0]["sample_rate_hz"] == 48000
    mock_get_client.return_value.probe_video.assert_called_once_with("clip.mp4")


@patch(VIDEO_CLIENT_PATCH)
def test_video_info_no_streams(mock_get_client, videos):
    """A probe without streams: video null, audio empty, still 200."""
    mock_get_client.return_value.probe_video.return_value = {"format": {}, "streams": []}
    body = client.get("/video/info", params={"video": "clip.mp4"}).json()
    assert body["video"] is None and body["audio"] == []
    assert body["container"]["nb_streams"] == 0


@patch(VIDEO_CLIENT_PATCH)
def test_video_info_unknown_and_invalid_video(mock_get_client, videos):
    """Unknown video: 404; path tricks: 400; missing param: 422; worker not called."""
    response = client.get("/video/info", params={"video": "missing.mp4"})
    assert response.status_code == 404 and response.json() == {"detail": "Video not found"}
    for bad in ("../secret.mp4", "notes.txt"):
        response = client.get("/video/info", params={"video": bad})
        assert response.status_code == 400
    assert client.get("/video/info").status_code == 422
    mock_get_client.return_value.probe_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_info_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.probe_video.side_effect = RuntimeError(
        "FFmpeg /video/probe failed: HTTP 500 /videos/clip.mp4")
    response = client.get("/video/info", params={"video": "clip.mp4"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video probe failed"}


def test_ffmpeg_client_probe_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).probe_video("clip.mp4")


@pytest.mark.parametrize("status,body,ok", [
    (200, {"success": True, "probe": INFO_PROBE}, True),
    (200, {"success": True}, False),                   # no probe
    (200, {"success": True, "probe": "text"}, False),
    (200, {"success": False, "probe": INFO_PROBE}, False),
    (404, {"success": False, "error": "Input video not found"}, False),
    (200, ["not", "a", "dict"], False),
    (200, ValueError("no JSON"), False),
])
def test_ffmpeg_client_probe_video_calls_worker(tmp_path, status, body, ok):
    """The client sends only the video name; anything but a probe dict raises."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/probe"
        assert json == {"input_video": "clip.mp4"}
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            assert fc.probe_video("clip.mp4") == INFO_PROBE
        else:
            with pytest.raises(RuntimeError):
                fc.probe_video("clip.mp4")
    assert list(tmp_path.iterdir()) == []      # nothing written to the shared dir


# ============================================================
# S2 Ex 6: GET /video/tracks
# ============================================================

TRACKS_PROBE = {
    "success": True,
    "track_count": 4,
    "tracks": [
        {"index": 0, "type": "video", "codec": "h264"},
        {"index": 1, "type": "audio", "codec": "aac"},
        {"index": 2, "type": "audio", "codec": "mp3"},
        {"index": 3, "type": "audio", "codec": "ac3"},
    ],
}

TRACKS_PROBE_EMPTY = {"success": True, "track_count": 0, "tracks": []}


@patch(VIDEO_CLIENT_PATCH)
def test_video_tracks_success(mock_get_client, videos):
    """Track counter returns track_count and list of tracks with index, type, codec."""
    mock_get_client.return_value.get_video_tracks.return_value = {
        "track_count": 4,
        "tracks": [
            {"index": 0, "type": "video", "codec": "h264"},
            {"index": 1, "type": "audio", "codec": "aac"},
            {"index": 2, "type": "audio", "codec": "mp3"},
            {"index": 3, "type": "audio", "codec": "ac3"},
        ],
    }
    response = client.get("/video/tracks", params={"video": "clip.mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "clip.mp4"
    assert body["track_count"] == 4
    assert len(body["tracks"]) == 4
    assert body["tracks"][0] == {"index": 0, "type": "video", "codec": "h264"}
    assert body["tracks"][1] == {"index": 1, "type": "audio", "codec": "aac"}
    assert body["tracks"][2] == {"index": 2, "type": "audio", "codec": "mp3"}
    assert body["tracks"][3] == {"index": 3, "type": "audio", "codec": "ac3"}
    mock_get_client.return_value.get_video_tracks.assert_called_once_with("clip.mp4")


@patch(VIDEO_CLIENT_PATCH)
def test_video_tracks_empty(mock_get_client, videos):
    """Video with no tracks: track_count=0, tracks=[]."""
    mock_get_client.return_value.get_video_tracks.return_value = {
        "track_count": 0,
        "tracks": [],
    }
    response = client.get("/video/tracks", params={"video": "clip.mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["track_count"] == 0
    assert body["tracks"] == []


@patch(VIDEO_CLIENT_PATCH)
def test_video_tracks_unknown_and_invalid_video(mock_get_client, videos):
    """Unknown video: 404; path tricks: 400; missing param: 422; worker not called."""
    response = client.get("/video/tracks", params={"video": "missing.mp4"})
    assert response.status_code == 404 and response.json() == {"detail": "Video not found"}
    for bad in ("../secret.mp4", "notes.txt"):
        response = client.get("/video/tracks", params={"video": bad})
        assert response.status_code == 400
    assert client.get("/video/tracks").status_code == 422
    mock_get_client.return_value.get_video_tracks.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_tracks_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.get_video_tracks.side_effect = RuntimeError(
        "FFmpeg /video/tracks failed: HTTP 500 /videos/clip.mp4")
    response = client.get("/video/tracks", params={"video": "clip.mp4"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video tracks failed"}


def test_ffmpeg_client_get_video_tracks_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).get_video_tracks("clip.mp4")


@pytest.mark.parametrize("status,body,ok", [
    (200, {"success": True, "track_count": 2, "tracks": [{"index": 0, "type": "video", "codec": "h264"},
                                                           {"index": 1, "type": "audio", "codec": "aac"}]}, True),
    (200, {"success": True}, False),                   # missing fields
    (200, {"success": True, "track_count": "x", "tracks": []}, False),  # track_count not int
    (200, {"success": True, "track_count": 1, "tracks": "not a list"}, False),
    (200, {"success": False, "track_count": 2, "tracks": []}, False),
    (404, {"success": False, "error": "Input video not found"}, False),
    (200, ["not", "a", "dict"], False),
    (200, ValueError("no JSON"), False),
])
def test_ffmpeg_client_get_video_tracks_calls_worker(tmp_path, status, body, ok):
    """The client sends only the video name; anything but the expected structure raises."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/tracks"
        assert json == {"input_video": "clip.mp4"}
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            result = fc.get_video_tracks("clip.mp4")
            assert result["track_count"] == 2
            assert len(result["tracks"]) == 2
        else:
            with pytest.raises(RuntimeError):
                fc.get_video_tracks("clip.mp4")
    assert list(tmp_path.iterdir()) == []      # nothing written to the shared dir


# ============================================================
# S2 Ex 5: POST /video/bbb-container
# ============================================================

def _bbb_probe(duration="30.000000", audio=True):
    """ffprobe-like JSON of a source clip (what client.probe_video returns)."""
    streams = [{"index": 0, "codec_type": "video", "codec_name": "h264"}]
    if audio:
        streams.append({"index": 1, "codec_type": "audio", "codec_name": "aac",
                        "channels": 6})
    return {"format": {"duration": duration, "nb_streams": len(streams)},
            "streams": streams}


@pytest.mark.parametrize("start", [0, 10])     # 10 + 20 == 30: the last valid start
@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_success(mock_get_client, start, videos):
    """The packaged MP4 is returned as a download and deleted afterwards."""
    _, data_dir = videos
    out = _fake_output(data_dir, b"mp4 with 4 tracks")
    mock = mock_get_client.return_value
    mock.probe_video.return_value = _bbb_probe()
    mock.bbb_container.return_value = out
    response = client.post("/video/bbb-container",
                           params={"video": "clip.mp4", "start": start})
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert f'filename="clip_{start}s_20s_4tracks.mp4"' in \
        response.headers["content-disposition"]
    assert response.content == b"mp4 with 4 tracks"
    mock.bbb_container.assert_called_once_with("clip.mp4", start)
    assert not out.exists()   # background task removed the temp file


@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_default_start(mock_get_client, videos):
    """start defaults to 0."""
    mock = mock_get_client.return_value
    mock.probe_video.return_value = _bbb_probe()
    mock.bbb_container.return_value = _fake_output(videos[1])
    assert client.post("/video/bbb-container", params={"video": "clip.mp4"}).status_code == 200
    mock.bbb_container.assert_called_once_with("clip.mp4", 0)


@pytest.mark.parametrize("start,duration", [(11, "30.0"), (0, "19.9"), (600, "596.46")])
@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_start_out_of_range(mock_get_client, start, duration, videos):
    """start + 20 s beyond the end of the video: 400, the job never runs."""
    mock = mock_get_client.return_value
    mock.probe_video.return_value = _bbb_probe(duration)
    response = client.post("/video/bbb-container",
                           params={"video": "clip.mp4", "start": start})
    assert response.status_code == 400
    assert "must not exceed the video duration" in response.json()["detail"]
    mock.bbb_container.assert_not_called()


@pytest.mark.parametrize("params", [{"start": -1}, {"start": 86_401}, {"start": "abc"},
                                    {"start": 1.5}])
@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_invalid_start(mock_get_client, params, videos):
    """start outside 0..86400 or not an int: 422 before any worker call."""
    response = client.post("/video/bbb-container", params={"video": "clip.mp4", **params})
    assert response.status_code == 422
    mock_get_client.return_value.probe_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_unknown_video(mock_get_client, videos):
    """A valid name that does not exist in /videos: 404."""
    response = client.post("/video/bbb-container", params={"video": "missing.mp4"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    mock_get_client.return_value.probe_video.assert_not_called()
    mock_get_client.return_value.bbb_container.assert_not_called()


@pytest.mark.parametrize("name", ["../secret.mp4", "/etc/passwd", "notes.txt"])
@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_invalid_name(mock_get_client, name, videos):
    """Only plain video names inside /videos are accepted."""
    response = client.post("/video/bbb-container", params={"video": name})
    assert response.status_code == 400
    mock_get_client.return_value.bbb_container.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_no_audio(mock_get_client, videos):
    """A source without audio cannot give 3 audio tracks: 400."""
    mock = mock_get_client.return_value
    mock.probe_video.return_value = _bbb_probe(audio=False)
    response = client.post("/video/bbb-container", params={"video": "clip.mp4"})
    assert response.status_code == 400
    mock.bbb_container.assert_not_called()


@pytest.mark.parametrize("probe_effect,job_effect", [
    (RuntimeError("FFmpeg /video/probe failed: HTTP 500 /videos/clip.mp4"), None),
    ({"format": {}, "streams": []}, None),                     # no duration
    (None, RuntimeError("FFmpeg /video/bbb-container failed: /data/bbb_x_video.mp4")),
])
@patch(VIDEO_CLIENT_PATCH)
def test_bbb_container_worker_failure_is_generic(mock_get_client, probe_effect,
                                                 job_effect, videos):
    """Probe or worker failure: 502 with a fixed message, no paths leaked."""
    mock = mock_get_client.return_value
    if isinstance(probe_effect, Exception):
        mock.probe_video.side_effect = probe_effect
    else:
        mock.probe_video.return_value = probe_effect or _bbb_probe()
    if job_effect is not None:
        mock.bbb_container.side_effect = job_effect
    response = client.post("/video/bbb-container", params={"video": "clip.mp4"})
    assert response.status_code == 502
    assert response.json()["detail"] in ("Video probe failed", "Video processing failed")
    assert "/data" not in response.text and "/videos" not in response.text


def test_ffmpeg_client_bbb_container_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).bbb_container("clip.mp4")


@pytest.mark.parametrize("status,body,write_output", [
    (200, {"success": True}, True),
    (500, {"success": False}, False),
    (400, {"success": False, "error": "start + 20 s exceeds the video duration"}, False),
    (200, {"success": True}, False),       # success but no output file
])
def test_ffmpeg_client_bbb_container_calls_worker(tmp_path, status, body, write_output):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/bbb-container"
        assert set(json) == {"input_video", "output_file", "start"}
        assert (json["input_video"], json["start"]) == ("clip.mp4", 7)
        assert timeout == FFmpegClient.BBB_HTTP_TIMEOUT_S
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if write_output:
            out = fc.bbb_container("clip.mp4", 7)
            assert out.read_bytes() == b"mp4" and out.parent == tmp_path
        else:
            with pytest.raises(RuntimeError):
                fc.bbb_container("clip.mp4", 7)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_bbb_container_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.bbb_container("clip.mp4")


# ============================================================
# S2 Ex 7: POST /video/motion-vectors
# ============================================================

FAKE_MV_OUTPUT = b"fake motion vectors mp4"


def _fake_output_mv(data_dir, content=FAKE_MV_OUTPUT):
    """Stand-in for the worker's output file in the shared dir."""
    out = data_dir / "video_mv_test.mp4"
    out.write_bytes(content)
    return out


@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_success(mock_get_client, videos):
    """The worker output is returned as an MP4 download and deleted afterwards."""
    _, data_dir = videos
    out = _fake_output_mv(data_dir)
    mock_get_client.return_value.motion_vectors_video.return_value = out
    response = client.post("/video/motion-vectors",
                           params={"video": "clip.mp4", "start": 2, "duration": 3})
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert 'filename="clip_mv_2s_3s.mp4"' in response.headers["content-disposition"]
    assert response.content == FAKE_MV_OUTPUT
    mock_get_client.return_value.motion_vectors_video.assert_called_once_with("clip.mp4", 2, 3)
    assert not out.exists()   # background task removed the temp file


@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_defaults(mock_get_client, videos):
    """start and duration default to 0 and 5 seconds."""
    _, data_dir = videos
    out = _fake_output_mv(data_dir)
    mock_get_client.return_value.motion_vectors_video.return_value = out
    response = client.post("/video/motion-vectors", params={"video": "clip.mp4"})
    assert response.status_code == 200
    mock_get_client.return_value.motion_vectors_video.assert_called_once_with("clip.mp4", 0, 5)


@pytest.mark.parametrize("params,status", [
    ({"duration": 11}, 422),               # longer than 10 s
    ({"duration": 0}, 422),
    ({"duration": -1}, 422),
    ({"start": -1}, 422),
    ({"start": 86_401}, 422),
    ({"start": "abc"}, 422),
    ({"start": 1.5}, 422),
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_invalid_params(mock_get_client, params, status, videos):
    """Invalid times: 422 and the worker is never called."""
    response = client.post("/video/motion-vectors", params={"video": "clip.mp4", **params})
    assert response.status_code == status
    mock_get_client.return_value.motion_vectors_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_unknown_video(mock_get_client, videos):
    """A valid name that does not exist in /videos: 404."""
    response = client.post("/video/motion-vectors",
                           params={"video": "missing.mp4", "duration": 3})
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    mock_get_client.return_value.motion_vectors_video.assert_not_called()


@pytest.mark.parametrize("name", [
    "../secret.mp4", "..", ".", "/etc/passwd", "/videos/clip.mp4",
    "sub/clip.mp4", "..\\secret.mp4", "notes.txt", "clip.mp4\x00.txt", "",
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_path_tricks(mock_get_client, name, videos):
    """Only plain video names inside /videos are accepted."""
    response = client.post("/video/motion-vectors", params={"video": name, "duration": 3})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid video name"}
    mock_get_client.return_value.motion_vectors_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_motion_vectors_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.motion_vectors_video.side_effect = RuntimeError(
        "FFmpeg /video/motion-vectors failed: HTTP 500 /data/video_mv_x.mp4")
    response = client.post("/video/motion-vectors", params={"video": "clip.mp4", "duration": 3})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video motion vectors failed"}


def test_ffmpeg_client_motion_vectors_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).motion_vectors_video("clip.mp4")


@pytest.mark.parametrize("status,body,write_output,ok", [
    (200, {"success": True}, True, True),
    (200, {"success": False}, False, False),
    (400, {"success": False, "error": "Input video not found"}, False, False),
    (200, {"success": True}, False, False),       # success but no output file
])
def test_ffmpeg_client_motion_vectors_video_calls_worker(tmp_path, status, body, write_output, ok):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/motion-vectors"
        assert json["input_video"] == "clip.mp4"
        assert json["start"] == 2
        assert json["duration"] == 3
        assert timeout == FFmpegClient.VIDEO_HTTP_TIMEOUT_S
        assert json["output_file"].endswith(".mp4") and "/" not in json["output_file"]
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            out = fc.motion_vectors_video("clip.mp4", 2, 3)
            assert out.read_bytes() == b"mp4" and out.parent == tmp_path
        else:
            with pytest.raises(RuntimeError):
                fc.motion_vectors_video("clip.mp4", 2, 3)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_motion_vectors_video_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.motion_vectors_video("clip.mp4")


# ============================================================
# S2 Ex 8: POST /video/yuv-histogram
# ============================================================

FAKE_YUV_HIST_OUTPUT = b"fake yuv histogram mp4"


def _fake_output_yuv_hist(data_dir, content=FAKE_YUV_HIST_OUTPUT):
    """Stand-in for the worker's output file in the shared dir."""
    out = data_dir / "video_yuv_hist_test.mp4"
    out.write_bytes(content)
    return out


@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_success(mock_get_client, videos):
    """The worker output is returned as an MP4 download and deleted afterwards."""
    _, data_dir = videos
    out = _fake_output_yuv_hist(data_dir)
    mock_get_client.return_value.yuv_histogram_video.return_value = out
    response = client.post("/video/yuv-histogram",
                           params={"video": "clip.mp4", "start": 2, "duration": 3})
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert 'filename="clip_yuv_hist_2s_3s.mp4"' in response.headers["content-disposition"]
    assert response.content == FAKE_YUV_HIST_OUTPUT
    mock_get_client.return_value.yuv_histogram_video.assert_called_once_with("clip.mp4", 2, 3)
    assert not out.exists()   # background task removed the temp file


@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_defaults(mock_get_client, videos):
    """start and duration default to 0 and 5 seconds."""
    _, data_dir = videos
    out = _fake_output_yuv_hist(data_dir)
    mock_get_client.return_value.yuv_histogram_video.return_value = out
    response = client.post("/video/yuv-histogram", params={"video": "clip.mp4"})
    assert response.status_code == 200
    mock_get_client.return_value.yuv_histogram_video.assert_called_once_with("clip.mp4", 0, 5)


@pytest.mark.parametrize("params,status", [
    ({"duration": 11}, 422),               # longer than 10 s
    ({"duration": 0}, 422),
    ({"duration": -1}, 422),
    ({"start": -1}, 422),
    ({"start": 86_401}, 422),
    ({"start": "abc"}, 422),
    ({"start": 1.5}, 422),
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_invalid_params(mock_get_client, params, status, videos):
    """Invalid times: 422 and the worker is never called."""
    response = client.post("/video/yuv-histogram", params={"video": "clip.mp4", **params})
    assert response.status_code == status
    mock_get_client.return_value.yuv_histogram_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_unknown_video(mock_get_client, videos):
    """A valid name that does not exist in /videos: 404."""
    response = client.post("/video/yuv-histogram",
                           params={"video": "missing.mp4", "duration": 3})
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    mock_get_client.return_value.yuv_histogram_video.assert_not_called()


@pytest.mark.parametrize("name", [
    "../secret.mp4", "..", ".", "/etc/passwd", "/videos/clip.mp4",
    "sub/clip.mp4", "..\\secret.mp4", "notes.txt", "clip.mp4\x00.txt", "",
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_path_tricks(mock_get_client, name, videos):
    """Only plain video names inside /videos are accepted."""
    response = client.post("/video/yuv-histogram", params={"video": name, "duration": 3})
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid video name"}
    mock_get_client.return_value.yuv_histogram_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_yuv_histogram_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.yuv_histogram_video.side_effect = RuntimeError(
        "FFmpeg /video/yuv-histogram failed: HTTP 500 /data/video_yuv_hist_x.mp4")
    response = client.post("/video/yuv-histogram", params={"video": "clip.mp4", "duration": 3})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video YUV histogram failed"}


def test_ffmpeg_client_yuv_histogram_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).yuv_histogram_video("clip.mp4")


@pytest.mark.parametrize("status,body,write_output,ok", [
    (200, {"success": True}, True, True),
    (200, {"success": False}, False, False),
    (400, {"success": False, "error": "Input video not found"}, False, False),
    (200, {"success": True}, False, False),       # success but no output file
])
def test_ffmpeg_client_yuv_histogram_video_calls_worker(tmp_path, status, body, write_output, ok):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/yuv-histogram"
        assert json["input_video"] == "clip.mp4"
        assert json["start"] == 2
        assert json["duration"] == 3
        assert timeout == FFmpegClient.VIDEO_HTTP_TIMEOUT_S
        assert json["output_file"].endswith(".mp4") and "/" not in json["output_file"]
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            out = fc.yuv_histogram_video("clip.mp4", 2, 3)
            assert out.read_bytes() == b"mp4" and out.parent == tmp_path
        else:
            with pytest.raises(RuntimeError):
                fc.yuv_histogram_video("clip.mp4", 2, 3)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_yuv_histogram_video_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.yuv_histogram_video("clip.mp4")


# ============================================================
# S2 Ex 9: GET /video/gop, POST /video/gop-compare
# ============================================================

GOP_FAKE_RESPONSE = {
    "total_frames": 75,
    "counts": {"I": 3, "P": 24, "B": 48},
    "gop_pattern_sample": "IBBPBBPBBPBBIBBPBBPBBPBBIBBPBBPBBPBB",
    "frames": [
        {"index": 0, "pict_type": "I", "size_bytes": 15000},
        {"index": 1, "pict_type": "B", "size_bytes": 3000},
        {"index": 2, "pict_type": "B", "size_bytes": 2800},
        {"index": 3, "pict_type": "P", "size_bytes": 8000},
    ],
}

GOP_ENCODE_FAKE_RESPONSE = {
    "total_frames": 75,
    "counts": {"I": 3, "P": 24, "B": 48},
    "gop_pattern_sample": "IBBPBBPBBPBBIBBPBBPBBPBBIBBPBBPBBPBB",
    "avg_size_I": 15000.0,
    "avg_size_P": 8000.0,
    "avg_size_B": 2900.0,
    "total_size_bytes": 450000,
    "frames": [
        {"index": 0, "pict_type": "I", "size_bytes": 15000},
        {"index": 1, "pict_type": "B", "size_bytes": 3000},
    ],
}


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_success(mock_get_client, videos):
    """GOP analysis returns frame counts, pattern, and frame details."""
    mock_get_client.return_value.get_video_gop.return_value = GOP_FAKE_RESPONSE
    response = client.get("/video/gop", params={"video": "clip.mp4", "start": 1, "duration": 3})
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "clip.mp4"
    assert body["total_frames"] == 75
    assert body["counts"] == {"I": 3, "P": 24, "B": 48}
    assert body["gop_pattern_sample"] == "IBBPBBPBBPBBIBBPBBPBBPBBIBBPBBPBBPBB"
    assert len(body["frames"]) == 4
    assert body["frames"][0] == {"index": 0, "pict_type": "I", "size_bytes": 15000}
    mock_get_client.return_value.get_video_gop.assert_called_once_with("clip.mp4", 1, 3)


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_defaults(mock_get_client, videos):
    """start and duration default to 0 and 3 seconds."""
    mock_get_client.return_value.get_video_gop.return_value = GOP_FAKE_RESPONSE
    response = client.get("/video/gop", params={"video": "clip.mp4"})
    assert response.status_code == 200
    mock_get_client.return_value.get_video_gop.assert_called_once_with("clip.mp4", 0, 3)


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_unknown_and_invalid_video(mock_get_client, videos):
    """Unknown video: 404; path tricks: 400; missing param: 422; worker not called."""
    response = client.get("/video/gop", params={"video": "missing.mp4"})
    assert response.status_code == 404 and response.json() == {"detail": "Video not found"}
    for bad in ("../secret.mp4", "notes.txt"):
        response = client.get("/video/gop", params={"video": bad})
        assert response.status_code == 400
    assert client.get("/video/gop").status_code == 422
    mock_get_client.return_value.get_video_gop.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.get_video_gop.side_effect = RuntimeError(
        "FFmpeg /video/gop failed: HTTP 500 /videos/clip.mp4")
    response = client.get("/video/gop", params={"video": "clip.mp4"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video GOP analysis failed"}


def test_ffmpeg_client_get_video_gop_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).get_video_gop("clip.mp4")


@pytest.mark.parametrize("status,body,ok", [
    (200, {"success": True, **GOP_FAKE_RESPONSE}, True),
    (200, {"success": True}, False),                   # missing fields
    (200, {"success": True, "total_frames": "x"}, False),
    (200, {"success": False, **GOP_FAKE_RESPONSE}, False),
    (404, {"success": False, "error": "Input video not found"}, False),
    (200, ["not", "a", "dict"], False),
    (200, ValueError("no JSON"), False),
])
def test_ffmpeg_client_get_video_gop_calls_worker(tmp_path, status, body, ok):
    """The client sends only the video name; anything but the expected structure raises."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/gop"
        assert json == {"input_video": "clip.mp4", "start": 2, "duration": 3}
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            result = fc.get_video_gop("clip.mp4", 2, 3)
            assert result["total_frames"] == 75
            assert result["counts"]["I"] == 3
        else:
            with pytest.raises(RuntimeError):
                fc.get_video_gop("clip.mp4", 2, 3)
    assert list(tmp_path.iterdir()) == []      # nothing written to the shared dir


# --- gop-compare tests ---

GOP_COMBOS = [{"g": 12, "bf": 0}, {"g": 12, "bf": 2}, {"g": 30, "bf": 2}]


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_compare_success(mock_get_client, videos):
    """Multiple GOP combinations encoded and compared."""
    _, data_dir = videos
    # Create fake output files for each combination
    for combo in GOP_COMBOS:
        out = data_dir / f"video_gop_test_{combo['g']}_{combo['bf']}.mp4"
        out.write_bytes(b"fake mp4")

    mock_get_client.return_value.gop_encode_video.side_effect = [
        (data_dir / f"video_gop_test_{c['g']}_{c['bf']}.mp4", GOP_ENCODE_FAKE_RESPONSE)
        for c in GOP_COMBOS
    ]

    response = client.post("/video/gop-compare", params={
        "video": "clip.mp4", "start": 0, "duration": 3,
        "combinations": json.dumps(GOP_COMBOS)
    })
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "clip.mp4"
    assert body["start"] == 0
    assert body["duration"] == 3
    assert len(body["results"]) == 3
    for i, res in enumerate(body["results"]):
        assert res["g"] == GOP_COMBOS[i]["g"]
        assert res["bf"] == GOP_COMBOS[i]["bf"]
        assert res["total_frames"] == 75
        assert res["counts"] == {"I": 3, "P": 24, "B": 48}
        assert res["avg_size_I"] == 15000.0
        assert res["avg_size_P"] == 8000.0
        assert res["avg_size_B"] == 2900.0
        assert res["total_size_bytes"] == 450000


@pytest.mark.parametrize("combos,error", [
    ("not json", "combinations must be valid JSON array"),
    ("[]", "combinations must be a non-empty array"),
    ("[{}]", "each combination must have 'g' and 'bf'"),
    ("[{\"g\": 0, \"bf\": 2}]", "g must be integer 1-300"),
    ("[{\"g\": 12, \"bf\": 17}]", "bf must be integer 0-16"),
    ("[{\"g\": 12, \"bf\": 2}, {\"g\": 301, \"bf\": 2}]", "g must be integer 1-300"),
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_compare_invalid_combinations(mock_get_client, combos, error, videos):
    """Invalid combinations JSON or values: 400 before any worker call."""
    response = client.post("/video/gop-compare", params={
        "video": "clip.mp4", "combinations": combos
    })
    assert response.status_code == 400
    assert response.json()["detail"] == error
    mock_get_client.return_value.gop_encode_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_compare_unknown_video(mock_get_client, videos):
    """Unknown video: 404; worker not called."""
    response = client.post("/video/gop-compare", params={
        "video": "missing.mp4", "combinations": json.dumps(GOP_COMBOS)
    })
    assert response.status_code == 404
    assert response.json() == {"detail": "Video not found"}
    mock_get_client.return_value.gop_encode_video.assert_not_called()


@pytest.mark.parametrize("name", ["../secret.mp4", "notes.txt"])
@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_compare_invalid_video(mock_get_client, name, videos):
    """Path tricks: 400; worker not called."""
    response = client.post("/video/gop-compare", params={
        "video": name, "combinations": json.dumps(GOP_COMBOS)
    })
    assert response.status_code == 400
    assert response.json() == {"detail": "Invalid video name"}
    mock_get_client.return_value.gop_encode_video.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_gop_compare_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure on any combination: 502 with a fixed message."""
    mock_get_client.return_value.gop_encode_video.side_effect = RuntimeError(
        "FFmpeg /video/gop-encode failed: HTTP 500 /data/video_gop_x.mp4")
    response = client.post("/video/gop-compare", params={
        "video": "clip.mp4", "combinations": json.dumps(GOP_COMBOS)
    })
    assert response.status_code == 502
    # The endpoint includes the combination in the error message
    assert "Video GOP encode failed" in response.json()["detail"]
    assert "g=12" in response.json()["detail"]
    assert "bf=0" in response.json()["detail"]


def test_ffmpeg_client_gop_encode_video_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).gop_encode_video("clip.mp4", 12, 2)


@pytest.mark.parametrize("status,body,write_output,ok", [
    (200, {"success": True, **GOP_ENCODE_FAKE_RESPONSE}, True, True),
    (200, {"success": True}, False, False),
    (200, {"success": True, "total_frames": "x"}, False, False),
    (200, {"success": False, **GOP_ENCODE_FAKE_RESPONSE}, False, False),
    (404, {"success": False, "error": "Input video not found"}, False, False),
    (200, ["not", "a", "dict"], False, False),
    (200, ValueError("no JSON"), False, False),
])
def test_ffmpeg_client_gop_encode_video_calls_worker(tmp_path, status, body, write_output, ok):
    """The client sends only names and numbers; on failure no file is left."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/gop-encode"
        assert json["input_video"] == "clip.mp4"
        assert json["g"] == 12
        assert json["bf"] == 2
        assert json["start"] == 0
        assert json["duration"] == 3
        assert timeout == FFmpegClient.VIDEO_HTTP_TIMEOUT_S
        assert json["output_file"].endswith(".mp4") and "/" not in json["output_file"]
        if write_output:
            (tmp_path / json["output_file"]).write_bytes(b"mp4")
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            out_path, result = fc.gop_encode_video("clip.mp4", 12, 2, 0, 3)
            assert out_path.read_bytes() == b"mp4"
            assert result["total_frames"] == 75
        else:
            with pytest.raises(RuntimeError):
                fc.gop_encode_video("clip.mp4", 12, 2, 0, 3)
            assert list(tmp_path.iterdir()) == []


def test_ffmpeg_client_gop_encode_video_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.gop_encode_video("clip.mp4", 12, 2)


# ============================================================
# S2 Ex 10: GET /video/audio-tracks
# ============================================================

AUDIO_TRACKS_RESPONSE = {
    "success": True,
    "audio_track_count": 3,
    "audio_tracks": [
        {"index": 1, "codec": "aac", "sample_rate_hz": 48000, "channels": 1, "channel_layout": "mono", "bit_rate_kbps": 96.0},
        {"index": 2, "codec": "mp3", "sample_rate_hz": 48000, "channels": 2, "channel_layout": "stereo", "bit_rate_kbps": 96.0},
        {"index": 3, "codec": "ac3", "sample_rate_hz": 48000, "channels": 6, "channel_layout": "5.1", "bit_rate_kbps": 384.0},
    ],
}


@patch(VIDEO_CLIENT_PATCH)
def test_video_audio_tracks_success(mock_get_client, videos):
    """Audio tracks endpoint returns audio_track_count and list of audio tracks."""
    mock_get_client.return_value.get_video_audio_tracks.return_value = {
        "audio_track_count": 3,
        "audio_tracks": [
            {"index": 1, "codec": "aac", "sample_rate_hz": 48000, "channels": 1, "channel_layout": "mono", "bit_rate_kbps": 96.0},
            {"index": 2, "codec": "mp3", "sample_rate_hz": 48000, "channels": 2, "channel_layout": "stereo", "bit_rate_kbps": 96.0},
            {"index": 3, "codec": "ac3", "sample_rate_hz": 48000, "channels": 6, "channel_layout": "5.1", "bit_rate_kbps": 384.0},
        ],
    }
    response = client.get("/video/audio-tracks", params={"video": "clip.mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "clip.mp4"
    assert body["audio_track_count"] == 3
    assert len(body["audio_tracks"]) == 3
    assert body["audio_tracks"][0] == {"index": 1, "codec": "aac", "sample_rate_hz": 48000, "channels": 1, "channel_layout": "mono", "bit_rate_kbps": 96.0}
    assert body["audio_tracks"][1] == {"index": 2, "codec": "mp3", "sample_rate_hz": 48000, "channels": 2, "channel_layout": "stereo", "bit_rate_kbps": 96.0}
    assert body["audio_tracks"][2] == {"index": 3, "codec": "ac3", "sample_rate_hz": 48000, "channels": 6, "channel_layout": "5.1", "bit_rate_kbps": 384.0}
    mock_get_client.return_value.get_video_audio_tracks.assert_called_once_with("clip.mp4")


@patch(VIDEO_CLIENT_PATCH)
def test_video_audio_tracks_empty(mock_get_client, videos):
    """Video with no audio tracks: audio_track_count=0, audio_tracks=[]."""
    mock_get_client.return_value.get_video_audio_tracks.return_value = {
        "audio_track_count": 0,
        "audio_tracks": [],
    }
    response = client.get("/video/audio-tracks", params={"video": "clip.mp4"})
    assert response.status_code == 200
    body = response.json()
    assert body["audio_track_count"] == 0
    assert body["audio_tracks"] == []


@patch(VIDEO_CLIENT_PATCH)
def test_video_audio_tracks_unknown_and_invalid_video(mock_get_client, videos):
    """Unknown video: 404; path tricks: 400; missing param: 422; worker not called."""
    response = client.get("/video/audio-tracks", params={"video": "missing.mp4"})
    assert response.status_code == 404 and response.json() == {"detail": "Video not found"}
    for bad in ("../secret.mp4", "notes.txt"):
        response = client.get("/video/audio-tracks", params={"video": bad})
        assert response.status_code == 400
    assert client.get("/video/audio-tracks").status_code == 422
    mock_get_client.return_value.get_video_audio_tracks.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_video_audio_tracks_worker_failure_is_generic(mock_get_client, videos):
    """Worker failure: 502 with a fixed message, no internal details."""
    mock_get_client.return_value.get_video_audio_tracks.side_effect = RuntimeError(
        "FFmpeg /video/audio-tracks failed: HTTP 500 /videos/clip.mp4")
    response = client.get("/video/audio-tracks", params={"video": "clip.mp4"})
    assert response.status_code == 502
    assert response.json() == {"detail": "Video audio tracks failed"}


def test_ffmpeg_client_get_video_audio_tracks_without_service_url(monkeypatch, tmp_path):
    """No FFMPEG_SERVICE_URL: the client raises instead of calling anything."""
    from services.ffmpeg_client import FFmpegClient
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).get_video_audio_tracks("clip.mp4")


@pytest.mark.parametrize("status,body,ok", [
    (200, {"success": True, "audio_track_count": 2, "audio_tracks": [{"index": 1, "codec": "aac", "sample_rate_hz": 48000, "channels": 1, "channel_layout": "mono", "bit_rate_kbps": 96.0}, {"index": 2, "codec": "ac3", "sample_rate_hz": 48000, "channels": 6, "channel_layout": "5.1", "bit_rate_kbps": 384.0}]}, True),
    (200, {"success": True}, False),                   # missing fields
    (200, {"success": True, "audio_track_count": "x", "audio_tracks": []}, False),  # audio_track_count not int
    (200, {"success": True, "audio_track_count": 1, "audio_tracks": "not a list"}, False),
    (200, {"success": False, "audio_track_count": 2, "audio_tracks": []}, False),
    (404, {"success": False, "error": "Input video not found"}, False),
    (200, ["not", "a", "dict"], False),
    (200, ValueError("no JSON"), False),
])
def test_ffmpeg_client_get_video_audio_tracks_calls_worker(tmp_path, status, body, ok):
    """The client sends only the video name; anything but the expected structure raises."""
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))

    def fake_post(url, json, timeout):
        assert url == "http://ffmpeg:8080/video/audio-tracks"
        assert json == {"input_video": "clip.mp4"}
        response = MagicMock(status_code=status)
        if isinstance(body, Exception):
            response.json.side_effect = body
        else:
            response.json.return_value = body
        return response

    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        if ok:
            result = fc.get_video_audio_tracks("clip.mp4")
            assert result["audio_track_count"] == 2
            assert len(result["audio_tracks"]) == 2
        else:
            with pytest.raises(RuntimeError):
                fc.get_video_audio_tracks("clip.mp4")
    assert list(tmp_path.iterdir()) == []      # nothing written to the shared dir


def test_ffmpeg_client_get_video_audio_tracks_unreachable(tmp_path):
    """Connection errors become RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    fc = FFmpegClient(base_url="http://ffmpeg:8080", shared_data_dir=str(tmp_path))
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            fc.get_video_audio_tracks("clip.mp4")


# ============================================================
# P2 Ex 3b: POST /video/encode-compare with real VMAF
# ============================================================

COMPARE_CODECS_ALL = {c: True for c in ("h264", "vp8", "vp9", "hevc", "av1_aom", "av1_svt")}


def _vmaf_scores(mean=90.123, video_bytes=250_000):
    return {"vmaf_mean": mean, "vmaf_min": mean - 20, "vmaf_harmonic_mean": mean - 1,
            "frames": 480, "video_bytes": video_bytes, "width": 1920, "height": 1080}


def _compare_mock(mock_get_client, data_dir, libvmaf=True):
    """Mock client: every codec available, encodes are real files in data_dir."""
    mock = mock_get_client.return_value
    mock.get_codecs.return_value = {"codecs": dict(COMPARE_CODECS_ALL),
                                    "filters": {"vmaf": False, "libvmaf": libvmaf},
                                    "encode_threads": 8, "cpu_limit": 8.0}
    outputs = []

    def encode(video, codec, start, duration, bitrate):
        out = _fake_encode_output(data_dir, codec, content=b"x" * 1000)
        outputs.append(out)
        return out
    mock.encode_video.side_effect = encode
    mock.vmaf.return_value = _vmaf_scores()
    return mock, outputs


@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_reports_vmaf(mock_get_client, videos):
    """Happy path: 5 codecs, VMAF, presets/rate control/threads reported, encodes deleted."""
    _, data_dir = videos
    mock, outputs = _compare_mock(mock_get_client, data_dir)
    response = client.post("/video/encode-compare", params={
        "video": "clip.mp4", "start": 0, "duration": 20, "bitrate": 1000})
    assert response.status_code == 200
    body = response.json()
    assert [r["codec"] for r in body["results"]] == ["h264", "vp8", "vp9", "hevc", "av1_svt"]
    assert (body["width"], body["height"]) == (1920, 1080)
    assert body["vmaf_model"].startswith("vmaf_v0.6.1")
    assert (body["encode_threads"], body["cpu_limit"]) == (8, 8.0)
    assert body["bitrate_tolerance_pct"] == 10
    assert "note" not in body                       # the old "VMAF unavailable" note is gone
    threads = {r["codec"]: r["threads"] for r in body["results"]}
    assert threads == {"h264": "-threads 8", "vp8": "-threads 8", "vp9": "-threads 8",
                       "hevc": "-x265-params pools=8", "av1_svt": "-svtav1-params lp=8"}
    av1 = body["results"][-1]
    assert av1["encoder"] == "libsvtav1" and av1["preset"] == "-preset 10"
    assert av1["rate_control"].startswith("1-pass VBR")
    assert body["results"][1]["rate_control"].startswith("2-pass CBR")
    assert body["results"][2]["rate_control"].startswith("2-pass VBR")      # VP9 (Ex 3b)
    assert av1["vmaf_mean"] == 90.12 and av1["vmaf_min"] == 70.12
    assert av1["vmaf_harmonic_mean"] == 89.12 and av1["frames"] == 480
    assert av1["output_size_bytes"] == 1000 and av1["video_bytes"] == 250_000
    assert av1["video_bitrate_kbps"] == 100.0       # 250 000 B * 8 / 20 s / 1000
    assert av1["bitrate_deviation_pct"] == -90.0 and av1["bitrate_off_target"] is True
    for call in mock.encode_video.call_args_list:
        assert call.args[1:] == (call.args[1], 0, 20, 1000)
    for call in mock.vmaf.call_args_list:
        assert call.args[1:] == ("clip.mp4", 0, 20)
    assert mock.vmaf.call_count == 5
    assert outputs and not any(out.exists() for out in outputs)


@pytest.mark.parametrize("video_bytes,off_target", [
    (2_500_000, False),     # 1000 kbps over 20 s: on target
    (2_750_000, False),     # +10 %: still inside the tolerance
    (2_760_000, True),      # +10.4 %
    (2_240_000, True),      # -10.4 %
])
@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_flags_bitrate_off_target(mock_get_client, video_bytes, off_target,
                                                 videos):
    """A codec missing the target by more than 10 % is flagged."""
    _, data_dir = videos
    mock, _ = _compare_mock(mock_get_client, data_dir)
    mock.vmaf.return_value = _vmaf_scores(video_bytes=video_bytes)
    response = client.post("/video/encode-compare", params={
        "video": "clip.mp4", "duration": 20, "bitrate": 1000})
    assert response.status_code == 200
    assert {r["bitrate_off_target"] for r in response.json()["results"]} == {off_target}


@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_without_thread_info(mock_get_client, videos):
    """An older worker without encode_threads: reported as the encoder default."""
    _, data_dir = videos
    mock, _ = _compare_mock(mock_get_client, data_dir)
    del mock.get_codecs.return_value["encode_threads"]
    response = client.post("/video/encode-compare", params={"video": "clip.mp4", "duration": 2})
    assert response.status_code == 200
    assert response.json()["encode_threads"] is None
    assert {r["threads"] for r in response.json()["results"]} == {"encoder default"}


@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_vmaf_failure_is_502_not_silent(mock_get_client, videos):
    """A VMAF failure is reported (502, generic text), not swallowed into null scores."""
    _, data_dir = videos
    mock, outputs = _compare_mock(mock_get_client, data_dir)
    mock.vmaf.side_effect = RuntimeError("FFmpeg /video/vmaf failed: secret /data/path")
    response = client.post("/video/encode-compare", params={"video": "clip.mp4", "duration": 2})
    assert response.status_code == 502
    assert response.json()["detail"] == "VMAF measurement failed for h264"
    assert "secret" not in response.text
    mock.encode_video.assert_called_once()          # stops at the first failure
    assert not any(out.exists() for out in outputs)  # the encode is still deleted


@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_encode_failure_is_502(mock_get_client, videos):
    """A failed encode answers 502 and VMAF is never run."""
    _, data_dir = videos
    mock, _ = _compare_mock(mock_get_client, data_dir)
    mock.encode_video.side_effect = RuntimeError("worker detail")
    response = client.post("/video/encode-compare", params={"video": "clip.mp4", "duration": 2})
    assert response.status_code == 502
    assert response.json()["detail"] == "Video encoding failed for h264"
    mock.vmaf.assert_not_called()


@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_without_libvmaf_is_503(mock_get_client, videos):
    """No libvmaf in the worker: refused up front, nothing is encoded."""
    _, data_dir = videos
    mock, _ = _compare_mock(mock_get_client, data_dir, libvmaf=False)
    response = client.post("/video/encode-compare", params={"video": "clip.mp4", "duration": 2})
    assert response.status_code == 503
    mock.encode_video.assert_not_called()


@pytest.mark.parametrize("params", [
    {"duration": 0}, {"duration": 31}, {"bitrate": 49}, {"bitrate": 50001}, {"start": -1},
])
@patch(VIDEO_CLIENT_PATCH)
def test_encode_compare_invalid_params(mock_get_client, params, videos):
    """Out-of-range numbers: 422 and the worker is never called."""
    response = client.post("/video/encode-compare", params={"video": "clip.mp4", **params})
    assert response.status_code == 422
    mock_get_client.return_value.encode_video.assert_not_called()


def test_encode_compare_presets_match_worker():
    """Presets, rate control and thread options reported are the worker's real options."""
    import ffmpeg_worker
    from app.routers.video import _ENCODER_INFO, COMPARE_CODECS
    for codec in COMPARE_CODECS:
        info = _ENCODER_INFO[codec]
        worker_encoder, _, pass1, pass2 = ffmpeg_worker._ENCODE_CODEC_OPTS_CBR[codec.value]
        assert info.encoder == worker_encoder
        args = " ".join(pass2)
        # 1-pass exactly where the worker has no pass-1 options
        assert info.rate_control.startswith("1-pass") == (pass1 is None)
        # libvpx CBR is exactly -minrate = -maxrate = -b:v (VP8); VP9 is VBR (Ex 3b)
        if info.encoder.startswith("libvpx"):
            mode = info.rate_control.split(":")[0]          # e.g. "2-pass CBR"
            assert mode.endswith("CBR") == ("-minrate:v" in pass2), (codec, mode)
            # never unqualified: it would also reach the audio encoder (hand-in fixes)
            assert "-minrate" not in pass2 and "-maxrate" not in pass2, codec
        if codec.value == "hevc":
            assert "-preset" not in pass1 + pass2 and "preset=" not in args
        else:
            assert info.preset in args, (codec, info.preset, args)
            if pass1 is not None:
                assert info.preset in " ".join(pass1)
        threaded = " ".join(ffmpeg_worker._thread_args(codec.value, [], 8))
        assert threaded == info.threads_option.format(n=8)


class _FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def test_ffmpeg_client_vmaf_success(tmp_path):
    """The client sends names + numbers only and returns the worker's scores."""
    from services.ffmpeg_client import FFmpegClient
    sent = {}

    def fake_post(url, json, timeout):
        sent.update(url=url, json=json, timeout=timeout)
        return _FakeResponse(200, {"success": True, **_vmaf_scores(), "distorted_frames": 480})
    with patch("services.ffmpeg_client.requests.post", side_effect=fake_post):
        scores = FFmpegClient("http://worker", str(tmp_path)).vmaf(
            tmp_path / "enc.mp4", "clip.mp4", 5, 20)
    assert scores == _vmaf_scores()
    assert sent["url"] == "http://worker/video/vmaf"
    assert sent["json"] == {"distorted_file": "enc.mp4", "input_video": "clip.mp4",
                            "start": 5, "duration": 20}
    assert sent["timeout"] == FFmpegClient.VMAF_HTTP_TIMEOUT_S


@pytest.mark.parametrize("response", [
    _FakeResponse(200, {"success": False, "error": "FFmpeg operation failed"}),
    _FakeResponse(500, {"success": True}),
    _FakeResponse(200, ValueError("not json")),
    _FakeResponse(200, {"success": True, **_vmaf_scores(), "vmaf_mean": None}),
    _FakeResponse(200, {"success": True, **_vmaf_scores(), "vmaf_mean": 101}),
    _FakeResponse(200, {"success": True, **_vmaf_scores(), "vmaf_min": True}),
    _FakeResponse(200, {"success": True, **_vmaf_scores(), "frames": "480"}),
])
def test_ffmpeg_client_vmaf_errors_raise(tmp_path, response):
    """Any failed or invalid answer raises RuntimeError: no default score."""
    from services.ffmpeg_client import FFmpegClient
    with patch("services.ffmpeg_client.requests.post", return_value=response):
        with pytest.raises(RuntimeError):
            FFmpegClient("http://worker", str(tmp_path)).vmaf(tmp_path / "e.mp4", "c.mp4", 0, 1)


def test_ffmpeg_client_vmaf_unreachable_and_unconfigured(tmp_path, monkeypatch):
    """Connection errors and a missing FFMPEG_SERVICE_URL raise RuntimeError."""
    import requests as real_requests
    from services.ffmpeg_client import FFmpegClient
    with patch("services.ffmpeg_client.requests.post",
               side_effect=real_requests.ConnectionError("down")):
        with pytest.raises(RuntimeError):
            FFmpegClient("http://worker", str(tmp_path)).vmaf(tmp_path / "e.mp4", "c.mp4", 0, 1)
    monkeypatch.delenv("FFMPEG_SERVICE_URL", raising=False)
    with pytest.raises(RuntimeError):
        FFmpegClient(shared_data_dir=str(tmp_path)).vmaf(tmp_path / "e.mp4", "c.mp4", 0, 1)


# ============================================================
# P2 Ex 6: GUI - Video upload and job management
# ============================================================

import io

def _fake_video_file(name="test.mp4", content=b"fake video content"):
    """A (name, bytes, type) tuple for upload tests; the worker check is mocked."""
    return (name, io.BytesIO(content), "video/mp4")


@pytest.fixture
def upload_dirs(tmp_path, monkeypatch):
    """Empty /videos and /uploads dirs (uploads created by the endpoint)."""
    videos_dir = tmp_path / "videos"
    videos_dir.mkdir()
    uploads_dir = tmp_path / "uploads"     # UPLOADS_DIR is set by tests/conftest.py
    monkeypatch.setenv("VIDEOS_DIR", str(videos_dir))
    return videos_dir, uploads_dir


def _upload_files(uploads_dir):
    """Every file left in the uploads dir, hidden ones included."""
    return sorted(p.name for p in uploads_dir.iterdir()) if uploads_dir.is_dir() else []


@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_success(mock_get_client, upload_dirs):
    """The upload goes to /uploads (never /videos), is checked with ffprobe and listed."""
    videos_dir, uploads_dir = upload_dirs
    mock_get_client.return_value.probe_video.return_value = INFO_PROBE

    response = client.post("/video/upload", files={"file": _fake_video_file()})
    assert response.status_code == 200
    assert response.json() == {"filename": "test.mp4", "size_bytes": 18}
    assert (uploads_dir / "test.mp4").read_bytes() == b"fake video content"
    assert _upload_files(uploads_dir) == ["test.mp4"]       # no temp file left
    assert list(videos_dir.iterdir()) == []
    # the check ran on the hidden temporary name, through the worker
    checked = mock_get_client.return_value.probe_video.call_args[0][0]
    assert checked.startswith(".upload_") and checked.endswith(".mp4")
    # usable like any source video
    names = [v["name"] for v in client.get("/video/list").json()["videos"]]
    assert names == ["test.mp4"]


@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_invalid_filename(mock_get_client, upload_dirs):
    """Path traversal, wrong extension or no name: refused before anything is written."""
    _, uploads_dir = upload_dirs
    for bad in ("../evil.mp4", "test.txt", ".."):
        response = client.post("/video/upload", files={"file": (bad, io.BytesIO(b"x"), "video/mp4")})
        assert response.status_code == 400, bad
    # empty file name: FastAPI rejects it as a missing file (422)
    response = client.post("/video/upload", files={"file": ("", io.BytesIO(b"x"), "video/mp4")})
    assert response.status_code in (400, 422)
    assert _upload_files(uploads_dir) == []
    mock_get_client.return_value.probe_video.assert_not_called()


@pytest.mark.parametrize("where", ["videos", "uploads"])
@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_name_taken_409(mock_get_client, upload_dirs, where):
    """A name that exists in /videos or /uploads is refused (no silent shadowing)."""
    videos_dir, uploads_dir = upload_dirs
    uploads_dir.mkdir()
    existing = (videos_dir if where == "videos" else uploads_dir) / "test.mp4"
    existing.write_bytes(b"existing")

    response = client.post("/video/upload", files={"file": _fake_video_file()})
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]
    assert existing.read_bytes() == b"existing"
    assert _upload_files(uploads_dir) == (["test.mp4"] if where == "uploads" else [])
    mock_get_client.return_value.probe_video.assert_not_called()


@pytest.mark.parametrize("probe_result", [
    RuntimeError("FFmpeg /video/probe failed: HTTP 500 /uploads/.upload_x.mp4"),
    {"format": {"duration": "3.0"}, "streams": [{"codec_type": "audio", "codec_name": "aac"}]},
    {"format": {}, "streams": [{"codec_type": "video", "codec_name": "h264"}]},
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_not_a_video_400(mock_get_client, upload_dirs, probe_result):
    """ffprobe fails, no video stream or no duration: 400 and the file is deleted."""
    _, uploads_dir = upload_dirs
    if isinstance(probe_result, Exception):
        mock_get_client.return_value.probe_video.side_effect = probe_result
    else:
        mock_get_client.return_value.probe_video.return_value = probe_result

    response = client.post("/video/upload", files={"file": _fake_video_file()})
    assert response.status_code == 400
    assert "Not a valid video file" in response.json()["detail"]
    assert "/uploads" not in response.text           # no paths or stderr back
    assert _upload_files(uploads_dir) == []


@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_worker_unreachable_503(mock_get_client, upload_dirs):
    """Without the worker the file cannot be checked: 503, nothing kept."""
    from services.ffmpeg_client import WorkerUnavailableError
    _, uploads_dir = upload_dirs
    mock_get_client.return_value.probe_video.side_effect = WorkerUnavailableError("down")

    response = client.post("/video/upload", files={"file": _fake_video_file()})
    assert response.status_code == 503
    assert _upload_files(uploads_dir) == []


@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_too_large_413(mock_get_client, upload_dirs, monkeypatch):
    """Over the upload limit: 413 while streaming, partial file deleted, no check run."""
    import app.routers.video as video_router
    _, uploads_dir = upload_dirs
    monkeypatch.setattr(video_router, "MAX_VIDEO_UPLOAD_BYTES", 10)
    monkeypatch.setattr(video_router, "UPLOAD_CHUNK_BYTES", 4)

    response = client.post("/video/upload", files={"file": _fake_video_file()})
    assert response.status_code == 413
    assert _upload_files(uploads_dir) == []
    mock_get_client.return_value.probe_video.assert_not_called()


def test_video_upload_limits_and_threadpool():
    """200 MB body limit on /video/upload only; plain def (blocking I/O in the threadpool)."""
    import inspect
    from app import limits
    from app.routers.video import upload_video
    middleware = next(m for m in app.user_middleware if m.cls is limits.BodySizeLimitMiddleware)
    assert limits.MAX_VIDEO_UPLOAD_BYTES == 200 * 1024 * 1024
    assert middleware.kwargs["limits"]["/video/upload"] == limits.MAX_VIDEO_UPLOAD_REQUEST_BYTES
    assert middleware.kwargs["default"] == limits.MAX_REQUEST_BYTES     # others stay 20 MB
    assert not inspect.iscoroutinefunction(upload_video)


def test_video_upload_dir_writable_in_container(real_env):
    """The configured upload dir is writable and is not the read-only /videos.

    This is the check that would have caught the Ex 6 bug (uploads written
    into /videos, mounted :ro). It uses the real container environment
    (the real_env fixture, tests/conftest.py), so it runs with `docker compose run api
    pytest` (and in CI) and is skipped elsewhere.
    """
    import os
    import tempfile
    from pathlib import Path
    if not real_env["UPLOADS_DIR"] or not Path(real_env["UPLOADS_DIR"]).is_dir():
        pytest.skip("not running in the API container with the ./uploads mount")
    uploads = Path(real_env["UPLOADS_DIR"]).resolve()
    videos = Path(real_env["VIDEOS_DIR"] or "/videos").resolve()
    assert uploads != videos
    # really write (and remove) a hidden file: os.access alone can be wrong on mounts
    with tempfile.NamedTemporaryFile(dir=uploads, prefix=".writetest_"):
        pass
    if videos.is_dir():
        assert not os.access(videos, os.W_OK), "/videos should be mounted read-only"


def test_outputs_dir_writable_in_container(real_env):
    """The bind-mounted ./outputs (ladder renditions, HLS, job results) is writable.

    Like the uploads check above: on a Linux host the folder must be usable by the
    container user (UID 1000). ./outputs is not in git, so without the README /
    CI step Docker creates it owned by root and every ladder job fails.
    """
    import tempfile
    from pathlib import Path
    if not real_env["OUTPUTS_DIR"] or not Path(real_env["OUTPUTS_DIR"]).is_dir():
        pytest.skip("not running in the API container with the ./outputs mount")
    with tempfile.NamedTemporaryFile(dir=Path(real_env["OUTPUTS_DIR"]).resolve(),
                                     prefix=".writetest_"):
        pass


def test_compose_uploads_mount_writable_for_api():
    """docker-compose.yml: the api's UPLOADS_DIR is mounted read-write, the worker's :ro.

    Text check (no YAML library in the image). The compose file is not copied
    into the API image, so this runs where the repo is mounted (e.g. the
    real-ffmpeg test run) and is skipped in the API container.
    """
    from pathlib import Path
    compose = Path(__file__).resolve().parent.parent / "docker-compose.yml"
    if not compose.is_file():
        pytest.skip("docker-compose.yml not available here")
    text = compose.read_text(encoding="utf-8")
    api, worker = text.split("\n  ffmpeg:\n", 1)
    assert "- UPLOADS_DIR=/uploads" in api and "- UPLOADS_DIR=/uploads" in worker
    assert "- ./uploads:/uploads\n" in api                # writable for the API
    assert "- ./uploads:/uploads:ro" in worker             # read-only for the worker
    assert "- ./videos:/videos:ro" in api                  # /videos stays read-only


def test_resolve_video_searches_videos_then_uploads(upload_dirs):
    """Same lookup order as the worker's safe_video_path; list shows each name once."""
    from services.ffmpeg_client import list_videos, resolve_video
    videos_dir, uploads_dir = upload_dirs
    uploads_dir.mkdir()
    (videos_dir / "both.mp4").write_bytes(b"v")
    (uploads_dir / "both.mp4").write_bytes(b"u")
    (uploads_dir / "up.mp4").write_bytes(b"u")
    (uploads_dir / ".upload_tmp.mp4").write_bytes(b"in progress")
    assert resolve_video("both.mp4") == (videos_dir / "both.mp4").resolve()
    assert resolve_video("up.mp4") == (uploads_dir / "up.mp4").resolve()
    with pytest.raises(FileNotFoundError):
        resolve_video("none.mp4")
    assert resolve_video("none.mp4", must_exist=False) == (videos_dir / "none.mp4").resolve()
    assert [v["name"] for v in list_videos()] == ["both.mp4", "up.mp4"]


def test_gui_page_served(tmp_path, monkeypatch):
    """GET /gui serves the GUI HTML page."""
    # The static files are mounted in the app, so we test via the client
    response = client.get("/gui")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Video Encoding GUI" in response.text


@patch(VIDEO_CLIENT_PATCH)
def test_start_encode_job_success(mock_get_client, videos):
    """Start a single encode job returns job_id."""
    _, data_dir = videos
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("h264", "vp8", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    # Mock encode_video to return a fake output
    fake_out = data_dir / "video_encode_h264_test.mp4"
    fake_out.write_bytes(b"encoded")
    mock_get_client.return_value.encode_video.return_value = fake_out

    response = client.post("/video/job/encode", data={
        "video": "clip.mp4",
        "codec": "h264",
        "start": "0",
        "duration": "10",
    })
    assert response.status_code == 200
    data = response.json()
    assert "job_id" in data
    assert data["status"] == "pending"
    assert data["job_id"].startswith("job_")


@patch(VIDEO_CLIENT_PATCH)
def test_start_encode_job_invalid_codec(mock_get_client, videos):
    """Start encode job with unavailable codec returns 400."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {"h264": True, "vp9": False},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/job/encode", data={
        "video": "clip.mp4",
        "codec": "vp9",
    })
    assert response.status_code == 400
    assert "not available" in response.json()["detail"]


@patch(VIDEO_CLIENT_PATCH)
def test_start_encode_job_unknown_video(mock_get_client, videos):
    """Start encode job with unknown video returns 404."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {"h264": True},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/job/encode", data={
        "video": "missing.mp4",
        "codec": "h264",
    })
    assert response.status_code == 404


@patch(VIDEO_CLIENT_PATCH)
def test_start_ladder_job_success(mock_get_client, videos):
    """Start a ladder job returns job_id."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {c: True for c in ("h264", "vp9", "hevc", "av1_aom", "av1_svt")},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    # Probe returns source height and fps
    mock_get_client.return_value.probe_video.return_value = {
        "format": {"duration": "10.0", "size": "1000000", "bit_rate": "800000", "nb_streams": 1},
        "streams": [{"index": 0, "codec_type": "video", "codec_name": "h264",
                     "width": 1920, "height": 1080, "avg_frame_rate": "24/1",
                     "pix_fmt": "yuv420p", "bit_rate": "800000"}],
    }

    response = client.post("/video/job/ladder", data={
        "video": "clip.mp4",
        "codec": "h264",
        "start": "0",
        "duration": "10",
    })
    assert response.status_code == 200
    data = response.json()
    assert "job_id" in data
    assert data["status"] == "pending"
    assert data["job_id"].startswith("job_")


@patch(VIDEO_CLIENT_PATCH)
def test_start_ladder_job_vp8_rejected(mock_get_client, videos):
    """VP8 is rejected for ladder jobs."""
    mock_get_client.return_value.get_codecs.return_value = {
        "codecs": {"vp8": True},
        "filters": {"vmaf": False, "libvmaf": False},
    }
    response = client.post("/video/job/ladder", data={
        "video": "clip.mp4",
        "codec": "vp8",
    })
    assert response.status_code == 422
    assert "vp8 is not supported" in response.json()["detail"]


def test_list_jobs(videos):
    """GET /video/jobs returns list of jobs."""
    response = client.get("/video/jobs")
    assert response.status_code == 200
    data = response.json()
    assert "jobs" in data
    assert isinstance(data["jobs"], list)


def test_get_job_not_found(videos):
    """GET /video/job/{job_id} returns 404 for unknown job."""
    response = client.get("/video/job/nonexistent")
    assert response.status_code == 404


# ============================================================
# P2 Ex 5-6: read-only results (/outputs, /uploads) for the player and GUI
# ============================================================

@pytest.fixture
def media_dirs(tmp_path, monkeypatch):
    """Fake ./outputs and ./uploads with a result of each kind, plus secrets around them."""
    outputs = tmp_path / "outputs"
    uploads = tmp_path / "uploads"            # UPLOADS_DIR already points here (conftest)
    ladder = outputs / ("ladder_" + "a" * 32)
    (ladder / "hls" / "720p").mkdir(parents=True)
    (ladder / "720p_h264.mp4").write_bytes(b"rendition-bytes")
    (ladder / "hls" / "master.m3u8").write_text("#EXTM3U\n")
    (ladder / "hls" / "720p" / "segment_000.ts").write_bytes(b"ts")
    (outputs / "job_0123456789ab").mkdir()
    (outputs / "job_0123456789ab" / "out.webm").write_bytes(b"webm-bytes")
    uploads.mkdir()
    (uploads / "mine.mp4").write_bytes(b"0123456789")
    (uploads / ".upload_deadbeef.mp4").write_bytes(b"in progress")
    (uploads / ".gitkeep").write_bytes(b"")
    (tmp_path / "secret.txt").write_text("outside")
    monkeypatch.setenv("OUTPUTS_DIR", str(outputs))
    return outputs, uploads, ladder.name


@pytest.mark.parametrize("url,body", [
    ("/outputs/job_0123456789ab/out.webm", b"webm-bytes"),            # single-codec job
    ("/outputs/ladder_" + "a" * 32 + "/720p_h264.mp4", b"rendition-bytes"),  # ladder rung
    ("/outputs/ladder_" + "a" * 32 + "/hls/master.m3u8", b"#EXTM3U\n"),    # HLS package
    ("/outputs/ladder_" + "a" * 32 + "/hls/720p/segment_000.ts", b"ts"),
    ("/uploads/mine.mp4", b"0123456789"),                              # upload
])
def test_media_serves_results(media_dirs, url, body):
    """Results of every kind are served (GET and HEAD)."""
    response = client.get(url)
    assert response.status_code == 200
    assert response.content == body
    assert client.head(url).status_code == 200


def test_media_range_request_for_seeking(media_dirs):
    """Video seeking needs Range requests: 206 with the asked bytes."""
    response = client.get("/uploads/mine.mp4", headers={"Range": "bytes=2-5"})
    assert response.status_code == 206
    assert response.content == b"2345"


@pytest.mark.parametrize("url", [
    "/outputs/../secret.txt", "/outputs/%2e%2e/secret.txt", "/outputs/..%2fsecret.txt",
    "/outputs/%2e%2e%2fsecret.txt", "/uploads/..%2f..%2fsecret.txt",
    "/outputs//etc/passwd", "/outputs/%2fetc%2fpasswd", "/uploads/%00mine.mp4",
    "/outputs/ladder_" + "a" * 32 + "/../../secret.txt",
])
def test_media_refuses_traversal(media_dirs, url):
    """Nothing outside ./outputs and ./uploads is reachable."""
    response = client.get(url)
    assert response.status_code in (400, 404)
    assert b"outside" not in response.content
    assert b"root:" not in response.content


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks require admin on Windows")
def test_media_refuses_symlink_escape(media_dirs):
    """A symlink inside ./outputs pointing outside it is not followed."""
    outputs, _, _ = media_dirs
    (outputs / "link.txt").symlink_to(outputs.parent / "secret.txt")
    assert client.get("/outputs/link.txt").status_code == 404


@pytest.mark.parametrize("url", [
    "/outputs/", "/outputs/ladder_" + "a" * 32, "/outputs/ladder_" + "a" * 32 + "/hls/",
    "/uploads/",
])
def test_media_no_directory_listing(media_dirs, url):
    """A directory is a 404, never a listing of its files."""
    response = client.get(url, follow_redirects=False)
    assert response.status_code == 404
    assert b"mine.mp4" not in response.content and b"720p" not in response.content


@pytest.mark.parametrize("url", [
    "/uploads/.upload_deadbeef.mp4", "/uploads/.gitkeep", "/uploads/missing.mp4",
    "/outputs/ladder_" + "b" * 32 + "/720p_h264.mp4", "/videos/clip.mp4",
])
def test_media_hidden_missing_and_videos_not_served(media_dirs, url):
    """Hidden (in-progress) files, missing files and /videos: 404."""
    assert client.get(url).status_code == 404


def test_media_read_only(media_dirs):
    """Only GET/HEAD: no way to write or delete through these routes."""
    outputs, _, _ = media_dirs
    for method in ("post", "put", "delete"):
        response = getattr(client, method)("/outputs/job_0123456789ab/out.webm")
        assert response.status_code == 405
    assert (outputs / "job_0123456789ab" / "out.webm").read_bytes() == b"webm-bytes"


def test_media_missing_directory_is_404(tmp_path, monkeypatch):
    """Before ./outputs exists the route answers 404 instead of failing."""
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path / "not-yet"))
    assert client.get("/outputs/anything.mp4").status_code == 404


# ============================================================
# P2 Ex 6: failed jobs return only a generic message and code
# ============================================================

SECRET_ERROR = ("ffmpeg exited 1: [libx264] stderr /data/video_encode_secret.mp4 "
                "Traceback (most recent call last) /videos/clip.mp4")


def _wait_for_job(job_id, timeout_s=5.0):
    """Poll GET /video/job/{id} until the background thread has finished."""
    import time
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        job = client.get(f"/video/job/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def _assert_no_details(text):
    for leak in ("ffmpeg exited", "stderr", "Traceback", "/data", "/videos", "secret", "libx264"):
        assert leak not in text, leak


@patch(VIDEO_CLIENT_PATCH)
def test_failed_encode_job_returns_generic_error(mock_get_client, videos, caplog):
    """The exception goes to the server log only; the job shows a fixed message and code."""
    mock_get_client.return_value.get_codecs.return_value = {"codecs": {"h264": True}}
    mock_get_client.return_value.encode_video.side_effect = RuntimeError(SECRET_ERROR)

    job_id = client.post("/video/job/encode", data={"video": "clip.mp4", "codec": "h264"}).json()["job_id"]
    job = _wait_for_job(job_id)
    assert job["status"] == "failed"
    assert job["error_code"] == "encode_failed"
    assert job["error"] == "Encoding failed. See the server logs for details."
    _assert_no_details(client.get(f"/video/job/{job_id}").text)
    _assert_no_details(client.get("/video/jobs").text)
    assert SECRET_ERROR in caplog.text            # logged on the server


@patch("app.routers.video.run_ladder")
@patch(VIDEO_CLIENT_PATCH)
def test_failed_ladder_job_returns_generic_error(mock_get_client, mock_run_ladder, videos, caplog):
    """Same for the ladder job."""
    mock_get_client.return_value.get_codecs.return_value = {"codecs": {"h264": True}}
    mock_get_client.return_value.probe_video.return_value = INFO_PROBE
    mock_run_ladder.side_effect = RuntimeError(SECRET_ERROR)

    job_id = client.post("/video/job/ladder", data={"video": "clip.mp4", "codec": "h264"}).json()["job_id"]
    job = _wait_for_job(job_id)
    assert job["status"] == "failed"
    assert job["error_code"] == "ladder_failed"
    _assert_no_details(client.get(f"/video/job/{job_id}").text)
    assert SECRET_ERROR in caplog.text


def test_job_store_never_keeps_exception_text(tmp_path):
    """Unknown codes become job_failed; raw errors saved by the old code are replaced on load."""
    from services.job_manager import JOB_ERRORS, JobManager
    store = tmp_path / "jobs.json"
    manager = JobManager(storage_path=str(store))
    job = manager.create_job("encode", "clip.mp4")
    manager.set_failed(job.job_id, SECRET_ERROR)                 # misuse: text instead of a code
    assert manager.get_job(job.job_id).error_code == "job_failed"
    assert manager.get_job(job.job_id).error == JOB_ERRORS["job_failed"]
    _assert_no_details(store.read_text())

    legacy = {"job_legacy": {"job_id": "job_legacy", "type": "encode", "video": "clip.mp4",
                             "status": "failed", "error": SECRET_ERROR, "old_field": 1}}
    store.write_text(json.dumps(legacy))
    loaded = JobManager(storage_path=str(store)).get_job("job_legacy")
    assert loaded.error_code == "job_failed"
    _assert_no_details(json.dumps(loaded.to_dict()))


# ============================================================
# P2 Ex 6: upload names safe for the GUI (no HTML/script characters)
# ============================================================

@pytest.mark.parametrize("name", [
    "a<b.mp4", "a>b.mp4", 'a"b.mp4', "a'b.mp4", "my video.mp4",
    '"><img src=x onerror=alert(1)>.mp4', "<script>.mov",
    "x.y.mp4", ".hidden.mp4", "clip.mp4.mp4", "clip.", "clip.txt", "clip",
    "caf\u00e9.mp4", "a;b.mp4", "a&b.mp4", "a%2fb.mp4", "a" * 201 + ".mp4",
])
@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_rejects_unsafe_names(mock_get_client, upload_dirs, name):
    """Only letters, digits, - and _ plus one video extension: everything else is 400."""
    _, uploads_dir = upload_dirs
    response = client.post("/video/upload", files={"file": (name, io.BytesIO(b"x"), "video/mp4")})
    assert response.status_code == 400
    assert "letters, digits" in response.json()["detail"]
    assert "<" not in response.text and "onerror" not in response.text   # name not echoed
    assert _upload_files(uploads_dir) == []
    mock_get_client.return_value.probe_video.assert_not_called()


@pytest.mark.parametrize("name", ["bbb_20s.mp4", "My-Clip_01.MOV", "a.webm", "x" * 200 + ".m4v"])
@patch(VIDEO_CLIENT_PATCH)
def test_video_upload_accepts_safe_names(mock_get_client, upload_dirs, name):
    """Plain names in the allowed alphabet are accepted (extension in any case)."""
    _, uploads_dir = upload_dirs
    mock_get_client.return_value.probe_video.return_value = INFO_PROBE
    response = client.post("/video/upload", files={"file": (name, io.BytesIO(b"x"), "video/mp4")})
    assert response.status_code == 200
    assert (uploads_dir / name).is_file()


@pytest.mark.parametrize("page", ["gui.html", "player.html"])
def test_pages_never_build_html_from_data(page):
    """Static check: no innerHTML/outerHTML/insertAdjacentHTML built from a template
    with ${...}, and no inline onclick handlers built from data. Job fields, file
    names and server messages must go through textContent (P2 Ex 6 XSS fix)."""
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "static" / page).read_text(encoding="utf-8")
    assert not re.search(r"(innerHTML|outerHTML)\s*\+?=\s*`[^`]*\$\{", html)
    assert not re.search(r"(innerHTML|outerHTML)\s*\+?=\s*[^;`'\"]*\.map\(", html)
    assert "insertAdjacentHTML" not in html and "document.write" not in html
    # inline handlers built from data (a CSS selector such as .tab[onclick="..."] is not HTML)
    assert not re.search(r"(?<!\[)onclick=\"[^\"]*\$\{", html)


def test_encode_codec_descriptions_match_worker_crf_options():
    """The CRF-mode text in /video/encode answers names the worker's real preset and CRF.

    av1_svt said "preset 6, CRF 35" while the worker runs preset 10, CRF 40 (hand-in fixes).
    """
    import ffmpeg_worker
    from app.routers.video import _ENCODE_CODEC_DESC
    for codec, text in _ENCODE_CODEC_DESC.items():
        encoder, _, args = ffmpeg_worker._ENCODE_CODEC_OPTS[codec.value]
        assert text.startswith(encoder), (codec, text)
        assert f"CRF {args[args.index('-crf') + 1]}" in text, (codec, text)
        for flag, word in (("-preset", "preset"), ("-cpu-used", "cpu-used")):
            if flag in args:
                assert f"{word} {args[args.index(flag) + 1]}" in text, (codec, text)


def test_gui_start_encode_sends_what_the_job_endpoints_accept():
    """startEncode() in gui.html must match the form fields of both job endpoints.

    The page sent JSON while the endpoints take form fields, so every GUI encode
    got a 422; the tests above post form data directly and could not see it.
    """
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "static" / "gui.html").read_text(encoding="utf-8")
    body = html.split("async function startEncode()")[1].split("// Jobs list")[0]
    assert "body: new URLSearchParams(payload)" in body
    assert "JSON.stringify" not in body and "application/json" not in body

    # payload = { video } plus the fields set in the single / ladder branch
    assert "let payload = { video };" in body
    single, ladder = body.split("const btn =")[0].split("} else {")
    openapi = app.openapi()
    for path, branch in (("/video/job/encode", single), ("/video/job/ladder", ladder)):
        assert f"'{path}'" in body
        sent = {"video"} | set(re.findall(r"payload\.(\w+) =", branch))
        content = openapi["paths"][path]["post"]["requestBody"]["content"]
        assert list(content) == ["application/x-www-form-urlencoded"], path
        schema = openapi["components"]["schemas"][
            content["application/x-www-form-urlencoded"]["schema"]["$ref"].rsplit("/", 1)[1]]
        assert sent <= set(schema["properties"]), path
        assert set(schema["required"]) <= sent, path
