// Personal calendar model. Feed records are normalized by app.js; preferences
// stay in this browser. Day arithmetic uses calendar dates, never 24-hour steps
// between local midnights (which fail around daylight saving transitions).
const MyCalendar = (() => {
  const ZONE = 'America/Los_Angeles';
  const key = value => {
    const parts = new Intl.DateTimeFormat('en-US', {timeZone: ZONE, year: 'numeric', month: '2-digit', day: '2-digit'}).formatToParts(new Date(value));
    return ['year', 'month', 'day'].map(type => parts.find(part => part.type === type).value).join('-');
  };
  const shiftDay = (day, count) => new Date(Date.parse(day + 'T12:00:00Z') + count * 86400000).toISOString().slice(0, 10);
  const fieldKey = value => value.trim().toLowerCase();
  const identity = event => event.identity || event.id;
  const labels = event => [...(event.sourceCategories || []), ...(event.tags || [])];
  const endTime = event => Date.parse(event.end || event.start);

  function fields(events) {
    const options = new Map();
    events.forEach(event => labels(event).forEach(label => {
      if (typeof label === 'string' && label.trim() && !options.has(fieldKey(label))) options.set(fieldKey(label), label.trim());
    }));
    return [...options].sort((a, b) => a[1].localeCompare(b[1]));
  }

  function matches(event, selected, matchAll = false) {
    const wanted = [...selected].map(fieldKey);
    if (!wanted.length) return false;
    const available = new Set(labels(event).map(fieldKey));
    return matchAll ? wanted.every(value => available.has(value)) : wanted.some(value => available.has(value));
  }

  function lastDay(event) {
    const start = Date.parse(event.start), end = endTime(event);
    // Midnight ends are exclusive. Existing date-only exports end at 23:59:59;
    // both representations occupy the correct final day. Point events keep
    // their start day and never acquire an invented duration.
    return key(end > start ? end - 1 : start);
  }

  function eventDays(event, first, last) {
    if (!event.start) return [];
    const low = key(event.start) > first ? key(event.start) : first;
    const high = lastDay(event) < last ? lastDay(event) : last;
    const days = [];
    for (let day = low; day <= high; day = shiftDay(day, 1)) days.push(day);
    return days;
  }

  function conflicts(events, now) {
    const pairs = [];
    for (let i = 0; i < events.length; i++) {
      for (let j = i + 1; j < events.length; j++) {
        const a = events[i], b = events[j];
        const a0 = Math.max(Date.parse(a.start), now), a1 = endTime(a);
        const b0 = Math.max(Date.parse(b.start), now), b1 = endTime(b);
        const first = Math.max(a0, b0), last = Math.min(a1, b1);
        // Adjacent timed meetings do not conflict. A zero-duration event is
        // a point: it conflicts only inside another interval or at another point.
        const overlaps = a0 === a1 ? b0 === b1 ? a0 === b0 : a0 >= b0 && a0 < b1
          : b0 === b1 ? b0 >= a0 && b0 < a1 : first < last;
        if (overlaps) pairs.push({a: identity(a), b: identity(b), first: key(first), last: key(last > first ? last - 1 : first)});
      }
    }
    return pairs;
  }

  function plan(events, selected, matchAll = false, now = Date.now()) {
    const seen = new Set();
    const matching = events.filter(event => {
      const id = identity(event);
      if (seen.has(id)) return false;
      seen.add(id);
      return matches(event, selected, matchAll);
    });
    const scheduled = matching.filter(event => event.start && endTime(event) >= now)
      .sort((a, b) => Date.parse(a.start) - Date.parse(b.start) || a.title.localeCompare(b.title));
    return {scheduled, undated: matching.filter(event => !event.start), conflicts: conflicts(scheduled, now)};
  }

  function monthBounds(month) {
    const [year, number] = month.split('-').map(Number);
    return {first: month + '-01', last: month + '-' + String(new Date(Date.UTC(year, number, 0)).getUTCDate()).padStart(2, '0')};
  }

  function monthDays(events, month, now = Date.now()) {
    const bounds = monthBounds(month), today = key(now), days = new Map();
    for (let day = bounds.first; day <= bounds.last; day = shiftDay(day, 1)) days.set(day, []);
    events.forEach(event => eventDays(event, today > bounds.first ? today : bounds.first, bounds.last)
      .forEach(day => days.get(day).push(event)));
    return days;
  }

  return {key, shiftDay, fields, matches, lastDay, eventDays, plan, monthBounds, monthDays, identity};
})();
