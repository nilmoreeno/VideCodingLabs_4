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

---

## Exercise 2 (P2 Ex 2): POST /video/encode (VP8, VP9, HEVC, AV1)

**Date:** 2026-12-19
**Commit:** (pending)

### Iterations needed:
1. Initial implementation of worker operation `/video/encode`, client method `encode_video()`, router endpoint `POST /video/encode`, and tests
2. Fixed WebM audio codec issue: AAC is not supported in WebM container → changed to libvorbis for VP8/VP9
3. Adjusted AV1 encoder settings: libsvtav1 preset 10 (fastest) and CRF 40 for development speed
4. Verified live with curl.exe: VP8, VP9, HEVC work; AV1 is slow on CPU (expected)
5. Ran full test suite to ensure no regressions

### Bugs introduced by agent:
1. **WebM audio codec bug**: Initially used AAC audio for all codecs, but WebM (VP8/VP9) only supports Vorbis/Opus audio. This caused ffmpeg to fail with "Only VP8 or VP9 or AV1 video and Vorbis or Opus audio and WebVTT subtitles are supported for WebM."
2. **AV1 timeout**: Initial SVT-AV1 preset 6 was too slow for 5-second clips (90s timeout). Fixed by using preset 10 (fastest) and CRF 40.

### Wrong claims / moments agent got lost:
- Initially assumed AAC would work in WebM container; had to check ffmpeg error output to realize WebM requires Vorbis/Opus.
- AV1 encoding is extremely slow on CPU; tests use tiny lavfi clips (1-2s) which encode quickly, but manual testing with BBB 3-5s clips times out. Documented this limitation.

### Files changed:
- `ffmpeg_worker.py`: Added `_ENCODE_CODEC_OPTS` dict, `_handle_video_encode()` method, route in do_POST
- `services/ffmpeg_client.py`: Added `encode_video()` method
- `app/schemas.py`: Added `VideoEncodeResponse` model
- `app/routers/video.py`: Added `EncodeCodec` enum, `_ENCODE_CODEC_EXT`/`_ENCODE_CODEC_DESC` mappings, `POST /video/encode` endpoint
- `tests/test_endpoints.py`: Added 24 API tests for `/video/encode` (happy path, params, unavailable codec, invalid video, worker failure, client tests)
- `tests/test_video_worker.py`: Added 13 worker tests for `/video/encode` (command building, defaults, validation, unavailable codec, symlink escape)

### Proposed commit message:
```
feat(p2-ex2): POST /video/encode for VP8, VP9, HEVC, AV1 transcoding

- Worker: new /video/encode operation with fixed encoder settings per codec
  - VP8/VP9: libvpx/libvpx-vp9, WebM output, Vorbis audio
  - HEVC: libx265, MP4 output, AAC audio
  - AV1 (aom): libaom-av1, MP4 output, AAC audio
  - AV1 (svt): libsvtav1, MP4 output, AAC audio (preset 10, CRF 40 for speed)
- Client: encode_video() method with codec validation via GET /codecs
- API: POST /video/encode endpoint with codec whitelist and availability check
- Tests: 24 API tests + 13 worker tests (validation, unavailable codec, path safety, worker failure)
- Fixed: WebM requires Vorbis audio; AV1 SVT preset 10 for dev speed
- libvmaf still missing (documented, Dockerfile unchanged)
```