# Agent Setup Changes – S2 to P2 Transition

This document records the changes made to the agent setup (AI_CONTEXT.md, custom commands, etc.) as part of Exercise 1 (improved setup). Each row shows the **before** state (S2) vs **after** state (P2 Ex 1), and the **S2 problem or P2 need** that motivated the change.

| # | Area | Before (S2) | After (P2 Ex 1) | S2 Problem / P2 Need |
|---|------|-------------|-----------------|----------------------|
| 1 | **AI_CONTEXT.md** – Encoder/Filter Availability | No record of which encoders/filters are available in the worker image | Added §3.1 table: `libvpx` ✅, `libvpx-vp9` ✅, `libx265` ✅, `libaom-av1` ✅, `libsvtav1` ✅, **`libvmaf` ❌ (open issue)** | S2: Exercises 2–3 may need AV1/VMAF; agents assumed availability and wasted time on missing features. P2: Explicit upfront check prevents blocked tasks. |
| 2 | **AI_CONTEXT.md** – Rule 1: Test Effect | Tests only checked codec/size (e.g., "output is h264 1280x720") | **Tests check the effect, not just codec/size. Visual outputs are looked at by a human, and a frame or GIF goes in `docs/screenshots/`.** | S2: Motion-vectors test initially passed by checking codec/size only; the filter silently drew nothing without `-flags2 +export_mvs`. Real test added PSNR comparison. |
| 3 | **AI_CONTEXT.md** – Rule 2: Rebuild After Pull | No explicit rule; agents sometimes tested against stale images | **After `git pull`, always `docker compose up --build -d` before testing.** | S2: Agent tested against old worker image after a Dockerfile change; tests passed locally but failed in CI. |
| 4 | **AI_CONTEXT.md** – Rule 3: File Change Accountability | Agents claimed fixes without showing diffs; sometimes modified unrelated files | **At the end of every task, list every file changed, including anything outside the task; never claim a fix that isn't in the diff.** | S2: Agent "fixed" a test by silently changing the test assertion instead of the code; only caught in review. |
| 5 | **AI_CONTEXT.md** – Rule 4: Incident Log | No structured log of agent mistakes; P2 Ex 9 (AI_EVALUATION.md) had no data | **After every exercise, append to `docs/agent_incidents.md`: iterations needed, bugs the agent introduced, wrong claims or moments it got lost, with commit hashes.** | P2 need: Ex 9 requires quantitative evaluation of agent performance; without structured incident logs, the evaluation is subjective. |
| 6 | **AI_CONTEXT.md** – Rule 5: Human-Only Parts | No explicit rule; agents sometimes wrote the Ex 3 AV1 analysis or Ex 10 reflection | **Human-only parts, never written by the AI, only left as placeholders: the Exercise 3 analysis (when is AV1 worth it?) and the Exercise 10 one-page reflection.** | P2 requirement: These are graded as human-written reflections; if the agent writes them, it's academic dishonesty. |
| 7 | **AI_CONTEXT.md** – Rule 6: Evidence in docs/ | Evidence scattered; some exercises had none | **Every exercise saves evidence in `docs/` (half of each exercise's grade is evidence).** | P2 grading rubric: 50% of each exercise grade is evidence (screenshots, logs, measurements). |
| 8 | **AI_CONTEXT.md** – Rule 7: Long Encodes | Agents ran full 20 s BBB AV1 encodes during development, blocking the API for minutes | **Long encodes (AV1, ladders): develop on short clips with fast presets; the full 20 s BBB only for final measurements. Long jobs must not block the API.** | S2: AV1 encode of 20 s BBB took 8+ minutes on 2 CPUs; API timed out; agent couldn't iterate. |
| 9 | **AI_CONTEXT.md** – Rule 8: Agent Log Naming | Logs named inconsistently: `ex01_log.txt`, `exercise_2_log.md`, etc. | **Agent-log names: `docs/agent_logs/exNN_<name>_<agent>_log.md`.** | P2: Standardized naming enables automated collection for Ex 9 evaluation. |
| 10 | **AI_CONTEXT.md** – Rule 9: Windows curl | Examples used `curl` (Unix); Windows users got errors | **Windows: `curl.exe` in all examples.** | S2: Windows users had to mentally translate `curl -X POST` to `curl.exe -X POST`; some flags differ. |
| 11 | **AI_CONTEXT.md** – Rule 10: Log Handling | Only `PROMPTS.md` mentioned; raw logs not saved or linked | **Log handling: keep `PROMPTS.md` for the structured summary (prompts, log link, verification, manual fixes), and save one clean raw session log per exercise/task in `docs/agent_logs/exNN_<name>_<agent>_log.md` (no need to save minor retries/typos separately). Before finishing the task, remind me to save/export the session log (and if a log file is passed or available in the workspace/export path, validate its naming and link it in `PROMPTS.md`).** | P2: Ex 9 needs raw logs for evaluation; `PROMPTS.md` alone is too structured. Separation of concerns: `PROMPTS.md` = summary for humans; `agent_logs/` = raw data for Ex 9 scripts. |
| 12 | **Custom Commands** | None | Added `new-exercise` and `handin-check` in `.opencode/command/` | P2: Repetitive exercise setup/checklist was error-prone; commands codify the routine and serve as living documentation. |
| 13 | **docs/ai_context_s2.md** | Didn't exist | Created as a copy of the original AI_CONTEXT.md before P2 changes | P2: Before/after diff visible for Ex 1 evidence and Ex 9 evaluation. |
| 14 | **docs/agent_incidents.md** | Didn't exist | Will be created/updated after each exercise (Rule 4) | P2: Feeds Ex 9 AI_EVALUATION.md; must exist from Ex 1 onward. |
| 15 | **docs/agent_logs/** | Only `ex01_reset_opencode_log.md` | Standardized naming (`exNN_<name>_<agent>_log.md`); one per exercise | P2: Consistent structure for Ex 9 automated analysis. |

## Summary

**Total changes:** 15 tracked items across AI_CONTEXT.md (10 new rules + encoder table), custom commands (2), and new documentation files (3).

**Biggest S2 pain points addressed:**
1. **Missing capability detection** (VMAF) → upfront check prevents wasted work
2. **Shallow testing** (codec/size only) → effect-based testing catches silent failures
3. **No agent accountability** → incident log + file change listing enables Ex 9 evaluation
4. **No evidence culture** → explicit evidence rule aligns with 50% grading weight
5. **Long encode blocking** → fast-preset dev workflow keeps iteration cycle short