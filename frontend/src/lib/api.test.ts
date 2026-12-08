import { describe, expect, it } from "vitest";
import { apiUrl, formatBrier, formatDelta } from "./api";
import { parseQuery, serializeQuery } from "./urlState";

describe("apiUrl", () => {
  it("orders parameters and drops empty values so equal filters give equal keys", () => {
    expect(apiUrl("/runs/r/metrics", { tickers: "SYN001", group_by: "month", models: undefined })).toBe(
      "/api/v1/runs/r/metrics?group_by=month&tickers=SYN001",
    );
    expect(apiUrl("/meta")).toBe("/api/v1/meta");
  });
});

describe("formatting", () => {
  it("rounds Brier to four places only for display", () => {
    expect(formatBrier(0.3375)).toBe("0.3375");
    expect(formatBrier(0.36666666666666664)).toBe("0.3667");
    expect(formatDelta(0.0123)).toBe("+0.0123");
    expect(formatDelta(-0.05)).toBe("-0.0500");
    expect(formatDelta(null)).toBe("—");
  });
});

describe("URL state", () => {
  it("round-trips runId, model and tickers and ignores other keys", () => {
    const query = parseQuery("?runId=abc&model=logreg&tickers=SYN001&x=1");
    expect(query).toEqual({ runId: "abc", model: "logreg", tickers: "SYN001" });
    expect(serializeQuery(query)).toBe("?runId=abc&model=logreg&tickers=SYN001");
    expect(serializeQuery({})).toBe("");
  });
});
