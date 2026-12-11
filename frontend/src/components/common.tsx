import { Component, type ReactNode } from "react";
import type { ApiState } from "../lib/useApi";

export const MODEL_LABELS: Record<string, string> = {
  baseline: "기준 모델",
  logreg: "로지스틱 회귀",
  lgbm: "LightGBM",
};

export const EXCLUSION_LABELS: Record<string, string> = {
  pending: "미확정",
  confirmed_after_cutoff: "컷오프 후 확정",
  missing_model_prediction: "모델 예측 누락",
  void_missing: "시세 누락",
  void_non_trading: "비거래일",
  void_corporate_action: "기업 행위",
};

export const modelLabel = (key: string) => MODEL_LABELS[key] ?? key;

/** The model the charts and detail views follow when the URL does not name one. */
export function defaultModel(registered: string[]): string | undefined {
  if (registered.includes("lgbm")) return "lgbm";
  return registered.find((key) => key !== "baseline") ?? registered[0];
}

/**
 * Models to request: all registered ones without a model filter, otherwise the baseline plus the
 * selected model. The model filter chooses columns; the common sample is always the run's.
 */
export function requestModels(registered: string[], selected: string | undefined): string[] {
  if (!selected) return registered;
  return registered.filter((key) => key === selected || key === "baseline");
}

export function statusLabel(displayStatus: string, y: number | null): string {
  if (displayStatus === "confirmed") return y === 1 ? "상승" : "비상승";
  if (displayStatus === "pending") return "미확정";
  return "무효";
}

export function Status<T>({ state, label, children }: { state: ApiState<T>; label: string; children: (data: T) => ReactNode }) {
  if (state.status === "success") return <>{children(state.data)}</>;
  if (state.status === "error") {
    return (
      <p role="alert" className="error" data-testid="error-state">
        {label} 조회 실패: {state.error.message}
      </p>
    );
  }
  if (state.status === "loading") {
    return (
      <p className="muted" data-testid="loading-state" role="status" aria-busy="true">
        {label} 불러오는 중…
      </p>
    );
  }
  return null;
}

/** Keeps the header and synthetic badge on screen when a page fails to render. Resets on navigation. */
export class PageErrorBoundary extends Component<{ resetKey: string; children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(previous: { resetKey: string }) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (this.state.error) {
      return (
        <p role="alert" className="error" data-testid="error-state">
          화면 표시 실패: {this.state.error.message}
        </p>
      );
    }
    return this.props.children;
  }
}
