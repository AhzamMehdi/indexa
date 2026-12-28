"use client";

import { useId } from "react";
import { EXAMPLE_SITE } from "@/lib/site";
import { useSite } from "@/lib/store";

export function SiteField({ label = "Your website" }: { label?: string }) {
  const id = useId();
  const { typed, invalid, setSite } = useSite();
  return (
    <div className="site-field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={typed}
        onChange={(e) => setSite(e.target.value)}
        placeholder={EXAMPLE_SITE}
        inputMode="url"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        aria-invalid={invalid}
        aria-describedby={`${id}-hint`}
      />
      <p id={`${id}-hint`}>
        {invalid ? "Enter a domain like acme.com." : "Fills in the commands on this site. It stays in your browser."}
      </p>
    </div>
  );
}
