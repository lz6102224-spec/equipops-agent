import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { UiChartEvent } from "../types/protocol";

interface TelemetryChartProps {
  chart: UiChartEvent;
}

const PALETTE = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24"];

function formatShortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function TelemetryChart({ chart }: TelemetryChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || chart.series.length === 0) return;

    const instance = echarts.init(el, undefined, { renderer: "canvas" });
    instanceRef.current = instance;

    const timestamps = chart.series[0].timestamps.map(formatShortTime);
    const echartsSeries: echarts.SeriesOption[] = chart.series.map((s, idx) => {
      const color = PALETTE[idx % PALETTE.length];
      const markLineData: Array<{
        yAxis: number;
        name: string;
        lineStyle: { color: string; type: "dashed"; width: number };
        label: { formatter: string; color: string; fontSize: number };
      }> = [];

      if (s.threshold_high !== null && s.threshold_high !== undefined) {
        markLineData.push({
          yAxis: s.threshold_high,
          name: "上限阈值",
          lineStyle: { color: "#f43f5e", type: "dashed", width: 1.5 },
          label: {
            formatter: `${s.metric_label}上限 ${s.threshold_high}${s.unit}`,
            color: "#fda4af",
            fontSize: 10,
          },
        });
      }
      if (s.threshold_low !== null && s.threshold_low !== undefined && s.threshold_low > 0) {
        markLineData.push({
          yAxis: s.threshold_low,
          name: "下限阈值",
          lineStyle: { color: "#fb923c", type: "dashed", width: 1.5 },
          label: {
            formatter: `${s.metric_label}下限 ${s.threshold_low}${s.unit}`,
            color: "#fdba74",
            fontSize: 10,
          },
        });
      }

      return {
        name: `${s.metric_label} (${s.unit})`,
        type: "line",
        smooth: true,
        showSymbol: true,
        symbolSize: 5,
        yAxisIndex: idx < 2 ? idx : 0,
        lineStyle: { color, width: 2 },
        itemStyle: {
          color: (params: { dataIndex: number }) => {
            const val = s.values[params.dataIndex];
            const overHigh =
              s.threshold_high !== null &&
              s.threshold_high !== undefined &&
              val > s.threshold_high;
            const underLow =
              s.threshold_low !== null &&
              s.threshold_low !== undefined &&
              val < s.threshold_low;
            return overHigh || underLow ? "#f43f5e" : color;
          },
        },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: `${color}38` },
            { offset: 1, color: `${color}02` },
          ]),
        },
        data: s.values,
        markLine: markLineData.length > 0 ? { symbol: "none", data: markLineData } : undefined,
      };
    });

    const yAxes: echarts.YAXisComponentOption[] = chart.series.slice(0, 2).map((s, idx) => ({
      type: "value",
      name: s.unit,
      position: idx === 0 ? "left" : "right",
      nameTextStyle: { color: "#94a3b8", fontSize: 10 },
      axisLabel: { color: "#94a3b8", fontSize: 10 },
      splitLine: {
        show: idx === 0,
        lineStyle: { color: "rgba(148,163,184,0.12)" },
      },
    }));

    instance.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: "#0f172a",
        borderColor: "#334155",
        textStyle: { color: "#e2e8f0", fontSize: 12 },
      },
      legend: {
        top: 2,
        textStyle: { color: "#cbd5e1", fontSize: 11 },
      },
      grid: {
        top: 34,
        left: 44,
        right: chart.series.length > 1 ? 44 : 24,
        bottom: 26,
      },
      xAxis: {
        type: "category",
        data: timestamps,
        axisLabel: { color: "#94a3b8", fontSize: 10 },
        axisLine: { lineStyle: { color: "#334155" } },
      },
      yAxis: yAxes.length > 0 ? yAxes : { type: "value" },
      series: echartsSeries,
    });

    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(el);

    return () => {
      observer.disconnect();
      instance.dispose();
      instanceRef.current = null;
    };
  }, [chart]);

  return (
    <div className="rounded-lg border border-control-border bg-control-card/80 p-3">
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-medium text-slate-200">{chart.title}</span>
        <span className="rounded bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] text-sky-300 ring-1 ring-sky-500/30">
          Generative UI · ECharts
        </span>
      </div>
      <div ref={containerRef} className="h-56 w-full" />
    </div>
  );
}
