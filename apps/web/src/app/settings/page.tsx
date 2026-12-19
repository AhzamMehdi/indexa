import type { Metadata } from "next";
import { Suspense } from "react";
import { Settings } from "@/components/Settings";
import { Loading } from "@/components/ui";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  // Settings reads ?connected= / ?error= after the OpenRouter sign-in, so it renders in the browser.
  return (
    <Suspense fallback={<Loading label="Loading settings…" />}>
      <Settings />
    </Suspense>
  );
}
