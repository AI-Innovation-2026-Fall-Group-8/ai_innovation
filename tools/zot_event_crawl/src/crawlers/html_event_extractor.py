"""Extract explicitly dated event announcements from visible HTML, with evidence.

No publication date becomes an event date. Missing years, relative dates,
cancelled announcements and conflicting weekdays remain review candidates.
"""
import calendar
from datetime import datetime, timedelta
import json
import re
from zoneinfo import ZoneInfo

from club_sources import Document, Node, clean_url, digest
from club_event_crawler import structured_events

SKIP = {'head', 'script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header'}
BLOCK = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li', 'dt', 'dd', 'blockquote', 'time'}
MONTHS = {name.lower(): n for n in range(1, 13) for name in (calendar.month_name[n], calendar.month_abbr[n])}
MONTHS['sept'] = 9
MONTH = r'(?:' + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')\.?'
DATE = re.compile(r'\b(?P<month>' + MONTH + r')\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:\s*,\s*|\s+)(?P<year>20\d{2})\b', re.I)
DAY_WITHOUT_YEAR = re.compile(r'\b' + MONTH + r'\s+\d{1,2}\b', re.I)
SHORT_NUMERIC_DATE = re.compile(r'(?<![\d/])(1[0-2]|0?[1-9])/(3[01]|[12]\d|0?[1-9])(?![\d/])')
CLOCK = r'(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap]\s*\.?\s*m\.?)?'
RANGE = re.compile(r'(?<![\d:])' + CLOCK + r'\s*(?:[–—−-]|\bto\b)\s*' + CLOCK + r'(?!\d)', re.I)
SINGLE = re.compile(r'(?<![\d:])(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap]\s*\.?\s*m\.?)\b\.?', re.I)
GENERIC = re.compile(r'^(?:happenings|upcoming(?: events)?|events?|calendar|news|newsletter|on the radar|register(?: today)?|rsvp|read more|when|where|time|location|date|details|share|contact us|home|menu)\s*[:!]?$', re.I)
EVENT_WORD = re.compile(r'\bevents?|workshop|seminar|summit|meeting|panel|lecture|conference|webinar|fair|concert|social|happenings\b', re.I)
CTA = re.compile(r'\brsvp\b|register|registration|tickets?|sign.?up', re.I)


def html_blocks(html, url, limit=2500):
    blocks = []
    def visit(node):
        if node.tag in SKIP or node.attrs.get('aria-hidden') == 'true' or 'hidden' in node.attrs:
            return
        text = node.text().replace('\u00ad', '').strip()
        nested = any(n is not node and n.tag in BLOCK for n in node.walk())
        leaf_container = node.tag in ('div', 'td', 'section', 'article') and not nested and not any(isinstance(c, Node) and c.tag in ('div', 'td', 'section', 'article') for c in node.children)
        if text and (node.tag in BLOCK and not nested or leaf_container):
            links = [{'url': clean_url(a.attrs.get('href'), url), 'label': a.text() or a.attrs.get('aria-label', '')}
                     for a in node.walk('a') if clean_url(a.attrs.get('href'), url)]
            times = [t.attrs['datetime'] for t in node.walk('time') if t.attrs.get('datetime')]
            blocks.append({'id': digest(url + '|' + str(len(blocks)) + '|' + text), 'tag': node.tag,
                           'text': text, 'links': links, 'datetimes': times})
            return
        for child in node.children:
            if isinstance(child, Node) and len(blocks) < limit:
                visit(child)
    visit(Document(html).root)
    return blocks


def _hours(hour, minute, meridiem):
    h = int(hour) % 12 + (12 if meridiem.lower().startswith('p') else 0)
    return h, int(minute or 0)


def clock_range(text):
    for match in RANGE.finditer(text):
        h1, m1, a1, h2, m2, a2 = match.groups()
        if not a1 and not a2:
            continue
        if not a2:
            a2 = a1
        if not a1:
            a1 = a2
            start, end = _hours(h1, m1, a1), _hours(h2, m2, a2)
            if start > end:
                a1 = 'am' if a2.lower().startswith('p') else 'pm'
        return _hours(h1, m1, a1), _hours(h2, m2, a2), match.group()
    match = SINGLE.search(text)
    if match:
        return _hours(*match.groups()), None, match.group()
    return None, None, ''


def _title(blocks, index, kind):
    if kind == 'calendar_page':
        for block in blocks[index+1:index+4]:
            text = block['text']
            if DATE.search(text) or clock_range(text)[0]:
                break
            if 5 <= len(text) <= 180 and not GENERIC.fullmatch(text) and not re.search(r'up next|this week|next week|^\W*(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\W*$', text, re.I):
                return text, block['id']
    # Prefer a nearby heading or concise title immediately before the date.
    for block in reversed(blocks[max(0, index - 5):index]):
        text = block['text']
        if 5 <= len(text) <= 180 and not GENERIC.fullmatch(text) and not DATE.search(text) and not DAY_WITHOUT_YEAR.search(text) and not clock_range(text)[0]:
            if block['tag'].startswith('h') or EVENT_WORD.search(text):
                return text, block['id']
    if kind == 'event_page':
        for block in blocks:
            if block['tag'] == 'h1' and 5 <= len(block['text']) <= 180 and not GENERIC.fullmatch(block['text']):
                return block['text'], block['id']
    return '', None


def visible_events(html, page_url, club, kind='event_page', blocks=None):
    blocks = html_blocks(html, page_url) if blocks is None else blocks
    # A calendar's explicit month/year header can date adjacent short cards.
    # This is separate from newsletter publication dates and is retained as
    # evidence. Only the displayed month or its immediately following month is
    # resolved; other missing years remain review candidates.
    blocks = [dict(b) for b in blocks]
    year_context = None
    if kind == 'calendar_page':
        for block in blocks:
            heading = re.fullmatch(r'(' + MONTH + r')\s+(20\d{2})', block['text'], re.I)
            if heading:
                year_context = (MONTHS[heading[1].lower().rstrip('.')], int(heading[2]), block['id'])
            short_date = re.fullmatch(r'(' + MONTH + r')\s+(\d{1,2})', block['text'], re.I)
            if short_date and year_context:
                month = MONTHS[short_date[1].lower().rstrip('.')]
                if (month - year_context[0]) % 12 in (0, 1):
                    year = year_context[1] + (1 if month == 1 and year_context[0] == 12 else 0)
                    block['original_date_text'] = block['text']
                    block['text'] += ', ' + str(year)
                    block['calendar_year_block_id'] = year_context[2]
    events, candidates, seen = [], [], set()
    for index, block in enumerate(blocks):
        text = block['text']
        dates = list(DATE.finditer(text))
        if not dates:
            # Save promising undated announcements rather than using article dates.
            if (DAY_WITHOUT_YEAR.search(text) or SHORT_NUMERIC_DATE.search(text)) and clock_range(text)[0]:
                candidates.append({'club_id': club['id'], 'source_url': page_url, 'status': 'needs_review',
                                   'reason': 'event_year_missing', 'extraction': 'visible_html',
                                   'block_ids': [block['id']], 'excerpt': text[:1200]})
            continue
        context_blocks = blocks[max(0, index - 5):min(len(blocks), index + 7)]
        context = '\n'.join(b['text'] for b in context_blocks)
        links = [a for b in context_blocks for a in b['links']]
        title, title_id = _title(blocks, index, kind)
        start_clock, end_clock, time_text = clock_range(text)
        if not start_clock:
            # Dates and clocks may occupy adjacent paragraphs, but never borrow
            # another explicitly dated paragraph's time.
            for next_block in blocks[index + 1:index + 5]:
                if DATE.search(next_block['text']) or next_block['tag'].startswith('h') and not (kind == 'calendar_page' and next_block['id'] == title_id):
                    break
                start_clock, end_clock, time_text = clock_range(next_block['text'])
                if start_clock:
                    break
        cta_links = [a for a in links if CTA.search(a['label']) and not re.search(r'unsubscribe|preferences', a['url'], re.I)]
        if kind not in ('event_page', 'calendar_page') and not (title and cta_links and EVENT_WORD.search(context)):
            continue
        evidence = {'club_id': club['id'], 'source_url': page_url, 'extraction': 'visible_html',
                    'block_ids': [b['id'] for b in context_blocks], 'excerpt': context[:2200]}
        reason = None
        if len(dates) != 1:
            reason = 'multiple_event_dates_in_block'
        elif not title or not start_clock:
            reason = 'event_title_or_clock_missing'
        elif re.search(r'cancelled|canceled|postponed', context, re.I):
            reason = 'cancelled_or_postponed_announcement'
        elif re.search(r'(?:deadline|register by|apply by|published|posted on)', text, re.I):
            reason = 'date_may_be_deadline_or_publication'
        elif re.search(r'\b(?:EST|EDT|CST|CDT|MST|MDT|GMT|UTC)\b', text):
            reason = 'non_pacific_clock_requires_review'
        if reason:
            candidates.append({**evidence, 'status': 'needs_review', 'reason': reason})
            continue
        match = dates[0]
        try:
            day = datetime(int(match['year']), MONTHS[match['month'].lower().rstrip('.')], int(match['day']), tzinfo=ZoneInfo('America/Los_Angeles'))
            before = text[max(0, match.start() - 14):match.start()]
            weekday = re.search(r'\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*,?\s*$', before, re.I)
            if weekday and weekday[1].casefold() != day.strftime('%A').casefold():
                raise ValueError('weekday_conflicts_with_date')
            if block.get('calendar_year_block_id'):
                adjacent = ' '.join(b['text'] for b in blocks[index+1:index+4])
                shown_day = re.search(r'\b(Mon(?:day)?|Tue(?:sday)?|Wed(?:nesday)?|Thu(?:rsday)?|Fri(?:day)?|Sat(?:urday)?|Sun(?:day)?)\b', adjacent, re.I)
                if shown_day and shown_day[1][:3].casefold() != day.strftime('%a').casefold():
                    raise ValueError('weekday_conflicts_with_date')
            start = day.replace(hour=start_clock[0], minute=start_clock[1])
            end = day.replace(hour=end_clock[0], minute=end_clock[1]) if end_clock else None
            if end and end <= start:
                end += timedelta(days=1)
            if end and end - start > timedelta(hours=12):
                raise ValueError('clock_range_is_ambiguous')
        except (ValueError, KeyError) as error:
            candidates.append({**evidence, 'status': 'needs_review', 'reason': str(error)})
            continue
        registration = next((a['url'] for a in cta_links if a['url'].startswith(('https://', 'http://'))), page_url)
        key = (title.casefold(), start.isoformat(), registration)
        if key in seen:
            continue
        seen.add(key)
        location = ''
        for offset, b in enumerate(blocks[index:index + 7]):
            if b is not block and DATE.search(b['text']):
                break
            line = b['text']
            if re.match(r'^(?:location|where|venue)\s*:', line, re.I):
                location = re.sub(r'^(?:location|where|venue)\s*:\s*', '', line, flags=re.I)
                if not location and index + offset + 1 < len(blocks):
                    following = blocks[index + offset + 1]['text']
                    if len(following) < 220 and not DATE.search(following):
                        location = following
                break
            if b is not block and re.search(r'\b(?:Hall|Center|Room|Auditorium|Church|Building|Zoom|Virtual|Online)\b', line, re.I) and len(line) < 220:
                location = line
                break
        data = {'@type': 'Event', 'name': title, 'startDate': start.isoformat(),
                'description': context, 'url': registration, 'location': location}
        if end:
            data['endDate'] = end.isoformat()
        extracted, _ = structured_events('<script type="application/ld+json">' + json.dumps(data) + '</script>', page_url, club)
        for event in extracted:
            event['source'] = 'club_newsletter' if kind.startswith('newsletter') else 'club_website'
            event['organizer_type'] = club.get('organizer_type', 'club')
            event['raw_data'] = {**evidence, 'title_block_id': title_id, 'date_text': match.group(),
                                 'time_text': time_text, 'timezone_assumption': 'America/Los_Angeles',
                                 'extraction': 'visible_html', 'confidence': 'explicit_year_date_clock'}
            if block.get('calendar_year_block_id'):
                event['raw_data'].update(confidence='explicit_calendar_month_year_context',
                                         calendar_year_block_id=block['calendar_year_block_id'],
                                         date_text=block['original_date_text'])
            event['location_type'] = 'virtual' if re.search(r'virtual|zoom|online', location, re.I) else 'physical' if location else 'tbd'
            events.append(event)
    return events, candidates


def reconcile_visible_schedules(events, pages):
    """Hold near-identical announcements whose adjacent dates disagree.

    A short date on another page is evidence of a possible conflict, never
    authority to supply a missing year. Repeated event names alone do not match:
    the start clock must agree and the dates must be at most one day apart.
    """
    kept, review = [], []
    for event in events:
        raw = event.get('raw_data', {})
        conflict = None
        if raw.get('extraction') == 'visible_html':
            start = datetime.fromisoformat(event['start_datetime'])
            title = event['title'].strip().casefold()
            for page in pages:
                if page.get('url') == raw.get('source_url') or page.get('status') != 'ok':
                    continue
                blocks = page.get('blocks', [])
                for i, block in enumerate(blocks):
                    match = SHORT_NUMERIC_DATE.search(block['text'])
                    clock, _, _ = clock_range(block['text'])
                    nearby = blocks[max(0, i-2):i+3]
                    if not match or clock != (start.hour, start.minute) or not any(b['text'].strip().casefold() == title for b in nearby):
                        continue
                    try:
                        other = start.replace(month=int(match[1]), day=int(match[2]))
                    except ValueError:
                        continue
                    if 0 < abs((other.date() - start.date()).days) <= 1:
                        conflict = {'club_id': raw.get('club_id'), 'source_url': raw.get('source_url'),
                                    'event_id': event['id'], 'title': event['title'], 'status': 'needs_review',
                                    'reason': 'possible_schedule_conflict_between_pages',
                                    'proposed_start': event['start_datetime'], 'other_source_url': page['url'],
                                    'other_date_text': match.group(), 'other_date_has_year': False,
                                    'block_ids': [b['id'] for b in nearby],
                                    'excerpt': '\n'.join(b['text'] for b in nearby),
                                    'event_evidence': raw}
                        break
                if conflict:
                    break
        if conflict:
            review.append(conflict)
        else:
            kept.append(event)
    return kept, review
