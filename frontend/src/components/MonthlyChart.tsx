import { useEffect, useRef } from "react";
import { LineChart, type LineSeriesOption } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { formatBrier, type MetricGroup } from "../lib/api";
import { modelLabel } from "./common";

echarts.use([LineChart, GridComponent, LegendComponent, MarkLineComponent, MarkPointComponent, TooltipComponent, CanvasRenderer]);

type ChartWindow = Window & { __brier_charts?: Record<string, echarts.ECharts> };

/** Month points as `[YYYY-MM, brier]`, read straight from the API groups. */
export function seriesData(groups: MetricGroup[], model: string): [string, number][] {
  return groups.flatMap((group) => {
    const metric = group.models[model];
    return metric ? [[group.key, metric.brier] as [string, number]] : [];
  });
}

/** Monthly Brier of the selected model against the baseline; a point click opens that month. */
export function MonthlyChart({
  groups,
  model,
  onSelectMonth,
}: {
  groups: MetricGroup[];
  model: string;
  onSelectMonth: (month: string) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const select = useRef(onSelectMonth);
  select.current = onSelectMonth;

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const chart = echarts.init(element, undefined, { renderer: "canvas" });
    if (import.meta.env.VITE_BRIER_E2E === "1") {
      const target = window as ChartWindow;
      target.__brier_charts = { ...target.__brier_charts, monthly: chart };
    }
    chart.on("click", (params) => {
      const datum = params.data as [string, number] | undefined;
      if (params.componentType === "series" && Array.isArray(datum)) select.current(datum[0]);
      else if (params.componentType === "xAxis" && typeof params.value === "string") select.current(params.value);
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(element);
    return () => {
      observer.disconnect();
      const target = window as ChartWindow;
      if (target.__brier_charts?.monthly === chart) delete target.__brier_charts.monthly;
      chart.dispose();
    };
  }, []);

  useEffect(() => {
    const element = container.current;
    const chart = element ? echarts.getInstanceByDom(element) : undefined;
    if (!chart) return;
    const worse = new Set(groups.filter((group) => group.worse_than_baseline[model]).map((group) => group.key));
    const points = seriesData(groups, model);
    const series: LineSeriesOption[] = [
      {
        id: model,
        name: modelLabel(model),
        type: "line",
        data: points,
        symbolSize: 9,
        z: 3,
        markLine: {
          silent: true,
          symbol: "none",
          label: { position: "insideEndTop", formatter: "0.25 (항상 50%)" },
          lineStyle: { type: "dotted", color: "#8c959f" },
          data: [{ yAxis: 0.25 }],
        },
        // Months where the model is worse than the baseline on the same rows: red ring.
        markPoint: {
          silent: true,
          symbol: "circle",
          symbolSize: 16,
          itemStyle: { color: "rgba(0,0,0,0)", borderColor: "#cf222e", borderWidth: 2 },
          label: { show: false },
          data: points.filter(([key]) => worse.has(key)).map(([key, value]) => ({ name: key, coord: [key, value] })),
        },
      } as LineSeriesOption,
    ];
    if (model !== "baseline") {
      series.push({
        id: "baseline",
        name: modelLabel("baseline"),
        type: "line",
        data: seriesData(groups, "baseline"),
        lineStyle: { type: "dashed" },
        symbolSize: 6,
        z: 2,
      } as LineSeriesOption);
    }
    chart.setOption(
      {
        animation: false,
        grid: { left: 56, right: 24, top: 36, bottom: 32 },
        legend: { top: 0 },
        tooltip: {
          trigger: "axis",
          valueFormatter: (value: unknown) => (typeof value === "number" ? formatBrier(value) : String(value)),
        },
        xAxis: { type: "category", data: groups.map((group) => group.key), triggerEvent: true },
        yAxis: { type: "value", scale: true, name: "Brier" },
        series,
      },
      { notMerge: true },
    );
  }, [groups, model]);

  return (
    <div
      ref={container}
      data-testid="monthly-chart"
      role="img"
      aria-label={`${modelLabel(model)} 월별 Brier 차트. 같은 값은 아래 월별 표에 있습니다.`}
      style={{ width: "100%", height: 280 }}
    />
  );
}
