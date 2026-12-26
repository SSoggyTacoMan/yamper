CREATE TABLE households (id TEXT PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE people (
  email TEXT PRIMARY KEY,
  household TEXT NOT NULL REFERENCES households (id),
  created INTEGER NOT NULL
);
-- Only fingerprints: a copy of this database lets nobody in.
CREATE TABLE sessions (hash TEXT PRIMARY KEY, email TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX sessions_email ON sessions (email);
CREATE TABLE codes (
  email TEXT PRIMARY KEY,
  hash TEXT NOT NULL,
  expires INTEGER NOT NULL,
  tries INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE limits (key TEXT PRIMARY KEY, count INTEGER NOT NULL, until INTEGER NOT NULL);
CREATE TABLE yampers (
  id TEXT PRIMARY KEY,
  hash TEXT NOT NULL,
  household TEXT NOT NULL REFERENCES households (id),
  created INTEGER NOT NULL
);
CREATE INDEX yampers_household ON yampers (household);
