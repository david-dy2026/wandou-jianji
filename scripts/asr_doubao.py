#!/usr/bin/env python3
"""
Doubao ASR 2.0 (volc.seedasr.auc) direct base64 transcription helper.
Usage:
    DOUBAO_ASR_API_KEY="your-key" python3 asr_doubao.py input_video.mov output_asr.json
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import uuid

API_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"
RESOURCE_ID = "volc.seedasr.auc"


def extract_mp3(video_path: str, mp3_path: str) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", mp3_path],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def transcribe(video_path: str, out_json: str, api_key: str) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=True) as tmp:
        extract_mp3(video_path, tmp.name)
        with open(tmp.name, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")

    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "X-Api-Resource-Id": RESOURCE_ID,
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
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
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
        data = json.loads(body)

    with open(out_json, "w", encoding="utf-8") as wf:
        json.dump(data, wf, ensure_ascii=False, indent=2)
    return data


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: DOUBAO_ASR_API_KEY=... python3 asr_doubao.py <video_path> <out_json>")
        sys.exit(1)
    key = os.environ.get("DOUBAO_ASR_API_KEY", "").strip()
    if not key:
        print("Error: Please set DOUBAO_ASR_API_KEY environment variable.")
        sys.exit(1)
    result = transcribe(sys.argv[1], sys.argv[2], key)
    utts = result.get("result", {}).get("utterances", [])
    dur_s = result.get("audio_info", {}).get("duration", 0) / 1000.0
    print(f"OK: {len(utts)} utterances, duration={dur_s:.2f}s ({dur_s/60:.2f} min) -> {sys.argv[2]}")
