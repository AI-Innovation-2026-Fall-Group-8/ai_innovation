#!/usr/bin/env python3
"""Refresh ZotLife's event feed from the public organization and calendar crawlers."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp, NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
CRAWLER = ROOT / 'tools/zot_event_crawl'
ENTRY = CRAWLER / 'src/crawlers/club_crawler.py'
PUBLIC_SOURCES = CRAWLER / 'config/expanded_public_sources.json'
DIRECTORY_URL = 'https://zotspot.uci.edu/club_signup?view=all&group_type=9999'
BASE_REVISION = '0db19052883a1c3aac1b763f06c226d215061051'
WEBSITE_FEED = ROOT / 'data/output/unified_events.json'
RUNS = CRAWLER / 'data/output/refresh'
CLUB_SAMPLE_SIZE = 5


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ValueError(f'Could not read {path}: {error}') from error


def run_step(label, script, *arguments, log):
    print(f'\n{label}', flush=True)
    with log.open('a', encoding='utf-8', buffering=1) as stream:
        print(f'\n{label}', file=stream)
        command = [sys.executable, '-B', '-u', str(script), *map(str, arguments)]
        with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding='utf-8', errors='replace') as process:
            for line in process.stdout:
                print(line, end='', flush=True)
                stream.write(line)
            if process.wait():
                raise RuntimeError(f'{label} exited with status {process.returncode}. See {log}.')


def baseline(run_dir, supplied):
    if supplied:
        bases = [path.resolve() for path in supplied]
    else:
        base = run_dir / 'reviewed_base.json'
        with base.open('wb') as stream:
            result = subprocess.run(['git', 'show', f'{BASE_REVISION}:data/output/unified_events.json'],
                                    cwd=ROOT, stdout=stream, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError('The reviewed baseline is unavailable in this checkout. Supply --base with a ZotSpot snapshot.')
        bases = [base]
    for path in bases:
        if not isinstance(read_json(path), list):
            raise ValueError(f'Expected an event array in {path}.')
    return bases


def collect(run_dir, log):
    public_sources = read_json(PUBLIC_SOURCES)
    if not isinstance(public_sources, list) or not public_sources:
        raise ValueError(f'Expected at least one public source in {PUBLIC_SOURCES}.')
    directory = run_dir / 'directory_sources.json'
    run_step('Discovering the ZotSpot directory', ENTRY, '--directory-url', DIRECTORY_URL,
             '--max-clubs', 0, '--output', directory, log=log)
    clubs = read_json(directory)
    discovery = read_json(run_dir / 'club_discovery_report.json')
    if (not isinstance(clubs, list) or not clubs or discovery['discovered_clubs'] != len(clubs)
            or discovery['directory_limit_reached'] or not discovery['directory_pages']
            or any(page['status'] != 'ok' for page in discovery['directory_pages'])):
        raise RuntimeError(f'ZotSpot directory discovery was incomplete. See {run_dir / "club_discovery_report.json"}.')

    organization = run_dir / 'organization_sites'
    run_step('Collecting upcoming events from organization sites', ENTRY, '--collect-organization-sites',
             '--sources', directory, '--output-dir', organization, log=log)
    organization_report = read_json(organization / 'organization_crawl_report.json')
    if organization_report['organizations_checked'] != len(clubs) or not organization_report['homepage_statuses'].get('ok'):
        raise RuntimeError(f'The organization crawl did not complete with readable homepages. See {organization}.')

    club = run_dir / 'club_sites'
    run_step('Collecting structured events from selected clubs', ENTRY, '--collect-events',
             '--sources', directory, '--max-clubs', CLUB_SAMPLE_SIZE, '--output-dir', club, log=log)

    public = run_dir / 'public_feeds'
    run_step('Collecting public calendars and newsletters', ENTRY, '--collect-public-feeds',
             '--sources', PUBLIC_SOURCES, '--max-clubs', len(public_sources), '--pages-per-club', 8,
             '--output-dir', public, '--sources-output', public / 'sources.json', log=log)
    public_report = read_json(public / 'crawl_report.json')
    if (public_report['clubs_processed'] != len(public_sources)
            or not any(page['status'] == 'ok' for record in public_report['records'] for page in record['pages'])):
        raise RuntimeError(f'The public-feed crawl did not complete with readable pages. See {public}.')

    return [organization / 'organization_events.json', club / 'club_events.json', public / 'public_events.json']


def publish(preview, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, prefix=f'.{destination.name}.', suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        shutil.copyfile(preview, temporary)
        temporary.chmod(destination.stat().st_mode & 0o777 if destination.exists() else 0o644)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def refresh(run_dir, supplied_bases, output, preview_only):
    log = run_dir / 'crawl_progress.log'
    bases = baseline(run_dir, supplied_bases)
    event_files = collect(run_dir, log)
    collected = run_dir / 'collected_events.json'
    run_step('Combining the collected event arrays', CRAWLER / 'scripts/merge_event_feeds.py',
             '--inputs', *event_files, '--output', collected, log=log)

    preview = run_dir / 'unified_events.json'
    report = run_dir / 'website_import_report.json'
    run_step('Validating and deduplicating the website feed', ROOT / 'scripts/update_public_events.py',
             '--base', *bases, '--collected', collected, '--output', preview, '--report', report, log=log)
    count = read_json(report)['website_records']
    if not preview_only:
        publish(preview, output)
    result = f'{count} events saved to {preview if preview_only else output}'
    print(f'\n{result}\nImport report: {report}', flush=True)
    with log.open('a', encoding='utf-8') as stream:
        print(f'\n{result}\nImport report: {report}', file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, nargs='+', help='Original ZotSpot and reviewed event snapshots')
    parser.add_argument('--output', type=Path, default=WEBSITE_FEED, help='Website JSON destination')
    parser.add_argument('--preview', action='store_true', help='Build the feed in the run directory for review')
    args = parser.parse_args()
    if args.base and args.output.resolve() in [path.resolve() for path in args.base]:
        parser.error('Choose a base snapshot separate from the website output.')
    if any(importlib.util.find_spec(package) is None for package in ('icalendar', 'recurring_ical_events')):
        parser.error(f'Install calendar dependencies with {sys.executable} -m pip install -r '
                     'tools/zot_event_crawl/requirements-public-feeds.txt')

    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        run_dir = Path(mkdtemp(prefix='run-', dir=RUNS))
        print(f'Run files and progress log: {run_dir}', flush=True)
        refresh(run_dir, args.base, args.output.resolve(), args.preview)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(f'Refresh failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
