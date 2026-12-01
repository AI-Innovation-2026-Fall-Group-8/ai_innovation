import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/crawlers'))
from organization_event_crawler import collect_site, deduplicated
from organization_event_parser import PACIFIC, explicit_schedule, extract_page


HOME = 'https://zotspot.uci.edu/garden/'
EVENTS = HOME + 'events/'
CLUB = {'id': '123', 'name': 'Garden Club', 'website': HOME, 'organizer_type': 'club'}
LOW = datetime(2026, 11, 30, 19, tzinfo=PACIFIC)
HIGH = datetime(2027, 5, 29, 19, tzinfo=PACIFIC)


def page(url, html):
    return {'requested_url': url, 'url': url, 'status': 'ok', 'text': html, 'content_type': 'text/html'}


class OrganizationSiteTests(unittest.TestCase):
    def test_zotspot_cards_and_group_tab_preserve_occurrences(self):
        def card(id_, title, day, start):
            return (f'<a href="/garden/rsvp?event_uid={id_}" '
                    f'aria-label="{title}, Wednesday, {day} December 2026 from {start} to 7:00pm">{title}</a>')

        first = card('a', 'Garden Shift', '02', '5:00pm')
        next_event = card('b', 'Garden Shift', '09', '4:00pm')
        cancelled = card('c', 'Cancelled: Garden Shift', '02', '4:00pm')
        pages = {
            HOME: first + '<a href="/garden/events/" aria-label="Events 2 upcoming events">Events</a>'
                  '<a href="/other/events/" aria-label="Events 5 upcoming events">Events</a>',
            EVENTS: first + next_event + cancelled,
        }

        class Client:
            def fetch(self, url):
                return page(url, pages[url])

        report, found = collect_site(Client(), CLUB, LOW, HIGH, 6)
        result = list(deduplicated(found))
        self.assertEqual([attempt['url'] for attempt in report['pages']], [HOME, EVENTS])
        self.assertEqual([event['start_datetime'] for event in result],
                         ['2026-12-02T17:00:00-08:00', '2026-12-09T16:00:00-08:00'])
        self.assertEqual([event['organizer_id'] for event in result], ['123', '123'])

    def test_drupal_calendar_markup_uses_fields_on_the_event_page(self):
        html = '''<div class="atc_event"><var class="atc_title">Exhibition</var>
          <var class="atc_date_start">2026-12-01 18:00:00</var>
          <var class="atc_date_end">2026-12-04 13:30:00</var>
          <var class="atc_privacy">public</var></div><div class="post-location">Gallery</div>'''
        url = 'https://www.humanities.uci.edu/events/exhibition'
        events, _, _ = extract_page(page(url, html), CLUB, LOW, HIGH)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['end_datetime'], '2026-12-04T13:30:00-08:00')
        self.assertEqual(events[0]['location'], 'Gallery')
        self.assertEqual(extract_page(page(url, html.replace('>public<', '>private<')), CLUB, LOW, HIGH)[0], [])

    def test_venue_schedule_requires_a_complete_date_and_time(self):
        self.assertEqual(explicit_schedule('Feb. 27, 2027 | 3 to 6 p.m.'),
                         ('2027-02-27T15:00:00', '2027-02-27T18:00:00'))
        for value in ('Feb. 27 | 3 p.m.', 'Dec, 3, 4 & 5, 2026', 'Dec. 5, 2026 | 9'):
            self.assertIsNone(explicit_schedule(value))


if __name__ == '__main__':
    unittest.main()
