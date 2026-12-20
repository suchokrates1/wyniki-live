import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficePlanningTemplateView } from './planningTemplateView.js';

function planningStub(overrides = {}) {
  return Object.assign(createOfficePlanningTemplateView(), {
    planningDropCell: 'c1|10:00',
    autoDragId: 'e1',
    planningDrawerCollapsed: false,
    planningEditRevision: 0,
    planningInspectorDirtyId: null,
    planningSchedule: [{ id: 1 }],
    autoProposal: null,
    planningMenuOpen: false,
    ot: (key) => key,
    autoGridTicks() {
      return [
        { time: '10:00', row: 2, label: true },
        { time: '10:15', row: 3, label: false },
        { time: '10:30', row: 4, label: true },
      ];
    },
    onAutoDropAt(courtId, time) { this.dropped = { courtId, time }; },
    autoEntryId(entry) { return entry?.schedule_id || entry?.id; },
    planningDrawerCategoryKey() { return this.drawerKey ?? ''; },
    autoIsUnplacedEntry(entry) { return Boolean(entry?.unplaced); },
    planningDraggedEntry() { return this.dragged; },
    trackPlanningInspector(id, el) { this.tracked = { id, el }; },
    placePlanningPopover() { this.placed = (this.placed || 0) + 1; },
    planningOpenCardId: 'card-1',
    ...overrides,
  });
}

test('only labelled grid ticks stay on the board', () => {
  assert.deepEqual(planningStub().autoLabeledGridTicks().map((tick) => tick.time), ['10:00', '10:30']);
});

test('an empty tick list stays empty', () => {
  assert.deepEqual(planningStub({ autoGridTicks() { return []; } }).autoLabeledGridTicks(), []);
});

test('a court without a name falls back to its id', () => {
  const view = planningStub();
  assert.equal(view.planningCourtLabel({ name: '1', kort_id: 'c1' }), '1');
  assert.equal(view.planningCourtLabel({ name: '', kort_id: 'c1' }), 'c1');
  assert.equal(view.planningCourtLabel({ kort_id: 'c2' }), 'c2');
});

test('dropping on a cell clears the drop marker and places the match', () => {
  const view = planningStub();
  view.dropPlanningOnCell({ courtId: 'c2', time: '11:00' });
  assert.equal(view.planningDropCell, null);
  assert.deepEqual(view.dropped, { courtId: 'c2', time: '11:00' });
});

test('dropping on a block uses the block court and time', () => {
  const view = planningStub();
  view.dropPlanningOnBlock({ courtId: 'c1', time: '12:00' });
  assert.equal(view.planningDropCell, null);
  assert.deepEqual(view.dropped, { courtId: 'c1', time: '12:00' });
});

test('ending a drag clears both drag markers', () => {
  const view = planningStub();
  view.endPlanningDrag();
  assert.equal(view.autoDragId, null);
  assert.equal(view.planningDropCell, null);
});

test('the drawer toggle names expand or collapse', () => {
  assert.equal(planningStub({ planningDrawerCollapsed: true }).planningDrawerToggleLabel(), 'planning.drawerExpand');
  assert.equal(planningStub({ planningDrawerCollapsed: false }).planningDrawerToggleLabel(), 'planning.collapse');
});

test('the drawer is a drop zone only while a placed match is dragged', () => {
  assert.equal(planningStub({ autoDragId: 'e1', dragged: { unplaced: false } }).planningDrawerDropzone(), true);
  assert.equal(planningStub({ autoDragId: 'e1', dragged: { unplaced: true } }).planningDrawerDropzone(), false);
  assert.equal(planningStub({ autoDragId: null, dragged: { unplaced: false } }).planningDrawerDropzone(), null);
});

test('a missing dragged entry is treated as placed', () => {
  const view = planningStub({
    autoDragId: 'e1',
    dragged: undefined,
    autoIsUnplacedEntry(entry) { return Boolean(entry?.unplaced); },
  });
  assert.equal(view.planningDrawerDropzone(), true);
});

test('the selected drawer tab matches the current category key', () => {
  const view = planningStub({ drawerKey: 'B2' });
  assert.equal(view.planningDrawerTabSelected({ key: 'B2' }), true);
  assert.equal(view.planningDrawerTabSelected({ key: 'B3' }), false);
  assert.equal(planningStub({ drawerKey: '' }).planningDrawerTabSelected({ key: '' }), true);
});

test('public notes on a card are trimmed, and missing notes become empty', () => {
  const view = planningStub();
  assert.equal(view.planningBlockNotes({ entry: { notes_public: '  Kort 2  ' } }), 'Kort 2');
  assert.equal(view.planningBlockNotes({ entry: { notes_public: '' } }), '');
  assert.equal(view.planningBlockNotes({ entry: {} }), '');
  assert.equal(view.planningBlockNotes({ entry: { notes_public: null } }), '');
});

test('editing the inspector bumps the revision and remembers the entry', () => {
  const view = planningStub();
  view.markPlanningInspectorDirty({ id: 9, schedule_id: 44 });
  assert.equal(view.planningEditRevision, 1);
  assert.equal(view.planningInspectorDirtyId, 44);
});

test('the inspector effect still reads the schedule and the proposal', () => {
  const view = planningStub();
  const seen = [];
  Object.defineProperty(view, 'planningSchedule', { get() { seen.push('schedule'); return []; } });
  Object.defineProperty(view, 'autoProposal', { get() { seen.push('proposal'); return null; } });
  const ticks = [];
  view.syncPlanningInspector({ id: 'popover' }, (fn) => ticks.push(fn));
  assert.deepEqual(view.tracked, { id: 'card-1', el: { id: 'popover' } });
  assert.deepEqual(seen, ['schedule', 'proposal']);
  assert.equal(ticks.length, 1);
  ticks[0]();
  assert.equal(view.placed, 1);
});

test('escape closes an open planning menu and returns focus', () => {
  const focused = [];
  const view = planningStub({ planningMenuOpen: true });
  view.closePlanningMenuOnEscape({ planningMoreButton: { focus() { focused.push('more'); } } });
  assert.equal(view.planningMenuOpen, false);
  assert.deepEqual(focused, ['more']);
});

test('escape leaves a closed planning menu alone', () => {
  const focused = [];
  const view = planningStub({ planningMenuOpen: false });
  view.closePlanningMenuOnEscape({ planningMoreButton: { focus() { focused.push('more'); } } });
  assert.equal(view.planningMenuOpen, false);
  assert.deepEqual(focused, []);
});
