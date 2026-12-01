from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from email.message import Message

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src/crawlers'))
from html_event_extractor import html_blocks, visible_events, reconcile_visible_schedules
from public_feed_crawler import collect_public
from public_sources import published_sources, source_kind
from crawl_cache import SnapshotClient
from club_sources import PublicClient
from club_event_crawler import structured_events

CLUB = {'id':'123', 'name':'Club A', 'website':'https://club.example/'}
ANNOUNCEMENT = '''<nav>Ignore navigation</nav><h2>Happenings</h2>
<h3>12th annual Women's Health Summit: Her Mind Matters</h3>
<p>The premier annual gathering for healthcare professionals and students.</p>
<p>Friday, November 20, 2026 | 8:30 a.m. – 2 p.m.</p>
<p>Beckman Center of the National Academies of Sciences &amp; Engineering</p>
<p>Students: $20 per person</p><p><a href="/events/summit">REGISTER TODAY</a></p>
<footer>Ignore footer</footer>'''


class VisibleEventTests(unittest.TestCase):
    def test_conflicting_homepage_short_date_is_held_without_assigning_a_year(self):
        events, _ = visible_events('<h1>Game Night</h1><p>November 25, 2026 6 PM – 7 PM</p>', 'https://club.example/events', CLUB)
        page = {'url':'https://club.example/', 'status':'ok', 'blocks':html_blocks('<p>Thursday (11/26) 6 PM - 7 PM</p><h2>Game Night</h2>', 'https://club.example/')}
        kept, candidates = reconcile_visible_schedules(events, [page])
        self.assertEqual(kept, [])
        self.assertEqual(candidates[0]['reason'], 'possible_schedule_conflict_between_pages')
        self.assertFalse(candidates[0]['other_date_has_year'])
        self.assertEqual(candidates[0]['other_date_text'], '11/26')
        page['blocks'] = html_blocks('<p>Thursday (12/3) 6 PM - 7 PM</p><h2>Game Night</h2>', 'https://club.example/')
        self.assertEqual(reconcile_visible_schedules(events, [page]), (events, []))

    def test_newsletter_announcement_extracts_explicit_date_time_and_location(self):
        events, candidates = visible_events(ANNOUNCEMENT, 'https://club.example/newsletter/nov', CLUB, 'newsletter_issue')
        self.assertEqual(candidates, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['start_datetime'], '2026-11-20T08:30:00-08:00')
        self.assertEqual(events[0]['end_datetime'], '2026-11-20T14:00:00-08:00')
        self.assertIn('Beckman Center', events[0]['location'])
        self.assertEqual(events[0]['rsvp_url'], 'https://club.example/events/summit')
        self.assertEqual(events[0]['raw_data']['extraction'], 'visible_html')
        self.assertTrue(events[0]['raw_data']['block_ids'])

    def test_missing_year_is_reviewed_not_borrowed_from_publication_date(self):
        html = '<meta property="article:published_time" content="2026-11-01">' + ANNOUNCEMENT.replace('November 20, 2026', 'November 20')
        events, candidates = visible_events(html, CLUB['website'], CLUB, 'newsletter_issue')
        self.assertEqual(events, [])
        self.assertEqual(candidates[0]['reason'], 'event_year_missing')

    def test_weekday_conflict_cancellation_and_deadline_stay_in_review(self):
        for html in [ANNOUNCEMENT.replace('Friday,', 'Tuesday,'), ANNOUNCEMENT.replace('Happenings', 'Cancelled event'), ANNOUNCEMENT.replace('Friday, November', 'Register by November')]:
            events, candidates = visible_events(html, CLUB['website'], CLUB, 'newsletter_issue')
            self.assertEqual(events, [])
            self.assertTrue(candidates)

    def test_research_article_and_service_hours_are_not_events(self):
        html = '<h1>Research news</h1><p>On November 20, 2026 at 8:30 a.m., researchers released their paper.</p><p>Office hours are 9 a.m.–5 p.m.</p>'
        self.assertEqual(visible_events(html, CLUB['website'], CLUB, 'news_page')[0], [])

    def test_time_can_be_in_next_paragraph_but_not_next_dated_event(self):
        html = '<h1>Resume workshop</h1><p>November 25, 2026</p><p>Time: 6–7 p.m.</p><p>Location: Student Center</p>'
        events, _ = visible_events(html, CLUB['website'], CLUB)
        self.assertEqual(events[0]['start_datetime'], '2026-11-25T18:00:00-08:00')
        html = '<h1>First workshop</h1><p>November 25, 2026</p><h2>Second workshop</h2><p>November 26, 2026 at 6 p.m.</p>'
        events, candidates = visible_events(html, CLUB['website'], CLUB)
        self.assertEqual(len(events), 1)
        self.assertTrue(any(c['reason'] == 'event_title_or_clock_missing' for c in candidates))

    def test_block_boundaries_and_links_are_preserved(self):
        blocks = html_blocks(ANNOUNCEMENT, CLUB['website'])
        self.assertFalse(any('Ignore' in b['text'] for b in blocks))
        self.assertTrue(any(b['tag']=='h3' for b in blocks))
        self.assertTrue(any(b['links'] for b in blocks))

    def test_split_location_label_retains_the_following_room(self):
        html = '<h1>Physics lecture</h1><p>Monday, October 12, 2026</p><p>Time:</p><p>4:00 pm</p><p>Location:</p><p>FRH 2111</p>'
        events, _ = visible_events(html,CLUB['website'],CLUB)
        self.assertEqual(events[0]['location'],'FRH 2111')

    def test_calendar_cards_use_explicit_calendar_year_not_publication_year(self):
        html='<h1>Events</h1><p>November 2026</p><div>Nov 25</div><p>Up next · Wednesday</p><h2>Game Night</h2><p>6:00 PM–7:00 PM</p><div>Dec 2</div><p>Cyber@UCI Showcase</p><p>Wed 6:00 PM–7:00 PM</p>'
        events,candidates=visible_events(html,CLUB['website'],CLUB,'calendar_page')
        self.assertEqual(candidates,[])
        self.assertEqual([e['title'] for e in events],['Game Night','Cyber@UCI Showcase'])
        self.assertEqual([e['start_datetime'] for e in events],['2026-11-25T18:00:00-08:00','2026-12-02T18:00:00-08:00'])
        self.assertIn('calendar_year_block_id',events[0]['raw_data'])
        self.assertEqual(visible_events(html,CLUB['website'],CLUB,'newsletter_issue')[0],[])

    def test_expanded_keywords_find_news_and_resources_without_external_footer_links(self):
        html = '<a href="/news">News</a><a href="/programs">Programs</a><a href="/announcements">Updates</a><a href="/events">Events</a><a href="https://vendor.example/news">Vendor News</a>'
        sources = published_sources(html, CLUB['website'])
        self.assertEqual({s['kind'] for s in sources}, {'news_page','resource_page','event_page'})
        self.assertFalse(any('vendor' in s['url'] for s in sources))


class CorpusTests(unittest.TestCase):
    def test_saved_cache_replays_without_network(self):
        class Client:
            def fetch(self, url):
                return {'url':url,'requested_url':url,'text':ANNOUNCEMENT,'content_type':'text/html','status':'ok'}
        with tempfile.TemporaryDirectory() as tmp:
            client = SnapshotClient(Client(), tmp)
            original = client.fetch(CLUB['website'])
            replay = SnapshotClient(None, tmp, replay=True)
            self.assertEqual(replay.fetch(CLUB['website'])['text'], original['text'])
            self.assertEqual(replay.fetch('https://missing.example/')['status'], 'cache_miss')

    def test_binary_attachments_do_not_become_unreadable_text(self):
        page = SnapshotClient.text_only({'content_type':'application/pdf','text':'%PDF binary data'})
        self.assertEqual(page['text'],'')
        self.assertTrue(page['binary_content_not_stored'])

    def test_a_long_robots_delay_only_affects_its_own_host(self):
        client = PublicClient(delay=2)
        with patch.object(client,'_request',return_value=('User-agent: *\nCrawl-delay: 10\nAllow: /','text/plain')):
            self.assertTrue(client.allowed('https://slow.example/event'))
        headers=Message()
        headers['Content-Type']='text/html; charset=utf-8'
        response=MagicMock()
        response.headers=headers
        response.read1.side_effect=[b'<p>Text</p>', b'', b'<p>Text</p>', b'']
        client.opener=MagicMock()
        client.opener.open.return_value.__enter__.return_value=response
        client.last={'slow.example':100,'normal.example':100}
        with patch.object(client,'_validate'),patch('club_sources.time.monotonic',return_value=100),patch('club_sources.time.sleep') as sleep:
            client._request('https://slow.example/event')
            client._request('https://normal.example/event')
            self.assertEqual([call.args[0] for call in sleep.call_args_list],[10,2])

    def test_explicit_jsonld_organizer_is_not_replaced_with_discovery_club(self):
        event={'@type':'Event','name':'Partner seminar','startDate':'2026-11-25T18:00:00-08:00','organizer':{'name':'Physics Department','url':'https://physics.example/'}}
        extracted,_=structured_events('<script type="application/ld+json">'+json.dumps(event)+'</script>','https://partner.example/event',CLUB)
        self.assertEqual(extracted[0]['organizer_name'],'Physics Department')
        self.assertIsNone(extracted[0]['organizer_id'])

    def test_collector_saves_larger_corpus_and_follows_separate_event_budget(self):
        issue = 'https://club.example/newsletter/nov'
        detail = 'https://club.example/events/summit'
        class Client:
            def __init__(self): self.urls=[]
            def fetch(self, url):
                self.urls.append(url)
                return {'url':url,'requested_url':url,'text':ANNOUNCEMENT,'content_type':'text/html','status':'ok'}
        client = Client()
        club = {**CLUB, 'public_sources':[{'url':issue,'kind':'newsletter_issue'}]}
        with tempfile.TemporaryDirectory() as tmp:
            events, _, _ = collect_public(client, [club], tmp, Path(tmp)/'sources.json', date(2026,6,1), date(2027,6,1), pages_per_club=1, event_pages_per_club=1)
            self.assertIn(detail, client.urls)
            dataset = json.loads((Path(tmp)/'crawl_dataset.json').read_text())
            self.assertEqual(len(dataset['pages']), 2)
            self.assertTrue(dataset['pages'][0]['blocks'])
            self.assertTrue(events)

    def test_external_event_pages_keep_discovery_source_separate_from_unknown_host(self):
        external='https://partner.example/event'
        class Client:
            def fetch(self,url):
                html=ANNOUNCEMENT if url==external else '<a href="'+external+'">Register for seminar</a>'
                return {'url':url,'status':'ok','text':html,'content_type':'text/html'}
        club={**CLUB,'public_sources':[{'url':external,'kind':'event_detail','found_on':CLUB['website']}]}
        with tempfile.TemporaryDirectory() as tmp:
            events,_,_=collect_public(Client(),[club],tmp,Path(tmp)/'sources.json',date(2026,6,1),date(2027,6,1),pages_per_club=1,event_pages_per_club=1)
            self.assertIsNone(events[0]['organizer_name'])
            self.assertEqual(events[0]['raw_data']['discovered_via_source']['id'],CLUB['id'])


if __name__ == '__main__':
    unittest.main()
