# Start here

This folder contains the full ZotLife website, upgraded UCI crawler, saved data,
and `.git` history. Keep the hidden `.git` folder when moving the project.
You do not need a GitHub account to run the ZIP locally. Publishing a GitHub
branch and deploying the website are separate actions; see Git for branch status.

## Open the website

In Terminal, change into this extracted `ai_innovation` folder, then run:

```sh
python3 -m http.server 8765 --bind 127.0.0.1
```

Open http://127.0.0.1:8765/. See `README.md` for website details.

## Updated crawler

Run `.venv/bin/python scripts/refresh_events.py` to refresh the website feed.
See the [crawler and event feed runbook](CRAWLER_WORKFLOW.md) for one-time setup,
progress logs, and individual crawler commands.

Code and all crawler data: `tools/zot_event_crawl/`.
Read `tools/zot_event_crawl/README.md` for discovery, event collection and publishing.
Read `tools/zot_event_crawl/PUBLIC_FEEDS.md` for public calendar/newsletter
collection, saved issue text, review candidates and website import commands.
Read `tools/zot_event_crawl/EXPANDED_CRAWL.md` for the newer 40-source run,
3.57 MB combined dataset and analysis tools. Open its saved `analysis.html`
from `tools/zot_event_crawl/data/output/expanded_public/` to inspect results.
The website feed includes the original ZotSpot listings, the five public-source
events, and upcoming events from the organization-site crawl.

Main result files:

- Club websites/contact links: `tools/zot_event_crawl/data/clubs/club_sources.json`
- Collected text/statuses: `tools/zot_event_crawl/data/output/club_raw_text.json`
- Parsed events: `tools/zot_event_crawl/data/output/club_events.json`
- Crawl report: `tools/zot_event_crawl/data/output/club_event_crawl_report.json`

The initial bounded live test discovered 1,000 directory groups but enriched only three;
997 remain unprocessed. It saved website text and contact links. Social requests
were blocked, and no additional structured events were found in the sample.
The parsed events file is therefore empty; raw text is available for later parsing.

## Local Git

Current branch: `feature/broader-event-discovery`, based on
`feature/public-calendars-newsletters`, which includes your team's newer
resource page updates. This new branch has local commits ready for manual push.

```sh
git status
git log --oneline
```

The `origin` URL is https://github.com/AI-Innovation-2026-Fall-Group-8/ai_innovation.git.
You can use local commits without connecting to it. Generated crawler output is
ignored by Git but included in this complete ZIP alongside the source and history.
