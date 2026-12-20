import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeHeaderView } from './headerView.js';

function headerStub(overrides = {}) {
  return Object.assign(createOfficeHeaderView(), {
    tournamentMeta: null,
    dashboard: null,
    activeTab: 'groups',
    officeRailResting: false,
    opened: [],
    ot: (key) => key,
    officeViewItems() {
      return [
        { id: 'planning', label: 'plan' },
        { id: 'history', label: 'history' },
        { id: 'quickinfo', label: 'quick' },
        { id: 'streams', label: 'streams' },
        { id: 'draws', label: 'draws' },
      ];
    },
    openOfficeView(view) { this.opened.push(view); },
    loadDashboard() { this.dashboardLoads = (this.dashboardLoads || 0) + 1; },
    officeViewUsesPlanningData() { return this.usesPlanning === true; },
    loadOfficePlanningData() { this.planningLoads = (this.planningLoads || 0) + 1; },
    officePathNext() { return this.next; },
    ...overrides,
  });
}

test('the tournament name prefers meta, then the dashboard, then the default title', () => {
  assert.equal(headerStub({ tournamentMeta: { name: 'Turniej Probny D4A' } }).officeTournamentDisplayName(), 'Turniej Probny D4A');
  assert.equal(headerStub({ dashboard: { tournament: { name: 'Z pulpitu' } } }).officeTournamentDisplayName(), 'Z pulpitu');
  assert.equal(headerStub().officeTournamentDisplayName(), 'hero.defaultTitle');
  assert.equal(headerStub({ tournamentMeta: { name: '' }, dashboard: { tournament: { name: '' } } }).officeTournamentDisplayName(), 'hero.defaultTitle');
});

test('a missing dashboard tournament still falls back to the default title', () => {
  assert.equal(headerStub({ dashboard: {} }).officeTournamentDisplayName(), 'hero.defaultTitle');
  assert.equal(headerStub({ dashboard: { tournament: null } }).officeTournamentDisplayName(), 'hero.defaultTitle');
});

test('the current path step is marked active and as the current page', () => {
  const view = headerStub({ activeTab: 'groups' });
  assert.deepEqual(view.officeRailStepClass({ state: 'current', view: 'groups' }), ['is-current', 'is-active']);
  assert.equal(view.officeRailStepCurrent({ view: 'groups' }), 'page');
  assert.deepEqual(view.officeRailStepClass({ state: 'todo', view: 'planning' }), ['is-todo', '']);
  assert.equal(view.officeRailStepCurrent({ view: 'planning' }), null);
});

test('a missing step view is not the current page', () => {
  const view = headerStub({ activeTab: 'groups' });
  assert.equal(view.officeRailStepCurrent({}), null);
  assert.deepEqual(view.officeRailStepClass({ state: 'todo' }), ['is-todo', '']);
});

test('opening a rail view from a mouse click rests the rail', () => {
  const view = headerStub();
  view.openOfficeRailView('history', { detail: 1 });
  assert.deepEqual(view.opened, ['history']);
  assert.equal(view.officeRailResting, true);
});

test('opening a rail view from the keyboard leaves the rail unrested', () => {
  const view = headerStub();
  view.openOfficeRailView('history', { detail: 0 });
  assert.deepEqual(view.opened, ['history']);
  assert.equal(view.officeRailResting, false);
});

test('the tool rail keeps history, quick info and streams', () => {
  assert.deepEqual(headerStub().officeRailToolItems().map((item) => item.id), ['history', 'quickinfo', 'streams']);
});

test('an empty view list yields no tool items', () => {
  assert.deepEqual(headerStub({ officeViewItems() { return []; } }).officeRailToolItems(), []);
});

test('the current tool is marked active and as the current page', () => {
  const view = headerStub({ activeTab: 'streams' });
  assert.deepEqual(view.officeRailToolClass({ id: 'streams' }), { 'is-active': true });
  assert.equal(view.officeRailToolCurrent({ id: 'streams' }), 'page');
  assert.deepEqual(view.officeRailToolClass({ id: 'history' }), { 'is-active': false });
  assert.equal(view.officeRailToolCurrent({ id: 'history' }), null);
});

test('refresh loads planning data only when the open view uses it', () => {
  const withPlanning = headerStub({ usesPlanning: true });
  withPlanning.refreshOfficeDashboard();
  assert.equal(withPlanning.dashboardLoads, 1);
  assert.equal(withPlanning.planningLoads, 1);

  const withoutPlanning = headerStub({ usesPlanning: false });
  withoutPlanning.refreshOfficeDashboard();
  assert.equal(withoutPlanning.dashboardLoads, 1);
  assert.equal(withoutPlanning.planningLoads, undefined);
});

test('path chips are an empty list when the next step is missing', () => {
  assert.deepEqual(headerStub({ next: null }).officePathNextChips(), []);
  assert.deepEqual(headerStub({ next: {} }).officePathNextChips(), []);
  assert.deepEqual(headerStub({ next: { chips: ['B2'] } }).officePathNextChips(), ['B2']);
});

test('the path button shows for an action or for another view', () => {
  assert.equal(headerStub({ next: { action: 'confirmAllDraws', view: 'draws' } }).officePathNextShowsCta(), 'confirmAllDraws');
  assert.equal(headerStub({ activeTab: 'groups', next: { view: 'planning' } }).officePathNextShowsCta(), true);
  assert.equal(headerStub({ activeTab: 'groups', next: { view: 'groups' } }).officePathNextShowsCta(), false);
  assert.equal(headerStub({ next: null }).officePathNextShowsCta(), undefined);
});
