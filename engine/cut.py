#!/usr/bin/env python3
"""
Wandou Video Engine - Precision Jump-Cut & Timeline Remapper (cut.py).
- Snaps cut boundaries within +/-150ms to the lowest RMS silence valley + 30fps frame boundary
- Uses independent (-ss -t -i) per segment + 12ms afade (prevents OOM exit 228 & audio clicks)
- Remaps asr_cache.json word/utterance timestamps onto the new cut timeline

Usage:
  python3 cut.py "<main_video>" "<cut_plan.json>" --out "<work_dir>/cut.mp4" [--asr "<work_dir>/asr_cache.json"]

cut_plan.json format (choose either 'remove' OR 'keep'):
  { "remove": [[8.70, 9.02], [31.20, 31.56]] }
  OR
  { "keep": [[0.0, 12.5], [15.2, 40.0]] }
"""
import argparse
import json
import math
import os
import struct
import subprocess
import wave

from common import FFMPEG, get_video_encoder_args, probe_video


def load_wav_samples(video_path: str, work_dir: str):
    wav_path = os.path.join(work_dir, "_cut_rms.wav")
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
    return sr, samples


def snap_to_valley(t: float, sr: int, samples: tuple, fps: float, radius: float = 0.12) -> float:
    """Find lowest-RMS 20ms window within +/-radius and align to nearest video frame."""
    n = len(samples)
    win = int(0.02 * sr)
    best_t = t
    best_rms = float("inf")
    cur = max(0.0, t - radius)
    end = min(n / sr, t + radius)
    while cur <= end:
        i0 = max(0, int(cur * sr) - win // 2)
        i1 = min(n, i0 + win)
        if i1 > i0:
            r = math.sqrt(sum(samples[k] * samples[k] for k in range(i0, i1, 2)) / max(1, (i1 - i0) // 2))
            if r < best_rms:
                best_rms = r
                best_t = cur
        cur += 0.01
    return round(best_t * fps) / fps


def remap_time(t: float, keep_segs: list) -> float:
    acc = 0.0
    for s, e in keep_segs:
        if t < s:
            return round(acc, 3)
        if s <= t <= e:
            return round(acc + (t - s), 3)
        acc += (e - s)
    return round(acc, 3)


def main():
    parser = argparse.ArgumentParser(description="Wandou Video Engine - Precision Cut")
    parser.add_argument("video", help="Input video path")
    parser.add_argument("plan", help="cut_plan.json path")
    parser.add_argument("--out", required=True, help="Output cut video path")
    parser.add_argument("--asr", default=None, help="Optional asr_cache.json to remap")
    parser.add_argument("--no-snap", action="store_true", help="Disable RMS valley snapping")
    args = parser.parse_args()

    info = probe_video(args.video)
    dur = info["duration"]
    fps = info["fps"] or 30.0
    work_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(work_dir, exist_ok=True)

    with open(args.plan, "r", encoding="utf-8") as f:
        plan = json.load(f)

    if "keep" in plan and plan["keep"]:
        raw_keep = [(max(0.0, float(a)), min(dur, float(b))) for a, b in plan["keep"] if float(b) > float(a)]
    else:
        removes = sorted((float(a), float(b)) for a, b in plan.get("remove", []) if float(b) > float(a))
        raw_keep = []
        cursor = 0.0
        for rs, re_ in removes:
            if rs > cursor + 0.05:
                raw_keep.append((cursor, rs))
            cursor = max(cursor, re_)
        if dur - cursor > 0.05:
            raw_keep.append((cursor, dur))

    if not args.no_snap:
        sr, samples = load_wav_samples(args.video, work_dir)
        keep_segs = []
        for idx, (s, e) in enumerate(raw_keep):
            ns = 0.0 if (idx == 0 and s < 0.05) else snap_to_valley(s, sr, samples, fps)
            ne = dur if (idx == len(raw_keep) - 1 and dur - e < 0.05) else snap_to_valley(e, sr, samples, fps)
            if ne - ns > 0.06:
                keep_segs.append((round(ns, 4), round(ne, 4)))
    else:
        keep_segs = [(round(s, 4), round(e, 4)) for s, e in raw_keep if e - s > 0.06]

    # Independent -ss -t -i per segment + 12ms afade (safe from OOM exit 228!)
    cmd = [FFMPEG, "-y"]
    fc_parts = []
    concat_inputs = []
    for i, (s, e) in enumerate(keep_segs):
        seg_dur = e - s
        cmd.extend(["-ss", f"{s:.4f}", "-t", f"{seg_dur:.4f}", "-i", args.video])
        fade_out_st = max(0.0, seg_dur - 0.012)
        fc_parts.append(f"[{i}:v]fps={fps},setpts=PTS-STARTPTS[v{i}]")
        fc_parts.append(
            f"[{i}:a]asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.012,afade=t=out:st={fade_out_st:.4f}:d=0.012[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")

    fc = ";".join(fc_parts) + f";{''.join(concat_inputs)}concat=n={len(keep_segs)}:v=1:a=1[outv][outa]"
    cmd.extend([
        "-filter_complex", fc,
        "-map", "[outv]", "-map", "[outa]",
        *get_video_encoder_args("14M"),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart", args.out,
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    new_info = probe_video(args.out)
    print(f"OK: cut {len(keep_segs)} segments | {dur:.2f}s -> {new_info['duration']:.2f}s | saved: {args.out}")

    # Remap ASR timestamps if provided
    asr_path = args.asr or os.path.join(work_dir, "asr_cache.json")
    if os.path.exists(asr_path):
        with open(asr_path, "r", encoding="utf-8") as f:
            asr = json.load(f)
        remapped = []
        for i, u in enumerate(asr.get("result", {}).get("utterances", [])):
            ns = remap_time(u["start_time"] / 1000.0, keep_segs)
            ne = remap_time(u["end_time"] / 1000.0, keep_segs)
            if ne - ns > 0.05:
                remapped.append({"id": i, "start": ns, "end": ne, "text": u["text"]})
        out_map = os.path.join(work_dir, "remapped_asr.json")
        with open(out_map, "w", encoding="utf-8") as f:
            json.dump({"keep_segments": keep_segs, "utterances": remapped}, f, ensure_ascii=False, indent=2)
        print(f"Remapped ASR ({len(remapped)} utterances) -> {out_map}")
        for u in remapped:
            print(f"[{u['id']:02d}] {u['start']:6.2f} - {u['end']:6.2f} : {u['text']}")


if __name__ == "__main__":
    main()
