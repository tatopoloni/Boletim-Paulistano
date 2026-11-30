"""Offline tests for recording, transcription and meeting reports."""
import json
from pathlib import Path
from types import SimpleNamespace

from boletim import draft, report, streams, transcribe

ROOM_PAGE = '<iframe src="https://player.jmvstream.com/lvw/gn6Kt6Ao900g0q43FyhkvqHce4J1pR"></iframe>'
PLAYER_PAGE = 'var src = "https://cdn.live.br1.jmvstream.com/w/LVW-11771/LVW11771_5MuCOdcxFj/playlist.m3u8";'


class Pages:
    def get(self, url, **kw):
        text = PLAYER_PAGE if "jmvstream" in url else ROOM_PAGE
        return SimpleNamespace(text=text, status_code=200)


def test_playlist_resolves():
    assert streams.playlist_url("auditorio-virtual", session=Pages()).endswith("LVW11771_5MuCOdcxFj/playlist.m3u8")


def test_drop_repeats_and_silence():
    segs = [{"start": i, "end": i + 1, "text": "Obrigado."} for i in range(6)] + [{"start": 9, "end": 10, "text": "Próximo item."}]
    kept = transcribe.drop_repeats(segs)
    assert [s["text"] for s in kept] == ["Obrigado."] * 3 + ["Próximo item."]


class FakeGroq:
    def __init__(self):
        self.calls = 0

    def post(self, url, **kw):
        self.calls += 1
        if self.calls == 1:   # first call is rate limited
            return SimpleNamespace(status_code=429, headers={"retry-after": "0"})
        body = {"segments": [{"start": 5.0, "end": 9.0, "text": " Declaro aberta a reunião.", "no_speech_prob": 0.01},
                             {"start": 20.0, "end": 25.0, "text": " Legendas pela comunidade", "no_speech_prob": 0.9}]}
        return SimpleNamespace(status_code=200, headers={}, json=lambda: body, raise_for_status=lambda: None)


def test_transcribe_meeting_offsets_and_retry(tmp_path):
    for i in range(2):
        (tmp_path / f"part-00{i}.mp3").write_bytes(b"x")
    meta = {"room": "sala-tiradentes", "started": "2026-11-30T10:00:00-03:00", "parts": ["part-000.mp3", "part-001.mp3"]}
    tr = transcribe.transcribe_meeting(tmp_path, meta, "k", session=FakeGroq())
    assert [s["t"] for s in tr["segments"]] == [5.0, 605.0]          # second piece shifted 10 minutes
    assert all("Legendas" not in s["text"] for s in tr["segments"])  # silence filler dropped
    assert "[00:10:05] Declaro aberta a reunião." in transcribe.as_text(tr)


def test_verify_quotes_drops_invented():
    text = "[00:01:00] O SR. PRESIDENTE – A dívida da empresa é de R$ 481 milhões, não há dúvida."
    rep = {"quotes": [{"speaker": "Presidente", "text": "a divida da empresa é de R$ 481 milhões", "t": "00:01:00"},
                      {"speaker": "Presidente", "text": "vamos cassar a concessão amanhã", "t": "00:01:00"}]}
    out = report.verify_quotes(rep, text)
    assert len(out["quotes"]) == 1 and out["dropped_quotes"] == 1


def test_meetings_reach_draft_and_their_links_are_allowed(tmp_path, monkeypatch):
    from datetime import date
    day = tmp_path / date.today().isoformat()
    day.mkdir()
    url = "https://github.com/x/y/blob/main/transcripts/d/sala-0900.md"
    rep = {"title": "CPI ouve operadora", "body_name": "CPI dos Devedores", "kind": "CPI", "newsworthy": True,
           "room_name": "Sala Tiradentes", "started": "2026-11-30T09:00", "summary": ["p"], "decisions": [],
           "quotes": [{"speaker": "Vereador X", "text": "não reconhecemos", "t": "00:10:00"}], "transcript_url": url}
    (day / "sala-0900.report.json").write_text(json.dumps(rep), encoding="utf-8")
    (day / "solene-1900.report.json").write_text(json.dumps({**rep, "newsworthy": False}), encoding="utf-8")
    meetings = draft.load_meetings(root=str(tmp_path))
    assert len(meetings) == 1
    prompt = draft.build_prompt("Segunda", [], {"url": "u", "text": ""}, meetings)
    assert "Falas verificadas" in prompt and url in prompt
    edition = {"lead": {"source_url": url}, "stories": [], "agenda": []}
    assert draft.check(edition, {url}) == []


def test_recording_window_survives_late_starts():
    from datetime import datetime
    from types import SimpleNamespace
    import record_streams
    from boletim.fetch_camara import BRT
    args = SimpleNamespace(minutes=None)
    at = lambda d, h, m: datetime(2026, 11, d, h, m, tzinfo=BRT)       # 28 Nov 2026 is a Saturday
    assert record_streams.end_time(args, at(30, 9, 0)) == at(30, 14, 45)   # Monday morning: full 5h45
    assert record_streams.end_time(args, at(28, 19, 51)) == at(28, 23, 59)  # late start: runs to end of day
    assert record_streams.end_time(args, at(29, 0, 38)) is None             # after midnight / Sunday: skip
    assert record_streams.end_time(args, at(30, 6, 30)) is None             # before 08:00: skip
    assert record_streams.end_time(args, at(30, 23, 55)) is None            # too close to the end
