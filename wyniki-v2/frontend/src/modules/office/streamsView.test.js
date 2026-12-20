import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeStreamsView } from './streamsView.js';

function streamsStub(overrides = {}) {
  return Object.assign(createOfficeStreamsView(), {
    ot: (key) => key,
    ...overrides,
  });
}

test('a court label prefers the name and falls back to the id', () => {
  const view = streamsStub();
  assert.equal(view.streamCourtLabel({ name: '1', kort_id: 'c1' }), '1');
  assert.equal(view.streamCourtLabel({ name: '', kort_id: 'c1' }), 'c1');
  assert.equal(view.streamCourtLabel({ kort_id: 'c2' }), 'c2');
});

test('a missing court throws the same way the template did', () => {
  assert.throws(() => streamsStub().streamCourtLabel(undefined));
});

test('the stream url label joins the court and the day', () => {
  const view = streamsStub();
  assert.equal(view.streamCourtUrlLabel({ name: '1', kort_id: 'c1' }, '2026-10-04'), 'streams.urlLabel — 1 — 2026-10-04');
  assert.equal(view.streamCourtUrlLabel({ kort_id: 'c2' }, ''), 'streams.urlLabel — c2 — ');
});
