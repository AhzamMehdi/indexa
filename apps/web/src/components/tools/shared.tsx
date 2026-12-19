"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { buttonClass } from "@/components/ui";

export type RunState<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; data: T }
  | { status: "error"; error: string };

/** Tracks one async request: loading, result or error. Ignores stale responses. */
export function useRun<T>() {
  const [state, setState] = useState<RunState<T>>({ status: "idle" });
  const latest = useRef(0);
  const run = useCallback(async (task: () => Promise<T>) => {
    const id = ++latest.current;
    setState({ status: "loading" });
    try {
      const data = await task();
      if (id === latest.current) setState({ status: "done", data });
      return data;
    } catch (error) {
      if (id === latest.current) setState({ status: "error", error: error instanceof Error ? error.message : String(error) });
    }
  }, []);
  return [state, run] as const;
}

/**
 * URL input for tools that check a live site. Pre-fills from ?url= and runs
 * once automatically, so links like /tools/page-check?url=example.com work.
 */
export function UrlForm({
  onSubmit,
  busy,
  action = "Check",
  placeholder = "https://example.com",
}: {
  onSubmit: (url: string) => void;
  busy: boolean;
  action?: string;
  placeholder?: string;
}) {
  const initial = useSearchParams().get("url") ?? "";
  const [value, setValue] = useState(initial);
  const autoRan = useRef(false);

  useEffect(() => {
    if (initial && !autoRan.current) {
      autoRan.current = true;
      onSubmit(initial);
    }
  }, [initial, onSubmit]);

  return (
    <form
      className="flex flex-col gap-3 sm:flex-row"
      onSubmit={(event) => {
        event.preventDefault();
        if (value.trim()) onSubmit(value.trim());
      }}
    >
      <input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        type="text"
        inputMode="url"
        autoComplete="url"
        placeholder={placeholder}
        aria-label="URL"
        required
        className="flex-1 rounded-md border border-neutral-300 bg-white px-3 py-2 outline-none focus:border-neutral-900 dark:border-neutral-700 dark:bg-neutral-950"
      />
      <button type="submit" disabled={busy} className={buttonClass}>
        {busy ? "Checking…" : action}
      </button>
    </form>
  );
}

/** Keep ?url= in the address bar in sync so results can be shared and bookmarked. */
export function rememberUrl(url: string) {
  const next = new URL(window.location.href);
  next.searchParams.set("url", url);
  window.history.replaceState(window.history.state, "", next);
}
