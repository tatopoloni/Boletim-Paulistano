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


MIN_PUBS = 50


def fetch_latest_edition(today: datetime, max_back: int = 4, session=requests) -> tuple[datetime | None, list[dict]]:
    """Most recent full edition, today's included (it is online by early morning).

    Some dates carry only a special edition (one balance sheet, say), so an edition
    with fewer than MIN_PUBS acts is skipped in favour of an earlier one."""
    for back in range(0, max_back + 1):
        day = today - timedelta(days=back)
        page = session.get(edition_url(day), headers=HEADERS, timeout=120).text
        pubs = parse_edition(page)
        if len(pubs) >= MIN_PUBS:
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


# ---------- Health inspection (Vigilância Sanitária) ----------
# Notices list entries as "process / business / [CNPJ] / address / document / date" under headings such as
# "TERMO DE INTERDIÇÃO DE ESTABELECIMENTO" or "TERMO DE INUTILIZAÇÃO DE PRODUTO". The action label is the
# gazette's own heading, never a paraphrase: closing a business and seizing a product are different things.
HEADING = re.compile(r"(TERMO DE [A-ZÀ-Ú ]+?|AUTO DE IMPOSI[ÇC][ÃA]O DE PENALIDADE|AUTO DE INFRA[ÇC][ÃA]O)(?=\s*\d{4}\.\d{4}/)")
PROCESS = re.compile(r"\b\d{4}\.\d{4}/\d{7}-\d\b")
ADDRESS = re.compile(r"^(rua|r\.|av\.|avenida|av |estrada|estr\.|pra[çc]a|p[çc]a\.|alameda|al\.|travessa|tv\.|largo|rodovia|viela)", re.I)
# Company markers must be whole words ("SA" inside "SANTOS" is not "S/A"); trade words may be prefixes.
BUSINESS_WORDS = re.compile(r"\b(ltda|s/a|s\.a\.?|sa|me|epp|eireli|bar|pet|cia)\b", re.I)
BUSINESS_PREFIX = re.compile(r"\b(drogaria|farm[áa]cia|mercad|supermerc|padaria|panifica|restaurante|lanchonete|pizzaria|"
                             r"a[çc]ougue|cl[íi]nica|hospital|com[ée]rcio|distribuidora|hortifruti|pastelaria|sorveteria|"
                             r"confeitaria|buffet|hotel|escola|creche|academia|odonto|laborat|assoc|instituto|empresa)", re.I)


def looks_like_business(name: str, has_cnpj: bool) -> bool:
    return has_cnpj or bool(BUSINESS_WORDS.search(name) or BUSINESS_PREFIX.search(name))


SEVERITY = ["interdição de estabelecimento", "interdição total", "interdição parcial", "interdição", "inutilização",
            "apreensão", "interdição de produto", "imposição de penalidade", "infração", "desinterdição"]


def action_label(heading: str) -> str:
    label = re.sub(r"^(TERMO|AUTO) DE ", "", heading.strip()).lower()
    return label[:1].upper() + label[1:]


def severity(label: str) -> int:
    low = label.lower()
    if low.startswith("desinterdi"):
        return len(SEVERITY)
    if "interdi" in low and "produto" in low:
        return SEVERITY.index("interdição de produto")
    return next((i for i, k in enumerate(SEVERITY) if k in low), len(SEVERITY) - 1)


def parse_health(pubs: list[dict]) -> list[dict]:
    """One entry per business: name, address, inspection unit, the gazette's own action labels, link."""
    found: dict[str, dict] = {}
    for p in pubs:
        if not re.search(r"vigil[âa]ncia (sanit|em sa[úu]de)|UVIS", p["unit"] or "", re.I):
            continue
        text = p["text"]
        marks = list(HEADING.finditer(text))
        for i, m in enumerate(marks):
            section = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
            for chunk in PROCESS.split(section)[1:]:
                fields = [f.strip(" .,;") for f in chunk.split("/") if f.strip(" .,;")]
                if not fields:
                    continue
                name = fields[0]
                cnpj = CNPJ.search(chunk)
                if not looks_like_business(name, bool(cnpj)) or len(name) > 90:
                    continue                      # likely a private individual, or a parsing miss: leave out
                key = name.lower().rstrip(" .")
                entry = found.setdefault(key, {"business": name, "address": "", "cnpj": "", "actions": [],
                                               "unit": re.sub(r"\s*-\s*Vigil.*", "", p["unit"] or ""), "url": p["url"]})
                entry["address"] = entry["address"] or next((f for f in fields[1:] if ADDRESS.match(f)), "")
                entry["cnpj"] = entry["cnpj"] or (re.sub(r"\D", "", cnpj.group(1)) if cnpj else "")
                label = action_label(m.group(1))
                if label not in entry["actions"]:
                    entry["actions"].append(label)
    for e in found.values():
        e["actions"].sort(key=severity)
    return sorted(found.values(), key=lambda e: severity(e["actions"][0]))


# ---------- Public money: contracts and tenders ----------
CONTRACT_TYPES = re.compile(r"^(extrato|homologa)", re.I)
TENDER_TYPES = re.compile(r"^(abertura|despacho autorizat[óo]rio de abertura)", re.I)
MONEY = re.compile(r"R\$\s*([\d.]+,\d{2})")
VALUE_LABEL = re.compile(r"(valor (total|global|estimado|anual)[^R]{0,40}|valor da contrata[çc][ãa]o[^R]{0,20}|consumo anual global[^R]{0,10}|"
                         r"perfazendo o valor de|valor:)\s*R\$\s*([\d.]+,\d{2})", re.I)


def brl(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def contract_value(text: str) -> float | None:
    m = VALUE_LABEL.search(text)
    if m:
        return brl(m.group(3))
    vals = [brl(v) for v in MONEY.findall(text)]
    return max(vals) if vals else None


def first(patterns: list[str], text: str, limit: int = 140) -> str:
    for rx in patterns:
        m = re.search(rx, text, re.I | re.S)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" .,:-(–")[:limit].rstrip(" (,–-")
    return ""


def parse_contracts(pubs: list[dict]) -> list[dict]:
    out = []
    for p in pubs:
        if not CONTRACT_TYPES.match(p["type"]) or p["type"].lower().startswith("homolog"):
            continue
        t = p["text"]
        contractor = first([r"CONTRATAD[AO](?: ?/ ?DETENTORA)?:\s*(.+?)(?: - | – |,)?\s*CNPJ",
                            r"Contratado\(a\)\s+(.+?)\s+Tipo de Pessoa",
                            r"Nome do Contratado \(entidade parceira\)\s+(.+?)\s+CNPJ"], t, 100)
        obj = first([r"OBJETO(?: DO ADITAMENTO| DO CONTRATO)?:\s*(.+?)(?:VALOR|DOTA[ÇC][ÃA]O|VIG[ÊE]NCIA|PRAZO|CONSUMO|$)",
                     r"Objeto do Contrato\s+(.+?)\s+Nome do Contratante",
                     r"S[íi]ntese \(Texto do Despacho\)\s+(.+?)(?:perfazendo|Data de Publica|$)"], t, 260)
        contractor = re.sub(r"\s+(e|-)$", "", contractor)
        if len(obj) < 25:                           # label found but text cut short: take a longer stretch
            obj = first([r"OBJETO[^:]*:\s*(.{25,260})"], t, 260) or obj
        low = t.lower()
        flags = [f for f, rx in (("emergencial", r"emergencia"), ("sem licitação", r"dispensa de licita|inexigibilidade"),
                                 ("emenda parlamentar", r"emenda parlamentar")) if re.search(rx, low)]
        if re.search(r"ata de registro de pre", p["type"] + " " + low, re.I):
            kind = "ata de registro de preços"          # a ceiling for future purchases, not money spent
        elif re.search(r"aditiv|aditamento", p["type"], re.I):
            kind = "aditivo"
        elif "termo de fomento" in low or "termo de colabora" in low:
            kind = "parceria"
        else:
            kind = "contrato"
        out.append({"org": p["org"], "kind": kind, "contractor": contractor, "object": obj,
                    "value": contract_value(t), "flags": flags, "url": p["url"]})
    seen, uniq = set(), []
    for c in out:                                   # the same extract is sometimes published twice
        key = (re.sub(r"\W", "", c["contractor"].lower()), c["value"], re.sub(r"\W", "", c["object"].lower())[:50])
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


def parse_tenders(pubs: list[dict]) -> list[dict]:
    out = []
    for p in pubs:
        if not TENDER_TYPES.match(p["type"]):
            continue
        t = p["text"]
        out.append({"org": p["org"], "object": first([r"Objeto da licita[çc][ãa]o\s+(.+?)\s+Processo",
                                                      r"objetivando (?:o |a )?(.+?)(?:, com fundamento|\. |$)"], t, 260),
                    "session": first([r"Data da sess[ãa]o\s+(\d{2}/\d{2}/\d{4})"], t, 10),
                    "estimate": contract_value(t), "url": p["url"]})
    return out


def money_summary(contracts: list[dict]) -> dict:
    """Totals keep real commitments (contracts, extensions, partnerships) apart from price-registration ceilings."""
    spend = [c for c in contracts if c["value"] and c["kind"] != "ata de registro de preços"]
    atas = [c for c in contracts if c["value"] and c["kind"] == "ata de registro de preços"]
    by_org = Counter()
    for c in spend:
        by_org[c["org"]] += c["value"]
    pick = lambda cs: [{k: c[k] for k in ("org", "kind", "contractor", "object", "value", "flags", "url")}
                       for c in sorted(cs, key=lambda c: c["value"], reverse=True)[:6]]
    return {"count": len(contracts), "total": round(sum(c["value"] for c in spend), 2),
            "atas_count": len(atas), "atas_total": round(sum(c["value"] for c in atas), 2),
            "by_org": [(o, round(v, 2)) for o, v in by_org.most_common(5)],
            "top": pick(spend), "top_atas": pick(atas)[:3],
            "flagged": [{k: c[k] for k in ("org", "kind", "contractor", "object", "value", "flags", "url")}
                        for c in contracts if c["flags"]][:8]}


# ---------- Linking announcements to the gazette ----------
STOP = set("""prefeitura paulo cidade municipal secretaria programa projeto pessoas moradores região regiao
servicos serviços atendimento através atraves também tambem durante segundo partir sobre entre ainda
milhões milhoes bilhões bilhoes unidade unidades realiza realizou novembro dezembro janeiro outubro""".split())


def key_terms(text: str) -> set[str]:
    """Distinctive terms: proper-name runs and long uncommon words, plus R$ figures."""
    names = {m.lower() for m in re.findall(r"(?:[A-ZÀ-Ú][\wÀ-ú]+(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ú][\wÀ-ú]+)+)", text)}
    words = {w for w in re.findall(r"[a-zà-ú]{8,}", text.lower()) if w not in STOP}
    money = set(re.findall(r"R\$\s*[\d.,]+\s*(?:mil|milh[õo]es|bilh[õo]es)?", text))
    return {t for t in names | words | money if t.lower() not in STOP and "são paulo" not in t.lower()}


def related_acts(announcement: dict, pubs: list[dict], k: int = 3, max_df: int = 3) -> list[dict]:
    """Gazette acts that share distinctive terms with an announcement.

    Only terms that are rare in this edition count (found in at most `max_df` acts): common phrases such as a
    department's name or "Praça da Sé" link everything to everything. A match needs one rare proper name or
    figure plus at least one more rare term.
    """
    terms = key_terms(announcement["title"] + ". " + announcement.get("summary", "") + ". " + announcement.get("text", "")[:1500])
    lows = [p["text"].lower() for p in pubs]
    rare = {t for t in terms if 0 < sum(1 for low in lows if t.lower() in low) <= max_df}
    strong = {t for t in rare if " " in t or t.startswith("R$")}
    scored = []
    for p, low in zip(pubs, lows):
        hits = {t for t in rare if t.lower() in low}
        hits = {t for t in hits if not any(t != o and t.lower() in o.lower() for o in hits)}   # "praça da sé" ⊂ "na praça da sé"
        if len(hits) >= 2 and hits & strong:
            scored.append((len(hits & strong) * 3 + len(hits), sorted(hits), p))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for score, hits, p in scored[:k]:
        i = p["text"].lower().find(sorted(hits, key=len, reverse=True)[0].lower())
        out.append({"type": p["type"], "org": p["org"], "url": p["url"], "matched": hits[:6],
                    "snippet": p["text"][max(0, i - 200): i + 400]})
    return out
