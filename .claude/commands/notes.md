---
description: Write a film's dialogue notes with Claude Code (your subscription, no API credits), build the .ass and check it - /notes "<video or folder>" [--film-language de --original-subs <file>] [--limit 30:00]
argument-hint: "<video or folder>" [--film-language LANG] [--original-subs SRT] [--title "..."] [--limit TIME]
disable-model-invocation: true
---

You coordinate writing context notes for one film, or every video in a folder, on the user's subscription. The arguments
are: $ARGUMENTS

Read `CLAUDE.md` first; its rules bind you. Keep your messages short.
On Windows, run every `python3` below as `python` (`python3` there is the Microsoft Store stub).

**A folder.** If the argument is a folder, list its videos with
`python3 context_notes.py "<folder>" --recursive --status`, which includes subfolders.
- Skip every video that already has a `<stem>.notes.ass` beside it.
- Tell the user which ones are to do, and roughly 2 Opus runs per 25-minute episode.
- Then do steps 1 to 6 for each one, one video at a time and in order. Ask questions as they come up.
- Leave out step 7 per video. At the end, offer the frame pass once for the whole folder with
  `python3 context_notes.py "<folder>" --recursive`, which asks before each video (or `/refine` per video).
- If their usage limit stops the run, rerun `/notes` on the same folder. Finished videos are skipped, and finished
  parts are kept.
- Finish with one line per video, then the next step.

0. **Find the release year.** Run `python3 chat_notes.py year "<video>" [--title "..."]` (the title only if the user gave one).
   - If it prints `year: 1981 (from ...)`, use it. Say the year and where it came from, in one line.
   - If it prints `year: none`, ask the user with AskUserQuestion: "No release year is in the file, its folder or the title.
     Look it up online?" Options: "Yes, look it up (Recommended)" (first, so it is the default) and "No, skip it".
   - On yes, use WebSearch for the film's title and "release year". Take the year of the original release, not a remake
     or a re-release. Tell the user the year you found and the source. Then pass `--year <year>` to every later step.
   - On no, carry on without `--year`. The old-film rule stays off.
   - Pass the same `--year` to every later `chat_notes.py` step (`prepare` and `collect`).

1. **Work out the files.** The video comes from the arguments. Find the subtitles the notes will be placed on with
   `python3 context_notes.py "<video>" --status`. For a film not in English watched with English subtitles, also
   pass the original-language file with `--original-subs` and `--film-language`. If there are no subtitles, delegate
   to the **subtitle-prep** agent first. If anything is unclear, ask the user with AskUserQuestion.
2. **Check sync before writing.** Delegate to **subtitle-prep** (sync only, there are no notes yet). If the timing
   drifts, ask the user whether to re-time first (`analyze.py --align`, slow and local).
3. **Prepare.** Run `python3 chat_notes.py prepare "<video>" "<srt>" [options]`. It writes `<stem>.chat-upload.txt`
   where the video's working files go and prints the path: `context-notes-files/<video file name>/` beside the video, or
   beside the video itself for a film an earlier version started. Note the number of parts N. Replies go in
   `"<that folder>/<stem> chat-replies/"`.
4. **Write.**
   - Tell the user N, and that each part is one Opus agent run on their plan's usage.
   - Run `python3 usage.py --parts-estimate N` and give the user its lines: how much of a session the N parts should
     take, from the parts measured before.
   - **Before each part (or pair of parts)** run `python3 usage.py --session --stop-at 90`, and put its first line in
     your update so they can see how much of the session is left.
     - Exit code 0: carry on. (With no reading it also exits 0: say so once and carry on.)
     - Exit code 3: the session is 90% or more used. **Do not start the next part.** Tell the user the line (it says when
       the session resets), that the finished parts are kept, and that they can rerun `/notes` with the same arguments
       after the reset. Then stop.
   - To measure what a part costs: run `python3 usage.py --note-parts start` just before the part (or pair), and
     `python3 usage.py --note-parts end --count K --film "<video file name>"` as soon as it finishes (K is how many
     parts ran together). Say its line in a few words. These let the next film's estimate be better.
   - Run the **note-writer** agent once per part. Do parts in order, two at a time at most (K and K+1 together),
     so each part sees what earlier parts covered.
   - If their usage limit stops the run, the finished part files stay. Rerun `/notes` with the same arguments and skip
     the parts already in the folder.
5. **Collect.** Run `python3 chat_notes.py collect "<video>" "<srt>" "<replies folder>" [same options] --model-label "Opus in Claude Code"`.
   If a notes file already exists, ask the user before adding `--force`.
6. **Build and check.**
   - Run `python3 make_ass.py "<srt>" "<notes>" --video "<video>" --timing-report`.
   - Delegate to **subtitle-prep** for the alignment check.
   - If stretches are out, ask the user whether to run `align_check.py ... --fix` and rebuild from the `.aligned.srt`.
7. **Offer the frame pass.** Two ways, both on their plan unless they chose API credits in Settings:
   - `/refine "<video>"`: here, one stretch at a time with the frame-reviewer agent (they can watch each part).
   - `python3 context_notes.py "<video>"`: in the background through Claude Code; it skips writing the notes
     because they exist. On the API route it shows a cost estimate first: run it only if the user says yes.

Finish with 3 to 5 lines: notes written, repeats left out, timing, alignment, next step.
