import assert from 'node:assert/strict';
import test from 'node:test';

import { installOffer, isIosSafari, needsIosHomeScreenForPush, shouldShowIosInstallHint } from './iosInstallHint.js';
import { applyUpdate, createUpdateSession, reloadOnControllerChange, SKIP_WAITING, watchForUpdate } from './swUpdate.js';

const IPHONE_SAFARI = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1';
const IPHONE_SAFARI_OLD = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.3 Mobile/15E148 Safari/604.1';
const IPHONE_CHROME = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/123.0 Mobile/15E148 Safari/604.1';
const IPHONE_CHROME_OLD = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/110.0 Mobile/15E148 Safari/604.1';
const IPHONE_CHROME_DESKTOP = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_13_5) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.0.0 Version/11.1.1 Safari/605.1.15';
const IPAD_SAFARI_OLD = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.3 Safari/605.1.15';
const ANDROID_CHROME = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0 Mobile Safari/537.36';
const IPADOS_SAFARI = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15';

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return {
    getItem: (key) => (key in data ? data[key] : null),
    setItem: (key, value) => { data[key] = String(value); },
  };
}

test('the install hint is for iOS Safari only', () => {
  assert.equal(isIosSafari(IPHONE_SAFARI), true);
  // iPadOS reports a Mac user agent, so touch points are the only tell.
  assert.equal(isIosSafari(IPADOS_SAFARI, 5), true);
  assert.equal(isIosSafari(IPADOS_SAFARI, 0), false);
  // The install banner is Safari's. Chrome on iOS is handled by the bell.
  assert.equal(isIosSafari(IPHONE_CHROME), false);
  // Android gets a real install prompt from the browser.
  assert.equal(isIosSafari(ANDROID_CHROME), false);
});

test('the hint stays away once installed or waved away', () => {
  const base = { userAgent: IPHONE_SAFARI, storage: memoryStorage() };
  assert.equal(shouldShowIosInstallHint(base), true);

  assert.equal(shouldShowIosInstallHint({ ...base, navigatorLike: { standalone: true } }), false);
  assert.equal(shouldShowIosInstallHint({ ...base, matchMedia: () => ({ matches: true }) }), false);
  assert.equal(
    shouldShowIosInstallHint({ ...base, storage: memoryStorage({ 'wyniki.iosInstallHintDismissed': '1' }) }),
    false,
  );
  assert.equal(shouldShowIosInstallHint({ ...base, userAgent: ANDROID_CHROME }), false);
});

const MAC_SAFARI = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15';
const FIREFOX = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0';

test('iOS browsers on 16.4 or newer are told to add the site before notifications', () => {
  const iphone = { userAgent: IPHONE_SAFARI };
  assert.equal(needsIosHomeScreenForPush(iphone), true);
  assert.equal(needsIosHomeScreenForPush({ ...iphone, navigatorLike: { standalone: true } }), false);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPADOS_SAFARI, maxTouchPoints: 5 }), true);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPHONE_CHROME }), true);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPHONE_CHROME_DESKTOP, maxTouchPoints: 5 }), true);
  assert.equal(needsIosHomeScreenForPush({ ...iphone, userAgent: IPHONE_CHROME, navigatorLike: { standalone: true } }), false);
  assert.equal(needsIosHomeScreenForPush({
    userAgent: IPHONE_SAFARI.replace('OS 17_4', 'OS 16_4').replace('Version/17.4', 'Version/16.4'),
  }), true);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPHONE_SAFARI_OLD }), false);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPHONE_CHROME_OLD }), false);
  assert.equal(needsIosHomeScreenForPush({ userAgent: IPAD_SAFARI_OLD, maxTouchPoints: 5 }), false);
  assert.equal(needsIosHomeScreenForPush({ userAgent: ANDROID_CHROME }), false);
  assert.equal(needsIosHomeScreenForPush({ userAgent: MAC_SAFARI, maxTouchPoints: 0 }), false);
});

test('the install hint is offered wherever a PWA can actually be installed', () => {
  const storage = memoryStorage();
  assert.equal(installOffer({ userAgent: IPHONE_SAFARI, storage }), 'ios');
  assert.equal(installOffer({ userAgent: ANDROID_CHROME, storage }), 'chromium');
  assert.equal(installOffer({ userAgent: ANDROID_CHROME, storage, hasNativePrompt: true }), 'native');
  assert.equal(installOffer({ userAgent: MAC_SAFARI, storage, maxTouchPoints: 0 }), 'mac');
  assert.equal(installOffer({ userAgent: IPHONE_CHROME, storage }), null);
  assert.equal(installOffer({ userAgent: FIREFOX, storage }), null);
  assert.equal(installOffer({
    userAgent: ANDROID_CHROME,
    storage: memoryStorage({ 'wyniki.iosInstallHintDismissed': '1' }),
  }), null);
});

function fakeRegistration() {
  const listeners = {};
  return {
    waiting: null,
    installing: null,
    addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); },
    removeEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
    emit: (type) => (listeners[type] || []).forEach((fn) => fn()),
  };
}

function fakeWorker() {
  const listeners = {};
  return {
    state: 'installing',
    posted: [],
    postMessage: (msg) => listeners.posted.push(msg),
    addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); },
    emit: (type) => (listeners[type] || []).forEach((fn) => fn()),
    _listeners: listeners,
  };
}

test('an update is announced once, and only when one is really waiting', () => {
  const registration = fakeRegistration();
  const worker = fakeWorker();

  let announced = 0;
  watchForUpdate(registration, () => { announced += 1; }, { controller: {} });

  registration.installing = worker;
  registration.emit('updatefound');
  worker.state = 'installing';
  worker.emit('statechange');
  assert.equal(announced, 0, 'still installing, nothing to offer yet');

  worker.state = 'installed';
  worker.emit('statechange');
  assert.equal(announced, 1);

  worker.emit('statechange');
  assert.equal(announced, 1, 'the reader is told once, not on every state change');
});

test('the very first install is not announced as an update', () => {
  const registration = fakeRegistration();
  const worker = fakeWorker();

  let announced = 0;
  // No controller: nothing was serving this page before, so this is a first install.
  watchForUpdate(registration, () => { announced += 1; }, { controller: null });
  registration.installing = worker;
  registration.emit('updatefound');
  worker.state = 'installed';
  worker.emit('statechange');

  assert.equal(announced, 0);
});

test('applying an update asks the waiting worker to take over', () => {
  const posted = [];
  applyUpdate({ waiting: { postMessage: (msg) => posted.push(msg) } });
  assert.deepEqual(posted, [{ type: SKIP_WAITING }]);

  assert.doesNotThrow(() => applyUpdate({ waiting: null }));
  assert.doesNotThrow(() => applyUpdate(null));
});

function fakeServiceWorker() {
  const listeners = {};
  return {
    addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); },
    fire: (type) => (listeners[type] || []).forEach((fn) => fn()),
  };
}

test('a first visit is not reloaded when the first worker claims the page', () => {
  // The controller changes on a first visit too, because the new worker calls
  // clients.claim(). Reloading then bounced every new reader once.
  const serviceWorker = fakeServiceWorker();
  const session = createUpdateSession();
  let reloads = 0;
  reloadOnControllerChange(serviceWorker, () => { reloads += 1; }, session);

  serviceWorker.fire('controllerchange');
  assert.equal(reloads, 0, 'nobody asked for an update, so nothing reloads');
});

test('the page reloads once, and only after the reader asked to refresh', () => {
  const serviceWorker = fakeServiceWorker();
  const session = createUpdateSession();
  let reloads = 0;
  reloadOnControllerChange(serviceWorker, () => { reloads += 1; }, session);

  applyUpdate({ waiting: { postMessage() {} } }, session);
  serviceWorker.fire('controllerchange');
  serviceWorker.fire('controllerchange');
  assert.equal(reloads, 1);
});
