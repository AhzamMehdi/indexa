"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { Badge, ErrorNote, Field, Loading, Panel, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";
import { useStatus } from "@/lib/useStatus";

type Metric = { p75: number; unit: "ms" | "score"; category: "good" | "needs_improvement" | "poor" | "unknown" };
type PageSpeed = {
  url: string;
  strategy: string;
  lab: Record<string, number | null> | null;
  field: { source: "url" | "origin"; overall_category: string | null; metrics: Record<string, Metric> } | null;
  error: string | null;
};

const FIELD_LABELS: Record<string, string> = {
  lcp: "Largest Contentful Paint",
  inp: "Interaction to Next Paint",
  cls: "Cumulative Layout Shift",
  fcp: "First Contentful Paint",
  ttfb: "Time to First Byte",
};
const LAB_LABELS: [string, string][] = [
  ["lcp_ms", "Largest Contentful Paint"],
  ["cls", "Cumulative Layout Shift"],
  ["tbt_ms", "Total Blocking Time"],
  ["fcp_ms", "First Contentful Paint"],
  ["speed_index_ms", "Speed Index"],
];

function ms(value: number) {
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

const TONE = { good: "good", needs_improvement: "warning", poor: "error", unknown: "neutral" } as const;

export function CoreWebVitals() {
  const [strategy, setStrategy] = useState("mobile");
  const [state, run] = useRun<PageSpeed>();
  const status = useStatus();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<PageSpeed>("/tools/pagespeed", { url, strategy });
        addRecent("core-web-vitals", url);
        return result;
      });
    },
    [run, strategy],
  );

  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-[1fr_12rem] sm:items-end">
        <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Measure" />
        <Field label="Device">
          <select value={strategy} onChange={(e) => setStrategy(e.target.value)} className={inputClass}>
            <option value="mobile">Mobile</option>
            <option value="desktop">Desktop</option>
          </select>
        </Field>
      </div>
      <p className="text-sm text-neutral-500">
        Uses Google PageSpeed Insights, so your URL is sent to Google. A run takes 15–60 seconds.
        {status && !status.pagespeed_connected && (
          <>
            {" "}
            Google&apos;s shared quota often runs out:{" "}
            <Link href="/settings" className="underline">
              add your own free PageSpeed key
            </Link>{" "}
            for reliable results.
          </>
        )}
      </p>
      {state.status === "loading" && <Loading label="Running Lighthouse and reading Chrome UX Report data…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && state.data.error && <ErrorNote message={state.data.error} />}
      {state.status === "done" && !state.data.error && (
        <div className="space-y-6">
          <Panel title="Real users (Chrome UX Report, 75th percentile, last 28 days)">
            {state.data.field ? (
              <>
                {state.data.field.source === "origin" && (
                  <p className="mb-3 text-sm text-amber-700">
                    Not enough data for this URL, so these figures are for the whole site (origin).
                  </p>
                )}
                <div className="grid gap-3 sm:grid-cols-3">
                  {Object.entries(state.data.field.metrics).map(([key, metric]) => (
                    <div key={key} className="rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                      <div className="text-xs text-neutral-500">{FIELD_LABELS[key] ?? key}</div>
                      <div className="text-2xl font-semibold">{metric.unit === "score" ? metric.p75.toFixed(2) : ms(metric.p75)}</div>
                      <Badge tone={TONE[metric.category]}>{metric.category.replace("_", " ")}</Badge>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm">
                No field data: Chrome doesn&apos;t have enough real-user visits to this URL or site. Lab results are
                below.
              </p>
            )}
          </Panel>
          <Panel title="Lab test (one simulated Lighthouse load)">
            {state.data.lab && (
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                  <div className="text-xs text-neutral-500">Performance score</div>
                  <div className="text-2xl font-semibold">{state.data.lab.performance_score ?? "-"}/100</div>
                </div>
                {LAB_LABELS.map(([key, label]) => {
                  const value = state.data.lab?.[key];
                  return (
                    <div key={key} className="rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                      <div className="text-xs text-neutral-500">{label}</div>
                      <div className="text-2xl font-semibold">
                        {value === null || value === undefined ? "-" : key === "cls" ? value.toFixed(3) : ms(value)}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
            <p className="mt-3 text-xs text-neutral-500">Lab results vary between runs; real-user data is what users experience.</p>
          </Panel>
        </div>
      )}
    </div>
  );
}
