"""appversion.py: the version the app shows."""
import os
import re
import subprocess

from conftest import ROOT, run_cli
from test_app import call, server  # noqa: F401  (the app fixture)

import appversion


def git(folder, *args, when=None):
    env = {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {}
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=none", *args],
                   check=True, capture_output=True, env={**os.environ, **env})


def test_the_release_matches_the_changelog():
    newest = re.search(r"^## \[([\d.]+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert newest.group(1) == appversion.VERSION


def test_the_build_is_the_last_commits_time_in_utc_and_the_same_after_publishing(tmp_path):
    mono = tmp_path / "mono"
    (mono / "sub" / "app").mkdir(parents=True)
    git(mono, "init", "-q")
    (mono / "sub" / "app" / "a.py").write_text("1\n")
    git(mono, "add", "-A")
    git(mono, "commit", "-qm", "app", when="2026-11-29T14:32:05-0500")
    (mono / "other.txt").write_text("x\n")                                  # a later commit elsewhere doesn't count
    git(mono, "add", "-A")
    git(mono, "commit", "-qm", "other", when="2026-11-30T09:00:00+0000")
    here = appversion.info(mono / "sub" / "app")
    assert here["short"] == "0.2.0 build 20261129.1932" and not here["changed"]
    assert here["full"] == f"{here['short']} (commit {here['commit']})"
    git(mono, "subtree", "split", "--prefix=sub/app", "-b", "published")     # as context-notes_publish does
    friend = tmp_path / "friend"
    subprocess.run(["git", "clone", "-q", "-b", "published", str(mono), str(friend)], check=True, capture_output=True)
    theirs = appversion.info(friend)
    assert theirs["short"] == here["short"]
    (mono / "sub" / "app" / "a.py").write_text("2\n")
    appversion.info.cache_clear()
    assert appversion.info(mono / "sub" / "app")["short"] == "0.2.0 build 20261129.1932 + local changes"


def test_without_git_the_build_is_unknown(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert appversion.info(tmp_path)["full"] == "0.2.0 (build unknown)"
    monkeypatch.setattr(appversion.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert appversion.info(tmp_path / "nowhere")["build"] is None


def test_the_page_and_the_command_line_say_which_version(server):  # noqa: F811
    _, info = call(server, "/api/info")
    assert info["version"] == appversion.info()
    r = run_cli("app.py", "--version")
    assert r.returncode == 0 and r.stdout.strip() == f"Context Notes {appversion.info()['full']}"


def test_git_is_only_run_inside_a_repository(tmp_path, monkeypatch):
    """A downloaded zip has no .git: on a Mac without the developer tools, just running git puts up a window asking
    to install them, at every start."""
    ran = []
    real = appversion.subprocess.run
    monkeypatch.setattr(appversion.subprocess, "run", lambda cmd, **k: ran.append(cmd) or real(cmd, **k))
    unzipped = tmp_path / "context-notes-main"
    unzipped.mkdir()
    assert not appversion.in_a_repository(unzipped)
    assert appversion.info(unzipped)["full"] == "0.2.0 (build unknown)" and ran == []
    inside = tmp_path / "repo" / "sub" / "app"
    inside.mkdir(parents=True)
    git(tmp_path / "repo", "init", "-q")
    assert appversion.in_a_repository(inside) and appversion.in_a_repository(tmp_path / "repo")
    assert appversion.info(inside)["build"] is None and ran                     # asked (no commits yet: still unknown)
    (tmp_path / "worktree").mkdir()
    (tmp_path / "worktree" / ".git").write_text("gitdir: elsewhere\n")           # a worktree's .git is a file
    assert appversion.in_a_repository(tmp_path / "worktree")
