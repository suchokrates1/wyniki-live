/** Preview helpers for asking AI only about unclear import names. */

const EDIT_FIELDS = ['first_name', 'last_name', 'category', 'gender', 'country'];

export function playerNeedsAi(player) {
  const firstName = String(player?.first_name || '').trim();
  const lastName = String(player?.last_name || '').trim();
  if (!firstName || !lastName) return true;
  const warnings = Array.isArray(player?.warnings) ? player.warnings : [];
  return warnings.some((warning) => {
    const text = String(warning || '');
    return text.includes('imienia') || text.includes('nazwisk');
  });
}

export function importPreviewOffersAi(preview) {
  if (!preview?.ai_available) return false;
  return (preview.players || []).some((player) => playerNeedsAi(player));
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
