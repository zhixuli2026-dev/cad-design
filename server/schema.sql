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
