#!/usr/bin/env python3
"""
LyricPop - AI pop-up lyrics for vertical (TikTok) videos.

For every video in input/:
  1. pull the vocals out of the mix (Demucs)          - optional, see config.json
  2. hear the words + when each one is sung (Whisper)
  3. burn big pop-up words into the video (ffmpeg + ASS subtitles)

Results go to output/:
  <name>_lyrics.mp4    the finished video
  <name>.words.json    every word with its timing - fix typos here, put it in
                       input/ and the next run uses it instead of the AI
  <name>.ass           the subtitle file (opens in Aegisub / VLC)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
FONTS = ROOT / "fonts"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}

DEFAULT_CONFIG = {
    "whisper_model": "medium",
    "language": None,
    "separate_vocals": True,
    "style": {
        "font": "Anton",
        "font_size": 0.11,
        "uppercase": True,
        "text_color": "#FFFFFF",
        "outline_color": "#000000",
        "outline": 0.006,
        "shadow": 0.004,
        "position_y": 0.62,
        "pop_scale": 1.18,
        "pop_in_ms": 90,
        "settle_ms": 80,
        "max_hold": 0.8,
        "min_duration": 0.15,
    },
}


# ---------------------------------------------------------------- helpers
def log(msg):
    print(f"[LyricPop] {msg}", flush=True)


def run(cmd, **kw):
    log("$ " + " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, **kw)


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    path = ROOT / "config.json"
    if path.exists():
        user = json.loads(path.read_text(encoding="utf-8"))
        style = user.pop("style", {}) or {}
        cfg.update({k: v for k, v in user.items() if not k.startswith("_")})
        cfg["style"].update({k: v for k, v in style.items() if not k.startswith("_")})
    return cfg


def probe(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height:stream_tags=rotate:stream_side_data=rotation",
         "-of", "json", str(video)],
        check=True, capture_output=True, text=True).stdout
    streams = json.loads(out).get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v:
        raise RuntimeError("no video stream found")
    w, h = int(v["width"]), int(v["height"])
    # phone videos are often stored sideways with a rotation flag
    rot = 0
    if "tags" in v and "rotate" in v["tags"]:
        rot = int(v["tags"]["rotate"])
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    return w, h, (a["codec_name"] if a else None)


# ---------------------------------------------------------------- AI part
def separate_vocals(wav, workdir):
    try:
        run([sys.executable, "-m", "demucs", "--two-stems", "vocals",
             "-n", "htdemucs", "-o", str(workdir / "sep"), str(wav)])
        vocals = workdir / "sep" / "htdemucs" / wav.stem / "vocals.wav"
        if vocals.exists():
            return vocals
        log("Demucs gave no vocals file - using the full mix")
    except Exception as e:  # never let separation kill the run
        log(f"Vocal separation failed ({e}) - using the full mix")
    return wav


_model = None


def transcribe(audio, cfg, hint=None):
    global _model
    from faster_whisper import WhisperModel
    if _model is None:
        log(f"Loading Whisper model '{cfg['whisper_model']}' (first run downloads it)")
        _model = WhisperModel(cfg["whisper_model"], device="cpu", compute_type="int8")
    segments, info = _model.transcribe(
        str(audio),
        language=cfg.get("language") or None,
        word_timestamps=True,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,
        initial_prompt=hint[:800] if hint else None,
    )
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                words.append({"word": text, "start": round(w.start, 3), "end": round(w.end, 3)})
    log(f"Heard {len(words)} words (language: {info.language})")
    return words


# ---------------------------------------------------------------- subtitles
def ass_color(hex_color, alpha=0):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ass_time(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean_word(text, uppercase):
    text = text.strip().strip(",.;:\"“”")
    text = text.replace("\\", "").replace("{", "(").replace("}", ")")
    return text.upper() if uppercase else text


def build_ass(words, w, h, style):
    size = round(h * style["font_size"])
    outline = max(1, round(h * style["outline"]))
    shadow = round(h * style["shadow"])
    x, y = w // 2, round(h * style["position_y"])
    pop = round(style["pop_scale"] * 100)
    t1, t2 = style["pop_in_ms"], style["pop_in_ms"] + style["settle_ms"]

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Pop,{style['font']},{size},{ass_color(style['text_color'])},&H000000FF,"
        f"{ass_color(style['outline_color'])},{ass_color(style['outline_color'], 0x60)},"
        f"0,0,0,0,100,100,0,0,1,{outline},{shadow},5,0,0,0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    words = sorted(words, key=lambda x: x["start"])
    for i, wd in enumerate(words):
        text = clean_word(wd["word"], style["uppercase"])
        if not text:
            continue
        start = float(wd["start"])
        end = float(wd.get("end", start + 0.3))
        nxt = float(words[i + 1]["start"]) if i + 1 < len(words) else None
        # stay on screen until the next word, but not forever in a gap
        end = max(end, start + style["min_duration"]) + style["max_hold"]
        if nxt is not None:
            end = min(end, nxt)
        if end - start < 0.05:
            end = start + 0.05
        # shrink long words so they never run off the screen
        fs = size
        est = len(text) * size * 0.40
        if est > w * 0.9:
            fs = int(size * (w * 0.9) / est)
        tag = (f"{{\\an5\\pos({x},{y})\\fs{fs}\\fscx60\\fscy60"
               f"\\t(0,{t1},\\fscx{pop}\\fscy{pop})\\t({t1},{t2},\\fscx100\\fscy100)}}")
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Pop,,0,0,0,,{tag}{text}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- burn
def burn(video, ass_text, out, audio_codec):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "subs.ass").write_text(ass_text, encoding="utf-8")
        (td / "fonts").mkdir()
        for f in FONTS.iterdir():
            if f.suffix.lower() in (".ttf", ".otf"):
                shutil.copy(f, td / "fonts" / f.name)
        acodec = ["-c:a", "copy"] if audio_codec in ("aac", "mp3") else ["-c:a", "aac", "-b:a", "320k"]
        if audio_codec is None:
            acodec = ["-an"]
        run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-i", str(video.resolve()),
             "-vf", "ass=subs.ass:fontsdir=fonts",
             "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
             *acodec, "-movflags", "+faststart", str(out.resolve())], cwd=td)


# ---------------------------------------------------------------- main
def process(video, cfg):
    stem = video.stem
    log(f"=== {video.name} ===")
    w, h, acodec = probe(video)
    log(f"{w}x{h}, audio: {acodec}")
    OUTPUT.mkdir(exist_ok=True)

    fixed = INPUT / f"{stem}.words.json"
    if fixed.exists():
        log(f"Using your corrected words from {fixed.name} (skipping the AI)")
        words = json.loads(fixed.read_text(encoding="utf-8"))
    else:
        if acodec is None:
            log("This video has no sound - nothing to hear, skipping")
            return
        hint_file = INPUT / f"{stem}.lyrics.txt"
        hint = hint_file.read_text(encoding="utf-8") if hint_file.exists() else None
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            wav = td / f"{stem}.wav"
            run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                 "-vn", "-ac", "2", "-ar", "44100", str(wav)])
            audio = separate_vocals(wav, td) if cfg["separate_vocals"] else wav
            words = transcribe(audio, cfg, hint)

    (OUTPUT / f"{stem}.words.json").write_text(
        json.dumps(words, indent=1, ensure_ascii=False), encoding="utf-8")
    ass_text = build_ass(words, w, h, cfg["style"])
    (OUTPUT / f"{stem}.ass").write_text(ass_text, encoding="utf-8")
    burn(video, ass_text, OUTPUT / f"{stem}_lyrics.mp4", acodec)
    log(f"Done -> output/{stem}_lyrics.mp4")


def pick_videos(only=None, before=None):
    videos = sorted(p for p in INPUT.glob("*") if p.suffix.lower() in VIDEO_EXT)
    if only:
        return [v for v in videos if v.name == only or v.stem == only]
    if before and set(before) != {"0"}:
        try:
            changed = subprocess.run(["git", "diff", "--name-only", before, "HEAD"],
                                     cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()
            stems = set()
            for c in changed:
                p = Path(c)
                if p.parts[:1] != ("input",):
                    continue
                name = p.name
                for suffix in (".words.json", ".lyrics.txt"):
                    if name.endswith(suffix):
                        name = name[: -len(suffix)]
                        break
                else:
                    name = p.stem
                stems.add(name)
            return [v for v in videos if v.stem in stems]
        except Exception as e:
            log(f"Couldn't see what changed ({e}) - doing all videos")
    return videos


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="process just this video (file name in input/)")
    ap.add_argument("--changed-since", help="git commit: only videos changed since then")
    args = ap.parse_args()

    cfg = load_config()
    videos = pick_videos(args.only, args.changed_since)
    if not videos:
        log("No new videos to do. Put a .mp4/.mov in input/ to start.")
        return
    failed = []
    for v in videos:
        try:
            process(v, cfg)
        except Exception as e:
            log(f"FAILED on {v.name}: {e}")
            failed.append(v.name)
    if failed:
        sys.exit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
