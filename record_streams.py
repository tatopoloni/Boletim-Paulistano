"""Watch every Council room and record the audio of whatever goes live.

    python record_streams.py                        # normal run: up to 5h45, never past 23:59 São Paulo time
    python record_streams.py --minutes 5            # short test run

GitHub may start scheduled runs hours late, so the schedule asks for a run every 30 minutes and lets only
one record at a time; whichever starts records until its own limit. Each run stops itself well inside
GitHub's 6-hour job limit so its files are always saved.

Output, one folder per broadcast:
    recordings/<room>/<YYYYMMDD-HHMM>/part-000.mp3, part-001.mp3 ...  (10-minute pieces)
    recordings/<room>/<YYYYMMDD-HHMM>/meta.json
"""
import argparse
import json
import signal
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from boletim.fetch_camara import BRT
from boletim.streams import ROOMS, is_live, playlist_url

OUT = Path("recordings")
POLL_SECONDS = 60
SEGMENT_SECONDS = 600


def ffmpeg_cmd(playlist: str, folder: Path) -> list[str]:
    return [
        "ffmpeg", "-loglevel", "error", "-nostdin",
        "-rw_timeout", "30000000",           # give up after 30s without data (broadcast ended)
        "-i", playlist,
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k",
        "-f", "segment", "-segment_time", str(SEGMENT_SECONDS), "-reset_timestamps", "1",
        str(folder / "part-%03d.mp3"),
    ]


MAX_MINUTES = 345          # GitHub cancels jobs at 360 minutes and a cancelled job loses its files
DAY_START, DAY_END = 8, (23, 59)


def end_time(args, now: datetime | None = None) -> datetime | None:
    """When this run should stop, or None if it should not record at all (night, Sunday)."""
    now = now or datetime.now(BRT)
    if args.minutes:
        return now + timedelta(minutes=args.minutes)
    day_end = now.replace(hour=DAY_END[0], minute=DAY_END[1], second=0, microsecond=0)
    if now.weekday() == 6 or now.hour < DAY_START or now >= day_end - timedelta(minutes=10):
        return None
    return min(now + timedelta(minutes=MAX_MINUTES), day_end)


def finish(rec: dict):
    meta = rec["meta"]
    meta["ended"] = datetime.now(BRT).isoformat(timespec="seconds")
    meta["parts"] = sorted(p.name for p in rec["folder"].glob("part-*.mp3"))
    (rec["folder"] / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{meta['ended']}] stopped {meta['room_name']}: {len(meta['parts'])} part(s)", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int)
    args = ap.parse_args()
    stop_at = end_time(args)
    if stop_at is None:
        print("Outside recording hours (Mon-Sat 08:00-23:59 São Paulo); nothing to do.")
        return
    print(f"Watching {len(ROOMS)} rooms until {stop_at:%H:%M} (São Paulo)", flush=True)

    playlists, recording = {}, {}
    while datetime.now(BRT) < stop_at:
        for room, name in ROOMS.items():
            rec = recording.get(room)
            if rec and rec["proc"].poll() is not None:      # ffmpeg exited: broadcast ended
                finish(recording.pop(room))
                rec = None
            if rec:
                continue
            if room not in playlists:
                try:
                    playlists[room] = playlist_url(room)
                except Exception as err:                       # site hiccup: try next round
                    print(f"could not resolve {room}: {err}", flush=True)
                    continue
            pl = playlists[room]
            if pl and is_live(pl):
                started = datetime.now(BRT)
                folder = OUT / room / started.strftime("%Y%m%d-%H%M")
                folder.mkdir(parents=True, exist_ok=True)
                meta = {"room": room, "room_name": name, "playlist": pl,
                        "started": started.isoformat(timespec="seconds")}
                proc = subprocess.Popen(ffmpeg_cmd(pl, folder))
                recording[room] = {"proc": proc, "folder": folder, "meta": meta}
                print(f"[{meta['started']}] recording {name}", flush=True)
        time.sleep(POLL_SECONDS)

    for room, rec in recording.items():                         # window over: close files cleanly
        rec["proc"].send_signal(signal.SIGINT)
        try:
            rec["proc"].wait(timeout=30)
        except subprocess.TimeoutExpired:
            rec["proc"].kill()
        rec["meta"]["cut_at_window_end"] = True
        finish(rec)


if __name__ == "__main__":
    main()
