"""Transcribe a recorded meeting with Groq's Whisper (whisper-large-v3-turbo).

Each 10-minute piece is sent separately; timestamps are shifted so they count
from the start of the broadcast. Silence that Whisper tends to fill with
invented words is dropped.
"""
import os
import time
from pathlib import Path

import requests

from .streams import ROOMS

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MODEL = os.environ.get("BOLETIM_STT_MODEL", "whisper-large-v3-turbo")
SEGMENT_SECONDS = 600
PROMPT = ("Reunião da Câmara Municipal de São Paulo. Vereadores, vereadoras, comissão, audiência pública, "
          "Projeto de Lei, PL, CPI, Prefeitura, Subprefeitura, Plenário 1º de Maio, Salão Nobre.")


def transcribe_part(path: Path, api_key: str, session=requests, max_wait: int = 3600) -> list[dict]:
    """Return [{start, end, text}] for one audio file, waiting out rate limits."""
    waited = 0
    while True:
        with open(path, "rb") as f:
            r = session.post(
                URL,
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (path.name, f, "audio/mpeg")},
                data={"model": MODEL, "language": "pt", "response_format": "verbose_json",
                      "temperature": "0", "prompt": PROMPT},
                timeout=300,
            )
        if r.status_code == 429 and waited < max_wait:       # free tier: 2h of audio per hour
            pause = int(float(r.headers.get("retry-after", 60))) + 1
            print(f"rate limited, waiting {pause}s", flush=True)
            time.sleep(pause)
            waited += pause
            continue
        r.raise_for_status()
        out = []
        for s in r.json().get("segments", []):
            text = s.get("text", "").strip()
            if not text or s.get("no_speech_prob", 0) > 0.6:
                continue
            out.append({"start": s["start"], "end": s["end"], "text": text})
        return drop_repeats(out)


def drop_repeats(segments: list[dict], limit: int = 3) -> list[dict]:
    """Whisper sometimes loops the same line over silence; keep at most `limit` in a row."""
    kept, run = [], 0
    for s in segments:
        run = run + 1 if kept and kept[-1]["text"] == s["text"] else 0
        if run < limit:
            kept.append(s)
    return kept


def transcribe_meeting(folder: Path, meta: dict, api_key: str, session=requests) -> dict:
    segments = []
    for i, name in enumerate(sorted(meta["parts"])):
        offset = i * SEGMENT_SECONDS
        for s in transcribe_part(folder / name, api_key, session=session):
            segments.append({"t": round(s["start"] + offset, 1), "text": s["text"]})
    return {"room": meta["room"], "room_name": meta.get("room_name", ROOMS.get(meta["room"], meta["room"])),
            "started": meta["started"], "ended": meta.get("ended"), "segments": segments}


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def as_text(transcript: dict) -> str:
    return "\n".join(f"[{clock(s['t'])}] {s['text']}" for s in transcript["segments"])
