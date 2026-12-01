from datetime import datetime
import importlib.util
from pathlib import Path
import sys
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from analyze_public_crawl import analyze, html_report


class AnalysisTests(unittest.TestCase):
    def dataset(self):
        source = {'id':'1','name':'Club <script>alert(1)</script>','website':'https://club.example/','organizer_type':'club'}
        event = {'id':'event','source':'club_newsletter','title':'Workshop','start_datetime':'2026-11-25T18:00:00-08:00','organizer_id':'1','organizer_name':source['name'],'source_url':'https://club.example/event','raw_data':{'extraction':'visible_html'}}
        page = {'club_id':'1','url':'https://club.example/newsletter','status':'ok','content_type':'text/html','text':'Readable newsletter with an explicit event announcement. ' * 3,'source_kind':'newsletter_issue','blocks':[],'event_links':[{'url':'https://club.example/event'}]}
        return {'selected_sources':[source], 'events':[event], 'review_candidates':[{'club_id':'1','reason':'event_year_missing'}],
                'pages':[page,{'club_id':'1','url':'https://club.example/blocked','status':'robots_blocked','content_type':'','text':''}],
                'newsletter_records':[page], 'discovered_links':[{'url':'https://club.example/event'}],
                'report':{'clubs_processed':1,'records':[{'club_id':'1','pages_attempted':2,'pages':[{'status':'ok'},{'status':'robots_blocked'}]}]}}

    def test_blocked_requests_do_not_count_as_readable_information(self):
        data = analyze(self.dataset(),datetime(2026,11,23,tzinfo=ZoneInfo('America/Los_Angeles')))
        self.assertEqual(data['coverage']['fetch_attempts'],2)
        self.assertEqual(data['coverage']['readable_html_pages'],1)
        self.assertEqual(data['event_summary']['upcoming_or_ongoing_events'],1)
        self.assertEqual(data['review_summary'],{'event_year_missing':1})

    def test_report_escapes_source_text_and_keeps_complete_status_counts(self):
        data = analyze(self.dataset(),datetime(2026,11,23,tzinfo=ZoneInfo('America/Los_Angeles')))
        report = html_report(data)
        self.assertNotIn('<script>alert(1)</script>',report)
        self.assertIn('&lt;script&gt;',report)
        self.assertIn('robots_blocked',report)


if __name__ == '__main__':
    unittest.main()
