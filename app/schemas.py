"""Pydantic schemas for Practice 1 API endpoints.

Defines request/response models for validation and documentation.
"""
from pydantic import BaseModel, Field, field_validator
from typing import Annotated, List, Optional, Union

# Most pixels accepted by /color/rgb-to-yuv in one request (Ex 10, F).
# The endpoint converts individual pixels; whole images go to /image/*.
MAX_PIXELS_PER_REQUEST = 10_000


class RGBPixel(BaseModel):
    """Single RGB pixel with validation."""
    r: int = Field(..., ge=0, le=255, description="Red channel (0-255)")
    g: int = Field(..., ge=0, le=255, description="Green channel (0-255)")
    b: int = Field(..., ge=0, le=255, description="Blue channel (0-255)")


class RGBToYUVRequest(BaseModel):
    """Request for RGB to YUV conversion.

    Accepts either a single pixel or a list of pixels.
    """
    pixels: Union[RGBPixel,
                  Annotated[List[RGBPixel], Field(max_length=MAX_PIXELS_PER_REQUEST)]] = Field(
        ..., description=f"Single RGB pixel or list of up to {MAX_PIXELS_PER_REQUEST} RGB pixels"
    )

    @field_validator("pixels", mode="before")
    @classmethod
    def ensure_list(cls, v):
        """Convert single pixel to list for uniform processing."""
        if isinstance(v, dict):
            return [v]
        return v


class RGBToYUVResponse(BaseModel):
    """Response for RGB to YUV conversion."""
    pixels: List[dict] = Field(..., description="List of YUV pixels as dicts with y, u, v")


class ResizeRequest(BaseModel):
    """Query parameters for image resize."""
    scale: int = Field(default=2, ge=1, description="Downscale factor (>=1)")


class ChromaSubsampling(str):
    """Valid chroma subsampling modes."""
    YUV444 = "4:4:4"
    YUV422 = "4:2:2"
    YUV420 = "4:2:0"


class ChromaRequest(BaseModel):
    """Query parameters for chroma subsampling."""
    subsampling: str = Field(
        default="4:2:0",
        pattern=r"^(4:4:4|4:2:2|4:2:0)$",
        description="Chroma subsampling mode: 4:4:4, 4:2:2, or 4:2:0"
    )


class JPEGEncodeRequest(BaseModel):
    """Query parameters for JPEG encoding."""
    quality_factor: int = Field(
        default=50, ge=1, le=100, description="JPEG quality factor (1-100)"
    )


class JPEGEncodeResponse(BaseModel):
    """Response for JPEG encoding."""
    size_rle_pairs: int = Field(..., description="Number of RLE pairs (compressed size)")
    estimated_bytes: int = Field(..., description="Estimated bytes (~2 bytes per RLE pair)")
    psnr: float = Field(..., description="Peak Signal-to-Noise Ratio in dB")
    quality_factor: int = Field(..., description="Quality factor used for encoding")


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "ok"


class VersionResponse(BaseModel):
    """Response for GET /version."""
    api_version: str = Field(..., description="Version of this API")
    ffmpeg_version: str = Field(..., description="FFmpeg version used by the worker")


class VideoInfo(BaseModel):
    """One source video available in /videos (S2)."""
    name: str = Field(..., description="File name to pass as `video`")
    size_bytes: int = Field(..., description="File size in bytes")


class VideoListResponse(BaseModel):
    """Response for GET /video/list."""
    videos: List[VideoInfo] = Field(..., description="Available source videos")


class ChromaModeResult(BaseModel):
    """One chroma subsampling mode in POST /video/chroma/compare (S2 Ex 3)."""
    subsampling: str = Field(..., description="4:4:4, 4:2:2 or 4:2:0")
    pix_fmt: str = Field(..., description="Pixel format of the encoded output (ffprobe)")
    encoded_size_bytes: int = Field(..., description="Size of the encoded MP4 (video only)")
    bitrate_kbps: float = Field(..., description="encoded size * 8 / duration, in kbit/s")
    raw_size_bytes: int = Field(..., description="width * height * bytes per pixel * frames")
    encoded_ratio_vs_444: float = Field(..., description="encoded size / 4:4:4 encoded size")
    raw_ratio_vs_444: float = Field(..., description="raw size / 4:4:4 raw size")


class ChromaCompareResponse(BaseModel):
    """Response for POST /video/chroma/compare."""
    video: str = Field(..., description="Source video name")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Requested segment length in seconds")
    width: int = Field(..., description="Frame width in pixels")
    height: int = Field(..., description="Frame height in pixels")
    frames: int = Field(..., description="Number of encoded frames")
    encoder: str = Field(..., description="Encoder settings, identical for every mode")
    modes: List[ChromaModeResult] = Field(..., description="4:4:4, 4:2:2, 4:2:0 results")


class ProbeContainer(BaseModel):
    """Container (format) part of GET /video/info (S2 Ex 4)."""
    format_name: Optional[str] = Field(None, description="ffprobe format name, e.g. mov,mp4,m4a,3gp,3g2,mj2")
    format_long_name: Optional[str] = Field(None, description="Long format name")
    duration_s: Optional[float] = Field(None, description="Duration in seconds")
    size_bytes: Optional[int] = Field(None, description="File size in bytes")
    bit_rate_kbps: Optional[float] = Field(None, description="Overall bitrate in kbit/s")
    nb_streams: Optional[int] = Field(None, description="Number of streams (tracks)")


class ProbeVideoStream(BaseModel):
    """First video stream in GET /video/info (null fields: not reported by ffprobe)."""
    index: Optional[int] = Field(None, description="Stream index in the file")
    codec: Optional[str] = Field(None, description="Codec name, e.g. h264")
    codec_long_name: Optional[str] = None
    profile: Optional[str] = Field(None, description="Codec profile, e.g. High")
    level: Optional[str] = Field(None, description="Codec level, e.g. 3.1 (H.264 level_idc 31)")
    width: Optional[int] = None
    height: Optional[int] = None
    display_aspect_ratio: Optional[str] = None
    fps: Optional[float] = Field(None, description="avg_frame_rate (else r_frame_rate) as a number")
    pix_fmt: Optional[str] = Field(None, description="Pixel format, e.g. yuv420p")
    bit_rate_kbps: Optional[float] = Field(None, description="Video bitrate in kbit/s")
    nb_frames: Optional[int] = Field(None, description="Frame count from the container, if stored")
    duration_s: Optional[float] = None
    color_range: Optional[str] = None
    color_space: Optional[str] = None
    color_transfer: Optional[str] = None
    color_primaries: Optional[str] = None


class ProbeAudioStream(BaseModel):
    """One audio stream in GET /video/info."""
    index: Optional[int] = Field(None, description="Stream index in the file")
    codec: Optional[str] = Field(None, description="Codec name, e.g. aac")
    codec_long_name: Optional[str] = None
    profile: Optional[str] = Field(None, description="Codec profile, e.g. LC")
    channels: Optional[int] = None
    channel_layout: Optional[str] = Field(None, description="e.g. stereo, 5.1")
    sample_rate_hz: Optional[int] = None
    bit_rate_kbps: Optional[float] = None
    duration_s: Optional[float] = None


class VideoInfoResponse(BaseModel):
    """Response for GET /video/info (S2 Ex 4)."""
    file: str = Field(..., description="Source video name")
    container: ProbeContainer
    video: Optional[ProbeVideoStream] = Field(None, description="First video stream, null if none")
    audio: List[ProbeAudioStream] = Field(..., description="All audio streams")


class BattleCompressionResult(BaseModel):
    """Result for a single compression method in battle."""
    size_bytes: int = Field(..., description="Output file size in bytes")
    psnr: float = Field(..., description="Peak Signal-to-Noise Ratio in dB")
    ssim: float = Field(..., description="Structural Similarity Index")
    quality_param: int = Field(..., description="Quality parameter used (q:v for JPEG, compression_level for JPEG2000)")


class BattleResponse(BaseModel):
    """Response for JPEG vs JPEG2000 battle."""
    target_size_bytes: int = Field(..., description="Target file size in bytes")
    jpeg: BattleCompressionResult = Field(..., description="JPEG compression result")
    jpeg2000: BattleCompressionResult = Field(..., description="JPEG2000 compression result")
    winner: str = Field(..., description="Winner: 'jpeg' or 'jpeg2000' (based on SSIM)")


class TrackInfo(BaseModel):
    """One track/stream in GET /video/tracks (S2 Ex 6)."""
    index: int = Field(..., description="Stream index in the file")
    type: str = Field(..., description="Codec type: 'video', 'audio', 'subtitle', 'data', etc.")
    codec: str = Field(..., description="Codec name, e.g. h264, aac, mp3, ac3")


class VideoTracksResponse(BaseModel):
    """Response for GET /video/tracks (S2 Ex 6)."""
    filename: str = Field(..., description="Source video file name")
    track_count: int = Field(..., description="Total number of streams/tracks")
    tracks: List[TrackInfo] = Field(..., description="List of tracks with index, type, codec")


class MotionVectorsResponse(BaseModel):
    """Response for POST /video/motion-vectors (S2 Ex 7)."""
    filename: str = Field(..., description="Source video file name")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    output_file: str = Field(..., description="Generated MP4 file name with macroblocks and motion vectors")


class YUVHistogramResponse(BaseModel):
    """Response for POST /video/yuv-histogram (S2 Ex 8)."""
    filename: str = Field(..., description="Source video file name")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    output_file: str = Field(..., description="Generated MP4 file name with YUV histogram visualization")


class GOPFrameInfo(BaseModel):
    """One frame in GOP analysis (S2 Ex 9)."""
    index: int = Field(..., description="Frame index in the inspected segment")
    pict_type: str = Field(..., description="Picture type: 'I', 'P', or 'B'")
    size_bytes: int = Field(..., description="Packet size in bytes (pkt_size)")


class GOPInfoResponse(BaseModel):
    """Response for GET /video/gop (S2 Ex 9)."""
    filename: str = Field(..., description="Source video file name")
    total_frames: int = Field(..., description="Total number of video frames inspected")
    counts: dict = Field(..., description="Frame type counts: {'I': int, 'P': int, 'B': int}")
    gop_pattern_sample: str = Field(..., description="Short string preview of frame sequence (e.g. 'IBBPBBPBBPBB...')")
    frames: List[GOPFrameInfo] = Field(..., description="List of frames with index, pict_type, size_bytes")


class GOPCompareParams(BaseModel):
    """Parameters for a single GOP comparison encoding."""
    g: int = Field(..., ge=1, le=300, description="GOP size (-g)")
    bf: int = Field(..., ge=0, le=16, description="Max consecutive B-frames (-bf)")
    label: Optional[str] = Field(None, description="Optional label for this combination")


class GOPCompareResult(BaseModel):
    """Result for one GOP parameter combination."""
    g: int = Field(..., description="GOP size used")
    bf: int = Field(..., description="Max B-frames used")
    label: Optional[str] = Field(None, description="Label for this combination")
    total_frames: int = Field(..., description="Total encoded frames")
    counts: dict = Field(..., description="Frame type counts: {'I': int, 'P': int, 'B': int}")
    gop_pattern_sample: str = Field(..., description="Frame sequence pattern (e.g. 'IBBPBBPBBPBB...')")
    avg_size_I: Optional[float] = Field(None, description="Average I-frame size in bytes")
    avg_size_P: Optional[float] = Field(None, description="Average P-frame size in bytes")
    avg_size_B: Optional[float] = Field(None, description="Average B-frame size in bytes")
    total_size_bytes: int = Field(..., description="Total encoded video size in bytes")
    encoded_file: str = Field(..., description="Generated MP4 file name")


class GOPCompareResponse(BaseModel):
    """Response for POST /video/gop-compare (S2 Ex 9)."""
    filename: str = Field(..., description="Source video file name")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    results: List[GOPCompareResult] = Field(..., description="Results for each parameter combination")


class AudioTrackInfo(BaseModel):
    """One audio track in GET /video/audio-tracks (S2 Ex 10)."""
    index: int = Field(..., description="Stream index in the file")
    codec: str = Field(..., description="Codec name, e.g. aac, mp3, ac3")
    sample_rate_hz: Optional[int] = Field(None, description="Sample rate in Hz")
    channels: Optional[int] = Field(None, description="Number of channels")
    channel_layout: Optional[str] = Field(None, description="Channel layout, e.g. stereo, 5.1")
    bit_rate_kbps: Optional[float] = Field(None, description="Bitrate in kbit/s")


class AudioTracksResponse(BaseModel):
    """Response for GET /video/audio-tracks (S2 Ex 10)."""
    filename: str = Field(..., description="Source video file name")
    audio_track_count: int = Field(..., description="Number of audio tracks")
    audio_tracks: List[AudioTrackInfo] = Field(..., description="List of audio tracks with codec, sample rate, channels, layout")


class CodecAvailability(BaseModel):
    """Availability of a single target codec or filter."""
    # P2 Ex 4: default False keeps older worker answers (without h264) valid
    h264: bool = Field(False, description="libx264 (H.264) encoder available")
    vp8: bool = Field(..., description="libvpx (VP8) encoder available")
    vp9: bool = Field(..., description="libvpx-vp9 (VP9) encoder available")
    hevc: bool = Field(..., description="libx265 (HEVC/H.265) encoder available")
    av1_aom: bool = Field(..., description="libaom-av1 (AV1) encoder available")
    av1_svt: bool = Field(..., description="libsvtav1 (AV1) encoder available")


class FilterAvailability(BaseModel):
    """Availability of VMAF filters."""
    vmaf: bool = Field(..., description="vmaf filter available")
    libvmaf: bool = Field(..., description="libvmaf filter available")


class CodecsResponse(BaseModel):
    """Response for GET /video/codecs (P2 Ex 1)."""
    codecs: CodecAvailability
    filters: FilterAvailability


class VideoEncodeResponse(BaseModel):
    """Response for POST /video/encode (P2 Ex 2)."""
    filename: str = Field(..., description="Source video file name")
    codec: str = Field(..., description="Target codec used (vp8, vp9, hevc, av1_aom, av1_svt)")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    output_file: str = Field(..., description="Generated file name with codec-specific extension")


class EncodeComparisonResult(BaseModel):
    """Result for a single codec in the codec comparison (P2 Ex 3, VMAF since Ex 3b)."""
    codec: str = Field(..., description="Codec name (h264, vp8, vp9, hevc, av1_svt)")
    encoder: str = Field(..., description="Encoder used (libx264, libvpx, libvpx-vp9, libx265, libsvtav1)")
    preset: str = Field(..., description="Speed preset / options of the encoder")
    rate_control: str = Field(..., description="Rate-control mode and passes used for the target bitrate")
    threads: str = Field(..., description="Thread option given to the encoder")
    container: str = Field(..., description="Output container (webm, mp4)")
    encoding_time_s: float = Field(..., description="Wall-clock time of the encode (all passes) in seconds")
    output_size_bytes: int = Field(..., description="Output file size in bytes (video + audio)")
    video_bytes: int = Field(..., description="Size of the video stream only, in bytes")
    video_bitrate_kbps: float = Field(..., description="Achieved video bitrate in kbps (video stream only)")
    bitrate_deviation_pct: float = Field(..., description="Achieved vs target video bitrate, in %")
    bitrate_off_target: bool = Field(..., description="True if the achieved bitrate misses the "
                                                      "target by more than the tolerance")
    vmaf_mean: float = Field(..., description="Mean VMAF vs the source segment (0-100)")
    vmaf_min: float = Field(..., description="Lowest per-frame VMAF")
    vmaf_harmonic_mean: float = Field(..., description="Harmonic mean of per-frame VMAF")
    frames: int = Field(..., description="Frames compared by VMAF")


class EncodeComparisonResponse(BaseModel):
    """Response for POST /video/encode-compare (P2 Ex 3, VMAF since Ex 3b)."""
    source_video: str = Field(..., description="Source video file name")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    target_bitrate_kbps: int = Field(..., description="Target bitrate in kbps")
    width: int = Field(..., description="Resolution VMAF was computed at (source width)")
    height: int = Field(..., description="Resolution VMAF was computed at (source height)")
    vmaf_model: str = Field(..., description="VMAF model used")
    encode_threads: Optional[int] = Field(None, description="Worker thread budget per encoder (ENCODE_THREADS)")
    cpu_limit: Optional[float] = Field(None, description="CPU limit of the worker container (cgroup)")
    bitrate_tolerance_pct: int = Field(..., description="Tolerance for bitrate_off_target, in %")
    results: List[EncodeComparisonResult] = Field(..., description="Per-codec results")

class LadderRungResult(BaseModel):
    """One rung of an encoding ladder (P2 Ex 4)."""
    name: str = Field(..., description="Rung name, e.g. 720p")
    width: int = Field(..., description="Frame width in pixels")
    height: int = Field(..., description="Frame height in pixels")
    target_video_kbps: int = Field(..., description="Target video bitrate (2-pass)")
    status: str = Field(..., description="done, skipped (taller than the source) or failed")
    path: Optional[str] = Field(None, description="File path relative to ./outputs")
    size_bytes: Optional[int] = Field(None, description="Output file size")
    total_kbps: Optional[float] = Field(None, description="File size x 8 / duration (video + audio)")
    encode_time_s: Optional[float] = Field(None, description="Wall-clock encode time (2 passes)")


class LadderResponse(BaseModel):
    """Response for POST /video/ladder (P2 Ex 4); also saved as manifest.json."""
    job_id: str = Field(..., description="Folder of the renditions inside ./outputs")
    source_video: str = Field(..., description="Source video file name")
    codec: str = Field(..., description="Video codec of every rung")
    start: int = Field(..., description="Segment start in seconds")
    duration: int = Field(..., description="Segment length in seconds")
    source_height: Optional[int] = Field(None, description="Source height (no upscaling above it)")
    gop_frames: int = Field(..., description="Fixed keyframe interval in frames")
    gop_seconds: int = Field(..., description="Fixed keyframe interval in seconds")
    audio: str = Field(..., description="Audio of every rung")
    rungs: List[LadderRungResult] = Field(..., description="Rungs, highest first")


class HLSRendition(BaseModel):
    """One HLS rendition in the master playlist (P2 Ex 5)."""
    name: str = Field(..., description="Rung name, e.g. 1080p")
    width: int = Field(..., description="Frame width in pixels")
    height: int = Field(..., description="Frame height in pixels")
    bandwidth_bps: int = Field(..., description="Target bandwidth in bits per second")
    playlist: str = Field(..., description="Relative path to the rendition playlist")


class HLSPackageResponse(BaseModel):
    """Response for POST /video/hls-package (P2 Ex 5)."""
    job_id: str = Field(..., description="Ladder job ID")
    master_playlist: str = Field(..., description="Relative path to master.m3u8 from ./outputs")
    renditions: List[HLSRendition] = Field(..., description="Available renditions")
