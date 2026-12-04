"""app.py, the page's local server: who may talk to it, what it shows, and whole runs driven over HTTP."""
import base64
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import assert_private, make_srt, needs_ffmpeg, place

import app
from test_embed import ASS, make_clips


@pytest.fixture
def server(api, home):
    s = app.make_server(0, api.url)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.app.queue.shutdown()
    job = s.app.job
    if job and job.running:
        job.cancel()
        job.proc.wait(timeout=30)
    s.shutdown()
    s.server_close()


def call(server, path, body=None, key=True, headers=None, raw=False):
    """(status, JSON or text) for one request, as the page would make it."""
    port = server.server_address[1]
    h = {"X-Key": server.app.token} if key else {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=h,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, text, hdrs = r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e:
        status, text, hdrs = e.code, e.read().decode(), e.headers
    if raw:
        return status, text, hdrs
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def run_job(server, answers, on_event=None, timeout=180):
    """Poll a run the way the page does, answering questions by id ('' = the default). Returns (state, events, log)."""
    deadline, after, events, texts = time.time() + timeout, 0, [], []
    while time.time() < deadline:
        _, r = call(server, f"/api/job?after={after}")
        for item in r["items"]:
            if "event" in item:
                events.append(item["event"])
                if on_event:
                    on_event(item["event"])
            else:
                texts.append(item["text"])
        after = r["next"]
        if r.get("pending"):
            call(server, "/api/answer", {"answer": answers.get(r["pending"]["id"], "")})
        if not r["running"]:
            return r, events, "\n".join(texts)
        time.sleep(0.1)
    raise AssertionError("the run didn't finish")


# ---------------------------------------------------------------- who may talk to it
def test_only_this_page_with_its_key(server):
    port = server.server_address[1]
    status, text, hdrs = call(server, f"/?k={server.app.token}", key=False, raw=True)
    assert status == 200 and "<title>Context Notes</title>" in text
    assert "default-src 'none'" in hdrs["Content-Security-Policy"] and hdrs["Referrer-Policy"] == "no-referrer"
    assert call(server, "/", key=False)[0] == 403                                       # no key in the address
    assert call(server, "/?k=wrong", key=False)[0] == 403
    assert call(server, "/api/info", key=False)[0] == 403
    assert call(server, "/api/info", headers={"X-Key": "wrong"})[0] == 403
    assert call(server, "/api/info", headers={"Host": f"evil.example:{port}"})[0] == 403    # DNS rebinding
    assert call(server, "/api/cancel", {}, headers={"Origin": "http://evil.example"})[0] == 403   # another site
    assert call(server, "/api/info", headers={"Host": f"localhost:{port}"})[0] == 200
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/cancel", data=b"x", method="POST",
                                 headers={"X-Key": server.app.token, "Content-Type": "text/plain"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 415                                                           # forms can't post here


def test_the_key_never_leaves_the_computer(server, api_key_file):
    status, text, _ = call(server, "/api/info", raw=True)
    info = json.loads(text)
    assert status == 200 and info["key"]["found"] and info["key"]["ends"] == "1234"
    assert "sk-ant-test-key" not in text


def test_saving_a_key(server, home):
    status, r = call(server, "/api/key", {"key": "sk-ant-from-the-page-9876"})
    path = home / ".config" / "context-notes" / "api-key"
    assert status == 200 and r["ok"] and r["key"]["ends"] == "9876", r
    assert path.read_text(encoding="utf-8") == "sk-ant-from-the-page-9876\n"
    assert_private(path)
    assert "sk-ant-from" not in json.dumps(r)
    _, r = call(server, "/api/key", {"key": "hunter2"})
    assert not r["ok"] and "doesn't look like an Anthropic API key" in r["message"]
    assert path.read_text(encoding="utf-8") == "sk-ant-from-the-page-9876\n"


def test_checking_a_key_is_free_and_says_whether_it_works(api_key_file, home):
    seen = []

    class Models(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.path)
            ok = self.headers.get("x-api-key") == "sk-ant-test-key-1234"
            self.send_response(200 if ok else 401)
            self.end_headers()
            self.wfile.write(b'{"data": []}')
    fake = ThreadingHTTPServer(("127.0.0.1", 0), Models)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    try:
        a = app.App(api_url=f"http://127.0.0.1:{fake.server_address[1]}/v1/messages")
        assert a.test_key()["ok"] and seen == ["/v1/models"]                              # lists models; sends nothing
        api_key_file.write_text("sk-ant-wrong\n")
        r = a.test_key()
        assert not r["ok"] and "refused" in r["message"]
    finally:
        fake.shutdown()
        fake.server_close()


# ---------------------------------------------------------------- choosing things
def test_browse_lists_folders_and_videos(server, tmp_path):
    films = tmp_path / "Films"
    (films / "Season 1").mkdir(parents=True)
    (films / ".hidden").mkdir()
    (films / "Film.mkv").write_bytes(b"")
    (films / "notes.txt").write_text("x")
    _, r = call(server, f"/api/browse?path={urllib.request.quote(str(films))}")
    assert r["path"] == str(films)
    assert [d["name"] for d in r["dirs"]] == ["Season 1"] and [v["name"] for v in r["videos"]] == ["Film.mkv"]
    assert r["videos"][0]["path"] == str(films / "Film.mkv")                      # full paths: no joining on the page
    assert any(p["label"] == "Home" for p in r["places"])
    _, r = call(server, f"/api/browse?path={urllib.request.quote(str(films / 'Film.mkv'))}")
    assert r["path"] == str(films)                                                       # a file: its folder
    _, r = call(server, "/api/browse?path=/no/such/place")
    assert r["path"] == str(Path.home())


def test_paths_as_people_paste_them(monkeypatch):
    assert app.clean_path('  "/Movies/Amélie.mkv" ') == Path("/Movies/Amélie.mkv")
    assert app.clean_path("~/Films", where="mac") == Path.home() / "Films"
    assert app.clean_path("") is None
    monkeypatch.setattr(app, "wslpath", lambda p, to_windows: "/mnt/d/Films/Amélie.mkv")
    assert app.clean_path(r"D:\Films\Amélie.mkv", where="wsl") == Path("/mnt/d/Films/Amélie.mkv")
    assert app.clean_path(r"D:\Films\Amélie.mkv", where="mac") == Path(r"D:\Films\Amélie.mkv")
    assert "sudo mount -t drvfs Z: /mnt/z" in app.missing_path_hint(r"Z:\Films", where="wsl")
    assert "File Explorer" in app.missing_path_hint(r"\\192.0.2.10\Movies\x.mkv", where="windows")
    assert app.missing_path_hint("/Users/x/film.mkv", where="mac") is None


def test_windows_drives_in_the_folder_browser(monkeypatch):
    if os.name != "nt":
        assert app.windows_drives() == []                                         # none outside Windows
    monkeypatch.setattr(app, "system", lambda: "windows")
    monkeypatch.setattr(app, "windows_drives", lambda: ["C:\\", "Y:\\"])
    shortcuts = app.places()
    assert {"label": "Y: drive", "path": "Y:\\"} in shortcuts and {"label": "C: drive", "path": "C:\\"} in shortcuts


def test_file_dialogs(monkeypatch):
    assert app.dialog_command("file", where="mac")[0] == "osascript"
    assert "choose folder" in app.dialog_command("folder", where="mac")[2]
    assert app.dialog_command("file", where="wsl")[0] == "powershell.exe"
    script = base64.b64decode(app.dialog_command("folder", where="wsl")[-1]).decode("utf-16-le")
    assert "FolderBrowserDialog" in script
    monkeypatch.setattr(app.shutil, "which", lambda name: None)
    assert app.dialog_command("file", where="linux") is None
    monkeypatch.setattr(app, "system", lambda: "linux")
    assert app.pick("file")["no_dialog"]
    monkeypatch.setattr(app.shutil, "which", lambda name: "/usr/bin/zenity" if name == "zenity" else None)
    assert app.dialog_command("folder", where="linux")[-1] == "--directory"


def test_the_form_becomes_safe_arguments(tmp_path):
    film = tmp_path / "film.mkv"
    film.write_bytes(b"")
    args = app.common_args({"path": str(film), "film_language": "fr", "limit": "5", "refine": False, "redo": True})
    assert args == [str(film), "--film-language", "fr", "--limit", "300", "--no-refine", "--redo"]
    for bad in ({"path": ""}, {"path": str(tmp_path / "missing.mkv")}, {"path": str(film), "limit": "soon"},
                {"path": str(film), "limit": "-2"}, {"path": str(film), "show": "--yes"}):
        with pytest.raises(app.BadRequest):
            app.common_args(bad)


# ---------------------------------------------------------------- VLC
def test_installing_the_vlc_extension(server, home):
    _, r = call(server, "/api/vlc/install", {})
    assert r["ok"] and r["vlc"] and all(v["current"] for v in r["vlc"]), r
    installed = Path(r["paths"][0])
    assert installed.read_bytes() == (app.HERE / "vlc" / "context_notes.lua").read_bytes()
    assert str(installed).startswith(str(home))


def test_opening_in_vlc(monkeypatch, tmp_path):
    video = tmp_path / "film.mkv"
    video.write_bytes(b"")
    monkeypatch.setattr(app.shutil, "which", lambda name: None)
    cmd, why = app.vlc_command(video, where="linux")
    assert cmd is None and "VLC isn't installed" in why
    monkeypatch.setattr(app.shutil, "which", lambda name: "/usr/bin/vlc" if name == "vlc" else None)
    assert app.vlc_command(video, where="linux")[0] == ["/usr/bin/vlc", str(video)]
    (tmp_path / "film.notes.ass").write_text("")
    assert app.vlc_command(video, where="linux")[0] == ["/usr/bin/vlc", f"--sub-file={tmp_path / 'film.notes.ass'}", str(video)]
    assert app.reveal_command(video, where="mac") == ["open", "-R", str(video)]


# ---------------------------------------------------------------- whole runs, as the page drives them
np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
from test_refine_notes import make_video  # noqa: E402


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip") / "synced.mp4"
    make_video(path)
    return path


@pytest.fixture
def episode(tmp_path, clip):
    folder = tmp_path / "Show" / "Season 1"
    folder.mkdir(parents=True)
    place(clip, folder / "S01E01 Pilot.mp4")
    return folder


def check_folder(server, body):
    """What the page gets for a folder: start the status check, then ask for its result until it's ready."""
    import time
    _, started = call(server, "/api/status", body)
    if "id" not in started:
        return started
    while True:
        _, r = call(server, f"/api/status?id={started['id']}")
        if not r.get("pending"):
            return r
        time.sleep(0.05)


@needs_ffmpeg
def test_status_of_a_folder(server, episode):
    make_srt(episode / "S01E01 Pilot.srt", n=24)
    r = check_folder(server, {"path": str(episode)})
    (v,) = r["videos"]
    assert v["name"] == "S01E01 Pilot.mp4" and not v["done"] and v["notes"] == 0 and v["subtitles"] == "S01E01 Pilot.srt"
    assert call(server, "/api/status?id=nothing-like-this")[1]["error"].startswith("That check isn't here")
    r = check_folder(server, {"path": str(episode / "nothing here")})
    assert "Can't find" in r["error"] or "Not found on" in r["error"]   # Windows adds a hint about network drives


@needs_ffmpeg
def test_a_whole_run_from_the_page(server, api, api_key_file, episode):
    from test_context_notes import both
    make_srt(episode / "S01E01 Pilot.srt", n=24)
    api.responder = both
    status, r = call(server, "/api/run", {"path": str(episode), "quality": "cheaper"})
    assert status == 200 and r["ok"], r
    assert call(server, "/api/run", {"path": str(episode)})[0] == 409                    # one run at a time
    state, events, log = run_job(server, {"generate.send": "y", "refine.send": "y", "alignment.check": "n"})
    assert state["returncode"] == 0 and not state["cancelled"], log
    assert [e["result"] for e in events if e["type"] == "video-result"] == ["ready"]
    assert {e["id"] for e in events if e["type"] == "question"} == {"generate.send", "refine.send", "alignment.check"}
    assert (episode / "S01E01 Pilot.notes.ass").exists()
    assert {c["body"]["model"] for c in api.calls} == {"claude-sonnet-5-5"}             # "Cheaper"
    r = check_folder(server, {"path": str(episode)})
    assert r["videos"][0]["done"] and r["videos"][0]["refined"] == "yes"


@needs_ffmpeg
def test_cancel_while_a_question_waits(server, api, api_key_file, episode):
    """Cancel while the cost question is on screen: on Windows the script is stuck reading the answer, so the app
    also sends it an empty line. Either way it stops, and nothing is sent."""
    make_srt(episode / "S01E01 Pilot.srt", n=24)
    call(server, "/api/run", {"path": str(episode)})
    deadline = time.time() + 120
    while time.time() < deadline:
        _, r = call(server, "/api/job?after=0")
        if (r.get("pending") or {}).get("id") == "generate.send":
            break
        assert r["running"], "\n".join(i.get("text", "") for i in r["items"])
        time.sleep(0.1)
    assert call(server, "/api/cancel", {})[1] == {"ok": True}
    state, _, log = run_job(server, {}, timeout=60)
    assert state["cancelled"] and state["returncode"] != 0 and not api.calls, log


@needs_ffmpeg
def test_cancel_from_the_page(server, api, api_key_file, episode):
    from test_context_notes import both
    from test_progress_and_cancel import LONG, held_after_first
    make_srt(episode / "S01E01 Pilot.srt", n=24, text=LONG)
    gate = threading.Event()
    api.responder = held_after_first(both, gate)
    call(server, "/api/run", {"path": str(episode)})
    sent = []

    def on_event(ev):
        if ev["type"] == "progress" and ev["task"] == "generate" and ev["done"] == 1 and not sent:
            sent.append(call(server, "/api/cancel", {})[1])
    try:
        state, _, log = run_job(server, {"generate.send": "y"}, on_event=on_event)
    finally:
        gate.set()
    assert sent == [{"ok": True}] and state["cancelled"] and state["returncode"] == 130, log
    assert (episode / "context-notes-files" / "S01E01 Pilot.mp4" / "notes-S01E01 Pilot.partial.json").exists()
    assert {c["body"]["model"] for c in api.calls} == {"claude-opus-5-5"}               # "Best" is the default


def test_tidy_lists_then_moves(server, tmp_path):
    from test_workfiles import old_film
    films = tmp_path / "Films"
    old_film(films)
    code, r = call(server, "/api/tidy", {"path": str(films)})
    assert code == 200 and r["ok"] and r["done"] is None, r
    assert [v["video"] for v in r["videos"]] == [str(films / "Film.mkv")] and len(r["videos"][0]["items"]) == 7
    assert {"from": "Film analysis", "to": "analysis", "folder": True} in r["videos"][0]["items"]
    assert (films / "notes-Film.json").exists()                                    # listing moves nothing
    code, r = call(server, "/api/tidy", {"path": str(films), "move": True})
    assert code == 200 and r["done"] == {"type": "tidy-done", "v": 1, "moved": 7, "renamed": 0, "problems": []}, r
    assert (films / "context-notes-files" / "Film.mkv" / "notes-Film.json").exists()
    (films / "context-notes-files").rename(films / "context-notes")                # as a version before 0.2.0 left it
    code, r = call(server, "/api/tidy", {"path": str(films)})
    assert code == 200 and r["videos"] == [] and [(n["from"], n["to"], n["merge"]) for n in r["renames"]] == [
        (str(films / "context-notes"), str(films / "context-notes-files"), False)], r
    code, r = call(server, "/api/tidy", {"path": str(films), "move": True})
    assert code == 200 and r["done"] == {"type": "tidy-done", "v": 1, "moved": 0, "renamed": 1, "problems": []}, r
    assert (films / "context-notes-files" / "Film.mkv" / "notes-Film.json").exists() and not (films / "context-notes").exists()
    code, r = call(server, "/api/tidy", {"path": str(films / "nowhere")})
    assert code == 400 and "Choose a film or a folder" in r["error"]


@needs_ffmpeg
def test_embed_lists_then_runs_as_a_job(server, tmp_path):
    clips = make_clips(tmp_path / "clips")
    films = tmp_path / "Films"
    films.mkdir()
    shutil.copyfile(clips / "plain.mkv", films / "A.mkv")
    shutil.copyfile(clips / "plain.mp4", films / "B.mp4")
    for n in ("A", "B"):
        (films / f"{n}.notes.ass").write_text(ASS)
    code, r = call(server, "/api/embed", {"path": str(films)})
    assert code == 200 and r["ok"], r
    assert {Path(v["video"]).name: v["action"] for v in r["videos"]} == {"A.mkv": "add", "B.mp4": "skip"}
    assert not (films / "context-notes-files").exists()                                   # listing changes nothing
    code, r = call(server, "/api/embed", {"path": str(films / "nowhere")})
    assert code == 400 and "Choose a film or a folder" in r["error"]
    code, r = call(server, "/api/embed", {"path": str(films), "go": True})
    assert code == 200 and r["ok"], r
    server.app.job.proc.wait(timeout=120)
    code, view = call(server, "/api/job?after=0")
    types = [i["event"]["type"] for i in view["items"] if "event" in i]
    assert view["returncode"] == 0 and "embed-video" in types and "question" not in types, view
    assert any(i.get("event", {}).get("result") == "embedded" for i in view["items"])
    work = films / "context-notes-files"
    assert (work / "A.mkv" / "A.original.mkv").exists() and not (work / "B.mp4").exists()


@needs_ffmpeg
def test_backups_lists_then_deletes_the_kept_originals(server, tmp_path):
    from conftest import run_cli
    clips = make_clips(tmp_path / "clips")
    folder = tmp_path / "Show"
    folder.mkdir()
    shutil.copyfile(clips / "plain.mkv", folder / "Film.mkv")
    (folder / "Film.notes.ass").write_text(ASS, encoding="utf-8-sig")
    assert run_cli("embed.py", folder / "Film.mkv", "--yes", cwd=tmp_path).returncode == 0
    kept = folder / "context-notes-files" / "Film.mkv" / "Film.original.mkv"
    assert kept.exists()
    status, r = call(server, "/api/backups", {"path": str(folder)})
    assert status == 200 and [Path(b["path"]).name for b in r["backups"]] == ["Film.original.mkv"]
    assert kept.exists()                                       # listing deletes nothing
    status, r = call(server, "/api/backups", {"path": str(folder), "go": True})
    assert status == 200 and r.get("ok"), r
    state, _, log = run_job(server, {})
    assert state["returncode"] == 0, log
    assert not kept.exists() and (folder / "Film.mkv").exists()


def test_audience_offline_and_effort_are_passed_on():
    args = app.common_args({"path": str(Path.home()), "audience": "kids", "offline": True})
    assert args[args.index("--audience") + 1] == "kids" and "--offline" in args
    assert app.effort_args({"effort": "max"}) == ["--effort", "max"]
    assert app.effort_args({"effort": ""}) == []
    with pytest.raises(app.BadRequest):
        app.effort_args({"effort": "turbo"})


def test_the_defaults_page_saves_refuses_and_resets(server):
    status, r = call(server, "/api/settings", {"quality": "turbo"})
    assert status == 400 and "quality" in r["error"]
    status, r = call(server, "/api/settings", {"quality": "cheaper", "start_folder": "/Volumes/Media/Movies"})
    assert status == 200 and r["settings"]["quality"] == "cheaper"
    assert r["settings"]["start_folder"] == "/Volumes/Media/Movies"
    _, info = call(server, "/api/info")
    assert info["settings"]["quality"] == "cheaper" and info["settings"]["remember_start_folder"] is True
    status, r = call(server, "/api/settings", {"redo": True})                 # never a default
    assert status == 400
    _, r = call(server, "/api/settings/reset", {})
    assert r["settings"]["quality"] == "best" and r["settings"]["start_folder"] == ""


# ---------------------------------------------------------------- odd requests and things going wrong
def raw_post(server, path, headers, body=b""):
    """A POST with exactly these headers (urllib would put Content-Length right)."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    try:
        conn.putrequest("POST", path)
        for k, v in {"X-Key": server.app.token, "Content-Type": "application/json", **headers}.items():
            conn.putheader(k, v)
        conn.endheaders(body)
        r = conn.getresponse()
        return r.status, json.loads(r.read())
    finally:
        conn.close()


def test_odd_requests_get_an_answer_not_a_dropped_connection(server, tmp_path, monkeypatch, capfd):
    assert call(server, "/api/info", headers={"X-Key": "clé"})[0] == 403               # not ASCII: still just wrong
    assert call(server, "/?k=cl%C3%A9", key=False)[0] == 403
    for length in ("abc", "-1", "1.5", "+2"):
        status, r = raw_post(server, "/api/cancel", {"Content-Length": length})
        assert status == 400 and "Content-Length" in r["error"], length
    assert raw_post(server, "/api/cancel", {"Content-Length": str(app.MAX_BODY + 1)})[0] == 413
    for path in ("/api/tidy", "/api/embed", "/api/backups", "/api/run", "/api/rebuild-preview", "/api/queue/add"):
        status, r = call(server, path, {"path": 5})
        assert status == 400 and "Choose a film or a folder" in r["error"], path
    assert call(server, "/api/status", {"path": ["x"]})[1] == {"error": "Choose a film or a folder first."}
    assert call(server, "/api/vlc/open", {"path": {"a": 1}})[1]["ok"] is False
    assert call(server, "/api/job?after=soon")[0] in (200, 400)                         # 200: no job yet
    monkeypatch.setattr(app, "browse", lambda path: (_ for _ in ()).throw(RuntimeError("sk-ant-secret in /a/path")))
    status, r = call(server, "/api/browse?path=x")
    assert status == 500 and "RuntimeError" in r["error"] and "sk-ant" not in r["error"] and "/a/path" not in r["error"]
    assert "RuntimeError" in capfd.readouterr().err                                    # the details stay in the window
    assert call(server, "/api/usage")[0] == 200                                         # and the app carries on


def test_a_time_limit_is_a_number_and_a_dash_cant_start_a_title(tmp_path):
    film = tmp_path / "film.mkv"
    film.write_bytes(b"")
    for limit in ("nan", "inf", "-inf", "1e999"):
        with pytest.raises(app.BadRequest, match="number of minutes"):
            app.common_args({"path": str(film), "limit": limit})
    with pytest.raises(app.BadRequest, match="can't start with a dash"):
        app.common_args({"path": str(film), "title": "-30-"})
    assert app.common_args({"path": str(film), "title": "Film -30-"})[-2:] == ["--title", "Film -30-"]


def test_a_key_file_that_isnt_plain_text_says_so(server, home):
    path = home / ".config" / "context-notes" / "api-key"
    path.parent.mkdir(parents=True)
    path.write_bytes("sk-ant-from-powershell".encode("utf-16"))                    # PowerShell 5: key > api-key
    os.chmod(path, 0o600)
    key = app.key_info()
    assert not key["found"] and "Save the key again in Settings" in key["problem"]
    status, info = call(server, "/api/info")
    assert status == 200 and info["key"]["problem"] == key["problem"]


def test_windows_text_that_cant_be_decoded_gives_no_path_instead_of_an_error(monkeypatch):
    from types import SimpleNamespace
    asked = []

    def run(cmd, **kwargs):
        asked.append((cmd, kwargs))
        if cmd[0] == "wslpath":
            return SimpleNamespace(returncode=0, stdout="/mnt/c/Users/Zoë\n")
        if "chcp" in cmd[-1]:                                              # the UTF-8 way works: the name is whole
            return SimpleNamespace(returncode=0, stdout="C:\\Users\\Zoë\r\n")
        raise UnicodeDecodeError("utf-8", b"\x89", 0, 1, "invalid start byte")
    monkeypatch.setattr(app.subprocess, "run", run)
    monkeypatch.setattr(app, "_windows_env", {})
    assert app.windows_env("USERPROFILE") == "/mnt/c/Users/Zoë"
    assert all(k.get("errors") == "replace" and k.get("encoding") == "utf-8" for _, k in asked)
    assert asked[1][0] == ["wslpath", "-u", "C:\\Users\\Zoë"]
    monkeypatch.setattr(app.subprocess, "run", lambda cmd, **k: (_ for _ in ()).throw(
        UnicodeDecodeError("utf-8", b"\x89", 0, 1, "invalid start byte")))
    monkeypatch.setattr(app, "_windows_env", {})
    assert app.windows_env("APPDATA") is None and app.wslpath("C:\\x", to_windows=False) is None
    monkeypatch.setattr(app.subprocess, "run", lambda cmd, **k: SimpleNamespace(returncode=0, stdout="C:\\Users\\Zo\ufffd\n"))
    monkeypatch.setattr(app, "_windows_env", {})
    assert app.windows_env("APPDATA") is None                                      # mangled: no path, not a wrong one


def test_a_listing_that_takes_too_long_says_so(server, tmp_path, monkeypatch, home):
    import subprocess

    def slow(cmd, answers="", timeout=180):
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(app, "run_quietly", slow)
    for path in ("/api/tidy", "/api/embed", "/api/backups", "/api/rebuild-preview"):
        status, r = call(server, path, {"path": str(tmp_path)})
        assert status == 504 and "took over 10 minutes" in r["error"] and "Nothing was changed" in r["error"], path
    assert call(server, "/api/key", {"key": "sk-ant-x"})[1]["ok"] is False
    assert "didn't answer" in call(server, "/api/tmdb", {"api_key": "x"})[1]["lines"][0]
    r = call(server, "/api/opensubtitles", {"api_key": "a", "username": "b", "password": "c"})[1]
    assert r["ok"] is False and "didn't answer" in r["lines"][0]
    assert server.app.moving is None and server.app.lock.acquire(blocking=False)   # nothing left held
    server.app.lock.release()


def test_tidys_move_has_no_time_limit_and_nothing_else_starts_meanwhile(server, tmp_path, monkeypatch):
    seen = {}

    def fake(cmd, answers="", timeout=180):
        free = server.app.lock.acquire(blocking=False)                            # the lock isn't held for the wait
        if free:
            seen["busy"] = server.app.busy()
            server.app.lock.release()
        seen.update(free=free, timeout=timeout, yes="--yes" in cmd, queued=server.app._launch_queued({"args": []}),
                    run=call(server, "/api/run", {"path": str(tmp_path)}), check=call(server, "/api/status?id=x")[0])
        return 0, [], []
    monkeypatch.setattr(app, "run_quietly", fake)
    assert call(server, "/api/tidy", {"path": str(tmp_path), "move": True})[0] == 200
    assert seen["free"] and seen["timeout"] is None and seen["yes"] and seen["queued"] is None
    assert "being tidied" in seen["busy"] and seen["run"][0] == 409 and "being tidied" in seen["run"][1]["error"]
    assert seen["check"] == 200                                                    # the page's other requests go on
    assert server.app.moving is None
    call(server, "/api/tidy", {"path": str(tmp_path)})
    assert seen["timeout"] == app.LISTING_TIMEOUT and not seen["yes"]             # the listing still has one


def test_a_check_that_goes_wrong_says_so_and_unread_ones_dont_pile_up(server, tmp_path, monkeypatch):
    monkeypatch.setattr(app, "status", lambda o: (_ for _ in ()).throw(RuntimeError("boom")))
    _, r = call(server, "/api/status", {"path": str(tmp_path)})
    deadline = time.time() + 10
    while time.time() < deadline:
        _, got = call(server, f"/api/status?id={r['id']}")
        if not got.get("pending"):
            break
        time.sleep(0.05)
    assert "Couldn't look at this folder" in got["error"] and "Try again" in got["error"], got
    assert server.app.checks == {} and server.app.checks_done == {}
    monkeypatch.setattr(app, "status", lambda o: {"videos": []})
    ids = [call(server, "/api/status", {"path": str(tmp_path)})[1]["id"] for _ in range(3)]    # a page that then closed
    deadline = time.time() + 10
    while time.time() < deadline and len(server.app.checks_done) < 3:
        time.sleep(0.05)
    monkeypatch.setattr(app, "CHECKS_KEPT", 0)
    last = call(server, "/api/status", {"path": str(tmp_path)})[1]["id"]
    assert not set(ids) & set(server.app.checks) and last in server.app.checks
    assert "isn't here any more" in call(server, f"/api/status?id={ids[0]}")[1]["error"]


STUBBORN = """
import signal, sys, time
for name in ("SIGINT", "SIGBREAK"):
    if hasattr(signal, name):
        signal.signal(getattr(signal, name), signal.SIG_IGN)
print("deaf", flush=True)
time.sleep(600)
"""


def test_a_run_that_wont_stop_is_killed_after_a_while(home, monkeypatch):
    import sys
    monkeypatch.setattr(app, "KILL_AFTER", 0.5)
    job = app.Job([sys.executable, "-c", STUBBORN])
    deadline = time.time() + 30
    while time.time() < deadline and not job.view()["items"]:
        time.sleep(0.05)
    assert job.cancel() and job.cancel()                                           # twice: still one timer
    time.sleep(0.2)
    assert job.running                                                              # asked nicely first
    deadline = time.time() + 30
    while time.time() < deadline and job.running:
        time.sleep(0.05)
    view = job.view()
    assert not view["running"] and view["cancelled"] and view["returncode"] not in (None, 0), view
    assert job.proc.poll() is not None


def test_a_run_that_stops_when_asked_isnt_killed(home, monkeypatch):
    import sys
    monkeypatch.setattr(app, "KILL_AFTER", 30)
    job = app.Job([sys.executable, "-c", "import time\nprint('up', flush=True)\ntime.sleep(600)"])
    deadline = time.time() + 30
    while time.time() < deadline and not job.view()["items"]:
        time.sleep(0.05)
    assert job.cancel()
    job.proc.wait(timeout=20)
    job.killer.cancel()
    deadline = time.time() + 10
    while time.time() < deadline and job.running:
        time.sleep(0.05)
    assert not job.running and not any("stopped for good" in i.get("text", "") for i in job.view()["items"])


@pytest.mark.skipif(os.name == "nt", reason="Windows has no SIGHUP, and Python can't catch a closed console window")
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
def test_closing_the_window_or_a_shutdown_stops_the_run_like_ctrl_c(home, api, monkeypatch, capsys, name):
    import signal
    import sys
    made = []
    real = app.make_server
    monkeypatch.setattr(app, "make_server", lambda *a, **k: made.append(real(*a, **k)) or made[-1])
    monkeypatch.setattr(app.claude_code, "status", lambda refresh=False: {})
    before = signal.getsignal(getattr(signal, name))

    def close_the_window():
        deadline = time.time() + 20
        while time.time() < deadline and not made:
            time.sleep(0.05)
        made[0].app.job = app.Job([sys.executable, "-c", "import time\nprint('up', flush=True)\ntime.sleep(600)"])
        while time.time() < deadline and not made[0].app.job.view()["items"]:
            time.sleep(0.05)
        os.kill(os.getpid(), getattr(signal, name))
    threading.Thread(target=close_the_window, daemon=True).start()
    assert app.main(["--no-browser", "--api-url", api.url]) == 0
    out = capsys.readouterr().out
    assert "Stopping the run that's going" in out and out.rstrip().endswith("Stopped.")
    assert not made[0].app.job.running and made[0].app.job.cancelled
    assert signal.getsignal(getattr(signal, name)) is before                       # put back as it was
