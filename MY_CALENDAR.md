# My Calendar and Events

The two features have separate pages:

- `campus_connect___mvp_prototype.html`: event list, search, category/tag/date/time
  filters and optional demo resources. `index.html` continues to open this page.
- `calendar.html`: saved interests, month/agenda views and event details.
- `resources.html`: campus resources; the header links to Events, My Calendar
  and the live UCI events website.

Both event pages fetch `data/output/unified_events.json`. No backend, account,
framework, schema change or crawler/exporter change is required.

## Matching and counts

Calendar fields come from the feed's categories and tags, deduplicated without
case sensitivity. Selecting fields matches any exact field by default; Match all
requires every selected field. No selections means an empty personal calendar.
Checkbox counts show each field's own upcoming/ongoing events, independent of the
other selected interests. Undated matches have a separate count and list.

The Events page shows tag counts under the other active search, category, date and
time filters. Tag chips select an exact field; typing in Search tags retains the
existing partial matching behavior. Counts exclude demo resources. The duplicate
All/UCI Events buttons are hidden; enabling demo resources shows their group
buttons and includes all demo groups initially.

Preferences are stored locally as `zotlife.myCalendar.v1`: selected fields,
ANY/ALL mode and month/agenda view. The displayed month starts at the current
Pacific month on each page load; Next match jumps to the earliest matched event's
active month. Stored fields absent from a later feed remain saved with a notice.
Storage restrictions or malformed saved data do not stop event loading.

## Dates and accessibility

- Day boundaries and displayed clocks use America/Los_Angeles. Month/day arithmetic
  uses calendar dates across both DST transitions.
- Past events are excluded. Ongoing spans are shown from today forward. Events
  without dates stay outside the calendar in Dates unconfirmed.
- Multi-day ranges appear on every occupied day with a Multi-day label. Midnight
  ends are exclusive; the feed's existing 23:59:59 all-day ends are also supported.
- All-day events have no invented clock. Missing end times end at the start;
  zero-duration events occupy one point on the start day.
- Overlap badges compare actual instants, not clock strings. Adjacent meetings
  do not conflict. All-day and continuous multi-day spans can overlap other events.
  Existing broad recurring ranges are displayed as supplied; they do not establish
  a session on every day independently of the official source.
- Month and agenda show counts for each displayed day. Agenda covers the selected
  month. The month grid scrolls horizontally on narrow screens; Agenda reflows.
- Native checkbox/button/dialog controls support keyboard operation. Escape closes
  event details and restores focus. Minute refreshes retain event focus or move it
  to the calendar heading when the event expires.
- Feed text uses DOM text nodes, including the existing listing cards and tag
  controls. Official/RSVP links allow only HTTP/HTTPS and open safely in a new tab.

## Changed files

| File | Purpose |
| --- | --- |
| `event-feed.js` | Shared validation, source/id dedupe, fetching, error messages and field counts |
| `app.js` | Existing Events interface; DOM text rendering, counted exact-tag chips and preserved typed search |
| `calendar.js` | Interest matching, Pacific date model, overlaps, preferences, month/agenda and details |
| `calendar-page.js` | Calendar-only loading, error and retry lifecycle |
| `calendar.html` | Dedicated My Calendar page |
| `campus_connect___mvp_prototype.html` | Events-only page, counted tags and calendar navigation |
| `campus_connect.css` | Calendar layout, counts, focus and responsive styles |
| `resources.html` | Calendar and live UCI navigation links |
| `tests/test_app.cjs` | Existing regressions plus calendar/counts/date/security/storage/page tests |

## Run and check

```sh
python3 -m http.server 8765 --bind 127.0.0.1
python3 -m unittest discover -s tests -v
node tests/test_app.cjs
```

Open http://127.0.0.1:8765/ for Events and
http://127.0.0.1:8765/calendar.html for My Calendar. Refresh an already-open tab
after updating files so an older combined-page preview is replaced.

Manual checklist:

1. Events shows search/listings and counted tag chips; My Calendar shows its own
   interest selector and calendar. Navigate between them and Resources, including
   the live UCI events link.
2. Select two interests, compare ANY versus Match all, then reload. Selections,
   mode and view should restore. Clear all should show the empty state.
3. Use Next match and Month/Agenda. Check a multi-day event on successive dates
   and confirm each day count. Open details with Enter; close with Escape.
4. Compare tag counts with results. On Events, change a date/category filter;
   counts should update. A tag chip gives an exact match; typing remains partial.
5. Enable demo resources on Events and try its filters. Calendar selections stay
   separate and demo listings never enter My Calendar.

Automated fixtures cover missing dates/end times, all-day and midnight boundaries,
both DST transitions (including the repeated hour), source/id collisions, expired
events, conflicts, preference failures, unsafe text/links, loading/errors/retry and
focus restoration. No fixture records are added to the real JSON feed.
