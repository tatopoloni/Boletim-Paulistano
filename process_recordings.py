"""Transcribe finished recordings and write a report for each meeting.

    GROQ_API_KEY=... ANTHROPIC_API_KEY=... python process_recordings.py

For every recordings/<room>/<stamp>/meta.json, writes:
    transcripts/<YYYY-MM-DD>/<room>-<HHMM>.md           readable transcript with timestamps
    transcripts/<YYYY-MM-DD>/<room>-<HHMM>.json         segments
    transcripts/<YYYY-MM-DD>/<room>-<HHMM>.report.json  Claude's checked meeting report
Broadcasts under 3 minutes are skipped (tests, breaks, empty rooms).
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from boletim import report, transcribe

MIN_BYTES = 3 * 60 * 4000          # 3 minutes at 32 kbit/s
REPO = os.environ.get("GITHUB_REPOSITORY", "tatopoloni/Boletim-Paulistano")


def out_base(meta: dict) -> Path:
    started = datetime.fromisoformat(meta["started"])
    return Path("transcripts") / started.strftime("%Y-%m-%d") / f"{meta['room']}-{started:%H%M}"


def blob_url(path: Path) -> str:
    return f"https://github.com/{REPO}/blob/main/{path.as_posix()}"


def main() -> int:
    groq_key = os.environ.get("GROQ_API_KEY", "")
    if not groq_key:
        print("GROQ_API_KEY is not set: add it under Settings → Secrets and variables → Actions.")
        return 1
    done = 0
    for meta_path in sorted(Path("recordings").glob("*/*/meta.json")):
        folder = meta_path.parent
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        base = out_base(meta)
        if base.with_suffix(".report.json").exists():
            continue
        size = sum(p.stat().st_size for p in folder.glob("part-*.mp3"))
        if size < MIN_BYTES:
            print(f"skip {folder} (too short)")
            continue
        print(f"transcribing {folder} ({size // 1024} KB)", flush=True)
        tr = transcribe.transcribe_meeting(folder, meta, groq_key)
        if not tr["segments"]:
            print("  no speech found")
            continue
        base.parent.mkdir(parents=True, exist_ok=True)
        md = base.with_suffix(".md")
        md.write_text(f"# {tr['room_name']}, {tr['started']}\n\nTranscrição automática (Whisper), não revisada. "
                      f"Pode conter erros, sobretudo em nomes próprios.\n\n" + transcribe.as_text(tr) + "\n",
                      encoding="utf-8")
        base.with_suffix(".json").write_text(json.dumps(tr, ensure_ascii=False), encoding="utf-8")
        rep = report.write_report(tr)
        rep.update({"room_name": tr["room_name"], "started": tr["started"], "ended": tr["ended"],
                    "transcript_url": blob_url(md), "cut_at_window_end": meta.get("cut_at_window_end", False)})
        base.with_suffix(".report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  report: {rep['title']} (quotes kept {len(rep['quotes'])}, dropped {rep['dropped_quotes']})", flush=True)
        done += 1
    print(f"{done} meeting(s) processed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
