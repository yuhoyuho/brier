import { useCallback, useEffect, useState } from "react";

/** Dashboard state stored in the URL: `runId`, `model` and `tickers`. */
export type DashboardQuery = { runId?: string; model?: string; tickers?: string };

const KEYS = ["runId", "model", "tickers"] as const;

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

export function useUrlQuery(): [DashboardQuery, (patch: Partial<DashboardQuery>) => void] {
  const [query, setQuery] = useState(() => parseQuery(window.location.search));

  useEffect(() => {
    const onPop = () => setQuery(parseQuery(window.location.search));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const update = useCallback(
    (patch: Partial<DashboardQuery>) => {
      const next = { ...query, ...patch };
      window.history.pushState(null, "", `${window.location.pathname}${serializeQuery(next)}`);
      setQuery(next);
    },
    [query],
  );

  return [query, update];
}
