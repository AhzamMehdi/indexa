"use client";

import Link from "next/link";
import { useState } from "react";
import { COMMANDS, commandName, defaultCommand, GROUPS } from "@/lib/commands";
import { CommandBar } from "./Copy";

export function CommandList() {
  const [query, setQuery] = useState("");
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = COMMANDS.filter((c) => {
    const text = `${commandName(c)} ${c.title} ${c.summary}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
  return (
    <>
      <div className="filter">
        <label htmlFor="command-filter">Filter commands</label>
        <input id="command-filter" type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      <p className="sr-only" role="status">{words.length ? `${matches.length} commands match` : ""}</p>
      {GROUPS.map((g) => {
        const commands = matches.filter((c) => c.group === g.id);
        if (!commands.length) return null;
        return (
          <section key={g.id} className="group" data-hue={g.id} aria-labelledby={`group-${g.id}`}>
            <h2 id={`group-${g.id}`}>{g.name}</h2>
            <ul>
              {commands.map((c) => (
                <li key={c.slug}>
                  <div>
                    <h3><Link href={`/commands/${c.slug}/`}>{c.title}</Link></h3>
                    <p>{c.summary}</p>
                  </div>
                  <CommandBar cmd={defaultCommand(c)} />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
      {!matches.length && (
        <p className="empty">
          No command matches “{query}”. <button type="button" className="link" onClick={() => setQuery("")}>Show all commands</button>
        </p>
      )}
    </>
  );
}
