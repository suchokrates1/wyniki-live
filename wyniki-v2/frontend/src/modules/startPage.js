/** Where the bare address opens, once, after the first public data. */

export function decideStartPage({
  hash = '',
  firstDataArrived = false,
  visitorChose = false,
  alreadyDecided = false,
  serverUnreachable = false,
  hasActiveTournament = false,
  hasRanking = false,
} = {}) {
  if (alreadyDecided || visitorChose) return null;
  if (String(hash || '').replace(/^#/, '')) return null;
  if (!firstDataArrived) return null;
  if (serverUnreachable) return null;
  if (hasActiveTournament) return 'live';
  if (hasRanking) return 'ranking';
  return 'tournaments';
}
