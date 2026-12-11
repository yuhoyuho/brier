"""Learned models: per-fit records and the tuning choice of each registered model.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = """
-- What the tuning period chose for each model and the grid scores behind the choice.
ALTER TABLE run_models
    ADD COLUMN params jsonb NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN tuning jsonb;

-- One row per monthly refit (development plan 3.2-3.3). Every learned prediction points to the
-- fit that produced it, so the data range behind each probability can be traced.
CREATE TABLE model_fits (
    id               bigserial   PRIMARY KEY,
    run_id           uuid        NOT NULL,
    model_key        text        NOT NULL,
    fit_at           timestamptz NOT NULL,
    train_from       date        NOT NULL,
    train_to         date        NOT NULL,
    calib_from       date,
    calib_to         date,
    n_train          integer     NOT NULL CHECK (n_train > 0),
    n_calib          integer     NOT NULL DEFAULT 0,
    calibrated       boolean     NOT NULL,
    params           jsonb       NOT NULL,
    artifact_sha256  text        NOT NULL,
    UNIQUE (run_id, model_key, fit_at),
    UNIQUE (id, run_id, model_key),
    FOREIGN KEY (run_id, model_key) REFERENCES run_models (run_id, model_key) ON DELETE CASCADE,
    CHECK (train_to < (fit_at AT TIME ZONE 'Asia/Seoul')::date),
    CHECK (calib_to IS NULL OR calib_to < (fit_at AT TIME ZONE 'Asia/Seoul')::date)
);

ALTER TABLE predictions
    ADD CONSTRAINT predictions_model_fit
    FOREIGN KEY (model_fit_id, run_id, model_key) REFERENCES model_fits (id, run_id, model_key)
    ON DELETE CASCADE;
"""

DOWNGRADE = """
ALTER TABLE predictions DROP CONSTRAINT IF EXISTS predictions_model_fit;
DROP TABLE IF EXISTS model_fits;
ALTER TABLE run_models DROP COLUMN IF EXISTS tuning, DROP COLUMN IF EXISTS params;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
