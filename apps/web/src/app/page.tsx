import type { Metadata } from "next";
import Link from "next/link";
import { FavoritesPanel, RecentsPanel } from "@/components/SavedPanels";
import { ToolCard } from "@/components/ToolCard";
import { UrlLauncher } from "@/components/UrlLauncher";
import { CATEGORIES, TOOLS, toolsIn } from "@/lib/tools";

export const metadata: Metadata = { title: { absolute: "Indexa" } };

const FAQ = [
  {
    q: "Where does this run?",
    a: "On your computer. The `indexa` command started a small server that only this computer can reach, and opened this page. Close the terminal window, or press Ctrl+C in it, to stop Indexa.",
  },
  {
    q: "What happens to the URLs I check?",
    a: "Tools marked “Visits the site” fetch the URL you enter directly from your computer, the way a search engine would, identifying themselves as IndexaBot. Nothing goes through a server of ours: there isn't one. Tools marked “Offline” never fetch anything.",
  },
  {
    q: "Does it use AI?",
    a: "Not for the checks: every finding is a deterministic rule with a stable ID and the evidence behind it. Connect an AI provider in Settings, with your own key or sign-in, for the AI features being added, such as measuring how AI assistants describe your brand. Your key stays in your computer's credential store.",
  },
  {
    q: "Can I check a site on my own computer or network?",
    a: "Yes. Indexa refuses local and private addresses unless you allow them: restart it with `indexa --allow-private` to check a development server such as localhost:3000.",
  },
  {
    q: "Can I use it from the command line?",
    a: "Yes: `indexa audit example.com` runs the same audit and writes a JSON or Markdown report, which suits CI pipelines. `indexa --help` lists every command.",
  },
];

export default function Home() {
  const popular = TOOLS.filter((tool) => tool.popular);

  return (
    <div className="space-y-14">
      <section className="space-y-6 pt-4 text-center">
        <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">See how search engines and AI see your website</h1>
        <p className="mx-auto max-w-2xl text-lg text-neutral-600 dark:text-neutral-400">
          {TOOLS.length} tools for SEO and AI visibility, running on your computer. Audit a site, check robots.txt and
          AI crawler access, validate structured data and preview snippets.
        </p>
        <div className="mx-auto max-w-3xl text-left">
          <UrlLauncher />
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <div className="rounded-lg border border-neutral-200 bg-white p-5 dark:border-neutral-800 dark:bg-neutral-900">
          <h2 className="mb-3 text-lg font-semibold">Popular tools</h2>
          <ul className="space-y-1 text-sm">
            {popular.map((tool) => (
              <li key={tool.slug}>
                <Link href={`/tools/${tool.slug}`} className="hover:underline">
                  {tool.name}
                </Link>
              </li>
            ))}
          </ul>
        </div>
        <FavoritesPanel />
        <RecentsPanel />
      </section>

      <section className="space-y-4">
        <h2 className="text-2xl font-semibold">Browse by category</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {CATEGORIES.map((category) => (
            <a
              key={category.id}
              href={`#${category.id}`}
              className="rounded-lg border border-neutral-200 bg-white p-4 hover:border-neutral-400 dark:border-neutral-800 dark:bg-neutral-900"
            >
              <div className="flex items-baseline justify-between">
                <span className="font-semibold">{category.name}</span>
                <span className="text-sm text-neutral-500">{toolsIn(category.id).length} tools</span>
              </div>
              <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">{category.description}</p>
            </a>
          ))}
        </div>
      </section>

      {CATEGORIES.map((category) => (
        <section key={category.id} id={category.id} className="scroll-mt-6 space-y-4">
          <div>
            <h2 className="text-2xl font-semibold">{category.name}</h2>
            <p className="text-neutral-600 dark:text-neutral-400">{category.description}</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {toolsIn(category.id).map((tool) => (
              <ToolCard key={tool.slug} tool={tool} />
            ))}
          </div>
        </section>
      ))}

      <section className="rounded-lg border border-neutral-200 bg-white p-6 dark:border-neutral-800 dark:bg-neutral-900">
        <h2 className="mb-3 text-2xl font-semibold">Runs on your computer</h2>
        <ul className="grid gap-2 text-sm sm:grid-cols-2">
          <li>✓ No account, and no server of ours in between</li>
          <li>✓ Reports, favourites and history stay on this computer</li>
          <li>✓ AI keys are kept in your system&apos;s credential store, never in files</li>
          <li>✓ Only reachable from this computer, at localhost</li>
          <li>✓ Private networks are off-limits unless you allow them</li>
          <li>✓ Open source: read the code or change it</li>
        </ul>
        <p className="mt-4 text-sm text-neutral-600 dark:text-neutral-400">
          Want AI features? <Link href="/settings" className="underline">Connect an AI provider</Link> with your own
          key or sign-in.
        </p>
      </section>

      <section className="space-y-4">
        <h2 className="text-2xl font-semibold">Questions</h2>
        <div className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900">
          {FAQ.map((item) => (
            <details key={item.q} className="group p-4">
              <summary className="cursor-pointer font-medium">{item.q}</summary>
              <p className="mt-2 text-sm text-neutral-600 dark:text-neutral-400">{item.a}</p>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
