/** Preview helpers for asking AI only about unclear import names. */

const EDIT_FIELDS = ['first_name', 'last_name', 'category', 'gender', 'country'];
const NAME_OR_STRUCTURE_WARNINGS = new Set([
  'Nie rozpoznano imienia i nazwiska',
  'Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska',
  'Niepewne imie lub nazwisko - sprawdz znaki lub liczbe slow',
]);
const DIRTY_NAME = /[\d@/():[\]]/;

export function nameLooksUnclear(firstName, lastName, name = '') {
  const combined = `${firstName || ''} ${lastName || ''}`.trim() || String(name || '').trim();
  if (!combined) return false;
  if (DIRTY_NAME.test(combined)) return true;
  return combined.split(/\s+/).length > 4;
}

export function playerNeedsAi(player) {
  const firstName = String(player?.first_name || '').trim();
  const lastName = String(player?.last_name || '').trim();
  if (!firstName || !lastName) return true;
  if (nameLooksUnclear(firstName, lastName, player?.name || '')) return true;
  const warnings = Array.isArray(player?.warnings) ? player.warnings : [];
  return warnings.some((warning) => NAME_OR_STRUCTURE_WARNINGS.has(String(warning || '').trim()));
}

export function importPreviewOffersAi(preview) {
  if (!preview?.ai_available) return false;
  return (preview.players || []).some((player) => playerNeedsAi(player));
}

export function skippedImportLinesText(skipped) {
  const lines = (skipped || []).filter((value) => Number(value) > 0);
  if (!lines.length) return '';
  return `Pominięto wiersze: ${lines.join(', ')}. Sprawdź, czy nie ma tam zawodników.`;
}

export function snapshotImportPlayers(players) {
  return (players || []).map((player) => ({
    line_number: player?.line_number,
    first_name: String(player?.first_name || ''),
    last_name: String(player?.last_name || ''),
    category: String(player?.category || ''),
    gender: String(player?.gender || ''),
    country: String(player?.country || ''),
  }));
}

/** Keep office edits: a field the person changed stays, even if AI suggests another value. */
export function mergeImportPreviewPlayers(currentPlayers, incomingPlayers, baselinePlayers) {
  const currentByLine = new Map((currentPlayers || []).map((player) => [player.line_number, player]));
  const baselineByLine = new Map((baselinePlayers || []).map((player) => [player.line_number, player]));
  const keptLines = new Set((currentPlayers || []).map((player) => player.line_number));

  return (incomingPlayers || [])
    .filter((player) => keptLines.has(player.line_number))
    .map((incoming) => {
      const current = currentByLine.get(incoming.line_number);
      const baseline = baselineByLine.get(incoming.line_number);
      if (!current) return incoming;
      const merged = { ...incoming };
      for (const field of EDIT_FIELDS) {
        const now = String(current[field] || '');
        const then = String(baseline?.[field] || '');
        if (now !== then) merged[field] = current[field];
      }
      merged.name = `${merged.first_name || ''} ${merged.last_name || ''}`.trim() || merged.name || '';
      return merged;
    });
}
