"""Ask Claude to turn the day's source material into an edition (JSON).

The model only drafts. Every edition is saved with status "rascunho" and a
human editor reviews it before it goes live.
"""
import json
import os
import re

MODEL = os.environ.get("BOLETIM_MODEL", "claude-sonnet-5-5")

SYSTEM = """Você é o redator do Boletim Paulistano, um site de notícias locais de São Paulo.
Você recebe material de fontes públicas (notícias e agenda da Câmara Municipal) e escreve a edição do dia.

Regras editoriais:
- Escreva em português do Brasil, frases curtas, linguagem direta. Nada de adjetivos de opinião.
- Escreva com suas próprias palavras. Não copie frases das fontes; citações diretas só entre aspas e curtas.
- Use apenas fatos presentes no material. Não invente números, nomes, partidos, datas ou locais.
- Atribua alegações a quem as fez ("segundo o presidente da CPI...").
- Notícia é decisão, dinheiro, conflito, prazo ou impacto no bairro. Ignore homenagens, sessões solenes,
  campanhas internas e eventos de cerimônia, a menos que não haja nada mais relevante.
- Temas polêmicos: descreva o que o projeto propõe, sem tomar partido.
- Cada texto deve trazer o link exato da fonte usada, copiado do material.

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
                "properties": {"kicker": STR, "title": STR, "body": STR, "source_url": STR}}},
            "agenda": {"type": "array", "items": {
                "type": "object", "required": ["day", "time", "body", "what", "where", "today"],
                "properties": {"day": {"type": "string", "description": "ex.: Qua 2"}, "time": {"type": "string", "description": "ex.: 10h"},
                               "body": STR, "what": STR, "where": STR, "today": {"type": "boolean"}}}},
        },
    },
}


def build_prompt(date_label: str, posts: list[dict], agenda: dict) -> str:
    parts = [f"Data da edição: {date_label}\n", "== NOTÍCIAS DA CÂMARA (últimas 48h) =="]
    for p in posts:
        parts.append(f"\n--- {p['title']}\nURL: {p['url']}\nData: {p['date']}\n{p['text']}")
    parts.append(f"\n== AGENDA DE AUDIÊNCIAS ==\nURL: {agenda['url']}\n{agenda['text']}")
    return "\n".join(parts)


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
    used = [edition.get("lead", {}).get("source_url")] + [s.get("source_url") for s in edition.get("stories", [])]
    for u in used:
        if u not in allowed_urls:
            problems.append(f"source URL not in today's material: {u}")
    return problems


def extract(msg) -> dict:
    for b in msg.content:
        if getattr(b, "type", "") == "tool_use" and b.name == TOOL["name"]:
            return dict(b.input)
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "text") == "text")
    return parse_json(text)


def draft_edition(date_label: str, posts: list[dict], agenda: dict, client=None) -> tuple[dict, list[str]]:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    messages = [{"role": "user", "content": build_prompt(date_label, posts, agenda)}]
    last_error = None
    for _ in range(2):  # one retry
        msg = client.messages.create(model=MODEL, max_tokens=16000, system=SYSTEM, tools=[TOOL], messages=messages)
        try:
            edition = extract(msg)
            break
        except (ValueError, json.JSONDecodeError) as err:
            last_error = err
    else:
        raise RuntimeError(f"no usable edition after retry: {last_error}")
    allowed = {p["url"] for p in posts}
    return edition, check(edition, allowed)
