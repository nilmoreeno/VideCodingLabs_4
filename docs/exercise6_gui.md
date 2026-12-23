# Exercise 6: Video Encoding GUI

> Written by the AI agent (Claude Code) in the hand-in fixes, 2026-12-22. Facts only; review it.

## How to run

```powershell
docker compose up --build -d
```

Open `http://127.0.0.1:8000/gui` (the API listens on `127.0.0.1` only).
The HLS player is also on its own page: `http://127.0.0.1:8000/static/player.html`.

## Features

- **Upload Video:** `POST /video/upload`. Up to 200 MB, saved to `./uploads` (git-ignored).
  Names: letters, digits, `-` and `_` plus one video extension (`mp4 mov mkv avi webm m4v`).
  The file is checked with ffprobe through the worker (it needs a video stream). A name that
  already exists in `videos/` or `uploads/` gets a 409.
- **Source video list:** `GET /video/list`, the files in `videos/` and `uploads/`.
- **Single Codec Encode:** `POST /video/job/encode`. H.264, VP8, VP9, HEVC, AV1 (SVT or aom),
  with start, duration and an optional bitrate (kbps). It uses the same code as `/video/encode`.
- **Encoding Ladder:** `POST /video/job/ladder` with the Ex 4 ladder (1080p/720p/480p/360p,
  rungs taller than the source are skipped). Codecs: H.264, HEVC, VP9 and AV1; VP8 is refused.
- **Jobs and progress:** the jobs run in the background (one thread per job). The page polls
  `GET /video/jobs` every 3 s. A ladder reports progress per rung ("2/4 rungs", 50 %).
  A failed job shows only a generic error code and message; the details go to the server log.
- **Player:** plays the single-codec result, each ladder rendition (MP4 buttons from
  `manifest.json`) or the ladder as HLS (it calls `POST /video/hls-package`, then hls.js with a
  quality menu). The files come from read-only routes `/outputs/...` and `/uploads/...`: no
  folder listing, no hidden files, no path traversal.

## Evidence

- Live check with `curl.exe` (upload, 409, both job types at the same time, progress,
  playback of all three kinds, refused paths):
  [evidence_ex06/live_check.txt](evidence_ex06/live_check.txt)
- Tests: `tests/test_endpoints.py` (upload, jobs, generic errors, media routes, no HTML built
  from data in the pages).
- Demo video of the GUI, recorded by us (on Google Drive because videos are never committed):
  [Video Encoding GUI - Ex 6](https://drive.google.com/drive/folders/17yqcIFTwLaDUrXkeAuTmNEsDuLLKCDjm?usp=sharing)

## Limits

- **Single-codec progress** stays at 0 % until the encode ends (one ffmpeg run has no steps
  to report); only the ladder shows progress in between.
- **No job queue in the API:** every job starts its own thread at once. The worker runs at most
  4 ffmpeg processes and makes the others wait (30 s, then "busy"). Two AV1 (SVT) jobs at the
  same time may hit the worker's PID limit (see `agent_incidents.md`, known limitations).
- **Jobs and restarts:** jobs are saved in `/data/jobs.json`, but a job that is running when
  the API restarts is not resumed and keeps its last status.
- **No authentication;** the API listens only on `127.0.0.1`.
- **hls.js is loaded from a CDN** (`cdn.jsdelivr.net`), so the player needs internet access.
- Uploads are never deleted automatically, and a name cannot be reused (409).
