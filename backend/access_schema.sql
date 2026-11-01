-- Additive migration: existing shared collections keep their current audience.
CREATE TABLE IF NOT EXISTS organisation_accounts (
 organisation_id uuid REFERENCES organisations ON DELETE CASCADE,
 email text NOT NULL CHECK(email=lower(trim(email))),
 role text NOT NULL CHECK(role IN ('member','curator','admin')),
 active boolean NOT NULL DEFAULT true,
 revision bigint NOT NULL DEFAULT 1,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(organisation_id,email)
);
CREATE TABLE IF NOT EXISTS access_groups (
 id uuid PRIMARY KEY,
 organisation_id uuid NOT NULL REFERENCES organisations ON DELETE CASCADE,
 name text NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
 active boolean NOT NULL DEFAULT true,
 revision bigint NOT NULL DEFAULT 1,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(organisation_id,id), UNIQUE(organisation_id,name)
);
CREATE TABLE IF NOT EXISTS group_members (
 organisation_id uuid NOT NULL,
 group_id uuid NOT NULL,
 email text NOT NULL,
 PRIMARY KEY(group_id,email),
 FOREIGN KEY(organisation_id,group_id) REFERENCES access_groups(organisation_id,id) ON DELETE CASCADE,
 FOREIGN KEY(organisation_id,email) REFERENCES organisation_accounts ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS group_members_email ON group_members(organisation_id,email);
ALTER TABLE collections ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'organisation'
 CHECK(visibility IN ('organisation','groups'));
ALTER TABLE collections ADD COLUMN IF NOT EXISTS manager_id text REFERENCES users;
ALTER TABLE collections ADD COLUMN IF NOT EXISTS access_revision bigint NOT NULL DEFAULT 1;
CREATE TABLE IF NOT EXISTS collection_grants (
 collection_id uuid REFERENCES collections ON DELETE CASCADE,
 group_id uuid REFERENCES access_groups ON DELETE CASCADE,
 permission text NOT NULL CHECK(permission IN ('read','edit')),
 PRIMARY KEY(collection_id,group_id)
);
CREATE TABLE IF NOT EXISTS administration_events (
 id bigserial PRIMARY KEY,
 organisation_id uuid NOT NULL REFERENCES organisations,
 actor text NOT NULL,
 origin text NOT NULL CHECK(origin IN ('web','cli','bootstrap')),
 action text NOT NULL,
 target text NOT NULL,
 before_state jsonb,
 after_state jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS administration_events_org ON administration_events(organisation_id,id DESC);
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM schema_migrations WHERE version=2) THEN
  INSERT INTO organisation_accounts(organisation_id,email,role)
   SELECT m.organisation_id,lower(trim(u.email)),
     CASE WHEN bool_or(m.role='admin') THEN 'admin' ELSE 'member' END
   FROM memberships m JOIN users u ON u.id=m.user_id
   GROUP BY m.organisation_id,lower(trim(u.email))
   ON CONFLICT DO NOTHING;
  INSERT INTO schema_migrations(version) VALUES(2);
 END IF;
END $$;
