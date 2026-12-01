"""Fetch a gazette edition and report what the parser sees (for debugging)."""
import sys, collections
from datetime import datetime
import requests
from boletim import diario
day = datetime.strptime(sys.argv[1], "%Y-%m-%d")
r = requests.get(diario.edition_url(day), headers=diario.HEADERS, timeout=120)
open(f"edicao-{sys.argv[1]}.html", "w").write(r.text)
pubs = diario.parse_edition(r.text)
print(day.date(), "status", r.status_code, "bytes", len(r.text), "pubs", len(pubs))
print("articles in html:", r.text.count('class="publicacao'), "orgao h2:", r.text.count('class="orgao'))
print(collections.Counter(p["type"] for p in pubs).most_common(15))
print({k: len(v) for k, v in diario.pick(pubs).items()})
print("contracts", len(diario.parse_contracts(pubs)), "health", len(diario.parse_health(pubs)))
