import { apiUrl, type RunDetail, type TickerPredictions } from "../lib/api";
import { Link } from "../lib/router";
import { formatKst, formatTradeDate } from "../lib/time";
import { useApi } from "../lib/useApi";
import { href, useUrlQuery } from "../lib/urlState";
import { Status, defaultModel, modelLabel, statusLabel } from "../components/common";

const SKIP_LABELS: Record<string, string> = {
  data_not_available: "시세 미도착",
  insufficient_history: "이력 부족",
  insufficient_training: "학습 표본 부족",
  missing_window: "피처 창 부족",
};

/** `/tickers/:code?runId=&model=`: latest prediction and history with label states. */
export function TickerPage({ code, runId }: { code: string; runId: string | undefined }) {
  const [query, setQuery] = useUrlQuery();
  const run = useApi<RunDetail>(runId ? apiUrl(`/runs/${runId}`) : null);
  const registered = run.status === "success" ? run.data.models.map((m) => m.model_key) : [];
  const model = query.model && registered.includes(query.model) ? query.model : defaultModel(registered);
  const predictions = useApi<TickerPredictions>(
    runId && model
      ? apiUrl(`/tickers/${encodeURIComponent(code)}/predictions`, { run_id: runId, model, page_size: "50" })
      : null,
  );

  if (!runId) return <p className="empty">공개된 평가 실행이 없습니다.</p>;
  return (
    <section aria-labelledby="ticker-heading">
      <p>
        <Link to={href("/", { runId, model: query.model, tickers: code })}>← 모델 비교로</Link>
      </p>
      <h2 id="ticker-heading" tabIndex={-1}>{code} 예측 상세</h2>
      <Status state={run} label="평가 실행">
        {(detail) => (
          <div className="filters">
            <span className="muted">실행 {detail.run_version}</span>
            <label>
              모델{" "}
              <select
                data-testid="ticker-model-filter"
                value={model ?? ""}
                onChange={(event) => setQuery({ model: event.target.value || undefined })}
              >
                {registered.map((key) => (
                  <option key={key} value={key}>
                    {modelLabel(key)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
      </Status>
      <Status state={predictions} label="예측 이력">
        {(data) => (
          <>
            {data.latest && (
              <article className="card" data-testid="latest-prediction">
                <h3>최신 예측</h3>
                <p className="value">
                  상승 확률 <strong>{(data.latest.p_up * 100).toFixed(1)}%</strong>
                </p>
                <p className="muted">
                  예측 생성 {formatKst(data.latest.prediction_at)} · 사용한 최신 거래일{" "}
                  {formatTradeDate(data.latest.base_date)} · 목표 거래일 {formatTradeDate(data.latest.target_date)} · 모델{" "}
                  {data.latest.model_version} · 결과: {statusLabel(data.latest.display_status, data.latest.y)}
                </p>
                <p className="muted">
                  판정식: {formatTradeDate(data.latest.target_date)} 종가 &gt; {formatTradeDate(data.latest.base_date)} 종가
                </p>
              </article>
            )}
            {data.rows.length === 0 ? (
              <p className="empty">예측 이력이 없습니다.</p>
            ) : (
              <table>
                <caption>
                  예측 이력 (최근 {data.rows.length}건 / 전체 {data.page.total}건, 평가 기준 시각{" "}
                  {formatKst(data.query.eval_as_of)})
                </caption>
                <thead>
                  <tr>
                    <th scope="col">예측 생성 시각</th>
                    <th scope="col">기준일</th>
                    <th scope="col">목표일</th>
                    <th scope="col">{modelLabel(data.query.model)}</th>
                    <th scope="col">기준 모델</th>
                    <th scope="col">결과</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <tr key={row.prediction_date} data-testid={`prediction-row-${row.prediction_date}`}>
                      <th scope="row">{formatKst(row.prediction_at)}</th>
                      <td>{formatTradeDate(row.base_date)}</td>
                      <td>{formatTradeDate(row.target_date)}</td>
                      <td>{(row.p_up * 100).toFixed(1)}%</td>
                      <td>{row.baseline_p_up === null ? "—" : `${(row.baseline_p_up * 100).toFixed(1)}%`}</td>
                      <td data-testid="label-status">{statusLabel(row.display_status, row.y)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {data.skips.length > 0 && (
              <details>
                <summary>예측 생략 {data.skips.length}건</summary>
                <ul>
                  {data.skips.map((skip) => (
                    <li key={skip.prediction_date}>
                      {formatTradeDate(skip.prediction_date)} · {SKIP_LABELS[skip.reason] ?? skip.reason}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </>
        )}
      </Status>
    </section>
  );
}
