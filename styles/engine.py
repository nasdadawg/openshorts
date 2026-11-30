"""Style engine — apply a look (grade, flash, demon voice, captions, SFX) to a
rendered clip.

Self-contained: takes the *content* (clip, captions, hook text, turn time, SFX
files) as inputs and applies the *style* with ffmpeg + Pillow. It does NOT call
Gemini or Whisper — OpenShorts' own pipeline provides those; this module only
decides how the finished clip looks and sounds.

Presets are JSON files in styles/presets/. ``apply_style`` is the only entry
point the pipeline needs:

    from styles.engine import apply_style
    apply_style(clip="out/base_clip_1.mp4",
                preset="cursed_pov",
                captions=[{"start_s": 0.0, "end_s": 2.0, "text": "It's me"}],
                hook_text="pov: your friend is a menace 😭",
                turn_time_s=12.0,
                sfx=[{"time_ms": 12000, "file": "sfx/vine-boom.mp3", "type": "meme"}],
                out_path="out/base_clip_1_styled.mp4")
"""
import json
import re
import subprocess
from pathlib import Path

STYLES_DIR = Path(__file__).resolve().parent
PRESETS_DIR = STYLES_DIR / "presets"

# emoji char -> Noto Emoji PNG (Apache 2.0), for the hook overlay
EMOJI_MAP = {
    "😭": "styles/assets/emoji/u1f62d.png",
    "🥀": "styles/assets/emoji/u1f940.png",
    "✌️": "styles/assets/emoji/u270c.png",
    "✌": "styles/assets/emoji/u270c.png",
}

MEME_UNDER_VOICE_DB = 3.0


# ---------------------------------------------------------------- presets

def load_preset(name: str) -> dict:
    p = PRESETS_DIR / f"{name}.json"
    if not p.exists():
        raise FileNotFoundError(f"style preset not found: {p}")
    preset = json.loads(p.read_text())
    preset.setdefault("name", name)
    return preset


def list_presets() -> list:
    return [p.stem for p in sorted(PRESETS_DIR.glob("*.json"))]


# ---------------------------------------------------------------- helpers

def _rel(ratio: float, h: int, minimum: int = 1) -> int:
    return max(minimum, int(round(ratio * h)))


def _hex_rgb(hexstr: str):
    from PIL import ImageColor
    return ImageColor.getrgb(hexstr)


def probe_video_info(path: Path):
    v = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    vs = json.loads(v.stdout)["streams"][0]
    w, h = int(vs["width"]), int(vs["height"])
    num, den = vs["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    a = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=sample_rate", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    sr = int(json.loads(a.stdout)["streams"][0]["sample_rate"])
    return w, h, fps, sr


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def measure_peak_db(path: Path) -> float:
    out = subprocess.run(
        ["ffmpeg", "-i", str(path), "-map", "0:a:0",
         "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    m = re.search(r"max_volume:\s*(-?[\d.]+)\s*dB", out.stderr)
    return float(m.group(1)) if m else -15.0


# ---------------------------------------------------------------- overlays (Pillow)

def render_hook_png(hook_text: str, w: int, h: int, preset: dict, out_path: Path):
    from PIL import Image, ImageDraw, ImageFont
    hook = preset["hook"]
    size = _rel(hook.get("size_ratio", 0.055), h, 20)
    font = ImageFont.truetype(hook["font"], size)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    emoji_char = None
    text = (hook_text or "").strip()
    for ch in EMOJI_MAP:
        if ch in text:
            emoji_char = ch
            text = text.replace(ch, "").strip()
            break

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    emoji = None
    esz = 0
    if emoji_char:
        ep = Path(__file__).resolve().parent.parent / EMOJI_MAP[emoji_char]
        if ep.exists():
            emoji = Image.open(ep).convert("RGBA")
            esz = int(th)
            emoji = emoji.resize((esz, esz), Image.Resampling.LANCZOS)

    gap = _rel(0.012, h, 8)
    total = tw + (esz + gap if emoji else 0)
    x = (w - total) // 2
    y = _rel(hook.get("margin_top_ratio", 0.04), h)
    off = _rel(hook.get("shadow_offset_ratio", 0.003), h)
    color = _hex_rgb(hook.get("color", "#FFFFFF"))
    draw.text((x + off, y + off), text, font=font, fill=(0, 0, 0, 210))
    draw.text((x, y), text, font=font, fill=color)
    if emoji:
        img.paste(emoji, (x + tw + gap, y), emoji)
    img.save(out_path)


def render_caption_png(text: str, w: int, h: int, preset: dict, out_path: Path):
    from PIL import Image, ImageDraw, ImageFont
    cap = preset["caption"]
    size = _rel(cap.get("size_ratio", 0.042), h, 16)
    font = ImageFont.truetype(cap["font"], size)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (w - tw) // 2
    y = h - _rel(cap.get("margin_bottom_ratio", 0.07), h) - th
    off = _rel(cap.get("shadow_offset_ratio", 0.003), h)
    color = _hex_rgb(cap.get("color", "#39FF14"))
    draw.text((x + off, y + off), text, font=font, fill=(0, 0, 0, 210))
    draw.text((x, y), text, font=font, fill=color)
    img.save(out_path)


# ---------------------------------------------------------------- grade / censor

def build_grade(preset: dict) -> str:
    lut = (preset.get("grade") or {}).get("lut")
    if lut:
        lp = Path(__file__).resolve().parent.parent / lut
        if lp.exists():
            return f"lut3d={lp}"
    return ("eq=saturation=0.45:contrast=1.12:brightness=-0.03,"
            "colorbalance=rs=-0.08:bs=0.12:rm=-0.04:bm=0.06")


def load_censor_words(preset: dict) -> set:
    p = (preset.get("censor_words_file")
         and (Path(__file__).resolve().parent.parent / preset["censor_words_file"]))
    if not p or not p.exists():
        return set()
    return {w.strip().lower() for w in p.read_text().splitlines() if w.strip()}


def _censor_word(w: str) -> str:
    if len(w) <= 2:
        return "*" * len(w)
    return w[0] + "*" * (len(w) - 2) + w[-1]


def censor_text(text: str, words: set) -> str:
    if not words:
        return text
    for w in sorted(words, key=len, reverse=True):
        text = re.sub(re.escape(w), lambda m: _censor_word(m.group(0)), text, flags=re.IGNORECASE)
    return text


def cap_sfx(entries: list, window_s: float = 6.0) -> list:
    kept = []
    last = -window_s
    for e in sorted(entries, key=lambda x: x["time_ms"]):
        t = e["time_ms"] / 1000.0
        if t - last >= window_s:
            kept.append(e)
            last = t
    return kept


# ---------------------------------------------------------------- main render

def apply_style(clip: Path, preset_name: str, captions: list, out_path: Path,
                hook_text: str = "", turn_time_s: float = 0.0,
                sfx: list | None = None) -> Path:
    """Apply a style preset to a rendered clip and write ``out_path``.

    captions: [{start_s, end_s, text}] — burned phrase-by-phrase in the preset's
              caption style; censored if the preset enables it.
    sfx:      [{time_ms, file, type}] — resolved audio files mixed under voice.
    """
    preset = load_preset(preset_name)
    sfx = sfx or []
    clip = Path(clip)
    out_path = Path(out_path)
    w, h, fps, sr = probe_video_info(clip)
    duration = probe_duration(clip)

    work = out_path.parent / ".style_work"
    work.mkdir(parents=True, exist_ok=True)

    # hook overlay (transparent PNG, whole clip)
    hook_png = work / "hook.png"
    if hook_text:
        render_hook_png(hook_text, w, h, preset, hook_png)

    # captions (transparent PNG per phrase)
    censor_words = load_censor_words(preset) if preset.get("censor", False) else set()
    cap_files = []
    for i, c in enumerate(captions):
        try:
            s, e, txt = float(c["start_s"]), float(c["end_s"]), str(c["text"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (0 <= s < e <= duration):
            continue
        txt = censor_text(txt, censor_words) if censor_words else txt
        cp = work / f"caption_{i}.png"
        render_caption_png(txt, w, h, preset, cp)
        cap_files.append((s, e, cp))

    cmd = ["ffmpeg", "-y", "-i", str(clip)]
    for e in sfx:
        cmd += ["-i", e["file"]]
    if hook_text:
        cmd += ["-i", str(hook_png)]
    for _, _, cp in cap_files:
        cmd += ["-i", str(cp)]

    n_sfx = len(sfx)
    grade = build_grade(preset)
    filters = [f"[0:v]{grade}[vg]"]

    # invert flash at the turn moment
    flash_s = preset.get("flash_frames", 3) / fps
    filters.append(f"[vg]negate=enable='between(t,{turn_time_s},{turn_time_s + flash_s})'[vf]")

    # hook overlay
    prev = "vf"
    if hook_text:
        filters.append(f"[{prev}][{1 + n_sfx}:v]overlay=0:0[vh]")
        prev = "vh"

    # caption overlays
    for i, (s, e, _cp) in enumerate(cap_files):
        idx = 1 + n_sfx + (1 if hook_text else 0) + i
        lbl = f"vc{i}"
        filters.append(f"[{prev}][{idx}:v]overlay=0:0:enable='between(t,{s},{e})'[{lbl}]")
        prev = lbl

    # demon voice: pitch down the audio for demon_dur seconds from the turn
    pitch = float((preset.get("demon_voice") or {}).get("pitch_factor", 0.7))
    dem_dur = float((preset.get("demon_voice") or {}).get("duration_s", 3.0))
    turn = min(max(0.0, turn_time_s), max(0.0, duration - dem_dur))
    filters += [
        "[0:a]asplit=3[pa][ta][poa]",
        f"[pa]atrim=0:{turn},asetpts=PTS-STARTPTS[pre]",
        f"[ta]atrim={turn}:{turn + dem_dur},asetrate={int(sr * pitch)},"
        f"aresample={sr},atempo={1 / pitch:.4f},asetpts=PTS-STARTPTS[dem]",
        f"[poa]atrim={turn + dem_dur},asetpts=PTS-STARTPTS[post]",
        "[pre][dem][post]concat=n=3:v=0:a=1[voice]",
    ]

    # SFX under voice
    voice_peak = measure_peak_db(clip)
    mix_labels = []
    for i, e in enumerate(sfx, start=1):
        sp = measure_peak_db(Path(e["file"]))
        target = voice_peak - MEME_UNDER_VOICE_DB if e.get("type") == "meme" else voice_peak
        gain = target - sp
        filters.append(f"[{i}:a]volume={gain:.2f}dB,adelay={e['time_ms']}:all=1[s{i}]")
        mix_labels.append(f"[s{i}]")
    filters.append(
        f"[voice]{''.join(mix_labels)}amix=inputs={len(sfx) + 1}:normalize=0:duration=first[aout]"
    )

    cmd += ["-filter_complex", ";".join(filters),
            "-map", f"[{prev}]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, capture_output=True, check=True)
    return out_path
