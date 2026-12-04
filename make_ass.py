#!/usr/bin/env python3
"""
make_ass.py - merge an SRT subtitle file with a notes file into one ASS track.
Created 2026-10-17, modified 2026-11-03.

Dialogue keeps its original timing at the bottom of the screen. Each note pops
up in a boxed bubble at the top-left when the line it belongs to is spoken.

Notes live in their own JSON file and are matched to the subtitles by quoting
a distinctive bit of the line, not by cue number, so the same notes work with
different releases of the same episode (different cue numbers and timings).

Usage:
    python3 make_ass.py episode.srt                                      # first run: creates a blank notes file
    python3 make_ass.py episode.srt --generate --video episode.mp4       # Claude writes the notes, then builds (on your
                                                                         # Claude plan through Claude Code; --route api: API credits)
    python3 make_ass.py episode.srt --refine --video episode.mp4         # Claude improves the notes using the video's
                                                                         # frames and soundtrack; backs up notes + old .ass
    python3 make_ass.py --set-api-key                                    # once, for API credits: save your API key
    python3 make_ass.py episode.srt notes.json --video episode.mp4      # -> episode.notes.ass
    python3 make_ass.py episode.srt notes.json [-o out.ass] [--offset 0.0] [--layout split|stack]
    python3 make_ass.py episode.srt notes.json --video episode.mp4 --note-background none
                                                                         # no box behind the notes (also: dark,
                                                                         # see-through, the default)
    python3 make_ass.py episode.srt notes.json --video episode.mp4 --note-opacity 50
                                                                         # a more solid see-through box (0 to 100%)
    python3 make_ass.py film.srt --generate --limit 5:00          # try it on the first 5 minutes only
    python3 make_ass.py film.en.srt --generate --film-language fr --original-subs film.fr.srt
                                                                         # a French film: notes on what the
                                                                         # English subtitles lose
    python3 make_ass.py film.fr.srt notes.json --video film.mkv --display-subs film.en.srt
                                                                         # notes placed on the French lines,
                                                                         # English subtitles on screen

notes.json:
    {
      "title": "The IT Crowd - S01E01 - Yesterday's Jam",
      "audience": "...",
      "notes": [
        {"match": "turning it off and on again",
         "category": "IT in-joke",
         "text": "The note itself.",
         "confidence": "high"},          # high | medium | low  (default high)
        {"cue": 42, ...}                  # or anchor by cue number
        {"at": "00:01:23,500", ...}       # or by an explicit timestamp
      ]
    }
Without a notes file named, it's the video's (context-notes-files/<video file name>/notes-<video name>.json, see
workfiles.py; an older one beside the video, or in the current folder, is used where it is).

Visual notes: {"at_video": "00:14:33,000", "kind": "visual", ...} are timed to the
video itself, so the subtitle offset is not applied to them.
Optional per-note keys: "duration" (seconds), "occurrence" (match the Nth hit),
"when": "start" (show as the line begins; default is just after it ends, so
the joke lands before the explanation), "delay" (extra seconds).
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import cli_common  # the options this script shares with context_notes.py
import languages
import prompts  # the questions (and on Windows, lets a GUI's Cancel stop this script cleanly)
import settings  # the install's defaults for the look (settings.json; the built-in ones when there's no file)
import timecode
import workfiles
# Moved to their own modules; the names stay here so older code (and bench/) still finds them.
from fileio import read_text, replacing, unique_backup, write_text_safely  # noqa: F401
from subtitles import find_cue, fold, limit_cues, norm, parse_srt  # noqa: F401
from timecode import TS, duration_arg, fmt_ass_time, fmt_limit, parse_duration, parse_ts, ts_to_s  # noqa: F401

PLAY_X, PLAY_Y = 1920, 1080

# category -> label colour (ASS colours are &HBBGGRR&)
CATEGORY_COLOURS = {
    "british english": "&H5AC8FF&",   # amber
    "archaic word": "&H5AC8FF&",
    "historical context": "&HFFB45A&",  # sky blue
    "bawdy": "&H9696FF&",             # rose
    "adaptation": "&HC8C8C8&",        # grey
    "british slang": "&H5AC8FF&",
    "idiom": "&H5AC8FF&",
    "wordplay": "&H50E6E6&",          # yellow
    "it in-joke": "&H7CE07C&",        # green
    "cultural reference": "&HFFB45A&",  # sky blue
    "character": "&HD28CFF&",         # pink
    "theme": "&HD28CFF&",
    "delivery": "&HFFE08C&",          # pale cyan
    "running gag": "&H8CA0FF&",       # salmon
    "setup": "&H8CA0FF&",
    "payoff": "&H8CA0FF&",
    "trivia": "&HC8C8C8&",            # grey
    "visual gag": "&H50B4FF&",        # orange
    "prop": "&H50B4FF&",
    "background": "&HB4DC8C&",        # teal
    "staging": "&HB4DC8C&",
    "costume": "&HB4DC8C&",
    "about these notes": "&HC8C8C8&",
    # foreign-language films
    "translation": "&H50E6E6&",       # yellow, like wordplay
    "register": "&H5AC8FF&",          # amber, like the other language notes
    "slang": "&H5AC8FF&",
    "dialect": "&H5AC8FF&",
    "on-screen text": "&H50B4FF&",    # orange, like props
    # the Behind the Scenes track
    "stunt": "&H5A78FF&",             # red-orange
    "injury": "&H5A78FF&",
    "improvised": "&HFFE08C&",        # pale cyan, like delivery
    "casting": "&HD28CFF&",           # pink, like character
    "cameo": "&H7CE07C&",             # green
    "easter egg": "&H7CE07C&",
    "effects": "&H50B4FF&",           # orange, like props
    "design": "&HB4DC8C&",            # teal, like sets and costume
    "location": "&HB4DC8C&",
    "music": "&HFFB45A&",             # sky blue
    "history": "&HFFB45A&",
    "goof": "&H50E6E6&",              # yellow
    "myth": "&H50E6E6&",
    "deleted scene": "&HC8C8C8&",
    "behind the scenes": "&HC8C8C8&",
}
DEFAULT_LABEL_COLOUR = "&HE6E6E6&"


# ---------------------------------------------------------------- ASS output
def srt_to_ass_text(t):
    t = t.replace("{", "(").replace("}", ")") if not re.search(r"\{\\", t) else t
    t = re.sub(r"<\s*i\s*>", r"{\\i1}", t, flags=re.I)
    t = re.sub(r"<\s*/\s*i\s*>", r"{\\i0}", t, flags=re.I)
    t = re.sub(r"<\s*b\s*>", r"{\\b1}", t, flags=re.I)
    t = re.sub(r"<\s*/\s*b\s*>", r"{\\b0}", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)          # drop font/colour tags etc.
    return t.replace("\n", r"\N")


WORD_JOINER = "\u2060"        # invisible and zero-width; libass leaves it out of what it draws


def one_line(t):
    """Text for a place that must stay on one line of the .ass (the title, a category): line ends become spaces."""
    return re.sub(r"\s*[\r\n]+\s*", " ", str(t)).strip()


def escape_note(t):
    """Keep the note literal: no override blocks, and line breaks only where the note itself has one. A backslash
    the note holds (C:\\new\\Nice) must not read as ASS's \\N, \\n (line breaks) or \\h (hard space). ASS has no
    way to escape a backslash, so a WORD JOINER goes between it and the letter: the pair is broken and nothing
    extra is drawn. The \\N for the note's own line breaks is added after that, so those still break."""
    t = t.replace("{", "(").replace("}", ")").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"\\(?=[Nnh])", "\\\\" + WORD_JOINER, t)
    return t.replace("\n", r"\N")


# How long a note stays up: time to notice it, plus time to read it at a set pace, within a floor and a ceiling.
# The ceiling used to be 12 s, which cut 62 of Amélie's 100 notes short (a 40-word note got 0.30 s a word, with
# the film's own subtitles competing for the same eyes). Later defaults (150 words a minute, 6 s floor, 24 s
# ceiling, 0.4 s a word) were set for the owner's films, after friends found the notes went by too fast.
# Change per film with --reading-speed etc.
DEFAULT_TIMING = {"wpm": settings.look_defaults()["wpm"], "settle": 2.0, "min": 6.0, "max": 24.0}


def timing_settings(spec=None, **overrides):
    """DEFAULT_TIMING, then the notes file's "timing", then any non-None overrides (from the command line)."""
    out = dict(DEFAULT_TIMING)
    saved = (spec or {}).get("timing") if isinstance(spec, dict) else None
    for source in (saved if isinstance(saved, dict) else {}, overrides):
        for k, v in source.items():
            if k not in DEFAULT_TIMING or v is None:
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                v = -1
            if v <= 0:
                sys.exit(f'Note timing "{k}" must be a number above 0 (got {source[k]!r}). Check "timing" in the '
                         f'notes file.')
            out[k] = v
    if out["min"] > out["max"]:
        sys.exit(f"The shortest time on screen ({out['min']:g} s) is longer than the longest ({out['max']:g} s).")
    return out


def note_duration(text, override=None, timing=None):
    """Seconds on screen: settle time + words at the reading speed, kept between min and max. A note's own
    "duration" wins."""
    if override:
        return float(override)
    t = timing or DEFAULT_TIMING
    words = len(text.split())
    return min(t["max"], max(t["min"], t["settle"] + words * 60.0 / t["wpm"]))


def timing_report(placed, cues, timing):
    """How long notes stay up per word, and which ones the ceiling cuts short. Returns printable lines."""
    import statistics
    rows = [(p, len(p["text"].split())) for p in placed
            if p["category"].lower() != "about these notes" and not p.get("fixed_duration")]
    if not rows:
        return ["No notes to report on."]
    target = 60.0 / timing["wpm"]
    spw = [(p["end"] - p["start"]) / max(w, 1) for p, w in rows]
    rushed = sorted(((p["end"] - p["start"] - timing["settle"]) / max(w, 1), p, w) for p, w in rows
                    if p["end"] - p["start"] < timing["settle"] + w * target - 0.05)
    dlg = [(c["end"] - c["start"]) / max(len(c["text"].split()), 1) for c in cues if c["text"].split()]
    out = [f"Note timing: {timing['settle']:g} s to notice + {timing['wpm']:g} words a minute ({target:.2f} s a word), "
           f"kept between {timing['min']:g} and {timing['max']:g} s.",
           f"  {len(rows)} notes, {statistics.median(w for _, w in rows):.0f} words typical (longest {max(w for _, w in rows)}); "
           f"on screen {statistics.median(p['end'] - p['start'] for p, _ in rows):.1f} s typical, "
           f"{statistics.median(spw):.2f} s a word overall.",
           f"  {len(rushed)} note(s) cut short by the {timing['max']:g} s ceiling"
           + (f"; the worst get {rushed[0][0]:.2f} s a word to read:" if rushed else ".")]
    for r, p, w in rushed[:5]:
        out.append(f"    {fmt_ass_time(p['start']).split('.')[0]}  {w} words, {p['end'] - p['start']:.1f} s  "
                   f"{p['text'][:70]}...")
    if dlg:
        out.append(f"  For comparison, the dialogue subtitles stay up {statistics.median(dlg):.2f} s a word (median).")
    if rushed:
        out.append("  Longer notes need a higher --note-max (or a lower --reading-speed means everything stays longer).")
    return out


LAYOUTS = {
    # stack: every note in one column at the top-left
    "stack": {"speech": ("NoteL", 7), "visual": ("NoteL", 7)},
    # split: dialogue-based notes top-left, visual notes top-right
    "split": {"speech": ("NoteL", 7), "visual": ("NoteR", 9)},
}

# The box behind each note: OutlineColour,BackColour for the left and right columns, and BorderStyle,Outline,Shadow.
# ASS colours are &HAABBGGRR, and AA is how see-through: 00 solid, FF invisible. "dark" was the only look before
# 0.2.0 (about 80% solid); "see-through" is DEFAULT_OPACITY solid unless --note-opacity says otherwise (its colours
# come from box_style()). "none" draws no box: the text gets a thin dark outline and a soft shadow instead, like the
# dialogue. Chosen with --note-background; remembered in the notes file as "note_background".
# Renderers draw a box for each line, and for each stretch of a line in one colour and weight, padded by the
# Outline. Where two boxes overlap, a see-through box shows a darker band, so "see-through" pads only sideways
# (\ybord0: the lines' boxes just touch) and keeps the label line in one colour ("(less sure)" in the label's
# colour instead of pink). "dark" is exactly the look before; at that darkness the overlaps hardly show.
BACKGROUNDS = {
    "see-through": {"colours": ("101010", "281810"), "border": "3,14,0", "tags": "\\ybord0", "one_colour_label": True},
    "dark": {"left": "&H38101010,&H38101010", "right": "&H38281810,&H38281810", "border": "3,14,0"},
    "none": {"left": "&H00101010,&H80000000", "right": "&H00101010,&H80000000", "border": "1,2,1"},
}
DEFAULT_BACKGROUND = settings.look_defaults()["background"]          # "see-through" unless settings.json says otherwise
# How solid the see-through box is, in percent: 0 invisible, 100 solid. 30 (2026-10-24; it was 50 for an
# hour). Chosen with --note-opacity; remembered in the notes file as "note_opacity".
DEFAULT_OPACITY = settings.look_defaults()["opacity"]


def box_style(background, opacity=DEFAULT_OPACITY):
    """The BACKGROUNDS entry for `background`, with the see-through box's colours at `opacity` percent solid."""
    box = dict(BACKGROUNDS[background])
    if "colours" in box:
        alpha = f"{round(255 * (100 - opacity) / 100):02X}"
        box["left"], box["right"] = (f"&H{alpha}{c},&H{alpha}{c}" for c in box.pop("colours"))
    return box


percent_arg = cli_common.percent_arg      # moved to cli_common.py; the name stays here for older code

# Bump BUILD when what a build writes changes in a way that older .ass files should be rebuilt for. The header's
# "; Look:" line records it with the background (and the see-through box's opacity) and reading speed, and
# context_notes.py rebuilds a finished film's .ass when that line is older, different from what's asked for, or
# missing (free: nothing is sent to Claude).
BUILD = 2
LOOK_LINE = re.compile(r"^; Look: build (?P<build>\d+), background (?P<background>[a-z-]+)"
                       r"(?:, opacity (?P<opacity>[0-9.]+)%)?, (?P<wpm>[0-9.]+) words a minute"
                       r"(?:, spoilers (?P<spoilers>included|left out))?", re.M)
SPOILER_WORDS = {"include": "included", "leave-out": "left out"}     # the Behind the Scenes track's look line

# "; Film:" says which film the notes are for, from the notes file's "ids" (film_ids.py finds them): IMDb's id and
# TMDB's page, e.g. "; Film: imdb tt0079470, tmdb movie/583". No ids, no line, so a build without them is the same
# byte for byte. embed.py leaves this line out of the hash it keeps on an embedded track, so adding it to a film
# whose notes are inside it doesn't make the track out of date.
FILM_LINE = re.compile(r"^; Film: [^\r\n]*\r?\n", re.M)


def film_line(spec):
    """The header's "; Film:" line (with its newline) for a notes file's ids, or "" when it has none."""
    ids = spec.get("ids") if isinstance(spec, dict) else None
    if not isinstance(ids, dict):
        return ""
    parts = []
    if ids.get("imdb"):
        parts.append(f"imdb {ids['imdb']}")
    series = ids.get("series") if isinstance(ids.get("series"), dict) else {}
    if ids.get("type") == "episode" and series.get("tmdb") and ids.get("season") is not None \
            and ids.get("episode") is not None:
        parts.append(f"tmdb tv/{series['tmdb']}/season/{ids['season']}/episode/{ids['episode']}")
    elif ids.get("tmdb"):
        parts.append(f"tmdb {'tv' if ids.get('type') == 'series' else 'movie'}/{ids['tmdb']}")
    if series.get("imdb"):
        parts.append(f"series imdb {series['imdb']}")
    return f"; Film: {', '.join(parts)}\n" if parts else ""


HEADER = f"""[Script Info]
; Generated by make_ass.py - dialogue from the SRT, notes from notes.json
; Look: build {{build}}, background {{background}}{{opacity}}, {{wpm}} words a minute{{spoilers}}
{{film}}Title: {{title}}
ScriptType: v4.00+
PlayResX: {PLAY_X}
PlayResY: {PLAY_Y}
WrapStyle: 0
ScaledBorderAndShadow: yes
Collisions: Normal
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Dialogue,Arial,{{dfs}},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,1.5,2,120,120,55,1
Style: NoteL,Arial,{{fs}},&H00F0F0F0,&H000000FF,{{box_left}},0,0,0,0,100,100,0,0,{{border}},7,44,{{inner}},36,1
Style: NoteR,Arial,{{fs}},&H00F0F0F0,&H000000FF,{{box_right}},0,0,0,0,100,100,0,0,{{border}},9,{{inner}},44,36,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


# A note that appears while earlier notes are still on screen can stay up longer, but never past this many seconds
# from its start (an edge case: a burst of notes should not fill the screen).
LINGER_CEILING = 45.0


def linger(placed):
    """Half of each earlier note's own time on screen is added to a note that appears while that earlier note is
    still up. Each earlier note counts once. Notes with their own \"duration\" are left alone."""
    base_end = {id(p): p["end"] for p in placed}
    timed = sorted(placed, key=lambda p: p["start"])
    for j, p in enumerate(timed):
        if p["fixed_duration"]:
            continue
        extra = sum(0.5 * (base_end[id(q)] - q["start"]) for q in timed[:j] if base_end[id(q)] > p["start"])
        p["end"] = min(base_end[id(p)] + extra, p["start"] + LINGER_CEILING)


# At most this many notes on screen at once. This is the one hard limit: a note that would be the fourth waits for room.
MAX_ON_SCREEN = 3
# Each second the waiting note waits takes this much off every note still on screen (its timer).
CUT_PER_WAIT = 0.5


def make_room(placed):
    """When a note would be the fourth on screen, it waits until there's room. The earliest note to leave frees the
    slot. Each second the note waits, every note still on screen loses CUT_PER_WAIT seconds of its timer, so the
    earliest one ends at its start + wait. Notes with their own duration aren't shortened; if the earliest of those
    is the one leaving, the wait is just until it ends. Sets each note's final start and end (linger included)."""
    origin = {id(p): p["start"] for p in placed}
    base = {id(p): p["end"] - p["start"] for p in placed}
    waits, cuts = {}, {}
    while True:
        for p in placed:
            p["start"] = origin[id(p)] + waits.get(id(p), 0.0)
            p["end"] = p["start"] + base[id(p)] - cuts.get(id(p), 0.0)
        linger(placed)
        # Earlier notes' final ends don't depend on later notes, so the first note that needs room can be decided
        # now. Each decision is kept, so this loop runs at most once per note.
        order = sorted(placed, key=lambda p: p["start"])
        if not _decide_one_wait(order, base, waits, cuts):
            break
    for p in placed:
        if id(p) in waits:
            p["waited"] = waits[id(p)]
        if id(p) in cuts:
            p["cut"] = cuts[id(p)]


def _decide_one_wait(order, base, waits, cuts):
    """Find the first note that would be the fourth on screen and make it wait. Records its wait and the cut to
    each note still on screen. Returns False when no note needs room."""
    for j, p in enumerate(order):
        if id(p) in waits:
            continue
        on = [q for q in order[:j] if q["end"] > p["start"]]
        if len(on) < MAX_ON_SCREEN:
            continue
        first = min(on, key=lambda q: q["end"])
        if first["fixed_duration"]:
            wait, cut = first["end"] - p["start"], 0.0
        else:
            wait = (first["end"] - p["start"]) / (1 + CUT_PER_WAIT)
            cut = CUT_PER_WAIT * wait
        waits[id(p)] = wait
        for q in on:
            if not q["fixed_duration"]:
                left = max(base[id(q)] - cuts.get(id(q), 0.0), 0.0)     # a timer can't go below zero
                cuts[id(q)] = cuts.get(id(q), 0.0) + min(cut, left)
        return True
    return False


def note_time(value):
    """A note's "at" or "at_video" in seconds: 00:01:23,500 as written here, and for notes edited by hand also
    without the milliseconds (00:01:23, 1:23) or as a number of seconds. None if it can't be read."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            return parse_ts(value)
        except ValueError:
            pass
    secs = timecode.parse_time(value) if isinstance(value, (str, int, float)) and str(value).strip() else None
    return secs if secs is not None and 0 <= secs < float("inf") else None


def name_note(k, note):
    """A note for a message: its number in the notes file and its first words (or what it's attached to)."""
    if isinstance(note, dict):
        text = note.get("text")
        if isinstance(text, str) and text.strip():
            words = text.split()
            return f'#{k} ("{" ".join(words[:6])}{"..." if len(words) > 6 else ""}")'
        for key in ("match", "cue", "at", "at_video"):
            if key in note:
                return f"#{k} ({key} {json.dumps(note[key], ensure_ascii=False)})"
    return f"#{k}"


def check_notes(notes):
    """Stop, naming the note and what's wrong with it, when a notes file edited by hand has a note that can't be
    built (rather than a traceback part-way through)."""
    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) or isinstance(v, str) and _is_number(v)

    for k, note in enumerate(notes, 1):
        wrong = None
        if not isinstance(note, dict):
            wrong = (f"it isn't a note: each one is written in braces, like "
                     f'{{"match": "part of the line", "text": "The note."}} (found {json.dumps(note)[:40]})')
        elif "text" not in note or note["text"] is None:
            wrong = 'it has no "text" (the note itself). Add one, or delete the note'
        elif not isinstance(note["text"], str):
            wrong = f'its "text" must be words in quotes (found {json.dumps(note["text"])[:40]})'
        elif note.get("confidence") is not None and not isinstance(note["confidence"], str):
            wrong = (f'its "confidence" must be one of the words high, medium or low, in quotes '
                     f'(found {json.dumps(note["confidence"])[:40]})')
        elif note.get("category") is not None and not isinstance(note["category"], str):
            wrong = f'its "category" must be words in quotes (found {json.dumps(note["category"])[:40]})'
        else:
            for key in ("at_video", "at"):
                if key in note and note_time(note[key]) is None:
                    wrong = (f'its "{key}" time can\'t be read (found {json.dumps(note[key])[:40]}). Write it like '
                             f'"00:01:23,500" (hours:minutes:seconds,milliseconds; "00:01:23" works too)')
                    break
            else:
                for key, what in (("cue", "a subtitle line's number, like 42"), ("occurrence", "a whole number, like 2"),
                                  ("delay", "a number of seconds, like 1.5"), ("duration", "a number of seconds, like 8")):
                    whole = key in ("cue", "occurrence")
                    v = note.get(key)
                    if v is None or (key == "cue" and ("at" in note or "at_video" in note)):
                        continue
                    if not number(v) or (whole and float(v) != int(float(v))):
                        wrong = f'its "{key}" must be {what} (found {json.dumps(v)[:40]})'
                        break
        if wrong:
            sys.exit(f"Note {name_note(k, note)} in the notes file can't be used: {wrong}. Fix it in the notes file "
                     f"and run this again.")


def _is_number(text):
    try:
        return abs(float(text)) < float("inf")
    except ValueError:
        return False


def place_notes(cues, notes, offset, timing=None, skip=()):
    """Resolve each note to a time window. Returns (placed, missing). `skip`: 0-based indexes to leave out
    (repeats found by dedupe.py); they still count for anchoring later notes in order."""
    check_notes(notes)
    placed, missing, last_idx = [], [], 0
    for k, note in enumerate(notes, 1):
        idx = None
        if "at_video" in note:            # already on the video's clock
            start = note_time(note["at_video"])
        elif "at" in note:                # on the subtitle file's clock
            start = note_time(note["at"]) + offset
        else:
            if "cue" in note:
                idx = int(float(note["cue"])) - 1
                if not 0 <= idx < len(cues):
                    idx = None
            elif "match" in note:
                idx = find_cue(cues, note["match"], last_idx, int(float(note.get("occurrence") or 1)))
            if idx is None:
                missing.append((k, note.get("match") or note.get("cue")))
                continue
            last_idx = idx
            # By default a note appears just after its line finishes, so the
            # viewer hears the joke before reading the explanation.
            if note.get("when", "end") == "start":
                start = cues[idx]["start"] + offset
            else:
                start = cues[idx]["end"] + offset + 0.2
        if k - 1 in skip:
            continue
        start += float(note.get("delay") or 0)
        text = note["text"].strip()
        placed.append({
            "k": k,
            "start": start,
            "end": start + note_duration(text, note.get("duration"), timing),
            "fixed_duration": bool(note.get("duration")),
            "kind": note.get("kind", "speech"),
            "category": "Note" if note.get("category") is None else one_line(note["category"]),   # one event line
            "confidence": (note.get("confidence") or "high").lower(),
            "text": text,
            "spoiler": bool(note.get("spoiler")),        # the Behind the Scenes track: gives away something later
        })
    make_room(placed)
    return placed, missing


def overlap_report(placed):
    """How crowded would each layout be? Sampled every 0.1 s."""
    if not placed:
        return {}
    end = max(p["end"] for p in placed)
    stats = {"both_sides_s": 0.0, "max_left_split": 0, "max_right_split": 0, "max_stack": 0,
             "stack3_s": 0.0, "split3_s": 0.0}
    t = 0.0
    while t < end:
        sp = sum(1 for p in placed if p["kind"] == "speech" and p["start"] <= t < p["end"])
        vi = sum(1 for p in placed if p["kind"] == "visual" and p["start"] <= t < p["end"])
        if sp and vi:
            stats["both_sides_s"] += 0.1
        stats["max_left_split"] = max(stats["max_left_split"], sp)
        stats["max_right_split"] = max(stats["max_right_split"], vi)
        stats["max_stack"] = max(stats["max_stack"], sp + vi)
        if sp + vi >= 3:
            stats["stack3_s"] += 0.1
        if sp >= 3 or vi >= 3:
            stats["split3_s"] += 0.1
        t += 0.1
    return {k: round(v, 1) if isinstance(v, float) else v for k, v in stats.items()}


def made_here(path):
    """Did this script write this .ass? Every build's second line says so ("; Generated by make_ass.py", in HEADER)."""
    try:
        return "Generated by make_ass.py" in read_text(path)[:300]
    except OSError:
        return False


def default_output(srt):
    """Where a build without --video or -o goes: <subtitles name>.ass beside the subtitles. That can be the name of
    someone's own subtitles (Film.en.ass beside Film.en.srt), so a file there that this script didn't write stops
    the run instead of being replaced."""
    out = Path(srt).with_suffix(".ass")
    if out.exists() and not made_here(out):
        sys.exit(f"Not writing {out}: a file of that name is already there, and this tool didn't make it (your own "
                 f"subtitles?). Nothing was changed. Say where the notes should go with  -o <file>.ass  or add  "
                 f"--video <the video>  to write <video>.notes.ass beside it.")
    return str(out)


def plex_copy(out_path, language="English"):
    """UNFINISHED: doesn't work in Plex yet (see CLAUDE.md, Known pitfalls).
    Copy '<video>.notes.ass' to '<video>.en.ass'. Plex labels a subtitle file by the language code before the
    extension ('English (ASS)'), and shows '.notes.ass' as 'Unknown'. VLC keeps using the .notes.ass. A file of that
    name that this script didn't write is left alone. Returns the copy's path, or None."""
    out_path = Path(out_path)
    if not out_path.name.endswith(".notes.ass"):
        return None
    lang = languages.code(language) or "en"
    target = out_path.with_name(out_path.name[:-len(".notes.ass")] + f".{lang}.ass")
    if target.exists() and not made_here(target):
        print(f"Not writing the Plex copy: {target.name} already exists and isn't one of ours.")
        return None
    with replacing(target) as tmp:               # all at once: a stop part-way leaves the old copy whole
        shutil.copyfile(out_path, tmp)
    print(f"Plex copy -> {target}")
    return target


def background_setting(spec=None):
    """The note background to use: the notes file's "note_background", else DEFAULT_BACKGROUND."""
    value = spec.get("note_background", DEFAULT_BACKGROUND) if isinstance(spec, dict) else DEFAULT_BACKGROUND
    if value not in BACKGROUNDS:
        sys.exit(f'"note_background" in the notes file must be one of {", ".join(BACKGROUNDS)} (got {value!r}).')
    return value


def opacity_setting(spec=None):
    """How solid the see-through box is: the notes file's "note_opacity", else DEFAULT_OPACITY."""
    value = spec.get("note_opacity", DEFAULT_OPACITY) if isinstance(spec, dict) else DEFAULT_OPACITY
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        sys.exit(f'"note_opacity" in the notes file must be a number from 0 to 100 (got {value!r}).')
    return value


STAGE = "Beta"                 # what the opening note calls these notes (2026-10-30: graduated from alpha)
OLD_STAGES = ("Pre-alpha", "Alpha")


def stage_intro(note):
    """Older notes files open with "Pre-alpha context notes ..." or "Alpha context notes ...". That note is shown as
    "Beta ..." now, at build time; the notes file itself is left as it is. A film already built shows it the next
    time its .ass is rebuilt (nothing is rebuilt just for this)."""
    text = note.get("text") if isinstance(note, dict) else None
    if isinstance(text, str) and str(note.get("category", "")).lower() == "about these notes":
        for old in OLD_STAGES:
            if text.startswith(old + " context notes"):
                return {**note, "text": STAGE + text[len(old):]}
    return note


alpha_intro = stage_intro      # the old name


def build(srt_path, notes_path, out_path, offset=0.0, layout="split", display_srt=None, display_offset=0.0,
          timing=None, keep_duplicates=False, font_scale=1.0, background=None, opacity=None, say=print,
          spoilers=None):
    """display_srt: subtitles to show at the bottom instead of srt_path (e.g. English, when the notes were written
    from the French). Notes are still placed using srt_path; display_offset is for display_srt's own timing.
    timing: see timing_settings() (default: the notes file's own, else DEFAULT_TIMING). Repeated explanations
    (dedupe.py) are left out unless keep_duplicates. background: one of BACKGROUNDS, and opacity: how solid a
    see-through box is, in percent (both default to the notes file's own, else DEFAULT_BACKGROUND and
    DEFAULT_OPACITY). `spoilers`: for the Behind the Scenes track, "include" or "leave-out" the notes marked as
    spoilers (it's then recorded in the look line); None for the context notes."""
    cues = parse_srt(srt_path)
    if not cues:
        sys.exit(f"No subtitle cues found in {srt_path}")
    shown, shown_offset = cues, offset
    if display_srt:
        shown, shown_offset = parse_srt(display_srt), display_offset
        if not shown:
            sys.exit(f"No subtitle cues found in {display_srt}")
    spec = json.loads(read_text(notes_path))
    notes = [stage_intro(n) for n in (spec["notes"] if isinstance(spec, dict) else spec)]
    title = spec.get("title", Path(srt_path).stem) if isinstance(spec, dict) else Path(srt_path).stem
    title = one_line(title)                      # it is one line of the header
    check_notes(notes)

    if timing is None:
        timing = timing_settings(spec if isinstance(spec, dict) else None)
    if background is None:
        background = background_setting(spec)
    if opacity is None:
        opacity = opacity_setting(spec)
    dups = []
    if not keep_duplicates:
        import dedupe
        dups, _ = dedupe.find_duplicates(notes)
    left_out = {j for j, n in enumerate(notes) if n.get("spoiler")} if spoilers == "leave-out" else set()
    placed, missing = place_notes(cues, notes, offset, timing, skip={j for j, _, _ in dups} | left_out)
    held = [p["waited"] for p in placed if p.get("waited")]
    if held:
        print(f"Made room for {len(held)} note(s) so no more than {MAX_ON_SCREEN} show at once: longest wait "
              f"{max(held):.1f} s; {sum(1 for p in placed if p.get('cut'))} note(s) shortened.")
    lay = LAYOUTS[layout]
    # split layout uses two narrower columns and a slightly smaller font
    fs, inner = (35, 1040) if layout == "split" else (38, 760)
    dfs = 58                                     # dialogue size
    if font_scale != 1.0:
        # Same box shape, just bigger: the text column grows with the type (capped at the screen width).
        text_w = min(PLAY_X - 88, round((PLAY_X - 44 - inner) * font_scale))
        fs, inner, dfs = round(fs * font_scale), PLAY_X - 44 - text_w, round(dfs * font_scale)

    box = box_style(background, opacity)
    events = []
    for c in shown:
        events.append((c["start"] + shown_offset, c["end"] + shown_offset, 0, "Dialogue", "", srt_to_ass_text(c["text"])))
    for p in placed:
        style, _ = lay[p["kind"]]
        colour = CATEGORY_COLOURS.get(p["category"].lower(), DEFAULT_LABEL_COLOUR)
        less_sure = p["confidence"] in ("low", "medium")
        label = escape_note(p["category"].upper())
        marks = "  (spoiler)" if p.get("spoiler") else ""
        if box.get("one_colour_label"):
            head = (f"{{\\fs{fs - 9}\\b1\\c{colour}}}{label}{marks}{'  (less sure)' if less_sure else ''}"
                    f"{{\\b0}}")
        else:
            flag = "  {\\c&H8C8CFF&}(less sure){\\c&HF0F0F0&}" if less_sure else ""
            head = f"{{\\fs{fs - 9}\\b1\\c{colour}}}{label}{marks}{{\\b0}}{flag}"
        body = f"{{\\fad(250,350){box.get('tags', '')}}}{head}{{\\fs{fs}\\c&HF0F0F0&}}\\N{escape_note(p['text'])}"
        # The Name field is ignored by renderers, so it carries the note's tags
        # (kind/category/confidence) for tools like the VLC extension to filter on.
        tag = f"{p['kind']}/{p['category'].lower()}/{p['confidence']}".replace(",", " ")
        events.append((p["start"], p["end"], 1, style, tag, body))

    events.sort(key=lambda e: (e[0], e[2]))
    out = [HEADER.replace("{fs}", str(fs)).replace("{inner}", str(inner)).replace("{dfs}", str(dfs))
           .replace("{box_left}", box["left"]).replace("{box_right}", box["right"]).replace("{border}", box["border"])
           .replace("{build}", str(BUILD)).replace("{background}", background)
           .replace("{opacity}", f", opacity {opacity:g}%" if background == "see-through" else "")
           .replace("{wpm}", f"{timing['wpm']:g}")
           .replace("{spoilers}", f", spoilers {SPOILER_WORDS[spoilers]}" if spoilers in SPOILER_WORDS else "")
           .replace("{film}", film_line(spec))
           .replace("{title}", title)]
    for s, e, layer, style, name, text in events:
        out.append(f"Dialogue: {layer},{fmt_ass_time(s)},{fmt_ass_time(e)},{style},{name},0,0,0,,{text}\n")
    write_text_safely(out_path, "".join(out), encoding="utf-8-sig")

    n_sp = sum(1 for p in placed if p["kind"] == "speech")
    say(f"{len(shown)} dialogue cues" + (f" from {Path(display_srt).name}" if display_srt else "")
        + f", {len(placed)}/{len(notes)} notes placed "
        f"({n_sp} dialogue, {len(placed) - n_sp} visual), layout={layout} -> {out_path}")
    for k, what in missing:
        say(f"  ! note #{k} not matched: {what!r}")
    if left_out:
        say(f"  Left out {len(left_out)} note(s) marked as spoilers (--spoilers include puts them back).")
    if dups:
        say(f"  Left out {len(dups)} repeated explanation(s) (python3 dedupe.py {Path(notes_path).name} lists them; "
            f"--keep-duplicates keeps them):")
        for j, i, why in dups[:8]:
            say(f"    #{j + 1} {why} (first in #{i + 1}): {notes[j]['text'][:60]}...")
        if len(dups) > 8:
            say(f"    ... and {len(dups) - 8} more")
    return placed, missing


def default_notes(srt, video=None, bts=False):
    """The notes file when none is named: the video's (workfiles.notes_path), when there is a video, given or named
    like the subtitles; else, or when one from before is there, notes-<subtitles name>.json in the current folder.
    `bts`: the Behind the Scenes notes instead (workfiles.bts_notes_path; behind-the-scenes-<name>.json)."""
    here = Path(f"{workfiles.BTS + '-' if bts else 'notes-'}{Path(srt).stem}.json")
    video = Path(video) if video else workfiles.video_for(srt)
    if video is None:
        return here
    found = workfiles.bts_notes_path(video) if bts else workfiles.notes_path(video, srt)
    return here if not found.exists() and here.exists() else found


def spoiler_choice(a, spec, notes_path):
    """For the Behind the Scenes track: "include" or "leave-out" the notes marked as spoilers. From --spoilers, else
    the film's own choice (the notes file's "spoilers"), else Settings (settings.spoilers_default). "ask" asks once
    when there are spoilers (bts.spoilers); a choice given or answered is kept in the notes file, so rebuilds keep it."""
    given = a.spoilers
    saved = spec.get("spoilers") if isinstance(spec, dict) and spec.get("spoilers") in SPOILER_WORDS else None
    want = given or saved or settings.spoilers_default()
    notes = (spec.get("notes") if isinstance(spec, dict) else spec) or []
    count = sum(1 for n in notes if isinstance(n, dict) and n.get("spoiler"))
    asked = want == "ask" and not saved          # once per film: an answer kept in its notes file is the answer
    if want == "ask" and saved:
        want = saved
    if asked:
        if not count:
            return "include"
        pick = prompts.ask(f"{count} of the {len(notes)} Behind the Scenes notes give away something that happens "
                           f"later in the film (they're marked as spoilers). Show them?",
                           {"y": "yes, include them", "n": "no, leave them out"},
                           "n" if saved == "leave-out" else "y", a.yes, id="bts.spoilers")
        want = "include" if pick == "y" else "leave-out"
    if isinstance(spec, dict) and (given or asked) and spec.get("spoilers") != want:     # the film's own choice now
        spec["spoilers"] = want
        write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    return want


def create_blank_notes(path, srt):
    """Start a notes file for a subtitle file that doesn't have one yet."""
    stem = Path(srt).stem
    skeleton = {
        "title": f"{stem} (context notes)",
        "audience": "Fluent in American English",
        "scope": "Dialogue notes come from the subtitles; visual notes (kind: visual) come from frames of the video",
        "notes": [],
    }
    write_text_safely(path, json.dumps(skeleton, indent=1, ensure_ascii=False) + "\n")
    print(f"There was no notes file yet, so I created a blank one: {path.resolve()}")
    print("It has no notes in it. This script only merges notes into the subtitles; it doesn't write them.")
    print("To have Claude write them for you (on your Claude plan through Claude Code, or with --route api, API credits):")
    print(f"  python3 make_ass.py \"{srt}\" --generate")
    print("Or to fill it in by hand / with a chat:")
    print(f"  1. python3 analyze.py \"{srt}\"     (makes a numbered transcript to write notes from)")
    print(f"  2. give the transcript to Claude and ask for the notes, saved to {path.name}")
    print("  3. run this command again")
    print('Each note looks like:  {"match": "part of the line", "category": "idiom", "text": "The note.", "confidence": "high"}')


def display_choice(a, spec, notes_path):
    """Which subtitles to show, from --display-subs or the notes file's 'display_subtitles' (a file name: beside the
    subtitle file, in the video's working folder, or beside the video). A new --display-subs is saved in the notes file so later rebuilds (e.g. after --refine) keep it;
    --display-subs <the main subtitle file> switches back. Returns (path or None, offset)."""
    if not isinstance(spec, dict):
        return (a.display_subs if a.display_subs and Path(a.display_subs).resolve() != Path(a.srt).resolve()
                else None), (a.display_offset or 0.0)
    changed = False
    if a.display_subs:
        if not Path(a.display_subs).exists():
            sys.exit(f"Can't find the subtitles to show: {a.display_subs}")
        if Path(a.display_subs).resolve() == Path(a.srt).resolve():
            changed = spec.pop("display_subtitles", None) is not None
            spec.pop("display_offset", None)
        elif spec.get("display_subtitles") != Path(a.display_subs).name:
            spec["display_subtitles"] = Path(a.display_subs).name
            changed = True
    if a.display_offset is not None and spec.get("display_subtitles"):
        changed = changed or spec.get("display_offset") != a.display_offset
        spec["display_offset"] = a.display_offset
    if changed:
        write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    name = spec.get("display_subtitles")
    if not name:
        return None, 0.0
    path = Path(a.display_subs) if a.display_subs else workfiles.find_near(a.srt, name, a.video)
    if path is None or not path.exists():
        print(f"  ! The notes file says to show {name}, but it isn't beside {Path(a.srt).name} or the video; "
              f"showing {Path(a.srt).name} instead.")
        return None, 0.0
    return path, float(spec.get("display_offset", 0) or 0)


def remember_timing(a, spec, notes_path):
    """Timing from the command line is saved in the notes file ("timing"), so a rebuild after --refine keeps it."""
    given = {"wpm": a.reading_speed, "min": a.note_min, "max": a.note_max, "settle": a.note_settle}
    given = {k: v for k, v in given.items() if v is not None}
    timing_settings(spec if isinstance(spec, dict) else None, **given)      # check before saving anything
    if isinstance(spec, dict) and given:
        saved = dict(spec.get("timing") or {})
        if any(saved.get(k) != v for k, v in given.items()):
            saved.update(given)
            spec["timing"] = saved
            write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    return timing_settings(spec if isinstance(spec, dict) else None, **given)


def remember_background(a, spec, notes_path):
    """--note-background is saved in the notes file ("note_background") like the timing, so later rebuilds keep it."""
    if not isinstance(spec, dict):
        return a.note_background or DEFAULT_BACKGROUND
    current = background_setting(spec)
    if a.note_background and a.note_background != current:
        spec["note_background"] = a.note_background
        write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    return a.note_background or current


def remember_opacity(a, spec, notes_path):
    """--note-opacity is saved in the notes file ("note_opacity") too."""
    if not isinstance(spec, dict):
        return DEFAULT_OPACITY if a.note_opacity is None else a.note_opacity
    current = opacity_setting(spec)
    if a.note_opacity is not None and a.note_opacity != current:
        spec["note_opacity"] = a.note_opacity
        write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    return current if a.note_opacity is None else a.note_opacity


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("srt", nargs="?")
    ap.add_argument("notes", nargs="?",
                    help="notes JSON. Optional: defaults to notes-<subtitle name>.json in the current folder, "
                         "and a blank one is created there if it doesn't exist yet")
    ap.add_argument("-o", "--out", help="output .ass (default: <video>.notes.ass if --video, else SRT name + .ass)")
    ap.add_argument("--video", help="the video file. Normally used ONLY to name the output <video name>.notes.ass "
                                    "(what the VLC extension looks for) and never read; with --refine the "
                                    "video is analysed. Other video analysis lives in analyze.py")
    ap.add_argument("--offset", type=float, default=None,
                    help="shift subtitles by N seconds (default: notes file's video_offset, else 0)")
    ap.add_argument("--font-scale", type=float, default=1.0, metavar="X",
                    help="make notes and dialogue X times bigger, to find a good size. Writes a separate "
                         "<video>.notes-xX.ass and no Plex copy, so your normal .ass is left alone")
    ap.add_argument("--layout", choices=sorted(LAYOUTS), default="split",
                    help="split: dialogue notes left, visual notes right; stack: one column")
    ap.add_argument("--report", action="store_true", help="print how crowded each layout would be")
    ap.add_argument("--no-plex-copy", action="store_true",
                    help="don't also write <video>.en.ass (the name Plex labels 'English (ASS)')")
    b = ap.add_argument_group("the Behind the Scenes track (notes about how the film was made, from a fact sheet "
                              "research.py makes: <video>.behind-the-scenes.ass)")
    b.add_argument("--behind-the-scenes", action="store_true",
                   help="work on the Behind the Scenes notes (behind-the-scenes-<video>.json) instead of the context "
                        "notes; with --generate/--refine they're written from the fact sheet")
    b.add_argument("--facts", metavar="JSON",
                   help="the fact sheet (default: facts-<video name>.json in the video's working folder)")
    cli_common.add_spoiler_arg(b)
    t = ap.add_argument_group("how the notes look and how long they stay on screen (remembered in the notes file "
                              "once given)")
    cli_common.add_look_args(t)
    t.add_argument("--note-min", type=float, metavar="S", help=f"shortest time on screen (default {DEFAULT_TIMING['min']:g} s)")
    t.add_argument("--note-max", type=float, metavar="S",
                   help=f"longest time on screen, so long notes don't pile up (default {DEFAULT_TIMING['max']:g} s)")
    t.add_argument("--note-settle", type=float, metavar="S",
                   help=f"time to notice a note before reading starts (default {DEFAULT_TIMING['settle']:g} s)")
    t.add_argument("--timing-report", action="store_true",
                   help="print how many seconds a word each note gets, and which ones the ceiling cuts short")
    ap.add_argument("--keep-duplicates", action="store_true",
                    help="keep notes that explain something an earlier note already explained (left out by default; "
                         "see dedupe.py)")
    g = ap.add_argument_group("writing the notes with Claude (on your Claude plan through Claude Code, or with API "
                              "credits: --route)")
    g.add_argument("--generate", action="store_true",
                   help="have Claude write the notes file from the subtitles, then build the .ass")
    g.add_argument("--refine", action="store_true",
                   help="improve the existing notes using the video (needs --video): sets the sync offset, adds "
                        "notes about what's on screen, fixes or retimes notes; backs up the notes and the old .ass "
                        "first, then rebuilds the .ass")
    g.add_argument("--frames", choices=("keyframes", "dense"), default="keyframes",
                   help="with --refine: keyframes (default, cheaper) or dense (4 a second: far more images, costs more)")
    g.add_argument("--assume-synced", action="store_true",
                   help="with --refine: trust that the subtitles are in step with the video (use with an "
                        ".aligned.srt from analyze.py --align). Without it, if the sync can't be confirmed, "
                        "--refine only adds on-screen notes and leaves your existing notes alone")
    g.add_argument("--set-api-key", action="store_true",
                   help="save your Anthropic API key to ~/.config/context-notes/api-key (hidden prompt) and exit")
    g.add_argument("--title", help="show/film and episode, e.g. 'The IT Crowd - S01E02 - Calamity Jen' "
                                   "(helps Claude get the facts right; default: the subtitle file name)")
    g.add_argument("--audience", help="who the notes are for (default: fluent in American English)")
    g.add_argument("--year", help="release year, e.g. 1974 (films more than 40 years old get extra attention to "
                                  "their words, people, places and period). Default: read from the title, the file's "
                                  "tags, the file name or the folder name")
    g.add_argument("--notes-language", default="English", help="language to write the notes in (default: English)")
    g.add_argument("--film-language", metavar="LANG",
                   help="language spoken in the film or show, e.g. fr, de, es (default: English). Changes what Claude "
                        "looks for: register (tu/vous), slang, regional speech, and what the subtitles lose in translation")
    g.add_argument("--original-subs", metavar="SRT",
                   help="with --film-language: subtitles in the ORIGINAL language, timed to the same video, so Claude can "
                        "compare them with the subtitles you watch with (e.g. film.fr.srt beside film.en.srt)")
    ap.add_argument("--display-subs", metavar="SRT",
                    help="show these subtitles at the bottom instead (e.g. film.en.srt when the notes were written from "
                         "film.fr.srt). Notes are still placed using the main subtitle file. Remembered in the notes "
                         "file; give the main subtitle file again to switch back")
    ap.add_argument("--display-offset", type=float, default=None,
                    help="shift the --display-subs subtitles by N seconds (default: remembered value, else 0)")
    cli_common.add_limit_arg(g, "with --generate/--refine: only the first part of the video, e.g. 5:00, 300 or 5m "
                                "(for testing)")
    cli_common.add_claude_args(g, model_default="from Settings, Opus unless changed",
                               effort_default="from Settings, high unless changed", show_key_file=True)
    g.add_argument("--max-tokens", type=int, default=None, metavar="N",
                   help="with --generate/--refine: reply limit per request (higher efforts may need more room)")
    g.add_argument("--yes", action="store_true", help="don't ask before sending the subtitles to the API")
    g.add_argument("--yes-to-all", action="store_true",
                   help="pick up a stopped run, and send again what couldn't be read, without asking (Settings: "
                        "\"Yes to all questions\"). Sending still asks unless --yes")
    g.add_argument("--estimate-only", action="store_true",
                   help="with --generate or --refine: show the size and cost estimate, then stop. Nothing is sent, "
                        "no API key is needed, and no notes or .ass are written (--refine still analyses the video, "
                        "and keeps that for the real run)")
    g.add_argument("--force", action="store_true", help="with --generate: replace an existing notes file (a .bak copy is kept)")
    g.add_argument("--extend", action="store_true",
                   help="with --generate: keep the notes a run with a shorter --limit wrote, and write notes only for "
                        "the lines after them (only those are sent; a backup copy is kept)")
    defaults = settings.cli_defaults()            # the install's model and effort, as the wrapper and the app use
    ap.set_defaults(model=defaults["model"], effort=defaults["effort"], yes_to_all=defaults["yes_to_all"])
    a = ap.parse_args()
    cli_common.check_look_args(ap, a)
    cli_common.settle_route(a)
    if a.yes_to_all:
        prompts.turn_on_yes_to_all()
    if a.estimate_only and not (a.generate or a.refine):
        ap.error("--estimate-only goes with --generate or --refine")
    if a.estimate_only and a.generate and a.refine:
        ap.error("--estimate-only works on one step at a time: --generate or --refine")
    if a.extend and not a.generate:
        ap.error("--extend goes with --generate")
    if a.extend and a.force:
        ap.error("--extend keeps your notes and --force replaces them: use one or the other")
    if a.set_api_key:
        import claude_api
        claude_api.set_key()
        return
    if not a.srt:
        ap.error("the subtitle file is required")
    if not Path(a.srt).exists():
        sys.exit(f"Can't find {a.srt}")
    bts = a.behind_the_scenes
    if (a.facts or a.spoilers) and not bts:
        ap.error("--facts and --spoilers go with --behind-the-scenes")
    if not a.notes:
        a.notes = str(default_notes(a.srt, a.video, bts))
    notes_path = Path(a.notes)
    facts = None
    if bts and (a.generate or a.refine):
        if a.facts:
            facts = Path(a.facts)
        elif a.video:
            facts = workfiles.facts_path(a.video)
        else:
            ap.error("--behind-the-scenes with --generate or --refine needs the fact sheet: --facts, or --video to "
                     "find it beside the video's other working files")
        if not facts.exists():
            sys.exit(f"There's no fact sheet yet ({facts.name}). Look the film up first:\n"
                     f"  {prompts.PYTHON} research.py \"{a.video or '<the video>'}\"")
    if a.original_subs and not Path(a.original_subs).exists():
        sys.exit(f"Can't find the original-language subtitles {a.original_subs}")
    if not (a.out or a.video) and (a.generate or a.refine) and not a.estimate_only:
        default_output(a.srt)                    # stops now, before anything is sent, if the .ass can't be written there
    if a.generate:
        if notes_path.exists() and not a.estimate_only:      # an estimate replaces nothing, so needs no --force
            spec = json.loads(read_text(a.notes))
            have = len(spec["notes"] if isinstance(spec, dict) else spec)
            if have and not (a.force or a.extend):
                sys.exit(f"{a.notes} already has {have} notes. Use --force to have Claude replace them "
                         f"(a backup copy is kept), --extend to keep them and add notes for the rest of a film they "
                         f"only partly cover (--limit), or leave off --generate to build from the existing file.")
            if have and a.force:
                backup = unique_backup(notes_path)           # .bak, then .bak2 ...: never over an earlier backup
                shutil.copy2(notes_path, backup)
                print(f"Kept a backup: {backup}")
        import claude_api
        import generate_notes
        kw = {"model": a.model or claude_api.DEFAULT_MODEL, "route": a.route, "fallback_usd": a.api_fallback}
        if a.api_url:
            kw["api_url"] = a.api_url
        if a.effort:
            kw["effort"] = a.effort
        if a.max_tokens:
            kw["max_tokens"] = a.max_tokens
        generate_notes.generate(a.srt, notes_path, audience=a.audience, title=a.title,
                                year=generate_notes.resolve_year(a.year, a.video or a.srt, a.title),
                                language=a.notes_language, assume_yes=a.yes, key_file=a.api_key_file,
                                film_language=a.film_language, original_srt=a.original_subs, limit=a.limit,
                                video_offset=a.offset, estimate_only=a.estimate_only, extend=a.extend, facts=facts,
                                **kw)
        if a.estimate_only:
            return
    elif not notes_path.exists():
        if a.estimate_only:
            sys.exit(f"There is no {a.notes} yet, so --refine has nothing to estimate. Write the notes first (--generate).")
        create_blank_notes(notes_path, a.srt)
        return
    else:
        spec = json.loads(read_text(a.notes))
        if not (spec["notes"] if isinstance(spec, dict) else spec):
            sys.exit(f"{a.notes} has no notes in it yet, so there is nothing to merge. "
                     f"Add notes to it, or run again with --generate to have Claude write them.")
    if a.out:
        out = a.out
    elif a.video:
        track = f".{workfiles.BTS}" if bts else ""         # <video>.behind-the-scenes.notes.ass
        out = str(Path(a.video).with_suffix("")) + track + (f".notes-x{a.font_scale:g}.ass" if a.font_scale != 1.0
                                                            else ".notes.ass")
    else:
        out = default_output(a.srt)
    if a.refine:
        if not a.video:
            sys.exit("--refine needs the video: add  --video \"<the video file>\"")
        if not Path(a.video).exists():
            sys.exit(f"Can't find the video {a.video}")
        import claude_api
        import refine_notes
        rkw = {k: v for k, v in (("api_url", a.api_url), ("effort", a.effort), ("max_tokens", a.max_tokens)) if v}
        refine_notes.refine(a.srt, notes_path, a.video, model=a.model or claude_api.DEFAULT_MODEL,
                            frames=a.frames, ass_path=out, audience=a.audience, title=a.title, language=a.notes_language,
                            assume_yes=a.yes, key_file=a.api_key_file, assume_synced=a.assume_synced,
                            film_language=a.film_language, original_srt=a.original_subs, limit=a.limit,
                            year=a.year, estimate_only=a.estimate_only, route=a.route, fallback_usd=a.api_fallback,
                            facts=facts, **rkw)
        if a.estimate_only:
            return
    offset = a.offset
    spec = json.loads(read_text(a.notes))
    if offset is None:
        offset = float(spec.get("video_offset", 0)) if isinstance(spec, dict) else 0.0
    display, display_offset = display_choice(a, spec, notes_path)
    timing = remember_timing(a, spec, notes_path)
    background = remember_background(a, spec, notes_path)
    opacity = remember_opacity(a, spec, notes_path)
    spoilers = spoiler_choice(a, spec, notes_path) if bts else None
    placed, _ = build(a.srt, a.notes, out, offset, a.layout, display, display_offset, timing=timing,
                      keep_duplicates=a.keep_duplicates, font_scale=a.font_scale, background=background,
                      opacity=opacity, spoilers=spoilers)
    if not a.no_plex_copy and a.font_scale == 1.0 and not bts:      # the Plex copy is the context notes' only
        plex_copy(out, a.notes_language)
    if a.report:
        print(json.dumps(overlap_report(placed), indent=1))
    if a.timing_report:
        print("\n".join(timing_report(placed, parse_srt(a.srt), timing)))


if __name__ == "__main__":
    main()
