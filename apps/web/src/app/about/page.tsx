import type { Metadata } from "next";
import { SITE_NAME } from "@/lib/site";

export const metadata: Metadata = { title: "About and privacy" };

export default function AboutPage() {
  return (
    <article className="max-w-2xl space-y-6 leading-relaxed">
      <h1 className="text-3xl font-bold">About {SITE_NAME}</h1>
      <p>
        {SITE_NAME} is an open-source toolkit for understanding how your website is discovered, both by traditional
        search engines and by AI systems that answer questions and cite sources. It runs on your own computer: the{" "}
        <code>indexa</code> command starts it and opens this page, and the same engine works from the command line for
        scripts and CI pipelines.
      </p>

      <h2 className="text-xl font-semibold">How the checks work</h2>
      <p>
        Every finding comes from a deterministic rule with a stable ID, the evidence that triggered it, and a suggested
        fix. The tool reports what it measured, such as “12 pages have no meta description”, instead of an overall
        score. Where a threshold is a guideline rather than a rule, such as title length, the report says so.
      </p>

      <h2 className="text-xl font-semibold">Privacy</h2>
      <ul className="list-disc space-y-2 pl-5">
        <li>No accounts, no tracking, and no server of ours: everything runs on this computer.</li>
        <li>
          Tools that visit a site fetch it from your computer, identifying themselves as <code>IndexaBot</code>. The URL
          you enter is always fetched. When the website audit follows links beyond it, it obeys robots.txt.
        </li>
        <li>
          Indexa only answers requests addressed to <code>localhost</code>, so other devices and websites you visit
          can&apos;t use it.
        </li>
        <li>
          Local and private-network addresses are refused unless you start Indexa with{" "}
          <code>indexa --allow-private</code>.
        </li>
        <li>
          AI keys are stored in your system&apos;s credential store (Windows Credential Manager, macOS Keychain, or your
          Linux keyring) and never shown to this page. Requests to an AI provider go directly from your computer to
          that provider.
        </li>
        <li>Favourites and recent checks are saved in this browser&apos;s local storage.</li>
      </ul>

      <h2 className="text-xl font-semibold">Commands</h2>
      <pre className="overflow-x-auto rounded-md bg-neutral-950 p-3 text-sm text-neutral-100">
        {`indexa                      # open this app
indexa --allow-private      # ...and allow checking localhost and private networks
indexa audit example.com    # audit from the command line
indexa connect              # connect an AI provider
indexa connections          # see what's connected
indexa --help               # everything else`}
      </pre>
      <p>Licensed under AGPL-3.0-or-later.</p>
    </article>
  );
}
