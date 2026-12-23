# P2 – Video Coding Lab

This repository continues our S2 API (see the S2 repo at https://github.com/AnnickRegnard/VideCodingLabs_3). It reuses the FastAPI service and FFmpeg worker container from S2; each P2 feature is added as a new endpoint.

## 🎬 Demo videos

All our videos are in one Google Drive folder (videos are never committed to this repo):
**[Open the Drive folder "Video Coding Lab 4"](https://drive.google.com/drive/folders/17yqcIFTwLaDUrXkeAuTmNEsDuLLKCDjm?usp=sharing)**

| Video | Exercise | File in the folder |
|-------|----------|--------------------|
| ⭐ **[Final video demo](https://drive.google.com/file/d/1hQenNNcTXApCnQ3tafWov9vTaoBBFWOR/view)** | Ex 10 | `Final Demo - Ex 10.mp4` |
| [HLS player switching quality](https://drive.google.com/file/d/1AycHVEYsBdVIw2sdmkr9FQNHQlSl0Psh/view) | Ex 5 | `Quality Switch - Ex 5.mp4` |
| [Video encoding GUI](https://drive.google.com/file/d/1kcGmzeT01-Gu8-ouTMOPQy8FOu527e0P/view) | Ex 6 | `Video Encoding GUI - Ex 6.mp4` |

## How to run

Requires Docker with Docker Compose v2.

**Linux hosts, once before the first start:** both containers run as UID/GID 1000, and on
Linux a bind mount keeps the host folder's owner. Give the two writable folders to that user
(not needed on Docker Desktop for Windows/macOS; the CI workflow does the same):

```bash
mkdir -p uploads outputs
sudo chown 1000:1000 uploads outputs
```

```bash
# Build and start the API and the FFmpeg worker
docker compose up --build -d

# Interactive API docs (Swagger UI)
# http://localhost:8000/docs

# Run the test suite inside the API container
# (last run 2026-12-22: 922 passed, 15 skipped, coverage 91.8 %; the 15 skipped need real
#  ffmpeg and pass in the ffmpeg image: 334 passed, see PROMPTS.md "Hand-in check and fixes")
docker compose run --rm api pytest --cov=app --cov=services -v

# Stop everything
docker compose down
```

## Test video (Big Buck Bunny)

Put the Big Buck Bunny file in `videos/`. It is in `.gitignore`, along with every `*.mp4`, so videos are **never committed**. Everyone downloads their own copy.

## Existing endpoints

Source videos are mounted read-only at `/videos` in both containers (`./videos` on the host) and are referenced by **file name only**. Outputs are written to the shared volume and deleted after they are sent. Ladder renditions and HLS packages (P2 Ex 4-5) are kept in `./outputs/<job_id>/` (git-ignored).

- `GET /version` – API version and FFmpeg version
- `GET /video/list` – list available video files
- `POST /video/resolution` – change resolution (S2 Ex 2)
- `POST /video/chroma` / `POST /video/chroma/compare` – chroma subsampling (S2 Ex 3)
- `GET /video/info` – ffprobe summary (S2 Ex 4)
- `POST /video/bbb-container` – 20 s cut + 3 audio tracks (S2 Ex 5)
- `GET /video/tracks` – track counter (S2 Ex 6)
- `POST /video/motion-vectors` – macroblocks & motion vectors (S2 Ex 7)
- `POST /video/yuv-histogram` – YUV histogram (S2 Ex 8)
- `GET /video/gop` / `POST /video/gop-compare` – GOP explorer (S2 Ex 9)
- `GET /video/audio-tracks` – audio tracks (S2 Ex 10)
- `GET /video/ladder/{ladder_id}` – manifest (rungs, sizes, bitrates, paths relative to `./outputs`) of a ladder made by `POST /video/ladder` (P2 Ex 7)

## P2 web pages

With the containers running:

- GUI (Ex 6): http://127.0.0.1:8000/gui – upload a video, pick a codec or the ladder, follow progress, play the result.
  **[Watch the Ex 6 demo video](https://drive.google.com/file/d/1kcGmzeT01-Gu8-ouTMOPQy8FOu527e0P/view)**
- HLS player (Ex 5): http://127.0.0.1:8000/static/player.html – plays a packaged ladder (`ladder_<id>`).
  **[Watch the Ex 5 demo video](https://drive.google.com/file/d/1AycHVEYsBdVIw2sdmkr9FQNHQlSl0Psh/view)**

## P2 Exercise status

Prompts, agent logs, verification and manual fixes for every exercise: [PROMPTS.md](PROMPTS.md).
What the agents got wrong: [docs/agent_incidents.md](docs/agent_incidents.md).

| Exercise | Topic | Endpoint(s) | Deliverables | Status |
|----------|-------|-------------|--------------|--------|
| 1 | Level up your agent | `GET /video/codecs` (first task) | [AI_CONTEXT.md](AI_CONTEXT.md), [before/after](docs/agent_setup_changes.md), [S2 copy](docs/ai_context_s2.md), commands in `.opencode/command/` and `.claude/commands/`, [log](docs/agent_logs/ex01_improved_setup_opencode_log.md) | ✅ Done |
| 2 | Codec converter (VP8/VP9/H.265/AV1) | `POST /video/encode` | [PROMPTS.md, Ex 2](PROMPTS.md), [incidents](docs/agent_incidents.md), [log](docs/agent_logs/ex02_codecs_encode_opencode_log.md) | ✅ Done |
| 3 | Codec Wars (VMAF) | `POST /video/encode-compare` | [comparison](docs/exercise3_codec_comparison.md), [table](docs/exercise3_codec_table.md), [chart](docs/exercise3_codec_chart.png), [raw data](docs/evidence_ex03/), [trade-off analysis](docs/exercise3_codec_comparison.md#analysis-when-is-av1-worth-it) | ✅ Done |
| 4 | Encoding ladder | `POST /video/ladder` | [ladder + justification](docs/exercise4_ladder.md), [evidence](docs/evidence_ex04/) | ✅ Done (justification with verified sources) |
| 5 | HLS + web player | `POST /video/hls-package`, `/static/player.html` | [HLS doc](docs/exercise5_hls.md), [evidence](docs/evidence_ex05/) (1080p, 4 rungs, stereo), [player GIF](docs/ex05_quality_switch.gif), [demo video (Google Drive)](https://drive.google.com/file/d/1AycHVEYsBdVIw2sdmkr9FQNHQlSl0Psh/view) | ✅ Done |
| 6 | GUI | `GET /gui`, `POST /video/upload`, `/video/job/*`, `GET /video/jobs` | [demo video (Google Drive)](https://drive.google.com/file/d/1kcGmzeT01-Gu8-ouTMOPQy8FOu527e0P/view), [GUI doc](docs/exercise6_gui.md), [live check](docs/evidence_ex06/live_check.txt), [PROMPTS.md, Ex 6](PROMPTS.md), [log](docs/agent_logs/ex06_gui_opencode_log.md) | ✅ Done |
| 7 | AI pipeline (issue → agent PR → AI review → human decision) | `GET /video/ladder/{ladder_id}` | [pipeline write-up](docs/exercise7_pipeline.md), [issue #1](https://github.com/nilmoreeno/VideCodingLabs_4/issues/1), [PR #2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2) (reviewed by Sourcery, squash-merged), [follow-up #3](https://github.com/nilmoreeno/VideCodingLabs_4/issues/3), [PROMPTS.md, Ex 7](PROMPTS.md), [log](docs/agent_logs/ex07_pipeline_claudecode_log.md) | ✅ Done |
| 8 | Refactor with AI (cloc, coverage, radon before/after) | – (no API change) | [refactor + metrics table](docs/exercise8_refactor.md), [evidence before/after](docs/evidence_ex08/), baseline tag `ex8-before`, [PR #4](https://github.com/nilmoreeno/VideCodingLabs_4/pull/4) (Sourcery-reviewed, squash-merged), [PROMPTS.md, Ex 8](PROMPTS.md), [log](docs/agent_logs/ex08_refactor_claudecode_log.md) | ✅ Done |
| 9 | AI evaluation (iterations, bugs, false claims, wins) | – (no API change) | [AI_EVALUATION.md](AI_EVALUATION.md) (cases from [incidents](docs/agent_incidents.md), git log, [PR #2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2) review), [PROMPTS.md, Ex 9](PROMPTS.md) | ✅ Done |
| 10 | Final demo + reflection | – | [final video demo (Google Drive)](https://drive.google.com/file/d/1hQenNNcTXApCnQ3tafWov9vTaoBBFWOR/view), [reflection](docs/exercise10_reflection.md) | 🟡 Video done, reflection pending |
| Bonus |  |  |  | ⬜ Todo |