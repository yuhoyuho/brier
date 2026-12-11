"""FastAPI read API under /api/v1. The batch writes to the database directly; this only reads.

Every Brier score and sample count is recomputed from evaluation rows in SQL, so filters change
only which rows are aggregated, never the definition (docs/prediction-timeline.md).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from brier import __version__
from brier.api import schemas
from brier.db import get_engine
from brier.settings import Settings, is_synthetic_dataset, load_settings
from brier.timeutil import KST

PROBLEM_JSON = "application/problem+json"
MODEL_ORDER = ("baseline", "logreg", "lgbm")
THRESHOLDS = schemas.Thresholds()
SYNTHETIC_NOTE = "합성 데이터: seed 고정 생성기로 만든 가상 시세이며 실제 종목·시세가 아닙니다."
GROUP_EXPRESSIONS = {"overall": "'overall'", "month": "e.eval_month", "ticker": "e.ticker_code"}


class Problem(HTTPException):
    def __init__(self, status: int, title: str, detail: str) -> None:
        super().__init__(status_code=status, detail=detail)
        self.title = title


def _kst(value: datetime | None) -> str | None:
    return value.astimezone(KST).isoformat() if value is not None else None


def _problem(request: Request, status: int, title: str, detail: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or f"req_{uuid.uuid4().hex[:12]}"
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "detail": detail, "request_id": request_id},
        status_code=status,
        media_type=PROBLEM_JSON,
        headers={"X-Request-ID": request_id},
    )


def _order(models: list[str]) -> list[str]:
    return sorted(models, key=lambda key: (MODEL_ORDER.index(key) if key in MODEL_ORDER else len(MODEL_ORDER), key))


def _split(value: str | None) -> list[str] | None:
    if value is None:
        return None
    items = sorted({item.strip() for item in value.split(",") if item.strip()})
    return items or None


def _visible(run_dataset: str, served: str) -> bool:
    """A run is served only within the configured dataset; fixture runs belong to `synthetic`."""
    return run_dataset == served or (served == "synthetic" and run_dataset.startswith("synthetic-fixture-"))


def _run(conn: Connection, run_id: UUID, served: str) -> dict:
    row = conn.execute(text("SELECT * FROM runs WHERE id = :id"), {"id": run_id}).mappings().first()
    if row is None or not _visible(row["dataset"], served):
        raise Problem(404, "Run not found", f"run_id {run_id} does not exist")
    return dict(row)


def _run_models(conn: Connection, run_id: UUID) -> dict[str, str]:
    rows = conn.execute(
        text("SELECT model_key, model_version FROM run_models WHERE run_id = :id"), {"id": run_id}
    ).all()
    versions = dict(rows)
    return {key: versions[key] for key in _order(list(versions))}


def _version_summaries(conn: Connection, run_id: UUID) -> dict[str, str]:
    """`logreg-9c1e77b0 (35 fits)` for learned models; the plain version for the baseline."""
    fits = dict(conn.execute(
        text("SELECT model_key, count(*) FROM model_fits WHERE run_id = :id GROUP BY 1"), {"id": run_id}
    ).all())
    return {
        key: f"{version} ({fits[key]} fits)" if key in fits else version
        for key, version in _run_models(conn, run_id).items()
    }


def _month_range(month: str) -> tuple[date, date]:
    try:
        first = datetime.strptime(month, "%Y-%m").date()
    except ValueError as error:
        raise Problem(422, "Invalid month", f"month must be YYYY-MM, got {month!r}") from error
    following = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return first, following - timedelta(days=1)


def _run_summary(conn: Connection, run: dict) -> dict:
    models = _run_models(conn, run["id"])
    return {
        **run,
        "eval_as_of": _kst(run["eval_as_of"]),
        "data_cutoff_at": _kst(run["data_cutoff_at"]),
        "models": [{"model_key": key, "model_version": models[key]} for key in _order(list(models))],
    }


def _default_run_id(conn: Connection, dataset: str) -> UUID | None:
    return conn.execute(
        text("SELECT id FROM runs WHERE dataset = :dataset AND is_published AND status = 'succeeded'"),
        {"dataset": dataset},
    ).scalar()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    if settings.public_demo and settings.dataset != "synthetic":
        # Real quotes may not be redistributed (development plan 2.7): refuse to serve them publicly.
        raise RuntimeError(f"PUBLIC_DEMO=1 requires DATASET=synthetic, got {settings.dataset!r}")

    app = FastAPI(title="Brier API", version=__version__, openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs")
    router = APIRouter(prefix="/api/v1")

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = f"req_{uuid.uuid4().hex[:12]}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_problem(request: Request, exc: HTTPException):
        title = getattr(exc, "title", None) or {404: "Not found", 405: "Method not allowed"}.get(exc.status_code, "Error")
        return _problem(request, exc.status_code, title, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_problem(request: Request, exc: RequestValidationError):
        detail = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors())
        return _problem(request, 422, "Invalid request", detail)

    @app.exception_handler(SQLAlchemyError)
    async def database_problem(request: Request, exc: SQLAlchemyError):
        return _problem(request, 503, "Database unavailable", exc.__class__.__name__)

    @app.exception_handler(Exception)
    async def unexpected_problem(request: Request, exc: Exception):
        return _problem(request, 500, "Internal error", exc.__class__.__name__)

    @router.get("/healthz")
    def healthz() -> dict:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @router.get("/meta", response_model=schemas.Meta)
    def meta() -> dict:
        with get_engine().connect() as conn:
            run_id = _default_run_id(conn, settings.dataset)
            as_of = conn.execute(text("SELECT eval_as_of FROM runs WHERE id = :id"), {"id": run_id}).scalar() if run_id else None
        return {
            "dataset": settings.dataset,
            "is_synthetic": settings.is_synthetic,
            "source_note": SYNTHETIC_NOTE if settings.is_synthetic else "금융위원회 주식시세정보 (로컬 전용)",
            "timezone": "Asia/Seoul",
            "default_run_id": run_id,
            "as_of": _kst(as_of),
            "thresholds": THRESHOLDS,
            "app_version": __version__,
        }

    @router.get("/runs", response_model=schemas.RunList)
    def runs(kind: str | None = None, status: str | None = None) -> dict:
        with get_engine().connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT * FROM runs
                    WHERE dataset = :dataset AND (CAST(:kind AS text) IS NULL OR kind = :kind)
                      AND (CAST(:status AS text) IS NULL OR status = :status)
                    ORDER BY created_at DESC, id
                    """
                ),
                {"dataset": settings.dataset, "kind": kind, "status": status},
            ).mappings().all()
            return {"runs": [_run_summary(conn, dict(row)) for row in rows]}

    @router.get("/runs/{run_id}", response_model=schemas.RunDetail)
    def run_detail(run_id: UUID) -> dict:
        with get_engine().connect() as conn:
            return _run_summary(conn, _run(conn, run_id, settings.dataset))

    @router.get("/runs/{run_id}/metrics", response_model=schemas.MetricsResponse)
    def metrics(
        run_id: UUID,
        group_by: Literal["overall", "month", "ticker"] = "overall",
        from_: date | None = Query(None, alias="from"),
        to: date | None = None,
        tickers: str | None = None,
        models: str | None = None,
    ) -> dict:
        with get_engine().connect() as conn:
            run = _run(conn, run_id, settings.dataset)
            registered = _version_summaries(conn, run_id)
            selected = _split(models) or list(registered)
            unknown = sorted(set(selected) - set(registered))
            if unknown:
                raise Problem(422, "Unknown model", f"models {unknown} are not registered to run {run_id}")
            if from_ is not None and to is not None and from_ > to:
                raise Problem(422, "Invalid range", f"from {from_} is after to {to}")
            ticker_list = _split(tickers)
            applied_tickers = ticker_list or list(conn.execute(
                text("SELECT DISTINCT ticker_code FROM predictions WHERE run_id = :id ORDER BY 1"), {"id": run_id}
            ).scalars())
            applied_from = max(from_ or run["eval_from"], run["eval_from"])
            applied_to = min(to or run["eval_to"], run["eval_to"])
            clipped = (from_ is not None and from_ < run["eval_from"]) or (to is not None and to > run["eval_to"])
            filters = """
                e.run_id = :run_id AND e.prediction_date BETWEEN :from AND :to
                AND (CAST(:tickers AS text[]) IS NULL OR e.ticker_code = ANY(CAST(:tickers AS text[])))
            """
            params = {"run_id": run_id, "from": applied_from, "to": applied_to, "tickers": ticker_list}
            # Group keys come from a fixed mapping, never from the request text.
            scores = conn.execute(
                text(
                    f"""
                    SELECT {GROUP_EXPRESSIONS[group_by]} AS key, p.model_key, count(*) AS n,
                           avg(power(p.p_up - e.y, 2)) AS brier
                    FROM v_eval_rows e
                    JOIN predictions p ON p.run_id = e.run_id AND p.ticker_code = e.ticker_code
                                      AND p.prediction_date = e.prediction_date
                                      AND p.base_date = e.base_date AND p.target_date = e.target_date
                    JOIN run_models m ON m.run_id = p.run_id AND m.model_key = p.model_key
                    WHERE e.eligible AND {filters}
                    GROUP BY 1, 2 ORDER BY 1, 2
                    """
                ),
                params,
            ).all()
            n_eligible = conn.execute(
                text(f"SELECT count(*) FROM v_eval_rows e WHERE e.eligible AND {filters}"), params
            ).scalar_one()
            excluded = {reason: 0 for reason in schemas.EXCLUSION_REASONS}
            for reason, count in conn.execute(
                text(
                    f"""
                    SELECT e.exclusion_reason, count(*) FROM v_eval_rows e
                    WHERE e.exclusion_reason IS NOT NULL AND e.exclusion_reason <> 'outside_eval' AND {filters}
                    GROUP BY 1
                    """
                ),
                params,
            ):
                excluded[reason] = excluded.get(reason, 0) + count

        by_group: dict[str, dict[str, tuple[int, float]]] = {}
        for key, model_key, n, brier in scores:
            by_group.setdefault(key, {})[model_key] = (n, float(brier))
        threshold = THRESHOLDS.low_sample_month if group_by == "month" else THRESHOLDS.low_sample_overall
        groups = []
        for key, per_model in by_group.items():
            n = max(count for count, _ in per_model.values())
            baseline = per_model.get("baseline")
            groups.append({
                "key": key,
                "n": n,
                "low_sample": n < threshold,
                "models": {
                    model: {
                        "model_key": model,
                        "model_version_summary": registered[model],
                        "brier": per_model[model][1],
                        "n": per_model[model][0],
                        "delta_vs_baseline": per_model[model][1] - baseline[1] if baseline else None,
                    }
                    for model in _order(selected) if model in per_model
                },
                "worse_than_baseline": {
                    model: per_model[model][1] > baseline[1]
                    for model in _order(selected) if model != "baseline" and model in per_model and baseline
                },
            })
        return {
            "query": {
                "run_id": run_id,
                "run_version": run["run_version"],
                "group_by": group_by,
                "requested": {"from": from_, "to": to, "tickers": ticker_list, "models": _split(models)},
                "applied": {"from": applied_from, "to": applied_to, "tickers": applied_tickers,
                            "models": _order(selected), "clipped": clipped},
            },
            "definition": {
                "label_spec_version": run["label_spec_version"],
                "feature_set_version": run["feature_set_version"],
                "registered_models": _order(list(registered)),
                "eval_as_of": _kst(run["eval_as_of"]),
                "data_hash": run["data_hash"],
                "config_hash": run["config_hash"],
            },
            "thresholds": THRESHOLDS,
            "n_eligible": n_eligible,
            "excluded": excluded,
            "groups": groups,
            "empty_reason": None if groups else "no_eligible_rows",
        }

    @router.get("/runs/{run_id}/eval-rows", response_model=schemas.EvalRowsResponse)
    def eval_rows(
        run_id: UUID,
        month: str | None = None,
        from_: date | None = Query(None, alias="from"),
        to: date | None = None,
        tickers: str | None = None,
        model: str | None = None,
        include_excluded: bool = False,
        sort: Literal["date", "delta"] = "date",
        page: int = Query(1, ge=1),
        page_size: int = Query(100, ge=1, le=500),
    ) -> dict:
        """Evaluation rows behind one month (or range) of the comparison, with the summary that the
        monthly metrics report for the same run, model and filters."""
        with get_engine().connect() as conn:
            run = _run(conn, run_id, settings.dataset)
            registered = _version_summaries(conn, run_id)
            model = model or next((key for key in registered if key != "baseline"), "baseline")
            if model not in registered:
                raise Problem(422, "Unknown model", f"model {model} is not registered to run {run_id}")
            if month is not None:
                if from_ is not None or to is not None:
                    raise Problem(422, "Invalid range", "use either month or from/to")
                from_, to = _month_range(month)
            if from_ is not None and to is not None and from_ > to:
                raise Problem(422, "Invalid range", f"from {from_} is after to {to}")
            ticker_list = _split(tickers)
            applied_from = max(from_ or run["eval_from"], run["eval_from"])
            applied_to = min(to or run["eval_to"], run["eval_to"])
            params = {"run_id": run_id, "model": model, "from": applied_from, "to": applied_to, "tickers": ticker_list}
            joined = """
                FROM v_eval_rows e
                LEFT JOIN predictions pm ON pm.run_id = e.run_id AND pm.ticker_code = e.ticker_code
                     AND pm.prediction_date = e.prediction_date AND pm.base_date = e.base_date
                     AND pm.target_date = e.target_date AND pm.model_key = :model
                LEFT JOIN predictions pb ON pb.run_id = e.run_id AND pb.ticker_code = e.ticker_code
                     AND pb.prediction_date = e.prediction_date AND pb.base_date = e.base_date
                     AND pb.target_date = e.target_date AND pb.model_key = 'baseline'
                WHERE e.run_id = :run_id AND e.prediction_date BETWEEN :from AND :to
                  AND (CAST(:tickers AS text[]) IS NULL OR e.ticker_code = ANY(CAST(:tickers AS text[])))
            """
            summary = conn.execute(
                text(
                    f"""
                    SELECT count(*) AS n, avg(power(pm.p_up - e.y, 2)) AS brier,
                           avg(power(pb.p_up - e.y, 2)) AS baseline_brier
                    {joined} AND e.eligible
                    """
                ),
                params,
            ).mappings().one()
            shown = "" if include_excluded else "AND e.eligible"
            # Excluded rows still belong to the evaluation period; tuning rows never appear here.
            scope = f"{joined} AND e.exclusion_reason IS DISTINCT FROM 'outside_eval' {shown}"
            total = conn.execute(text(f"SELECT count(*) {scope}"), params).scalar_one()
            order = (
                "abs(power(pm.p_up - e.y, 2) - power(pb.p_up - e.y, 2)) DESC NULLS LAST, e.prediction_date, e.ticker_code"
                if sort == "delta" else "e.prediction_date, e.ticker_code"
            )
            rows = conn.execute(
                text(
                    f"""
                    SELECT e.prediction_date, e.ticker_code, e.base_date, e.target_date,
                           pm.p_up AS p_model, pb.p_up AS p_baseline, e.y,
                           power(pm.p_up - e.y, 2) AS sq_err_model, power(pb.p_up - e.y, 2) AS sq_err_baseline,
                           e.display_status, e.exclusion_reason, e.eligible
                    {scope}
                    ORDER BY {order}
                    LIMIT :limit OFFSET :offset
                    """
                ),
                params | {"limit": page_size, "offset": (page - 1) * page_size},
            ).mappings().all()
        n = summary["n"]
        brier = float(summary["brier"]) if n else None
        baseline_brier = float(summary["baseline_brier"]) if n else None
        return {
            "query": {
                "run_id": run_id, "run_version": run["run_version"], "model": model,
                "model_version_summary": registered[model], "month": month,
                "applied": {"from": applied_from, "to": applied_to, "tickers": ticker_list},
                "include_excluded": include_excluded, "sort": sort,
            },
            "definition": {
                "label_spec_version": run["label_spec_version"],
                "feature_set_version": run["feature_set_version"],
                "registered_models": _order(list(registered)),
                "eval_as_of": _kst(run["eval_as_of"]),
                "data_hash": run["data_hash"],
                "config_hash": run["config_hash"],
            },
            "summary": {
                "model": model,
                "n": n,
                "low_sample": n < THRESHOLDS.low_sample_month,
                "brier": brier,
                "baseline_brier": baseline_brier,
                "delta_vs_baseline": brier - baseline_brier if n else None,
            },
            "rows": [
                {
                    **row,
                    "delta": row["sq_err_model"] - row["sq_err_baseline"]
                    if row["sq_err_model"] is not None and row["sq_err_baseline"] is not None else None,
                }
                for row in rows
            ],
            "page": {"page": page, "page_size": page_size, "total": total},
        }

    @router.get("/tickers/{code}/predictions", response_model=schemas.TickerPredictions)
    def ticker_predictions(
        code: str,
        run_id: UUID | None = None,
        model: str = "baseline",
        from_: date | None = Query(None, alias="from"),
        to: date | None = None,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=500),
    ) -> dict:
        with get_engine().connect() as conn:
            run_id = run_id or _default_run_id(conn, settings.dataset)
            if run_id is None:
                raise Problem(404, "Run not found", "no published run for this dataset")
            run = _run(conn, run_id, settings.dataset)
            registered = _run_models(conn, run_id)
            if model not in registered:
                raise Problem(422, "Unknown model", f"model {model} is not registered to run {run_id}")
            params = {"run_id": run_id, "model": model, "code": code, "from": from_, "to": to}
            scope = """
                p.run_id = :run_id AND p.model_key = :model AND p.ticker_code = :code
                AND (CAST(:from AS date) IS NULL OR p.prediction_date >= :from)
                AND (CAST(:to AS date) IS NULL OR p.prediction_date <= :to)
            """
            total = conn.execute(text(f"SELECT count(*) FROM predictions p WHERE {scope}"), params).scalar_one()
            select = """
                    SELECT p.prediction_date, p.prediction_at, p.base_date, p.target_date, p.p_up,
                           b.p_up AS baseline_p_up, e.y, e.display_status, e.confirmed_at, e.label_available_at,
                           f.fit_at
                    FROM predictions p
                    LEFT JOIN model_fits f ON f.id = p.model_fit_id
                    JOIN v_eval_rows e ON e.run_id = p.run_id AND e.ticker_code = p.ticker_code
                                      AND e.prediction_date = p.prediction_date
                                      AND e.base_date = p.base_date AND e.target_date = p.target_date
                    LEFT JOIN predictions b ON b.run_id = p.run_id AND b.ticker_code = p.ticker_code
                                           AND b.prediction_date = p.prediction_date AND b.model_key = 'baseline'
                    WHERE {scope}
                    ORDER BY p.prediction_date DESC
                    LIMIT :limit OFFSET :offset
            """
            page_rows = conn.execute(
                text(select.format(scope=scope)), params | {"limit": page_size, "offset": (page - 1) * page_size}
            ).mappings().all()
            # The latest prediction is independent of the requested page.
            latest_rows = conn.execute(text(select.format(scope=scope)), params | {"limit": 1, "offset": 0}).mappings().all()
            skips = conn.execute(
                text(
                    """
                    SELECT prediction_date, reason FROM prediction_skips
                    WHERE run_id = :run_id AND model_key = :model AND ticker_code = :code
                      AND (CAST(:from AS date) IS NULL OR prediction_date >= :from)
                      AND (CAST(:to AS date) IS NULL OR prediction_date <= :to)
                    ORDER BY prediction_date DESC LIMIT 100
                    """
                ),
                params,
            ).mappings().all()

        def item(row) -> dict:
            fit_at = row["fit_at"]
            return {
                **{key: value for key, value in row.items() if key != "fit_at"},
                "model_version": registered[model] + (f"@{fit_at.astimezone(KST).date()}" if fit_at else ""),
                "prediction_at": _kst(row["prediction_at"]),
                "confirmed_at": _kst(row["confirmed_at"]),
                "label_available_at": _kst(row["label_available_at"]),
            }

        items = [item(row) for row in page_rows]
        return {
            "query": {"run_id": run_id, "run_version": run["run_version"], "model": model, "model_version": registered[model], "ticker_code": code,
                      "from": from_, "to": to, "eval_as_of": _kst(run["eval_as_of"])},
            "latest": item(latest_rows[0]) if latest_rows else None,
            "rows": items,
            "skips": [dict(row) for row in skips],
            "page": {"page": page, "page_size": page_size, "total": total},
        }

    app.include_router(router)
    app.state.settings = settings
    app.state.is_synthetic = is_synthetic_dataset(settings.dataset)
    return app


app = create_app()
