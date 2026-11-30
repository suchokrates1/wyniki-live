import { playerMatchesTournamentCategory } from '../shared/categories.js';

// Categories that wait for their draw: the public page shows who plays, not a group.

/**
 * Category name -> its players, alphabetically. A category is left out when one of its players
 * also fits another waiting category (B1 and B1 Plus, both undrawn): nobody has decided yet.
 */
export function entryListsByCategory(awaiting, { lang = 'pl' } = {}) {
  const categories = awaiting?.categories || [];
  const waiting = categories.filter((category) => !category.drawn);
  const mixed = awaiting?.mixed_bands || [];
  const lists = new Map(waiting.map((category) => [category.label, []]));
  const undecided = new Set();

  for (const player of awaiting?.players || []) {
    const fits = waiting.filter((category) => (
      playerMatchesTournamentCategory(player, category, mixed, { siblings: categories })
    ));
    fits.forEach((category) => {
      lists.get(category.label).push(player);
      if (fits.length > 1) undecided.add(category.label);
    });
  }

  const { compare } = new Intl.Collator(lang);
  const result = new Map();
  for (const [label, players] of lists) {
    if (!players.length || undecided.has(label)) continue;
    players.sort((a, b) => compare(a.last_name || a.name, b.last_name || b.name) || compare(a.name, b.name));
    result.set(label, players.map((player) => player.name));
  }
  return result;
}

/** Puts the lists into the bracket's categories; the empty groups made ready for a draw go. */
export function addEntryLists(categories, data) {
  for (const [name, entries] of entryListsByCategory(data?.awaiting_draw)) {
    const known = categories.get(name) || { name, knockout: [] };
    categories.set(name, { ...known, groups: [], entries });
  }
}
