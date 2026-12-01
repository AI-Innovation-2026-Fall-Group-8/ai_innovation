// Shared event feed contract for the Events and My Calendar pages.
// No schema changes: normalization adds only browser-side display fields.
function safeHttpContact(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : '';
  } catch { return ''; }
}


function uniqueLabels(values) {
  const seen = new Set();
  return values.filter(value => typeof value === 'string').map(value => value.trim()).filter(value => {
    const key = value.toLowerCase();
    if (!value || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}


function normalizeFeed(rows) {
  if (!Array.isArray(rows)) throw new Error('The event feed must contain a JSON array.');
  const seen = new Set();
  return rows.map(row => {
    if (!row || typeof row !== 'object' || !row.id || typeof row.title !== 'string' || !row.title.trim()) {
      throw new Error('An event is missing its id or title.');
    }
    for (const field of ['start_datetime', 'end_datetime']) {
      const value = row[field];
      if (value != null && (typeof value !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/.test(value) || !Number.isFinite(Date.parse(value)))) {
        throw new Error('Event dates need timezone offsets. Run scripts/sync_events.py to export the crawler JSON.');
      }
    }
    if (row.end_datetime && (!row.start_datetime || Date.parse(row.end_datetime) < Date.parse(row.start_datetime))) {
      throw new Error('An event has an invalid date range.');
    }
    const source = typeof row.source === 'string' ? row.source : 'unknown';
    const sourceCategories = uniqueLabels(Array.isArray(row.categories) ? row.categories : []);
    const topics = uniqueLabels(Array.isArray(row.tags) ? row.tags : []);
    const displayTags = uniqueLabels([...sourceCategories, ...topics]);
    return {
      id: `${source}:${row.id}`, identity: JSON.stringify([source, String(row.id)]), title: row.title,
      description: typeof row.description === 'string' ? row.description : '',
      start: row.start_datetime || null, end: row.end_datetime || null,
      categories: ['Events', ...sourceCategories], sourceCategories,
      displayTags: displayTags.length ? displayTags : ['Event'], tags: displayTags, allDay: row.all_day === true,
      location: row.location || 'Location not provided', organizer: row.organizer_name || 'Organizer not provided',
      contact: safeHttpContact(row.rsvp_url || '') || safeHttpContact(row.source_url || ''),
      source: new Map([['zotspot', 'ZotSpot'], ['club_calendar', 'Public calendar'], ['club_newsletter', 'Club newsletter'], ['club_website', 'Club website']]).get(source) || source, cost: row.cost || '',
      lastUpdated: typeof row.last_updated === 'string' ? row.last_updated : '', isEvent: true
    };
  }).filter(item => {
    if (seen.has(item.identity)) return false;
    seen.add(item.identity);
    return true;
  });
}


async function fetchEventFeed() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch('./data/output/unified_events.json', {cache: 'no-cache', signal: controller.signal});
    if (!response.ok) throw new Error(`The event file could not be loaded (HTTP ${response.status}).`);
    return normalizeFeed(await response.json());
  } finally { clearTimeout(timeout); }
}

function eventFeedError(error) {
  return location.protocol === 'file:'
    ? 'To load the JSON event file, open this website through a web server. See the README for local startup instructions.'
    : `Unable to load UCI events. ${error.name === 'AbortError' ? 'The request timed out.' : error.message}`;
}

function eventSnapshotNote(events) {
  const dates = events.map(item => item.lastUpdated.slice(0, 10)).filter(value => /^\d{4}-\d{2}-\d{2}$/.test(value)).sort();
  const updated = dates.length ? ` Latest record update: ${dates[dates.length - 1]}.` : '';
  return `${events.length} events loaded from the saved event feed.${updated} Times shown in Pacific Time. Refreshing the page reads the latest published JSON; check the official source for current details.`;
}

// Counts are exact, case-insensitive field matches, deduped by source/id.
// Passing a clock excludes past dated events but keeps undated counts separate.
function countEventFields(events, now = null) {
  const counts = new Map(), seen = new Set();
  events.forEach(event => {
    const id = event.identity || event.id;
    if (seen.has(id)) return;
    seen.add(id);
    const dated = Boolean(event.start);
    const available = !dated || now === null || Date.parse(event.end || event.start) >= now;
    uniqueLabels([...(event.sourceCategories || []), ...(event.tags || [])]).forEach(label => {
      const key = label.toLowerCase();
      if (!counts.has(key)) counts.set(key, {label, total: 0, scheduled: 0, undated: 0});
      const count = counts.get(key);
      if (available) {
        count.total++;
        if (dated) count.scheduled++; else count.undated++;
      }
    });
  });
  return counts;
}
