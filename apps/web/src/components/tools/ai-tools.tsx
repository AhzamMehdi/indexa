"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CopyBlock } from "@/components/CopyBlock";
import { UrlForm, rememberUrl, useRun } from "@/components/tools/shared";
import { Badge, CrawlerTable, ErrorNote, Field, Loading, Panel, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { addRecent } from "@/lib/storage";
import type { CrawlerRow, RobotsResult } from "@/lib/types";

const PURPOSE_TEXT = {
  search: "AI search: indexing that lets assistants find and cite your pages",
  user: "User requests: fetching a page when someone asks an assistant about it",
  training: "Training: collecting content to train models",
} as const;

export function AiCrawlerChecker() {
  const [state, run] = useRun<RobotsResult>();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<RobotsResult>("/tools/robots", { url });
        addRecent("ai-crawler-checker", url);
        return result;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Check AI access" />
      {state.status === "loading" && <Loading label="Reading robots.txt…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && (
        <div className="space-y-6">
          {state.data.outcome !== "ok" && (
            <Panel>
              <p className="text-sm">
                {state.data.outcome === "missing"
                  ? "This site has no robots.txt, so every AI crawler is allowed."
                  : "robots.txt could not be fetched. Well-behaved crawlers then treat the whole site as off-limits."}
              </p>
            </Panel>
          )}
          <div className="grid gap-3 sm:grid-cols-3">
            {(["search", "user", "training"] as const).map((purpose) => {
              const rows = state.data.crawlers.filter((c) => c.purpose === purpose && c.operator !== "Google" && c.operator !== "Microsoft");
              const blocked = rows.filter((c) => c.allowed === false);
              return (
                <Panel key={purpose}>
                  <p className="text-sm text-neutral-500">{PURPOSE_TEXT[purpose]}</p>
                  <p className="mt-2 text-2xl font-semibold">
                    {blocked.length === 0 ? "All allowed" : `${blocked.length} of ${rows.length} blocked`}
                  </p>
                  {blocked.length > 0 && <p className="text-sm">{blocked.map((c) => c.agent).join(", ")}</p>}
                </Panel>
              );
            })}
          </div>
          <Panel title="Every crawler">
            <CrawlerTable rows={state.data.crawlers} />
            <p className="mt-3 text-xs text-neutral-500">
              Google AI Overviews and Microsoft Copilot use the regular Googlebot and Bingbot indexes. Google-Extended
              only controls use of your content for Gemini. robots.txt is a request: it shows what you ask crawlers to
              do, not what every crawler actually does.
            </p>
          </Panel>
        </div>
      )}
    </div>
  );
}

type LlmsResult = {
  url: string;
  found: boolean;
  status: number | null;
  content_type: string | null;
  error: string | null;
  problems: string[];
  text: string | null;
};

export function LlmsTxtValidator() {
  const [state, run] = useRun<LlmsResult>();
  const submit = useCallback(
    (url: string) => {
      rememberUrl(url);
      run(async () => {
        const result = await api<LlmsResult>("/tools/llms-txt", { url });
        addRecent("llms-txt-validator", url);
        return result;
      });
    },
    [run],
  );

  return (
    <div className="space-y-6">
      <UrlForm onSubmit={submit} busy={state.status === "loading"} action="Check llms.txt" />
      <p className="text-sm text-neutral-500">
        llms.txt is a <a className="underline" href="https://llmstxt.org/" target="_blank" rel="noreferrer">proposed convention</a>,
        not a standard. AI providers haven&apos;t confirmed they use it, so treat it as a cheap experiment.
      </p>
      {state.status === "loading" && <Loading label="Fetching /llms.txt…" />}
      {state.status === "error" && <ErrorNote message={state.error} />}
      {state.status === "done" && (
        <div className="space-y-6">
          <Panel>
            {!state.data.found ? (
              <p className="text-sm">
                No llms.txt at <code>{state.data.url}</code> ({state.data.error ?? `HTTP ${state.data.status}`}). You
                can create one with the llms.txt generator.
              </p>
            ) : state.data.problems.length === 0 ? (
              <p className="text-sm">
                <Badge tone="good">valid</Badge> <code>{state.data.url}</code> follows the proposed structure.
              </p>
            ) : (
              <ul className="list-disc space-y-1 pl-5 text-sm text-amber-800 dark:text-amber-300">
                {state.data.problems.map((problem) => (
                  <li key={problem}>llms.txt {problem}.</li>
                ))}
              </ul>
            )}
          </Panel>
          {state.data.found && state.data.text && <CopyBlock label="Current file" text={state.data.text} />}
        </div>
      )}
    </div>
  );
}

type Section = { name: string; links: string };

function toLinks(lines: string): string[] {
  return lines
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [title, url, ...notes] = line.split("|").map((part) => part.trim());
      if (!url) return `- ${title}`;
      return `- [${title}](${url})${notes.length ? `: ${notes.join(" | ")}` : ""}`;
    });
}

export function LlmsTxtGenerator() {
  const [name, setName] = useState("Example Co");
  const [summary, setSummary] = useState("Example Co makes accounting software for small shops in India.");
  const [details, setDetails] = useState("");
  const [sections, setSections] = useState<Section[]>([
    { name: "Docs", links: "Getting started | https://example.com/docs/start | Set up an account in five minutes\nPricing | https://example.com/pricing" },
    { name: "Optional", links: "Blog | https://example.com/blog" },
  ]);

  const output = useMemo(() => {
    const parts = [`# ${name.trim() || "Site name"}`];
    if (summary.trim()) parts.push(`> ${summary.trim()}`);
    if (details.trim()) parts.push(details.trim());
    for (const section of sections) {
      const links = toLinks(section.links);
      if (section.name.trim() && links.length) parts.push(`## ${section.name.trim()}\n\n${links.join("\n")}`);
    }
    return parts.join("\n\n") + "\n";
  }, [name, summary, details, sections]);

  function update(index: number, patch: Partial<Section>) {
    setSections((current) => current.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Field label="Site or project name">
          <input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
        </Field>
        <Field label="One-line summary" hint="Shown as a blockquote; say what you do and for whom.">
          <input value={summary} onChange={(e) => setSummary(e.target.value)} className={inputClass} />
        </Field>
        <Field label="More detail (optional)">
          <textarea value={details} onChange={(e) => setDetails(e.target.value)} rows={3} className={inputClass} />
        </Field>
        {sections.map((section, index) => (
          <div key={index} className="space-y-2 rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
            <div className="flex gap-2">
              <input
                value={section.name}
                onChange={(e) => update(index, { name: e.target.value })}
                placeholder="Section name"
                className={inputClass}
                aria-label="Section name"
              />
              <button type="button" className={secondaryButtonClass} onClick={() => setSections((s) => s.filter((_, i) => i !== index))}>
                Remove
              </button>
            </div>
            <textarea
              value={section.links}
              onChange={(e) => update(index, { links: e.target.value })}
              rows={4}
              className={`${inputClass} font-mono`}
              aria-label="Links"
            />
            <p className="text-xs text-neutral-500">One link per line: Title | URL | optional note.</p>
          </div>
        ))}
        <button type="button" className={secondaryButtonClass} onClick={() => setSections((s) => [...s, { name: "", links: "" }])}>
          Add section
        </button>
        <p className="text-xs text-neutral-500">
          By convention, a section named &ldquo;Optional&rdquo; holds links that can be skipped when context is short.
        </p>
      </div>
      <CopyBlock label="llms.txt" text={output} filename="llms.txt" />
    </div>
  );
}

type Choice = "allow" | "block";

export function AiRobotsGenerator() {
  const [crawlers, setCrawlers] = useState<CrawlerRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [choices, setChoices] = useState<Record<string, Choice>>({});

  useEffect(() => {
    api<CrawlerRow[]>("/crawlers")
      .then((rows) => setCrawlers(rows.filter((row) => row.agent !== "Googlebot" && row.agent !== "Bingbot")))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  function preset(block: (row: CrawlerRow) => boolean) {
    if (!crawlers) return;
    setChoices(Object.fromEntries(crawlers.map((row) => [row.agent, block(row) ? "block" : "allow"])));
  }

  const blocked = (crawlers ?? []).filter((row) => choices[row.agent] === "block");
  const output = blocked.length
    ? ["# AI crawlers blocked from the whole site", ...blocked.map((row) => `\nUser-agent: ${row.agent}\nDisallow: /`)].join("\n") + "\n"
    : "# Every AI crawler is allowed: no rules are needed.\n";

  if (error) return <ErrorNote message={error} />;
  if (!crawlers) return <Loading label="Loading crawler list…" />;

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          <button type="button" className={secondaryButtonClass} onClick={() => preset(() => false)}>
            Allow all
          </button>
          <button type="button" className={secondaryButtonClass} onClick={() => preset((row) => row.purpose === "training")}>
            Block training only
          </button>
          <button type="button" className={secondaryButtonClass} onClick={() => preset(() => true)}>
            Block all AI
          </button>
        </div>
        <table className="w-full text-left text-sm">
          <tbody>
            {crawlers.map((row) => (
              <tr key={row.agent} className="border-t border-neutral-100 dark:border-neutral-800">
                <td className="py-2 pr-3">
                  <div className="font-mono">{row.agent}</div>
                  <div className="text-xs text-neutral-500">
                    {row.operator} · {row.note}
                  </div>
                </td>
                <td className="py-2 text-right">
                  <select
                    value={choices[row.agent] ?? "allow"}
                    onChange={(e) => setChoices((c) => ({ ...c, [row.agent]: e.target.value as Choice }))}
                    className={`${inputClass} w-32`}
                    aria-label={`${row.agent} access`}
                  >
                    <option value="allow">Allow</option>
                    <option value="block">Block</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-3">
        <CopyBlock label="Add to robots.txt" text={output} />
        <p className="text-sm text-neutral-500">
          Allowed crawlers get no group of their own on purpose. A crawler-specific group <em>replaces</em> your{" "}
          <code>User-agent: *</code> rules for that crawler, so an explicit <code>Allow: /</code> would also lift
          your other restrictions. If your robots.txt already has a group for one of these crawlers, merge the rules
          into it.
        </p>
      </div>
    </div>
  );
}
