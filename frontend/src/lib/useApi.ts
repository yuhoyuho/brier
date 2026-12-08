import { useEffect, useState } from "react";
import { fetchJson } from "./api";

export type ApiState<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; error: Error }
  | { status: "success"; data: T };

/**
 * Fetch `url` (null = wait). The URL is the cache key: it carries every filter, and a response
 * for an older URL is discarded, so a slow earlier request never overwrites a newer result.
 */
export function useApi<T>(url: string | null): ApiState<T> {
  const [state, setState] = useState<{ url: string | null; value: ApiState<T> }>({
    url: null,
    value: { status: "idle" },
  });

  useEffect(() => {
    if (url === null) return;
    const controller = new AbortController();
    setState({ url, value: { status: "loading" } });
    fetchJson<T>(url, controller.signal).then(
      (data) => setState({ url, value: { status: "success", data } }),
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setState({ url, value: { status: "error", error: error instanceof Error ? error : new Error(String(error)) } });
      },
    );
    return () => controller.abort();
  }, [url]);

  if (url === null) return { status: "idle" };
  return state.url === url ? state.value : { status: "loading" };
}
