"use client";

import { useEffect, useState } from "react";
import { AREAS, INDEXA, type Severity } from "@/lib/data";
import { CopyButton } from "./Copy";

const SEVERITIES: { id: Severity; name: string }[] = [
  { id: "error", name: "Errors" },
  { id: "warning", name: "Warnings" },
  { id: "notice", name: "Notices" },
];

export function Checks() {
  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState<Severity | "all">("all");
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);

  // Open the check a link points at, e.g. from search.
  useEffect(() => {
    const open = () => {
      const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (target instanceof HTMLDetailsElement) {
        target.open = true;
        target.scrollIntoView({ block: "center" });
      }
    };
    open();
    addEventListener("hashchange", open);
    return () => removeEventListener("hashchange", open);
  }, []);

  const areas = AREAS.map((a) => ({
    ...a,
    rules: a.rules.filter(
      (r) =>
        (severity === "all" || r.severity === severity) &&
        words.every((w) => `${r.id} ${r.title} ${r.description}`.toLowerCase().includes(w)),
    ),
  })).filter((a) => a.rules.length);
  const count = areas.reduce((n, a) => n + a.rules.length, 0);

  return (
    <>
      <div className="filter">
        <label htmlFor="check-filter">Filter checks</label>
        <input id="check-filter" type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
        <fieldset className="switch">
          <legend className="sr-only">Severity</legend>
          {[{ id: "all" as const, name: "All" }, ...SEVERITIES].map((s) => (
            <label key={s.id}>
              <input type="radio" name="severity" checked={severity === s.id} onChange={() => setSeverity(s.id)} />
              <span>
                {s.name} {s.id === "all" ? INDEXA.rules.length : INDEXA.rules.filter((r) => r.severity === s.id).length}
              </span>
            </label>
          ))}
        </fieldset>
      </div>
      <p className="sr-only" role="status">{count} checks shown</p>
      {areas.map((a) => (
        <section key={a.id} id={a.id} className="checks" aria-labelledby={`area-${a.id}`}>
          <h2 id={`area-${a.id}`}>{a.name}</h2>
          <div>
            {a.rules.map((r) => (
              <details key={r.id} id={r.id}>
                <summary>
                  <span>{r.title}</span>
                  <span className="severity" data-severity={r.severity}>{r.severity}</span>
                </summary>
                <div className="check-body">
                  <p>{r.description}</p>
                  <p><strong>How to fix it:</strong> {r.recommendation}</p>
                  {r.references.length > 0 && (
                    <ul>
                      {r.references.map((url) => (
                        <li key={url}><a href={url}>{url.replace(/^https?:\/\/(www\.)?/, "")}</a></li>
                      ))}
                    </ul>
                  )}
                  <p className="check-id"><code>{r.id}</code> <CopyButton text={r.id} label="Copy ID" /></p>
                </div>
              </details>
            ))}
          </div>
        </section>
      ))}
      {!count && (
        <p className="empty">
          No check matches.{" "}
          <button type="button" className="link" onClick={() => { setQuery(""); setSeverity("all"); }}>Show all checks</button>
        </p>
      )}
    </>
  );
}
