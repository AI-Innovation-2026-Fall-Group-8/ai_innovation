from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import refresh_events


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding='utf-8')


def event(id_, source):
    return {'id': id_, 'title': id_, 'source': source, 'start_datetime': '2027-01-05T15:00:00-08:00'}


class RefreshTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.run_dir = root / 'run'
        self.run_dir.mkdir()
        self.base = root / 'zotspot.json'
        self.output = root / 'unified_events.json'
        write(self.base, [event('baseline', 'zotspot')])
        write(self.output, [event('previous website event', 'club_website')])
        self.previous = self.output.read_bytes()
        self.real_step = refresh_events.run_step
        self.directory_available = True
        self.invalid_event = False

    def run_step(self, label, script, *args, log):
        if script != refresh_events.ENTRY:
            return self.real_step(label, script, *args, log=log)

        def path(flag):
            return args[args.index(flag) + 1]

        if '--collect-organization-sites' in args:
            write(path('--output-dir') / 'organization_events.json', [event('workshop', 'club_website')])
            write(path('--output-dir') / 'organization_crawl_report.json',
                  {'organizations_checked': 1, 'homepage_statuses': {'ok': 1}})
        elif '--collect-events' in args:
            write(path('--output-dir') / 'club_events.json', [event('workshop', 'club_website')])
        elif '--collect-public-feeds' in args:
            calendar_event = event('calendar talk', 'club_calendar')
            if self.invalid_event:
                calendar_event['start_datetime'] = 'bad date'
            write(path('--output-dir') / 'public_events.json', [calendar_event])
            write(path('--output-dir') / 'crawl_report.json',
                  {'clubs_processed': path('--max-clubs'), 'records': [{'pages': [{'status': 'ok'}]}]})
        else:
            clubs = [{'id': '1', 'name': 'Club Example', 'website': 'https://example.com/'}] if self.directory_available else []
            write(path('--output'), clubs)
            write(path('--output').with_name('club_discovery_report.json'),
                  {'discovered_clubs': len(clubs), 'directory_limit_reached': False,
                   'directory_pages': [{'status': 'ok' if clubs else 'error'}]})

    def refresh(self, preview=False):
        with redirect_stdout(StringIO()), patch.object(refresh_events, 'run_step', side_effect=self.run_step):
            refresh_events.refresh(self.run_dir, [self.base], self.output, preview)

    def test_publishes_validated_crawler_results_and_deduplicates_overlap(self):
        self.refresh()
        result = refresh_events.read_json(self.output)
        self.assertEqual([row['id'] for row in result], ['baseline', 'workshop', 'calendar talk'])
        self.assertEqual(refresh_events.read_json(self.run_dir / 'website_import_report.json')['website_records'], 3)

    def test_preview_keeps_the_current_website_feed(self):
        self.refresh(preview=True)
        self.assertEqual(self.output.read_bytes(), self.previous)
        self.assertEqual(len(refresh_events.read_json(self.run_dir / 'unified_events.json')), 3)

    def test_failed_crawl_or_import_preserves_the_current_website_feed(self):
        self.directory_available = False
        with self.assertRaisesRegex(RuntimeError, 'directory discovery was incomplete'):
            self.refresh()
        self.assertEqual(self.output.read_bytes(), self.previous)

        self.directory_available = True
        self.invalid_event = True
        with self.assertRaisesRegex(RuntimeError, 'Validating and deduplicating the website feed exited'):
            self.refresh()
        self.assertEqual(self.output.read_bytes(), self.previous)


if __name__ == '__main__':
    unittest.main()
