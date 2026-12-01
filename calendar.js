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

  const STORAGE_KEY = 'zotlife.myCalendar.v1';
  let selected = new Set(), matchAll = false, view = 'month', month = key(Date.now()).slice(0, 7);
  let items = [], feedStatus = 'loading', preferenceNote = '', retry, opener;
  const get = id => document.getElementById(id);
  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function publicLink(value) {
    try {
      const url = new URL(value);
      return ['http:', 'https:'].includes(url.protocol) ? url.href : '';
    } catch { return ''; }
  }
  const dateLabel = day => new Intl.DateTimeFormat('en-US', {timeZone: 'UTC', weekday: 'long', month: 'long', day: 'numeric', year: 'numeric'}).format(new Date(day + 'T12:00:00Z'));
  const clock = value => new Intl.DateTimeFormat('en-US', {timeZone: ZONE, hour: 'numeric', minute: '2-digit', timeZoneName: 'short'}).format(new Date(value));
  const fullTime = value => new Intl.DateTimeFormat('en-US', {timeZone: ZONE, year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short'}).format(new Date(value));
  const multiDay = event => Boolean(event.start && key(event.start) !== lastDay(event));

  function schedule(event) {
    if (!event.start) return 'Date to be confirmed';
    if (event.allDay) return `All day · ${dateLabel(key(event.start))}${multiDay(event) ? ' through ' + dateLabel(lastDay(event)) + ' · Multi-day' : ''}`;
    return fullTime(event.start) + (event.end && endTime(event) > Date.parse(event.start) ? ' – ' + fullTime(event.end) : !event.end ? ' · End time not provided' : '') + (multiDay(event) ? ' · Multi-day' : '');
  }

  function save() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({version: 1, fields: [...selected], matchAll, view}));
      preferenceNote = '';
    } catch {
      preferenceNote = 'Preferences could not be saved. Your choices still work in this tab.';
    }
  }

  function renderFields() {
    const query = get('calendarFieldSearch').value.trim().toLowerCase();
    const choices = fields(items).filter(([value, label]) => label.toLowerCase().includes(query) || value.includes(query));
    const container = get('calendarFields');
    container.replaceChildren();
    choices.forEach(([value, label]) => {
      const wrapper = element('label', null, 'calendar-interest');
      const input = element('input');
      input.type = 'checkbox';
      input.value = value;
      input.checked = selected.has(value);
      input.addEventListener('change', () => {
        if (input.checked) selected.add(value); else selected.delete(value);
        save();
        render();
      });
      const count = element('span', '', 'calendar-field-count');
      count.setAttribute('data-calendar-field-count', value);
      wrapper.append(input, element('span', label), count);
      container.append(wrapper);
    });
    get('calendarFieldsEmpty').hidden = choices.length > 0;
    get('calendarFieldsEmpty').textContent = query ? 'No interest fields match this search.' : 'This feed has no categories or tags yet.';
    renderCounts();
  }

  function renderCounts() {
    const counts = countEventFields(items, Date.now());
    [...get('calendarFields').querySelectorAll('span')].forEach(node => {
      const field = node.getAttribute('data-calendar-field-count');
      if (!field) return;
      const count = counts.get(field) || {scheduled: 0, undated: 0};
      node.textContent = count.undated ? ` (${count.scheduled} dated · ${count.undated} unconfirmed)` : ` (${count.scheduled})`;
    });
  }

  function showEvent(event, current) {
    const dialog = get('calendarDialog');
    dialog.replaceChildren();
    const close = element('button', 'Close', 'filter-btn');
    close.type = 'button';
    close.addEventListener('click', () => dialog.close());
    const title = element('h2', event.title);
    title.id = 'calendarDetailTitle';
    dialog.append(close, title, element('p', schedule(event), 'calendar-detail-time'));
    const details = element('dl');
    [['Location', event.location], ['Organizer', event.organizer]].forEach(([label, value]) => {
      details.append(element('dt', label), element('dd', value));
    });
    dialog.append(details);
    if (event.description) dialog.append(element('p', event.description));
    const overlapping = current.conflicts.filter(pair => pair.a === identity(event) || pair.b === identity(event))
      .map(pair => current.scheduled.find(other => identity(other) === (pair.a === identity(event) ? pair.b : pair.a)));
    if (overlapping.length) {
      dialog.append(element('h3', 'Schedule overlaps', 'calendar-conflict-text'));
      const list = element('ul');
      overlapping.forEach(other => list.append(element('li', other.title)));
      dialog.append(list);
    }
    const href = publicLink(event.contact);
    if (href) {
      const link = element('a', 'Official event / RSVP ↗', 'contact-link');
      link.href = href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      dialog.append(link);
    } else dialog.append(element('p', 'Official link not provided'));
    dialog.showModal();
    close.focus();
  }

  function eventButton(event, day, current) {
    const button = element('button', null, 'calendar-event');
    button.type = 'button';
    button.setAttribute('data-calendar-event', identity(event));
    button.setAttribute('data-calendar-day', day);
    let when = 'Date to be confirmed';
    if (event.start) {
      when = event.allDay ? 'All day' : multiDay(event)
        ? day === key(event.start) ? 'Starts ' + clock(event.start) : day === lastDay(event) ? 'Until ' + clock(event.end) : 'Continues'
        : clock(event.start) + (event.end && endTime(event) > Date.parse(event.start) ? ' – ' + clock(event.end) : '');
      if (multiDay(event)) when += ' · Multi-day';
    }
    button.append(element('span', event.title, 'calendar-event-title'), element('span', when, 'calendar-event-time'));
    const conflict = current.conflicts.some(pair => (pair.a === identity(event) || pair.b === identity(event)) && day >= pair.first && day <= pair.last);
    if (conflict) {
      button.classList.add('has-conflict');
      button.append(element('span', 'Schedule overlap', 'calendar-conflict-text'));
    }
    button.addEventListener('click', () => {
      opener = button;
      showEvent(event, current);
    });
    return button;
  }

  function render() {
    const active = document.activeElement;
    const focusContainer = active && ['calendarDays', 'calendarAgenda', 'calendarUnknownList']
      .find(id => [...get(id).querySelectorAll('button')].includes(active));
    const focusKey = focusContainer && active.getAttribute('data-calendar-event');
    const focusDay = focusContainer && active.getAttribute('data-calendar-day');
    const ready = feedStatus === 'ready';
    get('calendarControls').hidden = !ready;
    get('calendarState').hidden = ready || feedStatus === 'error';
    get('calendarState').textContent = 'Loading UCI events…';
    get('calendarError').hidden = feedStatus !== 'error';
    if (!ready) {
      if (focusContainer) get('calendarHeading').focus();
      return;
    }
    const current = plan(items, selected, matchAll);
    renderCounts();
    const days = monthDays(current.scheduled, month);
    const displayed = new Set([...days.values()].flat().map(identity));
    const absent = [...selected].filter(value => !fields(items).some(([field]) => field === value)).length;
    get('calendarPreferenceNote').textContent = [preferenceNote, absent ? `${absent} saved interest field(s) are absent from this feed. Clear all to reset.` : ''].filter(Boolean).join(' ');
    get('calendarMatchAll').checked = matchAll;
    get('calendarMonthButton').setAttribute('aria-pressed', String(view === 'month'));
    get('calendarAgendaButton').setAttribute('aria-pressed', String(view === 'agenda'));
    get('calendarMonth').hidden = view !== 'month';
    get('calendarAgenda').hidden = view !== 'agenda';
    get('calendarMonthLabel').textContent = new Intl.DateTimeFormat('en-US', {timeZone: 'UTC', month: 'long', year: 'numeric'}).format(new Date(month + '-15T12:00:00Z'));
    get('calendarSummary').textContent = `${selected.size} interest field(s) selected · ${current.scheduled.length} upcoming / ongoing event(s) · ${displayed.size} this month · ${current.undated.length} dates unconfirmed. Pacific Time.`;
    get('calendarNextMatch').disabled = !current.scheduled.length;
    get('calendarEmpty').hidden = displayed.size > 0;
    get('calendarEmpty').textContent = current.scheduled.length
      ? 'No matched events this month. Try Next match or another month.'
      : current.undated.length ? 'No dated events match your interests yet. See Dates unconfirmed below.' : 'No events match your interests yet.';
    const grid = get('calendarDays'), agenda = get('calendarAgenda');
    grid.replaceChildren();
    agenda.replaceChildren();
    const offset = new Date(month + '-01T12:00:00Z').getUTCDay();
    for (let i = 0; i < offset; i++) {
      const blank = element('div', null, 'calendar-blank');
      blank.setAttribute('aria-hidden', 'true');
      grid.append(blank);
    }
    days.forEach((events, day) => {
      const cell = element('section', null, 'calendar-day' + (day === key(Date.now()) ? ' is-today' : ''));
      cell.setAttribute('aria-label', dateLabel(day));
      const heading = element('h4', day.slice(-2).replace(/^0/, ''));
      const count = `${events.length} ${events.length === 1 ? 'event' : 'events'}`;
      heading.append(element('span', count, 'calendar-day-count'));
      cell.append(heading);
      const list = element('ul', null, 'calendar-day-events');
      events.forEach(event => {
        const li = element('li');
        li.append(eventButton(event, day, current));
        list.append(li);
      });
      cell.append(list);
      grid.append(cell);
      if (events.length) {
        const group = element('section', null, 'calendar-agenda-day');
        group.append(element('h4', `${dateLabel(day)} · ${count}`));
        const agendaList = element('ul');
        events.forEach(event => {
          const li = element('li');
          li.append(eventButton(event, day, current));
          agendaList.append(li);
        });
        group.append(agendaList);
        agenda.append(group);
      }
    });
    get('calendarUnknown').hidden = !current.undated.length;
    const unknown = get('calendarUnknownList');
    unknown.replaceChildren();
    current.undated.forEach(event => {
      const li = element('li');
      li.append(eventButton(event, '', current));
      unknown.append(li);
    });
    // The minute refresh must not strand a keyboard user on a removed button.
    if (focusContainer) {
      const replacement = [...get(focusContainer).querySelectorAll('button')].find(button =>
        button.getAttribute('data-calendar-event') === focusKey && button.getAttribute('data-calendar-day') === focusDay);
      (replacement || get('calendarHeading')).focus();
    }
  }

  function init(retryFeed) {
    retry = retryFeed;
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
      if (saved && saved.version === 1 && Array.isArray(saved.fields)) {
        selected = new Set(saved.fields.filter(value => typeof value === 'string' && value.trim()).map(fieldKey));
        matchAll = saved.matchAll === true;
        view = saved.view === 'agenda' ? 'agenda' : 'month';
      }
    } catch { preferenceNote = 'Saved preferences could not be read. Choose your interests again.'; }
    get('calendarFieldSearch').addEventListener('input', renderFields);
    get('calendarClear').addEventListener('click', () => { selected.clear(); save(); renderFields(); render(); });
    get('calendarMatchAll').addEventListener('change', () => { matchAll = get('calendarMatchAll').checked; save(); render(); });
    [['calendarMonthButton', 'month'], ['calendarAgendaButton', 'agenda']].forEach(([id, value]) => {
      get(id).addEventListener('click', () => { view = value; save(); render(); });
    });
    [['calendarPrevious', -1], ['calendarNext', 1]].forEach(([id, count]) => {
      get(id).addEventListener('click', () => {
        const date = new Date(month + '-15T12:00:00Z');
        date.setUTCMonth(date.getUTCMonth() + count);
        const next = date.toISOString().slice(0, 7);
        if (/^[0-9]{4}-[0-9]{2}$/.test(next) && !next.startsWith('0000')) month = next;
        render();
      });
    });
    get('calendarToday').addEventListener('click', () => { month = key(Date.now()).slice(0, 7); render(); });
    get('calendarNextMatch').addEventListener('click', () => {
      const first = plan(items, selected, matchAll).scheduled[0];
      if (first) month = (key(first.start) > key(Date.now()) ? key(first.start) : key(Date.now())).slice(0, 7);
      render();
    });
    get('calendarRetry').addEventListener('click', () => retry());
    get('calendarDialog').addEventListener('close', () => (opener && opener.isConnected ? opener : get('calendarHeading')).focus());
    // Re-evaluate ongoing events as time passes, without fetching or changing
    // listing filters. Returning to the tab also refreshes the time boundary.
    setInterval(render, 60000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) render(); });
  }

  function update(events, state, error = '') {
    const changed = items !== events;
    items = events;
    feedStatus = state;
    get('calendarErrorMessage').textContent = error;
    if (state === 'ready' && changed) renderFields();
    render();
  }

  return {key, shiftDay, fields, matches, lastDay, eventDays, plan, monthBounds, monthDays, identity, schedule, init, update};
})();
