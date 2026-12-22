# AI_CONTEXT – S2 MPEG-4 Lab

Context for AI coding agents working in this repo. It describes what the code
does **today**. Where something is a rule for new work, it says so.

## 1. Project

- FastAPI "JPEG as a Service" from Practice 1 (title `practice1`, `app/main.py`),
  now extended in the S2 MPEG-4 lab with video endpoints (one endpoint per exercise).
- Python only. PEP 8, commented code, docstrings. When code is copied or adapted
  from a source, cite the URL in a comment next to it.
- Existing endpoints: `GET /health`, `GET /`, `POST /color/rgb-to-yuv`,
  `POST /image/resize`, `POST /image/chroma`, `POST /jpeg/encode`, `POST /battle`,
  `GET /version`, `GET /video/list`, `POST /video/resolution`, `POST /video/chroma`,
  `POST /video/chroma/compare`, `GET /video/info`, `POST /video/bbb-container`,
  `GET /video/tracks`, `POST /video/motion-vectors`, `POST /video/yuv-histogram`,
  `GET /video/gop`, `POST /video/gop-compare`, `GET /video/audio-tracks`,
  P2: `GET /video/codecs` (Ex 1), `POST /video/encode` (Ex 2), `POST /video/encode-compare` (Ex 3),
  `POST /video/ladder` (Ex 4), `POST /video/hls-package` + `/static/player.html` (Ex 5),
  `GET /gui`, `POST /video/upload`, `POST /video/job/encode`, `POST /video/job/ladder`,
  `GET /video/jobs`, `GET /video/job/{job_id}` (Ex 6; jobs in `services/job_manager.py`),
  `GET /video/ladder/{ladder_id}` (Ex 7, issue #1)
  (all video routes are in `app/routers/video.py`; `/gui` is in `app/main.py`).
- Layout: `app/` (main, `routers/`, `schemas.py`, `limits.py`, `errors.py`),
  `services/` (S1 code + `ffmpeg_client.py`), `ffmpeg_worker.py`, `tests/`.

## 2. Architecture

Two containers on the `practice1-network` bridge network (`docker-compose.yml`):

- **api** (`Dockerfile`, python:3.11-slim-bookworm, multi-stage): uvicorn on
  port 8000, published on `127.0.0.1:8000` only. Env: `FFMPEG_SERVICE_URL=http://ffmpeg:8080`,
  `SHARED_DATA_DIR=/data`. Starts after the worker is healthy.
- **ffmpeg** (`Dockerfile.ffmpeg`, debian:bookworm-slim + ffmpeg + python3):
  runs `ffmpeg_worker.py`, a `ThreadingHTTPServer` on port 8080, exposed only
  inside the network.
- Both mount the named volume `shared_data` at `/data`.
- Both bind-mount `./outputs` (git-ignored, read-write) at `/outputs` (env `OUTPUTS_DIR`): files that
  must outlive a request (P2 Ex 4 ladder renditions, used by Ex 5) go there, never in `/data`.
- `./uploads` (git-ignored except `.gitkeep`) at `/uploads` (env `UPLOADS_DIR`): GUI uploads (P2 Ex 6),
  read-write in the API, **read-only in the worker**. Never write uploads into `/videos` (read-only).

Request flow: client uploads to the API → the router validates and decodes the
upload → `services/ffmpeg_client.py` writes an input file with a uuid name into
`/data` → POSTs a small JSON (file names + validated numbers) to a fixed worker
operation → the worker builds and runs the ffmpeg command, writes the output to
`/data`, answers `{"success": true}` → the client reads the output, deletes
exactly the files it created, and the router returns the result.

## 3. How we call FFmpeg

- **Only through the worker.** The API image has no ffmpeg binary. (The old S1
  helpers `services/color.py: ColorTranslator.resize` and `services/dwt.py:
  ffmpeg_metric` shell out to ffmpeg with `shell=True`; they are legacy, not used
  by the API, and must not be used or copied.)
- Worker operations today (all `POST`, JSON body; plus `GET/POST /health`):
  - `/resize` – `scale` int 1..16384, output `.png`
  - `/chroma` – `subsampling` in `4:4:4 | 4:2:2 | 4:2:0`, output `.png`
  - `/encode/jpeg` – `q` int 2..31, output `.jpg/.jpeg`
  - `/encode/jpeg2000` – `compression_level` int 1..100000, output `.jp2`
  - `/metrics` – PSNR + SSIM of `distorted_file` vs `reference_file` (parsed in the worker)
  - `/video/resize` – `input_video` from `/videos`, output `.mp4` (section 5)
  - `/video/chroma` – `subsampling` in `4:4:4 | 4:2:2 | 4:2:0`, output `.mp4`, then a
    fixed ffprobe of the output; returns pix_fmt/size/frames/duration (section 5)
  - `/video/probe` – `input_video` from `/videos`; fixed `ffprobe -show_format -show_streams`
    JSON, returned as `{"probe": {"format", "streams"}}` without `format.filename` (section 5)
  - `/video/bbb-container` – `input_video`, `start`; 20 s cut + 3 audio tracks in one `.mp4` (section 5)
  - `/video/tracks`, `/video/audio-tracks` – `input_video`; fixed ffprobe, no output file (section 5)
  - `/video/motion-vectors`, `/video/yuv-histogram` – `input_video`, `start`, `duration` 1..10 s;
    fixed filter graph, output `.mp4` (section 5)
  - `/video/gop` – `input_video`, `start`, `duration` 1..10 s; ffprobe frame types/sizes
  - `/video/gop-encode` – `g` 1..300, `bf` 0..16, `start`, `duration` 1..10 s; x264 encode,
    output `.mp4`, then ffprobe of the output's frames (section 5)
  - `/video/vmaf` – `distorted_file` (`.mp4`/`.webm` in `/data`), `input_video`, `start`, `duration`;
    VMAF with `ffmpeg-vmaf` (section 5)
  - `GET /codecs` – cached `ffmpeg -encoders/-filters` check at startup, plus `encode_threads`, `cpu_limit`
  - `/video/encode` – `codec`, optional `bitrate` (2-pass), ladder options (section 5)
  - `/video/hls-package` – `job_id` (`ladder_<32 hex>`); stream-copy 6 s TS segments of each ladder
    rung + `master.m3u8` in `OUTPUTS_DIR/<job_id>/hls/` (P2 Ex 5)
- Every file name goes through `safe_path()`: plain names only, resolved inside
  `DATA_DIR`, symlink escapes rejected. The output extension is fixed by the operation.
- Every command gets `-protocol_whitelist file -max_pixels 25000000`; image
  outputs also get `-frames:v 1 -fs 50MB` (`OUTPUT_LIMITS`).
- There is **no generic `/run` endpoint** (removed in P1 Ex 10, a test checks it
  returns 404). There must never be one again, nor any parameter that passes raw
  ffmpeg arguments or filter strings from the caller.
- **Rule for new FFmpeg features:** add (1) a new fixed operation in
  `ffmpeg_worker.py` with whitelisted/int-validated parameters, (2) a method in
  `services/ffmpeg_client.py` that calls it, (3) an API router in `app/routers/`
  registered in `app/main.py`.
- Note: `resize`/`chroma` in the client fall back to local Pillow/numpy code if
  the worker is unreachable; `/battle` returns 503 instead. Video operations
  cannot have a local fallback (no ffmpeg in the API).

### 3.1 Encoder / filter availability (checked 2026-12-18)

| Feature | Encoder / Filter | Available | Notes |
|---------|------------------|-----------|-------|
| VP8     | `libvpx`         | ✅        |       |
| VP9     | `libvpx-vp9`     | ✅        |       |
| HEVC    | `libx265`        | ✅        |       |
| AV1 (aom) | `libaom-av1`   | ✅        | slow; use fast preset for dev |
| AV1 (svt) | `libsvtav1`    | ✅        | faster than aom |
| VMAF    | `libvmaf`        | ✅ (`ffmpeg-vmaf` only) | added 2026-12-20, see below |

> **VMAF (resolved 2026-12-20, P2 Ex 3b):** Debian's ffmpeg (bookworm 5.1, trixie 7.1) has no
> `libvmaf`. `Dockerfile.ffmpeg` adds a pinned, sha256-checked static BtbN build
> (n8.1.3, `autobuild-2026-11-30-12-45`) as `/usr/local/bin/ffmpeg-vmaf` and `ffprobe-vmaf`.
> Use them **only** for VMAF; every other operation keeps Debian's `ffmpeg`/`ffprobe` 5.1.
> The image build fails if the binary has no `libvmaf` filter. Default model is built in.

## 4. Security and limits in place (new endpoints must respect them)

API (`app/limits.py`, `app/errors.py`, `app/main.py`):
- Uploads ≤ 20 MB (`BodySizeLimitMiddleware` + `open_upload_image`); `/color/*` JSON ≤ 512 KB;
  `POST /video/upload` ≤ 200 MB (`MAX_VIDEO_UPLOAD_BYTES`, streamed to disk in chunks, ffprobe-checked
  through the worker's `/video/probe`, 409 if the name exists in `/videos` or `/uploads`).
- Images ≤ 25 MP (Pillow bomb warning turned into an error); `/jpeg/encode` ≤ 1 MP.
- CPU-heavy routes are plain `def` (threadpool) and wrapped in `@image_job`:
  max 4 concurrent jobs, 503 after 60 s wait.
- Errors: `public_error()` logs details and returns a fixed message; 422 answers
  do not echo the input. Never return stderr, paths or commands to the client.

Worker (`ffmpeg_worker.py`):
- JSON body ≤ 64 KB, socket timeout 10 s, ffmpeg timeout 30 s, max 4 ffmpeg
  processes (503-style "busy" after 30 s), success/failure only in responses,
  details in `docker compose logs ffmpeg`.
- Video operations do not use `-frames:v 1` (images only); they are capped by
  a max duration, `-fs` and their own ffmpeg timeout instead (see section 5).

Containers: both run as non-root user `app` UID/GID 1000 (same in both images,
so either can delete the other's files in `/data`). Limits: api 1.5 GB / 2 CPU /
256 pids; ffmpeg 2 GB / 2 CPU / 512 pids.

## 5. Videos

- Big Buck Bunny is on the host in `./videos/` (`big_buck_bunny_720p_h264.mov`, plus
  outputs saved there by hand, e.g. `bbb_20s.mp4` from Ex 5, used by Ex 6–10). `videos/` and all video extensions are in
  `.gitignore` and `.dockerignore`: **never commit or bake a video into an image.**
- `./videos` is mounted read-only at `/videos` in **both** containers
  (env `VIDEOS_DIR=/videos`); outputs go to the shared volume `/data`. A name is looked up in
  `/videos` first, then `/uploads` (same order in `resolve_video()` and `safe_video_path()`).
- Source videos are passed by plain file name only: `safe_video_path()` in the
  worker and `resolve_video()` in `services/ffmpeg_client.py` (same rules as
  `safe_path()`, plus a video extension). `GET /video/list` shows the names.
- Worker `/video/resize` (S2 Ex 2): even `width` 64..3840 / `height` 64..2160,
  `start` 0..86400 s, `duration` 1..30 s; H.264 veryfast + AAC MP4, `-fs 200MB`,
  ffmpeg timeout 90 s (`_run_ffmpeg(cmd, timeout=...)`), client HTTP timeout 120 s.
  The API returns the MP4 with `FileResponse` and deletes it in a background task.
- Worker `/video/chroma` (S2 Ex 3): same start/duration/name rules and limits as
  `/video/resize`; libx264 veryfast CRF 23 for every mode, `-an` (video only).
  `POST /video/chroma` returns the MP4; `POST /video/chroma/compare` runs the
  three modes one after the other and deletes each output once measured.
- Worker `/video/probe` (S2 Ex 4): no output file, ffprobe timeout 15 s, client HTTP
  timeout 30 s. `GET /video/info` summarises it with the pure functions in
  `services/video_info.py` (`summarize_probe`, `streams_of`; missing values → null).
  Reuse this operation for anything that only needs stream/format metadata.
- Worker `/video/bbb-container` (S2 Ex 5): ffprobe of the source (start + 20 ≤ duration,
  audio required), then fixed steps: x264 cut (no audio), AAC mono / MP3 stereo 96k / AC3
  (`BBB_AUDIO_TRACKS`), stream-copy mux. Temp files `bbb_<uuid>_*` in `/data`, always
  deleted. Track names go in `handler_name` (ffmpeg 5.1's mp4 muxer drops `title`).
  Client HTTP timeout 300 s; the API checks start/audio first via `probe_video`.
- Worker `/video/tracks` (S2 Ex 6): `ffprobe -show_streams`; returns `track_count` and
  `tracks` (`index`, `type`, `codec`; streams without a codec name are skipped).
  `GET /video/tracks`.
- Worker `/video/motion-vectors` (S2 Ex 7): input options `-export_side_data venc_params
  -flags2 +export_mvs` (without them codecview silently draws nothing), then
  `MOTION_VECTORS_FILTER` = `codecview=mv=pf+bf+bb:block=1` + downscale-only to fit 1280x720.
  `block=1` draws the decoder's 16x16 macroblock grid, not sub-partitions; ffmpeg 5.1's
  codecview has no `mb_type`, and `qp=1` draws nothing. Its real-ffmpeg test checks the
  overlay via PSNR against a plain re-encode. `/video/yuv-histogram` (S2 Ex 8):
  `scale=iw*2:ih*2,format=yuv420p,histogram=display_mode=2:levels_mode=0:components=7`
  (output is the 256x636 histogram only).
  Both: x264 veryfast CRF 23 yuv420p, audio kept, `-fs 200MB`, ffmpeg timeout 90 s.
  `POST /video/motion-vectors` and `POST /video/yuv-histogram` return the MP4 like Ex 2.
- Worker `/video/gop` (S2 Ex 9): `ffprobe -show_entries frame=pict_type,pkt_size
  -read_intervals start%+duration` on the source; returns `total_frames`, I/P/B `counts`,
  `gop_pattern_sample` (first 100 types) and `frames`. `GET /video/gop`.
- Worker `/video/gop-encode` (S2 Ex 9): x264 veryfast CRF 23 with `-g`/`-bf`, then the same
  frame probe on the output; adds average I/P/B sizes and `total_size_bytes`.
  `POST /video/gop-compare` takes `combinations` (JSON list of `{g, bf, label?}`, checked in
  the router), encodes them one after the other and deletes each output.
- Worker `/video/audio-tracks` (S2 Ex 10): `ffprobe -select_streams a`; returns
  `audio_track_count` and `audio_tracks` (index, codec, sample rate, channels, layout,
  bitrate). `GET /video/audio-tracks`.
- Probe-only operations use ffprobe timeout 15 s and client HTTP timeout 30 s.
- Worker `/video/encode` (P2 Ex 2-4) also takes `h264` and, for the ladder, optional `width`/`height`
  (even, `_even_size()` shared with `/video/resize`), `gop` 1..600 (fixed GOP, no scene-cut keyframes,
  `_gop_args()`), `container: "mp4"` (VP9 in MP4 + AAC; never VP8) and `output_dir`
  (`ladder_<32 hex>` only, `safe_output_path()` into `OUTPUTS_DIR`). 2-pass logs are always deleted.
  P2 Ex 3b: every encoder gets an explicit thread budget `ENCODE_THREADS` (env, default 2 = the CPU
  limit; `_thread_args()`: `-threads`, x265 `pools`, SVT-AV1 `lp`) - without it SVT-AV1 sizes its
  threads from the 16 host cores and exhausts the 512-PID limit (lp=2 still uses ~245 PIDs). With a
  bitrate: AV1 (SVT) is 1-pass VBR (ffmpeg 5.1 libsvtav1 has no 2-pass, `-rc`/`-bitrate` do not exist),
  VP9 2-pass VBR (CBR overshot +49 %); each pass may take 300 s (`VIDEO_ENCODE_PASS_TIMEOUT_S`).
- Worker `/video/vmaf` (P2 Ex 3b): `ffmpeg-vmaf`/`ffprobe-vmaf` only (static n8.1.3 build), source cut
  with the same `-ss`/`-t` as the encode, frames paired **by index** (`settb=AVTB,setpts=N`; WebM's 1 ms
  timestamps broke timestamp pairing), default model, frame-count check, `parse_vmaf_log()` never
  returns a default. `POST /video/encode-compare` (Ex 3): H.264/VP8/VP9/HEVC/AV1, VMAF, ±10 % bitrate
  flag, 502 on any failure. Results and method: `docs/exercise3_codec_comparison.md`.
- `POST /video/ladder` (P2 Ex 4): `services/ladder.py: run_ladder()` calls `encode_video()` per rung
  (1080p/720p/480p/360p, H.264 4500/2500/1200/700 kbps x codec factor, GOP = 2 s x fps from `probe_video`,
  audio AAC 128k downmixed to stereo `-ac 2` for HLS: the worker adds it only when `output_dir` is set),
  skips rungs taller than the source, writes `outputs/<job_id>/manifest.json`, and reports each rung
  through `on_progress` (for a future background job). Ladder and justification: `docs/exercise4_ladder.md`.
- `GET /video/ladder/{ladder_id}` (P2 Ex 7): returns that ladder's `manifest.json` as a `LadderResponse`, read in the
  API (no worker call) by `services/ladder.py: read_manifest()`. The id must match `LADDER_ID_RE`
  (`ladder_<32 lowercase hex>`, same rule as the worker's `OUTPUT_DIR_RE`; `valid_ladder_id()`) → else 400
  (route `{ladder_id:path}`, so ids with an encoded or plain `/` also get 400, not 404);
  no manifest → 404; unreadable/malformed manifest, a symlink out of `OUTPUTS_DIR`, `job_id` != id, or a
  rung `path` that is not null or `<ladder_id>/<plain file name>` (`_check_manifest()`) → generic 500.
- Real-ffmpeg tests (skipped in the API image) run in a throwaway ffmpeg container with the API image's
  site-packages mounted read-only on `PYTHONPATH` (the ffmpeg image has no pytest).

## 6. Testing

- pytest + FastAPI `TestClient`, run inside the API container:
  `docker compose run --rm api pytest --cov=app --cov=services`
  (CI in `.github/workflows/tests.yml` adds `--cov-fail-under=70`). Coverage must stay ≥ 70 %.
- `tests/test_endpoints.py`: API tests; the FFmpeg client is mocked with
  `@patch("app.routers.<router>.get_ffmpeg_client")`.
- `tests/test_security.py`: P1 Ex 10 regression tests. Worker tests start the real
  `FFmpegHandler` in a thread with `DATA_DIR` = pytest `tmp_path` and replace
  `subprocess.run` with `FakeFFmpeg`, which records the command (assert on its
  arguments). `tests/test_s1.py`: S1 services.
- Every new endpoint gets tests (happy path, validation errors, generic error on
  worker failure) and every new worker operation gets a `FakeFFmpeg` test.
- Video test clips: tiny clips generated with ffmpeg `lavfi testsrc`
  (1–2 s, low resolution). Never use the full movie in tests. Since the API
  container (where pytest runs) has no ffmpeg, generate them in the ffmpeg
  container or mock the worker.

## 7. Workflow rules for the agent (keep each task fast)

1. Tests check the **effect**, not just codec/size. Visual outputs are looked at by a human,
   and a frame or GIF goes in `docs/screenshots/`.
2. After `git pull`, always `docker compose up --build -d` before testing.
3. At the end of every task, list every file changed, including anything outside
   the task; never claim a fix that isn't in the diff.
4. After every exercise, append to `docs/agent_incidents.md`: iterations needed,
   bugs the agent introduced, wrong claims or moments it got lost, with commit hashes.
   This feeds P2 exercise 9 (AI_EVALUATION.md).
5. Human-only parts, never written by the AI, only left as placeholders:
   the exercise 3 analysis (when is AV1 worth it?) and the exercise 10 one-page reflection.
6. Every exercise saves evidence in `docs/` (half of each exercise's grade is evidence).
7. Long encodes (AV1, ladders): develop on short clips with fast presets; the full
   20 s BBB only for final measurements. Long jobs must not block the API.
8. Agent-log names: `docs/agent_logs/exNN_<name>_<agent>_log.md`.
9. Windows: `curl.exe` in all examples.
10. Log handling: keep `PROMPTS.md` for the structured summary (prompts, log link,
    verification, manual fixes), and save one clean raw session log per exercise/task
    in `docs/agent_logs/exNN_<name>_<agent>_log.md` (no need to save minor retries/typos
    separately). Before finishing the task, remind me to save/export the session log
    (and if a log file is passed or available in the workspace/export path, validate
    its naming and link it in `PROMPTS.md`).

- Log the user's prompt **verbatim** in `PROMPTS.md` under the right exercise.
- Rebuild only the image that changed (`docker compose build api` or `ffmpeg`).
  Run the targeted tests first (`pytest tests/<file>::<test>`), the full suite once at the end.
- When processing Big Buck Bunny, work on short segments (a few seconds, e.g.
  `-ss`/`-t`) unless the exercise needs more. Avoid any command that takes more than ~2 minutes.
- Propose a commit message and **wait for the user's OK** before committing.
- At the end of every exercise, in PROMPTS.md under that exercise's '### Agent log'
  subsection, add the link `- [Full Claude Code conversation for exercise N](docs/agent_logs/exNN_<short-name>_log.txt)`
  using the exercise number (two digits) and a short name for the exercise
  (e.g. ex03_chroma_log.txt). Tell the user the exact file name so they can save
  it with /export. Include that log file in the exercise's commit if it exists by
  the time the user approves the commit.
- Anything that must be written by a human (e.g. the Exercise 9 paragraph) is left
  as a placeholder like `_TODO (human): ..._`. Never write it.
- Don't change code that the task doesn't need.