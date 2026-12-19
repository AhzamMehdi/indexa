"use client";

import { useCallback, useState } from "react";
import { CopyBlock } from "@/components/CopyBlock";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { Badge, CrawlerTable, ErrorNote, Field, Loading, Panel, buttonClass, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";
import type { RobotsResult } from "@/lib/types";

function RobotsGroups({ result }: { result: RobotsResult }) {
  if (result.groups.length === 0) return <p className="text-sm text-neutral-500">No user-agent groups.</p>;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {result.groups.map((group, index) => (
        <div key={index} className="rounded-md border border-neutral-200 p-3 text-sm dark:border-neutral-800">
          <p className="mb-2 font-mono font-medium">User-agent: {group.agents.join(", ")}</p>
          {group.rules.length === 0 ? (
            <p className="text-neutral-500">No rules (everything allowed)</p>
          ) : (
            <ul className="space-y-0.5 font-mono text-xs">
              {group.rules.map((rule) => (
                <li key={rule.line}>
                  <span className="text-neutral-400">{rule.line}:</span> {rule.directive}
                </li>
              ))}
            </ul>
          )}
          {group.crawl_delay !== null && <p className="mt-2 text-xs text-neutral-500">Crawl-delay: {group.crawl_delay}</p>}
        </div>
      ))}
    </div>
  );
}

export function RobotsChecker() {
  const [state, run] = useRun<RobotsResult>();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<RobotsResult>("/tools/robots", { url });
        addRecent("robots-checker", url);
        return result;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Check robots.txt" />
      <p className="text-sm text-neutral-500">Enter a page URL to test that page, or just the domain to test the home page.</p>
      {state.status === "loading" && <Loading label="Fetching robots.txt…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && (
        <div className="space-y-6">
          <Panel title="Status">
            <p className="text-sm">
              {state.data.outcome === "ok" && <>Found robots.txt at <code>{state.data.url}</code>.</>}
              {state.data.outcome === "missing" && <>No robots.txt (HTTP {state.data.status}). Every crawler may access every URL.</>}
              {state.data.outcome === "unreachable" && (
                <>
                  robots.txt could not be fetched ({state.data.error ?? `HTTP ${state.data.status}`}). Under RFC 9309,
                  crawlers then treat the whole site as disallowed.
                </>
              )}
            </p>
            {state.data.invalid_lines.length > 0 && (
              <p className="mt-2 text-sm text-amber-700">
                Lines crawlers can&apos;t parse: {state.data.invalid_lines.join(", ")}
              </p>
            )}
          </Panel>
          <Panel title={<>Who can reach <span className="break-all font-mono text-base">{state.data.checked_url}</span></>}>
            <CrawlerTable rows={state.data.crawlers} />
          </Panel>
          {state.data.outcome === "ok" && (
            <>
              <Panel title="Rules by user-agent">
                <RobotsGroups result={state.data} />
                {state.data.sitemaps.length > 0 && (
                  <p className="mt-3 text-sm">
                    Sitemaps: {state.data.sitemaps.map((s) => <code key={s} className="mr-2 break-all">{s}</code>)}
                  </p>
                )}
              </Panel>
              {state.data.text && <CopyBlock label="robots.txt" text={state.data.text} />}
            </>
          )}
        </div>
      )}
    </div>
  );
}

const SAMPLE = `User-agent: *
Disallow: /cart
Disallow: /search?
Allow: /search?q=help

User-agent: GPTBot
Disallow: /

Sitemap: https://example.com/sitemap.xml`;

export function RobotsTester() {
  const [robots, setRobots] = useState(SAMPLE);
  const [url, setUrl] = useState("https://example.com/search?q=help");
  const [agent, setAgent] = useState("");
  const [state, run] = useRun<RobotsResult>();

  return (
    <div className="space-y-6">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          run(() => api<RobotsResult>("/tools/robots-test", { robots_txt: robots, url, agent: agent.trim() || null }));
        }}
      >
        <Field label="robots.txt rules">
          <textarea value={robots} onChange={(e) => setRobots(e.target.value)} rows={10} className={`${inputClass} font-mono`} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="URL to test">
            <input value={url} onChange={(e) => setUrl(e.target.value)} className={inputClass} required />
          </Field>
          <Field label="Your own crawler name (optional)" hint="Every major search and AI crawler is tested automatically.">
            <input value={agent} onChange={(e) => setAgent(e.target.value)} placeholder="e.g. MyBot" className={inputClass} />
          </Field>
        </div>
        <button type="submit" className={buttonClass} disabled={state.status === "loading"}>
          Test rules
        </button>
      </form>
      <p className="text-sm text-neutral-500">
        Uses the same RFC 9309 matcher as the audit: the longest matching rule wins, <code>*</code> and <code>$</code>{" "}
        wildcards are supported, and Allow wins a tie.
      </p>
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && (
        <Panel title="Results">
          <CrawlerTable rows={state.data.crawlers} />
          {state.data.invalid_lines.length > 0 && (
            <p className="mt-3 text-sm text-amber-700">Unparseable lines: {state.data.invalid_lines.join(", ")}</p>
          )}
        </Panel>
      )}
    </div>
  );
}

type SitemapResult = {
  robots_lists_sitemaps: boolean;
  sitemaps: {
    url: string;
    source: string;
    status: number | null;
    kind: string;
    url_count: number;
    child_sitemaps: string[];
    foreign_urls: string[];
    error: string | null;
  }[];
  total_urls: number;
  sample_urls: string[];
};

export function SitemapValidator() {
  const [state, run] = useRun<SitemapResult>();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<SitemapResult>("/tools/sitemap", { url });
        addRecent("sitemap-validator", url);
        return result;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Find sitemaps" />
      {state.status === "loading" && <Loading label="Looking for sitemaps…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && (
        <div className="space-y-6">
          <Panel title="Sitemaps found">
            {!state.data.robots_lists_sitemaps && (
              <p className="mb-3 text-sm text-amber-700">
                robots.txt doesn&apos;t list a sitemap, so only <code>/sitemap.xml</code> was tried. Add a{" "}
                <code>Sitemap:</code> line to robots.txt.
              </p>
            )}
            <div className="space-y-3">
              {state.data.sitemaps.map((sitemap) => {
                const ok = sitemap.status !== null && sitemap.status < 300 && !sitemap.error;
                return (
                  <div key={sitemap.url} className="rounded-md border border-neutral-200 p-3 text-sm dark:border-neutral-800">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={ok ? "good" : "error"}>{ok ? sitemap.kind : "problem"}</Badge>
                      <code className="break-all">{sitemap.url}</code>
                      <span className="text-neutral-500">via {sitemap.source}</span>
                    </div>
                    <p className="mt-1 text-neutral-600 dark:text-neutral-400">
                      HTTP {sitemap.status ?? "-"}
                      {sitemap.kind === "sitemapindex"
                        ? ` · index of ${sitemap.child_sitemaps.length} sitemaps`
                        : ` · ${sitemap.url_count} URLs`}
                    </p>
                    {sitemap.error && <p className="mt-1 text-red-700">{sitemap.error}</p>}
                    {sitemap.foreign_urls.length > 0 && (
                      <p className="mt-1 text-amber-700">Lists URLs on another host, e.g. {sitemap.foreign_urls[0]}</p>
                    )}
                  </div>
                );
              })}
            </div>
          </Panel>
          {state.data.total_urls > 0 && (
            <Panel title={`${state.data.total_urls} URLs on this site`}>
              <ul className="space-y-0.5 font-mono text-xs">
                {state.data.sample_urls.map((u) => (
                  <li key={u} className="break-all">
                    {u}
                  </li>
                ))}
              </ul>
              {state.data.total_urls > state.data.sample_urls.length && (
                <p className="mt-2 text-sm text-neutral-500">Showing the first {state.data.sample_urls.length}.</p>
              )}
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}
