import Link from "next/link";
import { SearchBox } from "@/components/SearchBox";
import { SITE_NAME } from "@/lib/site";
import { CATEGORIES } from "@/lib/tools";

export function SiteHeader() {
  return (
    <header className="border-b border-neutral-200 bg-white/90 backdrop-blur dark:border-neutral-800 dark:bg-neutral-950/90">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-3 px-4 py-3">
        <Link href="/" className="text-lg font-bold tracking-tight">
          {SITE_NAME}
        </Link>
        <nav className="flex items-center gap-4 text-sm text-neutral-600 dark:text-neutral-400">
          <Link href="/tools" className="hover:text-neutral-900 dark:hover:text-white">
            All tools
          </Link>
          <Link href="/tools/website-audit" className="hover:text-neutral-900 dark:hover:text-white">
            Website audit
          </Link>
          <Link href="/tools/ai-visibility-tracker" className="hover:text-neutral-900 dark:hover:text-white">
            AI visibility
          </Link>
          <Link href="/settings" className="hover:text-neutral-900 dark:hover:text-white">
            Settings
          </Link>
          <Link href="/about" className="hover:text-neutral-900 dark:hover:text-white">
            About
          </Link>
        </nav>
        <div className="ml-auto w-full sm:w-auto">
          <SearchBox />
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-16 border-t border-neutral-200 dark:border-neutral-800">
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 text-sm text-neutral-600 sm:grid-cols-3 dark:text-neutral-400">
        <div className="space-y-2">
          <p className="font-semibold text-neutral-900 dark:text-white">{SITE_NAME}</p>
          <p>Open-source SEO and AI visibility tools, running on your computer.</p>
        </div>
        <div className="space-y-2">
          <p className="font-semibold text-neutral-900 dark:text-white">Categories</p>
          <ul className="space-y-1">
            {CATEGORIES.map((category) => (
              <li key={category.id}>
                <Link href={`/#${category.id}`} className="hover:underline">
                  {category.name}
                </Link>
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-2">
          <p className="font-semibold text-neutral-900 dark:text-white">Project</p>
          <ul className="space-y-1">
            <li>
              <Link href="/settings" className="hover:underline">
                Settings and AI connections
              </Link>
            </li>
            <li>
              <Link href="/about" className="hover:underline">
                About and privacy
              </Link>
            </li>
            <li>
              <Link href="/tools" className="hover:underline">
                All tools
              </Link>
            </li>
            <li>Licensed AGPL-3.0</li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
