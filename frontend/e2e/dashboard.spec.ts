import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

type ModelMetric = { brier: number; n: number };
type Group = {
  key: string;
  n: number;
  models: Record<string, ModelMetric>;
  worse_than_baseline?: Record<string, boolean>;
};
type Metrics = {
  query: { run_id: string };
  n_eligible: number;
  groups: Group[];
};
type Meta = { dataset: string };
type EvalRows = { summary: { brier: number; n: number } };
type History = { rows: { prediction_date: string; display_status: string }[] };

const brier = (value: number) => value.toFixed(4);

function requiredEnv(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`./scripts/verify.sh full에서 제공하는 ${name} 값이 필요해`);
  return value;
}

async function get<T>(request: APIRequestContext, path: string, params: Record<string, string | number> = {}) {
  const response = await request.get(`/api/v1${path}`, { params });
  expect(response.ok(), `GET ${path}`).toBeTruthy();
  return (await response.json()) as T;
}

async function assertOverall(page: Page, group: Group, model: string) {
  const expected = group.models[model];
  expect(expected.n).toBe(group.n);
  const card = page.getByTestId(`model-card-${model}`);
  const row = page.getByTestId(`model-row-${model}`);
  for (const element of [card, row]) {
    await expect(element.getByTestId("brier")).toHaveText(brier(expected.brier));
    await expect(element.getByTestId("sample-count")).toHaveText(String(expected.n));
  }
}

async function expectSynthetic(page: Page) {
  await expect(page.getByTestId("dataset-badge")).toHaveText("합성 데이터");
}

test("합성 배치와 손계산한 기준 모델 지표가 카드와 표에 표시된다", async ({ page, request }) => {
  const batchRun = requiredEnv("BRIER_VERIFY_BATCH_RUN_ID");
  const meta = await get<Meta>(request, "/meta");
  expect(meta.dataset).toBe("synthetic");

  await page.goto(`/?runId=${batchRun}`);
  await expectSynthetic(page);
  const overall = await get<Metrics>(request, `/runs/${batchRun}/metrics`, {
    group_by: "overall",
  });
  expect(overall.query.run_id).toBe(batchRun);
  expect(overall.n_eligible).toBeGreaterThan(0);
  await assertOverall(page, overall.groups[0], "baseline");

  const oracleRun = readFileSync(join(requiredEnv("BRIER_VERIFY_LOG_DIR"), "oracle-run-id"), "utf8").trim();
  expect(oracleRun).toBeTruthy();
  await page.goto(`/?runId=${oracleRun}`);
  await expectSynthetic(page);
  await assertOverall(
    page,
    { key: "overall", n: 4, models: { baseline: { brier: 0.3375, n: 4 } } },
    "baseline",
  );
});

test("모델·종목 필터를 월 상세와 예측 이력까지 검증한다 @comparison", async ({
  page,
  request,
}) => {
  const run = requiredEnv("BRIER_VERIFY_BATCH_RUN_ID");
  const model = "logreg";
  const ticker = "SYN001";
  const path = `/runs/${run}/metrics`;
  const filters = { tickers: ticker, models: model };

  await page.goto(`/?runId=${run}`);
  await expect(page.getByTestId("model-row-lgbm")).toBeVisible();
  await page.getByTestId("model-filter").selectOption(model);
  const overallRequest = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === `/api/v1${path}` &&
      url.searchParams.get("group_by") === "overall" &&
      url.searchParams.get("tickers") === ticker &&
      url.searchParams.get("models")?.split(",").includes(model) === true &&
      response.ok()
    );
  });
  await page.getByTestId("ticker-filter").selectOption(ticker);
  await overallRequest;
  await expect(page).toHaveURL((url) =>
    url.searchParams.get("runId") === run &&
    url.searchParams.get("model") === model &&
    url.searchParams.get("tickers") === ticker
  );

  const overall = await get<Metrics>(request, path, { ...filters, group_by: "overall" });
  const monthly = await get<Metrics>(request, path, { ...filters, group_by: "month" });
  expect(overall.query.run_id).toBe(run);
  expect(monthly.query.run_id).toBe(run);
  expect(overall.n_eligible).toBeGreaterThan(0);
  await assertOverall(page, overall.groups[0], model);

  for (const group of monthly.groups) {
    const row = page.getByTestId(`month-row-${group.key}-${model}`);
    await expect(row.getByTestId("brier")).toHaveText(brier(group.models[model].brier));
    await expect(row.getByTestId("sample-count")).toHaveText(String(group.n));
  }

  const worse = monthly.groups.find((group) => group.worse_than_baseline?.[model]);
  if (!worse) throw new Error("합성 검증 설정에 SYN001의 기준 모델 대비 열세 월이 필요해");
  const month = worse.key;
  const expected = worse.models[model];

  const chart = page.getByTestId("monthly-chart");
  await expect(chart).toBeVisible();
  const point = await chart.evaluate((_element, { month, model }) => {
    const chartWindow = window as Window & {
      __brier_charts?: {
        monthly: {
          getOption(): { series: { id: string; data: [string, number][] }[] };
          convertToPixel(
            finder: { seriesIndex: number },
            value: [string, number],
          ): [number, number];
        };
      };
    };
    const instance = chartWindow.__brier_charts?.monthly;
    if (!instance) throw new Error("월별 차트가 준비되지 않았어");
    const series = instance.getOption().series;
    const index = series.findIndex((entry) => entry.id === model);
    const datum = series[index]?.data.find(([key]) => key === month);
    if (!datum) throw new Error(`차트 데이터 없음: ${month}/${model}`);
    const [x, y] = instance.convertToPixel({ seriesIndex: index }, datum);
    return { x, y, value: datum[1] };
  }, { month, model });

  expect(point.value).toBeCloseTo(expected.brier, 9);
  await chart.click({ position: { x: point.x, y: point.y } });
  await expect(page).toHaveURL((url) =>
    url.pathname === `/runs/${run}/eval-rows` &&
    url.searchParams.get("month") === month &&
    url.searchParams.get("model") === model &&
    url.searchParams.get("tickers") === ticker
  );

  const detail = await get<EvalRows>(request, `/runs/${run}/eval-rows`, {
    month, model, tickers: ticker,
  });
  expect(detail.summary.n).toBe(expected.n);
  expect(detail.summary.brier).toBeCloseTo(expected.brier, 9);
  const summary = page.getByTestId("month-summary");
  await expect(summary.getByTestId("sample-count")).toHaveText(String(expected.n));
  await expect(summary.getByTestId("brier")).toHaveText(brier(expected.brier));
  await expectSynthetic(page);

  const history = await get<History>(request, `/tickers/${ticker}/predictions`, {
    run_id: run, model, page_size: 10,
  });
  const pending = history.rows.find((row) => row.display_status === "pending");
  if (!pending) throw new Error("합성 실행에 미확정 이력 행이 필요해");
  await page.goto(`/tickers/${ticker}?runId=${run}&model=${model}`);
  await expect(page.getByTestId(`prediction-row-${pending.prediction_date}`)).toContainText("미확정");
  await expectSynthetic(page);
});
