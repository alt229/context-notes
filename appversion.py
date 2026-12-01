#!/usr/bin/env python3
"""
appversion.py - which Context Notes this is, for the app to show ("which one are you on?").
Created 2026-11-29.

    0.2.0 build 20261129.1932

VERSION is the release (CHANGELOG.md's newest heading; tests/test_version.py checks they agree). The build is when
the last commit to these files was made (UTC), read from git, so nothing needs bumping by hand. It's the same in
the owner's repo and in the published one friends pull from: publishing makes a new commit with a new hash but
gives it the same time. The short hash shown with it is the one of the copy it's running from; in a friend's copy
that's the one the publish script prints. "+ local changes": files were edited since that commit. Without git (or
in a folder git doesn't know) the build is unknown. git is only run for a folder that is inside a git repository (a
.git in it or above it): a downloaded zip has none, and on a Mac without the developer tools just running git puts
up the "install the command line developer tools" window. Standard library only.
"""
import functools
import os
import subprocess
import time
from pathlib import Path

VERSION = "0.2.0"
HERE = Path(__file__).resolve().parent


def in_a_repository(folder):
    """Is there a .git (a folder, or the file a worktree or submodule has) in `folder` or above it? Found by looking,
    without running git."""
    try:
        start = Path(folder).resolve()
        return any((d / ".git").exists() for d in (start, *start.parents))
    except OSError:
        return False


def _git(folder, *args):
    """git's answer about `folder`, or None when it can't say."""
    try:
        r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=10, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


@functools.lru_cache(maxsize=None)
def info(folder=HERE):
    """{"version", "build", "commit", "changed", "short", "full"}. `build` and `commit` are None when unknown. Read
    once: it describes the app as it was started."""
    last = _git(folder, "log", "-1", "--format=%ct %h", "--", ".") if in_a_repository(folder) else None
    build = commit = None
    changed = False
    if last:
        stamp, commit = last.split()
        build = time.strftime("%Y%m%d.%H%M", time.gmtime(int(stamp)))
        changed = bool(_git(folder, "status", "--porcelain", "--untracked-files=no", "--", "."))
    short = f"{VERSION} build {build}" if build else f"{VERSION} (build unknown)"
    if changed:
        short += " + local changes"
    full = short + (f" (commit {commit})" if commit else "")
    return {"version": VERSION, "build": build, "commit": commit, "changed": changed, "short": short, "full": full}
