/* Where this site can be installed, and how to say so.
 *
 * iOS Safari has no install event, only the Share sheet. Chromium on Android
 * fires `beforeinstallprompt` and can install from our own button. macOS
 * Safari installs through the File menu. The install banner stays on Safari.
 * Since iOS 16.4 every browser on the phone can add a Home Screen web app
 * from the system Share sheet, and that app can receive push. The bell
 * covers that path, and stays quiet when the system is older than 16.4.
 */

export const STORAGE_KEY = 'wyniki.iosInstallHintDismissed';

/** iOS Safari, including iPadOS, which reports itself as a Mac with touch. */
export function isIosSafari(userAgent, maxTouchPoints = 0, platform = '') {
  const ua = String(userAgent || '');
  const iPadOs = /Macintosh/.test(ua) && Number(maxTouchPoints) > 1;
  if (!/iPhone|iPad|iPod/.test(ua) && !iPadOs && !/^iP/.test(String(platform))) return false;
  // The install banner names Safari. Chrome and the other iOS browsers are
  // covered by the notification bell, which uses the same Share sheet.
  return !/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua);
}

/** iPhone, iPod, iPad, and iPadOS, including Chrome and the other browsers there. */
export function isIosDevice(userAgent, maxTouchPoints = 0, platform = '') {
  const ua = String(userAgent || '');
  const iPadOs = /Macintosh/.test(ua) && Number(maxTouchPoints) > 1;
  return /iPhone|iPad|iPod/.test(ua) || iPadOs || /^iP/.test(String(platform));
}

/**
 * iOS version when the user agent still carries it. iPadOS Safari hides the OS
 * and reports a Mac, so the Safari Version token stands in. Chrome and the
 * other iOS browsers freeze that token (often 11.1.1) when the desktop site
 * is on, so it is not the OS. Null means the string does not say, not that
 * the phone is old.
 */
export function iosOsVersion(userAgent) {
  const ua = String(userAgent || '');
  const os = ua.match(/iPhone OS (\d+)[_.](\d+)/) || ua.match(/CPU OS (\d+)[_.](\d+)/);
  if (os) return { major: Number(os[1]), minor: Number(os[2]) };
  if (/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua)) return null;
  const safari = ua.match(/Version\/(\d+)\.(\d+)/);
  if (safari && /Macintosh|iPad/.test(ua)) {
    return { major: Number(safari[1]), minor: Number(safari[2]) };
  }
  return null;
}

/** Web Push for a Home Screen web app arrived in iOS 16.4. Unknown reads as new. */
export function iosHomeScreenPushAvailable(userAgent) {
  const version = iosOsVersion(userAgent);
  if (!version) return true;
  return version.major > 16 || (version.major === 16 && version.minor >= 4);
}

export function isStandalone(navigatorLike, matchMedia) {
  if (navigatorLike?.standalone) return true;
  try {
    return !!matchMedia?.('(display-mode: standalone)')?.matches;
  } catch {
    return false;
  }
}

/** A phone or tablet tab where push exists only after Add to Home Screen. */
export function needsIosHomeScreenForPush({
  userAgent,
  maxTouchPoints,
  platform,
  navigatorLike,
  matchMedia,
} = {}) {
  return isIosDevice(userAgent, maxTouchPoints, platform)
    && iosHomeScreenPushAvailable(userAgent)
    && !isStandalone(navigatorLike, matchMedia);
}

export function wasDismissed(storage) {
  try {
    return storage?.getItem(STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

export function rememberDismissed(storage) {
  try {
    storage?.setItem(STORAGE_KEY, '1');
  } catch {
    /* the hint simply comes back next time */
  }
}

/** Show the hint only on iOS Safari, not already installed, not waved away. */
export function shouldShowIosInstallHint({ userAgent, maxTouchPoints, platform, navigatorLike, matchMedia, storage }) {
  return installOffer({ userAgent, maxTouchPoints, platform, navigatorLike, matchMedia, storage }) === 'ios';
}

/**
 * How to offer installation, or null when this browser cannot install.
 * `native` means Chromium has already handed us `beforeinstallprompt`.
 * `chromium` means it can install, but the event has not arrived yet.
 */
export function installOffer({
  userAgent,
  maxTouchPoints,
  platform,
  navigatorLike,
  matchMedia,
  storage,
  hasNativePrompt = false,
}) {
  if (isStandalone(navigatorLike, matchMedia) || wasDismissed(storage)) return null;
  if (isIosSafari(userAgent, maxTouchPoints, platform)) return 'ios';
  const ua = String(userAgent || '');
  if (/CriOS|FxiOS|EdgiOS|OPiOS/.test(ua)) return null;
  if (/Firefox\//.test(ua)) return null;
  if (/Chrome|Chromium|Edg\/|SamsungBrowser|OPR\//.test(ua)) {
    return hasNativePrompt ? 'native' : 'chromium';
  }
  if (/Macintosh/.test(ua) && /Safari/.test(ua)) return 'mac';
  return null;
}
