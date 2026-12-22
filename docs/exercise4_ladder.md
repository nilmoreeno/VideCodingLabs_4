# Exercise 4: Encoding ladder

> Justification drafted with Claude Code, reviewed by the team.
>
> The measurements below were really run (evidence files linked). Every source was fetched
> again on 2026-12-22 and is quoted only for what it says; our own reasoning and assumptions
> are marked as such.

## Endpoint

`POST /video/ladder?video=<name>&codec=h264&start=0&duration=10`
(background version for the GUI: `POST /video/job/ladder`, Exercise 6)

- Encodes one segment into 4 rungs (1080p, 720p, 480p, 360p), one after the other.
- Every rung is **MP4 with AAC 128k stereo audio and a keyframe every 2 s**. Video rate
  control per codec (the worker's `/video/encode` with a bitrate):
  - h264: 2-pass at the rung's target, capped with `-maxrate` = target, VBV buffer 2x target;
  - hevc: x265 2-pass, `vbv-maxrate` = target, `vbv-bufsize` 2x target;
  - vp9: 2-pass VBR (`-b:v` only); av1_svt: 1-pass VBR (ffmpeg 5.1's libsvtav1 has no 2-pass);
    av1_aom: 2-pass with `-minrate` = `-maxrate` = target (never run, see limitations).
- The renditions are **kept** in `./outputs/<job_id>/` (git-ignored, bind-mounted in both
  containers) with a `manifest.json`, because Exercise 5 packages them as HLS/DASH.
  The JSON answer lists each rung's path relative to `./outputs`.
- Rungs taller than the source are skipped (no upscaling).
- `codec` accepts `h264` (default), `vp9`, `hevc`, `av1_aom` and `av1_svt`.
  **`vp8` is refused with a 422**: every rung must be MP4 + AAC so the rungs can be
  packaged together, and ffmpeg cannot put VP8 into MP4.

```powershell
curl.exe -X POST "http://127.0.0.1:8000/video/ladder?video=big_buck_bunny_1080p_h264.mov&start=60&duration=10"
```

### Reuse (no repeated code)

| Piece | Reused from | How |
|---|---|---|
| Encoding | P2 Ex 2-3 worker `/video/encode` + `FFmpegClient.encode_video()` | Extended with optional `width/height`, `gop`, `container`, `output_dir` instead of a second command builder |
| H.264 settings | same tables (`_ENCODE_CODEC_OPTS`, `_ENCODE_CODEC_OPTS_CBR`) | `h264` added as one more codec |
| Width/height checks | S2 Ex 2 `/video/resize` | moved into one helper `_even_size()` used by both |
| Rung sizes | S2 Ex 2 `ResolutionPreset` | defined once in `services/ladder.py`, `PRESET_SIZES` now built from it |
| Source height / fps | S2 Ex 4 `probe_video()` + `summarize_probe()` | no new probe operation |
| Ladder loop | new `services/ladder.py: run_ladder()` | composition: calls `encode_video()` per rung, `on_progress` callback per rung so Ex 6 can run it as a background job with a progress bar |

## The ladder (H.264)

| Rung | Size | Video target (kbps) | Step to next rung |
|---|---|---|---|
| 1080p | 1920x1080 | 4500 | 1.8x |
| 720p | 1280x720 | 2500 | 2.1x |
| 480p | 854x480 | 1200 | 1.7x |
| 360p | 640x360 | 700 | – |

Audio: AAC 128 kbit/s in every rung, downmixed to stereo since the hand-in fixes (2026-12-22, see below).

## Measured on Big Buck Bunny 1080p (10 s from 0:60)

Source: `big_buck_bunny_1080p_h264.mov` (1920x1080, 24 fps, H.264 ~9.3 Mbps, AAC 5.1).
Job `ladder_9cce3e4465924640971d87bbcbf671a9`, total request time 17.8 s.

| Rung | Target video kbps | Measured video kbps | File total kbps | Size (bytes) | Encode time (s, 2 passes) | PSNR vs source (dB) | SSIM vs source |
|---|---|---|---|---|---|---|---|
| 1080p | 4500 | 4441 | 4575.8 | 5 719 703 | 7.4 | 49.54 | 0.9942 |
| 720p | 2500 | 2420 | 2555.7 | 3 194 667 | 4.6 | 46.09 | 0.9889 |
| 480p | 1200 | 1171 | 1305.8 | 1 632 211 | 3.1 | 43.10 | 0.9827 |
| 360p | 700 | 692 | 827.6 | 1 034 545 | 2.5 | 40.72 | 0.9752 |

- Measured video kbps = ffprobe `bit_rate` of the video stream:
  [evidence_ex04/ffprobe_rungs.txt](evidence_ex04/ffprobe_rungs.txt). File total = file size x 8 / 10 s (video + audio + MP4 overhead):
  [evidence_ex04/ladder_h264_response.json](evidence_ex04/ladder_h264_response.json).
- PSNR/SSIM: each rung upscaled to 1080p (bicubic) and compared with the source
  segment, so the score includes the loss from the lower resolution:
  [evidence_ex04/quality_vs_source.txt](evidence_ex04/quality_vs_source.txt). VMAF was not
  available yet when the ladder was measured (2026-12-20); it was added later for Exercise 3
  (`ffmpeg-vmaf`), and the ladder was not re-measured with it.
- Measured video bitrate is 1.1 % to 3.2 % under each target (4441/4500, 2420/2500,
  1171/1200, 692/700): the cap works and no rung overshoots.
- Keyframes: in **all four** rungs at 0, 2, 4, 6 and 8 s (same file).
- Visual check: [screenshots/ex04_ladder_crops.png](screenshots/ex04_ladder_crops.png): the same
  640x360 crop (tree foliage) of the frame at 5 s, every rung upscaled to 1080p first.
  Top left 1080p, top right 720p, bottom left 480p, bottom right 360p.
  Full frame: [screenshots/ex04_ladder_frame_1080p.png](screenshots/ex04_ladder_frame_1080p.png).

## Justification

### Why these resolutions

- **16:9, the source's aspect ratio**: no letterboxing or stretching. 854 instead of 853.3
  for 480p because yuv420p needs even sizes.
- **1080p at the top**: the source is 1080p and we never upscale (an upscaled rung costs
  bits without adding detail). With the 720p source, 1080p is skipped automatically.
- **Four rungs, each about half the pixels of the previous one or less** (2.25x, 2.25x,
  1.78x fewer pixels): enough choices for the player to switch between without
  encoding many renditions. 1080p/720p/480p/360p are also the sizes the exercise suggests
  and those of our earlier `POST /video/resolution` presets.

### Why these bitrates

- **Starting point, Apple HLS Authoring Spec, item 1.25** (read on 2026-12-20, checked again
  2026-12-22,
  https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices):
  "There are many possible choices of bit rates for variants. The following tables provide
  one possible set of bit rate variants." Its full H.264/AVC table: 416 x 234 at 145,
  640 x 360 at 365, 768 x 432 at 730 and 1100 (all ≤ 30 fps), 960 x 540 at 2000,
  1280 x 720 at 3000 and 4500, 1920 x 1080 at 6000 and 7800 ("same as source" frame rate).
  The table gives no unit; elsewhere the spec writes bit rates in kbit/s.
- **Our top rungs are lower than Apple's** (1080p 4500 vs 6000 to 7800, 720p 2500 vs 3000 to 4500).
  *Our reasoning, not from a source:* Big Buck Bunny is computer animation with large flat
  areas (sky, grass), which needs fewer bits than the general content a generic table is
  made for. The measurement agrees: 1080p at 4.5 Mbps already gives 49.5 dB PSNR /
  0.994 SSIM against the source. The other end is shown by Exercise 3: H.264 at only
  1000 kbps on BBB 1080p (0-20 s) scored VMAF 78.4
  ([codec_wars_final.json](evidence_ex03/codec_wars_final.json)), clearly below the
  codecs that use the bits better, so 1 Mbps is far too low for a 1080p H.264 rung.
- **480p at 1200** sits between Apple's 768x432 at 1100 and 960x540 at 2000.
- **Our 360p is higher than Apple's 640 x 360 at 365** (700). *Our reasoning:* it is our lowest rung
  (we have no 234p/432p rungs), so it is the fallback picture on a bad connection; 700
  keeps it at 40.7 dB and keeps the steps between rungs even.
- **Even steps of about 1.7x to 2.1x** between rungs: each switch changes the bitrate by a
  similar factor. *Our reasoning:* this was not checked against a source.
- **Quality falls in even steps**: 2.4 to 3.5 dB PSNR and less than 0.008 SSIM per rung
  (table above), without a big jump between two rungs.

### Why a keyframe every 2 s, the same in every rung

- Apple HLS Authoring Spec, item 1.13: "Key frames (IDRs) SHOULD be present every two
  seconds." Item 7.4: "Video segments MUST start with an IDR frame." Item 7.5: "Target
  durations SHOULD be 6 seconds."
- So the GOP is fixed at 2 s x source fps (48 frames for BBB at 24 fps) and scene-cut
  keyframes are switched off (`-sc_threshold 0` for x264, `scenecut=0` for x265). Every
  rung then has its keyframes at the same timestamps, a 6 s segment holds exactly 3
  GOPs, and the player can switch rungs at any segment boundary (Exercise 5).

### Other codecs: bitrate factors

The ladder for another codec uses the H.264 bitrates times a factor. **The factors are our
choice; none was measured in this repo** (Exercise 3 compared the codecs at one bitrate
only, which gives a quality difference, not a bitrate factor). What the sources say:

| Codec | Factor | Basis |
|---|---|---|
| h264 | 1.0 | reference |
| hevc | 0.75 | **Derived from a source.** Apple item 1.25: HEVC/H.265 30 fps vs H.264/AVC at the same size gives 4500/6000 = 0.75 and 5800/7800 = 0.74 (1080p), 2400/3000 = 0.80 and 3400/4500 = 0.76 (720p). A note in the same spec says: "24 fps HEVC content should use bit rates reduced by about 20% from the values above." We did not apply that extra 20 % (BBB is 24 fps, so our HEVC rungs are on the generous side). |
| vp9 | 0.65 | **Our assumption, consistent with the one source we could read directly.** Bultje (2015, libvpx vs x264, both at their slowest settings, SSIM, one 1920x800 clip): "to accomplish the same SSIM score (quality), x264 needs 49% more bitrate than libvpx", with the worked example 1960 kbps (libvpx) vs about 2920 kbps (x264). That is a ratio of 1960/2920 = 0.67 (our arithmetic). The same post: at equal CPU use "the bitrate improvement normalized for CPU usage is only 20-30%". Google's own page gives only a marketing upper bound: "VP9 can reduce video bit rates by as much as 50% compared with other known codecs." So the sources support roughly 0.5 to 0.8 depending on speed; 0.65 is in that range. |
| av1_aom / av1_svt | 0.55 | **Our assumption, close to a published BD-rate study.** Facebook Engineering (2018, AOM reference encoder vs ffmpeg 3.3.3 x264/libvpx-vp9, 400 Facebook videos 360p-1080p, BD-rate on PSNR and SSIM): "achieves gains of 50.3%, 46.2% and 34.0%, compared to x264 main profile, x264 high profile and libvpx-vp9, respectively". A 46 % to 50 % BD-rate saving is a factor of 0.50 to 0.54. Caveats: a pre-release AV1 encoder at very slow settings (5700x the x264 encode time in that test), while we use SVT-AV1 preset 10, a fast preset, so our real saving is likely smaller. AOMedia claims "30% better compression" without naming the alternative (its footnote points to a Bitmovin AV1/AVC/HEVC/VP9 study, which reports AV1 vs VP9 13 % over the whole ladder and 22-27 % in the upper part, and gives no AV1-vs-AVC number). |

**Relation to our Exercise 3 data** (BBB 1080p 0-20 s, every codec at 1000 kbps,
[codec_wars_final.json](evidence_ex03/codec_wars_final.json)): VMAF h264 78.4, hevc 87.4,
vp9 90.0, av1_svt 89.5. The order agrees with the factors (H.264 needs the most bits for the
same quality), but VP9 scoring slightly above AV1 (SVT preset 10) means our fast AV1 does
not yet show the extra saving over VP9 that the 0.55 vs 0.65 factors assume. One bitrate
point cannot give a factor; a BD-rate measurement at several bitrates would be needed.

Sources (all fetched 2026-12-22):
- Apple, HLS Authoring Specification for Apple Devices:
  https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices
- R. Bultje, "VP9 encoding/decoding performance vs. HEVC/H.264", 2015:
  https://blogs.gnome.org/rbultje/2015/09/28/vp9-encodingdecoding-performance-vs-hevch-264/
- Google Developers, VP9: https://developers.google.com/media/vp9
- Facebook Engineering, "AV1 beats x264 and libvpx-vp9 in practical use case", 2018:
  https://engineering.fb.com/2018/04/10/video-engineering/av1-beats-x264-and-libvpx-vp9-in-practical-use-case/
- AOMedia, AV1 features: https://aomedia.org/av1-features/
- Bitmovin, AV1/AVC/HEVC/VP9 multi-codec DASH dataset, 2020: https://bitmovin.com/av1-multi-codec-dash-dataset/
- Not usable: the Netflix tech blog (HTTP 403 to automated access) and the vcodex article
  cited by Wikipedia for VP9 vs H.264 (HTTP 404).

## Known limitations / open points

- **Audio channels:** the BBB 1080p source has **5.1** audio. Apple item 2.3: "Stereo audio
  in AAC, HE-AAC v1, or HE-AAC v2 format MUST be provided." Item 2.9 recommends 32 to 160
  kbit/s for stereo AAC. **Decided and done in the hand-in fixes (2026-12-22):** every ladder
  rung is now downmixed to stereo (`-ac 2`, AAC 128k; only for ladder outputs, not for
  `/video/encode` or the Ex 3 comparison). The BBB measurements above and
  `evidence_ex04/` were made before that change, with 6-channel audio; the video streams are
  not affected.
- Measured on one 10 s segment only (0:60 to 0:70). Other scenes may need other bitrates.
- PSNR/SSIM, not VMAF (libvmaf was added only later, for Exercise 3).
- The factors for HEVC, VP9 and AV1 are not measured (see above).
- `POST /video/ladder` is synchronous (about 18 s for 10 s of 1080p H.264); slower codecs
  or longer segments take minutes. Exercise 6 added `POST /video/job/ladder`, which runs
  `run_ladder()` in the background and reports each rung through `on_progress`.
- `av1_aom` with a bitrate (2-pass) was never run.
- Only the H.264 ladder was run live on BBB. The other codecs were checked on a 4 s
  synthetic clip (`tests/test_ladder.py::test_ladder_rungs_real_ffmpeg`: sizes, stereo AAC from a 5.1 source,
  keyframes at 0 and 2 s, higher rung > lower rung for h264, hevc, vp9, av1_svt).
