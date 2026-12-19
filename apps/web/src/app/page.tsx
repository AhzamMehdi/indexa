import type { Metadata } from "next";
import Link from "next/link";
import { FavoritesPanel, RecentsPanel } from "@/components/SavedPanels";
import { ToolCard } from "@/components/ToolCard";
import { UrlLauncher } from "@/components/UrlLauncher";
import { SITE_DESCRIPTION, SITE_NAME, SITE_URL, jsonLd, pageMetadata } from "@/lib/site";
import { CATEGORIES, TOOLS, toolsIn } from "@/lib/tools";

export const metadata: Metadata = pageMetadata({ description: SITE_DESCRIPTION, path: "/" });

const WEBSITE_JSONLD = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: SITE_NAME,
  url: `${SITE_URL}/`,
  description: SITE_DESCRIPTION,
};

const FAQ = [
  {
    q: "What is this?",
    a: "A free collection of tools that show how search engines and AI systems see your website: technical problems, which crawlers you block, missing structured data, and how your pages appear in results. The same engine is available as a command-line tool.",
  },
  {
    q: "Is it free? Do I need an account?",
    a: "Yes, it's free, and you don't need an account. Each IP address gets a fair-use limit for full audits.",
  },
  {
    q: "What happens to the URLs I check?",
    a: "Tools marked “Checks a live URL” fetch that public URL from our server, the way a search engine would, and return the results. Reports aren't stored on the server. Tools marked “Runs in your browser” never send anything. Favourites and recent checks are kept only in your browser.",
  },
  {
    q: "Why do some tools need a server?",
    a: "Browsers don't let a web page read another website's files, such as its robots.txt or sitemap. A server has to fetch them for you.",
  },
  {
    q: "Does it use AI?",
    a: "Not yet. Every check is a deterministic rule with a stable ID and the evidence behind it. Optional AI features, such as measuring how AI assistants describe your brand, are planned.",
  },
  {
    q: "Can I run it myself?",
    a: "Yes. The project is open source (AGPL-3.0). Run the API with `indexa serve` and this site with `npm run dev`, or use the CLI: `indexa audit example.com`.",
  },
];

export default function Home() {
  const popular = TOOLS.filter((tool) => tool.popular);

  return (
    <div className="space-y-14">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLd(WEBSITE_JSONLD) }} />
      <section className="space-y-6 pt-4 text-center">
        <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">See how search engines and AI see your website</h1>
        <p className="mx-auto max-w-2xl text-lg text-neutral-600 dark:text-neutral-400">
          {TOOLS.length} free tools for SEO and AI visibility. Audit a site, check robots.txt and AI crawler access,
          validate structured data and preview snippets. No sign-up.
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
        <h2 className="mb-3 text-2xl font-semibold">Private by design</h2>
        <ul className="grid gap-2 text-sm sm:grid-cols-2">
          <li>✓ No account, no sign-up</li>
          <li>✓ Reports are not stored on our server</li>
          <li>✓ Favourites and history stay in your browser</li>
          <li>✓ Generators run entirely in your browser</li>
          <li>✓ Only public URLs can be checked; private networks are blocked</li>
          <li>✓ Open source: read or run the code yourself</li>
        </ul>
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
