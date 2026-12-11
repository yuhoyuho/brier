import { useCallback } from "react";
import { navigate, useLocation } from "./router";

/** Screen state stored in the URL: run, selected model, ticker filter and drill-down month. */
export type DashboardQuery = { runId?: string; model?: string; tickers?: string; month?: string };

const KEYS = ["runId", "model", "tickers", "month"] as const;

export function parseQuery(search: string): DashboardQuery {
  const params = new URLSearchParams(search);
  const query: DashboardQuery = {};
  for (const key of KEYS) {
    const value = params.get(key)?.trim();
    if (value) query[key] = value;
  }
  return query;
}

export function serializeQuery(query: DashboardQuery): string {
  const params = new URLSearchParams();
  for (const key of KEYS) {
    const value = query[key];
    if (value) params.set(key, value);
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export const href = (pathname: string, query: DashboardQuery) => `${pathname}${serializeQuery(query)}`;

/** The current URL query and a setter that keeps the path and pushes a history entry. */
export function useUrlQuery(): [DashboardQuery, (patch: Partial<DashboardQuery>) => void] {
  const location = useLocation();
  const query = parseQuery(location.search);
  const update = useCallback(
    (patch: Partial<DashboardQuery>) =>
      navigate(href(window.location.pathname, { ...parseQuery(window.location.search), ...patch })),
    [],
  );
  return [query, update];
}
