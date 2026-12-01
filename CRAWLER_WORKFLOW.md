# ZotLife crawler and event feed runbook

Run the commands from the `ai_innovation` repository root. The Events page reads
[`data/output/unified_events.json`](data/output/unified_events.json) over HTTP
when it loads.

## Refresh ZotLife with one command

After the one-time setup below, run:

```bash
.venv/bin/python scripts/refresh_events.py
```

This fetches the ZotSpot directory, crawls the listed organization sites, checks
five clubs for structured events, and runs the 40-source public calendar and
newsletter crawl. It merges those outputs with the reviewed 300-event baseline.
Pass `--base` followed by one or more snapshot paths to use a different baseline.

The command prints the run directory under
`tools/zot_event_crawl/data/output/refresh/`. Each run has a `crawl_progress.log`,
source reports, and a `website_import_report.json`. Add `--preview` to build the
combined JSON in that directory for review. A normal refresh replaces the
website JSON after validation. Once it completes, reload the Events page.

## Set up the shell

Use Python 3.9 or newer. Create the virtual environment and install its calendar
dependencies once. Set the shell variables again when using the individual
crawler commands in a new terminal.

```bash
crawler=tools/zot_event_crawl
out="$crawler/data/output"
entry="$crawler/src/crawlers/club_crawler.py"
org="$out/organization_sites"

python3 -m venv .venv
py=.venv/bin/python
"$py" -m pip install -r "$crawler/requirements-public-feeds.txt"
mkdir -p "$org"
```

## Choose a crawler

| Source | Command or input | Event JSON |
| --- | --- | --- |
| Full ZotSpot directory and organization websites | `--max-clubs 0`, then `--collect-organization-sites` | `tools/zot_event_crawl/data/output/organization_sites/organization_events.json` |
| Selected club websites | `--collect-events` | `tools/zot_event_crawl/data/output/club_events.json` |
| Public calendars and newsletters | `--collect-public-feeds` with the chosen source configuration | `tools/zot_event_crawl/data/output/public_feeds/public_events.json` or `tools/zot_event_crawl/data/output/expanded_public/public_events.json` |
| Original ZotSpot event listings | `zotspot_crawler.py` or an existing ZotSpot snapshot | `tools/zot_event_crawl/data/output/zotspot_base.json` after normalization |

### Full ZotSpot directory and organization websites

The first command extracts the directory’s published `Website` links. The second
visits those sites and extracts upcoming or ongoing events. It looks 180 days ahead
by default. Each fresh run below uses its own cache directory.

```bash
"$py" -B "$entry" \
  --directory-url 'https://zotspot.uci.edu/club_signup?view=all&group_type=9999' \
  --max-clubs 0 \
  --output "$org/directory_sources.json"

cache="$org/cache-$(date +%Y%m%d-%H%M%S)"
set -o pipefail
"$py" -B "$entry" --collect-organization-sites \
  --sources "$org/directory_sources.json" \
  --cache-dir "$cache" \
  --output-dir "$org" | tee "$org/crawl_progress.log"
```

Follow progress with `tail -f tools/zot_event_crawl/data/output/organization_sites/crawl_progress.log`.
The final `organization_crawl_report.json` records outcomes by organization.
To reprocess the saved responses, rerun the second command with the same
`--cache-dir` and add `--replay`. Use a separate `--output-dir` to keep both reports.

### Selected club websites

This mode collects structured events and saves page text for review. Run the
directory extraction above first. The example processes the first five records.

```bash
"$py" -B "$entry" --collect-events \
  --sources "$org/directory_sources.json" \
  --max-clubs 5 --pages-per-club 4 --output-dir "$out"
```

Use `club_events.json` for publication. `club_raw_text.json` and
`club_event_candidates.json` are review files.

### Public calendars and newsletters

Use the three-source configuration for a short run, or the 40-source
configuration for broader coverage. Both write `public_events.json`. Their
newsletter text and candidates are available alongside it for review.

```bash
"$py" -B "$entry" --collect-public-feeds \
  --sources "$crawler/config/public_feed_sources.json" \
  --max-clubs 3 --output-dir "$out/public_feeds"
```

```bash
"$py" -B "$entry" --collect-public-feeds \
  --sources "$crawler/config/expanded_public_sources.json" \
  --max-clubs 40 --output-dir "$out/expanded_public" \
  --sources-output "$crawler/data/clubs/expanded_public_sources.json"
```

### Original ZotSpot event listings

Use the existing ZotSpot event crawler when its event endpoint is available.
If the endpoint is unavailable, use an existing ZotSpot export as the input to
`sync_events.py`.

```bash
"$py" -m pip install requests
"$py" -B "$crawler/src/crawlers/zotspot_crawler.py" \
  --output "$out/zotspot_events.json"
"$py" -B scripts/sync_events.py "$out/zotspot_events.json" \
  --output "$out/zotspot_base.json"
```

## Build and publish the unified feed

Use a stable base that contains the ZotSpot events and any separately reviewed
listings you want to carry forward. The project’s 300-event base includes the
original ZotSpot snapshot and the five events from the broader discovery branch.
The example below recreates that baseline from Git. For a newer ZotSpot snapshot,
run `scripts/sync_events.py` with `--output` pointing to a separate base file and
pass any reviewed feeds as additional `--base` inputs. Keeping the previous
website feed out of the inputs lets removed or canceled events drop out on refresh.

```bash
base="$out/reviewed_website_base.json"
git show 0db1905:data/output/unified_events.json > "$base"
collected="$org/organization_events.json"
```

To import a different crawler’s results, set `collected` to the relevant event JSON
in the table. To import several fresh crawls together, combine the event arrays
first. Include only the inputs from crawlers you ran and reviewed.

```bash
"$py" -B "$crawler/scripts/merge_event_feeds.py" \
  --inputs "$org/organization_events.json" "$out/expanded_public/public_events.json" \
  --output "$out/collected_events.json"
collected="$out/collected_events.json"
```

Run the importer to validate the dates and merge duplicates into the website
feed. The report records the input and output counts and duplicate decisions.
To preview the result separately, set `--output` to `"$out/website_preview.json"`
and review it before running the publish command.

```bash
"$py" -B scripts/update_public_events.py \
  --base "$base" --collected "$collected" \
  --output data/output/unified_events.json \
  --report "$org/website_import_report.json"
```

Once the updated unified file is ready, start the site from the repository root
or refresh an open tab.

```bash
python3 -m http.server 8765 --bind 127.0.0.1
```

Open [ZotLife](http://127.0.0.1:8765/) and choose **Upcoming & ongoing**. For the
hosted site, publish the commit containing `data/output/unified_events.json`
through the project’s hosting workflow.
