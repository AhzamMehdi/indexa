"use client";

import { useEffect, useRef } from "react";

// A plain GET form to /tools?q=, so search works before JavaScript loads.
// Press "/" anywhere to focus it.
export function SearchBox() {
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement;
      if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) && !target.isContentEditable) {
        event.preventDefault();
        input.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <form action="/tools" role="search" className="relative w-full max-w-xs">
      <input
        ref={input}
        name="q"
        type="search"
        placeholder="Search tools"
        aria-label="Search tools"
        className="w-full rounded-md border border-neutral-300 bg-white py-1.5 pl-3 pr-8 text-sm outline-none focus:border-neutral-900 dark:border-neutral-700 dark:bg-neutral-950"
      />
      <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 rounded border border-neutral-300 px-1 text-xs text-neutral-400 dark:border-neutral-700">
        /
      </kbd>
    </form>
  );
}
