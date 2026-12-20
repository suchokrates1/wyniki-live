import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeKnockoutBoardView } from './knockoutBoardView.js';

function knockoutStub(overrides = {}) {
  return Object.assign(createOfficeKnockoutBoardView(), {
    officeKnockoutMatches: [],
    officeDisplayLabel: (name) => name,
    ...overrides,
  });
}

test('the active category matches by name', () => {
  const view = knockoutStub();
  view.officeKnockoutActiveCategory = () => ({ name: 'B2' });
  assert.equal(view.officeKnockoutCategoryIsActive({ name: 'B2' }), true);
  assert.equal(view.officeKnockoutCategoryIsActive({ name: 'B3' }), false);
});

test('a missing active category is not active', () => {
  const view = knockoutStub();
  view.officeKnockoutActiveCategory = () => null;
  assert.equal(view.officeKnockoutCategoryIsActive({ name: 'B2' }), false);
});

test('the board lists the active category or nothing', () => {
  const view = knockoutStub();
  view.officeKnockoutActiveCategory = () => ({ name: 'B2' });
  assert.deepEqual(view.officeKnockoutActiveCategories(), [{ name: 'B2' }]);
  view.officeKnockoutActiveCategory = () => null;
  assert.deepEqual(view.officeKnockoutActiveCategories(), []);
  view.officeKnockoutActiveCategory = () => undefined;
  assert.deepEqual(view.officeKnockoutActiveCategories(), []);
});
