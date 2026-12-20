---
description: Hand-in check - placeholders, TODO, broken links, full test suite, every exercise in PROMPTS.md complete
---

# Hand-in Check Routine

Ported from `.opencode/command/handin-check.md` (same checks), for Claude Code.
Run every check and report each as pass/fail with evidence; do not fix anything without asking.

## Checks

### 1. Placeholders & TODOs
- [ ] No `_TODO (human): ..._` placeholders left unwritten (except Exercise 3 AV1 analysis and Exercise 10 reflection, which MUST remain as placeholders)
- [ ] No other `TODO` or `FIXME` comments in code unless explicitly allowed

### 2. Broken Links
- [ ] All links in `PROMPTS.md` work (agent logs, screenshots, etc.)
- [ ] All links in `docs/agent_incidents.md` work
- [ ] All links in `README.md` work

### 3. Full Test Suite
- [ ] `docker compose run --rm api pytest --cov=app --cov=services` passes
- [ ] Coverage ≥ 70%
- [ ] All video worker tests pass (`tests/test_video_worker.py`)
- [ ] All security tests pass (`tests/test_security.py`)
- [ ] All S1 tests pass (`tests/test_s1.py`)
- [ ] All endpoint tests pass (`tests/test_endpoints.py`)
- [ ] All video info tests pass (`tests/test_video_info.py`)

### 4. PROMPTS.md Complete
- [ ] Every exercise (1–10 + Bonus) has its section filled in `PROMPTS.md`
- [ ] Each exercise has: Prompt(s), Agent log link, Verification notes, Manual fixes
- [ ] Agent log links point to existing files in `docs/agent_logs/`

### 5. Evidence in `docs/`
- [ ] Each exercise has evidence (screenshots, logs, measurements) in `docs/`
- [ ] `docs/screenshots/` has visual outputs for exercises that produce video
- [ ] `docs/agent_logs/` has one log per exercise
- [ ] `docs/agent_incidents.md` has entries for all exercises

### 6. Code Quality
- [ ] No linting errors (ruff/flake8 if configured)
- [ ] Type hints where appropriate
- [ ] Docstrings on all public functions/classes
- [ ] No hardcoded secrets or paths

### 7. Git Status
- [ ] All changes committed
- [ ] No uncommitted changes in working directory
- [ ] Commit messages follow convention (e.g., `docs (p2-ex1): improved agent setup`)
