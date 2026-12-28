import { Breadcrumbs } from "@/components/Breadcrumbs";
import { CommandList } from "@/components/CommandList";
import { SiteField } from "@/components/SiteField";
import { pageMeta } from "@/lib/meta";

export const metadata = pageMeta(
  "/commands/",
  "All commands",
  "Every Indexa command, ready to copy: website audits, reports, AI visibility runs, AI coding app links and provider connections.",
);

export default function CommandsPage() {
  return (
    <div className="wide page">
      <Breadcrumbs trail={[{ name: "Commands", path: "/commands/" }]} />
      <div className="page-head with-field">
        <div>
          <h1>All commands</h1>
          <p>Copy one as it is, or open it to choose options.</p>
        </div>
        <SiteField />
      </div>
      <CommandList />
    </div>
  );
}
