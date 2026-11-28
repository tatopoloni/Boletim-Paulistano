"""Offline tests for the Diário Oficial reader, using real acts from the 27/11/2026 edition."""
import json
from pathlib import Path
from types import SimpleNamespace

from boletim import diario, draft, render

FX = Path(__file__).parent / "fixtures"
PAGE = (FX / "diario_trecho.html").read_text(encoding="utf-8")


def test_parse_and_classify_real_acts():
    pubs = diario.parse_edition(PAGE)
    assert len(pubs) == 7 and all(p["url"] for p in pubs)
    acts = diario.pick(pubs)
    assert {k: len(v) for k, v in acts.items()} == {"lei": 1, "licenca": 2, "interdicao": 1, "mesas": 1, "cassacao": 1}
    assert "Praça 18 de Maio" in acts["lei"][0]["text"]
    assert acts["mesas"][0]["org"].startswith("Subprefeitura")


def test_cpf_never_leaves_the_reader():
    raw_has_cpf = bool(diario.CPF.search(diario.clean(PAGE)))
    pubs = diario.parse_edition(PAGE)
    assert raw_has_cpf and not any(diario.CPF.search(p["text"]) for p in pubs)
    assert any("[CPF omitido]" in p["text"] for p in pubs)


class Registry:
    """Stand-in for BrasilAPI: one bar, one transport company."""
    def get(self, url, **kw):
        cnpj = url.rstrip("/").split("/")[-1]
        bar = cnpj.endswith("1")
        body = {"nome_fantasia": "Bar do Teste" if bar else "", "razao_social": "X LTDA",
                "cnae_fiscal": 5611204 if bar else 4930202, "cnae_fiscal_descricao": "Bares" if bar else "Transporte",
                "descricao_tipo_de_logradouro": "RUA", "logradouro": "AUGUSTA", "numero": "10", "bairro": "CONSOLACAO",
                "data_inicio_atividade": "2026-10-01"}
        return SimpleNamespace(status_code=200, json=lambda: body)


def test_licences_grouped_and_enriched():
    acts = diario.pick(diario.parse_edition(PAGE))
    companies = diario.licence_companies(acts["licenca"])
    assert companies and all(len(c["cnpj"]) == 14 for c in companies)
    fake = [{"cnpj": "00000000000101", "name": "A", "sub": "Subprefeitura Sé", "url": "u1"},
            {"cnpj": "00000000000102", "name": "B", "sub": "Subprefeitura Sé", "url": "u2"}]
    kept = diario.enrich(fake, pause=0, session=Registry())
    assert [k["trade_name"] for k in kept] == ["Bar do Teste"] and kept[0]["kind"] == "bar ou restaurante"
    assert kept[0]["street"] == "RUA AUGUSTA 10"
    summary = diario.licence_summary(acts["licenca"])
    assert summary["total"] == 2 and summary["by_sub"][0][1] == 2


def test_gazette_reaches_draft_check_and_page():
    pubs = diario.parse_edition(PAGE)
    acts = diario.pick(pubs)
    lic = acts.pop("licenca")
    do = {"date": "27/11/2026", "edition_url": "https://diariooficial.prefeitura.sp.gov.br/ed", "acts": acts,
          "summary": diario.licence_summary(lic), "businesses": []}
    city = {"notices": [], "floods": None, "weather": [], "diario": do}
    prompt = draft.build_prompt("Sábado", [], {"url": "u", "text": ""}, None, city)
    assert "DIÁRIO OFICIAL DE 27/11/2026" in prompt and "[LEIS E DECRETOS]" in prompt
    law_url = acts["lei"][0]["url"]
    item = {"kind": "lei", "title": "Rio Pequeno ganha a Praça 18 de Maio", "body": "b", "where": "Rio Pequeno",
            "source_url": law_url}
    allowed = {do["edition_url"]} | {p["url"] for v in acts.values() for p in v}
    assert draft.check({"lead": {"source_url": law_url}, "stories": [], "agenda": [], "pela_cidade": [item]}, allowed) == []
    ed = json.loads((Path(__file__).parents[1] / "data" / "2026-11-28.json").read_text(encoding="utf-8"))
    ed["pela_cidade"] = [item]
    ed["licencas_resumo"] = {**do["summary"], "date": "27/11/2026", "url": do["edition_url"]}
    page = render.render(ed)
    assert 'id="pela"' in page and "Praça 18 de Maio" in page and "Licenças de funcionamento" in page


def test_prompt_orders_businesses_newest_first_and_warns():
    old = {"trade_name": "Academia Antiga", "legal_name": "", "activity": "Condicionamento físico", "street": "R A 1",
           "neighbourhood": "Perdizes", "sub": "Subprefeitura da Lapa", "opened": "1995-11-23", "url": "u1"}
    new = dict(old, trade_name="Bar Novo", opened="2026-10-01", url="u2")
    do = {"date": "27/11/2026", "edition_url": "e", "acts": {}, "summary": {"total": 2}, "businesses": [old, new]}
    prompt = draft.build_prompt("Sábado", [], {"url": "u", "text": ""}, None,
                                {"notices": [], "floods": None, "weather": [], "diario": do})
    assert prompt.index("Bar Novo") < prompt.index("Academia Antiga")
    assert "licença não é inauguração" in draft.SYSTEM
