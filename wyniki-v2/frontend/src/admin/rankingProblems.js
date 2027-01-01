/** What stopped a result from being scored as it should, in words that say what to do. */
const SEX = { K: 'Kobiety', M: 'Mężczyźni' };

export const categoryName = (code) => `${SEX[String(code).slice(-1)] || ''} ${String(code).slice(0, -1)}`.trim();

/** What could not be scored, and what to do about it. */
export function problemText(problem) {
  const who = problem.player || 'Zawodnik bez nazwy';
  const where = `${problem.tournament}${problem.draw ? ` (${categoryName(problem.draw)})` : ''}`;
  return {
    duplicate: `${who}: dwa wyniki w jednej kategorii, ${where}. Żaden z nich nie jest pewny.`,
    unknown_tier: problem.value
      ? `${where}: ranga „${problem.value}” nie istnieje w zasadach. Wybierz inną w części Turnieje.`
      : `${where}: turniej nie ma rangi. Wybierz ją w części Turnieje.`,
    unknown_class: `${who}: nieznana kategoria wzroku „${problem.value}”.`,
    unknown_gender: `${who}: brak płci w bazie zawodników.`,
    no_source: `${who}, ${where}: zasady nie mówią, ile punktów dać za ten wynik.`,
    no_newest_category: `${who}: nie wiadomo, która kategoria jest najnowsza.`,
    no_date: `${where}: turniej nie ma daty.`,
    too_many_events: `Za dużo turniejów jednego kraju w roku (${String(problem.value || '').replace('>', 'przy limicie')}): ${problem.tournament}. Zostaw „Liczy się” tylko przy właściwych.`,
    no_host_country: `${where}: turniej nie ma kraju. Jego wyniki liczą się jak turniej we własnym kraju.`,
    no_player_country: `${who}, ${where}: brak kraju zawodnika. Wynik liczy się jak turniej we własnym kraju.`,
    no_matches: `${where}: turniej nie ma wpisanych meczów, więc nie wiadomo, kto żadnego nie wygrał. Wszyscy mają punkty za rundę.`,
    not_linked: `${who}, ${where}: brak powiązania z bazą zawodników.`,
  }[problem.code] || `${who}, ${where}: nie udało się policzyć punktów.`;
}
