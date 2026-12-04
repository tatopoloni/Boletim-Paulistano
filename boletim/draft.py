"""Ask Claude to turn the day's source material into an edition (JSON).

The model only drafts. Every edition is saved with status "rascunho" and a
human editor reviews it before it goes live.
"""
import json
import os
import re

MODEL = os.environ.get("BOLETIM_MODEL", "claude-sonnet-5-5")

SYSTEM = """Você é o redator do Boletim Paulistano, um site de notícias locais de São Paulo.
Você recebe material de fontes públicas (notícias e agenda da Câmara Municipal e relatórios de reuniões
gravadas e transcritas pelo próprio Boletim) e escreve a edição do dia.

Regras editoriais:
- Escreva em português do Brasil, frases curtas, linguagem direta. Nada de adjetivos de opinião.
- Escreva com suas próprias palavras. Não copie frases das fontes; citações diretas só entre aspas e curtas.
- Use apenas fatos presentes no material. Não invente números, nomes, partidos, datas ou locais.
- Atribua alegações a quem as fez ("segundo o presidente da CPI...").
- Notícia é decisão, dinheiro, conflito, prazo ou impacto no bairro. Ignore homenagens, sessões solenes,
  campanhas internas e eventos de cerimônia, a menos que não haja nada mais relevante.
- Temas polêmicos: descreva o que o projeto propõe, sem tomar partido.
- Cada texto deve trazer o link exato da fonte usada, copiado do material.
- Reuniões gravadas: são a nossa reportagem própria, priorize-as quando houver decisão ou debate relevante.
  Use como citação direta apenas as falas listadas em "Falas verificadas". Nomes marcados "(grafia a
  confirmar)" devem continuar marcados assim. Nesses textos, use "source": "Transcrição da reunião".
- "Na cidade" (campo cidade): 3 a 8 avisos práticos de interdições, obras, zeladoria, alagamentos e tempo.
  Priorize o que afeta quem circula pela cidade nos próximos dias; ignore interdições que já terminaram.
  Copie ruas, horários e datas exatamente como estão no aviso oficial. Se houve pontos de alagamento ontem,
  faça um item "alagamento" com o total, quantos ficaram intransitáveis e as vias principais.
- "Pela cidade" (campo pela_cidade): 4 a 8 itens do Diário Oficial sobre a vida dos bairros: novos bares,
  restaurantes, lojas e espaços culturais licenciados (use o nome fantasia e o endereço do cadastro), mesas
  na calçada e parklets autorizados, leis que mudam a cidade (nomes de praças, regras), licenças cassadas e
  imóveis interditados. Prefira o curioso e o concreto. Atenção: licença não é inauguração. Só chame um negócio
  de "novo" ou "abre" se a data de abertura do cadastro for dos últimos 12 meses; nos demais casos, diga que
  o estabelecimento obteve ou regularizou a licença de funcionamento.
- "Dinheiro público" (campo dinheiro): 2 a 4 itens sobre contratos, aditivos e licitações do dia. Escolha o
  que o leitor precisa saber: valores altos, contratações emergenciais ou sem licitação, prorrogações grandes,
  compras curiosas, licitações que vão abrir. Use os valores exatamente como estão. "Ata de registro de
  preços" é um teto para compras futuras, não dinheiro gasto: nunca diga que a Prefeitura "gastou" ou
  "pagou" esse valor. Contratação sem licitação pode ser legal (dispensa, inexigibilidade): informe, não acuse.
- Comunicados da Prefeitura: são material de divulgação oficial, não reportagem. Use só os que trazem decisão,
  dinheiro, prazo, obra ou serviço que muda a vida do morador; ignore eventos promocionais e cerimônias. Atribua
  sempre ("segundo a Prefeitura", "a Prefeitura anunciou"), use "source": "Prefeitura (comunicado oficial)" e o
  link do comunicado em source_url. Se houver um ato do Diário Oficial que de fato corresponde ao anúncio
  (decreto, contrato, licitação), cite o que o ato diz (valor, empresa, prazo) e ponha o link dele em doc_url.
  Se nenhum ato corresponder, não diga que o ato não existe: no máximo, que ele não aparece na edição do dia.
- Fiscalização sanitária: a lista de estabelecimentos é publicada pelo próprio sistema, com os termos do
  Diário Oficial. Não escreva itens sobre ela. Nunca cite nomes ou números de documento de pessoas
  físicas: só empresas e órgãos públicos. Cada item leva o link do ato no Diário Oficial.

Entregue a edição chamando a ferramenta publicar_edicao, uma única vez, com todos os campos.
"""


STR = {"type": "string"}
TOOL = {
    "name": "publicar_edicao",
    "description": "Entrega a edição do dia do Boletim Paulistano.",
    "input_schema": {
        "type": "object",
        "required": ["lead", "figures", "stories", "agenda"],
        "properties": {
            "lead": {"type": "object", "required": ["kicker", "title", "body", "source", "source_url"], "properties": {
                "kicker": STR, "title": STR, "source": STR, "source_url": STR,
                "body": {"type": "array", "items": STR, "description": "3 parágrafos"}}},
            "figures": {"type": "array", "description": "2 a 3 números presentes no material", "items": {
                "type": "object", "required": ["value", "label"], "properties": {"value": STR, "label": STR}}},
            "stories": {"type": "array", "description": "3 a 6 notícias de 60 a 90 palavras", "items": {
                "type": "object", "required": ["kicker", "title", "body", "source_url"],
                "properties": {"kicker": STR, "title": STR, "body": STR, "source_url": STR,
                               "source": {"type": "string", "description": "Câmara Municipal, Transcrição da reunião ou Prefeitura (comunicado oficial)"},
                               "doc_url": {"type": "string", "description": "Link do ato do Diário Oficial que confirma o anúncio, se houver"}}}},
            "cidade": {"type": "array", "description": "Avisos da seção Na cidade", "items": {
                "type": "object", "required": ["kind", "title", "body", "source_url"],
                "properties": {"kind": {"type": "string", "enum": ["interdição", "obra", "zeladoria", "alagamento", "tempo", "outro"]},
                               "title": STR, "body": {"type": "string", "description": "1 a 2 frases"},
                               "when": {"type": "string", "description": "ex.: Até 4/12, das 23h às 5h"},
                               "where": {"type": "string", "description": "Bairro ou região"},
                               "source": {"type": "string", "description": "CET, Obras, Subprefeituras ou CGE"},
                               "source_url": STR}}},
            "pela_cidade": {"type": "array", "description": "Itens da seção Pela cidade (Diário Oficial)", "items": {
                "type": "object", "required": ["kind", "title", "body", "source_url"],
                "properties": {"kind": {"type": "string", "enum": ["novo negócio", "mesas na calçada", "lei", "fechamento", "outro"]},
                               "title": STR, "body": {"type": "string", "description": "1 a 2 frases"},
                               "where": {"type": "string", "description": "Rua e bairro, ou subprefeitura"},
                               "source_url": STR}}},
            "dinheiro": {"type": "array", "description": "Itens da seção Dinheiro público", "items": {
                "type": "object", "required": ["kind", "title", "body", "source_url"],
                "properties": {"kind": {"type": "string", "enum": ["contrato", "aditivo", "parceria", "licitação", "ata de registro de preços"]},
                               "title": STR, "body": {"type": "string", "description": "1 a 2 frases"},
                               "value": {"type": "string", "description": "Valor como no Diário, ex.: R$ 119.390.881,50"},
                               "org": {"type": "string", "description": "Secretaria ou órgão"},
                               "source_url": STR}}},
            "agenda": {"type": "array", "items": {
                "type": "object", "required": ["day", "time", "body", "what", "where", "today"],
                "properties": {"day": {"type": "string", "description": "ex.: Qua 2"}, "time": {"type": "string", "description": "ex.: 10h"},
                               "body": STR, "what": STR, "where": STR, "today": {"type": "boolean"}}}},
        },
    },
}


def build_prompt(date_label: str, posts: list[dict], agenda: dict, meetings: list[dict] | None = None,
                 city: dict | None = None) -> str:
    parts = [f"Data da edição: {date_label}\n"]
    if city:
        parts.append("== NA CIDADE: AVISOS OFICIAIS (últimas 48h) ==")
        for n in city.get("notices", []):
            parts.append(f"\n--- [{n['source']}] {n['title']}\nURL: {n['url']}\nPublicado: {n['published']}\n{n['summary']}\n{n['text'][:1500]}")
        fl = city.get("floods") or {}
        pts = fl.get("points", [])
        parts.append(f"\n== ALAGAMENTOS ONTEM (CGE) ==\nURL: {fl.get('url', '')}\nTotal: {len(pts)} pontos, "
                     f"{sum(1 for p in pts if not p['passable'])} intransitáveis")
        for p in pts[:20]:
            parts.append(f"- {p.get('zone')} / {p.get('neighbourhood')}: {p.get('street')} ({p.get('time')}), "
                         f"{'transitável' if p['passable'] else 'intransitável'}")
        do = city.get("diario")
        if do:
            parts.append(f"\n== DIÁRIO OFICIAL DE {do['date']} (PELA CIDADE) ==\nEdição: {do['edition_url']}")
            for k, label in (("lei", "LEIS E DECRETOS"), ("mesas", "MESAS NA CALÇADA / PARKLETS"),
                             ("cassacao", "CASSAÇÕES"), ("interdicao", "INTERDIÇÕES")):
                for p in do["acts"].get(k, [])[:8]:
                    parts.append(f"- [{label}] {p['org']} | URL: {p['url']}\n  {p['text'][:700]}")
            for b in sorted(do.get("businesses", []), key=lambda b: b.get("opened") or "", reverse=True)[:40]:
                parts.append(f"- [NOVO NEGÓCIO LICENCIADO] {b['trade_name'] or b['legal_name']} ({b['activity']}), "
                             f"{b['street']}, {b['neighbourhood']} · {b['sub']} · CNPJ aberto em {b['opened']} | URL: {b['url']}")
            mo = do.get("money")
            if mo:
                brl = lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if v else "valor não informado"
                parts.append(f"\n== DINHEIRO PÚBLICO NO DIÁRIO DE {do['date']} ==\n{mo['count']} extratos de contrato; "
                             f"compromissos (contratos, aditivos, parcerias): {brl(mo['total'])}; "
                             f"atas de registro de preços (tetos, não gasto): {mo['atas_count']} somando {brl(mo['atas_total'])}")
                for label, rows in (("MAIORES COMPROMISSOS", mo["top"]), ("MAIORES ATAS (TETO)", mo["top_atas"]),
                                    ("COM ALERTA", mo["flagged"])):
                    for c in rows:
                        parts.append(f"- [{label}] {c['org']} → {c['contractor'] or '?'} | {c['kind']} | {brl(c['value'])} "
                                     f"| {', '.join(c['flags']) or '-'} | {c['object']} | URL: {c['url']}")
                for t in do.get("tenders", [])[:12]:
                    parts.append(f"- [LICITAÇÃO] {t['org']} | sessão {t['session'] or '?'} | {t['object']} | URL: {t['url']}")
            sm = do.get("summary") or {}
            parts.append(f"Total de licenças de funcionamento deferidas na edição: {sm.get('total', 0)}")
        for n in city.get("weather", [])[:2]:
            parts.append(f"\n== BOLETIM DO CGE ==\n{n['title']}\nURL: {n['url']}\nPublicado: {n['published']}\n{n['text'][:1200]}")
    if meetings:
        parts.append("== REUNIÕES GRAVADAS E TRANSCRITAS PELO BOLETIM ==")
        for m in meetings:
            parts.append(f"\n--- {m['title']}\nÓrgão: {m['body_name']} ({m['kind']}) · {m['room_name']} · início {m['started']}"
                         f"\nURL: {m['transcript_url']}\nResumo:\n" + "\n".join(m["summary"]))
            if m.get("decisions"):
                parts.append("Decisões:\n" + "\n".join(f"- {d}" for d in m["decisions"]))
            if m.get("quotes"):
                parts.append("Falas verificadas:\n" + "\n".join(f'- {q["speaker"]} [{q["t"]}]: "{q["text"]}"' for q in m["quotes"]))
    for a in (city or {}).get("prefeitura", []):
        if a is (city or {}).get("prefeitura", [])[0]:
            parts.append("\n== PREFEITURA: COMUNICADOS OFICIAIS (últimas 48h) ==")
        parts.append(f"\n--- {a['title']}\nURL: {a['url']}\nPublicado: {a['published']}\n{a['summary']}\n{a['text'][:1800]}")
        for r in a.get("related", []):
            parts.append(f"  ATO POSSIVELMENTE RELACIONADO NO DIÁRIO ({r['type']}, {r['org']}; termos em comum: "
                         f"{', '.join(r['matched'])}) | URL: {r['url']}\n  ...{r['snippet']}...")
    parts.append("\n== NOTÍCIAS DA CÂMARA (últimas 48h) ==")
    for p in posts:
        parts.append(f"\n--- {p['title']}\nURL: {p['url']}\nData: {p['date']}\n{p['text']}")
    parts.append(f"\n== AGENDA DE AUDIÊNCIAS ==\nURL: {agenda['url']}\n{agenda['text']}")
    return "\n".join(parts)


def load_meetings(since_days: int = 2, root: str = "transcripts") -> list[dict]:
    """Newsworthy meeting reports from the last `since_days` days."""
    from datetime import date, timedelta
    from pathlib import Path
    out = []
    for i in range(since_days):
        day = (date.today() - timedelta(days=i)).isoformat()
        for f in sorted(Path(root, day).glob("*.report.json")):
            rep = json.loads(f.read_text(encoding="utf-8"))
            if rep.get("newsworthy"):
                out.append(rep)
    return out


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        raise ValueError("model reply had no JSON object")
    return json.loads(m.group(0))


def check(edition: dict, allowed_urls: set[str]) -> list[str]:
    """Problems an editor must see. Empty list = passed the automatic checks."""
    problems = []
    for key in ("lead", "stories", "agenda"):
        if key not in edition:
            problems.append(f"missing '{key}'")
    used = ([edition.get("lead", {}).get("source_url")] + [s.get("source_url") for s in edition.get("stories", [])]
            + [c.get("source_url") for c in edition.get("cidade", []) + edition.get("pela_cidade", []) + edition.get("dinheiro", [])]
            + [s["doc_url"] for s in edition.get("stories", []) if s.get("doc_url")])
    for u in used:
        if u not in allowed_urls:
            problems.append(f"source URL not in today's material: {u}")
    return problems


def extract(msg) -> dict:
    if getattr(msg, "stop_reason", None) == "max_tokens":
        raise ValueError("reply cut off at the length limit")
    for b in msg.content:
        if getattr(b, "type", "") == "tool_use" and b.name == TOOL["name"]:
            return dict(b.input)
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "text") == "text")
    return parse_json(text)


MAX_TOKENS = 48000   # busy days (20+ Council posts, hundreds of contracts) ran past 16k and lost sections


def ask(client, **kw):
    """Long replies must be streamed (the SDK refuses big non-streamed requests)."""
    if hasattr(client.messages, "stream"):
        with client.messages.stream(**kw) as stream:
            return stream.get_final_message()
    return client.messages.create(**kw)


def draft_edition(date_label: str, posts: list[dict], agenda: dict, client=None, meetings: list[dict] | None = None,
                  city: dict | None = None) -> tuple[dict, list[str]]:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    messages = [{"role": "user", "content": build_prompt(date_label, posts, agenda, meetings, city)}]
    last_error = None
    for _ in range(2):  # one retry
        msg = ask(client, model=MODEL, max_tokens=MAX_TOKENS, system=SYSTEM, tools=[TOOL], messages=messages)
        try:
            edition = extract(msg)
            break
        except (ValueError, json.JSONDecodeError) as err:
            last_error = err
    else:
        raise RuntimeError(f"no usable edition after retry: {last_error}")
    allowed = {p["url"] for p in posts} | {m["transcript_url"] for m in (meetings or [])} | {agenda["url"]}
    if city:
        allowed |= {n["url"] for n in city.get("notices", []) + city.get("weather", []) + city.get("prefeitura", [])}
        allowed |= {r["url"] for a in city.get("prefeitura", []) for r in a.get("related", [])}
        if city.get("floods"):
            allowed.add(city["floods"]["url"])
        if city.get("diario"):
            do = city["diario"]
            allowed |= {do["edition_url"]} | {p["url"] for v in do["acts"].values() for p in v if p.get("url")}
            allowed |= {b["url"] for b in do.get("businesses", [])}
            mo = do.get("money") or {}
            allowed |= {c["url"] for c in mo.get("top", []) + mo.get("top_atas", []) + mo.get("flagged", [])}
            allowed |= {t["url"] for t in do.get("tenders", [])}
    return edition, check(edition, allowed)
