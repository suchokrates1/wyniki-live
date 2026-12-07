import { formatTemplate } from '../shared/text.js';

export function spokenScore(accessibilityText = {}, left, right) {
  return `${left} ${accessibilityText.scoreJoiner || ':'} ${right}`;
}

export function describeSpeechSet(accessibilityText = {}, set, index = 0) {
  if (!set) return '';
  const left = Number(set.left ?? 0);
  const right = Number(set.right ?? 0);

  if (set.stb) {
    return `${accessibilityText.superTieBreak || 'super tie-break'}, ${spokenScore(accessibilityText, left, right)}`;
  }

  const label = formatTemplate(accessibilityText.set || 'Set {number}', { number: index + 1 });
  let spoken = `${label}, ${spokenScore(accessibilityText, left, right)}`;

  const storedLeft = set.tbLeft ?? set.tb1;
  const storedRight = set.tbRight ?? set.tb2;
  if (storedLeft !== null && storedLeft !== undefined && storedRight !== null && storedRight !== undefined) {
    spoken += `, ${accessibilityText.tieBreak || 'tie-break'} ${spokenScore(accessibilityText, storedLeft, storedRight)}`;
  } else if (set.tb !== null && set.tb !== undefined) {
    const tieBreakLoser = Number(set.tb ?? 0);
    const label = accessibilityText.tieBreak || 'tie-break';
    if (tieBreakLoser + 2 >= 10) {
      const tieBreakWinner = tieBreakLoser + 2;
      const tbLeft = left > right ? tieBreakWinner : tieBreakLoser;
      const tbRight = right > left ? tieBreakWinner : tieBreakLoser;
      spoken += `, ${label} ${spokenScore(accessibilityText, tbLeft, tbRight)}`;
    } else {
      spoken += `, ${label} ${tieBreakLoser}`;
    }
  }

  return spoken;
}

export function describeSpeechSetSequence(accessibilityText = {}, sets = []) {
  const visibleSets = (sets || []).filter((set, index) => {
    if (!set) return false;
    if (set.stb) return true;
    return index === 0 || Number(set.left ?? 0) > 0 || Number(set.right ?? 0) > 0;
  });

  if (!visibleSets.length) {
    return accessibilityText.scorePending || 'wynik nie jest jeszcze dostępny';
  }

  return visibleSets
    .map((set, index) => describeSpeechSet(accessibilityText, set, index))
    .filter(Boolean)
    .join('. ');
}