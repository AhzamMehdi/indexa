"use client";

import { useState } from "react";
import { CrawlerTable, Panel, Stat, Badge, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";
import type { AuditReport, Finding, Severity } from "@/lib/types";

const ORDER: Severity[] = ["error", "warning", "notice"];
const HEADINGS: Record<Severity, string> = { error: "Errors", warning: "Warnings", notice: "Notices" };

function groupByRule(findings: Finding[]): [string, Finding[]][] {
  const groups = new Map<string, Finding[]>();
  for (const finding of findings) groups.set(finding.rule_id, [...(groups.get(finding.rule_id) ?? []), finding]);
  return [...groups.entries()];
}

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

export function AuditReportView({ report, showPages = true }: { report: AuditReport; showPages?: boolean }) {
  const [markdownError, setMarkdownError] = useState<string | null>(null);
  const { summary } = report;
  const crawlers = [...report.robots.search_crawlers, ...report.robots.ai_crawlers];
  const blocked = crawlers.filter((c) => c.allowed === false);
  const stem = `audit-${report.site.site_id}`;

  async function downloadMarkdown() {
    setMarkdownError(null);
    try {
      download(`${stem}.md`, await api<string>("/render/markdown", report), "text/markdown");
    } catch (error) {
      setMarkdownError(error instanceof Error ? error.message : String(error));
    }
  }

  return (
    <div className="space-y-6">
      <Panel
        title={`Results for ${report.site.host}`}
        actions={
          <div className="flex gap-2">
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() => download(`${stem}.json`, JSON.stringify(report, null, 2), "application/json")}
            >
              Download JSON
            </button>
            <button type="button" className={secondaryButtonClass} onClick={downloadMarkdown}>
              Download Markdown
            </button>
          </div>
        }
      >
        {markdownError && <p className="mb-3 text-sm text-red-700">{markdownError}</p>}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <Stat label="URLs checked" value={summary.pages_crawled} />
          <Stat label="Indexable pages" value={summary.indexable_pages} />
          <Stat label="Errors" value={summary.findings.error} tone="error" />
          <Stat label="Warnings" value={summary.findings.warning} tone="warning" />
          <Stat label="Notices" value={summary.findings.notice} tone="notice" />
        </div>
        {summary.truncated && (
          <p className="mt-3 text-sm text-neutral-500">
            The crawl stopped at {report.provenance.settings.max_pages} pages, so site-wide checks cover only those
            pages. Raise “Max pages” to check more.
          </p>
        )}
      </Panel>

      {report.findings.length === 0 && (
        <Panel>
          <p>No issues found by the deterministic checks.</p>
        </Panel>
      )}

      {ORDER.map((severity) => {
        const findings = report.findings.filter((f) => f.severity === severity);
        if (findings.length === 0) return null;
        return (
          <Panel key={severity} title={`${HEADINGS[severity]} (${findings.length})`}>
            <div className="divide-y divide-neutral-100 dark:divide-neutral-800">
              {groupByRule(findings).map(([ruleId, group]) => (
                <details key={ruleId} className="py-3">
                  <summary className="flex cursor-pointer flex-wrap items-center gap-2">
                    <Badge tone={severity}>{group.length}</Badge>
                    <span className="font-medium">{group[0].title}</span>
                    <code className="text-xs text-neutral-400">{ruleId}</code>
                  </summary>
                  <div className="mt-3 space-y-3 pl-2 text-sm">
                    <p>
                      <span className="font-medium">Suggested fix:</span> {group[0].recommendation}
                    </p>
                    <ul className="space-y-2">
                      {group.slice(0, 50).map((finding) => (
                        <li key={finding.fingerprint}>
                          {finding.url ? (
                            <a href={finding.url} target="_blank" rel="noreferrer nofollow" className="break-all font-mono text-xs underline">
                              {finding.url}
                            </a>
                          ) : (
                            <span className="text-xs text-neutral-500">site-wide</span>
                          )}
                          <p className="text-neutral-600 dark:text-neutral-400">{finding.message}</p>
                        </li>
                      ))}
                    </ul>
                    {group.length > 50 && <p className="text-neutral-500">…and {group.length - 50} more in the JSON download.</p>}
                  </div>
                </details>
              ))}
            </div>
          </Panel>
        );
      })}

      <Panel title="Crawler access to this URL">
        {report.robots.outcome === "ok" ? (
          <>
            <p className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
              {blocked.length === 0
                ? "robots.txt lets every tracked search and AI crawler reach this URL."
                : `robots.txt blocks ${blocked.map((c) => c.agent).join(", ")}.`}
            </p>
            <CrawlerTable rows={crawlers} />
          </>
        ) : (
          <p className="text-sm">
            robots.txt is {report.robots.outcome}
            {report.robots.status ? ` (HTTP ${report.robots.status})` : ""}.{" "}
            {report.robots.outcome === "missing" ? "All crawlers may access every URL." : ""}
          </p>
        )}
      </Panel>

      {showPages && report.pages.length > 0 && (
        <Panel title="Pages">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-neutral-500">
                <tr>
                  <th className="py-2 pr-3">URL</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Title</th>
                  <th className="py-2 pr-3">Words</th>
                  <th className="py-2">Indexable</th>
                </tr>
              </thead>
              <tbody>
                {report.pages.map((page) => (
                  <tr key={page.url} className="border-t border-neutral-100 align-top dark:border-neutral-800">
                    <td className="max-w-xs break-all py-2 pr-3 font-mono text-xs">{page.url}</td>
                    <td className="py-2 pr-3">
                      {page.blocked_by_robots ? "robots.txt" : page.redirect_target ? `${page.status} →` : (page.status ?? page.error ?? "-")}
                    </td>
                    <td className="py-2 pr-3">{page.title ?? "-"}</td>
                    <td className="py-2 pr-3">{page.word_count ?? "-"}</td>
                    <td className="py-2">{page.indexable ? "yes" : "no"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
