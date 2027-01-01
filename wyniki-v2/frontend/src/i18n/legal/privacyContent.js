export const PRIVACY_UPDATED_DATE = '2027-01-02';

export const PRIVACY_SECTION_IDS = Object.freeze([
  'controller',
  'data',
  'purposes',
  'recipients',
  'transfers',
  'retention',
  'rights',
  'analityka',
  'app',
  'updates',
]);

const CONTROLLER = {
  name: 'Vest Media — Dawid Suchodolski',
  address: 'ul. Wrocławska 15/7, 59-220 Legnica, Poland',
  nip: '6912580993',
  email: 'kontakt@vestmedia.pl',
  privacyEmail: 'contact@blindtennis.app',
  phone: '+48 726 673 806',
};

function page(lang, title, intro, updatedLabel, tocLabel, sections) {
  return {
    htmlLang: lang,
    title,
    intro,
    updatedLabel,
    updatedDate: PRIVACY_UPDATED_DATE,
    tocLabel,
    controller: CONTROLLER,
    sections,
  };
}

function section(id, heading, paragraphs, list = []) {
  return { id, heading, paragraphs, list };
}

export const PRIVACY_CONTENT = {
  pl: page(
    'pl',
    'Polityka prywatności',
    'Ten dokument opisuje, jak Vest Media przetwarza dane osobowe w serwisie blindtennis.app (wyniki na żywo, biuro turnieju, panel administratora, PWA sędziego) oraz w aplikacji Blind Tennis Referee.',
    'Ostatnia aktualizacja: {date}',
    'Spis treści',
    [
      section('controller', 'Administrator i kontakt', [
        'Administratorem danych jest Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, NIP 6912580993.',
        'Pytania o prywatność: contact@blindtennis.app (przekierowanie na kontakt@vestmedia.pl) albo +48 726 673 806.',
      ]),
      section('data', 'Jakie dane przetwarzamy', [
        'Zakres zależy od tego, z czego korzystasz.',
      ], [
        'Odwiedzający tablicę wyników: adres IP, data i godzina, żądany adres, przeglądarka — w logach serwera i u Cloudflare.',
        'Zawodnicy: imię, nazwisko, kraj, płeć, kategoria B1–B4, zdjęcie (jeśli organizator je wgra), wyniki, drabinki, plan i historia meczów. Kategoria B1–B4 dotyczy niepełnosprawności wzrokowej — to dana szczególnej kategorii.',
        'Sędziowie i obsługa: imię sędziego lub inicjały, kort, PIN, wybór języka i motywu, dane urządzenia potrzebne do synchronizacji.',
        'Aplikacja Android wysyła na nasz serwer identyfikator ANDROID_ID oraz producenta i model telefonu lub tabletu, żeby odróżnić urządzenia o tym samym modelu. To nie jest identyfikator reklamowy. Nie przekazujemy go firmom trzecim.',
        'Biuro turnieju i administrator: hasło, cookie sesji, adres e-mail do raportów, jeśli go ustawiono.',
        'Profil zawodnika: wyniki z wszystkich turniejów zebrane w jednym miejscu (bilans, medale, mecze, bilans z rywalami) oraz data urodzenia, jeśli organizator ją poda. Datę urodzenia przechowujemy w bazie, a w profilu pokazujemy tylko wiek w latach.',
      ]),
      section('purposes', 'Cele i podstawy prawne', [
        'Nie sprzedajemy danych i nie używamy ich do reklamy.',
      ], [
        'Publikacja wyników turnieju — art. 6 ust. 1 lit. b lub f RODO (usługa wyników / prawnie uzasadniony interes informowania o zawodach).',
        'Kategoria B1–B4 na tablicy i w profilu — art. 9 ust. 2 lit. e lub a RODO (dane ujawnione w sporcie klasyfikowanym albo zgoda wyrażona przez zgłoszenie do zawodów).',
        'Konta biura i administratora — art. 6 ust. 1 lit. f (ochrona serwisu i organizacja turnieju).',
        'Logi techniczne — art. 6 ust. 1 lit. f (bezpieczeństwo i diagnostyka).',
        'Analityka odwiedzin — tylko po zgodzie, art. 6 ust. 1 lit. a.',
        'Profil zawodnika i wiek — art. 6 ust. 1 lit. f RODO (prawnie uzasadniony interes: historia startów zawodnika w jednym miejscu). Możesz się temu sprzeciwić — patrz „Twoje prawa”.',
      ]),
      section('recipients', 'Odbiorcy danych', [
        'Dane trafiają tylko do podmiotów wymienionych poniżej.',
      ], [
        'Cloudflare — ochrona i dostarczenie strony.',
        'Własny hosting Vest Media — baza wyników i pliki.',
        'Analityka odwiedzin na stats.dawidsuchodolski.pl — tylko gdy zaakceptujesz.',
        'Google Play — jeśli korzystasz z aplikacji Android (wymogi sklepu, nie marketing).',
        'Organizator danego turnieju — wprowadza i widzi dane zawodników we własnym biurze.',
        'ElevenLabs — głos lektora, który czyta wynik. Wysyłamy tekst do przeczytania: imiona i nazwiska zawodników, nazwę kortu i wynik. Gotowe nagranie zapisujemy u siebie.',
        'Google (Gemini) — pomoc przy imporcie listy zawodników, tylko gdy organizator sam ją włączy. Wysyłamy jedynie niejasne wiersze: imię, nazwisko, płeć i kraj. Kategorię, datę urodzenia, telefon i e-mail usuwamy przed wysłaniem.',
        'Google Drive, Oracle Cloud i Mikrus — zaszyfrowane kopie zapasowe. Te firmy nie mają klucza do ich odczytania.',
        'Google, Apple, Mozilla lub Microsoft — dostarczenie powiadomień o meczach, tylko gdy włączysz je w przeglądarce.',
      ]),
      section('transfers', 'Przekazanie poza Europejski Obszar Gospodarczy', [
        'Cloudflare może przetwarzać dane na serwerach poza EOG. Stosuje standardowe klauzule umowne i inne zabezpieczenia przewidziane w RODO.',
        'ElevenLabs przechowuje dane w USA, a Google może je przetwarzać poza EOG. Obie firmy opierają się na ramach ochrony danych UE–USA (Data Privacy Framework) albo na standardowych klauzulach umownych.',
        'Poza tym dane trafiają do innych państw tylko wtedy, gdy wynika to z działania sklepu Google Play, kopii zapasowych albo powiadomień w Twojej przeglądarce.',
      ]),
      section('retention', 'Jak długo trzymamy dane', [], [
        'Wyniki i drabinki z nazwiskami zawodników — przez czas archiwum turniejowego, zwykle do usunięcia turnieju. Prośby o usunięcie nazwiska rozpatrujemy indywidualnie.',
        'Logi serwera i Cloudflare — zwykle kilka tygodni, potem usuwane albo anonimizowane.',
        'Sesje biura i administratora — do wylogowania albo wygaśnięcia cookie.',
        'Wybór zgody na analitykę — w przeglądarce, do czasu wyczyszczenia danych witryny.',
        'Zdjęcia zawodników — do usunięcia z bazy przez administratora.',
        'Data urodzenia i profil zawodnika — tak długo jak wyniki zawodnika w archiwum albo do sprzeciwu lub żądania usunięcia.',
        'Kopie zapasowe bazy — codzienne do 30 dni, a jedna z każdego miesiąca do 12 miesięcy. Dane usunięte z serwisu znikają z kopii po tym czasie.',
      ]),
      section('rights', 'Twoje prawa', [
        'Masz prawo dostępu, sprostowania, usunięcia, ograniczenia przetwarzania, przenoszenia danych i sprzeciwu. Zgodę na analitykę możesz wycofać w każdej chwili, odrzucając ją ponownie po wyczyszczeniu danych witryny.',
        'Skargę możesz złożyć do Prezesa Urzędu Ochrony Danych Osobowych (uodo.gov.pl).',
        'Jeśli jesteś zawodnikiem, najpierw skontaktuj się z organizatorem turnieju — to on wprowadza nazwisko i kategorię. Możesz też napisać do nas na contact@blindtennis.app.',
        'Sprzeciw, poprawka lub usunięcie danych: napisz na contact@blindtennis.app (w każdym profilu jest gotowy przycisk „Napisz w sprawie danych”). Odpowiadamy w ciągu miesiąca. Na żądanie usuwamy zdjęcie, datę urodzenia i wiek, a na życzenie także kraj, i ukrywamy publiczny profil zawodnika. Imię i nazwisko w wynikach rozegranych turniejów zostaje, bo wyniki są archiwum zawodów i dotyczą też pozostałych zawodników. Jeśli chcesz usunięcia także nazwiska, napisz dlaczego — każdą taką prośbę rozpatrujemy indywidualnie.',
      ]),
      section('analityka', 'Cookies i analityka', [
        'Niezbędne dane w urządzeniu: język, motyw, sesja biura lub administratora. Są potrzebne do działania serwisu, więc nie pytamy o zgodę — informujemy o nich tutaj.',
        'Na stats.dawidsuchodolski.pl zliczamy odwiedziny. To nie jest niezbędne. Skrypt ładuje się dopiero po przycisku „Akceptuj”. „Odrzuć” zostawia tylko niezbędne dane.',
        'Cloudflare może ustawić własne cookies bezpieczeństwa. Nie używamy pikseli reklamowych ani Google Analytics.',
      ]),
      section('app', 'Aplikacja Blind Tennis Referee', [
        'Aplikacja na Androida i PWA sędziego służą do sędziowania: wybór turnieju i kortu, PIN, nazwiska, wynik, statystyki i synchronizacja z serwerem.',
        'Aplikacja nie buduje profilu sędziego do marketingu. Może zapisać na urządzeniu język, motyw, historię meczów i dane diagnostyczne synchronizacji.',
        'Przy każdym połączeniu z serwerem aplikacja dołącza ANDROID_ID oraz producenta i model telefonu lub tabletu. Zapisujemy je u siebie, żeby rozpoznać urządzenie przy prośbie o pomoc i na liście obecności. Użytkownik nie może tego wyłączyć. Nie używamy tego identyfikatora do reklamy.',
        'Ta sama polityka dotyczy aplikacji. Link znajdziesz w Ustawieniach. Google Play wymaga publicznego adresu tej strony.',
      ]),
      section('updates', 'Zmiany tej polityki', [
        'Gdy zmieni się sposób przetwarzania, zaktualizujemy tę stronę i datę u góry. Najnowsza wersja jest zawsze pod adresem /privacy.',
      ]),
    ],
  ),
  en: page(
    'en',
    'Privacy policy',
    'This document explains how Vest Media processes personal data on blindtennis.app (live scores, tournament office, admin panel, umpire PWA) and in the Blind Tennis Referee app.',
    'Last updated: {date}',
    'Contents',
    [
      section('controller', 'Controller and contact', [
        'The controller is Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Poland, tax ID (NIP) 6912580993.',
        'Privacy questions: contact@blindtennis.app (forwards to kontakt@vestmedia.pl) or +48 726 673 806.',
      ]),
      section('data', 'What data we process', [
        'The data depends on how you use the service.',
      ], [
        'Scoreboard visitors: IP address, time, requested URL and browser — in server logs and at Cloudflare.',
        'Players: first name, last name, country, gender, category B1–B4, photo if the organiser uploads one, results, brackets, schedule and match history. Category B1–B4 relates to visual impairment and is special-category data.',
        'Umpires and staff: umpire name or initials, court, PIN, language and theme, plus device details needed for sync.',
        'The Android app sends ANDROID_ID, plus the phone or tablet manufacturer and model, to our server so we can tell identical models apart. This is not an advertising ID. We do not pass it to third parties.',
        'Tournament office and admin: password, session cookie, and a report email address if one is set.',
        'Player profile: results from all tournaments in one place (record, medals, matches, head to head) and the date of birth, if the organiser provides it. We store the date of birth and show only the age in years on the profile.',
      ]),
      section('purposes', 'Purposes and legal bases', [
        'We do not sell data and we do not use it for advertising.',
      ], [
        'Publishing tournament results — GDPR Art. 6(1)(b) or (f) (the scoring service / legitimate interest in reporting the event).',
        'Category B1–B4 on the board and profile — Art. 9(2)(e) or (a) (data made public in classified sport, or consent given by entering the event).',
        'Office and admin accounts — Art. 6(1)(f) (security and running the tournament).',
        'Technical logs — Art. 6(1)(f) (security and diagnostics).',
        'Visit analytics — only with consent, Art. 6(1)(a).',
        'Player profile and age — Art. 6(1)(f) GDPR (legitimate interest: a player\'s competition history in one place). You can object — see “Your rights”.',
      ]),
      section('recipients', 'Recipients', [
        'Data goes only to the parties listed below.',
      ], [
        'Cloudflare — to deliver and protect the site.',
        'Vest Media hosting — the results database and files.',
        'Visit analytics at stats.dawidsuchodolski.pl — only if you accept.',
        'Google Play — if you use the Android app (store requirements, not marketing).',
        'The tournament organiser — they enter and see player data in their office.',
        'ElevenLabs — the voice that reads the score. We send the text to be read: player names, the court name and the score. We store the finished recording ourselves.',
        'Google (Gemini) — help with importing a player list, only when the organiser turns it on. We send only the unclear lines: first name, last name, gender and country. We remove the category, date of birth, phone number and email before sending.',
        'Google Drive, Oracle Cloud and Mikrus — encrypted backups. These companies do not have the key to read them.',
        'Google, Apple, Mozilla or Microsoft — delivery of match notifications, only if you turn them on in your browser.',
      ]),
      section('transfers', 'Transfers outside the EEA', [
        'Cloudflare may process data on servers outside the EEA. It uses standard contractual clauses and other GDPR safeguards.',
        'ElevenLabs stores data in the USA, and Google may process it outside the EEA. Both rely on the EU–US Data Privacy Framework or on standard contractual clauses.',
        'Apart from that, data goes to other countries only where Google Play, our backups or the notifications in your browser require it.',
      ]),
      section('retention', 'How long we keep data', [], [
        'Results and brackets with player names — for the tournament archive, usually until the tournament is deleted. We consider requests to remove a name individually.',
        'Server and Cloudflare logs — usually a few weeks, then deleted or anonymised.',
        'Office and admin sessions — until you sign out or the cookie expires.',
        'Analytics consent — in your browser until you clear site data.',
        'Player photos — until an administrator removes them.',
        'Date of birth and the player profile — as long as the player\'s results stay in the archive, or until an objection or a request for erasure.',
        'Database backups — daily ones for up to 30 days and one from each month for up to 12 months. Data deleted from the service disappears from the backups after that time.',
      ]),
      section('rights', 'Your rights', [
        'You can ask for access, correction, erasure, restriction, portability, or object to processing. You can withdraw analytics consent at any time by clearing site data and choosing Reject.',
        'You may complain to the President of the Personal Data Protection Office in Poland (uodo.gov.pl) or your local authority.',
        'If you are a player, contact the tournament organiser first — they enter the name and category. You can also write to contact@blindtennis.app.',
        'To object, correct or erase data, write to contact@blindtennis.app (every profile has a ready “Write about your data” button). We reply within one month. On request we delete the photo, the date of birth and age and, if you wish, the country, and we hide the public player profile. The first and last name stay in the results of completed tournaments, because the results are an archive of the competition and also concern the other players. If you want your name removed as well, tell us why — we consider every such request individually.',
      ]),
      section('analityka', 'Cookies and analytics', [
        'Essential data on your device: language, theme, office or admin session. The site needs these, so we do not ask for consent — we describe them here.',
        'On stats.dawidsuchodolski.pl we count visits. This is not essential. The script loads only after Accept. Reject keeps essential data only.',
        'Cloudflare may set its own security cookies. We do not use ad pixels or Google Analytics.',
      ]),
      section('app', 'Blind Tennis Referee app', [
        'The Android app and umpire PWA are for officiating: tournament and court, PIN, names, score, stats and sync with the server.',
        'The app does not build a marketing profile. It may store language, theme, match history and sync diagnostics on the device.',
        'On every connection the app attaches ANDROID_ID and the phone or tablet manufacturer and model. We store them so a help request and the presence list can name the device. The user cannot turn this off. We do not use the identifier for advertising.',
        'This policy also covers the app. The link is in Settings. Google Play requires this public URL.',
      ]),
      section('updates', 'Changes to this policy', [
        'If processing changes, we will update this page and the date at the top. The current version is always at /privacy.',
      ]),
    ],
  ),
  de: page(
    'de',
    'Datenschutzerklärung',
    'Dieses Dokument beschreibt, wie Vest Media personenbezogene Daten auf blindtennis.app (Live-Ergebnisse, Turnierbüro, Admin, Schiedsrichter-PWA) und in der App Blind Tennis Referee verarbeitet.',
    'Zuletzt aktualisiert: {date}',
    'Inhalt',
    [
      section('controller', 'Verantwortlicher und Kontakt', [
        'Verantwortlicher ist Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Polen, NIP 6912580993.',
        'Datenschutzfragen: contact@blindtennis.app (weiter an kontakt@vestmedia.pl) oder +48 726 673 806.',
      ]),
      section('data', 'Welche Daten wir verarbeiten', [
        'Der Umfang hängt davon ab, wie Sie den Dienst nutzen.',
      ], [
        'Besucher der Anzeigetafel: IP-Adresse, Zeit, aufgerufene Adresse, Browser — in Serverprotokollen und bei Cloudflare.',
        'Spieler: Vorname, Nachname, Land, Geschlecht, Kategorie B1–B4, Foto falls der Veranstalter eines hochlädt, Ergebnisse, Tableau, Zeitplan und Spielhistorie. Kategorie B1–B4 betrifft eine Sehbehinderung und ist eine besondere Datenkategorie.',
        'Schiedsrichter und Team: Name oder Initialen, Platz, PIN, Sprache und Design sowie Gerätedaten für die Synchronisation.',
        'Die Android-App sendet ANDROID_ID sowie Hersteller und Modell des Telefons oder Tablets an unseren Server, damit gleiche Modelle unterscheidbar sind. Das ist keine Werbe-ID. Wir geben sie nicht an Dritte weiter.',
        'Turnierbüro und Admin: Passwort, Sitzungscookie und eine Report-E-Mail, falls hinterlegt.',
        'Spielerprofil: Ergebnisse aller Turniere an einem Ort (Bilanz, Medaillen, Spiele, direkter Vergleich) sowie das Geburtsdatum, wenn der Veranstalter es angibt. Das Geburtsdatum speichern wir, im Profil zeigen wir nur das Alter in Jahren.',
      ]),
      section('purposes', 'Zwecke und Rechtsgrundlagen', [
        'Wir verkaufen keine Daten und nutzen sie nicht für Werbung.',
      ], [
        'Veröffentlichung der Turnierergebnisse — Art. 6 Abs. 1 lit. b oder f DSGVO.',
        'Kategorie B1–B4 auf Tafel und Profil — Art. 9 Abs. 2 lit. e oder a DSGVO (im klassifizierten Sport öffentlich oder Einwilligung durch die Meldung).',
        'Büro- und Admin-Konten — Art. 6 Abs. 1 lit. f DSGVO.',
        'Technische Protokolle — Art. 6 Abs. 1 lit. f DSGVO.',
        'Besuchsstatistik — nur mit Einwilligung, Art. 6 Abs. 1 lit. a DSGVO.',
        'Spielerprofil und Alter — Art. 6 Abs. 1 lit. f DSGVO (berechtigtes Interesse: die Wettkampfgeschichte eines Spielers an einem Ort). Du kannst widersprechen — siehe „Deine Rechte“.',
      ]),
      section('recipients', 'Empfänger', [
        'Daten gehen nur an die unten genannten Stellen.',
      ], [
        'Cloudflare — Auslieferung und Schutz der Seite.',
        'Hosting von Vest Media — Ergebnisdatenbank und Dateien.',
        'Besuchsstatistik auf stats.dawidsuchodolski.pl — nur nach Zustimmung.',
        'Google Play — bei Nutzung der Android-App (Store-Pflicht, kein Marketing).',
        'Der Turnierveranstalter — trägt Spielerdaten im Büro ein und sieht sie.',
        'ElevenLabs — die Stimme, die den Spielstand vorliest. Wir senden den vorzulesenden Text: Spielernamen, Platzname und Spielstand. Die fertige Aufnahme speichern wir selbst.',
        'Google (Gemini) — Hilfe beim Import einer Spielerliste, nur wenn der Veranstalter sie selbst einschaltet. Wir senden nur unklare Zeilen: Vorname, Nachname, Geschlecht und Land. Kategorie, Geburtsdatum, Telefonnummer und E-Mail-Adresse entfernen wir vor dem Senden.',
        'Google Drive, Oracle Cloud und Mikrus — verschlüsselte Sicherungskopien. Diese Unternehmen haben keinen Schlüssel, um sie zu lesen.',
        'Google, Apple, Mozilla oder Microsoft — Zustellung von Spielbenachrichtigungen, nur wenn Sie diese im Browser einschalten.',
      ]),
      section('transfers', 'Übermittlung außerhalb des EWR', [
        'Cloudflare kann Daten auf Servern außerhalb des EWR verarbeiten und nutzt Standardvertragsklauseln sowie weitere DSGVO-Garantien.',
        'ElevenLabs speichert Daten in den USA, und Google kann sie außerhalb des EWR verarbeiten. Beide stützen sich auf das EU-US Data Privacy Framework oder auf Standardvertragsklauseln.',
        'Darüber hinaus gelangen Daten nur dann in andere Staaten, wenn Google Play, unsere Sicherungskopien oder die Benachrichtigungen in Ihrem Browser das erfordern.',
      ]),
      section('retention', 'Speicherdauer', [], [
        'Ergebnisse und Tableaus mit Spielernamen — für das Turnierarchiv, in der Regel bis zur Löschung des Turniers. Anfragen zur Entfernung eines Namens prüfen wir einzeln.',
        'Server- und Cloudflare-Protokolle — meist einige Wochen, dann gelöscht oder anonymisiert.',
        'Büro- und Admin-Sitzungen — bis zur Abmeldung oder zum Ablauf des Cookies.',
        'Statistik-Einwilligung — im Browser, bis Sie die Website-Daten löschen.',
        'Spielerfotos — bis ein Administrator sie entfernt.',
        'Geburtsdatum und Spielerprofil — so lange die Ergebnisse des Spielers im Archiv bleiben oder bis zu einem Widerspruch oder Löschantrag.',
        'Sicherungskopien der Datenbank — tägliche bis zu 30 Tage, eine pro Monat bis zu 12 Monate. Im Dienst gelöschte Daten verschwinden nach dieser Zeit auch aus den Kopien.',
      ]),
      section('rights', 'Ihre Rechte', [
        'Sie haben Recht auf Auskunft, Berichtigung, Löschung, Einschränkung, Datenübertragbarkeit und Widerspruch. Die Statistik-Einwilligung können Sie jederzeit widerrufen.',
        'Beschwerde können Sie beim Präsidenten des polnischen Datenschutzamts (uodo.gov.pl) oder bei Ihrer Aufsichtsbehörde einlegen.',
        'Als Spieler wenden Sie sich zuerst an den Veranstalter. Sie können uns auch unter contact@blindtennis.app schreiben.',
        'Widerspruch, Berichtigung oder Löschung: schreib an contact@blindtennis.app (in jedem Profil gibt es den Knopf „Zu deinen Daten schreiben“). Wir antworten innerhalb eines Monats. Auf Wunsch löschen wir Foto, Geburtsdatum und Alter, wenn du möchtest auch das Land, und blenden das öffentliche Spielerprofil aus. Vor- und Nachname bleiben in den Ergebnissen gespielter Turniere stehen, weil die Ergebnisse ein Archiv des Wettbewerbs sind und auch die anderen Spieler betreffen. Wenn auch dein Name entfernt werden soll, schreib uns, warum — wir prüfen jede solche Anfrage einzeln.',
      ]),
      section('analityka', 'Cookies und Statistik', [
        'Erforderlich auf dem Gerät: Sprache, Design, Büro- oder Admin-Sitzung. Dafür brauchen wir keine Einwilligung — wir informieren hier.',
        'Auf stats.dawidsuchodolski.pl zählen wir Besuche. Das ist nicht erforderlich. Das Skript lädt erst nach „Akzeptieren“.',
        'Cloudflare kann eigene Sicherheits-Cookies setzen. Wir nutzen keine Werbe-Pixel und kein Google Analytics.',
      ]),
      section('app', 'App Blind Tennis Referee', [
        'Die Android-App und die Schiedsrichter-PWA dienen der Leitung: Turnier, Platz, PIN, Namen, Stand, Statistik und Sync.',
        'Die App erstellt kein Marketingprofil. Sie kann Sprache, Design, Spielhistorie und Sync-Diagnose speichern.',
        'Bei jeder Verbindung hängt die App ANDROID_ID sowie Hersteller und Modell des Telefons oder Tablets an. Wir speichern sie, damit eine Hilfeanfrage und die Anwesenheitsliste das Gerät benennen können. Der Nutzer kann das nicht abschalten. Wir nutzen die Kennung nicht für Werbung.',
        'Diese Erklärung gilt auch für die App. Den Link finden Sie in den Einstellungen.',
      ]),
      section('updates', 'Änderungen', [
        'Wenn sich die Verarbeitung ändert, aktualisieren wir diese Seite und das Datum oben. Die aktuelle Fassung steht unter /privacy.',
      ]),
    ],
  ),
  it: page(
    'it',
    'Informativa sulla privacy',
    'Questo documento spiega come Vest Media tratta i dati personali su blindtennis.app (punteggi live, ufficio torneo, admin, PWA arbitro) e nell’app Blind Tennis Referee.',
    'Ultimo aggiornamento: {date}',
    'Indice',
    [
      section('controller', 'Titolare e contatti', [
        'Il titolare è Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Polonia, NIP 6912580993.',
        'Domande sulla privacy: contact@blindtennis.app (inoltrato a kontakt@vestmedia.pl) oppure +48 726 673 806.',
      ]),
      section('data', 'Quali dati trattiamo', [
        'I dati dipendono da come usi il servizio.',
      ], [
        'Visitatori del tabellone: indirizzo IP, orario, URL e browser — nei log del server e presso Cloudflare.',
        'Giocatori: nome, cognome, paese, genere, categoria B1–B4, foto se l’organizzatore la carica, risultati, tabelloni, programma e storico. La categoria B1–B4 riguarda la disabilità visiva ed è una categoria particolare.',
        'Arbitri e staff: nome o iniziali, campo, PIN, lingua e tema, dati del dispositivo per la sincronizzazione.',
        'L’app Android invia ANDROID_ID, produttore e modello del telefono o del tablet al nostro server, per distinguere dispositivi dello stesso modello. Non è un ID pubblicitario. Non lo passiamo a terzi.',
        'Ufficio e admin: password, cookie di sessione e indirizzo e-mail dei report, se impostato.',
        'Profilo del giocatore: i risultati di tutti i tornei in un unico posto (bilancio, medaglie, partite, scontri diretti) e la data di nascita, se l\'organizzatore la fornisce. Conserviamo la data di nascita e nel profilo mostriamo solo l\'età in anni.',
      ]),
      section('purposes', 'Finalità e basi giuridiche', [
        'Non vendiamo i dati e non li usiamo per pubblicità.',
      ], [
        'Pubblicazione dei risultati — art. 6, par. 1, lett. b o f GDPR.',
        'Categoria B1–B4 su tabellone e profilo — art. 9, par. 2, lett. e o a GDPR.',
        'Account ufficio e admin — art. 6, par. 1, lett. f GDPR.',
        'Log tecnici — art. 6, par. 1, lett. f GDPR.',
        'Statistiche delle visite — solo con consenso, art. 6, par. 1, lett. a GDPR.',
        'Profilo del giocatore ed età — art. 6, par. 1, lett. f GDPR (legittimo interesse: la storia sportiva del giocatore in un unico posto). Puoi opporti — vedi «I tuoi diritti».',
      ]),
      section('recipients', 'Destinatari', [
        'I dati vanno solo ai soggetti elencati qui sotto.',
      ], [
        'Cloudflare — consegna e protezione del sito.',
        'Hosting Vest Media — database e file.',
        'Statistiche delle visite su stats.dawidsuchodolski.pl — solo se accetti.',
        'Google Play — se usi l’app Android (requisiti dello store, non marketing).',
        'L’organizzatore del torneo — inserisce e vede i dati dei giocatori.',
        'ElevenLabs — la voce che legge il punteggio. Inviamo il testo da leggere: nomi dei giocatori, nome del campo e punteggio. La registrazione finita la conserviamo noi.',
        'Google (Gemini) — aiuto per importare un elenco di giocatori, solo se l’organizzatore lo attiva. Inviamo solo le righe poco chiare: nome, cognome, sesso e Paese. Prima dell’invio togliamo categoria, data di nascita, telefono ed e-mail.',
        'Google Drive, Oracle Cloud e Mikrus — copie di sicurezza cifrate. Queste aziende non hanno la chiave per leggerle.',
        'Google, Apple, Mozilla o Microsoft — consegna delle notifiche sulle partite, solo se le attivi nel browser.',
      ]),
      section('transfers', 'Trasferimenti fuori dal SEE', [
        'Cloudflare può trattare dati su server fuori dal SEE, con clausole contrattuali standard e altre garanzie GDPR.',
        'ElevenLabs conserva i dati negli Stati Uniti e Google può trattarli fuori dal SEE. Entrambe si basano sul Data Privacy Framework UE-USA o su clausole contrattuali standard.',
        'Per il resto, i dati arrivano in altri Paesi solo se lo richiedono Google Play, le nostre copie di sicurezza o le notifiche del tuo browser.',
      ]),
      section('retention', 'Tempi di conservazione', [], [
        'Risultati e tabelloni con i nomi dei giocatori — per l’archivio del torneo, di solito fino alla cancellazione del torneo. Le richieste di rimozione del nome vengono valutate singolarmente.',
        'Log del server e Cloudflare — di solito alcune settimane, poi cancellati o anonimizzati.',
        'Sessioni ufficio e admin — fino al logout o alla scadenza del cookie.',
        'Consenso alle statistiche — nel browser, finché non cancelli i dati del sito.',
        'Foto dei giocatori — fino alla rimozione da parte di un amministratore.',
        'Data di nascita e profilo del giocatore — finché i risultati del giocatore restano nell\'archivio, o fino a un\'opposizione o a una richiesta di cancellazione.',
        'Copie di sicurezza del database — quelle giornaliere fino a 30 giorni, una per ogni mese fino a 12 mesi. I dati cancellati dal servizio spariscono dalle copie dopo questo periodo.',
      ]),
      section('rights', 'I tuoi diritti', [
        'Puoi chiedere accesso, rettifica, cancellazione, limitazione, portabilità e opporti al trattamento. Puoi revocare il consenso alle statistiche in qualsiasi momento.',
        'Puoi presentare reclamo al Garante polacco (uodo.gov.pl) o alla tua autorità locale.',
        'Se sei un giocatore, contatta prima l’organizzatore. Puoi anche scrivere a contact@blindtennis.app.',
        'Per opporti, correggere o cancellare i dati scrivi a contact@blindtennis.app (in ogni profilo c\'è il pulsante «Scrivi per i tuoi dati»). Rispondiamo entro un mese. Su richiesta cancelliamo la foto, la data di nascita e l\'età e, se lo desideri, anche il paese, e nascondiamo il profilo pubblico del giocatore. Nome e cognome restano nei risultati dei tornei disputati, perché i risultati sono un archivio della competizione e riguardano anche gli altri giocatori. Se vuoi che sia rimosso anche il nome, scrivici il motivo — valutiamo ogni richiesta di questo tipo singolarmente.',
      ]),
      section('analityka', 'Cookie e statistiche', [
        'Dati essenziali sul dispositivo: lingua, tema, sessione ufficio o admin. Servono al sito, quindi non chiediamo il consenso — li descriviamo qui.',
        'Su stats.dawidsuchodolski.pl contiamo le visite. Non è essenziale. Lo script parte solo dopo Accetta.',
        'Cloudflare può impostare cookie di sicurezza. Non usiamo pixel pubblicitari né Google Analytics.',
      ]),
      section('app', 'App Blind Tennis Referee', [
        'L’app Android e la PWA arbitro servono a dirigere: torneo, campo, PIN, nomi, punteggio, statistiche e sync.',
        'L’app non crea un profilo di marketing. Può salvare lingua, tema, storico e diagnostica di sync.',
        'A ogni connessione l’app allega ANDROID_ID, il produttore e il modello del telefono o del tablet. Li conserviamo per riconoscere il dispositivo in una richiesta di aiuto e nell’elenco presenze. L’utente non può disattivarlo. Non lo usiamo per la pubblicità.',
        'Questa informativa vale anche per l’app. Il link è in Impostazioni.',
      ]),
      section('updates', 'Modifiche', [
        'Se il trattamento cambia, aggiorniamo questa pagina e la data in alto. La versione corrente è sempre su /privacy.',
      ]),
    ],
  ),
  es: page(
    'es',
    'Política de privacidad',
    'Este documento explica cómo Vest Media trata datos personales en blindtennis.app (marcadores en directo, oficina de competición, administración, PWA de árbitro) y en la app Blind Tennis Referee.',
    'Última actualización: {date}',
    'Índice',
    [
      section('controller', 'Responsable y contacto', [
        'El responsable es Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Polonia, NIP 6912580993.',
        'Consultas de privacidad: contact@blindtennis.app (se reenvía a kontakt@vestmedia.pl) o +48 726 673 806.',
      ]),
      section('data', 'Qué datos tratamos', [
        'Los datos dependen de cómo uses el servicio.',
      ], [
        'Visitantes del marcador: dirección IP, hora, URL y navegador — en registros del servidor y en Cloudflare.',
        'Jugadores: nombre, apellidos, país, género, categoría B1–B4, foto si el organizador la sube, resultados, cuadros, calendario e historial. La categoría B1–B4 se refiere a discapacidad visual y es una categoría especial.',
        'Árbitros y equipo: nombre o iniciales, pista, PIN, idioma y tema, datos del dispositivo para la sincronización.',
        'La app de Android envía ANDROID_ID, fabricante y modelo del teléfono o de la tableta a nuestro servidor, para distinguir dispositivos del mismo modelo. No es un identificador publicitario. No lo cedemos a terceros.',
        'Oficina y administración: contraseña, cookie de sesión y correo de informes si está configurado.',
        'Perfil del jugador: los resultados de todos los torneos en un solo lugar (balance, medallas, partidos, enfrentamientos) y la fecha de nacimiento, si el organizador la facilita. Guardamos la fecha de nacimiento y en el perfil solo mostramos la edad en años.',
      ]),
      section('purposes', 'Fines y bases jurídicas', [
        'No vendemos datos ni los usamos para publicidad.',
      ], [
        'Publicar resultados — art. 6.1.b o f del RGPD.',
        'Categoría B1–B4 en el marcador y el perfil — art. 9.2.e o a del RGPD.',
        'Cuentas de oficina y admin — art. 6.1.f del RGPD.',
        'Registros técnicos — art. 6.1.f del RGPD.',
        'Analítica de visitas — solo con consentimiento, art. 6.1.a del RGPD.',
        'Perfil del jugador y edad — art. 6.1.f RGPD (interés legítimo: el historial deportivo del jugador en un solo lugar). Puedes oponerte — ver «Tus derechos».',
      ]),
      section('recipients', 'Destinatarios', [
        'Los datos solo llegan a las entidades que figuran a continuación.',
      ], [
        'Cloudflare — entrega y protección del sitio.',
        'Alojamiento de Vest Media — base de datos y archivos.',
        'Analítica de visitas en stats.dawidsuchodolski.pl — solo si aceptas.',
        'Google Play — si usas la app de Android (requisito de la tienda, no marketing).',
        'El organizador del torneo — introduce y ve los datos de los jugadores.',
        'ElevenLabs — la voz que lee el marcador. Enviamos el texto que se va a leer: nombres de los jugadores, nombre de la pista y marcador. La grabación final la guardamos nosotros.',
        'Google (Gemini) — ayuda para importar una lista de jugadores, solo si el organizador la activa. Enviamos únicamente las líneas poco claras: nombre, apellidos, sexo y país. Antes de enviarlas quitamos la categoría, la fecha de nacimiento, el teléfono y el correo electrónico.',
        'Google Drive, Oracle Cloud y Mikrus — copias de seguridad cifradas. Estas empresas no tienen la clave para leerlas.',
        'Google, Apple, Mozilla o Microsoft — entrega de los avisos de partidos, solo si los activas en el navegador.',
      ]),
      section('transfers', 'Transferencias fuera del EEE', [
        'Cloudflare puede tratar datos en servidores fuera del EEE, con cláusulas contractuales tipo y otras garantías del RGPD.',
        'ElevenLabs guarda los datos en Estados Unidos y Google puede tratarlos fuera del EEE. Ambas se basan en el Marco de Privacidad de Datos UE-EE. UU. o en cláusulas contractuales tipo.',
        'Por lo demás, los datos solo llegan a otros países cuando lo requieren Google Play, nuestras copias de seguridad o los avisos de tu navegador.',
      ]),
      section('retention', 'Plazo de conservación', [], [
        'Resultados y cuadros con los nombres de los jugadores — en el archivo del torneo, normalmente hasta que se borre el torneo. Las solicitudes para eliminar un nombre se estudian de forma individual.',
        'Registros del servidor y Cloudflare — unas semanas, luego se borran o se anonimizan.',
        'Sesiones de oficina y admin — hasta cerrar sesión o caducar la cookie.',
        'Consentimiento de analítica — en el navegador hasta que borres los datos del sitio.',
        'Fotos de jugadores — hasta que un administrador las quite.',
        'Fecha de nacimiento y perfil del jugador — mientras los resultados del jugador sigan en el archivo, o hasta una oposición o una solicitud de supresión.',
        'Copias de seguridad de la base de datos — las diarias hasta 30 días y una de cada mes hasta 12 meses. Los datos borrados del servicio desaparecen de las copias pasado ese plazo.',
      ]),
      section('rights', 'Tus derechos', [
        'Puedes pedir acceso, rectificación, supresión, limitación, portabilidad u oponerte al tratamiento. Puedes retirar el consentimiento de analítica en cualquier momento.',
        'Puedes reclamar ante la autoridad polaca (uodo.gov.pl) o la tuya local.',
        'Si eres jugador, contacta primero con el organizador. También puedes escribir a contact@blindtennis.app.',
        'Para oponerte, rectificar o suprimir datos escribe a contact@blindtennis.app (cada perfil tiene el botón «Escribir sobre tus datos»). Respondemos en un mes. A petición borramos la foto, la fecha de nacimiento y la edad y, si lo deseas, también el país, y ocultamos el perfil público del jugador. El nombre y los apellidos se mantienen en los resultados de los torneos disputados, porque los resultados son un archivo de la competición y afectan también a los demás jugadores. Si quieres que se elimine también tu nombre, escríbenos el motivo — estudiamos cada solicitud de este tipo de forma individual.',
      ]),
      section('analityka', 'Cookies y analítica', [
        'Datos esenciales en el dispositivo: idioma, tema, sesión de oficina o admin. El sitio los necesita, así que no pedimos consentimiento: los describimos aquí.',
        'En stats.dawidsuchodolski.pl contamos visitas. No es imprescindible. El script se carga solo tras Aceptar.',
        'Cloudflare puede poner cookies de seguridad. No usamos píxeles publicitarios ni Google Analytics.',
      ]),
      section('app', 'App Blind Tennis Referee', [
        'La app de Android y la PWA de árbitro sirven para arbitrar: torneo, pista, PIN, nombres, marcador, estadísticas y sincronización.',
        'La app no crea un perfil de marketing. Puede guardar idioma, tema, historial y diagnóstico de sincronización.',
        'En cada conexión la app adjunta ANDROID_ID, el fabricante y el modelo del teléfono o de la tableta. Los guardamos para reconocer el dispositivo en una petición de ayuda y en la lista de presencia. El usuario no puede desactivarlo. No lo usamos para publicidad.',
        'Esta política también cubre la app. El enlace está en Ajustes.',
      ]),
      section('updates', 'Cambios', [
        'Si cambia el tratamiento, actualizaremos esta página y la fecha. La versión vigente está siempre en /privacy.',
      ]),
    ],
  ),
  fr: page(
    'fr',
    'Politique de confidentialité',
    'Ce document explique comment Vest Media traite les données personnelles sur blindtennis.app (scores en direct, bureau du tournoi, administration, PWA arbitre) et dans l’application Blind Tennis Referee.',
    'Dernière mise à jour : {date}',
    'Sommaire',
    [
      section('controller', 'Responsable et contact', [
        'Le responsable est Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Pologne, NIP 6912580993.',
        'Questions de confidentialité : contact@blindtennis.app (renvoyé vers kontakt@vestmedia.pl) ou +48 726 673 806.',
      ]),
      section('data', 'Quelles données nous traitons', [
        'Les données dépendent de votre usage du service.',
      ], [
        'Visiteurs du tableau : adresse IP, heure, URL et navigateur — dans les journaux serveur et chez Cloudflare.',
        'Joueurs : prénom, nom, pays, genre, catégorie B1–B4, photo si l’organisateur en ajoute une, résultats, tableaux, programme et historique. La catégorie B1–B4 concerne un handicap visuel : donnée particulière.',
        'Arbitres et équipe : nom ou initiales, court, code PIN, langue et thème, données de l’appareil pour la synchronisation.',
        'L’application Android envoie ANDROID_ID, le fabricant et le modèle du téléphone ou de la tablette à notre serveur, afin de distinguer des appareils du même modèle. Ce n’est pas un identifiant publicitaire. Nous ne le transmettons pas à des tiers.',
        'Bureau et administration : mot de passe, cookie de session et e-mail de rapports s’il est renseigné.',
        'Profil du joueur : les résultats de tous les tournois au même endroit (bilan, médailles, matchs, face-à-face) et la date de naissance, si l\'organisateur la fournit. Nous conservons la date de naissance et n\'affichons que l\'âge en années sur le profil.',
      ]),
      section('purposes', 'Finalités et bases légales', [
        'Nous ne vendons pas les données et ne les utilisons pas pour la publicité.',
      ], [
        'Publication des résultats — art. 6, § 1, b ou f du RGPD.',
        'Catégorie B1–B4 sur le tableau et le profil — art. 9, § 2, e ou a du RGPD.',
        'Comptes bureau et admin — art. 6, § 1, f du RGPD.',
        'Journaux techniques — art. 6, § 1, f du RGPD.',
        'Statistiques de visite — uniquement avec consentement, art. 6, § 1, a du RGPD.',
        'Profil du joueur et âge — art. 6, par. 1, point f du RGPD (intérêt légitime : l\'historique sportif du joueur au même endroit). Vous pouvez vous y opposer — voir « Vos droits ».',
      ]),
      section('recipients', 'Destinataires', [
        'Les données ne vont qu’aux acteurs cités ci-dessous.',
      ], [
        'Cloudflare — diffusion et protection du site.',
        'Hébergement Vest Media — base et fichiers.',
        'Statistiques de visite sur stats.dawidsuchodolski.pl — seulement si vous acceptez.',
        'Google Play — si vous utilisez l’application Android (exigence du store, pas du marketing).',
        'L’organisateur du tournoi — saisit et voit les données des joueurs.',
        'ElevenLabs — la voix qui lit le score. Nous envoyons le texte à lire : noms des joueurs, nom du court et score. Nous conservons nous-mêmes l’enregistrement final.',
        'Google (Gemini) — aide à l’importation d’une liste de joueurs, seulement si l’organisateur l’active. Nous n’envoyons que les lignes peu claires : prénom, nom, sexe et pays. Avant l’envoi, nous retirons la catégorie, la date de naissance, le téléphone et l’adresse e-mail.',
        'Google Drive, Oracle Cloud et Mikrus — sauvegardes chiffrées. Ces entreprises n’ont pas la clé pour les lire.',
        'Google, Apple, Mozilla ou Microsoft — envoi des notifications de match, seulement si vous les activez dans votre navigateur.',
      ]),
      section('transfers', 'Transferts hors EEE', [
        'Cloudflare peut traiter des données sur des serveurs hors EEE, avec des clauses types et d’autres garanties RGPD.',
        'ElevenLabs conserve les données aux États-Unis et Google peut les traiter hors de l’EEE. Les deux s’appuient sur le cadre de protection des données UE–États-Unis (Data Privacy Framework) ou sur des clauses contractuelles types.',
        'Pour le reste, les données ne vont vers d’autres pays que si Google Play, nos sauvegardes ou les notifications de votre navigateur l’exigent.',
      ]),
      section('retention', 'Durée de conservation', [], [
        'Résultats et tableaux avec les noms des joueurs — pour les archives du tournoi, en général jusqu’à la suppression du tournoi. Les demandes de suppression d’un nom sont examinées individuellement.',
        'Journaux serveur et Cloudflare — quelques semaines, puis suppression ou anonymisation.',
        'Sessions bureau et admin — jusqu’à déconnexion ou expiration du cookie.',
        'Consentement analytics — dans le navigateur jusqu’à effacement des données du site.',
        'Photos des joueurs — jusqu’à suppression par un administrateur.',
        'Date de naissance et profil du joueur — tant que les résultats du joueur restent dans l\'archive, ou jusqu\'à une opposition ou une demande d\'effacement.',
        'Sauvegardes de la base — les quotidiennes jusqu’à 30 jours, une par mois jusqu’à 12 mois. Les données supprimées du service disparaissent des sauvegardes après ce délai.',
      ]),
      section('rights', 'Vos droits', [
        'Vous pouvez demander l’accès, la rectification, l’effacement, la limitation, la portabilité ou vous opposer. Vous pouvez retirer le consentement analytics à tout moment.',
        'Vous pouvez saisir le président de l’autorité polonaise (uodo.gov.pl) ou votre autorité locale.',
        'Si vous êtes joueur, contactez d’abord l’organisateur. Vous pouvez aussi écrire à contact@blindtennis.app.',
        'Pour vous opposer, rectifier ou effacer des données, écrivez à contact@blindtennis.app (chaque profil a le bouton « Écrire au sujet de vos données »). Nous répondons dans un délai d\'un mois. Sur demande, nous supprimons la photo, la date de naissance et l\'âge et, si vous le souhaitez, le pays, et nous masquons le profil public du joueur. Le prénom et le nom restent dans les résultats des tournois joués, car les résultats constituent une archive de la compétition et concernent aussi les autres joueurs. Si vous souhaitez que votre nom soit aussi supprimé, écrivez-nous pourquoi — nous examinons chaque demande de ce type individuellement.',
      ]),
      section('analityka', 'Cookies et statistiques', [
        'Données essentielles sur l’appareil : langue, thème, session bureau ou admin. Le site en a besoin : pas de consentement, mais une information ici.',
        'Sur stats.dawidsuchodolski.pl nous comptons les visites. Ce n’est pas indispensable. Le script ne se charge qu’après Accepter.',
        'Cloudflare peut poser ses propres cookies de sécurité. Nous n’utilisons ni pixel publicitaire ni Google Analytics.',
      ]),
      section('app', 'Application Blind Tennis Referee', [
        'L’application Android et la PWA arbitre servent à arbitrer : tournoi, court, code PIN, noms, score, statistiques et synchronisation.',
        'L’application ne crée pas de profil marketing. Elle peut enregistrer langue, thème, historique et diagnostic de sync.',
        'À chaque connexion l’application joint ANDROID_ID, le fabricant et le modèle du téléphone ou de la tablette. Nous les conservons pour reconnaître l’appareil dans une demande d’aide et dans la liste de présence. L’utilisateur ne peut pas le désactiver. Nous ne l’utilisons pas pour la publicité.',
        'Cette politique couvre aussi l’application. Le lien est dans Réglages.',
      ]),
      section('updates', 'Modifications', [
        'Si le traitement change, nous mettrons à jour cette page et la date. La version en vigueur est toujours sur /privacy.',
      ]),
    ],
  ),
  lt: page(
    'lt',
    'Privatumo politika',
    'Šis dokumentas paaiškina, kaip Vest Media tvarko asmens duomenis svetainėje blindtennis.app (gyvi rezultatai, turnyro biuras, administracija, teisėjo PWA) ir programėlėje Blind Tennis Referee.',
    'Paskutinį kartą atnaujinta: {date}',
    'Turinys',
    [
      section('controller', 'Duomenų valdytojas ir kontaktai', [
        'Duomenų valdytojas yra Vest Media — Dawid Suchodolski, ul. Wrocławska 15/7, 59-220 Legnica, Lenkija, NIP 6912580993.',
        'Privatumo klausimai: contact@blindtennis.app (nukreipiama į kontakt@vestmedia.pl) arba +48 726 673 806.',
      ]),
      section('data', 'Kokius duomenis tvarkome', [
        'Duomenys priklauso nuo to, kaip naudojatės paslauga.',
      ], [
        'Rezultatų lentos lankytojai: IP adresas, laikas, URL ir naršyklė — serverio žurnaluose ir Cloudflare.',
        'Žaidėjai: vardas, pavardė, šalis, lytis, kategorija B1–B4, nuotrauka, jei organizatorius ją įkelia, rezultatai, lentelės, tvarkaraštis ir istorija. Kategorija B1–B4 susijusi su regos negalia — tai ypatingų kategorijų duomenys.',
        'Teisėjai ir komanda: vardas ar inicialai, kortas, PIN, kalba ir tema, įrenginio duomenys sinchronizacijai.',
        'Android programėlė siunčia ANDROID_ID, gamintoją ir telefono ar planšetės modelį į mūsų serverį, kad atskirtume vienodus įrenginius. Tai ne reklamos identifikatorius. Trečiosioms šalims jo neperduodame.',
        'Biuras ir administratorius: slaptažodis, sesijos slapukas ir ataskaitų el. paštas, jei nustatytas.',
        'Žaidėjo profilis: visų turnyrų rezultatai vienoje vietoje (balansas, medaliai, mačai, tarpusavio rezultatai) ir gimimo data, jei ją pateikia organizatorius. Gimimo datą saugome, o profilyje rodome tik amžių metais.',
      ]),
      section('purposes', 'Tikslai ir teisiniai pagrindai', [
        'Duomenų neparduodame ir nenaudojame reklamai.',
      ], [
        'Turnyro rezultatų skelbimas — BDAR 6 str. 1 d. b arba f punktai.',
        'Kategorija B1–B4 lentoje ir profilyje — BDAR 9 str. 2 d. e arba a punktai.',
        'Biuro ir administratoriaus paskyros — BDAR 6 str. 1 d. f punktas.',
        'Techniniai žurnalai — BDAR 6 str. 1 d. f punktas.',
        'Apsilankymų statistika — tik su sutikimu, BDAR 6 str. 1 d. a punktas.',
        'Žaidėjo profilis ir amžius — BDAR 6 str. 1 d. f punktas (teisėtas interesas: žaidėjo varžybų istorija vienoje vietoje). Galite nesutikti — žr. „Jūsų teisės“.',
      ]),
      section('recipients', 'Gavėjai', [
        'Duomenys perduodami tik toliau nurodytiems gavėjams.',
      ], [
        'Cloudflare — svetainės pristatymas ir apsauga.',
        'Vest Media talpinimas — duomenų bazė ir failai.',
        'Apsilankymų statistika adresu stats.dawidsuchodolski.pl — tik jei sutinkate.',
        'Google Play — jei naudojate Android programėlę (parduotuvės reikalavimas, ne rinkodara).',
        'Turnyro organizatorius — įveda ir mato žaidėjų duomenis.',
        '„ElevenLabs“ — balsas, skaitantis rezultatą. Siunčiame skaitomą tekstą: žaidėjų vardus ir pavardes, aikštelės pavadinimą ir rezultatą. Gatavą įrašą saugome patys.',
        '„Google“ (Gemini) — pagalba importuojant žaidėjų sąrašą, tik jei organizatorius ją įjungia. Siunčiame tik neaiškias eilutes: vardą, pavardę, lytį ir šalį. Prieš siųsdami pašaliname kategoriją, gimimo datą, telefoną ir el. paštą.',
        '„Google Drive“, „Oracle Cloud“ ir „Mikrus“ — šifruotos atsarginės kopijos. Šios įmonės neturi rakto joms perskaityti.',
        '„Google“, „Apple“, „Mozilla“ arba „Microsoft“ — pranešimų apie mačus pristatymas, tik jei juos įjungiate naršyklėje.',
      ]),
      section('transfers', 'Perdavimas už EEE ribų', [
        'Cloudflare gali tvarkyti duomenis serveriuose už EEE, taikydama standartines sutarčių sąlygas ir kitas BDAR garantijas.',
        '„ElevenLabs“ saugo duomenis JAV, o „Google“ gali juos tvarkyti už EEE ribų. Abi įmonės remiasi ES ir JAV duomenų privatumo sistema (Data Privacy Framework) arba standartinėmis sutarčių sąlygomis.',
        'Be to, į kitas valstybes duomenys patenka tik tada, kai to reikia „Google Play“, mūsų atsarginėms kopijoms arba jūsų naršyklės pranešimams.',
      ]),
      section('retention', 'Saugojimo trukmė', [], [
        'Rezultatai ir lentelės su žaidėjų pavardėmis — turnyro archyve, paprastai iki turnyro ištrynimo. Prašymus pašalinti pavardę nagrinėjame individualiai.',
        'Serverio ir Cloudflare žurnalai — paprastai kelias savaites, tada ištrinami arba nuasmeninami.',
        'Biuro ir administratoriaus sesijos — iki atsijungimo arba slapuko pabaigos.',
        'Statistikos sutikimas — naršyklėje, kol išvalote svetainės duomenis.',
        'Žaidėjų nuotraukos — kol administratorius jas pašalina.',
        'Gimimo data ir žaidėjo profilis — kol žaidėjo rezultatai lieka archyve arba kol pareiškiamas nesutikimas ar prašymas ištrinti.',
        'Duomenų bazės atsarginės kopijos — kasdienės iki 30 dienų, viena kiekvieno mėnesio iki 12 mėnesių. Iš paslaugos ištrinti duomenys po šio laiko dingsta ir iš kopijų.',
      ]),
      section('rights', 'Jūsų teisės', [
        'Galite prašyti susipažinti, ištaisyti, ištrinti, apriboti tvarkymą, perkelti duomenis arba nesutikti. Statistikos sutikimą galite atšaukti bet kada.',
        'Galite skųstis Lenkijos duomenų apsaugos tarnybos pirmininkui (uodo.gov.pl) arba savo priežiūros institucijai.',
        'Jei esate žaidėjas, pirmiausia kreipkitės į organizatorių. Taip pat galite rašyti contact@blindtennis.app.',
        'Norėdami nesutikti, ištaisyti ar ištrinti duomenis, rašykite contact@blindtennis.app (kiekviename profilyje yra mygtukas „Rašyti dėl duomenų“). Atsakome per mėnesį. Paprašius ištriname nuotrauką, gimimo datą ir amžių, o pageidaujant ir šalį, bei paslepiame viešą žaidėjo profilį. Vardas ir pavardė sužaistų turnyrų rezultatuose lieka, nes rezultatai yra varžybų archyvas ir yra susiję ir su kitais žaidėjais. Jei norite, kad būtų pašalinta ir pavardė, parašykite kodėl — kiekvieną tokį prašymą nagrinėjame individualiai.',
      ]),
      section('analityka', 'Slapukai ir statistika', [
        'Būtini įrenginio duomenys: kalba, tema, biuro arba administratoriaus sesija. Jų svetainei reikia, todėl sutikimo neprašome — aprašome čia.',
        'Adresu stats.dawidsuchodolski.pl skaičiuojame apsilankymus. Tai nebūtina. Scenarijus įkeliamas tik po Sutinku.',
        'Cloudflare gali nustatyti saugos slapukus. Nenaudojame reklamos pikselių ir Google Analytics.',
      ]),
      section('app', 'Programėlė Blind Tennis Referee', [
        'Android programėlė ir teisėjo PWA skirti teisėjavimui: turnyras, kortas, PIN, vardai, rezultatas, statistika ir sinchronizacija.',
        'Programėlė nekuria rinkodaros profilio. Gali saugoti kalbą, temą, mačų istoriją ir sinchronizacijos diagnostiką.',
        'Kiekvieno ryšio metu programėlė prideda ANDROID_ID, gamintoją ir telefono ar planšetės modelį. Saugome juos, kad pagalbos prašymas ir dalyvavimo sąrašas atpažintų įrenginį. Naudotojas negali to išjungti. Reklamai šio identifikatoriaus nenaudojame.',
        'Ši politika taikoma ir programėlei. Nuoroda yra Nustatymuose.',
      ]),
      section('updates', 'Pakeitimai', [
        'Jei tvarkymas pasikeis, atnaujinsime šį puslapį ir datą viršuje. Aktuali versija visada yra /privacy.',
      ]),
    ],
  ),
};

export function getPrivacyContent(lang) {
  return PRIVACY_CONTENT[lang] || PRIVACY_CONTENT.pl;
}

export function privacySectionIds(lang = 'pl') {
  return (getPrivacyContent(lang).sections || []).map((item) => item.id);
}
