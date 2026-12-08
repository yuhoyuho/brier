"""Initial schema: prices, calendar, labels, runs and the evaluation view.

Revision ID: 0001
Revises:
Create Date: 2026-12-08
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Test fixtures use their own dataset namespace (design decision D-g).
DATASET_CHECK = "(dataset IN ('synthetic', 'fsc') OR dataset LIKE 'synthetic-fixture-%')"

UPGRADE = f"""
CREATE TABLE tickers (
    dataset       text    NOT NULL CHECK {DATASET_CHECK},
    ticker_code   text    NOT NULL,
    name          text    NOT NULL,
    market        text,
    active        boolean NOT NULL DEFAULT true,
    PRIMARY KEY (dataset, ticker_code)
);

CREATE TABLE trading_calendar (
    cal_date          date    PRIMARY KEY,
    is_trading_day    boolean NOT NULL,
    source            text    NOT NULL CHECK (source IN ('yaml', 'observed')),
    calendar_version  text    NOT NULL,
    note              text
);

CREATE TABLE ingest_runs (
    id              uuid        PRIMARY KEY,
    dataset         text        NOT NULL CHECK {DATASET_CHECK},
    source          text        NOT NULL,
    requested_from  date        NOT NULL,
    requested_to    date        NOT NULL,
    started_at      timestamptz NOT NULL,
    finished_at     timestamptz,
    status          text        NOT NULL CHECK (status IN ('running', 'ok', 'partial', 'failed')),
    inserted        integer     NOT NULL DEFAULT 0,
    updated         integer     NOT NULL DEFAULT 0,
    unchanged       integer     NOT NULL DEFAULT 0,
    error           text
);

CREATE TABLE daily_prices (
    dataset             text        NOT NULL,
    ticker_code         text        NOT NULL,
    trade_date          date        NOT NULL,
    open                bigint      NOT NULL,
    high                bigint      NOT NULL,
    low                 bigint      NOT NULL,
    close               bigint      NOT NULL,
    volume              bigint      NOT NULL,
    listed_shares       bigint,
    available_at        timestamptz NOT NULL,
    availability_basis  text        NOT NULL CHECK (availability_basis IN ('observed', 'rule_assumed')),
    ingested_at         timestamptz NOT NULL,
    ingest_run_id       uuid        NOT NULL REFERENCES ingest_runs (id),
    payload_hash        text        NOT NULL,
    revision            integer     NOT NULL DEFAULT 1,
    PRIMARY KEY (dataset, ticker_code, trade_date),
    FOREIGN KEY (dataset, ticker_code) REFERENCES tickers (dataset, ticker_code)
);
CREATE INDEX daily_prices_available_at ON daily_prices (dataset, available_at);

CREATE TABLE daily_price_revisions (
    dataset       text        NOT NULL,
    ticker_code   text        NOT NULL,
    trade_date    date        NOT NULL,
    revision      integer     NOT NULL,
    open          bigint      NOT NULL,
    high          bigint      NOT NULL,
    low           bigint      NOT NULL,
    close         bigint      NOT NULL,
    volume        bigint      NOT NULL,
    payload_hash  text        NOT NULL,
    ingested_at   timestamptz NOT NULL,
    replaced_at   timestamptz NOT NULL,
    PRIMARY KEY (dataset, ticker_code, trade_date, revision)
);

CREATE TABLE labels (
    dataset             text        NOT NULL,
    ticker_code         text        NOT NULL,
    base_date           date        NOT NULL,
    target_date         date        NOT NULL,
    label_spec_version  text        NOT NULL,
    base_close          bigint,
    target_close        bigint,
    y                   smallint    CHECK (y IN (0, 1)),
    status              text        NOT NULL CHECK (status IN (
                            'pending', 'confirmed', 'void_missing', 'void_non_trading',
                            'void_corporate_action')),
    availability_basis  text        NOT NULL CHECK (availability_basis IN ('observed', 'rule_assumed')),
    label_available_at  timestamptz NOT NULL,
    target_ingested_at  timestamptz,
    confirmed_at        timestamptz,
    PRIMARY KEY (dataset, ticker_code, base_date, target_date, label_spec_version),
    FOREIGN KEY (dataset, ticker_code) REFERENCES tickers (dataset, ticker_code),
    CHECK (target_date > base_date),
    CHECK ((status = 'confirmed') = (y IS NOT NULL AND confirmed_at IS NOT NULL)),
    -- A confirmed label carries both closes, agrees with them, and an observed one records arrival.
    CHECK (status <> 'confirmed' OR (
        base_close IS NOT NULL AND target_close IS NOT NULL
        AND y = CASE WHEN target_close > base_close THEN 1 ELSE 0 END
        AND (availability_basis = 'rule_assumed' OR target_ingested_at IS NOT NULL)))
);

CREATE TABLE runs (
    id                   uuid        PRIMARY KEY,
    run_version          text        NOT NULL,
    kind                 text        NOT NULL CHECK (kind IN ('walkforward', 'live', 'fixture')),
    dataset              text        NOT NULL CHECK {DATASET_CHECK},
    config_yaml          text        NOT NULL,
    config_hash          text        NOT NULL,
    label_spec_version   text        NOT NULL,
    feature_set_version  text,
    code_git_sha         text        NOT NULL,
    data_cutoff_at       timestamptz NOT NULL,
    data_hash            text        NOT NULL,
    eval_as_of           timestamptz NOT NULL,
    tuning_from          date,
    tuning_to            date,
    eval_from            date        NOT NULL,
    eval_to              date        NOT NULL,
    status               text        NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    is_published         boolean     NOT NULL DEFAULT false,
    created_at           timestamptz NOT NULL DEFAULT now(),
    finished_at          timestamptz,
    UNIQUE (id, dataset)
);
CREATE UNIQUE INDEX runs_walkforward_identity
    ON runs (kind, dataset, config_hash, data_hash, code_git_sha) WHERE kind = 'walkforward';
CREATE UNIQUE INDEX runs_one_published ON runs (dataset) WHERE is_published;

-- The models registered to a run define its common evaluation sample (design decision D-b).
CREATE TABLE run_models (
    run_id         uuid NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    model_key      text NOT NULL,
    model_version  text NOT NULL,
    PRIMARY KEY (run_id, model_key)
);

CREATE TABLE predictions (
    id               bigserial        PRIMARY KEY,
    run_id           uuid             NOT NULL,
    model_key        text             NOT NULL,
    model_fit_id     bigint,
    dataset          text             NOT NULL,
    ticker_code      text             NOT NULL,
    prediction_date  date             NOT NULL,
    prediction_at    timestamptz      NOT NULL,
    base_date        date             NOT NULL,
    base_close       bigint,
    target_date      date             NOT NULL,
    p_up             double precision NOT NULL CHECK (p_up >= 0 AND p_up <= 1),
    period_role      text             NOT NULL CHECK (period_role IN ('tuning', 'evaluation')),
    features_digest  text,
    created_at       timestamptz      NOT NULL DEFAULT now(),
    UNIQUE (run_id, model_key, ticker_code, prediction_date),
    FOREIGN KEY (run_id, model_key) REFERENCES run_models (run_id, model_key) ON DELETE CASCADE,
    FOREIGN KEY (run_id, dataset) REFERENCES runs (id, dataset) ON DELETE CASCADE,
    FOREIGN KEY (dataset, ticker_code) REFERENCES tickers (dataset, ticker_code)
);
CREATE INDEX predictions_run_date ON predictions (run_id, prediction_date);

CREATE TABLE prediction_skips (
    run_id           uuid NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    model_key        text NOT NULL,
    ticker_code      text NOT NULL,
    prediction_date  date NOT NULL,
    reason           text NOT NULL,
    PRIMARY KEY (run_id, model_key, ticker_code, prediction_date)
);

-- One row per (run, ticker, prediction date). A label counts only if it was actually known at
-- the run's eval_as_of (design decision D-a); otherwise y is masked (D-e). Exactly one
-- exclusion reason is assigned per row, in a fixed priority (D-f).
CREATE VIEW v_eval_rows AS
WITH registered AS (
    SELECT run_id, count(*) AS n_models FROM run_models GROUP BY run_id
), keyed AS (
    -- Models that disagree on base, target or role land in separate rows, each short of
    -- n_models, so they fall out as missing_model_prediction instead of joining a wrong label.
    SELECT p.run_id, p.dataset, p.ticker_code, p.prediction_date,
           p.base_date, p.target_date, p.period_role,
           count(*)           AS n_predicted,
           max(p.p_up) FILTER (WHERE p.model_key = 'baseline') AS p_baseline,
           max(p.p_up) FILTER (WHERE p.model_key = 'logreg')   AS p_logreg,
           max(p.p_up) FILTER (WHERE p.model_key = 'lgbm')     AS p_lgbm
    FROM predictions p
    JOIN run_models m ON m.run_id = p.run_id AND m.model_key = p.model_key
    GROUP BY p.run_id, p.dataset, p.ticker_code, p.prediction_date, p.base_date, p.target_date, p.period_role
), judged AS (
    SELECT k.*, reg.n_models, r.eval_from, r.eval_to,
           l.status             AS label_status,
           l.y                  AS label_y,
           l.confirmed_at       AS label_confirmed_at,
           l.label_available_at,
           COALESCE(
               l.status = 'confirmed' AND l.y IS NOT NULL
               AND l.label_available_at <= r.eval_as_of
               AND (l.availability_basis = 'rule_assumed'
                    OR (l.target_ingested_at <= r.eval_as_of AND l.confirmed_at <= r.eval_as_of)),
               false) AS label_known
    FROM keyed k
    JOIN runs r ON r.id = k.run_id
    JOIN registered reg ON reg.run_id = k.run_id
    LEFT JOIN labels l
           ON l.dataset = k.dataset AND l.ticker_code = k.ticker_code
          AND l.base_date = k.base_date AND l.target_date = k.target_date
          AND l.label_spec_version = r.label_spec_version
), reasoned AS (
    SELECT j.*,
           CASE
               WHEN j.period_role <> 'evaluation'
                    OR j.prediction_date NOT BETWEEN j.eval_from AND j.eval_to THEN 'outside_eval'
               WHEN j.label_status LIKE 'void%' THEN j.label_status
               WHEN j.label_status IS NULL OR j.label_status = 'pending' THEN 'pending'
               WHEN NOT j.label_known THEN 'confirmed_after_cutoff'
               WHEN j.n_predicted < j.n_models THEN 'missing_model_prediction'
           END AS exclusion_reason
    FROM judged j
)
SELECT run_id, dataset, ticker_code, prediction_date,
       to_char(prediction_date, 'YYYY-MM') AS eval_month,
       base_date, target_date, period_role,
       p_baseline, p_logreg, p_lgbm, n_predicted, n_models,
       label_status, label_available_at,
       CASE WHEN label_known THEN label_y END            AS y,
       CASE WHEN label_known THEN label_confirmed_at END AS confirmed_at,
       CASE
           WHEN label_status LIKE 'void%' THEN label_status
           WHEN label_known THEN 'confirmed'
           ELSE 'pending'
       END AS display_status,
       exclusion_reason,
       exclusion_reason IS NULL AS eligible
FROM reasoned;
"""

DOWNGRADE = """
DROP VIEW IF EXISTS v_eval_rows;
DROP TABLE IF EXISTS prediction_skips, predictions, run_models, runs, labels,
    daily_price_revisions, daily_prices, ingest_runs, trading_calendar, tickers;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
