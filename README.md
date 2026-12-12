# Context Notes

Pop-up explanations for shows and films: idioms, slang, cultural references, historical context, wordplay, delivery, and sight gags that are easy to miss if you didn't grow up where the show was made.

Notes appear as small boxed overlays while you watch, in VLC (or any player that handles ASS subtitles). Dialogue stays at the bottom; notes about what is *said* pop up top-left just after the line, and notes about what is *on screen* pop up top-right.

![A note about British slang popping up over a subtitled scene](docs/screenshot.png)

> **Status: beta.** It works end to end and has been used on dozens of films and episodes, but it is still young, tested mostly on English-language British comedy, and the notes are written by an AI. Expect rough edges, and expect the occasional wrong note (see [Limitations](#limitations)).

## Why

- **Watching in a second language.** Idioms, local customs, historic figures and in-jokes get lost when you don't have the background.
- **Archaic language.** Shakespeare and friends: what a word meant then, and which jokes are bawdy.
- **Teaching.** Makes older or foreign material more approachable without a course in front of it.

## How it works

```
 episode.mp4 / episode.srt
        │
        ▼
 analyze.py        transcript, subtitle sync check, loud moments, contact sheets
        │          (optional --align re-times subtitles from another release)
        ▼
 notes JSON        one small file of notes, written by hand or by Claude
        │          make_ass.py --generate   (from the dialogue)
        │          make_ass.py --refine     (re-checked against the video's frames and soundtrack)
        ▼
 make_ass.py       merges subtitles + notes into  <video>.notes.ass
        │
        ▼
 VLC               loads the .notes.ass next to the video; the extension in vlc/ adds topic checkboxes
```

## Quick start

You need Python 3.14, ffmpeg and Git. For Claude to write the notes: [Claude Code](https://claude.com/claude-code)
signed in with a Claude Pro or Max plan, or an Anthropic API key. More in [Requirements](#requirements).

### macOS and Linux, in Terminal

```bash
git clone https://github.com/alt229/context-notes.git
cd context-notes
brew install python@3.14 ffmpeg     # macOS. Ubuntu/Debian: sudo add-apt-repository ppa:deadsnakes/ppa, then
                                    #   sudo apt install python3.14 python3.14-venv ffmpeg
python3 make_venv.py                # makes .venv with Python 3.14 and installs requirements.txt
source .venv/bin/activate

# Try the bundled example (no API key, no video needed)
python3 make_ass.py examples/help-desk/the-help-desk.srt examples/help-desk/notes-the-help-desk.json -o demo.ass

python3 app.py                      # the app: opens a page in your browser
```

### Windows, in PowerShell

Paste this into PowerShell (Start menu, type "PowerShell"; no administrator needed):

```powershell
irm https://raw.githubusercontent.com/alt229/context-notes/master/scripts/install.ps1 | iex
```

It installs what's missing, downloads Context Notes to `C:\Users\<you>\context-notes`, puts **Context Notes** and
**Update Context Notes** on your desktop and starts the app. After that, double-click **Context Notes** to start it.
Doing it by hand, and everything else about Windows: [Windows](#windows). The commands in this README say `python3`;
on Windows, type `python`.

### Your first film

In the app: choose a film or a folder, then **Write the notes** ([The app](#the-app-in-your-browser)). In Terminal:

Put your own files wherever you like; nothing in this repository needs them to live in it.

```bash
# One-time: sign Claude Code in with your Claude account (notes are written on your plan by default)
claude
# ...or, to use API credits instead (--route api, or Settings in the app), save your API key
# (stored in ~/.config/context-notes/api-key, mode 600)
python3 make_ass.py --set-api-key

# Everything, for one episode or a whole season folder
python3 context_notes.py "/Volumes/Media/TV Shows/IT Crowd/Season 1"
python3 context_notes.py "S01E03 Fifty Fifty.mp4"
python3 context_notes.py "Season 1" --status          # what's done and what's left; runs nothing
python3 context_notes.py film.mkv --limit 5:00        # try the first 5 minutes of a long film
```

`context_notes.py` prints every command before it runs it, so you can see (and rerun) each step. It asks before anything is sent to Claude (the scripts' own prompts, with the cost on API credits), and only asks you a question when there's a real choice, such as subtitles that drift. `--yes` takes the default answer everywhere, for unattended runs. Rerunning it skips whatever is already done.

The same steps by hand:

```bash
# 1. Is the SRT in sync? (local, free)  --frames none skips the contact sheets, which --refine makes anyway
python3 analyze.py episode.srt --video episode.mp4 --frames none

# 2. Have Claude write a first set of notes from the subtitles (shows a cost estimate and asks first)
python3 make_ass.py episode.srt --generate --video episode.mp4 --title "Show - S01E01 - Title"

# 3. Optional: make it better by letting Claude look at the video
python3 make_ass.py episode.srt --refine --video episode.mp4

# 4. Play episode.mp4 in VLC. episode.notes.ass sits next to it.
```

Your video has subtitles inside it? Skip the SRT: `python3 analyze.py episode.mp4` extracts them (`--list-tracks`, `--sub-track N`, `--strip-sdh` are there if you need them).

## Requirements

- Python 3.14 for the environment (the version in `.python-version`; the scripts run on 3.9 or newer). Python 3.15
  is out, but speech recognition can't be installed on it yet (onnxruntime, which faster-whisper needs, has no 3.15
  build), so `make_venv.py` makes `.venv` with 3.14 and the app says so when a newer one starts it. Intel Macs: there's
  no 3.14 build of it either, so speech recognition is left out there (everything else works); Python 3.13 has one.
- `ffmpeg` and `ffprobe` for anything that touches a video (`brew install ffmpeg`, `apt install ffmpeg`, or [ffmpeg.org](https://ffmpeg.org/download.html))
- `python3 make_venv.py` (one step: makes `.venv` with Python 3.14 and installs `requirements.txt`: numpy and Pillow for the video checks, faster-whisper for speech recognition, and guessit for reading film and episode names (the library cleanup); `--dev` adds pytest and ruff, from `requirements-dev.txt`, for working on the project. faster-whisper is a large download; in an environment of your own, skip it with `pip install numpy Pillow` if you won't use speech recognition)
- Only if you want Claude to write or refine notes: [Claude Code](https://claude.com/claude-code) signed in with a
  Claude Pro or Max plan (the default; no API credits), or an Anthropic API key

Writing notes by hand and building the `.ass` needs nothing beyond Python.

## Windows

Everything runs on Windows itself; WSL isn't needed.

**The easiest way:** paste this into PowerShell (Start menu, type "PowerShell"; no administrator needed):

```powershell
irm https://raw.githubusercontent.com/alt229/context-notes/master/scripts/install.ps1 | iex
```

It installs what's missing with winget (Git, Python 3.14, ffmpeg, and if you say yes VLC and Claude Code), downloads
Context Notes to `C:\Users\<you>\context-notes`, switches Windows' long paths on (so videos with long names work;
Windows asks once to allow it), puts "Context Notes" and "Update Context Notes" shortcuts on the desktop and starts
the app. Running it again skips what's already there. VLC may ask Windows' permission to install.

By hand, in PowerShell:

```powershell
winget install Python.Python.3.14 Gyan.FFmpeg VideoLAN.VLC Git.Git
# then open a new PowerShell window, so it finds them
git clone https://github.com/alt229/context-notes.git
cd context-notes
python make_venv.py                 # makes .venv with Python 3.14 (py -3.14) and installs requirements.txt
.venv\Scripts\Activate.ps1          # if PowerShell refuses: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python app.py
```

- **The easy way, without PowerShell:** double-click `scripts\make-shortcut.bat` once. It puts two shortcuts on your desktop:
  - **Context Notes** starts the app (`context-notes.bat`). Before every start it checks the `.venv` folder
    (`make_venv.py --ready`): when it's missing, made with another Python (3.15, say) or damaged, it sets it up first
    with Python 3.14, offering to install 3.14 with winget when it isn't there (answer Y). That takes a few minutes,
    once. An old `.venv` is kept as `.venv-3.15`.
  - **Update Context Notes** downloads the latest version (`scripts\update.bat`: `git pull`), switches long paths on if
    they're off (Windows asks to allow it), installs anything new it needs, and starts the app.
  - If that update stops with "Not possible to fast-forward" (a copy from before December 2026), download
    [`scripts/catch-up.bat`](scripts/catch-up.bat) (or get it from whoever gave you the app), put it in your
    context-notes folder and double-click it once: it moves the copy to the current version, makes the shortcuts
    again and starts the app. On macOS or Linux, in the folder: `git fetch origin && git reset --hard origin/master`.
- Already set up with another Python, and you'd rather type it? `python make_venv.py` keeps your `.venv` as
  `.venv-3.15` and makes a new one with 3.14 (install 3.14 first: `winget install Python.Python.3.14`). Close the app
  before you run it.
- To write notes on your Claude plan, install Claude Code too: `irm https://claude.ai/install.ps1 | iex` in PowerShell
  (or `winget install Anthropic.ClaudeCode`), then sign in from the app's Settings, "Sign in to Claude Code…".
- The commands in this README say `python3`, as on macOS and Linux. On Windows, type `python`.
- Something not working? Open an issue at <https://github.com/alt229/context-notes/issues> with a photo of the window.
- Your API key is kept in `C:\Users\<you>\.config\context-notes\api-key`.
- Network drives and shares (`Y:\Movies`, `\\nas\Movies`) work as they are.
- The VLC extension goes in `%APPDATA%\vlc\lua\extensions\`, and the app's Settings can put it there.
- The key file is "readable only by you" through your user folder's permissions, as all your files are; the
  `chmod 600` that macOS and Linux add doesn't exist on Windows. Don't keep it on a shared account.
- Long video names and deep media folders can push a path past Windows' 260-character limit, which fails with
  "cannot find the path specified". A video's working folder is named after it, and so are the files in it, so a
  long name counts twice: a 4K release with a 113-character file name needs paths of about 285 characters even at
  the top of a drive. A run (and the app's list) says so and stops such a video before any work. The installer and
  **Update Context Notes** switch long paths on (`scripts\long-paths.ps1`; Windows asks once to allow it), then sign out of
  Windows and back in. By hand, in an administrator PowerShell:
  `Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' LongPathsEnabled 1`, then sign out and in.
  (Or give the video a shorter name.)
- Windows support is new, and so far less tried than macOS.

## The app, in your browser

Prefer buttons to Terminal? Start the app, and it opens a page in your browser:

```bash
python3 app.py
```

**Which version?** It's beside the name at the top of the page, in the browser tab and under Settings, "This
computer" (the app's window prints it too, and `python3 app.py --version`): for example `0.2.0 build
20261129.1932`. The build is the date and time (UTC) of the newest change in your copy, so a higher number is newer.
If you don't see a version at all, your copy is from before this was added: update it.

- **Choose** a film or a folder of episodes. The list shows what's already done for each video.
- **Which notes:** the context notes, or **Behind the Scenes** for a film you know (see
  [Behind the Scenes](#behind-the-scenes-how-a-film-was-made)). With Behind the Scenes, the list shows each film's
  Behind the Scenes state instead, the button becomes "Make Behind the Scenes", and two more choices appear: what to
  do with the notes that give away the plot, and "Look the film up again". The default for spoilers is in Settings.
- **Pick how the notes are written:** best (Claude Opus) or cheaper (Claude Sonnet), whether Claude also looks at the
  frames, and how much of the film. More options has the rest: subtitles in another language, who the notes are for
  (the default is fluent in American English), how hard the model thinks, and whether to search online for subtitles.
- **On screen:** how long notes stay up, in seconds a word (empty keeps each film's own, 0.4 unless you changed it),
  and what's behind them: a see-through box (and how solid it is, 30% unless you change it), the dark box from
  before, or no box with outlined text. Changing these for a film that's already done is free: the list says "Needs
  a rebuild", and the button becomes "Rebuild (free)".
- **Write the notes.** The cost appears on screen before anything is sent, along with any other question (picking up
  a stopped run, for example). It's sent after 10 seconds unless you press Wait or Don't send, so a whole season can
  run on its own; untick "Send automatically 10 seconds after showing the cost" in Settings to always decide yourself. Progress is shown as it
  goes, and Cancel stops it the way Ctrl-C does.
- **Tidy up.** Films that an earlier version worked on may still have their working files beside the video. The page
  says so, and Tidy lists what would move into the `context-notes-files` folder, then moves it when you say (see
  [Where the files go](#where-the-files-go)).
- **Change or delete…** holds the two actions that remove or rewrite files, each with its own Go button: deleting
  the kept originals (a dry run lists them with their sizes first), and writing the notes again (the notes they
  replace are kept as `.bak`).
- **Watch:** open a finished video in VLC from the list.
- **Credit and session.** Two small meters sit beside Settings. **API credit** is about how much of your prepaid
  credit is left; it counts down as notes are written and turns red below your warning level. **Plan session**
  appears when you use a Claude Pro or Max plan through Claude Code, and shows how much of the 5-hour session is
  used and when it resets (see [Credit and session use](#credit-and-session-use)). The cost question also says how
  much credit you have left, and warns if the run may cost more.
- **Settings** starts with **Claude**: where the notes are written (your Claude plan through Claude Code, the default,
  or API credits), whether Claude Code is installed and signed in, "Sign in to Claude Code…" (and Sign out) for when it
  isn't, "Where Claude Code is" for an install the app can't find by itself, and "Use API credits when the plan runs
  out, up to $___ a run" (see [Your Claude plan or API credits](#your-claude-plan-or-api-credits)). The same choice sits beside
  the run options for one run. Then your Anthropic API key (saved in the usual place), the credit you have left, the
  OpenSubtitles login, the TMDB key, and a button that installs the VLC extension.
- **Defaults for every run** (in Settings): the model, thinking effort, who the notes are for, the language to write
  them in, seconds a word, the box and how solid it is, frames, the timing check, online subtitle search (and whether
  to download what it finds without asking), subfolders, Yes to all questions, and the starting folder. They're saved
  on this computer, and the Terminal scripts read them too, so both start from
  the same choices. A film that already has notes keeps its own look and audience. Subtitle choices and anything that
  rewrites or deletes files stay per run. Send-after-10-seconds is on by default: notes go to Claude after 10 seconds
  unless you press Don't send. (It never answers the question about moving to API credits.) Untick it in Settings to be asked each time instead.
- **Yes to all questions** (in Settings, off by default; `context_notes.py --yes-to-all` for one run): a run doesn't
  stop to ask about the work. It downloads subtitles, writes them from the soundtrack when none are found (slow),
  checks new notes' timing against the speech and fixes the stretches that are out, re-times subtitles that drift,
  picks up a run that stopped, and goes on to the next video. Each answer is in the log. It never answers sending to
  Claude (that's Send-after-10-seconds, or `--yes`), using API credits (that's "Use API credits when the plan runs
  out"), or deleting anything. Unlike `--yes`, which takes each question's default, it says yes even where the
  default is no (writing subtitles from the soundtrack) and even when nobody is there (the timing check).

Keep the Terminal window open while you use it; Ctrl-C there stops it. It runs the same scripts described below, so
anything it does you can also do by hand. Only your computer can reach it: it listens on 127.0.0.1, and the page's
address (printed when it starts) carries a random key.

**The queue: runs for while you're away.** Choose a film or a folder, set the form as for any run, and press
**Add to queue** instead. Add as many as you like, then press **Start the queue**. They run one at a time, and you can
add more while it runs. (A folder is one item; its videos go one after another too, unless you turn on "Work on
several videos at once", below.) Keep the app's window open (the page itself can be closed and opened again).

- **Adding is your yes to sending it.** A queued run asks nothing and shows no cost first. It uses your Claude plan
  only, never API credits, whatever Settings says.
- **Limits:** a full 5-hour session is waited out. When the plan can't go on (its weekly stop, signed out, or no
  known reset time), the queue pauses and the item waits; press Start the queue once the plan has room.
  "Start one every N minutes" spaces the videos inside one item, not one item from the next.
- **Several videos at once** (Settings, Claude; off unless you turn it on, then 3, at most 10): a folder in the
  queue works on that many of its videos at the same time. It is for using up a plan's session before it resets, or
  getting through a series quickly. **It uses your plan that many times as fast**, and the stops are less exact:
  when a limit is reached, the requests already sent for the other videos still finish, so a run can go a little
  past 90% of a session or the weekly stop. Each video also does its own speech recognition and frame work at the
  same time, so a slower computer will feel it. The page's log shows every video's lines with its number in front
  ("[2] ..."); the progress bar stays empty, because several bars at once would mean nothing.
- **Safe answers:** a video whose subtitle timing needs a decision (it doesn't match all the way through, or can't be
  measured) is held. The timing check, if you tick it, only reports and moves nothing. "Yes to all questions" is
  ignored. Speech-to-text subtitles are never started. Subtitles may be downloaded (using your OpenSubtitles daily
  downloads) unless "Don't search online for subtitles" is ticked.
- **Also unasked:** subtitle files that need a rebuild are rebuilt without the preview (the old ones are kept).
  "Write the notes again" and "Look the film up again" can't be queued.
- **Afterwards:** each item says Done or Needs a look, with the reason for each video. Fix what's wrong (mount a
  network drive, say) and press Try again. For a held video, run it by itself while you're there. Each item's full
  output is in `~/.config/context-notes/queue-logs/`.
- **Sleep:** on a Mac the app keeps it awake while the queue runs; leave it plugged in with the lid open. On Windows
  and Linux, set the computer not to sleep yourself. A restart stops the queue: nothing starts again until you open
  the app and press Start the queue, which picks up the cut-off item.

**From your phone or another computer at home:** `python3 app.py --hosted`. It then answers devices on your own
network (private addresses only: home Wi-Fi, Tailscale and the like; `--allow 10.8.0.0/24` adds a range such as a
WireGuard subnet), on a fixed port (8229) with a key that's kept between starts, so a bookmark keeps working
(`--new-key` makes a new one). It prints the address to use from another device. From there you can choose films
(with "Browse here"), write notes, rebuild, embed and tidy, and change how the notes look in Settings. Opening a film in VLC, Show in
folder, the file dialogs, installing the VLC extension, deleting kept originals, signing Claude Code in or out, the Settings that decide what a run may spend or which
program it runs (the Claude route, API fallback, where Claude Code is, the credit balance, Reset), and saving the
API key, the OpenSubtitles login or the TMDB key only work in a browser on the computer running the app (they would act on that computer's
desktop, can't be undone, or would send a key across your network unencrypted). Settings offers the VLC extension as
a download for the computer you watch on. `--public` is only for a server behind your own HTTPS proxy: it answers
any address, and the key is all that guards it.

On Windows, run it in PowerShell (see [Windows](#windows)); network drives such as `Y:\Movies` and `\\nas\Movies`
work as they are. It also runs inside WSL, but there a network drive has to be mounted first
(`sudo mkdir -p /mnt/y && sudo mount -t drvfs Y: /mnt/y`), and reading from it is slower.

## Using it

### Where the files go

Beside each video stays only what players use: `<video>.notes.ass` for VLC, its Plex copy `<video>.en.ass`, and real
subtitles (yours, or ones `find_subs.py` found or downloaded). Everything else goes in one `context-notes-files` folder
beside the videos, with a folder for each video:

```
Parasite.mkv
Parasite.notes.ass
Parasite.en.ass
Parasite.behind-the-scenes.notes.ass       the Behind the Scenes track, if you made one
Parasite.en.srt
context-notes-files/
    Parasite.mkv/
        notes-Parasite.json          the notes, with their .bak backups, refine report and pick-up files
        behind-the-scenes-Parasite.json   the Behind the Scenes notes, and the fact sheet they come from:
        facts-Parasite.json
        Parasite.embedded.en.srt     subtitles pulled out of the video, re-timed (.aligned) or written by
                                     speech recognition (.transcribed)
        Parasite.en.transcript.txt   the numbered transcript
        analysis/                    sync report, contact sheets, soundtrack and speech-recognition caches
```

The `context-notes-files` folder also gets `.plexignore`, `.ignore` and `.embyignore` files, which tell Plex, Jellyfin and
Emby to skip it when they scan your library (there are no videos in it, only notes and thousands of frames). One
that's already there is left alone.

Earlier versions left these files beside the video, with the analysis in `<video> analysis/`. A film like that
carries on exactly as before, and `context_notes.py --status` points it out. `tidy.py` moves its files in:

```bash
python3 tidy.py "/Volumes/Movies" --recursive --dry-run   # list what would move, and move nothing
python3 tidy.py "/Volumes/Movies" --recursive     # move it (it asks first; --yes doesn't)
python3 tidy.py film.mkv                          # one video
```

Files are moved as they are, never changed or overwritten. A file whose name is already taken in the folder, or that
could belong to two videos (`film.mkv` and `film.mp4`), stays where it is and is listed.

**If you used a version before 0.2.0:** the working-files folder was called `context-notes` then. Your films keep
working with it: nothing needs doing before the next run, and `context_notes.py --status` and the app point it out.
`tidy.py` (the same commands; Tidy in the app) lists those folders and asks once whether to rename them to
`context-notes-files`. A rename is instant and changes nothing inside. A folder called `context-notes` that Context
Notes didn't make, such as your copy of the program, is never touched.

### Damaged subtitles

Subtitles made by text recognition from a DVD's or Blu-ray's picture subtitles, or saved with the wrong character
set, can show strange characters: "loÎ½es" for "loves", "cafÃ©" for "café", "l told you" for "I told you", "g reat"
for "great". Subtitles can also be mislabeled or corrupted: named or tagged English, but in French (one film's
`.es.srt` here was Portuguese).

**Every run checks the subtitles it's about to use** (Settings: "Check subtitles for damage", on by default;
`--no-subs-check`). When they're damaged it says how, then uses a clean subtitle file of that language beside the
video if there is one, else fetches a copy from OpenSubtitles.com, checks it, and uses it if it's clean (Settings:
"Get a clean copy when they're damaged", on by default; `--no-replace-bad-subs`). That needs your OpenSubtitles login
(`find_subs.py --set-opensubtitles`), uses one of your daily downloads, and happens once per film: the download
stays beside the video, so the next run finds it. A film that already has notes keeps its subtitles, because the notes
are anchored to their lines. Nothing is changed or deleted; the damaged file stays where it was.

**Tidy checks the `.srt` files beside the videos too** (quick), and lists the damaged ones:

```bash
python3 tidy.py "/Volumes/TV Shows/Dr Who" --recursive --dry-run   # lists what would move, and damaged subtitles
python3 tidy.py "/Volumes/TV Shows/Dr Who" --recursive --inside --dry-run  # the tracks inside the videos too: slow
python3 tidy.py "/Volumes/Movies" --no-check-subs                  # only the tidying
python3 subcheck.py film.srt                                       # one subtitle file
```

`--inside` pulls each text subtitle track out of the video to look at it, which means reading the whole video: a
minute or two an episode over a network drive. The broken-word and "l" checks are for English subtitles only.

### Putting the notes inside the film

`<video>.notes.ass` beside the video is all VLC needs. To have the notes travel with the film itself (one file to
copy or share, or a device that doesn't read subtitle files beside a video), `embed.py` adds them to an `.mkv` as
one more subtitle track, called "Context Notes". Nothing is re-encoded, so it costs nothing and keeps the notes'
colours, positions and fades.

```bash
python3 context_notes.py "film.mkv" --embed          # after the notes are written (or already done)
python3 embed.py "film.mkv"                          # a film that already has a .notes.ass
python3 embed.py "film.mp4" --convert                # an .mp4: make an .mkv first (the .mp4 goes to context-notes-files/originals)
python3 embed.py "/Volumes/Movies" --recursive       # every .mkv with a .notes.ass under a folder
python3 embed.py "/Volumes/Movies" --dry-run         # only list what it would do
python3 embed.py film.mkv --default                  # play with the notes on (otherwise: pick the track)
python3 embed.py "/Volumes/Movies" --delete-backups  # free the space the kept originals take
```

- It builds a new file in the film's `context-notes-files` folder, checks it (same length, same tracks, chapters and
  fonts, plus the new one), then swaps it in. Your original stays there as `<film>.original.mkv` until you delete
  it. It needs about the film's size in free space while it works.
- Existing subtitle tracks, chapters and fonts are kept. If the notes change later (a rebuild, or a new
  `--reading-speed`), run it again: it replaces its own track and never adds a second.
- `.mp4` files are left as they are unless you add `--convert`: MP4 can't hold these subtitles without losing their
  styling, so `--convert` rewrites the film as an `.mkv` first. The `.mp4` is kept in `context-notes-files/originals/`, the
  film's name changes, and its `mov_text` subtitles become SRT. Media servers may list it as a new film. A phone's or
  camera's timecode track (a data track an MKV can't hold) is left out, and the run says so. Notes that only cover the
  first part of a film (`--limit`) aren't embedded.
- Each run states the time it takes (a rough range, from a typical NAS's read and write speed), the space it needs, and the
  copy it keeps. No Claude or API calls are made. The app's Embed dialog lists only films whose notes are not yet inside.

### Plex and TV apps

The notes are an ASS subtitle track, and they look as designed in any player that draws ASS itself: VLC, mpv, Kodi,
Plex HTPC and the Plex desktop apps, Infuse. A TV's own Plex app can't, so Plex does one of two things, and neither
is good:

- With "burn subtitles" on, Plex renders the notes into the picture at the **video's own size**, so on a 720x400
  DVD-era episode the notes come out soft once the TV scales it up. A 1080p copy fixes that (keep burn-in on; the
  Plex server transcodes each play).
- With it off, Plex turns the ASS into plain text: no boxes, colours or layers, and most TV apps show one line at a
  time, so notes fight with the dialogue.

Putting the notes inside an `.mkv` doesn't change this: the track is still ASS. `--status` and the app say when a
video is below 1080p, so you know before watching it on a TV.

**A new copy of a film you already have notes for** (a 1080p one, say) never has quite the same timing: a DVD rip
and a WEB-DL start at different moments, and one often has an ad-break bumper or a few seconds of credits the other
cut out. Put the new copy in place under the same file name and run `context_notes.py "<the video>" --resync`: it
re-times the notes' subtitles to the new copy with speech recognition (local, free, a minute or two per episode),
moves each on-screen note as the lines around it moved, keeps the old notes file and subtitles as `.bak`, and
rebuilds the `.ass`, with nothing sent to Claude. If only the file type changed (`.mp4` to `.mkv`), it offers to
rename the video's `context-notes-files` folder to match. Without faster-whisper it can only measure a constant shift from
the sound, which a laugh track hides (about ±1 s), so install it for sitcoms. Afterwards, check a few notes by eye
or run `--check-alignment`.

### Which film: IMDb and TMDB ids

`film_ids.py` finds which film or episode each set of notes is for, and records its IMDb and TMDB ids. It's the first
step towards sharing notes (see the [roadmap](ROADMAP.md)): an id says which film a notes file belongs to, whatever
its file is called.

```bash
python3 film_ids.py "/Volumes/Movies" --dry-run     # list what it finds for every film with notes; change nothing
python3 film_ids.py "/Volumes/Movies"               # then write them (it asks first; --yes doesn't)
python3 film_ids.py film.mkv --imdb tt0079470       # you know the film: say so (TMDB's id is looked up)
python3 film_ids.py "/Volumes/Movies" --offline     # only what's on this computer
```

It looks in the file and folder names first (`{imdb-tt0079470}`, `[tmdbid-583]`, as Plex, Jellyfin, Radarr and
Sonarr name them), then an `.nfo` file beside the video, then the video's own tags, then OpenSubtitles.com if you've
saved a login (`find_subs.py --set-opensubtitles`; searching uses none of its daily downloads). On OpenSubtitles it
tries the file's fingerprint first: subtitles made for this exact file, so it's the right film. A search by title is
used by itself only when exactly one film fits the title and year (or the show, season and episode); otherwise it
asks which, and `--yes` skips that film.

It writes `ids` into the notes file (see [docs/notes-format.md](docs/notes-format.md)) and a line in the header of
the `.notes.ass`, the Behind the Scenes `.ass` and the Plex copy, such as `; Film: imdb tt0079470, tmdb movie/583`.
Each file is kept as a `.bak` in the film's `context-notes-files` folder first. The notes don't change, so nothing needs a
rebuild; later rebuilds keep the line, and a film with its notes inside it (`embed.py`) stays current. It never
changes a video or a subtitle file. What it sends to OpenSubtitles: the fingerprint (a number made from the file's
size and its first and last 64 KB), and the title, year, season and episode from the names.

### Behind the Scenes: how a film was made

For a film you already know, a second track of notes, like the trivia track on a special-edition DVD: the stunt where
the actor broke two toes and the take was kept, who's in a cameo, what changed from the book, how an effect was done.
It's its own file, `<video>.behind-the-scenes.notes.ass`, beside the context notes, so you choose one or the other in the
player (and both go inside an `.mkv` with `--embed`).

```bash
python3 context_notes.py "film.mkv" --behind-the-scenes                       # look it up, then write the notes
python3 context_notes.py "film.mkv" --behind-the-scenes --spoilers leave-out  # without the notes that give away the plot
python3 context_notes.py "film.mkv" --behind-the-scenes --research-again      # a new look-up, then new notes
python3 research.py "film.mkv" --list-audio                                   # the film's audio tracks, numbered
python3 research.py "film.mkv" --commentary 3                                 # use track 3 as a commentary
```

1. **The look-up** (`research.py`). Behind-the-scenes stories are where Claude's memory is least reliable and trivia
   sites are full of myths, so the notes aren't written from memory. First, if the film has a commentary track (an
   audio track whose title says "commentary", or the one you name), it's transcribed on your computer (free, but slow)
   and Claude picks out the stories, each timed to when it was said. Then
   Claude searches the web and keeps only facts it found a source for: interviews, the film's own extras, books,
   reputable articles. Each fact says where in the film it belongs, its source, how sure Claude is, and whether it
   gives away the plot. The result is `facts-<video>.json` in the film's working folder; open it to see every source.
   On your plan, Claude Code may only search and read web pages (no files, no commands); with API credits it's the
   API's web search tool, about 1 cent a search on top of the tokens. The run shows the estimate and asks first.
2. **The notes.** The subtitles go to Claude with the fact sheet, and each fact is placed on the line where its moment
   is. Nothing outside the sheet is added: a note that tells no fact from it is left out.
3. **The frames.** Facts whose moment has no dialogue (a scream, a stunt, a set) are placed by looking at the frames,
   and the notes are checked against the picture. `--no-refine` skips this, as for the context notes.
4. **The build.** `<video>.behind-the-scenes.notes.ass`, with no Plex copy (that name is the context notes').

**Spoilers.** A note that gives away something later in the film (or in a sequel) is marked `(spoiler)` on screen.
Facts about the real world, like an actor's later life or who was cast, never count. Whether they're shown is
decided at the build, so changing it later is free (only the `.ass` is rebuilt): `--spoilers include` (the default),
`leave-out`, or `ask` (once per film; the answer is kept). The default for every film is in Settings.

**In VLC**, the extension loads both: the context notes are shown, and the Behind the Scenes notes are a second
subtitle track (switch with Subtitle, Sub Track). Its topic boxes cover the new kinds of notes too: "How it was made",
"Casting, cameos & easter eggs" and "Goofs & myths". Update the extension once (Settings in the app offers it) to get
this; an older copy still finds and shows the context notes.

Not yet: the Behind the Scenes track in a Claude Code conversation (`/notes`).

### `context_notes.py`

```bash
python3 context_notes.py PATH                  # a video, or a folder of videos (--recursive for subfolders)
python3 context_notes.py PATH --status         # done / to do, per video
python3 context_notes.py PATH --limit 5:00     # first 5 minutes only (also 300, 5m, 1:30:00)
python3 context_notes.py PATH --film-language fr       # see "Films not in English" below
python3 context_notes.py PATH --show "The IT Crowd"    # name used in the titles Claude sees (default: from the folders)
python3 context_notes.py PATH --no-refine      # skip the video-frames step
python3 context_notes.py PATH --redo           # write the notes again (the old file is kept as .bak)
python3 context_notes.py PATH --resync         # the video was swapped for another copy (a 1080p one, say):
                                               #   move the notes to fit it and rebuild; free (see "Plex and TV apps")
python3 context_notes.py PATH --yes            # don't stop to ask anything
python3 context_notes.py PATH --yes-to-all     # yes to the questions about the work; sending still asks
python3 context_notes.py PATH --reading-speed 120      # notes stay up longer (0.5 s a word); free for finished videos
python3 context_notes.py PATH --note-background none   # no box behind the notes (also: dark, see-through, the default)
python3 context_notes.py PATH --note-opacity 50        # a more solid see-through box (0 invisible, 100 solid; default 30)
```

What it decides for you:

- **Which subtitles.** `<video>.srt`, `<video>.en.srt`, `<video>.English.srt` and so on beside the video; a re-timed `<video>.aligned.srt` (in its `context-notes-files` folder) if one was made; otherwise the text track inside the video.
- **Sync.** If the subtitles are early or late by a constant amount, the offset goes into the notes file. If the timing drifts (a different cut or release), it offers to re-time them with `analyze.py --align`, carry on, or skip.
- **Title.** `IT Crowd/Season 1/S01E03 Fifty Fifty.mp4` becomes "IT Crowd - S01E03 Fifty Fifty", so the title always matches the file.
- **What's left.** Notes written? Refined? `.ass` older than the notes, or built with a different look? Notes made with `--limit` when you now want the whole thing? It runs only what's missing. When only the `.ass` is behind, it's rebuilt for free; nothing is sent to Claude and no API key is needed.

### Testing on part of a film: `--limit`

`--limit 5:00` works on `context_notes.py`, `analyze.py` and `make_ass.py --generate/--refine`. Only the first five minutes of dialogue are sent to Claude, and the soundtrack check, frames and `--align` speech recognition stop at five minutes too, so a test costs a few cents and a minute or two. The notes file records the limit; a later full run notices and offers to add the rest. Adding to them keeps the notes you have and sends only the lines after the limit, and the frames step then looks at only the rest of the video; or start again, which sends everything (the old file is kept as `.bak`). By hand: `make_ass.py film.srt --generate --extend`. A limited `--align` writes `<name>.aligned.first300s.srt`, so it is never mistaken for a full alignment.

### Films not in English

```bash
python3 context_notes.py "Amélie.mkv"                # audio tagged French? it notices. Otherwise:
python3 context_notes.py "Amélie.mkv" --film-language fr
python3 make_ass.py film.en.srt --generate --film-language fr --original-subs film.fr.srt     # by hand
```

By default you watch with the film's **own-language subtitles** (`film.fr.srt`, or the French track inside the video) and the notes, written in English, explain only what a good non-native reader would miss: idioms and set phrases, false friends, slang and regional speech, **register** (tu/vous, du/Sie, tú/usted and what a switch means), how strong an insult really is, references any native viewer would get, and untranslated text on screen. Notes quote the French exactly (so they attach to the right line) and explain it in English; whole lines are never translated. New categories: `Translation`, `Register`, `Slang`, `Dialect`, `On-screen text`.

**Notes from the French, English subtitles on screen:** add `--show-subs en`. The notes stay exactly where they were found in the French; only the subtitles at the bottom change, so if the notes already exist this just rebuilds the `.notes.ass` (no API cost). The choice is remembered in the notes file, and `--show-subs fr` switches back. Before using the English file it's compared with the corrected French subtitles and shifted if needed. By hand: `make_ass.py film.fr.srt notes.json --video film.mkv --display-subs film.en.srt`.

The notes themselves are in English; `--notes-language Spanish` (or any language) writes them in another.

Want Claude to work *from* the English subtitles instead? `--subs-language en` uses `film.en.srt` and also gives Claude the French lines alongside, so it can point out what the translation loses.

### Subtitles that are early or late

```bash
python3 analyze.py film.fr.srt --video film.mkv --shift auto     # measure against the soundtrack, write film.fr.aligned.srt
python3 analyze.py film.fr.srt --shift -2.5              # you know the offset: every line 2.5 s earlier
python3 analyze.py film.fr.srt --video film.mkv --shift -2.5     # ...and check the result against the video
```

The corrected copy is `<name>.aligned.srt`, in the video's `context-notes-files` folder; your original is never changed, and `context_notes.py` picks the corrected copy up automatically (it also runs `--shift auto` itself when it finds a constant offset). If the offset changes through the film (a different cut), a single shift can't fix it: use `--align`.

`analyze.py --align --film-language fr` re-times French subtitles with French speech recognition (multilingual `small` model by default). Re-timing only works for subtitles in the language being spoken, so English subtitles for a French film can't be re-timed this way; look for a set made for your release.

### `make_ass.py`

```bash
python3 make_ass.py episode.srt                # first run: creates a blank notes file to fill in
python3 make_ass.py episode.srt notes.json --video episode.mp4     # -> episode.notes.ass
                                                            #    and episode.en.ass, the same file named so Plex lists it as
                                                            #    'English (ASS)' instead of 'Unknown' (--no-plex-copy: skip)
                                                            #    UNFINISHED: Plex doesn't always pick the label up
python3 make_ass.py episode.srt notes.json --layout stack  # notes in one column instead of split left/right
python3 make_ass.py episode.srt notes.json --note-background none  # what's behind the notes: see-through (default), dark, none
python3 make_ass.py episode.srt notes.json --note-opacity 50       # how solid the see-through box is, 0 to 100 (default 30)
python3 make_ass.py episode.srt notes.json --report        # how crowded each layout would be
python3 make_ass.py episode.srt --generate [--title ... --audience ... --notes-language ...]
python3 make_ass.py episode.srt --refine --video episode.mp4 [--frames dense] [--assume-synced]
python3 make_ass.py episode.srt --generate --limit 5:00        # first 5 minutes only
python3 make_ass.py episode.srt --generate --estimate-only     # size and cost only: nothing sent, nothing written
python3 make_ass.py episode.srt --generate --extend            # notes made with --limit: keep them, write the rest
python3 make_ass.py film.en.srt --generate --film-language fr --original-subs film.fr.srt
python3 make_ass.py --set-api-key
```

`--generate --offset 0.88` also records the offset in the notes file, so later rebuilds line up without it.

`--generate` and `--refine` print a size and cost estimate and ask before anything is sent (`--yes` skips the question). `--estimate-only` prints the estimate and stops. Nothing is sent, no API key is needed, and no notes or `.ass` are written (`--refine` still analyses the video and keeps that for the real run). Both keep backups: the old notes file as `.bak`, and `--refine` also keeps the previous `.ass` and writes a plain-text report of every change.

`--refine` checks the subtitle sync first. If it cannot measure one constant offset (subtitles from a different cut, say), it falls back to *visual-only* notes rather than guessing. Fix the subtitles with `analyze.py --align` and pass the aligned SRT, or use `--assume-synced` if you know they are right. It also refuses to run if the file names suggest the video is a different episode from the notes.

### `analyze.py`

```bash
python3 analyze.py episode.srt                 # numbered transcript
python3 analyze.py episode.mp4                 # extract embedded subtitles + transcript
python3 analyze.py episode.srt --video episode.mp4     # sync check, loud moments, contact sheets
python3 analyze.py episode.srt --video episode.mp4 --align   # re-time subtitles to this video (faster-whisper)
python3 analyze.py episode.srt --video episode.mp4 --frames none   # sync check only (fast)
python3 analyze.py film.mkv --sub-lang fr      # extract the French track -> film.embedded.fr.srt
python3 analyze.py film.fr.srt --video film.mkv --align --film-language fr --limit 5:00
```

The soundtrack measurement is cached in the video's `analysis` folder (`context-notes-files/<video>/analysis/`), so `--refine` after a sync check doesn't decode the audio a second time.

### No subtitles?

`context_notes.py` looks further when there is no `.srt` beside the video and no text track inside it (or run
`find_subs.py film.mkv --lang de` yourself): a `Subs/` or `Subtitles/` folder (`Subs/2_English.srt`,
`Subs/<film>/English.srt`), and `.srt` files beside it named for the same film but not exactly like it. Then
OpenSubtitles.com, once you've saved a free login with `find_subs.py --set-opensubtitles` (stored in
`~/.config/context-notes/opensubtitles.json`, mode 600); a file uploaded for your exact release comes first, since
its timing will match. Last, it offers to write subtitles from the soundtrack with speech recognition
(`<film>.<lang>.transcribed.srt`, in the video's `context-notes-files` folder). Whatever it finds is copied beside the
video, where your player finds it too; nothing is moved.

### Repeated notes

A film's notes are written in parts, so the same idiom or person can get explained twice. `make_ass.py` leaves a
note out of the `.ass` when an earlier one already explained the same thing, and lists what it left out. The notes
file isn't changed: `--keep-duplicates` builds with everything, `"keep": true` keeps one note, and
`python3 dedupe.py notes.json` shows the repeats and near-misses. Running gags, setups and payoffs are never treated
as repeats. `--refine` works through the video a few minutes at a time, and each stretch is told what earlier notes
already explain, so it doesn't explain them again.

### How long notes stay up

Each note gets 2 s to be noticed plus its words at 0.4 s a word (150 a minute), between 6 and 24 s. A note that appears while earlier notes are still up stays longer, by half of each earlier note's time (never more than 45 s). `make_ass.py ... --timing-report`
shows how many seconds a word each note gets, which ones the 24 s ceiling cuts short, and how fast the film's own
subtitles go for comparison. Change it per film with `--reading-speed 180`, `--note-max 30`, `--note-min`,
`--note-settle`; the values are remembered in the notes file, so later rebuilds keep them.

### What's behind the notes

`--note-background` (on `make_ass.py` and `context_notes.py`, and "Behind the notes" in the app) picks the box:
`see-through` (the default), `dark` (the look before 0.2.0, about 80% solid) or `none` (no box; the text gets a
thin dark outline and a soft shadow, like the dialogue). `--note-opacity` ("How solid the box is" in the app) sets
the see-through box from 0 (invisible) to 100 (solid); the default is 30. Both are remembered in the notes file, as
`note_background` and `note_opacity`. A faint box can make light text harder to read over bright scenes; raise it a
little if so.
Each `.ass` records how it was built in a `; Look:` line at the top, and `context_notes.py` rebuilds a finished
video's `.ass` when that line is missing or differs from what you asked for. So the first run after updating rebuilds
each finished video once, for free. Options given only to `make_ass.py` by hand (`--layout stack`,
`--keep-duplicates`) aren't remembered; give them again if you used them.

Before a rebuild the app shows what will change: the box, the opacity and the speed now and after, the subtitles,
and the files written (`context_notes.py --preview-rebuild` gives the same list in Terminal). Every rebuild keeps the
`.notes.ass` it replaces as `<name>.notes.ass.bak`, then `.bak2` and so on, in the film's context-notes-files folder, so an
older look can always be found again. The same dialog can also put the new notes inside the `.mkv` afterwards.

### Checking every note's timing

```bash
python3 context_notes.py film.mkv --check-alignment         # also works on a film that's already done
python3 align_check.py film.mkv film.de.srt                 # by hand; the film's notes file is found for you
python3 align_check.py film.mkv film.en.srt --original-subs film.de.srt --film-language de
python3 align_check.py film.mkv film.de.srt --fix           # -> film.de.aligned.srt, stretches that were out moved
```

The sync check fixes one offset for the whole film. This goes note by note: it finds the words of the lines in the
10 s before each note (`--window 5` for less) in a speech-recognition transcript of the soundtrack, and reports the
stretches where those lines are more than 0.7 s early or late. English subtitles on a German film are measured
through the German ones. The transcript is made once (slow: very roughly a tenth of the running time) and shared with
`analyze.py --align`. The note-by-note table is in `context-notes-files/<video>/analysis/alignment.txt`.

### Notes file format

A notes file is JSON: a title, an audience, and a list of notes. A note attaches to a line by quoting it, so the same notes survive a different release of the episode. Full reference, including visual notes, timing options and categories, in [docs/notes-format.md](docs/notes-format.md). A small example:

```json
{
  "title": "Show - S01E01",
  "audience": "Fluent in American English",
  "notes": [
    {"match": "taking the mickey", "category": "British English",
     "text": "To “take the mickey” is to tease someone. Mildly cheeky, never harsh."},
    {"at_video": "00:14:33,000", "kind": "visual", "category": "Visual gag",
     "text": "The sign behind him reads ..."}
  ]
}
```

## Using it with Claude Code

This folder is also a Claude Code project. Run `claude` in it and:

- `/notes "<film>.mkv"`: Claude Code writes the dialogue notes itself, in the conversation, on your Claude plan. A
  note-writer agent (Opus) takes the film one part at a time; the result goes through `chat_notes.py collect`, then
  the `.ass` is built and checked for repeats and timing. (`context_notes.py` and the app also use your plan by
  default, through Claude Code in the background; `/notes` is for watching it work part by part.)
- `/refine "<film>.mkv"`: the frames step the same way, one stretch of the video at a time. A frame-reviewer agent
  (Opus) opens each contact sheet, adds notes about what's on screen and fixes the dialogue notes the frames show to
  be wrong; `chat_notes.py collect-frames` then applies its replies exactly as `--refine` would (backups, a report of
  every change, and it picks up where it stopped). Handy for trying settings on a show as you go.
- `/check "<film>.mkv"`: subtitles found and synced, every note's timing checked, fixes offered.

`CLAUDE.md` holds the project's rules and what it has learned so far (benchmark results, defaults, pitfalls), for
Claude Code and for people. The agents are in
`.claude/agents/`; edit the `model:` line to change which Claude each one uses.

## Running it from another program

`app.py` is one such program. A program that starts the scripts with the
environment variable `CONTEXT_NOTES_UI=json` gets every question, hidden prompt, cost estimate and progress report as
a line of JSON on stdout, and answers on stdin. It cancels a run the way Ctrl-C does. Without that variable, nothing
changes. Details and the list of questions are in [docs/gui-protocol.md](docs/gui-protocol.md).

Stopping part-way, with Ctrl-C, a GUI's Cancel or an API error, is safe. The notes Claude has already written, and
a refine's changes so far, are kept. So is everything up to the last finished request when a run ends with no
warning at all (the window closed, the computer lost power): what's done is saved after every request. The next run
asks whether to pick up where it left off; that's the default, so nothing you've paid for is sent twice. No file is
ever left half-written.

## VLC extension

Copy `vlc/context_notes.lua` into VLC's extensions folder, restart VLC, then choose **VLC → Extensions → Context Notes**.

| OS | Folder |
|---|---|
| macOS | `~/Library/Application Support/org.videolan.vlc/lua/extensions/` |
| Linux | `~/.local/share/vlc/lua/extensions/` |
| Windows | `%APPDATA%\vlc\lua\extensions\` |

The extension looks for `<video name>.notes.ass` beside the video and gives you checkboxes for each kind of note.
A film with Behind the Scenes notes (`<video name>.behind-the-scenes.notes.ass`) gets them too, as a second subtitle
track to switch to (Subtitle, Sub Track); the same checkboxes filter both. It has mainly been tried on macOS; reports from other systems are welcome. The `.notes.ass` file also works in any player without the extension, with every note shown.

## Your Claude plan or API credits

**The plan (the default).** With a Claude Pro or Max plan, the notes are written through
[Claude Code](https://claude.com/claude-code) in the background, one request per part (`claude -p`), with no API
credits. Install Claude Code and sign in once: in the app, Settings, "Sign in to Claude Code…" (it shows a link to
open and a box for the code that page gives), or by running `claude` in Terminal. The link can be opened on another
computer, so the account's owner can sign in there and send the code back; the code only works for that one sign-in.
If the app can't find Claude Code (it looks on the PATH and in the usual install folders), put its path in "Where
Claude Code is". Each request is kept small and closed off:

- It can't use an API key: `ANTHROPIC_API_KEY` (and the other ways of signing in) are taken out of what it sees, so it
  only ever uses your Claude account. If Claude Code is signed in with an API key, it isn't used at all.
- The dialogue notes get no tools. The frames step gets only Read, for the folder of contact sheets, and opens each
  sheet itself.
- It runs in the notes' folder with Claude Code's extras off (`--safe-mode`: no CLAUDE.md, hooks, MCP servers or
  plugins), and keeps no session.
- Each request also carries about 15,000 tokens of Claude Code's own (mostly cached) context, so a short part costs
  the plan more than its text alone would.

**When the plan can't go on**: the 5-hour session is at 90% (when Claude Code's status line has given a reading; see
below), the plan's limit is reached, or Claude Code isn't installed or signed in.

- If API credits are allowed for the run, it carries on with them, up to that much for the whole run (every film
  and step in it): `--api-fallback 5`, or "Use API credits when the plan runs out, up to $5 a run" in the app's
  Settings (and beside the run options, for one run).
- Otherwise it asks (in Terminal, or in the app) whether to carry on with API credits, saying what the rest would
  cost and how much credit is left. With `--yes`, or when nobody can be asked, it stops instead. Either way what was
  written is kept, and running the same command again picks up where it stopped.

**Keeping to the plan's limits** (from the command line, Settings, Claude, or the run options for one run):

- `--week-stop-at 90` (the default): stop starting requests once the plan's weekly limit is 90% used, so Claude is
  still there for other things until the week resets. What's written is kept; a folder run ends there rather than
  doing each remaining video's local work only to stop. `100` leaves it to the plan's own limit.
- `--session-stop-at 90` (the default): stop starting requests once the plan's 5-hour session is 90% used. What's
  written is kept, and the next run picks up. `100` leaves it to the plan's own limit.
- `--wait-for-reset`: when the 5-hour session reaches its stop (or the plan says its session limit came first), wait
  until the session resets (a minute after its reset time) and carry on, instead of stopping. For long runs nobody
  is watching. Ctrl-C or Cancel stops the wait, keeping what's written. The week is never waited out.
- `--pace 60` (`context_notes.py`, several videos): start each video that needs Claude at least 60 minutes after the
  last one started. Finished videos and rebuilds aren't waited for. Spreads a series over the plan's sessions.
- `--at-once 3` (`context_notes.py`, several videos, only with `--yes` or in the app's queue): work on 3 videos at
  the same time, 10 at most. The default is from Settings: 1 (one after another) unless "Work on several videos at
  once" is on. Each video is a run of its own, so the parts of one video still go in order, each video picks up
  where it stopped as usual, and every line says whose it is (`[2] ...`). It uses your plan, or API credits with
  `--route api`, that many times as fast, and the stops are less exact: each video checks the limits before each
  request, but the requests the others have already sent still finish. Once the plan can't go on, no more videos
  are started. Without `--yes` it says so and goes one at a time, because several videos can't ask their questions
  at once.

**API credits from the start**: `--route api`, or "API credits" in Settings. API usage is billed to your Anthropic
account, separately from a Claude plan.

- See [Credit and session use](#credit-and-session-use) for a running total and an estimate of the credit left.
- The key is read from `--api-key-file`, then `~/.config/context-notes/api-key` (or `$XDG_CONFIG_HOME/context-notes/api-key`), then the `ANTHROPIC_API_KEY` environment variable as a fallback. The file must be readable only by you; `--set-api-key` creates it that way.
- Rough costs at the list price of the default model (Opus): writing notes (`--generate`) is a few cents to about
  10 cents an episode; `--refine`, which sends images, about 20 to 50 cents. Sonnet ("Cheaper") is about half. The
  tool shows an estimate and asks before sending. Prices change; check [Anthropic's pricing page](https://platform.claude.com/docs/en/about-claude/pricing).

## Credit and session use

`usage.py` keeps two meters, because the two kinds of use work differently.

**API credit.** Anthropic gives programs no way to ask "how much credit is left?", so this is an estimate: tell it
what Billing in the Anthropic console shows once, and it subtracts what this tool's own requests cost from then on.

```
python3 usage.py --set-balance 25.00        # once, and again after you top up (or to correct drift)
python3 usage.py --add-credit 20            # or just say how much you added
python3 usage.py                            # credit left, spending today / this month, the latest films, the session
```

- During a run, each request prints one line: `$0.03 (run $0.11, film $0.42) · about $17.82 left`. The plan line before
  the cost question says what's left and warns if the run may outspend it. When the film has had more than one step,
  the last line adds what the film has cost in all.
- Warns when the estimate drops below $2 (`--set-balance 25 --low 3` changes that).
- If the API itself says the credit has run out, the estimate is set to $0 at once and the message says where to add
  credit. Rerun the same command afterwards: what was written is kept and only the rest is sent.
- It leaves out anything else spent on the same account (other tools, other keys), so it drifts. Type the console's
  figure in again when it matters.
- A model whose price isn't in `claude_api.PRICES` is counted as "unknown", not as free.
- Requests on your Claude plan are in the ledger too (with their tokens and no dollars), and are left out of the
  credit estimate. Each one prints its tokens and, when there's a reading, how much of the 5-hour session is used.
- **It stops before the credit runs out.** Before each request it checks the estimate against what a request has
  cost so far in this run (or the plan's estimate, for the first). If the next one would take it under $0, it asks
  "Carry on anyway / Stop here" (once per run). With `--yes`, or when nothing can ask, it stops. What was written is
  kept; add credit (`--add-credit`) and rerun to pick up where it left off. With no balance set, it never stops a run.
- The ledger (`usage.jsonl`), the balance (`credit.json`) and the session reading (`session.json`) are kept beside
  your API key in `~/.config/context-notes/`. Nothing in them is secret, and the key is never written to them.

**Claude plan session.** The 5-hour and 7-day usage windows of a Pro or Max plan, which the `/notes` command uses,
are not visible to the API at all. Claude Code reports them to its status line, and `.claude/statusline.py` saves
what it hears. To switch it on, make `.claude/settings.local.json` (this is yours alone; git ignores it):

```json
{ "statusLine": { "type": "command", "command": "python3 \"/path/to/context-notes/.claude/statusline.py\"" } }
```

(On Windows: `python` instead of `python3`, and the path with `/` or doubled `\\`.)

Claude Code then shows `[Opus 4.5] 5h 42% (resets 8:10 PM) · 7d 18% · API ~$17.82`, `python3 usage.py --session`
prints the same reading in a sentence, and `/notes` repeats it after each part. Notes written on the plan in the
background bring a reading back with every request too (Claude Code reports the plan's windows with each answer), so
during those runs the meter and the 90% stop are current even with no Claude Code window open. In the app, clicking
the Plan meter gets a fresh reading at any time: one tiny request on your plan (Haiku, a word each way, plus Claude
Code's own context), no API credits. `python3 usage.py` also gives the
week: API spending over the last 7 days, the plan's 7-day figure, and how many 5-hour sessions the status line has
seen this week (and how full the busiest got); the app shows the same under Settings, "This week". The plan's
percentages cover everything on your plan, claude.ai chat included, but the session count only has the sessions the
status line was running for. The reading only moves while Claude
Code is open in this project; a window that has reset since the last reading is shown as reset, not as the old
percentage. This replaces any status line of your own for this project, and appears only with a Pro or Max plan,
after Claude's first reply.

**Pausing `/notes` and planning a film.** `/notes` does two more things with the session reading:

- Before each part it runs `python3 usage.py --session --stop-at 90`. At 90% or more of the 5-hour session it stops
  starting parts, says where it got to and when the session resets, and keeps the finished parts. Run `/notes` again
  after the reset. (`--stop-at` takes any percentage; a window that has already reset doesn't count.)
- It learns what a part costs. Around each part (or pair) it notes the session's percentage, and records how far it
  moved (`parts.jsonl`; a measurement is dropped if the window reset in between or the figure didn't move).
  Before a film it says, from the median of those, roughly how much of a session the film will take and how many
  parts should fit before 90% (`python3 usage.py --parts-estimate 12`). With nothing measured yet, it says so.

## Privacy

`--generate` sends the subtitle text to Claude (through Claude Code on your plan, or the Anthropic API). `--refine` also sends frames from your video as small JPEG contact sheets. The Behind the Scenes look-up (`research.py`) sends the film's title, running time and file name, and the transcript of any commentary track it uses, and Claude searches the web for the film. `tmdb.py` sends TMDB only your key, to test it. `film_ids.py` sends OpenSubtitles.com each video's fingerprint (a number made from its size and its first and last 64 KB) and the title, year, season and episode from its name, unless you pass `--offline`. In Terminal, nothing is sent to Claude until you answer the prompt (or pass `--yes`). In the app the cost is shown first and the run is sent after 10 seconds unless you press Don't send (Settings turns that off), and a run you put in the queue is sent without asking: adding it is your yes. Nothing else leaves your machine. The scripts use only the Python standard library for networking.

## Limitations

- **Notes are AI-written and can be wrong.** Medium- and low-confidence notes are marked "(less sure)". Treat them as a starting point, especially for historical claims, etymology and "who is this person" notes. Check anything you intend to rely on or teach.
- **Tuned for English-language material.** Foreign-language support (`--film-language`) is new and has been tried on a handful of French, German, Japanese and Korean films; expect the prompts to need tuning. Non-Latin-script subtitles are untested.
- **Frame sampling is coarse.** A sight gag between sampled frames can be missed.
- **Beta.** Interfaces and the notes format may still change between releases; see the [changelog](CHANGELOG.md).

## Please don't commit media

Do not add video files, full subtitle files, or generated `.ass`/transcripts of commercial shows and films to a public repository. They are copyrighted. The `.gitignore` here excludes the usual suspects, and the bundled example uses an invented scene written for this project. Sharing *notes* files (which contain your own commentary plus short quoted match phrases) is a grey area; when in doubt, share the commentary and leave the dialogue out.

Sharing notes more widely (a catalog or site of notes, and getting them into Plex, Jellyfin, Emby, Kodi or a NAS) is
planned, not built: see the [roadmap](ROADMAP.md).

## Project layout

The scripts sit at the top of the folder, so each one runs as `python3 <script>.py` with nothing installed as a
package. The folders:

| Folder | What's in it |
|---|---|
| `scripts/` | Windows: the installer (`install.ps1`), the updater (`update.bat`), the desktop shortcuts (`make-shortcut.bat`), long paths (`long-paths.ps1`) and `catch-up.bat` for copies that can't update themselves. `context-notes.bat`, which starts the app, stays at the top. |
| `gui/` | The app's page, in parts (`gui/README.md`). |
| `vlc/` | The VLC extension. |
| `docs/` | The app's protocol (`docs/gui-protocol.md`) and other references. |
| `examples/` | A made-up episode's subtitles and notes, to try a build with nothing else. |
| `samples/` | Finished notes for a few films and a short clip, to see what a run makes. |
| `tests/` | The tests (`pytest`): a fake Claude API and Claude Code, and short videos ffmpeg makes. |
| `bench/` | Comparing models and settings on the same films (it spends API credits). |

| File | What it does |
|---|---|
| `app.py` | The same workflow in your web browser, for anyone who'd rather not use Terminal: `python3 app.py`. The page is kept in parts in `gui/src` (see `gui/README.md`), joined on each request. |
| `context_notes.py` | **Start here** in Terminal. Runs the whole workflow for one video or a folder: finds the subtitles, checks sync (offers `--align` if needed), `--generate`, `--refine`, builds the `.ass`. Skips steps already done. |
| `analyze.py` | Prepares an episode: numbered transcript, pulls embedded subtitles out of an MP4/MKV, checks whether an SRT matches the video, finds loud moments with no dialogue, builds contact sheets, optionally re-aligns subtitles. |
| `make_ass.py` | Merges an SRT and a notes file into one `.ass`. Also the front door for `--generate` and `--refine`. |
| `generate_notes.py` | Has Claude write a first notes file from the dialogue. (Used through `make_ass.py`.) |
| `refine_notes.py` | Has Claude look at frames and loud moments to add visual/delivery notes, fix and retime existing ones. (Used through `make_ass.py`.) |
| `vlc/context_notes.lua` | VLC extension: loads the `.notes.ass` automatically and lets you switch note topics on and off. |
| `align_check.py` | Checks every note against the speech in the seconds before it; reports stretches that are out and can fix them. |
| `find_subs.py` | Finds subtitles for a video that has none beside it: `Subs/` folders, OpenSubtitles.com, or speech recognition. |
| `dedupe.py` | Lists notes that explain something an earlier note already did (the build leaves those out). |
| `chat_notes.py` | Write the dialogue notes in a claude.ai chat or with Claude Code (your subscription) instead of the API. |
| `languages.py` | Language codes and names shared by the scripts (`fr`, `fre`, `French` are all French). |
| `make_venv.py` | Makes this folder's `.venv` with the Python in `.python-version` and installs `requirements.txt` into it (`--dev` adds `requirements-dev.txt`). |
| `tidy.py` | Moves the working files earlier versions left beside your videos into their `context-notes-files` folders (see [Where the files go](#where-the-files-go)). |
| `subcheck.py` | Looks for damaged subtitles: mangled characters ("Î½" for "v", "Ã©" for "é") and text-recognition mistakes ("l told you", "g reat"). Reports only; every run and `tidy.py` use it too (see [Damaged subtitles](#damaged-subtitles)). |
| `embed.py` | Puts a film's notes inside the `.mkv` as a subtitle track, for films that already have a `.notes.ass` (see [Putting the notes inside the film](#putting-the-notes-inside-the-film)). |
| `film_ids.py` | Finds which film or episode each set of notes is for (its IMDb and TMDB ids) and writes them into the notes file and the `.ass` header (see [Which film: IMDb and TMDB ids](#which-film-imdb-and-tmdb-ids)). |
| `cleanup.py` | Gives a film or TV library standard names, the way Plex and Jellyfin name them (`Title (Year) {tmdb-N}/...`, `Show (Year)/Season 01/Show (Year) - s01e01 - Title`): lists what it would rename, what moves along (subtitles, notes, the context-notes-files folder), what to decide by hand and the clutter, asks, then renames. Nothing is deleted; clutter goes to `context-notes-files/removed/`; every change goes in an undo log (`--undo LOG` puts it all back). `--dry-run`, `--only TEXT`, `--skip TEXT`, `--set-title TMDB_ID TITLE`, `--language de-DE`, `--offline`. Episode numbers are checked against TMDB by title; anything unsure, locked or still copying is left for you to decide. |
| `tmdb.py` | Saves and tests your TMDB (themoviedb.org) key: `python3 tmdb.py --set-key` (asked for, hidden), `--test`. The app's Settings has the same. TMDB gives the library cleanup titles in your language and episode titles. |
| `research.py` | Looks a film up for its Behind the Scenes track: its commentary tracks, if any, and the web, with a source for every fact (see [Behind the Scenes](#behind-the-scenes-how-a-film-was-made)). |
| `scan_ass.py` | Reads a `.notes.ass` back: what it was built with (its `; Look:` line) and the notes in it. |
| `workfiles.py` | Where each script puts a video's working files, and finds them again. |
| `prompts.py` | How the scripts ask questions: in Terminal as usual, or answered by another program such as a GUI ([docs/gui-protocol.md](docs/gui-protocol.md)). |

The shared code the scripts above are built from (none of these are run on their own):

| File | What it holds |
|---|---|
| `claude_api.py` | The Claude API: the key, sending a request (with retries), prices and image sizes. |
| `claude_code.py` | Your Claude plan: one request through Claude Code in the background (`claude -p`), with no API key and no tools beyond reading the contact sheets (and web search for the Behind the Scenes look-up). Also whether Claude Code is installed and signed in. |
| `sending.py` | What `--generate` and `--refine` share: the plan or the API for each request (and moving to API credits when the plan runs out, if allowed), the estimate, the question before sending, and sending the parts one at a time while keeping what was written if a run stops. |
| `cli_common.py` | The options `context_notes.py` and `make_ass.py` share (the model, effort, `--limit`, and how the notes look), defined once, and the code that passes them from one script to the next. |
| `settings.py` | This install's defaults (the Settings page writes them; every script reads them). |
| `jobqueue.py` | The app's queue: runs lined up to go one after another, kept between starts. |
| `appversion.py` | Which version and build of Context Notes this is (the app shows it). |
| `usage.py` | The ledger of what each request cost, the credit estimate and the session meter. |
| `subtitles.py` | Reading and writing `.srt` files, and finding a note's quoted words in them. |
| `timecode.py` | Times: `1:02:03,500`, `5:00`, `5m` and the like, read and written. |
| `pythonpin.py` | The Python version `.venv` is made with (`.python-version`), and the note when a newer one starts the app. |
| `fileio.py` | Writing files all at once (so a stop never leaves half a file), backups, and the config folder. |

## Development

```bash
python3 make_venv.py --dev && source .venv/bin/activate   # or pip install -r requirements-dev.txt in your own environment
pytest          # no network, no API key, no real video needed (a fake API server and synthetic ffmpeg clips are used)
ruff check .
```

The VLC extension's tests run it in Lua 5.2 (VLC 3's), through `lupa`: `pip install lupa` to include them; without
it they're skipped.

Each script keeps only its own job; the shared pieces are in the second table above. A change to how the Claude
options work, for example, is made once in `cli_common.py` and both `context_notes.py` and `make_ass.py` get it.
Old names still work (`make_ass.write_text_safely`, `generate_notes.call_api` and so on point at the new places), but
new code should use the new modules. Patch the module a function lives in, not an old name for it: a test or the
benchmark that replaces `generate_notes.call_api` would no longer stop real requests, so `bench/bench.py` replaces
`claude_api.call_api`.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE).
