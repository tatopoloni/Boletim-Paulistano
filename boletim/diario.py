"""Read the Diário Oficial da Cidade (city gazette) and pick "around town" items.

One URL holds a whole edition as HTML:
    md_epubli_controlador.php?acao=edicao_consultar&dta=dd/mm/aaaa
Inside: <h2 class="orgao"> (issuing body), <h3 class="unidade"> (unit) and one
<article class="publicacao"> per act, with its type and a permanent link.

What we keep, all from public acts:
  lei        laws and decrees signed by the mayor
  mesas      permits for sidewalk tables/chairs and parklets ("Espaço Legal")
  licenca    operating licences granted to companies (enriched by CNPJ lookup)
  cassacao   revoked permits/licences
  interdicao building closures and re-openings by the subprefeituras
Personal tax numbers (CPF) are removed before anything leaves this module.
"""
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from html import unescape

import requests

from .fetch_camara import HEADERS

DO = "https://diariooficial.prefeitura.sp.gov.br"
TOKEN = re.compile(r'<h2 class="orgao"[^>]*>(.*?)</h2>|<h3 class="unidade"[^>]*>(.*?)</h3>'
                   r'|<article class="publicacao">(.*?)</article>', re.S)
CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
CNPJ = re.compile(r"\b(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})\b")


def clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def edition_url(day: datetime) -> str:
    return f"{DO}/md_epubli_controlador.php?acao=edicao_consultar&dta={day:%d}%2F{day:%m}%2F{day:%Y}"


def parse_edition(page: str) -> list[dict]:
    pubs, org, unit = [], None, None
    for m in TOKEN.finditer(page):
        if m.group(1):
            org = clean(m.group(1))
        elif m.group(2):
            unit = clean(m.group(2))
        else:
            art = m.group(3)
            head = re.search(r'class="tipoDocumento"[^>]*>(.*?)</h4>', art, re.S)
            link = re.search(r'href="(https?://diariooficial\.prefeitura\.sp\.gov\.br/md_epubli_visualizar\.php\?[^"]+)"', art)
            kind = clean(re.sub(r"Documento:.*", "", head.group(1), flags=re.S)).strip(" |") if head else ""
            body = clean(art[head.end():] if head else art)
            pubs.append({"org": org, "unit": unit, "type": kind, "url": unescape(link.group(1)) if link else None,
                         "text": CPF.sub("[CPF omitido]", body)})
    return pubs


def fetch_latest_edition(today: datetime, max_back: int = 4, session=requests) -> tuple[datetime | None, list[dict]]:
    """Most recent edition before `today` (editions come out on working days)."""
    for back in range(1, max_back + 1):
        day = today - timedelta(days=back)
        page = session.get(edition_url(day), headers=HEADERS, timeout=120).text
        pubs = parse_edition(page)
        if pubs:
            return day, pubs
    return None, []


def classify(p: dict) -> str | None:
    t, text, org = p["type"].lower(), p["text"], (p["org"] or "")
    low = text.lower()
    if org.startswith("Gabinete do Prefeito") and t in ("lei", "decreto"):
        return "lei"
    if "deferido" in t and re.search(r"permiss[ãa]o de uso para (mesas|espa[çc]o legal)|espa[çc]o legal", low):
        return "mesas"
    if "deferido" in t and "licença de funcionamento" in low and CNPJ.search(text):
        return "licenca"
    if "cassa" in t:
        return "cassacao"
    if org.startswith("Subprefeitura") and re.search(r"\b(des)?interdi[çc][ãa]o\b", low):
        return "interdicao"
    return None


def pick(pubs: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for p in pubs:
        k = classify(p)
        if k:
            out.setdefault(k, []).append(p)
    return out


def licence_companies(licencas: list[dict]) -> list[dict]:
    """One entry per company: CNPJ digits, name as published, subprefeitura, act link."""
    seen, out = set(), []
    for p in licencas:
        m = CNPJ.search(p["text"])
        digits = re.sub(r"\D", "", m.group(1))
        if digits in seen:
            continue
        seen.add(digits)
        name = re.search(r"empresa (.+?) CNPJ", p["text"])
        out.append({"cnpj": digits, "name": name.group(1).strip() if name else "", "sub": p["org"], "url": p["url"]})
    return out


# Business types worth a line in "Pela cidade" (CNAE 2.3 divisions / groups)
INTERESTING = [("56", "bar ou restaurante"), ("47", "comércio"), ("90", "cultura"), ("91", "cultura"),
               ("93", "esporte e lazer"), ("96", "serviços pessoais"), ("55", "hospedagem"), ("8591", "ensino livre"),
               ("8592", "ensino de arte e cultura"), ("8593", "ensino de idiomas")]


def business_kind(cnae: str) -> str | None:
    for prefix, label in INTERESTING:
        if cnae.startswith(prefix):
            return label
    return None


def lookup_cnpj(cnpj: str, session=requests) -> dict | None:
    """Public registry data for a CNPJ (BrasilAPI, falling back to minhareceita.org)."""
    for url in (f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}", f"https://minhareceita.org/{cnpj}"):
        try:
            r = session.get(url, timeout=20)
            if r.status_code == 200:
                d = r.json()
                return {"trade_name": (d.get("nome_fantasia") or "").strip(), "legal_name": d.get("razao_social", ""),
                        "cnae": str(d.get("cnae_fiscal", "")), "activity": d.get("cnae_fiscal_descricao", ""),
                        "street": " ".join(x for x in (d.get("descricao_tipo_de_logradouro"), d.get("logradouro"), d.get("numero")) if x),
                        "neighbourhood": d.get("bairro", ""), "opened": d.get("data_inicio_atividade", "")}
        except (requests.RequestException, ValueError):
            continue
    return None


def enrich(companies: list[dict], limit: int = 150, pause: float = 0.4, session=requests) -> list[dict]:
    """Look up companies and keep the street-level businesses readers care about."""
    kept = []
    for c in companies[:limit]:
        info = lookup_cnpj(c["cnpj"], session=session)
        time.sleep(pause)
        if not info:
            continue
        kind = business_kind(info["cnae"])
        if kind:
            kept.append({**c, **info, "kind": kind})
    return kept


def licence_summary(licencas: list[dict]) -> dict:
    by_sub = Counter((p["org"] or "?").replace("Subprefeitura de ", "").replace("Subprefeitura da ", "")
                     .replace("Subprefeitura do ", "").replace("Subprefeitura ", "") for p in licencas)
    return {"total": len(licencas), "by_sub": by_sub.most_common(8)}
