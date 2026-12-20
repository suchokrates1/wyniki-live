import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeGroupsTemplateView } from './groupsTemplateView.js';

function groupsStub(overrides = {}) {
  return Object.assign(createOfficeGroupsTemplateView(), {
    tournamentCategories: [],
    categorySetupOpen: false,
    planningCategoryFilterEnabled: true,
    planningGroupCount: 1,
    ot: (key) => key,
    officeDisplayLabel: (label) => label,
    autoCategoryMinutes: (cat) => cat.match_minutes || 40,
    planningSelectedCategoryIsDoubles() { return this.doubles === true; },
    ...overrides,
  });
}

test('inactive categories drop out of the groups list', () => {
  const view = groupsStub({
    tournamentCategories: [
      { id: 1, label: 'B2', is_active: 1, match_minutes: 40 },
      { id: 2, label: 'B3', is_active: 0, match_minutes: 30 },
      { id: 3, label: 'B4', match_minutes: 35 },
    ],
  });
  assert.deepEqual(view.planningActiveCategories().map((cat) => cat.label), ['B2', 'B4']);
});

test('an empty category list stays empty', () => {
  assert.deepEqual(groupsStub({ tournamentCategories: [] }).planningActiveCategories(), []);
});

test('a missing category list throws the same way the template did', () => {
  assert.throws(() => groupsStub({ tournamentCategories: undefined }).planningActiveCategories());
});

test('the collapsed summary joins active categories with their minutes', () => {
  const view = groupsStub({
    tournamentCategories: [
      { id: 1, label: 'B2', is_active: 1, match_minutes: 40 },
      { id: 2, label: 'B3', is_active: 0, match_minutes: 30 },
    ],
  });
  assert.equal(view.planningCategoriesSummary(), 'B2 40 planning.min');
});

test('an empty active list yields an empty summary', () => {
  assert.equal(groupsStub({ tournamentCategories: [] }).planningCategoriesSummary(), '');
});

test('the categories panel is ready only after setup is closed', () => {
  assert.equal(groupsStub({ tournamentCategories: [{ id: 1 }], categorySetupOpen: false }).planningCategoriesReady(), true);
  assert.equal(groupsStub({ tournamentCategories: [{ id: 1 }], categorySetupOpen: true }).planningCategoriesReady(), false);
  assert.equal(groupsStub({ tournamentCategories: [], categorySetupOpen: false }).planningCategoriesReady(), 0);
});

test('setup fields show only while setup is open and categories exist', () => {
  assert.equal(groupsStub({ tournamentCategories: [{ id: 1 }], categorySetupOpen: true }).planningCategorySetupFieldsOpen(), 1);
  assert.equal(groupsStub({ tournamentCategories: [{ id: 1 }], categorySetupOpen: false }).planningCategorySetupFieldsOpen(), false);
  assert.equal(groupsStub({ tournamentCategories: [], categorySetupOpen: true }).planningCategorySetupFieldsOpen(), 0);
});

test('the assign button names singles or doubles and one group or many', () => {
  assert.equal(groupsStub({ doubles: false, planningGroupCount: 1 }).planningAssignGroupsLabel(), 'planning.assignAll');
  assert.equal(groupsStub({ doubles: false, planningGroupCount: 3 }).planningAssignGroupsLabel(), 'planning.autoAssign');
  assert.equal(groupsStub({ doubles: true, planningGroupCount: 1 }).planningAssignGroupsLabel(), 'planning.assignAllTeams');
  assert.equal(groupsStub({ doubles: true, planningGroupCount: 2 }).planningAssignGroupsLabel(), 'planning.autoAssignTeams');
});

test('a missing group count is treated as one group', () => {
  assert.equal(groupsStub({ doubles: false, planningGroupCount: '' }).planningAssignGroupsLabel(), 'planning.assignAll');
  assert.equal(groupsStub({ doubles: false, planningGroupCount: null }).planningAssignGroupsLabel(), 'planning.assignAll');
});

test('the pool filter buttons swap the selected colours', () => {
  const on = groupsStub({ planningCategoryFilterEnabled: true });
  assert.equal(on.planningCategoryFilterOnClass(), 'bg-emerald-600 text-white');
  assert.equal(on.planningCategoryFilterOffClass(), 'bg-white text-slate-600 hover:bg-slate-50');
  const off = groupsStub({ planningCategoryFilterEnabled: false });
  assert.equal(off.planningCategoryFilterOnClass(), 'bg-white text-slate-600 hover:bg-slate-50');
  assert.equal(off.planningCategoryFilterOffClass(), 'bg-emerald-600 text-white');
});
