"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { COMMANDS, commandName } from "@/lib/commands";
import { areaName, INDEXA } from "@/lib/data";

type Entry = { href: string; title: string; detail: string; text: string };

const ENTRIES: Entry[] = [
  { href: "/install/", title: "Install Indexa", detail: "Guide", text: "setup python windows macos linux update uninstall" },
  { href: "/ai-apps/", title: "Use Indexa in your AI coding app", detail: "Guide", text: "mcp claude code codex cursor gemini tools prompts" },
  ...COMMANDS.map((c) => ({
    href: `/commands/${c.slug}/`,
    title: c.title,
    detail: commandName(c),
    text: `${c.summary} ${(INDEXA.commands[c.path] ?? []).map((o) => o.flag ?? "").join(" ")}`,
  })),
  ...INDEXA.rules.map((r) => ({
    href: `/checks/#${r.id}`,
    title: r.title,
    detail: `${areaName(r.category)} check`,
    text: r.id,
  })),
];

export function Search() {
  const dialog = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);

  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const results = ENTRIES.filter((e) => {
    const text = `${e.title} ${e.detail} ${e.text}`.toLowerCase();
    return words.every((w) => text.includes(w));
  }).slice(0, 8);

  const open = () => {
    setQuery("");
    setAt(0);
    dialog.current?.showModal();
  };

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (dialog.current?.open) dialog.current.close();
        else open();
      }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);

  function go(entry: Entry | undefined) {
    if (!entry) return;
    dialog.current?.close();
    router.push(entry.href);
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (results.length) setAt((at + (e.key === "ArrowDown" ? 1 : results.length - 1)) % results.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(results[at]);
    }
  }

  return (
    <>
      <button type="button" className="search-button" onClick={open} aria-label="Search">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <circle cx="7" cy="7" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path d="m10.5 10.5 3.5 3.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
        <span>Search</span>
        <kbd>Ctrl K</kbd>
      </button>
      <dialog
        ref={dialog}
        className="search"
        aria-label="Search"
        onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close(); }}
      >
        <div>
          <input
            autoFocus
            role="combobox"
            aria-expanded="true"
            aria-controls="search-results"
            aria-activedescendant={results.length ? `result-${at}` : undefined}
            aria-label="Search commands and checks"
            placeholder="Search commands and checks"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setAt(0); }}
            onKeyDown={onKeyDown}
          />
          <ul id="search-results" role="listbox" aria-label="Results">
            {results.map((r, i) => (
              <li
                key={r.href}
                id={`result-${i}`}
                role="option"
                aria-selected={i === at}
                onMouseMove={() => setAt(i)}
                onClick={() => go(r)}
              >
                <span>{r.title}</span>
                <span>{r.detail}</span>
              </li>
            ))}
          </ul>
          {!results.length && <p>Nothing matches “{query}”. Try a command like audit, or a topic like sitemap.</p>}
        </div>
      </dialog>
    </>
  );
}
