import { useEffect } from "react";
import { apiUrl, type Meta } from "./lib/api";
import { Link, matchRoute, useLocation } from "./lib/router";
import { formatKst } from "./lib/time";
import { useApi } from "./lib/useApi";
import { parseQuery } from "./lib/urlState";
import { PageErrorBoundary, Status } from "./components/common";
import { Dashboard } from "./pages/Dashboard";
import { MonthDetail } from "./pages/MonthDetail";
import { TickerPage } from "./pages/TickerPage";

export function App() {
  const location = useLocation();
  const route = matchRoute(location.pathname);
  const query = parseQuery(location.search);
  const meta = useApi<Meta>(apiUrl("/meta"));
  const defaultRun = meta.status === "success" ? meta.data.default_run_id ?? undefined : undefined;
  const runId = query.runId ?? defaultRun;
  const metaReady = meta.status === "success" || Boolean(query.runId);
  const title =
    route.name === "eval-rows" ? `${query.month ?? "기간"} 예측 내역` : route.name === "ticker" ? `${route.code} 예측 상세` : "모델 비교";

  useEffect(() => {
    document.title = `${title} · Brier`;
  }, [title]);

  return (
    <main>
      <header>
        <h1>
          <Link to="/">Brier</Link>
        </h1>
        <p>다음 거래일 상승 확률 예측과 시점 누수 없는 검증</p>
        {meta.status === "success" && (
          <p className="source">
            {meta.data.is_synthetic && (
              <>
                <span className="badge" data-testid="dataset-badge">
                  합성 데이터
                </span>{" "}
              </>
            )}
            {meta.data.source_note}
            {meta.data.as_of && <> · 기준 시각 {formatKst(meta.data.as_of)}</>}
          </p>
        )}
      </header>

      <Status state={meta} label="메타데이터">
        {() => null}
      </Status>

      <PageErrorBoundary resetKey={location.pathname + location.search}>
        {metaReady && route.name === "dashboard" && <Dashboard runId={runId} />}
        {route.name === "eval-rows" && <MonthDetail runId={route.runId} />}
        {metaReady && route.name === "ticker" && <TickerPage code={route.code} runId={runId} />}
        {route.name === "not-found" && (
          <p className="empty" data-testid="empty-state">
            없는 화면입니다. <Link to="/">모델 비교로 이동</Link>
          </p>
        )}
      </PageErrorBoundary>

      <footer>투자 권유 아님, 검증 목적</footer>
    </main>
  );
}
