#!/usr/bin/env python3
"""
context_notes.py - the whole workflow, for one video or a folder of them.
Created 2026-10-17, modified 2026-11-09.

    python3 context_notes.py "S01E03 Fifty Fifty.mp4"
    python3 context_notes.py "/Volumes/Media/TV Shows/IT Crowd/Season 1"
    python3 context_notes.py "Season 1" --status               what's done and what's left; runs nothing
    python3 context_notes.py film.mkv --limit 5:00             try it on the first 5 minutes
    python3 context_notes.py film.mkv --film-language fr       a French film (often detected from the audio track)
    python3 context_notes.py "Season 1" --reading-speed 120    notes stay up longer (free: only rebuilds the .ass)

For each video it:
  1. finds the subtitles: an .srt beside the video (film.srt, film.en.srt, ...) or a track inside it;
     for a film not in English, also the original-language subtitles (film.fr.srt, or a track inside).
     None? It looks in Subs/ folders, on OpenSubtitles.com (with a saved login) and, if you say so, writes
     them with speech recognition (find_subs.py)
  2. checks they are in sync with the video (local and free). If the timing drifts, it offers to
     re-time them with speech recognition (analyze.py --align)
  3. has Claude write the notes from the dialogue        (make_ass.py --generate: shows the cost, asks first)
  4. has Claude improve them using the video's frames    (make_ass.py --refine: shows the cost, asks first)
  5. leaves <video>.notes.ass beside the video for VLC
  6. with --embed: also puts the notes inside an .mkv as a subtitle track (embed.py; .mp4 files stay as they are)
With --behind-the-scenes it makes the film's Behind the Scenes track instead (notes about how it was made, for
fans watching it again): before step 3 Claude looks the film up (research.py: its commentary tracks, if any, and the
web, keeping a source for every fact), steps 3 and 4 place those facts on the film, and step 5 leaves
<video>.behind-the-scenes.notes.ass beside the video. Notes that give away something later are marked as spoilers;
--spoilers (or Settings) decides whether they're shown.
Working files (the notes file, re-timed subtitles, reports, frames) go in context-notes-files/<video file name>/ beside
the video (see workfiles.py). Files earlier versions left beside the video still work; tidy.py moves them in.
Steps already done are skipped (the notes file records them), so it is safe to stop and run it again. A finished
video whose .ass is out of date (a new look, or the notes file was edited) just has its .ass rebuilt, for free.
Every command is printed before it runs, so you can rerun any single step by hand.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import analyze  # noqa: E402
import cli_common  # noqa: E402  (the options context_notes.py and make_ass.py share)
import fileio  # noqa: E402
import subtitles  # noqa: E402
import timecode  # noqa: E402
import embed  # noqa: E402  (whether a film's notes are inside its .mkv: --preview-rebuild)
import languages  # noqa: E402
import make_ass  # noqa: E402
import prompts  # noqa: E402
import sending  # noqa: E402  (--queued: a step's note that the plan can't go on)
import pythonpin  # noqa: E402  (a Python newer than the one this is set up for)
import settings  # noqa: E402  (this install's defaults: applied to the flags left out below)
import workfiles  # noqa: E402

SEASON_DIR = re.compile(r"^(season|series|saison|staffel|temporada|stagione|seizoen)\s*\d+$|^s\d{1,2}$", re.I)
DERIVED_SUFFIX = workfiles.DERIVED_SUFFIX
RELEASE_JUNK = re.compile(r"\b(2160p|1080p|720p|480p|bluray|blu-ray|brrip|bdrip|web-?dl|webrip|web|hdtv|dvdrip|"
                          r"x264|x265|h\.?264|h\.?265|hevc|aac|ac3|dts|remux|proper|repack|yts|rarbg)\b.*$", re.I)


# ---------------------------------------------------------------- small helpers
def say(msg=""):
    print(msg, flush=True)


def show_cmd(cmd, cwd=None):
    """How the command looks typed by hand: scripts as "$CN/name.py", files in the video's folder (and its
    context-notes-files folder) relative to it."""
    def short(a):
        a = str(a)
        if a.startswith(str(HERE) + os.sep):
            return '"$CN/' + a[len(str(HERE)) + 1:].replace(os.sep, "/") + '"'
        if cwd and a.startswith(str(cwd) + os.sep):
            a = a[len(str(cwd)) + 1:]
        return shlex.quote(a)
    return "$ " + " ".join(["python3"] + [short(c) for c in cmd[1:]])


def ask(question, choices, default, auto=False, id=None):
    """Ask a one-letter question. `choices` is like {'a': 'align', 's': 'skip'}; returns the chosen key.
    With auto (--yes) or no terminal, takes the default and says so. When a program is answering
    (CONTEXT_NOTES_UI=json, see prompts.py), the question goes to it, tagged with `id`."""
    return prompts.ask(question, choices, default, auto, id)


def covers(have, want):
    """Do notes made with --limit `have` cover a request for `want`? (None means the whole video.)"""
    if have is None:
        return True
    return want is not None and have >= want - 1


def load_notes(path):
    try:
        spec = json.loads(fileio.read_text(path))
    except (OSError, ValueError):
        return None
    return spec if isinstance(spec, dict) else {"notes": spec}


def guess_title(video, show=None):
    """'Season 1/S01E03 Fifty Fifty.mp4' under 'IT Crowd' -> 'IT Crowd - S01E03 Fifty Fifty'.
    'Romeo.And.Juliet.1968.720p.BluRay.x264.mp4' -> 'Romeo And Juliet 1968'."""
    stem = video.stem
    if " " not in stem and ("." in stem or "_" in stem):
        stem = stem.replace(".", " ").replace("_", " ")
    stem = re.sub(r"[\s\-\[\(]+$", "", RELEASE_JUNK.sub("", stem)).strip() or video.stem
    if show is None:
        parent = video.absolute().parent
        if SEASON_DIR.match(parent.name):
            show = parent.parent.name
        elif analyze_episode_code(stem):
            show = parent.name
    return f"{show} - {stem}" if show and show.lower() not in stem.lower() else stem


def analyze_episode_code(name):
    return re.search(r"(?<![0-9A-Za-z])[sS]?\d{1,2}[eExX]\d{2}(?![0-9A-Za-z])", name) is not None


# ---------------------------------------------------------------- finding files
def find_videos(path, recursive=False):
    if path.is_file():
        return [path]
    pattern = "**/*" if recursive else "*"
    return sorted(p for p in path.glob(pattern)
                  if p.is_file() and p.suffix.lower() in analyze.VIDEO_EXTS and not p.name.startswith(".")
                  and not set(workfiles.FOLDERS) & set(p.relative_to(path).parts))


nfc = workfiles.nfc


def subtitle_files(video):
    """Subtitle files for a video, beside it or in its working folder (pulled out of it, re-timed):
    [{path, lang, tags, aligned, embedded}]. Language comes from the file name (film.fr.srt, film.French.srt) or,
    if the name doesn't say, from the text itself. A name in both places is the working folder's copy."""
    stem, out, found = nfc(video.stem), [], {}
    for d in workfiles.subtitle_dirs(video):
        for p in sorted(d.glob("*.srt")) if d.is_dir() else []:
            found.setdefault(nfc(p.name), p)
    for name, p in sorted(found.items()):
        if name.startswith(".") or not (name == stem + ".srt" or name.startswith(stem + ".")):
            continue
        aligned = re.search(r"\.aligned(\.first(\d+)s)?\.srt$", name)
        base_name = name[:aligned.start()] + ".srt" if aligned else name
        lang, tags = languages.from_filename(base_name, stem)
        if lang is None:
            try:
                lang = languages.guess(" ".join(c["text"] for c in subtitles.parse_srt(p)[:300]))
            except (OSError, ValueError):
                lang = None
        out.append({"path": p, "lang": lang, "tags": tags, "embedded": "embedded" in tags,
                    "aligned": bool(aligned), "aligned_limit": float(aligned.group(2)) if aligned and aligned.group(2)
                    else None, "base": base_name})
    return out


def pick_subtitles(subs, lang, limit=None, accept_unknown=False):
    """The best subtitle file in `lang`: a full-dialogue file you supplied over one pulled out of the video, and its
    re-timed (.aligned) version when there is one that covers `limit`. Returns (path, aligned?) or (None, False).
    accept_unknown: if no file is known to be in `lang`, settle for one whose language can't be told."""
    def usable(s, unknown_ok):
        ok_lang = languages.same(s["lang"], lang) or (unknown_ok and s["lang"] is None)
        return not s["aligned"] and ok_lang and "forced" not in s["tags"]
    plain = [s for s in subs if usable(s, False)] or [s for s in subs if usable(s, accept_unknown)]
    if not plain:
        return None, False
    plain.sort(key=lambda s: (s["embedded"], "sdh" in s["tags"], len(s["path"].name)))
    base = plain[0]["path"]
    for s in subs:
        if s["aligned"] and s["base"] == nfc(base.name) and (s["aligned_limit"] is None or s["aligned_limit"] == limit):
            return s["path"], True
    return base, False


def embedded_text_tracks(video):
    try:
        return [t for t in analyze.subtitle_tracks(video) if t["text"]]
    except SystemExit:
        return []


def audio_language(video):
    try:
        _, astream, _ = analyze.probe(video)
    except SystemExit:
        return None
    return languages.code(((astream or {}).get("tags") or {}).get("language"))


def bts(opts):
    """Is this run about the Behind the Scenes track (--behind-the-scenes)?"""
    return bool(getattr(opts, "behind_the_scenes", False))


def notes_path_for(video, srt, opts=None):
    """An existing notes file for this video (by video name, subtitle name, or the aligned subtitle name),
    else notes-<video name>.json in its working folder (context-notes-files/<video>/). For the Behind the Scenes track:
    behind-the-scenes-<video name>.json there."""
    if bts(opts):
        return workfiles.bts_notes_path(video)
    return workfiles.notes_path(video, srt)


def ass_path_for(video, opts=None):
    return workfiles.bts_ass_path(video) if bts(opts) else Path(str(video.with_suffix("")) + ".notes.ass")


def track_args(opts, facts=None):
    """What make_ass.py is told about the Behind the Scenes track: nothing for the context notes."""
    if not bts(opts):
        return []
    return ["--behind-the-scenes", *(["--facts", facts] if facts else []), *cli_common.spoiler_args(opts)]


def facts_state(path):
    """The fact sheet (research.py): ("complete", how many facts, when it was made), ("partial", ...) for a look-up
    that stopped part-way (the next one picks it up), or ("missing", None, None)."""
    spec = load_notes(path) if path and path.exists() else None
    if not spec or not isinstance(spec.get("facts"), list):
        return "missing", None, None
    if spec.get("complete") and spec["facts"]:
        return "complete", len(spec["facts"]), spec.get("made")
    return "partial", len(spec["facts"]), None


# ---------------------------------------------------------------- what's been done
def film_language(video, opts, spec=None):
    """(language spoken, how we know): --film-language, else the notes file, else the audio track's tag, else English."""
    if opts.film_language:
        return languages.code(opts.film_language), "option"
    if spec and spec.get("film_language"):
        return languages.code(spec["film_language"]), "notes"
    tagged = audio_language(video)
    if tagged and tagged != "en" and tagged in languages.LANGUAGES:
        return tagged, "audio"
    return "en", "default"


def ass_look(ass):
    """What a built .ass says it was built with (its "; Look:" line): {"build", "background", "opacity", "wpm"},
    or None for one built before 0.2.0."""
    try:
        with open(ass, encoding="utf-8-sig", errors="replace") as f:
            m = make_ass.LOOK_LINE.search(f.read(2000))
    except OSError:
        return None
    if not m:
        return None
    return {"build": int(m["build"]), "background": m["background"], "wpm": float(m["wpm"]),
            "opacity": float(m["opacity"]) if m["opacity"] else None,
            "spoilers": {"included": "include", "left out": "leave-out"}.get(m["spoilers"])}


def wanted_look(spec, opts):
    """The look a build would give now: the options given, else the notes file's own, else the defaults."""
    timing = (spec or {}).get("timing")
    saved = timing.get("wpm") if isinstance(timing, dict) else None
    try:
        wpm = float(getattr(opts, "reading_speed", None) or saved or make_ass.DEFAULT_TIMING["wpm"])
    except (TypeError, ValueError):
        wpm = None                                   # a bad value in the notes file: the rebuild says what's wrong
    background = (getattr(opts, "note_background", None) or (spec or {}).get("note_background")
                  or make_ass.DEFAULT_BACKGROUND)
    opacity = getattr(opts, "note_opacity", None)
    if opacity is None:
        opacity = (spec or {}).get("note_opacity", make_ass.DEFAULT_OPACITY)
    try:
        opacity = float(opacity)
    except (TypeError, ValueError):
        opacity = None
    return {"build": make_ass.BUILD, "background": background, "wpm": wpm, "opacity": opacity,
            "spoilers": wanted_spoilers(spec, opts)}


def wanted_spoilers(spec, opts):
    """For the Behind the Scenes track: "include" or "leave-out", as a build would decide now (make_ass.spoiler_choice),
    or None when it would ask (Settings "ask", and the film has no choice of its own yet). None for the context notes."""
    if not bts(opts):
        return None
    given = getattr(opts, "spoilers", None)
    saved = (spec or {}).get("spoilers")
    saved = saved if saved in make_ass.SPOILER_WORDS else None
    for choice in (given, saved, settings.spoilers_default()):
        if choice == "ask":
            return saved                         # asked once per film: its answer, or None (it will be asked)
        if choice in make_ass.SPOILER_WORDS:
            return choice
    return "include"


def ass_current(ass, notes, spec, opts):
    """Is the .ass newer than the notes, and built the way it would be built now?"""
    if not (ass.exists() and notes.exists() and ass.stat().st_mtime >= notes.stat().st_mtime):
        return False
    have, want = ass_look(ass), wanted_look(spec, opts)
    if have is None or want["wpm"] is None or have["build"] < want["build"] or have["background"] != want["background"]:
        return False
    if want["background"] == "see-through" and (want["opacity"] is None or have["opacity"] is None
                                                 or abs(have["opacity"] - want["opacity"]) > 0.05):
        return False
    if bts(opts) and (have["spoilers"] is None or (want["spoilers"] and have["spoilers"] != want["spoilers"])):
        return False
    return abs(have["wpm"] - want["wpm"]) < 0.05


def shown_language(spec, subs):
    """The language of the subtitles a finished film's .ass shows at the bottom: those in the notes file's
    "display_subtitles", else the ones the notes are placed on ("subtitles"). None if it can't be told."""
    name = (spec or {}).get("display_subtitles") or (spec or {}).get("subtitles")
    if not name:
        return None
    return next((s["lang"] for s in subs if nfc(s["path"].name) == nfc(name)), None)


def inspect(video, opts):
    subs = subtitle_files(video)
    film, how = film_language(video, opts)
    display = opts.subs_language or film
    srt, aligned = pick_subtitles(subs, display, opts.limit, accept_unknown=True)
    notes = notes_path_for(video, srt, opts)
    spec = load_notes(notes) if notes.exists() else None
    if spec and spec.get("film_language") and how == "default":
        film, how = film_language(video, opts, spec)
    have = len(spec.get("notes", [])) if spec else 0
    refined = (spec or {}).get("refined")
    ass = ass_path_for(video, opts)
    st = {"video": video, "subs": subs, "srt": srt, "aligned": aligned, "notes": notes, "spec": spec, "have": have,
          "film_language": film, "film_language_from": how, "ass": ass, "display_lang": display, "bts": bts(opts)}
    st["size"] = analyze.picture_size(video)                 # (width, height); a 720x400 film is soft on Plex TV apps
    st["low_res"] = analyze.below_full_hd(st["size"])
    st["long_path"] = long_path(video)                       # Windows without long paths: past its 260-character limit
    st["facts"] = workfiles.facts_path(video) if bts(opts) else None
    st["facts_state"], st["fact_count"], made = facts_state(st["facts"]) if bts(opts) else ("complete", None, None)
    st["facts_ok"] = st["facts_state"] == "complete"
    # Behind the Scenes notes from an older fact sheet (looked up again since) are written again
    st["stale_facts"] = bool(bts(opts) and have and made and (spec or {}).get("facts_made") != made)
    st["notes_ok"] = (have > 0 and covers((spec or {}).get("limit"), opts.limit) and not opts.redo
                      and not st["stale_facts"])
    # parts whose replies couldn't be read: their lines have no notes until they're sent again (asked about)
    st["unreadable"] = len((spec or {}).get("unreadable") or []) if st["notes_ok"] else 0
    st["refined_ok"] = (bool(refined) and not refined.get("stopped_after")       # a refine that stopped part-way
                        and not refined.get("unreadable")                         # or has stretches to send again
                        and covers((refined or {}).get("limit"), opts.limit) and st["notes_ok"])   # isn't finished
    st["ass_ok"] = ass_current(ass, notes, spec, opts)
    # --show-subs asks for subtitles in another language at the bottom than the .ass shows: a rebuild
    want = getattr(opts, "show_subs", None)
    shown = shown_language(spec, subs) if want and spec else None
    st["show_change"] = want if shown is not None and not languages.same(shown, want) else None
    st["done"] = (st["notes_ok"] and st["ass_ok"] and (st["refined_ok"] or opts.no_refine) and not st["unreadable"]
                  and not st["show_change"]
                  and (st["facts_ok"] or (st["facts_state"] == "missing" and st["have"])))
    # only the .ass is behind: a free rebuild, no Claude
    st["rebuild"] = (st["notes_ok"] and (st["refined_ok"] or opts.no_refine) and not st["unreadable"]
                     and (not st["ass_ok"] or st["show_change"]))
    return st


def found_elsewhere(subs):
    """'Casablanca.1942.srt (looks Portuguese)' for subtitle files in other languages."""
    return ", ".join(f"{s['path'].name} ({'looks ' + languages.name(s['lang']) if s['lang'] else 'language unclear'})"
                     for s in subs if not s["aligned"])


def no_subtitles_message(video, lang):
    others = found_elsewhere(subtitle_files(video))
    name = languages.name(lang)
    msg = f"No {name} subtitles for {video.name}."
    if others:
        msg += (f" Found {others}, but this is treated as a film in {name}, so its notes need {name} subtitles."
                f"\n  Put {name} subtitles beside it as {video.stem}.{lang}.srt (the other file can stay)."
                f"\n  If the film really is in another language, add --film-language with that code (e.g. pt).")
    else:
        msg += f" Put them beside it as {video.stem}.srt or {video.stem}.{lang}.srt (none inside the video either)."
    return msg


def status_fields(st, tidy=0):
    """What --status shows about one video, as data for a GUI (the `status` event). `tidy`: how many files an
    earlier version left beside it (tidy.py moves them into its working folder)."""
    spec = st["spec"] or {}
    refined = spec.get("refined") or {}
    return {"path": str(st["video"]), "name": st["video"].name, "done": st["done"],
            "subtitles": st["srt"].name if st["srt"] else None, "film_language": st["film_language"],
            "notes": st["have"], "limit": spec.get("limit"),
            "notes_stopped": st["notes"].with_suffix(".partial.json").exists(),
            "refined": "stopped" if refined.get("stopped_after") else ("yes" if refined else "no"),
            "ass": st["ass"].name if st["ass"].exists() else None, "rebuild": st["rebuild"],
            "unreadable": st["unreadable"], "refine_unreadable": len(refined.get("unreadable") or []), "tidy": tidy,
            "track": workfiles.BTS if st.get("bts") else "context",
            "facts": st.get("fact_count") if st.get("facts_ok") else None,
            "size": size_text(st["size"]), "low_res": st["low_res"], "long_path": st["long_path"]}


def size_text(size):
    return f"{size[0]}x{size[1]}" if size else None


def low_res_note(size):
    """Why a film below 1080p looks soft on Plex (2026-11-09: a TV's Plex app showed a 720x400 episode's notes blurred).
    A TV's Plex app can't draw ASS, so Plex burns the notes into the picture at the video's own size, or turns them
    into plain text. VLC, and any player that draws ASS itself, draws them at the screen's size."""
    return (f"{size_text(size)}, below 1080p: on Plex, a TV app burns the notes in at this size, so they look soft "
            f"(VLC and players that draw ASS themselves are fine)")


def long_path(video):
    """How long this video's working paths would get (workfiles.longest_path), when that's too long for this computer:
    Windows without long paths switched on. Else 0."""
    if fileio.long_paths_ok():
        return 0
    n = workfiles.longest_path(video)
    return n if fileio.too_long(n) else 0


def long_path_note(n):
    return (f"too long for Windows: its working files would need paths of about {n} characters (their folder is named "
            f"after the video, and so are they), past Windows' 260-character limit")


def status_line(st):
    subs = st["srt"].name if st["srt"] else "no .srt (will look inside the video)"
    if not st["srt"] and found_elsewhere(st["subs"]):
        subs = f"none in {languages.name(st['display_lang'])}; found {found_elsewhere(st['subs'])}"
    if st["have"]:
        lim = (st["spec"] or {}).get("limit")
        notes = f"{st['have']} notes" + (f" (first {timecode.fmt_limit(lim)})" if lim else "")
        refined = (st["spec"] or {}).get("refined")
        notes += ((", refine stopped part-way" if refined.get("stopped_after") else ", refined") if refined
                  else ", not refined")
        if refined and refined.get("unreadable"):
            notes += (f" ({len(refined['unreadable'])} stretch(es) of frames came back unreadable; the next run offers "
                      f"to send just those again)")
    else:
        notes = "no notes yet"
    if st.get("bts"):
        looked = {"complete": f"{st['fact_count']} facts looked up",
                  "partial": f"the look-up stopped part-way ({st['fact_count']} facts so far)"}
        notes = ("Behind the Scenes: " + looked.get(st["facts_state"], "not looked up yet") + "; " + notes
                 + ("; written from an earlier look-up, so they'll be written again" if st["stale_facts"] else ""))
    if st["unreadable"]:
        notes += f"; {st['unreadable']} part(s) came back unreadable (the next run offers to send just those again)"
    if st["rebuild"]:
        notes += f"; {st['ass'].name if st['ass'].exists() else 'the .ass'} needs rebuilding (free)"
        if st["show_change"]:
            notes += f" to show the {languages.name(st['show_change'])} subtitles"
    state = "done" if st["done"] else "to do"
    picture = f"\n          picture: {low_res_note(st['size'])}" if st["low_res"] else ""
    if st["long_path"]:
        picture += f"\n          name: {long_path_note(st['long_path'])} (a run stops it and says what to do)"
    return f"  [{state:>5}] {st['video'].name}\n          subtitles: {subs}; {notes}{picture}"


# ---------------------------------------------------------------- running the scripts
class Stop(Exception):
    """This video can't go further (missing files, or you said no)."""


class Hold(Stop):
    """--queued: this video needs a decision nobody is there to make. Nothing was sent for it; the run goes on."""


def run(cmd, cwd):
    say(show_cmd(cmd, cwd))
    with subprocess.Popen(cmd, cwd=cwd) as p:
        try:
            return p.wait()
        except KeyboardInterrupt:
            # Ctrl-C (or a GUI's Cancel) reaches the running step too. Give it time to keep what it can (notes
            # already paid for) and tidy up, rather than the quarter of a second Python allows by default.
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
            raise


def pace(v, opts, last_start):
    """--pace: before video `v`, wait until the minutes have passed since the last video that needed Claude started.
    Returns when this one started, if it needs Claude (a finished video, or one that only needs rebuilding, isn't
    waited for and doesn't count); else `last_start` as it was."""
    if not opts.pace:
        return last_start
    st = inspect(v, opts)
    if st["done"] or st["rebuild"]:
        return last_start
    if last_start is not None:
        import usage
        usage.wait_until(last_start + opts.pace * 60,
                         f"Next: {v.name}, {opts.pace:g} min after the last video started (--pace, or Settings).")
    return time.time()


def plan_stopped(opts):
    """After a video stopped: the plan's weekly stop or a full 5-hour session (not waited out), with no API credits
    allowed. Then every video after it would stop the same way after its local work, so the run ends here."""
    if opts.route != "plan" or opts.api_fallback > 0:
        return None
    import usage
    return usage.week_full() or (None if opts.wait_for_reset else usage.session_full())


# ---------------------------------------------------------------- several videos at once (2026-12-01)
# A run that asks nothing (--yes, or the app's queue) can work on several videos at the same time. Each video is a
# run of this script of its own (--only), so it keeps its own pick-up, its own stops and its own working folder,
# exactly as when the videos go one after another; the parts of one video still go in order.
FORWARDED = ("usage", "waiting", "route", "review")    # a video's events the app still wants (docs/gui-protocol.md)
STOP_WAIT = 30                                         # seconds the videos get to keep what they have after Ctrl-C


def at_once(opts, videos):
    """How many of `videos` this run works on at the same time: 1 unless --at-once (or Settings) asks for more and
    nobody is there to answer questions (several videos asking at once can't be answered)."""
    count = min(int(getattr(opts, "at_once", 1) or 1), len(videos))
    if count < 2 or opts.only or opts.resync:
        return 1
    if not opts.yes:
        say("\nSeveral videos at once (--at-once, or Settings, Claude) is only for runs that ask nothing: --yes, or "
            "the app's queue. This run goes one video at a time.")
        return 1
    return count


def at_once_warning(count, opts):
    api = opts.route == "api" or opts.api_fallback > 0
    return (f"Working on up to {count} videos at once (--at-once, or Settings, Claude). This uses up your "
            f"{'API credits' if opts.route == 'api' else 'Claude plan' + (' (and then API credits)' if api else '')} "
            f"about {count} times as fast, and the stops are less exact: when a limit is reached (90% of a 5-hour "
            f"session, the weekly stop{', the API credit allowed' if api else ''}), the requests already sent for "
            f"the other videos still finish, so it can go past it.")


def start_video(video, child_args):
    """One video's own run: this script again with --only. It answers to nobody (no stdin), and speaks the app's
    protocol whatever this run speaks, so its result and its reasons can be read. It stays in this run's process
    group: Ctrl-C, or the app's Cancel, reaches it as it reaches a step."""
    env = {**os.environ, prompts.ENV: "json", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    return subprocess.Popen([sys.executable, str(HERE / "context_notes.py"), *child_args, "--only", str(video)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", bufsize=1, env=env)


def run_together(videos, opts, child_args, count, start=start_video):
    """Work on `videos`, up to `count` at the same time, in order. Returns {video: result}, like the loop in main().
    Every line a video prints is shown with its number in front ("[2] ..."). When the plan can't go on, no more
    videos are started (the ones running stop by themselves at their next request)."""
    import queue
    import threading
    lines = queue.Queue()

    def read(k, p):
        for line in p.stdout:
            lines.put((k, line.rstrip("\r\n")))
        lines.put((k, None))                     # the end of its output

    say("\n" + at_once_warning(count, opts))
    todo = list(enumerate(videos, 1))
    running, results = {}, {}                    # running: number -> (video, its process)
    halted, plan_stop, last_start = None, None, None

    def finished(k):
        video, p = running.pop(k)
        code = p.wait()
        if video not in results:                 # it ended without saying how: a crash, or it was cancelled (130)
            results[video] = "stopped"
            if code != 130:                      # a cancelled video sends no result (docs/gui-protocol.md)
                prompts.event("video-result", path=str(video), result="stopped",
                              reason=f"It ended without a result (exit code {code}). Its lines in the log say more.")
        say(f"[{k}] {video.name}: {results[video]} ({len(results)} of {len(videos)} finished)")
        return video

    def handle(k, line):
        nonlocal plan_stop
        video = running[k][0]
        if not line.startswith(prompts.PREFIX):
            if line.strip():
                say(f"[{k}] {line}")
            return
        try:
            ev = json.loads(line[len(prompts.PREFIX):])
        except ValueError:
            return
        kind = ev.get("type")
        fields = {a: b for a, b in ev.items() if a not in ("v", "type")}
        if kind == "video-result":
            results[video] = ev.get("result") or "stopped"
            prompts.event(kind, **fields)
        elif kind == "plan-stop":
            plan_stop = plan_stop or ev.get("reason")
        elif kind in ("question", "input"):      # nobody to ask: it takes the safe answer by itself
            say(f"[{k}] (asked, with nobody to answer) {ev.get('text') or ev.get('id')}")
        elif kind in FORWARDED:
            prompts.event(kind, **fields)

    try:
        while todo or running:
            while todo and len(running) < count and not halted:
                k, video = todo.pop(0)
                last_start = pace(video, opts, last_start)
                say(f"\n=== [{k}] {video.name}  ({k} of {len(videos)}) ===")
                prompts.event("video", path=str(video), index=k, total=len(videos))
                p = start(video, child_args)
                running[k] = (video, p)
                threading.Thread(target=read, args=(k, p), daemon=True).start()
            if not running:
                break
            try:
                k, line = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is not None:
                handle(k, line)
                continue
            video = finished(k)
            if results[video] == "stopped" and not halted:
                halted = plan_stop or plan_stopped(opts)
                if halted and todo:
                    say(f"! {halted} The {len(todo)} video(s) not started yet wait for it"
                        + ("." if opts.queued else ": run the same command again then."))
    except KeyboardInterrupt:                    # each video got it too, and is keeping what it has
        deadline = time.time() + STOP_WAIT
        for _, p in running.values():
            try:
                p.wait(timeout=max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                p.kill()
        time.sleep(0.2)                          # their last lines: what each one kept
        while not lines.empty():
            k, line = lines.get_nowait()
            if line and line.strip() and not line.startswith(prompts.PREFIX):
                say(f"[{k}] {line}")
        raise
    except BaseException:                        # this run can't go on: don't leave videos running unwatched
        for _, p in running.values():
            p.kill()
        raise
    if opts.queued and (plan_stop or halted):
        prompts.event("plan-stop", reason=plan_stop or halted)
    return results


def check_route(opts):
    """Before any work: can Claude be reached the way this run is set to? On the plan, Claude Code must be usable;
    when it isn't, use API credits within --api-fallback (each step then moves to them itself, within that
    allowance for the whole run), or ask once (or stop, when nobody can be asked). On the API, the key must be
    there."""
    import claude_api
    import usage
    usage.run_start()                                      # the allowance counts from here, for every step
    if opts.route == "plan":
        import claude_code
        problem = claude_code.problem()
        if problem:
            say(f"Claude Code can't be used here, so the notes can't go on your Claude plan: {problem}")
            if opts.queued:
                prompts.event("plan-stop", reason=problem)
            if opts.api_fallback > 0:
                say(f"The steps will use API credits instead, up to {usage.money(opts.api_fallback)} for this run "
                    f"(--api-fallback, or Settings, Claude).")
            elif opts.yes or not prompts.interactive():
                sys.exit("Stopped before any work. Fix Claude Code (above), or allow API credits for when the plan "
                         "can't be used: Settings, Claude, or --api-fallback 5 (or --route api).")
            elif prompts.confirm(f"Claude Code can't be used here, so the notes can't go on your Claude plan: {problem} "
                                 f"Use API credits for this run instead? Each step shows what it would cost first.",
                                 id="plan.fallback"):
                opts.route = "api"
            else:
                sys.exit("Stopped before any work; nothing was sent.")
        else:
            if opts.api_fallback > 0:                      # allowed, but only works with a key: say so now
                try:
                    claude_api.load_key(opts.api_key_file)
                except SystemExit:
                    say(f"(API credits are allowed if the plan runs out, up to {usage.money(opts.api_fallback)}, but "
                        f"no API key is saved; without one, the run stops there instead.)")
            return                                         # on the plan: no API key needed
    try:
        claude_api.load_key(opts.api_key_file)
    except SystemExit as e:
        sys.exit(str(e))


def script(name, *args):
    return [sys.executable, str(HERE / name), *[str(a) for a in args]]


def common_api_args(opts):
    """What the generate and refine steps are given: the Claude options, who the notes are for, and --yes."""
    out = cli_common.claude_args(opts)
    for flag, value in (("--audience", opts.audience), ("--notes-language", opts.notes_language)):
        if value:
            out += [flag, value]
    if opts.yes:
        out.append("--yes")
    return out


limit_args = cli_common.limit_args
look_args = cli_common.look_args


def rebuild_subtitles(st, opts):
    """The subtitles a finished video's notes were placed on, for a rebuild: what inspect() found, else (a film not
    in English) the other language's, as process() falls back to when writing the notes."""
    if st["srt"] or st["film_language"] == "en":
        return st["srt"]
    other = "en" if languages.same(st["display_lang"], st["film_language"]) else st["film_language"]
    return pick_subtitles(st["subs"], other, opts.limit)[0]


def ass_backup(video, ass):
    """Where the .ass a rebuild replaces is kept: <name>.bak (or .bak2, ...; an older backup is never overwritten) in
    the video's working folder, where the frames step keeps its own (beside the video only for a film an earlier
    version started, as workfiles.place says). Beside the video it looked like a leftover, and Tidy couldn't move it
    when the frames step had already kept a .bak of that name in the folder."""
    return fileio.unique_backup(workfiles.place(video) / ass.name)


def keep_old_ass(video, opts=None):
    """Before a build rewrites the film's .notes.ass (or .behind-the-scenes.notes.ass), keep the one there now (see
    ass_backup)."""
    ass = ass_path_for(video, opts)
    if ass.exists():
        backup = ass_backup(video, ass)
        workfiles.make_dirs(backup.parent)
        shutil.copy2(ass, backup)
        say(f"Kept the old subtitles: {backup.name}")


def rebuild_diff(st, opts):
    """What a rebuild would change for one video, for the page to show before anything is written: the look now and
    after, the subtitles, and the files that change beside the film."""
    video, ass, spec = st["video"], st["ass"], st["spec"] or {}
    have, want = ass_look(ass), wanted_look(st["spec"], opts)
    rows = []

    def row(name, now, after):
        rows.append({"setting": name, "now": now, "after": after, "changed": now != after})

    def shown(value, unit=""):
        return "not recorded (made before 0.2.0)" if value is None else f"{value:g}{unit}"

    row("Box behind the notes", have["background"] if have else "not recorded (made before 0.2.0)", want["background"])
    if want["background"] == "see-through":
        row("Box opacity", shown(have and have["opacity"], "% solid"), shown(want["opacity"], "% solid"))
    row("Words a minute", shown(have and have["wpm"]), shown(want["wpm"]))
    if st.get("bts"):
        words = {"include": "shown", "leave-out": "left out"}
        row("Spoilers", words.get(have and have["spoilers"], "not recorded"),
            words[want["spoilers"]] if want["spoilers"] else "asked when it's rebuilt")
    after_srt = rebuild_subtitles(st, opts)
    row("Subtitles the notes are placed on", st["srt"].name if st["srt"] else "none",
        after_srt.name if after_srt else "none")
    bottom = spec.get("display_subtitles") or "the same as the notes"
    row("Subtitles at the bottom", bottom, f"{opts.show_subs} (--show-subs)" if opts.show_subs else bottom)
    files = []
    if ass.exists():
        files.append(f"Kept: {ass_backup(video, ass).name} (the {ass.name} as it is now)")
    files.append(f"Rebuilt: {ass.name}")
    if ass.name.endswith(".notes.ass") and not st.get("bts"):            # the Behind the Scenes track has none
        files.append(f"Written beside the film: {ass.name[:-len('.notes.ass')]}.en.ass (the Plex copy, which is "
                     "skipped if a file of that name isn't one of ours)")
    track = embed.BTS_TRACK if st.get("bts") else embed.CONTEXT_TRACK
    embedded = video.suffix.lower() == ".mkv" and embed.inspect(video, only=track)["action"] == "current"
    if embedded:
        files.append(f"Out of date inside {video.name}: its {track['title']} track (Embed rewrites the film)")
    return {"video": str(video), "name": video.name, "rows": rows, "files": files, "embedded": embedded}


def get_subtitles(video, lang, opts, required=True, accept_unknown=False):
    """An .srt in `lang` for this video, pulling it out of the video if that's where it is. Checked for damage
    first (Settings: "Check subtitles for damage"); see checked_subtitles."""
    srt, aligned = find_subtitles(video, lang, opts, required, accept_unknown)
    if srt and getattr(opts, "subs_check", True):
        srt, aligned = checked_subtitles(video, lang, srt, aligned, opts)
    return srt, aligned


def checked_subtitles(video, lang, srt, aligned, opts):
    """The subtitles to use instead of `srt` when it's damaged or mislabeled (subcheck.py): another file of the
    language beside the video that's clean (an earlier download), else a clean copy from OpenSubtitles.com (Settings:
    "Get a clean copy when they're damaged", --no-replace-bad-subs), downloaded once. Kept as they are when the film
    already has notes (they're anchored to these lines), or nothing clean turns up. Returns (path, aligned?)."""
    import subcheck
    found = subcheck.problems(fileio.read_text(srt), lang)
    if not found:
        return srt, aligned
    say(f"  ! {srt.name} looks damaged:")
    for line in subcheck.describe(found):
        say(f"      {line}")
    prompts.event("subs-check", video=str(video), where=srt.name,
                  problems={k: {"count": n, "examples": ex} for k, (n, ex) in found.items()})
    if workfiles.notes_path(video, srt).exists():
        say("    This film's notes were written from them, so they're kept. To start from clean subtitles, put them "
            "beside the video and write the notes again.")
        return srt, aligned
    others = [sub["path"] for sub in subtitle_files(video) if languages.same(sub["lang"], lang) and not sub["aligned"]
              and "forced" not in sub["tags"] and sub["path"] != srt and nfc(sub["path"].name) != nfc(srt.name)]
    for other in others:
        if not subcheck.problems(fileio.read_text(other), lang):
            say(f"    Using {other.name} instead: it's clean.")
            return other, False
    if others:
        say("    The other subtitle files in that language are damaged too, so I'm going on with these.")
        return srt, aligned
    if not getattr(opts, "replace_bad_subs", True) or opts.offline:
        say("    Going on with them. A clean copy beside the video (find_subs.py, OpenSubtitles.com) would fix it.")
        return srt, aligned
    import find_subs
    cfg = find_subs.os_load()
    if not cfg:
        say("    No OpenSubtitles.com login saved, so I can't fetch a clean copy (python3 find_subs.py "
            "--set-opensubtitles). Going on with these.")
        return srt, aligned
    say("    Looking for a clean copy on OpenSubtitles.com (uses one of your daily downloads)...")
    try:
        got = find_subs.search_online(video, lang, cfg)
    except (SystemExit, Exception) as e:         # a failed search must not stop the run: the damaged ones still work
        say(f"    ! The search failed: {e}")
        got = None
    if got and not subcheck.problems(fileio.read_text(got), lang):
        say(f"    Using {got.name}: it's clean.")
        return got, False
    if got:
        say(f"    {got.name} is damaged too, so I'm going on with {srt.name}.")
    return srt, aligned


def find_subtitles(video, lang, opts, required=True, accept_unknown=False):
    """An .srt in `lang` for this video, pulling it out of the video if that's where it is."""
    st_subs = subtitle_files(video)
    srt, aligned = pick_subtitles(st_subs, lang, opts.limit, accept_unknown)
    if srt:
        return srt, aligned
    tracks = [t for t in embedded_text_tracks(video) if languages.same(t["lang"], lang)]
    if not tracks:
        if required:
            raise Stop(f"No {languages.name(lang)} subtitles: no {video.stem}.srt (or .{lang}.srt) beside it and no "
                       f"{languages.name(lang)} text track inside it.")
        return None, False
    say(f"Pulling the {languages.name(lang)} subtitles out of the video...")
    if run(script("analyze.py", video, "--sub-lang", lang), video.parent):
        raise Stop("Couldn't extract the subtitles.")
    srt, aligned = pick_subtitles(subtitle_files(video), lang, opts.limit)
    if not srt:
        raise Stop("Extraction ran but no subtitle file appeared.")
    return srt, aligned


def look_further(video, lang, opts, film=None):
    """No subtitles beside the video or inside it: try Subs/ folders and similar names, OpenSubtitles.com (if a
    login is saved) and speech recognition (find_subs.py). Returns the .srt now beside the video, or None."""
    import find_subs
    say(f"No {languages.name(lang)} subtitles beside the video or inside it; looking further...")
    try:
        return _look_further(video, lang, opts, find_subs, film)
    except Stop:
        raise
    except (SystemExit, Exception) as e:        # one video's search must not stop a whole folder
        say(f"  ! Looking for subtitles failed: {e}")
        return None


def _look_further(video, lang, opts, find_subs, film=None):
    # Speech recognition writes what is SAID, so it can only make subtitles in the film's own language.
    can_transcribe = film is None or languages.same(lang, film)

    def ask_yes(q):                   # --download-subs (Settings: always download): yes without asking
        return ask(q, {"y": "yes", "n": "no"}, "y", opts.yes or getattr(opts, "download_subs", False), id="subs.download")

    def ask_no(q):                    # transcribing a whole film is slow: only when asked for, never by --yes
        return ask(q, {"y": "yes", "n": "no"}, "n", opts.yes, id="subs.transcribe")
    got = find_subs.find(video, lang, online=False if opts.offline else None,
                         transcribe=None if can_transcribe else False,
                         ask=lambda q: (ask_no if "speech recognition" in q else ask_yes)(q),
                         model=opts.align_model, limit=opts.limit)
    if got:
        say(f"Using {got.name}.")
    return got


def report_shift_file(video):
    """The corrected subtitle file the last analyze.py --shift auto wrote, if it's there (None if not)."""
    try:
        report = json.loads((workfiles.analysis(video) / "analysis.json").read_text(encoding="utf-8"))
        name = (report.get("shift") or {}).get("file", "")
    except (OSError, ValueError):
        return None
    found = workfiles.find(video, name) if name else None
    return found if found is not None and found.is_file() else None


def sync_original(video, original, opts):
    """Second subtitle files (the original language Claude compares against, or the ones shown on screen with
    --show-subs) must be in step too. Fixes a constant offset; warns about drift. Returns the file to use."""
    say(f"Checking the timing of {original.name} too...")
    if run(script("analyze.py", original, "--video", video, "--frames", "none", "--shift", "auto", *limit_args(opts)),
           video.parent):
        return original
    fixed = report_shift_file(video)
    if fixed:
        say(f"Using {fixed.name} (shifted to match the video).")
        return fixed
    try:
        sync = json.loads((workfiles.analysis(video) / "analysis.json").read_text(encoding="utf-8"))["sync"]
        if sync_decision(sync) == "align":
            say(f"  ! {original.name} drifts against this video, so fewer of its lines will line up. "
                f"analyze.py --align --film-language ... can re-time it.")
    except (OSError, ValueError, KeyError):
        pass
    return original


def match_timing(video, shown, main, notes, opts):
    """Line up subtitles that will only be SHOWN with the main subtitles the notes are placed on, which are
    already in step with the video. Compares the two subtitle files directly (instant, and much more reliable
    than the soundtrack); falls back to the soundtrack if they don't resemble each other."""
    spec = load_notes(notes) if notes.exists() else None
    main_offset = float((spec or {}).get("video_offset", 0) or 0)
    off, strength, corr = analyze.subtitle_offset(subtitles.parse_srt(shown), subtitles.parse_srt(main))
    if strength < 1.3 or corr < 0.4:
        say(f"{shown.name} and {main.name} don't line up clearly, so checking {shown.name} against the soundtrack.")
        return sync_original(video, shown, opts)
    off = round(off + main_offset, 1)
    if abs(off) < 0.5:              # different subtitlers time lines a few tenths apart; that's in step
        say(f"{shown.name} is in step with {main.name} (within {abs(off):.1f} s).")
        return shown
    say(f"{shown.name} is {abs(off):.1f} s {'early' if off > 0 else 'late'} compared with {main.name}; fixing that.")
    if run(script("analyze.py", shown, "--shift", f"{off:+.1f}"), video.parent):
        return shown
    fixed = analyze.aligned_path(shown)
    return fixed if fixed.exists() else shown


def sync_decision(sync):
    """'ok', 'offset' (constant, measured), 'align' (drifts or different cut) or 'unknown' (couldn't measure)."""
    if "--align" in (sync.get("verdict") or ""):
        return "align"
    if sync.get("offset") is None:
        return "unknown"
    return "ok" if abs(sync["offset"]) < 0.25 else "offset"


def have_whisper():
    if os.environ.get("CONTEXT_NOTES_WHISPER") == "0":        # tests: take the sound-only paths
        return False
    try:
        import importlib.util
        return importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        return False


def check_sync(video, srt, film, display_lang, embedded, opts):
    """Local sync check; may re-time the subtitles. Returns (srt to use, assume_synced, offset or None)."""
    say("Checking the subtitles against the soundtrack (local, free)...")
    if run(script("analyze.py", srt, "--video", video, "--frames", "none", "--shift", "auto", *limit_args(opts)),
           video.parent):
        raise Stop("The sync check failed.")
    try:
        sync = json.loads((workfiles.analysis(video) / "analysis.json").read_text(encoding="utf-8"))["sync"]
    except (OSError, ValueError, KeyError):
        raise Stop("The sync check didn't leave a report to read.")
    decision = sync_decision(sync)
    if decision == "ok":
        return srt, False, 0.0
    if decision == "offset":
        fixed = report_shift_file(video)
        if fixed is None:
            raise Stop("The timing could be fixed with a constant shift, but no corrected file was written.")
        say(f"Fixed the timing: {fixed.name} is {srt.name} shifted {sync['offset']:+.2f} s (your original is untouched).")
        return fixed, True, 0.0
    if decision == "unknown":
        if embedded:
            say("Couldn't measure the sync, but these subtitles came from inside the video, so they should be in step.")
            return srt, True, None
        if opts.queued:
            raise Hold("Held for you: the sync couldn't be measured (not enough clear dialogue). Run this video "
                       "while you're there to decide.")
        yes = ask("Couldn't measure the sync (not enough clear dialogue). Treat the subtitles as in sync?",
                  {"y": "yes, treat as in sync", "n": "no, refine will only add on-screen notes"}, "y", opts.yes,
                  id="sync.unmeasured")
        return srt, yes == "y", None

    # The timing drifts, or the subtitles are from a different cut.
    if opts.queued:
        raise Hold("Held for you: the subtitle timing doesn't match this video all the way through. Run this video "
                   "while you're there to decide.")
    can_align = languages.same(display_lang, film or "en")
    choices = {}
    if can_align:
        choices["a"] = "re-time them with speech recognition (local, free, slow)"
    choices["c"] = "carry on (notes about dialogue may be mistimed; refine adds on-screen notes only)"
    choices["s"] = "skip this video"
    if not can_align:
        say(f"  (Re-timing needs subtitles in the language being spoken; these are {languages.name(display_lang)} "
            f"and the film is in {languages.name(film)}. Look for subtitles made for this exact release.)")
    elif not have_whisper():
        say("  (Re-timing needs faster-whisper:  pip3 install -r requirements.txt)")
        del choices["a"]
    default = "a" if "a" in choices else "c"
    pick = ask("The subtitle timing doesn't match this video all the way through. What now?", choices, default, opts.yes,
               id="sync.drift")
    if pick == "s":
        raise Stop("Skipped at your request.")
    if pick == "c":
        return srt, False, None
    cmd = script("analyze.py", srt, "--video", video, "--align", "--frames", "none", *limit_args(opts))
    if film and film != "en":
        cmd += ["--film-language", film]
    if opts.align_model:
        cmd += ["--model", opts.align_model]
    if run(cmd, video.parent):
        raise Stop("Re-timing failed.")
    aligned = analyze.aligned_path(srt, opts.limit if opts.limit else None, video)
    if not aligned.exists():
        raise Stop(f"Re-timing ran but {aligned.name} wasn't written.")
    kept, total = len(subtitles.parse_srt(aligned)), len(subtitles.limit_cues(subtitles.parse_srt(srt), opts.limit))
    if kept < 0.5 * total:
        rejected = aligned.with_name(aligned.name + ".rejected")
        aligned.replace(rejected)               # out of the way, or the next run would pick it up as the timing
        say(f"  ! Re-timing only placed {kept} of {total} lines (the speech recognition couldn't follow these "
            f"subtitles), so I'm not using it (kept as {rejected.name}). Carrying on with the original timing: "
            f"refine adds on-screen notes only.")
        return srt, False, None
    return aligned, True, 0.0


def alignment_step(video, srt, notes, film, display_lang, original, opts):
    """Check every note against the speech in the seconds before it (align_check.py) and offer to fix stretches
    that are out. Runs when asked (--check-alignment), when a transcript is already cached (then it's quick), or
    when you say yes to the question. Returns the subtitle file to build from (a fixed copy, or `srt`)."""
    import align_check
    if opts.no_alignment_check or not notes.exists():
        return srt
    folder = workfiles.analysis(video)
    cached = align_check.find_transcript(folder, film, opts.limit) if folder.exists() else None
    if not (opts.check_alignment or cached):
        if (opts.yes or not prompts.interactive()) and not prompts.yes_to_all():
            say("(Every note's timing can be checked against the speech: --check-alignment. It transcribes the "
                "soundtrack once, which is slow.)")
            return srt
        if ask("Check every note's timing against the speech? (speech recognition: local, free, slow the first time)",
               {"y": "yes", "n": "no"}, "y", id="alignment.check") == "n":
            return srt
    if not languages.same(display_lang, film) and original is None:
        say(f"(Skipping the alignment check: the {languages.name(display_lang)} subtitles can only be measured through "
            f"{languages.name(film)} ones, and there are none.)")
        return srt
    args = [video, srt, notes, "--window", f"{opts.window:g}", "--film-language", film or "en", *limit_args(opts)]
    if original is not None and not languages.same(display_lang, film):
        args += ["--original-subs", original]
    if opts.align_model:
        args += ["--model", opts.align_model]
    say("Checking every note against the speech before it...")
    prompts.event("step", step="alignment")
    if run(script("align_check.py", *args), video.parent):
        say("  (The alignment check couldn't finish; the notes are built as they are.)")
        return srt
    try:
        runs = json.loads((folder / "alignment.json").read_text(encoding="utf-8"))["stretches"]
    except (OSError, ValueError, KeyError):
        return srt
    if not runs:
        return srt
    if opts.queued:             # repeated lines can fool the check (CLAUDE.md, Known pitfalls): report, don't move
        reason = (f"The timing check found {len(runs)} stretch(es) of subtitles that may be out. Nothing was moved. "
                  f"Run this video with the timing check while you're there to decide.")
        say(f"  ! {reason}")
        prompts.event("review", path=str(video), reason=reason)
        return srt
    if ask(f"Move the {len(runs)} stretch(es) of subtitles that are out to match the speech, and rebuild the notes? "
           "(writes a corrected copy; the original stays)", {"y": "yes", "n": "no"}, "y", opts.yes,
           id="alignment.fix") == "n":
        return srt
    if run(script("align_check.py", *args, "--fix"), video.parent):
        return srt
    fixed = align_check.fixed_path(srt, video)
    if not fixed.exists():
        return srt
    keep_old_ass(video)
    if run(script("make_ass.py", fixed, notes, "--video", video, *look_args(opts)), video.parent):
        raise Stop("Rebuilding the .ass from the corrected subtitles failed.")
    say(f"Rebuilt {ass_path_for(video).name} from {fixed.name}.")
    return fixed


def original_for(video, film, display_lang, opts):
    """The original-language subtitles for a film watched with translated ones (None if not needed or not found)."""
    if languages.same(display_lang, film):
        return None
    try:
        original, _ = get_subtitles(video, film, opts, required=False)
    except Stop:
        return None
    return original


def process(video, opts):
    st = inspect(video, opts)
    if st["long_path"]:      # stop before any work: every file in its folder would fail ("cannot find the path")
        raise Stop(f"This video's name is {long_path_note(st['long_path'])}.\n  {fileio.LONG_PATHS_HOW}")
    if opts.resync:
        return resync(video, st, opts)
    if st["done"] and not opts.show_subs:
        say(f"Already done: notes written{' and refined' if st['refined_ok'] else ''}, {st['ass'].name} is up to date. "
            + ("(--research-again looks the film up again and starts over)" if bts(opts) else "(--redo starts over)"))
        if opts.check_alignment and st["srt"] and not bts(opts):
            alignment_step(video, st["srt"], st["notes"], st["film_language"], st["display_lang"],
                           original_for(video, st["film_language"], st["display_lang"], opts), opts)
        return "done"
    placed_on = rebuild_subtitles(st, opts) if st["rebuild"] else None
    if placed_on and not opts.show_subs and not opts.check_alignment:
        say(f"The notes are done; rebuilding {st['ass'].name} (free: nothing is sent to Claude).")
        say(f"$ cd {shlex.quote(str(video.absolute().parent))}")
        prompts.event("step", step="build")
        keep_old_ass(video, opts)
        if run(script("make_ass.py", placed_on, st["notes"], "--video", video, *look_args(opts), *track_args(opts)),
               video.parent):
            raise Stop("Building the .ass failed.")
        say(f"Ready: play {video.name} in VLC; {st['ass'].name} is beside it.")
        return "ready"
    say(f"$ cd {shlex.quote(str(video.absolute().parent))}")
    if st["low_res"]:
        say(f"Note: {low_res_note(st['size'])}")
    prompts.event("step", step="subtitles")

    film = st["film_language"]
    foreign = film != "en"
    if st["film_language_from"] == "audio":
        say(f"The audio track is tagged {languages.name(film)}, so I'm treating this as a {languages.name(film)} "
            f"film. (If that's wrong, rerun with --film-language en.)")

    # 1. subtitles. For a film not in English, the default is its own language's subtitles, with notes in English.
    display_lang = opts.subs_language or film
    srt, aligned = get_subtitles(video, display_lang, opts, required=False, accept_unknown=True)
    if srt is None and foreign:
        other = "en" if display_lang == film else film
        srt, aligned = get_subtitles(video, other, opts, required=False)
        if srt:
            say(f"No {languages.name(display_lang)} subtitles, so I'll use the {languages.name(other)} ones.")
            display_lang = other
    if srt is None:
        srt = look_further(video, display_lang, opts, film)
        aligned = False
    if srt is None:
        raise Stop(no_subtitles_message(video, display_lang))
    original = None
    if foreign and display_lang != film:
        original, original_aligned = get_subtitles(video, film, opts, required=False)
        if original:
            if not original_aligned:
                original = sync_original(video, original, opts)
            say(f"Original-language subtitles: {original.name} (Claude compares them with what you'll read).")
        else:
            say(f"No {languages.name(film)} subtitles found, so Claude can't compare the translation with the "
                f"original wording. Add {video.stem}.{film}.srt beside the video for richer notes.")
    if foreign:
        shown_lang = languages.name(opts.show_subs or display_lang)
        say(f"Film language: {languages.name(film)}. Notes written from the {languages.name(display_lang)} "
            f"subtitles, in {opts.notes_language or 'English'}. On screen: {shown_lang} subtitles"
            + ("" if opts.show_subs else " (--show-subs en for English)") + ".")
    say(f"Subtitles: {srt.name}" + (" (re-timed to this video)" if aligned else ""))
    embedded = ".embedded" in srt.name
    notes = notes_path_for(video, srt, opts)
    spec = load_notes(notes) if notes.exists() else None
    have = len((spec or {}).get("notes", []))

    need_generate = opts.redo or not have
    extend = False                               # keep the notes there are and write only the rest
    if have and not opts.redo and not covers(spec.get("limit"), opts.limit):
        lim = timecode.fmt_limit(spec["limit"])
        want = "the whole video" if not opts.limit else f"the first {timecode.fmt_limit(opts.limit)}"
        pick = ask(f"{notes.name} only covers the first {lim}. Write notes for {want}? Adding to them keeps these "
                   f"{have} notes and sends only what comes after {lim}; starting again sends everything (the old "
                   f"file is kept as .bak).",
                   {"a": "add the rest", "s": "start again", "n": "no, keep these"}, "a", opts.yes,
                   id="notes.limited")
        need_generate, extend = pick in ("a", "s"), pick == "a"
    refined = (spec or {}).get("refined")
    need_refine = not opts.no_refine and (need_generate or not refined or not covers(refined.get("limit"), opts.limit)
                                          or bool(refined.get("stopped_after"))      # refine_notes asks to pick up
                                          or bool(refined.get("unreadable")))        # ...or to send those again
    unread = (spec or {}).get("unreadable") or []
    retry_only = False                           # send again just the lines whose replies couldn't be read
    if unread and have and not opts.redo and not need_generate:
        where = ", ".join(f"{u['lines'][0]} to {u['lines'][1]}" for u in unread if isinstance(u, dict) and
                          len(u.get("lines") or []) == 2)
        if ask(f"Claude's reply for {len(unread)} part(s) of {notes.name} couldn't be read last time, so lines "
               f"{where} have no notes. Send just those lines again?",
               {"y": "yes, send just those lines", "n": "no, not now"}, "y", opts.yes, id="notes.unreadable") == "y":
            need_generate, extend, retry_only = True, True, True     # the frames step isn't needed for this

    # 2. sync (only before writing notes: re-timing afterwards could break notes anchored by line number)
    assume_synced, offset = aligned or embedded, None
    if need_generate and not aligned and not retry_only:
        prompts.event("step", step="sync")
        srt, assume_synced, offset = check_sync(video, srt, film, display_lang, embedded, opts)
        notes = notes_path_for(video, srt, opts) if not have else notes

    title = opts.title or guess_title(video, opts.show)
    lang_args = (["--film-language", film] if foreign else []) + (["--original-subs", original] if original else [])

    # Subtitles on screen: by default the ones the notes are written from; --show-subs picks another language
    # (e.g. notes found in the French, English subtitles shown). make_ass.py remembers the choice.
    display_args = []
    if opts.show_subs:
        if languages.same(opts.show_subs, display_lang):
            display_args = ["--display-subs", srt]                  # also switches back from an earlier choice
        else:
            shown, shown_aligned = get_subtitles(video, opts.show_subs, opts)
            if not shown_aligned:
                shown = match_timing(video, shown, srt, notes, opts)
            say(f"On screen: {shown.name} ({languages.name(opts.show_subs)}); the notes stay where they were "
                f"found in {srt.name}.")
            display_args = ["--display-subs", shown]
    lang_args += display_args

    # 2b. the Behind the Scenes track: Claude looks the film up first (research.py), and the notes come from that.
    # A look-up that stopped part-way is picked up (--research-again too: it only starts over a finished sheet), and
    # notes written from an older sheet are written again.
    facts = workfiles.facts_path(video) if bts(opts) else None
    if facts is not None:
        state, count, made = facts_state(facts)
        if (state != "complete" and (need_generate or need_refine or state == "partial")) or opts.research_again:
            say(f"Looking up “{title}” for its Behind the Scenes notes...")
            prompts.event("step", step="research")
            cmd = script("research.py", video, "--title", title, *cli_common.claude_args(opts),
                         *(["--again"] if opts.research_again else []),
                         *(["--commentary", opts.commentary] if opts.commentary else []),
                         *(["--yes"] if opts.yes else []))
            if run(cmd, video.parent):
                raise Stop("Stopped at the look-up step. What it found so far is kept; run it again to pick up.")
            state, count, made = facts_state(facts)
        if state != "complete":
            if need_generate or need_refine or state == "partial":
                raise Stop(f"The fact sheet ({facts.name}) isn't finished, so the Behind the Scenes notes can't be "
                           f"written. Run it again to pick up the look-up.")
        else:
            say(f"Fact sheet: {facts.name} ({count} facts).")
            if have and made and (spec or {}).get("facts_made") != made and not need_generate:
                say("The notes were written from an earlier look-up, so they're written again from this one.")
                need_generate, extend = True, False
                need_refine = not opts.no_refine

    # 3. Claude writes the notes
    if need_generate:
        say(f"Writing the notes for “{title}”...")
        prompts.event("step", step="generate")
        cmd = script("make_ass.py", srt, notes, "--generate", "--video", video, "--title", title,
                     *limit_args(opts), *lang_args, *common_api_args(opts), *look_args(opts), *track_args(opts, facts))
        if offset:
            cmd += ["--offset", f"{offset:+.2f}"]
        if have:
            cmd.append("--extend" if extend else "--force")
        if run(cmd, video.parent):
            raise Stop("Stopped at the note-writing step (nothing more was sent).")

    # 4. Claude refines them with the video
    if need_refine:
        say("Improving the notes using the video's frames...")
        prompts.event("step", step="refine")
        cmd = script("make_ass.py", srt, notes, "--refine", "--video", video, "--frames", opts.frames,
                     *limit_args(opts), *lang_args, *common_api_args(opts), *look_args(opts), *track_args(opts, facts))
        if assume_synced:
            cmd.append("--assume-synced")
        if run(cmd, video.parent):
            raise Stop("Stopped at the refine step. The notes written so far are kept, and the .ass is built from them.")

    # 5. make sure the .ass is current
    ass = ass_path_for(video, opts)
    stale = not ass_current(ass, notes, load_notes(notes), opts)
    if not need_generate and not need_refine and (stale or display_args):
        prompts.event("step", step="build")
        keep_old_ass(video, opts)
        if run(script("make_ass.py", srt, notes, "--video", video, *display_args, *look_args(opts), *track_args(opts)),
               video.parent):
            raise Stop("Building the .ass failed.")
    if not bts(opts):                            # the alignment check is about the context notes' timing
        alignment_step(video, srt, notes, film, display_lang, original, opts)
    say(f"Ready: play {video.name} in VLC; {ass.name} is beside it.")
    return "ready"


def embed_step(video, opts):
    """--embed: put the finished notes inside an .mkv (embed.py checks the new file and keeps the original; an .mp4
    can't hold the styled notes, so it stays as it is). True if all is well."""
    if video.suffix.lower() != ".mkv":
        say(f"(--embed: {video.name} stays as it is; only .mkv films can hold the notes for now.)")
        return True
    say("Putting the notes inside the film (no Claude, no cost)...")
    prompts.event("step", step="embed")
    return run(script("embed.py", video, *(["--yes"] if opts.yes else [])), video.parent) == 0


def left_beside(videos):
    """{video: [(file, where it goes)]} for the files earlier versions left beside these videos (tidy.py)."""
    out, folders = {}, {}
    for v in videos:
        folders.setdefault(v.parent, []).append(v)
    for d in folders:
        plan, _ = workfiles.old_files(d)
        out.update({v: moves for v, moves in plan.items() if v in folders[d]})
    return out


# ---------------------------------------------------------------- --resync: the video was swapped for another copy
def other_working_folder(video):
    """This video's working folder under another file type (context-notes-files/<stem>.mp4/ for <stem>.mkv): what a swap
    that changed the type leaves behind, since the folder is named after the whole file name. The folder if there
    is exactly one, else None."""
    base = workfiles.folder(video).parent
    if not base.is_dir():
        return None
    stem, name = workfiles.nfc(video.stem), workfiles.nfc(video.name)
    found = [d for d in base.iterdir() if d.is_dir() and workfiles.nfc(d.name) != name
             and workfiles.nfc(Path(d.name).stem) == stem and Path(d.name).suffix.lower() in workfiles.VIDEO_EXTS]
    return found[0] if len(found) == 1 else None


def shift_video_times(spec, shift):
    """Move everything in the notes file that is on the video's clock with `shift(seconds) -> seconds`: the frames
    step's on-screen notes (`at_video`; the dialogue notes follow their lines, placed `video_offset` later) and the
    refine record's stretches. Returns how many notes moved."""
    moved = 0
    for n in spec.get("notes", []):
        if "at_video" in n:
            n["at_video"] = timecode.srt_ts(max(0.0, shift(timecode.parse_ts(n["at_video"]))))
            moved += 1
    refined = spec.get("refined") or {}
    for u in refined.get("unreadable") or []:
        for key in ("from", "to"):
            if isinstance(u, dict) and isinstance(u.get(key), (int, float)):
                u[key] = round(shift(u[key]), 2)
    stopped = refined.get("stopped_after")
    if isinstance(stopped, dict) and isinstance(stopped.get("time"), (int, float)):
        stopped["time"] = round(shift(stopped["time"]), 2)
    return moved


def line_shift(old_cues, new_cues, before=0.0):
    """How the new copy moved each moment of the old one, read off the subtitles re-timed to it: a time on the old
    video's clock moves as the nearest line did. Re-timing moves lines in stretches (Father Ted S01E01's 1080p
    copy: +0.62 s to 14:37, +8.34 s from 15:08), so the nearest line's move is the right one for everything but a
    moment in the gap between two stretches. `before` is where the old subtitles sat from the old video
    (`video_offset`): the notes' times are on the video's clock, the lines' on the subtitles'."""
    import bisect
    starts = [c["start"] for c in old_cues]
    deltas = [n["start"] - o["start"] for o, n in zip(old_cues, new_cues)]

    def shift(t):
        s = t - before
        i = bisect.bisect_left(starts, s)
        if i > 0 and (i == len(starts) or s - starts[i - 1] <= starts[i] - s):
            i -= 1
        return s + deltas[i]
    return shift


def retime_for_resync(video, srt, st, opts):
    """Re-time the notes' subtitles to the new copy with speech recognition (analyze.py --align). Returns the
    re-timed file and the stretches it found; Stop when it can't be done or didn't place every line."""
    if not have_whisper():
        raise Stop("Re-timing needs faster-whisper (pip3 install -r requirements.txt). Nothing was changed.")
    cmd = script("analyze.py", srt, "--video", video, "--align", "--frames", "none")
    if st["film_language"] and st["film_language"] != "en":
        cmd += ["--film-language", st["film_language"]]
    if opts.align_model:
        cmd += ["--model", opts.align_model]
    if run(cmd, video.parent):
        raise Stop("Re-timing failed. Nothing was changed.")
    aligned = analyze.aligned_path(srt, None, video)
    if not aligned.exists():
        raise Stop(f"Re-timing ran but {aligned.name} wasn't written. Nothing was changed.")
    kept, total = len(subtitles.parse_srt(aligned)), len(subtitles.parse_srt(srt))
    if kept != total:
        rejected = aligned.with_name(aligned.name + ".rejected")
        aligned.replace(rejected)               # out of the way, or a later run would pick it up as the timing
        raise Stop(f"Re-timing placed {kept} of {total} lines, and the notes need every line (they are anchored to "
                   f"them). Nothing was changed; the re-timed file is kept as {rejected.name}.")
    try:
        stretches = json.loads((workfiles.analysis(video) / "analysis.json").read_text(encoding="utf-8")
                               )["alignment"]["segments"]
    except (OSError, ValueError, KeyError):
        stretches = []
    return aligned, stretches


def drop_old_transcripts(video):
    """Transcripts cached by --align and the alignment check are of the old copy's soundtrack, and nothing checks
    which file they came from (the soundtrack cache does). Removed before anything measures the new copy, so --align
    and the alignment check transcribe it (found on Father Ted S01E01, 2026-11-09: --align after a stopped --resync
    "aligned" to the old copy's cached transcript in under a second)."""
    folder = workfiles.analysis(video)
    old = sorted(folder.glob("transcript-*.jsonl")) if folder.is_dir() else []
    for p in old:
        p.unlink()
    if old:
        say(f"Removed {len(old)} cached transcript(s) of the old copy ({', '.join(p.name for p in old)}); the "
            f"alignment check makes a new one.")


def resync(video, st, opts):
    """--resync: the video file was swapped for another copy of the same film (a 1080p one, say; 2026-11-09).
    Re-times the subtitles the notes were placed on to the new copy with speech recognition (analyze.py --align),
    moves each on-screen note as the lines around it moved (`line_shift`; a different cut moves them in stretches:
    the 1080p Father Ted has 7.7 s more in the middle of S01E01), and rebuilds the .ass. Without faster-whisper, the
    sound-only sync check measures a constant shift instead, and `video_offset` places the dialogue notes. Nothing
    is sent to Claude."""
    if not st["have"]:
        other = other_working_folder(video)
        if other is None:
            raise Stop(f"No notes for {video.name} to resync (none in {workfiles.base(video.parent).name}/"
                       f"{video.name}/).")
        base = workfiles.base(video.parent).name
        if ask(f"No notes under {base}/{video.name}/, but {other.name}/ there has some (the file type "
               f"changed?). Rename that folder to {video.name}/ so this video finds its notes?",
               {"y": "yes", "n": "no"}, "y", opts.yes, id="resync.folder") == "n":
            raise Stop("Left as it is.")
        other.rename(workfiles.folder(video))
        say(f"Renamed {base}/{other.name}/ to {base}/{video.name}/.")
        st = inspect(video, opts)
        if not st["have"]:
            raise Stop(f"Still no notes for {video.name}.")
    spec, notes = st["spec"], st["notes"]
    srt = workfiles.find(video, spec["subtitles"]) if spec.get("subtitles") else None
    if srt is None or not srt.is_file():
        srt = rebuild_subtitles(st, opts)
    if srt is None:
        raise Stop("Can't find the subtitles the notes were placed on.")
    say(f"$ cd {shlex.quote(str(video.absolute().parent))}")
    if st["low_res"]:
        say(f"Note: {low_res_note(st['size'])}")
    drop_old_transcripts(video)         # before anything measures: --align would otherwise align to the old copy
    before = float(spec.get("video_offset", 0) or 0)
    on_video = sum(1 for n in spec.get("notes", []) if "at_video" in n)
    dialogue = st["have"] - on_video
    shift = aligned = None
    prompts.event("step", step="sync")
    if have_whisper():
        # Speech recognition, not the sound-only check: under a laugh track that check is about ±1 s, and it called
        # Father Ted's Christmas special a constant +1.58 s when the 1080p copy had four cuts adding up to 22 s.
        if ask(f"Re-time the subtitles to this copy with speech recognition (local, free), move the {on_video} "
               f"on-screen note(s) with the lines around them, and rebuild {st['ass'].name}? (the notes file and the "
               f"subtitles are kept as .bak)", {"y": "yes", "n": "no"}, "y", opts.yes, id="resync.align") == "n":
            raise Stop("Nothing moved.")
        aligned, stretches = retime_for_resync(video, srt, st, opts)
        old_cues, new_cues = subtitles.parse_srt(srt), subtitles.parse_srt(aligned)
        most = max((abs(n["start"] - o["start"]) for o, n in zip(old_cues, new_cues)), default=0.0)
        if most < 0.25:
            say(f"The notes already fit this copy (no line moved more than {most:.2f} s): nothing to move.")
            aligned.unlink()
            if not st["rebuild"]:
                say(f"Already done: {st['ass'].name} is up to date.")
                return "done"
            aligned = None
        else:
            shift, measured = line_shift(old_cues, new_cues, before), 0.0
            found = ", ".join(f"{x['offset']:+.2f} s from {x['from']}" for x in stretches) or "no stretches reported"
            how = f"with the lines around them ({len(stretches)} stretch(es): {found})"
            record = {"method": "align", "stretches": stretches, "subtitles_before": srt.name}
    else:
        say(f"Measuring {srt.name} against {video.name} (local, free; sound only: faster-whisper isn't installed)...")
        if run(script("analyze.py", srt, "--video", video, "--frames", "none", *limit_args(opts)), video.parent):
            raise Stop("The sync check failed.")
        try:
            sync = json.loads((workfiles.analysis(video) / "analysis.json").read_text(encoding="utf-8"))["sync"]
        except (OSError, ValueError, KeyError):
            raise Stop("The sync check didn't leave a report to read.")
        decision = sync_decision(sync)
        if decision == "unknown":
            raise Stop("Couldn't measure the sync (not enough clear dialogue), so nothing was changed.")
        if decision == "align":
            raise Stop(f"{sync['verdict']} This copy isn't the old one shifted by a constant amount (a different cut, "
                       f"or the laugh track hides the shift). Re-timing it to the speech needs faster-whisper "
                       f"(pip3 install -r requirements.txt), then run --resync again. Nothing was changed.")
        measured = 0.0 if decision == "ok" else float(sync["offset"])
        delta = round(measured - before, 2)
        if abs(delta) < 0.25:
            say(f"The notes already fit this copy (offset {measured:+.2f} s, was {before:+.2f} s): nothing to move.")
            if not st["rebuild"]:
                say(f"Already done: {st['ass'].name} is up to date.")
                return "done"
        else:
            if ask(f"Move the {on_video} on-screen note(s) by {delta:+.2f} s, place the {dialogue} dialogue notes "
                   f"{measured:+.2f} s from their lines (was {before:+.2f} s), and rebuild {st['ass'].name}? "
                   f"(the notes file is kept as .bak)", {"y": "yes", "n": "no"}, "y", opts.yes, id="resync.move") == "n":
                raise Stop("Nothing moved.")
            shift, how, record = (lambda t: t + delta), f"by {delta:+.2f} s", {"moved_by": delta}
    if shift is not None:
        backup = fileio.unique_backup(notes)
        shutil.copy2(notes, backup)
        moved = shift_video_times(spec, shift)
        kept = []
        if aligned is not None:
            if workfiles.in_folder(srt) and workfiles.DERIVED_SUFFIX.search(srt.stem).group(0):
                old_srt = fileio.unique_backup(srt)         # a re-timed working copy: the new timing takes its name
                shutil.copy2(srt, old_srt)
                aligned.replace(srt)
                kept.append(f"the old subtitles as {old_srt.name}")
            else:                                           # the original stays as it is (rule 4): the notes move on
                spec["subtitles"], srt = aligned.name, aligned
        spec["video_offset"] = round(measured, 2)
        spec["resynced"] = {"date": time.strftime("%Y-%m-%d"), "video_offset_before": before, **record}
        fileio.write_text_safely(notes, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
        where = (f"the dialogue notes now sit {measured:+.2f} s from their lines" if aligned is None
                 else "the dialogue notes follow their re-timed lines")
        say(f"Moved {moved} on-screen note(s) {how}; {where}. The old notes file is kept as "
            f"{', '.join([backup.name, *kept])}.")
    prompts.event("step", step="build")
    keep_old_ass(video, opts)
    if run(script("make_ass.py", srt, notes, "--video", video, *look_args(opts), *track_args(opts)), video.parent):
        raise Stop("Building the .ass failed.")
    say(f"Ready: play {video.name} in VLC; {st['ass'].name} is beside it.")
    if opts.check_alignment and not bts(opts):
        alignment_step(video, srt, notes, st["film_language"], st["display_lang"],
                       original_for(video, st["film_language"], st["display_lang"], opts), opts)
    return "ready"


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", help="a video file, or a folder of them")
    ap.add_argument("--status", action="store_true", help="show what's done and what's left, then stop")
    ap.add_argument("--preview-rebuild", action="store_true",
                    help="show what a rebuild would change (the settings now and after, and the files), and change nothing")
    cli_common.add_limit_arg(ap, "only the first part of each video, e.g. 5:00, 300 or 5m (for testing)")
    ap.add_argument("--film-language", metavar="LANG",
                    help="language spoken in the video: fr, de, es, ... (default: from the audio track's tag, else en)")
    ap.add_argument("--subs-language", metavar="LANG",
                    help="subtitles Claude writes the notes from (default: the film's own language, so a French film's "
                         "notes explain the French). en: work from English subtitles, compared with the original. "
                         "To only change what's SHOWN on screen, use --show-subs")
    ap.add_argument("--show-subs", metavar="LANG",
                    help="subtitles to show on screen, e.g. en: notes found in the French, English subtitles shown. "
                         "No API cost if the notes exist (just rebuilds the .ass); remembered for later runs")
    ap.add_argument("--show", help="show name for the titles Claude sees (default: guessed from the folder names)")
    ap.add_argument("--title", help="full title, for a single video (default: show name + file name)")
    ap.add_argument("--yes", action="store_true",
                    help="don't stop to ask: approve the API costs and take the default answer to every question")
    ap.add_argument("--queued", action="store_true",
                    help="for the app's queue, with nobody watching: like --yes, but only on the Claude plan (never "
                         "API credits), a full 5-hour session is waited out, \"Yes to all questions\" is ignored, a "
                         "video whose subtitle timing needs a decision is held, and the timing check only reports")
    ap.add_argument("--no-refine", action="store_true", help="skip the (pricier) video-frames step")
    ap.add_argument("--redo", action="store_true", help="write the notes again even if they exist (old ones kept as .bak)")
    ap.add_argument("--resync", action="store_true",
                    help="the video file was swapped for another copy of the same film (a 1080p one, say): measure "
                         "the notes' subtitles against it again, move the notes to fit (the on-screen notes from the "
                         "frames step too) and rebuild the .ass. Free; nothing is sent to Claude. Only for a copy "
                         "that is the old one shifted by a constant amount; a different cut needs analyze.py --align")
    ap.add_argument("--recursive", action="store_true", help="with a folder: include subfolders")
    ap.add_argument("--pace", type=cli_common.minutes_arg, metavar="MINUTES",
                    help="with several videos: start each one that needs Claude at least this many minutes after the "
                         "last one started, to spread a series over the plan's sessions (default: from Settings, 0 "
                         "unless changed: no wait)")
    ap.add_argument("--at-once", type=cli_common.at_once_arg, metavar="N",
                    help=f"with several videos, in a run that asks nothing (--yes, or the app's queue): work on N of "
                         f"them at the same time, up to {settings.AT_ONCE_MAX} (default: from Settings, 1 unless "
                         f"changed: one after another). It uses your plan or credits N times as fast, and the stops "
                         f"at a limit are less exact")
    ap.add_argument("--only", metavar="VIDEO", help=argparse.SUPPRESS)     # one video of an --at-once run (start_video)
    ap.add_argument("--frames", choices=("keyframes", "dense"), default="keyframes", help="for the refine step")
    cli_common.add_claude_args(ap, model_default="from Settings, Opus unless changed",
                               effort_default="from Settings, high unless changed")
    ap.add_argument("--audience", help="who the notes are for")
    ap.add_argument("--notes-language", help="language to write the notes in (default: English)")
    ap.add_argument("--check-alignment", action="store_true",
                    help="check every note against the speech in the seconds before it, and offer to fix stretches "
                         "that are out (transcribes the soundtrack once; also works on videos already done)")
    ap.add_argument("--no-alignment-check", action="store_true", help="don't check or ask about it")
    ap.add_argument("--embed", action="store_true",
                    help="when a film's notes are done, also put them inside the .mkv as a subtitle track (embed.py: "
                         "free, checked, the original is kept; .mp4 files stay as they are). Not for --limit runs")
    ap.add_argument("--window", type=float, default=10.0,
                    help="for the alignment check: seconds before each note to look at (default 10)")
    ap.add_argument("--offline", action="store_true",
                    help="when a video has no subtitles, don't search OpenSubtitles.com for them")
    ap.add_argument("--download-subs", action="store_true",
                    help="download the subtitles OpenSubtitles.com finds without asking (each uses one of your daily "
                         "downloads; Settings: \"Always download subtitles\")")
    ap.add_argument("--no-subs-check", dest="subs_check", action="store_false",
                    help="don't check the subtitles for damage (mangled characters, text-recognition mistakes, the "
                         "wrong language label) before using them (Settings: \"Check subtitles for damage\")")
    ap.add_argument("--no-replace-bad-subs", dest="replace_bad_subs", action="store_false",
                    help="when the subtitles are damaged, go on with them instead of fetching a clean copy from "
                         "OpenSubtitles.com (Settings: \"Get a clean copy when they're damaged\")")
    ap.add_argument("--yes-to-all", action="store_true",
                    help="answer yes to the questions about the work without asking: download and write subtitles, "
                         "check and fix the timing, re-time, pick up, go on to the next video (Settings: \"Yes to all "
                         "questions\"). Never to sending to Claude (that's --yes), API credits, or deleting")
    ap.add_argument("--align-model", help="speech model for re-timing (default: base.en, or small for other languages)")
    b = ap.add_argument_group("the Behind the Scenes track: notes about how the film was made, for fans watching it "
                              "again (<video>.behind-the-scenes.notes.ass beside the video)")
    b.add_argument("--behind-the-scenes", action="store_true",
                   help="make the Behind the Scenes track instead of the context notes: Claude looks the film up "
                        "(its commentary tracks, and the web, with a source for every fact), then places the facts")
    b.add_argument("--research-again", action="store_true",
                   help="with --behind-the-scenes: look the film up again and write its notes again (the old fact "
                        "sheet and notes are kept as .bak)")
    b.add_argument("--commentary", metavar="auto|none|N",
                   help="with --behind-the-scenes: commentary tracks to use (default auto: any audio track whose "
                        "title says commentary; N: that audio track, as research.py --list-audio numbers them)")
    cli_common.add_spoiler_arg(b)
    look = ap.add_argument_group("how the notes look (free to change later: the .ass is rebuilt; remembered per video)")
    cli_common.add_look_args(look)
    ap.set_defaults(**settings.cli_defaults())      # the flags left out take this install's defaults
    opts = ap.parse_args(argv)
    child_args = list(sys.argv[1:] if argv is None else argv)      # for each video's own run (--at-once)
    cli_common.check_look_args(ap, opts)
    if not prompts.machine() and pythonpin.newer_than_pin():
        print(f"Note: {pythonpin.newer_than_pin()}\n", flush=True)
    if not opts.behind_the_scenes and (opts.research_again or opts.commentary or opts.spoilers):
        ap.error("--research-again, --commentary and --spoilers go with --behind-the-scenes")
    if opts.research_again:
        opts.redo = True                         # new facts: the notes are written again from them
    if opts.queued:                              # set before settle_route, so Settings can't change these
        if opts.redo or opts.resync:             # a retry would write finished videos again; --resync moves notes
            ap.error("--redo, --research-again and --resync can't be queued")
        opts.yes, opts.yes_to_all = True, False
        opts.route, opts.api_fallback, opts.wait_for_reset = "plan", 0.0, True
        os.environ[prompts.YES_ENV] = ""
    cli_common.settle_route(opts)
    if opts.yes_to_all:
        prompts.turn_on_yes_to_all()               # for every step this run starts, too
    opts.subs_language = languages.code(opts.subs_language) if opts.subs_language else None
    opts.show_subs = languages.code(opts.show_subs) if opts.show_subs else None

    # absolute (steps run with the video folder as cwd), but NOT resolved: a symlinked video keeps its own name and
    # folder, so its subtitles and notes are looked for beside the link, not beside the file it points to
    path = Path(os.path.abspath(Path(opts.path).expanduser()))
    if not path.exists():
        sys.exit(f"Can't find {path}")
    videos = find_videos(path, opts.recursive)
    if not videos:
        sys.exit(f"No video files in {path}" + ("" if opts.recursive else " (subfolders: add --recursive)"))
    if opts.title and len(videos) > 1:
        sys.exit("--title is for a single video. For a folder, use --show and the file names do the rest.")
    if opts.only:                             # one video of an --at-once run: the run that started it listed them all
        videos = [v for v in videos if str(v) == opts.only]
        if not videos:
            sys.exit(f"Can't find {opts.only}")

    if opts.preview_rebuild:                  # what a rebuild would change, for the page to show first: nothing is written
        for v in videos:
            st = inspect(v, opts)
            if st["rebuild"]:
                prompts.event("rebuild-diff", **rebuild_diff(st, opts))
        return 0
    listed = [] if opts.only and not opts.status else videos
    if listed:
        say(f"{len(videos)} video(s)" + (f", first {timecode.fmt_limit(opts.limit)} of each" if opts.limit else "") + ":")
    old = left_beside(listed)
    renamed = {d for d in {v.parent for v in listed} if workfiles.old_base(d)}     # its folder has the old name
    for v in listed:
        st = inspect(v, opts)
        say(status_line(st))
        prompts.event("status", **status_fields(st, len(old.get(v, [])) + (v.parent in renamed)))
    tidy_cmd = (f"  python3 {shlex.quote(str(HERE / 'tidy.py'))} {shlex.quote(str(path))}"
                + (" --recursive" if opts.recursive and path.is_dir() else ""))
    if old:
        say(f"\n{len(old)} of these video(s) still have working files beside them, from an earlier version. They "
            f"work where they are; to move them into the {workfiles.FOLDER} folder:\n{tidy_cmd}")
    if renamed:
        say(f"\n{len(renamed)} folder(s) here keep their working files in a folder called {workfiles.OLD_FOLDER}, "
            f"its name before version 0.2.0. It works as it is; to rename it to {workfiles.FOLDER}:\n{tidy_cmd}")
    if opts.status:
        return 0
    if not opts.resync and not all(st["done"] or st["rebuild"]                       # a rebuild or --resync needs no key
                                   for st in (inspect(v, opts) for v in videos)):
        check_route(opts)                                  # stop now, not after minutes of local work

    together = at_once(opts, videos)
    if together > 1:
        try:
            results = run_together(videos, opts, child_args, together)
        except KeyboardInterrupt:
            say("\nStopped. Rerun the same command to pick up where this left off.")
            return 130
        return summary(videos, results)
    say(f'\n$ CN={shlex.quote(str(HERE))}')
    results = {}
    last_start = None
    if opts.queued:                      # where a step says the plan can't go on (sending.Sender.leave_plan)
        handle, stop_file = tempfile.mkstemp(prefix="context-notes-plan-stop-")
        os.close(handle)
        os.environ[sending.PLAN_STOP_ENV] = stop_file
    try:
        for k, v in enumerate(videos, 1):
            last_start = pace(v, opts, last_start)
            say(f"\n=== {v.name}" + (f"  ({k} of {len(videos)})" if len(videos) > 1 else "") + " ===")
            prompts.event("video", path=str(v), index=k, total=len(videos))
            try:
                results[v] = process(v, opts)
            except Hold as e:
                say(f"! {e}")
                results[v] = "held"
                prompts.event("video-result", path=str(v), result="held", reason=str(e))
            except Stop as e:
                say(f"! {e}")
                results[v] = "stopped"
                prompts.event("video-result", path=str(v), result="stopped", reason=str(e))
                if opts.queued:
                    why = sending.noted_plan_stop() or plan_stopped(opts)
                    if why:                      # every later video would stop the same way: the queue pauses
                        say(f"! {why} The other videos wait.")
                        prompts.event("plan-stop", reason=why)
                        break
                full = plan_stopped(opts) if k < len(videos) else None
                if full:
                    say(f"! {full} The other videos wait for it: run the same command again then.")
                    break
                if k < len(videos) and ask(f"{v.name} stopped: {e} Go on to the next video?",
                                           {"y": "yes", "n": "no, stop here"}, "y", opts.yes, id="folder.next") == "n":
                    break
            else:
                if opts.embed and results[v] in ("done", "ready") and not embed_step(v, opts):
                    say(f"! The notes are done, but couldn't be put inside {v.name} (it is as it was).")
                    results[v] = "not embedded"
                prompts.event("video-result", path=str(v), result=results[v])
    except KeyboardInterrupt:
        say("\nStopped. Rerun the same command to pick up where this left off.")
        return 130
    finally:
        if opts.queued:
            Path(os.environ.pop(sending.PLAN_STOP_ENV)).unlink(missing_ok=True)
    return summary(videos, results)


def summary(videos, results):
    """The last lines of a run over several videos, and its exit code: 0 when every video is done."""
    if len(videos) > 1:
        say("\nSummary:")
        for v in videos:
            say(f"  {results.get(v, 'not reached'):>11}  {v.name}")
    return 0 if all(r in ("done", "ready") for r in results.values()) and len(results) == len(videos) else 1


if __name__ == "__main__":
    sys.exit(main())
