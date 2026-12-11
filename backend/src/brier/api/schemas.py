"""Response schemas for /api/v1 (docs/development-plan.md section 6, docs/project-spec.md).

Instants are offset-aware ISO 8601 strings in KST; trading dates are `YYYY-MM-DD`.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel

EXCLUSION_REASONS = (
    "pending",
    "confirmed_after_cutoff",
    "missing_model_prediction",
    "void_missing",
    "void_non_trading",
    "void_corporate_action",
)


class Thresholds(BaseModel):
    low_sample_overall: int = 100
    low_sample_month: int = 30
    low_sample_bin: int = 20


class Meta(BaseModel):
    dataset: str
    is_synthetic: bool
    source_note: str
    timezone: str
    default_run_id: UUID | None
    as_of: str | None
    thresholds: Thresholds
    app_version: str


class RunModel(BaseModel):
    model_key: str
    model_version: str


class RunSummary(BaseModel):
    id: UUID
    run_version: str
    kind: str
    dataset: str
    status: str
    is_published: bool
    eval_from: date
    eval_to: date
    eval_as_of: str
    models: list[RunModel]


class RunDetail(RunSummary):
    label_spec_version: str
    feature_set_version: str | None
    config_hash: str
    data_hash: str
    code_git_sha: str
    data_cutoff_at: str
    tuning_from: date | None
    tuning_to: date | None
    config_yaml: str


class RunList(BaseModel):
    runs: list[RunSummary]


class MetricsQuery(BaseModel):
    run_id: UUID
    run_version: str
    group_by: str
    # `from`/`to` are reserved-looking keys, so these blocks stay plain objects.
    requested: dict
    applied: dict


class Definition(BaseModel):
    metric: str = "brier"
    label_spec_version: str
    feature_set_version: str | None
    common_eval_set: bool = True
    registered_models: list[str]
    period_role: str = "evaluation"
    eval_as_of: str
    data_hash: str
    config_hash: str


class ModelMetric(BaseModel):
    model_key: str
    model_version_summary: str
    brier: float
    n: int
    delta_vs_baseline: float | None


class MetricGroup(BaseModel):
    key: str
    n: int
    low_sample: bool
    models: dict[str, ModelMetric]
    worse_than_baseline: dict[str, bool] = {}


class MetricsResponse(BaseModel):
    query: MetricsQuery
    definition: Definition
    thresholds: Thresholds
    n_eligible: int
    excluded: dict[str, int]
    groups: list[MetricGroup]
    empty_reason: str | None = None


class PredictionRow(BaseModel):
    prediction_date: date
    prediction_at: str
    base_date: date
    target_date: date
    p_up: float
    baseline_p_up: float | None
    y: int | None
    display_status: str
    confirmed_at: str | None
    label_available_at: str | None
    model_version: str


class PredictionSkipRow(BaseModel):
    prediction_date: date
    reason: str


class Page(BaseModel):
    page: int
    page_size: int
    total: int


class TickerPredictions(BaseModel):
    query: dict
    latest: PredictionRow | None
    rows: list[PredictionRow]
    skips: list[PredictionSkipRow]
    page: Page


class EvalRow(BaseModel):
    prediction_date: date
    ticker_code: str
    base_date: date
    target_date: date
    p_model: float | None
    p_baseline: float | None
    y: int | None
    sq_err_model: float | None
    sq_err_baseline: float | None
    delta: float | None
    display_status: str
    exclusion_reason: str | None
    eligible: bool


class EvalRowsSummary(BaseModel):
    model: str
    n: int
    low_sample: bool
    brier: float | None
    baseline_brier: float | None
    delta_vs_baseline: float | None


class EvalRowsResponse(BaseModel):
    query: dict
    definition: Definition
    summary: EvalRowsSummary
    rows: list[EvalRow]
    page: Page
