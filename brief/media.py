"""Host slide images on the repository's `media` branch (free, public).

Meta downloads each slide from raw.githubusercontent.com, so the repository must
be public. Folders older than KEEP_DAYS are removed on each push.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)
BRANCH = "media"
KEEP_DAYS = 14


def _git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def push(paths: list[Path], folder: str) -> list[str]:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not repo:
        raise RuntimeError("GITHUB_REPOSITORY is not set; media can only be pushed from GitHub Actions.")
    work = Path(tempfile.mkdtemp(prefix="media-"))
    try:
        exists = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", "origin", BRANCH],
                                capture_output=True).returncode == 0
        if exists:
            _git("fetch", "--depth", "1", "origin", BRANCH)
            _git("worktree", "add", str(work), f"origin/{BRANCH}")
            _git("checkout", "-B", BRANCH, cwd=work)
        else:
            _git("worktree", "add", "--detach", str(work))
            _git("checkout", "--orphan", BRANCH, cwd=work)
            _git("rm", "-rf", "--quiet", ".", cwd=work)
        cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
        for d in work.iterdir():
            if d.is_dir() and d.name[:10] < cutoff and d.name[:4].isdigit():
                shutil.rmtree(d)
        dest = work / folder
        dest.mkdir(parents=True, exist_ok=True)
        for p in paths:
            shutil.copy2(p, dest / p.name)
        _git("add", "-A", cwd=work)
        _git("-c", "user.name=world-brief-bot", "-c", "user.email=world-brief-bot@users.noreply.github.com",
             "commit", "-m", f"Slides {folder}", "--allow-empty", cwd=work)
        _git("push", "origin", f"{BRANCH}:{BRANCH}", cwd=work)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(work)], capture_output=True)
    base = f"https://raw.githubusercontent.com/{repo}/{BRANCH}/{folder}"
    urls = [f"{base}/{p.name}" for p in paths]
    for url in urls:  # Meta must be able to fetch every image
        for attempt in range(6):
            r = requests.get(url, timeout=20)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/jpeg"):
                break
            time.sleep(10)
        else:
            raise RuntimeError(f"Slide isn't publicly reachable: {url} ({r.status_code}, "
                               f"{r.headers.get('content-type')}). Is the repository public?")
    return urls
