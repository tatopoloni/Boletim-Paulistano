"""Prefeitura announcements and their link to the gazette."""
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from boletim import cidade, diario, draft, render
from boletim.fetch_camara import BRT

FX = Path(__file__).parent / "fixtures"
PUBS = (diario.parse_edition((FX / "diario_trecho.html").read_text(encoding="utf-8"))
        + diario.parse_edition((FX / "diario_dinheiro_saude.html").read_text(encoding="utf-8")))


class Site:
    """Serves the saved Prefeitura list for list pages and the saved article for every article URL."""
    def get(self, url, **kw):
        name = "pref_lista.html" if url.rstrip("/").endswith(("noticias", "sp.gov.br")) else "pref_artigo.html"
        return SimpleNamespace(text=(FX / name).read_text(encoding="utf-8"))


def test_reader_keeps_recent_and_skips_mayors_agenda(monkeypatch):
    art = cidade.parse_article((FX / "pref_artigo.html").read_text(encoding="utf-8"), "u")
    assert art["title"].startswith("Abertas inscrições") and art["published"] == "2026-09-29T16:20-03:00"
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 9, 30, 12, 0, tzinfo=BRT)
    monkeypatch.setattr(cidade, "datetime", Clock)
    items = cidade.fetch_prefeitura(hours=48, session=Site())
    assert items and all(i["source"] == "Prefeitura (comunicado oficial)" for i in items)
    assert not any("agenda-do-prefeito" in i["url"] for i in items)


def test_matcher_finds_real_acts_and_ignores_unrelated():
    milk = {"title": "Prefeitura amplia o Leve Leite", "text": "",
            "summary": "Programa Leve Leite recebe 4 milhões de quilos de Leite em Pó Integral."}
    square = {"title": "Rio Pequeno ganha a Praça 18 de Maio", "text": "",
              "summary": "Nova praça na Avenida José Joaquim Seabra, esquina com a Rua Venâncio Flores."}
    pets = cidade.parse_article((FX / "pref_artigo.html").read_text(encoding="utf-8"), "u")
    assert diario.related_acts(milk, PUBS)[0]["org"] == "Secretaria Municipal da Educação"
    assert diario.related_acts(square, PUBS)[0]["type"] == "Lei"
    assert diario.related_acts(pets, PUBS) == []
    overlap = [{"type": "Ata", "org": "X", "url": "u", "text": "evento na Praça da Sé ontem"}]
    assert diario.related_acts({"title": "Natal na Praça da Sé", "summary": "", "text": ""}, overlap) == []


def test_announcement_reaches_draft_and_doc_link_is_checked():
    ann = {"title": "Rio Pequeno ganha a Praça 18 de Maio", "url": "https://prefeitura.sp.gov.br/w/praca",
           "published": "2026-11-27T10:00-03:00", "summary": "Avenida José Joaquim Seabra, Rua Venâncio Flores", "text": ""}
    ann["related"] = diario.related_acts(ann, PUBS)
    city = {"notices": [], "floods": None, "weather": [], "diario": None, "prefeitura": [ann]}
    prompt = draft.build_prompt("Sábado", [], {"url": "u", "text": ""}, None, city)
    assert "COMUNICADOS OFICIAIS" in prompt and "ATO POSSIVELMENTE RELACIONADO" in prompt
    law = ann["related"][0]["url"]
    story = {"kicker": "k", "title": "t", "body": "b", "source": "Prefeitura (comunicado oficial)",
             "source_url": ann["url"], "doc_url": law}
    allowed = {ann["url"], law}
    assert draft.check({"lead": {"source_url": ann["url"]}, "stories": [story], "agenda": []}, allowed) == []
    assert draft.check({"lead": {"source_url": ann["url"]}, "stories": [dict(story, doc_url="https://inventado")],
                        "agenda": []}, allowed)
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    ed["stories"] = [story]
    page = render.render(ed)
    assert "Fonte: Prefeitura (comunicado oficial)" in page and "Ato no Diário Oficial" in page
    assert "Câmara e Prefeitura" in page
