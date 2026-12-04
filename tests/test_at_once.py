"""Several videos at once (context_notes.py --at-once, 2026-12-01): only in runs that ask nothing, each video a run of
its own, and no more started once the plan can't go on. No network, no real Claude Code."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import claude_calls, make_srt, needs_ffmpeg, place, run_cli
from test_app import call, clip, server  # noqa: F401  (the app fixtures)
from test_queue import add, finish, logs

import app
import cli_common
import context_notes
import jobqueue
import prompts
import settings
import usage


def options(**kw):
    return SimpleNamespace(**{"at_once": 3, "only": None, "resync": False, "yes": True, "queued": False, "pace": 0,
                              "route": "plan", "api_fallback": 0.0, "wait_for_reset": False, **kw})


VIDEOS = [Path(f"/shows/ep{i}.mkv") for i in range(1, 6)]


# ---------------------------------------------------------------- when it applies
def test_off_unless_asked_for_and_only_when_nobody_is_asked(capsys):
    assert context_notes.at_once(options(), VIDEOS) == 3
    assert context_notes.at_once(options(at_once=10), VIDEOS) == 5            # never more than there are
    assert context_notes.at_once(options(at_once=1), VIDEOS) == 1
    assert context_notes.at_once(options(), VIDEOS[:1]) == 1
    assert context_notes.at_once(options(only="/shows/ep1.mkv"), VIDEOS) == 1  # a video of such a run: never again
    assert context_notes.at_once(options(resync=True), VIDEOS) == 1
    assert not capsys.readouterr().out
    assert context_notes.at_once(options(yes=False), VIDEOS) == 1             # questions would come several at once
    assert "only for runs that ask nothing" in capsys.readouterr().out


def test_the_setting_is_off_with_three_ready_and_ten_the_most(home):
    assert settings.BUILT_IN["at_once"] is False and settings.BUILT_IN["at_once_videos"] == 3
    assert settings.cli_defaults()["at_once"] == 1
    settings.save({"at_once_videos": 4})
    assert settings.cli_defaults()["at_once"] == 1                            # a number alone turns nothing on
    settings.save({"at_once": True})
    assert settings.cli_defaults()["at_once"] == 4
    for bad in (1, 11, 2.5, True, "3"):
        with pytest.raises(ValueError):
            settings.check("at_once_videos", bad)
    assert settings.check("at_once_videos", 10) == 10
    assert not {"at_once", "at_once_videos"} & app.REMOTE_SETTINGS            # it decides what is spent: this computer only


@pytest.mark.parametrize("text, ok", [("1", 1), ("3", 3), ("10", 10), ("0", None), ("11", None), ("2.5", None)])
def test_at_once_takes_a_whole_number_up_to_ten(text, ok):
    if ok is None:
        with pytest.raises(Exception):
            cli_common.at_once_arg(text)
    else:
        assert cli_common.at_once_arg(text) == ok


def test_the_warning_names_what_is_spent():
    plan = context_notes.at_once_warning(3, options())
    assert "up to 3 videos at once" in plan and "Claude plan about 3 times as fast" in plan and "can go past" in plan
    assert "API credit" not in plan
    assert "API credits about 4 times" in context_notes.at_once_warning(4, options(route="api"))
    assert "the API credit allowed" in context_notes.at_once_warning(2, options(api_fallback=5.0))


# ---------------------------------------------------------------- the runner, with stand-in videos
class Video:
    """A stand-in for one video's run: prints `lines` after `gate` opens, then ends with `code`."""
    live, most = 0, 0
    lock = threading.Lock()

    def __init__(self, lines, code=0, gate=None):
        self.code, self.gate = code, gate
        self.stdout = self._out(lines)
        with Video.lock:
            Video.live += 1
            Video.most = max(Video.most, Video.live)

    def _out(self, lines):
        if self.gate:
            self.gate.wait(10)
        time.sleep(0.05)
        yield from lines
        with Video.lock:
            Video.live -= 1

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        pass


def event(kind, **fields):
    return prompts.PREFIX + json.dumps({"v": 1, "type": kind, **fields}) + "\n"


@pytest.fixture
def together(monkeypatch, capsys):
    """run(videos, opts, count, script) -> (results, what was printed, the order videos started in). `script` gives
    each video's lines and exit code."""
    monkeypatch.setenv(prompts.ENV, "json")
    Video.live = Video.most = 0

    def run(videos, opts, count, script):
        started = []

        def start(video, child_args):
            started.append(video)
            lines, code = script(video)
            return Video(lines, code)
        results = context_notes.run_together(videos, opts, ["folder", "--yes"], count, start=start)
        return results, capsys.readouterr().out, started
    return run


def test_videos_run_side_by_side_in_order_and_each_line_says_whose_it_is(together):
    def script(video):
        return [f"working on {video.name}\n", "\n", event("progress", task="frames", done=1, total=2),
                event("usage", route="plan"), event("video-result", path=str(video), result="ready")], 0
    results, out, started = together(VIDEOS, options(), 3, script)
    assert results == dict.fromkeys(VIDEOS, "ready") and started == VIDEOS
    assert 2 <= Video.most <= 3                                               # several at once, never more than asked
    assert "Working on up to 3 videos at once" in out
    assert "[1] working on ep1.mkv" in out and "[5] working on ep5.mkv" in out
    assert "=== [2] ep2.mkv  (2 of 5) ===" in out and "[5] ep5.mkv: ready (" in out
    assert out.count("finished)") == 5 and "(5 of 5 finished)" in out
    events = [json.loads(ln[len(prompts.PREFIX):]) for ln in out.splitlines() if ln.startswith(prompts.PREFIX)]
    kinds = [e["type"] for e in events]
    assert kinds.count("video") == 5 and kinds.count("video-result") == 5 and kinds.count("usage") == 5
    assert "progress" not in kinds                                            # several bars at once mean nothing
    assert context_notes.summary(VIDEOS, results) == 0


def test_a_video_that_stops_doesnt_stop_the_others(together):
    def script(video):
        if video == VIDEOS[1]:
            return [event("video-result", path=str(video), result="stopped", reason="No subtitles.")], 0
        if video == VIDEOS[2]:
            return ["Traceback: something broke\n"], 1                        # ended without a result
        return [event("video-result", path=str(video), result="done")], 0
    results, out, started = together(VIDEOS, options(), 2, script)
    assert started == VIDEOS
    assert [results[v] for v in VIDEOS] == ["done", "stopped", "stopped", "done", "done"]
    assert "ended without a result (exit code 1)" in out and "[3] Traceback: something broke" in out
    assert context_notes.summary(VIDEOS, results) == 1


def test_when_the_plan_cant_go_on_no_more_videos_start(together):
    now = time.time()

    def script(video):
        usage.write_session({"rate_limits": {"five_hour": {"used_percentage": 95, "resets_at": now + 3600},
                                             "seven_day": {"used_percentage": 20, "resets_at": now + 86400}}})
        return [event("video-result", path=str(video), result="stopped", reason="The session is full.")], 0
    results, out, started = together(VIDEOS, options(), 2, script)
    assert started == VIDEOS[:2] and set(results) == set(VIDEOS[:2])          # the two running; the rest never start
    assert "5-hour session is 95% used" in out and "3 video(s) not started yet wait" in out
    assert "run the same command again then" in out and '"plan-stop"' not in out
    assert context_notes.summary(VIDEOS, results) == 1


def test_a_queued_run_tells_the_queue_once_why_the_plan_stopped(together):
    def script(video):
        return [event("video-result", path=str(video), result="stopped", reason="x"),
                event("plan-stop", reason="Claude Code isn't signed in.")], 0
    results, out, started = together(VIDEOS, options(queued=True), 3, script)
    assert len(started) == 3
    assert out.count('"plan-stop"') == 1 and "Claude Code isn't signed in." in out


def test_ctrl_c_waits_for_the_videos_and_shows_their_last_lines(capsys):
    gate = threading.Event()
    waited = []

    class Slow(Video):
        def wait(self, timeout=None):
            waited.append(timeout)
            gate.set()                           # it keeps what it has, says so and ends
            return 130

    def start(video, child_args):
        if video == VIDEOS[1]:                   # Ctrl-C, with the first video running
            raise KeyboardInterrupt
        return Slow([f"Stopped. Kept the notes of {video.name}.\n"], gate=gate)
    with pytest.raises(KeyboardInterrupt):
        context_notes.run_together(VIDEOS[:2], options(), [], 2, start=start)
    out = capsys.readouterr().out
    assert waited and "Kept the notes of ep1.mkv" in out


# ---------------------------------------------------------------- whole runs (synthetic clips, the fake Claude Code)
def season(tmp_path, clip, names):  # noqa: F811
    folder = tmp_path / "Test Show" / "Season 1"
    folder.mkdir(parents=True)
    for name in names:
        place(clip, folder / f"{name}.mp4")
        make_srt(folder / f"{name}.srt", n=24)
    return folder


@needs_ffmpeg
def test_a_folder_run_with_yes_does_its_videos_at_once(tmp_path, clip, home, fake_claude):  # noqa: F811
    folder = season(tmp_path, clip, ["S01E01", "S01E02", "S01E03"])
    r = run_cli("context_notes.py", folder, "--yes", "--at-once", "3", "--offline", cwd=tmp_path, home_dir=home)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Working on up to 3 videos at once" in r.stdout
    assert all((folder / f"S01E0{i}.notes.ass").exists() for i in (1, 2, 3))
    assert "[3] Ready: play S01E03.mp4" in r.stdout and prompts.PREFIX not in r.stdout
    assert r.stdout.count("video(s)") == 1                                    # listed once, by the run itself
    assert [ln.split()[0] for ln in r.stdout.split("Summary:")[1].strip().splitlines()] == ["ready"] * 3
    films = {Path(c["cwd"]).name for c in claude_calls(fake_claude) if c.get("cwd")}
    assert len(claude_calls(fake_claude)) >= 3, films
    again = run_cli("context_notes.py", folder, "--yes", "--at-once", "3", "--offline", cwd=tmp_path, home_dir=home)
    assert again.returncode == 0 and again.stdout.count(": done (") == 3      # finished videos are skipped as ever


@needs_ffmpeg
def test_without_yes_a_folder_run_goes_one_at_a_time(tmp_path, clip, home, fake_claude):  # noqa: F811
    folder = season(tmp_path, clip, ["S01E01", "S01E02"])
    r = run_cli("context_notes.py", folder, "--at-once", "2", "--offline", "--status", cwd=tmp_path, home_dir=home)
    assert r.returncode == 0 and "at once" not in r.stdout                    # --status: nothing runs at all
    r = run_cli("context_notes.py", folder, "--at-once", "2", "--offline", cwd=tmp_path, home_dir=home)
    assert "only for runs that ask nothing" in r.stdout and "Working on up to" not in r.stdout


@needs_ffmpeg
def test_the_queue_uses_the_setting(server, tmp_path, clip, home, fake_claude, monkeypatch):  # noqa: F811
    monkeypatch.setattr(jobqueue.KeepAwake, "start", lambda self: None)
    folder = season(tmp_path, clip, ["S01E01", "S01E02"])
    settings.save({"at_once": True, "at_once_videos": 2})     # in the tests' own settings folder (usage_dir)
    assert add(server, folder)[0] == 200
    assert call(server, "/api/queue/start", {})[0] == 200
    view = finish(server)
    assert [i["state"] for i in view["items"]] == ["done"], logs(home)
    assert sorted(v["result"] for v in view["items"][0]["videos"]) == ["ready", "ready"]
    assert "Working on up to 2 videos at once" in logs(home)
    assert all((folder / f"S01E0{i}.notes.ass").exists() for i in (1, 2))
