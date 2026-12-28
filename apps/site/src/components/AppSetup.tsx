"use client";

import { useState } from "react";
import { CommandBar } from "./Copy";
import { Tabs } from "./Tabs";

const APPS = [
  { id: "claude-code", name: "Claude Code", change: "Runs claude mcp add for you, in your user settings." },
  { id: "codex", name: "Codex", change: "Adds an indexa entry to ~/.codex/config.toml and leaves the rest as it was." },
  { id: "cursor", name: "Cursor", change: "Adds an indexa entry to ~/.cursor/mcp.json and leaves the rest as it was." },
  { id: "gemini", name: "Gemini CLI", change: "Adds an indexa entry to ~/.gemini/settings.json and leaves the rest as it was." },
];

export function AppSetup({ heading: Heading = "h3" }: { heading?: "h2" | "h3" }) {
  const [app, setApp] = useState("claude-code");
  return (
    <Tabs
      className="app-tabs"
      label="Your AI coding app"
      value={app}
      onChange={setApp}
      tabs={APPS.map((a) => ({
        id: a.id,
        label: a.name,
        panel: (
          <>
            <CommandBar cmd={`indexa link ${a.id}`} large />
            <p>{a.change} Then start a new {a.name} session.</p>
            <Heading className="step-title">Let it check localhost too</Heading>
            <CommandBar cmd={`indexa link ${a.id} --allow-private`} />
            <Heading className="step-title">Show the config without changing anything</Heading>
            <CommandBar cmd={`indexa link ${a.id} --print`} />
          </>
        ),
      }))}
    />
  );
}
