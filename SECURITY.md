# Security

## Reporting a problem

Please report security issues privately using GitHub's "Report a vulnerability" button on the Security tab (private vulnerability reporting), rather than a public issue.

## Things worth knowing

- **What is sent, and when.** Writing notes sends subtitle text (and, for the frames step, small contact sheets of video frames) to Claude: through Claude Code on your plan by default, or the Anthropic API. In Terminal it asks first. The app shows the cost and sends after 10 seconds unless you stop it (Settings turns that off); a run you put in the queue doesn't ask. README, "Privacy", lists everything else that leaves your computer (OpenSubtitles and TMDB look-ups).
- **The app (`app.py`)** is a web page served from your own computer. By default it listens on 127.0.0.1 only, makes a new random key at every start, and checks the `Host` and `Origin` of every request. `--hosted` lets other devices on your own network use it: it answers private address ranges only (plus any you `--allow`), on port 8229, with a key kept in `~/.config/context-notes/app-key`. The page travels over plain HTTP, so anyone who can watch that network can read the key; use it on networks you trust. Anyone with the key can start runs and move files in any folder you can reach, so treat the address like a password. Actions that touch the desktop, keys or logins only work in a browser on the computer running the app. `--public` drops the address rule and is meant only for a server behind your own HTTPS proxy with its own sign-in.
- **Keys and logins** live in `~/.config/context-notes/` (on Windows, `C:\Users\<you>\.config\context-notes\`): the Anthropic API key in `api-key`, the TMDB key in `tmdb.json`, and the OpenSubtitles login (password included, as plain text) in `opensubtitles.json`. On macOS and Linux the files are mode 600 in a mode 700 folder, and the tools refuse to use an API key file other users can read. On Windows they rely on your user profile's own protection. Never commit a key; `.gitignore` excludes `api-key`, `*.key` and `.env`.
- **Claude Code on your plan** runs in the background with its tools switched off, apart from reading the contact sheets in the video's working folder (and web search for the Behind the Scenes look-up). Subtitle files are untrusted text; the prompts tell Claude to treat them as data.
- The scripts run `ffmpeg`/`ffprobe` on files you give them. Treat video files from untrusted sources with the usual caution.
- `~/.config/context-notes/settings.json` holds this install's defaults and the starting folder you chose. It holds no keys or passwords; those stay in their own files.
- `~/.config/context-notes/probe-cache/` keeps `ffprobe`'s answers about your films (file paths, sizes, and track details such as titles and languages), so a file on a NAS is read once. Nothing in it is sent anywhere. Delete the folder to clear it.
- The Windows installer (`scripts/install.ps1`) installs with winget and, once, asks for administrator rights to switch Windows' long paths on (`scripts/long-paths.ps1`: one registry value). Say no and everything but videos with very long names still works.
