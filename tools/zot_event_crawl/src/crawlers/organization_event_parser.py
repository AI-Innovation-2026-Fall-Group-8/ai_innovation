"""Adapters for public calendar feeds and explicitly dated event markup."""
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo

from club_event_crawler import structured_events
from club_sources import Document, clean_url, digest, now
from html_event_extractor import visible_events
from organization_site_fetch import ZOTSPOT, hostname, social_platform
from public_feed_parser import DEFAULT_ZONE, calendar_events
from public_sources import public_url, published_sources


PACIFIC = ZoneInfo(DEFAULT_ZONE)
EVENT_PATH = re.compile(r'(?<![a-z])(?:events?|calendar|seminars?|workshops?|colloqui[au]m?|conferences?|lectures?|rsvp)(?![a-z])', re.I)
EXCLUDE = re.compile(r'(?:^|[/_ -])(?:archive|past|login|register|privacy|subscribe|donate|search|signup|sign-in)(?:$|[/_ ?-])', re.I)
STATUS = re.compile(r'^(?:\[?cancel(?:led|ed)\]?|\[?postponed\]?)(?:\s|:|$)', re.I)
SHARED = {ZOTSPOT, 'campusgroups.uci.edu', 'sites.uci.edu', 'sites.google.com'}
DETAIL_CLASSES = {'tribe-events-calendar-list__event', 'tribe-events-calendar-day__event',
                  'tribe-events-single', 'event-card', 'event-item', 'localist-event'}
ZOTSPOT_DATE = re.compile(r'\b\d{1,2} [A-Z][a-z]+ 20\d{2}\b')
CLOCK = re.compile(r'\b\d{1,2}(?::\d{2})?\s*[ap]m\b', re.I)
MONTH_DATE = r'(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
DATED_TIME = re.compile(MONTH_DATE + r'\.? (\d{1,2}),? (20\d{2})\s*[|·]\s*(.+)$', re.I)


def nodes_with_class(node, class_name):
    return (child for child in node.walk() if class_name in child.attrs.get('class', '').split())


def by_class(node, class_name):
    return next(nodes_with_class(node, class_name), None)


def class_text(node, class_name):
    field = by_class(node, class_name)
    return field.text() if field else ''


def normalized_host(url):
    host = hostname(url)
    return host[4:] if host.startswith('www.') else host


def same_site(target, current, home):
    host = normalized_host(target)
    if host != normalized_host(current):
        return False
    if host not in SHARED and not host.endswith(('.wixsite.com', '.wixstudio.com')):
        return True
    base = home if host == normalized_host(home) else current
    sections = urlsplit(base).path.strip('/').lower().split('/')
    depth = 2 if host == 'sites.google.com' else 1
    prefix = '/' + '/'.join(sections[:depth]).strip('/')
    path = urlsplit(target).path.lower()
    return prefix == '/' or path == prefix or path.startswith(prefix + '/')


def event_targets(html, doc, page_url, home):
    choices = {}
    for source in published_sources(html, page_url):
        if source['kind'] == 'calendar_feed':
            choices[source['url']] = 0
    for anchor in doc.root.walk('a'):
        url = public_url(anchor.attrs.get('href'), page_url)
        if not url or url == page_url or social_platform(url) or not same_site(url, page_url, home):
            continue
        path = urlsplit(url).path
        label = anchor.text()
        if not EVENT_PATH.search(path + ' ' + label) or EXCLUDE.search(path + ' ' + label):
            continue
        if path.lower().endswith(('.pdf', '.jpg', '.png', '.xml')) or '[' in path or ']' in path:
            continue
        if hostname(page_url) == ZOTSPOT:
            if path.lower().endswith('/rsvp') and zotspot_schedule(anchor):
                continue  # The organization card already publishes this occurrence.
            if (path.lower().rstrip('/').split('/')[-1] == 'events'
                    and not re.search(r'\b[1-9]\d* upcoming events?\b', anchor.attrs.get('aria-label', ''), re.I)):
                continue  # ZotSpot exposes an upcoming count on populated group event tabs.
        if path.rstrip('/') == urlsplit(page_url).path.rstrip('/'):
            pager = parse_qs(urlsplit(url).query)
            if set(pager) != {'page'}:
                continue
            priority = 4
        else:
            segments = path.strip('/').split('/')
            priority = 2 if EVENT_PATH.search(segments[-1]) and len(segments[-1]) < 17 else 3
            if url in choices:
                continue
        choices[url] = priority
    return sorted(choices, key=choices.get)[:30]


def parse_datetime(value, zone):
    date = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    return date if date.tzinfo is not None else date.replace(tzinfo=ZoneInfo(zone))


def zotspot_schedule(anchor):
    label = anchor.attrs.get('aria-label', '')
    schedule = re.search(r', (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), (?=\d)', label)
    if not schedule:
        return None
    label = label[schedule.end():]
    dates = list(ZOTSPOT_DATE.finditer(label))
    if len(dates) not in (1, 2):
        return None
    days = []
    for match in dates:
        try:
            days.append(datetime.strptime(match[0], '%d %B %Y'))
        except ValueError:
            return None
    def times_in(segment):
        times = [re.sub(r'\s+', '', match[0].upper()) for match in CLOCK.finditer(segment)]
        return [datetime.strptime(value, '%I:%M%p' if ':' in value else '%I%p').time() for value in times]

    try:
        if len(days) == 2:
            first = times_in(label[dates[0].end():dates[1].start()])
            last = times_in(label[dates[1].end():])
        else:
            times = times_in(label[dates[0].end():])
            first, last = times[:1], times[1:2]
    except ValueError:
        return None
    if not first:
        return None  # A missing time is not an all-day designation.
    start = datetime.combine(days[0], first[0])
    end = datetime.combine(days[-1], last[0]) if last else None
    if end and end < start and len(days) == 1:
        end += timedelta(days=1)
    return start.isoformat(), end.isoformat() if end else ''


def zotspot_markup(doc, page_url, club):
    for anchor in doc.root.walk('a'):
        url = public_url(anchor.attrs.get('href'), page_url)
        if not url or not same_site(url, page_url, club['website']):
            continue
        if not urlsplit(url).path.lower().endswith('/rsvp') or not parse_qs(urlsplit(url).query).get('event_uid'):
            continue
        schedule = zotspot_schedule(anchor)
        if schedule:
            yield make_event(club, url, anchor.text(), *schedule, DEFAULT_ZONE, 'ZotSpot organization card')


def explicit_schedule(text):
    match = DATED_TIME.search(text)
    if not match:
        return None
    month, day, year, time_range = match.groups()
    time_range = re.sub(r'\b([ap])\s*\.?m\.?', r'\1m', time_range, flags=re.I)
    times = re.fullmatch(r'(\d{1,2}(?::\d{2})?)\s*([ap]m)?(?:\s*(?:-|–|—|to)\s*'
                         r'(\d{1,2}(?::\d{2})?)\s*([ap]m))?', time_range.strip(), re.I)
    if not times or not (times[2] or times[4]):
        return None
    try:
        date = datetime.strptime(f'{day} {month[:3]} {year}', '%d %b %Y')
        def timestamp(clock, meridiem):
            clock_format = '%I:%M%p' if ':' in clock else '%I%p'
            return datetime.combine(date, datetime.strptime(clock + meridiem.upper(), clock_format).time())

        start = timestamp(times[1], times[2] or times[4])
        end = timestamp(times[3], times[4]) if times[3] else None
    except ValueError:
        return None
    if end and end < start:
        return None
    return start.isoformat(), end.isoformat() if end else ''


def alumni_markup(doc, page_url, club):
    article = next((node for node in doc.root.walk() if node.attrs.get('data-elementor-post-type') == 'events'), None)
    if not article:
        return
    title = class_text(article, 'elementor-heading-title')
    fields = {}
    for item in nodes_with_class(article, 'elementor-icon-list-item'):
        icons = {icon for node in item.walk('i') for icon in node.attrs.get('class', '').split()}
        for icon, field in (('fa-calendar-alt', 'schedule'), ('fa-map-marker-alt', 'location')):
            if icon in icons and field not in fields:
                fields[field] = class_text(item, 'elementor-icon-list-text')
    schedule = explicit_schedule(fields.get('schedule', ''))
    if schedule:
        yield make_event(club, page_url, title, *schedule, DEFAULT_ZONE, 'UCI Alumni event HTML',
                         fields.get('location', ''), class_text(article, 'elementor-widget-text-editor'))


def calendar_markup(doc, page_url, club):
    for card in nodes_with_class(doc.root, 'atc_event'):
        title = class_text(card, 'atc_title')
        start = class_text(card, 'atc_date_start')
        end = class_text(card, 'atc_date_end')
        privacy = class_text(card, 'atc_privacy').lower()
        zone = class_text(card, 'atc_timezone') or DEFAULT_ZONE
        if privacy and privacy != 'public':
            continue
        on_page = doc.root
        location = class_text(card, 'atc_location') or class_text(on_page, 'post-location')
        category = by_class(on_page, 'field--name-field-event-category')
        category_items = [item.text() for item in nodes_with_class(category, 'field__item')] if category else []
        publisher = club
        if normalized_host(page_url) == 'humanities.uci.edu':
            publisher = {'id': '36406', 'name': 'School of Humanities', 'organizer_type': 'department',
                         'website': 'https://www.humanities.uci.edu/'}
        yield make_event(publisher, page_url, title, start, end, zone, 'add-to-calendar markup', location,
                         class_text(card, 'atc_description') or class_text(on_page, 'field--name-body'),
                         category_items)


def property_node(card, name):
    return next((node for node in card.walk() if name in node.attrs.get('itemprop', '').split()), None)


def node_value(node):
    return next((node.attrs[key] for key in ('content', 'datetime', 'href') if node.attrs.get(key)), node.text()) if node else ''


def semantic_markup(doc, page_url, club):
    for card in doc.root.walk():
        microdata = any(item.rsplit('/', 1)[-1].endswith('Event') for item in card.attrs.get('itemtype', '').split())
        classes = set(card.attrs.get('class', '').split())
        if not microdata and not classes.intersection(DETAIL_CLASSES):
            continue
        event_status = node_value(property_node(card, 'eventStatus')).lower()
        if any(status in event_status for status in ('cancel', 'postpon')):
            continue
        heading = property_node(card, 'name') or next((n for n in card.walk() if n.tag in ('h1', 'h2', 'h3', 'h4')), None)
        title = node_value(heading)
        start = node_value(property_node(card, 'startDate'))
        end = node_value(property_node(card, 'endDate'))
        if not start:
            start = next((node.attrs['datetime'] for node in card.walk('time') if node.attrs.get('datetime')), '')
        link = node_value(property_node(card, 'url'))
        if not link and heading:
            link = next((node.attrs['href'] for node in heading.walk('a') if node.attrs.get('href')), '')
        url = public_url(link, page_url) or page_url
        if url == page_url and not microdata and 'tribe-events-single' not in classes:
            continue
        yield make_event(club, url, title, start, end, DEFAULT_ZONE, 'event HTML',
                         node_value(property_node(card, 'location')), node_value(property_node(card, 'description')))


def make_event(club, url, title, start, end, zone, method, location='', description='', categories=()):
    if not title or not start or STATUS.search(title):
        return None
    try:
        beginning = parse_datetime(start, zone)
        ending = parse_datetime(end, zone) if end else None
    except (KeyError, ValueError):
        return None
    all_day = len(start.strip()) == 10
    if all_day:
        ending = (ending or beginning).replace(hour=23, minute=59, second=59)
    if ending and ending < beginning:
        return None
    timestamp = now()
    return {'id': digest(club['id'] + '|' + url + '|' + beginning.isoformat()), 'source': 'club_website',
            'source_url': url, 'rsvp_url': url, 'title': title, 'description': description[:2500],
            'start_datetime': beginning.isoformat(), 'end_datetime': ending.isoformat() if ending else None,
            'timezone': zone, 'all_day': all_day, 'location': location,
            'location_type': 'physical' if location else 'tbd', 'organizer_id': club['id'],
            'organizer_name': club['name'], 'organizer_type': club['organizer_type'], 'organizer_url': club['website'],
            'categories': list(categories), 'tags': [], 'first_seen': timestamp, 'last_updated': timestamp,
            'raw_data': {'extraction': method, 'collected_from': url}}


def extract_page(page, club, low, high):
    text, url = page['text'], page['url']
    if 'BEGIN:VCALENDAR' in text[:200].upper():
        # Expand across calendar-zone boundaries, then use the exact publication window.
        parsed, review = calendar_events(text, url, club, low.date() - timedelta(days=1),
                                         high.date() + timedelta(days=1))
        return parsed, [], review
    if 'html' not in page['content_type']:
        return [], [], []
    doc = Document(text)
    structured, review = structured_events(text, url, club)
    for event in structured:
        if event.get('organizer_id') == club['id']:
            event['organizer_type'] = club['organizer_type']
    parsed = (structured + list(calendar_markup(doc, url, club))
              + list(semantic_markup(doc, url, club)))
    if hostname(url) == ZOTSPOT:
        parsed.extend(zotspot_markup(doc, url, club))
    if hostname(url) == 'engage.alumni.uci.edu':
        parsed.extend(alumni_markup(doc, url, club))
    parsed = [event for event in parsed if event]
    sections = urlsplit(url).path.strip('/').lower().split('/')
    if not parsed and hostname(url) != ZOTSPOT and any(part in ('event', 'events', 'event-details') for part in sections[:-1]):
        inferred, candidates = visible_events(text, url, club)
        for event in inferred:
            event['source_url'] = url
        # Publish only a detail page with one unambiguous event schedule.
        if len(inferred) == 1:
            parsed.extend(inferred)
        review.extend(candidates)
    return parsed, event_targets(text, doc, url, club['website']), review


def eligible_event(event, low, high):
    if not event.get('start_datetime') or STATUS.search(event['title']):
        return False
    start = datetime.fromisoformat(event['start_datetime'])
    end = datetime.fromisoformat(event.get('end_datetime') or event['start_datetime'])
    if not (low <= end and start < high):
        return False
    event_url = public_url(event.get('source_url'))
    if not event_url or urlsplit(event_url).scheme != 'https' or social_platform(event_url):
        return False
    categories = [category for category in event.get('categories', []) if category.strip()]
    event['categories'] = categories or ['Club events' if event['organizer_type'] == 'club' else 'Campus events']
    event['description'] = event.get('description', '')[:2500]
    return True
