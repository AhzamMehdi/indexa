import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { FavoriteButton } from "@/components/FavoriteButton";
import { ToolRunner } from "@/components/tools";
import { Badge, Loading } from "@/components/ui";
import { RUNS_IN, TOOLS, categoryName, getTool, toolsIn } from "@/lib/tools";

export const dynamicParams = false; // static export: only the tools listed below exist

export function generateStaticParams() {
  return TOOLS.map((tool) => ({ slug: tool.slug }));
}

export async function generateMetadata({ params }: PageProps<"/tools/[slug]">): Promise<Metadata> {
  const tool = getTool((await params).slug);
  return tool ? { title: tool.name, description: tool.summary } : {};
}

export default async function ToolPage({ params }: PageProps<"/tools/[slug]">) {
  const tool = getTool((await params).slug);
  if (!tool) notFound();
  const related = toolsIn(tool.category).filter((t) => t.slug !== tool.slug);

  return (
    <div className="space-y-6">
      <nav className="text-sm text-neutral-500">
        <Link href="/tools" className="hover:underline">
          Tools
        </Link>{" "}
        /{" "}
        <Link href={`/#${tool.category}`} className="hover:underline">
          {categoryName(tool.category)}
        </Link>
      </nav>
      <header className="space-y-2">
        <div className="flex items-center gap-2">
          <h1 className="text-3xl font-bold">{tool.name}</h1>
          <FavoriteButton slug={tool.slug} />
        </div>
        <p className="text-neutral-600 dark:text-neutral-400">{tool.summary}</p>
        <Badge>{RUNS_IN[tool.runsIn].long}</Badge>
      </header>

      {/* Tools read ?url= from the address bar, so they render in the browser. */}
      <Suspense fallback={<Loading label="Loading tool…" />}>
        <ToolRunner slug={tool.slug} />
      </Suspense>

      {related.length > 0 && (
        <aside className="space-y-2 border-t border-neutral-200 pt-6 dark:border-neutral-800">
          <h2 className="font-semibold">More {categoryName(tool.category).toLowerCase()} tools</h2>
          <ul className="flex flex-wrap gap-3 text-sm">
            {related.map((t) => (
              <li key={t.slug}>
                <Link href={`/tools/${t.slug}`} className="hover:underline">
                  {t.name}
                </Link>
              </li>
            ))}
          </ul>
        </aside>
      )}
    </div>
  );
}
