import type { Metadata } from "next";
import { Archivo, Spline_Sans_Mono } from "next/font/google";
import { Footer, Header } from "@/components/Chrome";
import { SITE_DESCRIPTION, SITE_NAME, SITE_URL } from "@/lib/site";
import "./globals.css";

const sans = Archivo({ variable: "--font-archivo", subsets: ["latin"], axes: ["wdth"] });
const mono = Spline_Sans_Mono({ variable: "--font-spline", subsets: ["latin"] });

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: "Indexa: SEO and AI visibility from your terminal", template: `%s | ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
};

// Runs before paint, so the saved theme never flashes.
const THEME = `try{var t=localStorage.getItem("indexa-theme")}catch(e){}document.documentElement.dataset.theme=t||(matchMedia("(prefers-color-scheme: light)").matches?"light":"dark")`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="dark" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <body>
        <script dangerouslySetInnerHTML={{ __html: THEME }} />
        <a className="skip" href="#main">Skip to content</a>
        <Header />
        <main id="main">{children}</main>
        <Footer />
      </body>
    </html>
  );
}
