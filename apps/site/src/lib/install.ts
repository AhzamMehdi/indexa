import { REPO_URL } from "./site";

export type Os = "unix" | "windows";
export const OS_NAMES: Record<Os, string> = { unix: "macOS and Linux", windows: "Windows PowerShell" };

export type Step = { title: string; detail: string; lines: Record<Os, string[]> };

const both = (lines: string[]): Record<Os, string[]> => ({ unix: lines, windows: lines });

export const INSTALL_STEPS: Step[] = [
  {
    title: "Get the code",
    detail: "Indexa isn't on PyPI yet, so for now you install it from its source.",
    lines: both([`git clone ${REPO_URL}.git`, "cd indexa"]),
  },
  {
    title: "Install it",
    detail: "This makes a private Python environment in the folder and puts the indexa command in it.",
    lines: {
      unix: ["python3 -m venv .venv", ". .venv/bin/activate", "pip install -e ."],
      windows: ["python -m venv .venv", ".venv\\Scripts\\Activate.ps1", "pip install -e ."],
    },
  },
  {
    title: "Build the browser app",
    detail: "Needed once, and only for the app. Skip it if you just want the command line.",
    lines: both(["cd apps/web", "npm install", "npm run build", "cd ../.."]),
  },
  {
    title: "Check that it works",
    detail: "The first line prints the version. The second opens the app in your browser.",
    lines: both(["indexa --version", "indexa"]),
  },
];

export const activateLine: Record<Os, string> = {
  unix: ". .venv/bin/activate",
  windows: ".venv\\Scripts\\Activate.ps1",
};

export const INSTALL_PROMPT = `Install Indexa on this computer for me. It's an open-source SEO and AI visibility command-line tool.

1. Check that Git, Python 3.11 or newer, and Node.js 20.9 or newer are installed. Tell me if one is missing instead of installing it.
2. Clone ${REPO_URL}.git and open the folder.
3. Create a virtual environment in .venv, activate it, and run: pip install -e .
4. In apps/web, run: npm install, then npm run build.
5. Run indexa --version from the virtual environment and show me the result.
6. Tell me how to activate the environment in a new terminal.`;
