import { Breadcrumbs } from "@/components/Breadcrumbs";
import { CodeBlock } from "@/components/Copy";
import { ActivateBlock, InstallSteps, OsSwitch, UpdateBlock } from "@/components/Install";
import { INSTALL_PROMPT } from "@/lib/install";
import { pageMeta } from "@/lib/meta";

export const metadata = pageMeta(
  "/install/",
  "Install Indexa",
  "Install Indexa on macOS, Linux or Windows: copy the commands for each step, or give one prompt to your AI coding app.",
);

export default function InstallPage() {
  return (
    <div className="wide page">
      <Breadcrumbs trail={[{ name: "Install", path: "/install/" }]} />
      <div className="page-head">
        <h1>Install Indexa</h1>
        <p>You need Git, Python 3.11 or newer, and Node.js 20.9 or newer. It takes four steps.</p>
        <OsSwitch />
      </div>
      <InstallSteps heading="h2" />

      <section className="section split" aria-labelledby="prompt">
        <div>
          <h2 id="prompt">Or ask your AI coding app to do it</h2>
          <p>Paste this into Claude Code, Codex, Cursor or Gemini CLI.</p>
        </div>
        <CodeBlock title="Prompt" lines={INSTALL_PROMPT.split("\n")} wrap />
      </section>

      <section className="section split" aria-labelledby="again">
        <div>
          <h2 id="again">Using it again later</h2>
          <p>The indexa command lives in the folder’s environment, so activate that first in each new terminal.</p>
        </div>
        <ActivateBlock />
      </section>

      <section className="section split" aria-labelledby="update">
        <div>
          <h2 id="update">Update</h2>
          <p>Get the latest code, then reinstall and rebuild the app.</p>
        </div>
        <UpdateBlock />
      </section>

      <section className="section split" aria-labelledby="problems">
        <h2 id="problems">If something goes wrong</h2>
        <dl className="answers">
          <dt>“indexa” isn’t recognised, or command not found</dt>
          <dd>The environment isn’t active in this terminal. Run the activate command above from the indexa folder.</dd>
          <dt>PowerShell says running scripts is disabled</dt>
          <dd>
            Allow scripts for this window only, then activate again.
            <CodeBlock lines={["Set-ExecutionPolicy -Scope Process RemoteSigned"]} title="PowerShell" />
          </dd>
          <dt>The browser opens a page asking you to run npm run build</dt>
          <dd>The app hasn’t been built yet. Do step 3, then run indexa again.</dd>
          <dt>Indexa refuses to check localhost</dt>
          <dd>Private addresses are blocked by default. Add --allow-private to the command.</dd>
        </dl>
      </section>

      <section className="section split" aria-labelledby="uninstall">
        <h2 id="uninstall">Uninstall</h2>
        <p className="prose">
          Unlink any AI coding apps with indexa unlink and disconnect any providers with indexa disconnect, then delete the indexa
          folder.
        </p>
      </section>
    </div>
  );
}
