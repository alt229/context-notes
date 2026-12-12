# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [Semantic Versioning](https://semver.org/)
(while pre-1.0, minor versions may change the notes format or command line).

## [0.2.0] - 2026-12-11

### Added
- **The 5-hour stop can be changed** (2026-12-11). It was fixed at 90% of the plan's 5-hour session; now it's
  `--session-stop-at PERCENT` (default 90; 100 leaves it to the plan's own limit) and a setting. In Settings, Claude,
  and in the run options, the plan's limits are two boxes: "The 5-hour session" (Stop at, and "Then wait for it to
  reset") above "The week" (Stop at; never waited out). Before, the weekly figure sat above the 5-hour checkbox and
  read as if they went together.
- **Settings has one Save** (2026-12-11), at the foot of the dialog, for the Claude section and the defaults together.
  Before, each section had its own Save, and saving one quietly undid changes not yet saved in the other (a ticked
  "Work on several videos at once" went back to off). Changes now stay until saved; closing Settings with unsaved
  changes asks first. The API key, credit, OpenSubtitles and TMDB keep their own buttons.
- **Several videos at once** (2026-12-01), for runs that ask nothing: the app's queue, and `context_notes.py` on a
  folder with `--yes`. Settings, Claude: "Work on several videos at once" (off; 3 when turned on, 10 at most), or
  `--at-once N`. Each video is a run of its own, so the parts of one video still go in order and each video picks up
  as before; every line says whose it is (`[2] ...`). It uses the plan or API credits that many times as fast, and
  the stops at a limit are less exact (requests already sent still finish), which the setting and the run both say.
  Once the plan can't go on, no more videos are started. Only a browser on the app's own computer can change the
  setting. Tested with the stand-in Claude Code on synthetic clips, not yet on a real run.

### Security
- **The app from another device** (2026-11-30, found in a review before the first public announcement). With
  `--hosted` or `--public`, a device holding the page's key could save "Where Claude Code is" in Settings, and the app
  then ran that program: it could run anything on the computer. Now another device may change only how notes look
  and a few harmless defaults (`app.REMOTE_SETTINGS`); the route, API fallback, where Claude Code is, the credit
  balance and Reset are for a browser on the app's own computer. A request that arrives through a proxy on the same
  computer no longer counts as "this computer", and with `--public` nothing does. The default (127.0.0.1 only) was
  not affected.
- **Windows: programs in a film's folder are no longer run.** Steps run in the video's folder, where Windows looks
  for `ffmpeg`, `ffprobe` and `claude` first; a file of that name shipped with a download would have been started.
  `prompts.py` now switches that search off (`NoDefaultCurrentDirectoryInExePath`). Not yet run on Windows.
- Claude Code's limiting flags now come before the system prompt on its command line, so a `.cmd` shim can't lose
  them.

### Fixed
- **The tests no longer hang on macOS and Windows** (2026-12-11). ffmpeg 9's AAC encoder spins for ever on one of
  the tones the tests make for their clips (a 1 kHz burst from 4.6 s), so `tests/test_resync.py` waited until the
  CI run was stopped. The test clips now use the encoder's "fast" coder (`conftest.AAC`). The app never encodes
  AAC, so films weren't affected.
- **Library cleanup (`cleanup.py`)**: a folder holding several films is no longer renamed after one of them
  (`--only`, `--skip`, or films left to decide); a subtitle goes with the video whose name fits it best
  (`Blade.Runner.2049.srt` no longer follows `Blade.Runner.mkv`); `--undo` works from any folder and after a run cut
  off mid-write; titles that start with dots no longer make hidden folders; a finished `.mkv.part` episode keeps
  `.mkv`.
- **Embedding (`embed.py`)**: a different copy of a film put under the same name is kept as `.original2.mkv`, not
  deleted; Ctrl-C or Cancel between the two renames puts the film back, and if it can't, says where it is.
- **Frames** from a video with `%` in its name or folder; a soundtrack read that stops early (a share dropping) is
  no longer cached as the whole film; relative file names with a colon; contact-sheet fonts on Fedora, Arch and
  openSUSE.
- **The build (`make_ass.py`)**: a backslash in note text (`C:\new`) is text, not a line break; hand-edited notes
  with a mistake get a message naming the note, and `"at": "00:01:23"` is accepted; `--force` keeps earlier backups;
  without `--video`, someone else's `.ass` of the same name is no longer replaced.
- **VLC extension**: in a season folder, an episode without notes no longer shows another episode's.
- **The app**: Cancel while the queue waits behind a run; a run stuck on a dead share is stopped for good after
  30 s; closing the Terminal window stops the run; slow listings answer with a message instead of dropping the
  connection; a damaged `queue.json` or key file no longer stops the app from starting; no "install developer tools"
  pop-up on a Mac without git.
- **Setting up**: Ubuntu/Debian needs `python3.14-venv` (the hint says so), and a failed first try no longer leaves a
  `.venv` that blocks the next; prices for `claude-fable-5-2` and `claude-haiku-5-5`, so those runs get an estimate
  and the credit guard; a dialogue part may take 20 minutes on the plan (was 10); a request too long for the command
  line stops with a message instead of moving to API credits.
- **Tests on Windows**: a path written with `/` in one test; the workflow now stops a stuck run after 30 minutes and
  says which test it was.

### Changed
- `SECURITY.md` describes the app, where keys are kept and what is sent when. The owner's own session notes moved
  out of the repository.
- **`scripts/catch-up.bat`** (was a one-off file for a tester, then `update-context-notes.bat`) brings any Windows
  copy up to date from wherever the file is put: it finds the folder, updates, makes the shortcuts and starts the
  app. It also moves a copy from before the project was re-published on to the new version, when no file of the app
  was edited there.
- The published repository's history starts again from one commit. An older copy's "Update Context Notes" stops
  once with "Not possible to fast-forward": run `scripts/catch-up.bat`, or in the folder
  `git fetch origin && git reset --hard origin/master`.
- **The Windows scripts moved to `scripts/`** (2026-12-11): `install.ps1`, `update.bat`, `make-shortcut.bat`,
  `long-paths.ps1` and `catch-up.bat`. `context-notes.bat`, which starts the app, stays at the top. The installer's
  address is now `.../master/scripts/install.ps1`. Desktop shortcuts made before the move keep working: the first
  update still ends by starting the app, and `context-notes.bat` then makes the shortcuts again, once, when "Update
  Context Notes" points at the old place.
- **pytest and ruff moved to `requirements-dev.txt`** (2026-12-11), so the app's own setup no longer installs them.
  `python3 make_venv.py --dev` installs them too.
- README: the Quick start comes right after "How it works", with macOS and Linux, and Windows, each on its own; the
  file tables moved to "Project layout", near the end.
- A release is tagged `v<version>` on GitHub, with its notes from this file, once its heading here has a date.
- `LICENSE`: the copyright holder is Great Scott Consulting Services.
- **The working-files folder is now `context-notes-files`** (was `context-notes`, 2026-12-01). The old name read as
  if the notes were in it, and it also holds kept originals and removed clutter. A library made with an earlier
  version keeps working as it is: every script still uses a folder under the old name where it finds one. Tidy
  (`tidy.py`, and Tidy in the app) lists those folders and asks once whether to rename them (`tidy.rename`); `--status`
  and the app point them out. A folder called `context-notes` that Context Notes didn't make is never touched. New
  for a GUI: the `tidy-rename` event and `renamed` in `tidy-done`.

### Added
- **The app says which version it is** (2026-11-29: so a friend can say which one they're on): beside the name,
  in the browser tab, in Settings, in the app's window and with `app.py --version`. `appversion.py`: the release
  (`VERSION`, matching this file's newest heading) plus a build taken from the last commit's time (UTC), the same in
  the published repo, so there's nothing to bump. Tests: `tests/test_version.py`.
- **A queue in the app** (2026-11-29: batch runs for a weekend away; version 1). "Add to queue" beside Write the
  notes, and a Queue list with Start, Pause after this one, Remove, Try again and Clear finished. `jobqueue.py` keeps
  it in `~/.config/context-notes/queue.json` (output in `queue-logs/`), runs one item at a time, and keeps a Mac awake
  with `caffeinate`. Items run with the new `context_notes.py --queued`: plan only, no questions, the 5-hour session
  waited out, "Yes to all questions" ignored, drifting or unmeasurable sync held (`video-result` `held`), the timing
  check report-only (`review` event). When the plan can't go on, the queue pauses (`plan-stop`). It never starts by
  itself, including after a restart. `--redo`, `--research-again` and `--resync` can't be queued. Not built: retries,
  waiting for a network share, reordering, a usage estimate for the whole queue, keeping Windows awake,
  notifications. Tests: `tests/test_queue.py`.
- **`context_notes.py --resync`** (2026-11-09): for a video swapped for another copy of the same film (a 1080p
  one, say). With faster-whisper installed it re-times the subtitles the notes were placed on to the new copy with
  speech recognition (`analyze.py --align`; `resync.align`, `retime_for_resync`), moves each on-screen note
  (`at_video`, and the refine record's stretches) as the lines around it moved (`line_shift`), keeps the notes file
  and the subtitles as `.bak` (the re-timed file takes a working copy's name; an original stays untouched and the
  notes move to `.aligned.srt`), and rebuilds the `.ass`. A different cut is just more stretches (Father Ted's 1080p
  S01E01 has 7.7 s more in the middle; the Christmas special four cuts adding up to 22 s), and it refuses when
  re-timing can't place every line (the notes are anchored to them). Without faster-whisper, the sound-only sync
  check measures a constant shift instead (`resync.move`, `video_offset`) and a different cut is reported with what
  to install: under a laugh track that check is about ±1 s, and it called the special a constant +1.58 s. Cached
  transcripts of the old copy are removed before anything measures (or `--align` would align to them). Nothing is
  sent to Claude. When only the file type changed, it offers to rename the video's `context-notes` folder
  (`resync.folder`). Tests: `tests/test_resync.py` (`CONTEXT_NOTES_WHISPER=0` takes the sound-only path).
- **A warning for videos below 1080p** (2026-11-09: a TV's Plex app showed a 720x400 episode's notes soft). Plex
  burns subtitles in at the video's own size, so `--status`, a run and the app's film list say when a video is
  smaller than 1920x1080 both ways (`analyze.picture_size`, `below_full_hd`; `status` event fields `size`,
  `low_res`). Within a tenth of 1080p counts as 1080p (a 1394x1076 crop of a 4:3 WEB-DL). README: "Plex and TV apps".
- **Keeping to the plan's limits** (2026-11-04). `--week-stop-at PERCENT` (default 90) stops starting
  requests once the plan's weekly limit is that full, so a long run can't leave Claude unusable until the week
  resets; a folder run then ends instead of doing each remaining video's local work. `--wait-for-reset` waits out a
  full 5-hour session (90%, or the plan's own session limit) and carries on, instead of stopping; never the week.
  `context_notes.py --pace MINUTES` starts each video that needs Claude at least that long after the last one
  started. All three are in Settings (Claude) and the run options, passed to every step (`cli_common`), and the
  waits send a `waiting` event the page shows. Tests: `tests/test_plan_limits.py`.
- **Library cleanup, the listing: `cleanup.py`.** For a films or TV folder it lists the standard name for every
  video (`Life of Brian (1979) {tmdb-583}/Life of Brian (1979) {tmdb-583}.mkv`, `Doctor Who (2005) {tmdb-57243}/
  Season 05/Doctor Who (2005) - s05e03 - Victory of the Daleks.mkv`), the files that go with it (subtitles, notes,
  its context-notes folder), what to decide by hand (no film or several on TMDB, duplicates, episodes in a films
  folder, disc folders, a name that's taken) and the clutter. Names are read with guessit and checked with TMDB,
  titles in this computer's language (`--language`). After a yes (`cleanup.go`, or `--yes`) it renames: a folder
  holding one film or show is renamed whole, then each video and its files, its context-notes folder (the notes
  file's subtitle names follow, its date kept so nothing needs a rebuild), then the clutter into
  `context-notes/removed/`, and folders left empty go. Every change is logged as it happens
  (`~/.config/context-notes/cleanup/`); `--undo LOG` puts it all back. `--only TEXT` for a few films,
  `--set-title TMDB_ID TITLE` for your own title, `--dry-run` to only list. Videos changed in the last 2 minutes
  (still copying?) are left for later.
  It also puts right what a hand tidy leaves: a film named only by its folder (`Total Recall (1990)/Total Recall
  KLAXXON.avi`), a finished download that kept its `.part` name (an `.mkv` whose size matches its own header; an
  unfinished one goes on the decide-by-hand list), subtitle and notes files in a one-film folder named for no
  video (`Predator[Eng][Subs].srt` -> `.en.srt`, from its text), a notes folder under an older name of the video
  (every old name its notes files mention is renamed), and clutter in its subfolders (`Other/`, `Logs/`).
  For episodes, a title in the name is checked against TMDB's title for that number: a series numbered straight
  through (`Father Ted/Season 2/11. A Song for Europe.mp4`) gets TMDB's number for that title (s02e05); a title
  that doesn't match, or an episode TMDB doesn't have, goes on the decide-by-hand list rather than being renamed.
  Locked files (Finder's Locked box) go on that list too, and `--skip TEXT` leaves out whatever has TEXT in its
  path (a show waiting for a decision).
- **TMDB key: `tmdb.py`.** `python3 tmdb.py --set-key` asks for your TMDB (themoviedb.org) key, hidden, saves it in
  `~/.config/context-notes/tmdb.json` (readable only by you) and tests it; `--test` checks it again. Either TMDB's
  "API Key" or its "API Read Access Token" works. The app's Settings has a TMDB section to do the same (from the
  computer running the app only). For the library cleanup that's coming: titles in your language, episode titles.
- **guessit** in `requirements.txt` (with rebulk, babelfish, python-dateutil and tzdata; all pure Python), for reading
  film and episode names in the library cleanup. Run `python3 make_venv.py` (or `pip install -r requirements.txt`).
- **Which film the notes are for: `film_ids.py`.** It finds each film's or episode's IMDb and TMDB ids, from the file
  and folder names (`{imdb-tt0079470}`, `[tmdbid-583]`), an `.nfo` beside it, the video's tags, or OpenSubtitles.com
  (by the file's fingerprint first, then an IMDb id, then the title; searching uses no downloads), and writes them
  into the notes file (`ids`) and the `.ass` header (`; Film: imdb tt0079470, tmdb movie/583`), keeping a `.bak` of
  each. `--dry-run`, `--offline`, `--again`, `--imdb`/`--tmdb` for one film. When a title search isn't sure it asks
  which film (`ids.which`); `--yes` skips those. Builds keep the line, and `embed.py`'s check leaves it out, so films
  with their notes inside them stay current. The first step of the [roadmap](ROADMAP.md).
- **Windows: install from nothing with one line.** `install.ps1` (`irm .../install.ps1 | iex` in PowerShell) installs
  what's missing with winget (Git, the pinned Python, ffmpeg; VLC and Claude Code after a yes), downloads Context Notes
  to `%USERPROFILE%\context-notes` (or updates it), makes the desktop shortcuts and starts the app.
- **Beta.** Context Notes has graduated from alpha: new notes open with "Beta context notes written by Claude ...",
  and a film already done shows "Beta" (from "Alpha" or "Pre-alpha") the next time its `.ass` is rebuilt; its notes
  file is left as it is, and nothing is rebuilt just for this. The README and the VLC extension say beta too.
- **Windows: one double-click to update, set up and start.** `context-notes.bat` checks the `.venv` before every start
  (`make_venv.py --ready`: the pinned Python, numpy and Pillow) and sets it up when it's missing, on another Python or
  damaged, offering to install Python 3.14 with winget. New `update.bat` runs `git pull`, installs what the new
  version needs, and starts the app. `make-shortcut.bat` now puts both on the desktop ("Context Notes" and "Update
  Context Notes"). `make_venv.py` reinstalls numpy and Pillow when they're damaged (pip would call them installed),
  and finds Python installed by python.org's install manager too.
- `make_venv.py` and `.python-version`: one setup step that makes `.venv` with Python 3.14 and installs
  `requirements.txt`. Python 3.15 is out, but speech recognition can't be installed on it yet (onnxruntime, which
  faster-whisper needs, has no 3.15 build), and when one package fails pip installs none of them. It finds 3.14 itself
  (`py -3.14` on Windows, `python3.14` elsewhere), says how to install it if it's missing, keeps a `.venv` made with
  another version as `.venv-<version>`, and installs speech recognition as a step of its own, so a computer it has no
  build for still gets the rest. The app's window, `context_notes.py` and Settings say when a newer Python started
  them, and how to fix it.
- **A check for damaged subtitles, on by default** (new `subcheck.py`). It finds mangled characters (UTF-8 read as
  Latin-1 or Windows-1252: "Î½", "Ã©", "â€™"), Greek or Cyrillic look-alike letters in Latin words, subtitles
  mislabeled or corrupted (labeled one language, written in another), and, for English, text-recognition mistakes
  ("l" for "I", words split by stray spaces). Every run checks the subtitles it's about to use, and when they're
  damaged uses a clean file beside the video or fetches one from OpenSubtitles.com, once per film (Settings: "Check
  subtitles for damage" and "Get a clean copy when they're damaged", both on; `--no-subs-check`,
  `--no-replace-bad-subs`). Tidy lists the damaged `.srt` files beside the videos (`--inside` checks the tracks inside
  them too, slowly; `--no-check-subs`), in Terminal and in the app's Tidy dialog. Nothing is changed or deleted. Found
  on Doctor Who S05E08's built-in track, where every "v" showed as "Î½".
- **Behind the Scenes**, a second track of notes for a film you know, like a special-edition DVD's trivia track:
  stunts and injuries, takes that were kept, cameos, casting, what changed from the book, how effects were done.
  `context_notes.py --behind-the-scenes` (and "Which notes" in the app) looks the film up first (new `research.py`):
  any commentary track is transcribed on your computer and mined for stories, timed to when they're told, then
  Claude searches the web and keeps only facts it found a source for, in `facts-<video>.json`. The notes are written
  from that sheet and nothing else, placed on the line where each moment is; the frames step places the moments with
  no dialogue. It's built into `<video>.behind-the-scenes.notes.ass` (no Plex copy), and `--embed` puts it inside the
  `.mkv` as a second track, "Behind the Scenes", beside "Context Notes". The VLC extension (0.3.0) loads it as a
  second subtitle track, with topic boxes for its kinds of notes. Notes that give away the plot are marked
  `(spoiler)`; `--spoilers include|leave-out|ask` (and Settings) decide at the build, so changing it is free.
  On your plan, Claude Code may only use WebSearch and WebFetch for the look-up; with API credits it's the API's web
  search tool (about 1 cent a search, counted in the credit estimate). `--research-again` looks a film up again;
  `research.py --list-audio` and `--commentary N` pick a commentary track whose title doesn't say so.
- "Sign in to Claude Code…" in Settings, for friends who don't use Terminal. It runs `claude auth login`, shows the
  link that prints, and takes the code the sign-in page gives (the same dance as in Terminal). The link can be opened
  on another computer, by whoever owns the account the notes should be written on, and the code sent back; it only
  works for that one sign-in. "Sign out" and "Sign in as someone else…" are beside it. Only from a browser on the
  computer running the app (hidden and refused from another device, like saving the API key).
- "Where Claude Code is" in Settings (`claude_path`), for a Claude Code the app can't find by itself. The app now also
  looks in the npm, nvm, Volta and Windows install folders, and says when the saved path isn't there.
- `make-shortcut.bat` (Windows): double-click it once to put a "Context Notes" shortcut on the desktop that starts
  the app the way `context-notes.bat` does, with this folder's virtual environment.
- "Yes to all questions" in Settings (and `context_notes.py --yes-to-all`, `make_ass.py --yes-to-all`): a run doesn't
  stop to ask about the work. It downloads subtitles, writes them from the soundtrack when none are found, checks and
  fixes new notes' timing, re-times subtitles that drift, picks up a stopped run, and goes on to the next video; each
  answer is in the log. It never answers sending to Claude, using API credits, or deleting. Off by default. The list
  is `prompts.YES_TO_ALL`, so a question added later isn't answered until it's put there.
- "Always download subtitles" in Settings (and `context_notes.py --download-subs`): when OpenSubtitles.com has
  subtitles for a film that has none, they're downloaded without asking. Off by default. The question itself now says
  what it's about (the film, the release, how often it's been downloaded).
- `app.py --hosted`: use the app from a phone or another computer on your network. It answers private addresses only
  (`--allow` adds a range), on port 8229 with a key kept between starts, and prints the address to use. Opening films
  in VLC, Show in folder, the file dialogs, installing the VLC extension, deleting kept originals and saving the API
  key or OpenSubtitles login stay on the computer running it (hidden elsewhere, and refused if asked for); the VLC
  extension can be downloaded from Settings instead. `--public` is for a server behind your own HTTPS proxy.
- `/refine` in Claude Code: the frames step on your plan, one stretch of the video at a time, by a frame-reviewer agent
  that opens each contact sheet itself. `chat_notes.py show-frames --part 0` begins (it analyses the video and keeps
  the notes as they are), `--part K` prints stretch K exactly as the API's frames step would send it (with the
  replies for the earlier parts applied), and `collect-frames` applies the replies the same way `--refine` does: the
  same notes for the same replies, a backup, a report of every change, and where it stopped, so `/refine` or
  `--refine` picks up there. A reply that isn't the JSON asked for is recorded and the rest applied.
- Notes written on your Claude plan by default, with no API credits. With a Pro or Max plan and Claude Code installed
  and signed in, `--generate` and `--refine` (and so `context_notes.py` and the app) send each part through Claude
  Code in the background (`claude -p`, in `claude_code.py`). It never sees the API key, the dialogue step gets no tools,
  the frames step can only open its contact sheets, and Claude Code's own extras are off (`--safe-mode`).
  `--route api` (or "API credits" in Settings) uses the API as before.
- When the plan can't go on (its usage limit, the 5-hour session at 90% when there's a reading, or Claude Code missing
  or signed out), a run carries on with API credits only if you allow it: `--api-fallback 5` or "Use API credits
  when the plan runs out, up to $5 a run" in Settings (also beside the run options, for one run); the amount counts
  for the whole run. Otherwise it asks once per run, showing what the rest would cost (`plan.fallback`), or stops
  when nobody can be asked. What was written is always kept, and the next run picks up.
- Settings starts with a "Claude" section: the route, the API-credit allowance, and whether Claude Code is installed
  and signed in ("Check Claude Code again"). The banner and "Before you start" say what's missing for the route in use.
- The Plan meter stays current: every request on the plan brings back the plan's 5-hour and 7-day figures (Claude
  Code's stream-json `rate_limit_event`), which also feed the 90% stop, and clicking the meter gets a fresh reading
  (one tiny Haiku request on the plan). "seen 1611 min ago" now reads "seen 27 h ago".
- `usage.py` records requests on the plan too (tokens, no dollars, `"route": "plan"`), keeps them out of the credit
  estimate, and shows how much of the 5-hour session is used after each part when Claude Code has given a reading.
- Defaults for this install, in Settings ("Defaults for every run"): the model, thinking effort, who the notes are for,
  the language to write them in, seconds a word, the box and how solid it is, frames, the timing check, online subtitle
  search, subfolders, the starting folder, and the auto-send choice. They're kept in
  `~/.config/context-notes/settings.json`, and the Terminal scripts read the same file, so both start from the same
  choices. A missing or damaged file gives the built-in defaults. A film's own saved look and audience still win, and
  choices that rewrite or delete files, or that change which subtitles a film shows, are never defaults.
- "Remember starting folder": the folder you choose opens next time (on by default; turn it off and the app opens
  empty).
- `embed.py` puts a film's notes inside the `.mkv` as a "Context Notes" subtitle track (ffmpeg copies every track,
  nothing is re-encoded). Works on any film with a `.notes.ass`, like `tidy.py`: a folder, `--recursive`,
  `--dry-run`, `--yes`, plus `--default` and `--delete-backups`. The new file is checked before it replaces the film;
  the original is kept in `context-notes/<film>/`. `.mp4` is skipped (MP4 can't hold ASS without losing its
  styling), and so are notes from a `--limit` run. `context_notes.py --embed` does it after the notes are done.
- `embed.py --convert` (and "Also convert MP4 films to MKV" in the app): an `.mp4` with notes is rewritten as an `.mkv`
  in one pass, its `mov_text` subtitles become SRT, and the `.mp4` is kept in `context-notes/originals/`. The film's
  working folder follows the new name. It's refused when an `.mkv` of that name is already there. Media servers may
  list a converted film as new.
- Embedding says whether a film is already inside its `.mkv`, and the app's film cards show "Inside the film" with the
  look the notes were built with. The Embed prompt only lists films that need adding or updating.
- Embed and rebuild warnings give the time (a rough range from this NAS's measured read and write speeds), the space,
  the copy kept, and that no Claude or API call is made.
- "Change or delete…" in the app: delete kept originals (a dry run lists them first) and write the notes again (the old
  notes are kept as `.bak`). Each has its own Go button.
- Run options in the app: "Who the notes are for" (`--audience`), "Thinking effort" (`--effort`) and "Don't search
  online for subtitles" (`--offline`).
- Every rebuild keeps the `.notes.ass` it replaces as `<name>.notes.ass.bak` (`.bak2` and so on for later ones). Before a
  rebuild the app shows what changes (`context_notes.py --preview-rebuild`): the box, opacity and speed now and after,
  the subtitles, and the files written. Its dialog can also put the new notes inside the `.mkv` (`--embed`).
- ffprobe's answers are cached in `~/.config/context-notes/probe-cache/`, keyed on each file's path, size and time, so
  a film on a NAS is read once.
- The app's status check runs in the background and the page polls for it, so a slow folder no longer hits the old
  120-second limit (it now allows an hour).
- `usage.py`: what the API calls cost, and the credit probably left. Every finished request is written to a ledger
  (`~/.config/context-notes/usage.jsonl`) with its tokens and cost; `usage.py --set-balance 25` (or `--add-credit`)
  gives it the console's figure, and the estimate counts down from there. Each request prints one line
  (`$0.03 (run $0.11, film $0.42) · about $17.82 left`), the plan line says what's left and warns when a run may
  outspend it, and the last line gives the film's total across steps. It warns below $2 (`--low`). When the API says
  the credit is out, the estimate goes to $0 and the message says where to add credit. `usage.py` alone shows the
  summary (spending today, this month and per film); `--json` gives it to other programs.
- The Claude plan's session (the 5-hour and 7-day windows of Pro and Max): `.claude/statusline.py` is a Claude Code
  status line that saves what Claude Code reports to `session.json` and shows
  `[Opus 4.5] 5h 42% (resets 8:10 PM) · 7d 18% · API ~$17.82`. `usage.py --session` reads it back, and `/notes` repeats
  it after each part. It is switched on in `.claude/settings.local.json` (not committed).
- The week at a glance: `usage.py` adds API spending and requests over the last 7 days, the plan's 7-day figure, and
  how many 5-hour sessions the status line has seen this week (and the busiest one's peak); the app shows them under
  Settings, "This week", and the plan meter adds the week's percentage.
- It stops before the credit runs out: before each request `generate_notes.py` and `refine_notes.py` check the estimate
  against what a request is costing, and when the next one would go under $0 they ask `credit.continue` (Carry on
  anyway / Stop here, once per run); with `--yes` they stop. Finished parts are kept and a rerun picks up.
- `/notes` pauses at 90% of the 5-hour session (`usage.py --session --stop-at 90` exits 3), and measures what each
  part costs as a share of the session (`usage.py --note-parts start|end`, saved in `parts.jsonl`) so it can estimate
  a film up front (`usage.py --parts-estimate N`).
- The app shows both: an API credit meter and a plan session meter in the header, a Settings section to enter the credit
  left, and the credit left in the cost question (with a warning when the run may cost more). `GET /api/usage`,
  `POST /api/credit`, a `usage` event, and `balance_usd` in the `estimate` event (`docs/gui-protocol.md`).
- `tidy.py FOLDER [--recursive] [--dry-run] [--yes]` moves the working files earlier versions left beside the
  videos into their `context-notes` folders. It lists them first and asks (`tidy.move`); files are moved as they
  are, never overwritten, and one that could belong to two videos stays put. `context_notes.py --status` says
  which videos have such files, and the `status` event has `tidy` (how many). The app shows a Tidy button for
  them: it lists what would move, then moves it (`/api/tidy`; `tidy`, `tidy-skip` and `tidy-done` events).
- `context_notes.py --reading-speed WPM`, `--note-background` and `--note-opacity`, passed to every build.
- The app has "On screen": how long notes stay up, in seconds a word (sent as `--reading-speed`; empty keeps each
  film's own), what's behind the notes, and how solid the see-through box is. A finished film whose `.ass` needs only a rebuild shows "Needs a
  rebuild", and the button says "Rebuild (free)".
- `prompts.py`, the groundwork for a GUI. With `CONTEXT_NOTES_UI=json` set, every question, hidden prompt (API key,
  OpenSubtitles login) and cost estimate is written as one JSON line on stdout and answered on stdin, through every
  script a run starts. Without it, the scripts ask exactly as before. See `docs/gui-protocol.md`.
- Windows, natively, without WSL. Network drives and shares work as they are. Cancel works through Ctrl-Break, and
  it works mid-request too (requests wait in a helper thread on Windows). Text from ffmpeg/ffprobe and the
  `analysis.json` and `alignment.json` files is always read and written as UTF-8. The app's folder browser shows the
  drive letters, and the install hints name the right tool (winget, Homebrew or apt). Setup steps are in the README.
- The tests run on Windows, macOS and Linux in GitHub Actions on every push (`.github/workflows/tests.yml`).
- The app sends the cost question's "Send to Claude" by itself after 10 seconds, counting down on the button. Wait
  stops the countdown; a checkbox under Write the notes turns it off (remembered by the browser).
- `app.py`: the whole workflow in your web browser, on your computer only: `python3 app.py`. Choose a film or folder,
  pick the quality, see the cost and answer questions on screen, follow the progress, cancel, and open finished videos
  in VLC. Settings saves the API key and OpenSubtitles login and installs the VLC extension. It works on macOS and
  Linux, and on Windows through WSL. Standard library only; it listens on 127.0.0.1 and needs the random key in its
  address. `context_notes.py --status` also sends a `status` event per video for it.
- Progress for a GUI (with `CONTEXT_NOTES_UI=json`): `progress` events from the soundtrack check, frame pulling,
  speech recognition and each API request, plus `video`, `step` and `video-result` events from `context_notes.py`.
  A GUI cancels a run by sending SIGINT to its process group, as Ctrl-C does. See `docs/gui-protocol.md`.
- Picking up where a stopped run left off. When writing notes or refining stops part-way (an API error, Ctrl-C or a
  GUI's Cancel), the next run asks "Pick up where it left off?". The default is yes, and only the rest is sent. You
  can also start again; for a refine, that starts from the notes as they were before it. `--yes` and unattended
  runs pick up.
- `make_ass.py --generate --estimate-only` and `--refine --estimate-only`: show the size and cost estimate, then
  stop. Nothing is sent, no API key is needed, and no notes, `.bak` or `.ass` are written.
- `dedupe.py`, and on every build: notes that explain something an earlier note already explained are left out of
  the `.ass` (the notes file is untouched). `--keep-duplicates`, or `"keep": true` on a note, keeps them.
- Note timing settings: `--reading-speed`, `--note-settle`, `--note-min`, `--note-max` (remembered in the notes file
  as `timing`), and `--timing-report` (seconds a word per note, which notes the ceiling cuts short, and the dialogue
  subtitles' own pace for comparison).
- `align_check.py`: checks every note against the speech in the 10 s before it (speech recognition, transcript cached
  and shared with `analyze.py --align`); translated subtitles are measured through the original-language ones. Reports
  stretches that are out and `--fix` writes `<name>.aligned.srt` with only those stretches moved.
  `context_notes.py --check-alignment` runs it (also on videos already done) and offers the fix and a rebuild.
- `find_subs.py`, and in `context_notes.py` when a video has no subtitles: looks in `Subs/` folders and at
  differently named files for the same film, then OpenSubtitles.com (with a saved login; the copy made for the exact
  file first), then offers to write subtitles with speech recognition. `--offline` skips the online search.
  `--test-opensubtitles` logs in with the saved login and shows today's downloads left, without using one;
  `--set-opensubtitles` runs the same test after saving.
  `--limit 10:00` runs speech recognition on only the first part, to try it quickly.
- `chat_notes.py show` prints one part (instructions, context, topics already covered) for an agent to annotate;
  `collect` accepts a folder of `part-<k>.txt` replies.
- Claude Code project files: `CLAUDE.md`, `.claude/agents/` (subtitle-prep, note-writer), `.claude/commands/`
  (`/notes`, `/check`).

### Changed
- `requirements.txt` skips faster-whisper on Python 3.15 and newer, so the rest still installs there. The tests run on
  the version in `.python-version`, and a CI job on 3.15 (allowed to fail) shows when the pin can move up.
- The app's page is kept in parts in `gui/src` (the frame, styles, one HTML file per dialog, scripts by section), which
  `app.py` joins each time the page is asked for: one copy, nothing to rebuild, and the browser gets the same page,
  byte for byte. `gui/index.html` is gone; see `gui/README.md`.
- The code is split into modules, so each job lives in one place: `claude_api.py` (the API key, requests and prices),
  `sending.py` (the estimate, the question and the part-by-part loop that `--generate` and `--refine` share),
  `cli_common.py` (the options `context_notes.py` and `make_ass.py` share), `fileio.py`, `subtitles.py` and
  `timecode.py`. `generate_notes.generate()` and `refine_notes.refine()` are cut into named steps. Nothing a run does
  has changed: the same output, requests and files on every comparison run. Old names still work. In `--help`, the
  look options are together in `make_ass.py` and the effort default is given correctly in `context_notes.py`;
  `make_ass.py --reading-speed 0` now gives the same message as `context_notes.py`.
- `make_ass.py` typed in Terminal also takes the model and effort from Settings (Opus, high unless changed), where it
  used Sonnet before. The effort is left out for Haiku 4.5, which rejects it, so an effort from Settings never stops a
  Haiku run.
- The Terminal scripts take their defaults from Settings, so they match the app. With no `--model` they now use Opus
  (the app's "best"), where they used Sonnet before, and with no `--effort` they use high. Set Settings to Cheaper, or
  pass `--model claude-sonnet-5-5`, to keep the old choice.
- The app no longer remembers the form in the browser (the port changes each start, so it was lost). Choices are saved
  as defaults in Settings instead. "Send 10 seconds after showing the cost" moved there and is on by default: notes are
  sent after 10 seconds unless you press Don't send. Untick it to be asked each time.
- The default "who the notes are for" is "Fluent in American English" (films in English; films in another language keep
  their own default).
- "Write the notes again" moved into "Change or delete…", and it's no longer remembered between sessions, so it can't
  stay ticked by accident.
- A reply Claude sends that can't be read no longer loses that part's notes for good. Its lines are recorded in the
  notes file (`unreadable`, with the saved reply); the next run asks (`notes.unreadable`) and sends just those lines
  again, with the lines before them for context and only the notes before them, and puts the new notes in film
  order. No sync check or frames step is repeated. By hand: `make_ass.py ... --generate --extend`. `--status` and
  the app say so, and such a video isn't "done". A saved reply is never overwritten (`.part<k>.failed2.txt`).
  The frames step does the same: a stretch whose reply can't be read is recorded (`refined.unreadable`, with the
  times), and the next refine asks (`refine.unreadable`) and sends just that stretch, keeping the rest of the
  record; declining sends nothing.
- Working files no longer litter the video's folder. Beside the video stay only the `.notes.ass`, its Plex copy and
  real subtitles; the notes file and its backups, reports, pulled-out and re-timed subtitles, transcripts, chat
  files and the analysis go in `context-notes/<video file name>/` (`workfiles.py`), with the analysis in
  `analysis/` there. A film an earlier version started carries on beside the video as before until `tidy.py`
  moves its files in, and every script finds files in either place. Each `context-notes` folder gets `.plexignore`,
  `.ignore` (Jellyfin, Emby 4.8) and `.embyignore` (Emby 4.9+), so media servers skip it; one already there is kept. Commands are printed with paths relative to
  the video's folder. The app's folder browser doesn't list `context-notes` folders.
- What's done is saved after every request, not only when a run is stopped: a run that ends with no warning (the
  window closed, a crash, a power cut) can pick up after the last request that finished, so what was paid for
  isn't sent again.
- Notes made with `--limit` are added to instead of written again. When a later run wants more of the film,
  `notes.limited` offers "add the rest" (the default; also what `--yes` does), "start again" or "keep these". Adding
  keeps the notes and everything else in the file, and sends only the lines after the old limit; the frames step
  then looks at only the rest of the video too. By hand: `make_ass.py --generate --extend`. Notes files now record
  the `subtitles` they were written from.
- `--refine` tells each stretch of the video what earlier notes already explain (a short line each: the dialogue
  notes and the ones added in earlier stretches), and asks for one note per thing. It may now also drop an existing
  note that only explains again something explained earlier. On Parasite, the semi-basement flat was explained three
  times in six minutes (twice by the frames step), and a sign and the PC bang twice, because each stretch only saw the
  notes inside it. Requests get a little bigger: up to about 3,000 tokens each on a long film.
- The box behind each note is now see-through: 30% solid (it was about 80%). `--note-background` picks
  `see-through` (the default), `dark` (the old look, exactly) or `none` (no box: outlined text, like the dialogue),
  and `--note-opacity` sets how solid the see-through box is (0 to 100), on `make_ass.py` and `context_notes.py`.
  Both are remembered in the notes file (`note_background`, `note_opacity`). In the see-through
  box, the lines' boxes only touch, so they don't overlap into darker bands, and "(less sure)" is in the label's
  colour instead of pink, because a second colour on the label line gave it a darker block.
- "Alpha", not "pre-alpha": new notes open with "Alpha context notes written by Claude ...", and older notes files
  show it that way when built (the files themselves aren't changed). The README, CONTRIBUTING and the VLC extension
  say alpha too.
- `context_notes.py` rebuilds a finished video's `.ass` for free when only the `.ass` is out of date. It's out of date
  when it's older than the notes, built by an older `make_ass.py`, or built with a different look from the one asked
  for. Every `.ass` now has a `; Look:` line at the top (build, background, reading speed) to tell. Such a rebuild
  needs no API key, doesn't look for subtitles again and doesn't ask about the timing check. `--status` says "needs
  rebuilding (free)", and the `status` event has `rebuild`. The first run after updating rebuilds each finished
  video once. `make_ass.py` options that aren't remembered (`--layout stack`, `--keep-duplicates`) need giving again.
- At most three notes on screen (the one hard limit). A fourth note waits until the earliest note leaves; while it waits,
  every note still on screen gives up half a second of timer per second of wait. The build reports how many notes waited.
- A note that appears while earlier notes are still on screen stays up longer: half of each earlier note's own time is added. A note's own time is still capped at 24 s, and the total is capped at 45 s (`LINGER_CEILING`).
- Notes stay up longer: 2 s to notice, then 150 words a minute (0.4 s a word), kept between 6 and 24 s
  (was 180 a minute, 5 to 18 s). Change it per film with `--reading-speed`, `--note-min` and `--note-max`.
- One install step: `pip install -r requirements.txt` now covers everything, including faster-whisper for speech recognition. The separate `requirements-align.txt` and `requirements-dev.txt` are being removed.
- Notes stay up longer when they're long: the ceiling went from 12 s to 18 s (it cut 62 of Amélie's 100 notes
  short). Same 180 words a minute and 5 s floor.

### Fixed
- **Windows: a video with a long name failed with "The system cannot find the path specified"** (a friend's 4K
  Hobbit, 2026-11-10, `[WinError 3]` in `fileio.replacing`). Its working folder is named after the video and so are
  the files in it, so a long name counts twice: the subtitles pulled out of a 109-character name went to a
  267-character temporary path. ffmpeg wrote it (it handles long paths itself), then Python couldn't move it, as
  Windows stops at 260 characters until long paths are switched on. Now a run works out the longest path a video
  will need (`workfiles.longest_path`: its folder, its name again and `LONGEST_ADDED`) and, on Windows without long
  paths (`fileio.long_paths_ok`, from the registry), stops that video before any work with the PowerShell line that
  switches them on; `--status` and the app's list say so too (`status` event field `long_path`). Anything written
  through `fileio.replacing` past the limit raises `fileio.PathTooLong` with the same advice, before ffmpeg or the
  folder is touched. And `long-paths.ps1` switches long paths on (Windows asks once to allow it; nothing when they're
  on), run by `install.ps1` and `update.bat`; the first update after this one still runs the old
  `update.bat`, so a friend updating now switches them on by hand or on the update after. Tests:
  `test_a_name_too_long_for_windows_stops_the_video_before_any_work`,
  `test_writing_a_path_too_long_for_windows_says_what_to_do`, and `long-paths.ps1` in
  `test_the_windows_installer_hangs_together`.
- **The frames step could stop with "Error submitting video frame to the encoder"** (Jurassic Park on Windows,
  ffmpeg 8, 2026-11-09). The JPEG encoder refuses a frame whose time isn't later than the one before (`Invalid pts
  (9) <= last (9)`), and a video's keyframes can repeat a time. With several encoder threads a repeat was only caught
  when both frames went to the same thread, so a film failed or not depending on the computer. `showinfo` still logs
  each frame's real time, then the frames are numbered 0, 1, 2... for the encoder alone (`settb=1,setpts=N`), with
  one encoder thread. `-reinit_filter 0` keeps that count going through a change of size or colour part-way, and the
  frames are scaled to a fixed height (`analyze.frame_height`), so they stay one size (with ffmpeg 6.1 a frame that
  shrank part-way was read past its end). The times are read from showinfo's lines only, and a failure now prints
  ffmpeg's own messages instead of the last 800 characters, which were all showinfo. Tests:
  `test_frames_survive_a_repeated_keyframe_time`, `test_frames_stay_one_size_when_the_video_changes_size`.
- **Windows and the GitHub tests** (they had failed on every push since late October). Windows: the status bar
  (`.claude/statusline.py`) printed its "·" in the local code page instead of UTF-8; a script started with no input
  (NUL) took Windows' word that it was a terminal, so `tidy.py` moved files without `--yes` (`prompts.interactive`
  now asks for a real console); the app read its probe-cache key and config files in the local code page (now
  UTF-8, so a film named with an accent keeps its cache). macOS: the hosted app looked its own DNS name up on every
  request with a name in it (now once a run), which took over 30 s on GitHub's Macs. The tests read files as UTF-8,
  keep the VLC extension's install in the test's own `APPDATA`, and accept Windows' network-drive hint.
- The repeat check took a storytelling label at the start of a note ("Dramatic irony: ...", "Foreshadowing: ...")
  for its subject, so every later note opening the same way was left out as a repeat (3 notes about different
  scenes in Breaking Bad S1). Those labels are now ignored, like "History:" and "Pun:" already were.
- The same for a label saying which cut a scene is in ("Extended Edition only: ...", "Director's Cut only: ...",
  "Deleted scene: ..."): The Two Towers' Behind the Scenes track lost 7 of its 8 extended-scene notes as repeats.
- Pulling a film's frames a second time on a network share stopped with "No such file or directory: ...000001.jpg"
  while deleting the frames of the first pull (the share named a file again after it was gone), so sending
  unreadable stretches of frames again never started. The old frames are now listed first, then deleted, and one
  that's already gone is skipped (`analyze.clear_frames`).
- A rebuild (the app's Rebuild, or `context_notes.py` on a finished film) kept the old `.notes.ass` as a `.bak`
  beside the video, where the app then called it a leftover from an earlier version and offered Tidy. Tidy couldn't
  move it when the frames step had already kept a `.bak` of the same name in the film's context-notes folder ("is
  already there"), so the Tidy note never went away. Rebuilds now keep it in the context-notes folder too, and Tidy
  gives a backup whose name is taken the next free number (`.bak2`, `.bak3` ...): nothing is overwritten.
- "1 film here still have their working files" and "1 item ... move into" now read "has its" and "moves".
- A damaged numpy (an install or upgrade that was interrupted leaves a `numpy` folder Python still imports) stopped
  the sync check with `module 'numpy' has no attribute 'frombuffer'`. It now says numpy is damaged and gives the
  command that reinstalls it.
- A Ctrl-C (or Cancel) that landed while a part's "N notes" line was printing could lose that part's notes, already
  paid for. The part is now counted before its line is printed.
- On Windows, a script whose output went to a pipe (Claude Code's Bash tool, `> log.txt`, Task Scheduler) stopped
  with `UnicodeEncodeError` at the first character Windows' cp1252 can't write: a Japanese title, a Russian subtitle
  line. In a console and in the app's runs the output was UTF-8 already. Such a character now prints as `?` there.
- On Windows, the tests read (and could write) your real `~/.config/context-notes`: they redirected `HOME`, which
  Windows Python ignores in favour of `USERPROFILE`. GitHub's Windows runner never noticed, having no key. Both are
  redirected now.
- The `/notes` and `/refine` commands, the agents and `.claude/settings.json`'s allow-list said `python3` only, which
  on Windows is the Microsoft Store stub; the allow-list now has a `python` twin for each entry and the commands say
  so, and the hints the scripts print (`python3 make_ass.py --set-api-key`) say `python` on Windows.
- `bench.py` made a symlink to the video, which Windows refuses without Developer Mode; it falls back to a hard link
  or a copy. The transcript cache is read and written as UTF-8 explicitly.
- On Windows, the app could say "Claude Code isn't installed, or isn't where this can find it" when it was installed
  and signed in. A program started from a desktop shortcut (or from a window opened before an install) keeps the PATH
  Windows had when it started, without the folder a newer install added. The app now adds what's missing from the
  PATH as Windows has it now (the registry) when it starts, so Claude Code, ffmpeg and VLC installed since are found,
  and looks in WinGet's folder (`winget install Anthropic.ClaudeCode`).
- Embed (and `--convert`) failed on an MP4 with a phone's or camera's timecode track: "Only audio, video, and subtitles
  are supported for Matroska". That track is now left out of the copy, and the list, the prompt and the page say how
  many were left out. Nothing else changes.
- The app's page stopped as it loaded (a leftover handler for the old "remember my choices" code), so nothing on it
  worked. A test now checks that every handler and element the page's script uses exists.
- Embed offered films whose notes were already inside them. It now says so, and only offers films that need the notes put in.
- Choosing other subtitles to show at the bottom (`--show-subs`, "Subtitles shown at the bottom" in the app) on a
  finished film did nothing in the app: the film counted as done, so the button was off. `--status` now counts
  it as a free rebuild ("needs rebuilding (free) to show the English subtitles"), and the page checks again
  when that choice changes.
- The app's "Full title (one film only)" field is hidden when a folder is chosen, as it was meant to be.
- Stopping speech recognition part-way (Ctrl-C) left half a transcript in the `<video> analysis` folder, and the
  next run used it as if it were the whole film. The transcript is now saved only once it's complete. If you ever
  stopped `--align` or the alignment check part-way, delete that video's `transcript-*.jsonl` file.
- Ctrl-C while Claude was writing notes threw away the notes already written (and paid for). They're now kept in
  `notes-<name>.partial.json`, as they already were after an API error, and the next run offers to pick up there.
- A refine that an API error stopped part-way was marked as finished, so `context_notes.py` reported the film as
  done and never finished the refine. It's now marked as stopped (`--status` says "refine stopped part-way"), and
  the next run offers to pick up. Ctrl-C and Cancel now keep a refine's changes so far too.
- Caches, subtitle files, notes and the `.ass` are written all at once, so a stop at the wrong moment can't leave
  half a file for the next run to trust. The old file's permissions are kept.
- `context_notes.py` gives the running step time to tidy up after Ctrl-C (up to 10 s instead of Python's 0.25 s).
- The tests no longer stop at a hidden "Paste your Anthropic API key" prompt when run in Terminal.
- `chat_notes.py collect` no longer drops the first or last note of a pasted reply block (the part-header pattern
  matched into the JSON braces). `collect` also prints how many repeated explanations the build will leave out.
- On-screen notes (Prop, Costume, Staging, On-screen text...) could be timed far too early, more so the later in the
  film: ffmpeg's `vfr` mode dropped frames after their times had been listed, so every frame after a drop carried an
  earlier frame's time. On Das Boot (3:28) the end credits were labelled 2:08. Frames are now extracted with
  `passthrough`, checked against the times, and labelled from ffprobe's keyframe list if the two ever disagree.
- `context_notes.py` no longer follows a symlinked video to its target folder (subtitles and notes are looked for
  beside the link).
- When re-timing with speech recognition places fewer than half the lines, `context_notes.py` carries on with the
  original timing instead of an almost empty subtitle file.

## [0.1.0] - Unreleased

First public version.

### Added
- `make_ass.py`: merge an SRT with a notes JSON into a boxed-overlay `.ass`; split (speech left, visual right) or stacked layout; creates a blank notes file on first run.
- `make_ass.py --generate`: Claude writes the notes from the dialogue (cost estimate and confirmation first; key stored in `~/.config/context-notes/api-key`).
- `make_ass.py --refine`: Claude re-checks notes against video frames and loud moments, adds visual and delivery notes, retimes and corrects; backs up the notes, the old `.ass`, and writes a change report; records the measured subtitle offset.
- `analyze.py`: numbered transcript; extraction of embedded subtitles from MP4/MKV; sync check, loud moments and contact sheets with `--video`; `--align` to re-time subtitles with faster-whisper.
- `vlc/context_notes.lua`: VLC extension that loads `<video>.notes.ass` and filters notes by topic.
- Safety checks: episode-code mismatch guard, visual-only fallback when subtitles are out of sync, quote re-anchoring to the right line.
- Test suite (no network or real media needed) and CI.
- `context_notes.py`: one command for a video or a folder. Finds subtitles (beside the video or inside it), checks sync and offers `--align`, runs `--generate` and `--refine`, builds the `.ass`, skips what's done; `--status`, `--yes`, `--redo`, `--no-refine`, `--show`.
- `--limit TIME` on `analyze.py`, `make_ass.py --generate/--refine` and `context_notes.py`: work on the first part of a video only. Recorded in the notes file; limited alignments and transcripts get their own file names.
- Foreign-language films: `--film-language` (prompts for translation loss, register, slang, dialect, untranslated on-screen text), `--original-subs` (Claude compares the subtitles you read with the original-language ones), `analyze.py --sub-lang` to extract a track by language, and `--align` in other languages (multilingual speech model).
- `analyze.py --shift auto|SECONDS`: fix subtitles that are early or late by a constant amount; writes `<name>.aligned.srt` and leaves the original alone. `context_notes.py` does this automatically when the sync check finds a constant offset (for the original-language subtitles too).
- For films not in English, `context_notes.py` now defaults to the film's own-language subtitles, with notes in English that quote the original and explain idioms, register, slang and references (`--subs-language en` for English subtitles compared against the original).
- `--show-subs LANG` (`context_notes.py`) and `--display-subs SRT` (`make_ass.py`): show different subtitles on screen (e.g. English) while the notes stay placed on the ones they were written from (e.g. French); remembered in the notes file. The shown file is timed against the main subtitles, not the soundtrack.
- New note categories: `Translation`, `Register`, `Slang`, `Dialect`, `On-screen text` (colours and VLC topics).
- The soundtrack measurement is cached per video, so `--refine` after a sync check is quicker.

### Fixed
- Accented file names (é stored as e + accent mark by some downloads) now match their subtitles and notes.
- Sync patterns: a subtitle line ending before 0:00 no longer marks the whole timeline as "on screen".

### Changed
- `.aligned.srt` files now use standard SRT times (`00:00:03,880`, millisecond precision).
- Quote matching and `--align` ignore accents (`été` matches `ete`, `Straße` matches `Strasse`).
- `make_ass.py --generate --offset N` records the offset in the notes file.
- VLC extension 0.2.4: the new categories appear under "Language, slang & wordplay" and "Sight gags, staging & on-screen text".
