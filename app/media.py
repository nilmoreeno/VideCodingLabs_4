"""Read-only serving of results for the web player and GUI (P2 Ex 5-6).

/outputs/... serves ./outputs (ladder renditions, HLS packages, single-codec
job results) and /uploads/... serves ./uploads (GUI uploads). Nothing else on
disk is reachable: /videos, /data and the app are not served.

Built on Starlette's StaticFiles, which the Ex 5 player already used for
/outputs (https://www.starlette.io/staticfiles/). What it gives us:
- only GET/HEAD (405 otherwise), Range requests for seeking (FileResponse)
- the resolved path must stay inside the directory (`..`, absolute paths and
  symlinks pointing outside are refused with 404; follow_symlink=False)
- html=False: a directory is a 404, never a listing

Added here:
- the directory is read from an environment variable at request time (the
  container sets it; tests point it at a tmp dir), and it may not exist yet
- hidden names (any path part starting with '.') are 404: in-progress uploads
  (.upload_*), .gitkeep, editor/OS files
"""
import os

from starlette.staticfiles import StaticFiles


class MediaFiles(StaticFiles):
    """StaticFiles for one directory named by an environment variable."""

    def __init__(self, env_var: str, default: str):
        self.env_var = env_var
        self.default = default
        # check_dir=False: the host folder may be created after the app starts
        super().__init__(directory=default, check_dir=False, html=False, follow_symlink=False)

    def directory_now(self) -> str:
        """The served directory, read at request time."""
        return os.environ.get(self.env_var, self.default)

    def lookup_path(self, path: str):
        """Same checks as StaticFiles.lookup_path, plus no hidden path parts."""
        if any(part.startswith(".") for part in path.replace("\\", "/").split("/") if part):
            return "", None
        self.all_directories = [self.directory_now()]
        return super().lookup_path(path)

    async def check_config(self) -> None:
        """No startup check: a missing directory just answers 404."""
        return None
