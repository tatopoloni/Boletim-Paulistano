"""Health inspections and public money, tested on real acts from the 27/11/2026 gazette."""
import json
from pathlib import Path

from boletim import diario, draft, render

FX = Path(__file__).parent / "fixtures"
PUBS = diario.parse_edition((FX / "diario_dinheiro_saude.html").read_text(encoding="utf-8"))
SAMPLE = diario.parse_edition((FX / "diario_trecho.html").read_text(encoding="utf-8"))


def by_name(entries, start):
    return next(e for e in entries if e["business"].lower().startswith(start.lower()))


def test_health_uses_the_gazettes_own_words():
    h = diario.parse_health(PUBS)
    farma = by_name(h, "FARMANATURAL")
    assert farma["actions"][0] == "Interdição de estabelecimento"           # closure of the business...
    assert "Interdição de produto" in farma["actions"]                     # ...kept apart from product seizure
    assert farma["address"].startswith("R. CAP. FRANCISCO ISAIAS CARVALHO")
    melo = by_name(h, "Melo e Farias")
    assert melo["actions"][-1] == "Desinterdição"                           # the reopening is shown too
    assert h[0]["business"].startswith("FARMANATURAL")                      # most serious first


def test_private_individuals_are_left_out():
    names = [e["business"] for e in diario.parse_health(PUBS)]
    assert not any("EDUARDA" in n for n in names)                          # person listed in the same notice
    for name, ok in [("EDUARDA CRISTINA SANTOS SILVA", False), ("JOSE BARBOSA", False), ("MARIA MENDES", False),
                     ("Mercadinho Acopiara ltda", True), ("Raia Drogasil S/A", True), ("Ana Pet Shop", True)]:
        assert diario.looks_like_business(name, False) is ok, name


def test_contracts_dedupe_and_ceilings_kept_apart():
    cs = diario.parse_contracts(PUBS)
    assert sum("SIMMED" in c["contractor"] for c in cs) == 1               # published twice, counted once
    m = diario.money_summary(cs)
    assert m["total"] == 162382476.3                                       # contracts + extension only
    assert m["atas_total"] == 201349260.6 and m["atas_count"] == 2          # ceilings, not spending
    assert m["top"][0]["contractor"].startswith("W. Amaral")
    davita = next(c for c in cs if c["contractor"].startswith("DAVITA"))
    assert davita["flags"] == ["emergencial", "sem licitação"] and davita["contractor"].endswith("LTDA.")


def test_money_reaches_draft_and_page_without_ai_for_health():
    m = diario.money_summary(diario.parse_contracts(PUBS))
    do = {"date": "27/11/2026", "edition_url": "e", "acts": {}, "summary": {"total": 0}, "businesses": [],
          "money": m, "tenders": [], "health": diario.parse_health(PUBS)}
    city = {"notices": [], "floods": None, "weather": [], "diario": do}
    prompt = draft.build_prompt("Sábado", [], {"url": "u", "text": ""}, None, city)
    assert "DINHEIRO PÚBLICO" in prompt and "tetos, não gasto" in prompt
    assert "FARMANATURAL" not in prompt                                    # health list never goes through Claude
    assert "nunca diga que a Prefeitura \"gastou\"" in draft.SYSTEM
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    ed["dinheiro_resumo"] = {**m, "date": "27/11/2026", "url": "e", "tenders": 3}
    ed["vigilancia"] = {"date": "27/11/2026", "url": "e", "items": do["health"]}
    page = render.render(ed)
    assert 'id="dinheiro"' in page and "R$ 162,4 mi" in page and "não gasto" in page
    assert 'id="vigilancia"' in page and "Interdição de estabelecimento" in page and 'href="#vigilancia"' in page
    assert render.brl(119390881.5) == "R$ 119.390.881,50"


def test_no_health_or_money_sections_when_absent():
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    page = render.render(ed)
    assert 'id="dinheiro"' not in page and 'href="#vigilancia"' not in page
