#!/usr/bin/env python3
"""
Wandou Video Engine - One-Command Preprocessing (prep.py).
Replaces 8-10 manual steps with ONE fast command:
  1. Lists & probes all media in source directory (or single video)
  2. Generates main video contact sheet WITH pixel Y-coordinate ruler grid
  3. Generates reference video 12-frame or 16-frame contact sheet (if present)
  4. Generates numbered 3-col screenshot contact sheet (if images exist)
  5. Calls Doubao ASR 2.0 with local disk caching + RMS silence-valley & filler analysis

Usage:
  python3 prep.py "<source_dir_or_video>" --work "<work_dir>" [--main "file.mov"] [--ref "ref.mp4"] [--no-asr]
"""
import argparse
import base64
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import urllib.request
import uuid
import wave
from PIL import Image, ImageDraw

from common import CFG, FFMPEG, load_font, probe_video

VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".mkv"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def file_signature(path: str) -> str:
    st = os.stat(path)
    raw = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def make_main_contact_sheet(video_path: str, info: dict, out_jpg: str) -> str:
    """2x2 contact sheet with pixel X/Y coordinate rulers so AI knows face/chin/headroom coords."""
    w, h, dur = info["width"], info["height"], info["duration"]
    times = [max(0.5, dur * p) for p in (0.08, 0.35, 0.65, 0.90)]
    tw = 540 if w >= h else 420
    th = max(200, int(tw * h / max(1, w)))
    sheet = Image.new("RGB", (tw * 2, th * 2), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = load_font("hiragino", 18, index=2)
    tmp_dir = os.path.dirname(out_jpg)

    for i, t in enumerate(times):
        tmp = os.path.join(tmp_dir, f"_m_{i}.jpg")
        subprocess.run([
            FFMPEG, "-y", "-ss", f"{t:.2f}", "-i", video_path,
            "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-q:v", "4", tmp,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        im = Image.open(tmp)
        ox, oy = (i % 2) * tw, (i // 2) * th
        sheet.paste(im, (ox, oy))
        # Draw horizontal Y-ruler lines every 200px (or 400px for 2K vertical)
        step_y = 400 if h >= 2000 else 200
        for py in range(step_y, h, step_y):
            sy = oy + int(py * th / h)
            draw.line([(ox, sy), (ox + tw, sy)], fill=(255, 230, 0), width=1)
            draw.rectangle([ox + 2, sy - 11, ox + 70, sy + 11], fill=(0, 0, 0))
            draw.text((ox + 5, sy - 10), f"y={py}", font=font, fill=(255, 230, 0))
        # Center vertical X-line
        cx = ox + tw // 2
        draw.line([(cx, oy), (cx, oy + th)], fill=(0, 220, 255), width=1)
        draw.rectangle([ox + tw - 115, oy + 4, ox + tw - 4, oy + 28], fill=(0, 0, 0))
        draw.text((ox + tw - 108, oy + 6), f"t={t:.1f}s", font=font, fill=(255, 255, 255))
        try:
            os.remove(tmp)
        except OSError:
            pass

    sheet.save(out_jpg, quality=84)
    return out_jpg


def make_ref_contact_sheet(video_path: str, info: dict, out_jpg: str, count: int = 16) -> str:
    """4x4 contact sheet with timestamps for fast reference-video analysis (NEVER read_file raw MP4!)."""
    w, h, dur = info["width"], info["height"], info["duration"]
    cols = 4
    rows = math.ceil(count / cols)
    tw = 400 if w >= h else 270
    th = max(140, int(tw * h / max(1, w)))
    sheet = Image.new("RGB", (tw * cols, th * rows), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = load_font("hiragino", 18, index=2)
    tmp_dir = os.path.dirname(out_jpg)

    step = dur / (count + 0.5)
    for i in range(count):
        t = min(dur - 0.3, max(0.3, (i + 0.5) * step))
        tmp = os.path.join(tmp_dir, f"_r_{i}.jpg")
        subprocess.run([
            FFMPEG, "-y", "-ss", f"{t:.2f}", "-i", video_path,
            "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-q:v", "4", tmp,
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        im = Image.open(tmp)
        ox, oy = (i % cols) * tw, (i // cols) * th
        sheet.paste(im, (ox, oy))
        draw.rectangle([ox + 4, oy + 4, ox + 96, oy + 28], fill=(0, 0, 0))
        draw.text((ox + 8, oy + 6), f"t={t:.1f}s", font=font, fill=(255, 230, 0))
        try:
            os.remove(tmp)
        except OSError:
            pass

    sheet.save(out_jpg, quality=84)
    return out_jpg


def make_images_contact_sheet(image_paths: list, out_jpg: str) -> str:
    """3-column numbered thumbnail grid (#1, #2, ...) for all screenshots/images."""
    cols = 3
    cell_w, cell_h = 440, 440
    rows = math.ceil(len(image_paths) / cols)
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    font_b = load_font("hiragino", 24, index=2)
    font_s = load_font("hiragino", 16, index=0)

    for i, p in enumerate(image_paths):
        im = Image.open(p).convert("RGB")
        orig_w, orig_h = im.size
        im.thumbnail((cell_w - 20, cell_h - 52), Image.LANCZOS)
        ox, oy = (i % cols) * cell_w, (i // cols) * cell_h
        px = ox + (cell_w - im.width) // 2
        py = oy + 42 + (cell_h - 52 - im.height) // 2
        sheet.paste(im, (px, py))
        draw.rectangle([ox + 6, oy + 6, ox + cell_w - 6, oy + 38], fill=(40, 42, 48))
        label = f"#{i+1} {os.path.basename(p)[:22]} ({orig_w}x{orig_h})"
        draw.text((ox + 12, oy + 10), label, font=font_s, fill=(255, 230, 0))
        draw.rectangle([ox + 8, oy + 44, ox + 58, oy + 76], fill=(217, 74, 56))
        draw.text((ox + 14, oy + 46), f"#{i+1}", font=font_b, fill=(255, 255, 255))

    sheet.save(out_jpg, quality=85)
    return out_jpg


def run_cached_doubao_asr(video_path: str, work_dir: str) -> dict:
    """Call Doubao ASR 2.0 with local disk cache (re-runs take 0s and use 0 quota)."""
    sig = file_signature(video_path)
    cache_path = os.path.join(work_dir, "asr_cache.json")
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("_signature") == sig and cached.get("result", {}).get("utterances"):
                print("[ASR] Cache hit (0s, 0 API cost).")
                return cached
        except Exception:
            pass

    mp3_path = os.path.join(work_dir, "_asr_audio.mp3")
    subprocess.run([
        FFMPEG, "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", mp3_path,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with open(mp3_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")

    payload = {
        "user": {"uid": "wandou"},
        "audio": {"data": b64, "format": "mp3"},
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True,
            "enable_punc": True,
            "show_utterances": True,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": CFG["doubao_api_key"],
        "X-Api-Resource-Id": CFG["doubao_resource_id"],
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
    req = urllib.request.Request(
        CFG["doubao_api_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    print("[ASR] Calling Doubao ASR 2.0...")
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    data["_signature"] = sig
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        os.remove(mp3_path)
    except OSError:
        pass
    return data


def analyze_audio_and_fillers(video_path: str, asr_data: dict, work_dir: str) -> dict:
    """Scan true RMS silence valleys (>0.25s) and filler words (呃/嗯/啊) with RMS safety check."""
    wav_path = os.path.join(work_dir, "_rms_16k.wav")
    subprocess.run([
        FFMPEG, "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", wav_path,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with wave.open(wav_path, "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        samples = struct.unpack(f"<{n}h", wf.readframes(n))
    try:
        os.remove(wav_path)
    except OSError:
        pass

    def rms_win(t0: float, t1: float) -> float:
        i0 = max(0, int(t0 * sr))
        i1 = min(n, int(t1 * sr))
        if i1 <= i0:
            return 0.0
        step = max(1, (i1 - i0) // 2000)
        vals = samples[i0:i1:step]
        return math.sqrt(sum(v * v for v in vals) / len(vals))

    global_rms = rms_win(0, n / sr) or 1.0
    utts = asr_data.get("result", {}).get("utterances", [])

    # Flatten valid word timestamps (skip Doubao's occasional -1ms placeholders)
    words = []
    total_chars = 0
    for ui, u in enumerate(utts):
        total_chars += len(u.get("text", ""))
        for w in u.get("words", []):
            st = w.get("start_time", -1) / 1000.0
            et = w.get("end_time", -1) / 1000.0
            if st >= 0 and et > st:
                words.append((ui, st, et, w.get("text", "")))

    true_gaps = []
    for i in range(len(words) - 1):
        _, _, e1, t1 = words[i]
        _, s2, _, t2 = words[i + 1]
        gap = s2 - e1
        if gap >= 0.28:
            mid_rms = rms_win(e1 + 0.04, s2 - 0.04)
            ratio = mid_rms / global_rms
            if ratio < 0.45:
                true_gaps.append({
                    "start": round(e1, 3),
                    "end": round(s2, 3),
                    "dur": round(gap, 3),
                    "rms_ratio": round(ratio, 2),
                    "context": f"...{t1} // {t2}...",
                })

    fillers = []
    for i, (ui, st, et, txt) in enumerate(words):
        if txt in ("呃", "嗯", "啊", "额"):
            prev_t = words[i - 1][3] if i > 0 else ""
            next_t = words[i + 1][3] if i + 1 < len(words) else ""
            fillers.append({
                "utt": ui,
                "start": round(st, 3),
                "end": round(et, 3),
                "word": txt,
                "context": f"{prev_t}[{txt}]{next_t}",
            })

    dur_s = n / sr
    cpm = round(total_chars / max(0.1, dur_s / 60.0), 1)
    return {
        "duration": round(dur_s, 3),
        "global_rms": round(global_rms, 1),
        "chars_per_min": cpm,
        "likely_pre_accelerated": cpm >= 310,
        "true_silence_gaps": true_gaps,
        "fillers": fillers,
    }


def main():
    parser = argparse.ArgumentParser(description="Wandou Video Engine - One-Command Prep")
    parser.add_argument("source", help="Source folder or single video file")
    parser.add_argument("--work", required=True, help="Working directory for cache/sheets")
    parser.add_argument("--main", default=None, help="Explicit main video filename or path")
    parser.add_argument("--ref", default=None, help="Explicit reference video filename or path")
    parser.add_argument("--no-asr", action="store_true", help="Skip Doubao ASR (e.g. ref-only analysis)")
    args = parser.parse_args()

    src = os.path.abspath(args.source)
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)

    videos = []
    images = []
    srts = []

    if os.path.isfile(src):
        ext = os.path.splitext(src)[1].lower()
        if ext in VIDEO_EXTS:
            videos.append(src)
    else:
        for name in sorted(os.listdir(src)):
            if name.startswith("."):
                continue
            p = os.path.join(src, name)
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in VIDEO_EXTS:
                # Skip generated preview/final files when scanning raw assets
                if name.startswith(("成片预览", "最终成片")):
                    continue
                videos.append(p)
            elif ext in IMAGE_EXTS:
                images.append(p)
            elif ext == ".srt":
                srts.append(p)

    video_infos = [probe_video(p) for p in videos]

    # Auto-detect ref vs main
    ref_info = None
    main_info = None

    if args.ref:
        ref_path = args.ref if os.path.isabs(args.ref) else os.path.join(src, args.ref)
        ref_info = probe_video(ref_path)
    else:
        for vi in video_infos:
            if "参考" in vi["name"] or "ref" in vi["name"].lower():
                ref_info = vi
                break

    if args.main:
        main_path = args.main if os.path.isabs(args.main) else os.path.join(src, args.main)
        main_info = probe_video(main_path)
    else:
        cands = [vi for vi in video_infos if not ref_info or vi["path"] != ref_info["path"]]
        if cands:
            # Prefer explicit '原视频'/'素材' name, else largest file
            cands.sort(key=lambda x: (
                1 if ("原视频" in x["name"] or "素材" in x["name"]) else 0,
                x["size_mb"],
            ), reverse=True)
            main_info = cands[0]

    sheets = {}
    if main_info:
        sheets["main_contact"] = make_main_contact_sheet(
            main_info["path"], main_info, os.path.join(work, "contact_main.jpg")
        )
    if ref_info:
        sheets["ref_contact"] = make_ref_contact_sheet(
            ref_info["path"], ref_info, os.path.join(work, "contact_ref.jpg"), count=16
        )
    if images:
        sheets["images_contact"] = make_images_contact_sheet(
            images, os.path.join(work, "contact_images.jpg")
        )

    asr_summary = []
    audio_stats = None
    if main_info and not args.no_asr:
        asr_data = run_cached_doubao_asr(main_info["path"], work)
        for i, u in enumerate(asr_data.get("result", {}).get("utterances", [])):
            asr_summary.append({
                "id": i,
                "start": round(u["start_time"] / 1000.0, 2),
                "end": round(u["end_time"] / 1000.0, 2),
                "text": u["text"],
            })
        audio_stats = analyze_audio_and_fillers(main_info["path"], asr_data, work)

    report = {
        "source": src,
        "work_dir": work,
        "main_video": main_info,
        "ref_video": ref_info,
        "all_videos": video_infos,
        "images": [{"index": i + 1, "name": os.path.basename(p), "path": p} for i, p in enumerate(images)],
        "srts": srts,
        "contact_sheets": sheets,
        "audio_stats": audio_stats,
        "utterances": asr_summary,
    }
    report_path = os.path.join(work, "prep_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Print crisp, low-token summary for AI
    print("=== PREP SUMMARY ===")
    print(f"Report: {report_path}")
    if main_info:
        print(f"Main: {main_info['name']} | {main_info['width']}x{main_info['height']} | {main_info['duration']}s | {main_info['fps']}fps | {main_info['size_mb']}MB")
    if ref_info:
        print(f"Ref:  {ref_info['name']} | {ref_info['width']}x{ref_info['height']} | {ref_info['duration']}s | {ref_info['size_mb']}MB")
    if images:
        print(f"Images ({len(images)}): " + ", ".join(f"#{i+1}:{os.path.basename(p)}" for i, p in enumerate(images)))
    for k, v in sheets.items():
        print(f"Sheet [{k}]: {v}")
    if audio_stats:
        pace = "已偏快/可能已加速" if audio_stats["likely_pre_accelerated"] else "正常语速"
        print(f"Audio: {audio_stats['chars_per_min']} chars/min ({pace}) | True silence gaps>0.28s: {len(audio_stats['true_silence_gaps'])} | Fillers: {len(audio_stats['fillers'])}")
        for g in audio_stats["true_silence_gaps"][:12]:
            print(f"  gap {g['start']:.2f}-{g['end']:.2f} ({g['dur']:.2f}s, rms={g['rms_ratio']}) {g['context']}")
        for fl in audio_stats["fillers"][:12]:
            print(f"  filler utt[{fl['utt']:02d}] {fl['start']:.2f}-{fl['end']:.2f} {fl['context']}")
    if asr_summary:
        print(f"\n=== TRANSCRIPT ({len(asr_summary)} utterances) ===")
        for u in asr_summary:
            print(f"[{u['id']:02d}] {u['start']:6.2f} - {u['end']:6.2f} : {u['text']}")


if __name__ == "__main__":
    main()
