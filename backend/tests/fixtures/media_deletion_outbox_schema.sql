-- Disposable PostgreSQL integration-test fixture only.
-- Never apply to Supabase/production; schema is created by CI test setup.
DROP SCHEMA IF EXISTS media_delete_test CASCADE;
CREATE SCHEMA media_delete_test;

CREATE TABLE media_delete_test.assets (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    object_path text NOT NULL,
    deleted boolean NOT NULL DEFAULT false,
    UNIQUE (id, owner_id)
);

CREATE TABLE media_delete_test.lifecycle (
    asset_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    state text NOT NULL CHECK (state IN ('pending_storage_delete','completed','dead_letter')),
    requested_at timestamptz NOT NULL DEFAULT now(),\n    UNIQUE (asset_id, owner_id),
    FOREIGN KEY (asset_id, owner_id)
      REFERENCES media_delete_test.assets(id, owner_id)
);

CREATE TABLE media_delete_test.outbox (
    id uuid PRIMARY KEY,
    asset_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    state text NOT NULL CHECK (state IN ('pending','processing','retry','completed','dead_letter')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token text,
    lease_expires_at timestamptz,
    lease_generation bigint NOT NULL DEFAULT 0,
    UNIQUE (asset_id),
    FOREIGN KEY (asset_id, owner_id)
      REFERENCES media_delete_test.lifecycle(asset_id, owner_id)
);

CREATE INDEX outbox_claim_idx
ON media_delete_test.outbox(state, available_at, lease_expires_at);
