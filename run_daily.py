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

from datetime import timedelta

from boletim import cidade, diario, draft, fetch_camara, render

DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


def label(d: datetime) -> str:
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def gather_diario(today: datetime) -> dict | None:
    day, pubs = diario.fetch_latest_edition(today)
    if not day:
        return None
    acts = diario.pick(pubs)
    licencas = acts.pop("licenca", [])
    return {"date": day.strftime("%d/%m/%Y"), "edition_url": diario.edition_url(day), "acts": acts, "_pubs": pubs,
            "summary": diario.licence_summary(licencas),
            "health": diario.parse_health(pubs),
            "money": diario.money_summary(diario.parse_contracts(pubs)),
            "tenders": diario.parse_tenders(pubs),
            "businesses": diario.enrich(diario.licence_companies(licencas))}


def gather_city(today: datetime) -> dict:
    """City sources; any one failing must not stop the edition."""
    city = {"notices": [], "floods": None, "weather": [], "diario": None, "prefeitura": []}
    yesterday = today - timedelta(days=1)
    for key, fn in (("notices", lambda: cidade.fetch_notices(hours=48)),
                    ("floods", lambda: {"url": cidade.flood_url(yesterday), "points": cidade.fetch_floods(yesterday)}),
                    ("weather", lambda: cidade.fetch_cge_news()[:2]),
                    ("diario", lambda: gather_diario(today)),
                    ("prefeitura", lambda: cidade.fetch_prefeitura(hours=48))):
        try:
            city[key] = fn()
        except Exception as err:
            print(f"city source '{key}' failed: {err}")
    pubs = (city["diario"] or {}).pop("_pubs", [])
    for a in city["prefeitura"]:                      # announcement -> acts in the latest gazette that may back it
        a["related"] = diario.related_acts(a, pubs) if pubs else []
    print(f"prefeitura: {len(city['prefeitura'])} announcements, "
          f"{sum(1 for a in city['prefeitura'] if a['related'])} with possible gazette acts")
    if city["diario"]:
        d = city["diario"]
        print(f"gazette {d['date']}: " + ", ".join(f"{k} {len(v)}" for k, v in d["acts"].items())
              + f", {len(d['businesses'])} street-level businesses, {len(d['health'])} health-inspection businesses, "
              + f"{d['money']['count']} contracts (R$ {d['money']['total']:,.0f} + ceilings R$ {d['money']['atas_total']:,.0f}), "
              + f"{len(d['tenders'])} tenders")
    print(f"city: {len(city['notices'])} notices, "
          f"{len((city['floods'] or {}).get('points', []))} flood points yesterday, {len(city['weather'])} CGE bulletins")
    return city


def main():
    today = datetime.now(fetch_camara.BRT)
    posts = fetch_camara.fetch_posts(hours=48)
    agenda = fetch_camara.fetch_agenda()
    meetings = draft.load_meetings()
    city = gather_city(today)
    print(f"{len(posts)} Council posts, {len(meetings)} recorded meeting reports")
    if not posts and not meetings and not city["notices"] and not city["prefeitura"]:
        print("Nothing new; nothing to draft.")
        return 0
    edition, problems = draft.draft_edition(label(today), posts, agenda, meetings=meetings, city=city)
    if city.get("diario"):
        do = city["diario"]
        edition["licencas_resumo"] = {**do["summary"], "date": do["date"], "url": do["edition_url"]}
        # Built by code, not by Claude: names, addresses and amounts exactly as published.
        edition["vigilancia"] = {"date": do["date"], "url": do["edition_url"], "items": do["health"]}
        edition["dinheiro_resumo"] = {**do["money"], "date": do["date"], "url": do["edition_url"],
                                      "tenders": len(do["tenders"])}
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
