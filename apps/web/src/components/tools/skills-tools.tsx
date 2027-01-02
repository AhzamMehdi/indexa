"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, ErrorNote, Field, Loading, Panel, buttonClass, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";

// -- types (mirror src/indexa/skills) --------------------------------------------

type SkillField = { name: string; label: string; help: string; required: boolean };
type Skill = {
  id: string;
  version: string;
  name: string;
  summary: string;
  inputs: { id: string; description: string }[];
  fields: SkillField[];
  needs_site: boolean;
  needs_run: boolean;
  source: string;
};
type SkillEngine = { id: string; label: string; provider: string; model: string; free: boolean };
type Catalogue = { skills: Skill[]; problems: string[]; engines: SkillEngine[]; max_skills: number };
type EstimateRow = {
  skill: string;
  name: string;
  problem?: string;
  input_tokens?: number;
  expected_usd?: number;
  max_usd?: number;
  inputs?: { pages_sent?: number; findings?: { sent: number; total: number }; answers?: { sent: number; total: number } };
};
type Prepared = {
  id: string;
  estimate: {
    engine: { id: string; label: string; model: string };
    skills: EstimateRow[];
    runnable: number;
    expected_usd: number;
    max_usd: number;
    rates_known: boolean;
    free: boolean;
    note: string;
  };
  suggested_budget_usd: number;
};
type ViewNode =
  | { type: "text"; label: string | null; text: string }
  | { type: "value"; label: string | null; text: string }
  | { type: "list"; label: string | null; items: string[] }
  | { type: "code"; label: string | null; language: string; text: string }
  | { type: "evidence"; refs: { id: string; label: string }[] }
  | { type: "items"; label: string | null; items: ViewNode[] }
  | { type: "group"; label: string | null; title: string | null; children: ViewNode[] };
type Result = {
  skill: { id: string; version: string; name: string; source: string };
  status: "waiting" | "running" | "accepted" | "rejected" | "failed" | "skipped";
  problems: string[];
  reply: string | null;
  cost_usd: number;
  view?: ViewNode[];
};
type Job = {
  id: string;
  created_at: string;
  status: "running" | "complete" | "stopped" | "failed";
  engine: { label: string; model: string };
  site: string | null;
  run: string | null;
  budget_usd: number;
  spent_usd: number;
  results: Result[];
  running: boolean;
};
type JobRow = { id: string; created_at: string; status: string; site: string | null; run: string | null; engine: string; skills: { id: string; name: string; status: string }[]; spent_usd: number };
type VisibilityRun = { id: string; created_at: string; status: string; brand: string | null; pack: string | null };
type Recommendation = { rule_id: string; title: string; severity: "error" | "warning" | "notice"; recommendation: string; pages: string[]; count: number };

const usd = (value: number, digits = 3) => `$${value.toFixed(digits)}`;
const STATUS_TONE: Record<Result["status"], "good" | "error" | "warning" | "neutral"> = {
  accepted: "good",
  rejected: "error",
  failed: "error",
  skipped: "warning",
  waiting: "neutral",
  running: "neutral",
};

// -- results -----------------------------------------------------------------------

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className={secondaryButtonClass}
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        });
      }}
    >
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function Node({ node, depth }: { node: ViewNode; depth: number }) {
  switch (node.type) {
    case "evidence":
      return (
        <p className="flex flex-wrap items-center gap-1 text-xs text-neutral-500">
          <span>Based on</span>
          {node.refs.map((ref) => (
            <span key={ref.id} title={ref.label} className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300">
              {ref.id}
              {ref.label && <span className="ml-1 font-sans text-neutral-500">{ref.label}</span>}
            </span>
          ))}
        </p>
      );
    case "value":
      return (
        <p className="text-sm">
          <span className="font-medium">{node.label}:</span> {node.text}
        </p>
      );
    case "text":
      return (
        <div className="text-sm">
          {node.label && <p className="font-medium">{node.label}</p>}
          <p className="whitespace-pre-wrap text-neutral-700 dark:text-neutral-300">{node.text}</p>
        </div>
      );
    case "list":
      return (
        <div className="text-sm">
          {node.label && <p className="font-medium">{node.label}</p>}
          <ul className="ml-5 list-disc space-y-1 text-neutral-700 dark:text-neutral-300">
            {node.items.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      );
    case "code":
      return (
        <div className="space-y-1 text-sm">
          <div className="flex items-center justify-between gap-2">
            <p className="font-medium">
              {node.label ?? "Code"} <span className="font-normal text-neutral-500">({node.language})</span>
            </p>
            <CopyButton text={node.text} />
          </div>
          <pre className="overflow-x-auto rounded-md bg-neutral-100 p-3 text-xs dark:bg-neutral-950">
            <code>{node.text}</code>
          </pre>
        </div>
      );
    case "items":
      return (
        <div className="space-y-2">
          {node.label && <h4 className={depth === 0 ? "text-base font-semibold" : "text-sm font-semibold"}>{node.label}</h4>}
          <ol className="space-y-3">
            {node.items.map((item, i) => (
              <li key={i}>
                {item.type === "group" ? (
                  <div className="space-y-2 rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                    {(item.title || item.label) && (
                      <p className="font-medium">
                        {i + 1}. {item.title ?? item.label}
                      </p>
                    )}
                    {item.children.map((child, j) => (
                      <Node key={j} node={child} depth={depth + 1} />
                    ))}
                  </div>
                ) : (
                  <Node node={item} depth={depth + 1} />
                )}
              </li>
            ))}
          </ol>
        </div>
      );
    case "group":
      return (
        <div className="space-y-2">
          {(node.title || node.label) && <p className="font-medium">{node.title ?? node.label}</p>}
          {node.children.map((child, j) => (
            <Node key={j} node={child} depth={depth + 1} />
          ))}
        </div>
      );
  }
}

function ResultCard({ result }: { result: Result }) {
  return (
    <Panel
      title={result.skill.name}
      actions={
        <span className="flex items-center gap-2 text-xs text-neutral-500">
          v{result.skill.version}
          {result.cost_usd > 0 && <span>{usd(result.cost_usd, 4)}</span>}
          <Badge tone={STATUS_TONE[result.status]}>{result.status}</Badge>
        </span>
      }
    >
      {result.status === "accepted" && result.view ? (
        <div className="space-y-4">
          {result.view.map((node, i) => (
            <Node key={i} node={node} depth={0} />
          ))}
        </div>
      ) : result.status === "running" || result.status === "waiting" ? (
        <Loading label={result.status === "running" ? "Waiting for the reply…" : "Waiting its turn…"} />
      ) : (
        <div className="space-y-2 text-sm">
          {result.status === "rejected" && <p>The reply didn&apos;t pass Indexa&apos;s checks, so it isn&apos;t shown as a result:</p>}
          <ul className="ml-5 list-disc text-neutral-700 dark:text-neutral-300">
            {(result.problems.length ? result.problems : ["No result."]).map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ul>
          {result.reply && (
            <details>
              <summary className="cursor-pointer text-neutral-500">The reply as text</summary>
              <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded-md bg-neutral-100 p-3 text-xs dark:bg-neutral-950">{result.reply}</pre>
            </details>
          )}
        </div>
      )}
    </Panel>
  );
}

function JobView({ job, onStop }: { job: Job; onStop: () => void }) {
  return (
    <div className="space-y-4">
      <Panel
        title="Results"
        actions={
          <span className="flex items-center gap-2">
            {job.running ? (
              <button type="button" className={secondaryButtonClass} onClick={onStop}>
                Stop
              </button>
            ) : (
              <a className={secondaryButtonClass} href={`/api/skills/jobs/${job.id}/markdown`}>
                Download Markdown
              </a>
            )}
          </span>
        }
      >
        <p className="text-sm text-neutral-600 dark:text-neutral-400">
          {job.engine.label} · {job.site ?? (job.run ? `visibility run ${job.run}` : "")} · {usd(job.spent_usd, 4)} spent of {usd(job.budget_usd, 2)} ·{" "}
          {job.running ? "running" : job.status}
        </p>
        <p className="mt-2 text-sm text-neutral-600 dark:text-neutral-400">
          Written by an AI model from what Indexa gathered. Nothing has been changed on your site: review each suggestion, and check code before you
          use it.
        </p>
      </Panel>
      {job.results.map((result) => (
        <ResultCard key={result.skill.id} result={result} />
      ))}
    </div>
  );
}

// -- the page ------------------------------------------------------------------------

export function AiFixes() {
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [runs, setRuns] = useState<VisibilityRun[]>([]);
  const [history, setHistory] = useState<JobRow[]>([]);
  const [loadError, setLoadError] = useState("");
  const [chosen, setChosen] = useState<string[]>(["seo-remediation"]);
  const [site, setSite] = useState("");
  const [page, setPage] = useState("");
  const [runId, setRunId] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [engine, setEngine] = useState("");
  const [maxPages, setMaxPages] = useState(25);
  const [prepared, setPrepared] = useState<(Prepared & { request: string }) | null>(null);
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState<"" | "prepare" | "send" | "free">("");
  const [error, setError] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [free, setFree] = useState<{ site: string; items: Recommendation[] } | null>(null);
  const followed = useRef<symbol | null>(null); // the job view being kept up to date; replaced when another opens

  const loadHistory = useCallback(async () => {
    const data = await api<{ jobs: JobRow[] }>("/skills/jobs");
    setHistory(data.jobs);
  }, []);

  useEffect(() => {
    api<Catalogue>("/skills")
      .then((data) => {
        setCatalogue(data);
        setEngine(data.engines[0]?.id ?? "");
      })
      .catch((e: Error) => setLoadError(e.message));
    api<{ runs: VisibilityRun[] }>("/visibility/runs")
      .then((data) => setRuns(data.runs.filter((r) => r.status === "complete" || r.status === "stopped" || r.status === "open")))
      .catch(() => setRuns([]));
    api<{ jobs: JobRow[] }>("/skills/jobs")
      .then((data) => setHistory(data.jobs))
      .catch(() => setHistory([]));
    return () => {
      followed.current = null;
    };
  }, []);

  const skills = useMemo(() => catalogue?.skills ?? [], [catalogue]);
  const selected = skills.filter((s) => chosen.includes(s.id));
  const needsSite = selected.some((s) => s.needs_site);
  const needsRun = selected.some((s) => s.needs_run);
  const shownFields = useMemo(() => {
    const seen = new Map<string, SkillField>();
    for (const s of selected) for (const f of s.fields) if (!seen.has(f.name)) seen.set(f.name, f);
    return [...seen.values()];
  }, [selected]);
  const missing = shownFields.filter((f) => f.required && !(fields[f.name] ?? "").trim()).map((f) => f.label);
  const formProblem = !selected.length
    ? "Choose at least one skill."
    : needsSite && !site.trim()
      ? "Enter the site to check."
      : needsRun && !runId
        ? "Choose an AI visibility run."
        : missing.length
          ? `Fill in: ${missing.join(", ")}.`
          : !engine
            ? "Connect an AI provider first."
            : "";

  const follow = useCallback(
    (id: string) => {
      const me = Symbol(id);
      followed.current = me;
      const tick = async () => {
        if (followed.current !== me) return;
        try {
          const state = await api<Job>(`/skills/jobs/${id}`);
          if (followed.current !== me) return; // another job was opened meanwhile
          setJob(state);
          if (state.running || state.status === "running") {
            setTimeout(tick, 1000);
          } else {
            void loadHistory().catch(() => undefined);
          }
        } catch (e) {
          if (followed.current === me) setError(e instanceof Error ? e.message : String(e));
        }
      };
      void tick();
    },
    [loadHistory],
  );

  const body = {
    skills: chosen,
    site: needsSite ? site.trim() : null,
    run: needsRun ? runId : null,
    page: page.trim() || null,
    fields: Object.fromEntries(shownFields.map((f) => [f.name, fields[f.name] ?? ""])),
    engine,
    max_pages: maxPages,
  };
  const request = JSON.stringify(body);
  const outdated = !!prepared && prepared.request !== request;

  async function prepare() {
    setError("");
    setPrepared(null);
    setBusy("prepare");
    try {
      const data = await api<Prepared>("/skills/prepare", body);
      setPrepared({ ...data, request });
      setBudget(data.suggested_budget_usd.toFixed(2));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  async function send() {
    if (!prepared) return;
    setError("");
    setBusy("send");
    try {
      const { id } = await api<{ id: string }>("/skills/jobs", { prepared_id: prepared.id, budget_usd: Number(budget) });
      setPrepared(null);
      follow(id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  async function withoutAi() {
    setError("");
    setBusy("free");
    try {
      const data = await api<{ site: { start_url: string }; recommendations: Recommendation[] }>("/skills/recommendations", { site: site.trim(), max_pages: maxPages });
      setFree({ site: data.site.start_url, items: data.recommendations });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }

  if (loadError) return <ErrorNote message={loadError} />;
  if (!catalogue) return <Loading label="Loading skills…" />;

  const budgetNumber = Number(budget);
  const budgetProblem =
    prepared && !prepared.estimate.free
      ? !budget.trim() || Number.isNaN(budgetNumber) || budgetNumber < 0
        ? "Enter a limit in US dollars."
        : budgetNumber < prepared.estimate.expected_usd
          ? "That's below the expected cost, so most skills would be skipped."
          : ""
      : "";

  return (
    <div className="space-y-6">
      <Panel title="What to do">
        <div className="space-y-4">
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Skills</legend>
            {skills.map((skill) => (
              <label key={skill.id} className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={chosen.includes(skill.id)}
                  onChange={(e) => setChosen((now) => (e.target.checked ? [...now, skill.id] : now.filter((id) => id !== skill.id)))}
                />
                <span>
                  <span className="font-medium">{skill.name}</span>
                  {skill.source !== "built-in" && <Badge>yours</Badge>} <span className="text-neutral-500">{skill.summary}</span>
                </span>
              </label>
            ))}
            {catalogue.problems.map((p) => (
              <p key={p} className="text-xs text-amber-700 dark:text-amber-300">
                Skipped one of your skills: {p}
              </p>
            ))}
          </fieldset>

          {needsSite && (
            <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
              <Field label="Site" hint="Indexa crawls and audits it first, on your computer; that part costs nothing.">
                <input className={inputClass} value={site} onChange={(e) => setSite(e.target.value)} placeholder="https://example.com" inputMode="url" />
              </Field>
              <Field label="Pages to crawl">
                <input className={inputClass} type="number" min={1} max={200} value={maxPages} onChange={(e) => setMaxPages(Number(e.target.value) || 25)} />
              </Field>
              <Field label="Focus on one page (optional)" hint="It must be among the pages crawled.">
                <input className={inputClass} value={page} onChange={(e) => setPage(e.target.value)} placeholder="https://example.com/pricing" inputMode="url" />
              </Field>
            </div>
          )}
          {needsRun && (
            <Field label="AI visibility run" hint={runs.length ? undefined : <>No saved runs yet. Start one in the <Link className="underline" href="/tools/ai-visibility-tracker">AI visibility tracker</Link>.</>}>
              <select className={inputClass} value={runId} onChange={(e) => setRunId(e.target.value)}>
                <option value="">Choose a run…</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.created_at.slice(0, 10)} · {r.brand ?? "?"} · {r.pack ?? ""}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {shownFields.map((f) => (
            <Field key={f.name} label={`${f.label}${f.required ? "" : " (optional)"}`} hint={f.help}>
              <input className={inputClass} value={fields[f.name] ?? ""} onChange={(e) => setFields((now) => ({ ...now, [f.name]: e.target.value }))} />
            </Field>
          ))}

          {catalogue.engines.length ? (
            <Field label="AI provider" hint="It gets no tools and no web access: only the data Indexa sends, which you can read before sending.">
              <select className={inputClass} value={engine} onChange={(e) => setEngine(e.target.value)}>
                {catalogue.engines.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.label} ({e.model}){e.free ? ", free on your computer" : ""}
                  </option>
                ))}
              </select>
            </Field>
          ) : (
            <p className="rounded-md border border-neutral-200 p-3 text-sm dark:border-neutral-800">
              No AI provider is connected. <Link className="underline" href="/settings">Connect one in Settings</Link>, or list the audit&apos;s own
              recommendations below for free.
            </p>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className={buttonClass} disabled={!!formProblem || !!busy} onClick={prepare}>
              {busy === "prepare" ? "Gathering…" : "Check the cost"}
            </button>
            {chosen.includes("seo-remediation") && (
              <button type="button" className={secondaryButtonClass} disabled={!site.trim() || !!busy} onClick={withoutAi}>
                {busy === "free" ? "Checking…" : "Without AI: the audit's recommendations"}
              </button>
            )}
            {formProblem && <span className="text-sm text-neutral-500">{formProblem}</span>}
          </div>
          {error && <ErrorNote message={error} />}
        </div>
      </Panel>

      {prepared && (
        <Panel title="Before anything is sent">
          <div className="space-y-3 text-sm">
            <p>
              With {prepared.estimate.engine.label} ({prepared.estimate.engine.model}):
            </p>
            <ul className="space-y-1">
              {prepared.estimate.skills.map((row) => (
                <li key={row.skill}>
                  <span className="font-medium">{row.name}</span>:{" "}
                  {row.problem ? (
                    <span className="text-amber-700 dark:text-amber-300">won&apos;t run ({row.problem})</span>
                  ) : (
                    <>
                      ~{row.input_tokens?.toLocaleString()} tokens in
                      {row.inputs?.pages_sent !== undefined && <>, {row.inputs.pages_sent} pages</>}
                      {row.inputs?.findings && <>, {row.inputs.findings.sent} of {row.inputs.findings.total} findings</>}
                      {row.inputs?.answers && <>, {row.inputs.answers.sent} answers</>}
                      {prepared.estimate.free ? "; free" : `; about ${usd(row.expected_usd ?? 0)}, at most ${usd(row.max_usd ?? 0)}`}
                    </>
                  )}
                </li>
              ))}
            </ul>
            {!prepared.estimate.free && (
              <p>
                Total: about {usd(prepared.estimate.expected_usd)}, at most {usd(prepared.estimate.max_usd)}.
                {!prepared.estimate.rates_known && " This model's price isn't known, so the provider's highest price is used."}
              </p>
            )}
            <p className="text-neutral-500">{prepared.estimate.note}</p>
            <p>
              <a className="underline" href={`/api/skills/prepared/${prepared.id}/input`} target="_blank" rel="noreferrer">
                Read exactly what will be sent
              </a>
            </p>
            {!prepared.estimate.free && (
              <Field label="Spend at most (US$)" hint="Indexa skips any skill whose worst case would take the total over this.">
                <input className={`${inputClass} max-w-40`} value={budget} onChange={(e) => setBudget(e.target.value)} inputMode="decimal" />
              </Field>
            )}
            {outdated && <p className="text-amber-700 dark:text-amber-300">You&apos;ve changed the form since this was prepared. Check the cost again to use the new choices.</p>}
            {budgetProblem && <p className="text-amber-700 dark:text-amber-300">{budgetProblem}</p>}
            <div className="flex gap-3">
              <button type="button" className={buttonClass} disabled={!prepared.estimate.runnable || outdated || !!busy || (!!budgetProblem && budgetProblem.startsWith("Enter"))} onClick={send}>
                {busy === "send" ? "Sending…" : prepared.estimate.free ? "Run" : "Send"}
              </button>
              <button type="button" className={secondaryButtonClass} onClick={() => setPrepared(null)}>
                Cancel
              </button>
            </div>
          </div>
        </Panel>
      )}

      {job && (
        <JobView
          job={job}
          onStop={() => {
            void api(`/skills/jobs/${job.id}/stop`, {}).then(() => follow(job.id));
          }}
        />
      )}

      {free && (
        <Panel title={`What to fix on ${free.site}`}>
          <p className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">The audit&apos;s standard recommendations, worst first. Nothing was sent to an AI provider.</p>
          {free.items.length ? (
            <ol className="space-y-3">
              {free.items.map((item, i) => (
                <li key={item.rule_id} className="rounded-md border border-neutral-200 p-3 text-sm dark:border-neutral-800">
                  <p className="font-medium">
                    {i + 1}. {item.title} <Badge tone={item.severity}>{item.severity}</Badge> <span className="text-neutral-500">{item.count}×</span>
                  </p>
                  <p className="mt-1">{item.recommendation}</p>
                  {item.pages.length > 0 && (
                    <ul className="mt-1 ml-5 list-disc text-neutral-500">
                      {item.pages.map((url) => (
                        <li key={url} className="break-all">
                          {url}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm">The audit found nothing to fix.</p>
          )}
        </Panel>
      )}

      {history.length > 0 && (
        <Panel title="Past results">
          <ul className="divide-y divide-neutral-200 text-sm dark:divide-neutral-800">
            {history.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <span className="font-medium">{row.skills.map((s) => s.name).join(", ")}</span>{" "}
                  <span className="text-neutral-500">
                    {row.created_at.slice(0, 16).replace("T", " ")} · {row.site ?? (row.run ? `run ${row.run}` : "")} · {usd(row.spent_usd, 4)}
                  </span>
                </span>
                <button type="button" className={secondaryButtonClass} onClick={() => follow(row.id)}>
                  Open
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
