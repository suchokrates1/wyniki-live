const STORAGE_KEY = 'wyniki.lastRanking';
export const MAX_RANKING_AGE_MS = 7 * 24 * 60 * 60 * 1000;

export function saveRanking(storage, ranking, now = Date.now()) {
  if (!storage || !ranking) return false;
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify({ ranking, savedAt: now }));
    return true;
  } catch {
    return false;
  }
}

export function loadRanking(storage, now = Date.now(), maxAgeMs = MAX_RANKING_AGE_MS) {
  if (!storage) return null;
  try {
    const parsed = JSON.parse(storage.getItem(STORAGE_KEY) || 'null');
    const savedAt = Number(parsed?.savedAt);
    if (!parsed?.ranking || !Number.isFinite(savedAt) || savedAt > now) return null;
    if (now - savedAt > maxAgeMs) return null;
    return { ranking: parsed.ranking, savedAt };
  } catch {
    return null;
  }
}
