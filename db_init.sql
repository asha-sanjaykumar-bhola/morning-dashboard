-- db_init.sql
CREATE TABLE IF NOT EXISTS calendar (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  start_iso TEXT NOT NULL,
  end_iso TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS wellbeing_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date_iso TEXT NOT NULL,
  mood INTEGER,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS co2_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date_iso TEXT NOT NULL,
  mode_from TEXT,
  mode_to TEXT,
  distance_km REAL,
  co2_saved_grams REAL
);
