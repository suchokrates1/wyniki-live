import { formatTemplate } from './text.js';
import { translateStoredScheduleLabel } from './labelDisplay.js';

function translateCategory(prefix, labels) {
  let text = translateStoredScheduleLabel(prefix, labels);
  if (labels.women) text = text.replace(/\b(woman|women)\b/gi, labels.women);
  if (labels.men) text = text.replace(/\bmen\b/gi, labels.men);
  return text;
}

/** Category text in front of the last dash. "B1 Men — Grupa A — Finał" keeps the group. */
function categoryPrefix(phase) {
  const text = String(phase || '').trim();
  const cut = text.lastIndexOf(' — ');
  return cut === -1 ? '' : text.slice(0, cut).trim();
}

function places(code, labels) {
  const [from, to] = String(code).slice(1).split('_');
  return formatTemplate(labels.placesRange || 'Places {from}–{to}', { from, to });
}

/** The round, in the page language, from stage, draw and round. Empty when the label still says more. */
export function roundFromCodes(row, labels = {}) {
  const stage = row?.stage || '';
  const draw = String(row?.draw || '');
  const round = row?.round || '';
  if (!stage) return '';
  // "Grupa A" and "Grupowa" share these codes. The letter lives only in the stored label.
  if (stage === 'group' && (draw === 'main' || !draw) && !round) return '';
  if (stage === 'group' && round === 'RM') return '';
  if (stage === 'group' && /^PG\d+$/.test(round)) {
    return formatTemplate(labels.placeGroup || 'Place group {n}', { n: round.slice(2) });
  }
  if (stage !== 'knockout') return '';

  const parts = draw.split('.').filter((part) => part && part !== 'main');
  const bits = [];
  if (parts.includes('consolation')) bits.push(labels.consolation || 'Consolation');
  const band = parts.find((part) => /^P\d+_\d+$/.test(part));
  if (band) bits.push(places(band, labels));
  if (round === 'F') bits.push(labels.final || 'Final');
  else if (round === 'SF') bits.push(labels.semifinal || 'Semifinal');
  else if (round === 'QF') bits.push(labels.quarterfinal || 'Quarterfinal');
  else if (/^R\d+$/.test(round)) {
    const players = Number(round.slice(1));
    bits.push(formatTemplate(labels.roundOf || 'Round of {players}', { n: players / 2, players }));
  } else if (/^RD\d+$/.test(round)) {
    bits.push(formatTemplate(labels.round || 'Round {n}', { n: Number(round.slice(2)) }));
  } else if (/^P\d+_\d+$/.test(round)) bits.push(places(round, labels));
  else if (/^P\d+$/.test(round)) {
    bits.push(formatTemplate(labels.placeFor || 'Place {number}', { number: Number(round.slice(1)) }));
  }
  return bits.filter(Boolean).join(' ');
}

/**
 * A phase label from its codes. The category prefix is the stored text, with gender words
 * translated. A group letter ("Grupa A") is left to the stored label: the codes do not have it.
 * `roundOnly` drops the category, which the schedule already says on its own.
 */
export function formatPhaseFromCodes(row, labels = {}, { roundOnly = false } = {}) {
  const phase = String(row?.phase || '').trim();
  // "B2 Mężczyźni o 5. miejsce" has the category and no dash. The codes have no category text.
  if (!roundOnly && phase && !phase.includes(' — ') && /^B\d/i.test(phase)) return '';
  if (row?.stage === 'group' && row?.round === 'RM') return labels.groupRematch || labels.group || '';
  const round = roundFromCodes(row, labels);
  if (!round) return '';
  if (roundOnly) return round;
  const prefix = translateCategory(categoryPrefix(row?.phase), labels);
  return prefix ? `${prefix} — ${round}` : round;
}
