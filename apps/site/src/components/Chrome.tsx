"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BASE_PATH, NAV, REPO_URL } from "@/lib/site";
import { Search } from "./Search";

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem("indexa-theme", next);
  } catch {}
}

export function Logo() {
  return (
    <svg viewBox="5 5 22 22" width="22" height="22" fill="currentColor" aria-hidden="true">
      <rect x="6" y="20" width="4" height="6" rx="1" opacity="0.5" />
      <rect x="12" y="16" width="4" height="10" rx="1" opacity="0.5" />
      <rect x="20" y="14" width="6" height="12" rx="1" />
      <circle cx="23" cy="9" r="3" />
    </svg>
  );
}

export function Header() {
  const path = usePathname();
  return (
    <header className="header">
      <div className="wide">
        <Link href="/" className="brand"><Logo />Indexa</Link>
        <nav aria-label="Main">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} aria-current={path.startsWith(n.href.slice(0, -1)) ? "page" : undefined}>
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="header-tools">
          <Search />
          <button type="button" className="icon-button" onClick={toggleTheme} aria-label="Switch between light and dark">
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeWidth="1.6" />
              <path d="M8 2a6 6 0 0 1 0 12z" fill="currentColor" />
            </svg>
          </button>
          <a className="github" href={REPO_URL}>GitHub</a>
        </div>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="footer">
      <div className="wide">
        <p>
          Indexa is open source under AGPL-3.0-or-later. This site uses components from{" "}
          <a href="https://www.affectui.com/">affectUI</a>, <a href="https://uiarc.dev/">Arc</a> and{" "}
          <a href="https://bencho.dev/">Bencho</a>.
        </p>
        <nav aria-label="Footer">
          <a href={REPO_URL}>Source code</a>
          <a href={`${REPO_URL}/issues`}>Report a problem</a>
          <a href={`${BASE_PATH}/third-party-licenses.txt`}>Licences</a>
          <a href={`${BASE_PATH}/llms.txt`}>llms.txt</a>
        </nav>
      </div>
    </footer>
  );
}
