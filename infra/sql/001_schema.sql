-- Initial relational schema for AI Browser Automation Agent (aiba)

CREATE TABLE IF NOT EXISTS browser_sessions (
    session_id      TEXT PRIMARY KEY,
    status          TEXT NOT NULL,
    browser_type    TEXT NOT NULL DEFAULT 'chromium',
    headless        BOOLEAN NOT NULL DEFAULT TRUE,
    viewport_width  INTEGER NOT NULL DEFAULT 1280,
    viewport_height INTEGER NOT NULL DEFAULT 720,
    current_url     TEXT,
    title           TEXT NOT NULL DEFAULT '',
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS automation_tasks (
    task_id           TEXT PRIMARY KEY,
    session_id        TEXT REFERENCES browser_sessions(session_id) ON DELETE SET NULL,
    goal              TEXT NOT NULL,
    start_url         TEXT,
    status            TEXT NOT NULL,
    max_steps         INTEGER NOT NULL DEFAULT 50,
    step_count        INTEGER NOT NULL DEFAULT 0,
    requires_approval BOOLEAN NOT NULL DEFAULT FALSE,
    error             TEXT,
    metadata          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS task_step_traces (
    id           BIGSERIAL PRIMARY KEY,
    task_id      TEXT NOT NULL REFERENCES automation_tasks(task_id) ON DELETE CASCADE,
    step_index   INTEGER NOT NULL,
    action_type  TEXT NOT NULL,
    target       TEXT,
    status       TEXT NOT NULL,
    duration_ms  DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    healed       BOOLEAN NOT NULL DEFAULT FALSE,
    error        TEXT,
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (task_id, step_index)
);

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id  TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    steps        JSONB NOT NULL DEFAULT '[]'::jsonb,
    tags         JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    run_id          TEXT PRIMARY KEY,
    workflow_id     TEXT NOT NULL REFERENCES workflows(workflow_id) ON DELETE CASCADE,
    session_id      TEXT REFERENCES browser_sessions(session_id) ON DELETE SET NULL,
    status          TEXT NOT NULL,
    dry_run         BOOLEAN NOT NULL DEFAULT FALSE,
    completed_steps INTEGER NOT NULL DEFAULT 0,
    total_steps     INTEGER NOT NULL DEFAULT 0,
    outputs         JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at     TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS extraction_jobs (
    job_id      TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    mode        TEXT NOT NULL,
    url         TEXT,
    tables      JSONB NOT NULL DEFAULT '[]'::jsonb,
    links       JSONB NOT NULL DEFAULT '[]'::jsonb,
    headings    JSONB NOT NULL DEFAULT '[]'::jsonb,
    item_count  INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approval_requests (
    approval_id  TEXT PRIMARY KEY,
    task_id      TEXT NOT NULL REFERENCES automation_tasks(task_id) ON DELETE CASCADE,
    action_type  TEXT NOT NULL,
    target       TEXT,
    risk_level   TEXT NOT NULL,
    reason       TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',
    reviewer     TEXT,
    comment      TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at   TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON automation_tasks(status);
CREATE INDEX IF NOT EXISTS idx_traces_task ON task_step_traces(task_id);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approval_requests(status);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_wf ON workflow_runs(workflow_id);
