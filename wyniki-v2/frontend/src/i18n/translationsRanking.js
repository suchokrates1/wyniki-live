/** Ranking tab texts. No scoring rules: the page draws what the published data says. */

const hits = {
  pl: { one: '{n} wynik', few: '{n} wyniki', many: '{n} wyników', other: '{n} wyniku' },
  de: { one: '{n} Treffer', few: '{n} Treffer', many: '{n} Treffer', other: '{n} Treffer' },
  en: { one: '{n} result', few: '{n} results', many: '{n} results', other: '{n} results' },
  it: { one: '{n} risultato', few: '{n} risultati', many: '{n} risultati', other: '{n} risultati' },
  es: { one: '{n} resultado', few: '{n} resultados', many: '{n} resultados', other: '{n} resultados' },
  fr: { one: '{n} résultat', few: '{n} résultats', many: '{n} résultats', other: '{n} résultats' },
  lt: { one: '{n} rezultatas', few: '{n} rezultatai', many: '{n} rezultatų', other: '{n} rezultato' },
};

const up = {
  pl: { one: 'w górę o {n} miejsce', few: 'w górę o {n} miejsca', many: 'w górę o {n} miejsc', other: 'w górę o {n} miejsca' },
  de: { one: 'gestiegen um {n} Platz', few: 'gestiegen um {n} Plätze', many: 'gestiegen um {n} Plätze', other: 'gestiegen um {n} Plätze' },
  en: { one: 'up {n} place', few: 'up {n} places', many: 'up {n} places', other: 'up {n} places' },
  it: { one: 'su di {n} posto', few: 'su di {n} posti', many: 'su di {n} posti', other: 'su di {n} posti' },
  es: { one: 'sube {n} puesto', few: 'sube {n} puestos', many: 'sube {n} puestos', other: 'sube {n} puestos' },
  fr: { one: 'monte de {n} place', few: 'monte de {n} places', many: 'monte de {n} places', other: 'monte de {n} places' },
  lt: { one: 'pakilo {n} vieta', few: 'pakilo {n} vietomis', many: 'pakilo {n} vietų', other: 'pakilo {n} vietos' },
};

const down = {
  pl: { one: 'w dół o {n} miejsce', few: 'w dół o {n} miejsca', many: 'w dół o {n} miejsc', other: 'w dół o {n} miejsca' },
  de: { one: 'gefallen um {n} Platz', few: 'gefallen um {n} Plätze', many: 'gefallen um {n} Plätze', other: 'gefallen um {n} Plätze' },
  en: { one: 'down {n} place', few: 'down {n} places', many: 'down {n} places', other: 'down {n} places' },
  it: { one: 'giù di {n} posto', few: 'giù di {n} posti', many: 'giù di {n} posti', other: 'giù di {n} posti' },
  es: { one: 'baja {n} puesto', few: 'baja {n} puestos', many: 'baja {n} puestos', other: 'baja {n} puestos' },
  fr: { one: 'descend de {n} place', few: 'descend de {n} places', many: 'descend de {n} places', other: 'descend de {n} places' },
  lt: { one: 'nukrito {n} vieta', few: 'nukrito {n} vietomis', many: 'nukrito {n} vietų', other: 'nukrito {n} vietos' },
};

function pack(lang, texts) {
  return {
    ...texts,
    hitsForms: hits[lang],
    upForms: up[lang],
    downForms: down[lang],
  };
}

export const RANKING_TAB = {
  pl: 'Ranking', de: 'Rangliste', en: 'Ranking', it: 'Classifica',
  es: 'Ranking', fr: 'Classement', lt: 'Reitingas',
};

export const RANKING_I18N = {
  pl: pack('pl', {
    title: 'Ranking', asOf: 'Stan na {date}', sample: 'Dane przykładowe. To nie jest prawdziwy ranking.',
    top10: 'Top 10', fullList: 'Pełna lista: {category}', women: 'kobiety', men: 'mężczyźni',
    place: 'Miejsce', change: 'Zmiana', player: 'Zawodnik', points: 'Punkty', season: 'Sezon {year}',
    counted: 'Turnieje liczone', countedOf: '{counted} z {played}', noData: 'brak danych',
    details: 'Szczegóły: {name}', detailsCol: 'Szczegóły', bestPlace: 'Najlepsze miejsce: {place}',
    resultsTitle: 'Wyniki, z których są punkty', tournament: 'Turniej', date: 'Data',
    resultPlace: 'Miejsce', countedCol: 'Liczenie', countedYes: 'liczony', countedNo: 'nieliczony',
    search: 'Szukaj w rankingu', searchPlaceholder: 'Szukaj zawodnika...', country: 'Kraj',
    allCountries: 'Wszystkie kraje', searchResults: 'Wyniki wyszukiwania', category: 'Kategoria',
    loading: 'Ładowanie rankingu...', empty: 'Brak rankingu', error: 'Nie udało się wczytać rankingu',
    chooseCategory: 'Kategorie rankingu', same: 'bez zmian', new: 'nowy',
  }),
  de: pack('de', {
    title: 'Rangliste', asOf: 'Stand {date}', sample: 'Beispieldaten. Das ist keine echte Rangliste.',
    top10: 'Top 10', fullList: 'Ganze Liste: {category}', women: 'Frauen', men: 'Männer',
    place: 'Platz', change: 'Änderung', player: 'Spieler', points: 'Punkte', season: 'Saison {year}',
    counted: 'Gewertete Turniere', countedOf: '{counted} von {played}', noData: 'keine Daten',
    details: 'Details: {name}', detailsCol: 'Details', bestPlace: 'Bester Platz: {place}',
    resultsTitle: 'Ergebnisse, aus denen die Punkte stammen', tournament: 'Turnier', date: 'Datum',
    resultPlace: 'Platz', countedCol: 'Wertung', countedYes: 'gewertet', countedNo: 'nicht gewertet',
    search: 'In der Rangliste suchen', searchPlaceholder: 'Spieler suchen...', country: 'Land',
    allCountries: 'Alle Länder', searchResults: 'Suchergebnisse', category: 'Kategorie',
    loading: 'Rangliste wird geladen...', empty: 'Keine Rangliste', error: 'Die Rangliste konnte nicht geladen werden',
    chooseCategory: 'Kategorien der Rangliste', same: 'keine Änderung', new: 'neu',
  }),
  en: pack('en', {
    title: 'Ranking', asOf: 'As of {date}', sample: 'Sample data. This is not a real ranking.',
    top10: 'Top 10', fullList: 'Full list: {category}', women: 'women', men: 'men',
    place: 'Place', change: 'Change', player: 'Player', points: 'Points', season: 'Season {year}',
    counted: 'Tournaments counted', countedOf: '{counted} of {played}', noData: 'no data',
    details: 'Details: {name}', detailsCol: 'Details', bestPlace: 'Best place: {place}',
    resultsTitle: 'Results that made the points', tournament: 'Tournament', date: 'Date',
    resultPlace: 'Place', countedCol: 'Counted', countedYes: 'counted', countedNo: 'not counted',
    search: 'Search the ranking', searchPlaceholder: 'Search player...', country: 'Country',
    allCountries: 'All countries', searchResults: 'Search results', category: 'Category',
    loading: 'Loading ranking...', empty: 'No ranking', error: 'The ranking could not be loaded',
    chooseCategory: 'Ranking categories', same: 'no change', new: 'new',
  }),
  it: pack('it', {
    title: 'Classifica', asOf: 'Aggiornata al {date}', sample: 'Dati di esempio. Questa non è una classifica reale.',
    top10: 'Top 10', fullList: 'Elenco completo: {category}', women: 'donne', men: 'uomini',
    place: 'Posto', change: 'Variazione', player: 'Giocatore', points: 'Punti', season: 'Stagione {year}',
    counted: 'Tornei conteggiati', countedOf: '{counted} di {played}', noData: 'nessun dato',
    details: 'Dettagli: {name}', detailsCol: 'Dettagli', bestPlace: 'Miglior posto: {place}',
    resultsTitle: 'Risultati da cui arrivano i punti', tournament: 'Torneo', date: 'Data',
    resultPlace: 'Posto', countedCol: 'Conteggio', countedYes: 'conteggiato', countedNo: 'non conteggiato',
    search: 'Cerca in classifica', searchPlaceholder: 'Cerca giocatore...', country: 'Paese',
    allCountries: 'Tutti i paesi', searchResults: 'Risultati della ricerca', category: 'Categoria',
    loading: 'Caricamento classifica...', empty: 'Nessuna classifica', error: 'Impossibile caricare la classifica',
    chooseCategory: 'Categorie della classifica', same: 'nessuna variazione', new: 'nuovo',
  }),
  es: pack('es', {
    title: 'Ranking', asOf: 'A fecha de {date}', sample: 'Datos de ejemplo. Este no es un ranking real.',
    top10: 'Top 10', fullList: 'Lista completa: {category}', women: 'mujeres', men: 'hombres',
    place: 'Puesto', change: 'Cambio', player: 'Jugador', points: 'Puntos', season: 'Temporada {year}',
    counted: 'Torneos contados', countedOf: '{counted} de {played}', noData: 'sin datos',
    details: 'Detalles: {name}', detailsCol: 'Detalles', bestPlace: 'Mejor puesto: {place}',
    resultsTitle: 'Resultados de los que salen los puntos', tournament: 'Torneo', date: 'Fecha',
    resultPlace: 'Puesto', countedCol: 'Cuenta', countedYes: 'contado', countedNo: 'no contado',
    search: 'Buscar en el ranking', searchPlaceholder: 'Buscar jugador...', country: 'País',
    allCountries: 'Todos los países', searchResults: 'Resultados de la búsqueda', category: 'Categoría',
    loading: 'Cargando el ranking...', empty: 'No hay ranking', error: 'No se pudo cargar el ranking',
    chooseCategory: 'Categorías del ranking', same: 'sin cambio', new: 'nuevo',
  }),
  fr: pack('fr', {
    title: 'Classement', asOf: 'Au {date}', sample: 'Données d\'exemple. Ceci n\'est pas un classement réel.',
    top10: 'Top 10', fullList: 'Liste complète : {category}', women: 'femmes', men: 'hommes',
    place: 'Place', change: 'Variation', player: 'Joueur', points: 'Points', season: 'Saison {year}',
    counted: 'Tournois comptés', countedOf: '{counted} sur {played}', noData: 'pas de données',
    details: 'Détails : {name}', detailsCol: 'Détails', bestPlace: 'Meilleure place : {place}',
    resultsTitle: 'Résultats dont viennent les points', tournament: 'Tournoi', date: 'Date',
    resultPlace: 'Place', countedCol: 'Compte', countedYes: 'compté', countedNo: 'non compté',
    search: 'Chercher dans le classement', searchPlaceholder: 'Rechercher un joueur...', country: 'Pays',
    allCountries: 'Tous les pays', searchResults: 'Résultats de la recherche', category: 'Catégorie',
    loading: 'Chargement du classement...', empty: 'Pas de classement', error: 'Le classement n\'a pas pu être chargé',
    chooseCategory: 'Catégories du classement', same: 'aucun changement', new: 'nouveau',
  }),
  lt: pack('lt', {
    title: 'Reitingas', asOf: 'Duomenys {date}', sample: 'Pavyzdiniai duomenys. Tai nėra tikras reitingas.',
    top10: 'Top 10', fullList: 'Visas sąrašas: {category}', women: 'moterys', men: 'vyrai',
    place: 'Vieta', change: 'Pokytis', player: 'Žaidėjas', points: 'Taškai', season: 'Sezonas {year}',
    counted: 'Įskaityti turnyrai', countedOf: '{counted} iš {played}', noData: 'nėra duomenų',
    details: 'Išsamiau: {name}', detailsCol: 'Išsamiau', bestPlace: 'Geriausia vieta: {place}',
    resultsTitle: 'Rezultatai, iš kurių susidarė taškai', tournament: 'Turnyras', date: 'Data',
    resultPlace: 'Vieta', countedCol: 'Įskaitymas', countedYes: 'įskaityta', countedNo: 'neįskaityta',
    search: 'Ieškoti reitinge', searchPlaceholder: 'Ieškoti žaidėjo...', country: 'Šalis',
    allCountries: 'Visos šalys', searchResults: 'Paieškos rezultatai', category: 'Kategorija',
    loading: 'Įkeliamas reitingas...', empty: 'Reitingo nėra', error: 'Reitingo įkelti nepavyko',
    chooseCategory: 'Reitingo kategorijos', same: 'be pokyčio', new: 'naujas',
  }),
};

export function applyRankingTranslations(translations) {
  for (const [lang, ranking] of Object.entries(RANKING_I18N)) {
    if (!translations[lang]) continue;
    translations[lang].ranking = ranking;
    translations[lang].tabs = { ...(translations[lang].tabs || {}), ranking: RANKING_TAB[lang] };
  }
}
