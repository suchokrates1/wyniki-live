import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeLoginView } from './loginView.js';

function loginStub(overrides = {}) {
  return Object.assign(createOfficeLoginView(), {
    tournamentMeta: null,
    ot: (key) => key,
    ...overrides,
  });
}

test('an active tournament uses the group chip and the active label', () => {
  const view = loginStub({ tournamentMeta: { active: true } });
  assert.equal(view.officeTournamentActiveChipClass(), 'office-chip-group');
  assert.equal(view.officeTournamentActiveLabel(), 'login.activeTournament');
});

test('an inactive tournament uses the neutral chip and the preview label', () => {
  const view = loginStub({ tournamentMeta: { active: false } });
  assert.equal(view.officeTournamentActiveChipClass(), 'office-chip-neutral');
  assert.equal(view.officeTournamentActiveLabel(), 'login.inactivePreview');
});

test('a missing active flag is treated as inactive', () => {
  const view = loginStub({ tournamentMeta: {} });
  assert.equal(view.officeTournamentActiveChipClass(), 'office-chip-neutral');
  assert.equal(view.officeTournamentActiveLabel(), 'login.inactivePreview');
});

test('a missing tournament meta throws the same way the template did', () => {
  const view = loginStub({ tournamentMeta: null });
  assert.throws(() => view.officeTournamentActiveChipClass());
  assert.throws(() => view.officeTournamentActiveLabel());
});
