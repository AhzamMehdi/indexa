import Link from "next/link";
import { notFound } from "next/navigation";
import { Breadcrumbs } from "@/components/Breadcrumbs";
import { Builder } from "@/components/Builder";
import { CommandBar, CopyButton } from "@/components/Copy";
import { SiteField } from "@/components/SiteField";
import { commandMarkdown, COMMANDS, getCommand, GROUPS } from "@/lib/commands";
import { pageMeta } from "@/lib/meta";

type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;
export const generateStaticParams = () => COMMANDS.map(({ slug }) => ({ slug }));

export async function generateMetadata({ params }: Props) {
  const command = getCommand((await params).slug);
  return command ? pageMeta(`/commands/${command.slug}/`, command.title, command.summary) : {};
}

export default async function CommandPage({ params }: Props) {
  const command = getCommand((await params).slug);
  if (!command) notFound();
  return (
    <div className="wide docs">
      <Breadcrumbs
        trail={[{ name: "Commands", path: "/commands/" }, { name: command.title, path: `/commands/${command.slug}/` }]}
      />
      <nav className="sidebar" aria-label="Commands">
        {GROUPS.map((g) => (
          <div key={g.id} data-hue={g.id}>
            <p>{g.name}</p>
            <ul>
              {COMMANDS.filter((c) => c.group === g.id).map((c) => (
                <li key={c.slug}>
                  <Link href={`/commands/${c.slug}/`} aria-current={c.slug === command.slug ? "page" : undefined}>{c.title}</Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <article data-hue={command.group}>
        <div className="doc-head">
          <h1>{command.title}</h1>
          <CopyButton text={commandMarkdown(command)} label="Copy page for AI" />
        </div>
        <p className="lead">{command.summary}</p>
        <Builder key={command.slug} slug={command.slug} />
        {command.examples && (
          <section aria-labelledby="examples">
            <h2 id="examples">Examples</h2>
            <ul className="examples">
              {command.examples.map((e) => (
                <li key={e.cmd}><h3>{e.label}</h3><CommandBar cmd={e.cmd} /></li>
              ))}
            </ul>
          </section>
        )}
        {command.notes && (
          <section aria-labelledby="notes">
            <h2 id="notes">Good to know</h2>
            <ul className="notes">{command.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          </section>
        )}
        <div className="doc-foot"><SiteField /></div>
      </article>
    </div>
  );
}
