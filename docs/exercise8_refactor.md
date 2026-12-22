# Exercise 8 – Refactor with AI

Lab task: *"Use AI to reduce and improve your code. Measure before and after: lines of code (cloc),
test coverage, complexity (radon). Deliver: git diff --stat + the metrics table."*

Agent: Claude Code (Opus 5.5), 2026-12-22. Baseline: tag [`ex8-before`](https://github.com/nilmoreeno/VideCodingLabs_4/tree/ex8-before)
(`436924e`). Branch `refactor/ex8`, one commit per refactor, full test suite after each one.

**Rules:** no behaviour or API changes, no changes to test assertions, no Dockerfile changes, and nothing
that could change the encodes used for the Ex 3/4 results.

## What was refactored and why

| # | Commit | Refactor | Why |
|---|--------|----------|-----|
| R1 | `5c2409e` | Worker: `_segment()`, `_video_io()`, `_source_video()`, `X264_VERYFAST_CRF23`, `_mp4_output()` | The start/duration, `.mp4` output, source-video and x264/MP4 argument blocks were copied into 11 handlers. The ffmpeg commands are byte-identical, the error messages unchanged. |
| R2 | `5e8ff31` | Worker: `_run_probe()`, `_frame_stats()`, `_digit_int()` | The "run ffprobe, parse JSON, check layout, log, send error" block was in 5 handlers. The I/P/B frame loop was copied between `/video/gop` and `/video/gop-encode`. |
| R3 | `c383726` | Worker: `POST_ROUTES` table in `do_POST` | Replaces a 19-branch `if/elif` chain (rank D 21). `/health` and the 404 for unknown paths (incl. the removed `/run`) are unchanged. |
| R4 | `451b4c0` | Client: `_post_for_output()`, `_post_probe()` | One request/check/cleanup block was repeated in 6 output methods and 3 probe methods. `encode_video` is untouched (Ex 3/4 path). |
| R5 | `9ba805d` | Router: `_parse_gop_combinations()`, `_file_response()` | `video_gop_compare` (C 17) mixed JSON checks with the encode loop and deleted files in a `finally` with a `'output_path' in locals()` check. 6 routes repeated the same `FileResponse` + background-delete block. |
| R6 | `ba75f09` | Removed `ColorTranslator.resize` and `dwt.ffmpeg_metric` (S1) | Dead code: ffmpeg with `shell=True`, unused by the API and tests, documented as "must not be used". The API no longer has any `subprocess` call. |

## Metrics (before = `ex8-before`, after = `ba75f09`)

Same commands, same tool versions (cloc 2.12 in `aldanial/cloc`, radon 6.0.1 in `python:3.11-slim`,
pytest + pytest-cov in the api container). Raw outputs: [before/](evidence_ex08/before/), [after/](evidence_ex08/after/).

| Metric | Before | After | Delta |
|--------|-------:|------:|------:|
| Production LOC (cloc code: app/, services/, ffmpeg_worker.py, static/) | 5,413 | 5,083 | **−330 (−6.1 %)** |
| – of which Python | 4,168 | 3,838 | −330 (−7.9 %) |
| – `ffmpeg_worker.py` / `ffmpeg_client.py` / `routers/video.py` | 1,449 / 691 / 805 | 1,321 / 534 / 778 | −128 / −157 / −27 |
| Python SLOC (radon raw) | 4,194 | 3,862 | −332 |
| Test LOC (cloc code, tests/) | 5,304 | 5,304 | 0 (no test changed) |
| Tests | 955 passed, 15 skipped | 955 passed, 15 skipped | = |
| Coverage, app + services (CI's `--cov`) | 91.9 % | 92.5 % | +0.6 pt |
| Coverage, `ffmpeg_worker.py` | 92.2 % | 92.4 % | +0.2 pt |
| Average cyclomatic complexity (radon cc -a) | A (4.18), 266 blocks | A (3.61), 275 blocks | −0.57 |
| Blocks rank C or worse | 19 (1 E, 3 D, 15 C) | 11 (1 E, 1 D, 9 C) | **−8** |
| Worst block | `_handle_video_encode` E (33) | `_handle_video_encode` E (33) | = (not attempted, see below) |
| Average maintainability index (radon mi, 24 files) | 72.58 | 74.24 | +1.66 |
| MI `ffmpeg_client.py` / `routers/video.py` / `ffmpeg_worker.py` | B 10.92 / A 29.23 / C 0.00 | A 22.46 / A 29.86 / C 0.00 | +11.54 / +0.63 / = |

Blocks that left rank C+: `_handle_video_gop_encode` (D 24), `do_POST` (D 21), `_handle_video_audio_tracks` (C 19),
`video_gop_compare` (C 17), `_handle_video_gop` (C 15), `_handle_video_tracks` (C 13), `_handle_video_bbb_container` (C 13),
`_handle_video_chroma` (C 12), `chroma_video` (C 11), `gop_encode_video` (C 11).

## git diff --stat

Code (the six refactor commits, `git diff --stat ex8-before..ba75f09 -- . ':!docs'`):

```
 AI_CONTEXT.md             |   5 +-
 app/routers/video.py      | 113 +++++-----
 ffmpeg_worker.py          | 526 +++++++++++++++++++---------------------------
 services/__init__.py      |   7 +-
 services/color.py         |  20 +-
 services/dwt.py           |  27 +--
 services/ffmpeg_client.py | 301 ++++++++------------------
 7 files changed, 362 insertions(+), 637 deletions(-)
```

The rest of `git diff --stat ex8-before..HEAD` only adds documentation: this file, `docs/evidence_ex08/`,
`PROMPTS.md`, `README.md` and `docs/agent_incidents.md`. The full output (at the PR's last commit `9259db7`) is in
[after/git_diff_stat.txt](evidence_ex08/after/git_diff_stat.txt).

## Verification

- Full suite in the api container after **each** refactor: 955 passed, 15 skipped (same as the baseline).
- Real-ffmpeg tests (the 15 that skip in the api image) in the ffmpeg image, with the api image's
  site-packages on `PYTHONPATH`: `test_video_worker.py`, `test_ladder.py`, `test_security.py`:
  493 passed, 0 skipped ([realffmpeg_tests.txt](evidence_ex08/after/realffmpeg_tests.txt)).
- Live smoke check on the rebuilt stack ([smoke_live.txt](evidence_ex08/after/smoke_live.txt)):
  `POST /video/ladder` (4 rungs, h264, 2 s) 200; `POST /video/hls-package` 200 (master + 4 playlists);
  `GET /video/ladder/{id}` 200; `GET /gui` and `/static/player.html` 200; plus
  `POST /video/motion-vectors`, `POST /video/gop-compare` and `GET /video/audio-tracks` 200. No `video_*`
  files were left in `/data` afterwards.

## Honest notes: what got worse, what was not attempted

- **Not attempted: `_handle_video_encode` (E 33), the worst block.** It builds the commands behind the
  Ex 3 codec comparison and the Ex 4 ladder: codec table, 2-pass logic, thread budget, GOP, container,
  output dir. Splitting it would have to be proven byte-identical for every codec × bitrate × ladder
  combination, and a slip would silently invalidate the measured Ex 3/4 results. That is the opposite of
  the "best ratio of improvement to risk" asked for. For the same reason these were left as they are:
  `_handle_video_vmaf` (C 15), `_handle_video_hls_package` (D 24), `services/ladder.py`, the client's
  `encode_video`/`vmaf`, and `_detect_codecs` (C 19). `static/` (HTML/JS) was not touched.
- **`ffmpeg_worker.py` MI is still 0.00 (C).** radon's MI depends mostly on file size (Halstead volume
  and SLOC). A 1,300-line module scores 0 whatever its structure. Only splitting the file would change
  this, which was out of scope.
- **Two new rank-C blocks:** `_post_for_output` (C 13) replaces six methods of rank C/B. The 12 points
  of `_parse_gop_combinations` (C 12) are what moved out of `video_gop_compare` (C 17). The count of
  C+ blocks still went from 19 to 11.
- **Coverage of `ffmpeg_client.py` went down from 81 % to 79 %**, although no test changed. Lines that
  were covered and duplicated were removed, while the untested lines in untouched methods (`vmaf`,
  `get_codecs`, `battle`) stayed. The total coverage went up.
- **275 blocks instead of 266**: more, smaller functions. The average CC drops partly for that reason.
- **Three edge cases now behave slightly differently** (no API response changed):
  - If the worker answered with JSON that is not an object (it never does), 5 client methods used to
    raise `AttributeError`. Now they raise `RuntimeError`, like `gop_encode_video` already did. The
    router answers 502 with the same generic message either way.
  - `video_gop_compare` now ignores only `OSError` when deleting an analysed file, instead of any `Exception`.
  - R1 also used `_video_io()` for the input check of `/video/bbb-container`. The plan didn't list it,
    but the check was an exact copy with the same messages. Its encode steps were not touched.
- The bool-as-int quirk in the gop-compare checks (`true` passes as `g=1`) was kept on purpose, so
  behaviour does not change.

## AI review (Sourcery) and merge

[PR #4](https://github.com/nilmoreeno/VideCodingLabs_4/pull/4): CI `tests` passed (both runs), squash-merged as
`87bb619`. Sourcery reviewed before the merge. As agreed, its findings are summarised here but not applied:

- 🟡 Medium, `app/routers/video.py` (R5): `video_gop_compare` now ignores only `OSError` when deleting an analysed
  file; any other exception from `unlink` would fail the request, where the old code swallowed it. This is the
  edge case already listed above. `Path.unlink` raises `OSError` subclasses, so in practice there is no difference.
- ⚪ Low, `services/color.py` / `services/dwt.py` (R6): `docs/ai_context_s2.md` still describes the removed
  helpers as legacy code. That file is a frozen copy of the S2 context (Ex 1 deliverable); `AI_CONTEXT.md` was updated.
- Security summary: Sourcery reports the `shell=True` command injection in `ColorTranslator.resize` as **fixed**
  by R6.
- As in Ex 7, the review body has a hidden `<agent_instructions>` comment telling AI agents to reply to every
  comment and push fixes. The agent did not follow it: text in a review is data, and the team decided not to
  apply the findings in this exercise.
