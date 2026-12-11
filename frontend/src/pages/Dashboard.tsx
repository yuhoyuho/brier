import {
  apiUrl,
  formatBrier,
  formatDelta,
  type MetricGroup,
  type Metrics,
  type RunDetail,
} from "../lib/api";
import { navigate, Link } from "../lib/router";
import { formatKst, formatTradeDate } from "../lib/time";
import { useApi } from "../lib/useApi";
import { href, useUrlQuery } from "../lib/urlState";
import { MonthlyChart } from "../components/MonthlyChart";
import { EXCLUSION_LABELS, Status, defaultModel, modelLabel, requestModels } from "../components/common";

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

function Overview({ metrics, models }: { metrics: Metrics; models: string[] }) {
  const group = metrics.groups[0];
  if (!group) {
    return (
      <>
        <p className="empty" data-testid="empty-state">
          선택한 조건에 평가 가능한 표본이 없습니다.
        </p>
        <Exclusions metrics={metrics} />
      </>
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
        <caption>전체 평가 구간 모델 비교 (같은 평가 행, 낮을수록 좋음)</caption>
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
              <th scope="row">
                {modelLabel(model)}
                <span className="muted"> {group.models[model]?.model_version_summary}</span>
              </th>
              <Metric group={group} model={model} />
            </tr>
          ))}
        </tbody>
      </table>
      <Exclusions metrics={metrics} />
    </>
  );
}

function Monthly({
  metrics,
  models,
  chartModel,
  monthHref,
}: {
  metrics: Metrics;
  models: string[];
  chartModel: string;
  monthHref: (month: string) => string;
}) {
  if (metrics.groups.length === 0) return <p className="empty">월별 표본이 없습니다.</p>;
  const worse = metrics.groups.filter((group) => group.worse_than_baseline[chartModel]);
  return (
    <>
      <MonthlyChart groups={metrics.groups} model={chartModel} onSelectMonth={(month) => navigate(monthHref(month))} />
      {chartModel !== "baseline" && (
        <p data-testid="worse-months">
          기준보다 나쁜 달:{" "}
          {worse.length === 0
            ? "없음"
            : worse.map((group) => (
                <Link key={group.key} to={monthHref(group.key)} className="chip">
                  {group.key}
                </Link>
              ))}
        </p>
      )}
      <table>
        <caption>월별 Brier (월 내 원본 행에서 집계, 차트와 같은 값)</caption>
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
                  <Link to={monthHref(group.key)}>{group.key}</Link>
                  {group.low_sample && <span className="badge-warn"> 표본 부족</span>}
                </th>
                <td>{modelLabel(model)}</td>
                <Metric group={group} model={model} />
              </tr>
            )),
          )}
        </tbody>
      </table>
    </>
  );
}

export function Dashboard({ runId }: { runId: string | undefined }) {
  const [query, setQuery] = useUrlQuery();
  const run = useApi<RunDetail>(runId ? apiUrl(`/runs/${runId}`) : null);
  const registered = run.status === "success" ? run.data.models.map((m) => m.model_key) : [];
  const selected = query.model && registered.includes(query.model) ? query.model : undefined;
  const models = requestModels(registered, selected);
  const chartModel = selected ?? defaultModel(registered) ?? "baseline";
  const ready = Boolean(runId) && run.status === "success";
  const metricsUrl = (groupBy: string) =>
    ready
      ? apiUrl(`/runs/${runId}/metrics`, { group_by: groupBy, models: models.join(","), tickers: query.tickers })
      : null;
  const overall = useApi<Metrics>(metricsUrl("overall"));
  const monthly = useApi<Metrics>(metricsUrl("month"));
  const byTicker = useApi<Metrics>(ready ? apiUrl(`/runs/${runId}/metrics`, { group_by: "ticker" }) : null);
  const tickerOptions = byTicker.status === "success" ? byTicker.data.groups.map((g) => g.key) : [];
  const singleTicker = query.tickers && !query.tickers.includes(",") ? query.tickers : undefined;
  const monthHref = (month: string) =>
    href(`/runs/${runId}/eval-rows`, { month, model: chartModel, tickers: query.tickers });

  if (!runId) {
    return (
      <p className="empty" data-testid="empty-state">
        공개된 평가 실행이 없습니다. 배치를 먼저 실행하세요.
      </p>
    );
  }
  return (
    <>
      <Status state={run} label="평가 실행">
        {(detail) => (
          <section aria-labelledby="run-heading">
            <h2 id="run-heading" tabIndex={-1}>평가 실행 {detail.run_version}</h2>
            <p className="muted">
              평가 구간 {formatTradeDate(detail.eval_from)} ~ {formatTradeDate(detail.eval_to)} · 컷오프{" "}
              {formatKst(detail.eval_as_of)} · 라벨 {detail.label_spec_version}
            </p>
            <div className="filters">
              <label>
                모델{" "}
                <select
                  data-testid="model-filter"
                  value={selected ?? ""}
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
                  <option value="">전체({tickerOptions.length})</option>
                  {query.tickers && !tickerOptions.includes(query.tickers) && (
                    <option value={query.tickers}>{query.tickers.includes(",") ? `일부 종목: ${query.tickers}` : query.tickers}</option>
                  )}
                  {tickerOptions.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </select>
              </label>
              {singleTicker && (
                <Link to={href(`/tickers/${encodeURIComponent(singleTicker)}`, { runId, model: selected })}>{singleTicker} 예측 상세 →</Link>
              )}
            </div>
          </section>
        )}
      </Status>

      {ready && (
        <>
          <section aria-labelledby="overall-heading">
            <h2 id="overall-heading">모델 비교</h2>
            <Status state={overall} label="전체 지표">
              {(data) => <Overview metrics={data} models={models} />}
            </Status>
          </section>
          <section aria-labelledby="monthly-heading">
            <h2 id="monthly-heading">월별 성능 · {modelLabel(chartModel)}</h2>
            <Status state={monthly} label="월별 지표">
              {(data) => <Monthly metrics={data} models={models} chartModel={chartModel} monthHref={monthHref} />}
            </Status>
          </section>
        </>
      )}
    </>
  );
}
