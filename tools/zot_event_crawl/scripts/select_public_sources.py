#!/usr/bin/env python3
"""Build a diverse, reproducible crawl input from the saved ZotSpot directory."""
import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/crawlers'))
from club_sources import platform, write_json

# Explicit selection rather than claiming that every directory entry was crawled.
PREFERRED = ['33329', '33432', '33471', '56556', '33477', '33505', '33509', '33511',
             '33616', '33626', '33642', '33710', '33724', '33956', '33957', '34024',
             '34060', '34061', '35415', '35977', '37456', '44411', '35463', '48783',
             '13702', '37260', '36403', '33461', '33532', '71512', '71505', '71661']


def select(directory, overrides, limit):
    by_id = {str(c['id']): c for c in directory}
    selected, websites = [], set()
    def add(club):
        if len(selected) >= limit or platform(club['website']):
            return
        key = club['website'].rstrip('/').lower()
        if key in websites:
            return
        websites.add(key)
        category = club.get('category', '')
        selected.append({'id': str(club['id']), 'name': club['name'], 'website': club['website'],
                         'organizer_type': club.get('organizer_type') or ('university' if any(w in category for w in ('Departments', 'University Offices')) else 'club'),
                         'category': category, 'directory_url': club.get('directory_url', 'https://zotspot.uci.edu/club_signup'),
                         'website_evidence': club.get('website_evidence'),
                         'public_sources': club.get('public_sources', []), 'selection': 'published_directory_or_documented_override'})
    override_ids = {str(c['id']) for c in overrides}
    for club in overrides:
        add({**by_id.get(str(club['id']), {}), **club})
    for club_id in PREFERRED:
        if club_id in by_id and club_id not in override_ids:
            add(by_id[club_id])
    for club in directory:
        if str(club['id']) in PREFERRED or str(club['id']) in override_ids or urlsplit(club['website']).hostname in ('zotspot.uci.edu', 'campusgroups.uci.edu', 'linktr.ee'):
            continue
        add(club)
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=ROOT/'data/clubs/club_sources.json')
    parser.add_argument('--overrides', type=Path, default=ROOT/'config/public_feed_sources.json')
    parser.add_argument('--limit', type=int, default=40)
    parser.add_argument('--output', type=Path, default=ROOT/'config/expanded_public_sources.json')
    args = parser.parse_args()
    if args.limit < 1:
        parser.error('--limit must be positive')
    sources = select(json.loads(args.directory.read_text()), json.loads(args.overrides.read_text()), args.limit)
    write_json(args.output, sources)
    print(f'Selected {len(sources)} sources: ' + ', '.join(f'{kind}: {sum(c["organizer_type"] == kind for c in sources)}' for kind in ('club', 'university')))


if __name__ == '__main__':
    main()
