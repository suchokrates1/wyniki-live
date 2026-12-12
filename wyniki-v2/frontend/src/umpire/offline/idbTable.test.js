import assert from 'node:assert/strict';
import test from 'node:test';
import { HistorySyncState } from './history.js';
import { openUmpireDb, UMPIRE_DB_VERSION } from './idbTable.js';

function createFakeIndexedDB() {
  const databases = new Map();

  function storeApi(db, name) {
    const store = db.stores[name];
    return {
      getAll() {
        const request = {};
        queueMicrotask(() => {
          request.result = Object.values(store.rows).map((row) => structuredClone(row));
          request.onsuccess?.();
        });
        return request;
      },
      put(row) {
        const request = {};
        const next = structuredClone(row);
        if (next.id == null) next.id = store.seq++;
        store.rows[next.id] = next;
        queueMicrotask(() => {
          request.result = next.id;
          request.onsuccess?.();
        });
        return request;
      },
      delete(id) {
        const request = {};
        delete store.rows[id];
        queueMicrotask(() => request.onsuccess?.());
        return request;
      },
      clear() {
        const request = {};
        store.rows = {};
        queueMicrotask(() => request.onsuccess?.());
        return request;
      },
      openCursor() {
        const request = {};
        const ids = Object.keys(store.rows);
        let index = 0;
        const emit = () => {
          if (index >= ids.length) {
            request.result = null;
            request.onsuccess?.();
            return;
          }
          const id = ids[index];
          index += 1;
          request.result = {
            get value() {
              return store.rows[id];
            },
            update(value) {
              const next = structuredClone(value);
              next.id = value.id;
              store.rows[id] = next;
            },
            continue() {
              emit();
            },
          };
          request.onsuccess?.();
        };
        queueMicrotask(emit);
        return request;
      },
    };
  }

  function wrap(db) {
    return {
      objectStoreNames: {
        contains(name) {
          return Boolean(db.stores[name]);
        },
      },
      createObjectStore(name) {
        db.stores[name] = { rows: {}, seq: 1 };
        return storeApi(db, name);
      },
      transaction(name) {
        return { objectStore: () => storeApi(db, name) };
      },
    };
  }

  return {
    open(name, version) {
      const request = {};
      queueMicrotask(() => {
        let db = databases.get(name);
        const oldVersion = db?.version || 0;
        if (!db) {
          db = { version: 0, stores: {} };
          databases.set(name, db);
        }
        request.result = wrap(db);
        if (oldVersion < version) {
          request.transaction = { objectStore: (storeName) => storeApi(db, storeName) };
          db.version = version;
          request.onupgradeneeded?.({ oldVersion, newVersion: version });
        }
        queueMicrotask(() => request.onsuccess?.());
      });
      return request;
    },
  };
}

test('opening the umpire database at version 2 keeps old history rows and marks them confirmed', async () => {
  const indexedDB = createFakeIndexedDB();
  const name = `umpire-migration-${Date.now()}`;
  const first = await openUmpireDb({ indexedDB, name, version: 1 });
  await first.history.put({
    clientMatchUuid: 'legacy',
    player1Name: 'Kowalski',
    player2Name: 'Nowak',
    player1Sets: 2,
    player2Sets: 1,
    startTime: 1_000,
  });
  await first.outbox.put({ clientMatchUuid: 'legacy', type: 'UPDATE', status: 'PENDING' });

  const second = await openUmpireDb({ indexedDB, name, version: UMPIRE_DB_VERSION });
  const history = await second.history.all();
  const outbox = await second.outbox.all();
  assert.equal(history.length, 1);
  assert.equal(history[0].clientMatchUuid, 'legacy');
  assert.equal(history[0].player1Sets, 2);
  assert.equal(history[0].player2Name, 'Nowak');
  assert.equal(history[0].syncState, HistorySyncState.CONFIRMED);
  assert.equal(outbox.length, 1);
  assert.equal(outbox[0].type, 'UPDATE');
});
