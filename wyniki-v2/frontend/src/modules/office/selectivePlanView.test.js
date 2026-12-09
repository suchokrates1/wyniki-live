import { strict as assert } from 'node:assert';
import test from 'node:test';

import {
  createOfficeSelectivePlanView,
  selectiveCategories,
  selectiveCategoryRoot,
  selectiveRequest,
} from './selectivePlanView.js';

const schedule = [
  { id: 1, category_name: 'B3 Kobiety — Grupa A', status: 'draft' },
  { id: 2, category_name: 'B3 Kobiety — Grupa B', status: 'published' },
  { id: 3, category_name: 'B1 Mężczyźni', status: 'completed', match_id: 9 },
  { id: 4, category_name: 'B10 Open', status: 'draft' },
  { id: 5, category_name: 'B2 Mężczyźni', status: 'draft' },
];

function viewStub(overrides = {}) {
  const view = createOfficeSelectivePlanView();
  return Object.assign(view, {
    planningSchedule: schedule,
    autoCourts: [{ kort_id: 'c1', name: '1' }, { kort_id: 'c2', name: '2' }, { kort_id: 'c3', name: '3' }],
    autoConfig: {},
    autoDayDate: '2026-06-10',
    ot: (key, vars) => (vars ? `${key}:${JSON.stringify(vars)}` : key),
    generated: [],
    async autoGenerate(mode, extra) { this.generated.push({ mode, extra }); },
  }, overrides);
}

test('category root drops the group or phase suffix', () => {
  assert.equal(selectiveCategoryRoot('B4 Men — Grupa A — Finał'), 'B4 Men');
  assert.equal(selectiveCategoryRoot(''), '');
});

test('only categories with open matches are offered, numbers in natural order', () => {
  assert.deepEqual(selectiveCategories(schedule), [
    { label: 'B2 Mężczyźni', count: 1 },
    { label: 'B3 Kobiety', count: 2 },
    { label: 'B10 Open', count: 1 },
  ]);
});

test('kept courts are sent for chosen categories only', () => {
  const body = selectiveRequest(['B3 Kobiety', 'B3 Kobiety'], { 'B3 Kobiety': ['c2'], 'B2 Mężczyźni': ['c1'] });
  assert.deepEqual(body, { categories: ['B3 Kobiety'], category_court_ids: { 'B3 Kobiety': ['c2'] } });
});

test('opening restores the saved choice and drops courts the tournament no longer has', () => {
  const view = viewStub({
    autoConfig: { selective_plan: { categories: ['B3 Kobiety', 'Gone'], category_court_ids: { 'B3 Kobiety': ['c2', 'c9'] } } },
  });
  view.openSelectivePlan();
  assert.equal(view.selectivePlanOpen, true);
  assert.deepEqual(view.selectivePlanChosen, ['B3 Kobiety']);
  assert.deepEqual(view.selectivePlanCourts['B3 Kobiety'], ['c2']);
});

test('court toggles keep court order and the summary names them', () => {
  const view = viewStub();
  view.openSelectivePlan();
  view.selectivePlanToggleCourt('B3 Kobiety', 'c3', true);
  view.selectivePlanToggleCourt('B3 Kobiety', 'c1', true);
  assert.deepEqual(view.selectivePlanCourts['B3 Kobiety'], ['c1', 'c3']);
  assert.equal(view.selectivePlanCourtSummary('B3 Kobiety'), '1, 3');
  assert.equal(view.selectivePlanCourtSummary('B2 Mężczyźni'), 'planning.selectiveAnyCourt');
});

test('submitting without a category asks for one and generates nothing', async () => {
  const view = viewStub();
  view.openSelectivePlan();
  await view.submitSelectivePlan();
  assert.equal(view.selectivePlanError, 'planning.selectiveNoneChosen');
  assert.equal(view.generated.length, 0);
});

test('submitting generates a proposal for the chosen categories and range', async () => {
  const view = viewStub();
  view.openSelectivePlan();
  view.selectivePlanToggleAll(true);
  assert.equal(view.selectivePlanMatchCount(), 4);
  view.selectivePlanToggle('B10 Open', false);
  view.selectivePlanToggleCourt('B2 Mężczyźni', 'c2', true);
  view.selectivePlanMode = 'all';
  await view.submitSelectivePlan();
  assert.equal(view.selectivePlanOpen, false);
  assert.deepEqual(view.generated, [{
    mode: 'all',
    extra: { categories: ['B2 Mężczyźni', 'B3 Kobiety'], category_court_ids: { 'B2 Mężczyźni': ['c2'] } },
  }]);
});

test('a proposed match may not sit on a kept match', () => {
  const view = {
    ...createOfficeSelectivePlanView(),
    autoIsPreview: () => true,
    autoEntryId: (entry) => entry.schedule_id || entry.id,
    autoTimeMinutes: (value) => { const [h, m] = String(value).split(':').map(Number); return h * 60 + m; },
    autoEntryMinutes: () => 60,
    autoProposal: [{ schedule_id: 2, court_id: 't1-1', day_date: '2026-12-09', scheduled_time: '10:30' }],
    planningSchedule: [
      { id: 1, court_id: 't1-1', day_date: '2026-12-09', scheduled_time: '10:00' },
      { id: 2, court_id: 't1-1', day_date: '2026-12-09', scheduled_time: '14:00' },
    ],
  };
  assert.equal(view.autoKeptClash(view.autoProposal[0])?.id, 1);
  assert.equal(view.autoKeptClash({ ...view.autoProposal[0], scheduled_time: '11:00' }), null);
  assert.equal(view.autoKeptClash({ ...view.autoProposal[0], court_id: 't1-2' }), null);
});
