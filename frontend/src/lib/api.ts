// Hand-written mirror of backend/src/brier/api/schemas.py. Update both when the contract changes.

export type Thresholds = { low_sample_overall: number; low_sample_month: number; low_sample_bin: number };

export type Meta = {
  dataset: string;
  is_synthetic: boolean;
  source_note: string;
  timezone: string;
  default_run_id: string | null;
  as_of: string | null;
  thresholds: Thresholds;
  app_version: string;
};

export type RunModel = { model_key: string; model_version: string };

export type RunDetail = {
  id: string;
  run_version: string;
  kind: string;
  dataset: string;
  status: string;
  eval_from: string;
  eval_to: string;
  eval_as_of: string;
  label_spec_version: string;
  models: RunModel[];
};

export type ModelMetric = {
  model_key: string;
  model_version_summary: string;
  brier: number;
  n: number;
  delta_vs_baseline: number | null;
};

export type MetricGroup = {
  key: string;
  n: number;
  low_sample: boolean;
  models: Record<string, ModelMetric>;
  worse_than_baseline: Record<string, boolean>;
};

export type Metrics = {
  query: { run_id: string; run_version: string; group_by: string; applied: Record<string, unknown> };
  definition: { eval_as_of: string; label_spec_version: string; registered_models: string[] };
  n_eligible: number;
  excluded: Record<string, number>;
  groups: MetricGroup[];
};

export type PredictionRow = {
  prediction_date: string;
  prediction_at: string;
  base_date: string;
  target_date: string;
  p_up: number;
  baseline_p_up: number | null;
  y: number | null;
  display_status: string;
  confirmed_at: string | null;
  label_available_at: string | null;
  model_version: string;
};

export type Page = { page: number; page_size: number; total: number };

export type TickerPredictions = {
  query: { run_id: string; run_version: string; model: string; ticker_code: string; eval_as_of: string };
  latest: PredictionRow | null;
  rows: PredictionRow[];
  skips: { prediction_date: string; reason: string }[];
  page: Page;
};

export type EvalRow = {
  prediction_date: string;
  ticker_code: string;
  base_date: string;
  target_date: string;
  p_model: number | null;
  p_baseline: number | null;
  y: number | null;
  sq_err_model: number | null;
  sq_err_baseline: number | null;
  delta: number | null;
  display_status: string;
  exclusion_reason: string | null;
  eligible: boolean;
};

export type EvalRows = {
  query: { run_id: string; run_version: string; model: string; model_version_summary: string; month: string | null };
  summary: {
    model: string;
    n: number;
    low_sample: boolean;
    brier: number | null;
    baseline_brier: number | null;
    delta_vs_baseline: number | null;
  };
  rows: EvalRow[];
  page: Page;
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly title: string,
    detail: string,
  ) {
    super(detail);
  }
}

export type Params = Record<string, string | undefined>;

/** `/api/v1` URL with parameters in a stable order, so equal requests produce equal keys. */
export function apiUrl(path: string, params: Params = {}): string {
  const search = new URLSearchParams();
  for (const key of Object.keys(params).sort()) {
    const value = params[key];
    if (value !== undefined && value !== "") search.set(key, value);
  }
  const query = search.toString();
  return `/api/v1${path}${query ? `?${query}` : ""}`;
}

export async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal, headers: { Accept: "application/json" } });
  if (!response.ok) {
    let title = response.statusText;
    let detail = `HTTP ${response.status}`;
    try {
      const problem = (await response.json()) as { title?: string; detail?: string };
      title = problem.title ?? title;
      detail = problem.detail ?? detail;
    } catch {
      // Not problem+json; keep the status line.
    }
    throw new ApiError(response.status, title, detail);
  }
  return (await response.json()) as T;
}

/** Shown values are rounded only here; comparisons use the API numbers. */
export const formatBrier = (value: number) => value.toFixed(4);

export function formatDelta(value: number | null): string {
  if (value === null) return "—";
  const text = value.toFixed(4);
  return value > 0 ? `+${text}` : text;
}
