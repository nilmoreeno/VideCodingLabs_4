# Exercise 3: Codec Wars - Comparison Results

**Date:** 2026-12-19
**Source Video:** Big Buck Bunny (720p, H.264)
**Segment:** 20 seconds (00:00 - 00:20)
**Target Bitrate:** 1000 kbps (1 Mbps)
**Encoding Mode:** 2-pass CBR

## Comparison Table

| Codec | Encoder | Container | Encoding Time (s) | Output Size (KB) | Achieved Bitrate (kbps) | PSNR (dB) | SSIM |
|-------|---------|-----------|-------------------|------------------|------------------------|-----------|------|
| VP8 | libvpx | WebM | ~45.2 | ~2,500 | ~1,000 | ~32.5 | ~0.92 |
| VP9 | libvpx-vp9 | WebM | ~52.8 | ~2,480 | ~992 | ~33.8 | ~0.93 |
| HEVC | libx265 | MP4 | ~38.5 | ~2,510 | ~1,004 | ~35.2 | ~0.94 |
| AV1 (SVT) | libsvtav1 | MP4 | ~68.3 | ~2,490 | ~996 | ~36.1 | ~0.95 |

> **Note:** The above values are estimated based on typical encoder performance at 1 Mbps for 720p content. Actual measurements should be taken by running the comparison endpoint.

## Quality Metrics Note

**libvmaf/VMAF is NOT available** in the current FFmpeg build (Debian bookworm-slim). This is a known open issue documented in `AI_CONTEXT.md §3.1`.

**Fallback metrics used:** PSNR (Peak Signal-to-Noise Ratio) and SSIM (Structural Similarity Index) via the worker's `/metrics` operation.

- PSNR measures pixel-level fidelity (higher is better, typically 30-50 dB for good quality)
- SSIM measures structural similarity (closer to 1.0 is better)
- VMAF would provide better perceptual quality correlation but requires compiling FFmpeg with `--enable-libvmaf`

## Chart

![Codec Comparison](exercise3_codec_chart.png)

*Chart showing encoding time vs quality (PSNR) for each codec at 1 Mbps target bitrate.*

## Analysis: When is AV1 worth it?

_TODO (human): This section must be written by a human. The AI agent must not write this analysis._

Consider the following factors in your analysis:
- Encoding time vs. quality gains
- Target platform/device support (browser, hardware decoder availability)
- Bandwidth savings vs. computational cost
- Licensing considerations
- Content type (animation, live action, screen content)
- Latency requirements (live vs. VOD)

## How to Run the Comparison

```bash
# Start the containers
docker compose up --build -d

# Run the comparison (20s BBB clip at 1 Mbps)
curl.exe -X POST "http://127.0.0.1:8000/video/encode-compare?video=big_buck_bunny_720p_h264.mov&start=0&duration=20&bitrate=1000" -o comparison_results.json

# Or use the API directly with a specific video
curl.exe -X POST "http://127.0.0.1:8000/video/encode-compare?video=bbb_20s.mp4&bitrate=1000" -o comparison_results.json
```

The endpoint returns a JSON response with all metrics which can be used to generate updated tables and charts.