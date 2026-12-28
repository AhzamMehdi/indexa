import { Breadcrumbs } from "@/components/Breadcrumbs";
import { AppSetup } from "@/components/AppSetup";
import { CodeBlock } from "@/components/Copy";
import { SiteField } from "@/components/SiteField";
import { INDEXA } from "@/lib/data";
import { pageMeta } from "@/lib/meta";

export const metadata = pageMeta(
  "/ai-apps/",
  "Use Indexa in your AI coding app",
  "Link Indexa to Claude Code, Codex, Cursor or Gemini CLI, then copy a prompt to audit your site and fix what it finds.",
);

const PROMPTS = [
  { title: "Audit and fix", text: "Use Indexa to audit {site}. Group the findings by cause, then fix the ones that come from this project’s code. Show me the plan before you change anything." },
  { title: "Check AI crawler access", text: "Use Indexa to check which AI crawlers can reach {site}. Explain which ones are for search and which are for training, and suggest robots.txt changes." },
  { title: "Repair structured data", text: "Use Indexa to check the structured data on {site}, then correct the JSON-LD in this project so it has every required property." },
  { title: "Review one page", text: "Use Indexa to check the page at https://{site}/ and rewrite its title and description so they fit in search results." },
];

export default function AiAppsPage() {
  return (
    <div className="wide page">
      <Breadcrumbs trail={[{ name: "AI apps", path: "/ai-apps/" }]} />
      <div className="page-head with-field">
        <div>
          <h1>Use Indexa in your AI coding app</h1>
          <p>
            Link it once, and the app’s own AI can run Indexa’s checks and act on the results. It works under the plan you already have
            with that app.
          </p>
        </div>
        <SiteField />
      </div>
      <AppSetup heading="h2" />

      <section className="section" aria-labelledby="prompts">
        <h2 id="prompts">Prompts to try</h2>
        <div className="prompts">
          {PROMPTS.map((p) => <CodeBlock key={p.title} title={p.title} lines={[p.text]} wrap />)}
        </div>
      </section>

      <section className="section" aria-labelledby="tools">
        <h2 id="tools">What the app can do</h2>
        <p className="lead">
          All {INDEXA.mcpTools.length} tools only read. Starting an AI visibility run stays with you, because it spends your credit.
        </p>
        <dl className="tools">
          {INDEXA.mcpTools.map((t) => (
            <div key={t.name}><dt><code>{t.name}</code></dt><dd>{t.description}</dd></div>
          ))}
        </dl>
      </section>
    </div>
  );
}
