#!/usr/bin/env python3
"""
refine_notes.py - improve an existing notes file by looking at the video.

You normally run this through make_ass.py:

    python3 make_ass.py episode.srt --refine --video episode.mp4

What it does (the process used by hand for S01E01):
  1. Checks the subtitle sync against the soundtrack and records the offset in the notes file
     ("video_offset"), so the rebuilt .ass lines up with this video.
  2. Pulls frames from the video into contact sheets and finds loud moments with no dialogue.
  3. Sends Claude your existing notes, the dialogue, those loud moments and the contact sheets
     (as images), a few minutes of the video at a time, and asks it to
        - add notes about what is on screen (sight gags, props, signs, costumes, staging),
        - add delivery/timing notes where a laugh or silence carries the joke,
        - revise a note only when the frames show it is wrong or can be made clearly better,
        - retime notes that appear before the thing they explain,
        - drop a note only when the frames show it is wrong.
  4. Writes the result to the notes file. The old file is kept as <notes>.json.bak, and a plain-text
     report of every change (with the old wording) is saved next to it.

make_ass.py then rebuilds the .ass; the old .ass is kept as <name>.ass.bak in the video's working folder
(context-notes-files/<video file name>/, see workfiles.py).
The key and cost handling are the same as for --generate (see generate_notes.py).
"""
import datetime
import json
import re
import shutil
import sys
import types
from pathlib import Path

import claude_api
import generate_notes as gn
import fileio
import subtitles
import timecode
import make_ass
from claude_api import image_tokens  # noqa: F401  (moved to claude_api.py; the name stays here for older code)
from timecode import hms, parse_time, srt_ts  # noqa: F401  (moved to timecode.py; the names stay here for older code)
import prompts
import sending  # the loop that sends the parts (shared with generate_notes.py)
import usage
import workfiles

SHEETS_PER_REQUEST = 4            # contact sheets (12 frames each) per request
REFINE_MAX_TOKENS = 6000
MAX_NEW_PER_WINDOW = 8
# Each stretch is also told what earlier notes already explain (the dialogue notes and the ones added in earlier
# stretches), a short line each, so it doesn't explain the same thing again: on Parasite, the semi-basement flat
# was explained three times in the first six minutes, twice by this step. Only the most recent ones, and only how
# each starts, to keep requests small: at most about 3,000 tokens.
EARLIER_NOTES = 100
EARLIER_WORDS = 16

SYSTEM = """{mode_note}You refine "pop-up" context notes for a show or film, using frames from the video. Viewers watch with \
subtitles and see a small note appear just after a line, or at a moment in the video, explaining what they may \
not know. Notes already exist for the dialogue. Your job is to improve them using what you can SEE and the sound \
information you're given.

Viewer: {audience}.
Write every note in {language}.
{foreign_note}
{era_section}You get, for one stretch of the video:
- contact sheets (images): grids of frames, 3 columns by 4 rows. Under each frame, in yellow, is its time in the \
video (h:mm:ss.s); in grey, the subtitle line being spoken then (may be empty). Frames are SAMPLED, not continuous: \
you cannot see what happens between them, so never claim to have seen it.
- the dialogue for the stretch (times are video times)
- loud moments with no dialogue (usually an audience laugh, a sound gag or action)
- the existing notes for the stretch, each with an id, when it appears, its kind and category
- what notes earlier in the film already explain, a short line each (they have no id)

What to do:
1. ADD notes about things the viewer may miss on screen: sight gags, props, text on screens/signs/posters/T-shirts, \
costume, set dressing, background jokes, staging, running visual gags, period or cultural details. Use kind \
"visual" and give "at": the time exactly as printed in yellow under the frame where it is visible, as h:mm:ss \
(for example "0:09:48"; never decimal minutes or seconds).
2. ADD a few notes about delivery and timing where the loud-moment list or a long silence shows where the joke \
lands (kind "speech", with "cue": the line number it follows). Only when it helps the viewer.
3. REVISE an existing note only if the frames show it is wrong, or add something that clearly improves it. Give \
the replacement "text" and a short "reason". Don't rewrite for style.
4. RETIME an existing note ("delay" in seconds, 0 to 15) when it appears before the thing it explains, \
for instance a note that gives away a punchline before it is spoken or seen.
5. DROP an existing note only if the frames clearly show it is wrong, or if all it does is explain again something \
already explained earlier in the film. Give a "reason".

Rules:
- Be accurate. Describe only what you can see. Never invent text on screen, names, trivia or production details. \
If you aren't sure, say "medium" or "low" in "confidence" (the viewer sees a "less sure" tag) or leave it out.
- No spoilers: only use what is in this stretch or earlier. Don't hint at later events.
- Each note is at most about 40 words, plain and friendly, no markdown.
- One note per thing. Don't explain again what an existing note in this stretch or an earlier note in the film \
already explains, even in other words or from another angle, and don't add two notes about the same thing. Fewer, \
better notes beat many: usually 0 to {maxnew} additions for a stretch, and often none.
- Refer to existing notes only by the ids listed for this stretch.

Reply with ONLY a JSON object, no prose and no code fences:
{{"add": [{{"at": "<h:mm:ss>", "kind": "visual", "category": "<Visual gag | Prop | Staging | Costume | Background | \
Cultural reference | Trivia | your own short label>", "text": "...", "confidence": "high" | "medium" | "low"}}, \
{{"cue": <line number>, "kind": "speech", "category": "Delivery", "text": "...", "confidence": "high"}}],
 "revise": [{{"id": <id>, "text": "...", "reason": "..."}}],
 "retime": [{{"id": <id>, "delay": <seconds>, "reason": "..."}}],
 "drop": [{{"id": <id>, "reason": "..."}}]}}
Leave out any list you have nothing for (or use []). If there is nothing to change, reply {{}}."""


BTS_SYSTEM = """{mode_note}You refine the "Behind the Scenes" notes for a film, using frames from the video: short \
pop-up notes for fans watching it again, like the trivia track on a special-edition DVD. Notes already exist for the \
facts whose moment has dialogue. Your job is to place the facts whose moment you can SEE, and to check the notes \
against the picture.

Viewer: {audience}.
Write every note in {language}.

The fact sheet. It was researched beforehand; each fact has an id, the moment it belongs to and its source:
{facts}

You get, for one stretch of the video:
- contact sheets (images): grids of frames, 3 columns by 4 rows. Under each frame, in yellow, is its time in the \
video (h:mm:ss.s); in grey, the subtitle line being spoken then (may be empty). Frames are SAMPLED, not continuous: \
you cannot see what happens between them, so never claim to have seen it.
- the dialogue for the stretch (times are video times)
- loud moments with no dialogue (a scream, a crash, music)
- the existing notes for the stretch, each with an id, when it appears and the fact it tells
- the facts not placed yet anywhere in the film

What to do:
1. ADD a note for a fact not placed yet when its moment is in these frames: the scene the fact describes is \
visible. Kind "visual", "at": the time exactly as printed in yellow under the frame where it is visible, as h:mm:ss \
(for example "0:09:48"), and "fact": its id. When unsure it's the right moment, leave it for another stretch.
2. RETIME an existing note ("delay" in seconds, 0 to 15) when the frames show its moment comes a little after it.
3. REVISE an existing note only when the frames show it gets something wrong (who is who, what is on screen). Give \
the replacement "text" and a short "reason".
4. DROP an existing note only when the frames clearly show it is on the wrong scene (it can then be added again \
where its moment is), or when it only repeats another note. Give a "reason".

Rules:
- Use ONLY the fact sheet. Add no facts of your own, however sure you are; describe only what you can see.
- Spoilers: {spoilers}
- Each note is at most about 45 words, plain and friendly, no markdown.
- Use each fact once, and refer to existing notes only by the ids listed for this stretch.

Reply with ONLY a JSON object, no prose and no code fences:
{{"add": [{{"at": "<h:mm:ss>", "kind": "visual", "fact": <id>, "category": "<the fact's category>", "text": "...", \
"spoiler": false, "confidence": "high" | "medium" | "low"}}],
 "revise": [{{"id": <id>, "text": "...", "reason": "..."}}],
 "retime": [{{"id": <id>, "delay": <seconds>, "reason": "..."}}],
 "drop": [{{"id": <id>, "reason": "..."}}]}}
Leave out any list you have nothing for (or use []). If there is nothing to change, reply {{}}."""


# ---------------------------------------------------------------- small helpers
def resolve_time(v, lo, hi):
    """A visual note's time in video seconds. Prefers h:mm:ss text; for bare numbers, tries seconds, then
    decimal minutes (models sometimes write 9.8 for 9:48), then seconds from the start of the stretch."""
    t = parse_time(v)
    if t is None:
        return None, None
    if isinstance(v, str) and ":" in v:
        return (t, None) if lo - 1 <= t <= hi + 1 else (None, None)
    for how, cand in (("seconds", t), ("minutes", t * 60), ("seconds into this stretch", lo + t)):
        if lo - 1 <= cand <= hi + 1:
            return cand, (None if how == "seconds" else f"read {v} as {how}")
    return None, None


EPISODE_RE = re.compile(r"(?<![0-9A-Za-z])[sS]?(\d{1,2})[eExX](\d{2})(?![0-9A-Za-z])")


def episode_codes(*names):
    """{name: (season, episode)} for the names that contain something like S01E03, 1e03 or 1x03."""
    out = {}
    for n in names:
        m = EPISODE_RE.search(Path(str(n)).name)
        if m:
            out[Path(str(n)).name] = (int(m.group(1)), int(m.group(2)))
    return out


def check_same_episode(*names):
    codes = episode_codes(*names)
    if len(set(codes.values())) > 1:
        lines = "\n".join(f"  {c[0]:>2}x{c[1]:02d}  {n}" for n, c in codes.items())
        sys.exit("These files look like different episodes, so I stopped before analysing or sending anything:\n"
                 f"{lines}\nCheck the --video, subtitle and notes file names.")


unique_backup = fileio.unique_backup


def failed_reply_path(notes_path, k):
    """Where a reply that couldn't be read is kept: <notes>.refine<k>.failed.txt, or .failed2.txt and so on."""
    n = 1
    while True:
        p = Path(notes_path).with_suffix(f".refine{k}.failed{'' if n == 1 else n}.txt")
        if not p.exists():
            return p
        n += 1


def resume_choice(notes_path, stopped, auto):
    """The last refine of these notes stopped part-way (an API error, Ctrl-C or Cancel). Ask whether to pick up where
    it left off (the default) or start again from the notes as they were before it.
    Returns (time to pick up from or None, name of the backup from before that refine, notes to start again from)."""
    name = stopped.get("backup")
    backup = Path(notes_path).with_name(name) if name else None
    have = backup is not None and backup.exists()
    again = f"start again from your notes as they were before it ({name})" if have else "start again from the beginning"
    pick = prompts.ask(f"The last refine stopped after part {stopped.get('part', 0)} of {stopped.get('parts', '?')} "
                       f"({hms(float(stopped.get('time', 0)))} into the video). Pick up where it left off?",
                       {"p": "pick up where it left off", "s": again}, "p", auto, id="refine.resume")
    if pick == "p":
        return float(stopped.get("time", 0)), name, None
    if not have:
        return None, None, None
    before = json.loads(fileio.read_text(backup))
    print(f"Starting again from {name}.")
    return None, name, before if isinstance(before, dict) else {"notes": before}


def note_times(cues, notes, offset):
    """When each note appears (video time), by 1-based position; None if it can't be placed."""
    placed, missing = make_ass.place_notes(cues, notes, offset)
    gone = {k for k, _ in missing}
    it = iter(placed)
    return {k: (None if k in gone else next(it)["start"]) for k in range(1, len(notes) + 1)}


def words(text):
    return set(re.findall(r"[a-z0-9']+", text.lower()))


def make_windows(sheets, duration):
    groups = [sheets[i:i + SHEETS_PER_REQUEST] for i in range(0, len(sheets), SHEETS_PER_REQUEST)]
    out = []
    for k, g in enumerate(groups):
        lo = 0.0 if k == 0 else g[0][1]
        hi = groups[k + 1][0][1] if k + 1 < len(groups) else duration + 1
        out.append({"sheets": g, "lo": lo, "hi": hi})
    return out


def foreign_note(film_language, situation):
    if not situation:
        return ""
    lang = gn.languages.name(film_language)
    note = (f"\nThe film is in {lang}. Signs, letters, newspapers, screens and text messages in {lang} are often NOT "
            f"subtitled: when one matters to the scene, say what it says (category \"On-screen text\"). Also look for "
            f"gestures, places, brands and customs a {lang}-speaking audience would recognise at once.\n")
    if situation == "original":
        note += (f"The dialogue is the {lang} subtitles the viewer reads. Quote {lang} exactly when you need to; "
                 f"write the notes themselves in the language given above.\n")
    if situation == "paired":
        note += (f"In the dialogue, ‹{gn.languages.code(film_language)}: ...› after a line is the original {lang} "
                 f"subtitle for that moment.\n")
    return note


def earlier_notes(notes, times, before, dropped=()):
    """A short line for each note shown before `before` (video time), the most recent EARLIER_NOTES of them."""
    rows = sorted(((times[i], n) for i, n in enumerate(notes, 1)
                  if times.get(i) is not None and times[i] < before and i not in dropped
                  and str(n.get("category", "")).lower() != "about these notes"), key=lambda r: r[0])
    out = []
    for t, n in rows[-EARLIER_NOTES:]:
        words = str(n.get("text", "")).split()
        short = " ".join(words[:EARLIER_WORDS]) + (" ..." if len(words) > EARLIER_WORDS else "")
        out.append(f"- [{hms(t)}] {n.get('category', 'Note')}: {short}")
    return out


def window_text(win, cues, offset, moments, notes, times, title, k, total, visual_only=False, extra=None, dropped=()):
    lo, hi = win["lo"], win["hi"]
    lines = []
    for c in cues:
        if lo <= c["start"] + offset < hi:
            said = re.sub(r"<[^>]+>|\{[^}]*\}", "", c["text"]).replace("\n", " / ").strip()
            line = f"{c['n']} [{hms(c['start'] + offset)}] {said}"
            if extra and c["n"] in extra["text"]:
                line += f"  ‹{extra['lang']}: {extra['text'][c['n']]}›"
            lines.append(line)
    loud = [f"{hms(m['start'])}  {m['end'] - m['start']:.1f} s  +{m['loudness_db']} dB  after: \"{m['after_line']}\""
            for m in moments if lo <= m["start"] < hi]
    listed = {}
    for i, n in enumerate(notes, 1):
        t = times.get(i)
        if visual_only and n.get("kind") != "visual":
            continue
        if t is not None and lo <= t < hi:
            told = f", fact #{n['fact']}" if n.get("fact") is not None else ""
            listed[i] = f"#{i} [{hms(t)}, {n.get('kind', 'speech')}, {n.get('category', 'Note')}, " \
                        f"{n.get('confidence', 'high')}{told}] {n['text']}"
    dialogue = ("(left out: the subtitles are not reliably in step with this video)" if visual_only
                else "\n".join(lines) or "(none)")
    earlier = earlier_notes(notes, times, lo, dropped)
    text = (f"Title: {title}\nPart {k} of {total}. This stretch: {hms(lo)} to {hms(hi)} (video time).\n\n"
            f"Dialogue in this stretch:\n" + dialogue +
            "\n\nLoud moments with no dialogue:\n" + ("\n".join(loud) or "(none)") +
            "\n\nExisting notes in this stretch:\n" + ("\n".join(listed.values()) or "(none)") +
            ("\n\nAlready explained earlier in the film (don't explain these again):\n" + "\n".join(earlier)
             if earlier else "") +
            "\n\nReply with the JSON object only.")
    return text, listed


def array_after(text, key):
    m = re.search(r'"%s"\s*:\s*\[' % key, text)
    return gn.extract_objects(text[m.end() - 1:]) if m else []


def parse_reply(text):
    return {k: array_after(text, k) for k in ("add", "revise", "retime", "drop")}


# ---------------------------------------------------------------- applying the reply
def note_id(r):
    try:
        return int(str(r.get("id")).lstrip("#"))
    except (TypeError, ValueError):
        return None


def apply_reply(reply, win, cues, offset, notes, times, listed, log, dropped, visual_only=False, fact_ids=None):
    """Apply one stretch's reply to the notes. `fact_ids`: the Behind the Scenes track's fact sheet, {id: whether
    it's a spoiler}; a note added then has to tell one of them, or it's left out (that track holds only researched
    facts), and one that doesn't say whether it's a spoiler takes its fact's mark."""
    lo, hi = win["lo"], win["hi"]
    in_win = [c["n"] for c in cues if lo <= c["start"] + offset < hi]
    added = revised = retimed = dropped_n = 0

    for r in reply["add"][:MAX_NEW_PER_WINDOW + 4]:
        try:
            text = str(r["text"]).strip()
        except (KeyError, TypeError):
            continue
        conf = str(r.get("confidence", "medium")).lower()
        conf = conf if conf in ("high", "medium", "low") else "medium"
        kind = "speech" if str(r.get("kind", "visual")).lower() == "speech" else "visual"
        if visual_only and kind == "speech":
            continue
        cat = str(r.get("category") or ("Delivery" if kind == "speech" else "Visual gag")).strip()
        if not text:
            continue
        if fact_ids is not None:
            try:
                told = int(r.get("fact"))
            except (TypeError, ValueError):
                told = None
            if told not in fact_ids:
                log.append(f"  skipped an added note that tells no fact from the fact sheet: {text}")
                continue
        if kind == "visual":
            t, how = resolve_time(r.get("at"), lo, hi)
            if t is None:
                log.append(f"  skipped an added visual note: time {r.get('at')!r} is outside this stretch")
                continue
            if how:
                log.append(f"  (time {r.get('at')!r}: {how})")
            if any(n.get("kind") == "visual" and abs(parse_time(n["at_video"]) - t) <= 3
                   and len(words(n["text"]) & words(text)) / max(1, len(words(n["text"]) | words(text))) > 0.5
                   for n in notes if "at_video" in n):
                log.append(f"  skipped an added visual note at {hms(t)}: duplicates an existing one")
                continue
            note = {"at_video": srt_ts(t), "category": cat, "text": text, "confidence": conf, "kind": "visual"}
            if "spoiler" in r:                       # the Behind the Scenes track
                note["spoiler"] = gn._truthy(r["spoiler"])
            try:
                note["fact"] = int(r["fact"])
            except (KeyError, TypeError, ValueError):
                pass
            if isinstance(r.get("duration"), (int, float)):
                note["duration"] = max(3.0, min(12.0, float(r["duration"])))
            where = hms(t)
        else:
            raw = {"cue": r.get("cue"), "match": r.get("match", ""), "category": cat, "text": text, "confidence": conf,
                   **{k: r[k] for k in ("spoiler", "fact") if k in r}}
            note, why = gn.check_note(raw, cues, in_win[0] if in_win else 1, in_win[-1] if in_win else len(cues))
            if note is None:
                log.append(f"  skipped an added delivery note ({why})")
                continue
            if "match" in note:                      # anchor by line number: stays put wherever it is in the file
                idx = subtitles.find_cue(cues, note.pop("match"), 0, int(note.pop("occurrence", 1)))
                note = {"cue": (idx if idx is not None else int(r["cue"]) - 1) + 1, **note}
            where = f"line {note['cue']}"
        if fact_ids is not None:
            note["fact"] = told
            note.setdefault("spoiler", bool(fact_ids[told]))
        notes.append(note)
        added += 1
        log.append(f"  + [{where}] {cat} ({conf}): {text}")

    if visual_only:
        reply = {**reply, "revise": [], "retime": [], "drop": []}
    for r in reply["revise"]:
        i = note_id(r)
        if i not in listed or not str(r.get("text", "")).strip():
            continue
        n = notes[i - 1]
        n.setdefault("original_text", n["text"])
        log.append(f"  ~ #{i} revised ({r.get('reason', 'no reason given')})\n"
                   f"      was: {n['text']}\n      now: {r['text'].strip()}")
        n["text"] = r["text"].strip()
        revised += 1

    for r in reply["retime"]:
        i = note_id(r)
        d = parse_time(r.get("delay"))
        if i not in listed or d is None:
            continue
        d = max(-3.0, min(15.0, d))
        n = notes[i - 1]
        log.append(f"  > #{i} retimed: delay {n.get('delay', 0)} -> {d:g} s ({r.get('reason', 'no reason given')})")
        n["delay"] = d
        retimed += 1

    for r in reply["drop"]:
        i = note_id(r)
        if i in listed and i not in dropped:
            dropped[i] = r.get("reason", "no reason given")
            log.append(f"  - #{i} dropped ({dropped[i]}): {notes[i - 1]['text']}")
            dropped_n += 1
    return added, revised, retimed, dropped_n


# ---------------------------------------------------------------- main entry point
def load_notes(notes_path):
    """The notes file to refine (a bare list of notes is taken as {"notes": [...]}). Exits when it has no notes."""
    spec = json.loads(fileio.read_text(notes_path))
    if not isinstance(spec, dict):
        spec = {"notes": spec}
    if not spec["notes"]:
        sys.exit(f"{notes_path} has no notes to refine. Run with --generate first.")
    return spec


def where_to_start(spec, notes_path, limit, auto):
    """Where this refine starts. A refine that stopped part-way is picked up (if wanted: else the notes before it are
    started again from); one that looked at the frames for only the first part (--limit) carries on after it; the
    stretches whose replies couldn't be read are offered again. Returns None when there's nothing to send, else:
      spec: the notes file to work on (the one from before a stopped refine, when starting again),
      resume_from: the video time to pick up from, or None for the beginning,
      first_backup: the backup from before the refine being picked up, or None,
      old_record: the "refined" record as it was,
      carried: the unreadable stretches not sent again (they stay recorded),
      retry: the unreadable stretches to send again,
      only_again: True when those stretches are all there is to send."""
    stopped = (spec.get("refined") or {}).get("stopped_after")
    resume_from, first_backup = None, None
    done_to = (spec.get("refined") or {}).get("limit")
    if stopped:
        resume_from, first_backup, before = resume_choice(notes_path, stopped, auto)
        if before is not None:
            spec = before
    elif done_to and (limit is None or limit > done_to + 1):
        # The frames were looked at for the first part only (--limit): look at the rest, and keep what it added.
        resume_from = float(done_to)
        print(f"The frames were looked at for the first {timecode.fmt_limit(done_to)} before, so only the rest is "
              f"sent now.")
    # Stretches whose replies couldn't be read last time ("unreadable" in the refined record): offered again.
    old_record = dict(spec.get("refined") or {})
    carried = [u for u in old_record.get("unreadable") or [] if isinstance(u, dict)]
    retry, only_again = [], False
    if carried and not stopped:
        where = ", ".join(f"{hms(float(u.get('from', 0)))} to {hms(float(u.get('to', 0)))}" for u in carried)
        if prompts.ask(f"Claude's reply about the frames from {where} couldn't be read last time, so those "
                       f"stretches weren't looked at. Send just those again?",
                       {"y": "yes, send just those", "n": "no, leave them"}, "y", auto,
                       id="refine.unreadable") == "y":
            retry, carried = carried, []
        if resume_from is None:                  # the rest is finished: those stretches are all there is to do
            if not retry:
                print("Nothing was sent. Those stretches stay recorded; the next run asks again.")
                return None
            only_again = True
    return types.SimpleNamespace(spec=spec, resume_from=resume_from, first_backup=first_backup, old_record=old_record,
                                 carried=carried, retry=retry, only_again=only_again)


def film_setup(cues, spec, srt_path, video, film_language=None, original_srt=None, title=None, audience=None, year=None):
    """What the prompt needs about the film, from the options and else the notes file: (film_language,
    original_srt, title, situation, extra, audience, year). Shared with chat_notes.py's frames step."""
    film_language = film_language or spec.get("film_language")
    if not original_srt and spec.get("original_subtitles"):
        original_srt = workfiles.find_near(srt_path, spec["original_subtitles"], video)
    title = title or re.sub(r"\s*\((?:context notes|behind the scenes)\)\s*$", "",
                            str(spec.get("title") or Path(srt_path).stem))
    situation, extra = gn.subtitle_setup(cues, film_language, original_srt)
    audience = audience or spec.get("audience") or gn.default_audience(film_language, situation)
    year = year or spec.get("year") or gn.resolve_year(None, video, title)
    return film_language, original_srt, title, situation, extra, audience, year


def look_at_video(cues, video, frames, spec, limit, assume_synced):
    """Analyse the video (analyze.py: the sync, the contact sheets, the loud moments) and record the measured offset
    in `spec`. Returns (the analysis, the sync message for the report, whether only on-screen notes can be added)."""
    import analyze
    print("Analysing the video (the slow part, all on this computer)...")
    if limit:
        print(f"  limited to the first {timecode.fmt_limit(limit)}")
    previous = float(spec.get("video_offset", 0) or 0)
    an = analyze.analyze_video(cues, video, frames, fallback_offset=previous, limit=limit)
    if an["offset_measured"] is not None:
        spec["video_offset"] = round(an["offset_measured"], 2)
        sync_msg = (f"sync offset set to {spec['video_offset']:+.2f} s" +
                    (f" (was {previous:+.2f})" if round(previous, 2) != spec["video_offset"] else " (unchanged)"))
    else:
        sync_msg = f"sync offset left at {previous:+.2f} s ({an['sync']['verdict'].rstrip('.')})"
    print("  " + sync_msg)

    visual_only = not (an["offset_measured"] is not None or assume_synced)
    if visual_only:
        print("  ! The subtitles can't be matched to this video's soundtrack, so revisions to your existing notes would be\n"
              "    guesswork. I'll only ADD notes about what's on screen and leave your existing notes alone.\n"
              "    (If you've already run  analyze.py --align  and are using the .aligned.srt, add --assume-synced.)")
    return an, sync_msg, visual_only


def plan_windows(an, start):
    """The stretches of video to send: (every window, the parts left to do, the ones sent again, the part number
    the parts left start at, how many parts there are)."""
    wins = make_windows(an["sheets"], an["duration"])
    if not wins:
        sys.exit("No contact sheets were produced, so there is nothing to look at.")
    resume_from = start.resume_from
    total, first = len(wins), 1
    todo = [] if start.only_again else wins
    again = [w for w in wins if any(w["lo"] < float(u.get("to", 0)) - 0.01 and w["hi"] > float(u.get("from", 0)) + 0.01
                                    for u in start.retry)]
    if again:
        print(f"  Sending again the {len(again)} stretch(es) whose replies couldn't be read last time.")
    if resume_from is not None:
        first = 1 + sum(1 for w in wins if w["hi"] <= resume_from + 0.01)
        todo = wins[first - 1:]
        if todo and todo[0]["lo"] < resume_from - 0.01:
            # Picking up part-way through a part (frames looked at with a shorter --limit before): make the parts
            # from the contact sheets after that point, so frames already looked at aren't sent again.
            todo = make_windows([s for s in an["sheets"] if s[2] > resume_from + 0.01], an["duration"])
            if todo:
                todo[0]["lo"] = resume_from
            total = first - 1 + len(todo)
        print(f"  Picking up at {hms(resume_from)}: part {first} of {total}.")
    return wins, todo, again, first, total


def system_prompt(audience, language, visual_only, film_language, situation, year, facts=None):
    """The frames step's instructions. `facts`: the fact sheet's facts, for the Behind the Scenes track."""
    mode_note = ("IMPORTANT: for this video the subtitles are NOT reliably in step with the picture. Ignore the grey "
                 "subtitle text under frames. ONLY ADD notes with kind \"visual\"; leave the revise, retime and drop "
                 "lists empty.\n\n") if visual_only else ""
    if facts is not None:
        import research
        return BTS_SYSTEM.format(mode_note=mode_note, audience=audience, language=language,
                                 facts="\n".join(research.fact_lines(facts)), spoilers=gn.BTS_SPOILERS)
    return SYSTEM.format(audience=audience, language=language, maxnew=MAX_NEW_PER_WINDOW, mode_note=mode_note,
                         foreign_note=foreign_note(film_language, situation), era_section=gn.era_section(year))


def keep_backups(notes_path, ass_path, video):
    """Before anything changes: the notes as they are (beside them), and the .ass (in the video's working folder).
    Returns the notes' backup."""
    backup = unique_backup(notes_path)
    shutil.copy2(notes_path, backup)
    print(f"Kept a backup of your notes: {backup.name}")
    if ass_path and Path(ass_path).exists():
        ass_backup = unique_backup(workfiles.place(video) / Path(ass_path).name)
        workfiles.make_dirs(ass_backup.parent)
        shutil.copy2(ass_path, ass_backup)
        print(f"Kept the old subtitles: {ass_backup.name}")
    return backup


def sheet_content(win, text):
    """One request's content: each contact sheet (a line saying when its frames are from, then the image), then the
    text. The images are file paths here: claude_api attaches them for the API, and on the plan route Claude Code
    opens them itself."""
    content = []
    for path, t0, t1 in win["sheets"]:
        content.append({"type": "text", "text": f"Contact sheet: frames from {hms(t0)} to {hms(t1)}"})
        content.append({"type": "image", "path": str(path)})
    content.append({"type": "text", "text": text})
    return content


class Refining:
    """A refine in progress: the notes as changed so far and the part they reach. The notes file is saved after
    every part (with where it got to), so a run that ends without warning can pick up after the last part that
    finished. Used by sending.send_parts (prepare, apply, keep)."""

    def __init__(self, spec, notes_path, backup, start, model, sheets, limit, sync_msg, cues, an, times, wins, total,
                 first, again, title, visual_only, extra):
        self.spec, self.notes, self.notes_path, self.backup = spec, spec["notes"], notes_path, backup
        self.start, self.model, self.sheets, self.limit, self.sync_msg = start, model, sheets, limit, sync_msg
        self.cues, self.offset, self.moments = cues, an["offset"], an["moments"]
        self.wins, self.total, self.title, self.visual_only, self.extra = wins, total, title, visual_only, extra
        self.times = times                       # when each note appears: worked out again after every part
        self.tokens = sending.Tokens()
        self.log, self.dropped, self.problems = [], {}, []
        self.added = self.revised = self.retimed = 0
        self.unread = []                         # stretches whose replies couldn't be read in this run
        self.pending = [{"from": round(w["lo"], 3), "to": round(w["hi"], 3)} for w in again]   # to send again, not yet sent
        self.completed, self.done_until = first - 1, 0.0
        self.listed = None                       # the notes the request being sent lists (window_text), for apply
        self.facts = None                        # the Behind the Scenes track: the fact sheet's facts

    def missing(self):
        return self.start.carried + self.unread + self.pending

    def prepare(self, job):
        number, win, again = job
        text, self.listed = window_text(win, self.cues, self.offset, self.moments, self.notes, self.times, self.title,
                                        number, len(self.wins) if again else self.total, self.visual_only, self.extra,
                                        self.dropped)
        if self.facts is not None:
            text = text.replace("\n\nReply with the JSON object only.", self.unplaced() + "\n\nReply with the JSON object only.")
        label = f"  part {number}/{len(self.wins)} again: " if again else f"  part {number}/{self.total}: "
        return label + f"{hms(win['lo'])}-{hms(win['hi'])} ...", sheet_content(win, text)

    def unplaced(self):
        """The facts no note tells yet, for the Behind the Scenes track's request."""
        kept = [n for i, n in enumerate(self.notes, 1) if i not in self.dropped]
        used = set(gn.facts_used(kept))
        left = [f["id"] for f in self.facts if f.get("id") not in used]
        return ("\n\nFacts not placed yet (add a note for any whose moment is in these frames): "
                + (", ".join(f"#{i}" for i in left) if left else "(none: every fact has a note)"))

    def apply(self, job, reply):
        number, win, again = job
        reply_text = "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")
        parsed = parse_reply(reply_text)
        if not any(parsed.values()) and reply_text.strip() not in ("{}", ""):
            bad = failed_reply_path(self.notes_path, number)
            bad.write_text(reply_text, encoding="utf-8")
            self.problems.append(f"part {number}: couldn't read the reply; saved it to {bad.name}")
            self.unread.append({"from": round(win["lo"], 3), "to": round(win["hi"], 3), "reply": bad.name})
        if reply.get("stop_reason") == "max_tokens":
            self.problems.append(f"part {number}: reply was cut off, so some changes in this part may be missing")
        added, revised, retimed, dropped_n = apply_reply(
            parsed, win, self.cues, self.offset, self.notes, self.times, self.listed, self.log, self.dropped,
            self.visual_only,
            fact_ids=None if self.facts is None else {f.get("id"): bool(f.get("spoiler")) for f in self.facts})
        self.added += added
        self.revised += revised
        self.retimed += retimed
        print(f"{added} added, {revised} revised, {retimed} retimed, {dropped_n} dropped")
        self.times = note_times(self.cues, self.notes, self.offset)     # new notes need times too, for later windows
        if again:
            self.pending.pop(0)                  # sent again in the order they're listed
            self.checkpoint()
            return
        self.completed, self.done_until = number, win["hi"]
        if number < self.total:
            self.checkpoint()

    def stopped_record(self):
        last = max(self.start.resume_from or 0.0, self.done_until)
        return {"time": round(last, 3), "part": self.completed, "parts": self.total,
                "backup": self.start.first_backup or self.backup.name}

    def checkpoint(self):
        """After every part, so a run that ends without warning (the window closed, the computer lost power) can
        pick up after the last part that finished: the notes file says where, as keep() does."""
        snapshot = {**self.spec, "notes": [n for i, n in enumerate(self.notes, 1) if i not in self.dropped]}
        if self.start.only_again:
            snapshot["refined"] = {k: v for k, v in self.start.old_record.items()
                                   if k not in ("stopped_after", "unreadable")}
        else:
            snapshot["refined"] = {"model": self.model, "date": datetime.date.today().isoformat(),
                                   "contact_sheets": self.sheets, **({"limit": round(self.limit, 1)} if self.limit else {}),
                                   "stopped_after": self.stopped_record()}
        if self.missing():
            snapshot["refined"]["unreadable"] = self.missing()
        fileio.write_text_safely(self.notes_path, json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n")

    def keep(self):
        """The run stopped early: save the changes so far, and where to pick up."""
        start, backup = self.start, self.backup
        print()
        _save(self.spec, self.notes, self.dropped, self.notes_path, self.log, backup, model=self.model,
              usage=(self.tokens.input, self.tokens.output), sheets=self.sheets,
              sync_msg=f"STOPPED EARLY after part {self.completed} of {self.total}; {self.sync_msg}", limit=self.limit,
              stopped=None if start.only_again else self.stopped_record(),
              append=start.resume_from is not None or start.only_again, unreadable=self.missing(),
              record=start.old_record if start.only_again else None)
        if start.only_again:
            print(f"  Stopped. The changes so far were saved to the notes file (original: {backup.name}); the "
                  f"stretches not sent yet stay recorded, and the next run asks again.", flush=True)
            return
        print(f"  Stopped after part {self.completed} of {self.total}. The changes so far were saved to the notes file "
              f"(original: {backup.name}). The next refine offers to pick up from here.", flush=True)


def refine(srt_path, notes_path, video, model=claude_api.DEFAULT_MODEL, frames="keyframes", audience=None, title=None,
           language="English", assume_yes=False, key_file=None, api_url=claude_api.API_URL, ass_path=None,
           assume_synced=False, film_language=None, original_srt=None, limit=None, effort=None,
           max_tokens=REFINE_MAX_TOKENS, year=None, estimate_only=False, route="api", fallback_usd=0.0, facts=None):
    """Refine the notes using the video. With estimate_only, stop after the size and cost estimate: no API key
    is needed and nothing is sent; the notes and .ass are untouched (the video analysis is cached as usual).
    `route` and `fallback_usd`: as for generate_notes.generate() (sending.Sender). On the plan, Claude Code opens
    the contact sheets itself with its Read tool.

    The steps: where to start (where_to_start), the video (look_at_video, plan_windows), the estimate and the
    question, then the stretches one at a time (sending.send_parts with a Refining), and the notes and report
    (_save).

    `facts`: the fact sheet (research.py), for the Behind the Scenes track: the frames are used to place the facts
    whose moment has no dialogue, and to check the notes against the picture; nothing outside the sheet is added."""
    sheet = None
    if facts:
        import research
        sheet = research.load_sheet(facts)
    check_same_episode(video, srt_path, notes_path)
    cues = subtitles.parse_srt(srt_path)
    if not cues:
        sys.exit(f"No subtitle cues found in {srt_path}")
    notes_path = Path(notes_path)
    start = where_to_start(load_notes(notes_path), notes_path, limit, assume_yes or estimate_only)
    if start is None:
        return None
    spec = start.spec
    notes = spec["notes"]
    sender = sending.Sender("refine", model, route=route, fallback_usd=fallback_usd, effort=effort,
                            max_tokens=max_tokens, timeout=600, key_file=key_file, api_url=api_url,
                            assume_yes=assume_yes, workdir=notes_path.resolve().parent)
    sender.ready(estimate_only)                  # fail early if there is no usable key (or say Claude Code can't be used)
    film_language, original_srt, title, situation, extra, audience, year = film_setup(
        cues, spec, srt_path, video, film_language, original_srt, title, audience, year)

    an, sync_msg, visual_only = look_at_video(cues, video, frames, spec, limit, assume_synced)
    offset = an["offset"]
    wins, todo, again, first, total = plan_windows(an, start)
    if start.resume_from is not None:
        sync_msg = f"picked up at {hms(start.resume_from)} (part {first} of {total}); {sync_msg}"
    if not todo and not again:
        if not estimate_only:
            _save(spec, notes, {}, notes_path, ["(nothing was left to refine)"],
                  notes_path.with_name(start.first_backup or notes_path.name), sync_msg=sync_msg, model=model,
                  limit=limit, append=True)
        print("Nothing was left to refine" + ("." if estimate_only else "; marked as finished."))
        return None
    sys_prompt = system_prompt(audience, language, visual_only, film_language, situation, year,
                               facts=sheet["facts"] if sheet else None)
    times = note_times(cues, notes, offset)
    sending_wins = again + todo
    est_in = sum(image_tokens(p) for w in sending_wins for p, _, _ in w["sheets"])
    est_in += sum((len(sys_prompt) + len(window_text(w, cues, offset, an["moments"], notes, times, title, 1, 1,
                                                     visual_only, extra)[0])) // 3.5 for w in sending_wins)
    est_out = len(sending_wins) * 500
    est_in = int(est_in)
    c = claude_api.cost(model, est_in, est_out)
    n_img = sum(len(w["sheets"]) for w in sending_wins)
    print(("Mode: full (subtitles are in sync with the video)." if not visual_only else
           "Mode: on-screen notes only (subtitles not in sync).") + f" Offset used: {offset:+.2f} s.")
    print(f"Plan: {len(sending_wins)} request(s) to {model}, {n_img} contact-sheet images (video frames) plus the "
          f"dialogue and your {len(notes)} notes; about {est_in:,} tokens in and {est_out:,} out"
          + sending.cost_words(c, sender.on_plan))
    per_request = sending.estimate("refine", c, limit, on_plan=sender.on_plan, model=model,
                                   mode="visual-only" if visual_only else "full", offset=round(offset, 2),
                                   requests=len(sending_wins), images=n_img, notes=len(notes), input_tokens=est_in,
                                   output_tokens=est_out)
    sender.per_request_usd = per_request
    if estimate_only:
        print("Estimate only: nothing was sent. (The video analysis is saved, so the real run is quicker.)")
        return None
    sender.confirm(len(sending_wins), "Send the video frames and subtitle text to the Claude API now?", "refine.send",
                   unattended="Not an interactive terminal, so add --yes to confirm sending the frames and subtitles "
                              "to the API.",
                   cancelled="Cancelled; nothing was sent. (The video analysis is saved, so a rerun is quicker.)",
                   plan_question="Send the video frames and subtitle text to Claude now (on your Claude plan, through "
                                 "Claude Code)?")

    backup = keep_backups(notes_path, ass_path, video)
    usage.begin(film=usage.film_name(notes_path), step="refine", per_request=None if sender.on_plan else per_request)
    sender.system = sys_prompt
    sender.folders = sorted({str(Path(p).resolve().parent) for w in wins for p, _, _ in w["sheets"]})
    run = Refining(spec, notes_path, backup, start, model, n_img, limit, sync_msg, cues, an, times, wins, total, first,
                   again, title, visual_only, extra)
    run.facts = sheet["facts"] if sheet else None
    jobs = ([(wins.index(w) + 1, w, True) for w in again]          # (part number, the window, whether it's sent again)
            + [(k, w, False) for k, w in enumerate(todo, first)])
    sending.send_parts(run, jobs, sender, "refine", first - 1 if todo else 0, assume_yes)

    tin, tout = run.tokens.input, run.tokens.output
    report = _save(spec, notes, run.dropped, notes_path, run.log, backup, sync_msg=sync_msg, model=model,
                   usage=(tin, tout), problems=run.problems, sheets=n_img, limit=limit,
                   append=start.resume_from is not None or start.only_again, unreadable=start.carried + run.unread,
                   record=start.old_record if start.only_again else None)
    print(f"Refined {notes_path.name}: {run.added} added, {run.revised} revised, {run.retimed} retimed, "
          f"{len(run.dropped)} dropped; {sync_msg}.")
    print(sending.used_line(sender, model, tin, tout))
    usage.finish()
    print(f"Report of every change: {report}")
    for p in run.problems:
        print("  ! " + p)


def _save(spec, notes, dropped, notes_path, log, backup, sync_msg=None, model=None, usage=None,
          problems=(), sheets=0, limit=None, stopped=None, append=False, unreadable=(), record=None):
    """Write the refined notes and the report. `stopped` ({time, part, parts, backup}) marks a refine that didn't
    finish, so the next one can pick up there; `append` adds to the report instead of replacing it. `unreadable`:
    stretches ({from, to, reply}) whose replies couldn't be read, offered again next time. `record`: the refined
    record to keep (when only those stretches were sent again)."""
    spec["notes"] = [n for i, n in enumerate(notes, 1) if i not in dropped]
    if record is not None:
        spec["refined"] = {k: v for k, v in record.items() if k not in ("stopped_after", "unreadable")}
    else:
        spec["refined"] = {"model": model, "date": datetime.date.today().isoformat(), "contact_sheets": sheets}
        if limit:
            spec["refined"]["limit"] = round(limit, 1)
        if stopped:
            spec["refined"]["stopped_after"] = stopped
    if unreadable:
        spec["refined"]["unreadable"] = list(unreadable)
    fileio.write_text_safely(notes_path, json.dumps(spec, indent=1, ensure_ascii=False) + "\n")
    report = notes_path.with_name(notes_path.stem + ".refine-report.txt")
    with open(report, "a" if append else "w", encoding="utf-8") as f:
        f.write(("\n" if append else "") + f"Refinement of {notes_path.name} on {datetime.date.today().isoformat()} ({model})\n"
                f"Original saved as {backup.name}\n{sync_msg or ''}\n")
        if usage:
            f.write(f"Tokens: {usage[0]:,} in, {usage[1]:,} out\n")
        f.write("\n" + "\n".join(log) + "\n")
        for p in problems:
            f.write(f"! {p}\n")
    return report
