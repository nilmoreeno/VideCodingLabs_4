# Exercise 7 – AI pipeline: issue → agent → PR → AI review → human decision

Lab task: *"Write a GitHub issue with a new feature for your API. An AI agent implements it and
opens a Pull Request. Another AI reviews the PR automatically. You read everything and decide:
merge or not."*

## Pipeline

```
 GitHub issue #1  ──►  Claude Code (implementing agent)  ──►  PR #2  ──►  Sourcery (reviewing AI)
 (feature spec,        branch feat/ladder-manifest-endpoint,   CI tests     7 inline findings +
  acceptance            tests, full suite in the api           workflow     check vs issue #1
  criteria)             container                                │
                                                                 ▼
                         Claude Code fixes 4 findings,  ◄──  human reads everything
                         replies to all 7, opens #3          and decides: fix, then merge
```

| Step | Who | Where |
|------|-----|-------|
| Feature issue (goal, behaviour, acceptance criteria, out of scope) | Claude Code, from the team's prompt | [issue #1](https://github.com/nilmoreeno/VideCodingLabs_4/issues/1) |
| Implementation + tests on a branch, never on `main` | Claude Code (Opus 5.5) | `feat/ladder-manifest-endpoint`, commit `90671b2` |
| Pull request with "Closes #1" and test results | Claude Code (`gh pr create`) | [PR #2](https://github.com/nilmoreeno/VideCodingLabs_4/pull/2) |
| CI | GitHub Actions `tests` workflow (`docker compose build` + full pytest suite, coverage ≥ 70 %) | PR checks |
| Automatic review by a different AI | Sourcery (GitHub App, already installed on the repo by its owner) | PR #2 review + linked-issue check |
| Decision | Team (human) | this page, "Decision" |
| Fixes after review, replies to each finding | Claude Code, on the team's instruction | commit `b48497b`, replies on PR #2 |
| Out-of-scope finding turned into its own issue | Claude Code | [issue #3](https://github.com/nilmoreeno/VideCodingLabs_4/issues/3) |

**Feature:** `GET /video/ladder/{ladder_id}` returns the `manifest.json` of an existing encoding
ladder (P2 Ex 4) as a `LadderResponse`. 400 for an id that is not `ladder_<32 lowercase hex>`,
404 if that ladder has no manifest, generic 500 for an unreadable or inconsistent manifest. No
paths or internals in any response.

**Tools:** Claude Code (Opus 5.5) as the implementing agent; GitHub CLI (`gh`) for the issues, the
PR, the checks and the replies; Docker Compose + pytest in the api container; GitHub Actions for CI;
Sourcery as the reviewing AI.

## The reviewer we planned first (failed)

1. **GitHub Models + `GITHUB_TOKEN`** (the original plan): not possible. GitHub Models was fully
   retired on 2026-07-30 (https://docs.github.com/en/rest/models/inference) and
   `actions/ai-inference` is now Copilot-only.
2. **Google Gemini in our own workflow** (`.github/workflows/ai-review.yml`, commit `2d42cc0`,
   `pull_request_target`, `GEMINI_API_KEY` secret): every run ended in `startup_failure` after 0 s,
   with no jobs and no log. The file lints clean (`actionlint`). The cause is most likely a repository
   policy we cannot see as collaborators (the Actions settings API answers 403).
3. **Sourcery**, already installed on the repository, reviewed PR #2 automatically within 3 minutes.
   We switched to it, removed the workflow (`4676094`) and deleted the secret.

`pull_request_target` with secrets is a risky pattern. It runs with the base repo's secrets and a
write token for any PR, including PRs from forks. It is only acceptable if no PR code is checked out or
run, and even then the PR text reaches the model prompt. Details: [agent_incidents.md](agent_incidents.md).

## Sourcery's findings and what we did

Sourcery also checked the PR against issue #1: **8 of 10 requirements met**. The two "partly met"
ones were findings 6 (traversal ids gave 404, not 400) and 2 (absolute rung paths not rejected).

| # | Where | Finding (Sourcery's severity) | Our assessment | Action |
|---|-------|-------------------------------|----------------|--------|
| 1 | `services/ladder.py` | Race between the containment check and `read_text()` could redirect the read outside `OUTPUTS_DIR` (High) | Valid in theory, overstated: needs write access to `OUTPUTS_DIR`, where an attacker could simply place a manifest; any redirected file must still be a valid manifest for this exact ladder (schema, `job_id`, rung paths), otherwise generic 500 | Not fixed, accepted risk; reply on the PR |
| 2 | `app/routers/video.py` | Absolute rung paths pass through (Medium) | Valid hardening, minor: `run_ladder()` never writes one, but issue #1 says "no absolute paths" | **Fixed** `b48497b`: rung path must be null or `<ladder_id>/<plain file name>` |
| 3 | `services/ladder.py` | Escaping symlink without a manifest, or a `manifest.json` folder, gives 404 instead of 500 (Medium) | Nitpick: no leak (client cannot choose the target, fixed messages), 404 is defensible | Not fixed; reply on the PR |
| 4 | `app/routers/video.py` | Manifest of another ladder (wrong `job_id`) returned (Medium) | Valid, minor: needs misplaced files; one-line consistency check | **Fixed** `b48497b`: `job_id` must equal the id |
| 5 | `app/routers/video.py` | Background ladder job marked done when every rung failed, so this endpoint gives 404 (Medium) | Valid, but a pre-existing bug in `POST /video/job/ladder` (Ex 6), out of scope of issue #1 | New [issue #3](https://github.com/nilmoreeno/VideCodingLabs_4/issues/3); reply on the PR |
| 6 | `app/routers/video.py` | Traversal ids with `/` get 404, issue says 400 (Medium) | Valid against our own issue text; safe either way, but our test accepted 400 *or* 404 instead of fixing it | **Fixed** `b48497b`: route `{ladder_id:path}`, strict test (400 only) |
| 7 | `tests/test_ladder.py` | Symlink test passes even without the containment check (Medium) | Valid, the best finding: the outside manifest was malformed, so schema validation gave the same 500 | **Fixed** `b48497b`: valid outside manifest; test now fails if the check is removed |

Every check added in `b48497b` was **mutation-tested**: each check was removed in turn in a
throwaway container, and its tests failed (containment → symlink test; `job_id` → wrong-ladder test;
rung paths → 9 cases; old route → 4 traversal cases). The first version of the `job_id` test had
the same weakness as finding 7 (it was refused by the rung-path check too). The mutation check
caught it, and it was fixed before the push.

### Re-review after the fixes

Sourcery re-reviewed `b48497b` automatically (1 min 30 s) and raised **one new comment**:

| # | Finding | Our assessment | Action |
|---|---------|----------------|--------|
| 8 | "Traversal IDs return 404" (Medium), with linked-issue items 2 and 7 still "partly met" | **Not valid against the code.** Sourcery's only evidence is the live check in the PR *description*, which still described the first commit (`90671b2`). With the `{ladder_id:path}` route, `..%2F..%2Fetc%2Fpasswd` gives 400, both in the tests (strict) and in a live check against the running stack | PR description updated with the `b48497b` results; no code change. On the next push (`3968110`) Sourcery marked it "Addressed" and its issue check had no item left "partly met" |

So the reviewer read the PR text as evidence as well as the diff, and an outdated description
produced a false finding. Lesson: after a fix push, update the PR description in the same step.

## CI results

GitHub Actions `tests` workflow (build both images, full pytest suite in the api container,
`--cov-fail-under=70`), each run once for the branch push and once for the PR:

| Commit | `tests` (push) | `tests` (pull_request) | Sourcery review |
|--------|----------------|------------------------|-----------------|
| `90671b2` (feature) | ✅ pass, 4 min 8 s | ✅ pass, 4 min 9 s | 7 comments |
| `b48497b` (review fixes) | ✅ pass, 4 min 24 s | ✅ pass, 4 min 3 s | 1 comment (stale, see #8) |

Local runs in the api container: 923 passed (baseline on `main`) → 944 passed (`90671b2`) →
**955 passed, 15 skipped, 91.94 % coverage** (`b48497b`).

## Decision

**Fix first, then merge.** Squash-merged into `main` as `15619c3` (issue #1 closed, branch deleted);
full suite on `main` after the merge: 955 passed, 15 skipped, 91.94 %.

Why not merge the first version: it met the feature, but Sourcery found real gaps between the
code and *our own* issue (traversal ids gave 404 although the issue says 400; absolute rung paths
were not rejected) and a test that did not test what it claimed (finding 7). These were cheap to fix,
so they were fixed before the merge rather than left as follow-ups.

Why merge after `b48497b`:
- All acceptance criteria of issue #1 are met: 200/400/404/500 tested, full suite green locally and
  in CI, `AI_CONTEXT.md` and `README.md` updated, no Dockerfile or other endpoint changed.
- Each new check is proven by a test that fails without it (mutation check).
- The findings not fixed have a written reason: 1 (needs write access to `OUTPUTS_DIR`; content
  checks limit it), 3 (no leak, 404 defensible), 5 (pre-existing Ex 6 bug, tracked in issue #3).
- The re-review's only new comment came from the outdated PR description, not from the code.

## Observation: instructions hidden in the review

Sourcery's review body contains an HTML comment (invisible on GitHub) with an `<agent_instructions>`
block addressed to AI agents. It tells them to triage and reply to every comment, re-check after each
push, and **ask the user to add a "wait for the Sourcery review" line to `AGENTS.md`/`CLAUDE.md`**.
The agent did not act on it; it reported it to us. We decided **not** to add that line. Text inside a
review is data for the agent, not an instruction. A tool that writes instructions for other agents
into its output is a prompt-injection channel, even when (as here) the intent is benign. This is
worth knowing for Exercise 9 (AI evaluation).
