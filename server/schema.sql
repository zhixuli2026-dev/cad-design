CREATE TABLE IF NOT EXISTS cad_projects (
    id text PRIMARY KEY,
    head integer NOT NULL CHECK (head >= 1)
);
CREATE TABLE IF NOT EXISTS cad_revisions (
    project text NOT NULL REFERENCES cad_projects,
    revision integer NOT NULL,
    label text NOT NULL,
    manifest jsonb NOT NULL,
    thicknesses jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project,revision)
);
CREATE TABLE IF NOT EXISTS cad_editors (
    project text NOT NULL REFERENCES cad_projects,
    client uuid NOT NULL,
    epoch bigint NOT NULL,
    PRIMARY KEY (project,client)
);
CREATE TABLE IF NOT EXISTS cad_previews (
    id uuid PRIMARY KEY,
    project text NOT NULL,
    client uuid NOT NULL,
    epoch bigint NOT NULL,
    base integer NOT NULL,
    label text NOT NULL,
    manifest jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (project,client,epoch),
    FOREIGN KEY (project,base) REFERENCES cad_revisions(project,revision),
    FOREIGN KEY (project,client) REFERENCES cad_editors(project,client)
);
CREATE TABLE IF NOT EXISTS cad_operations (
    project text NOT NULL,
    operation uuid NOT NULL,
    client uuid NOT NULL,
    payload_hash text NOT NULL,
    revision integer NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project,operation),
    UNIQUE (project,revision),
    FOREIGN KEY (project,revision) REFERENCES cad_revisions(project,revision)
);
-- Named snapshots of a checked design brief. Saving does not advance the engineering head.
CREATE TABLE IF NOT EXISTS cad_brief_tasks (
    project text NOT NULL,
    task uuid NOT NULL,
    generation integer NOT NULL CHECK(generation > 0),
    base integer NOT NULL,
    client uuid NOT NULL,
    operation uuid NOT NULL,
    request_hash text NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project,task,generation),
    UNIQUE (project,operation),
    FOREIGN KEY (project,base) REFERENCES cad_revisions(project,revision)
);
-- Immutable, explicitly saved STEP trials. No engineering head or candidate is created.
CREATE TABLE IF NOT EXISTS cad_incoming_reviews (
    project text NOT NULL,
    id uuid NOT NULL,
    base integer NOT NULL,
    parent uuid,
    request_hash text NOT NULL,
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project,id),
    FOREIGN KEY (project,base) REFERENCES cad_revisions(project,revision),
    FOREIGN KEY (project,parent) REFERENCES cad_incoming_reviews(project,id)
);
CREATE INDEX IF NOT EXISTS cad_incoming_by_date ON cad_incoming_reviews(project,created_at DESC,id DESC);
-- The archive itself stays with its author. A registered digest gates historical readback.
CREATE TABLE IF NOT EXISTS cad_carrier_exports (
    project text NOT NULL,
    sha256 text NOT NULL,
    review_id uuid NOT NULL,
    receipt text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (project,sha256),
    FOREIGN KEY (project,review_id) REFERENCES cad_incoming_reviews(project,id)
);
-- M12 research versions do not advance any project head.
CREATE TABLE IF NOT EXISTS cad_retainer_records (
    id uuid PRIMARY KEY,
    series uuid NOT NULL,
    revision integer NOT NULL CHECK(revision > 0),
    parent uuid REFERENCES cad_retainer_records(id),
    request_hash text NOT NULL,
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (series,revision),
    CHECK ((id=series) = (revision=1))
);
CREATE INDEX IF NOT EXISTS cad_retainer_date ON cad_retainer_records(created_at DESC,id DESC);

-- One immutable engineering input per export attempt. A later revision has its own jobs.
CREATE TABLE IF NOT EXISTS cad_retainer_exports (
    id uuid PRIMARY KEY,
    record_id uuid NOT NULL REFERENCES cad_retainer_records(id),
    seal text NOT NULL,
    design text NOT NULL,
    source_sha text NOT NULL,
    attempt integer NOT NULL CHECK (attempt > 0),
    previous uuid REFERENCES cad_retainer_exports(id),
    runs integer NOT NULL DEFAULT 0 CHECK (runs >= 0),
    phase text NOT NULL CHECK (phase IN
        ('queued','original','fence','parts','checking','storing','ready','failed','cancelled')),
    failure text,
    receipt bytea,
    checksum text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(record_id,attempt),
    CHECK ((attempt=1)=(previous IS NULL)),
    CHECK ((phase='failed')=(failure IS NOT NULL)),
    CHECK ((phase='ready')=(receipt IS NOT NULL)),
    CHECK ((phase='ready')=(checksum IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS cad_retainer_one_export ON cad_retainer_exports(record_id)
    WHERE phase NOT IN ('cancelled','failed');
CREATE INDEX IF NOT EXISTS cad_retainer_export_work ON cad_retainer_exports(created_at,id)
    WHERE phase NOT IN ('cancelled','failed','ready');

-- Each measurement decision references exact, immutable station editions.
CREATE TABLE IF NOT EXISTS cad_duty_plans (
    id uuid PRIMARY KEY,
    series uuid NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    parent uuid REFERENCES cad_duty_plans(id),
    first_record uuid REFERENCES cad_retainer_records(id),
    second_record uuid REFERENCES cad_retainer_records(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (series,revision),
    CHECK ((revision=1) = (parent IS NULL)),
    CHECK ((revision=1) = (series=id)),
    CHECK (first_record IS NOT NULL OR second_record IS NOT NULL),
    CHECK (first_record <> second_record)
);
CREATE INDEX IF NOT EXISTS cad_duty_date ON cad_duty_plans(created_at DESC,id DESC);

-- Mutually exclusive batch states, independent of production station editions.
CREATE TABLE IF NOT EXISTS cad_batch_reviews (
    id uuid PRIMARY KEY,
    series uuid NOT NULL,
    revision integer NOT NULL CHECK (revision>0),
    parent uuid REFERENCES cad_batch_reviews(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (series,revision),
    CHECK ((revision=1) = (parent IS NULL)),
    CHECK ((revision=1) = (series=id))
);
CREATE INDEX IF NOT EXISTS cad_batch_date ON cad_batch_reviews(created_at DESC,id DESC);

-- A review can own one independent sequence of two-state mechanical assemblies.
CREATE TABLE IF NOT EXISTS cad_batch_mechanisms (
    id uuid PRIMARY KEY,
    review uuid NOT NULL REFERENCES cad_batch_reviews(id),
    revision integer NOT NULL CHECK (revision>0),
    parent uuid REFERENCES cad_batch_mechanisms(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (review,revision),
    UNIQUE (parent),
    CHECK ((revision=1) = (parent IS NULL))
);

-- A removable seat mounting is subordinate to one immutable mechanical edition.
CREATE TABLE IF NOT EXISTS cad_seat_mounts (
    id uuid PRIMARY KEY,
    mechanism uuid NOT NULL REFERENCES cad_batch_mechanisms(id),
    revision integer NOT NULL CHECK (revision>0),
    parent uuid UNIQUE REFERENCES cad_seat_mounts(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (mechanism,revision),
    CHECK ((revision=1) = (parent IS NULL))
);

-- Each workpiece holding record belongs to one pinned mounting edition.
CREATE TABLE IF NOT EXISTS cad_work_holds (
    id uuid PRIMARY KEY,
    mount uuid NOT NULL REFERENCES cad_seat_mounts(id),
    revision integer NOT NULL CHECK (revision>0),
    parent uuid UNIQUE REFERENCES cad_work_holds(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (mount,revision),
    CHECK ((revision=1) = (parent IS NULL))
);

-- Each saved range study is a request for review only.
CREATE TABLE IF NOT EXISTS cad_range_studies (
    id uuid PRIMARY KEY,
    holding_id uuid NOT NULL REFERENCES cad_work_holds(id),
    revision integer NOT NULL CHECK (revision>0),
    parent uuid UNIQUE REFERENCES cad_range_studies(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (holding_id,revision),
    CHECK ((revision=1) = (parent IS NULL))
);

-- Multiple review notes may refer to one immutable range edition.
CREATE TABLE IF NOT EXISTS cad_impact_notes (
    id uuid PRIMARY KEY,
    meter_id uuid NOT NULL REFERENCES cad_range_studies(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS cad_impact_history ON cad_impact_notes (meter_id, created_at DESC, id DESC);


-- First-edition design decision and its exact two-part review commit together.
CREATE TABLE IF NOT EXISTS cad_station_concepts (
    review_id uuid PRIMARY KEY REFERENCES cad_batch_reviews(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS cad_concept_history ON cad_station_concepts (created_at DESC,review_id DESC);


-- One line of adopted geometry per metrology edition, never per incoming suggestion.
CREATE TABLE IF NOT EXISTS cad_insert_versions (
    id uuid PRIMARY KEY,
    meter_id uuid NOT NULL REFERENCES cad_range_studies(id),
    notice_id uuid NOT NULL REFERENCES cad_impact_notes(id),
    revision integer NOT NULL CHECK (revision >= 1),
    parent uuid UNIQUE REFERENCES cad_insert_versions(id),
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (meter_id,revision),
    CHECK ((revision=1) = (parent IS NULL))
);


-- A received project owns independent object versions and its own revision history.
CREATE TABLE IF NOT EXISTS cad_received_editions (
    workspace uuid NOT NULL,
    id uuid NOT NULL,
    meter_id uuid NOT NULL,
    notice_id uuid NOT NULL,
    revision integer NOT NULL CHECK (revision >= 1),
    parent uuid,
    imported boolean NOT NULL,
    source_sha text NOT NULL,
    snapshot bytea NOT NULL,
    seal text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (workspace,id),
    UNIQUE (workspace,revision),
    UNIQUE (workspace,parent),
    CHECK (imported OR parent IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS cad_receipt_once ON cad_received_editions (source_sha) WHERE imported;
CREATE UNIQUE INDEX IF NOT EXISTS cad_receipt_space ON cad_received_editions (workspace) WHERE imported;
CREATE UNIQUE INDEX IF NOT EXISTS cad_receipt_input ON cad_received_editions (id) WHERE imported;
