"use client";

import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

export type Tab = { id: string; label: string; hue?: string; panel: ReactNode };

/** Accessible tabs. Panels share one grid cell, so switching never moves the page. */
export function Tabs({
  tabs,
  value,
  onChange,
  label,
  className,
}: {
  tabs: Tab[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  className: string;
}) {
  const base = useId();
  const list = useRef<HTMLDivElement>(null);

  function onKeyDown(e: KeyboardEvent) {
    const at = tabs.findIndex((t) => t.id === value);
    const to =
      e.key === "ArrowRight" ? (at + 1) % tabs.length
      : e.key === "ArrowLeft" ? (at - 1 + tabs.length) % tabs.length
      : e.key === "Home" ? 0
      : e.key === "End" ? tabs.length - 1
      : -1;
    if (to < 0) return;
    e.preventDefault();
    onChange(tabs[to].id);
    list.current?.querySelectorAll<HTMLElement>("[role=tab]")[to]?.focus();
  }

  return (
    <div className={className}>
      <div role="tablist" aria-label={label} ref={list} onKeyDown={onKeyDown}>
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${base}-${t.id}`}
            aria-controls={`${base}-${t.id}-panel`}
            aria-selected={t.id === value}
            tabIndex={t.id === value ? 0 : -1}
            data-hue={t.hue}
            onClick={() => onChange(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="panels">
        {tabs.map((t) => (
          <div
            key={t.id}
            role="tabpanel"
            id={`${base}-${t.id}-panel`}
            aria-labelledby={`${base}-${t.id}`}
            data-active={t.id === value}
            data-hue={t.hue}
          >
            {t.panel}
          </div>
        ))}
      </div>
    </div>
  );
}
