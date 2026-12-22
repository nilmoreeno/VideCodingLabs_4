"""Shared pytest setup.

P2 Ex 6: source videos are looked up in VIDEOS_DIR and then UPLOADS_DIR. In
the API container UPLOADS_DIR is the real ./uploads mount, so every test gets
its own empty (not created) uploads dir and never sees or writes real uploads.
The real values are kept in REAL_ENV for the test that checks the container
mounts themselves (tests/test_endpoints.py, upload tests).
"""
import os

import pytest

# Values from the container environment, read before any test changes them
REAL_ENV = {key: os.environ.get(key) for key in ("VIDEOS_DIR", "UPLOADS_DIR", "OUTPUTS_DIR")}


@pytest.fixture(autouse=True)
def _isolated_job_store_and_outputs(tmp_path, monkeypatch):
    """Per-test OUTPUTS_DIR and job store.

    Without this, GUI job tests ran their background threads against the
    real ./outputs mount and /data/jobs.json, leaving fake results there.
    """
    from services import job_manager
    monkeypatch.setenv("OUTPUTS_DIR", str(tmp_path / "outputs"))
    monkeypatch.setattr(job_manager, "_job_manager",
                        job_manager.JobManager(storage_path=str(tmp_path / "jobs.json")))


@pytest.fixture(autouse=True)
def _isolated_uploads_dir(tmp_path, monkeypatch):
    """Point UPLOADS_DIR (API env and worker module) at a per-test tmp dir."""
    uploads = tmp_path / "uploads"
    monkeypatch.setenv("UPLOADS_DIR", str(uploads))
    try:
        import ffmpeg_worker
    except ImportError:          # not importable in this environment
        return
    monkeypatch.setattr(ffmpeg_worker, "UPLOADS_DIR", str(uploads))


@pytest.fixture
def real_env():
    """VIDEOS_DIR / UPLOADS_DIR / OUTPUTS_DIR as the container set them (before any test)."""
    return dict(REAL_ENV)
