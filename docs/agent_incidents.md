# Agent Incidents Log

## Exercise 2 (P2 Ex 1): GET /codecs

**Date:** 2026-12-19
**Commit:** (pending)

### Iterations needed:
1. Initial implementation of worker operation, client method, router, and tests
2. Fixed filter parsing bug - filter name is in 2nd column of `ffmpeg -filters` output, not 1st
3. Fixed test fixture cache pollution - module-level `_codecs_cache` persisted across tests
4. Fixed test assertions for command format (command includes `-hide_banner` as first arg)
5. Rebuilt Docker images multiple times to pick up code changes

### Bugs introduced by agent:
1. **Filter parsing bug**: Initially parsed `parts[0]` (flags like "...") instead of `parts[1]` (actual filter name like "vmaf"). This caused VMAF detection to always return false.
2. **Test cache pollution**: The worker's module-level `_codecs_cache` global persisted across tests, causing later tests to use cached results from earlier tests instead of fresh detection with mocked ffmpeg output.
3. **Test command assertion bug**: Expected `-encoders` at index 1 but actual command is `["ffmpeg", "-hide_banner", "-encoders"]` so it's at index 2.

### Wrong claims / moments agent got lost:
- Initially thought the test failures were due to fixture setup order, but the real issue was the global cache not being cleared between tests.
- The `test_codecs_ffmpeg_failure_is_generic` test had issues with monkeypatch not working across threads; simplified to test `_detect_codecs()` directly.

### Files changed:
- `ffmpeg_worker.py`: Added `_detect_codecs()`, `get_codecs()`, `_handle_codecs()`, and constants for target codecs/filters
- `services/ffmpeg_client.py`: Added `get_codecs()` method
- `app/schemas.py`: Added `CodecAvailability`, `FilterAvailability`, `CodecsResponse` models
- `app/routers/video.py`: Added `GET /video/codecs` endpoint
- `tests/test_endpoints.py`: Added 13 API tests for `/video/codecs`
- `tests/test_video_worker.py`: Added 4 worker tests for `/codecs` detection

### Proposed commit message:
```
feat(p2-ex1): GET /codecs (first task with the improved setup)

- Worker: added startup detection of target codecs (VP8, VP9, HEVC, AV1) and VMAF filter via ffmpeg -encoders/-filters
- Client: added get_codecs() method calling GET /codecs
- API: added GET /video/codecs endpoint returning codec/filter availability
- Tests: 13 API tests + 4 worker tests covering happy path, partial availability, worker failure, and client error handling
- Fixed: filter name parsing (2nd column), test cache isolation
```