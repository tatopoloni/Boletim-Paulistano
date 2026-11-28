"""Live flood alert, run every 15 minutes.

Writes data/live/alerta.json from official CGE data only (no AI text):
  active = there are active flooding points now, or the CGE published an alert
           bulletin ("estado de atenção/alerta") in the last 3 hours.
The file is rewritten only when something a reader would notice changes, so the
site is rebuilt only then. Exit code 0 always; prints CHANGED when it wrote.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

from boletim import cidade
from boletim.fetch_camara import BRT

OUT = Path("data/live/alerta.json")


def build(now: datetime, points: list[dict], news: list[dict]) -> dict:
    active = [p for p in points if p["active"]]
    recent_alerts = [n for n in news if n["published"] and cidade.is_alert(n)
                     and datetime.fromisoformat(n["published"]) > now - timedelta(hours=3)]
    state = {"active": bool(active or recent_alerts), "checked": now.isoformat(timespec="minutes"),
             "points": len(active), "impassable": sum(1 for p in active if not p["passable"]),
             "streets": [f"{p.get('street', '?')} ({p.get('neighbourhood', '?')})" for p in active[:8]],
             "flood_url": cidade.flood_url(now)}
    if recent_alerts:
        state["bulletin"] = {"title": recent_alerts[0]["title"], "url": recent_alerts[0]["url"],
                             "published": recent_alerts[0]["published"]}
    return state


def changed(old: dict, new: dict) -> bool:
    keys = ("active", "points", "impassable", "streets", "bulletin")
    return any(old.get(k) != new.get(k) for k in keys) or (new["active"] and old.get("checked", "")[:13] != new["checked"][:13])


def main():
    now = datetime.now(BRT)
    state = build(now, cidade.fetch_floods(now), cidade.fetch_cge_news())
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if changed(old, state):
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print("CHANGED", json.dumps(state, ensure_ascii=False))
    else:
        print("unchanged", state["points"], "active points")


if __name__ == "__main__":
    main()
