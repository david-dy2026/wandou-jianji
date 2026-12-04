#!/usr/bin/env python3
"""
Wandou Video Engine - One-Command Final Delivery & Cleanup (deliver.py).
Usage:
  python3 deliver.py "<preview_mp4>" "<target_folder>" [--work "<work_dir>"]
"""
import argparse
import os
import shutil


def main():
    parser = argparse.ArgumentParser(description="Finalize video as 最终成片.mp4 and clean temp files")
    parser.add_argument("preview", help="Path to approved preview MP4")
    parser.add_argument("target_dir", help="Destination project folder (e.g. ~/Desktop/短视频/xxx)")
    parser.add_argument("--work", default=None, help="Temporary work directory to clean")
    args = parser.parse_args()

    preview = os.path.abspath(args.preview)
    target_dir = os.path.abspath(args.target_dir)
    final_path = os.path.join(target_dir, "最终成片.mp4")

    os.makedirs(target_dir, exist_ok=True)
    if preview != final_path:
        shutil.copy2(preview, final_path)

    removed_target = []
    for name in os.listdir(target_dir):
        if name == "最终成片.mp4":
            continue
        if name.startswith("成片预览") and name.endswith(".mp4"):
            p = os.path.join(target_dir, name)
            os.remove(p)
            removed_target.append(name)

    cleaned_work = []
    if args.work and os.path.isdir(args.work):
        work_abs = os.path.abspath(args.work)
        for sub in ("overlays", "overlays_s1", "overlays_s2", "frames"):
            sp = os.path.join(work_abs, sub)
            if os.path.isdir(sp):
                shutil.rmtree(sp, ignore_errors=True)
                cleaned_work.append(sub + "/")
        for name in os.listdir(work_abs):
            if name.endswith((".wav", ".mp3", ".mp4", ".txt")) and name != "最终成片.mp4":
                p = os.path.join(work_abs, name)
                if os.path.isfile(p):
                    os.remove(p)
                    cleaned_work.append(name)

    size_mb = os.path.getsize(final_path) / (1024 * 1024)
    print(f"OK: 最终成片已交付 -> {final_path} ({size_mb:.1f} MB)")
    if removed_target:
        print("已清理旧预览:", ", ".join(removed_target))
    if cleaned_work:
        print("已清理临时缓存:", ", ".join(cleaned_work))


if __name__ == "__main__":
    main()
