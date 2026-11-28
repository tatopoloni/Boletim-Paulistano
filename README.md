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
| `tests/` | Offline tests, no network or API key needed: `python -m pytest -q` |

## Setup (about an hour)

1. Create a GitHub repository and push this folder.
2. Get an Anthropic API key (console.anthropic.com) and add it as the repo secret `ANTHROPIC_API_KEY`.
3. Settings → Pages → Source: GitHub Actions. Optionally point a domain at it.
4. Actions → "Draft daily edition" → Run workflow, to test without waiting for 06:00.

Running it locally: `pip install -r requirements.txt`, then `ANTHROPIC_API_KEY=... python run_daily.py`, then open `site/index.html`.

## Known limits and next phases

- **The Diário Oficial blocks foreign visitors.** `diariooficial.prefeitura.sp.gov.br` returns "blocked from your country" outside Brazil. GitHub's runners are abroad, so phase 2 (reading the ~800 daily gazette acts: appointments, contracts, procurement) needs a small server in Brazil, e.g. a VPS in the São Paulo region registered as a self-hosted runner. See the comment in `draft.yml`.
- **Querido Diário doesn't cover the capital day to day.** Its São Paulo city archive stops in March 2025.
- **The Council's news is its own press office.** It's accurate on facts but institutional. Independent value comes from phase 3: transcribing committee meetings (live on YouTube and the Câmara's "Auditórios Online") and writing what was actually said and decided.
- **Model choice:** `BOLETIM_MODEL` env var, default `claude-sonnet-5-5`.
- The code that calls the live Council site and Claude was tested offline with stand-ins. The Council feed and its date filter were confirmed working live on 28 Nov 2026, but the first real end-to-end run will happen when you trigger the workflow.
