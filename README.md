# Boletim Paulistano

A one-person local news site for São Paulo, modeled on Tucson Daily Brief. Each morning a script reads public sources, Claude drafts the edition, and an editor (you) reviews it before it goes live.

```
06:00  GitHub Action ──► fetch Câmara news + agenda ──► Claude drafts data/DATE.json
                                                         │
                         pull request "Edição de DATE (revisar)"  ◄─┘
                                                         │  you check names, numbers, links;
                                                         │  set "status": "publicado"; merge
                         publish.yml renders site/ ──► GitHub Pages (your domain)
```

## Files

| Path | What it does |
|---|---|
| `boletim/fetch_camara.py` | Pulls the last 48h of Council news through its WordPress JSON API (`/wp-json/wp/v2/posts`) and the public-hearings agenda page |
| `boletim/draft.py` | Sends that material to Claude with the editorial rules; flags any source link that wasn't in the day's material |
| `boletim/render.py` | Turns `data/DATE.json` into `site/index.html`. Shows a draft banner until status is `publicado` |
| `run_daily.py` | Runs the three steps in order |
| `data/2026-11-28.json` | The first edition (real Council material, 26–28 Nov 2026) |
| `.github/workflows/` | `draft.yml` (daily draft + review PR), `publish.yml` (deploy on merge) |
| `record_streams.py`, `process_recordings.py`, `boletim/streams.py`, `boletim/transcribe.py`, `boletim/report.py` | Meeting recording, transcription and reports (see below) |
| `tests/` | Offline tests, no network or API key needed: `python -m pytest -q` |

## Setup (about an hour)

1. Create a GitHub repository and push this folder.
2. Get an Anthropic API key (console.anthropic.com) and add it as the repo secret `ANTHROPIC_API_KEY`.
3. Settings → Pages → Source: GitHub Actions. Optionally point a domain at it.
4. Actions → "Draft daily edition" → Run workflow, to test without waiting for 06:00.

Running it locally: `pip install -r requirements.txt`, then `ANTHROPIC_API_KEY=... python run_daily.py`, then open `site/index.html`.

## Council meetings (live streams)

`record.yml` watches the Council's ten "Auditórios Online" rooms in three windows a day (Mon–Sat, 08:40–23:59 São Paulo time) and records any live broadcast's audio with ffmpeg. The streams come from JMV Stream, which GitHub's servers can reach; YouTube copies of the same meetings are blocked from GitHub.

After each window:
1. `process_recordings.py` transcribes each meeting with Groq (`whisper-large-v3-turbo`, secret `GROQ_API_KEY`).
2. Claude writes a meeting report. Every quote is checked word for word against the transcript, and quotes that don't match are dropped.
3. Transcripts (`transcripts/DATE/room-HHMM.md`) and reports are committed to the repo. Stories link to them, so readers can check a quote.
4. The 06:00 draft uses the reports from today and yesterday.

The audio is kept as a GitHub artifact for 7 days (Actions → the run → Artifacts), so you can listen to the exact moment of a quote. Groq's free tier transcribes 2 hours of audio per hour; on busy days the job waits out the limit, and adding a card on Groq lifts it.

Test it: Actions → "Record Council streams" → Run workflow, with "minutes" = 5 while a room is live.

## City: traffic, works and flooding

- **Daily, in the "Na cidade" section:** `boletim/cidade.py` reads the last 48h of notices from CET/Mobilidade, Obras (SIURB) and Subprefeituras on prefeitura.sp.gov.br. It also reads yesterday's flooding points and the latest bulletins from the CGE (cgesp.org). Claude turns them into 3 to 8 practical items, and they go through your review like the rest of the edition.
- **Live flood alert, every 15 minutes:** `check_floods.py` (workflow "Check flooding (CGE)") looks for active flooding points or a CGE bulletin from the last 3 hours that declares "estado de atenção/alerta". When the situation changes it updates `data/live/alerta.json`, and the site shows or removes a red banner. The banner uses only the CGE's own numbers and street names, with no AI text, which is why it goes live without review. If the checks stop, the banner hides itself in the browser after 3 hours.

Note: GitHub pauses scheduled workflows in a repository with no activity for 60 days. The bot commits count as activity.

## Around town: "Pela cidade" (Diário Oficial)

`boletim/diario.py` reads the latest edition of the city gazette, which publishes the whole day's edition on one page (`edicao_consultar&dta=dd/mm/aaaa`, about 2,800 acts on a weekday). It keeps:
- laws and decrees signed by the mayor
- sidewalk table and parklet permits ("Espaço Legal")
- revoked permits
- building closures
- operating licences granted to companies

For the licences, each company's CNPJ is looked up in the public registry (BrasilAPI, with minhareceita.org as a fallback). Only bars, restaurants, shops, culture, leisure and personal services are kept, with trade name, activity and address. A chart of licences per subprefeitura is computed by code, not by Claude.

Privacy: personal tax numbers (CPF) are removed before any text reaches Claude, and the prompt forbids naming private individuals; only businesses and public bodies appear.

## Public money and health inspections (Diário Oficial)

- **Dinheiro público:** every contract extract in the edition is parsed for issuing body, contractor, purpose, value and flags (emergency, no tender, parliamentary amendment). Duplicate publications are counted once. Price-registration agreements ("atas de registro de preços") are ceilings for future purchases, so they are totalled separately and never presented as spending. Code computes the totals and the biggest commitments table; Claude writes 2 to 4 items on what stands out.
- **Fiscalização sanitária:** closures, product seizures, penalties and reopenings published by the health inspectorate (UVIS). **This list is generated by code, not by Claude**: business names, addresses and actions appear exactly as published, using the gazette's own wording, because closing a business ("interdição de estabelecimento") is not the same as seizing a product ("interdição de produto"). Only businesses are listed; entries that look like private individuals are left out.

## Prefeitura announcements

`cidade.fetch_prefeitura()` reads the city's central news page (prefeitura.sp.gov.br/noticias) for the last 48 hours. These are press-office texts, so they are a source, not a section. They compete with everything else in the draft, are always attributed ("segundo a Prefeitura") and credited as "Prefeitura (comunicado oficial)".

For each announcement, `diario.related_acts()` searches the latest gazette for acts sharing its distinctive names and figures. Claude decides whether one really is the act behind the announcement; if so, the story cites what the act says and links it as "Ato no Diário Oficial". If none matches, Claude may only say the act isn't in that day's edition, never that it doesn't exist.

## Known limits and next phases

- **The Diário Oficial** blocked a visit from Ireland but answers GitHub's servers (US). If that changes, the gazette reader will need a runner in Brazil (see the comment in `draft.yml`).
- **Querido Diário doesn't cover the capital day to day.** Its São Paulo city archive stops in March 2025.
- **The Council's news is its own press office.** It's accurate on facts but institutional. The meeting recordings are the independent reporting.
- **Official transcripts.** The Council publishes stenographic notes of hearings and plenary sessions 1 to 8 days later. They aren't used yet; they could later correct names in our automatic transcripts.
- **Model choice:** `BOLETIM_MODEL` env var, default `claude-sonnet-5-5`.
- The code that calls the live Council site and Claude was tested offline with stand-ins. The Council feed and its date filter were confirmed working live on 28 Nov 2026, but the first real end-to-end run will happen when you trigger the workflow.
