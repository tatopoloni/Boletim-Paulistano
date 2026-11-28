"""Daily run: fetch sources -> Claude drafts -> save data file -> render site.

    ANTHROPIC_API_KEY=... python run_daily.py

Writes data/YYYY-MM-DD.json (status "rascunho") and site/. An editor reviews the
data file, fixes anything wrong, changes "status" to "publicado", and the site is
rebuilt without the draft banner.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

from boletim import draft, fetch_camara, render

DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


def label(d: datetime) -> str:
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def main():
    today = datetime.now(fetch_camara.BRT)
    posts = fetch_camara.fetch_posts(hours=48)
    agenda = fetch_camara.fetch_agenda()
    meetings = draft.load_meetings()
    print(f"{len(posts)} Council posts, {len(meetings)} recorded meeting reports")
    if not posts and not meetings:
        print("Nothing new; nothing to draft.")
        return 0
    edition, problems = draft.draft_edition(label(today), posts, agenda, meetings=meetings)
    edition.update({
        "date": today.strftime("%Y-%m-%d"),
        "date_label": label(today),
        "status": "rascunho",
        "agenda_source_url": agenda["url"],
        "checks": problems,
    })
    path = Path("data") / f"{edition['date']}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(edition, ensure_ascii=False, indent=2), encoding="utf-8")
    render.main(path, "site")
    print(f"Draft saved to {path}. Automatic checks: {problems or 'ok'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
