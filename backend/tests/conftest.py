"""Shared fixtures. PostgreSQL tests need DATABASE_URL (./scripts/verify.sh full provides it).

`seed_evaluation` writes a hand-computable evaluation case into its own dataset namespace
(`synthetic-fixture-<id>`, design decision D-g) so it never touches the published batch run.
"""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import text

from brier.calendar import load_calendar
from brier.labels import LABEL_SPEC_VERSION, default_prediction_at, label_available_at, target_date_for


@pytest.fixture(scope="session")
def engine():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL is not set; run ./scripts/verify.sh full")
    from brier.db import get_engine

    return get_engine()


@pytest.fixture(scope="session")
def evaluation_client(engine):
    from fastapi.testclient import TestClient

    from brier.api.main import create_app

    with TestClient(create_app()) as client:
        yield client


def _seed(conn, case: dict, models: tuple[str, ...]) -> tuple[str, str]:
    calendar = load_calendar()
    dataset = f"synthetic-fixture-{uuid.uuid4().hex[:12]}"
    run_id = str(uuid.uuid4())
    eval_as_of = datetime.fromisoformat(case["eval_as_of"])
    tickers = sorted({row["ticker_code"] for row in case["rows"]})
    conn.execute(
        text("INSERT INTO tickers (dataset, ticker_code, name) VALUES (:dataset, :code, :code)"),
        [{"dataset": dataset, "code": code} for code in tickers],
    )
    conn.execute(
        text(
            """
            INSERT INTO runs (id, run_version, kind, dataset, config_yaml, config_hash, label_spec_version,
                code_git_sha, data_cutoff_at, data_hash, eval_as_of, eval_from, eval_to, status, finished_at)
            VALUES (:id, 'fixture', 'fixture', :dataset, '{}', 'fixture', :spec,
                'fixture', :as_of, 'fixture', :as_of, :eval_from, :eval_to, 'succeeded', :as_of)
            """
        ),
        {"id": run_id, "dataset": dataset, "spec": LABEL_SPEC_VERSION, "as_of": eval_as_of,
         "eval_from": date.fromisoformat(case["eval_from"]), "eval_to": date.fromisoformat(case["eval_to"])},
    )
    conn.execute(
        text("INSERT INTO run_models (run_id, model_key, model_version) VALUES (:id, :key, :key)"),
        [{"id": run_id, "key": key} for key in models],
    )
    for row in case["rows"]:
        day = date.fromisoformat(row["prediction_date"])
        base_date, target_date = calendar.prev_trading_day(day), target_date_for(day, calendar)
        rule_time = label_available_at(target_date, calendar)
        confirmed = row["status"] == "confirmed"
        available = datetime.fromisoformat(row.get("label_available_at", rule_time.isoformat()))
        conn.execute(
            text(
                """
                INSERT INTO labels (dataset, ticker_code, base_date, target_date, label_spec_version,
                    base_close, target_close, y, status, availability_basis, label_available_at,
                    target_ingested_at, confirmed_at)
                VALUES (:dataset, :code, :base_date, :target_date, :spec, 10000, :target_close, :y, :status,
                    :basis, :available, :ingested, :confirmed_at)
                """
            ),
            {
                "dataset": dataset, "code": row["ticker_code"], "base_date": base_date,
                "target_date": target_date, "spec": LABEL_SPEC_VERSION, "y": row["y"], "status": row["status"],
                "target_close": None if row["y"] is None else 10000 + 100 * row["y"],
                # Every fixture label is observed. Rows without explicit times arrive and are confirmed
                # when they become public, which the case places before the evaluation cutoff.
                "basis": "observed", "available": available,
                "ingested": datetime.fromisoformat(row["target_ingested_at"]) if "target_ingested_at" in row
                else (available if confirmed else None),
                "confirmed_at": (datetime.fromisoformat(row["confirmed_at"]) if "confirmed_at" in row else available)
                if confirmed else None,
            },
        )
        conn.execute(
            text(
                """
                INSERT INTO predictions (run_id, model_key, dataset, ticker_code, prediction_date, prediction_at,
                    base_date, target_date, p_up, period_role)
                VALUES (:id, :key, :dataset, :code, :day, :at, :base_date, :target_date, :p, 'evaluation')
                """
            ),
            [
                {"id": run_id, "key": key, "dataset": dataset, "code": row["ticker_code"], "day": day,
                 "at": default_prediction_at(day, calendar), "base_date": base_date,
                 "target_date": target_date, "p": row["p"][key]}
                for key in models if key in row["p"]
            ],
        )
    return dataset, run_id


@pytest.fixture
def seed_evaluation(engine):
    created: list[str] = []

    def seed(case: dict, *, models: tuple[str, ...], retain: bool = False) -> str:
        with engine.begin() as conn:
            dataset, run_id = _seed(conn, case, models)
        if not retain:
            created.append(dataset)
        return run_id

    yield seed
    with engine.begin() as conn:
        for dataset in created:
            conn.execute(text("DELETE FROM runs WHERE dataset = :d"), {"d": dataset})
            conn.execute(text("DELETE FROM labels WHERE dataset = :d"), {"d": dataset})
            conn.execute(text("DELETE FROM tickers WHERE dataset = :d"), {"d": dataset})
