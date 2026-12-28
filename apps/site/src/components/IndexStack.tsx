"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { defaultCommand, getCommand, type GroupId } from "@/lib/commands";
import { INDEXA } from "@/lib/data";
import { CommandBar, CommandText, CopyButton } from "./Copy";
import { Tabs } from "./Tabs";

// Real output of `indexa audit example.com`, shortened.
const AUDIT_OUTPUT = `Website audit: example.com

WARNINGS (3)
  Page has no H1  headings.h1.missing
  Page has no meta description  metadata.description.missing
  No sitemap found  sitemaps.missing

NOTICES (8)
  No llms.txt  ai-readiness.llms_txt.missing
  No robots.txt  crawlability.robots_missing
  ...
11 findings: 0 errors, 3 warnings, 8 notices.`;

const ASK = "Use Indexa to audit {site} and fix what it finds in this project.";

function Card({ slug, title, children, aside }: { slug: string; title: string; children: ReactNode; aside: ReactNode }) {
  const command = getCommand(slug)!;
  return (
    <div className="card">
      <CommandBar cmd={defaultCommand(command)} large />
      <div className="card-body">
        <div className="card-text">
          <h2>{title}</h2>
          {children}
          <Link href={`/commands/${slug}/`}>Options and examples</Link>
        </div>
        <div className="card-aside">{aside}</div>
      </div>
    </div>
  );
}

export function IndexStack() {
  const [active, setActive] = useState<string>("audit");
  const tabs: { id: GroupId; label: string; panel: ReactNode }[] = [
    {
      id: "audit",
      label: "Audit a site",
      panel: (
        <Card
          slug="audit"
          title="Get a list of what to fix"
          aside={
            <figure>
              <pre tabIndex={0}>{AUDIT_OUTPUT}</pre>
              <figcaption>Output for example.com, shortened</figcaption>
            </figure>
          }
        >
          <p>
            Indexa crawls your site and runs {INDEXA.rules.length} checks on it. Every finding has an ID, the page it’s on, and a
            suggested fix.
          </p>
        </Card>
      ),
    },
    {
      id: "app",
      label: "Open the app",
      panel: (
        <Card
          slug="open"
          title="Use it in your browser"
          aside={
            <ul className="two-col">
              {INDEXA.appTools.map((t) => (
                <li key={t.name}>{t.name}</li>
              ))}
            </ul>
          }
        >
          <p>
            Type indexa on its own and {INDEXA.appTools.length} tools open in your browser. The app runs on your computer, not on a
            server of ours.
          </p>
        </Card>
      ),
    },
    {
      id: "visibility",
      label: "AI visibility",
      panel: (
        <Card
          slug="visibility-paste"
          title="See if AI assistants name you"
          aside={
            <ol>
              <li>Indexa writes your customers’ questions to answers.md.</li>
              <li>Ask each one in ChatGPT and Perplexity, and paste the answers into the file.</li>
              <li>
                Run <code>indexa visibility import answers.md</code> to see how often you’re mentioned and cited.
              </li>
            </ol>
          }
        >
          <p>
            This way is free. To have Indexa ask for you, connect an AI provider and use{" "}
            <Link href="/commands/visibility-run/">visibility run</Link>.
          </p>
        </Card>
      ),
    },
    {
      id: "coding",
      label: "AI coding apps",
      panel: (
        <Card
          slug="link"
          title="Let your AI find and fix it"
          aside={
            <div className="ask">
              <p>Then start a new session and ask:</p>
              <blockquote>
                <CommandText cmd={ASK} />
              </blockquote>
              <CopyButton text={ASK} label="Copy prompt" />
            </div>
          }
        >
          <p>
            Works with Claude Code, Codex, Cursor and Gemini CLI, under the plan you already have.{" "}
            <Link href="/ai-apps/">Set up your app</Link>
          </p>
        </Card>
      ),
    },
    {
      id: "connect",
      label: "AI providers",
      panel: (
        <Card
          slug="connect"
          title="Bring your own AI"
          aside={
            <dl>
              <div><dt>OpenRouter</dt><dd>Sign in, or paste a key</dd></div>
              <div><dt>Anthropic</dt><dd>Sign in with the ant CLI, or paste a key</dd></div>
              <div><dt>OpenAI, Gemini</dt><dd>Paste a key</dd></div>
              <div><dt>Ollama</dt><dd>Found automatically when it’s running</dd></div>
            </dl>
          }
        >
          <p>Only AI visibility runs need this. Keys go into your operating system’s credential store, never into a file.</p>
        </Card>
      ),
    },
  ];
  return (
    <Tabs
      className="stack"
      label="What do you want to do?"
      tabs={tabs.map((t) => ({ ...t, hue: t.id }))}
      value={active}
      onChange={setActive}
    />
  );
}
