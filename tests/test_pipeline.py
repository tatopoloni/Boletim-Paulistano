"""Offline tests: no network, no API key. Run with: python -m pytest -q"""
import json
from types import SimpleNamespace

from boletim import draft, fetch_camara, render

POST = {
    "date": "2026-11-26T20:17:35",
    "link": "https://www.saopaulo.sp.leg.br/blog/cpi-dos-devedores-vivo/",
    "title": {"rendered": "CPI dos Devedores: Vivo n&#227;o reconhece d&#237;vida"},
    "content": {"rendered": "<p>A d&iacute;vida &eacute; de R$ 481 milh&otilde;es.</p><script>x()</script><p>Segundo par&aacute;grafo.</p>"},
}
AGENDA_HTML = "<main><h2>Agenda de Audiências</h2><p>02/12 10:00 Comissão de Política Urbana PL 775/2026</p><h2>TODAS AS AUDIÊNCIAS</h2><p>rodapé</p></main>"


class FakeSession:
    def get(self, url, **kw):
        if "wp-json" in url:
            return SimpleNamespace(json=lambda: [POST], raise_for_status=lambda: None)
        return SimpleNamespace(text=AGENDA_HTML, raise_for_status=lambda: None)


class FakeClient:
    def __init__(self, reply):
        self.messages = SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=reply)]))


def test_fetch_posts_cleans_html():
    posts = fetch_camara.fetch_posts(session=FakeSession())
    assert posts[0]["title"] == "CPI dos Devedores: Vivo não reconhece dívida"
    assert "R$ 481 milhões" in posts[0]["text"] and "x()" not in posts[0]["text"]


def test_agenda_cut():
    a = fetch_camara.fetch_agenda(session=FakeSession())
    assert "PL 775/2026" in a["text"] and "rodapé" not in a["text"]


def test_draft_flags_invented_source():
    posts = fetch_camara.fetch_posts(session=FakeSession())
    reply = json.dumps({
        "lead": {"kicker": "k", "title": "t", "body": ["p"], "source": "s", "source_url": posts[0]["url"]},
        "figures": [], "agenda": [],
        "stories": [{"kicker": "k", "title": "t", "body": "b", "source_url": "https://inventado.example/x"}],
    })
    edition, problems = draft.draft_edition("Sábado", posts, {"url": "u", "text": ""}, client=FakeClient("Aqui está:\n" + reply))
    assert edition["lead"]["title"] == "t"
    assert problems == ["source URL not in today's material: https://inventado.example/x"]


def test_render_escapes_and_bans_draft(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLETIM_PREVIEW", "1")
    ed = json.load(open("data/2026-11-28.json", encoding="utf-8"))
    ed["stories"][0]["title"] = "<script>alert(1)</script>"
    ed["status"], ed["note"] = "rascunho", "Protótipo de teste"
    html = render.render(ed)
    assert "<script>alert" not in html and "&lt;script&gt;" in html
    assert "Protótipo" in html
    ed["status"] = "publicado"
    assert "Protótipo" not in render.render(ed)


def test_draft_reads_tool_call():
    posts = fetch_camara.fetch_posts(session=FakeSession())
    edition_in = {"lead": {"kicker": "k", "title": "via ferramenta", "body": ["p"], "source": "s", "source_url": posts[0]["url"]},
                  "figures": [], "stories": [], "agenda": []}
    block = SimpleNamespace(type="tool_use", name="publicar_edicao", input=edition_in)
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(type="thinking"), block])))
    edition, problems = draft.draft_edition("Sábado", posts, {"url": "u", "text": ""}, client=client)
    assert edition["lead"]["title"] == "via ferramenta" and problems == []


def test_draft_retries_bad_json():
    posts = fetch_camara.fetch_posts(session=FakeSession())
    good = json.dumps({"lead": {"kicker": "k", "title": "ok", "body": ["p"], "source": "s", "source_url": posts[0]["url"]},
                       "figures": [], "stories": [], "agenda": []})
    replies = iter(['{"lead": {"title": "quebrado" "x"}}', good])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(content=[SimpleNamespace(type="text", text=next(replies))])))
    edition, _ = draft.draft_edition("Sábado", posts, {"url": "u", "text": ""}, client=client)
    assert edition["lead"]["title"] == "ok"


def test_published_page_says_reviewed(monkeypatch):
    monkeypatch.delenv("BOLETIM_PREVIEW", raising=False)
    ed = json.load(open("data/2026-11-30.json", encoding="utf-8"))
    html = render.render(ed)
    assert render.REVIEWED_NOTE in html and "ainda não revisado" not in html


def test_empty_gazette_sections_show_latest_archive(monkeypatch):
    monkeypatch.delenv("BOLETIM_PREVIEW", raising=False)
    full = json.load(open("data/2026-11-30.json", encoding="utf-8"))
    thin = dict(full, date="2026-12-01", pela_cidade=[], licencas_resumo=None,
                dinheiro=[], dinheiro_resumo=None, vigilancia=None, cidade=[])
    ed = render.fill_from_archive(thin, [full])
    assert ed["_arquivo"] == {"pela": "2026-11-30", "dinheiro": "2026-11-30", "vigilancia": "2026-11-30"}
    html = render.render(ed)
    assert html.count('class="arq"') == 3 and "segunda, 30/11" in html
    assert 'id="cidade"' not in html            # traffic and weather go stale: hidden, not archived
    assert render.fill_from_archive(full, [thin])["_arquivo"] == {}


def test_latest_edition_skips_special_editions():
    from datetime import datetime
    from boletim import diario
    art = '<h2 class="orgao">Org</h2><article class="publicacao"><h4 class="tipoDocumento">Despacho</h4><p>x</p></article>'
    pages = {"01%2F12": art * 60, "30%2F11": art}
    class S:
        def get(self, url, **kw):
            return type("R", (), {"text": next((v for k, v in pages.items() if k in url), "")})()
    day, pubs = diario.fetch_latest_edition(datetime(2026, 12, 1), session=S())
    assert day.day == 1 and len(pubs) >= diario.MIN_PUBS
    pages.pop("01%2F12"); pages["27%2F11"] = art * 60
    day, _ = diario.fetch_latest_edition(datetime(2026, 12, 1), session=S())
    assert day.day == 27


def test_cut_off_reply_is_retried():
    from boletim import draft
    good = SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(type="tool_use", name=draft.TOOL["name"], input={"lead": {}})])
    cut = SimpleNamespace(stop_reason="max_tokens", content=good.content)
    replies = iter([cut, good])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: next(replies)))
    msg = draft.ask(client, model="x")
    import pytest
    with pytest.raises(ValueError):
        draft.extract(msg)
    assert draft.extract(draft.ask(client, model="x")) == {"lead": {}}


def test_section_archives(tmp_path):
    import shutil
    for f in ["2026-11-30.json", "2026-12-01.json"]:
        shutil.copy(f"data/{f}", tmp_path / f)
    render.main(tmp_path / "2026-12-01.json", tmp_path / "site")
    site = tmp_path / "site"
    front = (site / "index.html").read_text(encoding="utf-8")
    assert 'href="arquivo/pela.html"' in front and 'href="arquivo/camara.html"' in front
    pela = (site / "arquivo" / "pela.html").read_text(encoding="utf-8")
    assert "Praça 18 de Maio" in pela and "Origens Veredas" not in pela   # past days only, not today
    assert '../edicoes/2026-11-30.html' in pela
    old = (site / "edicoes" / "2026-11-30.html").read_text(encoding="utf-8")
    assert 'href="../arquivo/pela.html"' in old
