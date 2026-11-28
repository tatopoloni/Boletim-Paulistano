"""Offline tests for city sources, using real pages saved on 28/11/2026."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import check_floods
from boletim import cidade, draft, render
from boletim.fetch_camara import BRT

FX = Path(__file__).parent / "fixtures"
read = lambda name: (FX / name).read_text(encoding="utf-8", errors="replace")


def test_floods_parsed_from_real_cge_page():
    pts = cidade.parse_floods(read("cge_alagamentos.html"))   # 8 Jan 2026: 7 passable + 21 impassable
    assert len(pts) == 28 and sum(not p["passable"] for p in pts) == 21
    assert pts[0] == {"zone": "Zona Norte", "neighbourhood": "Santana", "active": False, "passable": True,
                      "time": "De 18:14 a 18:48", "street": "AV CRUZEIRO DO SUL",
                      "direction": "SANTANA/IPIRANGA", "reference": "ALTURA DO N. 2260"}


def test_cet_article_and_list():
    art = cidade.parse_article(read("cet_artigo.html"), "u")
    assert art["title"].startswith("CET realiza interdições na região central")
    assert art["published"] == "2026-11-19T17:14-03:00"
    assert "Avenida São João" in art["text"]
    links = cidade.article_links(read("cet_lista.html"), "secretaria_executiva_de_transporte_e_mobilidade_urbana")
    assert len(links) >= 15 and not any("quadrodeservicos" in u for u in links)


def test_rss_times_are_local():
    news = cidade.parse_rss(read("cge_rss.xml"))
    assert news[1]["published"] == "2026-11-28T08:16-03:00"
    assert not any(cidade.is_alert(n) for n in news)            # quiet day, no alert words
    assert cidade.is_alert({"title": "CGE coloca cidade em estado de atenção para alagamentos", "text": ""})


def test_alert_state_and_banner():
    now = datetime(2026, 1, 8, 18, 30, tzinfo=BRT)
    pts = cidade.parse_floods(read("cge_alagamentos.html"))
    for p in pts[:3]:
        p["active"] = True
    bulletin = {"title": "Cidade em estado de atenção para alagamentos", "text": "", "url": "https://www.cgesp.org/v3/noticias.jsp?id=1",
                "published": (now - timedelta(minutes=20)).isoformat()}
    state = check_floods.build(now, pts, [bulletin])
    assert state["active"] and state["points"] == 3 and state["bulletin"]["title"].startswith("Cidade")
    html = render.alert_html(state)
    assert "3 pontos de alagamento ativos" in html and "AV CRUZEIRO DO SUL (Santana)" in html
    quiet = check_floods.build(now, [dict(p, active=False) for p in pts], [])
    assert not quiet["active"] and render.alert_html(quiet) == ""
    assert check_floods.changed(state, quiet) and not check_floods.changed(quiet, dict(quiet, checked="2026-01-08T18:45-03:00"))


def test_city_reaches_draft_and_page():
    notice = {"source": "CET / Mobilidade", "title": "Interdição na Av. X", "url": "https://prefeitura.sp.gov.br/web/a/w/x",
              "published": "2026-11-28T10:00-03:00", "summary": "s", "text": "t"}
    city = {"notices": [notice], "floods": {"url": "https://www.cgesp.org/v3/alagamentos.jsp?dataBusca=27/11/2026", "points": []},
            "weather": []}
    prompt = draft.build_prompt("Sábado", [], {"url": "u", "text": ""}, None, city)
    assert "NA CIDADE" in prompt and notice["url"] in prompt
    item = {"kind": "interdição", "title": "Av. X fechada", "body": "b", "when": "Até 4/12", "where": "Centro",
            "source": "CET", "source_url": notice["url"]}
    assert draft.check({"lead": {"source_url": notice["url"]}, "stories": [], "agenda": [], "cidade": [item]},
                       {notice["url"]}) == []
    assert draft.check({"lead": {"source_url": notice["url"]}, "stories": [], "agenda": [],
                        "cidade": [dict(item, source_url="https://inventado")]}, {notice["url"]})
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    ed["cidade"] = [item]
    page = render.render(ed)
    assert 'id="cidade"' in page and "Av. X fechada" in page and "Até 4/12 · Centro" in page


def test_menu_only_links_to_sections_on_the_page():
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    ed.pop("cidade", None), ed.pop("pela_cidade", None), ed.pop("licencas_resumo", None)
    page = render.render(ed)
    assert 'href="#cidade"' not in page and 'href="#pela"' not in page
    for anchor in ("hoje", "semana", "camara", "como"):
        assert f'href="#{anchor}"' in page and f'id="{anchor}"' in page
    ed["cidade"] = [{"kind": "obra", "title": "t", "body": "b", "source_url": "u"}]
    page = render.render(ed)
    assert 'href="#cidade"' in page and 'id="cidade"' in page


def test_theme_switch_present_and_applied_before_paint():
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    page = render.render(ed)
    head, body = page.split("</head>", 1)
    assert 'localStorage.getItem("bp-tema")' in head                 # saved choice applied before the page draws
    assert head.index("bp-tema") < head.index("<style>")
    assert 'id="tema"' in body and 'aria-label="Mudar para o tema escuro"' in body
    assert ":root[data-theme=dark]" in page and "prefers-color-scheme:dark" in page
