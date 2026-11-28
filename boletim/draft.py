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

Responda SOMENTE com um objeto JSON neste formato:
{
  "lead": {"kicker": str, "title": str, "body": [3 parágrafos], "source": "Câmara Municipal de São Paulo", "source_url": str},
  "figures": [{"value": str, "label": str}],   // 2 a 3 números do dia, todos presentes no material
  "stories": [{"kicker": str, "title": str, "body": str (60-90 palavras), "source_url": str}],  // 3 a 6
  "agenda": [{"day": "Qua 2", "time": "10h", "body": str, "what": str, "where": str, "today": bool}]
}"""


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


def draft_edition(date_label: str, posts: list[dict], agenda: dict, client=None) -> tuple[dict, list[str]]:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": build_prompt(date_label, posts, agenda)}],
    )
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "text") == "text")
    edition = parse_json(text)
    allowed = {p["url"] for p in posts}
    return edition, check(edition, allowed)
