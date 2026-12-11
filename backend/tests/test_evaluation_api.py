import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.postgres
MODELS = ("baseline", "logreg", "lgbm")


@pytest.fixture
def evaluation_case():
    path = Path(__file__).parent / "fixtures" / "evaluation.json"
    return json.loads(path.read_text(encoding="utf-8"))


def get_json(client, path, **params):
    response = client.get(f"/api/v1{path}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def assert_scores(group, n, **expected):
    assert group["n"] == n
    assert set(group["models"]) == set(expected)
    for model, brier in expected.items():
        assert group["models"][model]["n"] == n
        assert group["models"][model]["brier"] == pytest.approx(brier, rel=0, abs=1e-9)
        assert group["models"][model]["delta_vs_baseline"] == pytest.approx(
            brier - expected["baseline"], rel=0, abs=1e-9
        )


def test_baseline_brier_and_pending_history(evaluation_client, seed_evaluation, evaluation_case):
    log_dir = os.environ.get("BRIER_VERIFY_LOG_DIR")
    run = seed_evaluation(evaluation_case, models=("baseline",), retain=bool(log_dir))
    path = f"/runs/{run}/metrics"

    overall = get_json(evaluation_client, path, group_by="overall")
    assert overall["query"]["run_id"] == run
    assert overall["n_eligible"] == 4
    assert overall["excluded"]["pending"] == 1
    assert overall["excluded"]["confirmed_after_cutoff"] == 1
    # (0.25 + 0.25 + 0.04 + 0.81) / 4
    assert_scores(overall["groups"][0], 4, baseline=0.3375)

    months = get_json(evaluation_client, path, group_by="month")
    groups = {group["key"]: group for group in months["groups"]}
    assert set(groups) == {"2024-01", "2024-02"}
    assert_scores(groups["2024-01"], 1, baseline=0.25)
    assert_scores(groups["2024-02"], 3, baseline=0.3666666666666667)

    for ticker in ("SYN001", "SYN002"):
        history = get_json(
            evaluation_client,
            f"/tickers/{ticker}/predictions",
            run_id=run,
            model="baseline",
            **{"from": "2024-02-08", "to": "2024-02-08"},
        )
        assert len(history["rows"]) == 1
        assert history["rows"][0]["display_status"] == "pending"
        assert history["rows"][0]["y"] is None

    empty = get_json(
        evaluation_client, path, group_by="overall", **{"from": "2024-01-10", "to": "2024-01-10"}
    )
    assert empty["n_eligible"] == 0
    assert empty["groups"] == []

    if log_dir:
        (Path(log_dir) / "oracle-run-id").write_text(f"{run}\n", encoding="utf-8")


@pytest.mark.comparison
def test_common_sample_and_filtered_brier(evaluation_client, seed_evaluation, evaluation_case):
    run = seed_evaluation(evaluation_case, models=MODELS)
    path = f"/runs/{run}/metrics"

    overall = get_json(evaluation_client, path, group_by="overall")
    assert overall["n_eligible"] == 3
    assert overall["excluded"]["missing_model_prediction"] == 1
    assert overall["excluded"]["pending"] == 1
    assert overall["excluded"]["confirmed_after_cutoff"] == 1
    # January has one row. February has two. Averaging the monthly Brier scores would fail.
    assert_scores(overall["groups"][0], 3, baseline=0.18, logreg=0.125, lgbm=0.07)

    months = get_json(evaluation_client, path, group_by="month")
    groups = {group["key"]: group for group in months["groups"]}
    assert set(groups) == {"2024-01", "2024-02"}
    assert_scores(groups["2024-01"], 1, baseline=0.25, logreg=0.0625, lgbm=0.01)
    assert_scores(groups["2024-02"], 2, baseline=0.145, logreg=0.15625, lgbm=0.10)

    filtered = get_json(
        evaluation_client,
        path,
        group_by="overall",
        tickers="SYN002",
        **{"from": "2024-02-01", "to": "2024-02-08"},
    )
    assert filtered["n_eligible"] == 1
    assert_scores(filtered["groups"][0], 1, baseline=0.04, logreg=0.25, lgbm=0.16)

    one_model = get_json(evaluation_client, path, group_by="overall", models="logreg")
    assert one_model["n_eligible"] == 3
    assert one_model["groups"][0]["models"]["logreg"]["brier"] == pytest.approx(0.125)


@pytest.mark.comparison
def test_eval_rows_summary_matches_month_group(evaluation_client, seed_evaluation, evaluation_case):
    run = seed_evaluation(evaluation_case, models=MODELS)
    detail = get_json(evaluation_client, f"/runs/{run}/eval-rows", month="2024-02", model="logreg")
    # Same two rows as the February metrics group: logreg 0.15625, baseline 0.145.
    assert detail["summary"]["n"] == 2
    assert detail["summary"]["brier"] == pytest.approx(0.15625, rel=0, abs=1e-9)
    assert detail["summary"]["baseline_brier"] == pytest.approx(0.145, rel=0, abs=1e-9)
    assert len(detail["rows"]) == 2 and all(row["eligible"] for row in detail["rows"])
    for row in detail["rows"]:
        assert row["sq_err_model"] == pytest.approx((row["p_model"] - row["y"]) ** 2)

    with_excluded = get_json(
        evaluation_client, f"/runs/{run}/eval-rows", month="2024-02", model="logreg", include_excluded="true"
    )
    assert with_excluded["summary"] == detail["summary"]
    assert len(with_excluded["rows"]) >= len(detail["rows"])

    filtered = get_json(evaluation_client, f"/runs/{run}/eval-rows", month="2024-02", model="lgbm", tickers="SYN002")
    assert filtered["summary"]["n"] == 1
    assert filtered["summary"]["brier"] == pytest.approx(0.16, rel=0, abs=1e-9)

    bad = evaluation_client.get(f"/api/v1/runs/{run}/eval-rows", params={"month": "2024-13"})
    assert bad.status_code == 422
