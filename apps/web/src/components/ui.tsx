// Presentational primitives. Styling is deliberately plain so it is easy to replace.

import type { ReactNode } from "react";
import type { CrawlerRow, Severity } from "@/lib/types";

export function Panel({ title, children, actions }: { title?: ReactNode; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-lg font-semibold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

const SEVERITY_STYLES: Record<Severity, string> = {
  error: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
  warning: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  notice: "bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200",
};

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: Severity | "neutral" | "good" }) {
  const style =
    tone === "neutral"
      ? "bg-neutral-100 text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300"
      : tone === "good"
        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
        : SEVERITY_STYLES[tone];
  return <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium ${style}`}>{children}</span>;
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
      {message}
    </p>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <p className="animate-pulse text-sm text-neutral-500" aria-live="polite">
      {label}
    </p>
  );
}

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: Severity }) {
  const color = tone === "error" ? "text-red-700" : tone === "warning" ? "text-amber-700" : tone === "notice" ? "text-sky-700" : "";
  return (
    <div className="rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
      <div className={`text-2xl font-semibold ${color}`}>{value}</div>
      <div className="text-xs text-neutral-500">{label}</div>
    </div>
  );
}

const PURPOSE: Record<string, string> = {
  search: "Search / citations",
  user: "Fetches on user request",
  training: "Model training",
};

export function CrawlerTable({ rows }: { rows: CrawlerRow[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase text-neutral-500">
          <tr>
            <th className="py-2 pr-3">Crawler</th>
            <th className="py-2 pr-3">Operator</th>
            <th className="py-2 pr-3">Used for</th>
            <th className="py-2 pr-3">Access</th>
            <th className="py-2">Matching rule</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.agent} className="border-t border-neutral-100 dark:border-neutral-800">
              <td className="py-2 pr-3 font-mono">{row.agent}</td>
              <td className="py-2 pr-3">{row.operator}</td>
              <td className="py-2 pr-3">{row.purpose ? PURPOSE[row.purpose] : "-"}</td>
              <td className="py-2 pr-3">
                {row.allowed === null ? (
                  <Badge>unknown</Badge>
                ) : row.allowed ? (
                  <Badge tone="good">allowed</Badge>
                ) : (
                  <Badge tone={row.purpose === "training" ? "notice" : "error"}>blocked</Badge>
                )}
              </td>
              <td className="py-2 font-mono text-xs">
                {row.matched_rule ?? "-"}
                {row.line ? <span className="text-neutral-400"> (line {row.line})</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-neutral-500">{hint}</span>}
    </label>
  );
}

export const inputClass =
  "w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm outline-none focus:border-neutral-900 dark:border-neutral-700 dark:bg-neutral-950 dark:focus:border-neutral-300";

export const buttonClass =
  "rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-700 disabled:opacity-50 dark:bg-white dark:text-neutral-900 dark:hover:bg-neutral-200";

export const secondaryButtonClass =
  "rounded-md border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800";
