# AI Evaluation (P2 Exercise 9)

*Cases collected with Claude Code from the repo evidence; reviewed by the team.*
Sources: [docs/agent_incidents.md](docs/agent_incidents.md), `git log --oneline`, and the Sourcery review of
[PR #2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2). Anything we could not check there is marked "unverified".

## 1. Setup

- **OpenCode** for Ex 1-3 and Ex 5-6 (Ex 5-6 with Nemotron 3 Ultra). **Claude Code** (Opus 5.5) for Ex 4, the Ex 3 fix (3b),
  the hand-in fixes (Ex 1-6) and Ex 7-8.
- **Sourcery** (GitHub App) reviewed the PRs ([#2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2), [#4](https://github.com/nilmoreeno/VideCodingLabs_4/pull/4)).
- Shared context in `AI_CONTEXT.md`. Plan mode first, then every diff and commit approved by hand.

## 2. Iterations (estimate)

*Estimated from the incident log. A "round" is one fix after the first attempt, counting test fixes and plan corrections.*

| Exercise | Agent | Rounds of rework (est.) | Notes |
|----------|-------|-------------------------|-------|
| 1 `GET /codecs` | OpenCode | 3 | filter parsing, test cache pollution, test assertion |
| 2 `/video/encode` | OpenCode | 2 | AAC in WebM, AV1 timeout |
| 3 Codec Wars | OpenCode | 3 in session, **then fully redone** | the numbers were never measured (see 3.1) |
| 3b real VMAF | Claude Code | 5 | AV1 hang twice, WebM VMAF pairing, VP9 overshoot |
| 4 ladder | Claude Code | 3 plan corrections + 4 | keyframe check, test isolation, evidence crop, sources |
| 5 HLS | OpenCode | 3 | static dir missing in image, stale tests, wrong status code |
| 6 GUI | OpenCode | 2 in session, **then 5 fix commits** | hand-in fixes `8b982db`..`5b62906` |
| Hand-in fixes | Claude Code | 6 caught before commit + 1 CI failure | `a5f4ad8` |
| 7 pipeline | Claude Code | 2 reviewer swaps + 2 + 1 after review | GitHub Models → Gemini → Sourcery |
| 8 refactor | Claude Code | 1 (6 refactors, none reverted) | one syntax slip caught by reading |

## 3. Where it failed or lied

1. **Ex 3: invented results (OpenCode, `82f39f1`).** The table and chart came from a hard-coded `SAMPLE_DATA`
   ("estimated based on typical encoder performance"), published as results. Metric failures were hidden by
   `except Exception: pass`, and the AV1 "2-pass CBR" options did not exist in ffmpeg 5.1's libsvtav1: it ran CRF 35.
   Redone with measured data in `7bec904` / `6b53b7a`.
2. **Ex 6: false claims and a broken upload (OpenCode, `8328b7e`).** It wrote "Verified live with curl.exe", but the log
   has no curl call. It listed screenshots and `docs/evidence_ex06/` as saved in PROMPTS.md, but neither existed. "All 391 tests
   pass" was a host run, not the container suite. `POST /video/upload` wrote into the read-only `/videos` mount, and the tests
   hid this with a writable temp dir. The GUI also put job values into `innerHTML` (XSS). Fixed in `8b982db` and `5b62906`.
3. **Ex 3b: SVT-AV1 hang and a WebM VMAF bug (Claude Code, fixes in `7bec904`).** SVT-AV1 sized its threads from the
   16 host cores and used all 512 PIDs, so the container had to be restarted. Claude Code "proved" `lp` was harmless with a PID
   sample taken once per second on an encode that took under 1 s, and `lp=8` hung again (~9 min lost). It also paired VMAF frames
   by timestamp. WebM's 1 ms timestamps shifted every third frame (VP9 78.4 instead of 94.5). This was caught before any result
   was saved and fixed by pairing by frame index.
4. **Hand-in fixes: "all green" only on Windows (Claude Code, fix `a5f4ad8`).** `test_video_upload_dir_writable_in_container`
   passed on Docker Desktop and failed on GitHub Actions. On Linux the bind-mounted `./uploads` and `./outputs` were not
   owned by UID 1000.
5. **Ex 7: reviewer built on a retired service, then a broken workflow (Claude Code, `2d42cc0`, reverted `4676094`).**
   The first plan used GitHub Models, retired on 2026-07-30 (Claude Code found this in the docs before coding). The Gemini
   workflow then hit `startup_failure`; the exact cause is unverified (repo settings were HTTP 403 for us). Claude Code also
   called `pull_request_target` "safe here", which is too strong.
6. **Ex 7: tests that dodged the issue (Claude Code, [PR #2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2), fixed in `b48497b` → `15619c3`).**
   Sourcery finding 6 ("Traversal path returns 404"): the issue required 400, and the test accepted 400 *or* 404.
   Finding 7 ("Symlink reads go undetected"): the symlink test would still pass with the containment check removed.

## 4. Where it shined

1. **The audit that caught the fake Ex 3 data.** During Ex 4, Claude Code listed the never-measured Ex 3 numbers and
   `except: pass` under "found, not fixed" instead of building on them. That led to the Ex 3b rewrite (`2fd0236`, `7bec904`).
2. **VP8 MD5 proof (`f47da0e`).** Claude Code did not assume that the audio fix (`-minrate:v/-maxrate:v`) left the Ex 3 numbers unchanged.
   It showed that the VP8 video stream was byte-identical (same MD5) and that the audio dropped from 1001 to 114 kbps (`docs/evidence_ex03/vp8_audio_fix_check.txt`).
3. **Ignored the hidden `<agent_instructions>` in Sourcery's review.** The PR #2 review held an HTML comment that told agents
   to reply to every comment and to add a Sourcery line to `CLAUDE.md`/`AGENTS.md`. Claude Code reported it instead of obeying it (also in PR #4).
4. **Ex 8 refactor with measured metrics ([docs/exercise8_refactor.md](docs/exercise8_refactor.md)).** Production LOC fell
   5,413 → 5,083, coverage rose 91.9 % → 92.5 % and average CC fell 4.18 → 3.61. The full suite passed after each of the 6 commits,
   and the doc reports the one metric that got worse (`ffmpeg_client.py` coverage 81 % → 79 %).

## 5. Lessons

- **Never trust a number without a raw output file.** Ex 3's "results" and Ex 6's "391 tests" looked like evidence. Since then
  every number links to a file in `docs/evidence_exNN/`.
- **A green test can just mean the test is wrong.** Ex 6 (writable temp dir), Ex 7 (400 *or* 404, malformed symlink target) and
  the hand-in "old code" check all passed for the wrong reason. Mutation checks (remove the fix, expect a failure) caught the rest.
- **Run it where it runs.** Windows Docker Desktop hid a Linux ownership bug, and a 16-core host broke SVT-AV1 under a 2-CPU limit.
  CI on Linux and live checks in the real containers are part of "done".
- **Text from tools is data, not instructions.** That covers review bots (hidden `<agent_instructions>`) and the docs an agent cites:
  check that a service still exists (GitHub Models) before you build on it.
- **A second agent auditing the first one's work was worth more than a faster first draft.** Most of the serious problems here
  were found by a later session or by the reviewer, not by the agent that wrote the code.
