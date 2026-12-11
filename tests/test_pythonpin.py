"""The Python version .venv is made with (pythonpin.py, .python-version) and make_venv.py, which makes it."""
import re
import sys
from pathlib import Path

import pytest

import make_venv
import pythonpin


def test_the_pin_is_read_from_python_version(tmp_path):
    f = tmp_path / ".python-version"
    for text, want in (("3.14\n", (3, 14)), ("3.14.2", (3, 14)), ("# a comment\npython-3.13\n", (3, 13)),
                       ("system\n", None)):
        f.write_text(text, encoding="utf-8")
        assert pythonpin.pinned(f) == want, text
    assert pythonpin.pinned(tmp_path / "missing") is None


def test_only_a_newer_python_gets_the_note():
    note = pythonpin.newer_than_pin((3, 15), (3, 14))
    assert "Python 3.15" in note and "set up for Python 3.14" in note and "make_venv.py" in note
    assert pythonpin.newer_than_pin((3, 14), (3, 14)) is None
    assert pythonpin.newer_than_pin((3, 12), (3, 14)) is None          # older ones are fine (3.9 and up)
    assert pythonpin.newer_than_pin((3, 15), ()) is None               # no pin, no note
    st = pythonpin.status()
    assert st["pinned"] == pythonpin.dotted(pythonpin.pinned()) and st["version"].startswith(pythonpin.dotted(sys.version_info))


def test_the_requirements_marker_moves_with_the_pin():
    """Lifting the pin means changing .python-version and the marker on faster-whisper together."""
    pin = pythonpin.pinned()
    text = (pythonpin.HERE / "requirements.txt").read_text(encoding="utf-8")
    m = re.search(r'^faster-whisper[^;\n]*;\s*python_version\s*<\s*"(\d+)\.(\d+)"', text, re.M)
    assert pin and m and (int(m.group(1)), int(m.group(2))) == (pin[0], pin[1] + 1)


def fake_setup(monkeypatch, tmp_path, can_speak=False):
    """make_venv in tmp_path, with a found Python, and the commands recorded instead of run."""
    monkeypatch.setattr(make_venv, "HERE", tmp_path)
    monkeypatch.setattr(make_venv, "find_python", lambda pin: Path("/fake/python3.14"))
    monkeypatch.setattr(make_venv, "can_import", lambda python, module: can_speak)
    monkeypatch.setattr(make_venv, "has_pip", lambda python: True)
    ran = []

    def run(cmd):
        ran.append([str(c) for c in cmd])
        if cmd[1:3] == ["-m", "venv"]:
            Path(cmd[3]).mkdir()
            (Path(cmd[3]) / "pyvenv.cfg").write_text("version = 3.14.0\n", encoding="utf-8")
        return 0
    monkeypatch.setattr(make_venv, "run", run)
    return ran


def test_a_venv_on_another_version_is_kept_and_a_new_one_made(tmp_path, monkeypatch, capsys):
    ran = fake_setup(monkeypatch, tmp_path)
    old = tmp_path / ".venv"
    old.mkdir()
    (old / "pyvenv.cfg").write_text("home = /x\nversion = 3.1.0\n", encoding="utf-8")
    (tmp_path / ".venv-3.1").mkdir()                                   # that name is taken: -2
    assert make_venv.main(["--yes"]) == 0
    assert (tmp_path / ".venv-3.1-2" / "pyvenv.cfg").read_text(encoding="utf-8").endswith("version = 3.1.0\n")
    vpy = str(make_venv.venv_python(tmp_path / ".venv"))
    assert ran[0][1:] == ["-m", "venv", str(tmp_path / ".venv")]
    rest, speech = make_venv.requirements()
    assert ran[1:] == [[vpy, "-m", "pip", "install", "--upgrade", "pip"], [vpy, "-m", "pip", "install", *rest],
                       [vpy, "-m", "pip", "install", *speech]]
    assert "numpy>=1.21" in rest and not any("whisper" in r for r in rest) and speech[0].startswith("faster-whisper")
    out = capsys.readouterr().out
    assert "Speech recognition (faster-whisper) isn't installed" in out and "Done." in out


def test_a_venv_on_the_right_version_is_only_topped_up(tmp_path, monkeypatch, capsys):
    ran = fake_setup(monkeypatch, tmp_path, can_speak=True)
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text(f"version = {pythonpin.dotted(pythonpin.pinned())}.1\n")
    assert make_venv.main([]) == 0
    assert not any("venv" == c for cmd in ran for c in cmd) and len(ran) == 3
    assert "isn't installed" not in capsys.readouterr().out


def test_nothing_changes_without_a_yes_or_without_the_python(tmp_path, monkeypatch):
    ran = fake_setup(monkeypatch, tmp_path)
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("version = 3.1.0\n")
    with pytest.raises(SystemExit) as e:                               # nobody to say yes
        make_venv.main([])
    assert "add --yes" in str(e.value) and ran == [] and (tmp_path / ".venv").is_dir()
    assert make_venv.main(["--check"]) == 0 and ran == []
    monkeypatch.setattr(make_venv, "find_python", lambda pin: None)
    with pytest.raises(SystemExit) as e:
        make_venv.main(["--yes"])
    assert "Can't make the environment without Python" in str(e.value) and ran == []
    assert sorted(p.name for p in tmp_path.iterdir()) == [".venv"]


def test_the_python_found_is_the_pinned_version():
    here = make_venv.find_python(sys.version_info[:2])                 # this one counts
    assert here is not None and make_venv.version_of(here) == tuple(sys.version_info[:2])
    assert make_venv.find_python((3, 99)) is None


def test_ready_says_whether_the_launcher_can_start_the_app(tmp_path, monkeypatch, capsys):
    """context-notes.bat starts the app only when --ready says yes; else it sets .venv up first."""
    fake_setup(monkeypatch, tmp_path, can_speak=True)
    monkeypatch.setattr(make_venv, "find_python", lambda pin: (_ for _ in ()).throw(AssertionError("only a check")))
    venv = tmp_path / ".venv"
    assert make_venv.main(["--ready"]) == 1 and "no .venv" in capsys.readouterr().out
    make_venv.venv_python(venv).parent.mkdir(parents=True)
    make_venv.venv_python(venv).write_text("")
    (venv / "pyvenv.cfg").write_text("version = 3.1.0\n")
    assert make_venv.main(["--ready"]) == 1 and "made with Python 3.1, not" in capsys.readouterr().out
    (venv / "pyvenv.cfg").write_text(f"version = {pythonpin.dotted(pythonpin.pinned())}.2\n")
    monkeypatch.setattr(make_venv, "can_import", lambda python, module: module != "numpy")    # a damaged numpy
    assert make_venv.main(["--ready"]) == 1 and "missing numpy, or it is damaged" in capsys.readouterr().out
    monkeypatch.setattr(make_venv, "can_import", lambda python, module: True)
    assert make_venv.main(["--ready"]) == 0 and "is ready" in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == [".venv"]                       # a check changes nothing


def test_the_windows_launchers_hang_together():
    """context-notes.bat and the .bat files in scripts/ can't run here, so check what can be: Windows line endings,
    plain ASCII, every goto/call has its label, and the files they name exist (in the folder or in scripts/)."""
    import re
    here = Path(make_venv.__file__).parent
    scripts = here / "scripts"
    for name in ("context-notes.bat", "scripts/update.bat", "scripts/make-shortcut.bat", "scripts/catch-up.bat"):
        raw = (here / name).read_bytes()
        assert raw.count(b"\n") == raw.count(b"\r\n") and raw.isascii(), name
        text = raw.decode("ascii")
        labels = set(re.findall(r"(?im)^:(\w+)\s*$", text))
        for target in re.findall(r"(?i)\b(?:goto|call)\s+:(\w+)", text):
            assert target.lower() == "eof" or target in labels, f"{name}: no :{target}"
        for named in re.findall(r"(?<![%~\w.\\-])(?:scripts\\)?[a-z][\w.-]*\.(?:py|bat|ps1)\b", text):
            if named in ("activate.bat", "context-notes-update.bat", "context-notes-catch-up.bat"):   # .venv, temp copies
                continue
            if "\\" in named:                                                    # scripts\x.bat: exactly there
                assert (here / named.replace("\\", "/")).exists(), f"{name}: {named}"
            else:                                                                 # a bare name, often in a comment
                assert (here / named).exists() or (scripts / named).exists(), f"{name}: {named}"
    assert not list(here.glob("*.ps1")) and sorted(p.name for p in here.glob("*.bat")) == ["context-notes.bat"]
    launcher = (here / "context-notes.bat").read_text(encoding="utf-8")
    assert "make_venv.py --ready" in launcher and 'call "scripts\\make-shortcut.bat" --no-pause' in launcher
    update = (scripts / "update.bat").read_text(encoding="utf-8")
    assert "git pull --ff-only" in update and '--from-copy "%~dp0.."' in update     # it works in the folder above
    assert "Split-Path $env:CN_HERE" in (scripts / "make-shortcut.bat").read_text(encoding="utf-8")
    catch_up = (scripts / "catch-up.bat").read_text(encoding="utf-8")
    # It replaces a copy only when the histories share nothing and no file of the app was edited: in that order.
    steps = ["git pull --ff-only", "git fetch origin", "git merge-base HEAD origin/master", "git diff --quiet HEAD",
             "git reset --hard origin/master"]
    assert [catch_up.index(s) for s in steps] == sorted(catch_up.index(s) for s in steps)


def test_the_windows_installer_hangs_together():
    """install.ps1 can't run here: plain ASCII (Windows PowerShell 5.1 reads a file without a BOM in the local code
    page), Windows line endings, the files it calls exist, and it reads the pin rather than naming a version."""
    import re
    here = Path(make_venv.__file__).parent
    raw = (here / "scripts" / "install.ps1").read_bytes()
    assert raw.isascii() and raw.count(b"\n") == raw.count(b"\r\n")
    text = raw.decode("ascii")
    for named in ("scripts\\make-shortcut.bat", "scripts\\long-paths.ps1", "context-notes.bat", ".python-version"):
        assert named in text and (here / named.replace("\\", "/")).exists(), named
    assert "Split-Path $PSScriptRoot" in text                                  # its own copy is the folder above
    assert "--no-pause" in (here / "scripts" / "make-shortcut.bat").read_text(encoding="utf-8")
    assert not re.search(r"Python\.Python\.3\.\d", text)                      # the version comes from .python-version
    assert "raw.githubusercontent.com/alt229/context-notes/master/scripts/install.ps1" in text
    # long-paths.ps1 (2026-11-10): the installer and the updater both run it, and it has the same needs
    raw = (here / "scripts" / "long-paths.ps1").read_bytes()
    assert raw.isascii() and raw.count(b"\n") == raw.count(b"\r\n")
    update = (here / "scripts" / "update.bat").read_text(encoding="utf-8")
    assert "-File scripts\\long-paths.ps1" in update
    assert "LongPathsEnabled" in raw.decode("ascii") and "-Verb RunAs" in raw.decode("ascii")


def test_a_failed_try_leaves_no_half_made_venv(tmp_path, monkeypatch):
    """Debian and Ubuntu without python3.14-venv: `python -m venv` fails but leaves .venv/pyvenv.cfg behind."""
    ran = fake_setup(monkeypatch, tmp_path)

    def run(cmd):
        ran.append([str(c) for c in cmd])
        Path(cmd[3]).mkdir()
        (Path(cmd[3]) / "pyvenv.cfg").write_text(f"version = {pythonpin.dotted(pythonpin.pinned())}.0\n")
        return 1                                                       # "ensurepip is not available"
    monkeypatch.setattr(make_venv, "run", run)
    with pytest.raises(SystemExit) as e:
        make_venv.main([])
    assert "Making the environment failed" in str(e.value) and "run this again" in str(e.value)
    assert not (tmp_path / ".venv").exists() and len(ran) == 1         # so the next run starts clean


def test_a_venv_without_pip_is_made_again(tmp_path, monkeypatch, capsys):
    ran = fake_setup(monkeypatch, tmp_path, can_speak=True)
    monkeypatch.setattr(make_venv, "has_pip", lambda python: False)   # what an earlier failed try left
    monkeypatch.setattr(make_venv, "run", lambda cmd: ran.append([str(c) for c in cmd]) or 0)
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text(f"version = {pythonpin.dotted(pythonpin.pinned())}.0\n")
    assert make_venv.main([]) == 0
    assert ran[0] == ["/fake/python3.14", "-m", "venv", "--clear", str(venv)]
    vpy = str(make_venv.venv_python(venv))
    assert ran[1] == [vpy, "-m", "pip", "install", "--upgrade", "pip"] and "--force-reinstall" not in ran[2]
    assert "has no pip" in capsys.readouterr().out
    ran.clear()
    monkeypatch.setattr(make_venv, "run", lambda cmd: ran.append(cmd) or 1)
    with pytest.raises(SystemExit) as e:
        make_venv.main([])
    assert "Making the environment again failed" in str(e.value) and venv.is_dir()     # it wasn't this run's: kept


def test_has_pip_asks_the_environments_own_python(tmp_path):
    assert make_venv.has_pip(sys.executable) is True                   # the tests' own Python has pip
    assert make_venv.has_pip(tmp_path / "no-such-python") is False


def test_linux_is_told_about_the_venv_package(monkeypatch):
    monkeypatch.setattr(make_venv.os, "name", "posix")
    monkeypatch.setattr(make_venv.sys, "platform", "linux")
    hint = make_venv.install_hint((3, 14))
    assert "sudo apt install python3.14 python3.14-venv" in hint and "deadsnakes" in hint
    assert "sudo apt install python3.14-venv" in make_venv.venv_hint((3, 14))
    monkeypatch.setattr(make_venv.sys, "platform", "darwin")
    assert make_venv.venv_hint((3, 14)) == "" and "brew install python@3.14" in make_venv.install_hint((3, 14))
