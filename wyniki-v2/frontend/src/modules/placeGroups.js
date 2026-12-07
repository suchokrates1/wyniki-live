import { knockoutSlotWinner } from './bracket.js';
import { isPendingCompetitorName } from '../shared/labelDisplay.js';

// "B1 — Grupa 1. miejsc" is a round robin of the group winners, not a cup.
// Its table gives places 1–3, the next one 4–6, and so on. Scoring stays ordinary sets.

const PLACE_GROUP = /^grupa\s+(\d+)\.\s*miejsc/i;

export function placeGroupRank(phase) {
  const suffix = String(phase || '').split(' — ').pop().trim();
  const match = suffix.match(PLACE_GROUP);
  return match ? Number(match[1]) : null;
}

export function splitPlaceGroupRounds(knockout = []) {
  const rounds = [];
  const rest = [];
  for (const round of knockout || []) {
    if (placeGroupRank(round?.phase)) rounds.push(round);
    else rest.push(round);
  }
  rounds.sort((left, right) => placeGroupRank(left.phase) - placeGroupRank(right.phase));
  return { rounds, knockout: rest };
}

function decided(name) {
  const text = String(name || '').trim();
  return Boolean(text) && !isPendingCompetitorName(text);
}

function setScore(slot) {
  const sets = Array.isArray(slot?.sets) ? slot.sets : [];
  return sets.reduce((total, set) => {
    const left = Number(set?.g1) || 0;
    const right = Number(set?.g2) || 0;
    return {
      setsLeft: total.setsLeft + (left > right ? 1 : 0),
      setsRight: total.setsRight + (right > left ? 1 : 0),
      gamesLeft: total.gamesLeft + left,
      gamesRight: total.gamesRight + right,
    };
  }, { setsLeft: 0, setsRight: 0, gamesLeft: 0, gamesRight: 0 });
}

const TIE_BREAKS = {
  wins_sets_games: ['set_diff', 'game_diff'],
  wins_h2h_sets_games: ['h2h', 'set_diff', 'game_diff'],
  itf: ['h2h_pair', 'set_pct', 'game_pct'],
};

function share(won, lost) {
  return won + lost ? won / (won + lost) : 0;
}

function blocksBy(rows, valueOf) {
  const sorted = [...rows].sort((left, right) => valueOf(right) - valueOf(left) || left.name.localeCompare(right.name, 'pl'));
  const groups = [];
  for (const row of sorted) {
    const value = valueOf(row);
    const last = groups[groups.length - 1];
    if (!last || last.value !== value) groups.push({ value, rows: [row] });
    else last.rows.push(row);
  }
  return groups;
}

function tieValue(criterion, row, level, results) {
  if (criterion === 'h2h' || criterion === 'h2h_pair') {
    return results.filter((result) => result.winner === row.name && level.has(result.a) && level.has(result.b)).length;
  }
  if (criterion === 'set_pct') return share(row.setsWon, row.setsLost);
  if (criterion === 'game_pct') return share(row.pointsFor, row.pointsAgainst);
  if (criterion === 'set_diff') return row.setsWon - row.setsLost;
  return row.pointsFor - row.pointsAgainst;
}

function orderBlock(rows, results, criteria) {
  if (rows.length < 2) return rows;
  const level = new Set(rows.map((row) => row.name));
  for (const criterion of criteria) {
    if (criterion === 'h2h_pair' && rows.length !== 2) continue;
    const parts = blocksBy(rows, (row) => tieValue(criterion, row, level, results));
    if (parts.length === 1) continue;
    return parts.flatMap((part) => orderBlock(part.rows, results, criteria));
  }
  return [...rows].sort((left, right) => left.name.localeCompare(right.name, 'pl'));
}

function orderTable(rows, results, tableOrder) {
  const criteria = TIE_BREAKS[tableOrder] || TIE_BREAKS.wins_sets_games;
  return blocksBy(rows, (row) => row.wins).flatMap((part) => orderBlock(part.rows, results, criteria));
}

/** One final-place round robin, ordered by the tournament's table rule. */
export function placeGroupTable(round, { before = null, tableOrder = 'wins_sets_games' } = {}) {
  const rank = placeGroupRank(round?.phase);
  const players = [];
  const seen = new Set();
  const add = (name) => {
    if (!decided(name) || seen.has(name)) return;
    seen.add(name);
    players.push(name);
  };
  for (const slot of round?.slots || []) {
    add(slot?.player1);
    add(slot?.player2);
  }

  const stats = new Map(players.map((name) => [name, {
    name, wins: 0, losses: 0, setsWon: 0, setsLost: 0, pointsFor: 0, pointsAgainst: 0,
  }]));
  const results = [];
  const matches = [];
  for (const slot of round?.slots || []) {
    const left = slot?.player1;
    const right = slot?.player2;
    const winner = decided(left) && decided(right) ? knockoutSlotWinner(slot) : '';
    const played = winner === left || winner === right;
    matches.push({
      player_a: left,
      player_b: right,
      sets: slot?.sets || [],
      winner: played ? winner : '',
    });
    if (!played || !stats.has(left) || !stats.has(right)) continue;
    const scored = setScore(slot);
    const sideLeft = stats.get(left);
    const sideRight = stats.get(right);
    sideLeft.pointsFor += scored.gamesLeft;
    sideLeft.pointsAgainst += scored.gamesRight;
    sideRight.pointsFor += scored.gamesRight;
    sideRight.pointsAgainst += scored.gamesLeft;
    sideLeft.setsWon += scored.setsLeft;
    sideLeft.setsLost += scored.setsRight;
    sideRight.setsWon += scored.setsRight;
    sideRight.setsLost += scored.setsLeft;
    if (winner === left) {
      sideLeft.wins += 1;
      sideRight.losses += 1;
    } else {
      sideRight.wins += 1;
      sideLeft.losses += 1;
    }
    results.push({ a: left, b: right, winner });
  }

  const expected = players.length >= 2 ? (players.length * (players.length - 1)) / 2 : 0;
  const ordered = orderTable([...stats.values()], results, tableOrder);
  const base = Number.isInteger(before) ? before : (rank && players.length ? (rank - 1) * players.length : 0);
  const standings = ordered.map((row, index) => ({
    name: row.name,
    wins: row.wins,
    losses: row.losses,
    sets_won: row.setsWon,
    sets_lost: row.setsLost,
    games_won: row.pointsFor,
    games_lost: row.pointsAgainst,
    place: base + index + 1,
  }));
  return {
    name: round?.phase || '',
    play_format: 'round_robin',
    tiebreak: false,
    rank: rank || 0,
    complete: expected > 0 && results.length >= expected,
    standings,
    matches,
  };
}

const MEDALS = [
  { medal: '🥇', cls: 'bt-podium-item--gold' },
  { medal: '🥈', cls: 'bt-podium-item--silver' },
  { medal: '🥉', cls: 'bt-podium-item--bronze' },
];

/** Medals from the group of first places, once every match in it is played. */
export function podiumFromPlaceGroups(groups = []) {
  const first = (groups || []).find((group) => group?.rank === 1 && group.complete);
  const top = (first?.standings || []).slice(0, 3);
  if (top.length < 3) return [];
  return top.map((row, index) => ({
    ...MEDALS[index],
    player: row.name,
    place: `${row.place}.`,
  }));
}
