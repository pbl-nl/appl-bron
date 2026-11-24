CREATE TABLE IF NOT EXISTS schema_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS users(id text PRIMARY KEY, email text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS organisations(id uuid PRIMARY KEY, name text NOT NULL);
CREATE TABLE IF NOT EXISTS memberships(organisation_id uuid REFERENCES organisations ON DELETE CASCADE, user_id text REFERENCES users ON DELETE CASCADE, role text NOT NULL CHECK(role IN ('member','admin')), PRIMARY KEY(organisation_id,user_id));
CREATE TABLE IF NOT EXISTS collections(
 id uuid PRIMARY KEY, name text NOT NULL CHECK(length(name) BETWEEN 1 AND 160), description text NOT NULL DEFAULT '',
 kind text NOT NULL CHECK(kind IN ('organisation','personal')), organisation_id uuid REFERENCES organisations,
 owner_id text REFERENCES users, revision bigint NOT NULL DEFAULT 1, created_at timestamptz NOT NULL DEFAULT now(),
 CHECK((kind='personal' AND owner_id IS NOT NULL AND organisation_id IS NULL) OR (kind='organisation' AND organisation_id IS NOT NULL AND owner_id IS NULL)));
CREATE INDEX IF NOT EXISTS collections_owner ON collections(owner_id);
CREATE TABLE IF NOT EXISTS documents(
 collection_id uuid REFERENCES collections ON DELETE CASCADE, id integer NOT NULL, title text NOT NULL,
 filename text NOT NULL, folder text NOT NULL DEFAULT '', sha256 text NOT NULL, storage_path text NOT NULL,
 status text NOT NULL CHECK(status IN ('pending','processing','processed','failed','deleted')),
 uploaded_by text REFERENCES users, metadata jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(collection_id,id), UNIQUE(collection_id,sha256));
CREATE TABLE IF NOT EXISTS chunks(collection_id uuid NOT NULL, id text NOT NULL, document_id integer NOT NULL,
 payload jsonb NOT NULL, PRIMARY KEY(collection_id,id), FOREIGN KEY(collection_id,document_id) REFERENCES documents ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS chunks_document ON chunks(collection_id,document_id);
CREATE TABLE IF NOT EXISTS vectors(collection_id uuid REFERENCES collections ON DELETE CASCADE, namespace text NOT NULL,
 id text NOT NULL, source_document integer NOT NULL DEFAULT 0, payload jsonb NOT NULL, embedding real[] NOT NULL CHECK(array_length(embedding,1)=1536),
 PRIMARY KEY(collection_id,namespace,id,source_document));
CREATE TABLE IF NOT EXISTS graph_records(collection_id uuid REFERENCES collections ON DELETE CASCADE, source_document integer NOT NULL DEFAULT 0,
 kind text NOT NULL CHECK(kind IN ('node','edge')), id text NOT NULL, payload jsonb NOT NULL, PRIMARY KEY(collection_id,source_document,kind,id));
CREATE TABLE IF NOT EXISTS media(collection_id uuid REFERENCES collections ON DELETE CASCADE, id text NOT NULL, document_id integer NOT NULL,
 payload jsonb NOT NULL, PRIMARY KEY(collection_id,id), FOREIGN KEY(collection_id,document_id) REFERENCES documents ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS chats(id uuid PRIMARY KEY, owner_id text REFERENCES users NOT NULL, collection_id uuid REFERENCES collections NOT NULL,
 title text NOT NULL DEFAULT 'Nieuw gesprek', document_ids integer[], messages jsonb NOT NULL DEFAULT '[]', revision bigint NOT NULL DEFAULT 1,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS chats_owner ON chats(owner_id,updated_at DESC);
CREATE TABLE IF NOT EXISTS credentials(user_id text PRIMARY KEY REFERENCES users ON DELETE CASCADE, ciphertext text NOT NULL,
 suffix text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS jobs(id uuid PRIMARY KEY, collection_id uuid NOT NULL, document_id integer NOT NULL, user_id text NOT NULL REFERENCES users,
 status text NOT NULL CHECK(status IN ('pending','processing','complete','failed')), stage text NOT NULL DEFAULT 'In wachtrij', error text,
 attempt integer NOT NULL DEFAULT 0, lease_until timestamptz, worker_id uuid, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(collection_id,document_id) REFERENCES documents ON DELETE CASCADE);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_active_document ON jobs(collection_id,document_id) WHERE status IN ('pending','processing');
CREATE INDEX IF NOT EXISTS jobs_document_history ON jobs(collection_id,document_id,created_at DESC,id DESC);
CREATE TABLE IF NOT EXISTS usage_events(id uuid PRIMARY KEY, user_id text NOT NULL REFERENCES users, collection_id uuid REFERENCES collections,
 operation_id uuid NOT NULL, stage text NOT NULL, model text NOT NULL, credential_source text NOT NULL,
 input_tokens bigint NOT NULL DEFAULT 0, output_tokens bigint NOT NULL DEFAULT 0, cached_tokens bigint NOT NULL DEFAULT 0,
 status text NOT NULL CHECK(status IN ('recorded','unknown')), created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS usage_by_user ON usage_events(user_id,created_at);
CREATE TABLE IF NOT EXISTS query_leases(id uuid PRIMARY KEY, user_id text NOT NULL REFERENCES users, expires_at timestamptz NOT NULL);
INSERT INTO schema_migrations(version) VALUES(1) ON CONFLICT DO NOTHING;
ALTER TABLE credentials ADD COLUMN IF NOT EXISTS embedding_ciphertext text;
ALTER TABLE credentials ADD COLUMN IF NOT EXISTS embedding_suffix text;
ALTER TABLE credentials ADD COLUMN IF NOT EXISTS embedding_use_chat_key boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS provider_configuration(id integer PRIMARY KEY CHECK(id=1), configuration jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now());
INSERT INTO schema_migrations(version) VALUES(3) ON CONFLICT DO NOTHING;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS progress jsonb NOT NULL DEFAULT '{}';
INSERT INTO schema_migrations(version) VALUES(4) ON CONFLICT DO NOTHING;

-- Execution state survives a worker lease and never changes a job's chosen route.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS mode text NOT NULL DEFAULT 'quick' CHECK(mode IN ('quick','batch'));
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS phase text NOT NULL DEFAULT 'queued';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS wait_reason text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS next_run_at timestamptz;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS input_fingerprint text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS credential_fingerprint text;
CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(next_run_at,created_at) WHERE status='pending';
CREATE TABLE IF NOT EXISTS ingestion_checkpoints(
 job_id uuid REFERENCES jobs ON DELETE CASCADE, key text, kind text NOT NULL,
 payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(job_id,key));
CREATE TABLE IF NOT EXISTS ingestion_requests(
 job_id uuid REFERENCES jobs ON DELETE CASCADE, request_key text, endpoint text NOT NULL,
 body jsonb NOT NULL, status text NOT NULL CHECK(status IN ('pending','sending','complete','uncertain')),
 response jsonb, worker_id uuid, provider_request_id text,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(job_id,request_key));

-- Quota identity is explicitly configured; neither keys nor request content live here.
CREATE TABLE IF NOT EXISTS provider_capacity(
 bucket text PRIMARY KEY, next_request_at timestamptz NOT NULL DEFAULT now(),
 next_token_at timestamptz NOT NULL DEFAULT now(), cooldown_until timestamptz NOT NULL DEFAULT now(),
 observed_rpm integer, observed_tpm bigint);
CREATE TABLE IF NOT EXISTS provider_waiters(
 id uuid PRIMARY KEY, buckets text[] NOT NULL, purpose text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS provider_waiters_expiry ON provider_waiters(expires_at);
CREATE TABLE IF NOT EXISTS provider_attempts(
 id uuid PRIMARY KEY, operation_id uuid, endpoint text NOT NULL, model text NOT NULL,
 purpose text NOT NULL, stage text NOT NULL, outcome text NOT NULL, request_id text,
 queue_ms integer NOT NULL DEFAULT 0, provider_ms integer NOT NULL DEFAULT 0,
 estimated_tokens bigint NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS provider_attempts_operation ON provider_attempts(operation_id,created_at);
INSERT INTO schema_migrations(version) VALUES(5) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS ingestion_batches(
 id uuid PRIMARY KEY, job_id uuid REFERENCES jobs(id) ON DELETE SET NULL, user_id text NOT NULL,
 credential_group text NOT NULL, credential_ciphertext text NOT NULL,
 endpoint text NOT NULL, model text NOT NULL, state text NOT NULL DEFAULT 'prepared',
 request_ids text[] NOT NULL, input_tokens bigint NOT NULL,
 input_file_id text, provider_batch_id text, output_file_id text, error_file_id text,
 next_poll_at timestamptz NOT NULL DEFAULT now(), poll_count integer NOT NULL DEFAULT 0,
 error_code text, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ingestion_batches_job ON ingestion_batches(job_id,state);
CREATE INDEX IF NOT EXISTS ingestion_batches_capacity ON ingestion_batches(credential_group,model,state);
ALTER TABLE ingestion_requests ADD COLUMN IF NOT EXISTS retry_count integer NOT NULL DEFAULT 0;
ALTER TABLE usage_events ADD COLUMN IF NOT EXISTS execution_mode text NOT NULL DEFAULT 'quick' CHECK(execution_mode IN ('quick','batch'));

-- Processing controls retain job identity/checkpoints while fencing old workers.
DO $$ BEGIN
IF NOT EXISTS(SELECT 1 FROM schema_migrations WHERE version=7) THEN
  ALTER TABLE jobs DROP CONSTRAINT jobs_status_check;
  ALTER TABLE jobs ADD CHECK(status IN ('pending','processing','complete','failed','cancelling','cancelled'));
  ALTER TABLE documents DROP CONSTRAINT documents_status_check;
  ALTER TABLE documents ADD CHECK(status IN ('pending','processing','processed','failed','deleted','cancelled'));
  ALTER TABLE jobs DROP CONSTRAINT jobs_mode_check;
  ALTER TABLE jobs ADD CHECK(mode IN ('quick','batch','hybrid'));
  ALTER TABLE documents DROP CONSTRAINT documents_collection_id_sha256_key;
  CREATE UNIQUE INDEX documents_live_hash ON documents(collection_id,sha256) WHERE status<>'deleted';
  INSERT INTO schema_migrations(version) VALUES(7);
END IF; END $$;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS generation integer NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS desired_mode text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS control_lease_until timestamptz;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS control_error text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS quick_after timestamptz;
ALTER TABLE ingestion_batches ADD COLUMN IF NOT EXISTS credential_source text NOT NULL DEFAULT 'retained';
ALTER TABLE ingestion_batches ADD COLUMN IF NOT EXISTS quota_group text NOT NULL DEFAULT 'default';
CREATE TABLE IF NOT EXISTS document_cleanup(
 collection_id uuid NOT NULL, document_id integer NOT NULL, storage_path text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(collection_id,document_id));
