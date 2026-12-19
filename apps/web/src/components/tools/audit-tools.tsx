"use client";

import { useCallback, useRef, useState } from "react";
import { AuditReportView } from "@/components/tools/AuditReportView";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { ErrorNote, Field, Loading, Panel, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";
import type { AuditReport } from "@/lib/types";
import { useStatus } from "@/lib/useStatus";

export function WebsiteAudit() {
  const [state, run] = useRun<AuditReport>();
  const status = useStatus();
  const [maxPages, setMaxPages] = useState("");
  // The submit callback reads the latest value through a ref, so typing doesn't
  // re-create it (which would re-run the ?url= auto-start).
  const maxPagesRef = useRef("");

  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const limit = Number.parseInt(maxPagesRef.current, 10);
        const report = await api<AuditReport>("/audit", { url, max_pages: Number.isFinite(limit) ? limit : undefined });
        addRecent("website-audit", url);
        return report;
      });
    },
    [run],
  );
  const placeholder = String(status?.default_max_pages ?? 100);

  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-[1fr_9rem] sm:items-end">
        <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Audit website" />
        <Field label="Max pages">
          <input
            type="number"
            min={1}
            max={status?.max_pages_limit ?? 5000}
            inputMode="numeric"
            value={maxPages}
            placeholder={placeholder}
            onChange={(event) => {
              maxPagesRef.current = event.target.value;
              setMaxPages(event.target.value);
            }}
            className={inputClass}
          />
        </Field>
      </div>
      <p className="text-sm text-neutral-500">
        Follows links and your sitemap, up to {maxPages || placeholder} pages
        {status ? ` (at most ${status.max_pages_limit.toLocaleString()})` : ""}. Bigger crawls take longer: about a
        minute per few hundred pages, depending on the site.
      </p>
      {state.status === "loading" && <Loading label="Crawling the site…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && <AuditReportView report={state.data} />}
    </div>
  );
}

export function PageCheck() {
  const [state, run] = useRun<AuditReport>();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const report = await api<AuditReport>("/tools/page", { url });
        addRecent("page-check", url);
        return report;
      });
    },
    [run],
  );
  const page = state.status === "done" ? (state.data.pages.find((p) => !p.redirect_target) ?? state.data.pages[0]) : null;

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Check page" />
      {state.status === "loading" && <Loading label="Fetching the page…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && page && (
        <>
          <Panel title="Page facts">
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-[10rem_1fr]">
              {(
                [
                  ["URL", page.url],
                  ["HTTP status", page.status],
                  ["Title", page.title],
                  ["Meta description", page.meta_description],
                  ["H1", page.h1],
                  ["Canonical", page.canonical],
                  ["Language", page.lang],
                  ["Words (server-rendered)", page.word_count],
                  ["Structured data", page.schema_types.join(", ")],
                  ["Indexable", page.indexable ? "yes" : "no"],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="font-medium text-neutral-500">{label}</dt>
                  <dd className="break-words">{value === null || value === "" ? <span className="text-neutral-400">none</span> : value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <AuditReportView report={state.data} showPages={false} />
        </>
      )}
    </div>
  );
}
