import type { Metadata } from "next";
import { SITE_NAME, pageMetadata } from "@/lib/site";

export const metadata: Metadata = pageMetadata({
  title: "About and privacy",
  description: "What this project is, how it handles the URLs you check, and how to run it yourself.",
  path: "/about",
});

export default function AboutPage() {
  return (
    <article className="max-w-2xl space-y-6 leading-relaxed">
      <h1 className="text-3xl font-bold">About {SITE_NAME}</h1>
      <p>
        {SITE_NAME} is an open-source toolkit for understanding how your website is discovered, both by traditional
        search engines and by AI systems that answer questions and cite sources. This site is the free web interface.
        The same engine runs as a command-line tool for developers and CI pipelines.
      </p>

      <h2 className="text-xl font-semibold">How the checks work</h2>
      <p>
        Every finding comes from a deterministic rule with a stable ID, the evidence that triggered it, and a suggested
        fix. The tool reports what it measured, such as “12 pages have no meta description”, instead of an overall
        score. Where a threshold is a guideline rather than a rule, such as title length, the report says so.
      </p>

      <h2 className="text-xl font-semibold">Privacy</h2>
      <ul className="list-disc space-y-2 pl-5">
        <li>No accounts, and no tracking cookies.</li>
        <li>
          Tools that check a live URL fetch it from our server, identifying themselves as{" "}
          <code>IndexaBot</code>. The URL you enter is always fetched. When the website audit follows links beyond
          it, it obeys robots.txt. Reports are returned to you and not stored.
        </li>
        <li>Generators run entirely in your browser.</li>
        <li>Favourites and recent checks are saved in your browser&apos;s local storage only.</li>
        <li>
          Only public addresses can be checked. Private networks, localhost and cloud metadata addresses are refused.
        </li>
      </ul>

      <h2 className="text-xl font-semibold">Run it yourself</h2>
      <pre className="overflow-x-auto rounded-md bg-neutral-950 p-3 text-sm text-neutral-100">
        {`pip install -e ".[web]"     # from the repository root
indexa serve              # API on http://127.0.0.1:8000
cd apps/web && npm run dev  # this site on http://localhost:3000

indexa audit example.com  # or just use the CLI`}
      </pre>
      <p>Licensed under AGPL-3.0-or-later.</p>
    </article>
  );
}
