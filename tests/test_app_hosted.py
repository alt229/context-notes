"""app.py --hosted: devices on your own network may use the app; what only works on the Mac itself stays there."""
import os
import stat
import threading
import urllib.error
import urllib.request

import pytest
from conftest import WINDOWS

import app


@pytest.mark.parametrize("client, local, hosted", [
    ("127.0.0.1", True, True), ("::1", True, True), ("::ffff:127.0.0.1", True, True),
    ("192.168.1.20", False, True), ("::ffff:192.168.1.20", False, True), ("10.0.0.5", False, True),
    ("172.20.1.1", False, True), ("100.64.3.4", False, True), ("169.254.1.1", False, True),
    ("fd12:3456::1", False, True), ("fe80::1%en0", False, True),
    ("172.32.0.1", False, False), ("8.8.8.8", False, False), ("2001:db8::1", False, False), ("junk", False, False),
])
def test_who_may_connect(client, local, hosted):
    assert app.Access("local").client_ok(client) is local
    assert app.Access("hosted").client_ok(client) is hosted
    assert app.Access("public").client_ok(client) is True


def test_an_allowed_range_is_added():
    a = app.Access("hosted", ["203.0.113.0/24"])
    assert a.client_ok("203.0.113.9") and not a.client_ok("203.0.114.9")
    with pytest.raises(Exception):
        app.network_arg("not a range")


def test_the_host_header_is_an_address_or_this_computers_name():
    a = app.Access("hosted")
    name = sorted(app.own_names() - {"localhost"})[0] if len(app.own_names()) > 1 else "localhost"
    for host in ("192.168.1.5:8229", "[fe80::1]:8229", "localhost:8229", f"{name}:8229"):
        assert a.host_ok(host, 8229), host
    for host in ("evil.example:8229", "192.168.1.5:9999", "192.168.1.5", "[::1]"):
        assert not a.host_ok(host, 8229), host
    assert app.Access("public").host_ok("notes.example.com", 443)


@pytest.fixture
def hosted(api, home, monkeypatch):
    """A --hosted server, and a switch that makes its requests look like they come from another device."""
    monkeypatch.setattr(app.socket, "getfqdn", lambda *_: "test-host.example")   # no DNS: on CI's Macs it timed out
    app.own_names.cache_clear()
    s = app.make_server(0, api.url, "hosted", (), "k" * 32)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()
    app.own_names.cache_clear()                     # the next test looks the real names up again


def ask(server, path, body=None, host=None, query_key=False, headers=None):
    import json
    port = server.server_address[1]
    h = {} if query_key else {"X-Key": server.app.token}
    h.update(headers or {})
    if host:
        h["Host"] = host
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=h,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_on_this_computer_everything_works(hosted):
    import json
    status, body, _ = ask(hosted, "/api/info")
    info = json.loads(body)
    assert status == 200 and info["local"] is True and info["mode"] == "hosted"
    assert ask(hosted, "/api/key", {"key": ""})[0] == 200                        # answered (the key is refused, not the asking)


def test_from_another_device_the_mac_only_actions_are_refused(hosted, monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(app.Access, "loopback", staticmethod(lambda client: False))    # as if from a phone
    info = json.loads(ask(hosted, "/api/info")[1])
    assert info["local"] is False
    for path, body in (("/api/key", {"key": "sk-ant-x"}), ("/api/opensubtitles", {}), ("/api/tmdb", {}), ("/api/pick", {}),
                       ("/api/vlc/install", {}), ("/api/vlc/open", {"path": str(tmp_path)}),
                       ("/api/reveal", {"path": str(tmp_path)}),
                       ("/api/claude/login", {}), ("/api/claude/login/code", {"code": "x"}),
                       ("/api/claude/login/cancel", {}), ("/api/claude/logout", {}),
                       ("/api/backups", {"path": str(tmp_path), "go": True})):
        status, body, _ = ask(hosted, path, body)
        assert status == 403 and b"only works in a browser on the computer running the app" in body, path
    assert ask(hosted, "/api/backups", {"path": str(tmp_path)})[0] != 403          # listing them is fine
    assert ask(hosted, "/api/claude/login/state", {})[0] == 200                    # looking is fine too
    assert ask(hosted, "/api/settings", {"recursive": True})[0] == 200
    status, body, headers = ask(hosted, f"/api/vlc/extension?k={hosted.app.token}", query_key=True)
    assert status == 200 and b"context" in body.lower() and "context_notes.lua" in headers["Content-Disposition"]
    assert ask(hosted, "/api/vlc/extension?k=wrong", query_key=True)[0] == 403


def test_a_made_up_name_for_this_computer_is_refused(hosted):
    port = hosted.server_address[1]
    assert ask(hosted, "/api/info", host=f"evil.example:{port}")[0] == 403        # DNS rebinding
    assert ask(hosted, "/api/info", host=f"192.168.1.5:{port}")[0] == 200


def test_the_key_is_kept_and_only_yours(home):
    first = app.app_key()
    assert app.app_key() == first and len(first) >= 20
    path = app.fileio.config_dir() / "app-key"
    if not WINDOWS:
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert app.app_key(new=True) != first


def test_the_start_message_gives_the_addresses_to_use(hosted, monkeypatch):
    monkeypatch.setattr(app, "lan_addresses", lambda: ["192.168.1.5"])
    text = app.hosted_message(hosted, app.address(hosted), "hosted")
    port, key = hosted.server_address[1], hosted.app.token
    assert f"From another device: http://192.168.1.5:{port}/?k={key}" in text and "only work in a browser" in text


def test_the_command_line(capsys):
    with pytest.raises(SystemExit):
        app.main(["--allow", "10.8.0.0/24"])                                     # --allow goes with --hosted
    assert "--allow and --new-key go with --hosted" in capsys.readouterr().err


# ---------------------------------------------------------------- what another device may not change
def away(monkeypatch):
    monkeypatch.setattr(app.Access, "loopback", staticmethod(lambda client: False))    # as if from a phone


def no_claude_check(monkeypatch):
    """Fail the test if the app goes looking for Claude Code (which runs the program Settings names)."""
    ran = []
    monkeypatch.setattr(app.claude_code, "status", lambda refresh=False: ran.append(refresh) or {"installed": False})
    return ran


def test_every_setting_is_either_open_to_other_devices_or_named_for_the_refusal():
    assert app.REMOTE_SETTINGS | set(app.SETTING_NAMES) == set(app.settings.KEYS)
    assert not app.REMOTE_SETTINGS & set(app.SETTING_NAMES)


@pytest.mark.parametrize("change", [
    {"claude_path": "/Volumes/share/anything"}, {"claude_path": r"\\192.0.2.10\share\x.exe"}, {"route": "api"},
    {"api_fallback": True}, {"api_fallback_usd": 1000}, {"yes_to_all": True}, {"autosend": False}, {"week_stop_at": 100},
    {"wait_for_reset": True}, {"pace_minutes": 5}, {"quality": "cheaper"}, {"effort": "max"}, {"frames": "dense"},
    {"download_subs": True}, {"replace_bad_subs": False}, {"audience": "kids", "claude_path": "/tmp/x"},
    {"yes_to_all": 0},
])
def test_another_device_cant_change_where_claude_code_is_or_what_is_spent(hosted, monkeypatch, change):
    import json
    ran = no_claude_check(monkeypatch)
    away(monkeypatch)
    before = app.settings.effective()
    status, body, _ = ask(hosted, "/api/settings", change)
    assert status == 403 and b"can only be changed in a browser on the computer running the app" in body, body
    assert app.settings.effective() == before and ran == []                       # nothing saved, nothing run
    name = app.SETTING_NAMES[[k for k in change if k in app.SETTING_NAMES][0]]
    assert name in json.loads(body)["error"]


def test_another_device_cant_reset_the_settings_or_set_the_credit(hosted, monkeypatch):
    app.settings.save({"quality": "cheaper"})
    away(monkeypatch)
    for path, body in (("/api/settings/reset", {}), ("/api/credit", {"balance": "1000"})):
        status, text, _ = ask(hosted, path, body)
        assert status == 403 and b"only works in a browser on the computer running the app" in text, path
    assert app.settings.effective()["quality"] == "cheaper"


def test_another_device_can_read_the_settings_and_change_the_look(hosted, monkeypatch):
    import json
    ran = no_claude_check(monkeypatch)
    away(monkeypatch)
    info = json.loads(ask(hosted, "/api/info")[1])
    assert info["local"] is False and info["settings"]["route"] == "plan"
    status, body, _ = ask(hosted, "/api/settings", {"audience": "kids", "note_opacity": 50, "note_background": "dark",
                                                    "seconds_per_word": 0.5, "bts_spoilers": "leave-out",
                                                    "start_folder": "/films"})
    assert status == 200 and json.loads(body)["settings"]["audience"] == "kids", body
    # The page sends every box of a section: the ones it may not change, unchanged, don't get in the way.
    whole = {k: v for k, v in app.settings.effective().items() if k not in ("claude_path", "start_folder")}
    status, body, _ = ask(hosted, "/api/settings", {**whole, "notes_language": "French"})
    assert status == 200 and json.loads(body)["settings"]["notes_language"] == "French", body
    assert ask(hosted, "/api/settings", {"claude_path": ""})[0] == 200           # as it is: not a change
    assert ask(hosted, "/api/settings", {"redo": True})[0] == 400                 # not a setting: refused as before
    assert True not in ran                                                    # /api/info's look is the kept one


def test_on_this_computer_the_settings_can_all_be_changed(hosted, monkeypatch):
    import json
    ran = no_claude_check(monkeypatch)
    status, body, _ = ask(hosted, "/api/settings", {"claude_path": "/opt/claude", "route": "api", "yes_to_all": True})
    saved = json.loads(body)
    assert status == 200 and saved["settings"]["claude_path"] == "/opt/claude" and ran == [True], body
    assert ask(hosted, "/api/settings/reset", {})[0] == 200
    assert json.loads(ask(hosted, "/api/credit", {"balance": "12"})[1])["ok"]


def test_the_page_hides_what_another_device_cant_change():
    page = app.page()
    for control in ('<label class="field local-only"><span>Where Claude Code is</span>',
                    '<label class="check local-only"><input type="checkbox" id="d_at_once">',
                    'local-only" id="d_reset"', 'local-only" id="saveCreditBtn"',
                    '<label class="check local-only"><input type="checkbox" id="d_yes_to_all">',
                    '<label class="choice local-only"><input type="radio" name="d_route" value="api">'):
        assert control in page, control
    assert '<input id="d_audience"' in page and 'local-only"><span>Who the notes are for' not in page
    assert 'data.error === "Not allowed."' in page                                # a refusal's own reason is shown


# ---------------------------------------------------------------- behind a proxy, nobody is "this computer"
@pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "Via"])
def test_a_request_a_proxy_passed_on_isnt_from_this_computer(hosted, header):
    import json
    value = "for=203.0.113.7" if header == "Forwarded" else "203.0.113.7"
    status, body, _ = ask(hosted, "/api/info", headers={header: value})
    assert status == 200 and json.loads(body)["local"] is False
    status, body, _ = ask(hosted, "/api/key", {"key": "sk-ant-x"}, headers={header: value})
    assert status == 403 and b"only works in a browser on the computer running the app" in body
    assert ask(hosted, "/api/settings", {"claude_path": "/tmp/x"}, headers={header: value})[0] == 403
    assert json.loads(ask(hosted, "/api/info")[1])["local"] is True                 # without it: this computer


def test_with_public_nothing_counts_as_this_computer(api, home, monkeypatch, capsys):
    import json
    ran = no_claude_check(monkeypatch)
    s = app.make_server(0, api.url, "public", (), "k" * 32)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert json.loads(ask(s, "/api/info")[1])["local"] is False                # from 127.0.0.1, as a proxy would be
        for path, body in (("/api/key", {"key": "sk-ant-x"}), ("/api/pick", {}), ("/api/claude/login", {}),
                           ("/api/settings/reset", {}), ("/api/credit", {"balance": "5"}),
                           ("/api/settings", {"claude_path": "/tmp/x"})):
            assert ask(s, path, body)[0] == 403, path
        assert ask(s, "/api/settings", {"audience": "kids"})[0] == 200
        assert True not in ran
        assert "are off with --public" in app.hosted_message(s, app.address(s), "public")
    finally:
        s.shutdown()
        s.server_close()
    with pytest.raises(SystemExit):
        app.main(["--help"])
    assert "this-computer-only actions" in " ".join(capsys.readouterr().out.split())


# ---------------------------------------------------------------- silent connections
def test_a_silent_connection_is_dropped_but_a_slow_answer_isnt(api, home, monkeypatch):
    import json
    import socket
    import time
    monkeypatch.setattr(app.socket, "getfqdn", lambda *_: "test-host.example")
    app.own_names.cache_clear()
    monkeypatch.setattr(app, "REMOTE_TIMEOUT", 0.4)
    monkeypatch.setattr(app, "pick", lambda kind: time.sleep(1.2) or {"cancelled": True})   # a file dialog left open
    s = app.make_server(0, api.url, "hosted", (), "k" * 32)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        status, body, _ = ask(s, "/api/pick", {})
        assert status == 200 and json.loads(body) == {"cancelled": True}
        with socket.create_connection(("127.0.0.1", s.server_address[1]), timeout=10) as c:
            c.sendall(b"POST /api/cancel HTTP/1.1\r\nHost: x\r\n")               # ... and then nothing
            started = time.time()
            assert c.recv(100) == b"" and time.time() - started < 5                  # closed by the app
    finally:
        s.shutdown()
        s.server_close()
        app.own_names.cache_clear()


def test_on_this_computer_alone_connections_have_no_time_limit(api, home):
    s = app.make_server(0, api.url)
    try:
        assert app.Handler.timeout is None and s.access.mode == "local"
    finally:
        s.server_close()
