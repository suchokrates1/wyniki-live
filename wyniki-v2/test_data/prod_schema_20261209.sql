-- Schema of the production database on 2026-12-09 (sqlite_master, no rows).
-- test_schema.py migrates a database built from it and compares it with one built from nothing.
CREATE INDEX idx_audit_log_tournament ON audit_log(tournament_id, id);
CREATE INDEX idx_category_start_numbers_tid ON category_start_numbers(tournament_id);
CREATE INDEX idx_court_streams_date ON tournament_court_streams(stream_date);
CREATE INDEX idx_matches_client_uuid ON matches(client_match_uuid);
CREATE INDEX idx_matches_schedule_id ON matches(schedule_id);
CREATE INDEX idx_player_classifications_player ON player_classifications(global_player_id, effective_date);
CREATE INDEX idx_push_subscription_players_key ON push_subscription_players(player_key);
CREATE INDEX idx_push_subscriptions_court ON push_subscriptions(court_id);
CREATE INDEX idx_series_tournaments_tournament ON series_tournaments(tournament_id);
CREATE INDEX idx_tournament_categories_tid ON tournament_categories(tournament_id, sort_order);
CREATE INDEX idx_tournament_schedule_court ON tournament_schedule(tournament_id, court_id, day_date, scheduled_time);
CREATE INDEX idx_tournament_schedule_day ON tournament_schedule(tournament_id, day_date, sort_order);
CREATE INDEX idx_tournament_schedule_match ON tournament_schedule(match_id);
CREATE INDEX idx_tournament_teams_tid ON tournament_teams(tournament_id, category_id);
CREATE TABLE accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL DEFAULT '',
            disabled INTEGER NOT NULL DEFAULT 0,
            last_login_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        , language TEXT NOT NULL DEFAULT 'en', is_admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE app_settings (
              key TEXT PRIMARY KEY,
              value TEXT
            );
CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER,
            account_email TEXT NOT NULL DEFAULT '',
            tournament_id INTEGER,
            action TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
CREATE TABLE bracket_group_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                player_id INTEGER,
                player_name TEXT NOT NULL, team_id INTEGER,
                FOREIGN KEY (group_id) REFERENCES bracket_groups(id) ON DELETE CASCADE
            );
CREATE TABLE bracket_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                order_num INTEGER DEFAULT 0, tournament_category_id INTEGER, play_format TEXT NOT NULL DEFAULT 'groups_knockout',
                FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE
            );
CREATE TABLE bracket_knockout (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL,
                phase TEXT NOT NULL,
                position INTEGER DEFAULT 1,
                player1_name TEXT,
                player2_name TEXT,
                winner_name TEXT,
                score_summary TEXT, finish_reason TEXT DEFAULT 'normal', result_note TEXT, winner_to TEXT, loser_to TEXT,
                FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE
            );
CREATE TABLE category_start_number_counters (
            category_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            last_number INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (category_id, kind),
            FOREIGN KEY (category_id) REFERENCES tournament_categories(id) ON DELETE CASCADE
        );
CREATE TABLE category_start_numbers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id INTEGER NOT NULL,
            category_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            competitor_id INTEGER NOT NULL,
            start_number INTEGER NOT NULL,
            FOREIGN KEY (category_id) REFERENCES tournament_categories(id) ON DELETE CASCADE,
            UNIQUE(category_id, kind, competitor_id),
            UNIQUE(category_id, kind, start_number)
        );
CREATE TABLE classification_reviews (
            tournament_id INTEGER NOT NULL,
            global_player_id INTEGER NOT NULL,
            decision TEXT NOT NULL,
            classification TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (tournament_id, global_player_id),
            FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE,
            FOREIGN KEY (global_player_id) REFERENCES global_players(id) ON DELETE CASCADE
        );
CREATE TABLE courts (
              kort_id TEXT PRIMARY KEY,
              overlay_id TEXT
            , pin TEXT DEFAULT '0000', active INTEGER DEFAULT 1, name TEXT, tournament_id INTEGER, display_order INTEGER DEFAULT 0);
CREATE TABLE final_placings (
            tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
            player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
            band TEXT NOT NULL,
            PRIMARY KEY (tournament_id, player_id)
        );
CREATE TABLE global_players (
	id INTEGER NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	gender VARCHAR(1), 
	birth_date VARCHAR(10), 
	country VARCHAR(10), 
	category VARCHAR(100), 
	photo_url VARCHAR(500), 
	notes TEXT, 
	created_at VARCHAR(50), 
	PRIMARY KEY (id)
);
CREATE TABLE match_history (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      kort_id TEXT NOT NULL,
      ended_ts TEXT NOT NULL,
      duration_seconds INTEGER NOT NULL,
      player_a TEXT,
      player_b TEXT,
      set1_a INTEGER,
      set1_b INTEGER,
      set2_a INTEGER,
      set2_b INTEGER,
      tie_a INTEGER,
      tie_b INTEGER
    , set1_tb_a INTEGER DEFAULT 0, set1_tb_b INTEGER DEFAULT 0, set2_tb_a INTEGER DEFAULT 0, set2_tb_b INTEGER DEFAULT 0, category TEXT, phase TEXT DEFAULT 'Grupowa', match_id INTEGER, stats_mode TEXT, score_a TEXT, score_b TEXT, sets_history TEXT, tournament_id INTEGER, finish_reason TEXT DEFAULT 'normal', winner_name TEXT, injured_player_name TEXT, result_note TEXT);
CREATE TABLE match_statistics (
	id INTEGER NOT NULL, 
	match_id INTEGER NOT NULL, 
	player1_aces INTEGER, 
	player1_double_faults INTEGER, 
	player1_winners INTEGER, 
	player1_forced_errors INTEGER, 
	player1_unforced_errors INTEGER, 
	player1_first_serves INTEGER, 
	player1_first_serves_in INTEGER, 
	player1_first_serve_percentage FLOAT, 
	player2_aces INTEGER, 
	player2_double_faults INTEGER, 
	player2_winners INTEGER, 
	player2_forced_errors INTEGER, 
	player2_unforced_errors INTEGER, 
	player2_first_serves INTEGER, 
	player2_first_serves_in INTEGER, 
	player2_first_serve_percentage FLOAT, 
	match_duration_ms BIGINT, 
	winner VARCHAR(200), 
	received_at VARCHAR(50), stats_mode TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (match_id), 
	FOREIGN KEY(match_id) REFERENCES matches (id) ON DELETE CASCADE
);
CREATE TABLE matches (
	id INTEGER NOT NULL, 
	court_id VARCHAR(50) NOT NULL, 
	player1_name VARCHAR(200) NOT NULL, 
	player2_name VARCHAR(200) NOT NULL, 
	status VARCHAR(20), 
	player1_sets INTEGER, 
	player2_sets INTEGER, 
	player1_games INTEGER, 
	player2_games INTEGER, 
	player1_points INTEGER, 
	player2_points INTEGER, 
	sets_history TEXT, 
	created_at VARCHAR(50), 
	updated_at VARCHAR(50), tournament_id INTEGER, bracket_group_id INTEGER, phase TEXT, client_info TEXT, client_ip TEXT, client_country TEXT, client_user_agent TEXT, client_match_uuid TEXT, finish_reason TEXT DEFAULT 'normal', winner_name TEXT, injured_player_name TEXT, result_note TEXT, schedule_id INTEGER, match_config TEXT, started_at TEXT, live_state TEXT, 
	PRIMARY KEY (id)
);
CREATE TABLE member_tournaments (
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
            PRIMARY KEY (series_id, account_id, tournament_id)
        );
CREATE TABLE panic_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT NOT NULL,
                direction TEXT NOT NULL,
                body TEXT NOT NULL,
                waha_id TEXT DEFAULT '',
                chat_id TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE panic_recipients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                chat_id TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE panic_threads (
                token TEXT PRIMARY KEY,
                android_id TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE player_classifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            global_player_id INTEGER NOT NULL,
            classification TEXT NOT NULL,
            previous_classification TEXT NOT NULL DEFAULT '',
            effective_date TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL,
            tournament_id INTEGER,
            status TEXT NOT NULL DEFAULT 'confirmed',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (global_player_id) REFERENCES global_players(id) ON DELETE CASCADE,
            FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE SET NULL
        );
CREATE TABLE player_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            global_player_id INTEGER NOT NULL REFERENCES global_players(id) ON DELETE CASCADE,
            account_id INTEGER,
            account_email TEXT NOT NULL DEFAULT '',
            before TEXT NOT NULL DEFAULT '{}',
            after TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
CREATE TABLE players (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              list_name TEXT NOT NULL DEFAULT 'default',
              name TEXT NOT NULL,
              flag_code TEXT,
              flag_url TEXT
            , group_category TEXT, tournament_id INTEGER DEFAULT 1, category TEXT, country TEXT, created_at TEXT, first_name TEXT DEFAULT '', last_name TEXT DEFAULT '', gender TEXT DEFAULT '', global_player_id INTEGER REFERENCES global_players(id) ON DELETE SET NULL);
CREATE TABLE profile_reports (
	id INTEGER NOT NULL, 
	global_player_id INTEGER, 
	entry_id INTEGER, 
	player_name VARCHAR(200) NOT NULL, 
	message TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	created_at VARCHAR(50), 
	PRIMARY KEY (id)
);
CREATE TABLE push_sent_log (
                schedule_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (schedule_id, kind)
            );
CREATE TABLE push_subscription_players (
                subscription_id INTEGER NOT NULL REFERENCES push_subscriptions(id) ON DELETE CASCADE,
                player_key TEXT NOT NULL,
                player_name TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (subscription_id, player_key)
            );
CREATE TABLE push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                court_id TEXT,
                lang TEXT NOT NULL DEFAULT 'pl',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_sent_at TEXT
            , notify_match_start INTEGER NOT NULL DEFAULT 1, notify_plan INTEGER NOT NULL DEFAULT 1, notify_change INTEGER NOT NULL DEFAULT 1, notify_reminder INTEGER NOT NULL DEFAULT 0, notify_delay INTEGER NOT NULL DEFAULT 0, reminder_minutes INTEGER NOT NULL DEFAULT 30);
CREATE TABLE schema_migrations (
            name TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            detail TEXT
        );
CREATE TABLE series (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            country TEXT NOT NULL DEFAULT '',
            website TEXT NOT NULL DEFAULT '',
            valid_until TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        , logo_path TEXT NOT NULL DEFAULT '', logo_dark_path TEXT NOT NULL DEFAULT '', max_tournaments_per_year INTEGER NOT NULL DEFAULT 0, max_courts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE series_members (
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'editor',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (series_id, account_id)
        );
CREATE TABLE series_notices (
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            sent_at TEXT NOT NULL,
            PRIMARY KEY (series_id, kind, valid_until)
        );
CREATE TABLE series_tournaments (
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
            tier TEXT NOT NULL DEFAULT '',
            counts_for_ranking INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (series_id, tournament_id)
        );
CREATE TABLE snapshot_meta (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts TEXT NOT NULL,
      kort_id TEXT NOT NULL,
      overlay_visible INTEGER NOT NULL
    );
CREATE TABLE snapshots (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts TEXT NOT NULL,
      kort_id TEXT NOT NULL,
      player TEXT NOT NULL,
      surname TEXT,
      points TEXT,
      set1 INTEGER,
      set2 INTEGER
    );
CREATE TABLE sqlite_sequence(name,seq);
CREATE TABLE state_cache (
      kort_id TEXT PRIMARY KEY,
      ts TEXT NOT NULL,
      state TEXT NOT NULL
    );
CREATE TABLE tournament_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL,
                label TEXT NOT NULL,
                preset_key TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                hint_bands TEXT DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, is_doubles INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE,
                UNIQUE(tournament_id, label)
            );
CREATE TABLE tournament_court_streams (
            tournament_id INTEGER NOT NULL,
            kort_id TEXT NOT NULL,
            stream_date TEXT NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (tournament_id, kort_id, stream_date),
            FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE
        );
CREATE TABLE tournament_locks (
            tournament_id INTEGER PRIMARY KEY REFERENCES tournaments(id) ON DELETE CASCADE,
            visibility_lock TEXT NOT NULL DEFAULT ''
        );
CREATE TABLE tournament_schedule (
	id INTEGER NOT NULL, 
	tournament_id INTEGER NOT NULL, 
	day_date VARCHAR(10) NOT NULL, 
	scheduled_time VARCHAR(5), 
	court_id VARCHAR(50), 
	court_label VARCHAR(200), 
	category_name VARCHAR(100), 
	bracket_group_id INTEGER, 
	group_name VARCHAR(200), 
	phase VARCHAR(100), 
	player1_name VARCHAR(200) NOT NULL, 
	player2_name VARCHAR(200) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	source_type VARCHAR(20) NOT NULL, 
	source_ref_id INTEGER, 
	match_id INTEGER, 
	sort_order INTEGER NOT NULL, 
	notes_public TEXT, 
	notes_internal TEXT, 
	created_at VARCHAR(50), 
	updated_at VARCHAR(50), 
	PRIMARY KEY (id), 
	FOREIGN KEY(tournament_id) REFERENCES tournaments (id) ON DELETE CASCADE
);
CREATE TABLE tournament_teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tournament_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                player1_id INTEGER NOT NULL,
                player2_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                pair_key TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (tournament_id) REFERENCES tournaments(id) ON DELETE CASCADE,
                FOREIGN KEY (category_id) REFERENCES tournament_categories(id) ON DELETE CASCADE,
                FOREIGN KEY (player1_id) REFERENCES players(id) ON DELETE CASCADE,
                FOREIGN KEY (player2_id) REFERENCES players(id) ON DELETE CASCADE,
                UNIQUE(category_id, pair_key)
            );
CREATE TABLE tournament_titles (
            tournament_id INTEGER PRIMARY KEY REFERENCES tournaments(id) ON DELETE CASCADE,
            scope TEXT NOT NULL,
            override TEXT DEFAULT ''
        );
CREATE TABLE tournaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            active INTEGER DEFAULT 0,
            created_at TEXT
        , location TEXT DEFAULT '', city TEXT DEFAULT '', country TEXT DEFAULT '', logo_path TEXT, report_email TEXT DEFAULT '', summary_sent_at TEXT, is_public INTEGER DEFAULT 1, stats_enabled INTEGER DEFAULT 1, is_simulation INTEGER DEFAULT 0, access_key TEXT DEFAULT '', office_password_hash TEXT DEFAULT '', logo_dark_path TEXT DEFAULT '', results_external INTEGER NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT 'pl', table_order TEXT NOT NULL DEFAULT 'wins_sets_games');
CREATE TABLE umpire_devices (
                android_id TEXT PRIMARY KEY,
                manufacturer TEXT DEFAULT '',
                model TEXT DEFAULT '',
                device TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                last_court_id TEXT DEFAULT '',
                last_seen TEXT DEFAULT CURRENT_TIMESTAMP
            , sticker TEXT DEFAULT '', battery_level INTEGER, is_charging INTEGER, app_version TEXT DEFAULT '', battery_alert_percent INTEGER, battery_alert_active INTEGER DEFAULT 0, is_test INTEGER DEFAULT 0);
