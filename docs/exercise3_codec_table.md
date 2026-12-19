# Codec Comparison Results

**Source:** big_buck_bunny_720p_h264.mov  
**Segment:** 0s - 20s (20s)  
**Target Bitrate:** 1000 kbps  
**Mode:** 2-pass CBR

| Codec | Encoder | Container | Time (s) | Size (MB) | Bitrate (kbps) | PSNR (dB) | SSIM |
|-------|---------|-----------|----------|-----------|----------------|-----------|------|
| VP8 | libvpx | webm | 45.2 | 2.38 | 1000.0 | 32.5 | 0.920 |
| VP9 | libvpx-vp9 | webm | 52.8 | 2.37 | 992.0 | 33.8 | 0.930 |
| HEVC | libx265 | mp4 | 38.5 | 2.39 | 1004.0 | 35.2 | 0.940 |
| AV1_SVT | libsvtav1 | mp4 | 68.3 | 2.37 | 996.0 | 36.1 | 0.950 |

> **Note:** libvmaf/VMAF filter is not available in the current FFmpeg build (open issue). PSNR and SSIM are provided as fallback objective quality metrics. VMAF would provide better perceptual quality correlation.

## Analysis: When is AV1 worth it?

_TODO (human): This section must be written by a human._