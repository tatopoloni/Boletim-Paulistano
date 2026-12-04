"""Render a day's edition (data/YYYY-MM-DD.json) into a static site page.

Usage: python -m boletim.render data/2026-11-28.json site/
Writes site/index.html and site/edicoes/YYYY-MM-DD.html.
"""
import os
import json
from datetime import datetime
import sys
from html import escape
from pathlib import Path

SITE_NAME = "Boletim Paulistano"
TAGLINE = "O que a Câmara e a Prefeitura de São Paulo decidiram, sem você precisar assistir a quatro horas de sessão."

CSS = """
/* VOICE everyday civic news: calm, dense, trustworthy
   IDEA a São Paulo metrô line map: the week's agenda is a line, each meeting a station
   PICTURE the agenda drawn as a red metrô line with stations and hanging times
   COLOUR white / near-black ink; red leads; masthead stripe in the city flag's colours (white, red, green, gold, black)
   TYPE Archivo (display, UI) + Source Serif 4 (story text)
   LAYOUT laptop: lead + figures left, agenda line right; phone: masthead, lead, line, stories */
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#111214);--ink:light-dark(#141414,#ececec);--soft:light-dark(#5b5b5b,#a4a4a4);--rule:light-dark(#e2e2e2,#2b2c30);--red:light-dark(#D52B1E,#ff5a4e);--panel:light-dark(#f5f5f4,#1a1b1e)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Archivo",system-ui,sans-serif;overflow-x:clip}
a{color:inherit;text-decoration-color:var(--red);text-underline-offset:3px}
.wrap{max-width:1240px;margin:0 auto;padding:0 max(4vw,16px)}
.proto{background:var(--panel);font-size:13px;color:var(--soft);padding:8px 0;border-bottom:1px solid var(--rule)}
.stripe{display:flex;height:10px;border-bottom:1px solid var(--rule)}.stripe i{display:block}
header.mast{padding:22px 0 18px;border-bottom:1px solid var(--rule);position:relative}
.mrow{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:12px 32px}
.name{font-weight:800;font-size:clamp(34px,5vw,52px);line-height:1.02;letter-spacing:-.025em;margin:0}
.name b{color:var(--red);font-weight:800}
.tag{margin:6px 0 0;color:var(--soft);max-width:56ch}
nav{display:flex;flex-wrap:wrap;gap:4px 20px;font-weight:600;font-size:15px}
nav a{text-decoration:none;padding:10px 0}nav a:hover{color:var(--red)}
.top{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:clamp(24px,4vw,56px);padding:28px 0 40px}
.date{font-weight:600;color:var(--red);margin:0 0 6px}
.kick{font-size:14px;font-weight:700;color:var(--red);margin:0 0 6px}
h1{font-size:clamp(30px,3.6vw,44px);line-height:1.06;letter-spacing:-.02em;margin:0 0 18px;text-wrap:balance}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,11em),1fr));gap:0 24px;border-block:1px solid var(--rule);margin:0 0 20px}
.figs div{padding:12px 0;min-width:0}
.figs strong{display:block;font-size:clamp(24px,2.6vw,32px);font-weight:800;letter-spacing:-.02em;line-height:1.1;text-wrap:balance;overflow-wrap:anywhere;margin-bottom:4px}
.mais{margin:20px 0 0;font-weight:600}.mais a{color:var(--red)}
.arq{background:var(--tint,rgba(127,127,127,.12));border-left:3px solid var(--red);padding:8px 12px;margin:0 0 12px;font-size:14px}
.figs span{font-size:14px;color:var(--soft)}
.serif{font-family:"Source Serif 4",Georgia,serif;font-size:17px;line-height:1.6}
.serif p{margin:0 0 14px;max-width:68ch}
.src{font-size:14px;color:var(--soft)}
aside h2,.sec h2{font-size:22px;letter-spacing:-.01em;margin:0 0 4px}
aside .sub{font-size:14px;color:var(--soft);margin:0 0 16px}
.line{list-style:none;margin:0;padding:0;position:relative}
.line::before{content:"";position:absolute;left:68px;top:10px;bottom:10px;width:6px;border-radius:3px;background:var(--red)}
.line li{display:grid;grid-template-columns:52px 32px minmax(0,1fr);gap:0 8px;padding:0 0 16px;position:relative}
.line .d{font-weight:800;font-size:14px;line-height:1.2;text-align:right;padding-top:3px}
.line .d small{display:block;font-weight:500;color:var(--soft);font-size:13px;white-space:nowrap}
.line .st{width:20px;height:20px;border-radius:50%;background:var(--bg);border:4px solid var(--red);margin:2px 0 0 9px;position:relative;z-index:1}
.line li.now .st{background:var(--red);box-shadow:0 0 0 4px color-mix(in srgb,var(--red) 25%,transparent)}
.line .w{display:block;font-weight:600;line-height:1.3}
.line .m{display:block;font-size:13px;color:var(--soft);line-height:1.4;margin-top:2px}
.line li.now .w::after{content:"hoje";margin-left:8px;font-size:12px;font-weight:700;color:#fff;background:var(--red);padding:2px 7px;border-radius:9px;vertical-align:2px}
.sec{border-top:1px solid var(--ink);padding:24px 0 40px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 clamp(24px,4vw,56px)}
article.s{padding:18px 0;border-bottom:1px solid var(--rule)}
article.s h3{font-size:21px;line-height:1.2;letter-spacing:-.01em;margin:0 0 8px;text-wrap:balance}
article.s p{margin:0 0 8px}
.how{background:var(--panel);padding:28px 0 36px}
.how .cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:24px}
.how h3{font-size:16px;margin:0 0 4px}.how p{margin:0;font-size:15px;color:var(--soft)}
footer{padding:20px 0 32px;font-size:14px;color:var(--soft)}
a:focus-visible{outline:3px solid var(--red);outline-offset:2px}
.mright{display:flex;flex-wrap:wrap;align-items:center;gap:4px 20px}
.tema{width:44px;height:44px;display:grid;place-items:center;border:1px solid var(--rule);border-radius:50%;background:transparent;color:var(--ink);cursor:pointer;padding:0}
.tema:hover{border-color:var(--ink)}.tema:focus-visible{outline:3px solid var(--red);outline-offset:2px}
.tema svg{width:20px;height:20px}.tema .sol{display:none}
@media(max-width:600px){.tema{position:absolute;top:22px;right:max(4vw,16px)}.mast .name{padding-right:52px}}
:root[data-theme=dark] .tema .sol{display:block}:root[data-theme=dark] .tema .lua{display:none}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]) .tema .sol{display:block}:root:not([data-theme=light]) .tema .lua{display:none}}
.alert{background:#b3261e;color:#fff;padding:14px 0}
.alert .wrap{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 16px;align-items:start}
.alert strong{font-size:18px;font-weight:800;letter-spacing:-.01em}
.alert p{margin:0;font-size:15px;line-height:1.45}
.alert a{color:#fff;text-decoration-color:#fff}
.alert .lbl{font-weight:800;font-size:14px;background:#fff;color:#b3261e;padding:3px 9px;border-radius:12px;white-space:nowrap}
.city{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 clamp(24px,4vw,56px)}
.city li{padding:16px 0;border-bottom:1px solid var(--rule)}
.city .k{display:inline-block;font-size:13px;font-weight:700;padding:2px 9px;border-radius:10px;margin-bottom:8px;background:var(--panel)}
.city .k.alagamento,.city .k.tempo{background:color-mix(in srgb,#0455A1 16%,var(--bg));color:light-dark(#0455A1,#8cb8ff)}
.city .k.interdição,.city .k.obra{background:color-mix(in srgb,#FFD400 30%,var(--bg))}
.city h3{font-size:19px;line-height:1.25;margin:0 0 6px;text-wrap:balance}
.city p{margin:0 0 6px}
.city .ww{font-size:14px;color:var(--soft)}
.city .k.novo,.city .k.mesas{background:color-mix(in srgb,#007E5E 18%,var(--bg));color:light-dark(#00553f,#7fd8b9)}
.city .k.lei{background:color-mix(in srgb,#9B3894 16%,var(--bg));color:light-dark(#7a2a74,#e3a3dd)}
.city .k.fechamento{background:color-mix(in srgb,#d6261c 14%,var(--bg));color:var(--red)}
.town{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:clamp(24px,4vw,56px);align-items:start}
.town .city{grid-template-columns:minmax(0,1fr)}
.lic{background:var(--panel);padding:18px;border-radius:6px}
.lic h3{font-size:17px;margin:0 0 2px}
.lic p{margin:0 0 12px;font-size:14px;color:var(--soft)}
.lic .tot{font-size:36px;font-weight:800;letter-spacing:-.02em;margin:6px 0 2px;color:var(--ink)}
.bar{display:grid;grid-template-columns:minmax(0,7.5em) minmax(0,1fr) auto;gap:8px;align-items:center;font-size:14px;margin:6px 0}
.bar i{display:block;height:12px;background:#007E5E;border-radius:2px}
.bar b{font-variant-numeric:tabular-nums;font-weight:600}
.money{display:grid;grid-template-columns:repeat(auto-fit,minmax(11em,1fr));gap:0;border-block:1px solid var(--rule);margin:8px 0 18px}
.money div{padding:12px 16px 12px 0}.money strong{display:block;font-size:clamp(22px,2.4vw,30px);font-weight:800;letter-spacing:-.02em;line-height:1.1;text-wrap:balance;overflow-wrap:anywhere;margin-bottom:4px}
.money span{font-size:14px;color:var(--soft)}
.tbl{overflow-x:auto;margin:0 0 18px}
.tbl table{width:100%;border-collapse:collapse;font-size:15px}
.tbl th{text-align:left;font-size:13px;font-weight:600;color:var(--soft);padding:6px 10px 6px 0;border-bottom:1px solid var(--ink)}
.tbl td{padding:10px 10px 10px 0;border-bottom:1px solid var(--rule);vertical-align:top}
.tbl td.v{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;font-weight:600}
.tbl .act{display:inline-block;font-size:13px;padding:1px 8px;border-radius:9px;margin:0 4px 4px 0;background:var(--panel)}
.tbl .act.grave{background:color-mix(in srgb,#d6261c 14%,var(--bg));color:var(--red);font-weight:600}
.tbl .act.ok{background:color-mix(in srgb,#007E5E 16%,var(--bg));color:light-dark(#00553f,#7fd8b9)}
.note{font-size:14px;color:var(--soft);margin:0 0 6px;max-width:80ch}
@media(max-width:600px){.tbl table{font-size:14px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px;border-bottom:1px solid var(--rule)}.stack td{border:0;padding:2px 0;text-align:left}.stack td.v{text-align:left}}
@media(max-width:600px){.figs{grid-template-columns:repeat(3,minmax(0,1fr))}.figs strong{font-size:19px}.figs span{font-size:13px;display:block;line-height:1.35}.figs{gap:0 12px}nav{gap:0 16px}nav a{padding:8px 0}}
@media(max-width:860px){.top,.town{grid-template-columns:minmax(0,1fr)}.grid,.how .cols,.city{grid-template-columns:minmax(0,1fr)}}
@media(max-width:600px){.alert .wrap{grid-template-columns:minmax(0,1fr)}}
"""

# City of São Paulo flag: white field, red Cross of the Order of Christ, coat of arms in green, gold and black.
# Red and white dominate as on the flag; the narrow centre bands stand in for the coat of arms.
FLAG_STRIPE = [("#D52B1E", 6), ("#FFFFFF", 2), ("#009B3A", 1), ("#F2C200", 1), ("#111111", 1),
               ("#F2C200", 1), ("#009B3A", 1), ("#FFFFFF", 2), ("#D52B1E", 6)]


def e(s):
    return escape(str(s).replace("R$ ", "R$\u00a0"), quote=True)


def alert_html(al: dict | None) -> str:
    """Live CGE flood alert, from official data only. Hides itself in the browser once 3h stale."""
    if not al or not al.get("active"):
        return ""
    pts = al.get("points", 0)
    line = (f"{pts} ponto{'s' if pts != 1 else ''} de alagamento ativo{'s' if pts != 1 else ''}"
            + (f", {al['impassable']} intransitáve{'is' if al['impassable'] != 1 else 'l'}" if al.get("impassable") else "")
            if pts else "Sem pontos de alagamento ativos no momento")
    streets = ("<p>" + e("; ".join(al.get("streets", []))) + "</p>") if al.get("streets") else ""
    bulletin = (f'<p>Boletim do CGE: <a href="{e(al["bulletin"]["url"])}">{e(al["bulletin"]["title"])}</a></p>'
                if al.get("bulletin") else "")
    hhmm = al["checked"][11:16]
    return (f'<div class="alert" role="status" id="alerta" data-checked="{e(al["checked"])}"><div class="wrap">'
            f'<span class="lbl">Alagamentos</span><div><strong>{e(line)}</strong>{streets}{bulletin}'
            f'<p>Dados do CGE da Prefeitura, atualizados às {e(hhmm)}. <a href="{e(al["flood_url"])}">Ver todos os pontos</a></p></div></div></div>'
            '<script>{const a=document.getElementById("alerta");if(a&&Date.now()-Date.parse(a.dataset.checked)>3*3600e3)a.remove()}</script>')


def city_items(items: list[dict], default_source: str = "Prefeitura de São Paulo") -> str:
    return "".join(
        f'<li><span class="k {e(i.get("kind", "outro").split()[0])}">{e(i.get("kind", "outro").capitalize())}</span><h3>{e(i["title"])}</h3>'
        f'<p>{e(i["body"])}</p><p class="ww">{e(" · ".join(x for x in (i.get("when"), i.get("where")) if x))}</p>'
        f'<a class="src" href="{e(i["source_url"])}">Fonte: {e(i.get("source") or default_source)}</a></li>'
        for i in items)


def city_html(items: list[dict]) -> str:
    if not items:
        return ""
    lis = city_items(items)
    return f'<section class="sec" id="cidade"><h2>Trânsito, obras e chuva</h2><p class="sub" style="color:var(--soft);margin:0 0 4px">O que afeta quem circula por São Paulo.</p><ul class="city">{lis}</ul></section>'


def town_html(items: list[dict], lic: dict | None) -> str:
    if not items and not (lic or {}).get("total"):
        return ""
    box = ""
    if lic and lic.get("total"):
        top = lic["by_sub"][0][1] if lic.get("by_sub") else 1
        bars = "".join(f'<div class="bar"><span>{e(n)}</span><i style="width:{100 * c / top:.0f}%"></i><b>{c}</b></div>'
                       for n, c in lic.get("by_sub", []))
        box = (f'<aside class="lic"><h3>Licenças de funcionamento</h3><p class="tot">{lic["total"]}</p>'
               f'<p>deferidas no Diário Oficial de {e(lic.get("date", ""))}, por subprefeitura</p>{bars}'
               f'<p style="margin-top:12px"><a class="src" href="{e(lic.get("url", ""))}">Edição completa</a></p></aside>')
    lis = city_items(items, "Diário Oficial da Cidade")
    return ('<section class="sec" id="pela"><h2>Pela cidade</h2><p class="sub" style="color:var(--soft);margin:0 0 4px">'
            'Novos negócios, mesas na calçada, leis e fechamentos, direto do Diário Oficial.</p>'
            f'<div class="town"><ul class="city">{lis}</ul>{box}</div></section>')


THEME_BUTTON = ('<button class="tema" id="tema" type="button" aria-label="Mudar para o tema escuro" title="Mudar tema">'
                '<svg class="lua" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
                'stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
                '<svg class="sol" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
                'aria-hidden="true"><circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4'
                'M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')

# Follows the device by default; a click overrides and is remembered on this device. Choosing the
# device's own mode clears the saved choice, so the page follows the device again.
THEME_SCRIPT = """<script>{
const root=document.documentElement,btn=document.getElementById("tema"),mq=matchMedia("(prefers-color-scheme: dark)");
const now=()=>root.dataset.theme||(mq.matches?"dark":"light");
const label=()=>btn.setAttribute("aria-label",now()==="dark"?"Mudar para o tema claro":"Mudar para o tema escuro");
btn.addEventListener("click",()=>{const next=now()==="dark"?"light":"dark";
  try{if(next===(mq.matches?"dark":"light")){localStorage.removeItem("bp-tema");delete root.dataset.theme}
      else{localStorage.setItem("bp-tema",next);root.dataset.theme=next}}catch(e){root.dataset.theme=next}
  label()});
mq.addEventListener("change",label);label();
}</script>"""


def brl(v, compact=False) -> str:
    if v is None:
        return "não informado"
    if compact and v >= 1e6:
        return f"R$ {v / 1e6:,.1f} mi".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def money_html(items: list[dict], m: dict | None) -> str:
    if not items and not has_content("dinheiro", {"dinheiro_resumo": m}):
        return ""
    head = table = ""
    if m:
        head = (f'<div class="money"><div><strong>{brl(m["total"], True)}</strong><span>em contratos, aditivos e parcerias ({m["count"]} extratos)</span></div>'
                f'<div><strong>{brl(m["atas_total"], True)}</strong><span>em {m["atas_count"]} atas de registro de preços: teto para compras, não gasto</span></div>'
                f'<div><strong>{m.get("tenders", 0)}</strong><span>licitações abertas ou autorizadas</span></div></div>')
        rows = "".join(f'<tr><td>{e(c["org"])}</td><td>{e(c["contractor"] or "—")}</td><td>{e(c["object"][:160] + ("…" if len(c["object"]) > 160 else ""))}</td>'
                       f'<td class="v"><a href="{e(c["url"])}">{brl(c["value"])}</a></td></tr>' for c in m.get("top", []))
        if rows:
            table = ('<div class="tbl"><table class="stack"><thead><tr><th>Órgão</th><th>Contratada</th><th>Objeto</th><th>Valor</th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></div>')
    lis = f'<ul class="city">{city_items(items, "Diário Oficial da Cidade")}</ul>' if items else ""
    date = f" de {e(m['date'])}" if m else ""
    return (f'<section class="sec" id="dinheiro"><h2>Dinheiro público</h2><p class="note">Contratos e licitações publicados no Diário Oficial{date}. '
            f'Maiores compromissos do dia:</p>{head}{table}{lis}</section>')


def health_html(v: dict | None) -> str:
    if not v or not v.get("items"):
        return ""
    def tag(a):
        low = a.lower()
        cls = "ok" if low.startswith("desinterdi") else ("grave" if "estabelecimento" in low or low == "interdição" else "")
        return f'<span class="act {cls}">{e(a)}</span>'
    rows = "".join(f'<tr><td><b>{e(i["business"])}</b></td><td>{e(i["address"] or "—")}</td><td>{e(i["unit"])}</td>'
                   f'<td>{"".join(tag(a) for a in i["actions"])}</td><td><a href="{e(i["url"])}">Ato</a></td></tr>' for i in v["items"])
    return ('<section class="sec" id="vigilancia"><h2>Fiscalização sanitária</h2>'
            f'<p class="note">Estabelecimentos citados pela Vigilância Sanitária no Diário Oficial de {e(v["date"])}, com os termos do próprio Diário. '
            'Desinterdição significa que o local foi liberado. As empresas podem apresentar defesa.</p>'
            '<div class="tbl"><table class="stack"><thead><tr><th>Estabelecimento</th><th>Endereço</th><th>Região</th><th>Ação</th><th></th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div></section>')


# Sections that come from the gazette keep showing the latest edition that had them, labelled,
# instead of disappearing on a thin day. Traffic and weather go stale, so they just hide.
ARCHIVE_GROUPS = {"pela": ("pela_cidade", "licencas_resumo"),
                  "dinheiro": ("dinheiro", "dinheiro_resumo"),
                  "vigilancia": ("vigilancia",)}
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def day_label(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{WEEKDAYS[d.weekday()]}, {d:%d/%m}"


def has_content(group: str, ed: dict) -> bool:
    if group == "pela":
        return bool(ed.get("pela_cidade") or (ed.get("licencas_resumo") or {}).get("total"))
    if group == "dinheiro":
        m = ed.get("dinheiro_resumo") or {}
        return bool(ed.get("dinheiro") or m.get("count") or m.get("atas_count") or m.get("tenders"))
    return bool((ed.get("vigilancia") or {}).get("items"))


def fill_from_archive(ed: dict, older: list[dict]) -> dict:
    """Copy of `ed` where each empty gazette section takes the newest older edition that had it."""
    ed = dict(ed)
    arq = {}
    for group, keys in ARCHIVE_GROUPS.items():
        if has_content(group, ed):
            continue
        for old in sorted(older, key=lambda o: o["date"], reverse=True):
            if old["date"] < ed["date"] and has_content(group, old):
                for k in keys:
                    ed[k] = old.get(k)
                arq[group] = old["date"]
                break
    ed["_arquivo"] = arq
    return ed


def archive_note(html: str, date: str | None, base: str = "") -> str:
    if not html or not date:
        return html
    note = (f'<p class="arq">Nada novo nesta seção hoje. Abaixo, o que saiu na edição de '
            f'<a href="{base}edicoes/{e(date)}.html">{e(day_label(date))}</a>.</p>')
    return html.replace("</h2>", "</h2>" + note, 1)


def story_html(s: dict) -> str:
    return (f'<article class="s"><p class="kick">{e(s.get("kicker", ""))}</p><h3>{e(s["title"])}</h3>'
            f'<div class="serif"><p>{e(s["body"] if isinstance(s["body"], str) else " ".join(s["body"]))}</p></div>'
            f'<a class="src" href="{e(s["source_url"])}">Fonte: {e(s.get("source") or "Câmara Municipal")}</a>'
            + (f' · <a class="src" href="{e(s["doc_url"])}">Ato no Diário Oficial</a>' if s.get("doc_url") else "")
            + '</article>')


# ---- Section archives: every earlier day's items for one section, newest first ----
SECTIONS = {   # id: (title, intro)
    "camara": ("Câmara e Prefeitura", "Reportagens das edições anteriores sobre a Câmara Municipal e a Prefeitura."),
    "pela": ("Pela cidade", "Novos negócios, mesas na calçada, leis e fechamentos publicados no Diário Oficial."),
    "cidade": ("Trânsito, obras e chuva", "Avisos de trânsito, obras e chuva das edições anteriores. Podem estar desatualizados."),
    "dinheiro": ("Dinheiro público", "Contratos e licitações destacados nas edições anteriores."),
    "vigilancia": ("Fiscalização sanitária", "Estabelecimentos citados pela Vigilância Sanitária nas edições anteriores."),
}


def contracts_table(rows: list[dict]) -> str:
    body = "".join(f'<tr><td>{e(c["org"])}</td><td>{e(c["contractor"] or "—")}</td><td>{e(c["object"][:160] + ("…" if len(c["object"]) > 160 else ""))}</td>'
                   f'<td class="v"><a href="{e(c["url"])}">{brl(c["value"])}</a></td></tr>' for c in rows)
    return ('<div class="tbl"><table class="stack"><thead><tr><th>Órgão</th><th>Contratada</th><th>Objeto</th><th>Valor</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>') if body else ""


def health_rows(items: list[dict]) -> str:
    rows = "".join(f'<tr><td><b>{e(i["business"])}</b></td><td>{e(i["address"] or "—")}</td><td>{e(i["unit"])}</td>'
                   f'<td>{e(", ".join(i["actions"]))}</td><td><a href="{e(i["url"])}">Ato</a></td></tr>' for i in items)
    return ('<div class="tbl"><table class="stack"><thead><tr><th>Estabelecimento</th><th>Endereço</th><th>Região</th><th>Ação</th><th></th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>') if rows else ""


def section_day(sec: str, ed: dict) -> str:
    """One edition's content for one section, or "" if it had none."""
    if sec == "camara":
        lead = dict(ed["lead"], body=" ".join(ed["lead"]["body"])) if ed.get("lead") else None
        items = ([lead] if lead else []) + (ed.get("stories") or [])
        return f'<div class="grid">{"".join(story_html(x) for x in items)}</div>' if items else ""
    if sec == "pela":
        items = ed.get("pela_cidade") or []
        return f'<ul class="city">{city_items(items, "Diário Oficial da Cidade")}</ul>' if items else ""
    if sec == "cidade":
        return f'<ul class="city">{city_items(ed["cidade"])}</ul>' if ed.get("cidade") else ""
    if sec == "dinheiro":
        items = ed.get("dinheiro") or []
        lis = f'<ul class="city">{city_items(items, "Diário Oficial da Cidade")}</ul>' if items else ""
        return contracts_table((ed.get("dinheiro_resumo") or {}).get("top", [])) + lis
    return health_rows((ed.get("vigilancia") or {}).get("items", []))


def more_link(sec: str, base: str = "") -> str:
    return f'<p class="mais"><a href="{base}arquivo/{sec}.html">Leia mais de {e(SECTIONS[sec][0])} em dias anteriores →</a></p>'


def add_more(html: str, sec: str, has_archive: set, base: str) -> str:
    if not html or sec not in has_archive:
        return html
    return html[:html.rindex("</section>")] + more_link(sec, base) + "</section>"


def shell(title: str, body: str, base: str, nav: str = "", top: str = "") -> str:
    stripe = "".join(f'<i style="background:{c};flex:{w}"></i>' for c, w in FLAG_STRIPE)
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@400;500;600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap" rel="stylesheet">
<script>try{{const t=localStorage.getItem("bp-tema");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}}catch(e){{}}</script>
<style>{CSS}</style></head><body>
{top}
<div class="stripe" aria-hidden="true">{stripe}</div>
<header class="mast"><div class="wrap mrow">
<div><p class="name"><a href="{base}index.html" style="color:inherit;text-decoration:none">Boletim <b>Paulistano</b></a></p><p class="tag">{e(TAGLINE)}</p></div>
<div class="mright"><nav aria-label="Seções">{nav}</nav>{THEME_BUTTON}</div>
</div></header>
{body}
<footer><div class="wrap">{SITE_NAME} · São Paulo · Projeto independente, sem vínculo com a Câmara ou a Prefeitura.</div></footer>
{THEME_SCRIPT}
</body></html>"""


def archive_page(sec: str, editions: list[dict]) -> str:
    title, intro = SECTIONS[sec]
    days = "".join(
        f'<section class="sec"><h2>{e(ed["date_label"])}</h2>{html}'
        f'<p class="mais"><a href="../edicoes/{e(ed["date"])}.html">Ver a edição completa deste dia →</a></p></section>'
        for ed in sorted(editions, key=lambda x: x["date"], reverse=True)
        if (html := section_day(sec, ed)))
    nav = '<a href="../index.html">Edição de hoje</a>' + "".join(
        f'<a href="{k}.html"{" aria-current=page" if k == sec else ""}>{e(v[0])}</a>' for k, v in SECTIONS.items())
    body = (f'<main class="wrap"><section class="sec"><p class="kick">Arquivo</p><h1 style="margin:0 0 8px">{e(title)}</h1>'
            f'<p class="note">{e(intro)}</p></section>{days}</main>')
    return shell(f"{title}: arquivo · {SITE_NAME}", body, "../", nav)


def render(ed, alerta: dict | None = None, archive: set = frozenset(), base: str = ""):
    lead = ed["lead"]
    figs = "".join(f'<div><strong>{e(f["value"])}</strong><span>{e(f["label"])}</span></div>' for f in ed.get("figures", []))
    lead_body = "".join(f"<p>{e(p)}</p>" for p in lead["body"])

    stops = []
    for a in ed.get("agenda", []):
        cls = ' class="now"' if a.get("today") else ""
        t = f'<small>{e(a["time"])}</small>' if a.get("time") else ""
        stops.append(
            f'<li{cls}><span class="d">{e(a["day"])}{t}</span><span class="st" aria-hidden="true"></span>'
            f'<span><span class="w">{e(a["what"])}</span><span class="m">{e(a["body"])} · {e(a["where"])}</span></span></li>'
        )

    stories = "".join(story_html(x) for x in ed.get("stories", []))
    arq = ed.get("_arquivo", {})
    town, city = town_html(ed.get("pela_cidade", []), ed.get("licencas_resumo")), city_html(ed.get("cidade", []))
    town = add_more(archive_note(town, arq.get("pela")), "pela", archive, base)
    city = add_more(city, "cidade", archive, base)
    links = [("hoje", "Hoje"), ("semana", "A semana na Câmara")]
    links += [("pela", "Pela cidade")] if town else []
    links += [("cidade", "Trânsito e chuva")] if city else []
    money, health = money_html(ed.get("dinheiro", []), ed.get("dinheiro_resumo")), health_html(ed.get("vigilancia"))
    money = add_more(archive_note(money, arq.get("dinheiro")), "dinheiro", archive, base)
    health = add_more(archive_note(health, arq.get("vigilancia")), "vigilancia", archive, base)
    camara_more = more_link("camara", base) if "camara" in archive else ""
    links += [("dinheiro", "Dinheiro público")] if money else []
    links += [("vigilancia", "Fiscalização")] if health else []
    links += [("camara", "Câmara e Prefeitura"), ("como", "Como é feito")]
    nav = "".join(f'<a href="#{a}">{t}</a>' for a, t in links)
    stripe = "".join(f'<i style="background:{c};flex:{w}"></i>' for c, w in FLAG_STRIPE)
    # Everything on the site got here through a reviewed pull request, so the
    # banner says so. Set BOLETIM_PREVIEW=1 to render an unreviewed draft instead.
    if os.environ.get("BOLETIM_PREVIEW") and ed.get("status") == "rascunho":
        note = ed.get("note") or "Rascunho gerado por IA, ainda não revisado por um editor."
        checks = ed.get("checks") or []
        if checks:
            note += " Verificações automáticas: " + "; ".join(checks)
    else:
        note = REVIEWED_NOTE
    draft_note = f'<div class="proto"><div class="wrap">{e(note)}</div></div>'

    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{SITE_NAME}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@400;500;600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap" rel="stylesheet">
<script>try{{const t=localStorage.getItem("bp-tema");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}}catch(e){{}}</script>
<style>{CSS}</style></head><body>
{draft_note}
{alert_html(alerta)}
<div class="stripe" aria-hidden="true">{stripe}</div>
<header class="mast"><div class="wrap mrow">
<div><p class="name">Boletim <b>Paulistano</b></p><p class="tag">{e(TAGLINE)}</p></div>
<div class="mright"><nav aria-label="Seções">{nav}</nav>{THEME_BUTTON}</div>
</div></header>
<main class="wrap">
<section class="top" id="hoje">
<div>
<p class="date">{e(ed["date_label"])}</p>
<p class="kick">{e(lead["kicker"])}</p>
<h1>{e(lead["title"])}</h1>
<div class="figs">{figs}</div>
<div class="serif">{lead_body}</div>
<a class="src" href="{e(lead["source_url"])}">Fonte: {e(lead["source"])}</a>
</div>
<aside id="semana" aria-labelledby="sem-h">
<h2 id="sem-h">A semana na Câmara</h2>
<p class="sub">Audiências e eventos até sexta. Todas são transmitidas ao vivo.</p>
<ol class="line">{''.join(stops)}</ol>
<a class="src" href="{e(ed["agenda_source_url"])}">Agenda completa e inscrições</a>
</aside>
</section>
{town}
{city}
{money}
{health}
<section class="sec" id="camara">
<h2>Câmara e Prefeitura</h2>
<div class="grid">{stories}</div>
{camara_more}
</section>
</main>
<section class="how" id="como"><div class="wrap">
<h2 style="font-size:22px;margin:0 0 16px">Como é feito</h2>
<div class="cols">
<div><h3>Fontes públicas</h3><p>Câmara Municipal (notícias, agenda e sessões gravadas por nós), avisos da CET, de obras e das subprefeituras, dados de chuva do CGE e atos do Diário Oficial (licenças, contratos, fiscalização sanitária).</p></div>
<div><h3>Rascunho por IA</h3><p>Um modelo de IA lê as fontes, escolhe o que importa e escreve um primeiro rascunho em linguagem direta.</p></div>
<div><h3>Revisão humana</h3><p>Um editor confere nomes, números e contexto antes de publicar. Cada texto leva o link da fonte original.</p></div>
</div></div></section>
<footer><div class="wrap">{SITE_NAME} · São Paulo · Projeto independente, sem vínculo com a Câmara ou a Prefeitura.</div></footer>
{THEME_SCRIPT}
</body></html>"""


REVIEWED_NOTE = "Escrito com IA a partir de fontes públicas e revisado por um editor antes da publicação."


def main(data_path, out_dir):
    data_path = Path(data_path)
    ed = json.loads(data_path.read_text(encoding="utf-8"))
    older = [json.loads(p.read_text(encoding="utf-8")) for p in data_path.parent.glob("2*.json") if p != data_path]
    raw, ed = ed, fill_from_archive(ed, older)
    live = data_path.parent / "live" / "alerta.json"
    alerta = json.loads(live.read_text(encoding="utf-8")) if live.exists() else None
    out = Path(out_dir)
    (out / "edicoes").mkdir(parents=True, exist_ok=True)
    past = [o for o in older if o["date"] < ed["date"]]
    has_archive = {sec for sec in SECTIONS if any(section_day(sec, o) for o in past)}
    (out / "arquivo").mkdir(exist_ok=True)
    for sec in has_archive:
        (out / "arquivo" / f"{sec}.html").write_text(archive_page(sec, past), encoding="utf-8")
    (out / "index.html").write_text(render(ed, alerta, has_archive), encoding="utf-8")
    (out / "edicoes" / f'{ed["date"]}.html').write_text(render(raw, archive=has_archive, base="../"), encoding="utf-8")
    for o in older:   # every past edition keeps its own page
        (out / "edicoes" / f'{o["date"]}.html').write_text(render(o, archive=has_archive, base="../"), encoding="utf-8")
    print(f"wrote {out/'index.html'}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "site")
