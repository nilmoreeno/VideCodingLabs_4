# Exercise 5: HLS Streaming & Web Player

> Written by the AI agent (Nemotron 3 Ultra); checked against the code and corrected with
> Claude Code for hand-in (2026-12-22). The commands and outputs below were really run.
> Evidence files are linked.

## Demo

![Player switching quality](ex05_quality_switch.gif)

_Placeholder: `docs/ex05_quality_switch.gif`, the web player on ladder
`ladder_5378636905944f20b2f759a381cab509`, switched by hand from 1080p down to 360p and
back, showing the quality label and the picture change._

## Endpoints

### POST /video/hls-package

Packages an existing encoding ladder (from `POST /video/ladder`) as HLS.

**Input:** `job_id` (the `ladder_<32 hex>` folder name from `/video/ladder`)

**Process:**
1. Reads `./outputs/<job_id>/manifest.json` to get the list of completed rungs
2. For each rung with `status: "done"`, runs ffmpeg with `-f hls` to segment the MP4 into 6 s MPEG-TS segments (stream copy, no re-encoding: H.264 video + the rung's AAC stereo audio)
3. Writes a master playlist (`master.m3u8`) referencing all renditions with their bandwidth and resolution. `BANDWIDTH` is the rung's **target video bitrate** (e.g. 4500000 for 1080p), see the limitations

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
    {"name": "1080p", "width": 1920, "height": 1080, "bandwidth_bps": 4500000, "playlist": "1080p/playlist.m3u8"},
    {"name": "720p", "width": 1280, "height": 720, "bandwidth_bps": 2500000, "playlist": "720p/playlist.m3u8"},
    ...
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

> **Regenerated in the hand-in fixes (2026-12-22)** from the **1080p** source, after the
> stereo-audio fix (commit `502a242`). The first version of this section used
> `big_buck_bunny_720p_h264.mov` (1080p rung skipped), a file no longer in `videos/`.

### 1. Create an encoding ladder (10 s segment from 0:60 of BBB 1080p)

```powershell
curl.exe -X POST "http://127.0.0.1:8000/video/ladder?video=big_buck_bunny_1080p_h264.mov&start=60&duration=10&codec=h264"
```

**Response** (200 in 14.1 s; full file: [ladder_response.json](evidence_ex05/ladder_response.json)):

| Rung | Size | Target video kbps | File total kbps | Encode time |
|------|------|------:|------:|------:|
| 1080p | 1920x1080 | 4500 | 4642.3 | 5.6 s |
| 720p | 1280x720 | 2500 | 2651.9 | 3.6 s |
| 480p | 854x480 | 1200 | 1337.2 | 2.4 s |
| 360p | 640x360 | 700 | 832.9 | 2.0 s |

`job_id`: `ladder_5378636905944f20b2f759a381cab509`, `source_height`: 1080, GOP 48 frames (2 s),
`audio`: `aac 128k stereo`. All four rungs are `done` (the source is 1080p, nothing skipped).

### 2. Package the ladder as HLS

```powershell
curl.exe -X POST "http://127.0.0.1:8000/video/hls-package?job_id=ladder_5378636905944f20b2f759a381cab509"
```

**Response:** 200, four renditions 1080p/720p/480p/360p
([hls_package_response.json](evidence_ex05/hls_package_response.json)).

### 3. Verify master playlist

```powershell
curl.exe -X GET "http://127.0.0.1:8000/outputs/ladder_5378636905944f20b2f759a381cab509/hls/master.m3u8"
```

**Output** ([master_m3u8.txt](evidence_ex05/master_m3u8.txt)):
```
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=4500000,RESOLUTION=1920x1080
1080p/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720
720p/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=854x480
480p/playlist.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=700000,RESOLUTION=640x360
360p/playlist.m3u8
```

### 4. Verify rendition playlist (720p)

```powershell
curl.exe -X GET "http://127.0.0.1:8000/outputs/ladder_5378636905944f20b2f759a381cab509/hls/720p/playlist.m3u8"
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

Returns the HTML player (about 14 KB).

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

**File:** `app/main.py` (changed in the hand-in fixes, commit `7e653e6`)

- `/static` → `StaticFiles` on `static/` (the player and the GUI pages).
- `/outputs` and `/uploads` → `MediaFiles` (`app/media.py`), read-only: no folder listing,
  no hidden files, no path traversal, Range requests supported (the browser's video element
  and hls.js need them). The folder is read from `OUTPUTS_DIR` / `UPLOADS_DIR`.

**Dockerfile:** `COPY --chown=app:app static/ ./static/`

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
At Ex 5 (2026-12-22): 843 passed, 13 skipped, 92% coverage
At hand-in (2026-12-22, 478353d): 922 passed, 15 skipped, 91.8% coverage; real-ffmpeg tests 334 passed
```

## Evidence Files

| File | Description |
|------|-------------|
| `docs/evidence_ex05/ladder_response.json` | Full response from POST /video/ladder |
| `docs/evidence_ex05/hls_package_response.json` | Full response from POST /video/hls-package |
| `docs/evidence_ex05/master_m3u8.txt` | Master playlist content |
| `docs/evidence_ex05/720p_playlist_m3u8.txt` | 720p rendition playlist content |
| `docs/evidence_ex05/segment_streams.txt` | ffprobe of the first segment of every rendition: H.264 + AAC stereo |

The demo GIF is linked at the top ([Demo](#demo)).

## Known Limitations / Open Points

- **Audio channels:** the BBB 1080p source has 5.1 audio. Since the hand-in fixes (commit
  `502a242`) the ladder downmixes it to stereo AAC 128k (Apple HLS spec item 2.3), and the
  stream-copy packaging keeps it: every segment is AAC stereo
  ([segment_streams.txt](evidence_ex05/segment_streams.txt)). No 5.1 track is offered.
- **Master playlist is minimal, not fully Apple-compliant** (hls.js plays it; checked against
  the [Apple HLS Authoring Spec](https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices)
  on 2026-12-22):
  - `BANDWIDTH` is the target video bitrate. Item 9.13: "The `BANDWIDTH` attribute MUST be the
    largest sum of peak segment bit rates that's produced by any playable combination of
    renditions." Our files average more than the value given (1080p: 4642 kbps file total
    vs `BANDWIDTH=4500000`, because of the 128k audio and the container), so the declared
    value is too low.
  - No `CODECS` (item 9.1 MUST), `AVERAGE-BANDWIDTH` (9.14 MUST) or `FRAME-RATE` (9.15 MUST).
  - MPEG-TS segments are allowed for H.264 (item 1.2), but HEVC (1.5) and AV1 (1.39) MUST
    be fMP4. The packaging does not check the codec, so an HEVC/AV1 ladder is also cut into
    TS; only the H.264 ladder was packaged and played.
- **Segment settings that do follow the spec:** keyframe every 2 s (item 1.13), every
  segment starts with an IDR (7.4, the GOP is fixed and scene cuts are off), target
  duration 6 s (7.5), stereo AAC 128k (2.3; 2.9 gives 32 to 160 kbit/s for stereo AAC).
- **hls.js from CDN:** The web player loads hls.js from `cdn.jsdelivr.net`. For offline/air-gapped use, the library should be bundled locally.
- **Segment duration:** Fixed at 6 s (3 GOPs). Could be made configurable if needed.
- **No DASH:** Only HLS is implemented. DASH would require a separate packaging operation or extending the existing one with a format parameter.
- **No encryption:** No AES-128 or SAMPLE-AES encryption support.
- **Live check only on 10 s segment:** Full 20 s BBB or longer content not tested live (development on short clips as per workflow rules).