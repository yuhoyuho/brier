import { describe, expect, it } from "vitest";
import { defaultModel, requestModels, statusLabel } from "../components/common";
import { seriesData } from "../components/MonthlyChart";
import type { MetricGroup } from "./api";
import { matchRoute } from "./router";
import { href, parseQuery } from "./urlState";

describe("routes", () => {
  it("matches the three screens", () => {
    expect(matchRoute("/")).toEqual({ name: "dashboard" });
    expect(matchRoute("/runs/abc-1/eval-rows")).toEqual({ name: "eval-rows", runId: "abc-1" });
    expect(matchRoute("/tickers/SYN001")).toEqual({ name: "ticker", code: "SYN001" });
    expect(matchRoute("/runs/abc")).toEqual({ name: "not-found" });
  });

  it("carries month, model and tickers into the drill-down URL", () => {
    const url = href("/runs/r/eval-rows", { month: "2024-05", model: "logreg", tickers: "SYN001" });
    expect(url).toBe("/runs/r/eval-rows?model=logreg&tickers=SYN001&month=2024-05");
    expect(parseQuery(url.slice(url.indexOf("?")))).toEqual({ month: "2024-05", model: "logreg", tickers: "SYN001" });
  });
});

describe("model selection", () => {
  const registered = ["baseline", "logreg", "lgbm"];

  it("requests every model without a filter and baseline plus the choice with one", () => {
    expect(requestModels(registered, undefined)).toEqual(registered);
    expect(requestModels(registered, "logreg")).toEqual(["baseline", "logreg"]);
    expect(requestModels(registered, "baseline")).toEqual(["baseline"]);
  });

  it("follows LightGBM by default and the baseline when it is the only model", () => {
    expect(defaultModel(registered)).toBe("lgbm");
    expect(defaultModel(["baseline", "logreg"])).toBe("logreg");
    expect(defaultModel(["baseline"])).toBe("baseline");
  });

  it("labels pending rows as 미확정", () => {
    expect(statusLabel("pending", null)).toBe("미확정");
    expect(statusLabel("confirmed", 1)).toBe("상승");
    expect(statusLabel("confirmed", 0)).toBe("비상승");
  });
});

describe("chart data", () => {
  it("uses the API Brier of each month for the selected model", () => {
    const group = (key: string, brier?: number): MetricGroup => ({
      key,
      n: 20,
      low_sample: true,
      models: brier === undefined ? {} : { logreg: { model_key: "logreg", model_version_summary: "", brier, n: 20, delta_vs_baseline: 0 } },
      worse_than_baseline: {},
    });
    expect(seriesData([group("2024-01", 0.26), group("2024-02"), group("2024-03", 0.3)], "logreg")).toEqual([
      ["2024-01", 0.26],
      ["2024-03", 0.3],
    ]);
  });
});
