"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Badge, ErrorNote, Loading, Panel, buttonClass, inputClass, secondaryButtonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { useStatus } from "@/lib/useStatus";

type Connection = {
  id: string;
  name: string;
  kind: "ai" | "service";
  note: string;
  key_url: string;
  needs_key: boolean;
  sign_in: "ant" | "openrouter" | null;
  env_vars: string[];
  connected: boolean;
  source: string | null;
  description: string;
};

type Notice = { tone: "good" | "error"; text: string };

export function Settings() {
  const params = useSearchParams();
  const status = useStatus();
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(() => {
    // Set by the OpenRouter sign-in callback.
    const error = params.get("error");
    if (error) return { tone: "error", text: error };
    if (params.get("connected") === "openrouter") return { tone: "good", text: "Connected OpenRouter." };
    return null;
  });

  const load = useCallback(() => {
    api<Connection[]>("/connections")
      .then((rows) => {
        setConnections(rows);
        setLoadError(null);
      })
      .catch((error: Error) => setLoadError(error.message));
  }, []);

  useEffect(load, [load]);

  const replace = useCallback((row: Connection) => {
    setConnections((rows) => rows?.map((r) => (r.id === row.id ? row : r)) ?? null);
  }, []);

  const ai = connections?.filter((c) => c.kind === "ai") ?? [];
  const services = connections?.filter((c) => c.kind === "service") ?? [];

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-3xl font-bold">Settings</h1>
        <p className="max-w-3xl text-neutral-600 dark:text-neutral-400">
          Connect the AI providers and services you want Indexa to use, with your own key or sign-in. Keys are kept in
          your system&apos;s credential store and never shown to this page again. Requests go straight from your
          computer to the provider, billed to your account with them.
        </p>
        <p className="max-w-3xl text-sm text-neutral-500">
          The checks in Indexa don&apos;t need AI. Connections power the AI features, starting with the{" "}
          <Link href="/tools/ai-visibility-tracker" className="underline">
            AI visibility tracker
          </Link>
          , which measures how often AI assistants mention and cite your brand.
        </p>
      </header>

      {notice && (
        <p
          role="status"
          className={`rounded-md border p-3 text-sm ${
            notice.tone === "good"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-200"
              : "border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200"
          }`}
        >
          {notice.text}
        </p>
      )}
      {loadError && <ErrorNote message={loadError} />}
      {!connections && !loadError && <Loading label="Checking connections…" />}

      {connections && (
        <>
          <section className="space-y-3">
            <h2 className="text-xl font-semibold">AI providers</h2>
            <div className="grid gap-4 lg:grid-cols-2">
              {ai.map((c) => (
                <ConnectionCard key={c.id} connection={c} onChange={replace} onNotice={setNotice} onReload={load} />
              ))}
            </div>
          </section>
          <section className="space-y-3">
            <h2 className="text-xl font-semibold">Services</h2>
            <div className="grid gap-4 lg:grid-cols-2">
              {services.map((c) => (
                <ConnectionCard key={c.id} connection={c} onChange={replace} onNotice={setNotice} onReload={load} />
              ))}
            </div>
          </section>
        </>
      )}

      <LinkedApps />

      <Panel title="This session">
        {status ? (
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[14rem_1fr]">
            <dt className="text-neutral-500">Version</dt>
            <dd>{status.version}</dd>
            <dt className="text-neutral-500">Local and private addresses</dt>
            <dd>
              {status.allow_private ? (
                "Allowed for this session (started with --allow-private)"
              ) : (
                <>
                  Blocked. To check a development server such as localhost:3000, restart with{" "}
                  <code>indexa --allow-private</code>.
                </>
              )}
            </dd>
            <dt className="text-neutral-500">Largest audit</dt>
            <dd>{status.max_pages_limit.toLocaleString()} pages</dd>
          </dl>
        ) : (
          <Loading label="Loading…" />
        )}
      </Panel>
    </div>
  );
}

function ConnectionCard({
  connection: c,
  onChange,
  onNotice,
  onReload,
}: {
  connection: Connection;
  onChange: (row: Connection) => void;
  onNotice: (notice: Notice | null) => void;
  onReload: () => void;
}) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<Notice | null>(null);
  const fromEnv = c.source?.startsWith("env:") ?? false;

  async function act(label: string, task: () => Promise<void>) {
    setBusy(label);
    setError(null);
    setTestResult(null);
    onNotice(null);
    try {
      await task();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  const saveKey = (event: FormEvent) => {
    event.preventDefault();
    if (!key.trim()) return;
    void act("save", async () => {
      const row = await api<Connection & { message: string }>(`/connections/${c.id}`, { key: key.trim() });
      setKey("");
      onChange(row);
      onNotice({ tone: "good", text: `${c.name}: ${row.message}` });
    });
  };

  const useSignIn = () =>
    act("sign-in", async () => {
      const row = await api<Connection & { message: string }>(`/connections/${c.id}/sign-in`, undefined, "POST");
      onChange(row);
      onNotice({ tone: "good", text: `${c.name}: ${row.message}` });
    });

  const test = () =>
    act("test", async () => {
      const result = await api<{ ok: boolean; message: string }>(`/connections/${c.id}/test`, undefined, "POST");
      setTestResult({ tone: result.ok ? "good" : "error", text: result.message });
    });

  const disconnect = () =>
    act("disconnect", async () => {
      const row = await api<Connection & { message: string }>(`/connections/${c.id}`, undefined, "DELETE");
      onChange(row);
      onNotice({ tone: "good", text: row.message });
    });

  return (
    <Panel
      title={
        <span className="flex items-center gap-2">
          {c.name}
          {c.connected ? <Badge tone="good">Connected</Badge> : <Badge>Not connected</Badge>}
        </span>
      }
    >
      <div className="space-y-4 text-sm">
        <p className="text-neutral-600 dark:text-neutral-400">{c.note}</p>
        {(c.connected || !c.needs_key) && <p>{sentence(c.description)}</p>}
        {fromEnv && (
          <p className="text-neutral-500">
            Set outside Indexa: change or remove the <code>{c.source?.slice(4)}</code> environment variable to change
            this connection.
          </p>
        )}

        {c.connected && c.needs_key && !fromEnv && (
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={test} disabled={busy !== null} className={secondaryButtonClass}>
              {busy === "test" ? "Testing…" : "Test connection"}
            </button>
            <button type="button" onClick={disconnect} disabled={busy !== null} className={secondaryButtonClass}>
              {busy === "disconnect" ? "Disconnecting…" : "Disconnect"}
            </button>
          </div>
        )}

        {!c.needs_key && (
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={onReload} className={secondaryButtonClass}>
              Check again
            </button>
            <a href={c.key_url} target="_blank" rel="noopener noreferrer" className="underline">
              Get Ollama
            </a>
          </div>
        )}

        {c.needs_key && !c.connected && (
          <div className="space-y-4">
            {c.sign_in === "openrouter" && (
              <div className="space-y-1">
                {/* A full-page navigation: the server redirects to OpenRouter and back. */}
                <a href="/api/connect/openrouter/start" className={`${buttonClass} inline-block`}>
                  Sign in with OpenRouter
                </a>
                <p className="text-xs text-neutral-500">Opens OpenRouter, then brings you back here.</p>
              </div>
            )}
            {c.sign_in === "ant" && (
              <div className="space-y-2 rounded-md border border-neutral-200 p-3 dark:border-neutral-800">
                <p className="font-medium">Sign in with the Anthropic CLI</p>
                <p className="text-neutral-600 dark:text-neutral-400">
                  In a terminal, run <code>ant auth login</code> and approve the sign-in in your browser. It uses a
                  Claude Console account, which is separate from a claude.ai subscription. Then:
                </p>
                <button type="button" onClick={useSignIn} disabled={busy !== null} className={buttonClass}>
                  {busy === "sign-in" ? "Checking…" : "Use my ant sign-in"}
                </button>
              </div>
            )}
            <form onSubmit={saveKey} className="space-y-2">
              <label className="block space-y-1">
                <span className="font-medium">{c.sign_in ? "Or paste an API key" : "API key"}</span>
                <input
                  type="password"
                  value={key}
                  onChange={(event) => setKey(event.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="Paste your key"
                  className={inputClass}
                />
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <button type="submit" disabled={busy !== null || !key.trim()} className={buttonClass}>
                  {busy === "save" ? "Checking…" : "Check and save"}
                </button>
                <a href={c.key_url} target="_blank" rel="noopener noreferrer" className="underline">
                  Get a key
                </a>
              </div>
              {c.env_vars.length > 0 && (
                <p className="text-xs text-neutral-500">
                  Or set <code>{c.env_vars[0]}</code> in your environment before starting Indexa.
                </p>
              )}
            </form>
          </div>
        )}

        {error && <ErrorNote message={error} />}
        {testResult && (
          <p className={testResult.tone === "good" ? "text-emerald-700 dark:text-emerald-400" : "text-red-700 dark:text-red-400"}>
            {testResult.text}
          </p>
        )}
      </div>
    </Panel>
  );
}

/** "key stored in …" -> "Key stored in ….", leaving text that already ends a sentence alone. */
function sentence(text: string) {
  const capitalised = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(capitalised) ? capitalised : `${capitalised}.`;
}

type AppLink = {
  id: string;
  name: string;
  installed: boolean;
  linked: boolean;
  settings_file: string;
  docs_url: string;
  manual: string;
};

/** Indexa as an MCP server for AI coding apps, whose own AI then runs Indexa's checks. */
function LinkedApps() {
  const [apps, setApps] = useState<AppLink[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api<AppLink[]>("/links")
      .then(setApps)
      .catch((err: Error) => setError(err.message));
  }, []);

  async function change(app: AppLink) {
    setBusy(app.id);
    setError(null);
    setMessage(null);
    try {
      const row = await api<AppLink & { message: string }>(`/links/${app.id}`, undefined, app.linked ? "DELETE" : "POST");
      setApps((rows) => rows?.map((r) => (r.id === row.id ? row : r)) ?? null);
      setMessage(row.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="space-y-3">
      <h2 className="text-xl font-semibold">Use Indexa in your AI coding app</h2>
      <p className="max-w-3xl text-sm text-neutral-600 dark:text-neutral-400">
        Link an app and its AI can run Indexa&apos;s checks, then explain the results or fix your site&apos;s code. It
        runs inside that app, under your own plan with it. Indexa never uses those apps&apos; sign-ins itself: their
        terms reserve subscription sign-ins for their own apps. Try asking: &ldquo;Use Indexa to audit
        example.com and fix what it finds in this project.&rdquo;
      </p>
      {message && <p className="text-sm text-emerald-700 dark:text-emerald-400">{message}</p>}
      {error && <ErrorNote message={error} />}
      {!apps && !error && <Loading label="Looking for apps…" />}
      {apps && (
        <div className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900">
          {apps.map((app) => (
            <div key={app.id} className="space-y-2 p-4 text-sm">
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-semibold">{app.name}</span>
                {app.linked ? (
                  <Badge tone="good">Linked</Badge>
                ) : app.installed ? (
                  <Badge>Not linked</Badge>
                ) : (
                  <Badge>Not found on this computer</Badge>
                )}
                <span className="ml-auto flex gap-2">
                  {(app.installed || app.linked) && (
                    <button type="button" onClick={() => change(app)} disabled={busy !== null} className={secondaryButtonClass}>
                      {busy === app.id ? "Working…" : app.linked ? "Unlink" : "Link"}
                    </button>
                  )}
                </span>
              </div>
              <details>
                <summary className="cursor-pointer text-neutral-500">Set it up by hand</summary>
                <pre className="mt-2 overflow-x-auto rounded-md bg-neutral-950 p-3 text-xs text-neutral-100">{app.manual}</pre>
                <p className="mt-1 text-xs text-neutral-500">
                  Or run <code>indexa link {app.id}</code>.{" "}
                  <a href={app.docs_url} target="_blank" rel="noopener noreferrer" className="underline">
                    {app.name} MCP docs
                  </a>
                </p>
              </details>
            </div>
          ))}
        </div>
      )}
      <p className="text-xs text-neutral-500">
        Linked apps can check public sites. To let them check localhost, link from the terminal with{" "}
        <code>indexa link &lt;app&gt; --allow-private</code>.
      </p>
    </section>
  );
}
