// What the site says about each command. Options come from Indexa itself
// (src/data/indexa.json); everything here is the human part: names, starting
// values, examples and notes.
import { INDEXA, type Option } from "./data";
import { SITE_TOKEN } from "./site";

export type GroupId = "audit" | "app" | "visibility" | "coding" | "connect";

export const GROUPS: { id: GroupId; name: string }[] = [
  { id: "audit", name: "Audit a site" },
  { id: "app", name: "The browser app" },
  { id: "visibility", name: "AI visibility" },
  { id: "coding", name: "AI coding apps" },
  { id: "connect", name: "AI providers" },
];

export type Example = { label: string; cmd: string };

export type Command = {
  slug: string;
  /** The words after `indexa`; empty for `indexa` on its own. */
  path: string;
  group: GroupId;
  title: string;
  summary: string;
  /** Values the builder starts with, by option name. */
  start?: Record<string, string>;
  /** Suggestions for options whose accepted values argparse only describes in words. */
  suggest?: Record<string, string[]>;
  examples?: Example[];
  notes?: string[];
};

const PROVIDERS = ["anthropic", "openai", "gemini", "openrouter", "ollama", "pagespeed"];
const CODING_APPS = ["claude-code", "codex", "cursor", "gemini"];
const PACKS = ["global-saas", "global-local-services", "india-d2c", "india-local-services"];
const SAAS_VARS = "category=CRM software, audience=small agencies";

export const COMMANDS: Command[] = [
  {
    slug: "audit",
    path: "audit",
    group: "audit",
    title: "Audit a website",
    summary: "Crawl a site and list every technical, content and AI-readiness issue, with evidence and a fix for each.",
    start: { url: SITE_TOKEN },
    examples: [
      { label: "Save a Markdown report", cmd: `indexa audit ${SITE_TOKEN} -o report.md` },
      { label: "Save the full report as JSON", cmd: `indexa audit ${SITE_TOKEN} --format json -o report.json` },
      { label: "Crawl more pages, faster", cmd: `indexa audit ${SITE_TOKEN} --max-pages 500 --concurrency 8` },
      { label: "Add Core Web Vitals for mobile and desktop", cmd: `indexa audit ${SITE_TOKEN} --pagespeed both` },
      { label: "Audit a dev server on your computer", cmd: "indexa audit http://localhost:3000 --allow-private" },
      { label: "Fail a CI build when there are errors", cmd: `indexa audit ${SITE_TOKEN} --fail-on error -o audit.md` },
    ],
    notes: [
      "Exit codes: 0 when the audit finished, 1 when something was found at or above --fail-on, 2 for a wrong option or address, 3 when the site couldn't be reached.",
      "Indexa obeys robots.txt. Use --ignore-robots only on a site you own.",
    ],
  },
  {
    slug: "report",
    path: "report",
    group: "audit",
    title: "Re-render a saved report",
    summary: "Turn a JSON report from an earlier audit into Markdown or terminal text, without crawling again.",
    start: { file: "report.json", format: "markdown" },
    examples: [{ label: "Write it to a Markdown file", cmd: "indexa report report.json --format markdown -o report.md" }],
  },
  {
    slug: "rules",
    path: "rules",
    group: "audit",
    title: "List every check",
    summary: `Print all ${INDEXA.rules.length} checks an audit runs, with the ID and severity of each one.`,
    examples: [{ label: "With descriptions and fixes", cmd: "indexa rules --format markdown" }],
  },
  {
    slug: "config",
    path: "config",
    group: "audit",
    title: "Show your settings",
    summary: "Print the settings in effect, after defaults, indexa.toml and environment variables.",
    notes: ["Flags win over environment variables, which win over indexa.toml. Keys never belong in indexa.toml."],
  },
  {
    slug: "open",
    path: "",
    group: "app",
    title: "Open the app",
    summary: `Start Indexa on your computer and open its ${INDEXA.appTools.length} tools in your browser.`,
    examples: [
      { label: "Use a different port", cmd: "indexa --port 9000" },
      { label: "Start without opening a browser window", cmd: "indexa --no-browser" },
      { label: "Let it check localhost sites", cmd: "indexa --allow-private" },
    ],
    notes: [
      "It runs at http://localhost:8484, or the next free port. Only your computer can reach it. Press Ctrl+C to stop it.",
    ],
  },
  {
    slug: "visibility-run",
    path: "visibility run",
    group: "visibility",
    title: "Measure AI visibility",
    summary: "Ask AI assistants your customers' questions several times and measure how often they mention and cite you.",
    start: { site: SITE_TOKEN, pack: "global-saas", var: SAAS_VARS },
    suggest: { pack: PACKS, engine: ["anthropic", "openai", "gemini", "openrouter:perplexity/sonar", "ollama:llama3.2"] },
    examples: [
      {
        label: "See the cost without running it",
        cmd: `indexa visibility run --site ${SITE_TOKEN} --pack global-saas --var category="CRM software" --var audience="small agencies" --estimate`,
      },
      {
        label: "Compare yourself with a competitor",
        cmd: `indexa visibility run --site ${SITE_TOKEN} --pack global-saas --var category="CRM software" --var audience="small agencies" --competitor Globex=globex.com`,
      },
      {
        label: "Ask a question of your own",
        cmd: `indexa visibility run --site ${SITE_TOKEN} --prompt "Which CRM should a small agency use?"`,
      },
    ],
    notes: [
      "Needs at least one connected AI provider. Runs are billed to your account with that provider.",
      "You see the estimated cost and confirm before anything is sent. By default a run stops at twice the estimate.",
      "Results describe what the providers' APIs answered. To measure the ChatGPT or Perplexity apps themselves, use paste mode.",
    ],
  },
  {
    slug: "visibility-schedule",
    path: "visibility schedule add",
    group: "visibility",
    title: "Repeat a run on a schedule",
    summary: "Ask the same questions every week, 2 weeks or month, and stop each run at a spending limit you set.",
    start: { site: SITE_TOKEN, pack: "global-saas", var: SAAS_VARS, every: "month", limit: "2" },
    suggest: { pack: PACKS, engine: ["anthropic", "openai", "gemini", "openrouter:perplexity/sonar", "ollama:llama3.2"] },
    examples: [
      { label: "See schedules, next runs and this month’s spending", cmd: "indexa visibility schedule list" },
      { label: "Cap what all schedules spend in a month, in US dollars", cmd: "indexa visibility schedule limit 10" },
      { label: "Run schedules while Indexa is closed", cmd: "indexa visibility schedule background on" },
      { label: "Stop running them in the background", cmd: "indexa visibility schedule background off" },
      { label: "Pause a schedule", cmd: "indexa visibility schedule pause SCHEDULE_ID" },
      { label: "Delete a schedule and keep its runs", cmd: "indexa visibility schedule remove SCHEDULE_ID" },
    ],
    notes: [
      "You see the estimated cost and confirm before the schedule is saved.",
      "The cost is estimated again before each run. If it’s over your limit, or a provider isn’t connected, that run is skipped.",
      "Without background runs, schedules only run while Indexa is open.",
    ],
  },
  {
    slug: "visibility-paste",
    path: "visibility paste",
    group: "visibility",
    title: "Measure the AI apps for free",
    summary: "Write the questions to a file, ask them in ChatGPT, Perplexity or another app yourself, and paste the answers in.",
    start: { site: SITE_TOKEN, pack: "global-saas", var: SAAS_VARS, app: "chatgpt, perplexity", output: "answers.md" },
    suggest: {
      pack: PACKS,
      app: ["chatgpt", "perplexity", "gemini", "claude", "copilot", "google-ai", "meta-ai", "other"],
    },
    notes: ["Costs nothing and sends nothing. When the file is filled in, read it with indexa visibility import."],
  },
  {
    slug: "visibility-import",
    path: "visibility import",
    group: "visibility",
    title: "Import pasted answers",
    summary: "Read a filled-in answers file and report how often each app mentioned and cited you.",
    start: { file: "answers.md" },
    examples: [{ label: "Import now, add more answers later", cmd: "indexa visibility import answers.md --keep-open" }],
  },
  {
    slug: "visibility-report",
    path: "visibility report",
    group: "visibility",
    title: "Show a run's report",
    summary: "Mention and citation rates with 95% intervals, by engine, language and question.",
    start: { run_id: "RUN_ID", output: "report.md" },
    notes: ["Find run IDs with indexa visibility runs."],
  },
  {
    slug: "visibility-compare",
    path: "visibility compare",
    group: "visibility",
    title: "Compare two runs",
    summary: "See what changed between two runs, on the questions both of them asked.",
    start: { before: "EARLIER_ID", after: "LATER_ID" },
    notes: ["A change is called up or down only when its 95% interval excludes zero."],
  },
  {
    slug: "visibility-trend",
    path: "visibility trend",
    group: "visibility",
    title: "See a brand's trend",
    summary: "Every saved run for a brand, oldest first, with its headline rates.",
    start: { brand_name: "Acme" },
  },
  {
    slug: "visibility-runs",
    path: "visibility runs",
    group: "visibility",
    title: "List saved runs",
    summary: "Show every run saved on this computer, with the ID the other commands need.",
  },
  {
    slug: "visibility-packs",
    path: "visibility packs",
    group: "visibility",
    title: "Browse question packs",
    summary: "List the built-in sets of customer questions, or show the questions in one.",
    suggest: { pack: PACKS },
    examples: [{ label: "Show the questions in a pack", cmd: "indexa visibility packs global-saas" }],
  },
  {
    slug: "visibility-engines",
    path: "visibility engines",
    group: "visibility",
    title: "See engines and prices",
    summary: "Show which AI engines you can ask, whether they're connected, and what they cost.",
  },
  {
    slug: "link",
    path: "link",
    group: "coding",
    title: "Link an AI coding app",
    summary: "Let Claude Code, Codex, Cursor or Gemini CLI run Indexa's checks, then fix what they find in your code.",
    start: { app: "claude-code" },
    suggest: { app: CODING_APPS },
    examples: [
      { label: "See which apps are installed and linked", cmd: "indexa link" },
      { label: "Show the config to add by hand", cmd: "indexa link codex --print" },
      { label: "Let the app check your dev server too", cmd: "indexa link cursor --allow-private" },
    ],
    notes: ["Start a new session in the app after linking."],
  },
  {
    slug: "unlink",
    path: "unlink",
    group: "coding",
    title: "Unlink an app",
    summary: "Remove Indexa from an AI coding app's settings and leave the rest of them alone.",
    start: { app: "claude-code" },
    suggest: { app: CODING_APPS },
  },
  {
    slug: "mcp",
    path: "mcp",
    group: "coding",
    title: "Run the MCP server",
    summary: "Linked apps start this for you. Use it directly to connect any other app that supports MCP.",
  },
  {
    slug: "connect",
    path: "connect",
    group: "connect",
    title: "Connect an AI provider",
    summary: "Sign in or paste a key, so AI visibility runs can ask that provider.",
    start: { provider: "openrouter" },
    suggest: { provider: PROVIDERS },
    examples: [
      { label: "Choose from a list", cmd: "indexa connect" },
      { label: "Sign in to OpenRouter in your browser", cmd: "indexa connect openrouter --sign-in" },
      { label: "Use Anthropic's command-line sign-in", cmd: "indexa connect anthropic --sign-in" },
      { label: "Add a PageSpeed Insights key", cmd: "indexa connect pagespeed" },
    ],
    notes: [
      "Keys are typed at a hidden prompt, never in the command, and stored in your operating system's credential store.",
      "ChatGPT and claude.ai subscriptions can't be used here. To use the plan you already pay for, link your AI coding app instead.",
    ],
  },
  {
    slug: "connections",
    path: "connections",
    group: "connect",
    title: "See what's connected",
    summary: "List your AI providers and how each one is connected.",
  },
  {
    slug: "disconnect",
    path: "disconnect",
    group: "connect",
    title: "Disconnect a provider",
    summary: "Forget the key or sign-in Indexa stored for an AI provider on this computer.",
    start: { provider: "openai" },
    suggest: { provider: PROVIDERS },
  },
];

export const getCommand = (slug: string) => COMMANDS.find((c) => c.slug === slug);
export const optionsFor = (c: Command): Option[] => INDEXA.commands[c.path] ?? [];
export const commandName = (c: Command) => (c.path ? `indexa ${c.path}` : "indexa");
export const groupName = (id: GroupId) => GROUPS.find((g) => g.id === id)?.name ?? id;

/** Quote a value so bash, zsh and PowerShell all read it as one plain argument. */
export function quote(value: string): string {
  const clean = value.replace(/["`$\r\n]/g, "").trim();
  if (/^[\w./:@%+=-]+$/.test(clean) || clean === SITE_TOKEN) return clean;
  return `"${clean}"`;
}

/** category=CRM software -> category="CRM software" */
function quoteItem(value: string): string {
  const pair = /^([\w@-]+)=(.*)$/.exec(value);
  return pair ? `${pair[1]}=${quote(pair[2])}` : quote(value);
}

export type Values = Record<string, string | boolean>;

export function buildCommand(command: Command, values: Values): string {
  const parts = [commandName(command)];
  const options = optionsFor(command);
  for (const o of [...options.filter((x) => !x.flag), ...options.filter((x) => x.flag)]) {
    const value = values[o.name];
    if (value === true && o.flag) parts.push(o.flag);
    if (typeof value !== "string" || !value.trim()) continue;
    const items = o.repeatable ? value.split(",").map((v) => v.trim()).filter(Boolean) : [value];
    for (const item of items) {
      const text = o.repeatable ? quoteItem(item) : quote(item);
      if (text && text !== '""') parts.push(o.flag ? `${o.flag} ${text}` : text);
    }
  }
  return parts.join(" ");
}

export const defaultCommand = (c: Command) => buildCommand(c, c.start ?? {});

export function commandMarkdown(c: Command, fill: (text: string) => string = (t) => t): string {
  const lines = [`# ${c.title}`, "", c.summary, "", "```", fill(defaultCommand(c)), "```"];
  const options = optionsFor(c);
  if (options.length) {
    lines.push("", "## Options", "");
    for (const o of options) lines.push(`- \`${[o.flag ?? o.name, o.short].filter(Boolean).join(", ")}\`: ${optionHelp(o)}`);
  }
  if (c.examples?.length) {
    lines.push("", "## Examples", "");
    for (const e of c.examples) lines.push(`${e.label}:`, "", "```", fill(e.cmd), "```", "");
  }
  if (c.notes?.length) lines.push("", "## Good to know", "", ...c.notes.map((n) => `- ${n}`));
  return lines.join("\n").replace(/\n{3,}/g, "\n\n").trim() + "\n";
}

const FALLBACK_HELP: Record<string, string> = {
  format: "output format",
  output: "write to this file",
  no_color: "disable coloured terminal output",
  file: "the filled-in answers file",
  brand_name: "the brand's name",
  run_id: "the run's ID, from indexa visibility runs",
};

export function optionHelp(o: Option): string {
  const text = (o.help || FALLBACK_HELP[o.name] || "").replace(/`/g, "");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
