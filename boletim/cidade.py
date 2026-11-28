"""City sources: traffic and works notices (Prefeitura) and flooding (CGE).

Prefeitura notices: CET / mobility, public works (SIURB) and subprefeituras all
publish articles in the same Liferay format: title in og:title, summary in
og:description, date in .psp-date-title, text in .psp-news-text.

CGE: alagamentos.jsp?dataBusca=dd/mm/aaaa lists every flooding point of a day,
by zone and neighbourhood, each marked active/inactive and passable/impassable.
feed_rss.jsp carries the CGE's weather bulletins and alerts.
"""
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape

import requests

from .fetch_camara import BRT, HEADERS, strip_html

PREF = "https://prefeitura.sp.gov.br/web"
SECTIONS = {
    "secretaria_executiva_de_transporte_e_mobilidade_urbana": "CET / Mobilidade",
    "obras": "Obras (SIURB)",
    "subprefeituras": "Subprefeituras",
}
NAV_SLUGS = re.compile(r"acesso|quadro|legislacao|lgpd|atas|bosques|florecidade|autorizacoes|ouvidoria|servicos|participacao")
MESES = {m: i + 1 for i, m in enumerate(["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
                                          "agosto", "setembro", "outubro", "novembro", "dezembro"])}
CGE = "https://www.cgesp.org/v3"


# ---------- Prefeitura notices ----------

def article_links(page: str, section: str) -> list[str]:
    links = re.findall(rf'href="(https://prefeitura\.sp\.gov\.br/web/{section}/w/[^"#?]+)"', page)
    return [u for u in dict.fromkeys(links) if not NAV_SLUGS.search(u.split("/w/")[1].lower())]


def parse_date(text: str) -> datetime | None:
    m = re.search(r"(\d{1,2}) de (\w+) de (\d{4}).*?(\d{1,2}):(\d{2})", text)
    if not m or m.group(2).lower() not in MESES:
        return None
    d, mes, y, hh, mm = m.groups()
    return datetime(int(y), MESES[mes.lower()], int(d), int(hh), int(mm), tzinfo=BRT)


def parse_article(page: str, url: str) -> dict | None:
    date_m = re.search(r'class="psp-date-title">\s*([^<]+)', page)
    title_m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    if not (date_m and title_m):
        return None
    published = parse_date(date_m.group(1))
    if not published:
        return None
    desc = re.search(r'<meta property="og:description" content="([^"]*)"', page)
    body_m = re.search(r'class="psp-news-text[^"]*"[^>]*>(.*?)(?:<div class="psp-|<footer)', page, flags=re.S)
    body = strip_html(body_m.group(1)) if body_m else ""
    return {"url": url, "title": unescape(title_m.group(1)), "summary": unescape(desc.group(1)) if desc else "",
            "published": published.isoformat(timespec="minutes"), "text": body[:3500]}


def fetch_notices(hours: int = 48, per_section: int = 15, session=requests) -> list[dict]:
    """Prefeitura notices (closures, works, maintenance) published in the last `hours` hours."""
    cutoff = datetime.now(BRT) - timedelta(hours=hours)
    out = []
    for section, label in SECTIONS.items():
        urls = []
        for page_url in (f"{PREF}/{section}/noticias", f"{PREF}/{section}/home" if section != "obras" else f"{PREF}/obras"):
            try:
                urls += article_links(session.get(page_url, headers=HEADERS, timeout=40).text, section)
            except requests.RequestException as err:
                print(f"could not list {page_url}: {err}")
        old_in_a_row = 0
        for url in list(dict.fromkeys(urls))[:per_section]:
            try:
                art = parse_article(session.get(url, headers=HEADERS, timeout=40).text, url)
            except requests.RequestException:
                continue
            if not art:
                continue
            if datetime.fromisoformat(art["published"]) < cutoff:
                old_in_a_row += 1
                if old_in_a_row >= 3:
                    break
                continue
            old_in_a_row = 0
            art["source"] = label
            out.append(art)
    return sorted(out, key=lambda a: a["published"], reverse=True)


# ---------- Prefeitura (central press office) ----------

PREF_PAGES = ["https://prefeitura.sp.gov.br/noticias", "https://prefeitura.sp.gov.br/"]
PREF_SKIP = re.compile(r"agenda-do-prefeito|acesso|lgpd|ouvidoria|servicos")


def fetch_prefeitura(hours: int = 48, limit: int = 25, session=requests) -> list[dict]:
    """Official announcements from the Prefeitura's central news page, last `hours` hours."""
    cutoff = datetime.now(BRT) - timedelta(hours=hours)
    urls = []
    for page_url in PREF_PAGES:
        try:
            page = session.get(page_url, headers=HEADERS, timeout=40).text
        except requests.RequestException as err:
            print(f"could not list {page_url}: {err}")
            continue
        urls += [u for u in re.findall(r'href="(https://prefeitura\.sp\.gov\.br/w/[^"#?]+)"', page)
                 if not PREF_SKIP.search(u.split("/w/")[1].lower())]
    out = []
    for url in list(dict.fromkeys(urls))[:limit]:
        try:
            art = parse_article(session.get(url, headers=HEADERS, timeout=40).text, url)
        except requests.RequestException:
            continue
        if art and datetime.fromisoformat(art["published"]) >= cutoff:
            art["source"] = "Prefeitura (comunicado oficial)"
            out.append(art)
    return sorted(out, key=lambda a: a["published"], reverse=True)


# ---------- CGE flooding ----------

TOKEN = re.compile(
    r'class="tit-bairros">\s*([^<]+?)\s*<'                                          # zone
    r'|<td class="bairro[^"]*">\s*([^<]+?)\s*<'                                     # neighbourhood
    r'|<li class="(ativo|inativo)-(transitavel|intransitavel)"'                       # status
    r'|class="arial-descr-alag col-local">\s*([^<]*?)\s*<br/>\s*([^<]+?)\s*</li>'    # time + street
    r'|class="arial-descr-alag">\s*Sentido:\s*([^<]*?)\s*<br/>\s*Refer[^:]*:\s*([^<]*?)\s*</li>', re.S)


def parse_floods(page: str) -> list[dict]:
    points, zone, hood, cur = [], None, None, None
    for m in TOKEN.finditer(page):
        if m.group(1):
            zone = unescape(m.group(1))
        elif m.group(2):
            hood = unescape(m.group(2))
        elif m.group(3):
            cur = {"zone": zone, "neighbourhood": hood, "active": m.group(3) == "ativo",
                   "passable": m.group(4) == "transitavel"}
            points.append(cur)
        elif m.group(6) and cur is not None:
            cur["time"], cur["street"] = unescape(m.group(5)), unescape(m.group(6))
        elif m.group(7) is not None and cur is not None:
            cur["direction"], cur["reference"] = unescape(m.group(7)), unescape(m.group(8))
    return points


def flood_url(day: datetime) -> str:
    return f"{CGE}/alagamentos.jsp?dataBusca={day:%d/%m/%Y}"


def fetch_floods(day: datetime, session=requests) -> list[dict]:
    return parse_floods(session.get(flood_url(day), headers=HEADERS, timeout=40).text)


def parse_rss(xml: str) -> list[dict]:
    items = []
    for block in re.findall(r"<item>(.*?)</item>", xml, flags=re.S):
        get = lambda tag: (re.search(rf"<{tag}>(.*?)</{tag}>", block, flags=re.S) or [None, ""])[1]
        published = None
        raw = get("pubDate")
        try:   # CGE writes Portuguese day/month names; translate the month for the parser
            en = raw
            for pt, eng in {"Dom": "Sun", "Seg": "Mon", "Ter": "Tue", "Qua": "Wed", "Qui": "Thu", "Sex": "Fri", "Sáb": "Sat",
                            "fev": "Feb", "abr": "Apr", "mai": "May", "ago": "Aug", "set": "Sep", "out": "Oct", "dez": "Dec"}.items():
                en = re.sub(rf"\b{pt}\b", eng, en, flags=re.I)
            # the feed says GMT but the times are São Paulo local time
            published = parsedate_to_datetime(en).replace(tzinfo=BRT).isoformat(timespec="minutes")
        except (TypeError, ValueError):
            pass
        items.append({"id": get("guid"), "title": unescape(get("title")), "published": published,
                      "url": f"{CGE}/{get('link')}", "text": strip_html(unescape(get("description")))[:2000]})
    return items


def fetch_cge_news(session=requests) -> list[dict]:
    return parse_rss(session.get(f"{CGE}/feed_rss.jsp", headers=HEADERS, timeout=40).text)


ALERT_WORDS = re.compile(r"estado de (aten[çc][ãa]o|alerta)|alerta (m[áa]ximo|para alagamento)", re.I)


def is_alert(item: dict) -> bool:
    return bool(ALERT_WORDS.search(item["title"] + " " + item["text"][:600]))
