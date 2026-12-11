import json
import os
import subprocess

import pytest
import conftest
from conftest import make_srt, needs_ffmpeg, run_cli

import analyze
import make_ass


def test_hms_and_clean():
    assert analyze.hms(3725.4) == "1:02:05"
    assert analyze.hms(3725.4, frac=True) == "1:02:05.4"
    assert analyze.clean("<i>Hi</i>\n{\\an8}there") == "Hi / there"


def test_write_transcript(tmp_path, sample_srt):
    cues = make_ass.parse_srt(sample_srt)
    out = analyze.write_transcript(cues, tmp_path / "t.txt")
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "1 [0:00:03] Line 1 of the original test script"
    assert len(lines) == len(cues)


# ---------------------------------------------------------------- embedded subtitle helpers
@pytest.mark.parametrize("raw, expected", [
    ("[laughter]", ""),
    ("ROY: Have you tried that?", "Have you tried that?"),
    ("Hello (sighs) there", "Hello  there"),
    ("♪ theme music ♪", ""),
    ("- Yes?\n- (coughs)", "- Yes?"),
    ("Plain dialogue", "Plain dialogue"),
])
def test_strip_sdh(raw, expected):
    assert " ".join(analyze.strip_sdh(raw).split()) == " ".join(expected.split())


def _track(n, codec="subrip", lang="eng", title="", forced=False, sdh=False, default=False):
    return {"n": n, "codec": codec, "lang": lang, "title": title, "forced": forced, "sdh": sdh, "default": default,
            "text": codec in analyze.TEXT_SUB_CODECS, "image": codec in analyze.IMAGE_SUB_CODECS, "frames": ""}


def test_pick_track_prefers_english_full_dialogue():
    tracks = [_track(0, "hdmv_pgs_subtitle"), _track(1, forced=True), _track(2, sdh=True), _track(3),
              _track(4, lang="fre", default=True)]
    assert analyze.pick_track(tracks)["n"] == 3
    assert analyze.pick_track(tracks, wanted=4)["n"] == 4


def test_pick_track_with_only_pictures_returns_none_and_bad_number_exits():
    tracks = [_track(0, "hdmv_pgs_subtitle")]
    assert analyze.pick_track(tracks) is None
    with pytest.raises(SystemExit):
        analyze.pick_track(tracks, wanted=3)
    assert "IMAGE-BASED" in analyze.describe_track(tracks[0])


@needs_ffmpeg
def test_extract_embedded_subtitles_end_to_end(tmp_path):
    en = make_srt(tmp_path / "en.srt", n=3, text="[laughter] ROY: Line {i} here")
    de = make_srt(tmp_path / "de.srt", n=1, text="Zeile {i}")
    video = tmp_path / "ep.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=20:r=5",
                    "-i", str(en), "-i", str(de), "-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-metadata:s:s:1", "language=ger", "-t", "20", str(video)], check=True)
    tracks = analyze.subtitle_tracks(video)
    assert [(t["lang"], t["codec"]) for t in tracks] == [("eng", "mov_text"), ("ger", "mov_text")]
    out = tmp_path / "ep.embedded.srt"
    cues = analyze.extract_subtitles(video, analyze.pick_track(tracks), out, sdh=True)
    assert [c["text"] for c in cues] == ["Line 1 here", "Line 2 here", "Line 3 here"]
    r = run_cli("analyze.py", video, "--list-tracks")
    assert r.returncode == 0 and "mov_text, eng" in r.stdout
    r = run_cli("analyze.py", video, "--sub-track", 1)
    assert r.returncode == 0 and "Zeile 1" in (tmp_path / "ep.embedded.transcript.txt").read_text(encoding="utf-8")


@needs_ffmpeg
def test_video_without_subtitles_says_so(tmp_path):
    video = tmp_path / "plain.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=2:r=5",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True)
    r = run_cli("analyze.py", video)
    assert r.returncode == 1 and "no embedded subtitles" in r.stderr


# ---------------------------------------------------------------- frames for the frames step
@needs_ffmpeg
def test_frames_survive_a_repeated_keyframe_time(tmp_path):
    """Two keyframes 0.4 ms apart share a time once Matroska rounds them to the millisecond. The JPEG encoder refuses
    a frame that isn't later than the one before ("Invalid pts (9) <= last (9)"), which stopped the frames step on
    a film; with one encoder thread the old command failed here every time. Both frames are kept, with their times."""
    pytest.importorskip("PIL")
    video = tmp_path / "repeat.mkv"

    def make(sync):
        return subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                               "testsrc=duration=4:size=160x120:rate=5", "-vf",
                               "setpts='if(eq(N,10),PREV_INPTS+0.0004/TB,PTS)'", *sync, "-enc_time_base", "1/10000",
                               "-c:v", "libx264", "-g", "1", "-pix_fmt", "yuv420p", str(video)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = make(["-fps_mode", "passthrough"])
    if r.returncode and "fps_mode" in r.stderr:        # older ffmpeg
        r = make(["-vsync", "passthrough"])
    assert r.returncode == 0, r.stderr
    frames = analyze.run_ffmpeg_frames(video, tmp_path / "frames", dense=False)
    times = [round(t, 3) for t, _ in frames]
    assert len(times) == 20 and times.count(1.8) == 2 and times == sorted(times)


@needs_ffmpeg
def test_frames_stay_one_size_when_the_video_changes_size(tmp_path):
    """A video that changes size part-way (red 160x120, then blue 160x80): every frame comes out 480x360, and the
    later ones are blue to the bottom edge (stretched), not the old size read past the end of a smaller frame."""
    Image = pytest.importorskip("PIL.Image")
    parts = []
    for colour, size, start in (("red", "160x120", 0), ("blue", "160x80", 4)):
        part = tmp_path / f"{colour}.ts"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s={size}:d=4:r=5",
                        "-c:v", "libx264", "-g", "5", "-pix_fmt", "yuv420p", "-output_ts_offset", str(start),
                        "-f", "mpegts", str(part)], check=True)
        parts.append(part.read_bytes())
    joined = tmp_path / "joined.ts"
    joined.write_bytes(b"".join(parts))
    video = tmp_path / "resize.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(joined), "-c", "copy", str(video)], check=True)
    frames = analyze.run_ffmpeg_frames(video, tmp_path / "frames", dense=False)
    assert len(frames) == 8 and [t for t, _ in frames] == sorted(t for t, _ in frames)
    images = [Image.open(f).convert("RGB") for _, f in frames]
    assert {im.size for im in images} == {(480, 360)}
    r, g, b = images[-1].getpixel((240, 357))
    assert b > 180 and r < 70 and g < 70


# ---------------------------------------------------------------- sync check and loud moments
np = pytest.importorskip("numpy")


def _db(seconds, bursts):
    db = np.full(int(seconds * analyze.FPS_A), -90.0)
    for start, length in bursts:
        db[int(start * analyze.FPS_A):int((start + length) * analyze.FPS_A)] = -20.0
    return db


def _cues(n=24, spacing=6.0, first=3.0, length=2.5):
    return [{"n": i + 1, "start": first + spacing * i, "end": first + spacing * i + length, "text": "x"} for i in range(n)]


def test_sync_check_finds_constant_offset():
    cues = _cues()
    db = _db(160, [(c["start"] + 0.9, 2.0) for c in cues])
    sync = analyze.sync_check(db, cues, 160)
    assert sync["offset"] == pytest.approx(0.9, abs=0.1)
    assert "early" in sync["verdict"] and "--offset" in sync["verdict"]


def test_sync_check_reports_in_sync():
    cues = _cues()
    db = _db(160, [(c["start"], 2.0) for c in cues])
    assert analyze.sync_check(db, cues, 160)["verdict"] == "Subtitles look in sync."


def test_sync_check_flags_drift_and_wrong_cut():
    cues = _cues()
    drift = _db(160, [(3.9 + 6.4 * i, 2.0) for i in range(24)])
    assert "--align" in analyze.sync_check(drift, cues, 160)["verdict"]
    assert "different cut" in analyze.sync_check(_db(60, []), cues, 60)["verdict"]


def test_loud_moments_ignores_dialogue_and_finds_gaps():
    cues = _cues()
    db = _db(160, [(c["start"], 2.0) for c in cues] + [(66.2, 1.8)])      # an extra burst between lines
    moments = analyze.loud_moments(db, cues, 0.0)
    assert len(moments) == 1 and moments[0]["start"] == pytest.approx(66.2, abs=0.2)


# ---------------------------------------------------------------- aligning to a transcript
def test_align_finds_one_constant_shift():
    words = ["alpha", "bravo", "charlie", "delta", "echo"]
    cues = [{"n": i + 1, "start": 10.0 * i, "end": 10.0 * i + 3, "text": " ".join(f"{w}{i}" for w in words)}
            for i in range(8)]
    # the same words, 2.0 s later and spoken at about three a second
    asr = [{"s": 0, "e": 0, "t": "", "w": [[c["start"] + 2.0 + k * 0.33, 0, w] for k, w in enumerate(c["text"].split())]}
           for c in cues]
    assigned, segments, stats = analyze.align(cues, asr)
    assert stats["dropped"] == 0 and len(segments) == 1
    assert all(v == pytest.approx(2.0, abs=0.05) for v in assigned.values())


def test_write_srt_drops_unassigned_lines(tmp_path):
    cues = [{"n": 1, "start": 1.0, "end": 2.0, "text": "keep"}, {"n": 2, "start": 3.0, "end": 4.0, "text": "drop"}]
    out = tmp_path / "a.srt"
    analyze.write_srt(cues, {0: 0.5}, out)
    parsed = make_ass.parse_srt(out)
    assert [c["text"] for c in parsed] == ["keep"] and parsed[0]["start"] == pytest.approx(1.5)


def test_cli_transcript_only_and_help(tmp_path, sample_srt):
    r = run_cli("analyze.py", sample_srt, cwd=tmp_path)
    assert r.returncode == 0 and "Subtitles only" in r.stdout
    assert (tmp_path / "show.transcript.txt").exists()
    assert json.dumps(r.stdout)  # printable
    r = run_cli("analyze.py", sample_srt, "--align", cwd=tmp_path)
    assert r.returncode == 1 and "--align needs --video" in r.stderr


def test_a_damaged_package_says_so_instead_of_a_traceback(tmp_path, monkeypatch):
    """A folder left by an interrupted install imports as an empty package ("module 'numpy' has no attribute
    'frombuffer'" on Breaking Bad, 2026-10-30). need() says what happened and how to reinstall."""
    import sys
    (tmp_path / "halfgone" / "core").mkdir(parents=True)                  # no __init__.py: what pip leaves mid-way
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "halfgone", raising=False)
    with pytest.raises(SystemExit) as e:
        analyze.need("halfgone", "pip3 install halfgone")
    assert "'halfgone' is damaged" in str(e.value) and "--force-reinstall halfgone" in str(e.value)
    assert analyze.need("json", "") is __import__("json")                 # a real one is returned as before


def test_clearing_old_frames_survives_a_name_listed_twice(tmp_path, monkeypatch):
    """On a network share, a folder listed while its files are deleted named 000001.jpg again after it was gone
    (The Two Towers, 2026-11-08), and the FileNotFoundError stopped the frames step before anything was sent."""
    from pathlib import Path
    for k in range(1, 4):
        (tmp_path / f"{k:06d}.jpg").write_bytes(b"x")
    (tmp_path / "keep.txt").write_text("not a frame")
    real = Path.glob

    def twice(self, pattern, **kw):
        names = sorted(real(self, pattern, **kw))
        yield from names
        yield names[0]                                             # the share names the first file again

    monkeypatch.setattr(Path, "glob", twice)
    analyze.clear_frames(tmp_path)
    monkeypatch.undo()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.txt"]


# ---------------------------------------------------------------- awkward names, and a video that can't be read
def _clip(path, seconds=4):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=160x120:rate=5",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-g", "5",
                    "-pix_fmt", "yuv420p", *conftest.AAC, str(path)], check=True)
    return path


@needs_ffmpeg
def test_frames_from_a_video_with_a_percent_sign_in_its_name(tmp_path, monkeypatch):
    """The frames are written as %06d.jpg, and a "%" in the folder or video name ("100% Wolf (2020).mkv") was read
    as part of that pattern: "does not contain an image sequence pattern"."""
    pytest.importorskip("PIL")
    video = _clip(tmp_path / "100% Wolf (2020)" / "100% Wolf (2020).mkv")
    out = video.parent / "context-notes-files" / video.name / "analysis" / "frames"
    frames = analyze.run_ffmpeg_frames(video, out, dense=False)
    assert len(frames) == 4 and all(f.parent == out and f.exists() for _, f in frames)
    monkeypatch.chdir(video.parent)                                  # a relative name still finds the video
    from pathlib import Path
    assert len(analyze.run_ffmpeg_frames(Path(video.name), Path("frames %d"), dense=False)) == 4


@needs_ffmpeg
@pytest.mark.skipif(os.name == "nt", reason="Windows file names can't hold a colon")
def test_a_relative_name_with_a_colon_is_a_file_not_a_protocol(tmp_path):
    """ffmpeg and ffprobe read "Alien: Covenant.mkv" as protocol "Alien" ("Protocol not found") unless it's a full path."""
    _clip(tmp_path / "Alien: Covenant.mkv")
    r = run_cli("analyze.py", "Alien: Covenant.mkv", "--list-tracks", cwd=tmp_path)
    assert r.returncode == 0 and "0 subtitle track(s)" in r.stdout, r.stdout + r.stderr
    make_srt(tmp_path / "Alien: Covenant.srt", n=2, spacing=1.5, length=1.0, first=0.5)
    r = run_cli("analyze.py", "Alien: Covenant.srt", "--video", "Alien: Covenant.mkv", "--frames", "none", cwd=tmp_path)
    assert r.returncode == 0 and "Protocol not found" not in r.stdout + r.stderr, r.stdout + r.stderr
    assert (tmp_path / "context-notes-files" / "Alien: Covenant.mkv" / "analysis" / "report.txt").exists()


FAKE_FFMPEG = """import sys
sys.stdout.buffer.write(b"\\0" * 64000)          # two seconds of sound, then the read fails
sys.stderr.write("Error reading the file: Input/output error\\n")
sys.exit(1)
"""


def _failing_ffmpeg(tmp_path, monkeypatch):
    """ffmpeg, as analyze.py starts it, gives two seconds of sound and then stops with an error."""
    import sys
    fake = tmp_path / "fake_ffmpeg.py"
    fake.write_text(FAKE_FFMPEG)
    popen, run = subprocess.Popen, subprocess.run

    def swap(cmd):
        return [sys.executable, str(fake)] if cmd[0] == "ffmpeg" else cmd
    monkeypatch.setattr(analyze.subprocess, "Popen", lambda cmd, **kw: popen(swap(cmd), **kw))
    monkeypatch.setattr(analyze.subprocess, "run", lambda cmd, **kw: run(swap(cmd), **kw))


def test_a_soundtrack_that_stops_early_is_not_kept_as_the_whole_one(tmp_path, monkeypatch):
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"not read: ffmpeg is the stand-in")
    _failing_ffmpeg(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as e:
        analyze.soundtrack_db(video, None, tmp_path / "analysis")
    assert "couldn't be read to the end" in str(e.value) and "Input/output error" in str(e.value)
    assert "0:00:02" in str(e.value)                                 # how far it got
    assert not list((tmp_path / "analysis").glob("soundtrack*")) if (tmp_path / "analysis").exists() else True


def test_a_transcript_of_a_soundtrack_that_stops_early_is_not_kept(tmp_path, monkeypatch):
    import types
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"not read: ffmpeg is the stand-in")
    _failing_ffmpeg(tmp_path, monkeypatch)

    class Model:
        def __init__(self, *a, **kw):
            pass

        def transcribe(self, audio, **kw):
            return [], None
    real = analyze.need
    monkeypatch.setattr(analyze, "need", lambda name, how: types.SimpleNamespace(WhisperModel=Model)
                        if name == "faster_whisper" else real(name, how))
    cache = tmp_path / "transcript-base.en.jsonl"
    with pytest.raises(SystemExit) as e:
        analyze.transcribe(video, None, "base.en", cache)
    assert "couldn't be read to the end" in str(e.value) and not cache.exists()


def test_contact_sheet_labels_survive_a_font_that_only_knows_latin_1(tmp_path, monkeypatch):
    """With none of the fonts found, Pillow's built-in bitmap font is the last resort, and it raised
    UnicodeEncodeError on a subtitle line in Japanese (or with a curly quote)."""
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageFont
    bitmap = getattr(ImageFont, "load_default_imagefont", ImageFont.load_default)()
    monkeypatch.setattr(analyze, "find_font", lambda size: bitmap)
    frame = tmp_path / "000001.jpg"
    Image.new("RGB", (480, 360), (90, 30, 30)).save(frame)
    cues = [{"start": 0.0, "end": 5.0, "text": "こんにちは “world” café"}]
    sheets = analyze.contact_sheets([(1.0, frame)], cues, 0.0, tmp_path / "sheets")
    assert len(sheets) == 1 and sheets[0][0].exists()


def test_find_font_knows_the_usual_linux_places(monkeypatch):
    pytest.importorskip("PIL")
    from PIL import ImageFont
    asked = []
    for wanted in ("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf",
                   "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                   "/usr/share/fonts/noto/NotoSans-Regular.ttf"):
        monkeypatch.setattr(analyze.os.path, "exists", lambda p, wanted=wanted: p == wanted)
        monkeypatch.setattr(ImageFont, "truetype", lambda path, size, **kw: asked.append(path) or "font")
        assert analyze.find_font(14) == "font" and asked[-1] == wanted
