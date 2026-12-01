// Calendar has its own page lifecycle; event search and demo filters stay on
// the Events page. Both pages share the same loader and normalized feed.
let UCI_EVENTS = [];
let feedState = 'loading';

async function loadCalendarEvents() {
  feedState = 'loading';
  document.getElementById('calendarSnapshotNote').textContent = '';
  MyCalendar.update([], feedState);
  try {
    UCI_EVENTS = await fetchEventFeed();
    feedState = 'ready';
    document.getElementById('calendarSnapshotNote').textContent = eventSnapshotNote(UCI_EVENTS);
    MyCalendar.update(UCI_EVENTS, feedState);
  } catch (error) {
    UCI_EVENTS = [];
    feedState = 'error';
    MyCalendar.update(UCI_EVENTS, feedState, eventFeedError(error));
  }
}

MyCalendar.init(loadCalendarEvents);
loadCalendarEvents();
