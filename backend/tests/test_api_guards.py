"""Regression tests for the P02 review: run scoping, range validation, applied filters, label integrity."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from brier.validation.versioning import code_git_sha

CASE = json.loads((Path(__file__).parent / "fixtures" / "evaluation.json").read_text(encoding="utf-8"))


@pytest.mark.postgres
def test_run_outside_served_dataset_is_not_found(evaluation_client, seed_evaluation):
    from fastapi.testclient import TestClient

    from brier.api.main import create_app
    from brier.settings import load_settings

    run = seed_evaluation(CASE, models=("baseline",))
    assert evaluation_client.get(f"/api/v1/runs/{run}").status_code == 200

    fsc_client = TestClient(create_app(replace(load_settings(), dataset="fsc", public_demo=False)))
    response = fsc_client.get(f"/api/v1/runs/{run}/metrics")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.postgres
def test_inverted_range_is_rejected_and_applied_tickers_are_resolved(evaluation_client, seed_evaluation):
    run = seed_evaluation(CASE, models=("baseline",))
    bad = evaluation_client.get(f"/api/v1/runs/{run}/metrics", params={"from": "2024-02-08", "to": "2024-01-02"})
    assert bad.status_code == 422
    assert bad.json()["title"] == "Invalid range"

    body = evaluation_client.get(f"/api/v1/runs/{run}/metrics").json()
    assert body["query"]["requested"]["tickers"] is None
    assert body["query"]["applied"]["tickers"] == ["SYN001", "SYN002"]


@pytest.mark.postgres
def test_latest_prediction_does_not_depend_on_page(evaluation_client, seed_evaluation):
    run = seed_evaluation(CASE, models=("baseline",))
    params = {"run_id": run, "model": "baseline", "page_size": 1, "page": 2}
    body = evaluation_client.get("/api/v1/tickers/SYN001/predictions", params=params).json()
    assert body["latest"]["prediction_date"] == "2024-02-08"
    assert body["rows"][0]["prediction_date"] == "2024-02-05"
    assert body["query"]["model_version"] == "baseline"


@pytest.mark.postgres
def test_confirmed_label_must_agree_with_closes(seed_evaluation, engine):
    run = seed_evaluation(CASE, models=("baseline",))
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                """
                UPDATE labels SET y = 1 - y
                WHERE dataset = (SELECT dataset FROM runs WHERE id = :id) AND status = 'confirmed'
                """
            ),
            {"id": run},
        )


def test_dirty_tree_fingerprint_tracks_content(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init")
    clean = code_git_sha(tmp_path)
    (tmp_path / "model.py").write_text("p = 0.5\n")
    first = code_git_sha(tmp_path)
    (tmp_path / "model.py").write_text("p = 0.6\n")
    second = code_git_sha(tmp_path)
    assert "-dirty-" not in clean
    assert first.startswith(clean + "-dirty-") and second.startswith(clean + "-dirty-")
    assert first != second
