"use client";

import Link from "next/link";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, ErrorNote, Field, Loading, Panel, buttonClass, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";

// -- types (mirror src/indexa/visibility) ---------------------------------------

type PackPrompt = { intent: string; language: string; text: string };
type Pack = {
  id: string;
  name: string;
  description: string;
  languages: string[];
  variables: Record<string, string>;
  review_status: string;
  intent_count: number;
  prompts: PackPrompt[];
};
type EngineModel = { id: string; label: string | null; input: number; output: number; search: number };
type EngineInfo = {
  provider: string;
  label: string;
  web_search: boolean;
  default_model: string | null;
  models: EngineModel[];
  connected: boolean;
  installed?: string[];
};
type EstimateRow = {
  engine: string;
  label: string;
  answers: number;
  per_answer_usd: number;
  total_usd: number;
  basis: string;
  rates_known: boolean;
};
type Estimate = {
  engines: EstimateRow[];
  total_usd: number;
  answers: number;
  prompts: number;
  samples: number;
  warnings: string[];
  problems: string[];
  prices_checked: string;
  suggested_budget_usd: number | null;
  prompts_preview: PackPrompt[];
};
type Rate = { k: number; n: number; rate: number | null; low: number | null; high: number | null };
type Group = {
  answers: number;
  mentioned: Rate;
  cited: Rate;
  in_sources: Rate;
  first_named: Rate;
  average_position: number | null;
  competitors: Record<string, { mentioned: Rate; cited: Rate }>;
};
type Report = {
  run: {
    id: string;
    created_at: string;
    status: string;
    stop_reason: string | null;
    samples_per_prompt: number;
    variables: Record<string, string> | null;
    engines: string[];
    mode?: "api" | "manual";
    apps?: string[];
    planned?: number | null;
  };
  brand: { brand_name: string; website: string; aliases: string[]; competitors: { name: string; website: string }[] };
  pack: { id: string; name: string; version: string };
  totals: { samples: number; answered: number; unbranded_answers: number; branded_answers: number };
  overall: Group;
  branded: Group | null;
  by_engine: (Group & { engine: string; label: string; web_search: boolean | null; outcomes: Record<string, number>; cost_usd: number })[];
  by_language: (Group & { language: string; name: string })[];
  by_prompt: { intent: string; language: string; engine: string; prompt: string; branded: boolean; mentioned: Rate; cited: Rate }[];
  top_cited_domains: { domain: string; answers: number; share: number; tracked: string | null }[];
  representation: { engine: string; language: string; intent: string; branded: boolean; text: string }[];
  official_descriptions: string[];
  cost: { estimated_usd: number | null; spent_usd: number; note: string };
  errors: { engine: string; intent: string; language: string; error: string }[];
  disclaimer: string;
};
type RunState = {
  running: boolean;
  status: string;
  progress: { planned: number; done: number; answered: number; errors: number; skipped: number; spent_usd: number; engine_errors: Record<string, string> };
  report: Report;
  schedule_id?: string | null;
};
type Every = "week" | "2weeks" | "month";
type ScheduleEvent = { at: string; kind: string; reason?: string; run_id?: string; how?: string };
type Schedule = {
  id: string;
  label: string;
  every: Every;
  every_label: string;
  cap_usd: number;
  enabled: boolean;
  next_run_at: string;
  created_at: string;
  brand: string | null;
  last: { run_id: string; status: string; spent_usd: number | null; created_at: string } | null;
  events: ScheduleEvent[];
};
type Background = { supported: boolean; method: string | null; installed: boolean; command: string };
type SchedulesView = { schedules: Schedule[]; monthly_limit_usd: number | null; month_spent_usd: number; background: Background };
type RunSummary = {
  id: string;
  created_at: string;
  status: string;
  brand: string | null;
  pack: string | null;
  engines: string[];
  spent_usd: number | null;
  mode?: string;
  done?: number | null;
  planned?: number | null;
  schedule_id?: string | null;
};
type AppInfo = { id: string; label: string; url: string | null };
type Slot = {
  key: string;
  intent: string;
  language: string;
  prompt: string;
  branded: boolean;
  engine: string;
  label: string;
  url: string | null;
  sample: number;
  answer: string | null;
  sources: string;
  links: number;
};
type SlotsView = { id: string; status: string; planned: number; answered: number; slots: Slot[] };
type Change = { change: number; low: number; high: number; verdict: "up" | "down" | "unclear" } | null;
type ChangeEntry = { before: Rate; after: Rate; change: Change };
type ChangeGroup = { mentioned: ChangeEntry; cited: ChangeEntry; in_sources: ChangeEntry; first_named: ChangeEntry; competitors: Record<string, ChangeEntry> };
type Comparison = {
  before: { id: string; created_at: string; pack: string; compared_answers: number };
  after: { id: string; created_at: string; pack: string; compared_answers: number };
  questions_compared: number;
  only_before: number;
  only_after: number;
  overall: ChangeGroup;
  by_engine: (ChangeGroup & { engine: string; label: string })[];
  by_language: (ChangeGroup & { language: string; name: string })[];
  note: string;
};
type TrendPoint = { id: string; created_at: string; status: string; pack: string; engines: string[]; answers: number; mentioned: Rate; cited: Rate };
type AnswerRow = { id: number; engine: string; intent: string; language: string; prompt: string; sample: number; outcome: string; error?: string; text?: string; citations?: { url: string; domain: string }[] };

const LANGUAGE_NAMES: Record<string, string> = { en: "English", hi: "Hindi", "hi-Latn": "Hinglish" };
const languageName = (tag: string) => LANGUAGE_NAMES[tag] ?? tag;
const usd = (value: number) => (value < 0.1 && value > 0 ? `$${value.toFixed(3)}` : `$${value.toFixed(2)}`);
const pct = (value: number | null) => (value === null ? "–" : `${Math.round(value * 100)}%`);
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const EVERY: Record<Every, string> = { week: "every week", "2weeks": "every 2 weeks", month: "every month" };

/** Engines offered in the form: one row per provider, and one per suggested OpenRouter model. */
function engineRows(engines: EngineInfo[]) {
  const rows: { key: string; provider: string; title: string; models: string[]; connected: boolean; note?: string }[] = [];
  for (const e of engines) {
    if (e.provider === "openrouter") {
      for (const m of e.models) {
        rows.push({ key: `openrouter:${m.id}`, provider: "openrouter", title: `${m.label ?? m.id} via OpenRouter`, models: [m.id], connected: e.connected });
      }
    } else if (e.provider === "ollama") {
      rows.push({
        key: "ollama",
        provider: "ollama",
        title: "Ollama on this computer",
        models: e.installed ?? [],
        connected: e.connected,
        note: "Free, but no web search: answers come only from what the model learned, so there are no citations.",
      });
    } else {
      rows.push({ key: e.provider, provider: e.provider, title: e.label, models: e.models.map((m) => m.id), connected: e.connected });
    }
  }
  return rows;
}

// -- the tool -------------------------------------------------------------------

export function AiVisibilityTracker() {
  const [packs, setPacks] = useState<Pack[] | null>(null);
  const [engines, setEngines] = useState<EngineInfo[] | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [brandName, setBrandName] = useState("");
  const [website, setWebsite] = useState("");
  const [aliases, setAliases] = useState("");
  const [competitors, setCompetitors] = useState("");
  const [mode, setMode] = useState<"pack" | "custom">("pack");
  const [packId, setPackId] = useState("global-saas");
  const [variables, setVariables] = useState<Record<string, string>>({});
  const [customPrompts, setCustomPrompts] = useState("");
  const [languages, setLanguages] = useState<string[]>([]);
  const [chosen, setChosen] = useState<Record<string, string | null>>({});
  const [samples, setSamples] = useState(3);
  const [country, setCountry] = useState("");
  // "api": Indexa asks the providers' APIs. "paste": the person asks the apps and pastes the answers.
  const [how, setHow] = useState<"api" | "paste">("api");
  const [apps, setApps] = useState<AppInfo[]>([]);
  const [tips, setTips] = useState<string[]>([]);
  const [chosenApps, setChosenApps] = useState<string[]>(["chatgpt"]);
  const [pasteSamples, setPasteSamples] = useState(1);

  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [repeatEvery, setRepeatEvery] = useState<Every | "">("");
  const [schedules, setSchedules] = useState<SchedulesView | null>(null);

  const loadSchedules = useCallback(() => {
    api<SchedulesView>("/visibility/schedules")
      .then(setSchedules)
      .catch(() => undefined);
  }, []);
  const loadRuns = useCallback(() => {
    api<{ runs: RunSummary[]; active: string | null }>("/visibility/runs")
      .then((data) => {
        setRuns(data.runs);
        if (data.active) setRunId((current) => current ?? data.active);
      })
      .catch(() => undefined);
    loadSchedules();
  }, [loadSchedules]);

  useEffect(() => {
    Promise.all([api<Pack[]>("/visibility/packs"), api<EngineInfo[]>("/visibility/engines"), api<{ apps: AppInfo[]; tips: string[] }>("/visibility/apps")])
      .then(([p, e, a]) => {
        setPacks(p);
        setEngines(e);
        setApps(a.apps);
        setTips(a.tips);
        // Start with every connected engine that searches the web, on its default model.
        const initial: Record<string, string | null> = {};
        for (const row of engineRows(e)) {
          const info = e.find((x) => x.provider === row.provider);
          const isDefault = row.provider !== "openrouter" || row.models[0] === info?.default_model;
          if (row.connected && info?.web_search && isDefault) initial[row.key] = row.provider === "openrouter" ? row.models[0] : info.default_model;
        }
        setChosen(initial);
      })
      .catch((error: Error) => setLoadError(error.message));
    loadRuns();
  }, [loadRuns]);

  const pack = packs?.find((p) => p.id === packId) ?? null;
  const rows = useMemo(() => (engines ? engineRows(engines) : []), [engines]);
  const specs = Object.entries(chosen)
    .filter(([, model]) => model)
    .map(([key, model]) => (key.startsWith("openrouter:") ? key : `${key}:${model}`));

  const brandAndPrompts = () => ({
    brand: {
      brand_name: brandName.trim(),
      website: website.trim(),
      aliases: aliases.split(",").map((a) => a.trim()).filter(Boolean),
      competitors: competitors
        .split("\n")
        .map((line) => line.split(",").map((part) => part.trim()))
        .filter(([name]) => name)
        .map(([name, site]) => ({ name, website: site ?? "" })),
    },
    ...(mode === "pack" ? { pack: packId, languages: languages.length ? languages : null } : { prompts: customPrompts.split("\n").map((l) => l.trim()).filter(Boolean) }),
    variables,
  });
  const body = () => ({ ...brandAndPrompts(), engines: specs, samples, country: country.trim() || null });
  const questionCount =
    mode === "pack"
      ? (pack?.prompts.filter((p) => !languages.length || languages.includes(p.language)).length ?? 0)
      : customPrompts.split("\n").filter((l) => l.trim()).length;

  // Any change to what would be asked makes the shown estimate stale.
  const changed = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setEstimate(null);
  };

  const getEstimate = async () => {
    setFormError(null);
    if (!brandName.trim()) return setFormError("Enter the brand name to look for in answers.");
    if (!specs.length) return setFormError("Choose at least one AI engine.");
    setBusy(true);
    try {
      const result = await api<Estimate>("/visibility/estimate", body());
      setEstimate(result);
      setBudget(result.suggested_budget_usd ? result.suggested_budget_usd.toFixed(2) : "");
    } catch (error) {
      setFormError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  const start = async () => {
    if (!estimate) return;
    setFormError(null);
    setBusy(true);
    try {
      const amount = Number.parseFloat(budget);
      const started = await api<{ id: string }>("/visibility/runs", {
        ...body(),
        accept_estimate_usd: estimate.total_usd,
        budget_usd: Number.isFinite(amount) && amount > 0 ? amount : null,
        repeat: repeatEvery || null,
      });
      setRunId(started.id);
      setEstimate(null);
      setRepeatEvery("");
      loadRuns();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  const showRun = (id: string) => {
    setRunId(id);
    setTimeout(() => document.getElementById("run-view")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  };

  const startPaste = async () => {
    setFormError(null);
    if (!brandName.trim()) return setFormError("Enter the brand name to look for in answers.");
    if (!chosenApps.length) return setFormError("Choose at least one app to ask.");
    setBusy(true);
    try {
      const started = await api<{ id: string }>("/visibility/paste", { ...brandAndPrompts(), apps: chosenApps, samples: pasteSamples });
      showRun(started.id);
      loadRuns();
    } catch (error) {
      setFormError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  const repeat = (report: Report) => {
    setBrandName(report.brand.brand_name);
    setWebsite(report.brand.website);
    setAliases(report.brand.aliases.join(", "));
    setCompetitors(report.brand.competitors.map((c) => (c.website ? `${c.name}, ${c.website}` : c.name)).join("\n"));
    if (report.pack.id !== "custom") {
      setMode("pack");
      setPackId(report.pack.id);
    }
    setVariables(report.run.variables ?? {});
    if (report.run.mode === "manual") {
      setHow("paste");
      setChosenApps(report.run.apps ?? []);
      setPasteSamples(report.run.samples_per_prompt);
      setEstimate(null);
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    setHow("api");
    setSamples(report.run.samples_per_prompt);
    const next: Record<string, string | null> = {};
    for (const spec of report.run.engines) {
      const [provider, ...rest] = spec.split(":");
      const model = rest.join(":");
      next[provider === "openrouter" ? spec : provider] = model;
    }
    setChosen(next);
    setEstimate(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  if (loadError) return <ErrorNote message={loadError} />;
  if (!packs || !engines) return <Loading label="Loading…" />;
  const noneConnected = !rows.some((r) => r.connected);

  return (
    <div className="space-y-6">
      {noneConnected && how === "api" && (
        <Panel>
          <p className="text-sm">
            To ask AI engines automatically, connect Anthropic, OpenAI, Gemini or OpenRouter (one OpenRouter sign-in
            reaches ChatGPT, Claude, Gemini and Perplexity) in{" "}
            <Link href="/settings" className="underline">
              Settings
            </Link>
            . A local Ollama model works too, for free, but without web search. Or measure the apps themselves for
            free: choose &quot;The apps&quot; in step 3 and paste their answers.
          </p>
        </Panel>
      )}

      <Panel title="1. Your brand">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Brand name" hint="Looked for in every answer, ignoring case.">
            <input className={inputClass} value={brandName} onChange={(e) => changed(setBrandName)(e.target.value)} placeholder="Acme" />
          </Field>
          <Field label="Website" hint="A citation counts when it links to this site.">
            <input className={inputClass} value={website} onChange={(e) => changed(setWebsite)(e.target.value)} placeholder="acme.com" />
          </Field>
          <Field label="Other names (optional)" hint="Comma-separated, e.g. a product name or a spelling in Hindi.">
            <input className={inputClass} value={aliases} onChange={(e) => changed(setAliases)(e.target.value)} placeholder="Acme CRM, एक्मे" />
          </Field>
          <Field label="Competitors (optional)" hint="One per line: name, website.">
            <textarea className={`${inputClass} h-20`} value={competitors} onChange={(e) => changed(setCompetitors)(e.target.value)} placeholder={"Globex, globex.com\nInitech"} />
          </Field>
        </div>
      </Panel>

      <Panel title="2. What to ask">
        <div className="mb-4 flex gap-2 text-sm">
          <button type="button" className={mode === "pack" ? buttonClass : secondaryButtonClass} onClick={() => changed(setMode)("pack")}>
            A prompt pack
          </button>
          <button type="button" className={mode === "custom" ? buttonClass : secondaryButtonClass} onClick={() => changed(setMode)("custom")}>
            My own prompts
          </button>
        </div>
        {mode === "pack" ? (
          <div className="space-y-4">
            <Field label="Pack">
              <select
                className={inputClass}
                value={packId}
                onChange={(e) => {
                  changed(setPackId)(e.target.value);
                  setLanguages([]);
                }}
              >
                {packs.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.intent_count} questions)
                  </option>
                ))}
              </select>
            </Field>
            {pack && (
              <>
                <p className="text-sm text-neutral-600 dark:text-neutral-400">
                  {pack.description}{" "}
                  {pack.review_status === "draft" && <Badge tone="warning">Translations not yet reviewed by a fluent speaker</Badge>}
                </p>
                <div className="grid gap-4 sm:grid-cols-2">
                  {Object.entries(pack.variables).map(([name, about]) => (
                    <Field key={name} label={name} hint={about}>
                      <input
                        className={inputClass}
                        value={variables[name] ?? ""}
                        onChange={(e) => changed(setVariables)({ ...variables, [name]: e.target.value })}
                      />
                    </Field>
                  ))}
                </div>
                {pack.languages.length > 1 && (
                  <fieldset className="space-y-1">
                    <legend className="text-sm font-medium">Languages</legend>
                    <div className="flex flex-wrap gap-4 text-sm">
                      {pack.languages.map((lang) => (
                        <label key={lang} className="flex items-center gap-2">
                          <input
                            type="checkbox"
                            checked={languages.length === 0 || languages.includes(lang)}
                            onChange={(e) => {
                              const current = languages.length ? languages : pack.languages;
                              const next = e.target.checked ? [...new Set([...current, lang])] : current.filter((l) => l !== lang);
                              changed(setLanguages)(next.length === pack.languages.length ? [] : next);
                            }}
                          />
                          {languageName(lang)}
                        </label>
                      ))}
                    </div>
                    <p className="text-xs text-neutral-500">
                      Each question is asked in every language chosen, so the languages can be compared like for like.
                      For a Hindi value, add a variable such as city@hi.
                    </p>
                  </fieldset>
                )}
                <details className="text-sm">
                  <summary className="cursor-pointer text-neutral-600 dark:text-neutral-400">See the questions</summary>
                  <ul className="mt-2 space-y-1">
                    {pack.prompts.map((p) => (
                      <li key={`${p.intent}-${p.language}`}>
                        <span className="text-neutral-500">[{languageName(p.language)}]</span> {p.text}
                      </li>
                    ))}
                  </ul>
                </details>
              </>
            )}
          </div>
        ) : (
          <Field label="Prompts" hint="One per line. Write them as a customer would ask an assistant. Use {brand} for your brand's name.">
            <textarea className={`${inputClass} h-32`} value={customPrompts} onChange={(e) => changed(setCustomPrompts)(e.target.value)} placeholder={"What is the best CRM for small agencies?\nIs {brand} worth it?"} />
          </Field>
        )}
      </Panel>

      <Panel title="3. Who to ask">
        <div className="mb-2 flex gap-2 text-sm">
          <button type="button" className={how === "api" ? buttonClass : secondaryButtonClass} onClick={() => changed(setHow)("api")}>
            AI providers (automatic)
          </button>
          <button type="button" className={how === "paste" ? buttonClass : secondaryButtonClass} onClick={() => changed(setHow)("paste")}>
            The apps (paste answers)
          </button>
        </div>
        <p className="mb-4 text-sm text-neutral-600 dark:text-neutral-400">
          {how === "api"
            ? "Indexa asks through the providers' APIs, with web search. Automatic and repeatable; it uses your AI credit, and you see the cost first."
            : "You ask each question in the apps people use and paste the answers here. Free, and it measures the real apps, but it's done by hand."}
        </p>
        {how === "paste" ? (
          <div className="space-y-4">
            <fieldset>
              <legend className="mb-2 text-sm font-medium">Apps to ask</legend>
              <div className="grid gap-2 text-sm sm:grid-cols-2">
                {apps.map((a) => (
                  <label key={a.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={chosenApps.includes(a.id)}
                      onChange={(e) => setChosenApps(e.target.checked ? [...chosenApps, a.id] : chosenApps.filter((id) => id !== a.id))}
                    />
                    {a.label}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Answers per question" hint="Each in a new chat. More answers give tighter ranges.">
                <input type="number" min={1} max={10} className={inputClass} value={pasteSamples} onChange={(e) => setPasteSamples(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} />
              </Field>
            </div>
            <p className="text-sm text-neutral-500">
              {questionCount} questions × {chosenApps.length} {chosenApps.length === 1 ? "app" : "apps"} × {pasteSamples} ={" "}
              {questionCount * chosenApps.length * pasteSamples} answers to paste. Answers are saved as you go, so you can do them over several sittings.
            </p>
          </div>
        ) : (
          <>
            <ul className="space-y-3">
              {rows.map((row) => {
                const on = Boolean(chosen[row.key]);
                return (
                  <li key={row.key} className="flex flex-wrap items-center gap-3 text-sm">
                    <label className="flex min-w-64 items-center gap-2">
                      <input
                        type="checkbox"
                        disabled={!row.connected || row.models.length === 0}
                        checked={on}
                        onChange={(e) => changed(setChosen)({ ...chosen, [row.key]: e.target.checked ? row.models[0] : null })}
                      />
                      <span className={row.connected ? "" : "text-neutral-400"}>{row.title}</span>
                    </label>
                    {row.models.length > 1 && (
                      <select
                        className={`${inputClass} w-auto`}
                        disabled={!on}
                        value={chosen[row.key] ?? row.models[0]}
                        onChange={(e) => changed(setChosen)({ ...chosen, [row.key]: e.target.value })}
                      >
                        {row.models.map((m) => (
                          <option key={m}>{m}</option>
                        ))}
                      </select>
                    )}
                    {!row.connected && (
                      <Link href="/settings" className="text-xs text-neutral-500 underline">
                        {row.provider === "ollama" ? "Not running" : "Connect"}
                      </Link>
                    )}
                    {row.note && row.connected && <span className="text-xs text-neutral-500">{row.note}</span>}
                  </li>
                );
              })}
            </ul>
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <Field label="Answers per question" hint="AI answers vary; more samples give tighter ranges.">
                <input type="number" min={1} max={10} className={inputClass} value={samples} onChange={(e) => changed(setSamples)(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} />
              </Field>
              <Field label="Search from country (optional)" hint="Two letters, e.g. IN. Claude and ChatGPT localise search with it.">
                <input className={inputClass} maxLength={2} value={country} onChange={(e) => changed(setCountry)(e.target.value.toUpperCase())} placeholder="IN" />
              </Field>
            </div>
          </>
        )}
      </Panel>

      {formError && <ErrorNote message={formError} />}

      {how === "paste" ? (
        <button type="button" className={buttonClass} disabled={busy} onClick={startPaste}>
          {busy ? "Preparing…" : "Start pasting answers"}
        </button>
      ) : !estimate ? (
        <button type="button" className={buttonClass} disabled={busy} onClick={getEstimate}>
          {busy ? "Estimating…" : "Estimate the cost"}
        </button>
      ) : (
        <EstimatePanel
          estimate={estimate}
          budget={budget}
          setBudget={setBudget}
          repeatEvery={repeatEvery}
          setRepeatEvery={setRepeatEvery}
          busy={busy}
          onStart={start}
          onCancel={() => setEstimate(null)}
        />
      )}

      <div id="run-view" className="scroll-mt-4">
        {runId && <RunView key={runId} runId={runId} tips={tips} onFinished={loadRuns} onRepeat={repeat} />}
      </div>

      {/* Shown while background runs are on even with no schedules, so they can always be turned off. */}
      {schedules && (schedules.schedules.length > 0 || schedules.background.installed) && (
        <SchedulesPanel view={schedules} onChanged={loadRuns} onShowRun={showRun} />
      )}

      {runs.length > 0 && (
        <Panel title="Past runs">
          <ul className="divide-y divide-neutral-200 text-sm dark:divide-neutral-800">
            {runs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-2">
                <button type="button" className="font-medium underline" onClick={() => showRun(r.id)}>
                  {r.brand ?? "?"}: {r.pack}
                </button>
                <span className="text-neutral-500">{new Date(r.created_at).toLocaleString()}</span>
                <Badge tone={r.status === "complete" ? "good" : r.status === "running" || r.status === "open" ? "neutral" : "warning"}>
                  {r.status === "open" ? "pasting" : r.status}
                </Badge>
                {r.schedule_id && <Badge>scheduled</Badge>}
                <span className="text-neutral-500">{r.engines.join(", ")}</span>
                {r.mode === "manual" ? (
                  <span className="text-neutral-500">
                    pasted {r.done ?? 0} of {r.planned ?? 0}
                  </span>
                ) : (
                  typeof r.spent_usd === "number" && <span className="text-neutral-500">{usd(r.spent_usd)}</span>
                )}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function EstimatePanel({
  estimate,
  budget,
  setBudget,
  repeatEvery,
  setRepeatEvery,
  busy,
  onStart,
  onCancel,
}: {
  estimate: Estimate;
  budget: string;
  setBudget: (value: string) => void;
  repeatEvery: Every | "";
  setRepeatEvery: (value: Every | "") => void;
  busy: boolean;
  onStart: () => void;
  onCancel: () => void;
}) {
  const blocked = estimate.problems.length > 0;
  const limit = Number.parseFloat(budget);
  const hasLimit = Number.isFinite(limit) && limit > 0;
  // A schedule spends money while nobody is watching, so it needs a limit, and one the estimate fits under.
  const repeatProblem = !repeatEvery
    ? null
    : !hasLimit
      ? "Set a spending limit to repeat this run: each scheduled run stops there."
      : limit < estimate.total_usd
        ? `The limit is below the estimate (~${usd(estimate.total_usd)}), so every scheduled run would be skipped. Raise it.`
        : null;
  return (
    <Panel title="4. Check the cost">
      <p className="mb-3 text-sm">
        {estimate.prompts} questions × {estimate.samples} answers each × {estimate.engines.length} engine
        {estimate.engines.length === 1 ? "" : "s"} = <strong>{estimate.answers} answers</strong>.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-neutral-500">
            <tr>
              <th className="py-2 pr-3">Engine</th>
              <th className="py-2 pr-3">Answers</th>
              <th className="py-2 pr-3">Each</th>
              <th className="py-2 pr-3">Total</th>
              <th className="py-2">Based on</th>
            </tr>
          </thead>
          <tbody>
            {estimate.engines.map((row) => (
              <tr key={row.engine} className="border-t border-neutral-200 dark:border-neutral-800">
                <td className="py-2 pr-3">{row.label}</td>
                <td className="py-2 pr-3">{row.answers}</td>
                <td className="py-2 pr-3">~{usd(row.per_answer_usd)}</td>
                <td className="py-2 pr-3">~{usd(row.total_usd)}</td>
                <td className="py-2 text-neutral-500">{row.basis}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-sm">
        Estimated total: <strong>~{usd(estimate.total_usd)}</strong>, billed by the providers to your accounts. The real
        cost depends on how much each engine searches and writes; Indexa records what each answer actually used. Prices
        checked {estimate.prices_checked}.
      </p>
      {estimate.warnings.map((w) => (
        <p key={w} className="mt-1 text-sm text-amber-700 dark:text-amber-300">
          {w}
        </p>
      ))}
      {blocked && (
        <div className="mt-3 space-y-1">
          {estimate.problems.map((p) => (
            <ErrorNote key={p} message={p} />
          ))}
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-end gap-3">
        <Field label="Stop when spending reaches (USD)" hint="Answers already in progress finish, so it can go slightly over.">
          <input
            className={`${inputClass} w-40`}
            inputMode="decimal"
            value={budget}
            onChange={(e) => setBudget(e.target.value)}
            placeholder={repeatEvery ? "required" : "no limit"}
          />
        </Field>
        <Field label="Repeat" hint="Asks again on its own, within the limit.">
          <select className={`${inputClass} w-44`} value={repeatEvery} onChange={(e) => setRepeatEvery(e.target.value as Every | "")}>
            <option value="">Just this once</option>
            <option value="week">Every week</option>
            <option value="2weeks">Every 2 weeks</option>
            <option value="month">Every month</option>
          </select>
        </Field>
        <button type="button" className={buttonClass} disabled={busy || blocked || !!repeatProblem} onClick={onStart}>
          {busy ? "Starting…" : repeatEvery ? `Start and repeat: ~${usd(estimate.total_usd)} a run` : `Start: ~${usd(estimate.total_usd)}`}
        </button>
        <button type="button" className={secondaryButtonClass} onClick={onCancel}>
          Change something
        </button>
      </div>
      {repeatEvery && (
        <div className="mt-3 text-sm">
          {repeatProblem ? (
            <ErrorNote message={repeatProblem} />
          ) : (
            <p className="text-neutral-600 dark:text-neutral-400">
              This run starts now, then the same questions are asked again {EVERY[repeatEvery]}. Each run stops at {usd(limit)}.
              Before each one the cost is estimated again: if it&apos;s over {usd(limit)}, or an engine is no longer connected,
              that run is skipped and the reason shown under Schedules. Scheduled runs happen while Indexa is open, or in the
              background if you turn that on under Schedules.
            </p>
          )}
        </div>
      )}
    </Panel>
  );
}

// -- schedules ------------------------------------------------------------------

function SchedulesPanel({ view, onChanged, onShowRun }: { view: SchedulesView; onChanged: () => void; onShowRun: (id: string) => void }) {
  // A message shows next to what it's about: a schedule (its ID), "limit" or "background".
  const [note, setNote] = useState<{ at: string; text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [limit, setLimit] = useState(view.monthly_limit_usd ? view.monthly_limit_usd.toFixed(2) : "");

  const act = async (at: string, key: string, run: () => Promise<unknown>, after?: (result: unknown) => string | void) => {
    setBusy(key);
    setNote(null);
    try {
      const result = await run();
      const text = after?.(result);
      if (text) setNote({ at, text, ok: true });
      onChanged();
    } catch (e) {
      setNote({ at, text: e instanceof Error ? e.message : String(e), ok: false });
    } finally {
      setBusy(null);
    }
  };
  const saveLimit = () => {
    const amount = Number.parseFloat(limit);
    const value = limit.trim() === "" ? null : amount;
    if (value !== null && !(Number.isFinite(value) && value > 0))
      return setNote({ at: "limit", text: "Enter an amount in US dollars, or leave it empty for no monthly limit.", ok: false });
    act("limit", "limit", () => api("/visibility/schedules/limit", { monthly_limit_usd: value }), () =>
      value === null ? "No monthly limit for scheduled runs." : `Scheduled runs can spend at most ${usd(value)} a month.`,
    );
  };
  const noteFor = (at: string) =>
    note?.at === at ? (
      note.ok ? (
        <p className="mt-2 text-sm text-emerald-700 dark:text-emerald-300">{note.text}</p>
      ) : (
        <div className="mt-2">
          <ErrorNote message={note.text} />
        </div>
      )
    ) : null;
  const background = view.background;

  return (
    <Panel title="Schedules">
      {view.schedules.length === 0 && (
        <p className="text-sm text-neutral-600 dark:text-neutral-400">
          No schedules. To add one, choose how often to repeat when you check the cost of a run.
        </p>
      )}
      <ul className="divide-y divide-neutral-200 text-sm dark:divide-neutral-800">
        {view.schedules.map((s) => {
          const latest = s.events[0];
          return (
            <li key={s.id} className="space-y-1 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{s.label}</span>
                <Badge tone={s.enabled ? "good" : "neutral"}>{s.enabled ? s.every_label : "paused"}</Badge>
              </div>
              <p className="text-neutral-600 dark:text-neutral-400">
                Up to {usd(s.cap_usd)} a run · {s.enabled ? `next run ${when(s.next_run_at)}` : "won't run until resumed"}
                {s.last && (
                  <>
                    {" · last run "}
                    <button type="button" className="underline" onClick={() => onShowRun(s.last!.run_id)}>
                      {when(s.last.created_at)}
                    </button>
                    {`: ${s.last.status}${typeof s.last.spent_usd === "number" ? `, ${usd(s.last.spent_usd)}` : ""}`}
                  </>
                )}
              </p>
              {latest?.kind === "skipped" && (
                <p className="text-amber-700 dark:text-amber-300">
                  Skipped {when(latest.at)}: {latest.reason}
                </p>
              )}
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  className={secondaryButtonClass}
                  disabled={busy !== null}
                  onClick={() =>
                    act(s.id, `run-${s.id}`, () => api<{ id: string }>(`/visibility/schedules/${s.id}/run`, {}), (r) => {
                      onShowRun((r as { id: string }).id);
                    })
                  }
                >
                  {busy === `run-${s.id}` ? "Starting…" : "Run now"}
                </button>
                <button
                  type="button"
                  className={secondaryButtonClass}
                  disabled={busy !== null}
                  onClick={() => act(s.id, `pause-${s.id}`, () => api(`/visibility/schedules/${s.id}/${s.enabled ? "pause" : "resume"}`, {}))}
                >
                  {s.enabled ? "Pause" : "Resume"}
                </button>
                {removing === s.id ? (
                  <>
                    <span className="self-center">Remove this schedule? Its runs stay.</span>
                    <button type="button" className={secondaryButtonClass} disabled={busy !== null} onClick={() => act(s.id, `remove-${s.id}`, () => api(`/visibility/schedules/${s.id}`, undefined, "DELETE"), () => setRemoving(null))}>
                      Yes, remove
                    </button>
                    <button type="button" className={secondaryButtonClass} onClick={() => setRemoving(null)}>
                      Keep it
                    </button>
                  </>
                ) : (
                  <button type="button" className={secondaryButtonClass} disabled={busy !== null} onClick={() => setRemoving(s.id)}>
                    Remove
                  </button>
                )}
              </div>
              {noteFor(s.id)}
            </li>
          );
        })}
      </ul>

      <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-neutral-200 pt-4 dark:border-neutral-800">
        <Field
          label="Monthly limit for all scheduled runs (USD)"
          hint={`This month: ${usd(view.month_spent_usd)} spent or set aside for runs in progress. A run that could go past the limit is skipped.`}
        >
          <input className={`${inputClass} w-40`} inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} placeholder="no limit" />
        </Field>
        <button type="button" className={secondaryButtonClass} disabled={busy !== null} onClick={saveLimit}>
          Save limit
        </button>
      </div>
      {noteFor("limit")}

      <div className="mt-4 border-t border-neutral-200 pt-4 text-sm dark:border-neutral-800">
        <p className="font-medium">Background runs: {background.installed ? "on" : "off"}</p>
        {!background.supported ? (
          <p className="mt-1 text-neutral-600 dark:text-neutral-400">Not available on this system: schedules run while Indexa is open.</p>
        ) : background.installed ? (
          <p className="mt-1 text-neutral-600 dark:text-neutral-400">
            {background.method} checks every hour, while you&apos;re signed in to this computer, and runs any schedule that&apos;s due,
            even when Indexa is closed.
          </p>
        ) : (
          <p className="mt-1 text-neutral-600 dark:text-neutral-400">
            Schedules run only while Indexa is open (it checks every 10 minutes). Turning this on adds an hourly task to{" "}
            {background.method} on this computer that runs <code className="text-xs">indexa visibility schedule run-due</code>,
            so due runs happen even when Indexa is closed. You can turn it off here at any time.
          </p>
        )}
        {background.supported && (
          <button
            type="button"
            className={`${secondaryButtonClass} mt-2`}
            disabled={busy !== null}
            onClick={() =>
              act("background", "background", () => api<{ message: string }>("/visibility/schedules/background", { enabled: !background.installed }), (r) =>
                (r as { message: string }).message,
              )
            }
          >
            {busy === "background" ? "Working…" : background.installed ? "Turn background runs off" : "Turn background runs on"}
          </button>
        )}
        {noteFor("background")}
      </div>
    </Panel>
  );
}

// -- a run, live and finished ---------------------------------------------------

function RunView({ runId, tips, onFinished, onRepeat }: { runId: string; tips: string[]; onFinished: () => void; onRepeat: (report: Report) => void }) {
  const [state, setState] = useState<RunState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bumped to reload after finishing or reopening a paste run
  const finished = useRef(false);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let alive = true;
    finished.current = false;
    const poll = () => {
      api<RunState>(`/visibility/runs/${runId}`)
        .then((data) => {
          if (!alive) return;
          setState(data);
          setError(null);
          if (data.running) timer = setTimeout(poll, 2000);
          else if (!finished.current) {
            finished.current = true;
            onFinished();
          }
        })
        .catch((e: Error) => alive && setError(e.message));
    };
    poll();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [runId, onFinished, version]);

  if (error) return <ErrorNote message={error} />;
  if (!state) return <Loading label="Loading the run…" />;
  const { progress, report } = state;
  const manual = report.run.mode === "manual";
  const reload = () => {
    setVersion((v) => v + 1);
    setTimeout(() => document.getElementById("run-view")?.scrollIntoView({ behavior: "smooth", block: "start" }), 100);
  };
  if (manual && state.status === "open") return <PasteView runId={runId} tips={tips} onSaved={onFinished} onDone={reload} />;
  const reopen = manual
    ? () =>
        api(`/visibility/runs/${runId}/reopen`, {})
          .then(reload)
          .catch((e: Error) => setError(e.message))
    : undefined;
  const share = progress.planned ? progress.done / progress.planned : 0;

  return (
    <div className="space-y-6">
      {state.running ? (
        <Panel
          title="Asking the AI engines…"
          actions={
            <button type="button" className={secondaryButtonClass} onClick={() => api(`/visibility/runs/${runId}/cancel`, {}).catch(() => undefined)}>
              Stop
            </button>
          }
        >
          <div className="h-2 overflow-hidden rounded bg-neutral-200 dark:bg-neutral-800" role="progressbar" aria-valuenow={progress.done} aria-valuemax={progress.planned}>
            <div className="h-full bg-neutral-900 transition-all dark:bg-white" style={{ width: `${Math.round(share * 100)}%` }} />
          </div>
          <p className="mt-2 text-sm text-neutral-500">
            {progress.done} of {progress.planned} answers · {progress.errors} errors · about {usd(progress.spent_usd)} spent. You can leave
            this page; the run keeps going while Indexa is open.
          </p>
        </Panel>
      ) : (
        <RunStatusNote state={state} />
      )}
      {Object.entries(progress.engine_errors).map(([engine, message]) => (
        <ErrorNote key={engine} message={`${engine} stopped: ${message}`} />
      ))}
      {report.totals.answered > 0 && <VisibilityReport report={report} runId={runId} onRepeat={state.running ? undefined : onRepeat} onReopen={reopen} />}
    </div>
  );
}

function RunStatusNote({ state }: { state: RunState }) {
  const reason = state.report.run.stop_reason;
  const manual = state.report.run.mode === "manual";
  const text =
    state.status === "complete"
      ? null
      : manual
        ? `Finished with ${state.report.totals.answered} of ${state.report.run.planned ?? "?"} answers pasted. The results below use those; reopen the run to add more.`
      : reason === "budget"
        ? "Stopped at the spending limit. The answers so far are below."
        : reason === "cancelled"
          ? "Stopped. The answers so far are below."
          : reason === "interrupted"
            ? "This run was stopped when Indexa closed. The answers it got are below."
            : `The run ${state.status}: ${reason ?? "see the errors"}.`;
  return text ? <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200">{text}</p> : null;
}

/** A rate with its 95% interval drawn as a bar. */
function RateCell({ rate }: { rate: Rate }) {
  if (!rate.n || rate.rate === null || rate.low === null || rate.high === null) return <span className="text-neutral-400">–</span>;
  return (
    <div className="min-w-36" title={`${rate.k} of ${rate.n}; 95% interval ${pct(rate.low)}–${pct(rate.high)}`}>
      <div className="flex items-baseline gap-2">
        <span className="font-medium">{pct(rate.rate)}</span>
        <span className="text-xs text-neutral-500">
          {rate.k}/{rate.n} · {pct(rate.low)}–{pct(rate.high)}
        </span>
      </div>
      <div className="relative mt-1 h-1.5 rounded bg-neutral-100 dark:bg-neutral-800">
        <div className="absolute h-full rounded bg-neutral-300 dark:bg-neutral-600" style={{ left: `${rate.low * 100}%`, width: `${(rate.high - rate.low) * 100}%` }} />
        <div className="absolute -top-0.5 h-2.5 w-0.5 bg-neutral-900 dark:bg-white" style={{ left: `${rate.rate * 100}%` }} />
      </div>
    </div>
  );
}

function Headline({ label, rate, children }: { label: string; rate: Rate; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
      <div className="text-2xl font-semibold">{pct(rate.rate)}</div>
      <div className="text-xs text-neutral-500">
        {label} · {rate.k} of {rate.n} answers
        {rate.n > 0 && ` · 95% range ${pct(rate.low)}–${pct(rate.high)}`}
      </div>
      {children}
    </div>
  );
}

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase text-neutral-500">
          <tr>
            {head.map((h) => (
              <th key={h} className="py-2 pr-4">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-neutral-200 dark:divide-neutral-800">{children}</tbody>
      </table>
    </div>
  );
}

function VisibilityReport({ report, runId, onRepeat, onReopen }: { report: Report; runId: string; onRepeat?: (report: Report) => void; onReopen?: () => void }) {
  const [answers, setAnswers] = useState<AnswerRow[] | null>(null);
  const competitorNames = Object.keys(report.overall.competitors);
  const engineLabels = Object.fromEntries(report.by_engine.map((e) => [e.engine, e.label]));
  const manual = report.run.mode === "manual";

  return (
    <div className="space-y-6">
      <Panel
        title={`${report.brand.brand_name}: ${report.pack.name}`}
        actions={
          <div className="flex gap-2">
            <a className={secondaryButtonClass} href={`/api/visibility/runs/${runId}/report.md`}>
              Download report
            </a>
            {onReopen && (
              <button type="button" className={secondaryButtonClass} onClick={onReopen}>
                Add or change answers
              </button>
            )}
            {onRepeat && (
              <button type="button" className={secondaryButtonClass} onClick={() => onRepeat(report)}>
                Run again
              </button>
            )}
          </div>
        }
      >
        <p className="mb-4 text-sm text-neutral-500">
          {report.totals.answered} answers, {report.totals.unbranded_answers} of them to questions that don&apos;t name the brand (the
          figures below). {new Date(report.run.created_at).toLocaleString()}.
        </p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Headline label="Mention the brand" rate={report.overall.mentioned} />
          <Headline label="Cite the brand's site" rate={report.overall.cited} />
          <Headline label="Looked at the brand's site" rate={report.overall.in_sources} />
          <Headline label="Name it before competitors" rate={report.overall.first_named} />
        </div>
        <p className="mt-4 rounded-md bg-neutral-50 p-3 text-xs text-neutral-600 dark:bg-neutral-950 dark:text-neutral-400">{report.disclaimer}</p>
      </Panel>

      <ChangeOverTime report={report} />

      <Panel title={manual ? "By app" : "By engine"}>
        <Table head={manual ? ["App", "Mentioned", "Site cited", "Avg. position"] : ["Engine", "Mentioned", "Site cited", "Avg. position", "Spent"]}>
          {report.by_engine.map((e) => (
            <tr key={e.engine}>
              <td className="py-2 pr-4">
                {e.label}
                {e.web_search === false && <span className="block text-xs text-neutral-500">no web search</span>}
              </td>
              <td className="py-2 pr-4">
                <RateCell rate={e.mentioned} />
              </td>
              <td className="py-2 pr-4">
                <RateCell rate={e.cited} />
              </td>
              <td className="py-2 pr-4">{e.average_position ? e.average_position.toFixed(1) : "–"}</td>
              {!manual && <td className="py-2 pr-4">{usd(e.cost_usd)}</td>}
            </tr>
          ))}
        </Table>
      </Panel>

      {report.by_language.length > 1 && (
        <Panel title="By language">
          <Table head={["Language", "Mentioned", "Site cited"]}>
            {report.by_language.map((l) => (
              <tr key={l.language}>
                <td className="py-2 pr-4">{l.name}</td>
                <td className="py-2 pr-4">
                  <RateCell rate={l.mentioned} />
                </td>
                <td className="py-2 pr-4">
                  <RateCell rate={l.cited} />
                </td>
              </tr>
            ))}
          </Table>
        </Panel>
      )}

      {competitorNames.length > 0 && (
        <Panel title="Against competitors">
          <Table head={["Brand", "Mentioned", "Site cited"]}>
            <tr>
              <td className="py-2 pr-4 font-medium">{report.brand.brand_name}</td>
              <td className="py-2 pr-4">
                <RateCell rate={report.overall.mentioned} />
              </td>
              <td className="py-2 pr-4">
                <RateCell rate={report.overall.cited} />
              </td>
            </tr>
            {competitorNames.map((name) => (
              <tr key={name}>
                <td className="py-2 pr-4">{name}</td>
                <td className="py-2 pr-4">
                  <RateCell rate={report.overall.competitors[name].mentioned} />
                </td>
                <td className="py-2 pr-4">
                  <RateCell rate={report.overall.competitors[name].cited} />
                </td>
              </tr>
            ))}
          </Table>
        </Panel>
      )}

      <Panel title="By question">
        <Table head={["Question", manual ? "App" : "Engine", "Mentioned", "Site cited"]}>
          {report.by_prompt.map((row) => (
            <tr key={`${row.intent}-${row.language}-${row.engine}`}>
              <td className="py-2 pr-4">
                {row.prompt}
                {row.branded && <span className="block text-xs text-neutral-500">names the brand</span>}
              </td>
              <td className="py-2 pr-4 text-neutral-500">{engineLabels[row.engine] ?? row.engine}</td>
              <td className="py-2 pr-4">
                <RateCell rate={row.mentioned} />
              </td>
              <td className="py-2 pr-4">
                <RateCell rate={row.cited} />
              </td>
            </tr>
          ))}
        </Table>
      </Panel>

      {report.top_cited_domains.length > 0 && (
        <Panel title="Sites the answers cite most">
          <Table head={["Site", "Answers citing it", ""]}>
            {report.top_cited_domains.map((d) => (
              <tr key={d.domain}>
                <td className="py-2 pr-4">{d.domain}</td>
                <td className="py-2 pr-4">
                  {d.answers} ({pct(d.share)})
                </td>
                <td className="py-2 pr-4">{d.tracked && <Badge tone={d.tracked === report.brand.brand_name ? "good" : "neutral"}>{d.tracked}</Badge>}</td>
              </tr>
            ))}
          </Table>
          <p className="mt-3 text-xs text-neutral-500">
            Sites that AI answers in your category keep citing are where being mentioned or listed matters most.
          </p>
        </Panel>
      )}

      {report.representation.length > 0 && (
        <Panel title="How the answers describe the brand">
          {report.official_descriptions.length > 0 && (
            <blockquote className="mb-3 border-l-2 border-neutral-300 pl-3 text-sm text-neutral-600">{report.official_descriptions[0]}</blockquote>
          )}
          <ul className="space-y-2 text-sm">
            {report.representation.map((item, i) => (
              <li key={i}>
                <span className="text-xs text-neutral-500">
                  {engineLabels[item.engine] ?? item.engine} · {languageName(item.language)} · {item.intent}
                </span>
                <p>{item.text}</p>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-neutral-500">Check these against the facts. Wrong details are worth correcting on your site and in the places that cite you.</p>
        </Panel>
      )}

      <Panel
        title="Every answer"
        actions={
          !answers && (
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() => api<AnswerRow[]>(`/visibility/runs/${runId}/answers`).then(setAnswers).catch(() => undefined)}
            >
              Show
            </button>
          )
        }
      >
        {answers ? (
          <ul className="space-y-4 text-sm">
            {answers.map((a) => (
              <li key={a.id} className="space-y-1">
                <p className="text-xs text-neutral-500">
                  {a.engine} · {languageName(a.language)} · {a.intent} · answer {a.sample} · {a.outcome}
                </p>
                <p className="font-medium">{a.prompt}</p>
                {a.error ? <p className="text-red-700">{a.error}</p> : <p className="whitespace-pre-wrap">{a.text}</p>}
                {a.citations && a.citations.length > 0 && (
                  <p className="text-xs text-neutral-500">Cites: {[...new Set(a.citations.map((c) => c.domain))].join(", ")}</p>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-neutral-500">The full text of every answer, {manual ? "as pasted" : "as the engines gave it"}.</p>
        )}
      </Panel>

      {report.errors.length > 0 && (
        <Panel title="Errors">
          <ul className="space-y-1 text-sm">
            {report.errors.map((e, i) => (
              <li key={i}>
                {e.engine} · {e.intent} ({e.language}): {e.error}
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <p className="text-xs text-neutral-500">
        {manual ? (
          "Pasted by hand from the apps, so it cost nothing."
        ) : (
          <>
            Spent about {usd(report.cost.spent_usd)}
            {report.cost.estimated_usd !== null && ` (estimated ${usd(report.cost.estimated_usd)})`}. {report.cost.note}
          </>
        )}
      </p>
    </div>
  );
}


// -- paste mode ---------------------------------------------------------------------

function PasteView({ runId, tips, onSaved, onDone }: { runId: string; tips: string[]; onSaved: () => void; onDone: () => void }) {
  const [view, setView] = useState<SlotsView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hideAnswered, setHideAnswered] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<SlotsView>(`/visibility/runs/${runId}/slots`)
      .then(setView)
      .catch((e: Error) => setError(e.message));
  }, [runId]);

  const saved = (slot: Slot, answered: number) => {
    setView((current) => current && { ...current, answered, slots: current.slots.map((s) => (s.key === slot.key ? slot : s)) });
    onSaved();
  };

  const finish = async () => {
    setBusy(true);
    try {
      await api(`/visibility/runs/${runId}/finish`, {});
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  if (error) return <ErrorNote message={error} />;
  if (!view) return <Loading label="Loading the questions…" />;

  // One panel per question (and per extra answer), with a box for each app.
  const groups: { key: string; prompt: string; branded: boolean; sample: number; slots: Slot[] }[] = [];
  for (const slot of view.slots) {
    const key = `${slot.sample}|${slot.intent}|${slot.language}`;
    let group = groups.find((g) => g.key === key);
    if (!group) {
      group = { key, prompt: slot.prompt, branded: slot.branded, sample: slot.sample, slots: [] };
      groups.push(group);
    }
    group.slots.push(slot);
  }
  const perRound = groups.filter((g) => g.sample === 1).length || 1;
  const rounds = groups.length / perRound;
  const share = view.planned ? view.answered / view.planned : 0;
  const finishButton = (
    <button type="button" className={buttonClass} disabled={busy || view.answered === 0} onClick={finish}>
      {busy ? "Finishing…" : "Finish and see results"}
    </button>
  );

  return (
    <div className="space-y-6">
      <Panel
        title="Paste the answers"
        actions={
          <div className="flex gap-2">
            <a className={secondaryButtonClass} href={`/api/visibility/runs/${runId}/answers-file.md`}>
              Download as a file
            </a>
            {finishButton}
          </div>
        }
      >
        <div className="h-2 overflow-hidden rounded bg-neutral-200 dark:bg-neutral-800" role="progressbar" aria-valuenow={view.answered} aria-valuemax={view.planned}>
          <div className="h-full bg-neutral-900 transition-all dark:bg-white" style={{ width: `${Math.round(share * 100)}%` }} />
        </div>
        <p className="mt-2 text-sm text-neutral-500">
          {view.answered} of {view.planned} answers pasted. Each one is saved on this computer when you press Save, so you
          can stop and come back to this run from Past runs.
        </p>
        <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-neutral-600 dark:text-neutral-400">
          {tips.map((tip) => (
            <li key={tip}>{tip}</li>
          ))}
        </ul>
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={hideAnswered} onChange={(e) => setHideAnswered(e.target.checked)} />
          Hide questions already answered
        </label>
      </Panel>

      {groups.map((group, n) => {
        const visible = hideAnswered ? group.slots.filter((s) => !s.answer) : group.slots;
        if (!visible.length) return null;
        return (
          <Panel key={group.key} title={`Question ${(n % perRound) + 1} of ${perRound}${rounds > 1 ? ` · answer ${group.sample} of ${rounds}` : ""}`}>
            <CopyText text={group.prompt} note={group.branded ? "Names the brand: counted separately from the headline figures." : undefined} />
            <div className="mt-4 space-y-6">
              {visible.map((slot) => (
                <PasteSlot key={slot.key} runId={runId} slot={slot} onSaved={saved} />
              ))}
            </div>
          </Panel>
        );
      })}

      <div className="flex items-center gap-3">
        {finishButton}
        <span className="text-sm text-neutral-500">
          Unanswered questions are left out of the results. You can reopen the run later to add them.
        </span>
      </div>
    </div>
  );
}

function CopyText({ text, note }: { text: string; note?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () =>
    navigator.clipboard
      .writeText(text)
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => undefined);
  return (
    <div className="flex items-start gap-3 rounded-md bg-neutral-50 p-3 dark:bg-neutral-950">
      <div className="flex-1">
        <p className="text-sm font-medium">{text}</p>
        {note && <p className="mt-1 text-xs text-neutral-500">{note}</p>}
      </div>
      <button type="button" className={secondaryButtonClass} onClick={copy}>
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

function PasteSlot({ runId, slot, onSaved }: { runId: string; slot: Slot; onSaved: (slot: Slot, answered: number) => void }) {
  const [text, setText] = useState(slot.answer ?? "");
  const [sources, setSources] = useState(slot.sources);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dirty = text.trim() !== (slot.answer ?? "") || sources.trim() !== slot.sources;

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const result = await api<{ slot: Slot; answered: number }>(`/visibility/runs/${runId}/paste`, { key: slot.key, text, sources });
      setText(result.slot.answer ?? "");
      setSources(result.slot.sources);
      onSaved(result.slot, result.answered);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className="font-medium">{slot.label}</span>
        {slot.url && (
          <a href={slot.url} target="_blank" rel="noreferrer" className="text-xs text-neutral-500 underline">
            Open {slot.label} ↗
          </a>
        )}
        {slot.answer && !dirty && (
          <Badge tone="good">
            Saved{slot.links ? ` · ${slot.links} ${slot.links === 1 ? "link" : "links"}` : " · no links"}
          </Badge>
        )}
        {dirty && <span className="text-xs text-amber-700 dark:text-amber-400">Not saved yet</span>}
      </div>
      <textarea
        className={`${inputClass} h-32`}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={`Paste the whole answer from ${slot.label} here`}
        aria-label={`Answer from ${slot.label}`}
      />
      <textarea
        className={`${inputClass} h-14 text-xs`}
        value={sources}
        onChange={(e) => setSources(e.target.value)}
        placeholder="Optional: links the app listed as sources, if they weren't in the copied answer (one per line)"
        aria-label={`Sources listed by ${slot.label}`}
      />
      <div className="flex items-center gap-2">
        <button type="button" className={buttonClass} disabled={!dirty || saving} onClick={save}>
          {saving ? "Saving…" : !text.trim() && slot.answer ? "Remove answer" : "Save"}
        </button>
      </div>
      {error && <ErrorNote message={error} />}
    </div>
  );
}

// -- change over time ---------------------------------------------------------------

const METRIC_NAMES: [keyof Omit<ChangeGroup, "competitors">, string][] = [
  ["mentioned", "Mention the brand"],
  ["cited", "Cite the brand's site"],
  ["in_sources", "Looked at the brand's site"],
  ["first_named", "Name it before competitors"],
];

function ChangeCell({ change }: { change: Change }) {
  if (!change) return <span className="text-neutral-400">–</span>;
  const points = (value: number) => `${value >= 0 ? "+" : "−"}${Math.abs(Math.round(value * 100))}`;
  return (
    <span className="flex flex-wrap items-baseline gap-2">
      <span className="font-medium">{points(change.change)} pts</span>
      <span className="text-xs text-neutral-500">
        range {points(change.low)} to {points(change.high)}
      </span>
      <Badge tone={change.verdict === "up" ? "good" : change.verdict === "down" ? "warning" : "neutral"}>
        {change.verdict === "unclear" ? "no clear change" : change.verdict}
      </Badge>
    </span>
  );
}

function ChangeOverTime({ report }: { report: Report }) {
  const [points, setPoints] = useState<TrendPoint[] | null>(null);
  const [other, setOther] = useState("");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = report.run.id;

  useEffect(() => {
    api<{ runs: TrendPoint[] }>(`/visibility/trend?brand=${encodeURIComponent(report.brand.brand_name)}`)
      .then((data) => {
        setPoints(data.runs);
        // Start with the latest earlier run that asked any of the same engines or apps (others share no
        // questions with this one), then the latest earlier run, then any other.
        const index = data.runs.findIndex((p) => p.id === current);
        const mine = new Set(index >= 0 ? data.runs[index].engines : []);
        const earlier = data.runs.slice(0, Math.max(index, 0)).reverse();
        const previous =
          earlier.find((p) => p.engines.some((e) => mine.has(e))) ?? earlier[0] ?? data.runs.find((p) => p.id !== current);
        if (previous) setOther(previous.id);
      })
      .catch(() => setPoints([]));
  }, [report.brand.brand_name, current]);

  useEffect(() => {
    if (!other) return;
    let alive = true;
    api<Comparison>(`/visibility/compare?before=${encodeURIComponent(other)}&after=${encodeURIComponent(current)}`)
      .then((data) => {
        if (!alive) return;
        setComparison(data);
        setError(null);
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [other, current]);

  if (!points || points.length < 2) return null;
  const others = points.filter((p) => p.id !== current);

  return (
    <Panel title="Change over time">
      <Table head={["Run", "Questions", "Mentioned", "Site cited"]}>
        {points.map((p) => (
          <tr key={p.id} className={p.id === current ? "font-medium" : ""}>
            <td className="py-2 pr-4">
              {new Date(p.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              {p.id === current && <span className="ml-2 text-xs text-neutral-500">this run</span>}
            </td>
            <td className="py-2 pr-4 text-neutral-500">
              {p.pack} · {p.engines.join(", ")}
            </td>
            <td className="py-2 pr-4">
              <RateCell rate={p.mentioned} />
            </td>
            <td className="py-2 pr-4">
              <RateCell rate={p.cited} />
            </td>
          </tr>
        ))}
      </Table>

      <div className="mt-6 space-y-3">
        <Field label="Compare this run with" hint="Only questions both runs asked of the same engine are compared.">
          <select className={`${inputClass} w-auto`} value={other} onChange={(e) => setOther(e.target.value)}>
            {others.map((p) => (
              <option key={p.id} value={p.id}>
                {new Date(p.created_at).toLocaleString()} · {p.pack}
              </option>
            ))}
          </select>
        </Field>
        {error && <ErrorNote message={error} />}
        {comparison &&
          (comparison.questions_compared === 0 ? (
            <p className="text-sm text-neutral-600 dark:text-neutral-400">
              These runs didn&apos;t ask any of the same questions of the same engines, so they can&apos;t be compared. Use the same
              pack, values and engines (&quot;Run again&quot; does that).
            </p>
          ) : (
            <>
              <p className="text-sm text-neutral-500">
                {comparison.questions_compared} question-and-engine pairs compared ({comparison.before.compared_answers} answers before,{" "}
                {comparison.after.compared_answers} after)
                {comparison.before.id === current ? ", with this run as the earlier one" : ""}.
                {comparison.only_before + comparison.only_after > 0 &&
                  ` ${comparison.only_before + comparison.only_after} weren't in both runs and are left out.`}
              </p>
              <Table head={["", "Before", "After", "Change"]}>
                {METRIC_NAMES.map(([key, name]) => (
                  <tr key={key}>
                    <td className="py-2 pr-4">{name}</td>
                    <td className="py-2 pr-4">
                      <RateCell rate={comparison.overall[key].before} />
                    </td>
                    <td className="py-2 pr-4">
                      <RateCell rate={comparison.overall[key].after} />
                    </td>
                    <td className="py-2 pr-4">
                      <ChangeCell change={comparison.overall[key].change} />
                    </td>
                  </tr>
                ))}
                {comparison.by_engine.length > 1 &&
                  comparison.by_engine.map((e) => (
                    <tr key={e.engine}>
                      <td className="py-2 pr-4 text-neutral-500">Mentioned by {e.label}</td>
                      <td className="py-2 pr-4">
                        <RateCell rate={e.mentioned.before} />
                      </td>
                      <td className="py-2 pr-4">
                        <RateCell rate={e.mentioned.after} />
                      </td>
                      <td className="py-2 pr-4">
                        <ChangeCell change={e.mentioned.change} />
                      </td>
                    </tr>
                  ))}
              </Table>
              <p className="text-xs text-neutral-500">
                A change is marked up or down only when its 95% range doesn&apos;t include zero. With a few answers per question,
                most real changes show as &quot;no clear change&quot; until you collect more answers.
              </p>
            </>
          ))}
      </div>
    </Panel>
  );
}
