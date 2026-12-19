"use client";

import { useCallback, useEffect, useState } from "react";
import { AuditReportView } from "@/components/tools/AuditReportView";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { ErrorNote, Loading, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";
import type { AuditReport } from "@/lib/types";

export function WebsiteAudit() {
  const [state, run] = useRun<AuditReport>();
  const [maxPages, setMaxPages] = useState<number | null>(null);

  useEffect(() => {
    api<{ max_pages: number }>("/limits")
      .then((limits) => setMaxPages(limits.max_pages))
      .catch(() => setMaxPages(null));
  }, []);

  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const report = await api<AuditReport>("/audit", { url });
        addRecent("website-audit", url);
        return report;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Audit website" />
      <p className="text-sm text-neutral-500">
        Crawls up to {maxPages ?? "20"} pages, following links and your sitemap. For bigger sites, run{" "}
        <code>indexa audit</code> from the command line.
      </p>
      {state.status === "loading" && <Loading label="Crawling the site. This usually takes 5–30 seconds…" />}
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
