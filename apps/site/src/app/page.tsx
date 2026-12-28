import Link from "next/link";
import { AgentDemo } from "@/components/AgentDemo";
import { CommandBar } from "@/components/Copy";
import { IndexStack } from "@/components/IndexStack";
import { InstallSteps, OsSwitch } from "@/components/Install";
import { SiteField } from "@/components/SiteField";
import { AsciiWake } from "@/components/vendor/bencho/ascii-wake";
import { AREAS, INDEXA } from "@/lib/data";
import { pageMeta } from "@/lib/meta";
import { REPO_URL, SITE_DESCRIPTION, SITE_NAME, SITE_URL } from "@/lib/site";

export const metadata = pageMeta("/", null, SITE_DESCRIPTION);

const TASKS = [
  { label: "Save an audit as a Markdown report", cmd: "indexa audit {site} -o report.md", slug: "audit" },
  { label: "Check a dev server before you ship", cmd: "indexa audit http://localhost:3000 --allow-private", slug: "audit" },
  { label: "Fail a CI build when there are errors", cmd: "indexa audit {site} --fail-on error", slug: "audit" },
  { label: "Add Core Web Vitals to an audit", cmd: "indexa audit {site} --pagespeed both", slug: "audit" },
  { label: "See the questions AI assistants get asked", cmd: "indexa visibility packs global-saas", slug: "visibility-packs" },
  { label: "See how AI visibility changed between two runs", cmd: "indexa visibility compare EARLIER_ID LATER_ID", slug: "visibility-compare" },
];

const JSON_LD = {
  "@context": "https://schema.org",
  "@graph": [
    { "@type": "Organization", "@id": `${SITE_URL}/#org`, name: SITE_NAME, url: `${SITE_URL}/`, logo: `${SITE_URL}/icon.svg`, sameAs: [REPO_URL] },
    { "@type": "WebSite", name: SITE_NAME, url: `${SITE_URL}/`, description: SITE_DESCRIPTION, publisher: { "@id": `${SITE_URL}/#org` } },
  ],
};

export default function Home() {
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD) }} />
      <section className="hero wide">
        <div className="hero-top">
          <div>
            <h1>See your site the way search and AI do</h1>
            <p>
              Indexa is an open-source command-line tool that runs on your computer. Copy a command, run it, and find out what to fix.{" "}
              <Link href="/install/">Install it first</Link>
            </p>
            <SiteField />
          </div>
          <AsciiWake />
        </div>
        <IndexStack />
      </section>

      <section className="wide section" aria-labelledby="install">
        <div className="section-head">
          <h2 id="install">Install it once</h2>
          <OsSwitch />
        </div>
        <p className="lead">You need Git, Python 3.11 or newer, and Node.js 20.9 or newer. No account and no API key.</p>
        <InstallSteps />
        <p><Link href="/install/">Updating, uninstalling and fixing problems</Link></p>
      </section>

      <section className="wide section" aria-labelledby="tasks">
        <div className="section-head">
          <h2 id="tasks">Commands people reach for</h2>
          <Link href="/commands/">All commands</Link>
        </div>
        <ul className="rows">
          {TASKS.map((t) => (
            <li key={t.cmd}>
              <h3><Link href={`/commands/${t.slug}/`}>{t.label}</Link></h3>
              <CommandBar cmd={t.cmd} />
            </li>
          ))}
        </ul>
      </section>

      <section className="wide section split" aria-labelledby="apps">
        <div>
          <h2 id="apps">Hand it to your AI coding app</h2>
          <p>
            Link Indexa and your app gets {INDEXA.mcpTools.length} read-only tools. It can audit your site, explain each finding,
            and fix the code you have open.
          </p>
          <div className="link-command"><CommandBar cmd="indexa link claude-code" /></div>
          <p><Link href="/ai-apps/">Set up Codex, Cursor or Gemini CLI</Link></p>
        </div>
        <AgentDemo />
      </section>

      <section className="wide section" aria-labelledby="checks">
        <div className="section-head">
          <h2 id="checks">{INDEXA.rules.length} checks, no overall score</h2>
          <Link href="/checks/">Read every check</Link>
        </div>
        <p className="lead">Each check looks for one thing and gives the same answer every time. No AI decides what counts as a problem.</p>
        <ul className="areas">
          {AREAS.map((a) => (
            <li key={a.id}>
              <Link href={`/checks/#${a.id}`}><span>{a.name}</span><span>{a.rules.length}</span></Link>
            </li>
          ))}
        </ul>
      </section>

      <section className="wide section split" aria-labelledby="private">
        <h2 id="private">It stays on your computer</h2>
        <div className="prose">
          <p>
            Indexa talks to the site you’re checking and nothing else, unless you ask for more. Core Web Vitals come from Google, and
            AI visibility runs go to the providers you connect.
          </p>
          <p>
            Reports and AI answers are saved on your disk. Keys go into your operating system’s credential store. Runs that cost money
            show you an estimate and wait for a yes.
          </p>
        </div>
      </section>
    </>
  );
}
