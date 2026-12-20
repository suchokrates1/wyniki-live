import { strict as assert } from 'node:assert';
import test from 'node:test';

import { createOfficeScheduleNotesView } from './scheduleNotesView.js';

function notesStub(overrides = {}) {
  return Object.assign(createOfficeScheduleNotesView(), {
    ot: (key, values) => (values ? `${key}:${JSON.stringify(values)}` : key),
    ...overrides,
  });
}

test('a preview with notes uses the summary that mentions them', () => {
  const view = notesStub({ scheduleNotesPreview: { count: 4, with_notes: 2 } });
  assert.equal(view.scheduleNotesSummaryText(), 'scheduleNotes.summaryWithNotes:{"count":4,"notes":2}');
});

test('a preview without notes uses the plain count', () => {
  const view = notesStub({ scheduleNotesPreview: { count: 3, with_notes: 0 } });
  assert.equal(view.scheduleNotesSummaryText(), 'scheduleNotes.summary:{"count":3}');
});

test('a preview with a zero count uses the empty summary', () => {
  const view = notesStub({ scheduleNotesPreview: { count: 0, with_notes: 0 } });
  assert.equal(view.scheduleNotesSummaryText(), 'scheduleNotes.summaryNone');
});

test('a missing preview uses the empty summary', () => {
  assert.equal(notesStub({ scheduleNotesPreview: null }).scheduleNotesSummaryText(), 'scheduleNotes.summaryNone');
  assert.equal(notesStub({ scheduleNotesPreview: undefined }).scheduleNotesSummaryText(), 'scheduleNotes.summaryNone');
});
