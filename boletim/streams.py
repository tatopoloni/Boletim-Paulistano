"""The Council's live-stream rooms ("Auditórios Online") and how to find each one's audio.

Each room page embeds a JMV Stream player; the player page names an HLS playlist
(.m3u8). The playlist answers 200 while the room is live and 404 otherwise.
"""
import re

import requests

from .fetch_camara import BASE, HEADERS

ROOMS = {
    "plenario-1o-de-maio": "Plenário 1º de Maio",
    "salao-nobre-presidente-joao-brasil-vita": "Salão Nobre",
    "auditorio-prestes-maia": "Auditório Prestes Maia",
    "sala-tiradentes": "Sala Tiradentes",
    "sala-sergio-vieira-de-mello-sala": "Sala Sérgio Vieira de Mello",
    "sala-oscar-pedroso-horta-sala-b": "Sala Oscar Pedroso Horta",
    "sala-luiz-tenorio-de-lima-sala-c": "Sala Luiz Tenório de Lima",
    "auditorio-virtual": "Auditório Virtual 1",
    "auditorio-virtual-2": "Auditório Virtual 2",
    "auditorio-virtual-3": "Auditório Virtual 3",
}

PLAYER_RE = re.compile(r"https://player\.jmvstream\.com/lvw/[A-Za-z0-9]+")
PLAYLIST_RE = re.compile(r"https://cdn[^\"'\s\\]+\.m3u8")


def playlist_url(room: str, session=requests) -> str | None:
    """Resolve a room slug to its HLS playlist URL (None if the page changed)."""
    page = session.get(f"{BASE}/transparencia/auditorios-online/{room}/", headers=HEADERS, timeout=30).text
    m = PLAYER_RE.search(page)
    if not m:
        return None
    player = session.get(m.group(0), headers=HEADERS, timeout=30).text
    m = PLAYLIST_RE.search(player)
    return m.group(0) if m else None


def is_live(playlist: str, session=requests) -> bool:
    try:
        return session.get(playlist, headers=HEADERS, timeout=15).status_code == 200
    except requests.RequestException:
        return False
