#!/usr/bin/env python3
"""Find upcoming events from the public websites in a ZotSpot directory export."""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
import json
from pathlib import Path
from urllib.parse import urlsplit

from club_sources import ROOT, now, write_json
from organization_event_parser import PACIFIC, eligible_event, extract_page
from organization_site_fetch import CrawlClient, ZOTSPOT, hostname, ordered_work
from public_feed_parser import calendar_dependencies
from public_sources import public_url


def organizer_type(category):
    group = category.split(' - ', 1)[0]
    if group in ('Campus Organizations', 'Sorority and Fraternity Life', 'Affinity'):
        return 'club'
    return 'department' if group in ('Departments and Programs', 'University Offices') else 'organization'


def collect_site(client, club, low, high, page_budget):
    home = club['website']
    source_club = club
    queue = deque([home])
    seen, pages, events = set(), [], []
    drafts, outside_window = 0, 0
    while queue and len(pages) < page_budget:
        url = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        page = client.fetch(url)
        if url == club.get('alternate_website'):
            source_club = {**club, 'website': url}
        attempt = {key: value for key, value in page.items() if key != 'text'}
        pages.append(attempt)
        if url == home and page['status'] != 'ok' and club.get('alternate_website'):
            queue.append(club['alternate_website'])
        if page['status'] != 'ok' or (page['url'] != url and page['url'] in seen):
            continue
        seen.add(page['url'])
        try:
            parsed, links, review = extract_page(page, source_club, low, high)
        except (ValueError, TypeError, RecursionError) as error:
            attempt.update(status='parse_error', error=str(error))
            continue
        drafts += len(review)
        accepted = [event for event in parsed if eligible_event(event, low, high)]
        for event in accepted:
            event['raw_data']['discovered_through_organization'] = club['id']
        outside_window += len(parsed) - len(accepted)
        attempt['eligible_events'] = len(accepted)
        events.extend(accepted)
        if urlsplit(page['url']).path.lower().endswith('.ics') or 'BEGIN:VCALENDAR' in page['text'][:200].upper():
            continue
        eligible_links = [link for link in links if link not in seen]
        queue.extendleft(reversed([link for link in eligible_links if urlsplit(link).path.lower().endswith('.ics')]))
        queue.extend(link for link in eligible_links if not urlsplit(link).path.lower().endswith('.ics'))
    result = {'id': club['id'], 'name': club['name'], 'website': home,
              'homepage_status': pages[0]['status'], 'pages': pages,
              'review_candidates': drafts, 'excluded_events': outside_window, 'listed_events': len(events),
              'pending_links': len(set(queue) - seen)}
    return result, events


def deduplicated(events):
    seen = set()
    def sort_key(event):
        return (datetime.fromisoformat(event['start_datetime']), event['title'].casefold(),
                -bool(event.get('end_datetime')), -bool(event.get('location')), event['id'])
    for event in sorted(events, key=sort_key):
        url = urlsplit(event['source_url'])
        target = ((url.hostname or '').removeprefix('www.'), url.path.rstrip('/'), url.query)
        if url.path.lower().endswith('.ics'):
            target = (event['organizer_id'],)
        key = (target, event['title'].casefold().strip(), datetime.fromisoformat(event['start_datetime']))
        if key not in seen:
            seen.add(key)
            yield event


def run(client, clubs, output, low, high, pages_per_site, workers):
    records, events = [], []
    def work(club):
        return collect_site(client, club, low, high, pages_per_site)

    def save():
        current = list(deduplicated(events))
        report = {'updated_at': now(), 'window_start': low.isoformat(), 'window_end_exclusive': high.isoformat(),
                  'input_organizations': len(clubs), 'organizations_checked': len(records),
                  'homepage_statuses': dict(Counter(record['homepage_status'] for record in records)),
                  'page_statuses': dict(Counter(page['status'] for record in records for page in record['pages'])),
                  'organizations_with_events': sum(bool(record['listed_events']) for record in records),
                  'duplicates_removed': len(events) - len(current), 'events': len(current),
                  'extraction_methods': dict(Counter(event['raw_data']['extraction'] for event in current)),
                  'records': sorted(records, key=lambda record: record['id'])}
        write_json(output / 'organization_events.json', current)
        write_json(output / 'organization_crawl_report.json', report)
        print(f"Checked {len(records)}/{len(clubs)} organizations; {len(current)} upcoming or ongoing events", flush=True)

    def receive(result):
        record, found = result
        records.append(record)
        events.extend(found)
        if len(records) % 100 == 0:
            save()

    hosted = [club for club in clubs if hostname(club['website']) == ZOTSPOT]
    other = [club for club in clubs if hostname(club['website']) != ZOTSPOT]
    with ThreadPoolExecutor(max_workers=1) as shared, ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [shared.submit(work, club) for club in hosted]
        futures.extend(pool.submit(work, club) for club in ordered_work(other))
        for result in as_completed(futures):
            receive(result.result())
    save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sources', type=Path, required=True, help='Directory-only club_crawler.py JSON export')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data/output/organization_sites')
    parser.add_argument('--cache-dir', type=Path, help='Use a new cache directory for a fresh crawl')
    parser.add_argument('--replay', action='store_true', help='Extract from saved responses without network requests')
    parser.add_argument('--alternate-sites', type=Path, default=ROOT / 'config/public_feed_sources.json',
                        help='Reviewed website fallbacks, matched by directory organization ID')
    parser.add_argument('--pages-per-site', type=int, default=6)
    parser.add_argument('--days', type=int, default=180)
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--delay', type=float, default=1.0, help='Minimum seconds between requests to one hostname')
    parser.add_argument('--timeout', type=float, default=10)
    options = parser.parse_args()
    if not (1 <= options.pages_per_site <= 30 and 1 <= options.days <= 366 and 1 <= options.workers <= 32
            and options.delay >= .5 and options.timeout > 0):
        parser.error('Use 1–30 pages/site, 1–366 days, 1–32 workers, a delay of at least 0.5s and a positive timeout')
    try:
        calendar_dependencies()
        inputs = json.loads(options.sources.read_text(encoding='utf-8'))
        if not isinstance(inputs, list) or not inputs:
            raise ValueError('The directory export must be a nonempty JSON array')
        alternate_sites = {str(source['id']): public_url(source['website'])
                           for source in json.loads(options.alternate_sites.read_text(encoding='utf-8'))}
        clubs = []
        for item in inputs:
            website = public_url(item['website'])
            if not website or not item['name'] or not item['id']:
                raise ValueError('Every source must have an ID, name and public website URL')
            alternate = alternate_sites.get(str(item['id']))
            clubs.append({**item, 'id': str(item['id']), 'website': website,
                          'alternate_website': alternate if alternate != website else None,
                          'organizer_type': organizer_type(item.get('category') or '')})
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        parser.error(str(error))
    low = datetime.now(PACIFIC)
    cache = options.cache_dir or options.output_dir / 'page_cache'
    run(CrawlClient(cache, delay=options.delay, timeout=options.timeout, replay=options.replay), clubs, options.output_dir,
        low, low + timedelta(days=options.days), options.pages_per_site, options.workers)


if __name__ == '__main__':
    main()
