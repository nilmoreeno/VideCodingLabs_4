"""FastAPI application for Practice 1: JPEG as a Service.

This module creates the FastAPI app with all endpoints registered.
"""
from pathlib import Path
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.errors import validation_error_handler
from app.media import MediaFiles
from app.limits import (BodySizeLimitMiddleware, MAX_JSON_BODY_BYTES, MAX_REQUEST_BYTES,
                        MAX_VIDEO_UPLOAD_REQUEST_BYTES)
# Import routers
from app.routers import color, image, jpeg, battle, version, video

# Create the FastAPI application with title "practice1"
app = FastAPI(
    title="practice1",
    description="JPEG as a Service - Video Coding Practice 1",
    version="1.0.0"
)

# 422 answers without echoing the invalid input back (Ex 10, H)
app.add_exception_handler(RequestValidationError, validation_error_handler)

# Refuse request bodies larger than an image upload may be (Ex 10, E), and
# JSON bodies for the pixel conversion larger than 512 KB (Ex 10, F).
# Video uploads for the GUI (P2 Ex 6) get their own 200 MB limit.
app.add_middleware(BodySizeLimitMiddleware, default=MAX_REQUEST_BYTES,
                   limits={"/color/": MAX_JSON_BODY_BYTES,
                           "/video/upload": MAX_VIDEO_UPLOAD_REQUEST_BYTES})

# Register routers
app.include_router(color.router)
app.include_router(image.router)
app.include_router(jpeg.router)
app.include_router(battle.router)
app.include_router(version.router)
app.include_router(video.router)

# Serve static files for the HLS web player (P2 Ex 5) and GUI (P2 Ex 6)
static_dir = Path(__file__).parent.parent / "static"
if static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Read-only results for the Ex 5 player and the Ex 6 GUI: ./outputs (ladder
# renditions, HLS, job results) and ./uploads. No listing, no traversal, no
# hidden files (app/media.py); /videos and /data are not served.
app.mount("/outputs", MediaFiles("OUTPUTS_DIR", "/outputs"), name="outputs")
app.mount("/uploads", MediaFiles("UPLOADS_DIR", "/uploads"), name="uploads")


@app.get("/health", tags=["health"])
async def health_check() -> dict:
    """Health check endpoint.

    Returns:
        dict: A JSON response with status "ok".
    """
    return {"status": "ok"}


@app.get("/", tags=["root"])
async def root() -> dict:
    """Root endpoint with API information."""
    return {
        "message": "JPEG as a Service - Practice 1",
        "docs": "/docs",
        "health": "/health",
        "version": "/version",
        "endpoints": {
            "color": "/color/rgb-to-yuv",
            "resize": "/image/resize",
            "chroma": "/image/chroma",
            "jpeg_encode": "/jpeg/encode",
            "battle": "/battle",
            "video_list": "/video/list",
            "video_resolution": "/video/resolution",
            "gui": "/gui"
        }
    }


@app.get("/gui", tags=["gui"])
async def gui() -> FileResponse:
    """Serve the video encoding GUI (P2 Ex 6)."""
    gui_path = static_dir / "gui.html"
    if not gui_path.is_file():
        from fastapi import HTTPException
        raise HTTPException(404, "GUI not found")
    return FileResponse(gui_path)