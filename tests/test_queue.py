"""The app's queue (jobqueue.py) and context_notes.py --queued: runs that go one after another, nobody watching."""
import json
import os
import time
from types import SimpleNamespace

import pytest
from conftest import claude_calls, make_srt, needs_ffmpeg, place, run_cli
from test_app import call, clip, server  # noqa: F401  (the app fixtures)

import context_notes
import jobqueue
import prompts
import sending


@pytest.fixture(autouse=True)
def no_caffeinate(monkeypatch):
    """The tests don't keep this computer awake (test_a_mac_is_kept_awake fakes the tool itself)."""
    monkeypatch.setattr(jobqueue.KeepAwake, "start", lambda self: None)


def episode(tmp_path, clip, name):  # noqa: F811
    folder = tmp_path / "Shows" / name
    folder.mkdir(parents=True)
    place(clip, folder / f"{name}.mp4")
    make_srt(folder / f"{name}.srt", n=24)
    return folder / f"{name}.mp4"


def add(server, path, **form):  # noqa: F811
    return call(server, "/api/queue/add", {"path": str(path), "quality": "cheaper", "offline": True, **form})


def finish(server, timeout=180):  # noqa: F811
    """Wait for the queue to stop; its final view."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, r = call(server, "/api/queue")
        if not r["active"]:
            return r
        time.sleep(0.2)
    raise AssertionError("the queue didn't stop")


def logs(home):
    return "\n".join(p.read_text(encoding="utf-8")
                     for p in (home / ".config" / "context-notes" / "queue-logs").glob("*.log"))


def waiting_item(q, path, label="x"):
    ok, item = q.add(path, label, [str(path), "--queued"])
    assert ok, item
    return item


def make_queue():
    import threading
    return jobqueue.Queue(lambda item: None, threading.Lock())


# ---------------------------------------------------------------- adding
def test_what_gets_queued_is_fixed_and_plan_only(server, tmp_path, home):  # noqa: F811
    film = tmp_path / "film.mkv"
    film.write_bytes(b"")
    code, r = add(server, film, api_fallback=True, api_fallback_usd="50", wait_for_reset=False)
    assert code == 200, r
    stored = json.loads((home / ".config" / "context-notes" / "queue.json").read_text(encoding="utf-8"))["items"][0]
    args = stored["args"]
    assert args[0] == str(film) and args[-1] == "--queued"
    assert args[args.index("--api-fallback") + 1] == "0"                     # whatever the form said
    _, view = call(server, "/api/queue")
    assert "args" not in view["items"][0] and "no online subtitle search" in view["items"][0]["label"]
    code, r = add(server, film, api_fallback=False, wait_for_reset=False)
    assert code == 409 and "already in the queue" in r["error"]


@pytest.mark.parametrize("choice", ["redo", "research_again"])
def test_writing_again_cant_be_queued(server, tmp_path, choice):  # noqa: F811
    film = tmp_path / "film.mkv"
    film.write_bytes(b"")
    code, r = add(server, film, **{choice: True})
    assert code == 400 and "can't be queued" in r["error"]
    assert call(server, "/api/queue")[1]["items"] == []


@pytest.mark.parametrize("flag", ["--redo", "--resync", "--research-again"])
def test_queued_refuses_what_a_retry_would_do_twice(tmp_path, home, flag):
    extra = ["--behind-the-scenes"] if flag == "--research-again" else []
    r = run_cli("context_notes.py", tmp_path, "--queued", flag, *extra)
    assert r.returncode == 2 and "can't be queued" in r.stderr


def test_the_new_requests_need_the_key_and_an_idle_queue_says_so(server):  # noqa: F811
    assert call(server, "/api/queue", key=False)[0] == 403
    assert call(server, "/api/queue/start", {}, key=False)[0] == 403
    code, r = call(server, "/api/queue/start", {})
    assert code == 409 and "Nothing in the queue" in r["error"]


# ---------------------------------------------------------------- whole queues (the fake Claude Code: the plan route)
@needs_ffmpeg
def test_two_items_run_one_after_another_on_the_plan(server, tmp_path, clip, api, home, fake_claude):  # noqa: F811
    films = [episode(tmp_path, clip, n) for n in ("S01E01", "S01E02")]
    (home / ".config" / "context-notes").mkdir(parents=True, exist_ok=True)
    (home / ".config" / "context-notes" / "settings.json").write_text(       # none of this may reach a queued run
        json.dumps({"route": "api", "api_fallback": True, "yes_to_all": True}), encoding="utf-8")
    for film in films:
        assert add(server, film)[0] == 200
    assert call(server, "/api/queue/start", {})[0] == 200
    code, r = call(server, "/api/run", {"path": str(films[0])})
    assert code == 409 and "queue is running" in r["error"]
    view = finish(server)
    assert [i["state"] for i in view["items"]] == ["done", "done"], logs(home)
    assert [i["videos"][0]["result"] for i in view["items"]] == ["ready", "ready"]
    assert all(f.with_suffix(".notes.ass").exists() for f in films)
    assert claude_calls(fake_claude) and not api.calls, logs(home)            # the plan, never the API
    assert "(Yes to all questions)" not in logs(home)
    assert call(server, "/api/queue/clear", {})[0] == 200
    assert call(server, "/api/queue")[1]["items"] == []


@needs_ffmpeg
@pytest.mark.parametrize("mode", ["limit", "signed-out"])
def test_when_the_plan_cant_go_on_the_queue_pauses(server, tmp_path, clip, api, home, monkeypatch,  # noqa: F811
                                                   mode):
    monkeypatch.setenv("FAKE_CLAUDE_MODE", mode)
    monkeypatch.setenv("FAKE_CLAUDE_RATE", "none")            # no reset time given, so nothing to wait for
    for n in ("S01E01", "S01E02"):
        add(server, episode(tmp_path, clip, n))
    call(server, "/api/queue/start", {})
    view = finish(server)
    assert [i["state"] for i in view["items"]] == ["waiting", "waiting"], logs(home)
    assert view["paused_why"] and view["items"][0]["message"] == view["paused_why"]
    assert view["items"][1]["started"] is None and not api.calls
    monkeypatch.delenv("FAKE_CLAUDE_MODE")                                    # the plan has room again
    call(server, "/api/queue/start", {})
    view = finish(server)
    assert [i["state"] for i in view["items"]] == ["done", "done"], logs(home)


@needs_ffmpeg
def test_cancel_pauses_the_queue_and_the_item_waits(server, tmp_path, clip, monkeypatch, home):  # noqa: F811
    monkeypatch.setenv("FAKE_CLAUDE_MODE", "hang")
    for n in ("S01E01", "S01E02"):
        add(server, episode(tmp_path, clip, n))
    call(server, "/api/queue/start", {})
    deadline = time.time() + 120
    while time.time() < deadline:
        _, r = call(server, "/api/job?after=0")
        if any(i.get("event", {}).get("type") == "estimate" for i in r["items"]):
            break
        time.sleep(0.1)
    _, view = call(server, "/api/queue")
    code, r = call(server, "/api/queue/remove", {"id": view["items"][0]["id"]})
    assert code == 409 and "running" in r["error"]
    assert call(server, "/api/cancel", {})[1] == {"ok": True}
    view = finish(server, timeout=60)
    assert [i["state"] for i in view["items"]] == ["waiting", "waiting"], logs(home)
    assert view["paused_why"] == "Cancelled." and view["items"][1]["started"] is None


@needs_ffmpeg
def test_a_missing_video_needs_a_look_and_the_next_one_still_runs(server, tmp_path, clip, home):  # noqa: F811
    gone, there = episode(tmp_path, clip, "S01E01"), episode(tmp_path, clip, "S01E02")
    add(server, gone)
    add(server, there)
    gone.unlink()                                                             # the share dropped out, say
    call(server, "/api/queue/start", {})
    view = finish(server)
    assert [i["state"] for i in view["items"]] == ["attention", "done"], logs(home)
    assert "mount it" in view["items"][0]["message"]
    assert call(server, "/api/queue/retry", {"id": view["items"][0]["id"]})[0] == 200
    assert call(server, "/api/queue")[1]["items"][0]["state"] == "waiting"


# ---------------------------------------------------------------- the safe answers
def drifting(monkeypatch, tmp_path, offset):
    report = tmp_path / "analysis"
    report.mkdir()
    sync = {"offset": offset, "verdict": "run --align" if offset is not None else "unclear"}
    (report / "analysis.json").write_text(json.dumps({"sync": sync}), encoding="utf-8")
    ran = []
    monkeypatch.setattr(context_notes, "run", lambda cmd, cwd: ran.append(cmd) or 0)
    monkeypatch.setattr(context_notes.workfiles, "analysis", lambda video: report)
    return ran


@pytest.mark.parametrize("offset, why", [(1.5, "doesn't match"), (None, "couldn't be measured")])
def test_timing_that_needs_a_decision_is_held(monkeypatch, tmp_path, offset, why):
    ran = drifting(monkeypatch, tmp_path, offset)
    opts = SimpleNamespace(queued=True, yes=True, limit=None, align_model=None)
    with pytest.raises(context_notes.Hold, match=why):
        context_notes.check_sync(tmp_path / "f.mkv", tmp_path / "f.srt", "en", "en", False, opts)
    assert len(ran) == 1                                                      # measured, never re-timed


def test_the_timing_check_reports_and_moves_nothing(monkeypatch, tmp_path, capsys):
    ran = drifting(monkeypatch, tmp_path, 0.0)
    folder = context_notes.workfiles.analysis(None)
    (folder / "alignment.json").write_text('{"stretches": [1, 2]}', encoding="utf-8")
    notes = tmp_path / "notes.json"
    notes.write_text("{}", encoding="utf-8")
    monkeypatch.setenv(prompts.ENV, "json")
    opts = SimpleNamespace(queued=True, yes=True, limit=None, align_model=None, no_alignment_check=False,
                           check_alignment=True, window=10.0)
    srt = tmp_path / "f.srt"
    assert context_notes.alignment_step(tmp_path / "f.mkv", srt, notes, "en", "en", None, opts) == srt
    assert len(ran) == 1 and "--fix" not in ran[0]
    out = capsys.readouterr().out
    assert '"type": "review"' in out and "2 stretch(es)" in out


def test_a_step_notes_why_the_plan_stopped(monkeypatch, tmp_path):
    monkeypatch.delenv(sending.PLAN_STOP_ENV, raising=False)
    sending.note_plan_stop("full")                                            # not a queued run: nothing to write
    assert sending.noted_plan_stop() is None
    monkeypatch.setenv(sending.PLAN_STOP_ENV, str(tmp_path / "stop"))
    assert sending.noted_plan_stop() is None
    sending.note_plan_stop("The week is full.")
    assert sending.noted_plan_stop() == "The week is full."


# ---------------------------------------------------------------- the file, restarts and sleep
def test_an_item_cut_off_by_a_restart_waits_and_nothing_starts(home, tmp_path):
    q = make_queue()
    item = waiting_item(q, tmp_path)
    q._update(item["id"], state="running")
    again = make_queue()
    view = again.view()
    assert view["items"][0]["state"] == "waiting" and "app stopped" in view["items"][0]["message"]
    assert not view["active"]


def test_a_second_copy_of_the_app_leaves_a_running_queue_alone(home, tmp_path):
    q = make_queue()
    item = waiting_item(q, tmp_path)
    q._update(item["id"], state="running")
    with jobqueue.only_runner() as mine:
        assert mine
        other = make_queue()
        assert other.view()["items"][0]["state"] == "running"
        assert other.start() == (False, "Nothing in the queue is waiting.")
        waiting_item(other, tmp_path / "b")
        assert other.start()[0]
        other.thread.join(10)
    assert "Another copy" in other.paused_why and not other.active


def test_a_queue_file_that_cant_be_read_is_kept(home):
    path = home / ".config" / "context-notes" / "queue.json"
    path.parent.mkdir(parents=True)
    path.write_text("not json", encoding="utf-8")
    assert make_queue().view()["items"] == []
    assert path.with_name("queue.json.bak").read_text(encoding="utf-8") == "not json"


def test_a_mac_is_kept_awake(monkeypatch):
    monkeypatch.undo()                                                        # the real start()
    started = []

    class Fake:
        def __init__(self, cmd):
            started.append(cmd)
            self.stopped = False

        def poll(self):
            return 0 if self.stopped else None

        def terminate(self):
            self.stopped = True

        def wait(self):
            return 0

    monkeypatch.setattr(jobqueue.sys, "platform", "darwin")
    monkeypatch.setattr(jobqueue.shutil, "which", lambda name: "/usr/bin/caffeinate")
    monkeypatch.setattr(jobqueue.subprocess, "Popen", Fake)
    awake = jobqueue.KeepAwake()
    awake.start()
    awake.start()
    assert started == [["/usr/bin/caffeinate", "-i", "-s", "-w", str(os.getpid())]] and awake.on
    awake.stop()
    assert not awake.on
    monkeypatch.setattr(jobqueue.sys, "platform", "linux")
    awake.start()
    assert len(started) == 1 and not awake.on


# ---------------------------------------------------------------- a file that's hard to read, and what's left behind
class FakeJob:
    """A run for the queue to watch: going until it's cancelled."""

    def __init__(self):
        self.running, self.cancelled = True, False

    def view(self, after=0):
        return {"items": [], "next": 0, "running": self.running, "returncode": None if self.running else 130,
                "cancelled": self.cancelled, "pending": None}

    def cancel(self):
        self.running, self.cancelled = False, True
        return True


def queue_file(home):
    return home / ".config" / "context-notes" / "queue.json"


def failing_reads(monkeypatch, times):
    """queue.json can't be read the next `times` times (a disk that blinked)."""
    left = [times]
    real = jobqueue.Path.read_bytes

    def read_bytes(self):
        if self.name == "queue.json" and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "Permission denied")
        return real(self)
    monkeypatch.setattr(jobqueue.Path, "read_bytes", read_bytes)
    monkeypatch.setattr(jobqueue, "READ_WAIT", 0)
    return left


def test_a_passing_read_error_doesnt_lose_the_queue(home, tmp_path, monkeypatch):
    q = make_queue()
    waiting_item(q, tmp_path)
    before = queue_file(home).read_text(encoding="utf-8")
    failing_reads(monkeypatch, 2)
    assert len(q.view()["items"]) == 1                                         # tried again, and there it is
    left = failing_reads(monkeypatch, 10 ** 6)
    view = q.view()
    assert "Couldn't read the queue's file" in view["error"] and "Nothing in it was changed" in view["error"]
    with pytest.raises(OSError, match="Couldn't read the queue's file"):
        q.add(tmp_path / "b", "x", [str(tmp_path / "b"), "--queued"])
    assert make_queue().problem.startswith("Couldn't read the queue's file")  # the app still starts
    left[0] = 0
    assert queue_file(home).read_text(encoding="utf-8") == before and not queue_file(home).with_name("queue.json.bak").exists()
    assert len(q.view()["items"]) == 1 and "error" not in q.view()


def test_the_page_is_told_when_the_queue_file_cant_be_read(server, tmp_path, monkeypatch):  # noqa: F811
    assert add(server, tmp_path)[0] == 200
    failing_reads(monkeypatch, 10 ** 6)
    for path in ("/api/queue/start", "/api/queue/clear", "/api/queue/remove"):
        code, r = call(server, path, {"id": "x"})
        assert code == 500 and "Couldn't read the queue's file" in r["error"], path
    code, r = add(server, tmp_path, effort="low")
    assert code == 500 and "Couldn't read the queue's file" in r["error"]


def test_items_that_cant_be_used_are_left_out_and_the_rest_kept(home, tmp_path):
    q = make_queue()
    good = waiting_item(q, tmp_path)
    data = json.loads(queue_file(home).read_text(encoding="utf-8"))
    no_state = {k: v for k, v in good.items() if k != "state"}
    no_state["id"] = "aaaaaaaaaaaa"
    odd = [no_state, {"id": "bbbbbbbbbbbb", "path": str(tmp_path), "state": "running"}, "junk",
           {**good, "id": "../../elsewhere"}, {**good, "id": "cccccccccccc", "args": "context_notes.py"}, dict(good)]
    queue_file(home).write_text(json.dumps({"items": data["items"] + odd}), encoding="utf-8")
    written = queue_file(home).read_text(encoding="utf-8")
    again = make_queue()                                                        # the app starts
    view = again.view()
    assert [(i["id"], i["state"]) for i in view["items"]] == [(good["id"], "waiting"), ("aaaaaaaaaaaa", "attention")]
    assert "Press Try again" in view["items"][1]["message"]
    assert "5 items in the queue's file couldn't be read" in view["problem"] and "queue.json.bak" in view["problem"]
    assert queue_file(home).with_name("queue.json.bak").read_text(encoding="utf-8") == written
    assert len(json.loads(queue_file(home).read_text(encoding="utf-8"))["items"]) == 2      # written again, clean
    assert again.retry("aaaaaaaaaaaa") and again.remove("aaaaaaaaaaaa") and again.remove(good["id"])
    again.clear_done()
    assert not queue_file(home).with_name("queue.json.bak2").exists()          # kept once, not at every look
    waiting_item(again, tmp_path)
    assert again.view()["problem"] is None                                      # said, and the queue is in use again


def test_a_file_that_isnt_a_queue_at_all_starts_empty(home):
    queue_file(home).parent.mkdir(parents=True)
    for text in ('{"items": 5}', "[]", '{"other": []}'):
        queue_file(home).write_text(text, encoding="utf-8")
        q = make_queue()
        assert q.view()["items"] == [] and "damaged" in q.view()["problem"]
        assert not queue_file(home).exists()


def test_when_the_log_cant_be_written_the_item_waits_and_can_be_removed(home, tmp_path, monkeypatch):
    import threading
    job = FakeJob()
    q = jobqueue.Queue(lambda item: job, threading.Lock())
    item = waiting_item(q, tmp_path)
    blocked = tmp_path / "a-file"
    blocked.write_text("x")
    monkeypatch.setattr(jobqueue, "log_path", lambda item_id: blocked / f"{item_id}.log")
    assert q.start()[0]
    q.thread.join(20)
    view = q.view()
    assert not view["active"] and "The queue stopped" in view["paused_why"]
    assert view["items"][0]["state"] == "waiting" and "The queue stopped while this was running" in view["items"][0]["message"]
    assert job.cancelled and q.job is None and not view["job_running"]          # nothing left running unwatched
    assert q.remove(item["id"]) and q.view()["items"] == []


def test_the_view_says_whether_the_run_is_really_going(home, tmp_path):
    import threading
    job = FakeJob()
    q = jobqueue.Queue(lambda item: job, threading.Lock())
    waiting_item(q, tmp_path)
    assert q.view()["job_running"] is False
    assert q.start()[0]
    deadline = time.time() + 10
    while time.time() < deadline and not q.view()["job_running"]:
        time.sleep(0.02)
    assert q.view()["job_running"] is True
    job.running = False                                    # the run has ended; the item may say "running" a moment more
    assert q.view()["job_running"] is False
    q.thread.join(20)
    assert not q.view()["active"]


def test_removing_and_clearing_delete_the_kept_output(home, tmp_path):
    q = make_queue()
    a, b, c = (waiting_item(q, tmp_path / n) for n in "abc")
    for item in (a, b, c):
        jobqueue.log_path(item["id"]).parent.mkdir(parents=True, exist_ok=True)
        jobqueue.log_path(item["id"]).write_text("output\n", encoding="utf-8")
    q._update(a["id"], state="done")
    q._update(b["id"], state="running")
    q.clear_done()
    assert not jobqueue.log_path(a["id"]).exists() and jobqueue.log_path(b["id"]).exists()
    assert not q.remove(b["id"]) and jobqueue.log_path(b["id"]).exists()       # running: neither goes
    assert q.remove(c["id"]) and not jobqueue.log_path(c["id"]).exists()
    assert q.remove("no-such-item")                                             # nothing to delete: fine


def test_cancel_also_stops_a_run_from_the_form_the_queue_was_waiting_behind(home, tmp_path):
    import app
    a = app.App()
    manual = FakeJob()
    a.job = manual                                         # a run from the form is going ...
    waiting_item(a.queue, tmp_path)
    assert a.queue.start()[0]                              # ... when the queue is started: its item waits for that run
    time.sleep(0.3)
    assert a.queue.active and a.queue.job is None and manual.running
    assert a.cancel() is True
    assert manual.cancelled and not manual.running         # the page's "Stopping…" ends
    a.queue.thread.join(20)
    view = a.queue.view()
    assert not view["active"] and view["paused_why"] == "Cancelled." and view["items"][0]["state"] == "waiting"
    assert a.cancel() is False                             # nothing left to cancel
