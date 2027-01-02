"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, ErrorNote, Field, Loading, Panel, buttonClass, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";

// -- types (mirror src/indexa/experiments) -----------------------------------------

type Rate = { k: number; n: number; rate: number | null; low: number | null; high: number | null };
type Change = { change: number; low: number; high: number; verdict: "up" | "down" | "unclear" };
type Comparison = { baseline: Rate; after: Rate; change: Change | null };
type Page = { url: string; role: "treatment" | "control"; label?: string };
type Observation = { id: string; date: string; page: string; k: number; n: number; source: { type: string; run?: string }; note?: string };
type Experiment = {
  id: string;
  name: string;
  hypothesis: string;
  site: string;
  metric: "cited" | "in_sources";
  pages: Page[];
  changes: { id: string; date: string; description: string; pages: string[] }[];
  observations: Observation[];
};
type Analysis = {
  status: string;
  metric: string;
  change_date: string | null;
  groups: Record<"treatment" | "control", Comparison & { observations: number }>;
  difference_in_differences: { difference: number; low: number; high: number; verdict: string } | null;
  pages: (Page & Comparison)[];
  weekly: { week: string; phase: string; treatment: Rate | null; control: Rate | null }[];
  notes: string[];
};
type Shown = { experiment: Experiment; analysis: Analysis };
type Row = { id: string; name: string; site: string; treatment: number; control: number; observations: number; updated_at: string };
type VisibilityRun = { id: string; created_at: string; status: string; brand: string | null; pack: string | null };

const pct = (v: number | null) => (v === null ? "–" : `${Math.round(v * 100)}%`);
const rateText = (r: Rate | null) => (!r || !r.n ? "–" : `${pct(r.rate)} (${r.k}/${r.n}, ${pct(r.low)}–${pct(r.high)})`);
const points = (v: number) => `${v > 0 ? "+" : ""}${Math.round(v * 100)} pts`;
const changeText = (c: Change | null) => (c ? `${points(c.change)} (${points(c.low)} to ${points(c.high)})` : "–");
const lines = (text: string) =>
  text
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
const whole = (text: string) => /^\d+$/.test(text.trim());
const today = () => new Date().toISOString().slice(0, 10);

function useError() {
  const [error, setError] = useState("");
  const wrap = useCallback(async (task: () => Promise<void>) => {
    setError("");
    try {
      await task();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);
  return [error, wrap] as const;
}

// -- creating ------------------------------------------------------------------------

function NewExperiment({ onCreated }: { onCreated: (shown: Shown) => void }) {
  const [form, setForm] = useState({ id: "", name: "", site: "", treatment: "", control: "", hypothesis: "", metric: "cited" });
  const [error, wrap] = useError();
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((now) => ({ ...now, [key]: e.target.value }));
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        void wrap(async () => {
          const shown = await api<Shown>("/experiments", { ...form, treatment: lines(form.treatment), control: lines(form.control) });
          onCreated(shown);
        });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name" hint="What it tests, in a few words.">
          <input className={inputClass} value={form.name} onChange={set("name")} required />
        </Field>
        <Field label="ID" hint="Lower-case letters, digits and hyphens, e.g. pricing-faq.">
          <input className={inputClass} value={form.id} onChange={set("id")} required pattern="[a-z0-9][a-z0-9\-]{1,62}[a-z0-9]" title="3 to 64 lower-case letters, digits and hyphens" />
        </Field>
      </div>
      <Field label="Site">
        <input className={inputClass} value={form.site} onChange={set("site")} placeholder="https://example.com" required />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Treatment pages" hint="Pages you will change, one per line.">
          <textarea className={inputClass} rows={3} value={form.treatment} onChange={set("treatment")} required />
        </Field>
        <Field label="Control pages" hint="Similar pages you won't change, one per line.">
          <textarea className={inputClass} rows={3} value={form.control} onChange={set("control")} required />
        </Field>
      </div>
      <Field label="Hypothesis (optional)" hint="What you expect, e.g. “An FAQ section gets the page cited more.”">
        <input className={inputClass} value={form.hypothesis} onChange={set("hypothesis")} />
      </Field>
      <Field label="Count answers that">
        <select className={inputClass} value={form.metric} onChange={set("metric")}>
          <option value="cited">cite the page</option>
          <option value="in_sources">cite the page or list it among their sources</option>
        </select>
      </Field>
      <button type="submit" className={buttonClass}>
        Create
      </button>
      {error && <ErrorNote message={error} />}
    </form>
  );
}

// -- one experiment ---------------------------------------------------------------------

function ExperimentView({ shown, runs, onChange, onDeleted }: { shown: Shown; runs: VisibilityRun[]; onChange: (s: Shown) => void; onDeleted: () => void }) {
  const { experiment: e, analysis: a } = shown;
  const [error, wrap] = useError();
  const [runId, setRunId] = useState("");
  const [manual, setManual] = useState({ page: e.pages[0]?.url ?? "", k: "", n: "", date: today(), note: "" });
  const [change, setChange] = useState({ description: "", date: today() });
  const [confirmDelete, setConfirmDelete] = useState(false);
  const did = a.difference_in_differences;
  const recorded = new Set(e.observations.map((o) => o.source.run).filter(Boolean));

  return (
    <div className="space-y-6">
      <Panel
        title={e.name}
        actions={
          <span className="flex items-center gap-2">
            <Badge>{a.status}</Badge>
            <a className={secondaryButtonClass} href={`/api/experiments/${e.id}/report.md`}>
              Download Markdown
            </a>
          </span>
        }
      >
        <div className="space-y-3 text-sm">
          {e.hypothesis && (
            <p>
              <span className="font-medium">Hypothesis:</span> {e.hypothesis}
            </p>
          )}
          <p className="text-neutral-600 dark:text-neutral-400">Measured: how often each page is {a.metric} (hits of answers, with a 95% interval).</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-neutral-500">
                <tr>
                  <th className="py-1 pr-3 font-medium">Group</th>
                  <th className="py-1 pr-3 font-medium">Baseline</th>
                  <th className="py-1 pr-3 font-medium">After the change</th>
                  <th className="py-1 font-medium">Change</th>
                </tr>
              </thead>
              <tbody>
                {(["treatment", "control"] as const).map((role) => {
                  const g = a.groups[role];
                  return (
                    <tr key={role} className="border-t border-neutral-200 dark:border-neutral-800">
                      <td className="py-1 pr-3 capitalize">{role}</td>
                      <td className="py-1 pr-3">{rateText(g.baseline)}</td>
                      <td className="py-1 pr-3">{rateText(g.after)}</td>
                      <td className="py-1">
                        {changeText(g.change)} {g.change && <Badge tone={g.change.verdict === "unclear" ? "neutral" : g.change.verdict === "up" ? "good" : "warning"}>{g.change.verdict}</Badge>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {did && (
            <p>
              <span className="font-medium">Treatment&apos;s change minus control&apos;s:</span> {points(did.difference)} (95% interval {points(did.low)} to{" "}
              {points(did.high)}): {did.verdict}.
            </p>
          )}
          <ul className="ml-5 list-disc text-neutral-600 dark:text-neutral-400">
            {a.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      </Panel>

      <Panel title="Pages">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-neutral-500">
              <tr>
                <th className="py-1 pr-3 font-medium">Page</th>
                <th className="py-1 pr-3 font-medium">Role</th>
                <th className="py-1 pr-3 font-medium">Baseline</th>
                <th className="py-1 font-medium">After</th>
              </tr>
            </thead>
            <tbody>
              {a.pages.map((p) => (
                <tr key={p.url} className="border-t border-neutral-200 dark:border-neutral-800">
                  <td className="break-all py-1 pr-3">{p.url}</td>
                  <td className="py-1 pr-3">{p.role}</td>
                  <td className="py-1 pr-3">{rateText(p.baseline)}</td>
                  <td className="py-1">{rateText(p.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel title="Record a measurement">
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-end gap-3">
            <Field label="From a saved AI visibility run" hint={runs.length ? "Counts, for every page, the unbranded answers that cite it." : <>No saved runs yet: run the <Link className="underline" href="/tools/ai-visibility-tracker">AI visibility tracker</Link> first.</>}>
              <select className={inputClass} value={runId} onChange={(ev) => setRunId(ev.target.value)}>
                <option value="">Choose a run…</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id} disabled={recorded.has(r.id)}>
                    {r.created_at.slice(0, 10)} · {r.brand ?? "?"} · {r.pack ?? ""}
                    {recorded.has(r.id) ? " (recorded)" : ""}
                  </option>
                ))}
              </select>
            </Field>
            <button
              type="button"
              className={buttonClass}
              disabled={!runId}
              onClick={() =>
                void wrap(async () => {
                  onChange(await api<Shown>(`/experiments/${e.id}/observations`, { run: runId }));
                  setRunId("");
                })
              }
            >
              Record
            </button>
          </div>
          <details>
            <summary className="cursor-pointer text-neutral-600 dark:text-neutral-400">Or enter one page&apos;s count by hand</summary>
            <div className="mt-3 grid gap-3 sm:grid-cols-[2fr_5rem_5rem_9rem]">
              <Field label="Page">
                <select className={inputClass} value={manual.page} onChange={(ev) => setManual({ ...manual, page: ev.target.value })}>
                  {e.pages.map((p) => (
                    <option key={p.url} value={p.url}>
                      {p.url} ({p.role})
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Cited in">
                <input className={inputClass} inputMode="numeric" value={manual.k} onChange={(ev) => setManual({ ...manual, k: ev.target.value })} />
              </Field>
              <Field label="of answers">
                <input className={inputClass} inputMode="numeric" value={manual.n} onChange={(ev) => setManual({ ...manual, n: ev.target.value })} />
              </Field>
              <Field label="Date">
                <input className={inputClass} type="date" value={manual.date} onChange={(ev) => setManual({ ...manual, date: ev.target.value })} />
              </Field>
            </div>
            <div className="mt-3 flex items-end gap-3">
              <Field label="Note (optional)">
                <input className={inputClass} value={manual.note} onChange={(ev) => setManual({ ...manual, note: ev.target.value })} />
              </Field>
              <button
                type="button"
                className={secondaryButtonClass}
                disabled={!whole(manual.k) || !whole(manual.n)}
                onClick={() =>
                  void wrap(async () => {
                    onChange(
                      await api<Shown>(`/experiments/${e.id}/observations`, {
                        page: manual.page,
                        k: Number(manual.k),
                        n: Number(manual.n),
                        date: manual.date,
                        note: manual.note,
                      }),
                    );
                    setManual({ ...manual, k: "", n: "", note: "" }); // so a second click can't add it twice
                  })
                }
              >
                Add
              </button>
            </div>
          </details>
          {error && <ErrorNote message={error} />}
        </div>
      </Panel>

      <Panel title="Changes">
        <div className="space-y-3 text-sm">
          {e.changes.length ? (
            <ul className="space-y-1">
              {e.changes.map((c) => (
                <li key={c.id}>
                  <span className="font-medium">{c.date}</span>: {c.description}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-neutral-600 dark:text-neutral-400">
              Measure every page a few times first. When you change the treatment pages (Indexa never changes them itself), record it here.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-[1fr_9rem_auto] sm:items-end">
            <Field label="What you changed">
              <input className={inputClass} value={change.description} onChange={(ev) => setChange({ ...change, description: ev.target.value })} />
            </Field>
            <Field label="On">
              <input className={inputClass} type="date" value={change.date} onChange={(ev) => setChange({ ...change, date: ev.target.value })} />
            </Field>
            <button
              type="button"
              className={secondaryButtonClass}
              disabled={!change.description.trim()}
              onClick={() =>
                void wrap(async () => {
                  onChange(await api<Shown>(`/experiments/${e.id}/changes`, change));
                  setChange({ description: "", date: today() });
                })
              }
            >
              Record change
            </button>
          </div>
        </div>
      </Panel>

      {e.observations.length > 0 && (
        <Panel title="Measurements">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-neutral-500">
                <tr>
                  <th className="py-1 pr-3 font-medium">Date</th>
                  <th className="py-1 pr-3 font-medium">Page</th>
                  <th className="py-1 pr-3 font-medium">Cited</th>
                  <th className="py-1 pr-3 font-medium">From</th>
                  <th className="py-1" />
                </tr>
              </thead>
              <tbody>
                {[...e.observations]
                  .sort((x, y) => y.date.localeCompare(x.date))
                  .map((o) => (
                    <tr key={o.id} className="border-t border-neutral-200 dark:border-neutral-800">
                      <td className="py-1 pr-3">{o.date}</td>
                      <td className="break-all py-1 pr-3">{o.page}</td>
                      <td className="py-1 pr-3">
                        {o.k}/{o.n}
                      </td>
                      <td className="py-1 pr-3 text-neutral-500">{o.source.type === "visibility-run" ? `run ${o.source.run}` : "by hand"}</td>
                      <td className="py-1 text-right">
                        <button
                          type="button"
                          className="text-xs text-neutral-500 underline"
                          onClick={() => void wrap(async () => onChange(await api<Shown>(`/experiments/${e.id}/observations/${o.id}`, undefined, "DELETE")))}
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      <div className="flex items-center gap-3 text-sm">
        {confirmDelete ? (
          <>
            <span>Delete this experiment and its {e.observations.length} measurements? This can&apos;t be undone.</span>
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() =>
                void wrap(async () => {
                  await api(`/experiments/${e.id}`, undefined, "DELETE");
                  onDeleted();
                })
              }
            >
              Delete
            </button>
            <button type="button" className={secondaryButtonClass} onClick={() => setConfirmDelete(false)}>
              Keep it
            </button>
          </>
        ) : (
          <button type="button" className="text-neutral-500 underline" onClick={() => setConfirmDelete(true)}>
            Delete experiment
          </button>
        )}
      </div>
    </div>
  );
}

// -- the page --------------------------------------------------------------------------

export function CitationExperiments() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [runs, setRuns] = useState<VisibilityRun[]>([]);
  const [shown, setShown] = useState<Shown | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, wrap] = useError();

  const load = useCallback(() => wrap(async () => setRows((await api<{ experiments: Row[] }>("/experiments")).experiments)), [wrap]);

  useEffect(() => {
    api<{ experiments: Row[] }>("/experiments")
      .then((data) => setRows(data.experiments))
      .catch(() => setRows([]));
    api<{ runs: VisibilityRun[] }>("/visibility/runs")
      .then((data) => setRuns(data.runs.filter((r) => r.status !== "running")))
      .catch(() => setRuns([]));
  }, []);

  if (!rows) return error ? <ErrorNote message={error} /> : <Loading label="Loading experiments…" />;

  return (
    <div className="space-y-6">
      <Panel
        title="Experiments"
        actions={
          <button type="button" className={secondaryButtonClass} onClick={() => setCreating((c) => !c)}>
            {creating ? "Cancel" : "New experiment"}
          </button>
        }
      >
        {creating ? (
          <NewExperiment
            onCreated={(s) => {
              setCreating(false);
              setShown(s);
              void load();
            }}
          />
        ) : rows.length ? (
          <ul className="divide-y divide-neutral-200 text-sm dark:divide-neutral-800">
            {rows.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <span className="font-medium">{row.name}</span>{" "}
                  <span className="text-neutral-500">
                    {row.treatment} treatment, {row.control} control, {row.observations} measurements
                  </span>
                </span>
                <button type="button" className={secondaryButtonClass} onClick={() => void wrap(async () => setShown(await api<Shown>(`/experiments/${row.id}`)))}>
                  Open
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-neutral-600 dark:text-neutral-400">
            Pick a page you plan to improve and a few similar pages you&apos;ll leave alone. Measure them all with AI visibility runs before and after the
            change, and see whether the changed page gets cited more than the others.
          </p>
        )}
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
      </Panel>
      {shown && (
        <ExperimentView
          key={shown.experiment.id}
          shown={shown}
          runs={runs}
          onChange={(s) => {
            setShown(s);
            void load();
          }}
          onDeleted={() => {
            setShown(null);
            void load();
          }}
        />
      )}
    </div>
  );
}
