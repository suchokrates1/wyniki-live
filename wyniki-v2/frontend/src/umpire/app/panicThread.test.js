import assert from 'node:assert/strict';
import test from 'node:test';
import { createUmpireSettingsHistoryPanicSlice } from './settingsHistoryPanicSlice.js';

function panicApp(api) {
  const slice = createUmpireSettingsHistoryPanicSlice({ api, session: { getCourtSession: () => ({ courtId: 't9-3' }) } });
  return Object.assign(Object.create(slice), {
    dialog: 'panic',
    panicNote: 'brak piłek',
    panicStatus: '',
    panicToast: '',
    panicToken: null,
    panicMessages: [],
    panicReply: '',
    t: (key) => key,
  });
}

test('a sent help request stays open as a thread and shows the desk reply', async () => {
  const sent = [];
  const app = panicApp({
    sendPanic: async () => ({ ok: true, status: 200, data: { thread_token: 'tok' } }),
    readPanicThread: async () => ({
      ok: true,
      data: { messages: [{ direction: 'umpire', text: 'brak piłek' }, { direction: 'desk', text: 'Już idę' }] },
    }),
    sendPanicFollowUp: async (token, note) => {
      sent.push([token, note]);
      return { ok: true, data: { messages: [{ direction: 'umpire', text: note }] } };
    },
  });
  await app.confirmPanic();
  app.closePanicThread();
  assert.equal(app.panicToken, 'tok');
  assert.deepEqual(app.panicMessages, [{ direction: 'umpire', text: 'brak piłek' }]);
  assert.equal(app.panicAwaitingDesk(), true);

  await app.refreshPanicThread();
  assert.equal(app.panicAwaitingDesk(), false);
  assert.equal(app.panicAuthor(app.panicMessages[1]), 'panicDesk');

  app.panicReply = '  dziękuję  ';
  await app.sendPanicReply();
  assert.deepEqual(sent, [['tok', 'dziękuję']]);
  assert.equal(app.panicReply, '');
});

test('a test device gets no thread and the dialog closes as before', async () => {
  const app = panicApp({ sendPanic: async () => ({ ok: true, status: 200, data: { sent: 0, thread_token: null } }) });
  await app.confirmPanic();
  assert.equal(app.dialog, null);
  assert.equal(app.panicToast, 'panicSent');
});
