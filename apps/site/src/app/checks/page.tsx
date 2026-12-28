import { Breadcrumbs } from "@/components/Breadcrumbs";
import { Checks } from "@/components/Checks";
import { INDEXA } from "@/lib/data";
import { pageMeta } from "@/lib/meta";

export const metadata = pageMeta(
  "/checks/",
  "Every check",
  `All ${INDEXA.rules.length} checks Indexa runs on a website, with what each one looks for, why it matters and how to fix it.`,
);

export default function ChecksPage() {
  return (
    <div className="wide page">
      <Breadcrumbs trail={[{ name: "Checks", path: "/checks/" }]} />
      <div className="page-head">
        <h1>Every check</h1>
        <p>What an audit looks for, why it matters, and how to fix it. IDs never change, so you can search for one from a report.</p>
      </div>
      <Checks />
    </div>
  );
}
