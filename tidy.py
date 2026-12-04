#!/usr/bin/env python3
"""
tidy.py - move the working files earlier versions left beside your videos into their context-notes-files folders,
and rename a working-files folder that still has its old name ("context-notes") to "context-notes-files".
Created 2026-10-24, modified 2026-12-01.

    python3 tidy.py "/Volumes/Movies"               one folder: lists what would move, asks, then moves it
    python3 tidy.py "/Volumes/Movies" --recursive   that folder and every folder under it
    python3 tidy.py "/Volumes/Movies" --dry-run     only list what would move
    python3 tidy.py film.mkv                        one video's files
    python3 tidy.py "/Volumes/TV" --inside          check the subtitles inside the videos too (reads each one in full)
    python3 tidy.py "/Volumes/TV" --no-check-subs   don't check the subtitles beside the videos for damage

It also checks the .srt files beside the videos for damage (subcheck.py: mangled characters, text-recognition
mistakes, mislabeled or corrupted), unless Settings' "Check subtitles for damage" is off. It reports and changes
nothing.

Beside each video stays only what players use: <video>.notes.ass, its Plex copy (<video>.en.ass) and real
subtitles (yours, or ones find_subs.py found or downloaded). The rest moves into context-notes-files/<video file name>/
(see workfiles.py): the notes file with its backups, reports and pick-up files; subtitles pulled out of the video,
re-timed (.aligned) or written by speech recognition (.transcribed); numbered transcripts; chat upload files
and the "<video name> chat-replies" folder; and the "<video name> analysis" folder, which becomes analysis/.

Files are moved as they are, never copied, changed or overwritten. A backup (.bak, .bak2 ...) whose name is
already taken in the folder gets the next free number. Any other file whose name is taken, or that could belong to
two videos (film.mkv and film.mp4), stays where it is and is listed.
The scripts find files in either place, so nothing has to be tidied before the next run.

The folder's old name. Before version 0.2.0 the working-files folder was called "context-notes". Where a folder of
videos still has one, tidy.py lists it and asks once whether to rename them all ("tidy.rename"); a rename is
instant and changes no file inside. If a context-notes-files folder is already there too, what's in the old one moves
into it, and anything whose name is taken stays where it is and is listed. A folder called context-notes that this
program didn't make (a copy of the program itself, say) is never touched. For one video, its folder's
working-files folder is renamed, which is the one every video beside it shares.
"""
import argparse
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompts  # noqa: E402
import settings  # noqa: E402
import subcheck  # noqa: E402
import workfiles  # noqa: E402


def folders_under(path, recursive):
    """The folders to look in: `path`, and with recursive every folder under it except working folders."""
    if not recursive:
        return [path]
    out = []
    for root, dirs, files in os.walk(path):
        stems = {Path(f).stem for f in files if Path(f).suffix.lower() in workfiles.VIDEO_EXTS}
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in workfiles.FOLDERS
                         and not (d.endswith(" analysis") and d[:-len(" analysis")] in stems))    # frames: skip
        out.append(Path(root))
    return out


def plan_for(path, recursive=False):
    """({video: [(file, where it goes)]}, [(file, why it stays)]) for a folder, or for one video."""
    if path.is_file():
        plan, skipped = workfiles.old_files(path.parent)
        return {v: m for v, m in plan.items() if v == path}, [s for s in skipped if path.name in s[1]]
    plan, skipped = {}, []
    for d in folders_under(path, recursive):
        p, s = workfiles.old_files(d)
        plan.update(p)
        skipped += s
    return plan, skipped


def renames_for(path, recursive=False):
    """[(the working-files folder under its old name, its new name)] for a folder (and with recursive the folders
    under it), or for one video's folder."""
    dirs = [path.parent] if path.is_file() else folders_under(path, recursive)
    return [(old, old.with_name(workfiles.FOLDER)) for old in map(workfiles.old_base, dirs) if old is not None]


def rename(renames):
    """Give each folder its new name. Where the new one is already there, move in what isn't in it yet (an ignore
    file of ours that is there too just goes), then remove the old folder if that emptied it. Returns
    (renamed, [(path, why it wasn't)])."""
    done, problems = 0, []
    for old, new in renames:
        try:
            if not os.path.lexists(new):
                os.rename(old, new)
                done += 1
                continue
            for child in sorted(old.iterdir()):
                dest = new / child.name
                if not os.path.lexists(dest):
                    os.rename(child, dest)
                elif (child.name in workfiles.IGNORE_FILES and child.is_file() and dest.is_file()
                      and child.read_bytes() == dest.read_bytes()):
                    child.unlink()                       # the same file we wrote in both
                else:
                    problems.append((child, f"{dest} is already there"))
            if not any(old.iterdir()):
                old.rmdir()
                done += 1
        except OSError as e:
            problems.append((old, e.strerror or str(e)))
    return done, problems


def describe(path, plan, skipped, renames=()):
    """What would be renamed and what would move, as lines to print."""
    lines = []
    here = path if path.is_dir() else path.parent
    for old, new in renames:
        lines.append(f"{os.path.relpath(old, here)}{os.sep}  ->  {os.path.relpath(new, here)}{os.sep}"
                     + ("  (already there: what's in the old folder moves into it)" if new.exists() else ""))
    for video, moves in plan.items():
        where = video.parent / workfiles.FOLDER / video.name
        shown = os.path.relpath(where, path if path.is_dir() else path.parent)
        lines.append(f"{video.name}: {len(moves)} item(s) -> {shown}{os.sep}")
        for src, dest in moves:
            arrow = (f"  ->  {dest.name}{os.sep}" if src.is_dir()
                     else f"  ->  {dest.name}" if dest.name != src.name else "")
            lines.append(f"    {src.name}{os.sep if src.is_dir() else ''}{arrow}")
    for src, why in skipped:
        lines.append(f"  (staying where it is: {src}, because {why})")
    return lines


def move(plan):
    """Move everything in the plan. Returns (moved, [(file, why it wasn't)])."""
    moved, problems = 0, []
    for moves in plan.values():
        for src, dest in moves:
            if dest.exists():
                problems.append((src, f"{dest} is already there"))
                continue
            try:
                workfiles.make_dirs(dest.parent)
                os.rename(src, dest)            # the same drive, so a rename: instant, even for a folder of frames
            except OSError as e:
                problems.append((src, e.strerror or str(e)))
                continue
            moved += 1
    return moved, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", help="a folder of videos, or one video")
    ap.add_argument("--recursive", action="store_true", help="with a folder: include every folder under it")
    ap.add_argument("--dry-run", action="store_true", help="only list what would move")
    ap.add_argument("--yes", action="store_true", help="move them without asking")
    ap.add_argument("--no-check-subs", dest="check_subs", action="store_false",
                    help="don't check the subtitles beside the videos for damage (Settings: \"Check subtitles for "
                         "damage\")")
    ap.add_argument("--inside", action="store_true",
                    help="check the text tracks inside each video too (reads the whole video: slow on a NAS)")
    ap.set_defaults(check_subs=settings.effective()["check_subs"])
    a = ap.parse_args(argv)
    path = Path(os.path.abspath(Path(a.path).expanduser()))
    if not path.exists():
        sys.exit(f"Can't find {path}")
    if a.check_subs or a.inside:
        subcheck.check_folder(path, a.recursive, a.inside)
        print()
    plan, skipped = plan_for(path, a.recursive)
    renames = renames_for(path, a.recursive)
    if not plan and not renames:
        print("Nothing to tidy: no working files beside the videos"
              + ("" if a.recursive or path.is_file() else " here (subfolders: add --recursive)") + ".")
        for line in describe(path, plan, skipped):
            print(line)
        return 0
    for line in describe(path, plan, skipped, renames):
        print(line)
    for old, new in renames:                      # for a GUI, like the list below
        prompts.event("tidy-rename", **{"from": str(old), "to": str(new), "merge": new.exists()})
    for video, moves in plan.items():             # the same list, for a GUI (docs/gui-protocol.md)
        prompts.event("tidy", video=str(video), folder=str(workfiles.folder(video)),
                      items=[{"from": src.name, "to": dest.name, "folder": src.is_dir()} for src, dest in moves])
    for src, why in skipped:
        prompts.event("tidy-skip", path=str(src), reason=why)
    items = sum(len(m) for m in plan.values())
    if a.dry_run:
        print("\n" + (f"{len(renames)} folder(s) would be renamed to {workfiles.FOLDER}. " if renames else "")
              + (f"{items} item(s) for {len(plan)} video(s) would move. " if plan else "")
              + "Nothing was changed (--dry-run).")
        return 0
    if not a.yes and not prompts.interactive():
        sys.exit("Not an interactive terminal, so add --yes to move them (or --dry-run to only list them).")
    renamed, problems = 0, []
    if renames:
        if prompts.ask(f"\nThe working-files folder is now called {workfiles.FOLDER} (it was {workfiles.OLD_FOLDER}). "
                       f"Rename the {len(renames)} folder(s) listed above? Nothing inside them changes.",
                       {"y": "yes, rename them", "n": "no"}, "y", a.yes, id="tidy.rename") != "y":
            print("Nothing was changed. The old name keeps working.")
            return 0
        renamed, problems = rename(renames)
        print(f"Renamed {renamed} folder(s) to {workfiles.FOLDER}.")
        plan, skipped = plan_for(path, a.recursive)          # where the files go has a new name now
        items = sum(len(m) for m in plan.values())
    if not plan:
        prompts.event("tidy-done", moved=0, renamed=renamed,
                      problems=[{"path": str(src), "reason": why} for src, why in problems])
        for src, why in problems:
            print(f"  ! Left {src} where it is: {why}")
        return 1 if problems else 0
    if prompts.ask(f"\nMove these {items} item(s) for {len(plan)} video(s) into their {workfiles.FOLDER} folders?",
                   {"y": "yes, move them", "n": "no"}, "y", a.yes, id="tidy.move") != "y":
        print("Nothing was moved.")
        return 0
    moved, more = move(plan)
    problems += more
    print(f"Moved {moved} item(s).")
    prompts.event("tidy-done", moved=moved, renamed=renamed,
                  problems=[{"path": str(src), "reason": why} for src, why in problems])
    for src, why in problems:
        print(f"  ! Left {src} where it is: {why}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
