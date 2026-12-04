#!/usr/bin/env python3
"""
fileio.py - writing files all at once, reading text in whatever encoding it came in, and where this install keeps
its settings. Standard library only; every script uses it.

    replacing(path)              a temporary name to write to; it takes path's place only once the block has finished
    write_text_safely(path, s)   Path.write_text, all at once (so Ctrl-C or a GUI's Cancel never leaves half a file)
    unique_backup(path)          path.bak, or .bak2, .bak3 ... (never over an earlier backup)
    read_text(path)              UTF-8 (with or without a BOM), UTF-16 with a BOM, cp1252 or latin-1
    config_dir()                 ~/.config/context-notes, or $XDG_CONFIG_HOME/context-notes
    long_paths_ok()              can this computer use paths past Windows' 260-character limit (always, but on Windows)
    check_length(path)           raise PathTooLong, saying what to do, when it can't use this one
"""
import contextlib
import functools
import os
import shutil
import stat
from pathlib import Path

import workfiles

WINDOWS_LIMIT = 259           # Windows' MAX_PATH (260) less its end mark: the longest path, until long paths are on
LONG_PATHS_HOW = ("Switch long paths on once: open PowerShell as administrator and run\n"
                  "    Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\FileSystem' LongPathsEnabled 1\n"
                  "  then sign out of Windows and back in, and run it again. (Or give the video a shorter name.)")


class PathTooLong(OSError):
    """A path longer than Windows takes, on a Windows computer without long paths switched on."""


@functools.lru_cache(maxsize=1)
def long_paths_ok():
    """Can this computer use paths longer than WINDOWS_LIMIT? Always on macOS and Linux. On Windows only once long
    paths are switched on (LONG_PATHS_HOW, which sets what this reads); until then a longer path fails with "The
    system cannot find the path specified" (WinError 3), even where ffmpeg managed to write the file (a friend's 4K
    Hobbit, 2026-11-10: the temporary name of the subtitles pulled out of it came to 267 characters)."""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            return winreg.QueryValueEx(k, "LongPathsEnabled")[0] == 1
    except (ImportError, OSError):                       # not set (the default), or not allowed to read it
        return False


def too_long(length):
    """Is a path of this many characters (in full) too long for this computer?"""
    return length > WINDOWS_LIMIT and not long_paths_ok()


def check_length(path):
    """Raise PathTooLong, saying what to do, when this computer can't use `path`."""
    full = os.path.abspath(str(path))
    if too_long(len(full)):
        raise PathTooLong(f"Windows can't use this path: it is {len(full)} characters long, too long for Windows' "
                          f"260-character limit.\n  {full}\n  {LONG_PATHS_HOW}")


@contextlib.contextmanager
def replacing(path):
    """Write a file all at once. Yields a temporary name beside `path` to write to; when the block ends, that file
    takes the place of `path`, with the old file's permissions. If the block is interrupted (an error, Ctrl-C, a
    GUI's Cancel), `path` is left as it was and the temporary file is removed, so no later run finds half a file."""
    path = Path(path)
    if path.is_symlink():                                  # write the file the link points to; keep the link
        path = path.resolve()
    tmp = path.with_name(f".{path.name}.part{os.getpid()}")
    check_length(tmp)                  # Windows: say so now, with what to do (not after ffmpeg has written it)
    try:
        workfiles.make_dirs(path.parent)                  # a video's context-notes-files folder, the first time
    except OSError:                                        # (writing the file then says what's wrong)
        pass
    try:
        yield tmp
        try:
            os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
        except OSError:                                    # no old file: the new one keeps the usual permissions
            pass
        try:
            os.replace(tmp, path)
        except PermissionError:                            # Windows, when another program has the old file open:
            shutil.copyfile(tmp, path)                     # write into it, as before
            tmp.unlink()
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def unique_backup(path):
    """path.bak, or .bak2, .bak3 ... so an earlier backup is never overwritten."""
    p = Path(path)
    n = 1
    while True:
        b = p.with_name(p.name + (".bak" if n == 1 else f".bak{n}"))
        if not b.exists():
            return b
        n += 1


def write_text_safely(path, text, encoding="utf-8"):
    """Path(path).write_text(text), but all at once (see replacing())."""
    try:
        with replacing(path) as tmp:
            tmp.write_text(text, encoding=encoding)
    except PermissionError:          # the folder won't take a new file, though the file itself may be writable:
        Path(path).write_text(text, encoding=encoding)          # write it in place, as before


def read_text(path):
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):          # UTF-16 with BOM
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def config_dir():
    """Where this install keeps its key, logins, settings and ledger."""
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "context-notes"
