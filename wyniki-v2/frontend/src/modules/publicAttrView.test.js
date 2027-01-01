import assert from 'node:assert/strict';
import test from 'node:test';
import { TRANSLATIONS } from '../i18n/translations.js';
import { createPublicAttrView } from './publicAttrView.js';
import { createHistoryView } from './historyView.js';
import { createSeriesMarkView } from './seriesMark.js';
import { createPlayersView } from './playersView.js';
import { createCrossLinksView } from './crossLinksView.js';
import { createScheduleShiftView } from './scheduleShiftView.js';
import { createScheduleView } from './scheduleView.js';
import { createFinalPlacingsView } from './finalPlacings.js';
import { createPwaPushData } from './pwaShellView.js';

function plApp(extra = {}) {
  return {
    lang: 'pl',
    darkMode: false,
    lastUpdate: null,
    tr() { return TRANSLATIONS.pl; },
    locale() { return 'pl-PL'; },
    uiText() { return TRANSLATIONS.pl.ui || {}; },
    ...createPublicAttrView(),
    ...createHistoryView(),
    ...createSeriesMarkView(),
    ...createPlayersView(),
    ...createCrossLinksView(),
    ...createScheduleView(),
    ...createScheduleShiftView(),
    ...createFinalPlacingsView(),
    ...extra,
  };
}

test('the document chrome keeps the current title and language fallbacks', () => {
  const view = plApp();
  const previous = globalThis.document;
  globalThis.document = { title: '', documentElement: { lang: '' } };
  try {
    view.syncPublicDocumentChrome();
    assert.equal(document.title, 'blindtennis.app - live scores');
    assert.equal(document.documentElement.lang, TRANSLATIONS.pl.htmlLang || 'pl');

    view.tr = () => ({});
    view.lang = '';
    view.syncPublicDocumentChrome();
    assert.equal(document.title, 'blindtennis.app - live scores');
    assert.equal(document.documentElement.lang, 'pl');

    view.lang = 'de';
    view.syncPublicDocumentChrome();
    assert.equal(document.documentElement.lang, 'de');
  } finally {
    globalThis.document = previous;
  }
});

test('the dark-mode button label matches the nested tooltip expression', () => {
  const view = plApp();
  const current = (darkMode, tr) => darkMode
    ? (tr.darkModeTooltip?.light || 'Zmień na tryb jasny')
    : (tr.darkModeTooltip?.dark || 'Zmień na tryb ciemny');
  assert.equal(view.darkModeToggleLabel(), current(false, TRANSLATIONS.pl));
  view.darkMode = true;
  assert.equal(view.darkModeToggleLabel(), current(true, TRANSLATIONS.pl));
  view.tr = () => ({});
  view.darkMode = false;
  assert.equal(view.darkModeToggleLabel(), current(false, {}));
  view.darkMode = true;
  assert.equal(view.darkModeToggleLabel(), current(true, {}));
});

test('the live history empty text keeps both translation fallbacks', () => {
  const view = plApp();
  const current = (tr) => tr.history?.noMatchesActive || tr.tournamentHistory?.noMatches || 'Brak meczow w tym turnieju';
  assert.equal(view.liveHistoryEmptyText(), current(TRANSLATIONS.pl));
  view.tr = () => ({ history: {}, tournamentHistory: { noMatches: 'None' } });
  assert.equal(view.liveHistoryEmptyText(), current({ history: {}, tournamentHistory: { noMatches: 'None' } }));
  view.tr = () => ({});
  assert.equal(view.liveHistoryEmptyText(), current({}));
});

test('a tournament card aria-label keeps every optional piece', () => {
  const view = plApp();
  const current = (t) => t.name + (view.seriesOf(t) ? ', ' + view.seriesLine(view.seriesOf(t)) : '') + (t.location ? ', ' + t.location : '') + ', ' + view.formatScheduleDate(t.start_date);
  const series = { name: 'Example Tour', tier: '' };
  const full = { name: 'Open', series: [series], location: 'Hall', start_date: '2026-05-01' };
  const bare = { name: 'Open' };
  assert.equal(view.tournamentCardAria(full), current(full));
  assert.equal(view.tournamentCardAria(bare), current(bare));
  assert.equal(view.tournamentCardAria({}), current({}));
  assert.throws(() => view.tournamentCardAria(null));
});

test('court summary ids and the next-match estimate keep missing pieces', () => {
  const view = plApp({
    courtNext() { return this._next; },
    scheduleShiftLabel(match) { return match?.time_shift_minutes == null ? '' : String(match.time_shift_minutes); },
  });
  assert.equal(view.courtSummaryId('3'), 'k' + '3' + '-summary');
  assert.equal(view.courtSummaryId(''), 'k' + '' + '-summary');
  assert.equal(view.courtSummaryId(null), 'k' + null + '-summary');
  assert.equal(view.courtSummaryId(undefined), 'k' + undefined + '-summary');

  view._next = { estimated_time: '10:30', time_shift_minutes: 15 };
  const current = (courtId) => ' ' + view.courtNext(courtId).estimated_time + ' (' + view.scheduleShiftLabel(view.courtNext(courtId)) + ')';
  assert.equal(view.courtNextEstimateText('1'), current('1'));
  view._next = {};
  assert.equal(view.courtNextEstimateText('1'), current('1'));
  view._next = null;
  assert.throws(() => view.courtNextEstimateText('1'));
});

test('schedule attribute helpers keep the template concatenations', () => {
  const view = plApp();
  const match = { day_date: '2026-05-01', scheduled_time: '09:00', estimated_time: '09:20', time_shift_minutes: 20 };
  assert.equal(view.scheduleDateTime(match, 'scheduled_time'), match.day_date + 'T' + match.scheduled_time);
  assert.equal(view.scheduleDateTime(match, 'estimated_time'), match.day_date + 'T' + match.estimated_time);
  assert.equal(view.scheduleDateTime({}, 'scheduled_time'), undefined + 'T' + undefined);
  assert.throws(() => view.scheduleDateTime(null, 'scheduled_time'));
  assert.equal(view.scheduleShiftParen(match), '(' + view.scheduleShiftLabel(match) + ')');
  assert.equal(view.scheduleShiftParen({}), '(' + view.scheduleShiftLabel({}) + ')');
  assert.equal(view.scheduleShiftParen(null), '(' + view.scheduleShiftLabel(null) + ')');

  view.scheduleLink = (row, scope) => row?.link ? { kind: row.link, href: '#' } : null;
  view.scheduleLinkText = (link) => link?.kind === 'live' ? 'Live' : 'Result';
  const live = { link: 'live' };
  const result = { link: 'result' };
  const currentGo = (row, scope) => view.scheduleLink(row, scope).kind === 'live' ? '· ' + view.scheduleLinkText(view.scheduleLink(row, scope)) + ' ›' : '›';
  assert.equal(view.scheduleLinkGoText(live, 'live'), currentGo(live, 'live'));
  assert.equal(view.scheduleLinkGoText(result, 'tournament'), currentGo(result, 'tournament'));

  const day = { date: '2026-05-01', groups: [{ id: 'c1', title: 'Court 1' }, { id: 'c2', title: 'Court 2' }] };
  view.scheduleSelectedGroups = {};
  view.scheduleSortMode = 'court';
  assert.equal(view.scheduleGroupIsActive(day, day.groups[0]), view.scheduleActiveGroupId(day) === day.groups[0].id);
  assert.equal(view.scheduleGroupIsActive(day, day.groups[1]), view.scheduleActiveGroupId(day) === day.groups[1].id);
  assert.equal(view.scheduleGroupTabIndex(day, day.groups[0]), view.scheduleActiveGroupId(day) === day.groups[0].id ? 0 : -1);
  assert.equal(view.scheduleGroupTabIndex(day, day.groups[1]), view.scheduleActiveGroupId(day) === day.groups[1].id ? 0 : -1);
  assert.throws(() => view.scheduleGroupIsActive(day, null));
  assert.equal(view.scheduleGroupCaption(day, day.groups[0]), view.formatScheduleDate(day.date) + ', ' + day.groups[0].title);
  assert.equal(view.scheduleGroupCaption({}, {}), view.formatScheduleDate(undefined) + ', ' + undefined);
  assert.throws(() => view.scheduleGroupCaption(null, null));

  const category = { name: 'B1 Men' };
  assert.equal(
    view.tournamentScheduleCatId(day, category),
    'tournament-schedule-cat-' + day.date + '-' + category.name.replace(/\s+/g, '-'),
  );
  assert.throws(() => view.tournamentScheduleCatId({}, {}));
  assert.throws(() => view.tournamentScheduleCatId(null, category));
  view.translateCategory = (name) => name || '';
  assert.equal(
    view.tournamentScheduleCaption(day, category),
    view.formatScheduleDate(day.date) + ', ' + view.translateCategory(category.name),
  );
});

test('a final-placing row key keeps missing category and name', () => {
  const view = plApp();
  assert.equal(view.finalPlacingRowKey({ category: 'B1' }, { name: 'Alex' }), 'fr-' + 'B1' + '-' + 'Alex');
  assert.equal(view.finalPlacingRowKey({}, {}), 'fr-' + undefined + '-' + undefined);
  assert.throws(() => view.finalPlacingRowKey(null, null));
});

test('the push chip remove label joins the verb and the loop name', () => {
  const push = createPwaPushData();
  push.lang = 'pl';
  assert.equal(push.pushRemoveAria('Alex'), push.pwaText().pushRemove + ' ' + 'Alex');
  assert.equal(push.pushRemoveAria(''), push.pwaText().pushRemove + ' ' + '');
  assert.equal(push.pushRemoveAria(null), push.pwaText().pushRemove + ' ' + null);
  assert.equal(push.pushRemoveAria(undefined), push.pwaText().pushRemove + ' ' + undefined);
});
