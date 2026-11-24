# Broader public-source discovery and event extraction

Branch: `feature/broader-event-discovery`, based on `feature/public-calendars-newsletters`.
Repository: https://github.com/AI-Innovation-2026-Fall-Group-8/ai_innovation

## What changed

These are reusable code tools. Discovery follows published links containing
event/events, calendar, news, newsletter, announcements, happenings, workshops,
seminars, lectures, programs, opportunities, resources, activities, archives and
updates. It retains referring URLs, link labels, source organization and depth.
Keyword-only links to unrelated external footer sites are excluded; explicit
published calendar/newsletter and event/RSVP links can lead to external providers.
Social/contact links are saved as links, not claimed as crawled social posts.

The collector saves readable HTML blocks and reprocessable response snapshots,
then extracts ICS, Event JSON-LD and conservatively structured visible event text.
It requires an event title, explicit date/year and clock; a calendar's explicit
month/year header can resolve nearby short date cards for that month or the next.
Newsletter publication dates never supply event dates. Pacific time is an explicit
recorded assumption where the source omits its zone. Ambiguous dates remain review
records. Near-identical announcements with a one-day schedule disagreement across
pages are also held for review. This is a narrow conflict check, not a general
guarantee that all conflicting schedules will be detected.

Explicit JSON-LD organizers are retained. Linked external event pages do not
automatically inherit the club that led to them. Their discovery organization is
recorded separately; unknown organizers, locations and end times remain unknown.
Robots crawl delays apply per host. Old UCI HTTP links use the same host over
HTTPS, with that origin's robots check; the originally published URL is retained
when normalization occurs. Binary attachments retain metadata/links, not decoded
binary garbage in the text dataset. No login, OCR, social API or block bypass is used.

## Results from the November 23, 2026 Pacific run

| Measurement | Result |
| --- | --- |
| Selected / processed sources | 40: 29 clubs and 11 university resources |
| Sources with readable pages | 35 |
| Fetch attempts / saved page records | 221 / 218; three duplicate redirects |
| Readable HTML pages / distinct text bodies | 178 / 172 |
| Readable text | 465,151 characters, approximately 72,710 words; 5,344 blocks |
| Combined dataset | 3,572,157 bytes, approximately 3.57 MB |
| Discovered URLs / event or RSVP link targets | 474 unique / 149 unique |
| Newsletter collection | One archive index and three readable issues |
| Eligible new events | Five: four past, one upcoming as of November 23 midnight Pacific |
| Review records | 94; these are not 94 confirmed events |
| Website feed after import | 300: original 295 ZotSpot records plus five new events |

The five imported events are the November 20 Women's Health Summit, October 10
Community Forum, October 12/15 Lectures in Magnetism, and December 2 Cyber@UCI
Showcase (6–7 PM). All five came from visible HTML; no accessible ICS or JSON-LD
event was extracted in this run. The physics lectures have no confirmed organizer
or end time; the showcase has no confirmed location. Website defaults keep these
fields visibly unknown. Past events appear using All dates or Past events.

**Game Night is excluded from publication:** the Cyber calendar says November 25,
while its homepage says Thursday 11/26 at the same time. Both sources are saved in
the review record. The crawler does not choose a date for the user.

The 94 review records consist of 64 missing-year announcements, 22 records lacking
a suitable title or clock, five blocks containing multiple dates, two non-Pacific
clock records and one cross-page schedule conflict. Some review records describe
historical material or noisy page sections; they require triage before extraction.
Publication metadata and raw source blocks are available for that work.

Request statuses: 182 OK, 23 robots-blocked, five challenges, four unsupported
attachments, three duplicate redirects, two signup-only pages, one HTTP error and
one request error. There are 188 pending URLs under the configured budgets. This
is bounded coverage of 40 selected sources, not a crawl of all 1,000 directory
groups. Broader crawling mainly grew the information corpus; it did not make
every source automatically publishable. Missing years and site-specific layouts
are the largest extraction gap. Next work should prioritize adapters for the
event pages already saved and newsletter issue parsing, with explicit evidence
for every resolved date, before increasing request limits again.

## Exact files

Paths below are relative to `tools/zot_event_crawl/`:

| Path | Purpose |
| --- | --- |
| `config/expanded_public_sources.json` | Tracked, reproducible selection of 40 sources |
| `data/clubs/expanded_public_sources.json` | Discovered links, referring pages and statuses |
| `data/output/expanded_public/crawl_dataset.json` | **Single larger file:** selected sources, links, pages, newsletter text, events and review records |
| `data/output/expanded_public/collected_pages.json` | Readable page blocks plus failure records |
| `data/output/expanded_public/newsletter_raw_text.json` | Archive and issue text with links/metadata |
| `data/output/expanded_public/public_events.json` | Five eligible event records with extraction evidence |
| `data/output/expanded_public/event_candidates.json` | 94 review records, including the Game Night conflict |
| `data/output/expanded_public/crawl_report.json` | Per-source attempts, limits and pending URLs |
| `data/output/expanded_public/http_cache/` | Public HTTP snapshots for replay; original fetch timestamps retained |
| `data/output/expanded_public/analysis.html` | Readable, searchable analysis dashboard |
| `data/output/expanded_public/analysis.json` | Machine-readable metrics and examples |
| `data/output/expanded_public/website_import_report.json` | Import counts and duplicate decisions |
| `reports/expanded_crawl_summary.json` | Tracked metrics from this run |

The raw dataset and cache are ignored by Git and included in the complete ZIP.
Code, configuration, summary and the compact website feed are tracked. The older
three-source experiment remains separately under `data/output/public_feeds/`.
Raw files are not needed for website hosting. Deploy only website assets and
`data/output/unified_events.json` at the repository root, not crawler snapshots.

## Install, collect, analyze and publish locally

Run all commands from the repository root with Python 3.9+:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/zot_event_crawl/requirements-public-feeds.txt
```

The checked-in source configuration is ready to run. Optionally rebuild or enlarge
it from the saved ZotSpot directory (the directory snapshot is included in the ZIP):

```sh
.venv/bin/python -B tools/zot_event_crawl/scripts/select_public_sources.py --limit 40
```

Fresh collection, replacing the expanded output snapshot:

```sh
.venv/bin/python -B tools/zot_event_crawl/src/crawlers/club_crawler.py --collect-public-feeds --sources tools/zot_event_crawl/config/expanded_public_sources.json --max-clubs 40 --pages-per-club 8 --event-pages-per-club 4 --max-depth 3 --timeout 12 --from-date 2026-06-01 --until-date 2027-06-01 --output-dir tools/zot_event_crawl/data/output/expanded_public --sources-output tools/zot_event_crawl/data/clubs/expanded_public_sources.json
```

The end date is exclusive. Omit both dates for the rolling default window.
Append `--reuse-cache` to resume and fetch only URLs missing from snapshots;
append `--replay-cache` instead to reprocess without any network requests.
Cached failures also remain cached: omit these flags for a genuinely fresh run.
The included results were fetched live, then replayed offline after final parsing
fixes. Thus the final report's attempt count includes cache reads; it is not the
number of new network requests during that replay. Fetch timestamps remain the
original November 23 Pacific collection times.

Generate the analysis (omit `--as-of` to use the current time):

```sh
.venv/bin/python -B tools/zot_event_crawl/scripts/analyze_public_crawl.py tools/zot_event_crawl/data/output/expanded_public/crawl_dataset.json --as-of 2026-11-23 --summary-output tools/zot_event_crawl/reports/expanded_crawl_summary.json
```

Review the saved evidence before importing:

```sh
.venv/bin/python -B scripts/update_public_events.py --collected tools/zot_event_crawl/data/output/expanded_public/public_events.json --report tools/zot_event_crawl/data/output/expanded_public/website_import_report.json
python3 -m http.server 8765 --bind 127.0.0.1
```

Open http://127.0.0.1:8765/ for the updated website, or
http://127.0.0.1:8765/tools/zot_event_crawl/data/output/expanded_public/analysis.html
for the report. A browser refresh loads saved JSON; it does not run the crawler.
The import command above deliberately uses the expanded results. The publisher's
default `--collected` still points to the older three-source experiment.

## Validation and Git workflow

62 crawler/parser/analysis tests and 13 website exporter tests pass. The JavaScript
suite verifies real feed loading, filters, categories, dates, ordering and safe
rendering. The complete ZIP includes `.git` history; the feature branch is local
until pushed. To publish it manually from the repository root:

```sh
git switch feature/broader-event-discovery
git push -u origin feature/broader-event-discovery
```

No deployment or automatic recurring crawl was created.
