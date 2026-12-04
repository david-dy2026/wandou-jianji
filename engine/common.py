#!/usr/bin/env python3
"""
Wandou Video Engine - Shared Utilities (config, fonts, vector icons, audio SFX/BGM, ffprobe).
"""
import json
import math
import os
import re
import struct
import subprocess
import wave
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(ENGINE_DIR, "config.json")


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if os.environ.get("DOUBAO_ASR_API_KEY"):
        cfg["doubao_api_key"] = os.environ["DOUBAO_ASR_API_KEY"].strip()
    return cfg


CFG = load_config()
FFMPEG = CFG["ffmpeg"] if os.path.exists(CFG["ffmpeg"]) else "ffmpeg"
FFPROBE = CFG["ffprobe"] if os.path.exists(CFG["ffprobe"]) else "ffprobe"
_ENCODER_CACHE = None


def get_video_encoder_args(bitrate: str = "11M") -> list:
    """Use Apple Silicon h264_videotoolbox when available, seamlessly fallback to fast libx264 inside sandbox."""
    global _ENCODER_CACHE
    if _ENCODER_CACHE is None:
        r = subprocess.run([
            FFMPEG, "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=0.05",
            "-c:v", "h264_videotoolbox", "-f", "null", "-",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _ENCODER_CACHE = "vt" if r.returncode == 0 else "x264"
    if _ENCODER_CACHE == "vt":
        return ["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p"]


def load_font(family: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    fonts = CFG.get("fonts", {})
    candidates = []
    if family in fonts:
        candidates.append((fonts[family], index))
    candidates.extend([
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2 if index else 0),
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
        ("/System/Library/Fonts/Supplemental/Songti.ttc", 0),
    ])
    for path, idx in candidates:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, index=idx)
            except Exception:
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    pass
    return ImageFont.load_default()


def probe_video(path: str) -> dict:
    cmd = [
        FFPROBE, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    fmt = data.get("format", {})
    dur = float(fmt.get("duration", 0.0))
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    w = int(v.get("width", 0))
    h = int(v.get("height", 0))
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    fps_str = v.get("r_frame_rate", "30/1")
    try:
        num, den = fps_str.split("/")
        fps = round(float(num) / float(den), 3) if float(den) else 30.0
    except Exception:
        fps = 30.0
    return {
        "path": path,
        "name": os.path.basename(path),
        "size_mb": round(os.path.getsize(path) / (1024 * 1024), 2),
        "duration": round(dur, 3),
        "width": w,
        "height": h,
        "rotation": rot,
        "fps": fps,
        "has_audio": bool(a),
        "audio_rate": int(a.get("sample_rate", 44100)) if a else 0,
        "color_space": v.get("color_space", "bt709"),
    }


def parse_highlight_text(text: str):
    """Parse '普通词**重点词**普通词' into list of (segment, is_highlight)."""
    parts = text.split("**")
    out = []
    for i, seg in enumerate(parts):
        if not seg:
            continue
        out.append((seg, i % 2 == 1))
    return out


def strip_urls(text: str) -> str:
    """Remove raw http(s):// or file:// URLs per Wandou visual guidelines."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"file://\S+", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def measure_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple:
    if not text:
        return (0, 0)
    bbox = draw.textbbox((0, 0), text, font=font)
    return (bbox[2] - bbox[0], bbox[3] - bbox[1])


def wrap_plain_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list:
    """Wrap Chinese/English mixed text cleanly within max_w pixels."""
    lines = []
    for raw_line in text.split("\n"):
        if not raw_line:
            lines.append("")
            continue
        cur = ""
        for ch in raw_line:
            test = cur + ch
            w, _ = measure_text(draw, test, font)
            if w <= max_w or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def draw_check(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, color, width: int = 6):
    """Vector checkmark (never uses glyph ✓ which fails in Chinese fonts)."""
    p1 = (cx - size * 0.36, cy + size * 0.02)
    p2 = (cx - size * 0.10, cy + size * 0.28)
    p3 = (cx + size * 0.38, cy - size * 0.26)
    draw.line([p1, p2, p3], fill=color, width=width, joint="curve")


def draw_cross(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, color, width: int = 6):
    """Vector cross (never uses glyph ✕)."""
    r = size * 0.30
    draw.line([(cx - r, cy - r), (cx + r, cy + r)], fill=color, width=width)
    draw.line([(cx + r, cy - r), (cx - r, cy + r)], fill=color, width=width)


def draw_star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_outer: float, color):
    """Vector 5-point star (never uses ★)."""
    r_inner = r_outer * 0.42
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=color)


def draw_arrow_right(draw: ImageDraw.ImageDraw, x0: float, y: float, x1: float, color, width: int = 5, head: float = 14):
    """Vector right arrow."""
    draw.line([(x0, y), (x1 - head * 0.4, y)], fill=color, width=width)
    draw.polygon([
        (x1, y),
        (x1 - head, y - head * 0.65),
        (x1 - head, y + head * 0.65),
    ], fill=color)


def draw_search_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color, width: int = 4):
    """Vector magnifying glass."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)
    hx0 = cx + r * 0.72
    hy0 = cy + r * 0.72
    draw.line([(hx0, hy0), (hx0 + r * 0.65, hy0 + r * 0.65)], fill=color, width=width + 1)


def draw_soft_shadow_box(canvas: Image.Image, box, radius: int, fill, outline=None, outline_w: int = 2,
                         shadow_offset=(0, 10), shadow_blur=18, shadow_alpha=45):
    """Draw a rounded card with smooth soft shadow onto RGBA canvas."""
    x0, y0, x1, y1 = [int(v) for v in box]
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    ox, oy = shadow_offset
    sd.rounded_rectangle([x0 + ox, y0 + oy, x1 + ox, y1 + oy], radius=radius, fill=(0, 0, 0, shadow_alpha))
    sh = sh.filter(ImageFilter.GaussianBlur(shadow_blur))
    canvas.alpha_composite(sh)

    fg = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    fd.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=outline_w)
    canvas.alpha_composite(fg)


def draw_hard_shadow_box(canvas: Image.Image, box, radius: int, fill, outline=(26, 26, 26, 255),
                         outline_w: int = 4, shadow_offset=(7, 7)):
    """Draw neo-brutalist card (Style 2A) with crisp offset hard shadow."""
    x0, y0, x1, y1 = [int(v) for v in box]
    ox, oy = shadow_offset
    fg = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    fd.rounded_rectangle([x0 + ox, y0 + oy, x1 + ox, y1 + oy], radius=radius, fill=outline)
    fd.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=outline_w)
    canvas.alpha_composite(fg)


def pixelate_region(img: Image.Image, box, block_size: int = 18) -> Image.Image:
    """Apply crisp pixel mosaic privacy blur to box=(x0, y0, x1, y1)."""
    w, h = img.size
    x0 = max(0, min(w, int(box[0])))
    y0 = max(0, min(h, int(box[1])))
    x1 = max(0, min(w, int(box[2])))
    y1 = max(0, min(h, int(box[3])))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return img
    region = img.crop((x0, y0, x1, y1))
    sw = max(1, (x1 - x0) // block_size)
    sh = max(1, (y1 - y0) // block_size)
    small = region.resize((sw, sh), Image.BILINEAR)
    mosaic = small.resize((x1 - x0, y1 - y0), Image.NEAREST)
    img.paste(mosaic, (x0, y0))
    return img


def apply_privacy_blurs(img: Image.Image, blur_boxes: list = None, preset: str = None) -> Image.Image:
    """Apply normalized [x0,y0,x1,y1] (0..1) or pixel blur boxes, plus optional 'auto_wechat' preset."""
    im = img.copy()
    w, h = im.size
    boxes = list(blur_boxes or [])
    if preset == "auto_wechat":
        # Top contact name bar + left avatar column + right avatar column
        boxes.extend([
            [0.20, 0.00, 0.80, 0.07],
            [0.01, 0.08, 0.14, 0.96],
            [0.86, 0.08, 0.99, 0.96],
        ])
    for b in boxes:
        if len(b) != 4:
            continue
        if max(b) <= 1.05:
            px = (b[0] * w, b[1] * h, b[2] * w, b[3] * h)
        else:
            px = tuple(b)
        pixelate_region(im, px, block_size=max(12, w // 45))
    return im


def synthesize_sfx_track(events: list, duration: float, out_wav: str, sr: int = 44100) -> str:
    """
    Synthesize micro-SFX track ('pop', 'ding', 'whoosh') at exact timestamps.
    events: list of (time_sec, kind)
    """
    n_total = max(1, int(math.ceil((duration + 0.5) * sr)))
    buf = [0.0] * n_total

    for t_sec, kind in events:
        if t_sec < 0 or t_sec >= duration:
            continue
        start_idx = int(t_sec * sr)
        if kind == "ding":
            dur = 0.22
            n = int(dur * sr)
            for i in range(n):
                if start_idx + i >= n_total:
                    break
                tt = i / sr
                env = math.exp(-tt * 16.0) * min(1.0, tt / 0.004)
                val = (0.55 * math.sin(2 * math.pi * 1046.5 * tt) +
                       0.30 * math.sin(2 * math.pi * 1568.0 * tt)) * env * 0.22
                buf[start_idx + i] += val
        elif kind == "whoosh":
            dur = 0.16
            n = int(dur * sr)
            seed = 1234567
            lp = 0.0
            for i in range(n):
                if start_idx + i >= n_total:
                    break
                tt = i / sr
                seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
                noise = (seed / 0x3FFFFFFF) - 1.0
                alpha = 0.06 + 0.18 * math.sin(math.pi * tt / dur)
                lp += alpha * (noise - lp)
                env = math.sin(math.pi * tt / dur) ** 1.6
                buf[start_idx + i] += lp * env * 0.16
        else:  # 'pop'
            dur = 0.085
            n = int(dur * sr)
            for i in range(n):
                if start_idx + i >= n_total:
                    break
                tt = i / sr
                freq = 360.0 + 480.0 * math.exp(-tt * 38.0)
                env = math.exp(-tt * 36.0) * min(1.0, tt / 0.003)
                val = math.sin(2 * math.pi * freq * tt) * env * 0.28
                buf[start_idx + i] += val

    pcm = bytearray(n_total * 2)
    for i, v in enumerate(buf):
        s = max(-0.95, min(0.95, v))
        struct.pack_into("<h", pcm, i * 2, int(s * 32767))

    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)
    return out_wav


def synthesize_lofi_bgm(duration: float, out_wav: str, sr: int = 44100, gain: float = 0.10) -> str:
    """Generate a warm Lo-fi electric piano + soft shaker BGM track."""
    n_total = max(1, int(math.ceil((duration + 0.5) * sr)))
    buf = [0.0] * n_total
    bpm = 88.0
    beat_s = 60.0 / bpm
    chords = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [293.66, 349.23, 440.00, 523.25],
        [196.00, 246.94, 293.66, 349.23],
    ]
    bar_s = beat_s * 4.0
    n_bars = int(math.ceil(duration / bar_s)) + 1

    for bar in range(n_bars):
        chord = chords[bar % len(chords)]
        t_bar = bar * bar_s
        for sub_beat in (0.0, 2.5):
            t0 = t_bar + sub_beat * beat_s
            if t0 >= duration:
                break
            dur_note = min(bar_s * 0.58, duration - t0)
            s0 = int(t0 * sr)
            n = int(dur_note * sr)
            for i in range(n):
                idx = s0 + i
                if idx >= n_total:
                    break
                tt = i / sr
                env = min(1.0, tt / 0.025) * math.exp(-tt * 1.45)
                val = 0.0
                for f in chord:
                    val += math.sin(2 * math.pi * f * tt) + 0.18 * math.sin(2 * math.pi * f * 2 * tt) * math.exp(-tt * 5.0)
                buf[idx] += (val / len(chord)) * env * gain * 0.65

    total_beats = int(math.ceil(duration / beat_s)) + 1
    seed = 9876543
    for b in range(total_beats):
        t0 = b * beat_s
        if t0 >= duration:
            break
        chord = chords[(b // 4) % len(chords)]
        s0 = int(t0 * sr)
        if b % 2 == 0:
            bf = chord[0] * 0.5
            n = int(min(0.45, duration - t0) * sr)
            for i in range(n):
                if s0 + i >= n_total:
                    break
                tt = i / sr
                env = min(1.0, tt / 0.015) * math.exp(-tt * 4.5)
                buf[s0 + i] += math.sin(2 * math.pi * bf * tt) * env * gain * 0.55
        t_hat = t0 + beat_s * 0.5
        if t_hat < duration:
            sh0 = int(t_hat * sr)
            n = int(0.035 * sr)
            prev = 0.0
            for i in range(n):
                if sh0 + i >= n_total:
                    break
                tt = i / sr
                seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
                noise = (seed / 0x3FFFFFFF) - 1.0
                hp = noise - 0.85 * prev
                prev = noise
                env = math.exp(-tt * 75.0)
                buf[sh0 + i] += hp * env * gain * 0.14

    fade_n = int(min(1.0, duration * 0.15) * sr)
    for i in range(fade_n):
        if i < n_total:
            buf[i] *= i / max(1, fade_n)
        if n_total - 1 - i >= 0:
            buf[n_total - 1 - i] *= i / max(1, fade_n)

    pcm = bytearray(n_total * 2)
    for i, v in enumerate(buf):
        s = max(-0.95, min(0.95, v))
        struct.pack_into("<h", pcm, i * 2, int(s * 32767))

    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)
    return out_wav


def make_verify_sheet(video_path: str, times: list, out_jpg: str, cols: int = 3, thumb_w: int = 440) -> str:
    """Extract compact verification contact sheet from rendered video."""
    info = probe_video(video_path)
    w, h = info["width"] or 1440, info["height"] or 1080
    dur = info["duration"] or 10.0
    thumb_h = max(120, int(thumb_w * h / w))
    valid_t = [max(0.2, min(dur - 0.2, float(t))) for t in times if t is not None]
    if not valid_t:
        valid_t = [dur * p for p in (0.08, 0.25, 0.45, 0.65, 0.82, 0.94)]

    rows = math.ceil(len(valid_t) / cols)
    sheet = Image.new("RGB", (cols * thumb_w, rows * thumb_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = load_font("hiragino", 20, index=2)
    tmp_dir = os.path.dirname(out_jpg) or "."

    for i, t in enumerate(valid_t):
        tmp_jpg = os.path.join(tmp_dir, f"_vframe_{i}.jpg")
        subprocess.run([
            FFMPEG, "-y", "-ss", f"{t:.3f}", "-i", video_path,
            "-frames:v", "1", "-vf", f"scale={thumb_w}:{thumb_h}",
            "-q:v", "4", tmp_jpg,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        im = Image.open(tmp_jpg)
        cx, cy = (i % cols) * thumb_w, (i // cols) * thumb_h
        sheet.paste(im, (cx, cy))
        draw.rectangle([cx + 6, cy + 6, cx + 115, cy + 34], fill=(0, 0, 0))
        draw.text((cx + 12, cy + 9), f"t={t:.1f}s", font=font, fill=(255, 230, 0))
        try:
            os.remove(tmp_jpg)
        except OSError:
            pass

    sheet.save(out_jpg, quality=85)
    return out_jpg
