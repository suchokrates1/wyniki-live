import { getKnockoutPlaceNumber, isFinalPhase, isSemifinalPhase, knockoutSlotWinner } from './bracket.js';
import { isPendingCompetitorName } from '../shared/labelDisplay.js';

// Semifinals finished, and the draw has no match for 3rd. The losers are the
// pair that match would have been. Their group table puts one 3rd and the other 4th.

const TIE_BREAKS = {
  wins_sets_games: ['set_diff', 'game_diff'],
  wins_h2h_sets_games: ['h2h', 'set_diff', 'game_diff'],
  itf: ['h2h_pair', 'set_pct', 'game_pct'],
};

const MEDALS = [
  { medal: '🥇', cls: 'bt-podium-item--gold', place: '1.' },
  { medal: '🥈', cls: 'bt-podium-item--silver', place: '2.' },
  { medal: '🥉', cls: 'bt-podium-item--bronze', place: '3.' },
];

function decided(name) {
  const text = String(name || '').trim();
  return Boolean(text) && !isPendingCompetitorName(text);
}

function isSide(phase) {
  return /consolation|pocieszenie|\d+\s*[-–]\s*\d+/i.test(String(phase || ''));
}

function awardsThird(phase) {
  const place = getKnockoutPlaceNumber(phase);
  if (place === 2 || place === 3) return true;
  return /(?:^|\s)(third|3rd|trzecie)(?:\s|$)/i.test(String(phase || ''));
}

function loserOf(slot) {
  const winner = knockoutSlotWinner(slot);
  if (!decided(winner) || !decided(slot?.player1) || !decided(slot?.player2)) return '';
  if (winner === slot.player1) return slot.player2;
  if (winner === slot.player2) return slot.player1;
  return '';
}

function share(won, lost) {
  const total = (Number(won) || 0) + (Number(lost) || 0);
  return total ? (Number(won) || 0) / total : 0;
}

function tieValue(criterion, row, level, results) {
  if (criterion === 'h2h' || criterion === 'h2h_pair') {
    return results.filter((result) => result.winner === row.name && level.has(result.player_a) && level.has(result.player_b)).length;
  }
  if (criterion === 'set_pct') return share(row.sets_won, row.sets_lost);
  if (criterion === 'game_pct') return share(row.games_won, row.games_lost);
  return Number(row[criterion]) || 0;
}

function split(block, criteria, results) {
  if (block.length < 2) return block;
  const level = new Set(block.map((row) => row.name));
  for (const criterion of criteria) {
    if (criterion === 'h2h_pair' && block.length !== 2) continue;
    const values = new Map(block.map((row) => [row.name, tieValue(criterion, row, level, results)]));
    if (new Set(values.values()).size === 1) continue;
    const ordered = [...block].sort((left, right) => values.get(right.name) - values.get(left.name));
    const parts = [];
    for (const row of ordered) {
      const value = values.get(row.name);
      const last = parts[parts.length - 1];
      if (!last || last.value !== value) parts.push({ value, rows: [row] });
      else last.rows.push(row);
    }
    return parts.flatMap((part) => split(part.rows, criteria, results));
  }
  return block;
}

function orderStandings(rows, results, tableOrder) {
  const criteria = TIE_BREAKS[tableOrder] || TIE_BREAKS.wins_sets_games;
  const byWins = [...rows].sort((left, right) => (Number(right.wins) || 0) - (Number(left.wins) || 0));
  const parts = [];
  for (const row of byWins) {
    const wins = Number(row.wins) || 0;
    const last = parts[parts.length - 1];
    if (!last || last.wins !== wins) parts.push({ wins, rows: [row] });
    else last.rows.push(row);
  }
  return parts.flatMap((part) => split(part.rows, criteria, results));
}

/** [{ name, place }] for the semifinal losers. Empty when a bronze match belongs to the draw. */
export function semifinalTablePlaces(category = {}, tableOrder = 'wins_sets_games') {
  const rounds = (category.knockout || []).filter((round) => !isSide(round.phase));
  if (rounds.some((round) => awardsThird(round.phase))) return [];
  const semis = rounds.filter((round) => isSemifinalPhase(round.phase));
  if (!semis.length) return [];
  const losers = [];
  for (const round of semis) {
    for (const slot of round.slots || []) {
      const loser = loserOf(slot);
      if (!loser) return [];
      if (!losers.includes(loser)) losers.push(loser);
    }
  }
  if (losers.length < 2) return [];
  const rowsByName = new Map();
  const results = [];
  for (const group of category.groups || []) {
    for (const row of group.standings || []) {
      if (row?.name) rowsByName.set(row.name, row);
    }
    for (const match of group.matches || []) {
      results.push({
        winner: match.winner || '',
        player_a: match.player_a || '',
        player_b: match.player_b || '',
      });
    }
  }
  const rows = losers.map((name) => rowsByName.get(name));
  if (rows.some((row) => !row)) return [];
  const ranked = orderStandings(rows, results, tableOrder);
  const flipped = orderStandings([...rows].reverse(), results, tableOrder);
  if (ranked[0].name !== flipped[0].name) return [];
  const places = [{ name: ranked[0].name, place: 3 }];
  if (ranked[1] && ranked[1].name === flipped[1].name) places.push({ name: ranked[1].name, place: 4 });
  return places;
}

/** Podium of a finished final whose 3rd place comes from the group table. */
export function podiumFromSemifinalTable(category = {}, tableOrder = 'wins_sets_games') {
  const third = semifinalTablePlaces(category, tableOrder).find((row) => row.place === 3);
  if (!third) return [];
  const finalRound = (category.knockout || []).find((round) => isFinalPhase(round.phase) && !isSide(round.phase));
  const slot = finalRound?.slots?.[0];
  const winner = knockoutSlotWinner(slot);
  if (!decided(winner) || !decided(slot?.player1) || !decided(slot?.player2)) return [];
  const second = winner === slot.player1 ? slot.player2 : winner === slot.player2 ? slot.player1 : '';
  if (!decided(second)) return [];
  return [
    { ...MEDALS[0], player: winner },
    { ...MEDALS[1], player: second },
    { ...MEDALS[2], player: third.name },
  ];
}
