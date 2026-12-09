import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficePlanningPopoverView, popoverPlacement } from './planningPopoverView.js';

const viewport = { width: 1280, height: 720 };

test('the bubble opens right of the match when there is room', () => {
  const place = popoverPlacement({ left: 200, right: 400, top: 300 }, { width: 320, height: 400 }, viewport);
  assert.equal(place.side, 'right');
  assert.equal(place.left, 410);
  assert.equal(place.top, 292);
});

test('the bubble flips left of a match near the right edge', () => {
  const place = popoverPlacement({ left: 900, right: 1100, top: 100 }, { width: 320, height: 300 }, viewport);
  assert.equal(place.side, 'left');
  assert.equal(place.left, 900 - 10 - 320);
});

test('the bubble stays on screen for a match low on the page', () => {
  const place = popoverPlacement({ left: 200, right: 400, top: 680 }, { width: 320, height: 500 }, viewport);
  assert.equal(place.top, 720 - 500 - 8);
  assert.ok(place.arrow <= 500 - 24);
  assert.ok(place.arrow >= 16);
});

test('a narrow screen keeps the bubble inside its margins', () => {
  const place = popoverPlacement({ left: 10, right: 300, top: 50 }, { width: 320, height: 200 }, { width: 400, height: 700 });
  assert.ok(place.left >= 8);
  assert.ok(place.left + 320 <= 400 - 8 || place.left === 8);
});

test('a click outside closes the bubble only when nothing is left unsaved', () => {
  const view = { ...createOfficePlanningPopoverView(), planningOpenCardId: 7, planningPopoverOpen: true, planningInspectorDirtyId: 7 };
  const outside = { target: { closest: () => null } };
  view.onPlanningPopoverOutside(outside);
  assert.equal(view.planningPopoverOpen, true);
  view.planningInspectorDirtyId = null;
  view.onPlanningPopoverOutside(outside);
  assert.equal(view.planningPopoverOpen, false);
});
