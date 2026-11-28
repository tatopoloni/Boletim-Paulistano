"""Turn one meeting transcript into a short, checked meeting report (Claude).

Every quote Claude picks is checked against the transcript; quotes that don't
appear there word for word are removed before anything reaches the edition.
"""
import re
import unicodedata

from .draft import MODEL
from .transcribe import as_text

STR = {"type": "string"}
TOOL = {
    "name": "relatorio_reuniao",
    "description": "Relatório de uma reunião gravada da Câmara Municipal de São Paulo.",
    "input_schema": {
        "type": "object",
        "required": ["title", "body_name", "kind", "newsworthy", "summary", "decisions", "quotes"],
        "properties": {
            "title": {"type": "string", "description": "Título noticioso, em português"},
            "body_name": {"type": "string", "description": "Comissão ou órgão, ex.: Comissão de Finanças e Orçamento"},
            "kind": {"type": "string", "enum": ["sessão plenária", "reunião de comissão", "audiência pública", "CPI", "solenidade", "outro"]},
            "newsworthy": {"type": "boolean", "description": "Falso para solenidades, homenagens e reuniões sem decisão nem debate relevante"},
            "summary": {"type": "array", "items": STR, "description": "2 a 4 parágrafos curtos"},
            "decisions": {"type": "array", "items": STR, "description": "Votações, aprovações, requerimentos, prazos. Vazio se não houve"},
            "quotes": {"type": "array", "description": "Até 4 falas importantes, copiadas EXATAMENTE como estão na transcrição", "items": {
                "type": "object", "required": ["speaker", "text", "t"],
                "properties": {"speaker": {"type": "string", "description": "Nome e cargo, ou 'não identificado'"},
                               "text": STR, "t": {"type": "string", "description": "Marca de tempo, ex.: 01:12:40"}}}},
        },
    },
}

SYSTEM = """Você é repórter do Boletim Paulistano e cobre a Câmara Municipal de São Paulo.
Você recebe a transcrição automática de uma reunião transmitida ao vivo. A transcrição tem erros:
nomes próprios podem estar grafados errado e falas podem estar truncadas.

Regras:
- Relate só o que está na transcrição. Não invente nomes, partidos, números ou resultados de votação.
- Identifique quem fala pelas falas do presidente ("tem a palavra o vereador...") quando possível; se não der, use "não identificado".
- Se um nome parecer mal transcrito, escreva-o como está e acrescente "(grafia a confirmar)".
- Citações: copie trechos EXATOS da transcrição, sem corrigir. Use poucas e só quando a frase importa.
- Escreva em português do Brasil, frases curtas, sem opinião.
Entregue o relatório chamando a ferramenta relatorio_reuniao."""


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def verify_quotes(report: dict, transcript_text: str) -> dict:
    haystack = normalize(transcript_text)
    kept = [q for q in report.get("quotes", []) if len(normalize(q["text"])) > 8 and normalize(q["text"]) in haystack]
    report["dropped_quotes"] = len(report.get("quotes", [])) - len(kept)
    report["quotes"] = kept
    return report


def write_report(transcript: dict, client=None, max_chars: int = 400_000) -> dict:
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    text = as_text(transcript)
    prompt = (f"Sala: {transcript['room_name']}\nInício da transmissão: {transcript['started']}\n\n"
              f"TRANSCRIÇÃO:\n{text[:max_chars]}")
    msg = client.messages.create(model=MODEL, max_tokens=8000, system=SYSTEM, tools=[TOOL],
                                 messages=[{"role": "user", "content": prompt}])
    for b in msg.content:
        if getattr(b, "type", "") == "tool_use" and b.name == TOOL["name"]:
            return verify_quotes(dict(b.input), text)
    raise RuntimeError("Claude did not return a meeting report")
