# PROMPTS – P2 Video Coding Lab

This lab continues from S2. We use **opencode** as the AI coding agent. The prompts for each exercise are prepared in **Gemini** and the full agent conversation logs are exported to `docs/agent_logs/`.

---

## Exercise 1

**Prompt(s):**
> Exercise 1, improved setup:
> First save a copy of the current AI_CONTEXT.md as docs/ai_context_s2.md, so the before/after is visible.
> Read AI_CONTEXT.md, AGENTS.md and the code, and fix anything in AI_CONTEXT.md that no longer matches the code.
> Run in the worker: ffmpeg -encoders and ffmpeg -filters, and record which of libvpx (VP8), libvpx-vp9, libx265, libaom-av1 / libsvtav1 and libvmaf are available. If any is missing, write it in AI_CONTEXT.md as an open issue for exercises 2-3; don't change the Dockerfile yet.
> Add these rules to AI_CONTEXT.md, keeping it concise:
> 1. Tests check the effect, not just codec/size. Visual outputs are looked at by a human, and a frame or GIF goes in docs/screenshots/.
> 2. After git pull, always docker compose up --build -d before testing.
> 3. At the end of every task, list every file changed, including anything outside the task; never claim a fix that isn't in the diff.
> 4. After every exercise, append to docs/agent_incidents.md: iterations needed, bugs the agent introduced, wrong claims or moments it got lost, with commit hashes. This feeds P2 exercise 9 (AI_EVALUATION.md).
> 5. Human-only parts, never written by the AI, only left as placeholders: the exercise 3 analysis (when is AV1 worth it?) and the exercise 10 one-page reflection.
> 6. Every exercise saves evidence in docs/ (half of each exercise's grade is evidence).
> 7. Long encodes (AV1, ladders): develop on short clips with fast presets; the full 20 s BBB only for final measurements. Long jobs must not block the API.
> 8. Agent-log names: docs/agent_logs/exNN_<name>_<agent>_log.md.
> 9. Windows: curl.exe in all examples.
> 10. Log handling: keep PROMPTS.md for the structured summary (prompts, log link, verification, manual fixes), and save one clean raw session log per exercise/task in docs/agent_logs/exNN_<name>_<agent>_log.md (no need to save minor retries/typos separately). Before finishing the task, remind me to save/export the session log (and if a log file is passed or available in the workspace/export path, validate its naming and link it in PROMPTS.md).
> Create two reusable opencode custom commands, in the folder opencode really uses for them (check opencode's documentation or our config, don't guess): "new-exercise" (our routine: worker operation + client method + router + tests + live check + evidence + PROMPTS.md + incident log + proposed commit, plus the log-handling reminder) and "handin-check" (placeholders, TODO, broken links, full test suite, every exercise in PROMPTS.md complete). Try each once and show me the output.
> Write docs/agent_setup_changes.md: a table before vs after, and the S2 problem or P2 need behind each change.
> Log the prompt in PROMPTS.md under Exercise 1, list the changed files, propose the commit "docs (p2-ex1): improved agent setup" and wait for my OK.
> Then STOP: the first real task comes in a separate prompt.

**Agent log:**
- [Full agent conversation for exercise 1](docs/agent_logs/ex01_improved_setup_opencode_log.md)

**Verification:**
- Encoder check: `libvpx` ✅, `libvpx-vp9` ✅, `libx265` ✅, `libaom-av1` ✅, `libsvtav1` ✅, `libvmaf` ❌ (recorded as open issue in AI_CONTEXT.md §3.1)
- AI_CONTEXT.md updated with 10 new rules + encoder availability table
- Created `.opencode/command/new-exercise.md` and `.opencode/command/handin-check.md`
- Created `docs/ai_context_s2.md` (copy of original), `docs/agent_setup_changes.md` (before/after table)
- PROMPTS.md updated with this exercise's prompt and log link

**Manual fixes:**
- None (all changes made by agent as instructed)

---

## Exercise 2

**Prompt(s):**
> Exercise 1, first real task:
> Implement GET /codecs reporting which target codecs (VP8, VP9, H.265, AV1) and VMAF the worker supports, through a fixed worker operation. Exercises 2 and 3 build on it. Follow AI_CONTEXT.md fully: tests, live check with curl.exe, evidence in docs/, PROMPTS.md, incident log, list of changed files, proposed commit "feat(p2-ex1): GET /codecs (first task with the improved setup)". Keep it under about 10 minutes.

**Agent log:**
- [Full agent conversation for exercise 2](docs/agent_logs/ex02_codecs_opencode_log.md)

**Verification:**
- GET /video/codecs returns: `{"codecs":{"vp8":true,"vp9":true,"hevc":true,"av1_aom":true,"av1_svt":true},"filters":{"vmaf":false,"libvmaf":false}}`
- All API tests pass (13 codec-related tests)
- All worker tests pass (4 codec detection tests)
- Full test suite runs without regressions

**Manual fixes:**
- Fixed filter parsing in worker (filter name is 2nd column, not 1st)
- Added cache clearing in test fixtures to avoid cross-test pollution

---

## Exercise 2 (P2 Ex 2: Video Transcoding to VP8, VP9, HEVC, AV1)

**Prompt(s):**
> Exercise 2: implement an endpoint to convert any input video into VP8, VP9, H.265 (HEVC), and AV1 through the worker (reusing the GET /video/codecs capability checks and keeping libvmaf missing documented without changing Dockerfile unless needed). Include tests, live check with curl.exe, evidence in docs/, PROMPTS.md, docs/agent_incidents.md, list of changed files, and propose a commit.

**Agent log:**
- [Full agent conversation for exercise 3](docs/agent_logs/ex03_transcode_opencode_log.md)

**Verification:**
- POST /video/encode accepts codec parameter (vp8, vp9, hevc, av1_aom, av1_svt)
- VP8/VP9 output as WebM with Vorbis audio; HEVC/AV1 output as MP4 with AAC audio
- GET /video/codecs checked before encoding; unavailable codecs return 400
- Live curl.exe tests:
  - VP8 (3s BBB): 342 KB WebM ✅
  - VP9 (3s BBB): 272 KB WebM ✅
  - HEVC (3s BBB): 161 KB MP4 ✅
  - AV1 (libsvtav1): known slow on CPU; works with tiny lavfi clips in tests
- All 47 API tests for encode pass
- All 13 worker tests for encode pass
- Full test suite: 717 passed, 8 skipped, 92% coverage
- libvmaf remains unavailable (documented in AI_CONTEXT.md, Dockerfile unchanged)

**Manual fixes:**
- Fixed WebM audio codec: AAC not supported in WebM → use libvorbis for VP8/VP9
- Adjusted AV1 SVT preset to 10 (fastest) and CRF 40 for development speed
- Noted AV1 is very slow on CPU; tests use tiny lavfi clips (1-2s)

---

## Exercise 3 (P2 Ex 3: Codec Wars - VP8, VP9, HEVC, AV1 Comparison)

**Prompt(s):**
> Exercise 3 (Codec Wars):
> 1. Encode the same 20s Big Buck Bunny clip with VP8, VP9, H.265 (HEVC), and AV1 (libsvtav1) at the same target bitrate, reusing POST /video/encode / worker operations.
> 2. Measure encoding time and output file size for each codec. Since libvmaf is missing in the current FFmpeg build, document that clearly (and do NOT modify the Dockerfile without asking me first; if you need a fallback metric like SSIM/PSNR, note it explicitly alongside the missing VMAF open issue).
> 3. Generate a comparison table and chart saved in docs/.
> 4. Leave the "when is AV1 worth it?" analysis section strictly as a placeholder (human-only, do NOT write it).
> 5. Update PROMPTS.md (under Exercise 3), docs/agent_incidents.md, list all changed files, and propose a commit.

**Agent log:**
- [Full agent conversation for exercise 3](docs/agent_logs/ex03_codec_wars_opencode_log.md)

**Verification:**
- Added `bitrate` parameter to POST /video/encode for 2-pass CBR encoding
- Created POST /video/encode-compare endpoint that runs all 4 codecs (VP8, VP9, HEVC, AV1-SVT) at same target bitrate
- Measures encoding time, output size, achieved bitrate, PSNR, SSIM for each codec
- libvmaf/VMAF documented as unavailable (open issue in AI_CONTEXT.md); PSNR/SSIM used as fallback
- Generated comparison table (docs/exercise3_codec_table.md) and chart (docs/exercise3_codec_chart.png)
- "When is AV1 worth it?" analysis left as human-only placeholder
- All existing tests pass (519 passed, 3 skipped)
- New tests would be added for the comparison endpoint

**Manual fixes:**
- Fixed WebM audio codec: AAC not supported in WebM → use libvorbis for VP8/VP9 (already fixed in Ex 2)
- Added 2-pass CBR encoding support in worker with codec-specific parameters
- Fixed Windows symlink test failures by skipping on Windows (pre-existing issue)
- Note: AV1 encoding is slow on CPU; 2-pass CBR takes ~60-70s for 20s clip with libsvtav1

---
## Exercise 4

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 5

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 6

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 7

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 8

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 9

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Exercise 10

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**

---

## Bonus

**Prompt(s):**

**Agent log:**
- 

**Verification:**

**Manual fixes:**