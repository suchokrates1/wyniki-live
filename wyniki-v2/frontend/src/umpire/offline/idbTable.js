import { HistorySyncState } from './history.js';

export const UMPIRE_DB_VERSION = 2;

/** Old history rows have no syncState. Keep them, and never offer them to reconcile. */
export function stampConfirmedHistory(row) {
  if (!row || row.syncState) return row;
  return { ...row, syncState: HistorySyncState.CONFIRMED };
}

export function openUmpireDb({
  indexedDB = globalThis.indexedDB,
  name = 'umpire-pwa',
  version = UMPIRE_DB_VERSION,
} = {}) {
  if (!indexedDB) return Promise.reject(new Error('indexedDB unavailable'));

  return new Promise((resolve, reject) => {
    const request = indexedDB.open(name, version);
    request.onupgradeneeded = (event) => {
      const db = request.result;
      const tx = request.transaction;
      if (!db.objectStoreNames.contains('outbox')) {
        db.createObjectStore('outbox', { keyPath: 'id', autoIncrement: true });
      }
      if (!db.objectStoreNames.contains('history')) {
        db.createObjectStore('history', { keyPath: 'id', autoIncrement: true });
      }
      const oldVersion = event?.oldVersion || 0;
      if (oldVersion >= 1 && oldVersion < 2) {
        migrateHistoryStore(tx.objectStore('history'));
      }
    };
    request.onsuccess = () => {
      const db = request.result;
      resolve({
        outbox: createIdbTable(db, 'outbox'),
        history: createIdbTable(db, 'history'),
      });
    };
    request.onerror = () => reject(request.error);
  });
}

function migrateHistoryStore(store) {
  const request = store.openCursor();
  request.onsuccess = () => {
    const cursor = request.result;
    if (!cursor) return;
    const next = stampConfirmedHistory(cursor.value);
    if (next !== cursor.value) cursor.update(next);
    cursor.continue();
  };
}

function createIdbTable(db, storeName) {
  function tx(mode) {
    return db.transaction(storeName, mode).objectStore(storeName);
  }

  return {
    all() {
      return new Promise((resolve, reject) => {
        const request = tx('readonly').getAll();
        request.onsuccess = () => resolve(request.result || []);
        request.onerror = () => reject(request.error);
      });
    },
    put(row) {
      return new Promise((resolve, reject) => {
        const request = tx('readwrite').put(row);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    },
    delete(id) {
      return new Promise((resolve, reject) => {
        const request = tx('readwrite').delete(id);
        request.onsuccess = () => resolve();
        request.onerror = () => reject(request.error);
      });
    },
    clear() {
      return new Promise((resolve, reject) => {
        const request = tx('readwrite').clear();
        request.onsuccess = () => resolve();
        request.onerror = () => reject(request.error);
      });
    },
  };
}
