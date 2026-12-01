#!/usr/bin/env python3
"""Analyze a saved crawl dataset and generate JSON plus a readable HTML report."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src/crawlers'))
sys.path.insert(0, str(ROOT.parents[1]/'scripts'))
from club_sources import now, platform, write_json
from update_public_events import merge_public


def analyze(dataset, as_of):
    report = dataset['report']
    pages, events = dataset['pages'], dataset['events']
    selected = dataset['selected_sources']
    candidates = dataset['review_candidates']
    attempts = [p for r in report['records'] for p in r['pages']]
    readable = [p for p in pages if p.get('status') in ('ok','needs_browser_rendering')
                and 'html' in p.get('content_type','') and len(p.get('text','').strip()) >= 60]
    valid_events, duplicates = merge_public([], events)
    event_origins = {(e['source'],e['id']):str(e.get('raw_data',{}).get('discovered_via_source',{}).get('id',e.get('organizer_id'))) for e in events}
    def moment(value):
        return datetime.fromisoformat(value.replace('Z','+00:00'))
    past = [e for e in valid_events if moment(e.get('end_datetime') or e['start_datetime']) < as_of]
    upcoming = [e for e in valid_events if e not in past]
    newsletter_records = dataset.get('newsletter_records', [])
    contact_links = {}
    for page in readable:
        for block in page.get('blocks', []):
            for link in block.get('links', []):
                kind = platform(link['url'])
                if kind:
                    contact_links.setdefault(kind, set()).add(link['url'])
    sources = []
    for source in selected:
        club_id = str(source['id'])
        record = next((r for r in report['records'] if str(r['club_id']) == club_id), None)
        source_pages = [p for p in readable if str(p['club_id']) == club_id]
        source_events = [e for e in valid_events if event_origins.get((e['source'],e['id']),str(e.get('organizer_id'))) == club_id]
        sources.append({'id': club_id, 'name': source['name'], 'website': source['website'],
                        'organizer_type': source.get('organizer_type','club'),
                        'processed': record is not None, 'attempts': record['pages_attempted'] if record else 0,
                        'readable_pages': len(source_pages), 'text_characters': sum(len(p['text']) for p in source_pages),
                        'eligible_events': len(source_events),
                        'review_candidates': sum(str(c['club_id']) == club_id for c in candidates),
                        'pending_urls': len(record.get('pending_urls',[])) if record else 0,
                        'failures': dict(Counter(p['status'] for p in record['pages'] if p['status'] != 'ok')) if record else {}})
    text = '\n'.join(p['text'] for p in readable)
    flags = []
    for event in valid_events:
        if not event.get('location'):
            flags.append({'id':event['id'],'source':event['source'],'flag':'location_not_provided'})
        if not event.get('end_datetime'):
            flags.append({'id':event['id'],'source':event['source'],'flag':'end_time_not_provided'})
        if not event.get('organizer_name'):
            flags.append({'id':event['id'],'source':event['source'],'flag':'organizer_not_provided_by_linked_page'})
    return {'generated_at': now(), 'as_of': as_of.isoformat(),
            'coverage': {'selected_sources':len(selected), 'processed_sources':report['clubs_processed'],
                         'source_types':dict(Counter(s.get('organizer_type','club') for s in selected)),
                         'fetch_attempts':len(attempts), 'saved_page_records':len(pages),
                         'unique_page_urls':len({p['url'] for p in pages}),
                         'cache_served_page_records':sum(bool(p.get('from_cache')) for p in pages),
                         'readable_html_pages':len(readable),
                         'unique_readable_bodies':len({hashlib.sha256(p['text'].encode()).hexdigest() for p in readable}),
                         'text_characters':len(text), 'approximate_words':len(re.findall(r'\b\w+\b',text)),
                         'text_blocks':sum(len(p.get('blocks',[])) for p in readable),
                         'discovered_link_records':len(dataset['discovered_links']),
                         'unique_discovered_links':len({p['url'] for p in dataset['discovered_links']}),
                         'newsletter_issues':sum(p.get('source_kind') == 'newsletter_issue' for p in newsletter_records),
                         'newsletter_archive_indexes':sum(p.get('source_kind') == 'newsletter_archive' for p in newsletter_records),
                         'event_link_targets':len({a['url'] for p in readable for a in p.get('event_links',[])}),
                         'offline_replay':report.get('offline_replay',False)},
            'fetch_statuses':dict(Counter(p['status'] for p in attempts)),
            'readable_page_kinds':dict(Counter(p.get('source_kind','unknown') for p in readable)),
            'event_summary':{'raw_eligible_records':len(events), 'unique_eligible_events':len(valid_events),
                             'past_events':len(past), 'upcoming_or_ongoing_events':len(upcoming),
                             'extraction_methods':dict(Counter(e.get('raw_data',{}).get('extraction','unknown') for e in events)),
                             'cross_source_duplicates_removed':len(duplicates)},
            'review_summary':dict(Counter(c.get('reason','unknown') for c in candidates)),
            'review_candidate_count':len(candidates), 'quality_flags':flags,
            'published_contact_link_counts':{kind:len(urls) for kind,urls in contact_links.items()},
            'sources':sources, 'upcoming_examples':sorted(upcoming,key=lambda e:moment(e['start_datetime']))[:12],
            'past_examples':sorted(past,key=lambda e:moment(e['start_datetime']),reverse=True)[:12],
            'duplicate_decisions':duplicates,
            'limits':['Coverage is bounded to selected sources, request budgets and the saved date window.',
                      'Robots blocks, login/signup pages and missing years are not successful event collection.',
                      'News, resources and contact links are saved information, not automatically campus events.',
                      'Past/future classification uses the stated Pacific-time reference, not publication dates.']}


def html_report(data):
    def esc(value): return escape(str(value), quote=True)
    def link(url, label):
        return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>' if urlsplit(url or '').scheme in ('https','http') else esc(label)
    def pairs(values):
        return '<table><thead><tr><th>Kind / status</th><th>Count</th></tr></thead><tbody>' + ''.join(f'<tr><td>{esc(k)}</td><td>{v}</td></tr>' for k,v in sorted(values.items(),key=lambda item:-item[1])) + '</tbody></table>'
    coverage, event = data['coverage'], data['event_summary']
    cards = [('Sources processed',coverage['processed_sources']),('Readable pages',coverage['readable_html_pages']),
             ('Text characters',f"{coverage['text_characters']:,}"),('Eligible events',event['unique_eligible_events']),
             ('Upcoming / ongoing',event['upcoming_or_ongoing_events']),('Review candidates',data['review_candidate_count'])]
    source_rows = ''.join('<tr>'+''.join(f'<td>{value}</td>' for value in [link(s['website'],s['name']),esc(s['organizer_type']),s['attempts'],s['readable_pages'],s['eligible_events'],s['review_candidates'],esc(', '.join(f'{k}: {v}' for k,v in s['failures'].items()) or '—'),s['pending_urls']])+'</tr>' for s in data['sources'])
    def event_table(records):
        return '<table><thead><tr><th>Event</th><th>When</th><th>Source organization</th><th>Location</th></tr></thead><tbody>' + ''.join(f'<tr><td>{link(e.get("source_url"),e["title"])}</td><td>{esc(e["start_datetime"])}</td><td>{esc(e.get("organizer_name") or "Not provided")}</td><td>{esc(e.get("location") or "Not provided")}</td></tr>' for e in records) + '</tbody></table>'
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>UCI crawl results</title><style>
body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f4f7fb;color:#152e45}main{max-width:1220px;margin:auto;padding:32px}h1,h2{color:#07385a}a{color:#0757a0}section{background:white;padding:24px;border-radius:12px;margin:24px 0;overflow:auto}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.card{background:#07385a;color:white;padding:20px;border-radius:10px}.card strong{display:block;font-size:30px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:10px;border-bottom:1px solid #dce5ed;text-align:left;vertical-align:top}th{background:#edf4fa}input{padding:12px;width:min(420px,90%);margin-bottom:16px;border:1px solid #9fb5c5;border-radius:6px}.note{color:#4b6477}code{overflow-wrap:anywhere}</style><main>''' + f'<h1>UCI public crawl: what was collected</h1><p>Reference time: {esc(data["as_of"])}. Generated: {esc(data["generated_at"])}.</p><p>This report separates readable information, extracted events, and incomplete work. Source links show where the information came from.</p><div class="cards">' + ''.join(f'<div class="card">{esc(label)}<strong>{esc(value)}</strong></div>' for label,value in cards) + '</div><section><h2>Collection coverage</h2>' + f'<p>{coverage["fetch_attempts"]} fetch attempts, {coverage["unique_page_urls"]} unique saved page URLs, {coverage["unique_readable_bodies"]} distinct readable bodies, {coverage["text_blocks"]} text blocks. Found {coverage["newsletter_issues"]} newsletter issues and {coverage["event_link_targets"]} event/RSVP link targets. Offline replay: {coverage["offline_replay"]}. {coverage["cache_served_page_records"]} saved page records were reprocessed from snapshots; fetch attempts include cache reads, not only network requests.</p>' + pairs(data['readable_page_kinds']) + '</section><section><h2>Requests that worked or need attention</h2>' + pairs(data['fetch_statuses']) + '</section><section><h2>Event extraction</h2>' + f'<p>{event["raw_eligible_records"]} eligible records became {event["unique_eligible_events"]} unique events; {event["past_events"]} are past and {event["upcoming_or_ongoing_events"]} upcoming or ongoing. Cross-source duplicates removed: {event["cross_source_duplicates_removed"]}.</p>' + pairs(event['extraction_methods']) + '<h3>Upcoming examples</h3>' + event_table(data['upcoming_examples']) + '<h3>Recent past examples</h3>' + event_table(data['past_examples']) + '</section><section><h2>What still needs review</h2>' + pairs(data['review_summary']) + f'<p>Additional completeness flags: {len(data["quality_flags"])}. An unknown location or end time is kept visibly unknown.</p></section><section><h2>Results by club / resource</h2><input id="filter" type="search" aria-label="Filter organizations" placeholder="Search an organization or status"><table id="sources"><thead><tr><th>Organization</th><th>Type</th><th>Attempts</th><th>Readable</th><th>Events</th><th>Review</th><th>Failures / restrictions</th><th>Pending links</th></tr></thead><tbody>' + source_rows + '</tbody></table></section><section><h2>Limits and interpretation</h2><ul>' + ''.join(f'<li>{esc(v)}</li>' for v in data['limits']) + '</ul><p>Unprocessed links remain in the crawl dataset; publication dates are retained separately from event dates.</p></section></main><script>document.getElementById("filter").addEventListener("input",function(){const q=this.value.toLowerCase();document.querySelectorAll("#sources tbody tr").forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q));});</script></html>'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--as-of', help='ISO date/datetime; a date means midnight Pacific time')
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--summary-output', type=Path, help='Optional compact metrics snapshot to track in Git')
    args = parser.parse_args()
    value = datetime.fromisoformat(args.as_of) if args.as_of else datetime.now(ZoneInfo('America/Los_Angeles'))
    value = value if value.tzinfo else value.replace(tzinfo=ZoneInfo('America/Los_Angeles'))
    dataset = json.loads(args.dataset.read_text(encoding='utf-8'))
    data = analyze(dataset,value)
    data['dataset_file'] = str(args.dataset)
    data['dataset_bytes'] = args.dataset.stat().st_size
    output = args.output_dir or args.dataset.parent
    output.mkdir(parents=True,exist_ok=True)
    write_json(output/'analysis.json',data)
    (output/'analysis.html').write_text(html_report(data),encoding='utf-8')
    if args.summary_output:
        keys = ('generated_at', 'as_of', 'dataset_bytes', 'coverage', 'fetch_statuses',
                'readable_page_kinds', 'event_summary', 'review_summary', 'review_candidate_count',
                'quality_flags', 'published_contact_link_counts', 'limits')
        summary = {key:data[key] for key in keys}
        summary['sources_with_readable_pages'] = sum(s['readable_pages'] > 0 for s in data['sources'])
        summary['pending_urls'] = sum(s['pending_urls'] for s in data['sources'])
        write_json(args.summary_output, summary)
    print(json.dumps({'coverage':data['coverage'],'events':data['event_summary'],
                      'analysis_html':str(output/'analysis.html'),'dataset_bytes':data['dataset_bytes']},indent=2))


if __name__ == '__main__':
    main()
