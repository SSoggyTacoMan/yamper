-- Anyone can make an account. The admin can keep an address out.
CREATE TABLE blocked (email TEXT PRIMARY KEY, created INTEGER NOT NULL);
-- Someone who may join a household, once they say yes themselves.
CREATE TABLE invitations (
  household TEXT NOT NULL REFERENCES households (id) ON DELETE CASCADE,
  email TEXT NOT NULL,
  invited_by TEXT NOT NULL,
  created INTEGER NOT NULL,
  PRIMARY KEY (household, email)
);
CREATE INDEX invitations_email ON invitations (email);
CREATE INDEX people_household ON people (household);
