"""Job manager for background video encoding jobs (P2 Ex 6).

Provides in-memory job storage with JSON file persistence for tracking
long-running encoding jobs (single encode, encoding ladder).
"""
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Public error codes and messages for failed jobs. GET /video/job(s) returns
# only these: the exception (stderr, paths, worker messages) is logged on the
# server by the caller and never stored in a job (Ex 10 rule: never return
# stderr, paths or commands to the client).
JOB_ERRORS = {
    "encode_failed": "Encoding failed. See the server logs for details.",
    "ladder_failed": "Ladder encoding failed. See the server logs for details.",
    "job_failed": "The job failed. See the server logs for details.",
}


@dataclass
class Job:
    """Represents a video encoding job."""
    job_id: str
    type: str  # "encode" or "ladder"
    video: str
    codec: Optional[str] = None
    bitrate: Optional[int] = None
    start: int = 0
    duration: int = 10
    status: str = "pending"  # pending, running, done, failed
    progress: int = 0
    rungs_done: int = 0
    rungs_total: int = 0
    ladder_job_id: Optional[str] = None
    output_file: Optional[str] = None
    error_code: Optional[str] = None   # a key of JOB_ERRORS
    error: Optional[str] = None        # JOB_ERRORS[error_code], never exception text
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Job":
        """Job from stored JSON; unknown keys dropped, stored errors made generic.

        Jobs saved before the error codes existed held the raw exception text
        in "error"; it is replaced so it can never be returned.
        """
        known = {f for f in cls.__dataclass_fields__}
        job = cls(**{k: v for k, v in data.items() if k in known})
        if job.error is not None or job.error_code is not None:
            job.error_code = job.error_code if job.error_code in JOB_ERRORS else "job_failed"
            job.error = JOB_ERRORS[job.error_code]
        return job


class JobManager:
    """Manages encoding jobs with in-memory storage and file persistence."""

    def __init__(self, storage_path: Optional[str] = None):
        self._jobs: Dict[str, Job] = {}
        self._lock = threading.RLock()
        self.storage_path = Path(storage_path) if storage_path else Path("/data/jobs.json")
        self._load()

    def _load(self) -> None:
        """Load jobs from storage file."""
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                with self._lock:
                    self._jobs = {jid: Job.from_dict(jdata) for jid, jdata in data.items()}
            except Exception:
                # Ignore corrupted storage
                self._jobs = {}

    def _save(self) -> None:
        """Save jobs to storage file."""
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump({jid: job.to_dict() for jid, job in self._jobs.items()}, f, indent=2)
        except Exception:
            # Ignore save errors
            pass

    def create_job(self, job_type: str, video: str, **kwargs) -> Job:
        """Create a new job and return it."""
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        job = Job(
            job_id=job_id,
            type=job_type,
            video=video,
            **kwargs
        )
        with self._lock:
            self._jobs[job_id] = job
            self._save()
        return job

    def get_job(self, job_id: str) -> Optional[Job]:
        """Get a job by ID."""
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self) -> List[Job]:
        """List all jobs, newest first."""
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def update_job(self, job_id: str, **kwargs) -> Optional[Job]:
        """Update job fields and return updated job."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            for key, value in kwargs.items():
                if hasattr(job, key):
                    setattr(job, key, value)
            job.updated_at = datetime.now(timezone.utc).isoformat()
            self._save()
            return job

    def set_running(self, job_id: str) -> Optional[Job]:
        """Mark job as running."""
        return self.update_job(job_id, status="running", progress=0)

    def set_progress(self, job_id: str, progress: int, rungs_done: Optional[int] = None,
                     rungs_total: Optional[int] = None) -> Optional[Job]:
        """Update job progress."""
        updates = {"progress": max(0, min(100, progress))}
        if rungs_done is not None:
            updates["rungs_done"] = rungs_done
        if rungs_total is not None:
            updates["rungs_total"] = rungs_total
        return self.update_job(job_id, **updates)

    def set_done(self, job_id: str, ladder_job_id: Optional[str] = None,
                 output_file: Optional[str] = None) -> Optional[Job]:
        """Mark job as done."""
        updates = {"status": "done", "progress": 100}
        if ladder_job_id:
            updates["ladder_job_id"] = ladder_job_id
        if output_file:
            updates["output_file"] = output_file
        return self.update_job(job_id, **updates)

    def set_failed(self, job_id: str, error_code: str) -> Optional[Job]:
        """Mark job as failed with a public error code (a key of JOB_ERRORS).

        Only the code and its fixed message are stored; log the exception
        before calling this. An unknown code becomes "job_failed".
        """
        code = error_code if error_code in JOB_ERRORS else "job_failed"
        return self.update_job(job_id, status="failed", error_code=code,
                               error=JOB_ERRORS[code], progress=100)

    def delete_job(self, job_id: str) -> bool:
        """Delete a job."""
        with self._lock:
            if job_id in self._jobs:
                del self._jobs[job_id]
                self._save()
                return True
            return False


# Global job manager instance
_job_manager: Optional[JobManager] = None


def get_job_manager() -> JobManager:
    """Get the global job manager instance."""
    global _job_manager
    if _job_manager is None:
        _job_manager = JobManager()
    return _job_manager