# Exercise 5: HLS Streaming & Web Player

> **DRAFT, written by the AI agent (Nemotron 3 Ultra) for us to review.** The commands and outputs below were really run. Evidence files are linked.

## Endpoints

### POST /video/hls-package

Packages an existing encoding ladder (from `POST /video/ladder`) as HLS.

**Input:** `job_id` (the `ladder_<32 hex>` folder name from `/video/ladder`)

**Process:**
1. Reads `./outputs/<job_id>/manifest.json` to get the list of completed rungs
2. For each rung with `status: "done"`, runs ffmpeg with `-f hls` to segment the MP4 into 6 s TS segments (stream copy, no re-encoding)
3. Writes a master playlist (`master.m3u8`) referencing all renditions with their bandwidth and resolution

**Output:** HLS files in `./outputs/<job_id>/hls/`
- `master.m3u8` — master playlist
- `<rung_name>/playlist.m3u8` — rendition playlist
- `<rung_name>/seg_XXXXX.ts` — segment files

**Response:**
```json
{
  "job_id": "ladder_...",
  "master_playlist": "ladder_.../hls/master.m3u8",
  "renditions": [
    {"name": "720p", "width": 1280, "height": 720, "bandwidth_bps": 2500000, "playlist": "720p/playlist.m3u8"},
    {"name": "480p", "width": 854, "height": 480, "bandwidth_bps": 1200000, "playlist": "480p/playlist.m3u8"},
    {"name": "360p", "width": 640, "height": 360, "bandwidth_bps": 700000, "playlist": "360p/playlist.m3u8"}
  ]
}
```

### Web Player

**URL:** `http://127.0.0.1:8000/static/player.html`

A simple HTML5 player using [hls.js](https://github.com/video-dev/hls.js/) that:
- Takes a ladder job ID as input
- Fetches the HLS package info via `POST /video/hls-package`
- Loads the master playlist and plays the video
- Allows manual quality selection via dropdown or rendition buttons
- Shows current quality, available renditions, and debug info

## Live Verification (curl.exe on Windows)

### 1. Create an encoding ladder (10 s segment from 0:60 of BBB 720p)

```powershell
curl.exe -X POST "http://127.0.0.1:8000/video/ladder?video=big_buck_bunny_720p_h264.mov&start=60&duration=10&codec=h264"
```

**Response (truncated):**
```json
{
  "job_id": "ladder_dfe243ad85b845fabee0dfef3bad7efb",
  "source_video": "big_buck_bunny_720p_h264.mov",
  "codec": "h264",
  "start": 60,
  "duration": 10,
  "source_height": 720,
  "gop_frames": 48,
  "gop_seconds": 2,
  "audio": "aac 128k",
  "rungs": [
    {"name": "1080p", "width": 1920, "height": 1080, "target_video_kbps": 4500, "status": "skipped", ...},
    {"name": "720p", "width": 1280, "height": 720, "target_video_kbps": 2500, "status": "done",
     "path": "ladder_dfe243ad85b845fabee0dfef3bad7efb/720p_h264.mp4",
     "size_bytes": 3292523, "total_kbps": 2634.0, "encode_time_s": 3.5},
    {"name": "480p", "width": 854, "height": 480, "target_video_kbps": 1200, "status": "done",
     "path": "ladder_dfe243ad85b845fabee0dfef3bad7efb/480p_h264.mp4",
     "size_bytes": 1671056, "total_kbps": 1336.8, "encode_time_s": 2.4},
    {"name": "360p", "width": 640, "height": 360, "target_video_kbps": 700, "status": "done",
     "path": "ladder_dfe243ad85b845fabee0dfef3bad7efb/360p_h264.mp4",
     "size_bytes": 1039067, "total_kbps": 831.3, "encode_time_s": 1.8}
  ]
}
```

> **Note:** 1080p rung is skipped because the source is 720p (no upscaling).

### 2. Package the ladder as HLS

```powershell
curl.exe -X POST "http://127.0.0.1:8000/video/hls-package?job_id=ladder_dfe243ad85b845fabee0dfef3bad7efb"
```

**Response:**
```json
{
  "job_id": "ladder_dfe243ad85b845fabee0dfef3bad7efb",
  "master_playlist": "ladder_dfe243ad85b845fabee0dfef3bad7efb/hls/master.m3u8",
  "renditions": [
    {"name": "720p", "width": 1280, "height": 720, "bandwidth_bps": 2500000, "playlist": "720p/playlist.m3u8"},
    {"name": "480p", "width": 854, "height": 480, "bandwidth_bps": 1200000, "playlist": "480p/playlist.m3u8"},
    {"name": "360p", "width": 640, "height": 360, "bandwidth_bps": 700000, "playlist": "360p/playlist.m3u8"}
  ]
}
```

### 3. Verify master playlist

```powershell
curl.exe -X GET "http://127.0.0.1:8000/outputs/ladder_dfe243ad85b845fabee0dfef3bad7efb/hls/master.m3u8"
```

**Output:**
```
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720
720p/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=854x480
480p/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=700000,RESOLUTION=640x360
360p/playlist.m3u8
```

### 4. Verify rendition playlist (720p)

```powershell
curl.exe -X GET "http://127.0.0.1:8000/outputs/ladder_dfe243ad85b845fabee0dfef3bad7efb/hls/720p/playlist.m3u8"
```

**Output:**
```
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-PLAYLIST-TYPE:VOD
#EXTINF:6.000000,
seg_00000.ts
#EXTINF:4.000000,
seg_00001.ts
#EXT-X-ENDLIST
```

> **Note:** 10 s segment → two segments: 6 s + 4 s (matches 2 s GOP × 3 = 6 s target)

### 5. Verify web player

```powershell
curl.exe -X GET "http://127.0.0.1:8000/static/player.html"
```

Returns the HTML player (13.8 KB).

## Architecture

### Worker Operation: `/video/hls-package`

**File:** `ffmpeg_worker.py`

- **Constants:**
  - `HLS_SEGMENT_DURATION_S = 6` — segment duration (3 GOPs of 2 s each)
  - `HLS_PACKAGE_TIMEOUT_S = 120` — timeout for packaging

- **Handler:** `_handle_video_hls_package(data)`
  - Validates `job_id` format (`ladder_<32 hex>`)
  - Reads `manifest.json` from `OUTPUTS_DIR/job_id/`
  - For each "done" rung: runs ffmpeg with `-f hls -hls_time 6 -hls_playlist_type vod -c copy`
  - Writes master playlist with `#EXT-X-STREAM-INF:BANDWIDTH=...,RESOLUTION=...`

### Client Method: `package_hls(job_id)`

**File:** `services/ffmpeg_client.py`

- Calls `POST /video/hls-package` with `{"job_id": job_id}`
- Timeout: `HLS_HTTP_TIMEOUT_S = 120`
- Returns worker's JSON response

### API Endpoint: `POST /video/hls-package`

**File:** `app/routers/video.py`

- Validates `job_id` format (must be `ladder_` + 32 hex chars)
- Calls `client.package_hls(job_id)`
- Returns `HLSPackageResponse` (Pydantic model)

### Web Player

**File:** `static/player.html`

- Loads hls.js from CDN
- Input: job ID text field + "Load HLS" button
- On load: fetches HLS package info, initializes hls.js with master playlist
- Quality selector: dropdown with "Auto" + each rendition
- Rendition buttons: clickable buttons for direct quality selection
- Shows: master playlist URL, rendition list, current quality

### Static File Serving

**File:** `app/main.py`

```python
# Serve static files for the HLS web player (P2 Ex 5)
static_dir = Path(__file__).parent.parent / "static"
if static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Serve outputs directory for HLS segments and playlists (P2 Ex 5)
outputs_dir = Path("/outputs")
if outputs_dir.is_dir():
    app.mount("/outputs", StaticFiles(directory=outputs_dir), name="outputs")
```

**Dockerfile:** Added `COPY --chown=app:app static/ ./static/`

## Tests

**File:** `tests/test_ladder.py`

### Worker tests (4)
1. `test_worker_hls_package_creates_master_and_rendition` — creates master.m3u8 and rendition playlist with segments
2. `test_worker_hls_package_rejects_invalid_job_id` — 400 for invalid format
3. `test_worker_hls_package_missing_job_returns_404` — 404 for non-existent job
4. `test_worker_hls_package_skips_failed_rungs` — only "done" rungs are packaged

### API tests (3)
1. `test_api_hls_package_happy_path` — successful packaging
2. `test_api_hls_package_validation` — 400 for invalid job_id
3. `test_api_hls_package_worker_failure` — 502 for worker error

### Test results
```
843 passed, 13 skipped, 92% coverage
```

## Evidence Files

| File | Description |
|------|-------------|
| `docs/evidence_ex05/ladder_response.json` | Full response from POST /video/ladder |
| `docs/evidence_ex05/hls_package_response.json` | Full response from POST /video/hls-package |
| `docs/evidence_ex05/master_m3u8.txt` | Master playlist content |
| `docs/evidence_ex05/720p_playlist_m3u8.txt` | 720p rendition playlist content |

_Hand-in check (2026-12-22): the two screenshots this table listed (`ex05_player.png`,
`ex05_hls_playback.png`) were never created._

_TODO (human): record the GIF/video of the player switching quality (the lab's Ex 5 deliverable)
and link it here._

## Known Limitations / Open Points

- **Audio channels:** The BBB source has 5.1 audio, kept as-is in the ladder. Apple HLS spec requires stereo AAC. The HLS packaging uses stream copy, so 5.1 audio is preserved in the segments.
- **hls.js from CDN:** The web player loads hls.js from `cdn.jsdelivr.net`. For offline/air-gapped use, the library should be bundled locally.
- **Segment duration:** Fixed at 6 s (3 GOPs). Could be made configurable if needed.
- **No DASH:** Only HLS is implemented. DASH would require a separate packaging operation or extending the existing one with a format parameter.
- **No encryption:** No AES-128 or SAMPLE-AES encryption support.
- **Live check only on 10 s segment:** Full 20 s BBB or longer content not tested live (development on short clips as per workflow rules).

## Review Notes

_TODO (human): review the implementation and change anything you don't agree with._