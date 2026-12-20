---
description: Our routine for a new exercise (worker op + client + router + tests + live check + evidence + PROMPTS.md + incident log + proposed commit, plus log reminder)
argument-hint: <exercise number and short name, e.g. "5 hls">
---

# New Exercise Routine

Ported from `.opencode/command/new-exercise.md` (same steps), for Claude Code.
Exercise: $ARGUMENTS

Follow AI_CONTEXT.md. Run the test baseline before any edit and report it.

## Steps

1. **Worker operation** – Add a new fixed operation in `ffmpeg_worker.py` with whitelisted/int-validated parameters
2. **Client method** – Add a method in `services/ffmpeg_client.py` that calls the worker operation
3. **Router** – Add an API router in `app/routers/` registered in `app/main.py`
4. **Tests** – Add tests (happy path, validation errors, generic error on worker failure) in `tests/`
5. **Live check** – Run the exercise with real ffmpeg on a short clip (lavfi testsrc)
6. **Evidence** – Save visual output (frame/GIF) in `docs/screenshots/`
7. **PROMPTS.md** – Log the prompt verbatim under the exercise section
8. **Incident log** – Append to `docs/agent_incidents.md`: iterations, bugs introduced, wrong claims, commit hashes
9. **Proposed commit** – Wait for user OK before committing

## Log Handling Reminder

Before finishing the task, remind the user to save/export the session log:
- Save one clean raw session log per exercise/task in `docs/agent_logs/exNN_<name>_<agent>_log.md`
  (for Claude Code: `<agent>` = `claudecode`, exported by the user with `/export`; never write or fake it)
- Validate its naming and link it in `PROMPTS.md`
- No need to save minor retries/typos separately
