// Dependency-free feed, filtering, security and failure-state regression tests.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const code = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
const calendarCode = fs.readFileSync(path.join(root, 'calendar.js'), 'utf8');
const feedCode = fs.readFileSync(path.join(root, 'event-feed.js'), 'utf8');
const calendarPageCode = fs.readFileSync(path.join(root, 'calendar-page.js'), 'utf8');
const feed = JSON.parse(fs.readFileSync(path.join(root, 'data/output/unified_events.json'), 'utf8'));

// Small DOM double: serializes text like a browser, but rejects innerHTML
// writes so regressions cannot reintroduce feed-to-HTML interpolation.
async function createApp(fetcher, protocol = 'http:', options = {}) {
  const nodes = {}, timers = [];
  const storage = options.storage || new Map();
  const escape = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let document;
  class TextNode {
    constructor(value) { this.textContent = String(value); this.parentNode = null; }
    get outerHTML() { return escape(this.textContent); }
  }
  class Element {
    constructor(tag = 'div') {
      this.tagName = tag.toUpperCase(); this.children = []; this.attributes = {}; this.handlers = {};
      this.hidden = false; this.checked = false; this.disabled = false; this.parentNode = null; this.staticRoot = false;
      this._value = ''; this.open = false;
      this.classList = {
        add: (...names) => this.className = [...new Set([...this.className.split(' ').filter(Boolean), ...names])].join(' '),
        remove: name => this.className = this.className.split(' ').filter(n => n !== name).join(' '),
        toggle: (name, force) => (force ?? !this.className.split(' ').includes(name)) ? this.classList.add(name) : this.classList.remove(name)
      };
    }
    get id() { return this.attributes.id || ''; }
    set id(value) { this.attributes.id = value; nodes[value] = this; }
    get className() { return this.attributes.class || ''; }
    set className(value) { this.attributes.class = value; }
    get value() { return this._value; }
    set value(value) { this._value = String(value); if (['OPTION','INPUT'].includes(this.tagName)) this.attributes.value = String(value); }
    set type(value) { this.attributes.type = value; }
    get type() { return this.attributes.type; }
    set href(value) { this.attributes.href = value; }
    get href() { return this.attributes.href; }
    set target(value) { this.attributes.target = value; }
    set rel(value) { this.attributes.rel = value; }
    get textContent() { return this.children.map(child => child.textContent).join(''); }
    set textContent(value) { this.replaceChildren(new TextNode(value)); }
    get innerHTML() { return this.children.map(child => child.outerHTML).join(''); }
    set innerHTML(value) { throw new Error('innerHTML writes are forbidden; use DOM text nodes'); }
    get outerHTML() {
      const attrs = Object.entries(this.attributes).map(([key,value]) => ` ${key}="${escape(value)}"`).join('');
      const tag = this.tagName.toLowerCase();
      return `<${tag}${attrs}>` + (['input'].includes(tag) ? '' : this.innerHTML + `</${tag}>`);
    }
    get isConnected() { return this.parentNode ? this.parentNode.isConnected : this.staticRoot; }
    append(...values) {
      values.forEach(value => {
        const child = typeof value === 'string' ? new TextNode(value) : value;
        child.parentNode = this; this.children.push(child);
      });
    }
    replaceChildren(...values) { this.children.forEach(child => child.parentNode = null); this.children = []; this.append(...values); }
    addEventListener(name, fn) { this.handlers[name] = fn; }
    setAttribute(name, value) { if (name === 'id') this.id = value; else this.attributes[name] = String(value); }
    getAttribute(name) { return this.attributes[name] ?? null; }
    querySelectorAll(selector) {
      const matches = node => node instanceof Element && (selector.startsWith('.') ? node.className.split(' ').includes(selector.slice(1)) : node.tagName.toLowerCase() === selector);
      const all = [];
      const visit = node => node.children?.forEach(child => { if (matches(child)) all.push(child); if (child instanceof Element) visit(child); });
      visit(this); return all;
    }
    focus() { document.activeElement = this; }
    showModal() { this.open = true; }
    close() { this.open = false; this.handlers.close?.(); }
  }
  const get = id => {
    if (!nodes[id]) {
      const node = new Element(['eventCategoryFilter','eventPeriod','timeOfDay'].includes(id) ? 'select' : 'div');
      node.id = id; node.staticRoot = true; node.value = id === 'eventPeriod' ? 'upcoming' : '';
    }
    return nodes[id];
  };
  document = {getElementById: get, createElement: tag => new Element(tag), addEventListener() {}, hidden: false};
  class FixedDate extends Date { static now() { return Date.parse(typeof options.now === 'function' ? options.now() : options.now || '2026-11-16T20:00:00Z'); } }
  const localStorage = {
    getItem(key) { if (options.blockStorage) throw new Error('Storage unavailable'); return storage.get(key) ?? null; },
    setItem(key, value) { if (options.blockStorage) throw new Error('Storage unavailable'); storage.set(key, String(value)); }
  };
  const context = vm.createContext({document, localStorage, location: {protocol}, fetch: fetcher,
    Date: FixedDate, URL, Intl, AbortController, setTimeout, clearTimeout, setInterval: fn => timers.push(fn), console});
  vm.runInContext(feedCode, context);
  vm.runInContext(calendarCode, context);
  vm.runInContext(options.page === 'calendar' ? calendarPageCode : code, context);
  await new Promise(resolve => setImmediate(resolve));
  return {nodes, storage, timers, document, run: code => vm.runInContext(code, context)};
}
const createCalendarApp = (fetcher, protocol = 'http:', options = {}) => createApp(fetcher, protocol, {...options, page:'calendar'});
const response = data => async () => ({ok: true, json: async () => data});

async function run() {
  const app = await createApp(response(feed));
  assert.equal(app.run('UCI_EVENTS.length'), feed.length);
  assert.equal(app.run('feedState'), 'ready');
  assert.ok(app.nodes.cardGrid.innerHTML.includes('View on ZotSpot'));
  assert.ok(!app.nodes.cardGrid.innerHTML.includes('Demo listing'));
  const ongoing = await createApp(response([{id:'long',title:'Ongoing service',source:'zotspot', start_datetime:'2021-06-28T00:00:00-07:00', end_datetime:'2028-01-01T10:00:00-08:00'}]));
  assert.equal(ongoing.run('getFilteredListings().length'), 1, 'ongoing multi-year event stays visible');
  app.run("eventPeriod.value = 'all'; render();");
  assert.equal(app.run('getFilteredListings().length'), feed.length);
  app.run("eventPeriod.value = 'past'; render();");
  assert.ok(app.run('getFilteredListings().every(isPastEvent)'));
  app.run("eventPeriod.value = 'all'; searchText = 'zzzz-no-such-event'; render();");
  assert.equal(app.nodes.emptyState.hidden, false);
  app.nodes.clearFiltersBtn.handlers.click();
  assert.equal(app.run('getFilteredListings().length'), feed.length);
  app.run("searchText = UCI_EVENTS[0].organizer.toLowerCase(); render();");
  assert.ok(app.run('getFilteredListings().some(item => item.id === UCI_EVENTS[0].id)'));
  app.run("searchText = ''; showDemos.checked = true; activeCategories.clear(); render();");
  assert.equal(app.run('LISTINGS.length'), feed.length + 18);
  assert.ok(app.nodes.cardGrid.innerHTML.includes('Demo listing'));
  assert.equal(app.run("safeContact('javascript:alert(1)')"), '');
  assert.throws(() => app.run("normalizeFeed([{id:'1',title:'bad', start_datetime:'2026-11-17T18:00:00'}])"), /timezone offsets/);
  assert.throws(() => app.run('normalizeFeed({})'), /JSON array/);
  assert.equal(app.run('normalizeFeed([]).length'), 0);

  const categorized = await createApp(response([
    {id:'workshop',title:'Skill session',source:'zotspot', categories:['Workshop'], tags:['Workshop','Networking','networking'], start_datetime:'2026-12-01T18:00:00-08:00', end_datetime:'2026-12-01T20:00:00-08:00'},
    {id:'social',title:'Meet students',source:'zotspot', categories:['Social'], tags:['Games'], start_datetime:'2026-12-02T18:00:00-08:00'}
  ]));
  assert.match(categorized.nodes.eventCategoryFilter.innerHTML, /Workshop \(1\)/);
  assert.ok(categorized.nodes.cardGrid.innerHTML.includes('>Workshop</span>'));
  assert.ok(categorized.nodes.cardGrid.innerHTML.includes('>Networking</span>'));
  assert.ok(!categorized.nodes.cardGrid.innerHTML.includes('>Clubs</span>'));
  assert.ok(!categorized.nodes.cardGrid.innerHTML.includes('>Events</span>'));
  assert.equal(categorized.run('UCI_EVENTS[0].displayTags.length'), 2);
  categorized.nodes.eventCategoryFilter.value = 'Workshop';
  categorized.nodes.eventCategoryFilter.handlers.change();
  assert.equal(categorized.run('getFilteredListings().length'), 1);
  assert.ok(!categorized.nodes.cardGrid.innerHTML.includes('Meet students'));
  categorized.nodes.clearFiltersBtn.handlers.click();
  assert.equal(categorized.nodes.eventCategoryFilter.value, '');
  assert.equal(categorized.run('getFilteredListings().length'), 2);
  categorized.run("searchText = 'Networking'; render();");
  assert.equal(categorized.run('getFilteredListings().length'), 1);
  const allDay = await createApp(response([{id:'day',title:'Day event',source:'zotspot', all_day:true, start_datetime:'2026-12-01T00:00:00-08:00', end_datetime:'2026-12-01T23:59:59-08:00'}]));
  assert.ok(allDay.nodes.cardGrid.innerHTML.includes('Dec 1, 2026 (all day)'));
  assert.ok(!allDay.nodes.cardGrid.innerHTML.includes('12:00 AM'));

  const publicFeeds = await createApp(response([
    {id:'cal',title:'Calendar workshop',source:'club_calendar',organizer_name:'Club A',categories:['Workshop'],tags:['Career'],start_datetime:'2026-11-17T18:00:00-08:00',end_datetime:'2026-11-17T19:00:00-08:00',rsvp_url:'https://club.example/calendar'},
    {id:'news',title:'Newsletter talk',source:'club_newsletter',organizer_name:'Club B',categories:['Talk'],tags:['Research'],start_datetime:'2026-11-18T12:00:00-08:00',source_url:'https://club.example/newsletter/talk'}
  ]));
  assert.match(publicFeeds.nodes.cardGrid.innerHTML, /Public calendar/);
  assert.match(publicFeeds.nodes.cardGrid.innerHTML, /Club newsletter/);
  assert.match(publicFeeds.nodes.cardGrid.innerHTML, /View official event/);
  publicFeeds.run("eventPeriod.value = 'tomorrow'; tagSearch.value = 'career'; render();");
  assert.equal(publicFeeds.run('getFilteredListings()[0].title'), 'Calendar workshop');
  publicFeeds.nodes.resetFiltersBtn.handlers.click();
  publicFeeds.run("searchText = 'Club B'; eventCategoryFilter.value = 'Talk'; render();");
  assert.equal(publicFeeds.run('getFilteredListings()[0].title'), 'Newsletter talk');

  // Tag input is independent from broad text search and intersects with category.
  categorized.run("searchText = ''; eventCategoryFilter.value = ''; tagSearch.value = 'network'; render();");
  assert.equal(categorized.run('getFilteredListings().length'), 1);
  assert.match(categorized.nodes.activeFilters.textContent, /Tag: “network”/);
  categorized.run("eventCategoryFilter.value = 'Social'; render();");
  assert.equal(categorized.nodes.emptyState.hidden, false);
  assert.match(categorized.nodes.eventCategoryFilter.innerHTML, /Social \(0 matching \/ 1 total\)/);
  categorized.nodes.resetFiltersBtn.handlers.click();
  assert.equal(categorized.run('getFilteredListings().length'), 2);
  assert.equal(categorized.nodes.tagSearch.value, '');

  // Unsorted source data, UTC/Pacific day difference, midnight and overnight ranges.
  const timed = await createApp(response([
    {id:'late',title:'Evening',source:'zotspot',categories:['Social'],tags:['Community'], start_datetime:'2026-11-17T19:00:00-08:00',end_datetime:'2026-11-17T20:00:00-08:00'},
    {id:'morning',title:'Morning',source:'zotspot',categories:['Workshop'],tags:['Career'], start_datetime:'2026-11-17T09:00:00-08:00',end_datetime:'2026-11-17T10:00:00-08:00'},
    {id:'utc',title:'Pacific previous day',source:'zotspot',categories:['Social'], start_datetime:'2026-11-17T01:00:00Z',end_datetime:'2026-11-17T02:00:00Z'},
    {id:'past',title:'Past',source:'zotspot',categories:['Workshop'], start_datetime:'2026-11-15T10:00:00-08:00'},
    {id:'overnight',title:'Overnight',source:'zotspot',categories:['Social'], start_datetime:'2026-11-16T23:00:00-08:00',end_datetime:'2026-11-17T02:00:00-08:00'},
    {id:'week',title:'Day seven',source:'zotspot',categories:['Social'], start_datetime:'2026-11-22T12:00:00-08:00'},
    {id:'outside',title:'Day eight',source:'zotspot',categories:['Social'], start_datetime:'2026-11-23T12:00:00-08:00'},
    {id:'missing',title:'Undated',source:'zotspot',categories:['Social']}
  ]));
  timed.run("eventPeriod.value = 'all'; render();");
  assert.equal(timed.run('getFilteredListings().map(item=>item.id).join(",")'), 'zotspot:past,zotspot:utc,zotspot:overnight,zotspot:morning,zotspot:late,zotspot:week,zotspot:outside,zotspot:missing');
  assert.match(timed.nodes.cardGrid.innerHTML, /Monday, November 16, 2026 · Today/);
  assert.match(timed.nodes.cardGrid.innerHTML, /Tuesday, November 17, 2026 · Tomorrow/);
  assert.equal((timed.nodes.cardGrid.innerHTML.match(/Tuesday, November 17, 2026/g) || []).length, 1, 'same-day events share one heading');
  assert.ok(timed.nodes.cardGrid.innerHTML.indexOf('>Morning</h3>') < timed.nodes.cardGrid.innerHTML.indexOf('>Evening</h3>'));
  assert.ok(timed.nodes.cardGrid.innerHTML.includes('class="event-when"'));
  timed.run("eventPeriod.value = 'today'; render();");
  assert.equal(timed.run('getFilteredListings().length'), 2);
  timed.run("eventPeriod.value = 'tomorrow'; render();");
  assert.equal(timed.run('getFilteredListings().length'), 3, 'includes overlapping overnight event');
  timed.run("eventPeriod.value = 'next7'; render();");
  assert.equal(timed.run('getFilteredListings().length'), 5);
  timed.run("eventPeriod.value = 'all'; dateFrom.value = '2026-11-17'; dateTo.value = '2026-11-17'; render();");
  assert.equal(timed.run('getFilteredListings().length'), 3);
  timed.run("timeOfDay.value = 'morning'; render();");
  assert.equal(timed.run('getFilteredListings()[0].title'), 'Morning');
  timed.run("timeOfDay.value = 'evening'; render();");
  assert.equal(timed.run('getFilteredListings()[0].title'), 'Evening');
  timed.run("timeOfDay.value = 'night'; render();");
  assert.equal(timed.run('getFilteredListings()[0].title'), 'Overnight');
  timed.run("dateFrom.value = '2026-11-20'; dateTo.value = '2026-11-17'; render();");
  assert.equal(timed.nodes.filterError.hidden, false);
  assert.equal(timed.nodes.cardGrid.hidden, true);
  timed.nodes.resetFiltersBtn.handlers.click();
  assert.equal(timed.nodes.filterError.hidden, true);
  assert.equal(timed.run('getFilteredListings().length'), 8);
  timed.run("eventPeriod.value = 'upcoming'; dateFrom.value = '2026-11-15'; dateTo.value = '2026-11-15';");
  timed.nodes.dateFrom.handlers.input();
  assert.equal(timed.nodes.eventPeriod.value, 'all', 'explicit date range replaces preset');
  assert.equal(timed.run('getFilteredListings()[0].title'), 'Past');
  assert.equal(timed.run("addDays('2026-11-01', 1)"), '2026-11-02');
  assert.equal(timed.run("dayKey('2026-11-17T01:00:00Z')"), '2026-11-16');

  // Reproduce the reported category issue: an active keyword narrows every category.
  app.nodes.resetFiltersBtn.handlers.click();
  app.run("searchText = 'leadership'; render();");
  const leadershipCount = feed.filter(row => [row.title, row.description, row.organizer_name, row.location,
    ...(row.categories || []), ...(row.tags || [])].join(' ').toLowerCase().includes('leadership')).length;
  assert.equal(app.run('getFilteredListings().length'), leadershipCount);
  assert.match(app.nodes.activeFilters.textContent, /Search: “leadership”/);
  app.nodes.resetFiltersBtn.handlers.click();
  assert.equal(app.run('getFilteredListings().length'), feed.length);
  for (const category of new Set(feed.flatMap(item => item.categories))) {
    app.nodes.eventCategoryFilter.value = category;
    app.nodes.eventCategoryFilter.handlers.change();
    const expected = feed.filter(item => item.categories.includes(category)).length;
    assert.equal(app.run('getFilteredListings().length'), expected, category);
  }

  const hostile = await createApp(response([{id:'hostile',title:'<img src=x onerror=alert(1)>',source:'club-site', source_url:'javascript:alert(1)', start_datetime:'2026-12-01T18:00:00-08:00'}]));
  assert.ok(hostile.nodes.cardGrid.innerHTML.includes('&lt;img'));
  assert.ok(!hostile.nodes.cardGrid.innerHTML.includes('href="javascript:'));
  assert.ok(hostile.nodes.cardGrid.innerHTML.includes('Official link not provided'));

  const undated = await createApp(response([{id:'unknown',title:'TBA',source:'club-site'}]));
  assert.equal(undated.nodes.emptyState.hidden, false);
  undated.run("eventPeriod.value = 'undated'; render();");
  assert.ok(undated.nodes.cardGrid.innerHTML.includes('Date to be confirmed'));

  const empty = await createApp(response([]));
  assert.equal(empty.nodes.emptyState.hidden, false);
  const broken = await createApp(async () => ({ok: false, status: 404}));
  assert.equal(broken.nodes.feedError.hidden, false);
  assert.equal(broken.nodes.emptyState.hidden, true);
  assert.match(broken.nodes.feedErrorMessage.textContent, /404/);
  broken.run("fetch = async () => ({ok:true,json:async()=>[]});");
  await broken.nodes.retryFeed.handlers.click();
  assert.equal(broken.run('feedState'), 'ready');
  assert.equal(broken.nodes.feedError.hidden, true);
  const malformed = await createApp(async () => ({ok:true, json:async () => {throw new SyntaxError('Invalid JSON');}}));
  assert.match(malformed.nodes.feedErrorMessage.textContent, /Invalid JSON/);
  const local = await createApp(async () => {throw new Error('Failed to fetch');}, 'file:');
  assert.match(local.nodes.feedErrorMessage.textContent, /web server/);

  const calendarRows = [
    {id:'a',source:'zotspot',title:'Research workshop',categories:['Workshop'],tags:['Research'],start_datetime:'2026-11-17T18:00:00-08:00',end_datetime:'2026-11-17T19:00:00-08:00'},
    {id:'a',source:'zotspot',title:'Duplicate',categories:['Workshop'],start_datetime:'2026-11-17T18:00:00-08:00'},
    {id:'a',source:'club_website',title:'Another source',categories:['Workshop'],start_datetime:'2026-11-17T18:30:00-08:00',end_datetime:'2026-11-17T20:00:00-08:00'},
    {id:'past',source:'zotspot',title:'Old workshop',categories:['Workshop'],start_datetime:'2026-11-15T10:00:00-08:00'},
    {id:'unknown',source:'zotspot',title:'Unconfirmed',tags:['Research']},
    {id:'span',source:'zotspot',title:'Multi-day',categories:['Workshop'],start_datetime:'2026-11-16T22:00:00-08:00',end_datetime:'2026-11-18T00:00:00-08:00'},
    {id:'day',source:'zotspot',title:'All day',tags:['Research'],all_day:true,start_datetime:'2026-11-19T00:00:00-08:00',end_datetime:'2026-11-19T23:59:59-08:00'},
    {id:'point',source:'zotspot',title:'No end',categories:['Workshop'],start_datetime:'2026-11-17T20:00:00-08:00'}
  ];
  const calendar = await createCalendarApp(response(calendarRows));
  assert.equal(calendar.run('MyCalendar.fields(UCI_EVENTS).map(([k])=>k).join(",")'), 'research,workshop', 'fields use real categories/tags, not the synthetic Events group');
  assert.equal(calendar.run('countEventFields(UCI_EVENTS, Date.now()).get("workshop").scheduled'),4);
  assert.equal(calendar.run('countEventFields(UCI_EVENTS, Date.now()).get("research").undated'),1);
  assert.equal(calendar.run('countEventFields(UCI_EVENTS).get("workshop").total'),5,'unrestricted count includes past events once per source/id');
  assert.equal(calendar.run('countEventFields(UCI_EVENTS).has("events")'),false);
  assert.match(calendar.nodes.calendarFields.textContent,/Workshop \(4\)/);
  assert.match(calendar.nodes.calendarFields.textContent,/Research \(2 dated · 1 unconfirmed\)/);
  calendar.run('var selectedPlan = MyCalendar.plan(UCI_EVENTS, new Set(["wOrKsHoP"]));');
  assert.equal(calendar.run('selectedPlan.scheduled.length'), 4, 'exclude past and same-source duplicate; keep separate sources');
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS, new Set()).scheduled.length'), 0);
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS, new Set(["work"])).scheduled.length'), 0, 'match exact fields, not substrings');
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS, new Set(["workshop","research"]), true).scheduled.length'), 1);
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS, new Set(["research"])).undated[0].title'), 'Unconfirmed');
  assert.equal(calendar.run('MyCalendar.monthDays(selectedPlan.scheduled,"2026-11").get("2026-11-18").length'), 0, 'midnight end does not occupy the following day');
  assert.equal(calendar.run('MyCalendar.eventDays(UCI_EVENTS.find(e=>e.title==="Multi-day"),"2026-11-01","2026-11-30").join(",")'), '2026-11-16,2026-11-17');
  assert.equal(calendar.run('MyCalendar.eventDays(UCI_EVENTS.find(e=>e.title==="All day"),"2026-11-01","2026-11-30").join(",")'), '2026-11-19');
  assert.equal(calendar.run('MyCalendar.eventDays(UCI_EVENTS.find(e=>e.title==="No end"),"2026-11-01","2026-11-30").join(",")'), '2026-11-17');
  assert.equal(calendar.run('selectedPlan.conflicts.length'), 4, 'the multi-day event overlaps all three single-day events');
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS.filter(e=>e.title!=="Multi-day"), new Set(["workshop"])).conflicts.length'), 1, 'adjacent meetings and point at their end do not overlap');
  assert.equal(calendar.run('MyCalendar.key("2026-11-17T01:00:00Z")'), '2026-11-16');
  assert.equal(calendar.run('MyCalendar.eventDays({start:"2027-03-13T23:00:00-08:00",end:"2027-03-15T00:00:00-07:00"},"2027-03-01","2027-03-31").join(",")'), '2027-03-13,2027-03-14', 'spring DST spans calendar days');
  assert.equal(calendar.run('MyCalendar.eventDays({start:"2026-10-31T23:00:00-07:00",end:"2026-11-02T00:00:00-08:00"},"2026-10-01","2026-11-30").join(",")'), '2026-10-31,2026-11-01', 'fall DST spans calendar days');
  assert.equal(calendar.run('MyCalendar.monthDays([{start:"2026-11-15T00:00:00-08:00",end:"2026-11-18T23:00:00-08:00"}],"2026-11").get("2026-11-15").length'), 0, 'ongoing spans are clipped to today');
  const pairIds = await createApp(response([
    {id:'c',source:'a:b',title:'One'}, {id:'b:c',source:'a',title:'Two'}
  ]));
  assert.equal(pairIds.run('UCI_EVENTS.length'),2, 'dedupe by source/id pair even when either contains a colon');
  assert.equal(calendar.run('MyCalendar.plan(UCI_EVENTS, new Set(["research"])).scheduled.length'),2);
  assert.equal(timed.run('MyCalendar.monthDays(MyCalendar.plan(UCI_EVENTS, new Set(["social"])).scheduled,"2026-11").get("2026-11-16").some(e=>e.title==="Pacific previous day")'),true);
  const repeatedHour = await createApp(response([
    {id:'pdt',source:'z',title:'First hour',categories:['DST'],start_datetime:'2026-11-01T01:00:00-07:00',end_datetime:'2026-11-01T01:30:00-07:00'},
    {id:'pst',source:'z',title:'Repeated hour',categories:['DST'],start_datetime:'2026-11-01T01:00:00-08:00',end_datetime:'2026-11-01T01:30:00-08:00'}
  ]),'http:',{now:'2026-10-31T20:00:00Z'});
  assert.equal(repeatedHour.run('MyCalendar.plan(UCI_EVENTS,new Set(["dst"])).conflicts.length'),0,'same wall clock in repeated DST hour is not an actual overlap');

  const choose = (app, value, checked = true) => {
    const input = app.nodes.calendarFields.querySelectorAll('input').find(node => node.value === value);
    assert.ok(input, `interest ${value} exists`);
    input.checked = checked;
    input.handlers.change();
  };
  choose(calendar, 'workshop');
  assert.match(calendar.nodes.calendarSummary.textContent, /4 upcoming \/ ongoing/);
  assert.ok(calendar.nodes.calendarDays.textContent.includes('Research workshop'));
  assert.ok(!calendar.nodes.calendarDays.textContent.includes('Old workshop'));
  assert.ok(!calendar.nodes.calendarDays.textContent.includes('All day'));
  assert.match(calendar.nodes.calendarDays.textContent, /Schedule overlap/);
  choose(calendar, 'research');
  assert.equal(calendar.nodes.calendarUnknown.hidden, false);
  assert.match(calendar.nodes.calendarUnknownList.textContent, /Unconfirmed/);
  assert.ok(!calendar.nodes.calendarDays.textContent.includes('Unconfirmed'));
  assert.match(calendar.run('MyCalendar.schedule(UCI_EVENTS.find(e=>e.title==="All day"))'), /^All day/);
  assert.doesNotMatch(calendar.run('MyCalendar.schedule(UCI_EVENTS.find(e=>e.title==="All day"))'), /\d:\d{2}/);
  assert.match(calendar.nodes.calendarDays.textContent, /Multi-day/);
  calendar.nodes.calendarMatchAll.checked = true;
  calendar.nodes.calendarMatchAll.handlers.change();
  assert.match(calendar.nodes.calendarSummary.textContent, /1 upcoming \/ ongoing/);
  assert.equal(calendar.nodes.calendarUnknown.hidden, true);
  calendar.nodes.calendarAgendaButton.handlers.click();
  assert.equal(calendar.nodes.calendarAgenda.hidden, false);
  assert.equal(calendar.nodes.calendarMonth.hidden, true);
  const restored = await createCalendarApp(response(calendarRows),'http:',{storage:calendar.storage});
  assert.equal(restored.nodes.calendarFields.querySelectorAll('input').filter(node => node.checked).length,2);
  assert.equal(restored.nodes.calendarMatchAll.checked,true);
  assert.equal(restored.nodes.calendarAgenda.hidden,false);
  const browsing = await createApp(response(calendarRows),'http:',{storage:restored.storage});
  browsing.run('searchText="zzzz"; showDemos.checked=true; render();');
  assert.match(restored.nodes.calendarAgenda.textContent,/Research workshop/,'listing search does not hide calendar matches');
  assert.ok(!restored.nodes.calendarAgenda.textContent.includes('Demo listing'));
  const eventButton = restored.nodes.calendarAgenda.querySelectorAll('button')[0];
  eventButton.focus();
  restored.timers[0]();
  assert.equal(restored.document.activeElement.getAttribute('data-calendar-event'), eventButton.getAttribute('data-calendar-event'), 'minute refresh preserves event keyboard focus');
  const refreshedButton = restored.document.activeElement;
  refreshedButton.handlers.click();
  assert.equal(restored.nodes.calendarDialog.open,true);
  assert.match(restored.nodes.calendarDetailTitle.textContent,/Research workshop/);
  assert.match(restored.nodes.calendarDialog.textContent,/Location not provided/);
  assert.match(restored.nodes.calendarDialog.textContent,/Organizer not provided/);
  restored.nodes.calendarDialog.close();
  assert.equal(restored.document.activeElement,refreshedButton,'closing details restores keyboard focus');
  restored.nodes.calendarClear.handlers.click();
  assert.equal(restored.nodes.calendarEmpty.textContent,'No events match your interests yet.');
  assert.equal(JSON.parse(restored.storage.get('zotlife.myCalendar.v1')).fields.length,0);
  restored.nodes.calendarFieldSearch.value='rese';
  restored.nodes.calendarFieldSearch.handlers.input();
  assert.equal(restored.nodes.calendarFields.querySelectorAll('input').length,1);

  const unsafeCalendar = await createCalendarApp(response([
    {id:'unsafe',source:'z',title:'<img src=x onerror=alert(1)>',description:'<script>alert(1)</script>',location:'<b>Room</b>',organizer_name:'<i>Club</i>',categories:['<img>'],tags:['Safety'],start_datetime:'2026-11-17T18:00:00-08:00',rsvp_url:'javascript:alert(1)'},
    {id:'safe',source:'z',title:'Safe fallback link',tags:['Safety'],start_datetime:'2026-11-17T19:00:00-08:00',rsvp_url:'person@example.com',source_url:'https://example.com/event'}
  ]));
  choose(unsafeCalendar,'safety');
  const unsafeButton = unsafeCalendar.nodes.calendarDays.querySelectorAll('button')[0];
  unsafeButton.handlers.click();
  assert.equal(unsafeCalendar.nodes.calendarDetailTitle.textContent,'<img src=x onerror=alert(1)>');
  assert.equal(unsafeCalendar.nodes.calendarDialog.querySelectorAll('img').length,0);
  assert.equal(unsafeCalendar.nodes.calendarDialog.querySelectorAll('script').length,0);
  assert.equal(unsafeCalendar.nodes.calendarDialog.querySelectorAll('a').length,0);
  unsafeCalendar.nodes.calendarDialog.close();
  unsafeCalendar.nodes.calendarDays.querySelectorAll('button')[1].handlers.click();
  assert.equal(unsafeCalendar.nodes.calendarDialog.querySelectorAll('a')[0].href,'https://example.com/event');
  assert.equal(unsafeCalendar.nodes.calendarDialog.querySelectorAll('a')[0].getAttribute('target'),'_blank');

  const privateStorage = await createCalendarApp(response(calendarRows),'http:',{blockStorage:true});
  choose(privateStorage,'workshop');
  assert.equal(privateStorage.run('feedState'),'ready');
  assert.match(privateStorage.nodes.calendarPreferenceNote.textContent,/could not be saved/);
  assert.match(privateStorage.nodes.calendarSummary.textContent,/4 upcoming/);
  const corruptStorage = await createCalendarApp(response(calendarRows),'http:',{storage:new Map([['zotlife.myCalendar.v1','{bad json']])});
  assert.equal(corruptStorage.run('feedState'),'ready');
  assert.match(corruptStorage.nodes.calendarPreferenceNote.textContent,/could not be read/);
  const calendarError = await createCalendarApp(async()=>({ok:false,status:503}));
  assert.equal(calendarError.nodes.calendarError.hidden,false);
  assert.match(calendarError.nodes.calendarErrorMessage.textContent,/503/);
  calendarError.run('fetch = async()=>({ok:true,json:async()=>[]});');
  await calendarError.nodes.calendarRetry.handlers.click();
  assert.equal(calendarError.nodes.calendarError.hidden,true);
  let finishFetch;
  const loadingCalendar = await createCalendarApp(()=>new Promise(resolve=>{finishFetch=resolve;}));
  assert.equal(loadingCalendar.nodes.calendarState.hidden,false);
  assert.equal(loadingCalendar.nodes.calendarControls.hidden,true);
  finishFetch({ok:true,json:async()=>calendarRows});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(loadingCalendar.nodes.calendarState.hidden,true);
  assert.equal(loadingCalendar.nodes.calendarControls.hidden,false);
  let clockNow = '2026-11-16T20:00:00Z';
  const expiring = await createCalendarApp(response([{id:'live',source:'z',title:'Ending soon',tags:['Live'],start_datetime:'2026-11-16T10:00:00-08:00',end_datetime:'2026-11-16T13:00:00-08:00'}]),'http:',{now:()=>clockNow});
  choose(expiring,'live');
  assert.match(expiring.nodes.calendarSummary.textContent,/1 upcoming/);
  expiring.nodes.calendarDays.querySelectorAll('button')[0].focus();
  clockNow = '2026-11-16T21:01:00Z';
  expiring.timers[0]();
  assert.match(expiring.nodes.calendarSummary.textContent,/0 upcoming/);
  assert.match(expiring.nodes.calendarFields.textContent,/Live \(0\)/,'available field counts refresh when an event expires');
  assert.equal(expiring.document.activeElement,expiring.nodes.calendarHeading,'focus moves to calendar heading when the focused event expires');
  const tagCounts = await createApp(response([
    {id:'one',source:'z',title:'Exact',tags:['Career','career'],start_datetime:'2026-11-17T10:00:00-08:00'},
    {id:'two',source:'z',title:'Longer tag',tags:['Career Workshop'],start_datetime:'2026-11-17T11:00:00-08:00'},
    {id:'old',source:'z',title:'Old',tags:['Career'],start_datetime:'2026-11-15T11:00:00-08:00'}
  ]));
  assert.ok(tagCounts.nodes.eventTagChoices.querySelectorAll('button').some(button=>button.textContent==='Career (1)'));
  const career = tagCounts.nodes.eventTagChoices.querySelectorAll('button').find(button=>button.textContent==='Career (1)');
  career.handlers.click();
  assert.equal(tagCounts.run('getFilteredListings().length'),1,'tag chips use exact fields so the count agrees with their result');
  assert.equal(tagCounts.run('getFilteredListings()[0].title'),'Exact');
  tagCounts.nodes.tagSearch.value='career';
  tagCounts.nodes.tagSearch.handlers.input();
  assert.equal(tagCounts.run('getFilteredListings().length'),2,'typed tag search keeps its original partial matching behavior');
  tagCounts.run('eventPeriod.value="all"; render();');
  assert.ok(tagCounts.nodes.eventTagChoices.querySelectorAll('button').some(button=>button.textContent==='Career (2)'));
  tagCounts.nodes.showDemos.checked = true;
  tagCounts.nodes.showDemos.handlers.change();
  assert.equal(tagCounts.run('LISTINGS.length'),21,'demo toggle still loads all demo resources without an All button');
  return 'Passed: calendar exact ANY/ALL interests, saved preferences, two separate page lifecycles, Pacific/DST day spans, multi-day/all-day/unknown dates, conflicts, safe details and retry; tag availability counts, typed/exact tag search, visible active filters, all feed categories, date windows/ranges, time-of-day filters, chronological ordering, Pacific date headings, category badges, all-day display, real feed loading, ongoing/past/undated filters, empty states, optional demos, safe rendering, bad dates, malformed JSON, HTTP errors, retry and file startup guidance.';
}
module.exports = run;
if (require.main === module) run().then(console.log).catch(error => {console.error(error); process.exitCode = 1;});
