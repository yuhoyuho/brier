import { describe, expect, it } from "vitest";
import { formatKst, formatTradeDate, tradeMonth } from "./time";

describe("formatKst", () => {
  it("shows an offset instant in KST", () => {
    expect(formatKst("2026-12-07T16:00:00+09:00")).toBe("2026-12-07 16:00 KST");
  });

  it("crosses midnight when converting from UTC", () => {
    // 15:30 UTC is 00:30 the next day in Seoul.
    expect(formatKst("2026-12-07T15:30:00Z")).toBe("2026-12-08 00:30 KST");
  });

  it("rejects instants without an offset", () => {
    expect(() => formatKst("2026-12-07T16:00:00")).toThrow();
  });
});

describe("trade dates", () => {
  it("keeps the KST trading date and month as given", () => {
    expect(formatTradeDate("2024-02-01")).toBe("2024-02-01");
    expect(tradeMonth("2024-02-01")).toBe("2024-02");
  });

  it("rejects timestamps passed as trading dates", () => {
    expect(() => formatTradeDate("2024-02-01T00:00:00Z")).toThrow();
  });
});
