import { useState } from "react";
import { apiUrl, formatBrier, formatDelta, type EvalRows } from "../lib/api";
import { Link } from "../lib/router";
import { formatTradeDate } from "../lib/time";
import { useApi } from "../lib/useApi";
import { href, useUrlQuery } from "../lib/urlState";
import { EXCLUSION_LABELS, Status, modelLabel, statusLabel } from "../components/common";

const percent = (value: number | null) => (value === null ? "—" : `${(value * 100).toFixed(1)}%`);
const score = (value: number | null) => (value === null ? "—" : value.toFixed(4));

/** `/runs/:runId/eval-rows?month=&model=&tickers=`: the rows behind one month of the chart. */
export function MonthDetail({ runId }: { runId: string }) {
  const [query] = useUrlQuery();
  const [includeExcluded, setIncludeExcluded] = useState(false);
  const [sort, setSort] = useState<"date" | "delta">("date");
  const detail = useApi<EvalRows>(
    apiUrl(`/runs/${runId}/eval-rows`, {
      month: query.month,
      model: query.model,
      tickers: query.tickers,
      include_excluded: includeExcluded ? "true" : undefined,
      sort,
      page_size: "500",
    }),
  );
  const back = href("/", { runId, model: query.model, tickers: query.tickers });

  return (
    <section aria-labelledby="month-heading">
      <p>
        <Link to={back}>← 모델 비교로</Link>
      </p>
      <h2 id="month-heading" tabIndex={-1}>
        {query.month ?? "선택 기간"} 예측 내역 · {query.model ? modelLabel(query.model) : "학습 모델"} vs 기준 · 종목{" "}
        {query.tickers ?? "전체"}
      </h2>
      <div className="filters">
        <label>
          정렬{" "}
          <select value={sort} onChange={(event) => setSort(event.target.value as "date" | "delta")}>
            <option value="date">예측일 순</option>
            <option value="delta">차이 큰 순</option>
          </select>
        </label>
        <label>
          <input type="checkbox" checked={includeExcluded} onChange={(event) => setIncludeExcluded(event.target.checked)} />{" "}
          제외 행 보기
        </label>
      </div>
      <Status state={detail} label="월별 예측 내역">
        {(data) => {
          const model = data.summary.model;
          return (
            <>
              <p className="muted">{data.query.model_version_summary}</p>
              <div className="card" data-testid="month-summary">
                {data.summary.n === 0 ? (
                  <p className="empty">이 조건에 평가 가능한 표본이 없습니다.</p>
                ) : (
                  <p>
                    {modelLabel(model)} <strong data-testid="brier">{formatBrier(data.summary.brier ?? 0)}</strong> · 기준{" "}
                    {data.summary.baseline_brier === null ? "—" : formatBrier(data.summary.baseline_brier)} · 차이{" "}
                    {formatDelta(data.summary.delta_vs_baseline)} · n=
                    <span data-testid="sample-count">{data.summary.n}</span>
                    {data.summary.low_sample && <span className="badge-warn"> 표본 부족</span>}
                  </p>
                )}
              </div>
              <table>
                <caption>
                  평가 행 {data.rows.length}건 (전체 {data.page.total}건)
                </caption>
                <thead>
                  <tr>
                    <th scope="col">예측일</th>
                    <th scope="col">종목</th>
                    <th scope="col">기준일</th>
                    <th scope="col">목표일</th>
                    <th scope="col">p({modelLabel(model)})</th>
                    <th scope="col">p(기준)</th>
                    <th scope="col">실제</th>
                    <th scope="col">(p−y)² 모델</th>
                    <th scope="col">(p−y)² 기준</th>
                    <th scope="col">차이</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <tr
                      key={`${row.ticker_code}-${row.prediction_date}`}
                      data-testid={`eval-row-${row.ticker_code}-${row.prediction_date}`}
                      className={row.eligible ? undefined : "excluded"}
                    >
                      <th scope="row">{formatTradeDate(row.prediction_date)}</th>
                      <td>{row.ticker_code}</td>
                      <td>{formatTradeDate(row.base_date)}</td>
                      <td>{formatTradeDate(row.target_date)}</td>
                      <td>{percent(row.p_model)}</td>
                      <td>{percent(row.p_baseline)}</td>
                      <td>
                        {row.eligible
                          ? statusLabel(row.display_status, row.y)
                          : `제외: ${EXCLUSION_LABELS[row.exclusion_reason ?? ""] ?? row.exclusion_reason}`}
                      </td>
                      <td>{score(row.sq_err_model)}</td>
                      <td>{score(row.sq_err_baseline)}</td>
                      <td>{row.delta === null ? "—" : formatDelta(row.delta)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          );
        }}
      </Status>
    </section>
  );
}
