#!/usr/bin/env python3
"""
jobqueue.py - the app's queue: runs lined up to go one after another with nobody watching. Used by app.py.
Created 2026-11-29.

Each item is one context_notes.py run, with its options fixed when it was added. The queue is kept in
~/.config/context-notes/queue.json, and each item's output in queue-logs/<id>.log beside it. Items run with
--queued (context_notes.py): the Claude plan only, no questions, and the safe answer where one is needed.

An item is "waiting", "running", "done" or "attention" (something to look at; "Try again" makes it waiting).
The queue pauses by itself when the plan can't go on (its weekly stop, signed out), and a cancelled or interrupted
item goes back to waiting. It never starts by itself: not after the app restarts, either. Standard library only.
"""
import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import fileio
import workfiles

POLL = 0.5                # seconds between looks at the running item
STATES = ("waiting", "running", "done", "attention")
READ_TRIES = 4            # looks at queue.json before giving up on a read error (a busy disk, a share that blinked)
READ_WAIT = 0.25          # seconds between them
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")      # an item's id: it names its log file, so nothing that could be a path


class QueueUnreadable(OSError):
    """queue.json is there but couldn't be read just now. The file is left as it is."""


def folder():
    return fileio.config_dir()


def log_path(item_id):
    return folder() / "queue-logs" / f"{item_id}.log"


def clean_item(item):
    """A queue item from the file as the rest of this module needs it, or None when it can't be run or shown: no
    usable id, path or arguments. Anything else that's missing or odd is put right: an unknown state becomes
    "attention" (never "waiting": nothing starts that wasn't asked for)."""
    if not isinstance(item, dict):
        return None
    item_id, path, args = item.get("id"), item.get("path"), item.get("args")
    if not (isinstance(item_id, str) and ID.fullmatch(item_id) and isinstance(path, str) and path
            and isinstance(args, list) and args and all(isinstance(a, str) for a in args)):
        return None
    out = {"label": "", "added": None, "started": None, "finished": None, "message": None, "videos": [], **item}
    if out.get("state") not in STATES:
        out.update(state="attention", message="The queue's file didn't say where this one had got to. Press Try again "
                                              "to run it (finished videos are skipped).")
    if not isinstance(out["label"], str):
        out["label"] = ""
    if not (out["message"] is None or isinstance(out["message"], str)):
        out["message"] = None
    videos = out["videos"] if isinstance(out["videos"], list) else []
    out["videos"] = [v for v in videos if isinstance(v, dict) and isinstance(v.get("path"), str)
                     and isinstance(v.get("result"), str)]
    return out


class KeepAwake:
    """Keeps a Mac from sleeping while the queue runs (caffeinate: idle sleep, and on mains power system sleep
    too). It ends with this app even if the app is killed (-w). Elsewhere it does nothing, and says so (`on`)."""

    def __init__(self):
        self.proc = None

    def start(self):
        tool = shutil.which("caffeinate") if sys.platform == "darwin" else None
        if tool and not self.on:
            try:
                self.proc = subprocess.Popen([tool, "-i", "-s", "-w", str(os.getpid())])
            except OSError:
                self.proc = None

    def stop(self):
        if self.on:
            self.proc.terminate()
            self.proc.wait()
        self.proc = None

    @property
    def on(self):
        return self.proc is not None and self.proc.poll() is None


@contextlib.contextmanager
def only_runner():
    """Yields True while this process is the one allowed to run the queue (a second copy of the app gets False)."""
    path = folder() / "queue.lock"
    workfiles.make_dirs(path.parent)
    with open(path, "a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class Queue:
    """`launch(item)` starts an item's run and returns its Job (app.Job), or None while another run is going.
    `gate` is the app's lock: `active` only changes while it's held, so the app can't start a run in between."""

    def __init__(self, launch, gate):
        self.launch, self.gate = launch, gate
        self.lock = threading.RLock()
        self.active = False                   # the runner thread is going
        self.pausing = False                  # stop after the item that's running
        self.paused_why = None
        self.job = None
        self.awake = KeepAwake()
        self.thread = None
        self.problem = None                   # what the file had that couldn't be used, for the page
        try:
            self.recover()
        except OSError as e:                  # the app still starts; the page says why the queue is empty
            self.problem = str(e)

    # ------------------------------------------------------------ the file
    def _load(self):
        """The items in queue.json, each one usable (clean_item). Call with self.lock held.
        - No file: no items.
        - It can't be read just now (a disk error): tried a few times, then QueueUnreadable. The file is left alone,
          so the queue isn't lost to a passing error.
        - It isn't a queue file (damaged): moved aside as queue.json.bak, and the queue starts empty.
        - Some items can't be used: a copy of the file is kept as queue.json.bak, they're left out, and the file is
          written again without them. `problem` says what happened."""
        path = folder() / "queue.json"
        text = None
        for attempt in range(READ_TRIES):
            try:
                text = path.read_bytes()
                break
            except FileNotFoundError:
                return []
            except OSError as e:
                if attempt == READ_TRIES - 1:
                    raise QueueUnreadable(f"Couldn't read the queue's file ({path}): {e.strerror or e}. Nothing in it "
                                          "was changed. Check that the disk is there, then try again.") from None
                time.sleep(READ_WAIT)
        try:
            items = json.loads(text.decode("utf-8"))["items"]
            if not isinstance(items, list):
                raise TypeError("items isn't a list")
        except (ValueError, KeyError, TypeError):
            try:                              # keep what can't be understood, rather than write over it
                kept = fileio.unique_backup(path)
                path.replace(kept)
                self.problem = f"The queue's file was damaged, so the queue starts empty. The old file is kept as {kept}."
            except OSError:
                pass
            return []
        good = [c for c in map(clean_item, items) if c is not None]
        seen, unique = set(), []
        for item in good:                     # one item per id: an id names the item for Remove and its log
            if item["id"] not in seen:
                seen.add(item["id"])
                unique.append(item)
        if unique != items:
            dropped = len(items) - len(unique)
            try:
                kept = fileio.unique_backup(path)
                kept.write_bytes(text)
                self._save(unique)
            except OSError:                   # can't tidy the file now: the good items are still used
                kept = None
            if dropped:
                self.problem = (f"{dropped} item{'s' if dropped != 1 else ''} in the queue's file couldn't be read and "
                                f"{'were' if dropped != 1 else 'was'} left out. Add {'them' if dropped != 1 else 'it'} "
                                "again from the form." + (f" The file as it was is kept as {kept}." if kept else ""))
        return unique

    def _save(self, items):
        fileio.write_text_safely(folder() / "queue.json", json.dumps({"items": items}, indent=1) + "\n")

    def _update(self, item_id, **fields):
        with self.lock:
            items = self._load()
            for item in items:
                if item["id"] == item_id:
                    item.update(fields)
            self._save(items)

    def recover(self):
        """An item still "running" when no copy of the app is running the queue was cut off: back to waiting."""
        with self.lock:
            if not (folder() / "queue.json").exists():
                return
            with only_runner() as mine:
                if not mine:
                    return
                items = self._load()
                cut = [i for i in items if i["state"] == "running"]
                for item in cut:
                    item.update(state="waiting",
                                message="The app stopped while this was running. It picks up when the queue starts.")
                if cut:
                    self._save(items)

    # ------------------------------------------------------------ what the page asks for
    def view(self):
        """`job_running`: the queue's run is really going now. An item still says "running" for a moment after its
        run ends (until its result is written), so the page goes by this before it follows a run's output."""
        with self.lock:
            try:
                items, unreadable = self._load(), {}
            except QueueUnreadable as e:          # "error": the page keeps the list it has until the file is back
                items, unreadable = [], {"error": str(e)}
            return {"items": [{k: v for k, v in i.items() if k != "args"} for i in items],
                    "active": self.active, "pausing": self.pausing, "paused_why": self.paused_why,
                    "job_running": bool(self.job and self.job.running), "problem": self.problem,
                    "awake": self.awake.on, "can_stay_awake": sys.platform == "darwin", **unreadable}

    def add(self, path, label, args):
        """(True, the new item), or (False, why not)."""
        with self.lock:
            items = self._load()
            if any(i["args"] == args and i["state"] in ("waiting", "running") for i in items):
                return False, "That's already in the queue with the same choices."
            item = {"id": secrets.token_hex(6), "path": str(path), "label": label, "args": args, "state": "waiting",
                    "added": int(time.time()), "started": None, "finished": None, "message": None, "videos": []}
            self._save([*items, item])
            self.problem = None               # read by now, and the queue is in use again
            return True, item

    def remove(self, item_id):
        with self.lock:
            items = self._load()
            if any(i["id"] == item_id and i["state"] == "running" for i in items):
                return False
            self._save([i for i in items if i["id"] != item_id])
            self._forget([i["id"] for i in items if i["id"] == item_id])
            return True

    def _forget(self, ids):
        """Delete the output kept for items that have left the queue."""
        for item_id in ids:
            try:
                log_path(item_id).unlink()
            except OSError:                   # never written, or already gone
                pass

    def retry(self, item_id):
        with self.lock:
            items = self._load()
            for item in items:
                if item["id"] == item_id and item["state"] == "attention":
                    item.update(state="waiting", message=None, videos=[], started=None, finished=None)
                    self._save(items)
                    return True
            return False

    def clear_done(self):
        with self.lock:
            items = self._load()
            self._save([i for i in items if i["state"] != "done"])
            self._forget([i["id"] for i in items if i["state"] == "done"])

    def start(self):
        """(True, None), or (False, why not). Also takes back a pause asked for while an item runs."""
        old = self.thread
        if old and not self.active:           # let a queue that just ended let go of its lock (outside the gate)
            old.join(10)
        with self.gate, self.lock:
            if self.active:
                self.pausing, self.paused_why = False, None
                return True, None
            if not any(i["state"] == "waiting" for i in self._load()):
                return False, "Nothing in the queue is waiting."
            self.active, self.pausing, self.paused_why = True, False, None
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
            return True, None

    def pause(self):
        """Let the running item finish, then stop."""
        with self.lock:
            if self.active:
                self.pausing, self.paused_why = True, "Paused at your request."

    def stop_now(self, why):
        """Pause, and cancel the running item (it goes back to waiting and picks up later)."""
        with self.lock:
            if not self.active:
                return False
            self.pausing, self.paused_why = True, why
            job = self.job
        if job:
            job.cancel()
        return True

    def shutdown(self, timeout=20):
        """The app is closing: cancel, and wait for the item to keep what it has."""
        if not self.stop_now("The app was closed."):
            return
        self.thread.join(timeout)
        job = self.job
        if job and job.running:
            getattr(job, "kill", job.proc.kill)()     # app.Job.kill: the run and everything it started
            self.thread.join(5)
        self.awake.stop()

    # ------------------------------------------------------------ running
    def _run(self):
        try:
            with only_runner() as mine:
                if not mine:
                    self.paused_why = "Another copy of Context Notes is running the queue."
                    return
                self.awake.start()
                while True:
                    with self.gate, self.lock:
                        item = next((i for i in self._load() if i["state"] == "waiting"), None)
                        if self.pausing or item is None:
                            self.active = False       # under the gate: nothing slips in
                            return
                    self._run_item(item)
        except Exception as e:                        # a full disk, say: stop and say so, never loop
            self.paused_why = f"The queue stopped: {e}"
            if self.job and self.job.running:         # nothing is watching it now
                self.job.cancel()
        finally:
            self.awake.stop()
            with self.gate, self.lock:
                if self.thread is threading.current_thread():
                    self.active, self.pausing, self.job = False, False, None

    def _run_item(self, item):
        if not Path(item["path"]).exists():
            self._update(item["id"], state="attention", finished=int(time.time()),
                         message=f"Can't find {item['path']}. If it's on a network share, mount it, then press Try "
                                 f"again.")
            return
        job = None
        while job is None:
            with self.gate:
                if self.pausing:
                    return
                job = self.launch(item)
                self.job = job
            if job is None:                           # another run is still finishing
                time.sleep(POLL)
        try:
            self._follow(item, job)
        except Exception as e:                        # the log can't be opened, the file can't be written: nothing is
            if job.running:                           # watching the run now, so it stops, and the item waits
                job.cancel()
            try:
                self._update(item["id"], state="waiting", finished=int(time.time()),
                             message=f"The queue stopped while this was running: {e}. It picks up when the queue starts.")
            except Exception:                         # still can't write: recover() puts it right at the next start
                pass
            raise
        finally:
            with self.lock:
                self.job = None

    def _follow(self, item, job):
        """Watch an item's run to its end, keeping its output, then write down how it went."""
        self._update(item["id"], state="running", started=int(time.time()), finished=None, message=None, videos=[])
        log = log_path(item["id"])
        workfiles.make_dirs(log.parent)
        seen, videos, reviews, plan_stop, asked, last = 0, {}, {}, None, None, ""
        with open(log, "w", encoding="utf-8") as out:
            while True:
                view = job.view(seen)
                seen = view["next"]
                for entry in view["items"]:
                    if "text" in entry:
                        out.write(entry["text"] + "\n")
                        last = entry["text"].strip() or last
                        continue
                    ev = entry["event"]
                    if ev["type"] == "video-result":
                        videos[ev["path"]] = {"path": ev["path"], "result": ev["result"], "reason": ev.get("reason")}
                    elif ev["type"] == "review":
                        reviews[ev["path"]] = ev["reason"]
                    elif ev["type"] == "plan-stop":
                        plan_stop = ev["reason"]
                out.flush()
                if view["pending"] and view["running"] and asked is None:    # --queued asks nothing: a safety net
                    asked = view["pending"].get("text") or view["pending"].get("id")
                    job.cancel()
                if not view["running"]:
                    break
                time.sleep(POLL)
        for path, reason in reviews.items():
            videos[path] = {"path": path, "result": "review", "reason": reason}
        done = {"videos": list(videos.values()), "finished": int(time.time())}
        if asked:
            self._update(item["id"], state="attention", message=f"It asked a question nobody could answer: {asked}",
                         **done)
        elif view["returncode"] == 0 and not reviews:       # finished, even if a cancel came too late to matter
            self._update(item["id"], state="done", message=None, **done)
        elif plan_stop:
            with self.lock:
                self.pausing, self.paused_why = True, plan_stop
            self._update(item["id"], state="waiting", message=plan_stop, **done)
        elif view["cancelled"]:
            self._update(item["id"], state="waiting", message="Cancelled. It picks up when the queue starts again.",
                         **done)
        else:
            wrong = [v for v in videos.values() if v["result"] in ("held", "stopped", "review")]
            message = (f"{len(wrong)} video(s) need a look." if wrong else last or "It stopped without saying why.")
            self._update(item["id"], state="attention", message=message, **done)
