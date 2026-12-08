import type { ReactNode } from "react";
import {
  apiUrl,
  formatBrier,
  formatDelta,
  type Meta,
  type MetricGroup,
  type Metrics,
  type RunDetail,
  type TickerPredictions,
} from "./lib/api";
import { formatKst, formatTradeDate } from "./lib/time";
import { useApi, type ApiState } from "./lib/useApi";
import { useUrlQuery } from "./lib/urlState";

const MODEL_LABELS: Record<string, string> = {
  baseline: "기준 모델",
  logreg: "로지스틱 회귀",
  lgbm: "LightGBM",
};

const EXCLUSION_LABELS: Record<string, string> = {
  pending: "미확정",
  confirmed_after_cutoff: "컷오프 후 확정",
  missing_model_prediction: "모델 예측 누락",
  void_missing: "시세 누락",
  void_non_trading: "비거래일",
  void_corporate_action: "기업 행위",
};

const modelLabel = (key: string) => MODEL_LABELS[key] ?? key;

function Status<T>({ state, label, children }: { state: ApiState<T>; label: string; children: (data: T) => ReactNode }) {
  if (state.status === "success") return <>{children(state.data)}</>;
  if (state.status === "error") {
    return (
      <p role="alert" className="error" data-testid="error-state">
        {label} 조회 실패: {state.error.message}
      </p>
    );
  }
  if (state.status === "loading") {
    return (
      <p className="muted" data-testid="loading-state" aria-busy="true">
        {label} 불러오는 중…
      </p>
    );
  }
  return null;
}

function Metric({ group, model }: { group: MetricGroup; model: string }) {
  const metric = group.models[model];
  if (!metric) return <td colSpan={3}>—</td>;
  return (
    <>
      <td data-testid="brier">{formatBrier(metric.brier)}</td>
      <td data-testid="delta">{model === "baseline" ? "—" : formatDelta(metric.delta_vs_baseline)}</td>
      <td data-testid="sample-count">{metric.n}</td>
    </>
  );
}

function Overview({ metrics, models }: { metrics: Metrics; models: string[] }) {
  const group = metrics.groups[0];
  if (!group) {
    return (
      <p className="empty" data-testid="empty-state">
        선택한 조건에 평가 가능한 표본이 없습니다.
      </p>
    );
  }
  return (
    <>
      {group.low_sample && (
        <p className="warning" data-testid="low-sample">
          표본 부족: n={group.n}. 해석에 주의하세요.
        </p>
      )}
      <div className="cards">
        {models.map((model) => {
          const metric = group.models[model];
          if (!metric) return null;
          return (
            <article key={model} className="card" data-testid={`model-card-${model}`}>
              <h3>{modelLabel(model)}</h3>
              <p className="value">
                Brier <strong data-testid="brier">{formatBrier(metric.brier)}</strong>
              </p>
              <p>
                n=<span data-testid="sample-count">{metric.n}</span>
                {model !== "baseline" && <> · 기준 대비 {formatDelta(metric.delta_vs_baseline)}</>}
              </p>
              <p className="muted">{metric.model_version_summary}</p>
            </article>
          );
        })}
      </div>
      <table>
        <caption>전체 평가 구간 모델 비교 (낮을수록 좋음)</caption>
        <thead>
          <tr>
            <th scope="col">모델</th>
            <th scope="col">Brier</th>
            <th scope="col">기준 대비</th>
            <th scope="col">표본 수</th>
          </tr>
        </thead>
        <tbody>
          {models.map((model) => (
            <tr key={model} data-testid={`model-row-${model}`}>
              <th scope="row">{modelLabel(model)}</th>
              <Metric group={group} model={model} />
            </tr>
          ))}
        </tbody>
      </table>
      <Exclusions metrics={metrics} />
    </>
  );
}

function Exclusions({ metrics }: { metrics: Metrics }) {
  const entries = Object.entries(metrics.excluded).filter(([, count]) => count > 0);
  return (
    <p className="muted" data-testid="exclusions">
      공통 표본 {metrics.n_eligible}건
      {entries.length > 0 &&
        ` · 제외: ${entries.map(([reason, count]) => `${EXCLUSION_LABELS[reason] ?? reason} ${count}`).join(", ")}`}
    </p>
  );
}

function Monthly({ metrics, models }: { metrics: Metrics; models: string[] }) {
  if (metrics.groups.length === 0) return <p className="empty">월별 표본이 없습니다.</p>;
  return (
    <table>
      <caption>월별 Brier (월 내 원본 행에서 집계)</caption>
      <thead>
        <tr>
          <th scope="col">월</th>
          <th scope="col">모델</th>
          <th scope="col">Brier</th>
          <th scope="col">기준 대비</th>
          <th scope="col">표본 수</th>
        </tr>
      </thead>
      <tbody>
        {metrics.groups.flatMap((group) =>
          models.map((model) => (
            <tr
              key={`${group.key}-${model}`}
              data-testid={`month-row-${group.key}-${model}`}
              className={group.worse_than_baseline[model] ? "worse" : undefined}
            >
              <th scope="row">
                {group.key}
                {group.low_sample && <span className="badge-warn"> 표본 부족</span>}
              </th>
              <td>{modelLabel(model)}</td>
              <Metric group={group} model={model} />
            </tr>
          )),
        )}
      </tbody>
    </table>
  );
}

function History({ data }: { data: TickerPredictions }) {
  if (data.rows.length === 0) return <p className="empty">예측 이력이 없습니다.</p>;
  return (
    <table>
      <caption>예측 이력 (최근 {data.rows.length}건 / 전체 {data.page.total}건)</caption>
      <thead>
        <tr>
          <th scope="col">예측일</th>
          <th scope="col">예측 시각</th>
          <th scope="col">목표일</th>
          <th scope="col">상승 확률</th>
          <th scope="col">결과</th>
        </tr>
      </thead>
      <tbody>
        {data.rows.map((row) => (
          <tr key={row.prediction_date} data-testid={`history-row-${row.prediction_date}`}>
            <th scope="row">{formatTradeDate(row.prediction_date)}</th>
            <td>{formatKst(row.prediction_at)}</td>
            <td>{formatTradeDate(row.target_date)}</td>
            <td>{(row.p_up * 100).toFixed(1)}%</td>
            <td data-testid="label-status">
              {row.display_status === "confirmed" ? (row.y === 1 ? "상승" : "비상승") : row.display_status === "pending" ? "미확정" : "무효"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function App() {
  const [query, setQuery] = useUrlQuery();
  const meta = useApi<Meta>(apiUrl("/meta"));
  const runId = query.runId ?? (meta.status === "success" ? meta.data.default_run_id ?? undefined : undefined);
  const run = useApi<RunDetail>(runId ? apiUrl(`/runs/${runId}`) : null);
  const registered = run.status === "success" ? run.data.models.map((m) => m.model_key) : [];
  const model = query.model && registered.includes(query.model) ? query.model : undefined;
  const models = model ? [model] : registered;
  const ready = runId && run.status === "success";
  const metricsUrl = (groupBy: string) =>
    ready ? apiUrl(`/runs/${runId}/metrics`, { group_by: groupBy, models: model, tickers: query.tickers }) : null;
  const overall = useApi<Metrics>(metricsUrl("overall"));
  const monthly = useApi<Metrics>(metricsUrl("month"));
  const byTicker = useApi<Metrics>(ready ? apiUrl(`/runs/${runId}/metrics`, { group_by: "ticker" }) : null);
  const tickerOptions = byTicker.status === "success" ? byTicker.data.groups.map((g) => g.key) : [];
  const historyTicker = query.tickers && !query.tickers.includes(",") ? query.tickers : undefined;
  const history = useApi<TickerPredictions>(
    ready && historyTicker
      ? apiUrl(`/tickers/${historyTicker}/predictions`, { run_id: runId, model: model ?? registered[0], page_size: "20" })
      : null,
  );

  return (
    <main>
      <header>
        <h1>Brier</h1>
        <p>다음 거래일 상승 확률 예측과 시점 누수 없는 검증</p>
        {meta.status === "success" && meta.data.is_synthetic && (
          <p className="source">
            <span className="badge" data-testid="dataset-badge">
              합성 데이터
            </span>{" "}
            {meta.data.source_note}
          </p>
        )}
      </header>

      <Status state={meta} label="메타데이터">
        {(data) =>
          !runId && !data.default_run_id ? (
            <p className="empty" data-testid="empty-state">
              공개된 평가 실행이 없습니다. 배치를 먼저 실행하세요.
            </p>
          ) : null
        }
      </Status>

      {runId && (
        <Status state={run} label="평가 실행">
          {(detail) => (
            <section aria-labelledby="run-heading">
              <h2 id="run-heading">평가 실행 {detail.run_version}</h2>
              <p className="muted">
                평가 구간 {formatTradeDate(detail.eval_from)} ~ {formatTradeDate(detail.eval_to)} · 컷오프{" "}
                {formatKst(detail.eval_as_of)} · 라벨 {detail.label_spec_version}
              </p>
              <div className="filters">
                <label>
                  모델{" "}
                  <select
                    data-testid="model-filter"
                    value={model ?? ""}
                    onChange={(event) => setQuery({ model: event.target.value || undefined })}
                  >
                    <option value="">전체</option>
                    {registered.map((key) => (
                      <option key={key} value={key}>
                        {modelLabel(key)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  종목{" "}
                  <select
                    data-testid="ticker-filter"
                    value={query.tickers ?? ""}
                    onChange={(event) => setQuery({ tickers: event.target.value || undefined })}
                  >
                    <option value="">전체</option>
                    {tickerOptions.map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </section>
          )}
        </Status>
      )}

      {ready && (
        <>
          <section aria-labelledby="overall-heading">
            <h2 id="overall-heading">모델 비교</h2>
            <Status state={overall} label="전체 지표">
              {(data) => <Overview metrics={data} models={models} />}
            </Status>
          </section>
          <section aria-labelledby="monthly-heading">
            <h2 id="monthly-heading">월별 성능</h2>
            <Status state={monthly} label="월별 지표">
              {(data) => <Monthly metrics={data} models={models} />}
            </Status>
          </section>
          {historyTicker && (
            <section aria-labelledby="history-heading">
              <h2 id="history-heading">{historyTicker} 예측 이력</h2>
              <Status state={history} label="예측 이력">
                {(data) => <History data={data} />}
              </Status>
            </section>
          )}
        </>
      )}

      <footer>투자 권유 아님, 검증 목적</footer>
    </main>
  );
}
